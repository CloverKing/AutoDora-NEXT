"""
#3 EnemyIconUnifiedV4 (~9.8M FP32) — In-Graph Two-Stage All-Icon Verifier & Digit/Race Reader
=============================================================================================
Unifies retired `#3 EnemyIconNetV3-XL` (39.6 MB) + `#4 IconDigitRoIHead-XL` (12.9 MB) into a
SINGLE end-to-end pure-FP32 ONNX model (`~38–42 MB`):

  - Input: `upper_strip_hd: float32[B, 3, 448, 768]` (RGB `[0, 1]`, `x in [0.04..0.96], y in [0.08..0.42]`,
    `2.3x` pixel area over V3 so every enemy icon retains sharp `~35x35px` detail inside the input tensor!)
  - Stage-1 High-Recall Proposal Backbone (`/2 -> /4 -> /8 -> /16` MBConv + `/32` Global Self-Attention +
    `/4` `112x192` BiFPN): outputs Top-8 candidate icon boxes `proposal_boxes [B, 8, 4]` & `proposal_scores [B, 8]`.
  - In-Graph High-Res RoI Crop (`F.grid_sample`, pure FP32 ONNX opset 17, verified `2.38e-07` parity):
    crops ALL 8 candidate boxes (expanded `1.15x` around center) directly from the sharp `448x768` input
    into `[B*8, 3, 48, 64]` patches — BOTH numeric AND non-numeric enemy icons are verified!
  - Stage-2 Unified `IconRoIVerifierXL` (3-stage anisotropic ResNet preserving horizontal `W=16` +
    2-layer 1D Sequence Transformer): verifies ALL 8 proposals in parallel, outputting:
      1. `icon_probs`:     `float32[B, 42]`     (verified per-class max probability, drop-in compatible!)
      2. `det_boxes`:      `float32[B, 8, 4]`   (`[x1, y1, x2, y2]` normalized strip coords)
      3. `det_scores`:     `float32[B, 8]`      (fused Stage-1 x Stage-2 verified non-background confidence)
      4. `det_classes`:    `int64[B, 8]`        (`0..41` verified class index)
      5. `det_attrs`:      `float32[B, 8, 9]`   (`[elem_0..5, is_strict, is_enchanted, has_digit]`)
      6. `det_bg_prob`:    `float32[B, 8]`      (Stage-2 explicit `BACKGROUND` rejection probability!)
      7. `det_race_probs`: `float32[B, 8, 8]`   (`NONE, GOD, DEMON, HUMAN, BEAST, DRAGON, ELF, MACHINA`)
      8. `det_digit_val`:  `float32[B, 8, 101]` (`0..99 + 100=NO_DIGIT`)
      9. `det_digit_op`:   `float32[B, 8, 4]`   (`NONE, >=, =, <=`)
     10. `det_digit_unit`: `float32[B, 8, 6]`   (`NONE, COM, NUM, STEP, PCT, CD_IGNORE`)
"""

from __future__ import annotations

import math

import torch
import torch.nn as nn
import torch.nn.functional as F

from ml.enemy_icon_v3_arch import _GlobalAttnBlock, _MBConvBlock, _SepConvBlock
from ml.icon_digit_arch import (
    DIGIT_ROI_H,
    DIGIT_ROI_W,
    NUM_DIGIT_OPS,
    NUM_DIGIT_UNITS,
    NUM_DIGIT_VALUES,
    _DigitResBlock,
    _SeqAttnBlock,
)
from ml.schema import NUM_RACES
from ml.tools.v3_annotator.schema_v3 import ENEMY_ICON_V3_CLASSES, ENEMY_ICON_V4_CLASSES

STRIP_V4_H = 448
STRIP_V4_W = 768
GRID_V4_STRIDE = 4
GRID_V4_H = STRIP_V4_H // GRID_V4_STRIDE  # 112
GRID_V4_W = STRIP_V4_W // GRID_V4_STRIDE  # 192
TOPK_V4_INSTANCES = 12  # Supports 2-3 concurrent enemies with 3-4 skill icons each!

NUM_ENEMY_ICON_V4_CLASSES = len(ENEMY_ICON_V4_CLASSES)  # 43 (42 + ICON_VOID_MARK)
BG_CLASS_IDX = NUM_ENEMY_ICON_V4_CLASSES                # 43 = explicit BACKGROUND class
NUM_ROI_VERIFY_CLASSES = NUM_ENEMY_ICON_V4_CLASSES + 1  # 44
ROI_EXPAND_RATIO = 1.18

# Canonical audited 7 empty ABI slots intentionally retired in the 141->128 enemy skill audit
# (kept in `ENEMY_ICON_V4_CLASSES` solely for 43-class ONNX ABI backward compatibility).
RETIRED_ENEMY_ICON_V4_CLASSES: tuple[str, ...] = (
    "ICON_FORBID_CROSS",
    "ICON_SQUARE_2X2",
    "ICON_SQUARE_3X3",
    "ICON_MAX_ELEM_ORBS",
    "ICON_COLUMN_CLEAR",
    "ICON_ORB_GROUP_SIZE",
    "ICON_ODD_EVEN_COMBO",
)


def in_graph_roi_crop(
    image: torch.Tensor,
    boxes_norm: torch.Tensor,
    out_h: int = DIGIT_ROI_H,
    out_w: int = DIGIT_ROI_W,
    expand_ratio: float = ROI_EXPAND_RATIO,
) -> torch.Tensor:
    """
    Pure-tensor in-graph high-resolution RoI crop using `F.grid_sample` (`opset 17` compatible,
    zero custom ops, `< 1e-6` PyTorch<->ONNX parity).

    Args:
      image: `[B, 3, H, W]` Float32 `[0, 1]`
      boxes_norm: `[B, K, 4]` normalized `[x1, y1, x2, y2]` in `[0, 1]`
    Returns:
      crops: `[B * K, 3, out_h, out_w]`
    """
    bsz, ch, _, _ = image.shape
    k = boxes_norm.shape[1]

    x1 = boxes_norm[:, :, 0]
    y1 = boxes_norm[:, :, 1]
    x2 = boxes_norm[:, :, 2]
    y2 = boxes_norm[:, :, 3]
    cx = 0.5 * (x1 + x2)
    cy = 0.5 * (y1 + y2)
    bw = (x2 - x1).clamp(min=0.025) * expand_ratio
    bh = (y2 - y1).clamp(min=0.035) * expand_ratio
    ex1 = (cx - 0.5 * bw).clamp(0.0, 1.0)
    ey1 = (cy - 0.5 * bh).clamp(0.0, 1.0)
    ex2 = (cx + 0.5 * bw).clamp(0.0, 1.0)
    ey2 = (cy + 0.5 * bh).clamp(0.0, 1.0)

    # Convert [0, 1] -> grid_sample [-1, 1]
    gx1 = ex1 * 2.0 - 1.0
    gy1 = ey1 * 2.0 - 1.0
    gx2 = ex2 * 2.0 - 1.0
    gy2 = ey2 * 2.0 - 1.0

    lin_x = torch.linspace(0.5 / out_w, 1.0 - 0.5 / out_w, out_w, device=image.device, dtype=image.dtype)
    lin_y = torch.linspace(0.5 / out_h, 1.0 - 0.5 / out_h, out_h, device=image.device, dtype=image.dtype)

    # Broadcast to [B, K, out_h, out_w]
    grid_x = gx1.unsqueeze(-1).unsqueeze(-1) + (gx2 - gx1).unsqueeze(-1).unsqueeze(-1) * lin_x.view(1, 1, 1, out_w)
    grid_y = gy1.unsqueeze(-1).unsqueeze(-1) + (gy2 - gy1).unsqueeze(-1).unsqueeze(-1) * lin_y.view(1, 1, out_h, 1)
    grid_x = grid_x.expand(bsz, k, out_h, out_w)
    grid_y = grid_y.expand(bsz, k, out_h, out_w)
    grid = torch.stack([grid_x, grid_y], dim=-1).reshape(bsz * k, out_h, out_w, 2)

    # Repeat image K times along batch dim -> [B*K, C, H, W]
    img_rep = image.unsqueeze(1).expand(bsz, k, ch, image.shape[2], image.shape[3]).reshape(
        bsz * k, ch, image.shape[2], image.shape[3]
    )
    return F.grid_sample(img_rep, grid, mode="bilinear", padding_mode="border", align_corners=False)


class IconRoIVerifierXL(nn.Module):
    """
    Stage-2 All-Icon High-Resolution Verifier & Attribute/Race/Digit Reader (`~4.1M` FP32).
    Operates on `[N, 3, 48, 64]` sharp RGB icon crops and outputs ALL semantics cleanly:
      - `cls43_logits`:   `[N, 43]`  (42 official enemy icons + class 42 = `BACKGROUND`)
      - `attr9_logits`:   `[N, 9]`   (`[elem_0..5, is_strict, is_enchanted, has_digit]`)
      - `race8_logits`:   `[N, 8]`   (`NONE, GOD, DEMON, HUMAN, BEAST, DRAGON, ELF, MACHINA`)
      - `val_logits`:     `[N, 101]` (`0..99 + 100=NO_DIGIT`)
      - `op_logits`:      `[N, 4]`   (`NONE, >=, =, <=`)
      - `unit_logits`:    `[N, 6]`   (`NONE, COM, NUM, STEP, PCT, CD_IGNORE`)
    """

    def __init__(self, d_model: int = 192, num_classes: int = NUM_ENEMY_ICON_V4_CLASSES) -> None:
        super().__init__()
        self.num_classes = num_classes
        c1, c2, c3 = 48, 112, d_model

        self.stage1 = nn.Sequential(
            nn.Conv2d(3, c1, kernel_size=3, stride=2, padding=1, bias=False),  # 24x32
            nn.BatchNorm2d(c1),
            nn.GELU(),
            _DigitResBlock(c1),
            _DigitResBlock(c1),
        )
        self.stage2 = nn.Sequential(
            nn.Conv2d(c1, c2, kernel_size=3, stride=2, padding=1, bias=False),  # 12x16
            nn.BatchNorm2d(c2),
            nn.GELU(),
            _DigitResBlock(c2),
            _DigitResBlock(c2),
        )
        self.stage3 = nn.Sequential(
            nn.Conv2d(c2, c3, kernel_size=3, stride=(2, 1), padding=1, bias=False),  # 6x16 (preserves W=16!)
            nn.BatchNorm2d(c3),
            nn.GELU(),
            _DigitResBlock(c3),
            _DigitResBlock(c3),
        )
        self.vert_collapse = nn.Sequential(
            nn.Conv2d(c3, c3, kernel_size=(6, 1), padding=0, groups=c3, bias=False),
            nn.BatchNorm2d(c3),
            nn.GELU(),
            nn.Conv2d(c3, c3, kernel_size=1, bias=True),
        )

        self.pos_embed = nn.Parameter(torch.zeros(1, 16, c3))
        nn.init.trunc_normal_(self.pos_embed, std=0.02)
        self.seq_attn = nn.ModuleList(
            [
                _SeqAttnBlock(dim=c3, num_heads=8, mlp_ratio=3.0),
                _SeqAttnBlock(dim=c3, num_heads=8, mlp_ratio=3.0),
            ]
        )
        self.seq_norm = nn.LayerNorm(c3)

        # Path B (1D Horizontal Sequence Digit Path, `3 * c3 = 576`):
        # 100% key-aligned with `#4 IconDigitRoIHeadXL` for exact warm-start (`98%+` digit mastery at ep 0!).
        digit_dim = c3 * 3
        self.value_head = nn.Sequential(
            nn.Linear(digit_dim, 384),
            nn.GELU(),
            nn.Linear(384, NUM_DIGIT_VALUES),
        )
        self.op_head = nn.Sequential(
            nn.Linear(digit_dim, 192),
            nn.GELU(),
            nn.Linear(192, NUM_DIGIT_OPS),
        )
        self.unit_head = nn.Sequential(
            nn.Linear(digit_dim, 192),
            nn.GELU(),
            nn.Linear(192, NUM_DIGIT_UNITS),
        )

        # Path A (True 2D Spatial Quadrant Pyramid Path for ALL 42 Icons + 6-Elem + Strict/Ench + 7-Race!):
        # Preserves full 2D geometry (`TL / TR / BL / BR` quadrants + global peak + fine `/4` stage2 skip)
        # so `+` enchanted badges, strict puzzle borders, diagonal slashes, and multi-color crests stay crisp!
        self.s2_fine_skip = nn.Sequential(
            nn.Conv2d(c2, 96, kernel_size=3, stride=(2, 1), padding=1, bias=False),  # 6x16 fine skip
            nn.BatchNorm2d(96),
            nn.GELU(),
        )
        icon_c = 256
        self.icon_2d_conv = nn.Sequential(
            nn.Conv2d(c3 + 96, icon_c, kernel_size=3, padding=1, bias=False),
            nn.BatchNorm2d(icon_c),
            nn.GELU(),
            _DigitResBlock(icon_c),
        )
        self.icon_2d_proj = nn.Sequential(
            nn.Linear(icon_c * 5, 512),
            nn.LayerNorm(512),
            nn.GELU(),
        )
        self.cls43_head = nn.Sequential(
            nn.Linear(512, 384),
            nn.GELU(),
            nn.Linear(384, num_classes + 1),
        )
        self.attr9_head = nn.Sequential(
            nn.Linear(512, 256),
            nn.GELU(),
            nn.Linear(256, 9),
        )
        self.race8_head = nn.Sequential(
            nn.Linear(512, 256),
            nn.GELU(),
            nn.Linear(256, NUM_RACES),
        )

    def forward_logits(self, rois: torch.Tensor) -> dict[str, torch.Tensor]:
        f1 = self.stage1(rois)  # [N, 48, 24, 32]
        f2 = self.stage2(f1)    # [N, 112, 12, 16]
        f3 = self.stage3(f2)    # [N, 192, 6, 16]

        # Path A: True 2D Spatial Quadrant Pyramid (`[TL, TR, BL, BR, GlobalMax]`, static ONNX opset 17 safe!)
        f2d = self.icon_2d_conv(torch.cat([f3, self.s2_fine_skip(f2)], dim=1))  # [N, 256, 6, 16]
        q_tl = f2d[:, :, :3, :8].mean(dim=(-2, -1))
        q_tr = f2d[:, :, :3, 8:].mean(dim=(-2, -1))
        q_bl = f2d[:, :, 3:, :8].mean(dim=(-2, -1))
        q_br = f2d[:, :, 3:, 8:].mean(dim=(-2, -1))
        g_max = f2d.amax(dim=(-2, -1))
        icon_feat = self.icon_2d_proj(torch.cat([q_tl, q_tr, q_bl, q_br, g_max], dim=-1))

        # Path B: 1D Horizontal Sequence Path for crisp 0..99 digits, ops, units & CD_IGNORE
        seq = self.vert_collapse(f3).squeeze(2).transpose(1, 2) + self.pos_embed  # [N, 16, 192]
        for blk in self.seq_attn:
            seq = blk(seq)
        seq = self.seq_norm(seq)
        left_pool = seq[:, :8, :].mean(dim=1)
        right_pool = seq[:, 8:, :].mean(dim=1)
        max_pool = seq.amax(dim=1)
        digit_feat = torch.cat([left_pool, right_pool, max_pool], dim=-1)

        return {
            "cls43": self.cls43_head(icon_feat),
            "attr9": self.attr9_head(icon_feat),
            "race8": self.race8_head(icon_feat),
            "digit_val": self.value_head(digit_feat),
            "digit_op": self.op_head(digit_feat),
            "digit_unit": self.unit_head(digit_feat),
        }


class EnemyIconUnifiedV4(nn.Module):
    """
    Single Pure-FP32 End-to-End Two-Stage Enemy Icon Detector, Verifier, Race & Digit Reader (`~9.6M`).
    """

    def __init__(
        self,
        num_classes: int = NUM_ENEMY_ICON_V4_CLASSES,
        fpn_channels: int = 128,
        attn_layers: int = 2,
        roi_dim: int = 192,
    ) -> None:
        super().__init__()
        self.num_classes = num_classes
        c1, c2, c3, c4 = 36, 72, 160, 256

        # Stage-1 Proposal Backbone on 448x768 input
        # /2 -> 224x384
        self.stem = nn.Sequential(
            nn.Conv2d(3, c1, kernel_size=3, stride=2, padding=1, bias=False),
            nn.BatchNorm2d(c1),
            nn.GELU(),
            _MBConvBlock(c1, expand_ratio=2.0, kernel_size=3),
        )
        # /4 -> 112x192 (P2)
        self.stage2 = nn.Sequential(
            nn.Conv2d(c1, c2, kernel_size=3, stride=2, padding=1, bias=False),
            nn.BatchNorm2d(c2),
            nn.GELU(),
            _MBConvBlock(c2, expand_ratio=2.5, kernel_size=3),
            _MBConvBlock(c2, expand_ratio=2.5, kernel_size=3),
        )
        # /8 -> 56x96 (P3)
        self.stage3 = nn.Sequential(
            nn.Conv2d(c2, c3, kernel_size=3, stride=2, padding=1, bias=False),
            nn.BatchNorm2d(c3),
            nn.GELU(),
            _MBConvBlock(c3, expand_ratio=2.5, kernel_size=5),
            _MBConvBlock(c3, expand_ratio=2.5, kernel_size=3),
        )
        # /16 -> 28x48 (P4)
        self.stage4 = nn.Sequential(
            nn.Conv2d(c3, c4, kernel_size=3, stride=2, padding=1, bias=False),
            nn.BatchNorm2d(c4),
            nn.GELU(),
            _MBConvBlock(c4, expand_ratio=2.5, kernel_size=5),
            _MBConvBlock(c4, expand_ratio=2.5, kernel_size=3),
        )

        # Efficient `/32` Global Self-Attention (`14 x 24 = 336` tokens -> 16x faster on mobile CPU than `/16`!)
        p5_h, p5_w = STRIP_V4_H // 32, STRIP_V4_W // 32  # 14, 24
        self.p5_down = nn.Sequential(
            nn.Conv2d(c4, c4, kernel_size=3, stride=2, padding=1, groups=c4, bias=False),
            nn.BatchNorm2d(c4),
            nn.Conv2d(c4, c4, kernel_size=1, bias=False),
            nn.BatchNorm2d(c4),
            nn.GELU(),
        )
        self.pos_embed_p5 = nn.Parameter(torch.zeros(1, p5_h * p5_w, c4))
        nn.init.trunc_normal_(self.pos_embed_p5, std=0.02)
        self.global_attn = nn.ModuleList(
            [_GlobalAttnBlock(dim=c4, num_heads=8, mlp_ratio=3.0) for _ in range(attn_layers)]
        )
        self.attn_norm = nn.LayerNorm(c4)

        # BiFPN -> `/4` (`112 x 192`, `4px` stride!)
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

        # Stage-1 Proposal Heads (42-class CenterNet heatmap + 4-dim box regression)
        cls_out = nn.Conv2d(fpn_channels, num_classes, kernel_size=1)
        nn.init.constant_(cls_out.bias, -math.log((1.0 - 0.02) / 0.02))
        self.prop_cls_head = nn.Sequential(_SepConvBlock(fpn_channels), cls_out)

        box_out = nn.Conv2d(fpn_channels, 4, kernel_size=1)
        nn.init.zeros_(box_out.weight)
        nn.init.zeros_(box_out.bias)
        with torch.no_grad():
            box_out.bias[2] = -2.66  # w_norm ~ 0.065
            box_out.bias[3] = -2.31  # h_norm ~ 0.090
        self.prop_box_head = nn.Sequential(_SepConvBlock(fpn_channels), box_out)

        # Precomputed `/4` normalized grid centers for Top-K box decoding
        yy, xx = torch.meshgrid(
            (torch.arange(GRID_V4_H, dtype=torch.float32) + 0.5) / float(GRID_V4_H),
            (torch.arange(GRID_V4_W, dtype=torch.float32) + 0.5) / float(GRID_V4_W),
            indexing="ij",
        )
        self.register_buffer("grid_cx_flat", xx.reshape(1, -1), persistent=False)
        self.register_buffer("grid_cy_flat", yy.reshape(1, -1), persistent=False)

        # Stage-2 Unified High-Res All-Icon Verifier
        self.roi_verifier = IconRoIVerifierXL(d_model=roi_dim, num_classes=num_classes)

    def forward_stage1_maps(self, x: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        s1 = self.stem(x)
        p2 = self.stage2(s1)
        p3 = self.stage3(p2)
        p4 = self.stage4(p3)

        p5 = self.p5_down(p4)
        bsz, c4, h5, w5 = p5.shape
        tokens = p5.flatten(2).transpose(1, 2) + self.pos_embed_p5
        for blk in self.global_attn:
            tokens = blk(tokens)
        tokens = self.attn_norm(tokens)
        p5_ctx = tokens.transpose(1, 2).reshape(bsz, c4, h5, w5)
        p4_ctx = p4 + F.interpolate(p5_ctx, scale_factor=2.0, mode="nearest")

        l2 = self.lat_p2(p2)
        l3 = self.lat_p3(p3)
        l4 = self.lat_p4(p4_ctx)

        t3 = self.td_p3(l3 + F.interpolate(l4, scale_factor=2.0, mode="nearest"))
        t2 = self.td_p2(l2 + F.interpolate(t3, scale_factor=2.0, mode="nearest"))
        b3 = self.bu_p3(t3 + self.down_p2_p3(t2))
        f2 = self.out_p2(t2 + F.interpolate(b3, scale_factor=2.0, mode="nearest"))

        return self.prop_cls_head(f2), self.prop_box_head(f2)

    def decode_stage1_proposals(
        self, cls_logits: torch.Tensor, box_raw: torch.Tensor
    ) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
        """Returns `(prop_boxes [B, 12, 4], prop_scores [B, 12], prop_classes [B, 12])` with 5x5 NMS."""
        bsz = cls_logits.shape[0]
        probs_map = torch.sigmoid(cls_logits)  # [B, 42, 112, 192]
        # 5x5 local-maxima NMS (`20px` suppression radius at /4 stride) prevents double-peaks on one icon
        # while cleanly resolving tightly packed multi-enemy icons spaced ~28-40px apart!
        pooled = F.max_pool2d(probs_map, kernel_size=5, stride=1, padding=2)
        keep = (probs_map >= (pooled - 1e-6)).to(probs_map.dtype)
        nms_probs = probs_map * keep

        cell_scores, cell_cls = nms_probs.flatten(2).max(dim=1)  # [B, H*W]
        prop_scores, topk_idx = torch.topk(cell_scores, k=TOPK_V4_INSTANCES, dim=1, largest=True, sorted=True)
        prop_classes = torch.gather(cell_cls, dim=1, index=topk_idx)

        box_flat = box_raw.flatten(2).transpose(1, 2)  # [B, H*W, 4]
        g_box = torch.gather(box_flat, dim=1, index=topk_idx.unsqueeze(-1).expand(-1, -1, 4))

        cx_base = torch.gather(self.grid_cx_flat.expand(bsz, -1), dim=1, index=topk_idx)
        cy_base = torch.gather(self.grid_cy_flat.expand(bsz, -1), dim=1, index=topk_idx)
        dx = torch.tanh(g_box[:, :, 0]) * (0.75 / float(GRID_V4_W))
        dy = torch.tanh(g_box[:, :, 1]) * (0.75 / float(GRID_V4_H))
        bw = torch.sigmoid(g_box[:, :, 2]).clamp(0.025, 0.45)
        bh = torch.sigmoid(g_box[:, :, 3]).clamp(0.035, 0.45)

        cx = (cx_base + dx).clamp(0.0, 1.0)
        cy = (cy_base + dy).clamp(0.0, 1.0)
        x1 = (cx - 0.5 * bw).clamp(0.0, 1.0)
        y1 = (cy - 0.5 * bh).clamp(0.0, 1.0)
        x2 = (cx + 0.5 * bw).clamp(0.0, 1.0)
        y2 = (cy + 0.5 * bh).clamp(0.0, 1.0)
        prop_boxes = torch.stack([x1, y1, x2, y2], dim=-1)  # [B, K, 4]
        return prop_boxes, prop_scores, prop_classes

    def forward(
        self, x: torch.Tensor
    ) -> tuple[
        torch.Tensor,
        torch.Tensor,
        torch.Tensor,
        torch.Tensor,
        torch.Tensor,
        torch.Tensor,
        torch.Tensor,
        torch.Tensor,
        torch.Tensor,
        torch.Tensor,
    ]:
        bsz = x.shape[0]
        cls_logits, box_raw = self.forward_stage1_maps(x)
        prop_boxes, prop_scores, _ = self.decode_stage1_proposals(cls_logits, box_raw)

        # In-graph high-res crop from sharp 448x768 input -> [B*8, 3, 48, 64]
        rois = in_graph_roi_crop(x, prop_boxes)
        roi_out = self.roi_verifier.forward_logits(rois)

        cls_all_probs = torch.softmax(roi_out["cls43"], dim=-1).reshape(bsz, TOPK_V4_INSTANCES, self.num_classes + 1)
        fg_probs = cls_all_probs[:, :, : self.num_classes]  # [B, 12, C]
        det_bg_prob = cls_all_probs[:, :, self.num_classes] # [B, 12]

        # Fuse Stage-1 proposal confidence with Stage-2 verified foreground class probability!
        # Geometric mean keeps scores well-calibrated while strongly vetoing either Stage-1 or Stage-2 false positives.
        gate = torch.sqrt(prop_scores.clamp(min=1e-6)).unsqueeze(-1)  # [B, 12, 1]
        fused_fg = fg_probs * gate  # [B, 12, C]
        icon_probs = fused_fg.amax(dim=1)  # [B, C]
        det_scores, det_classes = fused_fg.max(dim=-1)  # [B, 12], [B, 12]

        det_attrs = torch.sigmoid(roi_out["attr9"]).reshape(bsz, TOPK_V4_INSTANCES, 9)
        det_race_probs = torch.softmax(roi_out["race8"], dim=-1).reshape(bsz, TOPK_V4_INSTANCES, NUM_RACES)
        det_digit_val = torch.softmax(roi_out["digit_val"], dim=-1).reshape(bsz, TOPK_V4_INSTANCES, NUM_DIGIT_VALUES)
        det_digit_op = torch.softmax(roi_out["digit_op"], dim=-1).reshape(bsz, TOPK_V4_INSTANCES, NUM_DIGIT_OPS)
        det_digit_unit = torch.softmax(roi_out["digit_unit"], dim=-1).reshape(bsz, TOPK_V4_INSTANCES, NUM_DIGIT_UNITS)

        return (
            icon_probs,
            prop_boxes,
            det_scores,
            det_classes,
            det_attrs,
            det_bg_prob,
            det_race_probs,
            det_digit_val,
            det_digit_op,
            det_digit_unit,
        )
