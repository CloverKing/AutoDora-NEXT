"""
#1 BoardMasterV4 (~16.5M / ~63 MB Pure FP32) — 100% Pure-Real Single-Head 68-Dim + Team-Bar Buoy
=================================================================================================
Replaces BOTH `#1 BoardMasterGridNetV3-XL` (95.46 MB) AND `#1B BoardMasterGridNetV2-Real` (2.08 MB)
with a SINGLE pure-real dynamic-grid (`6x5` & `6x8`) ONNX model covering EVERY known ToS runestone
state, board terrain, enemy corner mark, AND `#87` Team Portrait Bar Member Starting Buoy:

  Inputs (ONNX opset 17, dynamic batch + dynamic board height/width):
    1) `dual_board: float32[B, 6, rows * 64, cols * 64]` (`[RGB_a, RGB_b]` in `[0, 1]`)
    2) `team_bar:   float32[B, 6, 72, 384]` (`[RGB_a, RGB_b]` across `[leftPx..rightPx] x [topPx-1.50*ch..topPx-0.38*ch]`,
       all zeros when portrait bar is unavailable)

  Backbone (Upgraded Single-Head Pure-Real 3-Stream + 5-Layer 2D Grid Transformer, `d=448, heads=8`):
    1) 9-channel in-graph temporal flicker `[RGB_a, RGB_b, 2 * |RGB_a - RGB_b|]`
    2) Stream A (`768d` 4x4 quadrants + `256d` top-right `[0:8, 8:16]` medallion/corner-mark skip)
    3) Stream B (`192d` `5x5` cross-cell seam & terrain boundary stream)
    4) Stream C (`256d` `/8` core orb + fixed/learned Sobel+Laplacian monochrome relief stream)
    5) `TeamBarBuoyBranch` (`~0.75M` dual-frame 6-slot portrait encoder fused with global dimmed-board context)

  Outputs (3 pure FP32 tensors):
    1) `cell_probs:        float32[B, rows * cols, 68]`
         - `[0]`      is_rune (sigmoid)
         - `[1..9]`   element (9-class softmax)
         - `[10..13]` variant (4-class softmax)
         - `[14..21]` race (8-class softmax)
         - `[22..38]` hazards (17 sigmoid bits)
         - `[39..46]` tile_overlay (8 sigmoid bits)
         - `[47..60]` extra_states_v4 (14 sigmoid bits: BLESSED_SHIELD, MUSIC_ORB, STICKY_CORROSION,
                      MIASMA, CHAR_ORB_TERRAIN, LIGHT_PRISON, BARRIER_TERRAIN, TIME_REDUCE_TERRAIN,
                      MUD_SWAMP, BOARD_STARTING_BUOY, CORRODED, WITHERED_VINE, SLEEP, FLAME_TERRAIN)
         - `[61..67]` corner_mark_v4 (7-class softmax: NONE, CHASE, GAZE, SCORCH_MARK,
                      WEATHER_OMEN, VOID_MARK, POWER_MARK)
    2) `member_buoy_probs: float32[B, 7]`     (7-class softmax: NONE + col 0..5 starting buoy)
    3) `member_attr_probs: float32[B, 6, 6]`  (per-column attribute softmax: WATER..DARK, UNKNOWN)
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
    NUM_CORNER_MARKS_V4,
    NUM_ELEMENTS,
    NUM_EXTRA_STATES_V4,
    NUM_HAZARDS,
    NUM_IS_RUNE,
    NUM_RACES,
    NUM_TEAM_BAR_ATTR,
    NUM_TEAM_BAR_BUOY,
    NUM_TILE_OVERLAYS,
    NUM_VARIANTS,
    OUTPUT_DIM_V4,
    TEAM_BAR_H,
    TEAM_BAR_W,
)


def _pack_cell_probs_v4(logits: dict[str, torch.Tensor]) -> torch.Tensor:
    return torch.cat(
        [
            torch.sigmoid(logits["is_rune"]),
            torch.softmax(logits["element"], dim=-1),
            torch.softmax(logits["variant"], dim=-1),
            torch.softmax(logits["race"], dim=-1),
            torch.sigmoid(logits["hazards"]),
            torch.sigmoid(logits["tile_overlay"]),
            torch.sigmoid(logits["extra_states"]),
            torch.softmax(logits["corner_mark"], dim=-1),
        ],
        dim=-1,
    )


class TeamBarBuoyBranch(nn.Module):
    """
    Dual-frame 6-slot Team Portrait Bar recognizer (`72x384` -> 6 column tokens of `72x64` each).
    Captures both bobbing golden/cyan `#87` Member Starting Buoy motion (`2*|frame_a - frame_b|`)
    and per-member element attribute, conditioned on global dimmed-board context.
    """

    def __init__(self, board_embed_dim: int = 448, slot_dim: int = 192) -> None:
        super().__init__()
        self.stem = nn.Sequential(
            nn.Conv2d(9, 40, kernel_size=3, stride=2, padding=1, bias=False),  # 36x192
            nn.BatchNorm2d(40),
            nn.GELU(),
            _BoardMBConv(40, expand_ratio=2.0, kernel_size=3),
        )
        self.stage2 = nn.Sequential(
            nn.Conv2d(40, 80, kernel_size=3, stride=2, padding=1, bias=False),  # 18x96
            nn.BatchNorm2d(80),
            nn.GELU(),
            _BoardMBConv(80, expand_ratio=2.0, kernel_size=3),
        )
        self.stage3 = nn.Sequential(
            nn.Conv2d(80, 128, kernel_size=3, stride=2, padding=1, bias=False),  # 9x48
            nn.BatchNorm2d(128),
            nn.GELU(),
            _BoardMBConv(128, expand_ratio=2.0, kernel_size=3),
        )

        # Combine upper band (bobbing peak above portrait top), lower band (portrait frame/badge),
        # and full-slot max peak (crisp white-gold diamond core) -> 384d per slot
        self.slot_proj = nn.Sequential(
            nn.LayerNorm(128 * 3),
            nn.Linear(128 * 3, 160),
            nn.GELU(),
        )
        self.board_ctx_proj = nn.Sequential(
            nn.LayerNorm(board_embed_dim),
            nn.Linear(board_embed_dim, 64),
            nn.GELU(),
        )
        # Fuse [slot, slot - mean_slots, board_ctx_64] = 384 -> slot_dim
        self.slot_fuse = nn.Sequential(
            nn.LayerNorm(160 * 2 + 64),
            nn.Linear(160 * 2 + 64, slot_dim),
            nn.GELU(),
        )
        self.slot_pos_embed = nn.Parameter(torch.zeros(1, 6, slot_dim))
        nn.init.trunc_normal_(self.slot_pos_embed, std=0.02)

        self.slot_transformer = _GridTransformerBlockV3(
            dim=slot_dim,
            num_heads=4,
            ffn_dim=slot_dim * 2,
            drop_path=0.0,
            layer_scale_init=1e-3,
        )
        self.slot_norm = nn.LayerNorm(slot_dim)

        self.head_buoy_col = nn.Sequential(
            nn.LayerNorm(slot_dim),
            nn.Linear(slot_dim, 64),
            nn.GELU(),
            nn.Linear(64, 1),
        )
        self.head_buoy_none = nn.Sequential(
            nn.LayerNorm(slot_dim * 2 + 64),
            nn.Linear(slot_dim * 2 + 64, 128),
            nn.GELU(),
            nn.Linear(128, 1),
        )
        self.head_member_attr = nn.Sequential(
            nn.LayerNorm(slot_dim),
            nn.Linear(slot_dim, 96),
            nn.GELU(),
            nn.Linear(96, NUM_TEAM_BAR_ATTR),
        )

    def forward(
        self, team_bar: torch.Tensor, board_global_ctx: torch.Tensor
    ) -> tuple[torch.Tensor, torch.Tensor]:
        tb_a = team_bar[:, :3]
        tb_b = team_bar[:, 3:]
        tb_f = torch.abs(tb_a - tb_b) * 2.0
        x9 = torch.cat([tb_a, tb_b, tb_f], dim=1)  # [B, 9, 72, 384]

        feat = self.stage3(self.stage2(self.stem(x9)))  # [B, 128, 9, 48]

        # 6 columns of width 8 each across 48px feature width:
        upper = F.avg_pool2d(feat[:, :, :5, :], kernel_size=(5, 8), stride=(5, 8)).squeeze(2)  # [B, 128, 6]
        lower = F.avg_pool2d(feat[:, :, 4:, :], kernel_size=(5, 8), stride=(5, 8)).squeeze(2)  # [B, 128, 6]
        peak = F.max_pool2d(feat, kernel_size=(9, 8), stride=(9, 8)).squeeze(2)               # [B, 128, 6]

        slot_raw = torch.cat([upper, lower, peak], dim=1).transpose(1, 2)  # [B, 6, 384]
        slot_tok = self.slot_proj(slot_raw)                                 # [B, 6, 160]
        slot_rel = slot_tok - slot_tok.mean(dim=1, keepdim=True)            # single-slot uniqueness cue

        b_ctx = self.board_ctx_proj(board_global_ctx)                       # [B, 64]
        b_ctx_exp = b_ctx.unsqueeze(1).expand(-1, 6, -1)                    # [B, 6, 64]

        fused = self.slot_fuse(torch.cat([slot_tok, slot_rel, b_ctx_exp], dim=-1)) + self.slot_pos_embed
        fused = self.slot_norm(self.slot_transformer(fused))                # [B, 6, slot_dim]

        col_logits = self.head_buoy_col(fused).squeeze(-1)                  # [B, 6]
        none_feat = torch.cat([fused.mean(dim=1), fused.amax(dim=1), b_ctx], dim=-1)
        none_logit = self.head_buoy_none(none_feat)                         # [B, 1]
        buoy_logits = torch.cat([none_logit, col_logits], dim=-1)           # [B, 7]
        attr_logits = self.head_member_attr(fused)                          # [B, 6, 6]
        return buoy_logits, attr_logits


class BoardMasterV4(nn.Module):
    """`~16.5M` Pure-Real Single-Head 68-Dim Board + `#87` Team Portrait Bar Starting Buoy Recognizer."""

    def __init__(
        self,
        embed_dim: int = 448,
        n_heads: int = 8,
        n_layers: int = 5,
        drop_path_rate: float = 0.14,
    ) -> None:
        super().__init__()
        self.embed_dim = embed_dim

        # Stage 1 (/2 · 56ch) & Stage 2 (/4 · 112ch · 16x16 per cell)
        self.stage1 = nn.Sequential(
            nn.Conv2d(9, 56, kernel_size=3, stride=2, padding=1, bias=False),
            nn.BatchNorm2d(56),
            nn.GELU(),
            _BoardMBConv(56, expand_ratio=2.0, kernel_size=3),
        )
        self.stage2 = nn.Sequential(
            nn.Conv2d(56, 112, kernel_size=3, stride=2, padding=1, bias=False),
            nn.BatchNorm2d(112),
            nn.GELU(),
            _BoardMBConv(112, expand_ratio=2.25, kernel_size=3),
            _BoardMBConv(112, expand_ratio=2.25, kernel_size=3),
        )

        # Stream A: 4x4 Quadrant Stream (768d) + Dedicated Top-Right [0:8, 8:16] Medallion & Corner-Mark Skip (256d)
        self.q_sub = nn.Sequential(
            nn.Conv2d(112, 48, kernel_size=4, stride=4, bias=False),
            nn.BatchNorm2d(48),
            nn.GELU(),
        )
        self.q_cell_pack = nn.Sequential(
            nn.Conv2d(48, 768, kernel_size=4, stride=4, groups=48, bias=False),
            nn.BatchNorm2d(768),
            nn.GELU(),
        )
        self.tr_medallion_conv = nn.Sequential(
            nn.Conv2d(112, 256, kernel_size=8, stride=16, bias=False),
            nn.BatchNorm2d(256),
            nn.GELU(),
        )

        # Stream B: 5x5 Cross-Cell Seam & Terrain Stream (192d)
        self.seam_stream = nn.Sequential(
            nn.Conv2d(112, 192, kernel_size=3, stride=2, padding=1, bias=False),
            nn.BatchNorm2d(192),
            nn.GELU(),
            nn.Conv2d(192, 192, kernel_size=5, stride=1, padding=2, bias=False),
            nn.BatchNorm2d(192),
            nn.GELU(),
            _BoardMBConv(192, expand_ratio=1.75, kernel_size=5),
            nn.Conv2d(192, 192, kernel_size=8, stride=8, groups=192, bias=False),
            nn.BatchNorm2d(192),
            nn.GELU(),
        )

        # Stream C: /8 Core Orb & High-Pass Relief Stream (256d)
        self.relief_branch = _HighPassReliefBranch(in_ch=6, out_ch=56)
        self.s3_down = nn.Sequential(
            nn.Conv2d(112, 200, kernel_size=3, stride=2, padding=1, bias=False),
            nn.BatchNorm2d(200),
            nn.GELU(),
        )
        self.stage3 = nn.Sequential(
            _BoardMBConv(256, expand_ratio=1.8, kernel_size=5),
            _BoardMBConv(256, expand_ratio=1.8, kernel_size=5),
            _BoardMBConv(256, expand_ratio=1.8, kernel_size=3),
        )
        self.core_pool = nn.Sequential(
            nn.Conv2d(256, 256, kernel_size=8, stride=8, groups=256, bias=False),
            nn.BatchNorm2d(256),
        )

        # Multi-scale 3-stream projection (768 + 192 + 256 = 1216 -> 448)
        self.fuse_proj = nn.Sequential(
            nn.Conv2d(768 + 192 + 256, embed_dim, kernel_size=1, bias=False),
            nn.BatchNorm2d(embed_dim),
            nn.GELU(),
        )

        # Dynamic 2D Grid Positional Embeddings supporting up to 10x10 boards (6x5, 6x8, etc.)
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

        # Single-Head Pure-Real 68-Dim Cell Decoupled Heads
        self.head_is_rune = _make_decoupled_head(embed_dim, 192, NUM_IS_RUNE)
        self.head_element = _make_decoupled_head(embed_dim + 256, 320, NUM_ELEMENTS)
        self.head_variant = _make_decoupled_head(embed_dim, 224, NUM_VARIANTS)
        self.head_race = _make_decoupled_head(embed_dim + 256, 320, NUM_RACES)
        self.head_hazards = _make_decoupled_head(embed_dim + 256, 320, NUM_HAZARDS)
        self.head_tile_overlay = _make_decoupled_head(embed_dim + 192, 256, NUM_TILE_OVERLAYS)
        self.head_extra_states = _make_decoupled_head(embed_dim + 256 + 192, 320, NUM_EXTRA_STATES_V4)
        self.head_corner_mark = _make_decoupled_head(embed_dim + 256, 256, NUM_CORNER_MARKS_V4)

        # 2nd Branch: `#87` Team Portrait Bar Member Starting Buoy + Per-Member Attribute
        self.team_bar_branch = TeamBarBuoyBranch(board_embed_dim=embed_dim, slot_dim=192)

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

    def forward_logits(
        self,
        dual_board: torch.Tensor,
        team_bar: torch.Tensor | None = None,
    ) -> dict[str, torch.Tensor]:
        ctx, core_tok, q_tr_tok, seam_tok = self._extract_tokens(dual_board)
        ctx_core = torch.cat([ctx, core_tok], dim=-1)
        ctx_tr = torch.cat([ctx, q_tr_tok], dim=-1)
        ctx_seam = torch.cat([ctx, seam_tok], dim=-1)
        ctx_extra = torch.cat([ctx, core_tok, seam_tok], dim=-1)

        if team_bar is None:
            team_bar = dual_board.new_zeros((dual_board.shape[0], 6, TEAM_BAR_H, TEAM_BAR_W))
        board_global = ctx.mean(dim=1)
        buoy_logits, attr_logits = self.team_bar_branch(team_bar, board_global)

        return {
            "is_rune": self.head_is_rune(ctx),
            "element": self.head_element(ctx_core),
            "variant": self.head_variant(ctx),
            "race": self.head_race(ctx_tr),
            "hazards": self.head_hazards(ctx_core),
            "tile_overlay": self.head_tile_overlay(ctx_seam),
            "extra_states": self.head_extra_states(ctx_extra),
            "corner_mark": self.head_corner_mark(ctx_tr),
            "member_buoy": buoy_logits,
            "member_attr": attr_logits,
        }

    def forward(
        self,
        dual_board: torch.Tensor,
        team_bar: torch.Tensor | None = None,
    ) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
        logits = self.forward_logits(dual_board, team_bar)
        cell_probs = _pack_cell_probs_v4(logits)
        buoy_probs = torch.softmax(logits["member_buoy"], dim=-1)
        attr_probs = torch.softmax(logits["member_attr"], dim=-1)
        return cell_probs, buoy_probs, attr_probs


assert OUTPUT_DIM_V4 == (
    NUM_IS_RUNE
    + NUM_ELEMENTS
    + NUM_VARIANTS
    + NUM_RACES
    + NUM_HAZARDS
    + NUM_TILE_OVERLAYS
    + NUM_EXTRA_STATES_V4
    + NUM_CORNER_MARKS_V4
)
assert NUM_TEAM_BAR_BUOY == 7
assert NUM_TEAM_BAR_ATTR == 6
