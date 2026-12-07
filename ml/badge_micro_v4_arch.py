"""
#2 BadgeMicroV4 (~6.2M / ~23.8 MiB Pure FP32) — 100% Pure-Real Heterogeneous
Dual-Frame `96x96` (`1.20x` Seam-Aware) Full-State & `#87` Portrait Buoy Microscope
===================================================================================
Architecturally 100% heterogeneous from `#1 BoardMasterV4` (ZERO global Transformer
bias; pure local multi-scale SE-MBConv + color-blind high-pass relief + zero-stride
top-right medallion zoom + explicit 2x2 spatial quadrant pooling):

  Input:
    `micro_dual_patches`: `float32[B, 6, 96, 96]` (`[R_a,G_a,B_a, R_b,G_b,B_b]`)
      - Works uniformly on BOTH `1.20x` board-cell crops AND `1.20x` single Team Portrait
        Bar slots (`col 0..5`) for `#87` Member Starting Buoy verification!

  3 Complementary Local Streams:
    1. Color-Blind High-Pass Relief Stream (`[Y_a, Y_b, |Y_b-Y_a|, SobelX, SobelY, Lap]`):
       Mathematically invariant to RGB chroma so `mono_elem_probs` learns embossed
       6-element shapes (`WATER..HEART`) from ALL 100,000+ pure-real orbs + real
       `BLACK_WHITE` monochrome cells (ZERO synthetic stickers!).
    2. Zero-Stride Top-Right `52x52` Medallion & Corner-Mark Zoom Stream (`y in [4..56], x in [40..92]`):
       Preserves full `96x96` pixel fidelity on the 7 official race medallions and
       6 enemy corner marks (`CHASE, GAZE, SCORCH_MARK, WEATHER_OMEN, VOID_MARK, POWER_MARK`).
    3. Full `96x96` Temporal Multi-Scale SE-MBConv Stream (`[A, B, |B-A|, edges]` = 12 ch)
       with explicit `2x2` quadrant pooling (isolating Top-Left `#87` portrait buoy emblem,
       Top-Right badge/mark, and all 4 traffic-light vortex corners).

  4 Self-Describing Pure-FP32 Outputs:
    1. `cell_probs`:          `float32[B, 68]` (1:1 aligned with `#1 BoardMasterV4` 68-dim schema,
                              reserving ALL 39 states + 7 marks for full future base retraining!)
    2. `traffic_probs`:       `float32[B, 4]`  (`NONE, START_GO, END_STOP, BOTH`)
    3. `mono_elem_probs`:     `float32[B, 6]`  (`WATER..HEART` from strictly color-blind relief stream)
    4. `portrait_buoy_probs`: `float32[B, 7]`  (`NO_BUOY, BUOY_WATER..BUOY_HEART` for `#87` Team Portrait Bar)
"""

from __future__ import annotations

import torch
import torch.nn as nn
import torch.nn.functional as F

from ml.schema import (
    MICRO_V4_PATCH_SIZE,
    NUM_CORNER_MARKS_V4,
    NUM_ELEMENTS,
    NUM_EXTRA_STATES_V4,
    NUM_HAZARDS,
    NUM_IS_RUNE,
    NUM_MICRO_V4_MONO_ELEMS,
    NUM_MICRO_V4_PORTRAIT_BUOY,
    NUM_MICRO_V4_TRAFFIC,
    NUM_RACES,
    NUM_TILE_OVERLAYS,
    NUM_VARIANTS,
    OUTPUT_DIM_V4,
    SLICE_CORNER_MARKS_V4,
    SLICE_ELEMENT,
    SLICE_EXTRA_STATES_V4,
    SLICE_HAZARDS,
    SLICE_IS_RUNE,
    SLICE_RACE,
    SLICE_TILE_OVERLAY,
    SLICE_VARIANT,
)


class _SEBlock(nn.Module):
    def __init__(self, channels: int, reduction: int = 4) -> None:
        super().__init__()
        mid = max(16, channels // reduction)
        self.fc1 = nn.Conv2d(channels, mid, kernel_size=1, bias=True)
        self.fc2 = nn.Conv2d(mid, channels, kernel_size=1, bias=True)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        w = x.mean(dim=(-2, -1), keepdim=True)
        w = torch.sigmoid(self.fc2(F.gelu(self.fc1(w))))
        return x * w


class _MicroSEBlock(nn.Module):
    """Depthwise-separable inverted residual block with 3x3 or 5x5 kernel + SE channel attention."""

    def __init__(self, channels: int, kernel_size: int = 3, expand_ratio: float = 2.0) -> None:
        super().__init__()
        hidden = int(round(channels * expand_ratio))
        pad = kernel_size // 2
        self.pw1 = nn.Conv2d(channels, hidden, kernel_size=1, bias=False)
        self.bn1 = nn.BatchNorm2d(hidden)
        self.dw = nn.Conv2d(hidden, hidden, kernel_size=kernel_size, padding=pad, groups=hidden, bias=False)
        self.bn2 = nn.BatchNorm2d(hidden)
        self.se = _SEBlock(hidden, reduction=4)
        self.pw2 = nn.Conv2d(hidden, channels, kernel_size=1, bias=False)
        self.bn3 = nn.BatchNorm2d(channels)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        h = F.gelu(self.bn1(self.pw1(x)))
        h = self.se(F.gelu(self.bn2(self.dw(h))))
        return x + self.bn3(self.pw2(h))


class _ColorBlindReliefStem(nn.Module):
    """
    Strictly chroma-blind stem converting dual-frame `[A, B]` (`[B, 6, H, W]`) into
    `[Y_a, Y_b, |Y_b - Y_a|, SobelX(Y_a), SobelY(Y_a), Laplacian(Y_a)]` (`[B, 6, H, W]`).
    Zero color/hue information can ever pass through this module.
    """

    def __init__(self) -> None:
        super().__init__()
        lum = torch.tensor([0.299, 0.587, 0.114], dtype=torch.float32).view(1, 3, 1, 1)
        kx = torch.tensor([[-1.0, 0.0, 1.0], [-2.0, 0.0, 2.0], [-1.0, 0.0, 1.0]], dtype=torch.float32) / 4.0
        ky = torch.tensor([[-1.0, -2.0, -1.0], [0.0, 0.0, 0.0], [1.0, 2.0, 1.0]], dtype=torch.float32) / 4.0
        kl = torch.tensor([[0.0, -1.0, 0.0], [-1.0, 4.0, -1.0], [0.0, -1.0, 0.0]], dtype=torch.float32) / 4.0
        self.register_buffer("lum_w", lum, persistent=False)
        self.register_buffer("edge_w", torch.stack([kx, ky, kl], dim=0).unsqueeze(1), persistent=False)  # [3, 1, 3, 3]

    def forward(self, dual_rgb: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        rgb_a = dual_rgb[:, 0:3]
        rgb_b = dual_rgb[:, 3:6]
        ya = F.conv2d(rgb_a, self.lum_w, stride=1, padding=0)  # [B, 1, H, W]
        yb = F.conv2d(rgb_b, self.lum_w, stride=1, padding=0)
        ydiff = torch.abs(yb - ya)
        edges = F.conv2d(ya, self.edge_w, stride=1, padding=1)  # [B, 3, H, W]
        relief6 = torch.cat([ya, yb, ydiff, edges], dim=1)  # [B, 6, H, W]
        return relief6, edges


class BadgeMicroV4(nn.Module):
    """
    `~6.2M` FP32 100% Pure-Real Dual-Frame `96x96` (`1.20x` Seam-Aware) Heterogeneous
    Local Microscope for ALL 68-dim Board Cell States + Traffic Sub-Modes + Color-Blind
    Monochrome Relief + Out-of-Board `#87` Team Portrait Bar Member Starting Buoy.
    """

    def __init__(self) -> None:
        super().__init__()
        self.relief_stem = _ColorBlindReliefStem()

        # Stream 1: Strictly Color-Blind High-Pass Relief Branch (`96 -> 48 -> 24 -> 12`)
        rl_c1, rl_c2, rl_c3 = 48, 96, 176
        self.relief_net = nn.Sequential(
            nn.Conv2d(6, rl_c1, kernel_size=3, stride=2, padding=1, bias=False),  # 48x48
            nn.BatchNorm2d(rl_c1),
            nn.GELU(),
            _MicroSEBlock(rl_c1, kernel_size=3, expand_ratio=2.0),
            nn.Conv2d(rl_c1, rl_c2, kernel_size=3, stride=2, padding=1, bias=False),  # 24x24
            nn.BatchNorm2d(rl_c2),
            nn.GELU(),
            _MicroSEBlock(rl_c2, kernel_size=5, expand_ratio=2.0),
            _MicroSEBlock(rl_c2, kernel_size=3, expand_ratio=2.0),
            nn.Conv2d(rl_c2, rl_c3, kernel_size=3, stride=2, padding=1, bias=False),  # 12x12
            nn.BatchNorm2d(rl_c3),
            nn.GELU(),
            _MicroSEBlock(rl_c3, kernel_size=3, expand_ratio=2.0),
            _MicroSEBlock(rl_c3, kernel_size=3, expand_ratio=2.0),
        )

        # Stream 2: Top-Right Medallion & Corner-Mark Zero-Stride Zoom (`52x52 -> 26x26 -> 13x13`)
        # Input: 12-ch `[A, B, |B-A|, edges]` cropped to `y in [4..56], x in [40..92]`
        tr_c1, tr_c2, tr_c3 = 64, 128, 224
        self.tr_net = nn.Sequential(
            nn.Conv2d(12, tr_c1, kernel_size=3, stride=1, padding=1, bias=False),  # 52x52 (zero stride loss!)
            nn.BatchNorm2d(tr_c1),
            nn.GELU(),
            _MicroSEBlock(tr_c1, kernel_size=3, expand_ratio=2.0),
            nn.Conv2d(tr_c1, tr_c2, kernel_size=3, stride=2, padding=1, bias=False),  # 26x26
            nn.BatchNorm2d(tr_c2),
            nn.GELU(),
            _MicroSEBlock(tr_c2, kernel_size=3, expand_ratio=2.0),
            _MicroSEBlock(tr_c2, kernel_size=3, expand_ratio=2.0),
            nn.Conv2d(tr_c2, tr_c3, kernel_size=3, stride=2, padding=1, bias=False),  # 13x13
            nn.BatchNorm2d(tr_c3),
            nn.GELU(),
            _MicroSEBlock(tr_c3, kernel_size=3, expand_ratio=2.0),
            _MicroSEBlock(tr_c3, kernel_size=3, expand_ratio=2.0),
        )

        # Stream 3: Full `96x96` Temporal Multi-Scale SE-MBConv Backbone (`96 -> 48 -> 24 -> 12`)
        fc_c1, fc_c2, fc_c3 = 72, 160, 288
        self.full_net = nn.Sequential(
            nn.Conv2d(12, fc_c1, kernel_size=3, stride=2, padding=1, bias=False),  # 48x48
            nn.BatchNorm2d(fc_c1),
            nn.GELU(),
            _MicroSEBlock(fc_c1, kernel_size=3, expand_ratio=2.0),
            nn.Conv2d(fc_c1, fc_c2, kernel_size=3, stride=2, padding=1, bias=False),  # 24x24
            nn.BatchNorm2d(fc_c2),
            nn.GELU(),
            _MicroSEBlock(fc_c2, kernel_size=5, expand_ratio=2.0),
            _MicroSEBlock(fc_c2, kernel_size=3, expand_ratio=2.0),
            nn.Conv2d(fc_c2, fc_c3, kernel_size=3, stride=2, padding=1, bias=False),  # 12x12
            nn.BatchNorm2d(fc_c3),
            nn.GELU(),
            _MicroSEBlock(fc_c3, kernel_size=5, expand_ratio=2.0),
            _MicroSEBlock(fc_c3, kernel_size=3, expand_ratio=2.0),
            _MicroSEBlock(fc_c3, kernel_size=3, expand_ratio=2.0),
        )

        # Compact `1x1` projections for `2x2` spatial quadrant summaries (preserves TL/TR/BL/BR localization
        # for `#87` Top-Left portrait buoy emblem, Top-Right race/mark, and 4-corner traffic vortices!)
        quad_ch = 96
        self.full_quad_proj = nn.Sequential(
            nn.Conv2d(fc_c3, quad_ch, kernel_size=1, bias=False),
            nn.BatchNorm2d(quad_ch),
            nn.GELU(),
        )
        rl_quad_ch = 64
        self.relief_quad_proj = nn.Sequential(
            nn.Conv2d(rl_c3, rl_quad_ch, kernel_size=1, bias=False),
            nn.BatchNorm2d(rl_quad_ch),
            nn.GELU(),
        )

        # Feature dimensions:
        #   relief_vec: avg(176) + max(176) + 2x2_quad(64*4=256) = 608
        #   tr_vec    : avg(224) + max(224) = 448
        #   full_vec  : avg(288) + max(288) + 2x2_quad(96*4=384) = 960
        #   joint_dim : 608 + 448 + 960 = 2016
        relief_dim = rl_c3 * 2 + rl_quad_ch * 4  # 608
        tr_dim = tr_c3 * 2                       # 448
        full_dim = fc_c3 * 2 + quad_ch * 4       # 960
        joint_dim = relief_dim + tr_dim + full_dim  # 2016

        self.joint_proj = nn.Sequential(
            nn.Linear(joint_dim, 640),
            nn.LayerNorm(640),
            nn.GELU(),
        )

        # 68-dim cell head (modular sub-heads concatenated into exact `[B, 68]` schema!)
        self.head_is_rune = nn.Linear(640, NUM_IS_RUNE)
        self.head_element = nn.Sequential(nn.Linear(640, 256), nn.GELU(), nn.Linear(256, NUM_ELEMENTS))
        self.head_variant = nn.Sequential(nn.Linear(640, 192), nn.GELU(), nn.Linear(192, NUM_VARIANTS))
        self.head_race = nn.Sequential(nn.Linear(640 + tr_dim, 320), nn.GELU(), nn.Linear(320, NUM_RACES))
        self.head_hazards = nn.Sequential(nn.Linear(640, 320), nn.GELU(), nn.Linear(320, NUM_HAZARDS))
        self.head_overlays = nn.Sequential(nn.Linear(640, 256), nn.GELU(), nn.Linear(256, NUM_TILE_OVERLAYS))
        self.head_extras = nn.Sequential(nn.Linear(640, 320), nn.GELU(), nn.Linear(320, NUM_EXTRA_STATES_V4))
        self.head_marks = nn.Sequential(nn.Linear(640 + tr_dim, 256), nn.GELU(), nn.Linear(256, NUM_CORNER_MARKS_V4))

        # Dedicated specialist heads
        self.head_traffic = nn.Sequential(nn.Linear(640, 224), nn.GELU(), nn.Linear(224, NUM_MICRO_V4_TRAFFIC))
        # Strictly color-blind mono head reads ONLY `relief_vec`!
        self.head_mono = nn.Sequential(nn.Linear(relief_dim, 288), nn.GELU(), nn.Linear(288, NUM_MICRO_V4_MONO_ELEMS))
        # `#87` Out-of-Board Team Portrait Bar Member Starting Buoy head (reads full 2x2-quadrant + joint!)
        self.head_portrait_buoy = nn.Sequential(
            nn.Linear(640, 256),
            nn.GELU(),
            nn.Linear(256, NUM_MICRO_V4_PORTRAIT_BUOY),
        )

    def forward_logits(
        self, micro_dual_patches: torch.Tensor
    ) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor, torch.Tensor]:
        """
        Args:
            micro_dual_patches: `[B, 6, 96, 96]` Float32 `[0, 1]` (`[frame_a, frame_b]`).
        Returns:
            `(cell_logits [B, 68], traffic_logits [B, 4], mono_logits [B, 6], portrait_buoy_logits [B, 7])`
        """
        relief6, edges = self.relief_stem(micro_dual_patches)  # [B, 6, 96, 96], [B, 3, 96, 96]
        rgb_a = micro_dual_patches[:, 0:3]
        rgb_b = micro_dual_patches[:, 3:6]
        diff = torch.abs(rgb_b - rgb_a)
        x12 = torch.cat([rgb_a, rgb_b, diff, edges], dim=1)  # [B, 12, 96, 96]

        # Stream 1: Strictly color-blind relief (`12x12`)
        rl_f = self.relief_net(relief6)
        rl_q = F.avg_pool2d(self.relief_quad_proj(rl_f), kernel_size=6, stride=6).flatten(1)  # [B, 256]
        relief_vec = torch.cat([rl_f.mean(dim=(-2, -1)), rl_f.amax(dim=(-2, -1)), rl_q], dim=-1)  # [B, 608]

        # Stream 2: Top-Right zero-stride `52x52` medallion & corner-mark zoom (`y in [4..56], x in [40..92]`)
        tr_f = self.tr_net(x12[:, :, 4:56, 40:92])
        tr_vec = torch.cat([tr_f.mean(dim=(-2, -1)), tr_f.amax(dim=(-2, -1))], dim=-1)  # [B, 448]

        # Stream 3: Full `96x96` dual-frame multi-scale backbone (`12x12`)
        fc_f = self.full_net(x12)
        fc_q = F.avg_pool2d(self.full_quad_proj(fc_f), kernel_size=6, stride=6).flatten(1)  # [B, 384]
        full_vec = torch.cat([fc_f.mean(dim=(-2, -1)), fc_f.amax(dim=(-2, -1)), fc_q], dim=-1)  # [B, 960]

        joint = self.joint_proj(torch.cat([relief_vec, tr_vec, full_vec], dim=-1))  # [B, 640]
        joint_tr = torch.cat([joint, tr_vec], dim=-1)  # [B, 1088]

        cell_logits = torch.cat(
            [
                self.head_is_rune(joint),
                self.head_element(joint),
                self.head_variant(joint),
                self.head_race(joint_tr),
                self.head_hazards(joint),
                self.head_overlays(joint),
                self.head_extras(joint),
                self.head_marks(joint_tr),
            ],
            dim=-1,
        )

        traffic_logits = self.head_traffic(joint)
        mono_logits = self.head_mono(relief_vec)
        portrait_buoy_logits = self.head_portrait_buoy(joint)
        return cell_logits, traffic_logits, mono_logits, portrait_buoy_logits

    def forward(
        self, micro_dual_patches: torch.Tensor
    ) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor, torch.Tensor]:
        c_log, t_log, m_log, b_log = self.forward_logits(micro_dual_patches)
        cell_probs = torch.cat(
            [
                torch.sigmoid(c_log[:, SLICE_IS_RUNE[0] : SLICE_IS_RUNE[1]]),
                torch.softmax(c_log[:, SLICE_ELEMENT[0] : SLICE_ELEMENT[1]], dim=-1),
                torch.softmax(c_log[:, SLICE_VARIANT[0] : SLICE_VARIANT[1]], dim=-1),
                torch.softmax(c_log[:, SLICE_RACE[0] : SLICE_RACE[1]], dim=-1),
                torch.sigmoid(c_log[:, SLICE_HAZARDS[0] : SLICE_HAZARDS[1]]),
                torch.sigmoid(c_log[:, SLICE_TILE_OVERLAY[0] : SLICE_TILE_OVERLAY[1]]),
                torch.sigmoid(c_log[:, SLICE_EXTRA_STATES_V4[0] : SLICE_EXTRA_STATES_V4[1]]),
                torch.softmax(c_log[:, SLICE_CORNER_MARKS_V4[0] : SLICE_CORNER_MARKS_V4[1]], dim=-1),
            ],
            dim=-1,
        )
        return (
            cell_probs,
            torch.softmax(t_log, dim=-1),
            torch.softmax(m_log, dim=-1),
            torch.softmax(b_log, dim=-1),
        )
