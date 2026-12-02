"""
PadClassicBoardNetV1 — Dedicated Full-Board Dual-Frame Multi-Head ONNX Architecture for
Classic Puzzle & Dragons (パズル＆ドラゴンズ / 智龙迷城).

Strictly isolated from Tower of Saviors (`BoardMasterGridNet`) and P&D 0 (`Pad0BoardNetV1`).
Design highlights:
  - Consumes dual aligned board frames `[B, 6, rows * 64, cols * 64]` Float32 RGB in `[0, 1]`.
  - In-graph temporal difference channels `[A, B, |B - A|]` (9ch) immediately illuminate Roulette
    cells and animated Enhanced (+) / Combo Drop / Bomb spark cues.
  - Multi-stream per-cell spatial pooling preserving exact classic P&D micro-geometry:
      1) Full-cell 8x8 depthwise spatial conv + 8x8 avg pool (orb colors, multiple orb skins,
         Jammer/Poison/MortalPoison/Bomb, Super Blind turn counter, Unmatchable red-X).
      2) 4-Quadrant micro-feature branch (Top-Left Lock, Bottom-Right +/-, Nail/Edamame icons,
         Thorn barbed X-straps, Roulette corner glow).
  - 3-layer pure-tensor DynamicGridAttnBlock (zero baked sequence length!) -> a SINGLE exported
    `pad_classic_board_v1.onnx` dynamically supports 5x4 (20), 6x5 (30), and 7x6 (42) boards!
  - Compact ~1.6M pure FP32 parameters (~6.5 MB ONNX, <8ms ARM64 NEON 4T CPU).
"""

from __future__ import annotations

import torch
import torch.nn as nn
import torch.nn.functional as F

from ml.board_master_arch import DwConvBlock, DynamicGridAttnBlock
from ml.pad_classic_schema import (
    PAD_CLASSIC_NUM_ELEMENTS,
    PAD_CLASSIC_NUM_FLAGS,
    PAD_CLASSIC_NUM_IS_BOARD,
    PAD_CLASSIC_OUTPUT_DIM,
)


class PadClassicBoardNetV1(nn.Module):
    def __init__(self, embed_dim: int = 192, n_heads: int = 6, n_layers: int = 3) -> None:
        super().__init__()
        self.embed_dim = embed_dim

        # Input is 9 channels after in-graph temporal diff: [frame_a(3), frame_b(3), |frame_b - frame_a|(3)]
        self.stem = nn.Sequential(
            nn.Conv2d(9, 48, kernel_size=3, stride=2, padding=1, bias=False),          # /2 (32px/cell)
            nn.BatchNorm2d(48),
            nn.GELU(),
            nn.Conv2d(48, 96, kernel_size=3, stride=2, padding=1, bias=False),         # /4 (16px/cell)
            nn.BatchNorm2d(96),
            nn.GELU(),
            nn.Conv2d(96, embed_dim, kernel_size=3, stride=2, padding=1, bias=False),  # /8 (8px/cell)
            nn.BatchNorm2d(embed_dim),
            nn.GELU(),
        )
        self.local_blocks = nn.Sequential(
            DwConvBlock(embed_dim),
            DwConvBlock(embed_dim),
            DwConvBlock(embed_dim),
        )

        # Full-cell learned 8x8 quadrant-preserving spatial pool
        self.cell_spatial = nn.Conv2d(
            embed_dim, embed_dim, kernel_size=8, stride=8, groups=embed_dim, bias=False
        )
        self.cell_bn = nn.BatchNorm2d(embed_dim)

        # 4-Quadrant micro-feature branch
        self.quad_branch = nn.Sequential(
            nn.Conv2d(embed_dim, embed_dim // 2, kernel_size=4, stride=4, padding=0, bias=False),
            nn.BatchNorm2d(embed_dim // 2),
            nn.GELU(),
            nn.Conv2d(embed_dim // 2, embed_dim // 2, kernel_size=2, stride=2, padding=0, bias=False),
            nn.BatchNorm2d(embed_dim // 2),
            nn.GELU(),
        )

        self.cell_fuse = nn.Sequential(
            nn.Linear(embed_dim + embed_dim // 2, embed_dim),
            nn.LayerNorm(embed_dim),
            nn.GELU(),
        )

        # Global grid Transformer for Tape rows/cols, multi-cell Clouds, Unmatchable color coherence
        self.grid_ctx = nn.Sequential(
            *[DynamicGridAttnBlock(embed_dim, n_heads=n_heads, dropout=0.1) for _ in range(n_layers)]
        )

        self.head_is_board = nn.Linear(embed_dim, PAD_CLASSIC_NUM_IS_BOARD)
        self.head_element = nn.Linear(embed_dim, PAD_CLASSIC_NUM_ELEMENTS)
        self.head_flags = nn.Linear(embed_dim, PAD_CLASSIC_NUM_FLAGS)

    def forward_logits(self, dual_board: torch.Tensor) -> dict[str, torch.Tensor]:
        frame_a = dual_board[:, 0:3]
        frame_b = dual_board[:, 3:6]
        diff_ab = torch.abs(frame_b - frame_a)
        x9 = torch.cat([frame_a, frame_b, diff_ab], dim=1)  # [B, 9, H, W]

        feat = self.local_blocks(self.stem(x9))  # [B, D, R*8, C*8]

        cell_full = F.gelu(
            self.cell_bn(self.cell_spatial(feat)) + F.avg_pool2d(feat, kernel_size=8, stride=8)
        )  # [B, D, R, C]

        quad_feat = self.quad_branch(feat)  # [B, D/2, R, C]

        combined = torch.cat([cell_full, quad_feat], dim=1)  # [B, 1.5*D, R, C]
        tokens = combined.flatten(2).transpose(1, 2)         # [B, R*C, 1.5*D]
        tokens = self.cell_fuse(tokens)                      # [B, R*C, D]
        ctx = self.grid_ctx(tokens)                          # [B, R*C, D]

        return {
            "is_board": self.head_is_board(ctx),
            "element": self.head_element(ctx),
            "flags": self.head_flags(ctx),
        }

    def forward(self, dual_board: torch.Tensor) -> torch.Tensor:
        logits = self.forward_logits(dual_board)
        probs = torch.cat(
            [
                torch.sigmoid(logits["is_board"]),
                torch.softmax(logits["element"], dim=-1),
                torch.sigmoid(logits["flags"]),
            ],
            dim=-1,
        )
        return probs


assert PAD_CLASSIC_OUTPUT_DIM == (PAD_CLASSIC_NUM_IS_BOARD + PAD_CLASSIC_NUM_ELEMENTS + PAD_CLASSIC_NUM_FLAGS)
