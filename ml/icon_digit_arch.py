"""
#4 IconDigitRoIHead-XL (~3.33M FP32) — Specialized Battle Icon Numeric & Unit Reader
====================================================================================
Decouples live-battle icon numeric reading (`>=7 COM`, `=5 COM`, `<=6 COM`, `NUM 17`,
`<=12 步`, `25%`, and enemy `CD 1..9` turn-counter distractors) from Chinese kanji OCR:
  - Input: `digit_rois: float32[B, 3, 48, 64]` (`RGB` normalized `[0, 1]`, native `1080p` RoI crop)
  - 3-stage anisotropic residual backbone preserving horizontal `W=16` sequence resolution
  - 2-layer 1D Horizontal Sequence Transformer (`16` horizontal columns, `d = 256`, `heads = 8`)
    capturing exact left-to-right digit order (`17` vs `71`), comparison prefix (`>=` vs `<=`),
    and unit/distractor context (`COM / NUM / STEP / PCT` vs `CD_IGNORE`)
  - Outputs:
      1. `value_logits: float32[B, 101]` (`0..99` integer value + `100 = NO_VALID_DIGIT / CD_IGNORE`)
      2. `op_logits:    float32[B, 4]`   (`["NONE", ">=", "=", "<="]`)
      3. `unit_logits:  float32[B, 6]`   (`["NONE", "COM", "NUM", "STEP", "PCT", "CD_IGNORE"]`)
"""

from __future__ import annotations

import torch
import torch.nn as nn
import torch.nn.functional as F

from ml.tools.v3_annotator.schema_v3 import DIGIT_OPS, DIGIT_UNITS

DIGIT_ROI_H = 48
DIGIT_ROI_W = 64
NUM_DIGIT_VALUES = 101  # 0..99 + 100 (NO_DIGIT / CD_IGNORE)
NUM_DIGIT_OPS = len(DIGIT_OPS)        # 4: ["NONE", ">=", "=", "<="]
NUM_DIGIT_UNITS = len(DIGIT_UNITS)    # 6: ["NONE", "COM", "NUM", "STEP", "PCT", "CD_IGNORE"]


class _DigitResBlock(nn.Module):
    def __init__(self, channels: int) -> None:
        super().__init__()
        self.conv1 = nn.Conv2d(channels, channels, kernel_size=3, padding=1, bias=False)
        self.bn1 = nn.BatchNorm2d(channels)
        self.conv2 = nn.Conv2d(channels, channels, kernel_size=3, padding=1, bias=False)
        self.bn2 = nn.BatchNorm2d(channels)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        h = F.gelu(self.bn1(self.conv1(x)))
        h = self.bn2(self.conv2(h))
        return F.gelu(x + h)


class _SeqAttnBlock(nn.Module):
    def __init__(self, dim: int = 256, num_heads: int = 8, mlp_ratio: float = 3.0) -> None:
        super().__init__()
        self.dim = dim
        self.num_heads = num_heads
        self.head_dim = dim // num_heads
        self.scale = self.head_dim ** -0.5

        self.norm1 = nn.LayerNorm(dim)
        self.qkv = nn.Linear(dim, dim * 3, bias=True)
        self.proj = nn.Linear(dim, dim, bias=True)

        hidden = int(round(dim * mlp_ratio))
        self.norm2 = nn.LayerNorm(dim)
        self.fc1 = nn.Linear(dim, hidden, bias=True)
        self.fc2 = nn.Linear(hidden, dim, bias=True)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        bsz, seq_len, dim = x.shape
        h = self.norm1(x)
        qkv = self.qkv(h).reshape(bsz, seq_len, 3, self.num_heads, self.head_dim).permute(2, 0, 3, 1, 4)
        q, k, v = qkv[0], qkv[1], qkv[2]
        attn = torch.softmax(torch.matmul(q * self.scale, k.transpose(-2, -1)), dim=-1)
        out = torch.matmul(attn, v).transpose(1, 2).reshape(bsz, seq_len, dim)
        x = x + self.proj(out)
        x = x + self.fc2(F.gelu(self.fc1(self.norm2(x))))
        return x


class IconDigitRoIHeadXL(nn.Module):
    """`~3.33M` FP32 Dedicated Numeric, Comparison Operator & Unit Multi-Head Reader."""

    def __init__(self, d_model: int = 192) -> None:
        super().__init__()
        c1, c2, c3 = 48, 112, d_model

        # [B, 3, 48, 64] -> [B, 56, 24, 32]
        self.stage1 = nn.Sequential(
            nn.Conv2d(3, c1, kernel_size=3, stride=2, padding=1, bias=False),
            nn.BatchNorm2d(c1),
            nn.GELU(),
            _DigitResBlock(c1),
            _DigitResBlock(c1),
        )
        # [B, 56, 24, 32] -> [B, 128, 12, 16]
        self.stage2 = nn.Sequential(
            nn.Conv2d(c1, c2, kernel_size=3, stride=2, padding=1, bias=False),
            nn.BatchNorm2d(c2),
            nn.GELU(),
            _DigitResBlock(c2),
            _DigitResBlock(c2),
        )
        # [B, 128, 12, 16] -> [B, 240, 6, 16] (preserve W=16 horizontal resolution!)
        self.stage3 = nn.Sequential(
            nn.Conv2d(c2, c3, kernel_size=3, stride=(2, 1), padding=1, bias=False),
            nn.BatchNorm2d(c3),
            nn.GELU(),
            _DigitResBlock(c3),
            _DigitResBlock(c3),
        )

        # Collapse vertical height H=6 via learned depthwise vertical conv -> [B, 240, 1, 16]
        self.vert_collapse = nn.Sequential(
            nn.Conv2d(c3, c3, kernel_size=(6, 1), padding=0, groups=c3, bias=False),
            nn.BatchNorm2d(c3),
            nn.GELU(),
            nn.Conv2d(c3, c3, kernel_size=1, bias=True),
        )

        self.pos_embed = nn.Parameter(torch.zeros(1, 16, c3))
        nn.init.trunc_normal_(self.pos_embed, std=0.02)
        self.seq_attn = nn.ModuleList([
            _SeqAttnBlock(dim=c3, num_heads=8, mlp_ratio=3.0),
            _SeqAttnBlock(dim=c3, num_heads=8, mlp_ratio=3.0),
        ])
        self.seq_norm = nn.LayerNorm(c3)

        # Left-half + Right-half + Global pooled concat `[B, 3 * c3]` preserves tens vs ones digit slots!
        pooled_dim = c3 * 3
        self.value_head = nn.Sequential(
            nn.Linear(pooled_dim, 384),
            nn.GELU(),
            nn.Linear(384, NUM_DIGIT_VALUES),
        )
        self.op_head = nn.Sequential(
            nn.Linear(pooled_dim, 192),
            nn.GELU(),
            nn.Linear(192, NUM_DIGIT_OPS),
        )
        self.unit_head = nn.Sequential(
            nn.Linear(pooled_dim, 192),
            nn.GELU(),
            nn.Linear(192, NUM_DIGIT_UNITS),
        )

    def forward(self, x: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
        f = self.stage3(self.stage2(self.stage1(x)))  # [B, 240, 6, 16]
        seq = self.vert_collapse(f).squeeze(2).transpose(1, 2) + self.pos_embed  # [B, 16, 240]
        for blk in self.seq_attn:
            seq = blk(seq)
        seq = self.seq_norm(seq)  # [B, 16, 240]

        left_pool = seq[:, :8, :].mean(dim=1)
        right_pool = seq[:, 8:, :].mean(dim=1)
        max_pool = seq.amax(dim=1)
        feat = torch.cat([left_pool, right_pool, max_pool], dim=-1)  # [B, 720]

        return self.value_head(feat), self.op_head(feat), self.unit_head(feat)
