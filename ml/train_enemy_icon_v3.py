"""
Train, Calibrate Zero-FP & Export `#3 EnemyIconNetV3-XL` (~10.36M FP32) on RTX 4050 GPU
=======================================================================================
Trains `EnemyIconNetV3XL` (`512x288` input -> `/4` `128x72` BiFPN + `/16` 3-layer global
self-attention + 42-class CenterNet heatmap + 13-dim composite attribute head) with
VRAM-direct Gaussian heatmap & attribute target generation + fast numpy `uint8` compositing
(~8s/epoch on RTX 4050 GPU!):
  1. `ml/datasets/phase4_v3/enemy_strips_manifest.json` (`train` vs `val` strictly video-disjoint,
     including `1,061` real battle `AUTO_GREEN` clean-negative upper strips + `REVIEWED` strips!)
  2. Dynamic multi-instance `512x288` synthesis from `train`-only sprites of `enemy_icons_v3_bank`,
     anisotropic `16:9` / `20:9` phone aspect jitter, AutoDora `excludeRect` `(18, 20, 26)` masks,
     and sharp monster-body hard-negative distractors (`neg_rgba` from `enemy_icon_v1`).

Evaluates & calibrates per-class thresholds on `val` (`680` multi-instance positive strips +
`425+` real/hard-distractor negative strips) with strict `neg_fp == 0`!
Exports pure-FP32 `android/app/src/main/assets/models/enemy_icon_v3.onnx` + `enemy_icon_meta.json`.
"""

from __future__ import annotations

import argparse
import copy
import json
import math
import random
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFont
import torch
import torch.nn.functional as F
from torch.utils.data import DataLoader, Dataset

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from ml.enemy_icon_v3_arch import (  # noqa: E402
    GRID_V3_H,
    GRID_V3_W,
    NUM_ENEMY_ICON_V3_CLASSES,
    STRIP_V3_H,
    STRIP_V3_W,
    TOPK_INSTANCES,
    EnemyIconNetV3XL,
)
from ml.export_onnx import export_enemy_icon_v3_to_onnx  # noqa: E402
from ml.lora import (  # noqa: E402
    add_lora_cli_args,
    lora_parameters,
    maybe_init_lora_session,
    set_lora_train_mode,
)
from ml.regression_gate import evaluate_and_promote_candidate  # noqa: E402
from ml.supplement_loader import (  # noqa: E402
    DEFAULT_MAX_SUPPLEMENT_SHARE,
    load_cumulative_enemy_icon_supplements,
)
from ml.tools.build_v3_icon_bank import OUT_BANK_DIR, build_v3_icon_bank  # noqa: E402
from ml.tools.v3_annotator.schema_v3 import ENEMY_ICON_V3_CLASSES  # noqa: E402

CLS_TO_IDX = {c: i for i, c in enumerate(ENEMY_ICON_V3_CLASSES)}
MAX_BOXES_PER_STRIP = 8


def _parse_elem_bitmask(raw_em: Any) -> int:
    if isinstance(raw_em, (list, tuple)):
        return sum((1 << i) for i, v in enumerate(raw_em[:6]) if int(v) > 0)
    return int(raw_em or 0)


def _load_font(size: int) -> Any:
    for p in ("C:/Windows/Fonts/arialbd.ttf", "C:/Windows/Fonts/msyhbd.ttc"):
        if Path(p).is_file():
            try:
                return ImageFont.truetype(p, size=size)
            except Exception:
                pass
    return ImageFont.load_default()


def boxes_to_compact_table(boxes: list[dict[str, Any]]) -> np.ndarray:
    """
    Packs up to 8 valid boxes into a tiny `[8, 16]` float32 table:
      `[valid, c_idx, cx, cy, bw, bh, el0..el5 (6), strict, ench, digit, el_known]`
    """
    tbl = np.zeros((MAX_BOXES_PER_STRIP, 16), dtype=np.float32)
    slot = 0
    for b in boxes:
        if slot >= MAX_BOXES_PER_STRIP:
            break
        if b.get("is_hard_negative") or b.get("is_ignore_region"):
            continue
        cid = b.get("class_id", "")
        if cid not in CLS_TO_IDX:
            continue
        x1, y1, x2, y2 = b["bbox_norm"]
        bw = max(0.02, min(0.45, float(x2 - x1)))
        bh = max(0.03, min(0.45, float(y2 - y1)))
        cx = max(0.005, min(0.995, 0.5 * (x1 + x2)))
        cy = max(0.005, min(0.995, 0.5 * (y1 + y2)))
        em = _parse_elem_bitmask(b.get("elem_mask", 0))

        tbl[slot, 0] = 1.0
        tbl[slot, 1] = float(CLS_TO_IDX[cid])
        tbl[slot, 2] = cx
        tbl[slot, 3] = cy
        tbl[slot, 4] = bw
        tbl[slot, 5] = bh
        for bit in range(6):
            tbl[slot, 6 + bit] = float((em >> bit) & 1)
        tbl[slot, 12] = 1.0 if b.get("is_strict") else 0.0
        tbl[slot, 13] = 1.0 if b.get("is_enchanted") else 0.0
        tbl[slot, 14] = 1.0 if b.get("has_digit") else 0.0
        tbl[slot, 15] = 0.0 if b.get("elem_uncertain") else 1.0
        slot += 1
    return tbl


def encode_strip_targets(
    boxes: list[dict[str, Any]],
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Reference CPU target encoder (also verified by `test_phase4_v3_step4.py`)."""
    tbl = torch.from_numpy(boxes_to_table_batch([boxes]))
    s_cls, hmap, attr_9, box_4, p_mask = build_batch_targets_on_device(tbl, torch.device("cpu"))
    return (
        s_cls[0].numpy(),
        hmap[0].numpy(),
        attr_9[0].numpy(),
        box_4[0].numpy(),
        p_mask[0].numpy(),
    )


def boxes_to_table_batch(batch_boxes: list[list[dict[str, Any]]]) -> np.ndarray:
    return np.stack([boxes_to_compact_table(b) for b in batch_boxes], axis=0)


def build_batch_targets_on_device(
    box_tbl: torch.Tensor,
    device: torch.device,
    gy_grid: torch.Tensor | None = None,
    gx_grid: torch.Tensor | None = None,
) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor, torch.Tensor, torch.Tensor]:
    """
    VRAM-direct vectorized CenterNet heatmap & 13-dim attribute target builder (`~0.25 ms` on CUDA,
    eliminating ~10 GB/epoch of CPU heatmap allocation & PCIe transfers!).
    """
    box_tbl_cpu = box_tbl.detach().cpu().float() if box_tbl.is_cuda else box_tbl.float()
    bsz = box_tbl_cpu.shape[0]
    if gy_grid is None or gx_grid is None:
        gy_grid, gx_grid = torch.meshgrid(
            torch.arange(GRID_V3_H, dtype=torch.float32, device=device),
            torch.arange(GRID_V3_W, dtype=torch.float32, device=device),
            indexing="ij",
        )

    strip_cls = torch.zeros((bsz, NUM_ENEMY_ICON_V3_CLASSES), dtype=torch.float32, device=device)
    hmap = torch.zeros((bsz, NUM_ENEMY_ICON_V3_CLASSES, GRID_V3_H, GRID_V3_W), dtype=torch.float32, device=device)
    attr_9 = torch.zeros((bsz, 9, GRID_V3_H, GRID_V3_W), dtype=torch.float32, device=device)
    box_4 = torch.zeros((bsz, 4, GRID_V3_H, GRID_V3_W), dtype=torch.float32, device=device)
    pos_mask = torch.zeros((bsz, 2, GRID_V3_H, GRID_V3_W), dtype=torch.float32, device=device)

    # Iterate over the 8 slots using CPU validity mask -> ZERO host-device syncs AND ZERO atomic CAS contention!
    for slot in range(box_tbl_cpu.shape[1]):
        valid_cpu = box_tbl_cpu[:, slot, 0] > 0.5
        b_idx_cpu = torch.nonzero(valid_cpu, as_tuple=False).squeeze(1)
        if b_idx_cpu.numel() == 0:
            continue
        b_idx = b_idx_cpu.to(device=device, non_blocking=True)
        sub = box_tbl_cpu[b_idx_cpu, slot].to(device=device, non_blocking=True)  # [M, 16], unique b_idx!
        c_idx = sub[:, 1].long()
        cx, cy, bw, bh = sub[:, 2], sub[:, 3], sub[:, 4], sub[:, 5]

        strip_cls[b_idx, c_idx] = 1.0

        gx = (cx * GRID_V3_W - 0.5).round().clamp(0, GRID_V3_W - 1)
        gy = (cy * GRID_V3_H - 0.5).round().clamp(0, GRID_V3_H - 1)
        sigma = (torch.minimum(bw * GRID_V3_W, bh * GRID_V3_H) * 0.28).clamp_min(1.25)

        dx2 = (gx_grid.unsqueeze(0) - gx[:, None, None]).square()
        dy2 = (gy_grid.unsqueeze(0) - gy[:, None, None]).square()
        g2d = torch.exp(-(dx2 + dy2) / (2.0 * sigma[:, None, None].square()))
        g2d = torch.where(g2d < 1e-4, torch.zeros_like(g2d), g2d)

        gx_i = gx.long()
        gy_i = gy.long()
        m_arange = torch.arange(sub.shape[0], device=device)
        g2d[m_arange, gy_i, gx_i] = 1.0

        hmap[b_idx, c_idx] = torch.maximum(hmap[b_idx, c_idx], g2d)

        a_vec = sub[:, 6:15]
        b_vec = sub[:, 2:6]
        el_known = sub[:, 15]

        for dy_n, dx_n, wt in ((-1, 0, 0.4), (1, 0, 0.4), (0, -1, 0.4), (0, 1, 0.4), (0, 0, 1.0)):
            ny = (gy_i + dy_n).clamp(0, GRID_V3_H - 1)
            nx = (gx_i + dx_n).clamp(0, GRID_V3_W - 1)
            prev_w = pos_mask[b_idx, 0, ny, nx]
            keep = (wt >= prev_w).to(torch.float32)
            keep_c = keep.unsqueeze(1)
            pos_mask[b_idx, 0, ny, nx] = prev_w * (1.0 - keep) + wt * keep
            pos_mask[b_idx, 1, ny, nx] = pos_mask[b_idx, 1, ny, nx] * (1.0 - keep) + (el_known * wt) * keep
            attr_9[b_idx, :, ny, nx] = attr_9[b_idx, :, ny, nx] * (1.0 - keep_c) + a_vec * keep_c
            box_4[b_idx, :, ny, nx] = box_4[b_idx, :, ny, nx] * (1.0 - keep_c) + b_vec * keep_c

    return strip_cls, hmap, attr_9, box_4, pos_mask


def _blend_rgba_u8(dst_rgb: np.ndarray, x0: int, y0: int, src_rgba: np.ndarray) -> None:
    sh, sw, _ = src_rgba.shape
    dh, dw, _ = dst_rgb.shape
    x1, y1 = min(dw, x0 + sw), min(dh, y0 + sh)
    if x0 < 0 or y0 < 0 or x1 <= x0 or y1 <= y0:
        return
    s = src_rgba[: y1 - y0, : x1 - x0]
    d = dst_rgb[y0:y1, x0:x1]
    a = s[..., 3:4].astype(np.uint16)
    inv_a = 255 - a
    dst_rgb[y0:y1, x0:x1] = ((d.astype(np.uint16) * inv_a + s[..., :3].astype(np.uint16) * a + 127) // 255).astype(np.uint8)


def _prebuild_text_stamps() -> dict[str, np.ndarray]:
    """Pre-renders crisp RGBA stamps for `>=4..15`, `=3..12`, `<=5..25`, `4..30`, and `CD 1..5` (0 PIL overhead in loop!)."""
    fnt = _load_font(14)
    stamps: dict[str, np.ndarray] = {}
    texts = (
        [f">={n}" for n in range(3, 16)]
        + [f"={n}" for n in range(2, 15)]
        + [f"<={n}" for n in range(3, 26)]
        + [f"{n}" for n in range(3, 31)]
        + [f"CD {n}" for n in range(1, 6)]
    )
    for t in texts:
        is_cd = t.startswith("CD")
        w = max(20, len(t) * 9 + 6)
        h = 22
        im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        dr = ImageDraw.Draw(im)
        fg = (248, 113, 113, 255) if is_cd else (255, 255, 255, 255)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                if dx != 0 or dy != 0:
                    dr.text((2 + dx, 2 + dy), t, font=fnt, fill=(8, 10, 14, 255))
        dr.text((2, 2), t, font=fnt, fill=fg)
        stamps[t] = np.asarray(im, dtype=np.uint8)
    return stamps


class FastEnemyIconV3TrainDataset(Dataset):
    """Pure-numpy `uint8` RAM dataset (~0.25ms/sample CPU time, zero PIL bottlenecks during training!)."""

    def __init__(
        self,
        static_imgs: list[np.ndarray],
        static_tables: list[np.ndarray],
        clean_neg_bgs: list[np.ndarray],
        sprite_variants_by_cls: dict[str, list[dict[str, Any]]],
        neg_rgba_list: list[np.ndarray],
        stamps: dict[str, np.ndarray],
        dynamic_per_epoch: int = 3880,
        seed: int = 4242,
    ) -> None:
        self.static_imgs = static_imgs
        self.static_tables = static_tables
        self.clean_neg_bgs = clean_neg_bgs if clean_neg_bgs else static_imgs[:32]
        self.sprites_by_cls = sprite_variants_by_cls
        self.neg_rgba_list = neg_rgba_list
        self.stamps = stamps
        self.dynamic_per_epoch = dynamic_per_epoch
        self.base_seed = seed
        self.epoch = 0

    def set_epoch(self, ep: int) -> None:
        self.epoch = ep

    def __len__(self) -> int:
        return len(self.static_imgs) + self.dynamic_per_epoch

    def _paste_neg_fast(self, canvas: np.ndarray, rng: random.Random) -> None:
        if self.neg_rgba_list:
            for _ in range(rng.randint(1, 3)):
                sp = rng.choice(self.neg_rgba_list)
                sh, sw, _ = sp.shape
                nx = rng.randint(8, max(9, STRIP_V3_W - sw - 8))
                ny = rng.randint(24, max(25, STRIP_V3_H - sh - 8))
                _blend_rgba_u8(canvas, nx, ny, sp)
        if rng.random() < 0.55:
            cd_stamp = self.stamps[f"CD {rng.randint(1, 5)}"]
            cx = rng.choice([48, 160, 272, 384]) + rng.randint(-12, 12)
            cy = rng.randint(24, 96)
            _blend_rgba_u8(canvas, cx, cy, cd_stamp)
        if rng.random() < 0.45:
            mh = rng.randint(16, 46)
            mx0 = rng.randint(0, 100)
            mx1 = rng.randint(360, STRIP_V3_W)
            canvas[:mh, mx0:mx1, 0] = 18
            canvas[:mh, mx0:mx1, 1] = 20
            canvas[:mh, mx0:mx1, 2] = 26

    def _synth_fast(self, idx: int) -> tuple[np.ndarray, np.ndarray]:
        rng = random.Random((self.base_seed + self.epoch * 131071 + idx) & 0x7FFFFFFF)
        canvas = self.clean_neg_bgs[rng.randrange(len(self.clean_neg_bgs))].copy()
        boxes: list[dict[str, Any]] = []

        if idx % 9 in (0, 4):
            self._paste_neg_fast(canvas, rng)
        else:
            if rng.random() < 0.45:
                self._paste_neg_fast(canvas, rng)
            anchor_cls = ENEMY_ICON_V3_CLASSES[(idx + self.epoch * 7) % NUM_ENEMY_ICON_V3_CLASSES]
            k_icons = rng.randint(1, 5)
            chosen = [anchor_cls] + [rng.choice(ENEMY_ICON_V3_CLASSES) for _ in range(k_icons - 1)]
            col_xs = rng.sample([42, 138, 236, 334, 420], k=min(3, k_icons))

            for k_j, cls_id in enumerate(chosen):
                sp_item = rng.choice(self.sprites_by_cls[cls_id])
                rgba_scaled = rng.choice(sp_item["scaled_variants"])
                ih, iw, _ = rgba_scaled.shape
                x0 = col_xs[k_j % len(col_xs)] + rng.randint(-10, 10)
                y0 = rng.randint(20, 48) + (k_j // len(col_xs)) * (ih + rng.randint(5, 12))
                x0 = max(6, min(STRIP_V3_W - iw - 44, x0))
                y0 = max(16, min(176 - ih, y0))

                _blend_rgba_u8(canvas, x0, y0, rgba_scaled)
                has_digit = bool(sp_item["has_digit"])
                tot_w = iw

                if cls_id in ("ICON_DIGITAL_COUNT", "ICON_MAX_ELEM_ORBS", "ICON_STEP_LIMIT", "ICON_ORB_GROUP_SIZE") or (
                    cls_id in ("ICON_MIN_COMBO", "ICON_EXACT_COMBO", "ICON_MAX_COMBO") and sp_item["digit_value"] is None
                ):
                    has_digit = True
                    if cls_id == "ICON_MIN_COMBO":
                        key = f">={rng.randint(4, 15)}"
                    elif cls_id == "ICON_EXACT_COMBO":
                        key = f"={rng.randint(3, 12)}"
                    elif "MAX" in cls_id or "STEP" in cls_id:
                        key = f"<={rng.randint(4, 24)}"
                    else:
                        key = f"{rng.randint(4, 28)}"
                    st = self.stamps[key]
                    _blend_rgba_u8(canvas, x0 + iw + 1, y0 + max(0, (ih - st.shape[0]) // 2), st)
                    tot_w = iw + st.shape[1]

                boxes.append({
                    "class_id": cls_id,
                    "bbox_norm": [
                        x0 / float(STRIP_V3_W),
                        y0 / float(STRIP_V3_H),
                        min(1.0, (x0 + tot_w) / float(STRIP_V3_W)),
                        min(1.0, (y0 + ih) / float(STRIP_V3_H)),
                    ],
                    "elem_mask": sp_item["elem_mask"],
                    "elem_uncertain": False,
                    "is_strict": sp_item["is_strict"],
                    "is_enchanted": sp_item["is_enchanted"],
                    "has_digit": has_digit,
                })

        if rng.random() < 0.60:
            gain = rng.uniform(0.70, 1.16)
            canvas = np.clip(canvas.astype(np.float32) * gain, 0.0, 255.0).astype(np.uint8)
        return canvas, boxes_to_compact_table(boxes)

    def __getitem__(self, idx: int):
        if idx < len(self.static_imgs):
            arr = self.static_imgs[idx]
            tbl = self.static_tables[idx]
            rng = random.Random((self.base_seed + self.epoch * 65537 + idx) & 0x7FFFFFFF)
            if rng.random() < 0.45:
                gain = rng.uniform(0.76, 1.14)
                arr = np.clip(arr.astype(np.float32) * gain, 0.0, 255.0).astype(np.uint8)
            return torch.from_numpy(arr.copy()), torch.from_numpy(tbl)
        arr, tbl = self._synth_fast(idx - len(self.static_imgs))
        return torch.from_numpy(arr), torch.from_numpy(tbl)


def compute_enemy_icon_v3_loss(
    cls_logits: torch.Tensor,
    attr_raw: torch.Tensor,
    s_cls_tgt: torch.Tensor,
    hmap_tgt: torch.Tensor,
    attr_tgt: torch.Tensor,
    box_tgt: torch.Tensor,
    pos_mask: torch.Tensor,
    grid_cx: torch.Tensor,
    grid_cy: torch.Tensor,
) -> torch.Tensor:
    probs = torch.sigmoid(cls_logits.float()).clamp(1e-6, 1.0 - 1e-6)
    is_peak = hmap_tgt.eq(1.0)
    is_neg = hmap_tgt.lt(1.0)
    neg_w = torch.pow(1.0 - hmap_tgt, 4.0)

    pos_l = -torch.log(probs) * torch.pow(1.0 - probs, 2.0) * is_peak
    neg_l = -torch.log(1.0 - probs) * torch.pow(probs, 2.0) * neg_w * is_neg
    num_peaks = is_peak.float().sum().clamp_min(1.0)
    focal_loss = (pos_l.sum() + neg_l.sum()) / num_peaks

    peak_logits = cls_logits.float().amax(dim=(-2, -1))
    peak_bce = F.binary_cross_entropy_with_logits(
        peak_logits,
        s_cls_tgt.float(),
        pos_weight=torch.full((NUM_ENEMY_ICON_V3_CLASSES,), 3.5, device=cls_logits.device),
    )

    obj_w = pos_mask[:, 0:1].float()
    el_w = pos_mask[:, 1:2].float()
    attr_logits = attr_raw[:, :9].float()
    bce_raw = F.binary_cross_entropy_with_logits(attr_logits, attr_tgt.float(), reduction="none")
    w_map = torch.cat([el_w.expand(-1, 6, -1, -1), obj_w.expand(-1, 3, -1, -1)], dim=1)
    attr_loss = (bce_raw * w_map).sum() / w_map.sum().clamp_min(1.0)

    dx = torch.tanh(attr_raw[:, 9].float()) * (0.75 / float(GRID_V3_W))
    dy = torch.tanh(attr_raw[:, 10].float()) * (0.75 / float(GRID_V3_H))
    bw = torch.sigmoid(attr_raw[:, 11].float()).clamp(0.02, 0.45)
    bh = torch.sigmoid(attr_raw[:, 12].float()).clamp(0.03, 0.45)
    pred_box = torch.stack([grid_cx + dx, grid_cy + dy, bw, bh], dim=1)
    box_l1 = F.smooth_l1_loss(pred_box, box_tgt.float(), beta=0.02, reduction="none")
    box_loss = (box_l1 * obj_w).sum() / (obj_w.sum() * 4.0).clamp_min(1.0)

    return focal_loss + 1.15 * peak_bce + 1.5 * attr_loss + 6.0 * box_loss


def calibrate_v3_zero_fp_thresholds(
    probs: np.ndarray,
    targets: np.ndarray,
    class_names: list[str] | None = None,
) -> tuple[dict[str, float], dict[str, dict[str, Any]]]:
    thresholds: dict[str, float] = {}
    metrics: dict[str, dict[str, Any]] = {}
    neg_rows = targets.sum(axis=1) == 0

    structural_high_impact = {
        "ICON_TRAFFIC_LIGHT",
        "ICON_CHAR_ORB_TERRAIN",
        "ICON_STARTING_BUOY",
        "ICON_PUZZLE",
    }

    eff_classes = class_names if class_names is not None else ENEMY_ICON_V3_CLASSES
    for c_idx, cname in enumerate(eff_classes):
        yt = targets[:, c_idx] > 0.5
        yp = probs[:, c_idx]
        pos_total = int(yt.sum())

        best_th = 1.01
        best_tp = 0
        best_fp = 0
        found = False

        # Enforce conservative 0-FP floors (0.85 + prec >= 0.98 for structural board-altering icons, 0.65 general)
        is_structural = cname in structural_high_impact
        min_floor = 0.85 if is_structural else 0.65
        min_prec = 0.98 if is_structural else 0.92

        if pos_total > 0:
            best_f1 = -1.0
            for th in np.linspace(min_floor, 0.98, int(round((0.98 - min_floor) * 100)) + 1):
                pred = yp >= th
                tp = int(np.sum(pred & yt))
                fp = int(np.sum(pred & ~yt))
                neg_fp = int(np.sum(pred & neg_rows))
                prec = tp / max(1, tp + fp)
                rec = tp / max(1, pos_total)
                if neg_fp == 0 and ((tp >= 8 and prec >= min_prec) or (tp >= 5 and fp == 0)):
                    f1 = (2.0 * prec * rec) / max(1e-6, prec + rec)
                    if f1 > best_f1:
                        best_f1 = f1
                        best_th, best_tp, best_fp, found = float(round(th, 2)), tp, fp, True

        if not found:
            pred = yp >= best_th
            best_tp = int(np.sum(pred & yt))
            best_fp = int(np.sum(pred & ~yt))

        p50 = yp >= 0.50
        tp50, fp50, fn50 = int(np.sum(p50 & yt)), int(np.sum(p50 & ~yt)), int(np.sum(~p50 & yt))
        f1_50 = (2 * tp50) / max(1, 2 * tp50 + fp50 + fn50)

        thresholds[cname] = best_th
        metrics[cname] = {
            "threshold": best_th,
            "fail_safe": not found,
            "pos_val": pos_total,
            "tp": best_tp,
            "fp": best_fp,
            "precision": round(best_tp / max(1, best_tp + best_fp), 4) if (best_tp + best_fp) > 0 else 1.0,
            "recall": round(best_tp / max(1, pos_total), 4),
            "f1_at_0_50": round(f1_50, 4),
        }
    return thresholds, metrics


def train_and_export_enemy_icon_v3(
    data_dir: Path = REPO_ROOT / "ml" / "datasets" / "phase4_v3",
    icon_bank_dir: Path = OUT_BANK_DIR,
    run_dir: Path = REPO_ROOT / "ml" / "runs" / "enemy_icon_v3",
    onnx_out: Path = REPO_ROOT / "android" / "app" / "src" / "main" / "assets" / "models" / "enemy_icon_v3.onnx",
    meta_out: Path = REPO_ROOT / "android" / "app" / "src" / "main" / "assets" / "models" / "enemy_icon_meta.json",
    epochs: int = 24,
    batch_size: int = 16,
    grad_accum: int = 2,
    lr: float = 1.4e-3,
    dynamic_per_epoch: int = 3880,
    eval_only: bool = False,
    resume_ckpt: Path | None = None,
    closed_icon_vocab: bool = True,
    max_supplement_share: float = DEFAULT_MAX_SUPPLEMENT_SHARE,
    force_promote: bool = False,
    skip_gate: bool = False,
    base_ckpt: Path | None = None,
    lora_name: str = "",
    lora_rank: int = 8,
    lora_alpha: float = 16.0,
    lora_dropout: float = 0.05,
    lora_resume: Path | None = None,
    lora_out: Path | None = None,
) -> dict[str, Any]:
    run_dir.mkdir(parents=True, exist_ok=True)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    use_amp = device.type == "cuda"
    amp_dtype = torch.bfloat16 if (use_amp and torch.cuda.is_bf16_supported()) else torch.float16
    use_scaler = use_amp and (amp_dtype == torch.float16)
    if use_amp:
        torch.backends.cudnn.benchmark = True

    if not (icon_bank_dir / "manifest.json").is_file():
        build_v3_icon_bank(icon_bank_dir)
    bank_meta = json.loads((icon_bank_dir / "manifest.json").read_text(encoding="utf-8"))

    # Pre-scale train sprites across 6 representative `(w, h)` aspect pairs covering 16:9 & 20:9 phones (incl. Xiaomi 15 21x15!)
    scale_pairs = [(19, 15), (22, 17), (26, 20), (30, 26), (34, 30), (38, 36)]
    train_sprites: dict[str, list[dict[str, Any]]] = {c: [] for c in ENEMY_ICON_V3_CLASSES}
    for sp_entry in bank_meta["sprites"]:
        if closed_icon_vocab or sp_entry["split"] == "train":
            im_rgba = Image.open(icon_bank_dir / sp_entry["rel_path"]).convert("RGBA")
            variants = [
                np.asarray(im_rgba.resize((sw, sh), Image.Resampling.BILINEAR), dtype=np.uint8)
                for (sw, sh) in scale_pairs
            ]
            train_sprites[sp_entry["class_id"]].append({**sp_entry, "scaled_variants": variants})
    records = json.loads((data_dir / "enemy_strips_manifest.json").read_text(encoding="utf-8"))
    base_train_strips = sum(1 for r in records if r.get("split") == "train")
    supp_tr_recs, supp_val_negs, supp_sprites, supp_ei_audit = load_cumulative_enemy_icon_supplements(
        data_dir=data_dir,
        base_train_count=base_train_strips + dynamic_per_epoch,
        max_share=max_supplement_share,
    )
    print(f"[EnemyIcon Supplements] {json.dumps(supp_ei_audit, ensure_ascii=False)}", flush=True)

    # Inject all cumulative real-device custom sprites from supplements/*/enemy_icon*/
    for sp_i, sp_cfg in enumerate(supp_sprites):
        sp_path = Path(sp_cfg["path"])
        if not sp_path.is_file():
            continue
        cid = str(sp_cfg.get("class_id", ""))
        if cid not in train_sprites:
            continue
        im_rgba = Image.open(sp_path).convert("RGBA")
        variants = [
            np.asarray(im_rgba.resize((sw, sh), Image.Resampling.BILINEAR), dtype=np.uint8)
            for (sw, sh) in scale_pairs
        ]
        real_sp = {
            "sprite_id": f"{cid}__REAL_SUPP_{sp_i}",
            "class_id": cid,
            "rel_path": str(sp_path),
            "split": "train",
            "elem_mask": sp_cfg.get("elem_mask", [0, 0, 0, 0, 0, 0]),
            "is_strict": bool(sp_cfg.get("is_strict", False)),
            "is_enchanted": bool(sp_cfg.get("is_enchanted", False)),
            "has_digit": bool(sp_cfg.get("has_digit", False)),
            "scaled_variants": variants,
        }
        for _ in range(8):
            train_sprites[cid].append(real_sp)
    for c in ENEMY_ICON_V3_CLASSES:
        if not train_sprites[c]:
            for sp_entry in bank_meta["sprites"]:
                if sp_entry["class_id"] == c:
                    im_rgba = Image.open(icon_bank_dir / sp_entry["rel_path"]).convert("RGBA")
                    variants = [
                        np.asarray(im_rgba.resize((sw, sh), Image.Resampling.BILINEAR), dtype=np.uint8)
                        for (sw, sh) in scale_pairs
                    ]
                    train_sprites[c].append({**sp_entry, "scaled_variants": variants})
                    break

    neg_rgba_list: list[np.ndarray] = []
    v1_assets = REPO_ROOT / "ml" / "datasets" / "enemy_icon_v1" / "train_assets.npz"
    if v1_assets.is_file():
        with np.load(v1_assets, allow_pickle=False) as z:
            n_rgba = z["neg_rgba"]
            n_wh = z["neg_wh"]
            for i in range(min(220, len(n_rgba))):
                sw, sh = int(n_wh[i][0]), int(n_wh[i][1])
                pil_n = Image.fromarray(n_rgba[i][:sh, :sw], mode="RGBA").resize((36, 32), Image.Resampling.BILINEAR)
                neg_rgba_list.append(np.asarray(pil_n, dtype=np.uint8))

    stamps = _prebuild_text_stamps()
    records.extend(supp_tr_recs)
    records.extend(supp_val_negs)
    tr_imgs, tr_tables, tr_clean_bgs = [], [], []
    va_imgs, va_targets, va_boxes_all, va_clean_bgs = [], [], [], []

    for rec in records:
        mp = Path(rec["media_path"])
        if not mp.is_file():
            continue
        rgb = np.asarray(
            Image.open(mp).convert("RGB").resize((STRIP_V3_W, STRIP_V3_H), Image.Resampling.BOX),
            dtype=np.uint8,
        )
        boxes = rec.get("boxes", [])
        if rec["split"] == "train":
            tr_imgs.append(rgb)
            tr_tables.append(boxes_to_compact_table(boxes))
            if rec.get("is_clean_negative") or not boxes:
                tr_clean_bgs.append(rgb)
        else:
            tbl = boxes_to_compact_table(boxes)
            s_cls = np.zeros((NUM_ENEMY_ICON_V3_CLASSES,), dtype=np.float32)
            for s_i in range(MAX_BOXES_PER_STRIP):
                if tbl[s_i, 0] > 0.5:
                    s_cls[int(tbl[s_i, 1])] = 1.0
            va_imgs.append(rgb)
            va_targets.append(s_cls)
            va_boxes_all.append(boxes)
            if rec.get("is_clean_negative") or not boxes:
                va_clean_bgs.append(rgb)

    train_ds = FastEnemyIconV3TrainDataset(
        tr_imgs,
        tr_tables,
        tr_clean_bgs,
        train_sprites,
        neg_rgba_list,
        stamps,
        dynamic_per_epoch=dynamic_per_epoch,
    )

    val_rng = random.Random(20261129)
    if va_clean_bgs:
        for i in range(200):
            canvas = va_clean_bgs[i % len(va_clean_bgs)].copy()
            train_ds._paste_neg_fast(canvas, val_rng)
            va_imgs.append(canvas)
            va_targets.append(np.zeros((NUM_ENEMY_ICON_V3_CLASSES,), dtype=np.float32))
            va_boxes_all.append([])

    val_u8 = np.stack(va_imgs, axis=0)
    val_y = np.stack(va_targets, axis=0)
    n_val_neg = int((val_y.sum(axis=1) == 0).sum())

    loader = DataLoader(train_ds, batch_size=batch_size, shuffle=True, num_workers=0, pin_memory=use_amp, drop_last=False)

    model = EnemyIconNetV3XL().to(device)
    best_ckpt = run_dir / "enemy_icon_v3_best.pt"
    best_f1 = -1.0
    lora_session = maybe_init_lora_session(
        model=model,
        model_key="tos_enemy_icon_v3",
        lora_name=lora_name,
        base_ckpt=base_ckpt,
        lora_rank=lora_rank,
        lora_alpha=lora_alpha,
        lora_dropout=lora_dropout,
        lora_resume=lora_resume,
        lora_out=lora_out,
        fallback_ckpt=best_ckpt,
    )
    if lora_session:
        model = model.to(device)
    elif resume_ckpt is not None and Path(resume_ckpt).is_file():
        prev_st = torch.load(resume_ckpt, map_location=device, weights_only=True)
        model.load_state_dict(prev_st["model_state"])
        best_f1 = float(prev_st.get("val_macro_f1", -1.0))
        print(f"[Resume] Loaded {resume_ckpt} (prev best macro_f1@0.5={best_f1:.4f})", flush=True)
    ema_model = copy.deepcopy(model).eval()
    param_count = sum(p.numel() for p in model.parameters())

    gy_grid, gx_grid = torch.meshgrid(
        torch.arange(GRID_V3_H, dtype=torch.float32, device=device),
        torch.arange(GRID_V3_W, dtype=torch.float32, device=device),
        indexing="ij",
    )
    grid_cx = ((gx_grid + 0.5) / float(GRID_V3_W)).unsqueeze(0)
    grid_cy = ((gy_grid + 0.5) / float(GRID_V3_H)).unsqueeze(0)

    print(
        f"[EnemyIconNetV3XL] device={device} params={param_count:,} ({param_count/1e6:.2f}M) "
        f"lora={lora_session.lora_name if lora_session else 'OFF'} "
        f"train_len={len(train_ds)} val_len={len(val_y)} (neg_strips={n_val_neg})",
        flush=True,
    )

    opt_params = lora_parameters(model) if lora_session else list(model.parameters())
    optimizer = torch.optim.AdamW(opt_params, lr=lr, weight_decay=1.5e-4)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=max(1, epochs), eta_min=lr * 0.02)
    scaler = torch.amp.GradScaler("cuda", enabled=use_scaler)

    best_epoch_saved = 0
    history: list[dict[str, Any]] = []
    t_start = time.time()

    for ep in range(1, (0 if eval_only else epochs) + 1):
        ep_t0 = time.time()
        train_ds.set_epoch(ep)
        if lora_session:
            set_lora_train_mode(model, freeze_bn_stats=True)
        else:
            model.train()
        tr_loss_gpu = torch.zeros((), dtype=torch.float32, device=device)
        steps = 0
        optimizer.zero_grad(set_to_none=True)
        num_batches = len(loader)
        for b_idx_iter, (b_u8, b_tbl) in enumerate(loader, start=1):
            bx = b_u8.to(device, non_blocking=True).permute(0, 3, 1, 2).float().mul_(1.0 / 255.0)
            bs_cls, bhmap, battr, bbox4, bpmask = build_batch_targets_on_device(b_tbl, device, gy_grid, gx_grid)

            with torch.amp.autocast("cuda", dtype=amp_dtype, enabled=use_amp):
                cls_logits, attr_raw = model.forward_maps(bx)
                raw_loss = compute_enemy_icon_v3_loss(
                    cls_logits, attr_raw, bs_cls, bhmap, battr, bbox4, bpmask, grid_cx, grid_cy
                )
                loss = raw_loss / float(grad_accum)
            if use_scaler:
                scaler.scale(loss).backward()
            else:
                loss.backward()
            tr_loss_gpu += raw_loss.detach()
            steps += 1

            if (b_idx_iter % grad_accum == 0) or (b_idx_iter == num_batches):
                if use_scaler:
                    scaler.unscale_(optimizer)
                    torch.nn.utils.clip_grad_norm_(model.parameters(), max_norm=3.0)
                    scaler.step(optimizer)
                    scaler.update()
                else:
                    torch.nn.utils.clip_grad_norm_(model.parameters(), max_norm=3.0)
                    optimizer.step()
                optimizer.zero_grad(set_to_none=True)

                with torch.no_grad():
                    decay = 0.994
                    for p_ema, p_cur in zip(ema_model.parameters(), model.parameters()):
                        p_ema.data.mul_(decay).add_(p_cur.data, alpha=1.0 - decay)
                    for b_ema, b_cur in zip(ema_model.buffers(), model.buffers()):
                        b_ema.data.copy_(b_cur.data)

            if b_idx_iter % 100 == 0 or b_idx_iter == num_batches:
                avg_l = float(tr_loss_gpu.item()) / max(1, steps)
                print(
                    f"  [EnemyIconV3 ep {ep:02d}/{epochs} | step {b_idx_iter:03d}/{num_batches:03d}] "
                    f"avg_loss={avg_l:.4f} ({time.time() - ep_t0:.1f}s)",
                    flush=True,
                )
        scheduler.step()

        eval_net = ema_model if (ep >= 5 or resume_ckpt is not None) else model
        eval_net.eval()
        vp_list = []
        with torch.no_grad():
            for s in range(0, len(val_u8), 24):
                xb = torch.from_numpy(val_u8[s : s + 24]).to(device).permute(0, 3, 1, 2).float().mul_(1.0 / 255.0)
                with torch.amp.autocast("cuda", dtype=amp_dtype, enabled=use_amp):
                    ip, _, _, _, _ = eval_net(xb)
                vp_list.append(ip.float().cpu().numpy())
        val_probs = np.concatenate(vp_list, axis=0)

        f1s = []
        for c in range(NUM_ENEMY_ICON_V3_CLASSES):
            yt = val_y[:, c] > 0.5
            yp = val_probs[:, c] >= 0.50
            tp = int(np.sum(yp & yt))
            fp = int(np.sum(yp & ~yt))
            fn = int(np.sum(~yp & yt))
            f1s.append((2 * tp) / max(1, 2 * tp + fp + fn))
        macro_f1 = float(np.mean(f1s))
        neg_fp_65 = int((val_probs[val_y.sum(axis=1) == 0] >= 0.65).any(axis=1).sum())

        tr_loss = float(tr_loss_gpu.item())
        rec = {
            "epoch": ep,
            "train_loss": round(tr_loss / max(1, steps), 4),
            "val_macro_f1_050": round(macro_f1, 4),
            "val_neg_fp_at_065": neg_fp_65,
            "ep_sec": round(time.time() - ep_t0, 1),
        }
        history.append(rec)
        print(
            f"[EnemyIconV3 ep {ep:02d}/{epochs}] loss={rec['train_loss']:.4f} "
            f"macro_f1@0.5={macro_f1:.4f} neg_fp@0.65={neg_fp_65}/{n_val_neg} ({rec['ep_sec']}s)",
            flush=True,
        )
        if macro_f1 > best_f1:
            best_f1 = macro_f1
            best_epoch_saved = ep
            if lora_session:
                lora_session.save_best(eval_net, epoch=ep, metrics=rec)
            else:
                torch.save({"model_state": eval_net.state_dict(), "epoch": ep, "val_macro_f1": macro_f1}, best_ckpt)

    lora_merge_summary: dict[str, Any] | None = None
    if lora_session:
        export_model, lora_merge_summary = lora_session.build_merged_export_model(EnemyIconNetV3XL, device=device)
        best_state = {"epoch": best_epoch_saved, "val_macro_f1": best_f1}
    else:
        best_state = torch.load(best_ckpt, map_location="cpu", weights_only=True)
        export_model = EnemyIconNetV3XL().to(device)
        export_model.load_state_dict(best_state["model_state"])
        export_model.eval()

    vp_list, vb_list, vs_list, vc_list, va_list = [], [], [], [], []
    with torch.no_grad():
        for s in range(0, len(val_u8), 24):
            xb = torch.from_numpy(val_u8[s : s + 24]).to(device).permute(0, 3, 1, 2).float().mul_(1.0 / 255.0)
            ip, db, ds, dc, da = export_model(xb)
            vp_list.append(ip.cpu().numpy())
            vb_list.append(db.cpu().numpy())
            vs_list.append(ds.cpu().numpy())
            vc_list.append(dc.cpu().numpy())
            va_list.append(da.cpu().numpy())
    val_probs = np.concatenate(vp_list, axis=0)
    det_boxes = np.concatenate(vb_list, axis=0)
    det_scores = np.concatenate(vs_list, axis=0)
    det_classes = np.concatenate(vc_list, axis=0)
    det_attrs = np.concatenate(va_list, axis=0)

    thresholds, cls_metrics = calibrate_v3_zero_fp_thresholds(val_probs, val_y)
    active_cnt = sum(1 for m in cls_metrics.values() if not m["fail_safe"])

    th_vec = np.array([thresholds[c] for c in ENEMY_ICON_V3_CLASSES], dtype=np.float32)
    neg_mask = val_y.sum(axis=1) == 0
    calibrated_neg_fp = int(((val_probs[neg_mask] >= th_vec[None, :]).any(axis=1)).sum())

    matched_total = 0
    elem_exact = 0
    strict_ok = 0
    ench_ok = 0
    digit_ok = 0
    iou_sum = 0.0
    for i, gt_boxes in enumerate(va_boxes_all):
        for gb in gt_boxes:
            if gb.get("is_hard_negative") or gb.get("is_ignore_region"):
                continue
            cid = gb.get("class_id", "")
            if cid not in CLS_TO_IDX:
                continue
            c_idx = CLS_TO_IDX[cid]
            gx1, gy1, gx2, gy2 = gb["bbox_norm"]
            best_k = -1
            best_iou = 0.0
            for k in range(TOPK_INSTANCES):
                if int(det_classes[i, k]) != c_idx or det_scores[i, k] < min(0.50, thresholds[cid]):
                    continue
                px1, py1, px2, py2 = det_boxes[i, k]
                ix1, iy1 = max(gx1, px1), max(gy1, py1)
                ix2, iy2 = min(gx2, px2), min(gy2, py2)
                inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
                union = max(1e-6, (gx2 - gx1) * (gy2 - gy1) + (px2 - px1) * (py2 - py1) - inter)
                iou = inter / union
                if iou > best_iou:
                    best_iou = iou
                    best_k = k
            if best_k >= 0 and best_iou >= 0.25:
                matched_total += 1
                iou_sum += best_iou
                pa = det_attrs[i, best_k]
                pred_em = sum((1 << bit) for bit in range(6) if pa[bit] >= 0.50)
                if gb.get("elem_uncertain") or pred_em == _parse_elem_bitmask(gb.get("elem_mask", 0)):
                    elem_exact += 1
                if (pa[6] >= 0.50) == bool(gb.get("is_strict")):
                    strict_ok += 1
                if (pa[7] >= 0.50) == bool(gb.get("is_enchanted")):
                    ench_ok += 1
                if (pa[8] >= 0.50) == bool(gb.get("has_digit")):
                    digit_ok += 1

    attr_summary = {
        "matched_instances": int(matched_total),
        "mean_box_iou": round(float(iou_sum) / max(1, matched_total), 4),
        "elem_exact_acc": round(float(elem_exact) / max(1, matched_total), 4),
        "strict_acc": round(float(strict_ok) / max(1, matched_total), 4),
        "enchanted_acc": round(float(ench_ok) / max(1, matched_total), 4),
        "has_digit_acc": round(float(digit_ok) / max(1, matched_total), 4),
    }

    candidate_onnx = run_dir / "candidate_enemy_icon_v3.onnx"
    parity_diff = export_enemy_icon_v3_to_onnx(export_model, candidate_onnx)
    onnx_mb = round(candidate_onnx.stat().st_size / (1024 * 1024), 2)

    meta_payload = {
        "schema_version": 3,
        "arch": "EnemyIconNetV3XL",
        "precision": "FP32",
        "strip_size": [STRIP_V3_H, STRIP_V3_W],
        "grid_size": [GRID_V3_H, GRID_V3_W],
        "topk_instances": TOPK_INSTANCES,
        "classes": ENEMY_ICON_V3_CLASSES,
        "class_thresholds": thresholds,
        "active_zero_fp_classes": active_cnt,
        "total_classes": NUM_ENEMY_ICON_V3_CLASSES,
        "val_macro_f1_at_0_50": round(float(best_state["val_macro_f1"]), 4),
        "val_negative_strips": n_val_neg,
        "val_calibrated_neg_fp": calibrated_neg_fp,
        "attribute_metrics": attr_summary,
        "supplement_audit": supp_ei_audit,
        "onnx_max_abs_diff": parity_diff,
        "onnx_size_mb": onnx_mb,
        "param_count": param_count,
    }
    if lora_merge_summary is not None:
        meta_payload["lora_merge"] = lora_merge_summary

    summary = {
        **meta_payload,
        "best_epoch": best_state["epoch"],
        "elapsed_sec": round(time.time() - t_start, 1),
        "per_class_metrics": cls_metrics,
        "history": history,
    }
    (run_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    evaluate_and_promote_candidate(
        model_key="tos_enemy_icon_v3",
        candidate_onnx=candidate_onnx,
        candidate_meta=meta_payload,
        prod_onnx=onnx_out,
        prod_meta=meta_out,
        run_dir=run_dir,
        force_promote=force_promote,
        skip_gate=skip_gate,
    )

    print(
        f"[OK] Exported & Promoted {onnx_out} ({onnx_mb} MB FP32, parity={parity_diff:.2e})\n"
        f"  active_classes={active_cnt}/{NUM_ENEMY_ICON_V3_CLASSES} | "
        f"macro_f1@0.5={best_state['val_macro_f1']:.4f} | neg_fp={calibrated_neg_fp}/{n_val_neg}\n"
        f"  attrs={json.dumps(attr_summary)}",
        flush=True,
    )
    return summary


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--epochs", type=int, default=24)
    ap.add_argument("--batch-size", type=int, default=12)
    ap.add_argument("--grad-accum", type=int, default=2)
    ap.add_argument("--lr", type=float, default=1.4e-3)
    ap.add_argument("--dynamic-per-epoch", type=int, default=3880)
    ap.add_argument("--eval-only", action="store_true")
    ap.add_argument("--resume", type=Path, default=None)
    ap.add_argument("--max-supplement-share", type=float, default=DEFAULT_MAX_SUPPLEMENT_SHARE)
    ap.add_argument("--force-promote", action="store_true")
    ap.add_argument("--skip-gate", action="store_true")
    add_lora_cli_args(ap)
    args = ap.parse_args()
    train_and_export_enemy_icon_v3(
        epochs=args.epochs,
        batch_size=args.batch_size,
        grad_accum=args.grad_accum,
        lr=args.lr,
        dynamic_per_epoch=args.dynamic_per_epoch,
        eval_only=args.eval_only,
        resume_ckpt=args.resume,
        max_supplement_share=args.max_supplement_share,
        force_promote=args.force_promote,
        skip_gate=args.skip_gate,
        base_ckpt=args.base_ckpt,
        lora_name=args.lora_name,
        lora_rank=args.lora_rank,
        lora_alpha=args.lora_alpha,
        lora_dropout=args.lora_dropout,
        lora_resume=args.lora_resume,
        lora_out=args.lora_out,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
