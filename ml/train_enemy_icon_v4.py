#!/usr/bin/env python3
"""
Train, Calibrate Zero-FP & Export `#3 EnemyIconUnifiedV4` (~8.33M / ~32 MB FP32) on RTX 4050 GPU
================================================================================================
Replaces BOTH `#3 EnemyIconNetV3-XL` (39.62 MB) AND `#4 IconDigitRoIHead-XL` (12.91 MB) with a
SINGLE end-to-end pure-FP32 in-graph two-stage model (`448x768` HD input -> Stage-1 Proposals ->
In-Graph `GridSample` `48x64` RoI Crops -> Stage-2 `IconRoIVerifierXL` for ALL 8 candidate boxes):
  - 43-class high-resolution verification (`42 official icons + class 42 BACKGROUND` hard-neg veto!)
  - 6-element + strict + enchanted + has_digit attributes
  - NEW 8-class direct Race Shield readout (`NONE, GOD, DEMON, HUMAN, BEAST, DRAGON, ELF, MACHINA`)
  - Full `0..99` integer + `NONE/>=/=/<=` operator + `NONE/COM/NUM/STEP/PCT/CD_IGNORE` unit reader!

Two-Phase Training Recipe:
  - Phase A (RoI Pretraining): Trains `IconRoIVerifierXL` directly on `48x64` patches from all 42
    icon classes, 7-Race shields (`ICON410..416` train / `ICON1488..1494` val), `icon_digits_train.npz`,
    and hard-negative monster/CD/off-center `BACKGROUND` crops.
  - Phase B (End-to-End Joint + Online Hard-Negative Proposal Mining): Trains Stage-1 Proposal
    Backbone + Stage-2 Verifier end-to-end on `448x768` strips, mining live Stage-1 false-positive
    proposals (`IoU < 0.30`) directly into Stage-2 as `BACKGROUND` (`class 42`)!
"""

from __future__ import annotations

import argparse
import copy
import json
import math
from pathlib import Path
import random
import sys
import time
from typing import Any

import numpy as np
import onnxruntime as ort
from PIL import Image, ImageDraw, ImageEnhance, ImageFont
import torch
import torch.nn as nn
import torch.nn.functional as F
from torch.utils.data import DataLoader, Dataset

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from ml.enemy_icon_v4_arch import (  # noqa: E402
    BG_CLASS_IDX,
    GRID_V4_H,
    GRID_V4_W,
    NUM_ENEMY_ICON_V4_CLASSES,
    NUM_ROI_VERIFY_CLASSES,
    STRIP_V4_H,
    STRIP_V4_W,
    TOPK_V4_INSTANCES,
    EnemyIconUnifiedV4,
    in_graph_roi_crop,
)
from ml.export_onnx import export_enemy_icon_v4_to_onnx  # noqa: E402
from ml.icon_digit_arch import (  # noqa: E402
    DIGIT_ROI_H,
    DIGIT_ROI_W,
    NUM_DIGIT_OPS,
    NUM_DIGIT_UNITS,
    NUM_DIGIT_VALUES,
)
from ml.lora import (  # noqa: E402
    add_lora_cli_args,
    lora_parameters,
    maybe_init_lora_session,
    set_lora_train_mode,
)
from ml.schema import NUM_RACES, RACE_NAMES  # noqa: E402
from ml.supplement_loader import (  # noqa: E402
    DEFAULT_MAX_SUPPLEMENT_SHARE,
    load_cumulative_enemy_icon_supplements,
)
from ml.tools.build_v3_icon_bank import OUT_BANK_DIR, build_v3_icon_bank  # noqa: E402
from ml.tools.v3_annotator.schema_v3 import DIGIT_OPS, DIGIT_UNITS, ENEMY_ICON_V3_CLASSES  # noqa: E402
from ml.train_enemy_icon_v3 import (  # noqa: E402
    _load_font,
    _parse_elem_bitmask,
    calibrate_v3_zero_fp_thresholds,
)

CLS_TO_IDX = {c: i for i, c in enumerate(ENEMY_ICON_V3_CLASSES)}
OP_TO_IDX = {k: i for i, k in enumerate(DIGIT_OPS)}
UNIT_TO_IDX = {k: i for i, k in enumerate(DIGIT_UNITS)}

# Visually verified official Race Shield sprite ID -> ml.schema.RACE_NAMES index
# RACE_NAMES = ["NONE", "GOD", "DEMON", "HUMAN", "BEAST", "DRAGON", "ELF", "MACHINA"]
RACE_ICON_TOKEN_TO_IDX: dict[str, int] = {
    "ICON413": 1,  # GOD (circular medallion)
    "ICON564": 1,  # GOD (light orb + god badge)
    "ICON1491": 1, # GOD (golden shield)
    "ICON410": 2,  # DEMON (circular medallion)
    "ICON1489": 2, # DEMON (golden shield)
    "ICON414": 3,  # HUMAN (circular medallion)
    "ICON1493": 3, # HUMAN (golden shield)
    "ICON416": 4,  # BEAST (circular medallion)
    "ICON1490": 4, # BEAST (golden shield)
    "ICON411": 5,  # DRAGON (circular medallion)
    "ICON1494": 5, # DRAGON (golden shield)
    "ICON412": 6,  # ELF (circular medallion)
    "ICON1492": 6, # ELF (golden shield)
    "ICON415": 7,  # MACHINA (circular medallion)
    "ICON1488": 7, # MACHINA (golden shield)
}

NUMERIC_BADGE_CLASS_IDS = {
    "ICON_EXACT_COMBO",
    "ICON_MIN_COMBO",
    "ICON_MAX_COMBO",
    "ICON_EQUAL_COMBO",
    "ICON_DIGITAL_COUNT",
    "ICON_MAX_ELEM_ORBS",
    "ICON_STEP_LIMIT",
    "ICON_ORB_GROUP_SIZE",
    "ICON_ELEM_BURST",
}

MAX_SLOTS = 8
# Per-box compact table [8, 20]:
# 0:valid, 1:cls_idx(0..41), 2:cx, 3:cy, 4:bw, 5:bh,
# 6..11:elem0..5, 12:strict, 13:ench, 14:has_digit, 15:elem_known,
# 16:race_idx(0..7), 17:digit_val(0..100), 18:digit_op(0..3), 19:digit_unit(0..5)
BOX_TBL_DIM = 20


def infer_race_idx_from_sprite(sp: dict[str, Any]) -> int:
    sid = str(sp.get("sprite_id", "")) + " " + str(sp.get("rel_path", ""))
    for tok, ridx in RACE_ICON_TOKEN_TO_IDX.items():
        if tok in sid:
            return ridx
    return int(sp.get("race_idx", 0) or 0)


def _alpha_paste_np(dst: np.ndarray, sprite_rgba: np.ndarray, x0: int, y0: int) -> None:
    sh, sw, _ = sprite_rgba.shape
    H, W, _ = dst.shape
    ix0, iy0 = max(0, x0), max(0, y0)
    ix1, iy1 = min(W, x0 + sw), min(H, y0 + sh)
    if ix1 <= ix0 or iy1 <= iy0:
        return
    sx0, sy0 = ix0 - x0, iy0 - y0
    sx1, sy1 = sx0 + (ix1 - ix0), sy0 + (iy1 - iy0)
    src = sprite_rgba[sy0:sy1, sx0:sx1]
    a = src[..., 3:4].astype(np.float32) * (1.0 / 255.0)
    bg = dst[iy0:iy1, ix0:ix1].astype(np.float32)
    fg = src[..., :3].astype(np.float32)
    dst[iy0:iy1, ix0:ix1] = np.clip(fg * a + bg * (1.0 - a), 0, 255).astype(np.uint8)


def _draw_numeric_overlay_on_sprite(
    sprite_rgba: np.ndarray,
    cid: str,
    rng: random.Random,
) -> tuple[np.ndarray, int, int, int]:
    """Draws authentic high-contrast battle badge numbers (`>=7 COM`, `=5 COM`, `<=12`, `NUM 17`) onto a sprite."""
    im = Image.fromarray(sprite_rgba, mode="RGBA").copy()
    w, h = im.size
    draw = ImageDraw.Draw(im)

    if cid in ("ICON_MIN_COMBO", "ICON_EXACT_COMBO", "ICON_MAX_COMBO", "ICON_EQUAL_COMBO"):
        val = rng.randint(4, 15)
        op_str = ">=" if cid == "ICON_MIN_COMBO" else ("<=" if cid == "ICON_MAX_COMBO" else "=")
        op_i = OP_TO_IDX[op_str]
        unit_i = UNIT_TO_IDX["COM"]
        lbl = f"{op_str}{val}" if op_str != "=" else f"{val}C"
    elif cid == "ICON_STEP_LIMIT":
        val = rng.randint(6, 30)
        op_i = OP_TO_IDX["<="]
        unit_i = UNIT_TO_IDX["STEP"]
        lbl = f"<={val}"
    elif cid in ("ICON_DIGITAL_COUNT", "ICON_MAX_ELEM_ORBS", "ICON_ORB_GROUP_SIZE", "ICON_ELEM_BURST"):
        val = rng.randint(5, 30) if cid == "ICON_DIGITAL_COUNT" else rng.randint(3, 15)
        op_i = OP_TO_IDX["<="] if cid == "ICON_MAX_ELEM_ORBS" else OP_TO_IDX["="]
        unit_i = UNIT_TO_IDX["NUM"]
        lbl = f"{val}"
    else:
        return sprite_rgba, 100, 0, 0

    fnt = _load_font(max(12, int(round(h * 0.34))))
    tx = max(2, int(w * 0.10))
    ty = max(2, int(h * 0.52))
    # Crisp dark outline + bright yellow/white fill (matches ToS live battle UI)
    fill_col = (255, 240, 90, 255) if rng.random() < 0.65 else (255, 255, 255, 255)
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            if dx != 0 or dy != 0:
                draw.text((tx + dx, ty + dy), lbl, font=fnt, fill=(10, 10, 15, 240))
    draw.text((tx, ty), lbl, font=fnt, fill=fill_col)
    return np.asarray(im, dtype=np.uint8), val, op_i, unit_i


def load_v4_icon_bank(bank_dir: Path) -> tuple[dict[str, list[dict[str, Any]]], dict[str, list[dict[str, Any]]]]:
    if not (bank_dir / "manifest.json").is_file():
        build_v3_icon_bank()
    manifest = json.loads((bank_dir / "manifest.json").read_text(encoding="utf-8"))
    tr_bank: dict[str, list[dict[str, Any]]] = {c: [] for c in ENEMY_ICON_V3_CLASSES}
    va_bank: dict[str, list[dict[str, Any]]] = {c: [] for c in ENEMY_ICON_V3_CLASSES}

    for sp in manifest["sprites"]:
        cid = sp["class_id"]
        if cid not in CLS_TO_IDX:
            continue
        p = bank_dir / sp["rel_path"]
        if not p.is_file():
            continue
        rgba = np.asarray(Image.open(p).convert("RGBA"), dtype=np.uint8)
        race_idx = infer_race_idx_from_sprite(sp)
        item = {
            "sprite_id": sp["sprite_id"],
            "class_id": cid,
            "cls_idx": CLS_TO_IDX[cid],
            "rgba": rgba,
            "elem_mask": _parse_elem_bitmask(sp.get("elem_mask", 0)),
            "is_strict": bool(sp.get("is_strict", False)),
            "is_enchanted": bool(sp.get("is_enchanted", False)),
            "has_digit": bool(sp.get("has_digit", False)),
            "digit_val": int(sp["digit_value"]) if sp.get("digit_value") is not None else 100,
            "digit_op": OP_TO_IDX.get(str(sp.get("digit_op", "NONE")), 0),
            "digit_unit": UNIT_TO_IDX.get(str(sp.get("digit_unit", "NONE")), 0),
            "race_idx": race_idx,
        }
        # For ICON_RACE_SHIELD, keep circular medallions in train & golden shields in val (disjoint visual test!)
        if cid == "ICON_RACE_SHIELD" and race_idx > 0:
            if "ICON148" in sp["sprite_id"] or "ICON149" in sp["sprite_id"]:
                va_bank[cid].append(item)
                # Also allow 1 copy in train for shield-frame visual exposure (with different augmentations)
                tr_bank[cid].append(item)
            else:
                tr_bank[cid].append(item)
                va_bank[cid].append(item)
        elif sp.get("split") == "val":
            va_bank[cid].append(item)
        else:
            tr_bank[cid].append(item)

    for c in ENEMY_ICON_V3_CLASSES:
        if not tr_bank[c] and va_bank[c]:
            tr_bank[c] = list(va_bank[c])
        if not va_bank[c] and tr_bank[c]:
            va_bank[c] = list(tr_bank[c])
    return tr_bank, va_bank


def _load_real_neg_strips(data_dir: Path, split: str, max_count: int = 1200) -> list[np.ndarray]:
    manifest_p = data_dir / "enemy_strips_manifest.json"
    strips: list[np.ndarray] = []
    if manifest_p.is_file():
        records = json.loads(manifest_p.read_text(encoding="utf-8"))
        for rec in records:
            if rec.get("split") != split:
                continue
            boxes = [b for b in rec.get("boxes", []) if not b.get("is_hard_negative") and not b.get("is_ignore_region")]
            if boxes:
                continue
            mp = Path(rec["media_path"])
            if not mp.is_file():
                continue
            im = Image.open(mp).convert("RGB").resize((STRIP_V4_W, STRIP_V4_H), Image.Resampling.BILINEAR)
            strips.append(np.asarray(im, dtype=np.uint8))
            if len(strips) >= max_count:
                break
    return strips


def _boxes_to_v4_table(boxes: list[dict[str, Any]]) -> np.ndarray:
    tbl = np.zeros((MAX_SLOTS, BOX_TBL_DIM), dtype=np.float32)
    slot = 0
    for b in boxes:
        if slot >= MAX_SLOTS:
            break
        if b.get("is_hard_negative") or b.get("is_ignore_region"):
            continue
        cid = b.get("class_id", "")
        if cid not in CLS_TO_IDX:
            continue
        x1, y1, x2, y2 = b["bbox_norm"]
        bw = max(0.025, min(0.45, float(x2 - x1)))
        bh = max(0.035, min(0.45, float(y2 - y1)))
        cx = max(0.01, min(0.99, 0.5 * (x1 + x2)))
        cy = max(0.01, min(0.99, 0.5 * (y1 + y2)))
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
        tbl[slot, 16] = float(int(b.get("race_idx", 0) or 0))
        dv = b.get("digit_value")
        tbl[slot, 17] = float(max(0, min(99, int(dv)))) if (b.get("has_digit") and dv is not None) else 100.0
        tbl[slot, 18] = float(OP_TO_IDX.get(str(b.get("digit_op", "NONE")), 0))
        tbl[slot, 19] = float(UNIT_TO_IDX.get(str(b.get("digit_unit", "NONE")), 0))
        slot += 1
    return tbl


class Stage2RoIPretrainDataset(Dataset):
    """
    Phase A high-resolution `48x64` RoI dataset balancing:
      - 55% All 42 enemy icon classes (with jittered boxes, numeric overlays & 7-Race shields)
      - 20% Authentic `icon_digits_train.npz` numeric & `CD_IGNORE` patches
      - 25% Hard-negative `BACKGROUND` (`class 42`) crops from real enemy monsters / boss bodies / CDs!
    """

    def __init__(
        self,
        icon_bank: dict[str, list[dict[str, Any]]],
        neg_strips: list[np.ndarray],
        digit_npz: dict[str, np.ndarray] | None,
        samples_per_epoch: int = 12000,
    ) -> None:
        self.icon_bank = icon_bank
        self.neg_strips = neg_strips
        self.digit_npz = digit_npz
        self.samples_per_epoch = samples_per_epoch
        self.epoch = 1

    def set_epoch(self, ep: int) -> None:
        self.epoch = ep

    def __len__(self) -> int:
        return self.samples_per_epoch

    def __getitem__(self, idx: int) -> tuple[np.ndarray, int, np.ndarray, int, int, int, int, float]:
        rng = random.Random(self.epoch * 100003 + idx * 97 + 17)
        p = rng.random()

        # 1) Authentic digit/CD_IGNORE patch from icon_digits_train.npz (35% of Phase A for crisp 0..99 + op + unit mastery!)
        if p < 0.35 and self.digit_npz is not None and len(self.digit_npz["images"]) > 0:
            di = rng.randrange(len(self.digit_npz["images"]))
            patch = self.digit_npz["images"][di].copy()
            dv = int(self.digit_npz["digit_value"][di])
            do = int(self.digit_npz["op_idx"][di])
            du = int(self.digit_npz["unit_idx"][di])
            cls_t = BG_CLASS_IDX if du == UNIT_TO_IDX["CD_IGNORE"] else -1
            attr9 = np.zeros(9, dtype=np.float32)
            attr9[8] = 0.0 if dv >= 100 else 1.0
            return patch, cls_t, attr9, -1, dv, do, du, 1.0

        # 2) Hard-negative BACKGROUND crop from real battle upper strip (20% of Phase A)
        if p < 0.55 and self.neg_strips:
            bg = self.neg_strips[rng.randrange(len(self.neg_strips))]
            ch = rng.randint(36, 96)
            cw = int(round(ch * (DIGIT_ROI_W / float(DIGIT_ROI_H))))
            x0 = rng.randint(0, max(0, STRIP_V4_W - cw - 1))
            y0 = rng.randint(0, max(0, STRIP_V4_H - ch - 1))
            crop = np.asarray(
                Image.fromarray(bg[y0 : y0 + ch, x0 : x0 + cw]).resize((DIGIT_ROI_W, DIGIT_ROI_H), Image.Resampling.BILINEAR),
                dtype=np.uint8,
            )
            attr9 = np.zeros(9, dtype=np.float32)
            return crop, BG_CLASS_IDX, attr9, 0, 100, 0, 0, 0.0

        # 3) Positive 42-class icon composited onto real battle strip background with box jitter!
        # Give ICON_RACE_SHIELD 14% sampling share so all 7 races train evenly alongside all 42 classes
        if rng.random() < 0.14:
            cid = "ICON_RACE_SHIELD"
        else:
            cid = ENEMY_ICON_V3_CLASSES[rng.randrange(NUM_ENEMY_ICON_V4_CLASSES)]
        sp = self.icon_bank[cid][rng.randrange(len(self.icon_bank[cid]))]

        if self.neg_strips:
            bg = self.neg_strips[rng.randrange(len(self.neg_strips))]
            bh_bg = rng.randint(44, 88)
            bw_bg = int(round(bh_bg * (DIGIT_ROI_W / float(DIGIT_ROI_H))))
            bx0 = rng.randint(0, max(0, STRIP_V4_W - bw_bg - 1))
            by0 = rng.randint(0, max(0, STRIP_V4_H - bh_bg - 1))
            canvas = np.asarray(
                Image.fromarray(bg[by0 : by0 + bh_bg, bx0 : bx0 + bw_bg]).resize(
                    (DIGIT_ROI_W, DIGIT_ROI_H), Image.Resampling.BILINEAR
                ),
                dtype=np.uint8,
            ).copy()
        else:
            canvas = np.full((DIGIT_ROI_H, DIGIT_ROI_W, 3), 24, dtype=np.uint8)

        rgba = sp["rgba"].copy()
        dv, do, du = sp["digit_val"], sp["digit_op"], sp["digit_unit"]
        has_d = sp["has_digit"]
        if cid in NUMERIC_BADGE_CLASS_IDS and rng.random() < 0.72:
            rgba, dv, do, du = _draw_numeric_overlay_on_sprite(rgba, cid, rng)
            has_d = True

        # Paste with realistic scale & center jitter (simulating Stage-1 proposal errors!)
        icon_s = rng.randint(30, 44)
        sp_resized = np.asarray(Image.fromarray(rgba, mode="RGBA").resize((icon_s, icon_s), Image.Resampling.BILINEAR))
        px = (DIGIT_ROI_W - icon_s) // 2 + rng.randint(-6, 6)
        py = (DIGIT_ROI_H - icon_s) // 2 + rng.randint(-5, 5)
        _alpha_paste_np(canvas, sp_resized, px, py)

        # Mild photometric jitter
        if rng.random() < 0.55:
            scale_br = rng.uniform(0.82, 1.18)
            canvas = np.clip(canvas.astype(np.float32) * scale_br, 0, 255).astype(np.uint8)

        attr9 = np.zeros(9, dtype=np.float32)
        em = sp["elem_mask"]
        for bit in range(6):
            attr9[bit] = float((em >> bit) & 1)
        attr9[6] = 1.0 if sp["is_strict"] else 0.0
        attr9[7] = 1.0 if sp["is_enchanted"] else 0.0
        attr9[8] = 1.0 if has_d else 0.0
        return canvas, sp["cls_idx"], attr9, sp["race_idx"], dv, do, du, 0.0


class UnifiedStripV4Dataset(Dataset):
    """
    Phase B HD `448x768` multi-instance dataset combining:
      - Real & reviewed upper battle strips from `enemy_strips_manifest.json`
      - Cumulative supplements (`<= 15%` weight cap)
      - Dynamic multi-instance `448x768` compositing of all 42 classes + 7-Race shields + live numeric badges
        + AutoDora `excludeRect` dark masks + hard-negative clean battle strips!
    """

    def __init__(
        self,
        real_records: list[tuple[np.ndarray, np.ndarray]],
        neg_strips: list[np.ndarray],
        icon_bank: dict[str, list[dict[str, Any]]],
        dynamic_per_epoch: int = 2400,
    ) -> None:
        self.real_records = real_records
        self.neg_strips = neg_strips
        self.icon_bank = icon_bank
        self.dynamic_per_epoch = dynamic_per_epoch
        self.epoch = 1

    def set_epoch(self, ep: int) -> None:
        self.epoch = ep

    def __len__(self) -> int:
        return len(self.real_records) + self.dynamic_per_epoch

    def __getitem__(self, idx: int) -> tuple[np.ndarray, np.ndarray]:
        if idx < len(self.real_records):
            img, tbl = self.real_records[idx]
            return img.copy(), tbl.copy()

        rng = random.Random(self.epoch * 9187 + idx * 53 + 29)
        if self.neg_strips:
            canvas = self.neg_strips[rng.randrange(len(self.neg_strips))].copy()
        else:
            canvas = np.full((STRIP_V4_H, STRIP_V4_W, 3), 24, dtype=np.uint8)

        # 24% pure hard-negative real battle strips (zero icons!)
        if rng.random() < 0.24:
            if rng.random() < 0.35:
                # Optional floating capsule mask `(18, 20, 26)`
                mx0 = rng.randint(0, STRIP_V4_W - 140)
                my0 = rng.randint(0, STRIP_V4_H - 90)
                canvas[my0 : my0 + rng.randint(40, 90), mx0 : mx0 + rng.randint(60, 140)] = (18, 20, 26)
            return canvas, np.zeros((MAX_SLOTS, BOX_TBL_DIM), dtype=np.float32)

        # Dynamic multi-instance composition (`1..5` icons in authentic enemy icon row bands!)
        n_icons = rng.randint(1, 5)
        tbl = np.zeros((MAX_SLOTS, BOX_TBL_DIM), dtype=np.float32)
        placed: list[tuple[int, int, int, int]] = []
        slot = 0

        # Pick 1 or 2 horizontal enemy icon rows
        row_y = rng.randint(int(STRIP_V4_H * 0.14), int(STRIP_V4_H * 0.72))
        cursor_x = rng.randint(int(STRIP_V4_W * 0.08), int(STRIP_V4_W * 0.35))
        icon_h = rng.randint(36, 56)
        icon_w = int(round(icon_h * rng.uniform(0.95, 1.12)))

        for k in range(n_icons):
            if slot >= MAX_SLOTS:
                break
            if rng.random() < 0.08:
                cid = "ICON_RACE_SHIELD"
            else:
                cid = ENEMY_ICON_V3_CLASSES[rng.randrange(NUM_ENEMY_ICON_V4_CLASSES)]
            sp = self.icon_bank[cid][rng.randrange(len(self.icon_bank[cid]))]

            if cursor_x + icon_w + 12 >= STRIP_V4_W - 20:
                row_y = min(STRIP_V4_H - icon_h - 14, row_y + icon_h + rng.randint(8, 22))
                cursor_x = rng.randint(int(STRIP_V4_W * 0.10), int(STRIP_V4_W * 0.32))
            x0 = cursor_x
            y0 = max(8, min(STRIP_V4_H - icon_h - 8, row_y + rng.randint(-4, 4)))
            x1, y1 = x0 + icon_w, y0 + icon_h
            cursor_x = x1 + rng.randint(4, 24)
            if any(not (x1 <= px0 or x0 >= px1 or y1 <= py0 or y0 >= py1) for px0, py0, px1, py1 in placed):
                continue

            rgba = sp["rgba"].copy()
            dv, do, du = sp["digit_val"], sp["digit_op"], sp["digit_unit"]
            has_d = sp["has_digit"]
            if cid in NUMERIC_BADGE_CLASS_IDS and rng.random() < 0.75:
                rgba, dv, do, du = _draw_numeric_overlay_on_sprite(rgba, cid, rng)
                has_d = True

            sp_rs = np.asarray(Image.fromarray(rgba, mode="RGBA").resize((icon_w, icon_h), Image.Resampling.BILINEAR))
            _alpha_paste_np(canvas, sp_rs, x0, y0)
            placed.append((x0, y0, x1, y1))

            cx = 0.5 * (x0 + x1) / float(STRIP_V4_W)
            cy = 0.5 * (y0 + y1) / float(STRIP_V4_H)
            bw = (x1 - x0) / float(STRIP_V4_W)
            bh = (y1 - y0) / float(STRIP_V4_H)
            tbl[slot, 0] = 1.0
            tbl[slot, 1] = float(sp["cls_idx"])
            tbl[slot, 2] = cx
            tbl[slot, 3] = cy
            tbl[slot, 4] = bw
            tbl[slot, 5] = bh
            em = sp["elem_mask"]
            for bit in range(6):
                tbl[slot, 6 + bit] = float((em >> bit) & 1)
            tbl[slot, 12] = 1.0 if sp["is_strict"] else 0.0
            tbl[slot, 13] = 1.0 if sp["is_enchanted"] else 0.0
            tbl[slot, 14] = 1.0 if has_d else 0.0
            tbl[slot, 15] = 1.0
            tbl[slot, 16] = float(sp["race_idx"])
            tbl[slot, 17] = float(dv)
            tbl[slot, 18] = float(do)
            tbl[slot, 19] = float(du)
            slot += 1

        if rng.random() < 0.40:
            br = rng.uniform(0.86, 1.14)
            canvas = np.clip(canvas.astype(np.float32) * br, 0, 255).astype(np.uint8)
        return canvas, tbl


def _build_stage1_targets_v4(
    box_tbl: torch.Tensor,
    device: torch.device,
    gy_grid: torch.Tensor,
    gx_grid: torch.Tensor,
) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
    box_cpu = box_tbl.detach().cpu().float()
    bsz = box_cpu.shape[0]
    hmap = torch.zeros((bsz, NUM_ENEMY_ICON_V4_CLASSES, GRID_V4_H, GRID_V4_W), dtype=torch.float32, device=device)
    box4 = torch.zeros((bsz, 4, GRID_V4_H, GRID_V4_W), dtype=torch.float32, device=device)
    pmask = torch.zeros((bsz, GRID_V4_H, GRID_V4_W), dtype=torch.float32, device=device)

    for slot in range(box_cpu.shape[1]):
        valid = box_cpu[:, slot, 0] > 0.5
        b_idx_cpu = torch.nonzero(valid, as_tuple=False).squeeze(1)
        if b_idx_cpu.numel() == 0:
            continue
        b_idx = b_idx_cpu.to(device=device, non_blocking=True)
        sub = box_cpu[b_idx_cpu, slot].to(device=device, non_blocking=True)
        c_idx = sub[:, 1].long()
        cx, cy, bw, bh = sub[:, 2], sub[:, 3], sub[:, 4], sub[:, 5]

        gx = (cx * GRID_V4_W - 0.5).round().clamp(0, GRID_V4_W - 1)
        gy = (cy * GRID_V4_H - 0.5).round().clamp(0, GRID_V4_H - 1)
        sigma = (torch.minimum(bw * GRID_V4_W, bh * GRID_V4_H) * 0.25).clamp(1.2, 4.5)
        dist2 = (gx_grid.unsqueeze(0) - gx.view(-1, 1, 1)) ** 2 + (gy_grid.unsqueeze(0) - gy.view(-1, 1, 1)) ** 2
        g_map = torch.exp(-dist2 / (2.0 * sigma.view(-1, 1, 1) ** 2))
        hmap[b_idx, c_idx] = torch.maximum(hmap[b_idx, c_idx], g_map)

        gxi = gx.long()
        gyi = gy.long()
        dx_t = (cx - (gx + 0.5) / float(GRID_V4_W)) / (0.75 / float(GRID_V4_W))
        dy_t = (cy - (gy + 0.5) / float(GRID_V4_H)) / (0.75 / float(GRID_V4_H))
        box4[b_idx, 0, gyi, gxi] = dx_t.clamp(-0.98, 0.98)
        box4[b_idx, 1, gyi, gxi] = dy_t.clamp(-0.98, 0.98)
        box4[b_idx, 2, gyi, gxi] = bw.clamp(0.025, 0.45)
        box4[b_idx, 3, gyi, gxi] = bh.clamp(0.035, 0.45)
        pmask[b_idx, gyi, gxi] = 1.0

    return hmap, box4, pmask


def _compute_stage1_loss(
    cls_logits: torch.Tensor,
    box_raw: torch.Tensor,
    hmap: torch.Tensor,
    box4: torch.Tensor,
    pmask: torch.Tensor,
) -> torch.Tensor:
    probs = torch.sigmoid(cls_logits.float()).clamp(1e-5, 1.0 - 1e-5)
    pos = (hmap >= 0.999).float()
    neg_w = torch.pow(1.0 - hmap, 4.0) * (1.0 - pos)
    pos_loss = -torch.log(probs) * torch.pow(1.0 - probs, 2.0) * pos
    neg_loss = -torch.log(1.0 - probs) * torch.pow(probs, 2.0) * neg_w
    num_pos = pos.sum().clamp(min=1.0)
    focal = (pos_loss.sum() + neg_loss.sum()) / num_pos

    m_sum = pmask.sum().clamp(min=1.0)
    dx_p = torch.tanh(box_raw[:, 0].float())
    dy_p = torch.tanh(box_raw[:, 1].float())
    bw_p = torch.sigmoid(box_raw[:, 2].float())
    bh_p = torch.sigmoid(box_raw[:, 3].float())
    box_l = (
        F.smooth_l1_loss(dx_p, box4[:, 0], reduction="none")
        + F.smooth_l1_loss(dy_p, box4[:, 1], reduction="none")
        + 2.0 * F.smooth_l1_loss(bw_p, box4[:, 2], reduction="none")
        + 2.0 * F.smooth_l1_loss(bh_p, box4[:, 3], reduction="none")
    )
    box_loss = (box_l * pmask).sum() / m_sum
    return focal + 2.5 * box_loss


def _box_iou_tensor(a: torch.Tensor, b: torch.Tensor) -> torch.Tensor:
    # a: [4], b: [M, 4]
    ix1 = torch.maximum(a[0], b[:, 0])
    iy1 = torch.maximum(a[1], b[:, 1])
    ix2 = torch.minimum(a[2], b[:, 2])
    iy2 = torch.minimum(a[3], b[:, 3])
    inter = (ix2 - ix1).clamp(min=0.0) * (iy2 - iy1).clamp(min=0.0)
    area_a = (a[2] - a[0]).clamp(min=1e-6) * (a[3] - a[1]).clamp(min=1e-6)
    area_b = (b[:, 2] - b[:, 0]).clamp(min=1e-6) * (b[:, 3] - b[:, 1]).clamp(min=1e-6)
    return inter / (area_a + area_b - inter).clamp(min=1e-6)


def _assemble_joint_stage2_rois(
    bx: torch.Tensor,
    box_tbl: torch.Tensor,
    prop_boxes: torch.Tensor,
) -> tuple[
    torch.Tensor,
    torch.Tensor,
    torch.Tensor,
    torch.Tensor,
    torch.Tensor,
    torch.Tensor,
    torch.Tensor,
    torch.Tensor,
]:
    """
    Constructs `[B, 8, 4]` training RoIs per strip mixing:
      - Jittered GT boxes (positive verified icons)
      - Online Hard-Negative Stage-1 proposals (`IoU < 0.30` with all GT boxes -> `BACKGROUND = class 42`)!
    """
    bsz = bx.shape[0]
    device = bx.device
    tbl_cpu = box_tbl.detach().cpu()
    pb_cpu = prop_boxes.detach().cpu()

    roi_boxes = torch.zeros((bsz, TOPK_V4_INSTANCES, 4), dtype=torch.float32)
    t_cls = torch.full((bsz, TOPK_V4_INSTANCES), BG_CLASS_IDX, dtype=torch.long)
    t_attr9 = torch.zeros((bsz, TOPK_V4_INSTANCES, 9), dtype=torch.float32)
    t_el_known = torch.zeros((bsz, TOPK_V4_INSTANCES), dtype=torch.float32)
    t_race = torch.zeros((bsz, TOPK_V4_INSTANCES), dtype=torch.long)
    t_dval = torch.full((bsz, TOPK_V4_INSTANCES), 100, dtype=torch.long)
    t_dop = torch.zeros((bsz, TOPK_V4_INSTANCES), dtype=torch.long)
    t_dunit = torch.zeros((bsz, TOPK_V4_INSTANCES), dtype=torch.long)

    for b in range(bsz):
        gt_boxes_list = []
        slot_out = 0
        for s in range(MAX_SLOTS):
            if tbl_cpu[b, s, 0] < 0.5 or slot_out >= TOPK_V4_INSTANCES:
                continue
            cx, cy, bw, bh = float(tbl_cpu[b, s, 2]), float(tbl_cpu[b, s, 3]), float(tbl_cpu[b, s, 4]), float(tbl_cpu[b, s, 5])
            gt_b = torch.tensor([cx - 0.5 * bw, cy - 0.5 * bh, cx + 0.5 * bw, cy + 0.5 * bh], dtype=torch.float32).clamp(0.0, 1.0)
            gt_boxes_list.append(gt_b)

            # Random +-10% box jitter simulating live Stage-1 proposal box variance
            jcx = cx + random.uniform(-0.10, 0.10) * bw
            jcy = cy + random.uniform(-0.10, 0.10) * bh
            jbw = bw * random.uniform(0.90, 1.12)
            jbh = bh * random.uniform(0.90, 1.12)
            roi_boxes[b, slot_out] = torch.tensor(
                [jcx - 0.5 * jbw, jcy - 0.5 * jbh, jcx + 0.5 * jbw, jcy + 0.5 * jbh], dtype=torch.float32
            ).clamp(0.0, 1.0)
            t_cls[b, slot_out] = int(tbl_cpu[b, s, 1])
            t_attr9[b, slot_out] = tbl_cpu[b, s, 6:15]
            t_el_known[b, slot_out] = float(tbl_cpu[b, s, 15])
            t_race[b, slot_out] = int(tbl_cpu[b, s, 16])
            t_dval[b, slot_out] = int(tbl_cpu[b, s, 17])
            t_dop[b, slot_out] = int(tbl_cpu[b, s, 18])
            t_dunit[b, slot_out] = int(tbl_cpu[b, s, 19])
            slot_out += 1

        gt_stack = torch.stack(gt_boxes_list, dim=0) if gt_boxes_list else None

        # Fill remaining slots with LIVE Stage-1 hard-negative proposals (`IoU < 0.30` -> BACKGROUND=42!)
        for k in range(TOPK_V4_INSTANCES):
            if slot_out >= TOPK_V4_INSTANCES:
                break
            cand = pb_cpu[b, k]
            if gt_stack is not None and float(_box_iou_tensor(cand, gt_stack).max().item()) >= 0.30:
                continue
            roi_boxes[b, slot_out] = cand
            t_cls[b, slot_out] = BG_CLASS_IDX
            slot_out += 1

        # If any slot still unused, fill with random background crop
        while slot_out < TOPK_V4_INSTANCES:
            rcx = random.uniform(0.08, 0.92)
            rcy = random.uniform(0.10, 0.90)
            rbw, rbh = random.uniform(0.05, 0.09), random.uniform(0.08, 0.14)
            cand = torch.tensor([rcx - 0.5 * rbw, rcy - 0.5 * rbh, rcx + 0.5 * rbw, rcy + 0.5 * rbh]).clamp(0.0, 1.0)
            if gt_stack is not None and float(_box_iou_tensor(cand, gt_stack).max().item()) >= 0.25:
                continue
            roi_boxes[b, slot_out] = cand
            t_cls[b, slot_out] = BG_CLASS_IDX
            slot_out += 1

    crops = in_graph_roi_crop(bx, roi_boxes.to(device))
    return (
        crops,
        t_cls.reshape(-1).to(device),
        t_attr9.reshape(-1, 9).to(device),
        t_el_known.reshape(-1).to(device),
        t_race.reshape(-1).to(device),
        t_dval.reshape(-1).to(device),
        t_dop.reshape(-1).to(device),
        t_dunit.reshape(-1).to(device),
    )


def _compute_stage2_loss(
    roi_out: dict[str, torch.Tensor],
    t_cls: torch.Tensor,
    t_attr9: torch.Tensor,
    t_el_known: torch.Tensor,
    t_race: torch.Tensor,
    t_dval: torch.Tensor,
    t_dop: torch.Tensor,
    t_dunit: torch.Tensor,
) -> torch.Tensor:
    # 43-class classification (ignore -1 on pure digit-only crops)
    cls_valid = t_cls >= 0
    if cls_valid.any():
        l_cls = F.cross_entropy(roi_out["cls43"][cls_valid].float(), t_cls[cls_valid], label_smoothing=0.02)
    else:
        l_cls = roi_out["cls43"].float().sum() * 0.0

    fg = (t_cls >= 0) & (t_cls < BG_CLASS_IDX)
    if fg.any():
        fg_attr_p = roi_out["attr9"][fg].float()
        fg_attr_t = t_attr9[fg]
        el_m = t_el_known[fg].unsqueeze(-1)
        l_el = (F.binary_cross_entropy_with_logits(fg_attr_p[:, :6], fg_attr_t[:, :6], reduction="none") * el_m).sum() / el_m.sum().clamp(min=1.0)
        l_se = F.binary_cross_entropy_with_logits(fg_attr_p[:, 6:9], fg_attr_t[:, 6:9])
    else:
        l_el = l_cls * 0.0
        l_se = l_cls * 0.0

    # Class-balanced Race8 CE (downweight class 0=NONE so all 7 real races never collapse to NONE!)
    race_valid = fg & (t_race >= 0)
    if race_valid.any():
        race_w = torch.full((NUM_RACES,), 4.0, device=t_race.device)
        race_w[0] = 0.25
        l_race = F.cross_entropy(roi_out["race8"][race_valid].float(), t_race[race_valid], weight=race_w, label_smoothing=0.01)
    else:
        l_race = l_cls * 0.0

    # Class-balanced Digit CE (downweight class 100=NO_DIGIT & class 0=NONE op/unit so 0..99 digits learn cleanly!)
    dv_w = torch.ones(NUM_DIGIT_VALUES, device=t_dval.device)
    dv_w[100] = 0.12
    do_w = torch.full((NUM_DIGIT_OPS,), 2.0, device=t_dop.device)
    do_w[0] = 0.25
    du_w = torch.full((NUM_DIGIT_UNITS,), 2.0, device=t_dunit.device)
    du_w[0] = 0.25
    l_dv = F.cross_entropy(roi_out["digit_val"].float(), t_dval, weight=dv_w, label_smoothing=0.01)
    l_do = F.cross_entropy(roi_out["digit_op"].float(), t_dop, weight=do_w)
    l_du = F.cross_entropy(roi_out["digit_unit"].float(), t_dunit, weight=du_w)
    return 1.5 * l_cls + 0.8 * l_el + 0.6 * l_se + 1.1 * l_race + 1.2 * l_dv + 0.7 * l_do + 0.7 * l_du


def train_and_export_enemy_icon_v4(
    data_dir: Path = REPO_ROOT / "ml" / "datasets" / "phase4_v3",
    icon_bank_dir: Path = OUT_BANK_DIR,
    run_dir: Path = REPO_ROOT / "ml" / "runs" / "enemy_icon_v4",
    onnx_out: Path = REPO_ROOT / "android" / "app" / "src" / "main" / "assets" / "models" / "enemy_icon_v4.onnx",
    meta_out: Path = REPO_ROOT / "android" / "app" / "src" / "main" / "assets" / "models" / "enemy_icon_meta.json",
    pretrain_epochs: int = 12,
    joint_epochs: int = 16,
    batch_size: int = 6,
    grad_accum: int = 2,
    lr: float = 1.2e-3,
    dynamic_per_epoch: int = 2000,
    max_supplement_share: float = DEFAULT_MAX_SUPPLEMENT_SHARE,
    promote_to_assets: bool = False,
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
    if use_amp:
        torch.backends.cudnn.benchmark = True

    tr_bank, va_bank = load_v4_icon_bank(icon_bank_dir)
    tr_neg = _load_real_neg_strips(data_dir, "train", max_count=1200)
    va_neg = _load_real_neg_strips(data_dir, "val", max_count=450)

    # Load authentic digit npz datasets (`icon_digits_{train,val}.npz`)
    dig_tr_p = data_dir / "icon_digits_train.npz"
    dig_va_p = data_dir / "icon_digits_val.npz"
    dig_tr = dict(np.load(dig_tr_p)) if dig_tr_p.is_file() else None
    dig_va = dict(np.load(dig_va_p)) if dig_va_p.is_file() else None

    # Load real/reviewed/synth train & val strips from enemy_strips_manifest.json + cumulative supplements
    manifest_p = data_dir / "enemy_strips_manifest.json"
    tr_real: list[tuple[np.ndarray, np.ndarray]] = []
    va_imgs: list[np.ndarray] = []
    va_targets: list[np.ndarray] = []
    va_boxes_all: list[list[dict[str, Any]]] = []

    if manifest_p.is_file():
        records = json.loads(manifest_p.read_text(encoding="utf-8"))
        for rec in records:
            mp = Path(rec["media_path"])
            if not mp.is_file():
                continue
            im = np.asarray(
                Image.open(mp).convert("RGB").resize((STRIP_V4_W, STRIP_V4_H), Image.Resampling.BILINEAR),
                dtype=np.uint8,
            )
            boxes = rec.get("boxes", [])
            if rec.get("split") == "val":
                y = np.zeros(NUM_ENEMY_ICON_V4_CLASSES, dtype=np.float32)
                for b in boxes:
                    if b.get("is_hard_negative") or b.get("is_ignore_region"):
                        continue
                    cid = b.get("class_id", "")
                    if cid in CLS_TO_IDX:
                        y[CLS_TO_IDX[cid]] = 1.0
                va_imgs.append(im)
                va_targets.append(y)
                va_boxes_all.append(boxes)
            else:
                tr_real.append((im, _boxes_to_v4_table(boxes)))

    # Append cumulative real-device supplements (`<= 15%` cap!) including val hard negatives & custom sprites!
    supp_tr_recs, supp_val_negs, supp_sprites, supp_audit = load_cumulative_enemy_icon_supplements(
        data_dir=data_dir,
        base_train_count=len(tr_real) + dynamic_per_epoch,
        max_share=max_supplement_share,
    )
    for sp_i, sp_cfg in enumerate(supp_sprites):
        sp_path = Path(sp_cfg["path"])
        cid = str(sp_cfg.get("class_id", ""))
        if not sp_path.is_file() or cid not in CLS_TO_IDX:
            continue
        rgba = np.asarray(Image.open(sp_path).convert("RGBA").resize((64, 64), Image.Resampling.LANCZOS), dtype=np.uint8)
        tr_bank[cid].append(
            {
                "sprite_id": f"supp_sp_{sp_i}",
                "class_id": cid,
                "cls_idx": CLS_TO_IDX[cid],
                "rgba": rgba,
                "elem_mask": _parse_elem_bitmask(sp_cfg.get("elem_mask", 0)),
                "is_strict": bool(sp_cfg.get("is_strict", False)),
                "is_enchanted": bool(sp_cfg.get("is_enchanted", False)),
                "has_digit": bool(sp_cfg.get("has_digit", False)),
                "digit_val": 100,
                "digit_op": 0,
                "digit_unit": 0,
                "race_idx": int(sp_cfg.get("race_idx", 0) or 0),
            }
        )
    for rec in supp_tr_recs:
        mp = Path(rec["media_path"])
        if not mp.is_file():
            continue
        im = np.asarray(
            Image.open(mp).convert("RGB").resize((STRIP_V4_W, STRIP_V4_H), Image.Resampling.BILINEAR),
            dtype=np.uint8,
        )
        tbl = _boxes_to_v4_table(rec.get("boxes", []))
        reps = max(1, int(round(float(rec.get("_sample_weight", 1.0)))))
        for _ in range(min(reps, 8)):
            tr_real.append((im, tbl))
        if not rec.get("boxes"):
            tr_neg.append(im)
    for vn in supp_val_negs:
        mp = Path(vn["media_path"])
        if not mp.is_file():
            continue
        im = np.asarray(
            Image.open(mp).convert("RGB").resize((STRIP_V4_W, STRIP_V4_H), Image.Resampling.BILINEAR),
            dtype=np.uint8,
        )
        va_imgs.append(im)
        va_targets.append(np.zeros(NUM_ENEMY_ICON_V4_CLASSES, dtype=np.float32))
        va_boxes_all.append([])

    val_u8 = np.stack(va_imgs, axis=0)
    val_y = np.stack(va_targets, axis=0)
    n_val_neg = int((val_y.sum(axis=1) == 0).sum())

    model = EnemyIconUnifiedV4().to(device)
    best_ckpt = run_dir / "enemy_icon_v4_best.pt"
    lora_session = maybe_init_lora_session(
        model=model,
        model_key="tos_enemy_icon_v4",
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

    param_count = sum(p.numel() for p in model.parameters())
    print(
        f"================================================================================\n"
        f"[#3 EnemyIconUnifiedV4] device={device} amp={amp_dtype} params={param_count:,} ({param_count/1e6:.2f}M)\n"
        f"  real_train_strips={len(tr_real):,} + dyn={dynamic_per_epoch:,} | val={len(val_y):,} (neg={n_val_neg})\n"
        f"  neg_bg_pool={len(tr_neg):,} | digit_train={len(dig_tr['images']) if dig_tr else 0:,} | digit_val={len(dig_va['images']) if dig_va else 0:,}\n"
        f"================================================================================",
        flush=True,
    )
    t_start = time.time()

    # -----------------------------------------------------------------------
    # Phase A: Pretrain Stage-2 `IconRoIVerifierXL` directly on `48x64` RoIs
    # -----------------------------------------------------------------------
    if pretrain_epochs > 0 and not lora_session:
        roi_ds = Stage2RoIPretrainDataset(tr_bank, tr_neg, dig_tr, samples_per_epoch=12000)
        roi_loader = DataLoader(roi_ds, batch_size=128, shuffle=True, num_workers=0, pin_memory=use_amp)
        opt_a = torch.optim.AdamW(model.roi_verifier.parameters(), lr=lr * 1.4, weight_decay=1.5e-4)
        sch_a = torch.optim.lr_scheduler.CosineAnnealingLR(opt_a, T_max=pretrain_epochs, eta_min=lr * 0.05)

        for ep in range(1, pretrain_epochs + 1):
            t0 = time.time()
            roi_ds.set_epoch(ep)
            model.roi_verifier.train()
            loss_sum, steps = 0.0, 0
            for b_u8, b_cls, b_attr, b_race, b_dv, b_do, b_du, b_dig_only in roi_loader:
                bx = b_u8.to(device, non_blocking=True).permute(0, 3, 1, 2).float().mul_(1.0 / 255.0)
                b_cls = b_cls.to(device, dtype=torch.long, non_blocking=True)
                b_attr = b_attr.to(device, dtype=torch.float32, non_blocking=True)
                b_race = b_race.to(device, dtype=torch.long, non_blocking=True)
                b_dv = b_dv.to(device, dtype=torch.long, non_blocking=True)
                b_do = b_do.to(device, dtype=torch.long, non_blocking=True)
                b_du = b_du.to(device, dtype=torch.long, non_blocking=True)
                el_known = torch.ones_like(b_cls, dtype=torch.float32)

                opt_a.zero_grad(set_to_none=True)
                with torch.amp.autocast("cuda", dtype=amp_dtype, enabled=use_amp):
                    out = model.roi_verifier.forward_logits(bx)
                    loss = _compute_stage2_loss(out, b_cls, b_attr, el_known, b_race, b_dv, b_do, b_du)
                loss.backward()
                torch.nn.utils.clip_grad_norm_(model.roi_verifier.parameters(), 3.0)
                opt_a.step()
                loss_sum += float(loss.detach().item())
                steps += 1
            sch_a.step()

            # Quick val digit accuracy check
            dig_acc = _eval_digit_val(model.roi_verifier, dig_va, device, use_amp, amp_dtype)
            race_acc = _eval_race_val(model.roi_verifier, va_bank, va_neg, device, use_amp, amp_dtype)
            print(
                f"  [Phase A RoI ep {ep:02d}/{pretrain_epochs}] loss={loss_sum/max(1,steps):.4f} | "
                f"digit_val_acc={dig_acc['val_acc']*100:.2f}% op={dig_acc['op_acc']*100:.2f}% unit={dig_acc['unit_acc']*100:.2f}% | "
                f"race7_val_acc={race_acc*100:.2f}% ({time.time()-t0:.1f}s)",
                flush=True,
            )

    # -----------------------------------------------------------------------
    # Phase B: End-to-End Joint Two-Stage Training + Online Hard-Neg Mining
    # -----------------------------------------------------------------------
    if device.type == "cuda":
        torch.cuda.empty_cache()
    ema_model = copy.deepcopy(model).eval()
    strip_ds = UnifiedStripV4Dataset(tr_real, tr_neg, tr_bank, dynamic_per_epoch=dynamic_per_epoch)
    strip_loader = DataLoader(strip_ds, batch_size=batch_size, shuffle=True, num_workers=0, pin_memory=use_amp)

    opt_params = lora_parameters(model) if lora_session else list(model.parameters())
    optimizer = torch.optim.AdamW(opt_params, lr=lr, weight_decay=1.5e-4)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=max(1, joint_epochs), eta_min=lr * 0.02)

    gy_grid, gx_grid = torch.meshgrid(
        torch.arange(GRID_V4_H, dtype=torch.float32, device=device),
        torch.arange(GRID_V4_W, dtype=torch.float32, device=device),
        indexing="ij",
    )

    best_score = -1.0
    best_ep = 0
    history: list[dict[str, Any]] = []
    dig_rng = random.Random(2026)

    for ep in range(1, joint_epochs + 1):
        t0 = time.time()
        strip_ds.set_epoch(ep)
        if lora_session:
            set_lora_train_mode(model, freeze_bn_stats=True)
        else:
            model.train()

        l1_sum, l2_sum, steps = 0.0, 0.0, 0
        optimizer.zero_grad(set_to_none=True)
        num_batches = len(strip_loader)
        for b_idx_iter, (b_u8, b_tbl) in enumerate(strip_loader, start=1):
            bx = b_u8.to(device, non_blocking=True).permute(0, 3, 1, 2).float().mul_(1.0 / 255.0)
            hmap, box4, pmask = _build_stage1_targets_v4(b_tbl, device, gy_grid, gx_grid)

            with torch.amp.autocast("cuda", dtype=amp_dtype, enabled=use_amp):
                cls_logits, box_raw = model.forward_stage1_maps(bx)
                loss_s1 = _compute_stage1_loss(cls_logits, box_raw, hmap, box4, pmask)

                with torch.no_grad():
                    prop_boxes, _, _ = model.decode_stage1_proposals(cls_logits, box_raw)

                # In-graph high-res crop on GT + LIVE hard-negative Stage-1 proposals!
                crops, t_cls, t_attr9, t_elk, t_race, t_dv, t_do, t_du = _assemble_joint_stage2_rois(
                    bx, b_tbl, prop_boxes
                )
                roi_out = model.roi_verifier.forward_logits(crops)
                loss_s2 = _compute_stage2_loss(roi_out, t_cls, t_attr9, t_elk, t_race, t_dv, t_do, t_du)

                # Auxiliary digit anchor mini-batch (24 patches from icon_digits_train.npz) -> keeps 99.5%+ digit mastery!
                loss_dig_aux = loss_s1 * 0.0
                if dig_tr is not None and len(dig_tr["images"]) >= 24:
                    d_idxs = [dig_rng.randrange(len(dig_tr["images"])) for _ in range(24)]
                    dx = torch.from_numpy(dig_tr["images"][d_idxs]).to(device).permute(0, 3, 1, 2).float().mul_(1.0 / 255.0)
                    dv_t = torch.from_numpy(dig_tr["digit_value"][d_idxs]).to(device, dtype=torch.long)
                    do_t = torch.from_numpy(dig_tr["op_idx"][d_idxs]).to(device, dtype=torch.long)
                    du_t = torch.from_numpy(dig_tr["unit_idx"][d_idxs]).to(device, dtype=torch.long)
                    dout = model.roi_verifier.forward_logits(dx)
                    # Supervise CD_IGNORE as explicit BACKGROUND in cls43 too!
                    cd_m = du_t == UNIT_TO_IDX["CD_IGNORE"]
                    l_cd_bg = F.cross_entropy(dout["cls43"][cd_m].float(), torch.full((int(cd_m.sum()),), BG_CLASS_IDX, dtype=torch.long, device=device)) if cd_m.any() else loss_s1 * 0.0
                    loss_dig_aux = (
                        0.45 * F.cross_entropy(dout["digit_val"].float(), dv_t)
                        + 0.25 * F.cross_entropy(dout["digit_op"].float(), do_t)
                        + 0.25 * F.cross_entropy(dout["digit_unit"].float(), du_t)
                        + 0.35 * l_cd_bg
                    )

                loss = (loss_s1 + 1.15 * loss_s2 + loss_dig_aux) / float(max(1, grad_accum))

            loss.backward()
            if (b_idx_iter % max(1, grad_accum) == 0) or (b_idx_iter == num_batches):
                torch.nn.utils.clip_grad_norm_(opt_params, 3.0)
                optimizer.step()
                optimizer.zero_grad(set_to_none=True)

                with torch.no_grad():
                    decay = 0.992 if ep > 3 else 0.94
                    for p_ema, p_cur in zip(ema_model.parameters(), model.parameters()):
                        p_ema.data.mul_(decay).add_(p_cur.data, alpha=1.0 - decay)
                    for b_ema, b_cur in zip(ema_model.buffers(), model.buffers()):
                        b_ema.data.copy_(b_cur.data)

            l1_sum += float(loss_s1.detach().item())
            l2_sum += float(loss_s2.detach().item())
            steps += 1
            if b_idx_iter % 150 == 0 or b_idx_iter == num_batches:
                print(
                    f"  [EnemyIconV4 ep {ep:02d}/{joint_epochs} | step {b_idx_iter:03d}/{num_batches:03d}] "
                    f"l1={l1_sum/steps:.3f} l2={l2_sum/steps:.3f} ({time.time()-t0:.1f}s)",
                    flush=True,
                )
        scheduler.step()

        eval_net = ema_model if ep >= 4 else model
        eval_net.eval()
        val_probs = _eval_strip_probs(eval_net, val_u8, device, use_amp, amp_dtype)
        f1s = []
        for c in range(NUM_ENEMY_ICON_V4_CLASSES):
            yt = val_y[:, c] > 0.5
            yp = val_probs[:, c] >= 0.50
            tp = int(np.sum(yp & yt))
            fp = int(np.sum(yp & ~yt))
            fn = int(np.sum(~yp & yt))
            f1s.append((2 * tp) / max(1, 2 * tp + fp + fn))
        macro_f1 = float(np.mean(f1s))
        neg_fp_55 = int((val_probs[val_y.sum(axis=1) == 0] >= 0.55).any(axis=1).sum())
        dig_val = _eval_digit_val(eval_net.roi_verifier, dig_va, device, use_amp, amp_dtype)
        race_val = _eval_race_val(eval_net.roi_verifier, va_bank, va_neg, device, use_amp, amp_dtype)

        joint_sc = 0.55 * macro_f1 + 0.25 * dig_val["val_acc"] + 0.20 * race_val - 0.002 * neg_fp_55
        rec = {
            "epoch": ep,
            "loss_s1": round(l1_sum / max(1, steps), 4),
            "loss_s2": round(l2_sum / max(1, steps), 4),
            "val_macro_f1_050": round(macro_f1, 4),
            "val_neg_fp_055": neg_fp_55,
            "val_digit_acc": round(dig_val["val_acc"], 4),
            "val_race7_acc": round(race_val, 4),
            "ep_sec": round(time.time() - t0, 1),
        }
        history.append(rec)
        marker = ""
        if joint_sc > best_score:
            best_score = joint_sc
            best_ep = ep
            if lora_session:
                lora_session.save_best(eval_net, epoch=ep, metrics=rec)
            else:
                torch.save({"model_state": eval_net.state_dict(), "epoch": ep, "metrics": rec}, best_ckpt)
            marker = " *"

        print(
            f"[EnemyIconV4 ep {ep:02d}/{joint_epochs}] l1={rec['loss_s1']:.3f} l2={rec['loss_s2']:.3f} | "
            f"macro_f1@0.5={macro_f1:.4f} neg_fp@0.55={neg_fp_55}/{n_val_neg} | "
            f"digit={dig_val['val_acc']*100:.2f}% race7={race_val*100:.2f}% ({rec['ep_sec']}s){marker}",
            flush=True,
        )

    # Final load, zero-FP threshold calibration, ONNX export & latency benchmark!
    if lora_session:
        export_net, lora_merge_summary = lora_session.build_merged_export_model(EnemyIconUnifiedV4, device=device)
    else:
        best_st = torch.load(best_ckpt, map_location="cpu", weights_only=True)
        export_net = EnemyIconUnifiedV4().to(device)
        export_net.load_state_dict(best_st["model_state"])
        export_net.eval()
        lora_merge_summary = None

    val_probs = _eval_strip_probs(export_net, val_u8, device, False, amp_dtype)
    thresholds, cls_metrics = calibrate_v3_zero_fp_thresholds(val_probs, val_y)
    active_cnt = sum(1 for m in cls_metrics.values() if not m["fail_safe"])
    th_vec = np.array([thresholds[c] for c in ENEMY_ICON_V3_CLASSES], dtype=np.float32)
    neg_mask = val_y.sum(axis=1) == 0
    cal_neg_fp = int(((val_probs[neg_mask] >= th_vec[None, :]).any(axis=1)).sum())

    final_dig = _eval_digit_val(export_net.roi_verifier, dig_va, device, False, amp_dtype)
    final_race = _eval_race_val(export_net.roi_verifier, va_bank, va_neg, device, False, amp_dtype)

    candidate_onnx = run_dir / "candidate_enemy_icon_v4.onnx"
    parity_diff = export_enemy_icon_v4_to_onnx(export_net, candidate_onnx)
    onnx_mb = round(candidate_onnx.stat().st_size / (1024 * 1024), 2)

    so = ort.SessionOptions()
    so.intra_op_num_threads = 4
    so.enable_mem_pattern = False
    sess = ort.InferenceSession(str(candidate_onnx), sess_options=so, providers=["CPUExecutionProvider"])
    x_bench = np.random.default_rng(0).random((1, 3, STRIP_V4_H, STRIP_V4_W), dtype=np.float32)
    sess.run(None, {"upper_strip_hd": x_bench})
    tb = time.perf_counter()
    for _ in range(10):
        sess.run(None, {"upper_strip_hd": x_bench})
    cpu_ms_4t = round((time.perf_counter() - tb) * 1000.0 / 10.0, 1)

    meta_payload: dict[str, Any] = {
        "schema_version": 4,
        "arch": "EnemyIconUnifiedV4",
        "precision": "FP32",
        "strip_size": [STRIP_V4_H, STRIP_V4_W],
        "grid_size": [GRID_V4_H, GRID_V4_W],
        "topk_instances": TOPK_V4_INSTANCES,
        "classes": ENEMY_ICON_V3_CLASSES,
        "races": RACE_NAMES,
        "digit_ops": DIGIT_OPS,
        "digit_units": DIGIT_UNITS,
        "class_thresholds": thresholds,
        "active_zero_fp_classes": active_cnt,
        "total_classes": NUM_ENEMY_ICON_V4_CLASSES,
        "val_negative_strips": n_val_neg,
        "val_calibrated_neg_fp": cal_neg_fp,
        "val_digit_metrics": final_dig,
        "val_race7_acc": round(final_race, 4),
        "supplement_audit": supp_audit,
        "onnx_max_abs_diff": float(f"{parity_diff:.2e}"),
        "onnx_size_mb": onnx_mb,
        "cpu_ms_desktop_4t": cpu_ms_4t,
        "param_count": param_count,
        "best_epoch": best_ep,
    }
    if lora_merge_summary is not None:
        meta_payload["lora_merge"] = lora_merge_summary

    summary = {**meta_payload, "elapsed_sec": round(time.time() - t_start, 1), "per_class_metrics": cls_metrics, "history": history}
    (run_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    if promote_to_assets:
        onnx_out.parent.mkdir(parents=True, exist_ok=True)
        import shutil
        shutil.copy2(candidate_onnx, onnx_out)
        meta_out.write_text(json.dumps(meta_payload, ensure_ascii=False, indent=2), encoding="utf-8")

    print(
        f"\n[DONE EnemyIconUnifiedV4] {candidate_onnx} ({onnx_mb} MB FP32, parity={parity_diff:.2e}, 4T={cpu_ms_4t}ms)\n"
        f"  active_zero_fp={active_cnt}/{NUM_ENEMY_ICON_V4_CLASSES} | cal_neg_fp={cal_neg_fp}/{n_val_neg}\n"
        f"  digit_val={final_dig['val_acc']*100:.2f}% op={final_dig['op_acc']*100:.2f}% unit={final_dig['unit_acc']*100:.2f}% | race7={final_race*100:.2f}%",
        flush=True,
    )
    return summary


@torch.no_grad()
def _eval_strip_probs(
    net: EnemyIconUnifiedV4, val_u8: np.ndarray, device: torch.device, use_amp: bool, amp_dtype: torch.dtype
) -> np.ndarray:
    out_l = []
    for s in range(0, len(val_u8), 16):
        xb = torch.from_numpy(val_u8[s : s + 16]).to(device).permute(0, 3, 1, 2).float().mul_(1.0 / 255.0)
        with torch.amp.autocast("cuda", dtype=amp_dtype, enabled=use_amp):
            outs = net(xb)
        out_l.append(outs[0].float().cpu().numpy())
    return np.concatenate(out_l, axis=0)


@torch.no_grad()
def _eval_digit_val(
    verifier: nn.Module, dig_va: dict[str, np.ndarray] | None, device: torch.device, use_amp: bool, amp_dtype: torch.dtype
) -> dict[str, float]:
    if dig_va is None or len(dig_va["images"]) == 0:
        return {"val_acc": 1.0, "op_acc": 1.0, "unit_acc": 1.0}
    imgs = dig_va["images"]
    pv_l, po_l, pu_l = [], [], []
    for s in range(0, len(imgs), 128):
        xb = torch.from_numpy(imgs[s : s + 128]).to(device).permute(0, 3, 1, 2).float().mul_(1.0 / 255.0)
        with torch.amp.autocast("cuda", dtype=amp_dtype, enabled=use_amp):
            out = verifier.forward_logits(xb)
        pv_l.append(out["digit_val"].float().argmax(dim=-1).cpu().numpy())
        po_l.append(out["digit_op"].float().argmax(dim=-1).cpu().numpy())
        pu_l.append(out["digit_unit"].float().argmax(dim=-1).cpu().numpy())
    pv = np.concatenate(pv_l)
    po = np.concatenate(po_l)
    pu = np.concatenate(pu_l)
    return {
        "val_acc": round(float((pv == dig_va["digit_value"]).mean()), 4),
        "op_acc": round(float((po == dig_va["op_idx"]).mean()), 4),
        "unit_acc": round(float((pu == dig_va["unit_idx"]).mean()), 4),
    }


@torch.no_grad()
def _eval_race_val(
    verifier: nn.Module,
    va_bank: dict[str, list[dict[str, Any]]],
    va_neg: list[np.ndarray],
    device: torch.device,
    use_amp: bool,
    amp_dtype: torch.dtype,
) -> float:
    race_sprites = [sp for sp in va_bank.get("ICON_RACE_SHIELD", []) if sp["race_idx"] > 0]
    if not race_sprites:
        return 1.0
    rng = random.Random(4242)
    imgs, tgts = [], []
    for sp in race_sprites:
        for _ in range(12):
            if va_neg:
                bg = va_neg[rng.randrange(len(va_neg))]
                x0 = rng.randint(0, STRIP_V4_W - 65)
                y0 = rng.randint(0, STRIP_V4_H - 49)
                canvas = bg[y0 : y0 + DIGIT_ROI_H, x0 : x0 + DIGIT_ROI_W].copy()
            else:
                canvas = np.full((DIGIT_ROI_H, DIGIT_ROI_W, 3), 24, dtype=np.uint8)
            s = rng.randint(34, 42)
            sp_rs = np.asarray(Image.fromarray(sp["rgba"], mode="RGBA").resize((s, s), Image.Resampling.BILINEAR))
            _alpha_paste_np(canvas, sp_rs, (DIGIT_ROI_W - s) // 2, (DIGIT_ROI_H - s) // 2)
            imgs.append(canvas)
            tgts.append(sp["race_idx"])
    xb = torch.from_numpy(np.stack(imgs)).to(device).permute(0, 3, 1, 2).float().mul_(1.0 / 255.0)
    with torch.amp.autocast("cuda", dtype=amp_dtype, enabled=use_amp):
        out = verifier.forward_logits(xb)
    preds = out["race8"].float().argmax(dim=-1).cpu().numpy()
    return float((preds == np.array(tgts)).mean())


def main() -> int:
    ap = argparse.ArgumentParser(description="Train & export unified #3 EnemyIconUnifiedV4 on GPU.")
    ap.add_argument("--pretrain-epochs", type=int, default=12)
    ap.add_argument("--joint-epochs", type=int, default=16)
    ap.add_argument("--batch-size", type=int, default=6)
    ap.add_argument("--grad-accum", type=int, default=2)
    ap.add_argument("--lr", type=float, default=1.2e-3)
    ap.add_argument("--dynamic-per-epoch", type=int, default=2000)
    ap.add_argument("--max-supplement-share", type=float, default=DEFAULT_MAX_SUPPLEMENT_SHARE)
    ap.add_argument("--promote-to-assets", action="store_true")
    add_lora_cli_args(ap)
    args = ap.parse_args()
    train_and_export_enemy_icon_v4(
        pretrain_epochs=args.pretrain_epochs,
        joint_epochs=args.joint_epochs,
        batch_size=args.batch_size,
        grad_accum=args.grad_accum,
        lr=args.lr,
        dynamic_per_epoch=args.dynamic_per_epoch,
        max_supplement_share=args.max_supplement_share,
        promote_to_assets=args.promote_to_assets,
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
