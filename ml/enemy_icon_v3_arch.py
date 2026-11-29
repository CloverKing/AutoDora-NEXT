"""
#3 EnemyIconNetV3-XL (~10.50M FP32) — High-Resolution Multi-Instance Enemy Skill Detector
==========================================================================================
Phase 4 V3-XL specialized battle upper-strip detector:
  - Input: `upper_strip: float32[B, 3, 288, 512]` (`RGB` in `[0, 1]`, `x in [0.04..0.96], y in [0.08..0.42]`)
  - 4-stage wide-channel inverted-residual (`MBConv`) backbone:
      `/2 (48ch) -> /4 (96ch) -> /8 (224ch) -> /16 (384ch)`
  - 3-layer Global Self-Attention at `/16` (`18 x 32 = 576` tokens, `d = 384`, `heads = 6`):
      establishes full-viewport spatial context to separate upper enemy status rows from lower
      boss wings, weapons, armor highlights, and UI chrome with zero false positives.
  - Bidirectional Feature Pyramid (`BiFPN`, `160ch`) fused up to `/4` (`72 x 128`, `4px` stride —
      `16x` finer spatial area per icon than V2's `20 x 32`).
  - Decoupled 42-class CenterNet heatmap head + 13-dim per-instance composite attribute head:
      `[elem_0..5 (6), is_strict (1), is_enchanted (1), has_digit (1), dx, dy, w_norm, h_norm (4)]`
  - In-graph `3x3 MaxPool` NMS + Top-8 multi-instance gather (supporting multiple icons of the
    SAME class with distinct elements at different positions, e.g. `反首消水 + 反首消火`).
"""

from __future__ import annotations

import math

import torch
import torch.nn as nn
import torch.nn.functional as F

from ml.tools.v3_annotator.schema_v3 import ENEMY_ICON_V3_CLASSES

STRIP_V3_H = 288
STRIP_V3_W = 512
GRID_V3_STRIDE = 4
GRID_V3_H = STRIP_V3_H // GRID_V3_STRIDE  # 72
GRID_V3_W = STRIP_V3_W // GRID_V3_STRIDE  # 128
TOPK_INSTANCES = 8

NUM_ENEMY_ICON_V3_CLASSES = len(ENEMY_ICON_V3_CLASSES)  # 42
ATTR_DIM = 13  # 6 elem + 1 strict + 1 enchanted + 1 has_digit + 4 (dx, dy, w_norm, h_norm)


class _MBConvBlock(nn.Module):
    """Pure XNNPACK-friendly Inverted Residual block (`1x1 expand -> kxk DW -> 1x1 project`)."""

    def __init__(self, channels: int, expand_ratio: float = 3.0, kernel_size: int = 3) -> None:
        super().__init__()
        hidden = int(round(channels * expand_ratio))
        pad = kernel_size // 2
        self.pw1 = nn.Conv2d(channels, hidden, kernel_size=1, bias=False)
        self.bn1 = nn.BatchNorm2d(hidden)
        self.dw = nn.Conv2d(hidden, hidden, kernel_size=kernel_size, padding=pad, groups=hidden, bias=False)
        self.bn2 = nn.BatchNorm2d(hidden)
        self.pw2 = nn.Conv2d(hidden, channels, kernel_size=1, bias=False)
        self.bn3 = nn.BatchNorm2d(channels)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        h = F.gelu(self.bn1(self.pw1(x)))
        h = F.gelu(self.bn2(self.dw(h)))
        h = self.bn3(self.pw2(h))
        return x + h


class _SepConvBlock(nn.Module):
    """Depthwise-separable `3x3` block for BiFPN & decoupled prediction heads."""

    def __init__(self, channels: int) -> None:
        super().__init__()
        self.dw = nn.Conv2d(channels, channels, kernel_size=3, padding=1, groups=channels, bias=False)
        self.bn1 = nn.BatchNorm2d(channels)
        self.pw = nn.Conv2d(channels, channels, kernel_size=1, bias=False)
        self.bn2 = nn.BatchNorm2d(channels)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        h = F.gelu(self.bn1(self.dw(x)))
        return F.gelu(x + self.bn2(self.pw(h)))


class _GlobalAttnBlock(nn.Module):
    """Pure-tensor Multi-Head Self-Attention block (`[B, N, D]`) cleanly exported to ONNX Opset 17."""

    def __init__(self, dim: int = 384, num_heads: int = 6, mlp_ratio: float = 3.5) -> None:
        super().__init__()
        assert dim % num_heads == 0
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
        if torch.onnx.is_in_onnx_export():
            attn = torch.matmul(q * self.scale, k.transpose(-2, -1))
            attn = torch.softmax(attn, dim=-1)
            out = torch.matmul(attn, v).transpose(1, 2).reshape(bsz, seq_len, dim)
        else:
            out = F.scaled_dot_product_attention(q, k, v).transpose(1, 2).reshape(bsz, seq_len, dim)
        x = x + self.proj(out)

        m = self.norm2(x)
        x = x + self.fc2(F.gelu(self.fc1(m)))
        return x


class EnemyIconNetV3XL(nn.Module):
    """`~10.50M` FP32 Multi-Instance Enemy Skill Detector (`512x288` -> `/4` `128x72` BiFPN)."""

    def __init__(
        self,
        num_classes: int = NUM_ENEMY_ICON_V3_CLASSES,
        fpn_channels: int = 168,
        attn_layers: int = 3,
    ) -> None:
        super().__init__()
        self.num_classes = num_classes
        c1, c2, c3, c4 = 48, 96, 224, 384

        # Stage 1: /2 -> [B, 48, 144, 256]
        self.stem = nn.Sequential(
            nn.Conv2d(3, c1, kernel_size=3, stride=2, padding=1, bias=False),
            nn.BatchNorm2d(c1),
            nn.GELU(),
            _MBConvBlock(c1, expand_ratio=2.0, kernel_size=3),
        )
        # Stage 2: /4 -> [B, 96, 72, 128] (P2)
        self.stage2 = nn.Sequential(
            nn.Conv2d(c1, c2, kernel_size=3, stride=2, padding=1, bias=False),
            nn.BatchNorm2d(c2),
            nn.GELU(),
            _MBConvBlock(c2, expand_ratio=3.0, kernel_size=3),
            _MBConvBlock(c2, expand_ratio=3.0, kernel_size=3),
        )
        # Stage 3: /8 -> [B, 224, 36, 64] (P3)
        self.stage3 = nn.Sequential(
            nn.Conv2d(c2, c3, kernel_size=3, stride=2, padding=1, bias=False),
            nn.BatchNorm2d(c3),
            nn.GELU(),
            _MBConvBlock(c3, expand_ratio=3.0, kernel_size=5),
            _MBConvBlock(c3, expand_ratio=3.0, kernel_size=5),
            _MBConvBlock(c3, expand_ratio=3.0, kernel_size=3),
        )
        # Stage 4: /16 -> [B, 384, 18, 32] (P4)
        self.stage4 = nn.Sequential(
            nn.Conv2d(c3, c4, kernel_size=3, stride=2, padding=1, bias=False),
            nn.BatchNorm2d(c4),
            nn.GELU(),
            _MBConvBlock(c4, expand_ratio=2.75, kernel_size=5),
            _MBConvBlock(c4, expand_ratio=2.75, kernel_size=5),
            _MBConvBlock(c4, expand_ratio=2.75, kernel_size=3),
        )

        # /16 Global Self-Attention (18 x 32 = 576 tokens, d = 384)
        p4_tokens = (STRIP_V3_H // 16) * (STRIP_V3_W // 16)
        self.pos_embed_p4 = nn.Parameter(torch.zeros(1, p4_tokens, c4))
        nn.init.trunc_normal_(self.pos_embed_p4, std=0.02)
        self.global_attn = nn.ModuleList(
            [_GlobalAttnBlock(dim=c4, num_heads=6, mlp_ratio=3.5) for _ in range(attn_layers)]
        )
        self.attn_norm = nn.LayerNorm(c4)

        # BiFPN lateral + bidirectional fusion to /4 [B, 160, 72, 128]
        self.lat_p2 = nn.Sequential(nn.Conv2d(c2, fpn_channels, 1, bias=False), nn.BatchNorm2d(fpn_channels))
        self.lat_p3 = nn.Sequential(nn.Conv2d(c3, fpn_channels, 1, bias=False), nn.BatchNorm2d(fpn_channels))
        self.lat_p4 = nn.Sequential(nn.Conv2d(c4, fpn_channels, 1, bias=False), nn.BatchNorm2d(fpn_channels))

        self.td_p3 = _SepConvBlock(fpn_channels)
        self.td_p2 = _SepConvBlock(fpn_channels)
        self.down_p2_p3 = nn.Sequential(
            nn.Conv2d(fpn_channels, fpn_channels, 3, stride=2, padding=1, bias=False),
            nn.BatchNorm2d(fpn_channels),
        )
        self.bu_p3 = _SepConvBlock(fpn_channels)
        self.out_p2 = nn.Sequential(
            _SepConvBlock(fpn_channels),
            _SepConvBlock(fpn_channels),
        )

        # Decoupled 42-class CenterNet heatmap head
        cls_out = nn.Conv2d(fpn_channels, num_classes, kernel_size=1)
        nn.init.constant_(cls_out.bias, -math.log((1.0 - 0.02) / 0.02))  # -3.89 focal prior
        self.cls_head = nn.Sequential(
            _SepConvBlock(fpn_channels),
            _SepConvBlock(fpn_channels),
            cls_out,
        )

        # Decoupled 13-dim composite attribute head
        attr_out = nn.Conv2d(fpn_channels, ATTR_DIM, kernel_size=1)
        nn.init.zeros_(attr_out.weight)
        nn.init.zeros_(attr_out.bias)
        # Initialize normalized icon box prior `(w_norm ~ 0.065, h_norm ~ 0.090)` -> logit(-2.66, -2.31)
        with torch.no_grad():
            attr_out.bias[11] = -2.66
            attr_out.bias[12] = -2.31
        self.attr_head = nn.Sequential(
            _SepConvBlock(fpn_channels),
            _SepConvBlock(fpn_channels),
            attr_out,
        )

        # Precomputed `/4` normalized grid centers `(cx_base, cy_base)` for Top-K box decoding
        yy, xx = torch.meshgrid(
            (torch.arange(GRID_V3_H, dtype=torch.float32) + 0.5) / float(GRID_V3_H),
            (torch.arange(GRID_V3_W, dtype=torch.float32) + 0.5) / float(GRID_V3_W),
            indexing="ij",
        )
        self.register_buffer("grid_cx_flat", xx.reshape(1, -1), persistent=False)  # [1, 9216]
        self.register_buffer("grid_cy_flat", yy.reshape(1, -1), persistent=False)  # [1, 9216]

    def forward_maps(self, x: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        """Returns `(cls_logits [B, 42, 72, 128], attr_raw [B, 13, 72, 128])` for training."""
        s1 = self.stem(x)
        p2 = self.stage2(s1)
        p3 = self.stage3(p2)
        p4 = self.stage4(p3)

        bsz, c4, h4, w4 = p4.shape
        tokens = p4.flatten(2).transpose(1, 2) + self.pos_embed_p4
        for blk in self.global_attn:
            tokens = blk(tokens)
        tokens = self.attn_norm(tokens)
        p4_ctx = tokens.transpose(1, 2).reshape(bsz, c4, h4, w4)

        l2 = self.lat_p2(p2)
        l3 = self.lat_p3(p3)
        l4 = self.lat_p4(p4_ctx)

        t3 = self.td_p3(l3 + F.interpolate(l4, scale_factor=2.0, mode="nearest"))
        t2 = self.td_p2(l2 + F.interpolate(t3, scale_factor=2.0, mode="nearest"))
        b3 = self.bu_p3(t3 + self.down_p2_p3(t2))
        f2 = self.out_p2(t2 + F.interpolate(b3, scale_factor=2.0, mode="nearest"))

        return self.cls_head(f2), self.attr_head(f2)

    def forward(
        self, x: torch.Tensor
    ) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor, torch.Tensor, torch.Tensor]:
        """
        Pure-FP32 ONNX inference contract:
          - `icon_probs`: `float32[B, 42]` (global per-class max probability)
          - `det_boxes`:  `float32[B, 8, 4]` (`[x1_norm, y1_norm, x2_norm, y2_norm]` in `[0, 1]` strip space)
          - `det_scores`: `float32[B, 8]` (Top-8 NMS-surviving instance confidences)
          - `det_classes`:`int64[B, 8]` (`0..41` class index per instance)
          - `det_attrs`:  `float32[B, 8, 9]` (`sigmoid` probabilities: `[elem_0..5, is_strict, is_enchanted, has_digit]`)
        """
        cls_logits, attr_raw = self.forward_maps(x)
        probs_map = torch.sigmoid(cls_logits)  # [B, 42, 72, 128]
        icon_probs = probs_map.amax(dim=(-2, -1))  # [B, 42]

        # 3x3 local-maxima NMS across spatial locations
        pooled = F.max_pool2d(probs_map, kernel_size=3, stride=1, padding=1)
        keep = (probs_map >= (pooled - 1e-6)).to(probs_map.dtype)
        nms_probs = probs_map * keep  # [B, 42, 72, 128]

        # Winning class & score at each `/4` spatial cell -> [B, 9216]
        cell_scores, cell_cls = nms_probs.flatten(2).max(dim=1)
        det_scores, topk_idx = torch.topk(cell_scores, k=TOPK_INSTANCES, dim=1, largest=True, sorted=True)
        det_classes = torch.gather(cell_cls, dim=1, index=topk_idx)  # [B, 8]

        # Gather 13-dim attributes for the Top-8 spatial peaks
        attr_flat = attr_raw.flatten(2).transpose(1, 2)  # [B, 9216, 13]
        gathered_attr = torch.gather(
            attr_flat,
            dim=1,
            index=topk_idx.unsqueeze(-1).expand(-1, -1, ATTR_DIM),
        )  # [B, 8, 13]

        det_attrs = torch.sigmoid(gathered_attr[:, :, :9])  # [B, 8, 9]

        cx_base = torch.gather(self.grid_cx_flat.expand(x.shape[0], -1), dim=1, index=topk_idx)
        cy_base = torch.gather(self.grid_cy_flat.expand(x.shape[0], -1), dim=1, index=topk_idx)
        dx = torch.tanh(gathered_attr[:, :, 9]) * (0.75 / float(GRID_V3_W))
        dy = torch.tanh(gathered_attr[:, :, 10]) * (0.75 / float(GRID_V3_H))
        bw = torch.sigmoid(gathered_attr[:, :, 11]).clamp(0.02, 0.45)
        bh = torch.sigmoid(gathered_attr[:, :, 12]).clamp(0.03, 0.45)

        cx = (cx_base + dx).clamp(0.0, 1.0)
        cy = (cy_base + dy).clamp(0.0, 1.0)
        x1 = (cx - 0.5 * bw).clamp(0.0, 1.0)
        y1 = (cy - 0.5 * bh).clamp(0.0, 1.0)
        x2 = (cx + 0.5 * bw).clamp(0.0, 1.0)
        y2 = (cy + 0.5 * bh).clamp(0.0, 1.0)
        det_boxes = torch.stack([x1, y1, x2, y2], dim=-1)  # [B, 8, 4]

        return icon_probs, det_boxes, det_scores, det_classes, det_attrs
