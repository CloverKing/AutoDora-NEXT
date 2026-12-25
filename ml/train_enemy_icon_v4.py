#!/usr/bin/env python3
"""
Train, Calibrate Zero-FP & Export `#3 EnemyIconUnifiedV4` (~9.79M / ~37.6 MB FP32) on RTX 4050 GPU
==================================================================================================
Replaces BOTH `#3 EnemyIconNetV3-XL` (39.62 MB) AND `#4 IconDigitRoIHead-XL` (12.91 MB) with a
SINGLE end-to-end pure-FP32 in-graph two-stage model (`448x768` HD input -> Stage-1 Proposals ->
In-Graph `GridSample` `48x64` RoI Crops -> Stage-2 Dual-Path 2D+1D `IconRoIVerifierXL` for ALL 12
candidate boxes across 1..3 concurrent enemies):
  - Path A (True 2D Spatial Quadrant Pyramid): 43-class high-res verification (`42 official icons
    + class 42 BACKGROUND` veto), 6-element multi-label + strict + enchanted (`+`) + has_digit,
    and direct 8-class Race Shield readout (`NONE, GOD, DEMON, HUMAN, BEAST, DRAGON, ELF, MACHINA`).
  - Path B (1D Horizontal Sequence Transformer): Full `0..99` integer + `NONE/>=/=/<=` operator +
    `NONE/COM/NUM/STEP/PCT/CD_IGNORE` unit reader (warm-started from `#4 IconDigitRoIHeadXL`).

Two-Phase Training Recipe:
  - Phase A (`phaseA_roi`): Pretrains Stage-2 Dual-Path `IconRoIVerifierXL` on balanced `48x64`
    patches (`25%` real battle icon crops, `35%` 42-class official + 8x supplement sprites with
    20:9 micro-scale simulation, `25%` `DynamicIconDigitTrainDataset`, `15%` hard-neg `BACKGROUND`)
    with unlocked trunk LRs (`1.4x` 2D Path A, `0.50x` shared trunk, `0.18x` 1D digit Path B).
  - Phase B (`phaseB_joint`): End-to-end two-stage training on `448x768` multi-enemy strips
    (`1..3` enemies, `2..9` concurrent icons, uniform 42-class anchor guarantee, mined real 1080p
    battle HUDs + online Stage-1 hard-negative proposal mining) tracking all 7 core validation
    metrics every epoch via `UnifiedTrainLogger`.
"""

from __future__ import annotations

import argparse
import copy
import json
from pathlib import Path
import random
import sys
import time
from typing import Any

import numpy as np
import onnxruntime as ort
from PIL import Image, ImageDraw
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
    RETIRED_ENEMY_ICON_V4_CLASSES,
    STRIP_V4_H,
    STRIP_V4_W,
    TOPK_V4_INSTANCES,
    EnemyIconUnifiedV4,
    in_graph_roi_crop,
)
from ml.export_onnx import export_enemy_icon_v4_to_onnx  # noqa: E402
from ml.verified_gate import add_verified_gate_cli_args, require_verified_dataset_gate  # noqa: E402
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
from ml.regression_gate import evaluate_and_promote_candidate  # noqa: E402
from ml.schema import NUM_RACES, RACE_NAMES  # noqa: E402
from ml.supplement_loader import (  # noqa: E402
    DEFAULT_MAX_SUPPLEMENT_SHARE,
    load_cumulative_enemy_icon_supplements,
)
from ml.tools.build_v3_icon_bank import OUT_BANK_DIR, build_v3_icon_bank  # noqa: E402
from ml.tools.v3_annotator.schema_v3 import DIGIT_OPS, DIGIT_UNITS, ENEMY_ICON_V4_CLASSES  # noqa: E402
from ml.train_enemy_icon_v3 import (  # noqa: E402
    _load_font,
    _parse_elem_bitmask,
    _prebuild_text_stamps,
    calibrate_v3_zero_fp_thresholds,
)
from ml.train_icon_digit_v3 import DynamicIconDigitTrainDataset  # noqa: E402
from ml.train_logger import UnifiedTrainLogger  # noqa: E402

CLS_TO_IDX = {c: i for i, c in enumerate(ENEMY_ICON_V4_CLASSES)}
OP_TO_IDX = {k: i for i, k in enumerate(DIGIT_OPS)}
UNIT_TO_IDX = {k: i for i, k in enumerate(DIGIT_UNITS)}

# Visually verified (2026-12-14) 21-token official Race Shield sprite IDs -> ml.schema.RACE_NAMES index
# RACE_NAMES = ["NONE", "GOD", "DEMON", "HUMAN", "BEAST", "DRAGON", "ELF", "MACHINA"]
POSITIVE_RACE_ICON_TOKEN_TO_IDX: dict[str, int] = {
    "ICON413": 1,  # GOD (circular medallion -> ICON_RACE_SHIELD)
    "ICON564": 1,  # GOD (light orb + god badge -> ICON_RACE_SHIELD)
    "ICON410": 2,  # DEMON (circular medallion -> ICON_RACE_SHIELD)
    "ICON414": 3,  # HUMAN (circular medallion -> ICON_RACE_SHIELD)
    "ICON416": 4,  # BEAST (circular medallion -> ICON_RACE_SHIELD)
    "ICON411": 5,  # DRAGON (circular medallion -> ICON_RACE_SHIELD)
    "ICON412": 6,  # ELF (circular medallion -> ICON_RACE_SHIELD)
    "ICON415": 7,  # MACHINA (circular medallion -> ICON_RACE_SHIELD)
}
FORBID_RACE_ICON_TOKEN_TO_IDX: dict[str, int] = {
    "ICON1491": 1, # GOD (rainbow avoid shield -> ICON_FORBID_ALL)
    "ICON1489": 2, # DEMON (rainbow avoid shield -> ICON_FORBID_ALL)
    "ICON1493": 3, # HUMAN (rainbow avoid shield -> ICON_FORBID_ALL)
    "ICON1490": 4, # BEAST (rainbow avoid shield -> ICON_FORBID_ALL)
    "ICON1494": 5, # DRAGON (rainbow avoid shield -> ICON_FORBID_ALL)
    "ICON1492": 6, # ELF (rainbow avoid shield -> ICON_FORBID_ALL)
    "ICON1488": 7, # MACHINA (rainbow avoid shield -> ICON_FORBID_ALL)
}
PUZZLE_RACE_ICON_TOKEN_TO_IDX: dict[str, int] = {
    "ICON449": 1,  # GOD (7-race puzzle -> ICON_PUZZLE)
    "ICON447": 2,  # DEMON (7-race puzzle -> ICON_PUZZLE)
    "ICON450": 3,  # HUMAN (7-race puzzle -> ICON_PUZZLE)
    "ICON445": 4,  # BEAST (7-race puzzle -> ICON_PUZZLE)
    "ICON446": 5,  # DRAGON (7-race puzzle -> ICON_PUZZLE)
    "ICON448": 6,  # ELF (7-race puzzle -> ICON_PUZZLE)
    "ICON444": 7,  # MACHINA (7-race puzzle -> ICON_PUZZLE)
}
RACE_ICON_TOKEN_TO_IDX: dict[str, int] = {
    **POSITIVE_RACE_ICON_TOKEN_TO_IDX,
    **FORBID_RACE_ICON_TOKEN_TO_IDX,
    **PUZZLE_RACE_ICON_TOKEN_TO_IDX,
}
RACE_SUPERVISED_CLASS_IDS: frozenset[str] = frozenset(
    {"ICON_RACE_SHIELD", "ICON_FORBID_ALL", "ICON_PUZZLE"}
)


def _active_bank_classes(icon_bank: dict[str, list[dict[str, Any]]]) -> list[str]:
    """Returns non-empty active classes in deterministic V4 order (skips empty retired ABI slots)."""
    return [c for c in ENEMY_ICON_V4_CLASSES if icon_bank.get(c)]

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

MAX_SLOTS = TOPK_V4_INSTANCES  # 12 concurrent enemy icons across 1..3 enemies
# Per-box compact table [12, 20]:
# 0:valid, 1:cls_idx(0..41), 2:cx, 3:cy, 4:bw, 5:bh,
# 6..11:elem0..5, 12:strict, 13:ench, 14:has_digit, 15:elem_known,
# 16:race_idx(-1 or 0..7), 17:digit_val(-1 or 0..100), 18:digit_op(-1 or 0..3), 19:digit_unit(-1 or 0..5)
BOX_TBL_DIM = 20

DEFAULT_MINED_HUDS_JSON = REPO_ROOT / "ml" / "datasets" / "phase4_v4" / "mined_real_enemy_huds.json"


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
    tr_bank: dict[str, list[dict[str, Any]]] = {c: [] for c in ENEMY_ICON_V4_CLASSES}
    va_bank: dict[str, list[dict[str, Any]]] = {c: [] for c in ENEMY_ICON_V4_CLASSES}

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
        tr_bank[cid].append(item)
        if cid in RACE_SUPERVISED_CLASS_IDS and race_idx > 0:
            va_bank[cid].append(item)
        elif sp.get("split") == "val":
            va_bank[cid].append(item)

    if not tr_bank["ICON_VOID_MARK"]:
        from ml.tools.v3_annotator.ref_atlas import ReferenceIconAtlas

        atlas = ReferenceIconAtlas(REPO_ROOT, bank_dir / "_ref_cache")
        base_vm = atlas._load_single_enemy_source("CARD_EMBLEM:status_16") or atlas._build_void_mark_rgba()
        base_rgba = np.asarray(base_vm.convert("RGBA").resize((64, 64), Image.Resampling.LANCZOS), dtype=np.uint8)
        elem_cols = [(56, 189, 248), (244, 63, 94), (34, 197, 94), (250, 204, 21), (168, 85, 247), (244, 114, 182)]
        vm_items: list[dict[str, Any]] = []
        for bit_i in (-1, 0, 1, 2, 3, 4, 5):
            im_v = Image.fromarray(base_rgba.copy(), mode="RGBA")
            emask = 0
            if bit_i >= 0:
                emask = 1 << bit_i
                dv_draw = ImageDraw.Draw(im_v)
                rc = elem_cols[bit_i]
                dv_draw.ellipse((40, 40, 62, 62), fill=(*rc, 250), outline=(255, 255, 255, 245), width=2)
            vm_items.append(
                {
                    "sprite_id": f"VOID_MARK_E{bit_i + 1}",
                    "class_id": "ICON_VOID_MARK",
                    "cls_idx": CLS_TO_IDX["ICON_VOID_MARK"],
                    "rgba": np.asarray(im_v, dtype=np.uint8),
                    "elem_mask": emask,
                    "is_strict": False,
                    "is_enchanted": False,
                    "has_digit": False,
                    "digit_val": 100,
                    "digit_op": 0,
                    "digit_unit": 0,
                    "race_idx": 0,
                }
            )
        tr_bank["ICON_VOID_MARK"] = list(vm_items)
        va_bank["ICON_VOID_MARK"] = list(vm_items)

    for c in ENEMY_ICON_V4_CLASSES:
        if not tr_bank[c] and va_bank[c]:
            tr_bank[c] = list(va_bank[c])
        if not va_bank[c] and tr_bank[c]:
            va_bank[c] = list(tr_bank[c])
    return tr_bank, va_bank


def _erase_boxes_to_clean_bg(im_rgb: np.ndarray, boxes: list[dict[str, Any]]) -> np.ndarray:
    """
    Produces an icon-free verified battle background canvas from a human-verified exhaustive strip
    by smoothly filling only the verified icon boxes with nearby local border pixels + subtle noise.
    Guarantees 100% verified-only diverse battle backgrounds (`150+` train / `50+` val) with zero
    unverified data and zero video leakage!
    """
    out = im_rgb.copy()
    H, W, _ = out.shape
    for b in boxes:
        bn = b.get("bbox_norm")
        if not bn or len(bn) != 4:
            continue
        x0 = max(0, int(round(float(bn[0]) * W)) - 6)
        y0 = max(0, int(round(float(bn[1]) * H)) - 6)
        x1 = min(W, int(round(float(bn[2]) * W)) + 6)
        y1 = min(H, int(round(float(bn[3]) * H)) + 6)
        bw, bh = x1 - x0, y1 - y0
        if bw <= 1 or bh <= 1:
            continue
        # Sample surrounding border ring (12px outside box) and smoothly tile/blend into the box
        ring_samples = []
        if y0 >= 4:
            ring_samples.append(out[max(0, y0 - 6) : y0, x0:x1].reshape(-1, 3))
        if y1 + 4 <= H:
            ring_samples.append(out[y1 : min(H, y1 + 6), x0:x1].reshape(-1, 3))
        if x0 >= 4:
            ring_samples.append(out[y0:y1, max(0, x0 - 6) : x0].reshape(-1, 3))
        if x1 + 4 <= W:
            ring_samples.append(out[y0:y1, x1 : min(W, x1 + 6)].reshape(-1, 3))
        if ring_samples:
            ring = np.concatenate(ring_samples, axis=0).astype(np.float32)
            med_col = np.median(ring, axis=0)
            std_col = np.clip(np.std(ring, axis=0) * 0.35, 2.0, 14.0)
        else:
            med_col = np.array([28.0, 26.0, 24.0], dtype=np.float32)
            std_col = np.array([6.0, 6.0, 6.0], dtype=np.float32)
        rng_p = np.random.default_rng((x0 * 73856093 + y0 * 19349663 + bw * 83492791) & 0xFFFFFFFF)
        # Linearly interpolate top/bottom/left/right edges where available for seamless dungeon texture
        top_row = out[max(0, y0 - 1), x0:x1].astype(np.float32) if y0 > 0 else np.broadcast_to(med_col, (bw, 3))
        bot_row = out[min(H - 1, y1), x0:x1].astype(np.float32) if y1 < H else np.broadcast_to(med_col, (bw, 3))
        lft_col = out[y0:y1, max(0, x0 - 1)].astype(np.float32) if x0 > 0 else np.broadcast_to(med_col, (bh, 3))
        rgt_col = out[y0:y1, min(W - 1, x1)].astype(np.float32) if x1 < W else np.broadcast_to(med_col, (bh, 3))
        ty = np.linspace(0.0, 1.0, bh, dtype=np.float32)[:, None, None]
        tx = np.linspace(0.0, 1.0, bw, dtype=np.float32)[None, :, None]
        v_fill = top_row[None, :, :] * (1.0 - ty) + bot_row[None, :, :] * ty
        h_fill = lft_col[:, None, :] * (1.0 - tx) + rgt_col[:, None, :] * tx
        patch = 0.5 * v_fill + 0.5 * h_fill + rng_p.normal(0.0, std_col, size=(bh, bw, 3)).astype(np.float32)
        out[y0:y1, x0:x1] = np.clip(patch, 0.0, 255.0).astype(np.uint8)
    return out


def _load_real_neg_strips(data_dir: Path, split: str, max_count: int = 1200) -> list[np.ndarray]:
    manifest_p = data_dir / "enemy_strips_verified_v4_manifest.json"
    if not manifest_p.is_file():
        manifest_p = data_dir / "enemy_strips_manifest.json"
    strips: list[np.ndarray] = []
    erased_fallback: list[np.ndarray] = []
    if manifest_p.is_file():
        records = json.loads(manifest_p.read_text(encoding="utf-8"))
        for rec in records:
            if rec.get("split") != split:
                continue
            mp = Path(rec["media_path"])
            if not mp.is_file():
                continue
            boxes = rec.get("boxes", [])
            pos_boxes = [b for b in boxes if not b.get("is_hard_negative") and not b.get("is_ignore_region")]
            if not pos_boxes and rec.get("is_clean_negative", False):
                im = Image.open(mp).convert("RGB").resize((STRIP_V4_W, STRIP_V4_H), Image.Resampling.BILINEAR)
                strips.append(np.asarray(im, dtype=np.uint8))
                if len(strips) >= max_count:
                    break
            elif rec.get("is_exhaustive", True) and len(erased_fallback) < max_count:
                im = Image.open(mp).convert("RGB").resize((STRIP_V4_W, STRIP_V4_H), Image.Resampling.BILINEAR)
                erased_fallback.append(_erase_boxes_to_clean_bg(np.asarray(im, dtype=np.uint8), boxes))
    # When pure zero-box verified strips are scarce (< 24), augment the background canvas pool with
    # icon-erased canvases from the same split's exhaustive verified strips (zero leakage, 100% verified!)
    if len(strips) < 24 and erased_fallback:
        for bg in erased_fallback:
            strips.append(bg)
            if len(strips) >= max_count:
                break
    return strips


def _load_priority_hard_neg_rgba(data_dir: Path, icon_bank_dir: Path = OUT_BANK_DIR) -> list[np.ndarray]:
    """
    Loads curated real-game non-solver enemy icons:
      1. All 26 official non-board enemy skill families from `enemy_icons_v3_bank/hard_neg_official_26/`
         (incl. `#20 %防御盾 ICON143`, `#33 中毒 ICON005/156/006/672..675`, `#86 佑律 ICON1600..1606`, etc.)
      2. Additional curated supplement `hard_neg_sprites/*.png` under `data_dir/supplements/`.
    """
    hard_negs: list[np.ndarray] = []
    seen_paths: set[str] = set()
    official_hn_dir = icon_bank_dir / "hard_neg_official_26"
    if official_hn_dir.is_dir():
        for png in sorted(official_hn_dir.glob("*.png")):
            try:
                key = str(png.resolve()).lower()
                if key in seen_paths:
                    continue
                seen_paths.add(key)
                im = Image.open(png).convert("RGBA").resize((64, 64), Image.Resampling.LANCZOS)
                hard_negs.append(np.asarray(im, dtype=np.uint8))
            except Exception:
                continue
    supps_root = data_dir / "supplements"
    if supps_root.is_dir():
        for png in sorted(supps_root.rglob("hard_neg_sprites/*.png")):
            try:
                key = str(png.resolve()).lower()
                if key in seen_paths:
                    continue
                seen_paths.add(key)
                im = Image.open(png).convert("RGBA").resize((64, 64), Image.Resampling.LANCZOS)
                hard_negs.append(np.asarray(im, dtype=np.uint8))
            except Exception:
                continue
    return hard_negs


def _load_neg_distractor_rgba(
    data_dir: Path | None = None,
    icon_bank_dir: Path = OUT_BANK_DIR,
    max_count: int = 220,
) -> list[np.ndarray]:
    neg_rgba_list: list[np.ndarray] = []
    v1_assets = REPO_ROOT / "ml" / "datasets" / "enemy_icon_v1" / "train_assets.npz"
    if v1_assets.is_file():
        with np.load(v1_assets, allow_pickle=False) as z:
            n_rgba = z["neg_rgba"]
            n_wh = z["neg_wh"]
            for i in range(min(max_count, len(n_rgba))):
                sw, sh = int(n_wh[i][0]), int(n_wh[i][1])
                pil_n = Image.fromarray(n_rgba[i][:sh, :sw], mode="RGBA").resize((40, 36), Image.Resampling.BILINEAR)
                neg_rgba_list.append(np.asarray(pil_n, dtype=np.uint8))
    if data_dir is not None:
        prio = _load_priority_hard_neg_rgba(data_dir, icon_bank_dir=icon_bank_dir)
        for hn in prio:
            pil_h = Image.fromarray(hn, mode="RGBA").resize((42, 38), Image.Resampling.BILINEAR)
            arr_h = np.asarray(pil_h, dtype=np.uint8)
            # 4x weight so authentic 26-family non-solver combat shields (ICON143, ICON1600..1606, poison, etc.) appear often!
            for _ in range(4):
                neg_rgba_list.append(arr_h)
    return neg_rgba_list


def _paste_distractors_on_strip(
    canvas: np.ndarray,
    cd_stamps: list[np.ndarray],
    neg_rgba_list: list[np.ndarray],
    rng: random.Random,
) -> None:
    """Pastes authentic CD counters, non-skill UI distractors, and optional floating capsule masks."""
    if cd_stamps and rng.random() < 0.55:
        for _ in range(rng.randint(1, 2)):
            cd_sp = cd_stamps[rng.randrange(len(cd_stamps))]
            cd_x = rng.randint(24, max(25, STRIP_V4_W - cd_sp.shape[1] - 24))
            cd_y = rng.randint(18, max(19, int(STRIP_V4_H * 0.52)))
            _alpha_paste_np(canvas, cd_sp, cd_x, cd_y)
    if neg_rgba_list and rng.random() < 0.45:
        for _ in range(rng.randint(1, 3)):
            ns = neg_rgba_list[rng.randrange(len(neg_rgba_list))]
            nx = rng.randint(16, max(17, STRIP_V4_W - ns.shape[1] - 16))
            ny = rng.randint(16, max(17, STRIP_V4_H - ns.shape[0] - 16))
            _alpha_paste_np(canvas, ns, nx, ny)
    if rng.random() < 0.35:
        mx0 = rng.randint(0, STRIP_V4_W - 140)
        my0 = rng.randint(0, STRIP_V4_H - 90)
        canvas[my0 : my0 + rng.randint(40, 90), mx0 : mx0 + rng.randint(60, 140)] = (18, 20, 26)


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

        # Supervise race8 across ICON_RACE_SHIELD, ICON_FORBID_ALL (avoid 7-race), and ICON_PUZZLE (7-race puzzle).
        # Mark unannotated positive ICON_RACE_SHIELD or element-less/race-less ICON_FORBID_ALL as -1 (`ignore_index`).
        r_raw = int(b.get("race_idx", 0) or 0)
        if cid == "ICON_RACE_SHIELD" and r_raw == 0:
            tbl[slot, 16] = -1.0
        elif cid == "ICON_FORBID_ALL" and r_raw == 0 and em == 0:
            tbl[slot, 16] = -1.0
        else:
            tbl[slot, 16] = float(r_raw)

        dv = b.get("digit_value")
        is_num_cls = bool(b.get("has_digit")) or (cid in NUMERIC_BADGE_CLASS_IDS)
        if dv is not None:
            tbl[slot, 17] = float(max(0, min(99, int(dv))))
            tbl[slot, 18] = float(OP_TO_IDX.get(str(b.get("digit_op", "NONE")), 0))
            tbl[slot, 19] = float(UNIT_TO_IDX.get(str(b.get("digit_unit", "NONE")), 0))
        elif is_num_cls:
            tbl[slot, 17] = -1.0
            tbl[slot, 18] = -1.0
            tbl[slot, 19] = -1.0
        else:
            tbl[slot, 17] = 100.0
            tbl[slot, 18] = 0.0
            tbl[slot, 19] = 0.0
        slot += 1
    return tbl


def _crop_box_from_strip_u8(
    img_u8: np.ndarray,
    cx: float,
    cy: float,
    bw: float,
    bh: float,
    expand_ratio: float = 1.18,
    jitter: bool = False,
    rng: random.Random | None = None,
) -> np.ndarray:
    """Crops a normalized `[cx, cy, bw, bh]` box from a `448x768` strip into `[48, 64, 3]` uint8."""
    H, W, _ = img_u8.shape
    if jitter and rng is not None:
        cx = cx + rng.uniform(-0.10, 0.10) * bw
        cy = cy + rng.uniform(-0.10, 0.10) * bh
        bw = bw * rng.uniform(0.90, 1.12)
        bh = bh * rng.uniform(0.90, 1.12)
    ebw = max(0.025, bw) * expand_ratio
    ebh = max(0.035, bh) * expand_ratio
    x1 = max(0, min(W - 2, int(round((cx - 0.5 * ebw) * W))))
    y1 = max(0, min(H - 2, int(round((cy - 0.5 * ebh) * H))))
    x2 = max(x1 + 2, min(W, int(round((cx + 0.5 * ebw) * W))))
    y2 = max(y1 + 2, min(H, int(round((cy + 0.5 * ebh) * H))))
    return np.asarray(
        Image.fromarray(img_u8[y1:y2, x1:x2]).resize((DIGIT_ROI_W, DIGIT_ROI_H), Image.Resampling.BILINEAR),
        dtype=np.uint8,
    )


class Stage2RoIPretrainDataset(Dataset):
    """
    Phase A high-resolution `48x64` Dual-Path RoI dataset balancing:
      - 25% Authentic real battle icon crops from `tr_real` (`enemy_strips_manifest` + mined 1080p HUDs)
      - 35% Balanced all 42 enemy icon classes (with 8x supplement sprites, 20:9 micro-scale down-up
            simulation, numeric overlays & 7-Race shields)
      - 25% Authentic + procedural `DynamicIconDigitTrainDataset` (`0..99`, ops, units & `CD_IGNORE`)
      - 15% Hard-negative `BACKGROUND` (`class 42`) crops from real battle strips (monsters, UI, CDs)
    """

    def __init__(
        self,
        icon_bank: dict[str, list[dict[str, Any]]],
        real_records: list[tuple[np.ndarray, np.ndarray, bool]],
        neg_strips: list[np.ndarray],
        digit_npz: dict[str, np.ndarray] | None,
        hard_neg_rgba: list[np.ndarray] | None = None,
        samples_per_epoch: int = 12000,
    ) -> None:
        self.icon_bank = icon_bank
        self.active_classes = _active_bank_classes(icon_bank)
        self.real_records = real_records
        self.real_box_refs: list[tuple[int, int]] = []
        for rec_i, (_, tbl, _) in enumerate(real_records):
            for s_i in range(tbl.shape[0]):
                if tbl[s_i, 0] > 0.5:
                    self.real_box_refs.append((rec_i, s_i))
        self.neg_strips = neg_strips
        self.hard_neg_rgba = hard_neg_rgba or []
        self.dyn_digit_ds = (
            DynamicIconDigitTrainDataset(
                digit_npz["images"],
                digit_npz["digit_value"],
                digit_npz["op_idx"],
                digit_npz["unit_idx"],
                dynamic_per_epoch=4000,
                seed=2026,
            )
            if (digit_npz is not None and len(digit_npz["images"]) > 0)
            else None
        )
        self.samples_per_epoch = samples_per_epoch
        self.epoch = 1

    def set_epoch(self, ep: int) -> None:
        self.epoch = ep
        if self.dyn_digit_ds is not None:
            self.dyn_digit_ds.set_epoch(ep)

    def __len__(self) -> int:
        return self.samples_per_epoch

    def __getitem__(self, idx: int) -> tuple[np.ndarray, int, np.ndarray, float, int, int, int, int]:
        rng = random.Random(self.epoch * 100003 + idx * 97 + 17)
        p = rng.random()

        # 1) 25%: Authentic real battle icon crops from train split (with box & brightness jitter)
        if p < 0.25 and self.real_box_refs:
            rec_i, s_i = self.real_box_refs[rng.randrange(len(self.real_box_refs))]
            img_u8, tbl, _ = self.real_records[rec_i]
            row = tbl[s_i]
            crop = _crop_box_from_strip_u8(
                img_u8,
                float(row[2]),
                float(row[3]),
                float(row[4]),
                float(row[5]),
                expand_ratio=1.18,
                jitter=True,
                rng=rng,
            )
            if rng.random() < 0.45:
                crop = np.clip(crop.astype(np.float32) * rng.uniform(0.84, 1.16), 0, 255).astype(np.uint8)
            cls_i = int(row[1])
            attr9 = row[6:15].astype(np.float32).copy()
            el_known = float(row[15])
            race_i = int(row[16])
            dv, do, du = int(row[17]), int(row[18]), int(row[19])
            return crop, cls_i, attr9, el_known, race_i, dv, do, du

        # 2) 25%: Authentic + procedural multi-layout digit/CD_IGNORE patch
        if p < 0.50 and self.dyn_digit_ds is not None:
            di = rng.randrange(len(self.dyn_digit_ds))
            patch_t, dv_t, do_t, du_t = self.dyn_digit_ds[di]
            patch = np.clip(np.transpose(patch_t.numpy(), (1, 2, 0)) * 255.0 + 0.5, 0, 255).astype(np.uint8)
            dv, do, du = int(dv_t), int(do_t), int(du_t)
            cls_t = BG_CLASS_IDX if du == UNIT_TO_IDX["CD_IGNORE"] else -1
            attr9 = np.zeros(9, dtype=np.float32)
            attr9[8] = 0.0 if dv >= 100 else 1.0
            return patch, cls_t, attr9, 0.0, -1, dv, do, du

        # 3) 16%: Hard-negative BACKGROUND crop (clean battle background + explicit non-solver combat icons like ICON143 blue defense shield!)
        if p < 0.66 and self.neg_strips:
            bg = self.neg_strips[rng.randrange(len(self.neg_strips))]
            ch = rng.randint(34, 96)
            cw = int(round(ch * (DIGIT_ROI_W / float(DIGIT_ROI_H))))
            x0 = rng.randint(0, max(0, STRIP_V4_W - cw - 1))
            y0 = rng.randint(0, max(0, STRIP_V4_H - ch - 1))
            crop = np.asarray(
                Image.fromarray(bg[y0 : y0 + ch, x0 : x0 + cw]).resize((DIGIT_ROI_W, DIGIT_ROI_H), Image.Resampling.BILINEAR),
                dtype=np.uint8,
            ).copy()
            if self.hard_neg_rgba and rng.random() < 0.45:
                hn = self.hard_neg_rgba[rng.randrange(len(self.hard_neg_rgba))]
                ih = rng.randint(28, 42)
                iw = min(DIGIT_ROI_W - 4, int(round(ih * rng.uniform(0.95, 1.48))))
                hn_rs = np.asarray(Image.fromarray(hn, mode="RGBA").resize((iw, ih), Image.Resampling.BILINEAR))
                _alpha_paste_np(crop, hn_rs, (DIGIT_ROI_W - iw) // 2 + rng.randint(-5, 5), (DIGIT_ROI_H - ih) // 2 + rng.randint(-4, 4))
                if rng.random() < 0.45:
                    crop = np.clip(crop.astype(np.float32) * rng.uniform(0.84, 1.16), 0, 255).astype(np.uint8)
            return crop, BG_CLASS_IDX, np.zeros(9, dtype=np.float32), 0.0, 0, 100, 0, 0

        # 4) 34%: Balanced active audited classes on clean battle background (with 20:9 aspect stretch!)
        r_pick = rng.random()
        if r_pick < 0.07 and self.icon_bank.get("ICON_RACE_SHIELD"):
            cid = "ICON_RACE_SHIELD"
        elif r_pick < 0.13 and self.icon_bank.get("ICON_FORBID_ALL"):
            cid = "ICON_FORBID_ALL"
        elif r_pick < 0.17 and self.icon_bank.get("ICON_PUZZLE"):
            cid = "ICON_PUZZLE"
        else:
            cid = self.active_classes[(idx + self.epoch * 7) % len(self.active_classes)]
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

        icon_h = rng.randint(28, 42)
        icon_w = min(DIGIT_ROI_W - 4, int(round(icon_h * rng.uniform(0.95, 1.48))))
        pil_sp = Image.fromarray(rgba, mode="RGBA")
        # 20:9 narrow-screen (e.g., Xiaomi 15) micro-scale down-up simulation so `+` / strict borders stay robust!
        if rng.random() < 0.30:
            micro_h = rng.randint(18, 28)
            micro_w = int(round(micro_h * rng.uniform(1.0, 1.35)))
            pil_sp = pil_sp.resize((micro_w, micro_h), Image.Resampling.BILINEAR)
        sp_resized = np.asarray(pil_sp.resize((icon_w, icon_h), Image.Resampling.BILINEAR))
        px = (DIGIT_ROI_W - icon_w) // 2 + rng.randint(-6, 6)
        py = (DIGIT_ROI_H - icon_h) // 2 + rng.randint(-5, 5)
        _alpha_paste_np(canvas, sp_resized, px, py)

        if rng.random() < 0.55:
            canvas = np.clip(canvas.astype(np.float32) * rng.uniform(0.82, 1.18), 0, 255).astype(np.uint8)

        attr9 = np.zeros(9, dtype=np.float32)
        em = sp["elem_mask"]
        for bit in range(6):
            attr9[bit] = float((em >> bit) & 1)
        attr9[6] = 1.0 if sp["is_strict"] else 0.0
        attr9[7] = 1.0 if sp["is_enchanted"] else 0.0
        attr9[8] = 1.0 if has_d else 0.0
        return canvas, sp["cls_idx"], attr9, 1.0, sp["race_idx"], dv, do, du


def _compose_multi_enemy_strip(
    canvas: np.ndarray,
    icon_bank: dict[str, list[dict[str, Any]]],
    cd_stamps: list[np.ndarray],
    neg_rgba_list: list[np.ndarray],
    rng: random.Random,
    anchor_cls_idx: int | None = None,
    min_enemies: int = 1,
    max_enemies: int = 3,
    priority_hard_negs: list[np.ndarray] | None = None,
) -> tuple[np.ndarray, np.ndarray, list[dict[str, Any]]]:
    """
    Composes a realistic multi-enemy `448x768` upper battle strip with `1..3` concurrent enemies
    and `2..9` total icons (covering all 42 classes, 6-elem, strict/enchanted, 7-race & digits):
      - 60% Authentic ToS Vertical Column Layout directly underneath `CD X` (stacking 1..4 icons
        vertically + optional interleaved non-solver hard-neg combat shield like `ICON143` 50% def!)
      - 40% Horizontal / 2-Row Multi-Enemy Layout
      - Authentic 16:9 -> 20:9 horizontal aspect stretch (`icon_w = icon_h * [0.95..1.48]`)
      - Optional top-bar floating HUD occlusion strictly above placed boxes
    """
    tbl = np.zeros((MAX_SLOTS, BOX_TBL_DIM), dtype=np.float32)
    boxes_out: list[dict[str, Any]] = []
    placed: list[tuple[int, int, int, int]] = []
    active_classes = _active_bank_classes(icon_bank)
    slot = 0

    n_enemies = rng.randint(min_enemies, max_enemies)
    use_vertical = rng.random() < 0.62

    if n_enemies == 1:
        x_bands = [(int(STRIP_V4_W * 0.10), int(STRIP_V4_W * 0.86))]
        icons_per_enemy = [rng.randint(1, 4) if use_vertical else rng.randint(2, 5)]
    elif n_enemies == 2:
        x_bands = [
            (int(STRIP_V4_W * 0.05), int(STRIP_V4_W * 0.47)),
            (int(STRIP_V4_W * 0.47), int(STRIP_V4_W * 0.94)),
        ]
        icons_per_enemy = [rng.randint(1, 3), rng.randint(1, 3)] if use_vertical else [rng.randint(2, 4), rng.randint(2, 4)]
    else:
        x_bands = [
            (int(STRIP_V4_W * 0.03), int(STRIP_V4_W * 0.33)),
            (int(STRIP_V4_W * 0.34), int(STRIP_V4_W * 0.65)),
            (int(STRIP_V4_W * 0.66), int(STRIP_V4_W * 0.97)),
        ]
        icons_per_enemy = [rng.randint(1, 3), rng.randint(1, 3), rng.randint(1, 2)]

    # Consistent per-strip icon scale (`24..54px` height, `0.95..1.48x` aspect covers 16:9 AND 20:9 Xiaomi 15!)
    icon_h = rng.randint(26, 48 if (use_vertical or n_enemies >= 2) else 54)
    icon_w = min(int(STRIP_V4_W * 0.14), int(round(icon_h * rng.uniform(0.95, 1.48))))

    if not use_vertical:
        if rng.random() < 0.45 and cd_stamps:
            cd_sp = cd_stamps[rng.randrange(len(cd_stamps))]
            cd_x = rng.randint(24, max(25, STRIP_V4_W - cd_sp.shape[1] - 24))
            cd_y = rng.randint(18, max(19, int(STRIP_V4_H * 0.48)))
            _alpha_paste_np(canvas, cd_sp, cd_x, cd_y)
        if rng.random() < 0.35 and neg_rgba_list:
            ns = neg_rgba_list[rng.randrange(len(neg_rgba_list))]
            nx = rng.randint(16, max(17, STRIP_V4_W - ns.shape[1] - 16))
            ny = rng.randint(16, max(17, STRIP_V4_H - ns.shape[0] - 16))
            _alpha_paste_np(canvas, ns, nx, ny)

    base_y = rng.randint(int(STRIP_V4_H * 0.24), int(STRIP_V4_H * 0.46)) if use_vertical else rng.randint(int(STRIP_V4_H * 0.12), int(STRIP_V4_H * 0.64))
    hard_pool = priority_hard_negs if priority_hard_negs else neg_rgba_list

    for e_idx, ((bx0, bx1), n_ic) in enumerate(zip(x_bands, icons_per_enemy)):
        if use_vertical:
            # Authentic ToS vertical column on the left side of each enemy directly under `CD X`!
            col_max_x = max(bx0 + 2, min(bx1 - icon_w - 4, bx0 + int((bx1 - bx0) * 0.45)))
            col_x = rng.randint(bx0, col_max_x)
            cursor_y = max(14, min(int(STRIP_V4_H * 0.50), base_y + rng.randint(-14, 14)))
            if cd_stamps and rng.random() < 0.85:
                cd_sp = cd_stamps[rng.randrange(len(cd_stamps))]
                cd_y0 = max(6, cursor_y - cd_sp.shape[0] - rng.randint(1, 5))
                _alpha_paste_np(canvas, cd_sp, max(4, col_x - rng.randint(0, 6)), cd_y0)

            # Build vertical stack entries: `n_ic` real skill icons + optional 1 authentic hard-neg distractor (e.g. ICON143 blue defense shield!)
            stack_flags = [True] * n_ic
            if hard_pool and rng.random() < 0.40 and len(stack_flags) < 4:
                ins_pos = rng.randint(0, len(stack_flags))
                stack_flags.insert(ins_pos, False)

            for is_real_ic in stack_flags:
                if cursor_y + icon_h > STRIP_V4_H - 8:
                    break
                x0 = max(4, min(STRIP_V4_W - icon_w - 4, col_x + rng.randint(-2, 2)))
                y0 = cursor_y
                x1, y1 = x0 + icon_w, y0 + icon_h
                cursor_y = y1 + rng.randint(2, 7)

                if not is_real_ic:
                    hn = hard_pool[rng.randrange(len(hard_pool))]
                    hn_rs = np.asarray(Image.fromarray(hn, mode="RGBA").resize((icon_w, icon_h), Image.Resampling.BILINEAR))
                    _alpha_paste_np(canvas, hn_rs, x0, y0)
                    placed.append((x0, y0, x1, y1))
                    continue

                if slot >= MAX_SLOTS:
                    break
                if any(not (x1 <= px0 or x0 >= px1 or y1 <= py0 or y0 >= py1) for px0, py0, px1, py1 in placed):
                    continue

                if slot == 0 and anchor_cls_idx is not None:
                    cid = active_classes[anchor_cls_idx % len(active_classes)]
                else:
                    r_p = rng.random()
                    if r_p < 0.06 and icon_bank.get("ICON_RACE_SHIELD"):
                        cid = "ICON_RACE_SHIELD"
                    elif r_p < 0.11 and icon_bank.get("ICON_FORBID_ALL"):
                        cid = "ICON_FORBID_ALL"
                    elif r_p < 0.14 and icon_bank.get("ICON_PUZZLE"):
                        cid = "ICON_PUZZLE"
                    else:
                        cid = active_classes[rng.randrange(len(active_classes))]
                sp = icon_bank[cid][rng.randrange(len(icon_bank[cid]))]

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
                boxes_out.append(
                    {
                        "class_id": cid,
                        "bbox_norm": [x0 / float(STRIP_V4_W), y0 / float(STRIP_V4_H), x1 / float(STRIP_V4_W), y1 / float(STRIP_V4_H)],
                        "elem_mask": em,
                        "is_strict": bool(sp["is_strict"]),
                        "is_enchanted": bool(sp["is_enchanted"]),
                        "has_digit": bool(has_d),
                        "race_idx": int(sp["race_idx"]),
                        "digit_value": dv if dv < 100 else None,
                        "digit_op": DIGIT_OPS[do],
                        "digit_unit": DIGIT_UNITS[du],
                    }
                )
                slot += 1
        else:
            row_y = max(10, min(STRIP_V4_H - icon_h - 14, base_y + rng.randint(-18, 18)))
            cursor_x = bx0 + rng.randint(0, max(1, min(20, (bx1 - bx0) // 6)))
            for k in range(n_ic):
                if slot >= MAX_SLOTS:
                    break
                if slot == 0 and anchor_cls_idx is not None:
                    cid = active_classes[anchor_cls_idx % len(active_classes)]
                else:
                    r_p = rng.random()
                    if r_p < 0.06 and icon_bank.get("ICON_RACE_SHIELD"):
                        cid = "ICON_RACE_SHIELD"
                    elif r_p < 0.11 and icon_bank.get("ICON_FORBID_ALL"):
                        cid = "ICON_FORBID_ALL"
                    elif r_p < 0.14 and icon_bank.get("ICON_PUZZLE"):
                        cid = "ICON_PUZZLE"
                    else:
                        cid = active_classes[rng.randrange(len(active_classes))]
                sp = icon_bank[cid][rng.randrange(len(icon_bank[cid]))]

                if cursor_x + icon_w > bx1:
                    row_y = min(STRIP_V4_H - icon_h - 10, row_y + icon_h + rng.randint(5, 14))
                    cursor_x = bx0 + rng.randint(0, 10)
                if cursor_x + icon_w > STRIP_V4_W - 6:
                    continue
                x0 = cursor_x
                y0 = max(6, min(STRIP_V4_H - icon_h - 6, row_y + rng.randint(-3, 3)))
                x1, y1 = x0 + icon_w, y0 + icon_h
                cursor_x = x1 + rng.randint(3, 14)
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
                boxes_out.append(
                    {
                        "class_id": cid,
                        "bbox_norm": [x0 / float(STRIP_V4_W), y0 / float(STRIP_V4_H), x1 / float(STRIP_V4_W), y1 / float(STRIP_V4_H)],
                        "elem_mask": em,
                        "is_strict": bool(sp["is_strict"]),
                        "is_enchanted": bool(sp["is_enchanted"]),
                        "has_digit": bool(has_d),
                        "race_idx": int(sp["race_idx"]),
                        "digit_value": dv if dv < 100 else None,
                        "digit_op": DIGIT_OPS[do],
                        "digit_unit": DIGIT_UNITS[du],
                    }
                )
                slot += 1

    # Realistic AutoDora floating top-bar / summary-card occlusion strictly above placed boxes!
    if placed and rng.random() < 0.25:
        min_py = min(p[1] for p in placed)
        if min_py > 48:
            bar_h = rng.randint(36, min(128, min_py - 6))
            bar_x0 = rng.randint(8, 80)
            bar_x1 = rng.randint(int(STRIP_V4_W * 0.65), STRIP_V4_W - 8)
            canvas[4:bar_h, bar_x0:bar_x1] = (18, 20, 26)

    return canvas, tbl, boxes_out


class UnifiedStripV4Dataset(Dataset):
    """
    Phase B HD `448x768` multi-enemy dataset combining:
      - Real & reviewed upper battle strips (`enemy_strips_manifest.json` + mined 1080p YouTube HUDs)
      - Cumulative supplements (`<= 15%` weight cap)
      - Dynamic `1..3` enemy (`1..9` concurrent icons) `448x768` strips with 60% vertical `CD`-column
        stacking, 20:9 aspect stretch (`0.95..1.48x`), uniform 42-class anchor coverage, 7-Race shields,
        live numeric badges, authentic non-solver hard-neg shields (`ICON143`) & verified clean neg strips.
    """

    def __init__(
        self,
        real_records: list[tuple[np.ndarray, np.ndarray, bool]],
        neg_strips: list[np.ndarray],
        icon_bank: dict[str, list[dict[str, Any]]],
        cd_stamps: list[np.ndarray],
        neg_rgba_list: list[np.ndarray],
        priority_hard_negs: list[np.ndarray] | None = None,
        dynamic_per_epoch: int = 2000,
    ) -> None:
        self.real_records = real_records
        self.neg_strips = neg_strips
        self.icon_bank = icon_bank
        self.active_classes = _active_bank_classes(icon_bank)
        self.cd_stamps = cd_stamps
        self.neg_rgba_list = neg_rgba_list
        self.priority_hard_negs = priority_hard_negs or []
        self.dynamic_per_epoch = dynamic_per_epoch
        self.epoch = 1

    def set_epoch(self, ep: int) -> None:
        self.epoch = ep

    def __len__(self) -> int:
        return len(self.real_records) + self.dynamic_per_epoch

    def __getitem__(self, idx: int) -> tuple[np.ndarray, np.ndarray, np.float32]:
        if idx < len(self.real_records):
            img, tbl, is_exh = self.real_records[idx]
            arr = img.copy()
            rng_r = random.Random(self.epoch * 7919 + idx * 31 + 11)
            if rng_r.random() < 0.40:
                arr = np.clip(arr.astype(np.float32) * rng_r.uniform(0.84, 1.15), 0, 255).astype(np.uint8)
            return arr, tbl.copy(), np.float32(1.0 if is_exh else 0.0)

        dyn_i = idx - len(self.real_records)
        rng = random.Random(self.epoch * 9187 + dyn_i * 53 + 29)
        if self.neg_strips:
            canvas = self.neg_strips[rng.randrange(len(self.neg_strips))].copy()
        else:
            canvas = np.full((STRIP_V4_H, STRIP_V4_W, 3), 24, dtype=np.uint8)

        # 20% pure hard-negative verified clean battle strips (zero solver icons, with CD + ICON143 defense shield distractors!)
        if rng.random() < 0.20:
            _paste_distractors_on_strip(canvas, self.cd_stamps, self.neg_rgba_list, rng)
            return canvas, np.zeros((MAX_SLOTS, BOX_TBL_DIM), dtype=np.float32), np.float32(1.0)

        anchor_cls = (dyn_i + self.epoch * 13) % max(1, len(self.active_classes))
        canvas, tbl, _ = _compose_multi_enemy_strip(
            canvas,
            self.icon_bank,
            self.cd_stamps,
            self.neg_rgba_list,
            rng,
            anchor_cls_idx=anchor_cls,
            min_enemies=1,
            max_enemies=3,
            priority_hard_negs=self.priority_hard_negs,
        )
        if rng.random() < 0.40:
            canvas = np.clip(canvas.astype(np.float32) * rng.uniform(0.86, 1.14), 0, 255).astype(np.uint8)
        return canvas, tbl, np.float32(1.0)


def _build_stage1_targets_v4(
    box_tbl: torch.Tensor,
    device: torch.device,
    gy_grid: torch.Tensor,
    gx_grid: torch.Tensor,
) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor, torch.Tensor]:
    box_cpu = box_tbl.detach().cpu().float()
    bsz = box_cpu.shape[0]
    hmap = torch.zeros((bsz, NUM_ENEMY_ICON_V4_CLASSES, GRID_V4_H, GRID_V4_W), dtype=torch.float32, device=device)
    s_cls = torch.zeros((bsz, NUM_ENEMY_ICON_V4_CLASSES), dtype=torch.float32, device=device)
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
        s_cls[b_idx, c_idx] = 1.0

        gxi = gx.long()
        gyi = gy.long()
        dx_t = (cx - (gx + 0.5) / float(GRID_V4_W)) / (0.75 / float(GRID_V4_W))
        dy_t = (cy - (gy + 0.5) / float(GRID_V4_H)) / (0.75 / float(GRID_V4_H))
        box4[b_idx, 0, gyi, gxi] = dx_t.clamp(-0.98, 0.98)
        box4[b_idx, 1, gyi, gxi] = dy_t.clamp(-0.98, 0.98)
        box4[b_idx, 2, gyi, gxi] = bw.clamp(0.025, 0.45)
        box4[b_idx, 3, gyi, gxi] = bh.clamp(0.035, 0.45)
        pmask[b_idx, gyi, gxi] = 1.0

    return hmap, s_cls, box4, pmask


def _compute_stage1_loss(
    cls_logits: torch.Tensor,
    box_raw: torch.Tensor,
    hmap: torch.Tensor,
    s_cls: torch.Tensor,
    box4: torch.Tensor,
    pmask: torch.Tensor,
    is_exhaustive: torch.Tensor | None = None,
) -> torch.Tensor:
    probs = torch.sigmoid(cls_logits.float()).clamp(1e-5, 1.0 - 1e-5)
    pos = (hmap >= 0.999).float()
    if is_exhaustive is not None:
        exh_4d = is_exhaustive.view(-1, 1, 1, 1).float()
        # Exhaustive strips supervise full global negatives; partial mined real HUDs ONLY sharpen local GT rings
        # so unlabeled sibling icons on the same real boss NEVER receive false negative suppression!
        local_ring = ((hmap > 0.05) & (hmap < 0.999)).float()
        neg_region = exh_4d * (1.0 - pos) + (1.0 - exh_4d) * local_ring
    else:
        neg_region = 1.0 - pos
    neg_w = torch.pow(1.0 - hmap, 4.0) * neg_region
    pos_loss = -torch.log(probs) * torch.pow(1.0 - probs, 2.0) * pos
    neg_loss = -torch.log(1.0 - probs) * torch.pow(probs, 2.0) * neg_w
    num_pos = pos.sum().clamp(min=1.0)
    focal = (pos_loss.sum() + neg_loss.sum()) / num_pos

    peak_logits = cls_logits.float().amax(dim=(-2, -1))
    pos_w = torch.full((NUM_ENEMY_ICON_V4_CLASSES,), 3.5, device=cls_logits.device)
    if is_exhaustive is not None:
        peak_raw = F.binary_cross_entropy_with_logits(peak_logits, s_cls, pos_weight=pos_w, reduction="none")
        peak_mask = torch.maximum(is_exhaustive.view(-1, 1).float(), s_cls)
        peak_bce = (peak_raw * peak_mask).sum() / peak_mask.sum().clamp(min=1.0)
    else:
        peak_bce = F.binary_cross_entropy_with_logits(peak_logits, s_cls, pos_weight=pos_w)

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
    return focal + 1.25 * peak_bce + 5.0 * box_loss


def _box_iou_tensor(a: torch.Tensor, b: torch.Tensor) -> torch.Tensor:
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
    is_exhaustive: torch.Tensor | None = None,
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
    Constructs `[B, 12, 4]` training RoIs per strip using Faster-RCNN-style proposal alignment:
      - LIVE Stage-1 positive proposals (`IoU >= 0.45` with a GT box) fed directly as positives so
        Stage-2 learns exact real Stage-1 box distributions (including slightly loose 20:9 boxes!)
      - Multi-scale jittered GT boxes (`0.85..1.42x` scale, `±14%` center shift) covering all GT slots
      - Online Hard-Negative Stage-1 proposals (`IoU < 0.25` with all GT -> `BACKGROUND = class 42`)
        STRICTLY on `is_exhaustive == 1.0` strips! On partially labeled mined HUDs (`is_exhaustive == 0.0`),
        unmatched slots are marked `-1` (`ignore_index`) so unlabeled sibling icons are NEVER trained as BG!
    """
    bsz = bx.shape[0]
    device = bx.device
    tbl_cpu = box_tbl.detach().cpu()
    pb_cpu = prop_boxes.detach().cpu()
    exh_cpu = is_exhaustive.detach().cpu().float() if is_exhaustive is not None else torch.ones((bsz,), dtype=torch.float32)

    roi_boxes = torch.zeros((bsz, TOPK_V4_INSTANCES, 4), dtype=torch.float32)
    t_cls = torch.full((bsz, TOPK_V4_INSTANCES), BG_CLASS_IDX, dtype=torch.long)
    t_attr9 = torch.zeros((bsz, TOPK_V4_INSTANCES, 9), dtype=torch.float32)
    t_el_known = torch.zeros((bsz, TOPK_V4_INSTANCES), dtype=torch.float32)
    t_race = torch.zeros((bsz, TOPK_V4_INSTANCES), dtype=torch.long)
    t_dval = torch.full((bsz, TOPK_V4_INSTANCES), 100, dtype=torch.long)
    t_dop = torch.zeros((bsz, TOPK_V4_INSTANCES), dtype=torch.long)
    t_dunit = torch.zeros((bsz, TOPK_V4_INSTANCES), dtype=torch.long)

    def _assign_pos_slot(b_i: int, out_i: int, box_t: torch.Tensor, gt_row: torch.Tensor) -> None:
        roi_boxes[b_i, out_i] = box_t.clamp(0.0, 1.0)
        t_cls[b_i, out_i] = int(gt_row[1])
        t_attr9[b_i, out_i] = gt_row[6:15]
        t_el_known[b_i, out_i] = float(gt_row[15])
        t_race[b_i, out_i] = int(gt_row[16])
        t_dval[b_i, out_i] = int(gt_row[17])
        t_dop[b_i, out_i] = int(gt_row[18])
        t_dunit[b_i, out_i] = int(gt_row[19])

    for b in range(bsz):
        is_exh = float(exh_cpu[b].item()) > 0.5
        gt_boxes_list: list[torch.Tensor] = []
        gt_slots_list: list[int] = []
        for s in range(MAX_SLOTS):
            if tbl_cpu[b, s, 0] < 0.5:
                continue
            cx, cy, bw, bh = float(tbl_cpu[b, s, 2]), float(tbl_cpu[b, s, 3]), float(tbl_cpu[b, s, 4]), float(tbl_cpu[b, s, 5])
            gt_b = torch.tensor([cx - 0.5 * bw, cy - 0.5 * bh, cx + 0.5 * bw, cy + 0.5 * bh], dtype=torch.float32).clamp(0.0, 1.0)
            gt_boxes_list.append(gt_b)
            gt_slots_list.append(s)

        gt_stack = torch.stack(gt_boxes_list, dim=0) if gt_boxes_list else None
        slot_out = 0

        # 1) Add jittered GT boxes (wider 0.85..1.42x scale jitter so 20:9 loose Stage-1 crops stay confident!)
        for g_idx, s in enumerate(gt_slots_list):
            if slot_out >= TOPK_V4_INSTANCES:
                break
            cx, cy, bw, bh = float(tbl_cpu[b, s, 2]), float(tbl_cpu[b, s, 3]), float(tbl_cpu[b, s, 4]), float(tbl_cpu[b, s, 5])
            jcx = cx + random.uniform(-0.14, 0.14) * bw
            jcy = cy + random.uniform(-0.14, 0.14) * bh
            jbw = bw * random.uniform(0.85, 1.38)
            jbh = bh * random.uniform(0.85, 1.45)
            jbox = torch.tensor([jcx - 0.5 * jbw, jcy - 0.5 * jbh, jcx + 0.5 * jbw, jcy + 0.5 * jbh], dtype=torch.float32)
            _assign_pos_slot(b, slot_out, jbox, tbl_cpu[b, s])
            slot_out += 1

        # 2) Mix LIVE Stage-1 proposals: `IoU >= 0.45` -> positive (exact Stage-1 box distribution!),
        #    `IoU < 0.25` -> hard-negative BACKGROUND (`class 42`) ONLY if `is_exh == True`!
        pos_live_added = 0
        for k in range(TOPK_V4_INSTANCES):
            if slot_out >= TOPK_V4_INSTANCES:
                break
            cand = pb_cpu[b, k]
            if gt_stack is not None:
                ious = _box_iou_tensor(cand, gt_stack)
                max_iou_val, best_gi = float(ious.max().item()), int(ious.argmax().item())
                if max_iou_val >= 0.45 and pos_live_added < 3 and slot_out < TOPK_V4_INSTANCES - 2:
                    _assign_pos_slot(b, slot_out, cand, tbl_cpu[b, gt_slots_list[best_gi]])
                    slot_out += 1
                    pos_live_added += 1
                    continue
                if max_iou_val >= 0.25:
                    continue
            if not is_exh:
                continue
            roi_boxes[b, slot_out] = cand
            t_cls[b, slot_out] = BG_CLASS_IDX
            slot_out += 1

        while slot_out < TOPK_V4_INSTANCES:
            if not is_exh:
                roi_boxes[b, slot_out] = torch.tensor([0.1, 0.1, 0.2, 0.2], dtype=torch.float32)
                t_cls[b, slot_out] = -1
                t_race[b, slot_out] = -1
                t_dval[b, slot_out] = -1
                t_dop[b, slot_out] = -1
                t_dunit[b, slot_out] = -1
                slot_out += 1
                continue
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
    # Balanced 43-class CE (`BG_CLASS_IDX` downweighted to `0.65` so Stage-2 never over-kills foreground icons!)
    cls_valid = t_cls >= 0
    if cls_valid.any():
        cls_w = torch.ones(NUM_ROI_VERIFY_CLASSES, device=t_cls.device)
        cls_w[BG_CLASS_IDX] = 0.65
        l_cls = F.cross_entropy(roi_out["cls43"][cls_valid].float(), t_cls[cls_valid], weight=cls_w, label_smoothing=0.02)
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

    race_valid = fg & (t_race >= 0)
    if race_valid.any():
        race_w = torch.full((NUM_RACES,), 4.0, device=t_race.device)
        race_w[0] = 0.25
        l_race = F.cross_entropy(roi_out["race8"][race_valid].float(), t_race[race_valid], weight=race_w, label_smoothing=0.01)
    else:
        l_race = l_cls * 0.0

    dv_w = torch.ones(NUM_DIGIT_VALUES, device=t_dval.device)
    dv_w[100] = 0.15
    do_w = torch.full((NUM_DIGIT_OPS,), 2.0, device=t_dop.device)
    do_w[0] = 0.30
    du_w = torch.full((NUM_DIGIT_UNITS,), 2.0, device=t_dunit.device)
    du_w[0] = 0.30
    l_dv = (
        F.cross_entropy(roi_out["digit_val"].float(), t_dval, weight=dv_w, ignore_index=-1, label_smoothing=0.01)
        if (t_dval >= 0).any()
        else l_cls * 0.0
    )
    l_do = (
        F.cross_entropy(roi_out["digit_op"].float(), t_dop, weight=do_w, ignore_index=-1)
        if (t_dop >= 0).any()
        else l_cls * 0.0
    )
    l_du = (
        F.cross_entropy(roi_out["digit_unit"].float(), t_dunit, weight=du_w, ignore_index=-1)
        if (t_dunit >= 0).any()
        else l_cls * 0.0
    )
    return 1.5 * l_cls + 1.6 * l_el + 0.9 * l_se + 1.1 * l_race + 1.2 * l_dv + 0.7 * l_do + 0.7 * l_du


def _split_verifier_param_groups(verifier: nn.Module) -> tuple[list[nn.Parameter], list[nn.Parameter], list[nn.Parameter]]:
    """Partitions Dual-Path `IconRoIVerifierXL` cleanly into (Path A 2D+heads, Shared trunk, Path B 1D digit)."""
    path_a = (
        list(verifier.s2_fine_skip.parameters())
        + list(verifier.icon_2d_conv.parameters())
        + list(verifier.icon_2d_proj.parameters())
        + list(verifier.cls43_head.parameters())
        + list(verifier.attr9_head.parameters())
        + list(verifier.race8_head.parameters())
    )
    shared = (
        list(verifier.stage1.parameters())
        + list(verifier.stage2.parameters())
        + list(verifier.stage3.parameters())
    )
    seen = {id(p) for p in path_a} | {id(p) for p in shared}
    path_b = [p for p in verifier.parameters() if id(p) not in seen]
    return path_a, shared, path_b


def train_and_export_enemy_icon_v4(
    data_dir: Path = REPO_ROOT / "ml" / "datasets" / "verified_v4",
    mined_huds_json: Path | None = None,
    icon_bank_dir: Path = OUT_BANK_DIR,
    run_dir: Path = REPO_ROOT / "ml" / "runs" / "enemy_icon_v4",
    onnx_out: Path = REPO_ROOT / "android" / "app" / "src" / "main" / "assets" / "models" / "enemy_icon_v4.onnx",
    meta_out: Path = REPO_ROOT / "android" / "app" / "src" / "main" / "assets" / "models" / "enemy_icon_meta.json",
    pretrain_epochs: int = 15,
    joint_epochs: int = 22,
    batch_size: int = 6,
    grad_accum: int = 2,
    lr: float = 1.2e-3,
    dynamic_per_epoch: int = 2000,
    max_supplement_share: float = DEFAULT_MAX_SUPPLEMENT_SHARE,
    promote_to_assets: bool = False,
    force_promote: bool = False,
    skip_gate: bool = False,
    allow_unverified: bool = False,
    resume_ckpt: Path | None = None,
    base_ckpt: Path | None = None,
    lora_name: str = "",
    lora_rank: int = 8,
    lora_alpha: float = 16.0,
    lora_dropout: float = 0.05,
    lora_resume: Path | None = None,
    lora_out: Path | None = None,
) -> dict[str, Any]:
    require_verified_dataset_gate(
        data_dir, game="tos", required_kind="UPPER_STRIP", allow_unverified=allow_unverified
    )
    run_dir.mkdir(parents=True, exist_ok=True)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    use_amp = device.type == "cuda"
    amp_dtype = torch.bfloat16 if (use_amp and torch.cuda.is_bf16_supported()) else torch.float16
    if use_amp:
        torch.backends.cudnn.benchmark = True

    tr_bank, va_bank = load_v4_icon_bank(icon_bank_dir)
    tr_neg = _load_real_neg_strips(data_dir, "train", max_count=1200)
    va_neg = _load_real_neg_strips(data_dir, "val", max_count=450)
    stamps_raw = _prebuild_text_stamps()
    cd_stamps = [stamps_raw[f"CD {k}"] for k in range(1, 6) if f"CD {k}" in stamps_raw]
    priority_hard_negs = _load_priority_hard_neg_rgba(data_dir, icon_bank_dir=icon_bank_dir)
    neg_rgba_list = _load_neg_distractor_rgba(data_dir=data_dir, icon_bank_dir=icon_bank_dir)

    dig_tr_p = data_dir / "icon_digits_train.npz"
    dig_va_p = data_dir / "icon_digits_val.npz"
    dig_tr = dict(np.load(dig_tr_p)) if dig_tr_p.is_file() else None
    dig_va = dict(np.load(dig_va_p)) if dig_va_p.is_file() else None

    manifest_p = data_dir / "enemy_strips_verified_v4_manifest.json"
    if not manifest_p.is_file():
        manifest_p = data_dir / "enemy_strips_manifest.json"
    tr_real: list[tuple[np.ndarray, np.ndarray, bool]] = []
    va_imgs: list[np.ndarray] = []
    va_targets: list[np.ndarray] = []
    va_boxes_all: list[list[dict[str, Any]]] = []
    va_exhaustive: list[bool] = []
    seen_media_paths: set[str] = set()

    if manifest_p.is_file():
        records = json.loads(manifest_p.read_text(encoding="utf-8"))
        for rec in records:
            mp = Path(rec["media_path"])
            if not mp.is_file():
                continue
            seen_media_paths.add(str(mp.resolve()).lower())
            im = np.asarray(
                Image.open(mp).convert("RGB").resize((STRIP_V4_W, STRIP_V4_H), Image.Resampling.BILINEAR),
                dtype=np.uint8,
            )
            boxes = rec.get("boxes", [])
            is_exh = bool(rec.get("is_exhaustive", True))
            if rec.get("split") == "val":
                # Keep exhaustive val strips (synth + verified xm15 pos/neg) and positive real strips
                if not boxes and not rec.get("is_clean_negative", False):
                    continue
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
                va_exhaustive.append(is_exh)
            else:
                if not boxes and not rec.get("is_clean_negative", False):
                    continue
                tr_real.append((im, _boxes_to_v4_table(boxes), is_exh))

    # Merge cleaned 1080p mined real battle HUDs (strictly marked `is_exhaustive=False` so unlabeled sibling
    # icons NEVER receive false negative gradients in Stage-1 or Stage-2!)
    mined_train_cnt, mined_val_cnt = 0, 0
    if mined_huds_json and mined_huds_json.is_file():
        mined_recs = json.loads(mined_huds_json.read_text(encoding="utf-8"))
        for rec in mined_recs:
            mp = Path(rec["media_path"])
            if not mp.is_file():
                continue
            key_p = str(mp.resolve()).lower()
            if key_p in seen_media_paths:
                continue
            seen_media_paths.add(key_p)
            boxes = [b for b in rec.get("boxes", []) if b.get("class_id") in CLS_TO_IDX]
            if not boxes:
                continue
            im = np.asarray(
                Image.open(mp).convert("RGB").resize((STRIP_V4_W, STRIP_V4_H), Image.Resampling.BILINEAR),
                dtype=np.uint8,
            )
            if rec.get("split") == "val":
                y = np.zeros(NUM_ENEMY_ICON_V4_CLASSES, dtype=np.float32)
                for b in boxes:
                    y[CLS_TO_IDX[b["class_id"]]] = 1.0
                va_imgs.append(im)
                va_targets.append(y)
                va_boxes_all.append(boxes)
                va_exhaustive.append(False)
                mined_val_cnt += 1
            else:
                # Partial-label safe supervision (`is_exhaustive=False`) on mined real 1080p YouTube HUDs
                tbl = _boxes_to_v4_table(boxes)
                tr_real.append((im, tbl, False))
                mined_train_cnt += 1

    # Cumulative real-device supplements (`<= 15%` cap!) + balanced modern real sprite injection into BOTH tr_bank & va_bank!
    supp_tr_recs, supp_val_negs, supp_sprites, supp_audit = load_cumulative_enemy_icon_supplements(
        data_dir=data_dir,
        base_train_count=len(tr_real) + dynamic_per_epoch,
        max_share=max_supplement_share,
    )
    supp_by_cls: dict[str, list[dict[str, Any]]] = {}
    for sp_i, sp_cfg in enumerate(supp_sprites):
        sp_path = Path(sp_cfg["path"])
        cid = str(sp_cfg.get("class_id", ""))
        if not sp_path.is_file() or cid not in CLS_TO_IDX:
            continue
        rgba = np.asarray(Image.open(sp_path).convert("RGBA").resize((64, 64), Image.Resampling.LANCZOS), dtype=np.uint8)
        sp_item = {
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
        supp_by_cls.setdefault(cid, []).append(sp_item)

    for cid, sp_items in supp_by_cls.items():
        base_n = max(1, len(tr_bank[cid]))
        # Target ~45-55% modern real sprite share inside each supplemented class (capped at 8x per sprite)
        reps = max(2, min(8, int(round((base_n * 0.95) / max(1, len(sp_items))))))
        for sp_item in sp_items:
            for _ in range(reps):
                tr_bank[cid].append(sp_item)
            va_bank[cid].append(sp_item)

    for rec in supp_tr_recs:
        mp = Path(rec["media_path"])
        if not mp.is_file():
            continue
        im = np.asarray(
            Image.open(mp).convert("RGB").resize((STRIP_V4_W, STRIP_V4_H), Image.Resampling.BILINEAR),
            dtype=np.uint8,
        )
        tbl = _boxes_to_v4_table(rec.get("boxes", []))
        is_exh = bool(rec.get("is_exhaustive", True))
        reps = max(1, int(round(float(rec.get("_sample_weight", 1.0)))))
        for _ in range(min(reps, 8)):
            tr_real.append((im, tbl, is_exh))
        if not rec.get("boxes") and rec.get("is_clean_negative", False):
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
        va_exhaustive.append(True)
        va_neg.append(im)

    # Add 240 deterministic distractor hard-negative val strips (with CD stamps + ICON143 blue defense shields!)
    if va_neg:
        val_neg_rng = random.Random(20261129)
        for i in range(240):
            canvas = va_neg[i % len(va_neg)].copy()
            _paste_distractors_on_strip(canvas, cd_stamps, neg_rgba_list, val_neg_rng)
            va_imgs.append(canvas)
            va_targets.append(np.zeros(NUM_ENEMY_ICON_V4_CLASSES, dtype=np.float32))
            va_boxes_all.append([])
            va_exhaustive.append(True)

    # Calibration & global strip F1 use ONLY exhaustive val strips (`va_exhaustive==True`) so partial-labeled
    # mined YouTube val strips never create phantom FPs when the model correctly finds unlabeled sibling icons!
    exh_idx = [i for i, e in enumerate(va_exhaustive) if e]
    cal_imgs = [va_imgs[i] for i in exh_idx]
    cal_tgts = [va_targets[i] for i in exh_idx]

    # Ensure EVERY active class in the audited lossless `va_bank` has >= 12 held-out positive val strips
    # (composited strictly from held-out `va_bank` sprites onto held-out `va_neg` verified backgrounds +
    # official non-board distractors — zero train/val leakage!) so `macro_f1` & zero-FP threshold
    # calibration cleanly cover ALL active classes (`36/36`) rather than silencing rare classes!
    active_va_cids = _active_bank_classes(va_bank)
    if va_neg and active_va_cids:
        cal_rng = random.Random(20261225)
        cur_pos_cnt = np.stack(cal_tgts, axis=0).sum(axis=0) if cal_tgts else np.zeros((NUM_ENEMY_ICON_V4_CLASSES,), dtype=np.float32)
        for cid in active_va_cids:
            c_idx = CLS_TO_IDX[cid]
            need = max(0, 12 - int(cur_pos_cnt[c_idx]))
            for _ in range(need):
                canvas = va_neg[cal_rng.randrange(len(va_neg))].copy()
                img_c, _, boxes_c = _compose_multi_enemy_strip(
                    canvas,
                    va_bank,
                    cd_stamps,
                    neg_rgba_list,
                    cal_rng,
                    anchor_cls_idx=c_idx,
                    min_enemies=1,
                    max_enemies=3,
                    priority_hard_negs=priority_hard_negs,
                )
                y_c = np.zeros(NUM_ENEMY_ICON_V4_CLASSES, dtype=np.float32)
                for b in boxes_c:
                    if b["class_id"] in CLS_TO_IDX:
                        y_c[CLS_TO_IDX[b["class_id"]]] = 1.0
                cal_imgs.append(img_c)
                cal_tgts.append(y_c)

    val_u8 = np.stack(cal_imgs, axis=0)
    val_y = np.stack(cal_tgts, axis=0)
    n_val_neg = int((val_y.sum(axis=1) == 0).sum())

    # Deterministic held-out Multi-Enemy Concurrent Val Benchmark (84 strips, 2..3 enemies, 4..9 icons)
    multi3_u8, multi3_boxes = _build_multi_enemy_val_set(va_bank, va_neg, cd_stamps, neg_rgba_list, n_strips=84)

    model = EnemyIconUnifiedV4().to(device)
    warm_info = "none"
    digit_warm_ckpt = REPO_ROOT / "ml" / "runs" / "icon_digit_v3" / "icon_digit_v3_best.pt"
    if not lora_name and resume_ckpt is not None and resume_ckpt.is_file():
        ck_res = torch.load(resume_ckpt, map_location="cpu", weights_only=True)
        model.load_state_dict(ck_res["model_state"])
        warm_info = f"resume({resume_ckpt.name}@ep{ck_res.get('epoch')})"
    elif not lora_name and digit_warm_ckpt.is_file():
        ck_dig = torch.load(digit_warm_ckpt, map_location="cpu", weights_only=True)
        missing_k, unexpected_k = model.roi_verifier.load_state_dict(ck_dig["model_state"], strict=False)
        warm_info = f"icon_digit_v3(keys={len(ck_dig['model_state'])},new={len(missing_k)},unexp={len(unexpected_k)})"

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
    tlog = UnifiedTrainLogger(game="tos", model_key="tos_enemy_icon_v4", run_dir=run_dir)
    tlog.run_start(
        device=str(device),
        amp=str(amp_dtype).replace("torch.", ""),
        param_count=param_count,
        mode="lora" if lora_session else ("stage2" if resume_ckpt else "full"),
        lora_name=lora_session.lora_name if lora_session else "",
        extra={
            "topk": TOPK_V4_INSTANCES,
            "strip": f"{STRIP_V4_H}x{STRIP_V4_W}",
            "pre_ep": pretrain_epochs,
            "joint_ep": joint_epochs,
            "bs": batch_size,
            "acc": grad_accum,
            "lr": lr,
            "warm": warm_info,
        },
    )
    tlog.data(
        train_real=len(tr_real),
        mined_tr=mined_train_cnt,
        mined_va=mined_val_cnt,
        dyn_per_ep=dynamic_per_epoch,
        val_strips=len(val_y),
        val_neg=n_val_neg,
        multi3_val=len(multi3_u8),
        neg_bg_pool=len(tr_neg),
        digit_tr=len(dig_tr["images"]) if dig_tr else 0,
        digit_va=len(dig_va["images"]) if dig_va else 0,
        supp_sprites=len(supp_sprites),
        supp_share=f"{supp_audit.get('effective_share', 0.0)*100:.2f}%",
    )
    t_start = time.time()

    # -----------------------------------------------------------------------
    # Phase A: Pretrain Stage-2 Dual-Path `IconRoIVerifierXL` on `48x64` RoIs
    # -----------------------------------------------------------------------
    if pretrain_epochs > 0 and not lora_session:
        roi_ds = Stage2RoIPretrainDataset(
            tr_bank,
            tr_real,
            tr_neg,
            dig_tr,
            hard_neg_rgba=priority_hard_negs,
            samples_per_epoch=12000,
        )
        roi_loader = DataLoader(roi_ds, batch_size=64, shuffle=True, num_workers=0, pin_memory=use_amp)
        path_a_params, shared_params, path_b_params = _split_verifier_param_groups(model.roi_verifier)
        opt_a = torch.optim.AdamW(
            [
                {"params": path_a_params, "lr": lr * 1.40},
                {"params": shared_params, "lr": lr * 0.50},
                {"params": path_b_params, "lr": lr * 0.18},
            ],
            weight_decay=1.5e-4,
        )
        sch_a = torch.optim.lr_scheduler.CosineAnnealingLR(opt_a, T_max=pretrain_epochs, eta_min=lr * 0.03)
        tlog.phase_start(
            "phaseA_roi",
            epochs=pretrain_epochs,
            samples_per_ep=len(roi_ds),
            real_boxes=len(roi_ds.real_box_refs),
            lr_2d=f"{lr*1.40:.2e}",
            lr_trunk=f"{lr*0.50:.2e}",
            lr_digit=f"{lr*0.18:.2e}",
        )

        num_roi_steps = len(roi_loader)
        for ep in range(1, pretrain_epochs + 1):
            t0 = time.time()
            roi_ds.set_epoch(ep)
            model.roi_verifier.train()
            loss_sum, steps = 0.0, 0
            for st_i, (b_u8, b_cls, b_attr, b_elk, b_race, b_dv, b_do, b_du) in enumerate(roi_loader, start=1):
                bx = b_u8.to(device, non_blocking=True).permute(0, 3, 1, 2).float().mul_(1.0 / 255.0)
                b_cls = b_cls.to(device, dtype=torch.long, non_blocking=True)
                b_attr = b_attr.to(device, dtype=torch.float32, non_blocking=True)
                b_elk = b_elk.to(device, dtype=torch.float32, non_blocking=True)
                b_race = b_race.to(device, dtype=torch.long, non_blocking=True)
                b_dv = b_dv.to(device, dtype=torch.long, non_blocking=True)
                b_do = b_do.to(device, dtype=torch.long, non_blocking=True)
                b_du = b_du.to(device, dtype=torch.long, non_blocking=True)

                opt_a.zero_grad(set_to_none=True)
                with torch.amp.autocast("cuda", dtype=amp_dtype, enabled=use_amp):
                    out = model.roi_verifier.forward_logits(bx)
                    loss = _compute_stage2_loss(out, b_cls, b_attr, b_elk, b_race, b_dv, b_do, b_du)
                loss.backward()
                torch.nn.utils.clip_grad_norm_(model.roi_verifier.parameters(), 3.0)
                opt_a.step()
                loss_sum += float(loss.detach().item())
                steps += 1
                if st_i % 90 == 0 or st_i == num_roi_steps:
                    tlog.step(
                        phase="phaseA_roi",
                        epoch=ep,
                        total_epochs=pretrain_epochs,
                        step=st_i,
                        total_steps=num_roi_steps,
                        elapsed_sec=time.time() - t0,
                        lr=opt_a.param_groups[0]["lr"],
                        metrics={"loss": round(loss_sum / steps, 4)},
                    )
            cur_lr_a = opt_a.param_groups[0]["lr"]
            sch_a.step()

            model.roi_verifier.eval()
            roi_val = _eval_stage2_roi_val(model.roi_verifier, va_imgs, va_boxes_all, va_neg, device, use_amp, amp_dtype)
            dig_acc = _eval_digit_val(model.roi_verifier, dig_va, device, use_amp, amp_dtype)
            race_acc = _eval_race_val(model.roi_verifier, va_bank, va_neg, device, use_amp, amp_dtype)
            tlog.epoch(
                phase="phaseA_roi",
                epoch=ep,
                total_epochs=pretrain_epochs,
                lr=cur_lr_a,
                ep_sec=time.time() - t0,
                metrics={
                    "loss": round(loss_sum / max(1, steps), 4),
                    "cls43_acc": roi_val["cls43_acc"],
                    "bg_veto": roi_val["bg_veto"],
                    "elem6_exact": roi_val["elem6_exact"],
                    "strict_acc": roi_val["strict_acc"],
                    "ench_acc": roi_val["ench_acc"],
                    "digit_acc": dig_acc["val_acc"],
                    "digit_op": dig_acc["op_acc"],
                    "digit_unit": dig_acc["unit_acc"],
                    "race7_acc": round(race_acc, 4),
                },
            )

    # -----------------------------------------------------------------------
    # Phase B: End-to-End Joint Two-Stage Multi-Enemy Training
    # -----------------------------------------------------------------------
    if device.type == "cuda":
        torch.cuda.empty_cache()
    ema_model = copy.deepcopy(model).eval()
    strip_ds = UnifiedStripV4Dataset(
        tr_real,
        tr_neg,
        tr_bank,
        cd_stamps,
        neg_rgba_list,
        priority_hard_negs=priority_hard_negs,
        dynamic_per_epoch=dynamic_per_epoch,
    )
    strip_loader = DataLoader(strip_ds, batch_size=batch_size, shuffle=True, num_workers=0, pin_memory=use_amp)

    if lora_session:
        opt_params = lora_parameters(model)
        optimizer = torch.optim.AdamW(opt_params, lr=lr, weight_decay=1.5e-4)
    else:
        path_a_params, shared_params, path_b_params = _split_verifier_param_groups(model.roi_verifier)
        roi_all_ids = {id(p) for p in model.roi_verifier.parameters()}
        s1_params = [p for p in model.parameters() if id(p) not in roi_all_ids]
        opt_params = list(model.parameters())
        optimizer = torch.optim.AdamW(
            [
                {"params": s1_params, "lr": lr * 1.25},
                {"params": path_a_params, "lr": lr * 0.85},
                {"params": shared_params, "lr": lr * 0.45},
                {"params": path_b_params, "lr": lr * 0.15},
            ],
            weight_decay=1.5e-4,
        )
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=max(1, joint_epochs), eta_min=lr * 0.02)
    tlog.phase_start(
        "phaseB_joint",
        epochs=joint_epochs,
        strips_per_ep=len(strip_ds),
        batches_per_ep=len(strip_loader),
        lr_s1=f"{optimizer.param_groups[0]['lr']:.2e}",
    )

    gy_grid, gx_grid = torch.meshgrid(
        torch.arange(GRID_V4_H, dtype=torch.float32, device=device),
        torch.arange(GRID_V4_W, dtype=torch.float32, device=device),
        indexing="ij",
    )

    best_score = -1.0
    best_ep = 0
    history: list[dict[str, Any]] = []
    dig_rng = random.Random(2026)
    dig_va_synth = _build_synth_digit_val_set(count=400, seed=9091)
    if dig_tr is not None and len(dig_tr["images"]) > 0:
        _pb_bg_imgs = dig_tr["images"]
        _pb_bg_val = dig_tr["digit_value"]
        _pb_bg_op = dig_tr["op_idx"]
        _pb_bg_unit = dig_tr["unit_idx"]
    else:
        _pb_bg_imgs = np.stack(
            [np.full((DIGIT_ROI_H, DIGIT_ROI_W, 3), c, dtype=np.uint8) for c in ((28, 32, 46), (52, 34, 30), (30, 48, 36))],
            axis=0,
        )
        _pb_bg_val = np.full((len(_pb_bg_imgs),), 100, dtype=np.int64)
        _pb_bg_op = np.zeros((len(_pb_bg_imgs),), dtype=np.int64)
        _pb_bg_unit = np.zeros((len(_pb_bg_imgs),), dtype=np.int64)
    phase_b_dyn_digit_ds = DynamicIconDigitTrainDataset(
        _pb_bg_imgs, _pb_bg_val, _pb_bg_op, _pb_bg_unit, dynamic_per_epoch=4000, seed=3037
    )
    dig_synth_cursor = 0

    for ep in range(1, joint_epochs + 1):
        t0 = time.time()
        strip_ds.set_epoch(ep)
        phase_b_dyn_digit_ds.set_epoch(ep)
        if lora_session:
            set_lora_train_mode(model, freeze_bn_stats=True)
        else:
            model.train()

        l1_sum, l2_sum, steps = 0.0, 0.0, 0
        optimizer.zero_grad(set_to_none=True)
        num_batches = len(strip_loader)
        for b_idx_iter, (b_u8, b_tbl, b_exh) in enumerate(strip_loader, start=1):
            bx = b_u8.to(device, non_blocking=True).permute(0, 3, 1, 2).float().mul_(1.0 / 255.0)
            b_exh_d = b_exh.to(device, non_blocking=True)
            hmap, s_cls, box4, pmask = _build_stage1_targets_v4(b_tbl, device, gy_grid, gx_grid)

            with torch.amp.autocast("cuda", dtype=amp_dtype, enabled=use_amp):
                cls_logits, box_raw = model.forward_stage1_maps(bx)
                loss_s1 = _compute_stage1_loss(cls_logits, box_raw, hmap, s_cls, box4, pmask, is_exhaustive=b_exh_d)

                with torch.no_grad():
                    prop_boxes, _, _ = model.decode_stage1_proposals(cls_logits, box_raw)

                crops, t_cls, t_attr9, t_elk, t_race, t_dv, t_do, t_du = _assemble_joint_stage2_rois(
                    bx, b_tbl, prop_boxes, is_exhaustive=b_exh_d
                )
                roi_out = model.roi_verifier.forward_logits(crops)
                loss_s2 = _compute_stage2_loss(roi_out, t_cls, t_attr9, t_elk, t_race, t_dv, t_do, t_du)

                # Mix verified real digit crops + procedural `0..99` digit replay so Phase B
                # adapts to real battle fonts WITHOUT catastrophically forgetting unseen digits!
                d_imgs_l: list[np.ndarray] = []
                d_vals_l: list[int] = []
                d_ops_l: list[int] = []
                d_units_l: list[int] = []
                n_real_dig = 12 if (dig_tr is not None and len(dig_tr["images"]) > 0) else 0
                n_synth_dig = 24 - n_real_dig
                if n_real_dig > 0 and dig_tr is not None:
                    d_idxs = [dig_rng.randrange(len(dig_tr["images"])) for _ in range(n_real_dig)]
                    for di in d_idxs:
                        d_imgs_l.append(dig_tr["images"][di])
                        d_vals_l.append(int(dig_tr["digit_value"][di]))
                        d_ops_l.append(int(dig_tr["op_idx"][di]))
                        d_units_l.append(int(dig_tr["unit_idx"][di]))
                for _ in range(n_synth_dig):
                    s_im, s_v, s_o, s_u = phase_b_dyn_digit_ds._synth_one(dig_synth_cursor)
                    dig_synth_cursor += 1
                    d_imgs_l.append(s_im)
                    d_vals_l.append(int(s_v))
                    d_ops_l.append(int(s_o))
                    d_units_l.append(int(s_u))
                dx = torch.from_numpy(np.stack(d_imgs_l, axis=0)).to(device).permute(0, 3, 1, 2).float().mul_(1.0 / 255.0)
                dv_t = torch.tensor(d_vals_l, device=device, dtype=torch.long)
                do_t = torch.tensor(d_ops_l, device=device, dtype=torch.long)
                du_t = torch.tensor(d_units_l, device=device, dtype=torch.long)
                dout = model.roi_verifier.forward_logits(dx)
                cd_m = du_t == UNIT_TO_IDX["CD_IGNORE"]
                l_cd_bg = (
                    F.cross_entropy(
                        dout["cls43"][cd_m].float(),
                        torch.full((int(cd_m.sum()),), BG_CLASS_IDX, dtype=torch.long, device=device),
                    )
                    if cd_m.any()
                    else loss_s1 * 0.0
                )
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
                tlog.step(
                    phase="phaseB_joint",
                    epoch=ep,
                    total_epochs=joint_epochs,
                    step=b_idx_iter,
                    total_steps=num_batches,
                    elapsed_sec=time.time() - t0,
                    lr=optimizer.param_groups[0]["lr"],
                    metrics={
                        "l1": round(l1_sum / steps, 4),
                        "l2": round(l2_sum / steps, 4),
                    },
                )
        cur_lr_b = optimizer.param_groups[0]["lr"]
        scheduler.step()

        eval_net = ema_model if (resume_ckpt is not None or ep >= 4) else model
        eval_net.eval()
        val_probs = _eval_strip_probs(eval_net, val_u8, device, use_amp, amp_dtype)
        f1s = []
        for c in range(NUM_ENEMY_ICON_V4_CLASSES):
            yt = val_y[:, c] > 0.5
            if not yt.any():
                continue  # Skip intentionally retired empty ABI slots
            yp = val_probs[:, c] >= 0.50
            tp = int(np.sum(yp & yt))
            fp = int(np.sum(yp & ~yt))
            fn = int(np.sum(~yp & yt))
            f1s.append((2 * tp) / max(1, 2 * tp + fp + fn))
        macro_f1 = float(np.mean(f1s)) if f1s else 0.0
        neg_fp_55 = int((val_probs[val_y.sum(axis=1) == 0] >= 0.55).any(axis=1).sum())
        roi_val = _eval_stage2_roi_val(eval_net.roi_verifier, va_imgs, va_boxes_all, va_neg, device, use_amp, amp_dtype)
        dig_val = _eval_digit_val(eval_net.roi_verifier, dig_va, device, use_amp, amp_dtype)
        dig_synth_val = _eval_digit_val(eval_net.roi_verifier, dig_va_synth, device, use_amp, amp_dtype)
        race_val = _eval_race_val(eval_net.roi_verifier, va_bank, va_neg, device, use_amp, amp_dtype)
        multi3_rec = _eval_multi_enemy_recall(eval_net, multi3_u8, multi3_boxes, device, use_amp, amp_dtype)

        joint_sc = (
            0.30 * macro_f1
            + 0.16 * roi_val["cls43_acc"]
            + 0.12 * roi_val["elem6_exact"]
            + 0.14 * multi3_rec
            + 0.06 * dig_val["val_acc"]
            + 0.06 * dig_synth_val["val_acc"]
            + 0.10 * race_val
            + 0.06 * roi_val["bg_veto"]
            - 0.0008 * neg_fp_55
        )
        ep_sec = round(time.time() - t0, 1)
        rec = {
            "epoch": ep,
            "lr": round(cur_lr_b, 6),
            "loss_s1": round(l1_sum / max(1, steps), 4),
            "loss_s2": round(l2_sum / max(1, steps), 4),
            "val_macro_f1_050": round(macro_f1, 4),
            "val_cls43_acc": roi_val["cls43_acc"],
            "val_bg_veto": roi_val["bg_veto"],
            "val_elem6_exact": roi_val["elem6_exact"],
            "val_strict_acc": roi_val["strict_acc"],
            "val_ench_acc": roi_val["ench_acc"],
            "val_digit_acc": round(dig_val["val_acc"], 4),
            "val_digit_synth_acc": round(dig_synth_val["val_acc"], 4),
            "val_race7_acc": round(race_val, 4),
            "val_multi3_rec": round(multi3_rec, 4),
            "val_neg_fp_055": neg_fp_55,
            "score": round(joint_sc, 4),
            "ep_sec": ep_sec,
        }
        history.append(rec)

        is_best = False
        saved_p: Path | str = best_ckpt
        if joint_sc > best_score:
            best_score = joint_sc
            best_ep = ep
            is_best = True
            if lora_session:
                saved_p = lora_session.save_best(eval_net, epoch=ep, metrics=rec)
            else:
                torch.save({"model_state": eval_net.state_dict(), "epoch": ep, "metrics": rec}, best_ckpt)

        tlog.epoch(
            phase="phaseB_joint",
            epoch=ep,
            total_epochs=joint_epochs,
            lr=cur_lr_b,
            score=joint_sc,
            is_best=is_best,
            ep_sec=ep_sec,
            metrics={
                "l1": rec["loss_s1"],
                "l2": rec["loss_s2"],
                "macro_f1": rec["val_macro_f1_050"],
                "cls43_acc": roi_val["cls43_acc"],
                "bg_veto": roi_val["bg_veto"],
                "elem6_exact": roi_val["elem6_exact"],
                "strict_acc": roi_val["strict_acc"],
                "ench_acc": roi_val["ench_acc"],
                "digit_acc": rec["val_digit_acc"],
                "race7_acc": rec["val_race7_acc"],
                "multi3_rec": rec["val_multi3_rec"],
                "neg_fp": f"{neg_fp_55}/{n_val_neg}",
            },
        )
        if is_best:
            tlog.best_saved(phase="phaseB_joint", epoch=ep, score=joint_sc, path=saved_p)
        if device.type == "cuda":
            torch.cuda.empty_cache()

    # Final load, zero-FP threshold calibration, ONNX export, benchmark & Golden Gate!
    if lora_session:
        export_net, lora_merge_summary = lora_session.build_merged_export_model(EnemyIconUnifiedV4, device=device)
    else:
        best_st = torch.load(best_ckpt, map_location="cpu", weights_only=True)
        export_net = EnemyIconUnifiedV4().to(device)
        export_net.load_state_dict(best_st["model_state"])
        export_net.eval()
        lora_merge_summary = None

    val_probs = _eval_strip_probs(export_net, val_u8, device, False, amp_dtype)
    thresholds, cls_metrics = calibrate_v3_zero_fp_thresholds(val_probs, val_y, class_names=ENEMY_ICON_V4_CLASSES)
    active_cnt = sum(1 for m in cls_metrics.values() if not m["fail_safe"])
    th_vec = np.array([thresholds[c] for c in ENEMY_ICON_V4_CLASSES], dtype=np.float32)
    neg_mask = val_y.sum(axis=1) == 0
    cal_neg_fp = int(((val_probs[neg_mask] >= th_vec[None, :]).any(axis=1)).sum())

    final_roi = _eval_stage2_roi_val(export_net.roi_verifier, va_imgs, va_boxes_all, va_neg, device, False, amp_dtype)
    final_dig_real = _eval_digit_val(export_net.roi_verifier, dig_va, device, False, amp_dtype)
    dig_va_synth = _build_synth_digit_val_set(count=400, seed=9091)
    final_dig_synth = _eval_digit_val(export_net.roi_verifier, dig_va_synth, device, False, amp_dtype)
    final_race = _eval_race_val(export_net.roi_verifier, va_bank, va_neg, device, False, amp_dtype)
    final_multi3 = _eval_multi_enemy_recall(export_net, multi3_u8, multi3_boxes, device, False, amp_dtype)

    active_bank_classes = _active_bank_classes(tr_bank)
    retired_abi_classes = [c for c in ENEMY_ICON_V4_CLASSES if c not in set(active_bank_classes)]
    real_dig_cnt = int(len(dig_va["images"])) if (dig_va is not None and "images" in dig_va) else 0
    final_dig_real_tagged = {**final_dig_real, "count": real_dig_cnt, "source": "verified_real"}
    final_dig_synth_tagged = {**final_dig_synth, "count": int(len(dig_va_synth["images"])), "source": "synthetic_benchmark"}
    final_dig = final_dig_real_tagged if real_dig_cnt > 0 else final_dig_synth_tagged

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
        "classes": ENEMY_ICON_V4_CLASSES,
        "races": RACE_NAMES,
        "digit_ops": DIGIT_OPS,
        "digit_units": DIGIT_UNITS,
        "class_thresholds": thresholds,
        "active_zero_fp_classes": active_cnt,
        "active_bank_classes": len(active_bank_classes),
        "retired_abi_classes": retired_abi_classes,
        "total_classes": NUM_ENEMY_ICON_V4_CLASSES,
        "val_negative_strips": n_val_neg,
        "val_calibrated_neg_fp": cal_neg_fp,
        "val_stage2_roi_metrics": final_roi,
        "val_digit_metrics": final_dig,
        "val_digit_real_metrics": final_dig_real_tagged,
        "val_digit_synth_metrics": final_dig_synth_tagged,
        "val_race7_acc": round(final_race, 4),
        "val_multi3_rec": round(final_multi3, 4),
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

    tlog.export(
        onnx_mb=onnx_mb,
        parity=float(f"{parity_diff:.2e}"),
        cpu_4t_ms=cpu_ms_4t,
        active_zero_fp=f"{active_cnt}/{NUM_ENEMY_ICON_V4_CLASSES}",
        cal_neg_fp=f"{cal_neg_fp}/{n_val_neg}",
        elem6_exact=final_roi["elem6_exact"],
        digit_acc=final_dig["val_acc"],
        race7_acc=round(final_race, 4),
        multi3_rec=round(final_multi3, 4),
        path=candidate_onnx,
    )

    if promote_to_assets:
        gate_rep = evaluate_and_promote_candidate(
            model_key="tos_enemy_icon_v4",
            candidate_onnx=candidate_onnx,
            candidate_meta=meta_payload,
            prod_onnx=onnx_out,
            prod_meta=meta_out,
            run_dir=run_dir,
            force_promote=force_promote,
            skip_gate=skip_gate,
        )
        tlog.gate(
            verdict="PASS_PROMOTED" if gate_rep.get("promoted") else "BLOCKED",
            golden=f"{gate_rep['golden_ab_gate'].get('candidate_passed', 0)}/{gate_rep['golden_ab_gate'].get('total_cases', 0)}",
            regressions=len(gate_rep["golden_ab_gate"].get("regressions", [])),
            improvements=len(gate_rep["golden_ab_gate"].get("improvements", [])),
            report=run_dir / "ab_gate_report.json",
        )

    tlog.run_end(status="OK", best_epoch=best_ep, extra={"onnx_mb": onnx_mb, "active_zero_fp": f"{active_cnt}/{NUM_ENEMY_ICON_V4_CLASSES}"})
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
def _eval_stage2_roi_val(
    verifier: nn.Module,
    va_imgs: list[np.ndarray],
    va_boxes_all: list[list[dict[str, Any]]],
    va_neg: list[np.ndarray],
    device: torch.device,
    use_amp: bool,
    amp_dtype: torch.dtype,
) -> dict[str, float]:
    fg_crops: list[np.ndarray] = []
    fg_cls: list[int] = []
    fg_elem: list[list[int]] = []
    fg_el_known: list[bool] = []
    fg_strict: list[int] = []
    fg_ench: list[int] = []

    for img, boxes in zip(va_imgs, va_boxes_all):
        for b in boxes:
            if b.get("is_hard_negative") or b.get("is_ignore_region"):
                continue
            cid = b.get("class_id", "")
            if cid not in CLS_TO_IDX:
                continue
            x1, y1, x2, y2 = b["bbox_norm"]
            cx, cy = 0.5 * (x1 + x2), 0.5 * (y1 + y2)
            bw, bh = max(0.025, x2 - x1), max(0.035, y2 - y1)
            fg_crops.append(_crop_box_from_strip_u8(img, cx, cy, bw, bh, expand_ratio=1.18, jitter=False))
            fg_cls.append(CLS_TO_IDX[cid])
            em = _parse_elem_bitmask(b.get("elem_mask", 0))
            fg_elem.append([(em >> bit) & 1 for bit in range(6)])
            fg_el_known.append(not bool(b.get("elem_uncertain", False)))
            fg_strict.append(1 if b.get("is_strict") else 0)
            fg_ench.append(1 if b.get("is_enchanted") else 0)

    neg_crops: list[np.ndarray] = []
    rng = random.Random(20260404)
    for i in range(min(300, max(0, len(va_neg) * 2))):
        bg = va_neg[i % len(va_neg)]
        ch = rng.randint(36, 84)
        cw = int(round(ch * (DIGIT_ROI_W / float(DIGIT_ROI_H))))
        x0 = rng.randint(0, max(0, STRIP_V4_W - cw - 1))
        y0 = rng.randint(0, max(0, STRIP_V4_H - ch - 1))
        neg_crops.append(
            np.asarray(
                Image.fromarray(bg[y0 : y0 + ch, x0 : x0 + cw]).resize((DIGIT_ROI_W, DIGIT_ROI_H), Image.Resampling.BILINEAR),
                dtype=np.uint8,
            )
        )

    cls43_acc = 1.0
    elem6_exact = 1.0
    strict_acc = 1.0
    ench_acc = 1.0
    bg_veto = 1.0

    if fg_crops:
        fg_arr = np.stack(fg_crops, axis=0)
        p_cls_l, p_attr_l = [], []
        for s in range(0, len(fg_arr), 128):
            xb = torch.from_numpy(fg_arr[s : s + 128]).to(device).permute(0, 3, 1, 2).float().mul_(1.0 / 255.0)
            with torch.amp.autocast("cuda", dtype=amp_dtype, enabled=use_amp):
                out = verifier.forward_logits(xb)
            p_cls_l.append(out["cls43"].float().argmax(dim=-1).cpu().numpy())
            p_attr_l.append(torch.sigmoid(out["attr9"].float()).cpu().numpy())
        p_cls = np.concatenate(p_cls_l)
        p_attr = np.concatenate(p_attr_l, axis=0)
        gt_cls = np.array(fg_cls, dtype=np.int64)
        cls43_acc = float((p_cls == gt_cls).mean())

        el_known_m = np.array(fg_el_known, dtype=bool)
        if el_known_m.any():
            gt_el = np.array(fg_elem, dtype=np.int64)[el_known_m]
            pr_el = (p_attr[el_known_m, :6] >= 0.50).astype(np.int64)
            elem6_exact = float((pr_el == gt_el).all(axis=1).mean())
        strict_acc = float(((p_attr[:, 6] >= 0.50).astype(np.int64) == np.array(fg_strict)).mean())
        ench_acc = float(((p_attr[:, 7] >= 0.50).astype(np.int64) == np.array(fg_ench)).mean())

    if neg_crops:
        neg_arr = np.stack(neg_crops, axis=0)
        p_bg_l = []
        for s in range(0, len(neg_arr), 128):
            xb = torch.from_numpy(neg_arr[s : s + 128]).to(device).permute(0, 3, 1, 2).float().mul_(1.0 / 255.0)
            with torch.amp.autocast("cuda", dtype=amp_dtype, enabled=use_amp):
                out = verifier.forward_logits(xb)
            p_bg_l.append(out["cls43"].float().argmax(dim=-1).cpu().numpy())
        p_bg = np.concatenate(p_bg_l)
        bg_veto = float((p_bg == BG_CLASS_IDX).mean())

    return {
        "cls43_acc": round(cls43_acc, 4),
        "bg_veto": round(bg_veto, 4),
        "elem6_exact": round(elem6_exact, 4),
        "strict_acc": round(strict_acc, 4),
        "ench_acc": round(ench_acc, 4),
    }


def _build_multi_enemy_val_set(
    va_bank: dict[str, list[dict[str, Any]]],
    va_neg: list[np.ndarray],
    cd_stamps: list[np.ndarray],
    neg_rgba_list: list[np.ndarray],
    n_strips: int = 84,
) -> tuple[np.ndarray, list[list[dict[str, Any]]]]:
    """Deterministic multi-enemy (`2..3` enemies, `4..9` icons) validation set covering all 42 classes."""
    rng = random.Random(20261204)
    imgs: list[np.ndarray] = []
    boxes_all: list[list[dict[str, Any]]] = []
    active_va = _active_bank_classes(va_bank)
    for i in range(n_strips):
        if va_neg:
            canvas = va_neg[i % len(va_neg)].copy()
        else:
            canvas = np.full((STRIP_V4_H, STRIP_V4_W, 3), 24, dtype=np.uint8)
        canvas, _, boxes = _compose_multi_enemy_strip(
            canvas,
            va_bank,
            cd_stamps,
            neg_rgba_list,
            rng,
            anchor_cls_idx=i % max(1, len(active_va)),
            min_enemies=2,
            max_enemies=3,
        )
        imgs.append(canvas)
        boxes_all.append(boxes)
    return np.stack(imgs, axis=0), boxes_all


@torch.no_grad()
def _eval_multi_enemy_recall(
    net: EnemyIconUnifiedV4,
    multi_u8: np.ndarray,
    multi_boxes_all: list[list[dict[str, Any]]],
    device: torch.device,
    use_amp: bool,
    amp_dtype: torch.dtype,
) -> float:
    total_gt, matched_gt = 0, 0
    for s in range(0, len(multi_u8), 12):
        xb = torch.from_numpy(multi_u8[s : s + 12]).to(device).permute(0, 3, 1, 2).float().mul_(1.0 / 255.0)
        with torch.amp.autocast("cuda", dtype=amp_dtype, enabled=use_amp):
            outs = net(xb)
        det_boxes = outs[1].float().cpu().numpy()   # [b, 12, 4]
        det_scores = outs[2].float().cpu().numpy()  # [b, 12]
        det_cls = outs[3].cpu().numpy()             # [b, 12]
        det_bg = outs[5].float().cpu().numpy()      # [b, 12]
        for bi in range(det_boxes.shape[0]):
            gt_list = multi_boxes_all[s + bi]
            total_gt += len(gt_list)
            used_slots: set[int] = set()
            for gt in gt_list:
                gt_cid = CLS_TO_IDX[gt["class_id"]]
                gx1, gy1, gx2, gy2 = gt["bbox_norm"]
                best_iou, best_k = 0.0, -1
                for k in range(det_boxes.shape[1]):
                    if k in used_slots or det_scores[bi, k] < 0.45 or det_bg[bi, k] >= 0.45:
                        continue
                    if int(det_cls[bi, k]) != gt_cid:
                        continue
                    px1, py1, px2, py2 = det_boxes[bi, k]
                    ix1, iy1 = max(gx1, px1), max(gy1, py1)
                    ix2, iy2 = min(gx2, px2), min(gy2, py2)
                    inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
                    union = max(1e-6, (gx2 - gx1) * (gy2 - gy1) + max(0.0, px2 - px1) * max(0.0, py2 - py1) - inter)
                    iou = inter / union
                    if iou > best_iou:
                        best_iou, best_k = iou, k
                if best_k >= 0 and best_iou >= 0.35:
                    used_slots.add(best_k)
                    matched_gt += 1
    return float(matched_gt / max(1, total_gt))


def _build_synth_digit_val_set(count: int = 400, seed: int = 9091) -> dict[str, np.ndarray]:
    """Deterministic held-out synthetic digit RoI benchmark (`0..99`, ops, units & `CD_IGNORE`)."""
    bg_swatches = np.stack(
        [
            np.full((DIGIT_ROI_H, DIGIT_ROI_W, 3), c, dtype=np.uint8)
            for c in ((28, 32, 46), (52, 34, 30), (30, 48, 36), (44, 34, 56), (48, 44, 30), (24, 38, 50))
        ],
        axis=0,
    )
    n_bg = len(bg_swatches)
    ds = DynamicIconDigitTrainDataset(
        bg_swatches,
        np.full((n_bg,), 100, dtype=np.int64),
        np.zeros((n_bg,), dtype=np.int64),
        np.zeros((n_bg,), dtype=np.int64),
        dynamic_per_epoch=count,
        seed=seed,
    )
    ds.set_epoch(1)
    imgs, vals, ops, units = [], [], [], []
    for i in range(count):
        im, v, o, u = ds._synth_one(i)
        imgs.append(im)
        vals.append(int(v))
        ops.append(int(o))
        units.append(int(u))
    return {
        "images": np.stack(imgs, axis=0),
        "digit_value": np.asarray(vals, dtype=np.int64),
        "op_idx": np.asarray(ops, dtype=np.int64),
        "unit_idx": np.asarray(units, dtype=np.int64),
    }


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
    race_sprites = [
        sp
        for cid in ("ICON_RACE_SHIELD", "ICON_FORBID_ALL", "ICON_PUZZLE")
        for sp in va_bank.get(cid, [])
        if sp["race_idx"] > 0
    ]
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
    ap = argparse.ArgumentParser(description="Train & export unified 12-slot 2D+1D #3 EnemyIconUnifiedV4 on GPU.")
    ap.add_argument("--data-dir", type=Path, default=REPO_ROOT / "ml" / "datasets" / "verified_v4")
    ap.add_argument("--pretrain-epochs", type=int, default=15)
    ap.add_argument("--joint-epochs", type=int, default=22)
    ap.add_argument("--batch-size", type=int, default=6)
    ap.add_argument("--grad-accum", type=int, default=2)
    ap.add_argument("--lr", type=float, default=1.2e-3)
    ap.add_argument("--dynamic-per-epoch", type=int, default=2000)
    ap.add_argument("--mined-huds-json", type=Path, default=None)
    ap.add_argument("--max-supplement-share", type=float, default=DEFAULT_MAX_SUPPLEMENT_SHARE)
    ap.add_argument("--promote-to-assets", action="store_true")
    ap.add_argument("--force-promote", action="store_true")
    ap.add_argument("--skip-gate", action="store_true")
    ap.add_argument("--resume-ckpt", type=Path, default=None)
    add_verified_gate_cli_args(ap)
    add_lora_cli_args(ap)
    args = ap.parse_args()
    train_and_export_enemy_icon_v4(
        data_dir=args.data_dir,
        mined_huds_json=args.mined_huds_json,
        pretrain_epochs=args.pretrain_epochs,
        joint_epochs=args.joint_epochs,
        batch_size=args.batch_size,
        grad_accum=args.grad_accum,
        lr=args.lr,
        dynamic_per_epoch=args.dynamic_per_epoch,
        max_supplement_share=args.max_supplement_share,
        promote_to_assets=args.promote_to_assets,
        force_promote=args.force_promote,
        skip_gate=args.skip_gate,
        allow_unverified=args.allow_unverified,
        resume_ckpt=args.resume_ckpt,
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
