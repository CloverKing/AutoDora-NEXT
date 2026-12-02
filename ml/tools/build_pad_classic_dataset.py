#!/usr/bin/env python3
"""
Build Zero-Leakage Classic Puzzle & Dragons Dual-Frame Dataset (`ml/datasets/pad_classic_v1/`)
==============================================================================================

Ingests:
  1. Real HD Classic P&D YouTube gameplay corpus (`backups/pad_classic_training_inbox/youtube_corpus_v1/`)
     across `6x5`, `7x6`, and `5x4` grids.
  2. Optional on-device exported Classic P&D ZIPs (`training_inbox/pad_classic/`, 4.0x weight!).

Pipeline:
  - Per-video radial orb-grid validation & sub-pixel margin snapper for dark wooden/charcoal
    Classic P&D checkerboards (demotes non-board menus/cards to `is_board = 0` hard negatives).
  - Multi-skin Classic P&D prelabeler with visual QA sheet (`qa_pad_classic_{train,val}.jpg`).
  - Strict `video_id` zero-leakage train/val split.
  - Classic P&D-faithful gimmick compositor (Jammer, authentic Skull Poison, Mortal Poison, Bomb,
    Top-Left Lock, Enhanced `+`, Minus `-`, Normal Blind, Turn-Counted Super Blind, Thorn `4%`,
    Nail Drop, Combo Drop / Edamame, Unmatchable Red-X, Cloud, Tape, Dual-Frame Roulette)
    strictly isolated per split, plus a 100% pure-real `boards_6x5_val_real.npz` benchmark!
"""

from __future__ import annotations

import argparse
import json
import math
import random
import sys
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from ml.pad_classic_schema import (  # noqa: E402
    PAD_CLASSIC_ELEMENT_TO_IDX,
    PAD_CLASSIC_FLAG_TO_IDX,
    PAD_CLASSIC_OUTPUT_DIM,
    PAD_CLASSIC_SLICE_ELEMENT,
    PAD_CLASSIC_SLICE_FLAGS,
)


def rgb_to_hsv_np(rgb: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    arr = rgb.astype(np.float32) / 255.0
    r, g, b = arr[..., 0], arr[..., 1], arr[..., 2]
    mx = np.maximum(np.maximum(r, g), b)
    mn = np.minimum(np.minimum(r, g), b)
    d = mx - mn
    s = np.where(mx > 1e-5, d / np.maximum(mx, 1e-5), 0.0)
    h = np.zeros_like(mx)
    nz = d > 1e-5
    mr = nz & (mx == r)
    mg = nz & (mx == g) & (~mr)
    mb = nz & (~mr) & (~mg)
    h[mr] = 60.0 * (((g[mr] - b[mr]) / d[mr]) % 6.0)
    h[mg] = 60.0 * (((b[mg] - r[mg]) / d[mg]) + 2.0)
    h[mb] = 60.0 * (((r[mb] - g[mb]) / d[mb]) + 4.0)
    h = np.where(h < 0.0, h + 360.0, h)
    return h, s, mx


def score_grid_orb_alignment(img_rgb: np.ndarray, cols: int = 6, rows: int = 5) -> float:
    """
    Scores how well an image aligns with a `cols x rows` Classic P&D orb grid:
    Classic P&D orbs sit on dark brown/charcoal checkerboard squares, so the cell center has
    distinctly higher chroma & brightness than the 4 outer cell corners!
    """
    tw, th = cols * 64, rows * 64
    if img_rgb.shape[0] != th or img_rgb.shape[1] != tw:
        img_rgb = np.array(Image.fromarray(img_rgb).resize((tw, th), Image.BILINEAR))
    arr = img_rgb.astype(np.float32) / 255.0
    mx = arr.max(axis=2)
    mn = arr.min(axis=2)
    chroma = mx - mn

    cells_c = chroma.reshape(rows, 64, cols, 64).transpose(0, 2, 1, 3).reshape(rows * cols, 64, 64)
    cells_v = mx.reshape(rows, 64, cols, 64).transpose(0, 2, 1, 3).reshape(rows * cols, 64, 64)

    yy, xx = np.ogrid[:64, :64]
    dist2 = (yy - 31.5) ** 2 + (xx - 31.5) ** 2
    core_m = dist2 <= 21.0 ** 2
    corner_m = dist2 >= 33.5 ** 2

    core_c = cells_c[:, core_m].mean(axis=1)
    corner_c = cells_c[:, corner_m].mean(axis=1)
    core_v = cells_v[:, core_m].mean(axis=1)
    corner_v = cells_v[:, corner_m].mean(axis=1)

    diff_c = core_c - corner_c
    diff_v = core_v - corner_v
    good_cells = int(((diff_c > 0.12) | ((diff_v > 0.18) & (corner_v < 0.45))).sum())
    frac_good = good_cells / float(rows * cols)
    mean_gain = float(np.clip(diff_c, -0.2, 0.7).mean() + 0.45 * np.clip(diff_v, -0.2, 0.7).mean())
    return mean_gain + 0.72 * frac_good


def _top_k_mean_align(imgs: list[np.ndarray], cols: int, rows: int, k: int = 4) -> float:
    scores = sorted((score_grid_orb_alignment(im, cols=cols, rows=rows) for im in imgs), reverse=True)
    return float(np.mean(scores[: min(k, len(scores))]))


def find_video_subcrop_snap(
    sample_imgs: list[np.ndarray],
    cols: int = 6,
    rows: int = 5,
) -> tuple[tuple[float, float, float, float], float]:
    base_score = _top_k_mean_align(sample_imgs, cols=cols, rows=rows, k=4)
    best_frac = (0.0, 0.0, 1.0, 1.0)
    best_score = base_score
    if base_score >= 1.02:
        return best_frac, best_score

    candidates = [
        (0.0, 0.0, 1.0, 1.0),
        (0.01, 0.01, 0.99, 0.99),
        (0.02, 0.02, 0.98, 0.98),
        (0.0, 0.04, 0.96, 1.0),
        (0.0, 0.06, 0.94, 0.99),
        (0.02, 0.05, 0.98, 0.99),
        (0.03, 0.03, 0.97, 0.97),
        (0.0, 0.0, 0.94, 0.95),
    ]
    H, W = sample_imgs[0].shape[:2]
    for fl, ft, fr, fb in candidates:
        x0, y0, x1, y1 = int(W * fl), int(H * ft), int(W * fr), int(H * fb)
        if x1 - x0 < 150 or y1 - y0 < 120:
            continue
        sc = _top_k_mean_align([im[y0:y1, x0:x1] for im in sample_imgs], cols=cols, rows=rows, k=4)
        if sc > best_score + 0.02:
            best_score = sc
            best_frac = (fl, ft, fr, fb)

    fl0, ft0, fr0, fb0 = best_frac
    for d in (-0.015, -0.008, 0.0, 0.008, 0.015):
        for dt in (-0.015, -0.008, 0.0, 0.008, 0.015):
            fl = max(0.0, min(0.14, fl0 + d * 0.5))
            ft = max(0.0, min(0.14, ft0 + dt))
            fr = max(0.84, min(1.0, fr0 + d))
            fb = max(0.86, min(1.0, fb0 + dt * 0.5))
            x0, y0, x1, y1 = int(W * fl), int(H * ft), int(W * fr), int(H * fb)
            if x1 - x0 < 150 or y1 - y0 < 120:
                continue
            sc = _top_k_mean_align([im[y0:y1, x0:x1] for im in sample_imgs], cols=cols, rows=rows, k=4)
            if sc > best_score + 0.004:
                best_score = sc
                best_frac = (fl, ft, fr, fb)

    return best_frac, best_score


def apply_frac_crop(
    img: np.ndarray,
    frac: tuple[float, float, float, float],
    out_w: int = 384,
    out_h: int = 320,
) -> np.ndarray:
    fl, ft, fr, fb = frac
    if fl == 0.0 and ft == 0.0 and fr == 1.0 and fb == 1.0 and img.shape[0] == out_h and img.shape[1] == out_w:
        return img
    H, W = img.shape[:2]
    x0, y0, x1, y1 = int(round(W * fl)), int(round(H * ft)), int(round(W * fr)), int(round(H * fb))
    return np.array(Image.fromarray(img[y0:y1, x0:x1]).resize((out_w, out_h), Image.LANCZOS))


# Precomputed geometric masks for 64x64 Classic P&D cell prelabeling
_YY, _XX = np.ogrid[:64, :64]
_DIST2 = (_YY - 31.5) ** 2 + (_XX - 31.5) ** 2
_CORE_MASK = _DIST2 <= 20.0 ** 2
_CORNER_MASK = _DIST2 >= 34.0 ** 2
_DIAG1_IN = np.zeros((64, 64), dtype=bool)
_DIAG2_IN = np.zeros((64, 64), dtype=bool)
for _k in range(16, 48):
    for _o in range(-2, 3):
        if 0 <= _k + _o < 64:
            if (_k - 31.5) ** 2 + ((_k + _o) - 31.5) ** 2 <= 21.0 ** 2:
                _DIAG1_IN[_k, _k + _o] = True
            if (_k - 31.5) ** 2 + ((63 - (_k + _o)) - 31.5) ** 2 <= 21.0 ** 2:
                _DIAG2_IN[_k, 63 - (_k + _o)] = True


def prelabel_real_pad_classic_board(
    img_a: np.ndarray,
    img_b: np.ndarray,
    rows: int = 5,
    cols: int = 6,
) -> tuple[np.ndarray, np.ndarray, dict[str, int]]:
    """
    Calibrated multi-skin Classic P&D prelabeler.
    Uses chroma (`V * S`) rather than raw `S` near black so dark/blind cells never blow up!
    Returns `(target [R*C, 25], mask [R*C, 25], stats_dict)`.
    """
    n_cells = rows * cols
    tgt = np.zeros((n_cells, PAD_CLASSIC_OUTPUT_DIM), dtype=np.float32)
    msk = np.zeros((n_cells, PAD_CLASSIC_OUTPUT_DIM), dtype=np.float32)

    ha, sa, va = rgb_to_hsv_np(img_a)
    hb, sb, vb = rgb_to_hsv_np(img_b)
    diff_ab = np.abs(img_b.astype(np.float32) - img_a.astype(np.float32)).mean(axis=2)

    stats = {
        "valid_cells": 0, "blank_cells": 0, "locked": 0, "thorn": 0,
        "enhanced": 0, "minus": 0, "blind": 0, "super_blind": 0, "roulette": 0,
    }
    el_a_list: list[int] = []
    el_b_list: list[int] = []

    def classify_cell_basic(h_cell, s_cell, v_cell, rgb_cell) -> tuple[int, bool, dict[str, bool]]:
        core_h = h_cell[_CORE_MASK]
        core_s = s_cell[_CORE_MASK]
        core_v = v_cell[_CORE_MASK]
        core_c = core_v * core_s  # chroma (stable near black!)

        mean_c = float(core_c.mean())
        mean_v = float(core_v.mean())
        core_std = float(rgb_cell[12:52, 12:52].astype(np.float32).std() / 255.0)
        corner_v = float(v_cell[_CORNER_MASK].mean())

        # Empty/cleared dark checkerboard square during combo cascade -> mask out!
        if mean_c < 0.08 and core_std < 0.055 and 0.14 < mean_v < 0.52:
            return PAD_CLASSIC_ELEMENT_TO_IDX["UNKNOWN"], False, {}

        # Cloud check (bright white puffy cover)
        bright_white = float(((core_v > 0.84) & (core_c < 0.13)).mean())
        is_cloud = bright_white >= 0.70 and mean_v > 0.82 and mean_c < 0.14
        if is_cloud:
            return PAD_CLASSIC_ELEMENT_TO_IDX["HIDDEN"], True, {"CLOUD": True}

        # Dark / Blind vs Super Blind check (chroma-safe! Also catches Blinded Enhanced Hearts with grey silhouette + yellow '+')
        dark_px = float((core_v < 0.22).mean())
        mean_s = float(core_s.mean())
        if (mean_v < 0.24 and mean_c < 0.11) or (dark_px >= 0.68 and mean_s < 0.14 and mean_v < 0.28):
            # Super Blind in Classic P&D has a bright white/yellow/red turn countdown digit in center!
            center_bright_num = float((v_cell[18:46, 18:46] > 0.58).mean())
            is_super = center_bright_num >= 0.06
            return PAD_CLASSIC_ELEMENT_TO_IDX["HIDDEN"], True, {
                "SUPER_BLIND": is_super,
                "BLIND": not is_super,
            }

        # Circular chroma-weighted hue mean
        rad = np.deg2rad(core_h)
        w = 0.05 + core_c
        mh = float((np.rad2deg(np.arctan2((np.sin(rad) * w).sum(), (np.cos(rad) * w).sum())) + 360.0) % 360.0)

        # Classic P&D Poison / Mortal Poison skull detector (4 purple outer horns + large white skull + 2 dark eye sockets)
        ring_white = float(((core_v > 0.72) & (core_s < 0.24)).mean())
        ring_dark = float((core_v < 0.24).mean())
        corner_h, corner_s, corner_v_arr = h_cell[_CORNER_MASK], s_cell[_CORNER_MASK], v_cell[_CORNER_MASK]
        purp_corner = float((((corner_h >= 255.0) | (corner_h <= 20.0)) & (corner_s > 0.18) & (corner_v_arr > 0.18)).mean())
        slate_blue = float(((core_h >= 185.0) & (core_h <= 235.0) & (core_v >= 0.12) & (core_v <= 0.56)).mean())
        bright_blue = float(((core_h >= 185.0) & (core_h <= 235.0) & (core_v >= 0.62) & (core_s >= 0.35)).mean())

        if ring_white >= 0.26 and ring_dark >= 0.08 and purp_corner >= 0.30 and mean_v >= 0.42:
            # Mortal Poison is darker crimson-violet; regular Poison is crisp white skull + purple spikes
            if mean_v < 0.46 or mh >= 312.0 or mh < 15.0:
                el = PAD_CLASSIC_ELEMENT_TO_IDX["MORTAL_POISON"]
            else:
                el = PAD_CLASSIC_ELEMENT_TO_IDX["POISON"]
        elif slate_blue >= 0.40 and bright_blue <= 0.14 and ring_dark >= 0.16 and mean_v <= 0.48:
            # Authentic Classic P&D Jammer: dark slate-blue spiky cloud with 2 angry yellow eyes (NEVER Water!)
            el = PAD_CLASSIC_ELEMENT_TO_IDX["JAMMER"]
        elif mean_c < 0.14 and core_std > 0.085:
            # Neutral metallic grey Jammer OR dark iron Bomb (check top-right spark!)
            tr_spark = float((((h_cell[2:24, 38:62] < 55.0) | (h_cell[2:24, 38:62] > 340.0)) & (v_cell[2:24, 38:62] > 0.72) & ((v_cell[2:24, 38:62] * s_cell[2:24, 38:62]) > 0.35)).mean())
            if tr_spark >= 0.08:
                el = PAD_CLASSIC_ELEMENT_TO_IDX["BOMB"]
            else:
                el = PAD_CLASSIC_ELEMENT_TO_IDX["JAMMER"]
        elif mh >= 344.0 or mh < 25.0:
            el = PAD_CLASSIC_ELEMENT_TO_IDX["FIRE"]
        elif 25.0 <= mh < 72.0:
            el = PAD_CLASSIC_ELEMENT_TO_IDX["LIGHT"]
        elif 72.0 <= mh < 168.0:
            el = PAD_CLASSIC_ELEMENT_TO_IDX["WOOD"]
        elif 168.0 <= mh < 245.0:
            el = PAD_CLASSIC_ELEMENT_TO_IDX["WATER"]
        elif 245.0 <= mh < 304.0 or (304.0 <= mh < 316.0 and mean_v < 0.70):
            el = PAD_CLASSIC_ELEMENT_TO_IDX["DARK"]
        else:
            el = PAD_CLASSIC_ELEMENT_TO_IDX["HEART"]

        # Top-Left Golden Padlock (Lock) — Classic P&D big bright golden padlock
        tl_h, tl_s, tl_v = h_cell[2:26, 2:26], s_cell[2:26, 2:26], v_cell[2:26, 2:26]
        gold_tl = float(((tl_h >= 34.0) & (tl_h <= 62.0) & (tl_s >= 0.50) & (tl_v >= 0.62)).mean())
        is_locked = gold_tl >= 0.24 and el != PAD_CLASSIC_ELEMENT_TO_IDX["LIGHT"]

        # Top-Right Classic P&D Edamame / Combo Drop (golden-outlined diagonal 3-bean pod)
        tr_h, tr_s, tr_v = h_cell[2:22, 36:62], s_cell[2:22, 36:62], v_cell[2:22, 36:62]
        tr_pod_px = float(((tr_h >= 34.0) & (tr_h <= 115.0) & (tr_s >= 0.32) & (tr_v >= 0.55)).mean())
        tr_white_rim = float(((tr_s < 0.28) & (tr_v >= 0.78)).mean())
        is_combo_drop = tr_pod_px >= 0.16 and tr_white_rim >= 0.05 and el not in (
            PAD_CLASSIC_ELEMENT_TO_IDX["LIGHT"], PAD_CLASSIC_ELEMENT_TO_IDX["WOOD"], PAD_CLASSIC_ELEMENT_TO_IDX["BOMB"]
        )

        # Single-frame Classic P&D 4-corner white-gold ornate Roulette ring
        gold_corner = float(((corner_h >= 22.0) & (corner_h <= 62.0) & (corner_v_arr >= 0.60)).mean())
        white_corner = float(((corner_s < 0.28) & (corner_v_arr >= 0.76)).mean())
        is_roulette_ring = gold_corner >= 0.28 and (gold_corner + white_corner) >= 0.44 and el != PAD_CLASSIC_ELEMENT_TO_IDX["LIGHT"]

        # Bottom-Right Enhanced (+) sparkle
        br_b = float(((v_cell[40:60, 40:60] > 0.90) & (s_cell[40:60, 40:60] < 0.26)).mean())
        tl_b = float(((v_cell[4:24, 4:24] > 0.90) & (s_cell[4:24, 4:24] < 0.26)).mean())
        tr_b = float(((v_cell[4:24, 40:60] > 0.90) & (s_cell[4:24, 40:60] < 0.26)).mean())
        bl_b = float(((v_cell[40:60, 4:24] > 0.90) & (s_cell[40:60, 4:24] < 0.26)).mean())
        is_enhanced = (br_b >= 0.22 and (br_b - max(tl_b, tr_b, bl_b)) >= 0.16 and corner_v < 0.65)

        # Bottom-Right Blue/Cyan Minus (-) weakened orb badge
        br_h, br_s, br_v = h_cell[38:60, 38:60], s_cell[38:60, 38:60], v_cell[38:60, 38:60]
        blue_br = float(((br_h >= 195.0) & (br_h <= 238.0) & (br_s >= 0.55) & (br_v >= 0.55)).mean())
        is_minus = blue_br >= 0.22 and el != PAD_CLASSIC_ELEMENT_TO_IDX["WATER"]

        # Interior Diagonal Metallic X-Strap Thorn (only on basic 6 orbs)
        d1_dark = float(((s_cell[_DIAG1_IN] < 0.28) & (v_cell[_DIAG1_IN] < 0.42)).mean())
        d2_dark = float(((s_cell[_DIAG2_IN] < 0.28) & (v_cell[_DIAG2_IN] < 0.42)).mean())
        center_bright = float((v_cell[24:40, 24:40] > 0.56).mean())
        is_thorn = d1_dark >= 0.24 and d2_dark >= 0.24 and center_bright < 0.70 and el in (0, 1, 2, 3, 4, 5)

        return el, True, {
            "LOCKED": is_locked,
            "ENHANCED": is_enhanced,
            "MINUS": is_minus,
            "THORN": is_thorn,
            "COMBO_DROP": is_combo_drop,
            "ROULETTE": is_roulette_ring,
        }

    flags_b_list: list[dict[str, bool]] = []
    valid_list: list[bool] = []
    for r in range(rows):
        for c in range(cols):
            y0, y1, x0, x1 = r * 64, (r + 1) * 64, c * 64, (c + 1) * 64
            ea, _, _ = classify_cell_basic(ha[y0:y1, x0:x1], sa[y0:y1, x0:x1], va[y0:y1, x0:x1], img_a[y0:y1, x0:x1])
            eb, vb_ok, fb_flags = classify_cell_basic(hb[y0:y1, x0:x1], sb[y0:y1, x0:x1], vb[y0:y1, x0:x1], img_b[y0:y1, x0:x1])
            el_a_list.append(ea)
            el_b_list.append(eb)
            valid_list.append(vb_ok)
            flags_b_list.append(fb_flags)

    # Identify Roulette cells (1..6 cells that clearly switched basic element between frame A and B)
    roulette_idxs = []
    for idx in range(n_cells):
        r, c = divmod(idx, cols)
        d = float(diff_ab[r * 64 + 10 : (r + 1) * 64 - 10, c * 64 + 10 : (c + 1) * 64 - 10].mean())
        if valid_list[idx] and el_a_list[idx] < 6 and el_b_list[idx] < 6 and el_a_list[idx] != el_b_list[idx] and d >= 22.0:
            roulette_idxs.append(idx)
    if len(roulette_idxs) > 6:
        roulette_idxs = []

    for idx in range(n_cells):
        tgt[idx, 0] = 1.0
        msk[idx, 0] = 1.0
        if not valid_list[idx]:
            stats["blank_cells"] += 1
            continue
        stats["valid_cells"] += 1
        eb = el_b_list[idx]
        tgt[idx, PAD_CLASSIC_SLICE_ELEMENT[0] + eb] = 1.0
        msk[idx, PAD_CLASSIC_SLICE_ELEMENT[0] : PAD_CLASSIC_SLICE_ELEMENT[1]] = 1.0

        msk[idx, PAD_CLASSIC_SLICE_FLAGS[0] : PAD_CLASSIC_SLICE_FLAGS[1]] = 1.0
        fl = flags_b_list[idx]
        for fname in ("ENHANCED", "MINUS", "LOCKED", "BLIND", "SUPER_BLIND", "THORN", "COMBO_DROP", "CLOUD"):
            if fl.get(fname, False):
                tgt[idx, PAD_CLASSIC_SLICE_FLAGS[0] + PAD_CLASSIC_FLAG_TO_IDX[fname]] = 1.0
                k = fname.lower()
                if k in stats:
                    stats[k] += 1
        if idx in roulette_idxs or fl.get("ROULETTE", False):
            tgt[idx, PAD_CLASSIC_SLICE_FLAGS[0] + PAD_CLASSIC_FLAG_TO_IDX["ROULETTE"]] = 1.0
            stats["roulette"] += 1

    return tgt, msk, stats


# ---------------------------------------------------------------------------
# Classic P&D-Faithful Domain-Authentic Gimmick Compositor (zero cross-split leak!)
# ---------------------------------------------------------------------------

def _draw_pad_classic_special_orb(orb_kind: str, rng: random.Random) -> Image.Image:
    im = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    cx, cy = 32, 32

    if orb_kind == "JAMMER":
        # Authentic Classic P&D dark slate-blue spiky Jammer cloud with two angry yellow eyes (92%)
        # + occasional classic silver cracked orb skin (8%)
        if rng.random() < 0.92:
            pts = []
            for k in range(16):
                ang = k * math.pi / 8.0 + rng.uniform(-0.05, 0.05)
                rr = rng.uniform(25.5, 29.0) if k % 2 == 0 else rng.uniform(17.5, 20.5)
                pts.append((cx + rr * math.cos(ang), cy + rr * math.sin(ang)))
            d.polygon(pts, fill=(44, 72, 98, 255), outline=(22, 34, 52, 255))
            d.ellipse((12, 13, 52, 51), fill=(30, 52, 74, 255))
            d.ellipse((17, 17, 47, 45), fill=(48, 82, 108, 220))
            # Sharp angry golden-yellow eyes
            d.polygon([(17, 28), (30, 34), (21, 37)], fill=(246, 224, 82, 255), outline=(30, 28, 18, 255))
            d.polygon([(47, 28), (34, 34), (43, 37)], fill=(246, 224, 82, 255), outline=(30, 28, 18, 255))
        else:
            for r in range(27, 0, -1):
                t = 1.0 - r / 27.0
                v = int(92 + 108 * (t ** 0.7))
                d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(v - 4, v, v + 8, 255))
            d.ellipse((5, 5, 59, 59), outline=(45, 50, 58, 255), width=2)
            d.line([(20, 22), (31, 32), (24, 43)], fill=(40, 44, 52, 240), width=3)
            d.line([(44, 22), (33, 34), (40, 43)], fill=(40, 44, 52, 240), width=3)

    elif orb_kind == "POISON":
        # Authentic Classic P&D Poison: bold purple 4-corner spikes with crisp white outline + LARGE bright white skull!
        pts = [(32, 4), (45, 11), (60, 4), (55, 22), (61, 32), (55, 44), (60, 60), (44, 54),
               (32, 60), (20, 54), (4, 60), (9, 44), (3, 32), (9, 22), (4, 4), (19, 11)]
        d.polygon(pts, fill=(138, 36, 178, 255), outline=(238, 212, 248, 255))
        # Large pure-white skull (~47% white core!)
        d.ellipse((11, 9, 53, 45), fill=(250, 248, 254, 255), outline=(42, 10, 58, 255), width=3)
        d.rounded_rectangle((20, 39, 44, 54), radius=4, fill=(250, 248, 254, 255), outline=(42, 10, 58, 255), width=2)
        # Two deep black-purple eye sockets + nose + teeth
        d.ellipse((16, 21, 29, 34), fill=(22, 8, 32, 255))
        d.ellipse((35, 21, 48, 34), fill=(22, 8, 32, 255))
        d.polygon([(32, 34), (29, 40), (35, 40)], fill=(22, 8, 32, 255))
        d.line([(27, 45), (27, 54)], fill=(22, 8, 32, 255), width=2)
        d.line([(37, 45), (37, 54)], fill=(22, 8, 32, 255), width=2)

    elif orb_kind == "MORTAL_POISON":
        # Classic P&D Mortal Poison: dark crimson-black horned shell + sharp glowing white/pink skull
        pts = [(32, 3), (44, 13), (59, 5), (53, 24), (61, 32), (53, 44), (59, 59), (42, 53),
               (32, 61), (22, 53), (5, 59), (11, 42), (3, 32), (11, 22), (5, 5), (22, 13)]
        d.polygon(pts, fill=(96, 12, 58, 255), outline=(38, 4, 24, 255))
        d.ellipse((16, 13, 48, 43), fill=(252, 222, 238, 250), outline=(65, 8, 36, 255), width=2)
        d.rectangle((24, 37, 40, 49), fill=(252, 222, 238, 250))
        d.polygon([(20, 25), (30, 29), (22, 34)], fill=(45, 4, 22, 255))
        d.polygon([(44, 25), (34, 29), (42, 34)], fill=(45, 4, 22, 255))
        d.line([(29, 41), (29, 49)], fill=(48, 6, 26, 255), width=2)
        d.line([(35, 41), (35, 49)], fill=(48, 6, 26, 255), width=2)

    elif orb_kind == "BOMB":
        for r in range(25, 0, -1):
            t = 1.0 - r / 25.0
            v = int(26 + 64 * (t ** 1.2))
            d.ellipse((cx - r - 2, cy - r + 3, cx + r - 2, cy + r + 3), fill=(v, v + 2, v + 6, 255))
        d.ellipse((5, 10, 55, 60), outline=(14, 16, 22, 255), width=2)
        d.ellipse((14, 17, 28, 28), fill=(185, 195, 210, 145))
        d.rectangle((38, 9, 47, 17), fill=(120, 108, 96, 255), outline=(35, 30, 25, 255))
        d.line([(44, 11), (53, 5)], fill=(195, 165, 110, 255), width=3)
        sx, sy = 53 + rng.randint(-2, 1), 7 + rng.randint(-1, 2)
        d.ellipse((sx - 8, sy - 8, sx + 8, sy + 8), fill=(255, 62, 18, 235))
        d.ellipse((sx - 5, sy - 5, sx + 5, sy + 5), fill=(255, 182, 30, 245))
        d.ellipse((sx - 2, sy - 2, sx + 2, sy + 2), fill=(255, 255, 225, 255))

    return im.filter(ImageFilter.GaussianBlur(radius=0.35))


def _overlay_lock(cell_im: Image.Image) -> Image.Image:
    # Authentic Classic P&D large bright golden-yellow padlock at top-left (x=2..26, y=2..28)
    ov = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    d.arc((6, 2, 22, 18), 180, 360, fill=(255, 236, 98, 255), width=3)
    d.rounded_rectangle((3, 11, 25, 29), radius=3, fill=(248, 206, 42, 255), outline=(92, 58, 8, 255), width=2)
    d.ellipse((11, 15, 17, 21), fill=(52, 30, 6, 255))
    d.rectangle((13, 19, 15, 25), fill=(52, 30, 6, 255))
    return Image.alpha_composite(cell_im.convert("RGBA"), ov).convert("RGB")


def _overlay_plus(cell_im: Image.Image) -> Image.Image:
    ov = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    cx, cy = 50, 50
    d.ellipse((cx - 10, cy - 10, cx + 10, cy + 10), fill=(255, 248, 175, 130))
    d.rectangle((cx - 7, cy - 2, cx + 7, cy + 2), fill=(255, 255, 235, 255), outline=(185, 125, 18, 235))
    d.rectangle((cx - 2, cy - 7, cx + 2, cy + 7), fill=(255, 255, 235, 255), outline=(185, 125, 18, 235))
    return Image.alpha_composite(cell_im.convert("RGBA"), ov).convert("RGB")


def _overlay_minus(cell_im: Image.Image) -> Image.Image:
    ov = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    cx, cy = 50, 50
    d.ellipse((cx - 11, cy - 11, cx + 11, cy + 11), fill=(28, 92, 224, 225), outline=(195, 232, 255, 255), width=2)
    d.rectangle((cx - 6, cy - 2, cx + 6, cy + 2), fill=(242, 252, 255, 255))
    return Image.alpha_composite(cell_im.convert("RGBA"), ov).convert("RGB")


def _overlay_thorn(cell_im: Image.Image) -> Image.Image:
    ov = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    d.line([(6, 6), (58, 58)], fill=(42, 46, 56, 245), width=6)
    d.line([(58, 6), (6, 58)], fill=(42, 46, 56, 245), width=6)
    d.line([(8, 8), (56, 56)], fill=(158, 168, 188, 225), width=2)
    d.line([(56, 8), (8, 56)], fill=(158, 168, 188, 225), width=2)
    for bx, by in [(19, 19), (45, 45), (45, 19), (19, 45)]:
        d.polygon([(bx - 5, by), (bx, by - 5), (bx + 5, by), (bx, by + 5)], fill=(58, 64, 78, 245))
    return Image.alpha_composite(cell_im.convert("RGBA"), ov).convert("RGB")


def _overlay_nail(cell_im: Image.Image) -> Image.Image:
    """Draws Classic P&D metallic Nail Orb (釘ドロップ) icon at top-right/center."""
    ov = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    # Metallic nail head (angled top-right) + tapering silver spike pointing down-left
    d.polygon([(40, 12), (52, 24), (47, 28), (36, 17)], fill=(220, 226, 238, 250), outline=(48, 52, 62, 255))
    d.polygon([(42, 21), (45, 24), (24, 46), (19, 48), (21, 43)], fill=(192, 202, 218, 245), outline=(42, 46, 56, 255))
    d.line([(41, 22), (24, 42)], fill=(250, 252, 255, 220), width=2)
    return Image.alpha_composite(cell_im.convert("RGBA"), ov).convert("RGB")


def _overlay_combo_drop(cell_im: Image.Image) -> Image.Image:
    """Draws authentic Classic P&D Edamame / Combo Drop (枝豆 / コンボドロップ) golden-rimmed 3-bean pod at TOP-RIGHT."""
    ov = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    # Diagonal top-right 3-pea pod with bright golden-white aura (matching real jp.gungho.padEN sprite!)
    d.line([(40, 17), (59, 6)], fill=(255, 240, 140, 240), width=13)
    d.line([(41, 16), (58, 7)], fill=(120, 148, 52, 255), width=9)
    for px, py in [(43, 15), (49, 11), (55, 8)]:
        d.ellipse((px - 3, py - 3, px + 3, py + 3), fill=(195, 238, 102, 255), outline=(72, 92, 28, 255))
    return Image.alpha_composite(cell_im.convert("RGBA"), ov).convert("RGB")


def _overlay_unmatchable(cell_im: Image.Image) -> Image.Image:
    """Draws Classic P&D crimson red-X / prohibition overlay (消せないドロップ)."""
    ov = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    d.ellipse((10, 10, 54, 54), outline=(235, 32, 42, 235), width=4)
    d.line([(16, 16), (48, 48)], fill=(245, 38, 48, 240), width=5)
    d.line([(48, 16), (16, 48)], fill=(245, 38, 48, 240), width=5)
    d.line([(17, 17), (47, 47)], fill=(255, 180, 180, 170), width=1)
    return Image.alpha_composite(cell_im.convert("RGBA"), ov).convert("RGB")


def _overlay_blind(cell_im: Image.Image, super_blind: bool, rng: random.Random) -> Image.Image:
    arr = np.array(cell_im, dtype=np.float32) * rng.uniform(0.05, 0.12)
    im = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8)).convert("RGBA")
    d = ImageDraw.Draw(im)
    d.ellipse((6, 6, 58, 58), fill=(18, 18, 24, 238), outline=(44, 44, 58, 255), width=2)
    if super_blind:
        # Classic P&D Super Blind: centered turn countdown digit (1..9) + subtle halo!
        d.ellipse((14, 14, 50, 50), outline=(90, 96, 118, 180), width=2)
        num_str = str(rng.randint(1, 9))
        # Draw bold crisp synthetic digit strokes in center so font scaling is reliable
        col_txt = rng.choice([(255, 76, 64, 255), (255, 224, 82, 255), (242, 246, 255, 255)])
        d.rounded_rectangle((22, 20, 42, 44), radius=4, fill=(32, 24, 34, 160))
        d.text((28, 25), num_str, fill=col_txt)
        # Bold center stroke for reliable CNN readability across 64px scale
        d.line([(31, 22), (31, 42)], fill=col_txt, width=3)
    else:
        d.ellipse((16, 12, 34, 23), fill=(58, 58, 72, 125))
    return im.convert("RGB")


def _overlay_roulette_ring(cell_im: Image.Image, phase: float) -> Image.Image:
    ov = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    c_outer = (255, 248, 215, 240) if phase < 0.5 else (240, 232, 192, 240)
    c_gold = (224, 178, 86, 235)
    # Authentic Classic P&D 4-corner ornate white-gold roulette frame
    d.ellipse((1, 1, 62, 62), outline=c_outer, width=3)
    for (x0, y0, x1, y1) in [(1, 1, 18, 18), (46, 1, 63, 18), (1, 46, 18, 63), (46, 46, 63, 63)]:
        d.arc((x0, y0, x1, y1), 0, 360, fill=c_gold, width=3)
    d.polygon([(2, 2), (16, 2), (2, 16)], fill=(255, 242, 188, 195))
    d.polygon([(62, 2), (48, 2), (62, 16)], fill=(255, 242, 188, 195))
    d.polygon([(2, 62), (16, 62), (2, 48)], fill=(255, 242, 188, 195))
    d.polygon([(62, 62), (48, 62), (62, 48)], fill=(255, 242, 188, 195))
    return Image.alpha_composite(cell_im.convert("RGBA"), ov).convert("RGB")


def synthesize_pad_classic_gimmick_variant(
    img_a: np.ndarray,
    img_b: np.ndarray,
    tgt: np.ndarray,
    msk: np.ndarray,
    rng: random.Random,
    rows: int = 5,
    cols: int = 6,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    a_im = Image.fromarray(img_a.copy())
    b_im = Image.fromarray(img_b.copy())
    new_t = tgt.copy()
    new_m = msk.copy()

    n_cells = rows * cols
    valid_cells = [
        i for i in range(n_cells)
        if new_m[i, PAD_CLASSIC_SLICE_ELEMENT[0]] > 0.5
        and new_t[i, PAD_CLASSIC_SLICE_ELEMENT[0] : PAD_CLASSIC_SLICE_ELEMENT[0] + 6].sum() > 0.5
    ]
    if len(valid_cells) < max(10, n_cells // 2):
        return img_a, img_b, tgt, msk

    def paste_cell(im: Image.Image, idx: int, cell: Image.Image) -> None:
        r, c = divmod(idx, cols)
        im.paste(cell, (c * 64, r * 64))

    def get_cell(im: Image.Image, idx: int) -> Image.Image:
        r, c = divmod(idx, cols)
        return im.crop((c * 64, r * 64, (c + 1) * 64, (r + 1) * 64))

    used: set[int] = set()

    # 1. Special Classic P&D Orbs (Jammer, Skull Poison, Mortal Poison, Bomb): 2..5 orbs
    if rng.random() < 0.85:
        k_spec = rng.randint(2, 5)
        for idx in rng.sample(valid_cells, min(k_spec, len(valid_cells))):
            orb_kind = rng.choice(["JAMMER", "POISON", "MORTAL_POISON", "BOMB"])
            sp = _draw_pad_classic_special_orb(orb_kind, rng)
            for im in (a_im, b_im):
                base = get_cell(im, idx).convert("RGBA")
                b_arr = np.array(base, dtype=np.float32)
                bg_col = b_arr[_CORNER_MASK].mean(axis=0)
                bg_img = Image.new("RGBA", (64, 64), (int(bg_col[0]), int(bg_col[1]), int(bg_col[2]), 255))
                paste_cell(im, idx, Image.alpha_composite(bg_img, sp).convert("RGB"))
            new_t[idx, PAD_CLASSIC_SLICE_ELEMENT[0] : PAD_CLASSIC_SLICE_ELEMENT[1]] = 0.0
            new_t[idx, PAD_CLASSIC_SLICE_ELEMENT[0] + PAD_CLASSIC_ELEMENT_TO_IDX[orb_kind]] = 1.0
            new_t[idx, PAD_CLASSIC_SLICE_FLAGS[0] : PAD_CLASSIC_SLICE_FLAGS[1]] = 0.0
            new_m[idx, PAD_CLASSIC_SLICE_ELEMENT[0] : PAD_CLASSIC_SLICE_FLAGS[1]] = 1.0
            used.add(idx)

    # 2. Unmatchable attribute (消せない): pick 1 basic color (35% chance) and mark ALL orbs of that color!
    if rng.random() < 0.35:
        unm_el = rng.randint(0, 5)
        unm_cells = [
            i for i in valid_cells
            if i not in used and int(new_t[i, PAD_CLASSIC_SLICE_ELEMENT[0] : PAD_CLASSIC_SLICE_ELEMENT[1]].argmax()) == unm_el
        ]
        if len(unm_cells) >= 2:
            for idx in unm_cells:
                paste_cell(a_im, idx, _overlay_unmatchable(get_cell(a_im, idx)))
                paste_cell(b_im, idx, _overlay_unmatchable(get_cell(b_im, idx)))
                new_t[idx, PAD_CLASSIC_SLICE_FLAGS[0] + PAD_CLASSIC_FLAG_TO_IDX["UNMATCHABLE"]] = 1.0
                new_m[idx, PAD_CLASSIC_SLICE_FLAGS[0] + PAD_CLASSIC_FLAG_TO_IDX["UNMATCHABLE"]] = 1.0

    # 3. Per-orb flags: LOCKED, ENHANCED, MINUS, THORN, NAIL, COMBO_DROP
    avail = [i for i in valid_cells if i not in used]
    rng.shuffle(avail)
    ptr = 0
    for flag_name, fn, count_rng, prob in [
        ("LOCKED", _overlay_lock, (2, 4), 0.65),
        ("ENHANCED", _overlay_plus, (2, 4), 0.65),
        ("MINUS", _overlay_minus, (2, 4), 0.65),
        ("THORN", _overlay_thorn, (1, 3), 0.62),
        ("NAIL", _overlay_nail, (1, 3), 0.62),
        ("COMBO_DROP", _overlay_combo_drop, (1, 3), 0.58),
    ]:
        if rng.random() < prob and ptr < len(avail):
            cnt = min(rng.randint(*count_rng), len(avail) - ptr)
            for idx in avail[ptr : ptr + cnt]:
                paste_cell(a_im, idx, fn(get_cell(a_im, idx)))
                paste_cell(b_im, idx, fn(get_cell(b_im, idx)))
                new_t[idx, PAD_CLASSIC_SLICE_FLAGS[0] + PAD_CLASSIC_FLAG_TO_IDX[flag_name]] = 1.0
                new_m[idx, PAD_CLASSIC_SLICE_FLAGS[0] + PAD_CLASSIC_FLAG_TO_IDX[flag_name]] = 1.0
            ptr += cnt

    # 4. Normal Blind vs Super Blind (distinct flags!)
    if rng.random() < 0.62 and ptr < len(avail):
        is_super = rng.random() < 0.55
        cnt = min(rng.randint(2, 4), len(avail) - ptr)
        fl_key = "SUPER_BLIND" if is_super else "BLIND"
        for idx in avail[ptr : ptr + cnt]:
            paste_cell(a_im, idx, _overlay_blind(get_cell(a_im, idx), is_super, rng))
            paste_cell(b_im, idx, _overlay_blind(get_cell(b_im, idx), is_super, rng))
            new_t[idx, PAD_CLASSIC_SLICE_ELEMENT[0] : PAD_CLASSIC_SLICE_ELEMENT[1]] = 0.0
            new_t[idx, PAD_CLASSIC_SLICE_ELEMENT[0] + PAD_CLASSIC_ELEMENT_TO_IDX["HIDDEN"]] = 1.0
            new_t[idx, PAD_CLASSIC_SLICE_FLAGS[0] : PAD_CLASSIC_SLICE_FLAGS[1]] = 0.0
            new_t[idx, PAD_CLASSIC_SLICE_FLAGS[0] + PAD_CLASSIC_FLAG_TO_IDX[fl_key]] = 1.0
            new_m[idx, PAD_CLASSIC_SLICE_ELEMENT[0] : PAD_CLASSIC_SLICE_FLAGS[1]] = 1.0
            used.add(idx)
        ptr += cnt

    # 5. Dual-Frame Roulette (1..3 cells)
    if rng.random() < 0.60 and ptr < len(avail):
        cnt = min(rng.randint(1, 3), len(avail) - ptr)
        for idx in avail[ptr : ptr + cnt]:
            el_b = int(new_t[idx, PAD_CLASSIC_SLICE_ELEMENT[0] : PAD_CLASSIC_SLICE_ELEMENT[1]].argmax())
            donors = [
                j for j in valid_cells
                if j != idx and j not in used and int(new_t[j, PAD_CLASSIC_SLICE_ELEMENT[0] : PAD_CLASSIC_SLICE_ELEMENT[1]].argmax()) != el_b
            ]
            if not donors:
                continue
            donor = rng.choice(donors)
            paste_cell(a_im, idx, _overlay_roulette_ring(get_cell(a_im, donor), 0.2))
            paste_cell(b_im, idx, _overlay_roulette_ring(get_cell(b_im, idx), 0.8))
            new_t[idx, PAD_CLASSIC_SLICE_FLAGS[0] + PAD_CLASSIC_FLAG_TO_IDX["ROULETTE"]] = 1.0
            new_m[idx, PAD_CLASSIC_SLICE_FLAGS[0] + PAD_CLASSIC_FLAG_TO_IDX["ROULETTE"]] = 1.0
            used.add(idx)
        ptr += cnt

    # 6. Full-Row or Full-Column Tape (38% chance)
    if rng.random() < 0.38:
        is_row = rng.random() < 0.55
        if is_row:
            tr = rng.randint(0, rows - 1)
            tape_cells = [tr * cols + c for c in range(cols)]
            box = (0, tr * 64, cols * 64, (tr + 1) * 64)
        else:
            tc = rng.randint(0, cols - 1)
            tape_cells = [r * cols + tc for r in range(rows)]
            box = (tc * 64, 0, (tc + 1) * 64, rows * 64)
        tw, th = box[2] - box[0], box[3] - box[1]
        tape_ov = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
        td = ImageDraw.Draw(tape_ov)
        td.rectangle((0, 0, tw - 1, th - 1), fill=(255, 224, 42, 58), outline=(255, 208, 22, 235), width=4)
        stripe_h = 11
        for sx in range(-th, tw + th, 20):
            if is_row:
                td.polygon([(sx, 0), (sx + 10, 0), (sx + 2, stripe_h), (sx - 8, stripe_h)], fill=(20, 20, 24, 230))
                td.polygon([(sx, th - stripe_h), (sx + 10, th - stripe_h), (sx + 2, th), (sx - 8, th)], fill=(20, 20, 24, 230))
            else:
                td.polygon([(0, sx), (stripe_h, sx - 8), (stripe_h, sx + 2), (0, sx + 10)], fill=(20, 20, 24, 230))
                td.polygon([(tw - stripe_h, sx), (tw, sx - 8), (tw, sx + 2), (tw - stripe_h, sx + 10)], fill=(20, 20, 24, 230))
        for im in (a_im, b_im):
            patch = im.crop(box).convert("RGBA")
            im.paste(Image.alpha_composite(patch, tape_ov).convert("RGB"), box[:2])
        for idx in tape_cells:
            new_t[idx, PAD_CLASSIC_SLICE_FLAGS[0] + PAD_CLASSIC_FLAG_TO_IDX["TAPE"]] = 1.0
            new_m[idx, PAD_CLASSIC_SLICE_FLAGS[0] + PAD_CLASSIC_FLAG_TO_IDX["TAPE"]] = 1.0

    # 7. Fluffy White Cloud Block (36% chance)
    if rng.random() < 0.36:
        ch = rng.choice([1, 2])
        cw = rng.choice([2, 3])
        r0 = rng.randint(0, rows - ch)
        c0 = rng.randint(0, cols - cw)
        box = (c0 * 64, r0 * 64, (c0 + cw) * 64, (r0 + ch) * 64)
        bw, bh = box[2] - box[0], box[3] - box[1]
        cloud_ov = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
        cd = ImageDraw.Draw(cloud_ov)
        cd.rounded_rectangle((3, 3, bw - 4, bh - 4), radius=20, fill=(238, 242, 248, 242))
        for _ in range(cw * ch * 4):
            px = rng.randint(10, bw - 12)
            py = rng.randint(10, bh - 12)
            pr = rng.randint(16, 30)
            v = rng.randint(232, 255)
            cd.ellipse((px - pr, py - pr, px + pr, py + pr), fill=(v, v, min(255, v + 4), 235))
        cloud_ov = cloud_ov.filter(ImageFilter.GaussianBlur(radius=2.0))
        for im in (a_im, b_im):
            patch = im.crop(box).convert("RGBA")
            im.paste(Image.alpha_composite(patch, cloud_ov).convert("RGB"), box[:2])
        for rr in range(r0, r0 + ch):
            for cc in range(c0, c0 + cw):
                idx = rr * cols + cc
                new_t[idx, PAD_CLASSIC_SLICE_ELEMENT[0] : PAD_CLASSIC_SLICE_ELEMENT[1]] = 0.0
                new_t[idx, PAD_CLASSIC_SLICE_ELEMENT[0] + PAD_CLASSIC_ELEMENT_TO_IDX["HIDDEN"]] = 1.0
                new_t[idx, PAD_CLASSIC_SLICE_FLAGS[0] : PAD_CLASSIC_SLICE_FLAGS[1]] = 0.0
                new_t[idx, PAD_CLASSIC_SLICE_FLAGS[0] + PAD_CLASSIC_FLAG_TO_IDX["CLOUD"]] = 1.0
                new_m[idx, PAD_CLASSIC_SLICE_ELEMENT[0] : PAD_CLASSIC_SLICE_FLAGS[1]] = 1.0

    return np.array(a_im), np.array(b_im), new_t, new_m


def build_label_qa_sheet(
    images: list[np.ndarray],
    targets: list[np.ndarray],
    masks: list[np.ndarray],
    titles: list[str],
    dest: Path,
    cols: int = 6,
    rows: int = 5,
    max_boards: int = 16,
) -> None:
    short_el = ["W", "F", "G", "L", "D", "H", "J", "P", "M", "B", "?", "U"]
    short_fl = ["+", "-", "Lk", "Bl", "SB", "Th", "Nl", "Ed", "Un", "Cl", "Tp", "Rl"]
    n = min(max_boards, len(images))
    cols_g = 4
    rows_g = max(1, (n + cols_g - 1) // cols_g)
    bw, bh = cols * 64, rows * 64
    tw, th = bw, bh + 20
    canvas = Image.new("RGB", (cols_g * tw, rows_g * th), (15, 18, 24))
    draw = ImageDraw.Draw(canvas)
    for i in range(n):
        gr, gc = divmod(i, cols_g)
        ox, oy = gc * tw, gr * th + 20
        canvas.paste(Image.fromarray(images[i]), (ox, oy))
        draw.text((ox + 4, gr * th + 3), titles[i][:44], fill=(240, 245, 255))
        t, m = targets[i], masks[i]
        for idx in range(rows * cols):
            r, c = divmod(idx, cols)
            cx, cy = ox + c * 64, oy + r * 64
            if m[idx, PAD_CLASSIC_SLICE_ELEMENT[0]] < 0.5:
                draw.text((cx + 24, cy + 24), "X", fill=(255, 80, 80))
                continue
            el = int(t[idx, PAD_CLASSIC_SLICE_ELEMENT[0] : PAD_CLASSIC_SLICE_ELEMENT[1]].argmax())
            fls = [short_fl[k] for k in range(len(short_fl)) if t[idx, PAD_CLASSIC_SLICE_FLAGS[0] + k] > 0.5]
            lbl = short_el[el] + ("" if not fls else " " + ",".join(fls))
            draw.rectangle((cx + 2, cy + 44, cx + 62, cy + 62), fill=(0, 0, 0))
            draw.text((cx + 5, cy + 47), lbl[:10], fill=(120, 255, 180))
    dest.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(dest, quality=88)


def main() -> None:
    parser = argparse.ArgumentParser(description="Build zero-leakage Classic P&D dual-frame dataset")
    parser.add_argument("--corpus-dir", type=Path, default=REPO_ROOT / "backups" / "pad_classic_training_inbox" / "youtube_corpus_v1")
    parser.add_argument("--real-device-dir", type=Path, default=REPO_ROOT / "backups" / "pad_classic_training_inbox" / "xiaomi15_real_boards")
    parser.add_argument("--out-dir", type=Path, default=REPO_ROOT / "ml" / "datasets" / "pad_classic_v1")
    parser.add_argument("--synth-per-real", type=int, default=2)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    args.out_dir.mkdir(parents=True, exist_ok=True)
    rng = random.Random(args.seed)

    boards_6x5_dir = args.corpus_dir / "boards_6x5"
    negs_dir = args.corpus_dir / "non_boards"

    vid_to_pairs: dict[str, list[tuple[Path, Path]]] = {}
    if boards_6x5_dir.is_dir():
        for pa in sorted(boards_6x5_dir.glob("*_a.webp")):
            pb = pa.with_name(pa.name.replace("_a.webp", "_b.webp"))
            if not pb.is_file():
                continue
            vid = pa.name[:11]
            vid_to_pairs.setdefault(vid, []).append((pa, pb))

    # Also harvest extra real 7x6 / 5x4 boards by cropping/tiling or storing natively
    extra_grids: dict[str, list[tuple[str, Path, Path]]] = {"7x6": [], "5x4": []}
    for gname in ("7x6", "5x4"):
        gdir = args.corpus_dir / f"boards_{gname}"
        if gdir.is_dir():
            for pa in sorted(gdir.glob("*_a.webp")):
                pb = pa.with_name(pa.name.replace("_a.webp", "_b.webp"))
                if pb.is_file():
                    extra_grids[gname].append((pa.name[:11], pa, pb))

    accepted_vids: dict[str, tuple[tuple[float, float, float, float], list[tuple[Path, Path]]]] = {}
    demoted_neg_pairs: list[tuple[Path, Path]] = []

    print(f"[PAD Classic Dataset] Auditing {len(vid_to_pairs)} 6x5 videos for exact orb-grid alignment...", flush=True)
    for vid, pairs in sorted(vid_to_pairs.items()):
        probe = [np.array(Image.open(pa).convert("RGB")) for pa, _ in pairs[:: max(1, len(pairs) // 6)][:6]]
        frac, score = find_video_subcrop_snap(probe, cols=6, rows=5)
        if score >= 0.50 and len(pairs) >= 3:
            accepted_vids[vid] = (frac, pairs)
            print(f"  [ACCEPT] {vid:12s} | pairs={len(pairs):2d} | align_score={score:.3f} | snap={tuple(round(x, 3) for x in frac)}", flush=True)
        else:
            demoted_neg_pairs.extend(pairs[:8])
            print(f"  [DEMOTE] {vid:12s} | pairs={len(pairs):2d} | align_score={score:.3f}", flush=True)

    all_vids = sorted(accepted_vids.keys())
    rng.shuffle(all_vids)
    n_val = max(2, int(round(len(all_vids) * 0.24)))
    val_vids = set(all_vids[:n_val])
    train_vids = set(all_vids[n_val:])
    print(f"\n[PAD Classic Split] train_vids={len(train_vids)} ({sorted(train_vids)}) | val_vids={len(val_vids)} ({sorted(val_vids)})", flush=True)

    all_negs = list(demoted_neg_pairs)
    if negs_dir.is_dir():
        for pa in sorted(negs_dir.glob("*_a.webp")):
            pb = pa.with_name(pa.name.replace("_a.webp", "_b.webp"))
            if pb.is_file():
                all_negs.append((pa, pb))
    rng.shuffle(all_negs)
    split_neg = max(1, int(len(all_negs) * 0.78))
    train_negs, val_negs = all_negs[:split_neg], all_negs[split_neg:]

    def build_split(
        split_name: str,
        vids: set[str],
        neg_pairs: list[tuple[Path, Path]],
        synth_per_real: int,
        pure_real_only: bool = False,
    ) -> dict[str, Any]:
        imgs_a, imgs_b, tgts, msks, wts, is_real = [], [], [], [], [], []
        qa_imgs, qa_tgts, qa_msks, qa_titles = [], [], [], []
        tot_stats = {
            "real_boards": 0, "synth_boards": 0, "neg_boards": 0,
            "locked": 0, "thorn": 0, "enhanced": 0, "minus": 0, "roulette": 0,
        }

        for vid in sorted(vids):
            frac, pairs = accepted_vids[vid]
            for pa, pb in pairs:
                ia = apply_frac_crop(np.array(Image.open(pa).convert("RGB")), frac, 384, 320)
                ib = apply_frac_crop(np.array(Image.open(pb).convert("RGB")), frac, 384, 320)
                frame_align = score_grid_orb_alignment(ib, cols=6, rows=5)
                if frame_align < 0.56:
                    if not pure_real_only and frame_align < 0.34 and tot_stats["neg_boards"] < 200:
                        t_neg = np.zeros((30, PAD_CLASSIC_OUTPUT_DIM), dtype=np.float32)
                        m_neg = np.zeros((30, PAD_CLASSIC_OUTPUT_DIM), dtype=np.float32)
                        m_neg[:, 0] = 1.0
                        imgs_a.append(ia)
                        imgs_b.append(ib)
                        tgts.append(t_neg)
                        msks.append(m_neg)
                        wts.append(1.5)
                        is_real.append(1)
                        tot_stats["neg_boards"] += 1
                    continue
                t, m, st = prelabel_real_pad_classic_board(ia, ib, rows=5, cols=6)
                if st["valid_cells"] < 24:
                    continue
                imgs_a.append(ia)
                imgs_b.append(ib)
                tgts.append(t)
                msks.append(m)
                wts.append(2.5)
                is_real.append(1)
                tot_stats["real_boards"] += 1
                for k in ("locked", "thorn", "enhanced", "minus", "roulette"):
                    tot_stats[k] += st[k]

                if len(qa_imgs) < 12 and (len(qa_imgs) == 0 or vid not in qa_titles[-1]):
                    qa_imgs.append(ib)
                    qa_tgts.append(t)
                    qa_msks.append(m)
                    qa_titles.append(f"REAL:{pa.stem}")

                if not pure_real_only:
                    for sv in range(synth_per_real):
                        sa, sb, st_t, st_m = synthesize_pad_classic_gimmick_variant(ia, ib, t, m, rng, rows=5, cols=6)
                        imgs_a.append(sa)
                        imgs_b.append(sb)
                        tgts.append(st_t)
                        msks.append(st_m)
                        wts.append(1.0)
                        is_real.append(0)
                        tot_stats["synth_boards"] += 1
                        if len(qa_imgs) < 16 and sv == 0 and rng.random() < 0.15:
                            qa_imgs.append(sb)
                            qa_tgts.append(st_t)
                            qa_msks.append(st_m)
                            qa_titles.append(f"GIMMICK:{pa.stem}")

        if split_name == "train" and args.real_device_dir.is_dir():
            dev_pairs = sorted(args.real_device_dir.glob("*_a.webp"))
            for pa in dev_pairs:
                pb = pa.with_name(pa.name.replace("_a.webp", "_b.webp"))
                if not pb.is_file():
                    continue
                ia = np.array(Image.open(pa).convert("RGB").resize((384, 320), Image.LANCZOS))
                ib = np.array(Image.open(pb).convert("RGB").resize((384, 320), Image.LANCZOS))
                t, m, st = prelabel_real_pad_classic_board(ia, ib, rows=5, cols=6)
                if st["valid_cells"] < 24:
                    continue
                imgs_a.append(ia)
                imgs_b.append(ib)
                tgts.append(t)
                msks.append(m)
                wts.append(4.5)  # High real-device domain weight!
                is_real.append(1)
                tot_stats["real_boards"] += 1
                for k in ("locked", "thorn", "enhanced", "minus", "roulette"):
                    tot_stats[k] += st[k]
                if not pure_real_only:
                    for _ in range(2):
                        sa, sb, st_t, st_m = synthesize_pad_classic_gimmick_variant(ia, ib, t, m, rng, rows=5, cols=6)
                        imgs_a.append(sa)
                        imgs_b.append(sb)
                        tgts.append(st_t)
                        msks.append(st_m)
                        wts.append(1.5)
                        is_real.append(0)
                        tot_stats["synth_boards"] += 1

        if not pure_real_only:
            for pa, pb in neg_pairs:
                ia = np.array(Image.open(pa).convert("RGB").resize((384, 320), Image.LANCZOS))
                ib = np.array(Image.open(pb).convert("RGB").resize((384, 320), Image.LANCZOS))
                t = np.zeros((30, PAD_CLASSIC_OUTPUT_DIM), dtype=np.float32)
                m = np.zeros((30, PAD_CLASSIC_OUTPUT_DIM), dtype=np.float32)
                m[:, 0] = 1.0
                imgs_a.append(ia)
                imgs_b.append(ib)
                tgts.append(t)
                msks.append(m)
                wts.append(1.5)
                is_real.append(1)
                tot_stats["neg_boards"] += 1

        out_npz = args.out_dir / f"boards_6x5_{split_name}.npz"
        np.savez_compressed(
            out_npz,
            images_a=np.stack(imgs_a, axis=0).astype(np.uint8),
            images_b=np.stack(imgs_b, axis=0).astype(np.uint8),
            targets=np.stack(tgts, axis=0).astype(np.float32),
            masks=np.stack(msks, axis=0).astype(np.float32),
            weights=np.array(wts, dtype=np.float32),
            is_real=np.array(is_real, dtype=np.uint8),
        )
        if qa_imgs and split_name in ("train", "val"):
            build_label_qa_sheet(qa_imgs, qa_tgts, qa_msks, qa_titles, args.out_dir / f"qa_pad_classic_{split_name}.jpg")
        print(f"  [SAVED {split_name:8s}] {len(imgs_a):4d} boards -> {out_npz.name} | {tot_stats}", flush=True)
        return {"total_boards": len(imgs_a), **tot_stats}

    tr_rep = build_split("train", train_vids, train_negs, synth_per_real=args.synth_per_real)
    va_rep = build_split("val", val_vids, val_negs, synth_per_real=1)
    va_real_rep = build_split("val_real", val_vids, [], synth_per_real=0, pure_real_only=True)

    # Export real 7x6 and 5x4 benchmark sets if extracted
    extra_rep: dict[str, int] = {}
    for gname, (gcols, grows) in [("7x6", (7, 6)), ("5x4", (5, 4))]:
        items = extra_grids.get(gname, [])
        g_a, g_b, g_t, g_m = [], [], [], []
        for _vid, pa, pb in items:
            ia = np.array(Image.open(pa).convert("RGB").resize((gcols * 64, grows * 64), Image.LANCZOS))
            ib = np.array(Image.open(pb).convert("RGB").resize((gcols * 64, grows * 64), Image.LANCZOS))
            if score_grid_orb_alignment(ib, cols=gcols, rows=grows) < 0.50:
                continue
            t, m, st = prelabel_real_pad_classic_board(ia, ib, rows=grows, cols=gcols)
            if st["valid_cells"] < int(gcols * grows * 0.78):
                continue
            g_a.append(ia)
            g_b.append(ib)
            g_t.append(t)
            g_m.append(m)
        if g_a:
            np.savez_compressed(
                args.out_dir / f"boards_{gname}_real.npz",
                images_a=np.stack(g_a, axis=0).astype(np.uint8),
                images_b=np.stack(g_b, axis=0).astype(np.uint8),
                targets=np.stack(g_t, axis=0).astype(np.float32),
                masks=np.stack(g_m, axis=0).astype(np.float32),
                weights=np.ones(len(g_a), dtype=np.float32),
                is_real=np.ones(len(g_a), dtype=np.uint8),
            )
            extra_rep[gname] = len(g_a)
            print(f"  [SAVED {gname}_real] {len(g_a):4d} real boards -> boards_{gname}_real.npz", flush=True)

    audit = {
        "schema": "pad_classic_dataset_v1",
        "zero_video_leakage": len(train_vids.intersection(val_vids)) == 0,
        "train_videos": sorted(train_vids),
        "val_videos": sorted(val_vids),
        "splits": {"train": tr_rep, "val": va_rep, "val_real": va_real_rep},
        "extra_real_grids": extra_rep,
    }
    (args.out_dir / "dataset_audit_report.json").write_text(
        json.dumps(audit, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(f"\n[PAD Classic Dataset COMPLETE] zero_video_leakage={audit['zero_video_leakage']} -> {args.out_dir}", flush=True)


if __name__ == "__main__":
    main()
