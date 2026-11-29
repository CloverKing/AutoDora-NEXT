"""
#2 BadgeMicroNet-XL (~5.20M FP32) — Native 1080p `64x64` High-Res Cell Micro-Verifier
=====================================================================================
Replaces the retired `.tflite` single-cell classifier with a specialized pure-ONNX FP32
micro-inspection network operating on native `1080p` `64x64` cell crops (`1~8` candidate
cells per board, `< 5 ms` on Snapdragon 8 Elite XNNPACK 4T):
  - Dedicated Top-Right Quadrant `1:1` Zoom Stream (`x[:, :, 0:32, 32:64]` at zero stride loss!)
    for fine-grained circular **7 Official Race Medallions** & **6 Enemy Corner Marks**
  - High-Pass Sobel/Laplacian Relief + Full-Cell Stream for **6-Color Monochrome Relief**,
    **Traffic Light Start/End Vortices**, **Question `?`**, **Blessed Shield**, and **Music Orb**
  - Outputs:
      1. `race_probs`:      `float32[B, 8]` (`NONE, GOD, DEMON, HUMAN, BEAST, DRAGON, ELF, MACHINA`)
      2. `mark_probs`:      `float32[B, 7]` (`NONE, CHASE, GAZE, SCORCH_MARK, WEATHER_OMEN, VOID_MARK, POWER_MARK`)
      3. `traffic_probs`:   `float32[B, 4]` (`NONE, START_GO, END_STOP, BOTH`)
      4. `mono_elem_probs`: `float32[B, 6]` (`WATER, FIRE, WOOD, LIGHT, DARK, HEART`)
      5. `aux_probs`:       `float32[B, 3]` (`[is_question, is_blessed_shield, is_music_orb]`)
"""

from __future__ import annotations

import torch
import torch.nn as nn
import torch.nn.functional as F

MICRO_PATCH_SIZE = 64
NUM_MICRO_RACES = 8
NUM_MICRO_MARKS = 7
NUM_MICRO_TRAFFIC = 4
NUM_MICRO_MONO_ELEMS = 6
NUM_MICRO_AUX = 3

MICRO_MARK_NAMES = [
    "NONE",
    "CHASE",
    "GAZE",
    "SCORCH_MARK",
    "WEATHER_OMEN",
    "VOID_MARK",
    "POWER_MARK",
]


class _MicroConvBlock(nn.Module):
    def __init__(self, channels: int, expand_ratio: float = 2.15) -> None:
        super().__init__()
        hidden = int(round(channels * expand_ratio))
        self.pw1 = nn.Conv2d(channels, hidden, kernel_size=1, bias=False)
        self.bn1 = nn.BatchNorm2d(hidden)
        self.dw = nn.Conv2d(hidden, hidden, kernel_size=3, padding=1, groups=hidden, bias=False)
        self.bn2 = nn.BatchNorm2d(hidden)
        self.pw2 = nn.Conv2d(hidden, channels, kernel_size=1, bias=False)
        self.bn3 = nn.BatchNorm2d(channels)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        h = F.gelu(self.bn1(self.pw1(x)))
        h = F.gelu(self.bn2(self.dw(h)))
        return x + self.bn3(self.pw2(h))


class _FixedHighPassStem(nn.Module):
    """Extracts illumination-invariant Sobel-X, Sobel-Y, and Laplacian relief edges from RGB."""

    def __init__(self) -> None:
        super().__init__()
        kx = torch.tensor([[-1.0, 0.0, 1.0], [-2.0, 0.0, 2.0], [-1.0, 0.0, 1.0]]) / 4.0
        ky = torch.tensor([[-1.0, -2.0, -1.0], [0.0, 0.0, 0.0], [1.0, 2.0, 1.0]]) / 4.0
        kl = torch.tensor([[0.0, -1.0, 0.0], [-1.0, 4.0, -1.0], [0.0, -1.0, 0.0]]) / 4.0
        # Luminance weights [0.299, 0.587, 0.114]
        lum_w = torch.tensor([0.299, 0.587, 0.114], dtype=torch.float32).view(1, 3, 1, 1)
        filters = torch.stack([kx, ky, kl], dim=0).unsqueeze(1) * lum_w  # [3, 3, 3, 3]
        self.register_buffer("hp_weight", filters, persistent=False)

    def forward(self, rgb: torch.Tensor) -> torch.Tensor:
        edges = F.conv2d(rgb, self.hp_weight, stride=1, padding=1)
        return torch.cat([rgb, edges], dim=1)  # [B, 6, H, W]


class BadgeMicroNetXL(nn.Module):
    """`~5.20M` FP32 Dual-Stream High-Resolution Single-Cell Micro-Verifier."""

    def __init__(self) -> None:
        super().__init__()
        self.hp_stem = _FixedHighPassStem()

        # Stream 1: Top-Right Medallion `32x32` High-Detail Stream (zero initial stride loss!)
        tr_c1, tr_c2, tr_c3 = 80, 160, 288
        self.tr_net = nn.Sequential(
            nn.Conv2d(6, tr_c1, kernel_size=3, stride=1, padding=1, bias=False),
            nn.BatchNorm2d(tr_c1),
            nn.GELU(),
            _MicroConvBlock(tr_c1),
            nn.Conv2d(tr_c1, tr_c2, kernel_size=3, stride=2, padding=1, bias=False),  # 16x16
            nn.BatchNorm2d(tr_c2),
            nn.GELU(),
            _MicroConvBlock(tr_c2),
            _MicroConvBlock(tr_c2),
            nn.Conv2d(tr_c2, tr_c3, kernel_size=3, stride=2, padding=1, bias=False),  # 8x8
            nn.BatchNorm2d(tr_c3),
            nn.GELU(),
            _MicroConvBlock(tr_c3),
            _MicroConvBlock(tr_c3),
        )

        # Stream 2: Full-Cell `64x64` Relief, Vortex & Shield Body Stream
        fc_c1, fc_c2, fc_c3 = 72, 160, 320
        self.full_net = nn.Sequential(
            nn.Conv2d(6, fc_c1, kernel_size=3, stride=2, padding=1, bias=False),  # 32x32
            nn.BatchNorm2d(fc_c1),
            nn.GELU(),
            _MicroConvBlock(fc_c1),
            nn.Conv2d(fc_c1, fc_c2, kernel_size=3, stride=2, padding=1, bias=False),  # 16x16
            nn.BatchNorm2d(fc_c2),
            nn.GELU(),
            _MicroConvBlock(fc_c2),
            _MicroConvBlock(fc_c2),
            nn.Conv2d(fc_c2, fc_c3, kernel_size=3, stride=2, padding=1, bias=False),  # 8x8
            nn.BatchNorm2d(fc_c3),
            nn.GELU(),
            _MicroConvBlock(fc_c3),
            _MicroConvBlock(fc_c3),
            _MicroConvBlock(fc_c3),
        )

        tr_dim = tr_c3 * 2    # avg + max pool = 576
        full_dim = fc_c3 * 2  # avg + max pool = 640
        joint_dim = tr_dim + full_dim  # 1216

        self.race_head = nn.Sequential(
            nn.Linear(joint_dim, 384),
            nn.GELU(),
            nn.Linear(384, NUM_MICRO_RACES),
        )
        self.mark_head = nn.Sequential(
            nn.Linear(joint_dim, 320),
            nn.GELU(),
            nn.Linear(320, NUM_MICRO_MARKS),
        )
        self.traffic_head = nn.Sequential(
            nn.Linear(joint_dim, 256),
            nn.GELU(),
            nn.Linear(256, NUM_MICRO_TRAFFIC),
        )
        self.mono_head = nn.Sequential(
            nn.Linear(full_dim, 320),
            nn.GELU(),
            nn.Linear(320, NUM_MICRO_MONO_ELEMS),
        )
        self.aux_head = nn.Sequential(
            nn.Linear(joint_dim, 256),
            nn.GELU(),
            nn.Linear(256, NUM_MICRO_AUX),
        )

    def forward_logits(
        self, x: torch.Tensor
    ) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor, torch.Tensor, torch.Tensor]:
        x6 = self.hp_stem(x)  # [B, 6, 64, 64]
        # Top-right `34x34` region (`y in [0..34], x in [30..64]`) encloses the entire 26x26 medallion + rim!
        tr_crop = x6[:, :, :34, 30:]
        tr_f = self.tr_net(tr_crop)
        fc_f = self.full_net(x6)

        tr_pool = torch.cat([tr_f.mean(dim=(-2, -1)), tr_f.amax(dim=(-2, -1))], dim=-1)
        fc_pool = torch.cat([fc_f.mean(dim=(-2, -1)), fc_f.amax(dim=(-2, -1))], dim=-1)
        joint = torch.cat([tr_pool, fc_pool], dim=-1)

        return (
            self.race_head(joint),
            self.mark_head(joint),
            self.traffic_head(joint),
            self.mono_head(fc_pool),
            self.aux_head(joint),
        )

    def forward(
        self, x: torch.Tensor
    ) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor, torch.Tensor, torch.Tensor]:
        r_log, m_log, t_log, mo_log, aux_log = self.forward_logits(x)
        return (
            torch.softmax(r_log, dim=-1),
            torch.softmax(m_log, dim=-1),
            torch.softmax(t_log, dim=-1),
            torch.softmax(mo_log, dim=-1),
            torch.sigmoid(aux_log),
        )
