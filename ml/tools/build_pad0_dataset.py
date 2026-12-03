#!/usr/bin/env python3
"""
Build Zero-Leakage Puzzle & Dragons 0 Dual-Frame Dataset (`ml/datasets/pad0_v1/`)
================================================================================

Ingests:
  1. Real HD P&D 0 YouTube gameplay corpus (`backups/pad0_training_inbox/youtube_corpus_v1/`)
  2. Held-out real Xiaomi 15 user recording (`backups/pad0_training_inbox/user_xiaomi15_val/`)
  3. Optional on-device exported P&D 0 ZIPs (`training_inbox/pad0/`, 4.0x weight for manual corrections!)

Pipeline:
  - Per-video 6x5 radial orb-grid validation & sub-pixel margin snapper (fixes slight HUD margins
    on landscape videos and demotes non-board menu/stats crops to `is_board = 0` hard negatives).
  - Multi-skin (Classic glossy + Slime-face), multi-theme (Dark & Light checkerboards) calibrated
    P&D 0 prelabeler with visual QA verification sheet (`qa_pad0_labels.jpg`).
  - Strict `video_id` zero-leakage train/val split.
  - Domain-authentic P&D 0 gimmick compositor (Jammer, Poison, Mortal Poison, Bomb, Top-Left Lock,
    Top-Right Enhanced+, Minus-, Blind, Diagonal-X Thorn, Cloud, Full-Row/Col Tape, Dual-Frame Roulette)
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

from ml.pad0_schema import (  # noqa: E402
    PAD0_ELEMENT_NAMES,
    PAD0_ELEMENT_TO_IDX,
    PAD0_FLAG_NAMES,
    PAD0_FLAG_TO_IDX,
    PAD0_OUTPUT_DIM,
    PAD0_SLICE_ELEMENT,
    PAD0_SLICE_FLAGS,
    PAD0_SLICE_IS_BOARD,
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


def score_6x5_orb_alignment(img_rgb: np.ndarray) -> float:
    """
    Scores how well a 384x320 crop aligns with a true 6x5 P&D 0 orb grid:
    Real P&D 0 boards have high color saturation inside the center circle of each 64x64 cell
    compared to the 4 outer corners where the neutral grey/white checkerboard background shows!
    Non-board UI / stats screens score near 0 or negative.
    """
    if img_rgb.shape[0] != 320 or img_rgb.shape[1] != 384:
        img_rgb = np.array(Image.fromarray(img_rgb).resize((384, 320), Image.BILINEAR))
    arr = img_rgb.astype(np.float32) / 255.0
    mx = arr.max(axis=2)
    mn = arr.min(axis=2)
    sat = np.where(mx > 1e-5, (mx - mn) / np.maximum(mx, 1e-5), 0.0)

    # Reshape into [5, 64, 6, 64] -> [30, 64, 64]
    cells_sat = sat.reshape(5, 64, 6, 64).transpose(0, 2, 1, 3).reshape(30, 64, 64)
    yy, xx = np.ogrid[:64, :64]
    dist2 = (yy - 31.5) ** 2 + (xx - 31.5) ** 2
    core_m = dist2 <= 21.0 ** 2
    corner_m = dist2 >= 33.5 ** 2

    core_s = cells_sat[:, core_m].mean(axis=1)
    corner_s = cells_sat[:, corner_m].mean(axis=1)
    # Count cells with clear circular orb saturation drop from center to corners
    diff = core_s - corner_s
    good_cells = int((diff > 0.14).sum())
    mean_diff = float(np.clip(diff, -0.2, 0.7).mean())
    return mean_diff + 0.025 * good_cells


def _top_k_mean_align(imgs: list[np.ndarray], k: int = 4) -> float:
    scores = sorted((score_6x5_orb_alignment(im) for im in imgs), reverse=True)
    return float(np.mean(scores[: min(k, len(scores))]))


def find_video_subcrop_snap(sample_imgs: list[np.ndarray]) -> tuple[tuple[float, float, float, float], float]:
    """
    Scans fractional trim margins `(fl, ft, fr, fb)` on a video's representative crops (using top-K
    battle frames so 1-2 menu/cutscene frames never distort the video alignment!) to fix any small
    HUD border / timer bar bleed. Returns `(best_frac_box, best_alignment_score)`.
    """
    base_score = _top_k_mean_align(sample_imgs, k=4)
    best_frac = (0.0, 0.0, 1.0, 1.0)
    best_score = base_score
    if base_score >= 0.96:
        return best_frac, best_score

    # Coarse search for up to 16% margin trim on top/right/left/bottom while keeping ~6:5 aspect ratio
    candidates = [
        (0.0, 0.0, 1.0, 1.0),
        (0.0, 0.06, 0.94, 0.99),
        (0.0, 0.08, 0.90, 0.99),
        (0.0, 0.08, 0.88, 0.99),
        (0.0, 0.07, 0.92, 0.99),
        (0.0, 0.09, 0.89, 0.98),
        (0.0, 0.10, 0.88, 0.99),
        (0.0, 0.05, 0.95, 1.00),
        (0.0, 0.05, 0.93, 0.98),
        (0.02, 0.06, 0.96, 0.99),
        (0.04, 0.04, 0.96, 0.98),
        (0.0, 0.0, 0.92, 0.93),
        (0.0, 0.0, 0.90, 0.91),
        (0.05, 0.08, 0.95, 0.98),
    ]
    H, W = sample_imgs[0].shape[:2]
    for fl, ft, fr, fb in candidates:
        x0, y0, x1, y1 = int(W * fl), int(H * ft), int(W * fr), int(H * fb)
        if x1 - x0 < 160 or y1 - y0 < 130:
            continue
        sc = _top_k_mean_align([im[y0:y1, x0:x1] for im in sample_imgs], k=4)
        if sc > best_score + 0.03:
            best_score = sc
            best_frac = (fl, ft, fr, fb)

    # Fine ±2% polish around best_frac
    fl0, ft0, fr0, fb0 = best_frac
    for d in (-0.02, -0.01, 0.0, 0.01, 0.02):
        for dt in (-0.02, -0.01, 0.0, 0.01, 0.02):
            fl = max(0.0, min(0.18, fl0 + d * 0.5))
            ft = max(0.0, min(0.18, ft0 + dt))
            fr = max(0.80, min(1.0, fr0 + d))
            fb = max(0.84, min(1.0, fb0 + dt * 0.5))
            x0, y0, x1, y1 = int(W * fl), int(H * ft), int(W * fr), int(H * fb)
            if x1 - x0 < 160 or y1 - y0 < 130:
                continue
            sc = _top_k_mean_align([im[y0:y1, x0:x1] for im in sample_imgs], k=4)
            if sc > best_score + 0.005:
                best_score = sc
                best_frac = (fl, ft, fr, fb)

    return best_frac, best_score


def apply_frac_crop(img: np.ndarray, frac: tuple[float, float, float, float], out_w: int = 384, out_h: int = 320) -> np.ndarray:
    fl, ft, fr, fb = frac
    if fl == 0.0 and ft == 0.0 and fr == 1.0 and fb == 1.0 and img.shape[0] == out_h and img.shape[1] == out_w:
        return img
    H, W = img.shape[:2]
    x0, y0, x1, y1 = int(round(W * fl)), int(round(H * ft)), int(round(W * fr)), int(round(H * fb))
    return np.array(Image.fromarray(img[y0:y1, x0:x1]).resize((out_w, out_h), Image.LANCZOS))


# Precomputed geometric masks for 64x64 cell prelabeling
_YY, _XX = np.ogrid[:64, :64]
_DIST2 = (_YY - 31.5) ** 2 + (_XX - 31.5) ** 2
_CORE_MASK = _DIST2 <= 20.0 ** 2
_CORNER_MASK = _DIST2 >= 34.0 ** 2
# Interior-only diagonal cross masks (strictly inside orb radius <= 21px so dark checkerboard corners NEVER trigger Thorn!)
_DIAG1_IN = np.zeros((64, 64), dtype=bool)
_DIAG2_IN = np.zeros((64, 64), dtype=bool)
for _k in range(16, 48):
    for _o in range(-2, 3):
        if 0 <= _k + _o < 64:
            if (_k - 31.5) ** 2 + ((_k + _o) - 31.5) ** 2 <= 21.0 ** 2:
                _DIAG1_IN[_k, _k + _o] = True
            if (_k - 31.5) ** 2 + ((63 - (_k + _o)) - 31.5) ** 2 <= 21.0 ** 2:
                _DIAG2_IN[_k, 63 - (_k + _o)] = True


def prelabel_real_pad0_board(
    img_a: np.ndarray,
    img_b: np.ndarray,
    rows: int = 5,
    cols: int = 6,
) -> tuple[np.ndarray, np.ndarray, dict[str, int]]:
    """
    Calibrated multi-skin, multi-theme P&D 0 prelabeler verified against real EX/Normal frames.
    Returns `(target [30, 21], mask [30, 21], stats_dict)`.
    Cells that are blank/combo-cleared checkerboard tiles get `element_mask = 0` so they never
    corrupt training labels!
    """
    n_cells = rows * cols
    tgt = np.zeros((n_cells, PAD0_OUTPUT_DIM), dtype=np.float32)
    msk = np.zeros((n_cells, PAD0_OUTPUT_DIM), dtype=np.float32)

    ha, sa, va = rgb_to_hsv_np(img_a)
    hb, sb, vb = rgb_to_hsv_np(img_b)
    diff_ab = np.abs(img_b.astype(np.float32) - img_a.astype(np.float32)).mean(axis=2)

    stats = {"valid_cells": 0, "blank_cells": 0, "locked": 0, "thorn": 0, "enhanced": 0, "roulette": 0}
    el_a_list: list[int] = []
    el_b_list: list[int] = []

    def classify_cell_basic(h_cell, s_cell, v_cell, rgb_cell) -> tuple[int, bool, dict[str, bool]]:
        core_h = h_cell[_CORE_MASK]
        core_s = s_cell[_CORE_MASK]
        core_v = v_cell[_CORE_MASK]
        corner_s = s_cell[_CORNER_MASK]
        corner_v = v_cell[_CORNER_MASK]

        mean_s = float(core_s.mean())
        mean_v = float(core_v.mean())
        core_std = float(rgb_cell[12:52, 12:52].astype(np.float32).std() / 255.0)
        sat_contrast = mean_s - float(corner_s.mean())

        # Detect blank/cleared checkerboard square during combo animation -> mask out!
        if mean_s < 0.14 and core_std < 0.065 and mean_v > 0.25 and mean_v < 0.80:
            return PAD0_ELEMENT_TO_IDX["UNKNOWN"], False, {}

        # Cloud check
        bright_white = float(((core_v > 0.85) & (core_s < 0.14)).mean())
        is_cloud = bright_white >= 0.72 and mean_v > 0.84 and mean_s < 0.14
        # Blind check
        is_blind = (not is_cloud) and mean_v < 0.16 and mean_s < 0.22

        if is_cloud or is_blind:
            return PAD0_ELEMENT_TO_IDX["HIDDEN"], True, {
                "CLOUD": is_cloud, "BLIND": is_blind, "LOCKED": False, "THORN": False, "ENHANCED": False
            }

        # Circular weighted hue mean
        rad = np.deg2rad(core_h)
        w = 0.20 + core_s
        mh = float((np.rad2deg(np.arctan2((np.sin(rad) * w).sum(), (np.cos(rad) * w).sum())) + 360.0) % 360.0)

        # Reject heavily occluded / combo-text cells where hue dispersion is chaotic
        bright_core_white = float(((core_v > 0.82) & (core_s < 0.24)).mean())
        dark_core_ratio = float((core_v < 0.34).mean())
        # Check purple/magenta spikes in 4 outer corners (authentic P&D 0 Poison skull!)
        purp_corner = float(
            (((h_cell[_CORNER_MASK] >= 255.0) | (h_cell[_CORNER_MASK] <= 20.0))
             & (s_cell[_CORNER_MASK] >= 0.20)
             & (v_cell[_CORNER_MASK] >= 0.20)).mean()
        )
        if dark_core_ratio >= 0.28 and bright_core_white >= 0.14 and (mh >= 280.0 or mh < 30.0):
            # Real P&D 0 Mortal Poison: dark violet-black shell + bright white skull core (seen in _kP3Ctzl9og!)
            el = PAD0_ELEMENT_TO_IDX["MORTAL_POISON"]
        elif purp_corner >= 0.24 and bright_core_white >= 0.22 and dark_core_ratio >= 0.08 and mean_v >= 0.40:
            # Real P&D 0 Poison: white skull core + purple-magenta outer spikes
            el = PAD0_ELEMENT_TO_IDX["POISON"]
        elif (sat_contrast < 0.04 and mean_s < 0.24) or (180.0 <= mh <= 258.0 and mean_v < 0.50 and dark_core_ratio >= 0.18):
            # Real P&D 0 Jammer: either silver-grey orb OR dark navy-slate spiky Jammer (seen in Xiaomi 15 151109 / EX5!)
            dark_rim = float((v_cell[6:58, 6:58] < 0.38).mean())
            if dark_rim > 0.14 and core_std > 0.08:
                el = PAD0_ELEMENT_TO_IDX["JAMMER"]
            else:
                return PAD0_ELEMENT_TO_IDX["UNKNOWN"], False, {}
        elif mh >= 346.0 or mh < 26.0:
            el = PAD0_ELEMENT_TO_IDX["FIRE"]
        elif 26.0 <= mh < 74.0:
            el = PAD0_ELEMENT_TO_IDX["LIGHT"]
        elif 74.0 <= mh < 168.0:
            el = PAD0_ELEMENT_TO_IDX["WOOD"]
        elif 168.0 <= mh < 245.0:
            el = PAD0_ELEMENT_TO_IDX["WATER"]
        elif 245.0 <= mh < 306.0:
            el = PAD0_ELEMENT_TO_IDX["DARK"]
        else:
            el = PAD0_ELEMENT_TO_IDX["HEART"]

        # Real EX7-calibrated Top-Left Golden Padlock detector (`4xMfMTLfY5M`)
        tl_h = h_cell[2:24, 2:24]
        tl_s = s_cell[2:24, 2:24]
        tl_v = v_cell[2:24, 2:24]
        gold_tl = float(((tl_h >= 36.0) & (tl_h <= 58.0) & (tl_s >= 0.54) & (tl_v >= 0.68)).mean())
        is_locked = gold_tl >= 0.20 and (el != PAD0_ELEMENT_TO_IDX["LIGHT"])

        # Strict interior-only Diagonal Metallic X-Strap Thorn detector (ZERO dark-checkerboard corner leaks!)
        d1_dark = float(((s_cell[_DIAG1_IN] < 0.26) & (v_cell[_DIAG1_IN] < 0.44)).mean())
        d2_dark = float(((s_cell[_DIAG2_IN] < 0.26) & (v_cell[_DIAG2_IN] < 0.44)).mean())
        center_bright = float((v_cell[24:40, 24:40] > 0.55).mean())
        is_thorn = (d1_dark >= 0.22 and d2_dark >= 0.22 and center_bright < 0.72 and el in (0, 1, 2, 3, 4, 5))

        # High-precision Top-Right Enhanced (+) sparkle detector (must beat ALL 3 other corners by >= 0.20!)
        tr_b = float(((v_cell[4:22, 42:60] > 0.90) & (s_cell[4:22, 42:60] < 0.26)).mean())
        tl_b = float(((v_cell[4:22, 4:22] > 0.90) & (s_cell[4:22, 4:22] < 0.26)).mean())
        bl_b = float(((v_cell[42:60, 4:22] > 0.90) & (s_cell[42:60, 4:22] < 0.26)).mean())
        br_b = float(((v_cell[42:60, 42:60] > 0.90) & (s_cell[42:60, 42:60] < 0.26)).mean())
        is_enhanced = (tr_b >= 0.22 and (tr_b - max(tl_b, bl_b, br_b)) >= 0.18 and float(corner_v.mean()) < 0.68)

        return el, True, {
            "CLOUD": False,
            "BLIND": False,
            "LOCKED": is_locked,
            "THORN": is_thorn,
            "ENHANCED": is_enhanced,
        }

    # Evaluate frame B (primary) and frame A (for Roulette change detection)
    flags_b_list = []
    valid_list = []
    for r in range(rows):
        for c in range(cols):
            y0, y1, x0, x1 = r * 64, (r + 1) * 64, c * 64, (c + 1) * 64
            ea, va_ok, _ = classify_cell_basic(ha[y0:y1, x0:x1], sa[y0:y1, x0:x1], va[y0:y1, x0:x1], img_a[y0:y1, x0:x1])
            eb, vb_ok, fb_flags = classify_cell_basic(hb[y0:y1, x0:x1], sb[y0:y1, x0:x1], vb[y0:y1, x0:x1], img_b[y0:y1, x0:x1])
            el_a_list.append(ea)
            el_b_list.append(eb)
            valid_list.append(vb_ok)
            flags_b_list.append(fb_flags)

    # Identify Roulette cells (1..6 cells that clearly changed basic element between A and B)
    roulette_idxs = []
    for idx in range(n_cells):
        r, c = divmod(idx, cols)
        d = float(diff_ab[r * 64 + 10 : (r + 1) * 64 - 10, c * 64 + 10 : (c + 1) * 64 - 10].mean())
        if valid_list[idx] and el_a_list[idx] < 6 and el_b_list[idx] < 6 and el_a_list[idx] != el_b_list[idx] and d >= 22.0:
            roulette_idxs.append(idx)
    if len(roulette_idxs) > 6:
        roulette_idxs = []  # Transition, not roulette

    for idx in range(n_cells):
        tgt[idx, 0] = 1.0
        msk[idx, 0] = 1.0
        if not valid_list[idx]:
            stats["blank_cells"] += 1
            continue
        stats["valid_cells"] += 1
        eb = el_b_list[idx]
        tgt[idx, PAD0_SLICE_ELEMENT[0] + eb] = 1.0
        msk[idx, PAD0_SLICE_ELEMENT[0] : PAD0_SLICE_ELEMENT[1]] = 1.0

        # Flag targets & masks
        msk[idx, PAD0_SLICE_FLAGS[0] : PAD0_SLICE_FLAGS[1]] = 1.0
        fl = flags_b_list[idx]
        for fname in ("ENHANCED", "LOCKED", "BLIND", "THORN", "CLOUD"):
            if fl.get(fname, False):
                tgt[idx, PAD0_SLICE_FLAGS[0] + PAD0_FLAG_TO_IDX[fname]] = 1.0
                if fname == "LOCKED":
                    stats["locked"] += 1
                elif fname == "THORN":
                    stats["thorn"] += 1
                elif fname == "ENHANCED":
                    stats["enhanced"] += 1
        if idx in roulette_idxs:
            tgt[idx, PAD0_SLICE_FLAGS[0] + PAD0_FLAG_TO_IDX["ROULETTE"]] = 1.0
            stats["roulette"] += 1

    return tgt, msk, stats


# ---------------------------------------------------------------------------
# P&D 0-Faithful Domain-Authentic Rare Gimmick Compositor (zero cross-split leak!)
# ---------------------------------------------------------------------------

def _draw_pad0_special_orb(orb_kind: str, rng: random.Random) -> Image.Image:
    """Renders a 64x64 RGBA glossy P&D 0-faithful Jammer / Poison / MortalPoison / Bomb orb."""
    im = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    cx, cy = 32, 32

    if orb_kind == "JAMMER":
        if rng.random() < 0.50:
            # Classic glossy metallic cool-grey / silver 3D Jammer orb
            for r in range(27, 0, -1):
                t = 1.0 - r / 27.0
                v = int(95 + 105 * (t ** 0.7))
                d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(v - 6, v, v + 10, 255))
            d.ellipse((5, 5, 59, 59), outline=(45, 50, 58, 255), width=2)
            d.polygon([(20, 22), (32, 16), (44, 22), (40, 42), (32, 47), (24, 42)], outline=(52, 56, 65, 220), fill=(115, 122, 134, 220))
            d.line([(22, 26), (31, 32), (25, 41)], fill=(42, 46, 54, 240), width=3)
            d.line([(42, 26), (34, 34), (40, 42)], fill=(42, 46, 54, 240), width=3)
            d.ellipse((15, 10, 32, 21), fill=(240, 246, 255, 145))
        else:
            # Authentic P&D 0 dark navy-slate spiky Jammer monster-cloud with glowing yellow eyes (seen in EX5/EX10!)
            pts = []
            for k in range(12):
                ang = k * math.pi / 6.0
                rr = 26 if k % 2 == 0 else 19
                pts.append((cx + rr * math.cos(ang), cy + rr * math.sin(ang)))
            d.polygon(pts, fill=(42, 54, 78, 255), outline=(140, 165, 200, 255))
            d.ellipse((14, 15, 50, 50), fill=(32, 42, 64, 255))
            # Angry glowing yellow eyes
            d.polygon([(19, 27), (29, 31), (21, 35)], fill=(255, 225, 65, 255))
            d.polygon([(45, 27), (35, 31), (43, 35)], fill=(255, 225, 65, 255))
            d.arc((24, 36, 40, 45), 190, 350, fill=(170, 195, 225, 220), width=2)

    elif orb_kind == "POISON":
        if rng.random() < 0.65:
            # Authentic P&D 0 Poison: vivid purple-magenta 4-spike base + large white skull face
            pts = []
            for k in range(12):
                ang = k * math.pi / 6.0 + math.pi / 12.0
                rr = 28 if k % 2 == 0 else 20
                pts.append((cx + rr * math.cos(ang), cy + rr * math.sin(ang)))
            d.polygon(pts, fill=(145, 38, 175, 255), outline=(65, 14, 88, 255))
            d.ellipse((14, 12, 50, 44), fill=(246, 240, 250, 255), outline=(88, 24, 112, 255), width=2)
            d.rectangle((22, 38, 42, 50), fill=(246, 240, 250, 255), outline=(88, 24, 112, 255), width=2)
            d.ellipse((20, 24, 29, 34), fill=(42, 12, 55, 255))
            d.ellipse((35, 24, 44, 34), fill=(42, 12, 55, 255))
            d.line([(28, 42), (28, 50)], fill=(65, 18, 82, 255), width=2)
            d.line([(36, 42), (36, 50)], fill=(65, 18, 82, 255), width=2)
        else:
            # Classic droplet Poison variant
            for r in range(27, 0, -1):
                t = 1.0 - r / 27.0
                rr = int(68 + 85 * t)
                gg = int(20 + 38 * t)
                bb = int(85 + 90 * t)
                d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(rr, gg, bb, 255))
            d.ellipse((5, 5, 59, 59), outline=(42, 10, 56, 255), width=2)
            d.polygon([(32, 13), (45, 36), (39, 48), (25, 48), (19, 36)], fill=(195, 70, 225, 220), outline=(50, 12, 65, 255))
            d.ellipse((25, 31, 33, 39), fill=(245, 170, 255, 210))
            d.ellipse((35, 36, 40, 41), fill=(245, 170, 255, 190))

    elif orb_kind == "MORTAL_POISON":
        # Very dark crimson-black deadly orb with glowing white-violet skull
        for r in range(27, 0, -1):
            t = 1.0 - r / 27.0
            rr = int(48 + 70 * t)
            gg = int(8 + 20 * t)
            bb = int(42 + 52 * t)
            d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(rr, gg, bb, 255))
        d.ellipse((5, 5, 59, 59), outline=(22, 4, 26, 255), width=3)
        # Crisp bright white skull face
        d.ellipse((19, 15, 45, 39), fill=(245, 232, 248, 245), outline=(60, 12, 45, 255), width=2)
        d.rectangle((25, 34, 39, 45), fill=(245, 232, 248, 245))
        d.ellipse((23, 24, 30, 31), fill=(35, 6, 30, 255))
        d.ellipse((34, 24, 41, 31), fill=(35, 6, 30, 255))
        d.line([(29, 39), (29, 45)], fill=(45, 10, 40, 255), width=2)
        d.line([(35, 39), (35, 45)], fill=(45, 10, 40, 255), width=2)

    elif orb_kind == "BOMB":
        # Charcoal iron bomb sphere + brass fuse cap + bright fiery spark!
        for r in range(25, 0, -1):
            t = 1.0 - r / 25.0
            v = int(28 + 62 * (t ** 1.2))
            d.ellipse((cx - r - 2, cy - r + 3, cx + r - 2, cy + r + 3), fill=(v, v + 2, v + 6, 255))
        d.ellipse((5, 10, 55, 60), outline=(14, 16, 22, 255), width=2)
        d.ellipse((14, 17, 28, 28), fill=(180, 190, 205, 145))
        # Fuse neck & spark at top-right
        d.rectangle((38, 9, 47, 17), fill=(115, 105, 95, 255), outline=(35, 30, 25, 255))
        d.line([(44, 11), (53, 5)], fill=(190, 160, 110, 255), width=3)
        # Burning red-orange-yellow spark star
        sx, sy = 53 + rng.randint(-2, 1), 7 + rng.randint(-1, 2)
        d.ellipse((sx - 8, sy - 8, sx + 8, sy + 8), fill=(255, 65, 20, 230))
        d.ellipse((sx - 5, sy - 5, sx + 5, sy + 5), fill=(255, 180, 30, 245))
        d.ellipse((sx - 2, sy - 2, sx + 2, sy + 2), fill=(255, 255, 220, 255))

    return im.filter(ImageFilter.GaussianBlur(radius=0.35))


def _overlay_pad0_lock(cell_im: Image.Image) -> Image.Image:
    """Draws authentic P&D 0 Top-Left golden padlock matching real EX7 frames (`4xMfMTLfY5M`)."""
    ov = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    # Shackle arc
    d.arc((7, 2, 21, 16), 180, 360, fill=(255, 232, 90, 255), width=3)
    # Golden padlock body
    d.rounded_rectangle((5, 10, 23, 25), radius=3, fill=(246, 196, 38, 255), outline=(110, 68, 8, 255), width=2)
    d.ellipse((12, 14, 16, 18), fill=(82, 46, 6, 255))
    d.polygon([(13, 17), (15, 17), (16, 22), (12, 22)], fill=(82, 46, 6, 255))
    return Image.alpha_composite(cell_im.convert("RGBA"), ov).convert("RGB")


def _overlay_pad0_plus(cell_im: Image.Image) -> Image.Image:
    """Draws authentic P&D 0 Top-Right golden-white `+` sparkle badge matching `zZwuHoc7wYM`."""
    ov = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    cx, cy = 51, 13
    d.ellipse((cx - 10, cy - 10, cx + 10, cy + 10), fill=(255, 245, 170, 120))
    d.rectangle((cx - 7, cy - 2, cx + 7, cy + 2), fill=(255, 252, 230, 255), outline=(180, 120, 15, 230))
    d.rectangle((cx - 2, cy - 7, cx + 2, cy + 7), fill=(255, 252, 230, 255), outline=(180, 120, 15, 230))
    return Image.alpha_composite(cell_im.convert("RGBA"), ov).convert("RGB")


def _overlay_pad0_minus(cell_im: Image.Image) -> Image.Image:
    """Draws P&D 0 ice-blue `-` weakened drop badge."""
    ov = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    cx, cy = 50, 50
    d.ellipse((cx - 11, cy - 11, cx + 11, cy + 11), fill=(30, 95, 220, 215), outline=(195, 230, 255, 255), width=2)
    d.rectangle((cx - 6, cy - 2, cx + 6, cy + 2), fill=(240, 250, 255, 255))
    return Image.alpha_composite(cell_im.convert("RGBA"), ov).convert("RGB")


def _overlay_pad0_thorn(cell_im: Image.Image) -> Image.Image:
    """Draws authentic P&D 0 diagonal dark-metallic barbed X-straps matching `zZwuHoc7wYM` & `4xMfMTLfY5M`."""
    ov = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    # Two crossed dark-iron barbed bands with bright metallic inner edge
    d.line([(6, 6), (58, 58)], fill=(42, 46, 56, 245), width=6)
    d.line([(58, 6), (6, 58)], fill=(42, 46, 56, 245), width=6)
    d.line([(8, 8), (56, 56)], fill=(155, 165, 185, 225), width=2)
    d.line([(56, 8), (8, 56)], fill=(155, 165, 185, 225), width=2)
    # 4 protruding metallic corner thorns
    for px, py, dx, dy in [(7, 7, -4, -4), (57, 7, 4, -4), (7, 57, -4, 4), (57, 57, 4, 4)]:
        d.polygon([(px, py), (px + dx * 2, py + dy), (px + dx, py + dy * 2)], fill=(75, 82, 98, 255))
    # Small thorns along the cross
    for bx, by in [(20, 20), (44, 44), (44, 20), (20, 44)]:
        d.polygon([(bx - 5, by), (bx, by - 5), (bx + 5, by), (bx, by + 5)], fill=(58, 64, 78, 240))
    return Image.alpha_composite(cell_im.convert("RGBA"), ov).convert("RGB")


def _overlay_pad0_blind(cell_im: Image.Image, rng: random.Random) -> Image.Image:
    """Draws P&D 0 pitch-black Super-Blind orb cover."""
    arr = np.array(cell_im, dtype=np.float32) * rng.uniform(0.06, 0.14)
    im = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8)).convert("RGBA")
    d = ImageDraw.Draw(im)
    d.ellipse((6, 6, 58, 58), fill=(18, 18, 24, 232), outline=(42, 42, 54, 255), width=2)
    d.ellipse((16, 12, 34, 23), fill=(58, 58, 72, 130))
    return im.convert("RGB")


def _overlay_pad0_roulette_ring(cell_im: Image.Image, phase: float) -> Image.Image:
    """Draws P&D 0's spinning white/rainbow corner brackets around a Roulette cell."""
    ov = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    c1 = (255, 255, 240, 230) if phase < 0.5 else (180, 245, 255, 230)
    d.rounded_rectangle((2, 2, 61, 61), radius=8, outline=c1, width=3)
    d.rounded_rectangle((5, 5, 58, 58), radius=6, outline=(255, 200, 90, 170), width=2)
    return Image.alpha_composite(cell_im.convert("RGBA"), ov).convert("RGB")


def synthesize_gimmick_board_variant(
    img_a: np.ndarray,
    img_b: np.ndarray,
    tgt: np.ndarray,
    msk: np.ndarray,
    rng: random.Random,
    rows: int = 5,
    cols: int = 6,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """
    Applies a realistic bundle of P&D 0 gimmicks onto a REAL P&D 0 board pair `(img_a, img_b)`
    and updates exact ground-truth targets & masks!
    """
    a_im = Image.fromarray(img_a.copy())
    b_im = Image.fromarray(img_b.copy())
    new_t = tgt.copy()
    new_m = msk.copy()

    # Collect valid clean cell crops on THIS SAME BOARD for authentic Roulette element swaps!
    valid_cells = [i for i in range(rows * cols) if new_m[i, PAD0_SLICE_ELEMENT[0]] > 0.5 and new_t[i, PAD0_SLICE_ELEMENT[0] : PAD0_SLICE_ELEMENT[0] + 6].sum() > 0.5]
    if len(valid_cells) < 12:
        return img_a, img_b, tgt, msk

    def paste_cell(im: Image.Image, idx: int, cell: Image.Image) -> None:
        r, c = divmod(idx, cols)
        im.paste(cell, (c * 64, r * 64))

    def get_cell(im: Image.Image, idx: int) -> Image.Image:
        r, c = divmod(idx, cols)
        return im.crop((c * 64, r * 64, (c + 1) * 64, (r + 1) * 64))

    used: set[int] = set()

    # 1. Special P&D 0 Orbs (Jammer / Poison / MortalPoison / Bomb): 2..6 orbs
    if rng.random() < 0.85:
        k_spec = rng.randint(2, 6)
        chosen = rng.sample(valid_cells, min(k_spec, len(valid_cells)))
        for idx in chosen:
            orb_kind = rng.choice(["JAMMER", "POISON", "MORTAL_POISON", "BOMB"])
            sp = _draw_pad0_special_orb(orb_kind, rng)
            # Composite onto real checkerboard background (dim existing orb core cleanly)
            for im in (a_im, b_im):
                base = get_cell(im, idx).convert("RGBA")
                # Fade center softly into neutral checkerboard average before pasting special orb
                b_arr = np.array(base, dtype=np.float32)
                bg_col = b_arr[_CORNER_MASK].mean(axis=0)
                bg_img = Image.new("RGBA", (64, 64), (int(bg_col[0]), int(bg_col[1]), int(bg_col[2]), 255))
                comp = Image.alpha_composite(bg_img, sp).convert("RGB")
                paste_cell(im, idx, comp)
            new_t[idx, PAD0_SLICE_ELEMENT[0] : PAD0_SLICE_ELEMENT[1]] = 0.0
            new_t[idx, PAD0_SLICE_ELEMENT[0] + PAD0_ELEMENT_TO_IDX[orb_kind]] = 1.0
            new_t[idx, PAD0_SLICE_FLAGS[0] : PAD0_SLICE_FLAGS[1]] = 0.0
            new_m[idx, PAD0_SLICE_ELEMENT[0] : PAD0_SLICE_FLAGS[1]] = 1.0
            used.add(idx)

    # 2. Per-orb flags: LOCKED, ENHANCED (+), MINUS (-), THORN, BLIND
    avail = [i for i in valid_cells if i not in used]
    rng.shuffle(avail)
    ptr = 0

    for flag_name, fn, count_rng in [
        ("LOCKED", _overlay_pad0_lock, (2, 5)),
        ("ENHANCED", _overlay_pad0_plus, (2, 5)),
        ("MINUS", _overlay_pad0_minus, (2, 4)),
        ("THORN", _overlay_pad0_thorn, (1, 4)),
    ]:
        if rng.random() < 0.72 and ptr < len(avail):
            cnt = min(rng.randint(*count_rng), len(avail) - ptr)
            for idx in avail[ptr : ptr + cnt]:
                paste_cell(a_im, idx, fn(get_cell(a_im, idx)))
                paste_cell(b_im, idx, fn(get_cell(b_im, idx)))
                new_t[idx, PAD0_SLICE_FLAGS[0] + PAD0_FLAG_TO_IDX[flag_name]] = 1.0
                new_m[idx, PAD0_SLICE_FLAGS[0] + PAD0_FLAG_TO_IDX[flag_name]] = 1.0
            ptr += cnt

    # 3. Super-Blind orbs (2..5 cells -> HIDDEN + BLIND)
    if rng.random() < 0.55 and ptr < len(avail):
        cnt = min(rng.randint(2, 5), len(avail) - ptr)
        for idx in avail[ptr : ptr + cnt]:
            paste_cell(a_im, idx, _overlay_pad0_blind(get_cell(a_im, idx), rng))
            paste_cell(b_im, idx, _overlay_pad0_blind(get_cell(b_im, idx), rng))
            new_t[idx, PAD0_SLICE_ELEMENT[0] : PAD0_SLICE_ELEMENT[1]] = 0.0
            new_t[idx, PAD0_SLICE_ELEMENT[0] + PAD0_ELEMENT_TO_IDX["HIDDEN"]] = 1.0
            new_t[idx, PAD0_SLICE_FLAGS[0] : PAD0_SLICE_FLAGS[1]] = 0.0
            new_t[idx, PAD0_SLICE_FLAGS[0] + PAD0_FLAG_TO_IDX["BLIND"]] = 1.0
            new_m[idx, PAD0_SLICE_ELEMENT[0] : PAD0_SLICE_FLAGS[1]] = 1.0
            used.add(idx)
        ptr += cnt

    # 4. Dual-Frame Roulette (1..3 cells): swap REAL orb between frame A and frame B + glowing border!
    if rng.random() < 0.65 and ptr < len(avail):
        cnt = min(rng.randint(1, 3), len(avail) - ptr)
        for idx in avail[ptr : ptr + cnt]:
            el_b = int(new_t[idx, PAD0_SLICE_ELEMENT[0] : PAD0_SLICE_ELEMENT[1]].argmax())
            # Pick a donor cell on the same board with a DIFFERENT basic element for frame A
            donors = [
                j for j in valid_cells
                if j != idx and j not in used and int(new_t[j, PAD0_SLICE_ELEMENT[0] : PAD0_SLICE_ELEMENT[1]].argmax()) != el_b
            ]
            if not donors:
                continue
            donor = rng.choice(donors)
            cell_a_new = _overlay_pad0_roulette_ring(get_cell(a_im, donor), 0.2)
            cell_b_new = _overlay_pad0_roulette_ring(get_cell(b_im, idx), 0.8)
            paste_cell(a_im, idx, cell_a_new)
            paste_cell(b_im, idx, cell_b_new)
            new_t[idx, PAD0_SLICE_FLAGS[0] + PAD0_FLAG_TO_IDX["ROULETTE"]] = 1.0
            new_m[idx, PAD0_SLICE_FLAGS[0] + PAD0_FLAG_TO_IDX["ROULETTE"]] = 1.0
            used.add(idx)
        ptr += cnt

    # 5. Full-Row or Full-Column Caution Tape (42% chance)
    if rng.random() < 0.42:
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
        # Diagonal black+yellow caution stripes along border bands + translucent center sheen
        td.rectangle((0, 0, tw - 1, th - 1), fill=(255, 225, 45, 58), outline=(255, 210, 20, 235), width=4)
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
            new_t[idx, PAD0_SLICE_FLAGS[0] + PAD0_FLAG_TO_IDX["TAPE"]] = 1.0
            new_m[idx, PAD0_SLICE_FLAGS[0] + PAD0_FLAG_TO_IDX["TAPE"]] = 1.0

    # 6. Fluffy White Cloud Block (1x2, 2x2, or 2x3; 40% chance)
    if rng.random() < 0.40:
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
                new_t[idx, PAD0_SLICE_ELEMENT[0] : PAD0_SLICE_ELEMENT[1]] = 0.0
                new_t[idx, PAD0_SLICE_ELEMENT[0] + PAD0_ELEMENT_TO_IDX["HIDDEN"]] = 1.0
                new_t[idx, PAD0_SLICE_FLAGS[0] : PAD0_SLICE_FLAGS[1]] = 0.0
                new_t[idx, PAD0_SLICE_FLAGS[0] + PAD0_FLAG_TO_IDX["CLOUD"]] = 1.0
                new_m[idx, PAD0_SLICE_ELEMENT[0] : PAD0_SLICE_FLAGS[1]] = 1.0

    return np.array(a_im), np.array(b_im), new_t, new_m


def build_label_qa_sheet(
    images: list[np.ndarray],
    targets: list[np.ndarray],
    masks: list[np.ndarray],
    titles: list[str],
    dest: Path,
    max_boards: int = 16,
) -> None:
    short_el = ["W", "F", "G", "L", "D", "H", "J", "P", "M", "B", "?", "U"]
    short_fl = ["+", "-", "Lk", "Bl", "Th", "Cl", "Tp", "Rl"]
    n = min(max_boards, len(images))
    cols_g = 4
    rows_g = max(1, (n + cols_g - 1) // cols_g)
    tw, th = 384, 340
    canvas = Image.new("RGB", (cols_g * tw, rows_g * th), (15, 18, 24))
    draw = ImageDraw.Draw(canvas)
    for i in range(n):
        gr, gc = divmod(i, cols_g)
        ox, oy = gc * tw, gr * th + 20
        canvas.paste(Image.fromarray(images[i]), (ox, oy))
        draw.text((ox + 4, gr * th + 3), titles[i][:44], fill=(240, 245, 255))
        t = targets[i]
        m = masks[i]
        for idx in range(30):
            r, c = divmod(idx, 6)
            cx, cy = ox + c * 64, oy + r * 64
            if m[idx, PAD0_SLICE_ELEMENT[0]] < 0.5:
                draw.text((cx + 22, cy + 24), "X", fill=(255, 80, 80))
                continue
            el = int(t[idx, PAD0_SLICE_ELEMENT[0] : PAD0_SLICE_ELEMENT[1]].argmax())
            fls = [short_fl[k] for k in range(len(short_fl)) if t[idx, PAD0_SLICE_FLAGS[0] + k] > 0.5]
            lbl = short_el[el] + ("" if not fls else " " + ",".join(fls))
            draw.rectangle((cx + 2, cy + 44, cx + 62, cy + 62), fill=(0, 0, 0))
            draw.text((cx + 5, cy + 47), lbl[:10], fill=(120, 255, 180))
    dest.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(dest, quality=88)


def main() -> None:
    parser = argparse.ArgumentParser(description="Build zero-leakage P&D 0 dual-frame dataset")
    parser.add_argument("--corpus-dir", type=Path, default=REPO_ROOT / "backups" / "pad0_training_inbox" / "youtube_corpus_v1")
    parser.add_argument("--real-device-dir", type=Path, default=REPO_ROOT / "backups" / "pad0_training_inbox" / "xiaomi15_real_train")
    parser.add_argument("--user-val-dir", type=Path, default=REPO_ROOT / "backups" / "pad0_training_inbox" / "user_xiaomi15_val")
    parser.add_argument("--out-dir", type=Path, default=REPO_ROOT / "ml" / "datasets" / "pad0_v1")
    parser.add_argument("--synth-per-real", type=int, default=2, help="Gimmick-augmented variants per real board")
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    args.out_dir.mkdir(parents=True, exist_ok=True)
    rng = random.Random(args.seed)

    # Group all extracted board pairs by video_id
    boards_dir = args.corpus_dir / "boards"
    negs_dir = args.corpus_dir / "non_boards"
    manifest_path = args.corpus_dir / "corpus_manifest.json"
    vid_to_pairs: dict[str, list[tuple[Path, Path]]] = {}

    if manifest_path.is_file():
        mf = json.loads(manifest_path.read_text(encoding="utf-8"))
        for vrec in mf.get("videos", []):
            vid = vrec.get("video_id")
            for rec in vrec.get("records", []):
                stem = rec["stem"]
                pa = boards_dir / f"{stem}_a.webp"
                pb = boards_dir / f"{stem}_b.webp"
                if pa.is_file() and pb.is_file():
                    vid_to_pairs.setdefault(vid, []).append((pa, pb))
    else:
        for pa in sorted(boards_dir.glob("*_a.webp")):
            pb = pa.with_name(pa.name.replace("_a.webp", "_b.webp"))
            if not pb.is_file():
                continue
            # YouTube IDs are always 11 characters (may start with '_' like _kP3Ctzl9og)
            vid = pa.name[:11]
            vid_to_pairs.setdefault(vid, []).append((pa, pb))

    # Validate & sub-pixel snap every video's crop geometry!
    accepted_vids: dict[str, tuple[tuple[float, float, float, float], list[tuple[Path, Path]]]] = {}
    demoted_neg_pairs: list[tuple[Path, Path]] = []

    print(f"[PAD0 Dataset] Auditing {len(vid_to_pairs)} videos for exact 6x5 orb-grid alignment...", flush=True)
    for vid, pairs in sorted(vid_to_pairs.items()):
        probe = [np.array(Image.open(pa).convert("RGB")) for pa, _ in pairs[:: max(1, len(pairs) // 6)][:6]]
        frac, score = find_video_subcrop_snap(probe)
        if score >= 0.52 and len(pairs) >= 4:
            accepted_vids[vid] = (frac, pairs)
            print(f"  [ACCEPT] {vid:14s} | pairs={len(pairs):2d} | align_score={score:.3f} | snap={tuple(round(x,3) for x in frac)}", flush=True)
        else:
            demoted_neg_pairs.extend(pairs[:8])
            print(f"  [DEMOTE->NEG] {vid:11s} | pairs={len(pairs):2d} | align_score={score:.3f} (UI/menu/stats)", flush=True)

    # Strict video_id split: stratified across orb skins & portrait/landscape layouts (zero leakage!)
    preferred_val = [v for v in ("7IXR9z4xR_E", "LuF8pOEOVPE", "YLtzsARoMOg", "5-jesZQ5NOE") if v in accepted_vids]
    all_vids = sorted(accepted_vids.keys())
    if len(preferred_val) >= 3:
        val_vids = set(preferred_val)
    else:
        rng.shuffle(all_vids)
        n_val_vids = max(2, int(round(len(all_vids) * 0.25)))
        val_vids = set(all_vids[:n_val_vids])
    train_vids = set(v for v in all_vids if v not in val_vids)
    print(f"\n[PAD0 Split] train_vids={len(train_vids)} ({sorted(train_vids)}) | val_vids={len(val_vids)} ({sorted(val_vids)})", flush=True)

    # Collect non-board hard negatives
    all_negs = list(demoted_neg_pairs)
    if negs_dir.is_dir():
        for pa in sorted(negs_dir.glob("*_a.webp")):
            pb = pa.with_name(pa.name.replace("_a.webp", "_b.webp"))
            if pb.is_file():
                all_negs.append((pa, pb))
    rng.shuffle(all_negs)
    split_neg_idx = max(1, int(len(all_negs) * 0.78))
    train_negs = all_negs[:split_neg_idx]
    val_negs = all_negs[split_neg_idx:]

    def build_split(
        split_name: str,
        vids: set[str],
        neg_pairs: list[tuple[Path, Path]],
        synth_per_real: int,
        include_user_val: bool = False,
        pure_real_only: bool = False,
    ) -> dict[str, Any]:
        imgs_a, imgs_b, tgts, msks, wts, is_real = [], [], [], [], [], []
        qa_imgs, qa_tgts, qa_msks, qa_titles = [], [], [], []
        tot_stats = {"real_boards": 0, "synth_boards": 0, "neg_boards": 0, "locked": 0, "thorn": 0, "enhanced": 0, "roulette": 0}

        for vid in sorted(vids):
            frac, pairs = accepted_vids[vid]
            for pa, pb in pairs:
                ia = apply_frac_crop(np.array(Image.open(pa).convert("RGB")), frac)
                ib = apply_frac_crop(np.array(Image.open(pb).convert("RGB")), frac)
                # Strict PER-FRAME 6x5 orb-grid quality gate: eliminates menus/rocks/popups inside battle videos!
                frame_align = score_6x5_orb_alignment(ib)
                if frame_align < 0.62:
                    if not pure_real_only and frame_align < 0.35 and tot_stats["neg_boards"] < 240:
                        # Cleanly repurpose menu/popup/rock frames as high-value is_board=0 hard negatives!
                        t_neg = np.zeros((30, PAD0_OUTPUT_DIM), dtype=np.float32)
                        m_neg = np.zeros((30, PAD0_OUTPUT_DIM), dtype=np.float32)
                        m_neg[:, 0] = 1.0
                        imgs_a.append(ia)
                        imgs_b.append(ib)
                        tgts.append(t_neg)
                        msks.append(m_neg)
                        wts.append(1.5)
                        is_real.append(1)
                        tot_stats["neg_boards"] += 1
                    continue
                t, m, st = prelabel_real_pad0_board(ia, ib)
                if st["valid_cells"] < 25:
                    continue
                imgs_a.append(ia)
                imgs_b.append(ib)
                tgts.append(t)
                msks.append(m)
                wts.append(2.5)  # Real gameplay boards get higher sampling weight
                is_real.append(1)
                tot_stats["real_boards"] += 1
                for k in ("locked", "thorn", "enhanced", "roulette"):
                    tot_stats[k] += st[k]

                if len(qa_imgs) < 12 and (len(qa_imgs) == 0 or vid not in qa_titles[-1]):
                    qa_imgs.append(ib)
                    qa_tgts.append(t)
                    qa_msks.append(m)
                    qa_titles.append(f"REAL:{pa.stem}")

                if not pure_real_only:
                    for sv in range(synth_per_real):
                        sa, sb, st_t, st_m = synthesize_gimmick_board_variant(ia, ib, t, m, rng)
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

        # Add real phone training boards (strictly video-disjoint from user_val_dir, 3.5x weight!)
        if split_name == "train" and args.real_device_dir and args.real_device_dir.is_dir():
            rb_dir = args.real_device_dir / "boards"
            rd_count = 0
            for pa in sorted(rb_dir.glob("*_a.webp")):
                pb = pa.with_name(pa.name.replace("_a.webp", "_b.webp"))
                if not pb.is_file():
                    continue
                ia = np.array(Image.open(pa).convert("RGB").resize((384, 320), Image.LANCZOS))
                ib = np.array(Image.open(pb).convert("RGB").resize((384, 320), Image.LANCZOS))
                # Reject any frame with a white Android toast bar overlapping Row 0
                top_white = float(((ib[:40, 20:300].min(axis=2) > 225)).mean())
                if top_white > 0.30:
                    continue
                t, m, st = prelabel_real_pad0_board(ia, ib)
                if st["valid_cells"] < 24:
                    continue
                imgs_a.append(ia)
                imgs_b.append(ib)
                tgts.append(t)
                msks.append(m)
                wts.append(3.5)
                is_real.append(1)
                tot_stats["real_boards"] += 1
                rd_count += 1
                if not pure_real_only:
                    for sv in range(synth_per_real):
                        sa, sb, st_t, st_m = synthesize_gimmick_board_variant(ia, ib, t, m, rng)
                        imgs_a.append(sa)
                        imgs_b.append(sb)
                        tgts.append(st_t)
                        msks.append(st_m)
                        wts.append(1.4)
                        is_real.append(0)
                        tot_stats["synth_boards"] += 1
            print(f"  [REAL-DEVICE TRAIN] ingested {rd_count} clean Xiaomi 15 P&D 0 boards (+{rd_count * synth_per_real} synth)", flush=True)

        # Add held-out real Xiaomi 15 boards strictly to val splits!
        if include_user_val and args.user_val_dir.is_dir():
            ub = args.user_val_dir / "boards"
            for pa in sorted(ub.glob("*_a.webp")):
                pb = pa.with_name(pa.name.replace("_a.webp", "_b.webp"))
                if not pb.is_file():
                    continue
                ia = np.array(Image.open(pa).convert("RGB").resize((384, 320), Image.LANCZOS))
                ib = np.array(Image.open(pb).convert("RGB").resize((384, 320), Image.LANCZOS))
                t, m, st = prelabel_real_pad0_board(ia, ib)
                if st["valid_cells"] < 24:
                    continue
                imgs_a.append(ia)
                imgs_b.append(ib)
                tgts.append(t)
                msks.append(m)
                wts.append(2.5)
                is_real.append(1)
                tot_stats["real_boards"] += 1

        # Add non-board hard negatives (`is_board = 0`, element/flag masks = 0)
        if not pure_real_only:
            for pa, pb in neg_pairs:
                ia = np.array(Image.open(pa).convert("RGB").resize((384, 320), Image.LANCZOS))
                ib = np.array(Image.open(pb).convert("RGB").resize((384, 320), Image.LANCZOS))
                t = np.zeros((30, PAD0_OUTPUT_DIM), dtype=np.float32)
                m = np.zeros((30, PAD0_OUTPUT_DIM), dtype=np.float32)
                m[:, 0] = 1.0  # Only supervise is_board = 0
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
            build_label_qa_sheet(qa_imgs, qa_tgts, qa_msks, qa_titles, args.out_dir / f"qa_pad0_{split_name}.jpg")
        print(f"  [SAVED {split_name:8s}] {len(imgs_a):4d} boards -> {out_npz.name} | {tot_stats}", flush=True)
        return {"total_boards": len(imgs_a), **tot_stats}

    tr_rep = build_split("train", train_vids, train_negs, synth_per_real=args.synth_per_real, include_user_val=False)
    va_rep = build_split("val", val_vids, val_negs, synth_per_real=1, include_user_val=True)
    va_real_rep = build_split("val_real", val_vids, [], synth_per_real=0, include_user_val=True, pure_real_only=True)

    audit = {
        "zero_video_leakage": len(train_vids.intersection(val_vids)) == 0,
        "train_videos": sorted(train_vids),
        "val_videos": sorted(val_vids),
        "splits": {"train": tr_rep, "val": va_rep, "val_real": va_real_rep},
    }
    (args.out_dir / "dataset_audit_report.json").write_text(
        json.dumps(audit, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(f"\n[PAD0 Dataset COMPLETE] zero_video_leakage={audit['zero_video_leakage']} -> {args.out_dir}", flush=True)


if __name__ == "__main__":
    main()
