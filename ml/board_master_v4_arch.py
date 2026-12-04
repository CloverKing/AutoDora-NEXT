"""
#1 BoardMasterV4 (~10.5M / ~41 MB FP32) — Lightweight Single-Backbone Dual-Head Board Recognizer
================================================================================================
Replaces BOTH `#1 BoardMasterGridNetV3-XL` (95.46 MB) AND `#1B BoardMasterGridNetV2-Real` (2.08 MB)
with a SINGLE clean, ~2x faster pure-FP32 dynamic-grid (`6x5` & `6x8`) ONNX model:

  - Input: `dual_board: float32[B, 6, rows * 64, cols * 64]` (`[RGB_a, RGB_b]` in `[0, 1]`)
  - Shared Lightweight 3-Stream + 4-Layer 2D Grid Transformer (`d=384, heads=6`) preserving:
      1) 9-channel in-graph temporal flicker `[RGB_a, RGB_b, 2 * |RGB_a - RGB_b|]`
      2) Stream A (`768d` quadrants + `192d` top-right medallion skip)
      3) Stream B (`128d` `5x5` cross-cell puzzle/burning/shattered seam stream)
      4) Stream C (`224d` `/8` core + fixed/learned Sobel+Laplacian monochrome relief stream)
  - Dual-Head Architecture (ONE backbone forward pass -> TWO consensus distributions!):
      1) `cell_probs:      float32[B, rows * cols, 47]` (`Head-A Full-Spectrum`: supervised on real
         phone + YouTube 6x5/6x8 + sparse long-tail synthetic states -> full 25/25 hazard mastery)
      2) `cell_probs_real: float32[B, rows * cols, 47]` (`Head-B Pure-Real Conservative`: strictly
         `loss_mask = 0` on ALL synthetic samples! Replaces retired `#1B V2-Real` anti-hallucination
         gate at ZERO extra backbone compute!)
"""

from __future__ import annotations

import torch
import torch.nn as nn
import torch.nn.functional as F

from ml.board_master_v3_arch import (
    _BoardMBConv,
    _GridTransformerBlockV3,
    _HighPassReliefBranch,
    _make_decoupled_head,
)
from ml.schema import (
    NUM_ELEMENTS,
    NUM_HAZARDS,
    NUM_IS_RUNE,
    NUM_RACES,
    NUM_TILE_OVERLAYS,
    NUM_VARIANTS,
    OUTPUT_DIM,
)


def _make_compact_head(in_dim: int, hidden_dim: int, out_dim: int) -> nn.Sequential:
    return nn.Sequential(
        nn.LayerNorm(in_dim),
        nn.Linear(in_dim, hidden_dim),
        nn.GELU(),
        nn.Linear(hidden_dim, out_dim),
    )


def _pack_head_probs(logits: dict[str, torch.Tensor]) -> torch.Tensor:
    return torch.cat(
        [
            torch.sigmoid(logits["is_rune"]),
            torch.softmax(logits["element"], dim=-1),
            torch.softmax(logits["variant"], dim=-1),
            torch.softmax(logits["race"], dim=-1),
            torch.sigmoid(logits["hazards"]),
            torch.sigmoid(logits["tile_overlay"]),
        ],
        dim=-1,
    )


class BoardMasterV4(nn.Module):
    """`~10.5M` FP32 Single-Backbone Dual-Head (`Head-A Full` + `Head-B Pure-Real`) Board Recognizer."""

    def __init__(
        self,
        embed_dim: int = 384,
        n_heads: int = 6,
        n_layers: int = 4,
        drop_path_rate: float = 0.14,
    ) -> None:
        super().__init__()
        self.embed_dim = embed_dim

        # Stage 1 (/2 · 48ch) & Stage 2 (/4 · 96ch · 16x16 per cell)
        self.stage1 = nn.Sequential(
            nn.Conv2d(9, 48, kernel_size=3, stride=2, padding=1, bias=False),
            nn.BatchNorm2d(48),
            nn.GELU(),
            _BoardMBConv(48, expand_ratio=2.0, kernel_size=3),
        )
        self.stage2 = nn.Sequential(
            nn.Conv2d(48, 96, kernel_size=3, stride=2, padding=1, bias=False),
            nn.BatchNorm2d(96),
            nn.GELU(),
            _BoardMBConv(96, expand_ratio=2.25, kernel_size=3),
            _BoardMBConv(96, expand_ratio=2.25, kernel_size=3),
        )

        # Stream A: 4x4 Quadrant Stream (768d) + Dedicated Top-Right [0:8, 8:16] Medallion Skip (192d)
        self.q_sub = nn.Sequential(
            nn.Conv2d(96, 48, kernel_size=4, stride=4, bias=False),
            nn.BatchNorm2d(48),
            nn.GELU(),
        )
        self.q_cell_pack = nn.Sequential(
            nn.Conv2d(48, 768, kernel_size=4, stride=4, groups=48, bias=False),
            nn.BatchNorm2d(768),
            nn.GELU(),
        )
        self.tr_medallion_conv = nn.Sequential(
            nn.Conv2d(96, 192, kernel_size=8, stride=16, bias=False),
            nn.BatchNorm2d(192),
            nn.GELU(),
        )

        # Stream B: 5x5 Cross-Cell Seam Stream (128d)
        self.seam_stream = nn.Sequential(
            nn.Conv2d(96, 128, kernel_size=3, stride=2, padding=1, bias=False),
            nn.BatchNorm2d(128),
            nn.GELU(),
            nn.Conv2d(128, 128, kernel_size=5, stride=1, padding=2, bias=False),
            nn.BatchNorm2d(128),
            nn.GELU(),
            _BoardMBConv(128, expand_ratio=1.75, kernel_size=5),
            nn.Conv2d(128, 128, kernel_size=8, stride=8, groups=128, bias=False),
            nn.BatchNorm2d(128),
            nn.GELU(),
        )

        # Stream C: /8 Core Orb & High-Pass Relief Stream (224d)
        self.relief_branch = _HighPassReliefBranch(in_ch=6, out_ch=48)
        self.s3_down = nn.Sequential(
            nn.Conv2d(96, 176, kernel_size=3, stride=2, padding=1, bias=False),
            nn.BatchNorm2d(176),
            nn.GELU(),
        )
        self.stage3 = nn.Sequential(
            _BoardMBConv(224, expand_ratio=1.8, kernel_size=5),
            _BoardMBConv(224, expand_ratio=1.8, kernel_size=5),
            _BoardMBConv(224, expand_ratio=1.8, kernel_size=3),
        )
        self.core_pool = nn.Sequential(
            nn.Conv2d(224, 224, kernel_size=8, stride=8, groups=224, bias=False),
            nn.BatchNorm2d(224),
        )

        # Multi-scale 3-stream projection (768 + 128 + 224 = 1120 -> 384)
        self.fuse_proj = nn.Sequential(
            nn.Conv2d(768 + 128 + 224, embed_dim, kernel_size=1, bias=False),
            nn.BatchNorm2d(embed_dim),
            nn.GELU(),
        )

        # Dynamic 2D Grid Positional Embeddings supporting up to 10x10 boards
        self.row_embed = nn.Parameter(torch.zeros(1, embed_dim, 10, 1))
        self.col_embed = nn.Parameter(torch.zeros(1, embed_dim, 1, 10))
        nn.init.trunc_normal_(self.row_embed, std=0.02)
        nn.init.trunc_normal_(self.col_embed, std=0.02)

        dpr = [x.item() for x in torch.linspace(0.0, drop_path_rate, n_layers)]
        self.grid_transformer = nn.ModuleList(
            [
                _GridTransformerBlockV3(
                    dim=embed_dim,
                    num_heads=n_heads,
                    ffn_dim=int(embed_dim * 3.0),
                    drop_path=dpr[i],
                    layer_scale_init=1e-3,
                )
                for i in range(n_layers)
            ]
        )
        self.ctx_norm = nn.LayerNorm(embed_dim)

        # Head-A (Full-Spectrum): real + YouTube + sparse long-tail synthetic
        self.head_is_rune = _make_decoupled_head(embed_dim, 192, NUM_IS_RUNE)
        self.head_element = _make_decoupled_head(embed_dim + 224, 288, NUM_ELEMENTS)
        self.head_variant = _make_decoupled_head(embed_dim, 224, NUM_VARIANTS)
        self.head_race = _make_decoupled_head(embed_dim + 192, 288, NUM_RACES)
        self.head_hazards = _make_decoupled_head(embed_dim + 224, 288, NUM_HAZARDS)
        self.head_tile_overlay = _make_decoupled_head(embed_dim + 128, 224, NUM_TILE_OVERLAYS)

        # Head-B (Pure-Real Conservative): trained STRICTLY with `is_real == True` (`loss_mask=0` on synthetic!)
        self.real_head_is_rune = _make_compact_head(embed_dim, 128, NUM_IS_RUNE)
        self.real_head_element = _make_compact_head(embed_dim + 224, 192, NUM_ELEMENTS)
        self.real_head_variant = _make_compact_head(embed_dim, 128, NUM_VARIANTS)
        self.real_head_race = _make_compact_head(embed_dim + 192, 192, NUM_RACES)
        self.real_head_hazards = _make_compact_head(embed_dim + 224, 192, NUM_HAZARDS)
        self.real_head_tile_overlay = _make_compact_head(embed_dim + 128, 160, NUM_TILE_OVERLAYS)

    def _extract_tokens(
        self, dual_board: torch.Tensor
    ) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor, torch.Tensor]:
        rgb_a = dual_board[:, :3]
        rgb_b = dual_board[:, 3:]
        flicker = torch.abs(rgb_a - rgb_b) * 2.0
        x9 = torch.cat([rgb_a, rgb_b, flicker], dim=1)

        s1 = self.stage1(x9)
        s2 = self.stage2(s1)

        q_all = self.q_cell_pack(self.q_sub(s2))
        q_tr = self.tr_medallion_conv(s2[:, :, :, 8:])
        seam = self.seam_stream(s2)

        s3_in = torch.cat([self.s3_down(s2), self.relief_branch(dual_board)], dim=1)
        s3 = self.stage3(s3_in)
        core = F.gelu(self.core_pool(s3) + F.avg_pool2d(s3, kernel_size=8, stride=8))

        fused_2d = self.fuse_proj(torch.cat([q_all, seam, core], dim=1))
        r_cells = fused_2d.shape[2]
        c_cells = fused_2d.shape[3]
        fused_2d = fused_2d + self.row_embed[:, :, :r_cells, :] + self.col_embed[:, :, :, :c_cells]

        tokens = fused_2d.flatten(2).transpose(1, 2)
        for blk in self.grid_transformer:
            tokens = blk(tokens)
        ctx = self.ctx_norm(tokens)

        q_tr_tok = q_tr.flatten(2).transpose(1, 2)
        seam_tok = seam.flatten(2).transpose(1, 2)
        core_tok = core.flatten(2).transpose(1, 2)
        return ctx, core_tok, q_tr_tok, seam_tok

    def forward_dual_logits(
        self, dual_board: torch.Tensor
    ) -> tuple[dict[str, torch.Tensor], dict[str, torch.Tensor]]:
        ctx, core_tok, q_tr_tok, seam_tok = self._extract_tokens(dual_board)
        ctx_core = torch.cat([ctx, core_tok], dim=-1)
        ctx_race = torch.cat([ctx, q_tr_tok], dim=-1)
        ctx_seam = torch.cat([ctx, seam_tok], dim=-1)

        full_logits = {
            "is_rune": self.head_is_rune(ctx),
            "element": self.head_element(ctx_core),
            "variant": self.head_variant(ctx),
            "race": self.head_race(ctx_race),
            "hazards": self.head_hazards(ctx_core),
            "tile_overlay": self.head_tile_overlay(ctx_seam),
        }
        real_logits = {
            "is_rune": self.real_head_is_rune(ctx),
            "element": self.real_head_element(ctx_core),
            "variant": self.real_head_variant(ctx),
            "race": self.real_head_race(ctx_race),
            "hazards": self.real_head_hazards(ctx_core),
            "tile_overlay": self.real_head_tile_overlay(ctx_seam),
        }
        return full_logits, real_logits

    def forward(self, dual_board: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        full_logits, real_logits = self.forward_dual_logits(dual_board)
        return _pack_head_probs(full_logits), _pack_head_probs(real_logits)


assert OUTPUT_DIM == (
    NUM_IS_RUNE + NUM_ELEMENTS + NUM_VARIANTS + NUM_RACES + NUM_HAZARDS + NUM_TILE_OVERLAYS
)
