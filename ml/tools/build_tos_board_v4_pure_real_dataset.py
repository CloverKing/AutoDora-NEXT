#!/usr/bin/env python3
"""
Build 100% Pure-Real 68-Dim + Dual-Frame `team_bar` Dataset for `#1 BoardMasterV4`
==================================================================================
Strictly ZERO synthetic boards and ZERO pasted encyclopedia sticker composites!

Unifies ALL authentic pure-real ToS gameplay sources into:
  - `ml/datasets/phase4_v4/boards_6x5_pure_real_v4_{train,val}.npz`
  - `ml/datasets/phase4_v4/boards_6x8_pure_real_v4_{train,val}.npz`
  - `ml/datasets/phase4_v4/pure_real_v4_dataset_audit.json` (full 68-dim + 6-col buoy table)
  - `ml/datasets/phase4_v4/rare_state_review_queue.json` (rare frames ready for workbench review)
  - `ml/datasets/phase4_v4/qa_sheets/*.jpg` (visual QA sheets for TeamBar buoys & rare hits)

Sources unified (with strict video-level zero-leakage & zero-golden-holdout firewall):
  1. Pure-real verified base from `ml/datasets/phase4_v3/boards_{6x5,6x8}_{train,val}.npz`
     (strictly excludes ALL `synth_*` AND `enc_status_comp` pasted-sprite boards!).
  2. Full ToS Corpus Lake (`backups/corpus_lake/tos/corpus_registry.sqlite`, all 8 batches,
     including Round 1 `507` + Round 2 `291` 1080p gap harvests), fixing wide-sidebar `team_bar`
     crops via `meta_json["board_box"]` horizontal bounds, and applying topic-aware + HUD-aware
     masked partial supervision so legacy V3-XL blindness NEVER injects false negatives.
  3. Hand-verified real special-orb screenshots (`20261124_blessed_and_music_6colors` all 6 colors,
     `20261124_void_mark_and_luminous`, `20261125_dark_teal_question_30`) with exact 100% GT.
"""

from __future__ import annotations

from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import random
import sqlite3
import sys
import time
from typing import Any

import numpy as np
from PIL import Image, ImageDraw
import torch

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from ml.badge_micro_arch import BadgeMicroNetXL  # noqa: E402
from ml.board_master_arch import BoardMasterGridNet  # noqa: E402
from ml.board_master_v3_arch import BoardMasterGridNetV3XL  # noqa: E402
from ml.enemy_icon_v4_arch import ENEMY_ICON_V3_CLASSES as ENEMY_ICON_V4_CLASSES, EnemyIconUnifiedV4, STRIP_V4_H, STRIP_V4_W  # noqa: E402
from ml.schema import (  # noqa: E402
    CORNER_MARK_NAMES_V4,
    CORNER_MARK_TO_IDX_V4,
    ELEMENT_NAMES,
    ELEMENT_TO_IDX,
    EXTRA_STATE_NAMES_V4,
    EXTRA_STATE_TO_IDX_V4,
    HAZARD_NAMES,
    HAZARD_TO_IDX,
    NUM_CORNER_MARKS_V4,
    NUM_EXTRA_STATES_V4,
    NUM_HAZARDS,
    NUM_RACES,
    NUM_TEAM_BAR_BUOY,
    NUM_TILE_OVERLAYS,
    OUTPUT_DIM,
    OUTPUT_DIM_V4,
    RACE_NAMES,
    RACE_TO_IDX,
    SLICE_CORNER_MARKS_V4,
    SLICE_ELEMENT,
    SLICE_EXTRA_STATES_V4,
    SLICE_HAZARDS,
    SLICE_IS_RUNE,
    SLICE_RACE,
    SLICE_TILE_OVERLAY,
    SLICE_VARIANT,
    TEAM_BAR_BOTTOM_CELL_RATIO,
    TEAM_BAR_BUOY_NAMES,
    TEAM_BAR_H,
    TEAM_BAR_TOP_CELL_RATIO,
    TEAM_BAR_W,
    TILE_OVERLAY_NAMES,
    TILE_OVERLAY_TO_IDX,
    VARIANT_NAMES,
    VARIANT_TO_IDX,
)
from ml.tools.extract_tos_dataset import detect_tos_board  # noqa: E402

CORPUS_DIR = REPO_ROOT / "backups" / "corpus_lake" / "tos"
SQLITE_PATH = CORPUS_DIR / "corpus_registry.sqlite"
PHASE4_V3_DIR = REPO_ROOT / "ml" / "datasets" / "phase4_v3"
OUT_V4_DIR = REPO_ROOT / "ml" / "datasets" / "phase4_v4"
QA_DIR = OUT_V4_DIR / "qa_sheets"
GOLDEN_MANIFEST = REPO_ROOT / "ml" / "datasets" / "golden_regression" / "tos" / "manifest.json"
USER_MEDIA_DIR = REPO_ROOT / "backups" / "user_training_media"

# Mapping from YouTube harvest query_tag -> bits that MAY be present on that video
# (so unconfirmed cells keep mask=0 instead of being poisoned with false 0 negatives!)
QUERY_TAG_PROTECTED_BITS: dict[str, list[str]] = {
    "starting_buoy": ["BOARD_STARTING_BUOY"],
    "starting_buoy_r2": ["BOARD_STARTING_BUOY"],
    "member_buoy_r2": ["BOARD_STARTING_BUOY"],
    "music_orb": ["MUSIC_ORB", "BLESSED_SHIELD"],
    "blessed_shield": ["BLESSED_SHIELD"],
    "blessed_shield_r2": ["BLESSED_SHIELD"],
    "sticky": ["STICKY_CORROSION", "SHATTERED", "BURNING_TILE", "SCORCHING_TILE"],
    "trail_corrosion": ["STICKY_CORROSION", "CORRODED"],
    "miasma": ["MIASMA"],
    "mud_swamp": ["MUD_SWAMP"],
    "light_prison": ["LIGHT_PRISON"],
    "time_reduce": ["TIME_REDUCE_TERRAIN"],
    "barrier_terrain": ["BARRIER_TERRAIN"],
    "barrier_terrain_r2": ["BARRIER_TERRAIN"],
    "shattered_terrain": ["SHATTERED"],
    "shattered_terrain_r2": ["SHATTERED"],
    "char_orb_terrain": ["CHAR_ORB_TERRAIN", "TRAFFIC_LIGHT_MARKER"],
    "char_orb_terrain_r2": ["CHAR_ORB_TERRAIN", "TRAFFIC_LIGHT_MARKER"],
    "storm": ["STORM"],
    "frozen": ["FROZEN", "ICE_SEALED"],
    "foam_orb_r2": ["FOAM", "ICE_SEALED", "FROZEN"],
    "thorn_orb_r2": ["THORN", "STORM", "BLOOD_THORN"],
    "burning_bloodbath_r2": ["BURNING_TILE", "SCORCHING_TILE", "END_FORBIDDEN_BLOODBATH", "FLAME_TERRAIN"],
    "power_mark_qi": ["POWER_MARK", "TIME_REDUCE_TERRAIN"],
    "void_mark": ["VOID_MARK", "LUMINOUS"],
    "corroded_r2": ["CORRODED"],
    "coagulated_r2": ["COAGULATED"],
}

# HUD Icon -> protected board state names (when #3 EnemyIconUnifiedV4 fires an icon on that frame)
HUD_ICON_PROTECTED_BITS: dict[str, list[str]] = {
    "ICON_PUZZLE": ["PUZZLE"],
    "ICON_BURNING_TRAIL": ["BURNING_TILE", "SCORCHING_TILE", "FLAME_TERRAIN"],
    "ICON_CORROSION_TRAIL": ["STICKY_CORROSION", "CORRODED"],
    "ICON_ELECTRIFIED_HINT": ["ELECTRIFIED"],
    "ICON_FROZEN_PETRIFIED_HINT": ["FROZEN", "ICE_SEALED", "PETRIFIED"],
    "ICON_WEATHERED_BOMB_HINT": ["WEATHERED", "BOMB"],
    "ICON_TRAFFIC_LIGHT": ["TRAFFIC_LIGHT_MARKER"],
    "ICON_MONOCHROME_DISGUISE": ["BLACK_WHITE"],
    "ICON_CHAR_ORB_TERRAIN": ["CHAR_ORB_TERRAIN"],
    "ICON_ORB_PROTECTION": ["BLESSED_SHIELD"],
    "ICON_STARTING_BUOY": ["BOARD_STARTING_BUOY"],
    "ICON_TERRAIN_HAZARD_HINT": ["MIASMA", "MUD_SWAMP", "TIME_REDUCE_TERRAIN", "BARRIER_TERRAIN", "SHATTERED", "STORM", "END_FORBIDDEN_BLOODBATH", "BLACK_HOLE"],
    "ICON_LUMINOUS_ORB": ["LUMINOUS"],
    "ICON_WEAKENED_FORBID": [],
}


def is_pure_real_video_id(vid: str) -> bool:
    """Strictly rejects synthetic boards and pasted encyclopedia composites."""
    vl = str(vid).lower()
    if "synth" in vl or "enc_status_comp" in vl or "composite" in vl:
        return False
    return True


def _resolve_asset_path(raw: str | None) -> Path | None:
    if not raw:
        return None
    p = Path(raw)
    if p.is_file():
        return p
    p2 = CORPUS_DIR / raw
    return p2 if p2.is_file() else None


def _rgb_to_hsv_np(rgb_u8: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Vectorized RGB uint8 [..., 3] -> (H in [0..360], S in [0..1], V in [0..1])."""
    arr = rgb_u8.astype(np.float32) / 255.0
    r, g, b = arr[..., 0], arr[..., 1], arr[..., 2]
    mx = np.maximum(np.maximum(r, g), b)
    mn = np.minimum(np.minimum(r, g), b)
    df = mx - mn
    h = np.zeros_like(mx)
    nz = df > 1e-6
    mr = nz & (mx == r)
    mg = nz & (mx == g) & (~mr)
    mb = nz & (~mr) & (~mg)
    h[mr] = (60.0 * ((g[mr] - b[mr]) / df[mr])) % 360.0
    h[mg] = 60.0 * ((b[mg] - r[mg]) / df[mg]) + 120.0
    h[mb] = 60.0 * ((r[mb] - g[mb]) / df[mb]) + 240.0
    s = np.where(mx > 1e-6, df / np.maximum(mx, 1e-6), 0.0)
    return h, s, mx


def detect_portrait_starting_buoy_cv(
    tba: np.ndarray,
    tbb: np.ndarray,
    board_a: np.ndarray,
) -> tuple[int, float, list[int], list[float]]:
    """
    Exact Python port of `CvBoardRecognizer.detectPortraitStartingBuoy` + member attribute badge check.
    Inputs:
      - `tba`, `tbb`: uint8 `[72, 384, 3]` dual-frame team portrait bar (`[topPx-1.50*ch .. topPx-0.38*ch]`)
      - `board_a`:    uint8 `[H, W, 3]` board frame (used to check dimmed-board state)
    Returns:
      `(buoy_col_or_neg1, best_score, member_attrs[6], member_attr_confs[6])`
    """
    # Vertical band coordinates inside [1.50*ch .. 0.38*ch] (span = 1.12*ch -> 72px)
    bands = [
        (int(round((1.50 - 1.48) / 1.12 * TEAM_BAR_H)), int(round((1.50 - 1.02) / 1.12 * TEAM_BAR_H))),
        (int(round((1.50 - 1.22) / 1.12 * TEAM_BAR_H)), int(round((1.50 - 0.76) / 1.12 * TEAM_BAR_H))),
        (int(round((1.50 - 0.98) / 1.12 * TEAM_BAR_H)), int(round((1.50 - 0.52) / 1.12 * TEAM_BAR_H))),
    ]

    best_scores = np.zeros(6, dtype=np.float32)
    best_golds = np.zeros(6, dtype=np.float32)
    for c in range(6):
        x0 = c * 64 + 18  # [0.28..0.72]*64 avoids top-left Light '+' attribute badge
        x1 = c * 64 + 46
        col_best_s = 0.0
        col_best_g = 0.0
        for frm in (tba, tbb):
            for y0, y1 in bands:
                patch = frm[max(0, y0) : min(TEAM_BAR_H, y1), x0:x1]
                if patch.size == 0:
                    continue
                h, s, v = _rgb_to_hsv_np(patch)
                white_hits = float(np.mean((v >= 0.90) & (s <= 0.32)))
                # Strict golden-yellow diamond rim (38..68 deg) — excludes neon-green hair/Wood badges (75..105 deg)!
                gold_hits = float(np.mean((v >= 0.80) & (s >= 0.42) & (h >= 38.0) & (h <= 68.0)))
                if gold_hits >= 0.05:
                    white_credit = min(white_hits, gold_hits * 2.5 + 0.04) * 1.6
                else:
                    white_credit = white_hits * 0.25
                sc = gold_hits * 2.4 + white_credit
                if sc > col_best_s:
                    col_best_s = sc
                    col_best_g = gold_hits
        best_scores[c] = col_best_s
        best_golds[c] = col_best_g

    order = np.argsort(-best_scores)
    best_col = int(order[0])
    second_sc = float(best_scores[order[1]])
    best_sc = float(best_scores[best_col])
    best_g = float(best_golds[best_col])

    # Detect member attribute from top-left icon badge of each portrait slot (`y in [14..32], x in [2..18]`)
    attrs: list[int] = []
    attr_confs: list[float] = []
    for c in range(6):
        badge = tba[14:32, c * 64 + 2 : c * 64 + 18]
        hb, sb, vb = _rgb_to_hsv_np(badge)
        vivid = (sb >= 0.42) & (vb >= 0.45)
        if float(vivid.mean()) < 0.14:
            attrs.append(5)
            attr_confs.append(0.0)
            continue
        hv = hb[vivid]
        counts = [
            float(np.mean((hv >= 185) & (hv <= 245))),                        # 0 WATER
            float(np.mean((hv <= 22) | (hv >= 342))),                         # 1 FIRE
            float(np.mean((hv >= 82) & (hv <= 160))),                         # 2 WOOD
            float(np.mean((hv >= 36) & (hv <= 68))),                          # 3 LIGHT
            float(np.mean((hv >= 258) & (hv <= 325))),                        # 4 DARK
        ]
        ai = int(np.argmax(counts))
        ac = float(counts[ai])
        if ac >= 0.48:
            attrs.append(ai)
            attr_confs.append(ac)
        else:
            attrs.append(5)
            attr_confs.append(0.0)

    # Reject bright-board non-buoy frames & Combo!! attack transition frames!
    _, _, bv = _rgb_to_hsv_np(board_a)
    mean_v = float(bv.mean())
    is_dimmed = mean_v <= 0.56

    strong_beacon = best_sc >= 0.26 and best_g >= 0.065
    unique_winner = (best_sc - second_sc) >= 0.17 and best_sc >= 2.25 * max(second_sc, 0.08)
    # Also ensure the winner portrait slot is NOT pitch-black empty (must have portrait pixels below)
    slot_body = tba[28:68, best_col * 64 + 6 : best_col * 64 + 58]
    body_v = float(slot_body.astype(np.float32).mean() / 255.0)

    # Reject 6x8 expanded boards where orbs cover the portrait bar (dark tile grid corners in upper band!)
    upper_strip = tba[4:36, :]
    _, _, uv = _rgb_to_hsv_np(upper_strip)
    if float(np.mean(uv < 0.14)) > 0.42 and float(best_golds[best_col]) > 0.35:
        return -1, 0.0, attrs, attr_confs

    if is_dimmed and strong_beacon and unique_winner and body_v >= 0.20:
        return best_col, best_sc, attrs, attr_confs
    return -1, best_sc, attrs, attr_confs


def detect_physical_storm_cells(board_a: np.ndarray, board_b: np.ndarray, rows: int, cols: int) -> list[int]:
    """Port of `CvBoardRecognizer.detectStormMultiFrame`: mid-grey desaturated mist over orb AND tile corners."""
    hits: list[int] = []
    for r in range(rows):
        for c in range(cols):
            pa = board_a[r * 64 : (r + 1) * 64, c * 64 : (c + 1) * 64]
            pb = board_b[r * 64 : (r + 1) * 64, c * 64 : (c + 1) * 64]
            mist_scores = []
            for p in (pa, pb):
                _, s, v = _rgb_to_hsv_np(p)
                corners = np.concatenate([
                    p[:10, :10].reshape(-1, 3), p[:10, -10:].reshape(-1, 3),
                    p[-10:, :10].reshape(-1, 3), p[-10:, -10:].reshape(-1, 3),
                ], axis=0)
                _, cs, cv = _rgb_to_hsv_np(corners)
                c_mist = float(np.mean((cv >= 0.28) & (cv <= 0.78) & (cs <= 0.24)))
                i_mist = float(np.mean((v[16:48, 16:48] >= 0.30) & (v[16:48, 16:48] <= 0.80) & (s[16:48, 16:48] <= 0.24)))
                mist_scores.append(min(c_mist, i_mist))
            if max(mist_scores) >= 0.62:
                hits.append(r * cols + c)
    return hits


def detect_physical_board_buoy_cells(board_a: np.ndarray, board_b: np.ndarray, rows: int, cols: int) -> list[int]:
    """Detects a single vivid glowing cyan-white diamond Starting Buoy sitting directly on a board orb."""
    scores = np.zeros(rows * cols, dtype=np.float32)
    for r in range(rows):
        for c in range(cols):
            best = 0.0
            for p in (board_a, board_b):
                patch = p[r * 64 + 6 : (r + 1) * 64 - 6, c * 64 + 6 : (c + 1) * 64 - 6]
                h, s, v = _rgb_to_hsv_np(patch)
                # Cyan-white diamond beacon: bright cyan rim (165..205) + intense white core
                cyan = float(np.mean((h >= 165.0) & (h <= 208.0) & (s >= 0.35) & (v >= 0.82)))
                white = float(np.mean((v >= 0.94) & (s <= 0.22)))
                sc = cyan * 2.2 + (min(white, cyan * 2.2 + 0.05) * 1.4 if cyan >= 0.08 else 0.0)
                if sc > best:
                    best = sc
            scores[r * cols + c] = best
    order = np.argsort(-scores)
    if len(order) >= 2 and scores[order[0]] >= 0.42 and scores[order[0]] >= 2.1 * max(float(scores[order[1]]), 0.10):
        return [int(order[0])]
    return []


def detect_physical_light_prison_cells(board_a: np.ndarray, rows: int, cols: int) -> list[int]:
    """Detects straight glowing laser/light-prison beams spanning >= 2 contiguous cells horizontally or vertically."""
    h, s, v = _rgb_to_hsv_np(board_a)
    bright_beam = (v >= 0.90) & ((s <= 0.35) | ((h >= 170) & (h <= 220)) | ((h >= 275) & (h <= 335)) | ((h >= 35) & (h <= 70)))
    hits: set[int] = set()
    # Check horizontal rows (central strip of each row)
    for r in range(rows):
        strip = bright_beam[r * 64 + 24 : r * 64 + 40, :]
        col_fracs = [float(strip[:, c * 64 : (c + 1) * 64].mean()) for c in range(cols)]
        if sum(1 for f in col_fracs if f >= 0.48) >= 4:
            for c, f in enumerate(col_fracs):
                if f >= 0.45:
                    hits.add(r * cols + c)
    # Check vertical cols
    for c in range(cols):
        strip = bright_beam[:, c * 64 + 24 : c * 64 + 40]
        row_fracs = [float(strip[r * 64 : (r + 1) * 64, :].mean()) for r in range(rows)]
        if sum(1 for f in row_fracs if f >= 0.48) >= 4:
            for r, f in enumerate(row_fracs):
                if f >= 0.45:
                    hits.add(r * cols + c)
    return sorted(hits)


def crop_clean_team_bar(
    vp_a_path: Path | None,
    vp_b_path: Path | None,
    meta: dict[str, Any],
    rows: int,
    cols: int,
) -> tuple[np.ndarray, np.ndarray] | None:
    """
    Crops strictly `[bx0..bx1] x [by0 - 1.50*ch .. by0 - 0.38*ch]` inside `viewport_a/b`,
    100% stripping any horizontal streamer text sidebars (e.g. `yt_3vkMqn7Dj48`, `yt_HhJN5FtepXM`)!
    """
    if cols != 6 or vp_a_path is None or not vp_a_path.is_file():
        return None
    vp_box = meta.get("viewport_box")
    bd_box = meta.get("board_box")
    if not vp_box or not bd_box or len(vp_box) != 4 or len(bd_box) != 4:
        return None
    vx0, vy0, _, _ = [float(v) for v in vp_box]
    bx0 = float(bd_box[0]) - vx0
    by0 = float(bd_box[1]) - vy0
    bx1 = float(bd_box[2]) - vx0
    by1 = float(bd_box[3]) - vy0
    ch = (by1 - by0) / float(max(1, rows))
    if ch < 24.0 or (bx1 - bx0) < 120.0:
        return None

    ty0 = int(round(by0 - TEAM_BAR_TOP_CELL_RATIO * ch))
    ty1 = int(round(by0 - TEAM_BAR_BOTTOM_CELL_RATIO * ch))
    ix0, ix1 = int(round(bx0)), int(round(bx1))
    with Image.open(vp_a_path) as im_a_raw:
        im_a = im_a_raw.convert("RGB")
        w, h = im_a.size
        if ty0 < 0 or ty1 > h or ix0 < 0 or ix1 > w or (ty1 - ty0) < 20:
            return None
        ca = np.asarray(im_a.crop((ix0, ty0, ix1, ty1)).resize((TEAM_BAR_W, TEAM_BAR_H), Image.Resampling.BOX), dtype=np.uint8)
    p_b = vp_b_path if (vp_b_path is not None and vp_b_path.is_file()) else vp_a_path
    with Image.open(p_b) as im_b_raw:
        im_b = im_b_raw.convert("RGB")
        cb = np.asarray(im_b.crop((ix0, ty0, ix1, ty1)).resize((TEAM_BAR_W, TEAM_BAR_H), Image.Resampling.BOX), dtype=np.uint8)
    return ca, cb


def _name_to_bit_index(name: str) -> int | None:
    if name in HAZARD_TO_IDX:
        return SLICE_HAZARDS[0] + HAZARD_TO_IDX[name]
    if name in TILE_OVERLAY_TO_IDX:
        return SLICE_TILE_OVERLAY[0] + TILE_OVERLAY_TO_IDX[name]
    if name in EXTRA_STATE_TO_IDX_V4:
        return SLICE_EXTRA_STATES_V4[0] + EXTRA_STATE_TO_IDX_V4[name]
    if name in CORNER_MARK_TO_IDX_V4:
        return SLICE_CORNER_MARKS_V4[0]  # marks slice guard
    return None


def _load_query_tag_map() -> dict[str, str]:
    """Maps `source_id` (`yt_<vid>`) -> Round 1 / Round 2 `query_tag`."""
    out: dict[str, str] = {}
    for fn in ("youtube_board_gap_1080p_summary.json", "youtube_board_gap_round2_summary.json"):
        p = OUT_V4_DIR / fn
        if not p.is_file():
            continue
        data = json.loads(p.read_text(encoding="utf-8"))
        for rec in data.get("selected", []):
            vid = rec.get("video_id")
            qtag = rec.get("query_tag")
            if vid and qtag:
                out[f"yt_{vid}"] = str(qtag)
    return out


def _load_golden_blocked_tokens() -> set[str]:
    """Extracts every golden video/recording token from `golden_regression/tos/manifest.json`."""
    blocked: set[str] = set()
    if not GOLDEN_MANIFEST.is_file():
        return blocked
    m = json.loads(GOLDEN_MANIFEST.read_text(encoding="utf-8"))
    for cases in (m.get("models") or {}).values():
        for c in cases:
            for k in ("frame_a", "frame_b", "strip_path"):
                v = str(c.get(k, ""))
                if not v:
                    continue
                pv = Path(v)
                blocked.add(pv.stem.lower())
                for part in pv.parts:
                    if part.startswith(("real_xm15_", "yt_", "scan3fps_", "frames_")):
                        blocked.add(part.lower())
    return blocked


def _build_curated_special_boards() -> list[dict[str, Any]]:
    """
    Builds 100% human-verified pure-real boards from `backups/user_training_media/`:
      - `20261124_blessed_and_music_6colors` (6 boards: ALL 6 real colors of MUSIC_ORB + BLESSED_SHIELD + team_bar!)
      - `20261124_void_mark_and_luminous` (3 boards: real VOID_MARK + LUMINOUS + GOD + EVIL_ENERGY + team_bar!)
      - `20261125_dark_teal_question_30` (1 board: 30/30 real dark-teal QUESTION + team_bar!)
    """
    records: list[dict[str, Any]] = []

    def _crop_board_and_tb(p: Path) -> tuple[np.ndarray, np.ndarray | None] | None:
        if not p.is_file():
            return None
        im = Image.open(p).convert("RGB")
        arr = np.asarray(im)
        det = detect_tos_board(arr)
        if det is None:
            return None
        board = np.asarray(
            im.crop((det.left, det.top, det.right, det.bottom)).resize((384, 320), Image.Resampling.BOX),
            dtype=np.uint8,
        )
        ch = (det.bottom - det.top) / 5.0
        ty0 = int(round(det.top - TEAM_BAR_TOP_CELL_RATIO * ch))
        ty1 = int(round(det.top - TEAM_BAR_BOTTOM_CELL_RATIO * ch))
        tb = None
        if ty0 >= 0 and ty1 <= im.height and ty1 - ty0 >= 20:
            tb = np.asarray(
                im.crop((det.left, ty0, det.right, ty1)).resize((TEAM_BAR_W, TEAM_BAR_H), Image.Resampling.BOX),
                dtype=np.uint8,
            )
        return board, tb

    # 1. All 6 colors of MUSIC_ORB (cols 0,2,4, HUMAN race) + BLESSED_SHIELD (cols 1,3,5, NORMAL)
    bm_specs = [
        ("01_music_wood_blessed_water.jpg", "WOOD", "WATER", "train"),
        ("02_music_fire_blessed_light.jpg", "FIRE", "LIGHT", "train"),
        ("03_music_dark_blessed_heart.jpg", "DARK", "HEART", "val"),
        ("04_music_water_blessed_wood.jpg", "WATER", "WOOD", "train"),
        ("05_music_light_blessed_fire.jpg", "LIGHT", "FIRE", "train"),
        ("06_music_heart_blessed_dark.jpg", "HEART", "DARK", "val"),
    ]
    bm_dir = USER_MEDIA_DIR / "20261124_blessed_and_music_6colors"
    for fn, music_el, blessed_el, split in bm_specs:
        res = _crop_board_and_tb(bm_dir / fn)
        if res is None:
            continue
        board, tb = res
        tgt = np.zeros((30, OUTPUT_DIM_V4), dtype=np.float32)
        msk = np.zeros((30, OUTPUT_DIM_V4), dtype=np.float32)
        for r in range(5):
            for c in range(6):
                ci = r * 6 + c
                tgt[ci, 0] = 1.0
                msk[ci, 0] = 1.0
                msk[ci, SLICE_ELEMENT[0] : SLICE_ELEMENT[1]] = 1.0
                msk[ci, SLICE_VARIANT[0] : SLICE_VARIANT[1]] = 1.0
                msk[ci, SLICE_RACE[0] : SLICE_RACE[1]] = 1.0
                msk[ci, SLICE_HAZARDS[0] : SLICE_HAZARDS[1]] = 1.0
                msk[ci, SLICE_TILE_OVERLAY[0] : SLICE_TILE_OVERLAY[1]] = 1.0
                msk[ci, SLICE_EXTRA_STATES_V4[0] : SLICE_EXTRA_STATES_V4[1]] = 1.0
                msk[ci, SLICE_CORNER_MARKS_V4[0] : SLICE_CORNER_MARKS_V4[1]] = 1.0
                tgt[ci, SLICE_CORNER_MARKS_V4[0] + CORNER_MARK_TO_IDX_V4["NONE"]] = 1.0
                if c % 2 == 0:
                    tgt[ci, SLICE_ELEMENT[0] + ELEMENT_TO_IDX[music_el]] = 1.0
                    tgt[ci, SLICE_VARIANT[0] + VARIANT_TO_IDX["RACE"]] = 1.0
                    tgt[ci, SLICE_RACE[0] + RACE_TO_IDX["HUMAN"]] = 1.0
                    tgt[ci, SLICE_EXTRA_STATES_V4[0] + EXTRA_STATE_TO_IDX_V4["MUSIC_ORB"]] = 1.0
                else:
                    tgt[ci, SLICE_ELEMENT[0] + ELEMENT_TO_IDX[blessed_el]] = 1.0
                    tgt[ci, SLICE_VARIANT[0] + VARIANT_TO_IDX["NORMAL"]] = 1.0
                    tgt[ci, SLICE_RACE[0] + RACE_TO_IDX["NONE"]] = 1.0
                    tgt[ci, SLICE_EXTRA_STATES_V4[0] + EXTRA_STATE_TO_IDX_V4["BLESSED_SHIELD"]] = 1.0
        records.append({
            "split": split,
            "rows": 5,
            "frame_a": board,
            "frame_b": board.copy(),
            "team_bar_a": tb,
            "team_bar_b": tb.copy() if tb is not None else None,
            "buoy_label": 0,
            "buoy_mask": 1.0 if tb is not None else 0.0,
            "attr_label": np.array([2, 1, 0, 3, 5, 4], dtype=np.int8),
            "attr_mask": np.array([1, 1, 1, 1, 0, 1], dtype=np.float32) if tb is not None else np.zeros(6, dtype=np.float32),
            "target": tgt,
            "mask": msk,
            "weight": 4.0,
            "video_id": f"curated_real_bm_{fn[:-4]}",
            "source_tag": "curated_blessed_music_6colors",
        })

    # 2. 20261124_void_mark_and_luminous (3 visually verified real boards!)
    vm_dir = USER_MEDIA_DIR / "20261124_void_mark_and_luminous"
    vm_specs = [
        (
            "01_void_mark_heart_luminous_light_0of6.jpg",
            "train",
            ["L G W L W L", "G D G W H H", "W G W H F L", "H F W L W H", "H G L H G L"],
            {(1, 4), (1, 5), (2, 3), (3, 0), (3, 5), (4, 0), (4, 3)},  # VOID_MARK
            {(4, 2)},  # LUMINOUS
            set(),     # EVIL_ENERGY
            "NONE",
        ),
        (
            "02_void_mark_light_god_race_ban_dark.jpg",
            "train",
            ["F F F F F F", "W G L D H F", "W G L D H F", "W G L D H F", "F F F F F F"],
            {(1, 2), (2, 2), (3, 2)},  # VOID_MARK (replaces GOD badge on those 3 cells)
            set(),
            set(),
            "GOD",  # all other 27 cells have GOD race badge
        ),
        (
            "03_void_mark_dark_luminous_dark_2of6.jpg",
            "val",
            ["H L G D L G", "L L W L W F", "D H G L H G", "G G H L G D", "W D D D W L"],
            {(0, 3), (2, 0), (3, 5), (4, 1), (4, 2), (4, 3)},  # VOID_MARK
            {(0, 3)},  # LUMINOUS (corner star)
            {(0, 4), (1, 3), (1, 4), (2, 4), (4, 0)},  # EVIL_ENERGY flowers
            "NONE",
        ),
    ]
    el_short = {"W": "WATER", "F": "FIRE", "G": "WOOD", "L": "LIGHT", "D": "DARK", "H": "HEART"}
    for fn, split, rows_s, void_cells, lum_cells, evil_cells, default_race in vm_specs:
        res = _crop_board_and_tb(vm_dir / fn)
        if res is None:
            continue
        board, tb = res
        tgt = np.zeros((30, OUTPUT_DIM_V4), dtype=np.float32)
        msk = np.zeros((30, OUTPUT_DIM_V4), dtype=np.float32)
        for r, row_str in enumerate(rows_s):
            for c, tok in enumerate(row_str.split()):
                ci = r * 6 + c
                tgt[ci, 0] = 1.0
                msk[ci, 0] = 1.0
                tgt[ci, SLICE_ELEMENT[0] + ELEMENT_TO_IDX[el_short[tok]]] = 1.0
                msk[ci, SLICE_ELEMENT[0] : SLICE_ELEMENT[1]] = 1.0
                msk[ci, SLICE_HAZARDS[0] : SLICE_HAZARDS[1]] = 1.0
                msk[ci, SLICE_TILE_OVERLAY[0] : SLICE_TILE_OVERLAY[1]] = 1.0
                msk[ci, SLICE_EXTRA_STATES_V4[0] : SLICE_EXTRA_STATES_V4[1]] = 1.0
                msk[ci, SLICE_CORNER_MARKS_V4[0] : SLICE_CORNER_MARKS_V4[1]] = 1.0
                if (r, c) in void_cells:
                    tgt[ci, SLICE_CORNER_MARKS_V4[0] + CORNER_MARK_TO_IDX_V4["VOID_MARK"]] = 1.0
                    tgt[ci, SLICE_RACE[0] + RACE_TO_IDX["NONE"]] = 1.0
                    msk[ci, SLICE_RACE[0] : SLICE_RACE[1]] = 1.0
                else:
                    tgt[ci, SLICE_CORNER_MARKS_V4[0] + CORNER_MARK_TO_IDX_V4["NONE"]] = 1.0
                    tgt[ci, SLICE_RACE[0] + RACE_TO_IDX[default_race]] = 1.0
                    msk[ci, SLICE_RACE[0] : SLICE_RACE[1]] = 1.0
                if (r, c) in lum_cells:
                    tgt[ci, SLICE_HAZARDS[0] + HAZARD_TO_IDX["LUMINOUS"]] = 1.0
                if (r, c) in evil_cells:
                    tgt[ci, SLICE_HAZARDS[0] + HAZARD_TO_IDX["EVIL_ENERGY"]] = 1.0
        records.append({
            "split": split,
            "rows": 5,
            "frame_a": board,
            "frame_b": board.copy(),
            "team_bar_a": tb,
            "team_bar_b": tb.copy() if tb is not None else None,
            "buoy_label": 0,
            "buoy_mask": 1.0 if tb is not None else 0.0,
            "attr_label": np.full(6, 5, dtype=np.int8),
            "attr_mask": np.zeros(6, dtype=np.float32),
            "target": tgt,
            "mask": msk,
            "weight": 4.0,
            "video_id": f"curated_real_vm_{fn[:-4]}",
            "source_tag": "curated_void_mark_luminous",
        })

    # 3. 30/30 real dark-teal QUESTION board
    q_path = USER_MEDIA_DIR / "20261125_dark_teal_question_30" / "01_dark_teal_question_30orbs.png"
    res = _crop_board_and_tb(q_path)
    if res is not None:
        board, tb = res
        tgt = np.zeros((30, OUTPUT_DIM_V4), dtype=np.float32)
        msk = np.zeros((30, OUTPUT_DIM_V4), dtype=np.float32)
        tgt[:, 0] = 1.0
        msk[:, 0] = 1.0
        tgt[:, SLICE_ELEMENT[0] + ELEMENT_TO_IDX["HIDDEN"]] = 1.0
        msk[:, SLICE_ELEMENT[0] : SLICE_ELEMENT[1]] = 1.0
        tgt[:, SLICE_HAZARDS[0] + HAZARD_TO_IDX["QUESTION"]] = 1.0
        msk[:, SLICE_HAZARDS[0] : SLICE_HAZARDS[1]] = 1.0
        msk[:, SLICE_TILE_OVERLAY[0] : SLICE_TILE_OVERLAY[1]] = 1.0
        msk[:, SLICE_EXTRA_STATES_V4[0] : SLICE_EXTRA_STATES_V4[1]] = 1.0
        tgt[:, SLICE_CORNER_MARKS_V4[0] + CORNER_MARK_TO_IDX_V4["NONE"]] = 1.0
        msk[:, SLICE_CORNER_MARKS_V4[0] : SLICE_CORNER_MARKS_V4[1]] = 1.0
        records.append({
            "split": "val",
            "rows": 5,
            "frame_a": board,
            "frame_b": board.copy(),
            "team_bar_a": tb,
            "team_bar_b": tb.copy() if tb is not None else None,
            "buoy_label": 0,
            "buoy_mask": 1.0 if tb is not None else 0.0,
            "attr_label": np.full(6, 5, dtype=np.int8),
            "attr_mask": np.zeros(6, dtype=np.float32),
            "target": tgt,
            "mask": msk,
            "weight": 3.5,
            "video_id": "curated_real_dark_teal_q30",
            "source_tag": "curated_question_30",
        })

    return records


def _pack_split_npz(out_path: Path, recs: list[dict[str, Any]], rows: int) -> None:
    n = len(recs)
    ncells = rows * 6
    fa = np.stack([r["frame_a"] for r in recs], axis=0) if n else np.zeros((0, rows * 64, 384, 3), dtype=np.uint8)
    fb = np.stack([r["frame_b"] for r in recs], axis=0) if n else np.zeros((0, rows * 64, 384, 3), dtype=np.uint8)
    tgts = np.stack([r["target"] for r in recs], axis=0) if n else np.zeros((0, ncells, OUTPUT_DIM_V4), dtype=np.float32)
    msks = np.stack([r["mask"] for r in recs], axis=0) if n else np.zeros((0, ncells, OUTPUT_DIM_V4), dtype=np.float32)
    weights = np.array([r["weight"] for r in recs], dtype=np.float32)
    vids = np.array([r["video_id"] for r in recs])
    stags = np.array([r["source_tag"] for r in recs])

    tb_a_list, tb_b_list = [], []
    tb_idx = np.full((n,), -1, dtype=np.int32)
    buoy_lbl = np.zeros((n,), dtype=np.int8)
    buoy_msk = np.zeros((n,), dtype=np.float32)
    attr_lbl = np.full((n, 6), 5, dtype=np.int8)
    attr_msk = np.zeros((n, 6), dtype=np.float32)

    for i, r in enumerate(recs):
        if r.get("team_bar_a") is not None:
            tb_idx[i] = len(tb_a_list)
            tb_a_list.append(r["team_bar_a"])
            tb_b_list.append(r["team_bar_b"] if r.get("team_bar_b") is not None else r["team_bar_a"])
            buoy_lbl[i] = int(r.get("buoy_label", 0))
            buoy_msk[i] = float(r.get("buoy_mask", 0.0))
            if r.get("attr_label") is not None:
                attr_lbl[i] = r["attr_label"]
                attr_msk[i] = r["attr_mask"]

    tb_a = np.stack(tb_a_list, axis=0) if tb_a_list else np.zeros((0, TEAM_BAR_H, TEAM_BAR_W, 3), dtype=np.uint8)
    tb_b = np.stack(tb_b_list, axis=0) if tb_b_list else np.zeros((0, TEAM_BAR_H, TEAM_BAR_W, 3), dtype=np.uint8)

    np.savez(
        out_path,
        frame_a=fa,
        frame_b=fb,
        targets=tgts,
        masks=msks,
        weights=weights,
        video_ids=vids,
        source_tags=stags,
        team_bar_a=tb_a,
        team_bar_b=tb_b,
        team_bar_idx=tb_idx,
        buoy_label=buoy_lbl,
        buoy_mask=buoy_msk,
        member_attr_label=attr_lbl,
        member_attr_mask=attr_msk,
    )


def _save_buoy_qa_sheet(buoy_recs: list[dict[str, Any]], out_path: Path) -> None:
    if not buoy_recs:
        return
    picks = buoy_recs[:48]
    cols_g = 2
    rows_g = (len(picks) + cols_g - 1) // cols_g
    cell_w = TEAM_BAR_W + 240
    cell_h = TEAM_BAR_H + 26
    canvas = Image.new("RGB", (cols_g * cell_w + 16, rows_g * cell_h + 16), (18, 20, 28))
    draw = ImageDraw.Draw(canvas)
    for idx, r in enumerate(picks):
        gx = (idx % cols_g) * cell_w + 8
        gy = (idx // cols_g) * cell_h + 8
        tb = Image.fromarray(r["team_bar_a"])
        canvas.paste(tb, (gx, gy))
        col = int(r["buoy_label"]) - 1
        if 0 <= col < 6:
            draw.rectangle([gx + col * 64 + 1, gy + 1, gx + (col + 1) * 64 - 2, gy + TEAM_BAR_H - 2], outline=(0, 255, 160), width=3)
        draw.text(
            (gx + TEAM_BAR_W + 8, gy + 10),
            f"[{r['split']}] COL_{col} sc={r.get('buoy_score', 0):.2f}\n{r['video_id'][:28]}\n{r['source_tag'][:28]}",
            fill=(220, 245, 220),
        )
    canvas.save(out_path, quality=92)


def _save_samples_qa_sheet(recs: list[dict[str, Any]], out_path: Path) -> None:
    if not recs:
        return
    # Prioritize wide-sidebar repaired videos (`yt_3vkMqn7Dj48`, `yt_HhJN5FtepXM`) + curated + 6x8 + diverse batches
    priority = [r for r in recs if any(k in r["video_id"] for k in ("3vkMqn7Dj48", "HhJN5FtepXM", "curated_real_"))]
    priority_ids = {id(r) for r in priority}
    others = [r for r in recs if id(r) not in priority_ids]
    step = max(1, len(others) // 16)
    picks = priority[:8] + others[::step][:16]
    row_h = 204
    canvas = Image.new("RGB", (820, len(picks) * row_h + 12), (16, 18, 24))
    draw = ImageDraw.Draw(canvas)
    for i, r in enumerate(picks):
        y = 6 + i * row_h
        b_im = Image.fromarray(r["frame_a"]).resize((216, 180 if r["rows"] == 5 else 196), Image.Resampling.BOX)
        canvas.paste(b_im, (8, y + 6))
        if r.get("team_bar_a") is not None:
            tb_im = Image.fromarray(r["team_bar_a"]).resize((320, 60), Image.Resampling.BOX)
            canvas.paste(tb_im, (236, y + 6))
        draw.text(
            (236, y + 76),
            f"[{r['split'].upper()}] {r['rows']}x6 | {r['video_id']}\ntag={r['source_tag']} | buoy={r.get('buoy_label', 0)} (m={r.get('buoy_mask', 0):.0f})",
            fill=(180, 235, 255),
        )
    canvas.save(out_path, quality=90)


def _summarize_68dim(recs: list[dict[str, Any]]) -> dict[str, Any]:
    if not recs:
        return {"boards": 0}
    ys = np.concatenate([r["target"] for r in recs], axis=0)
    ms = np.concatenate([r["mask"] for r in recs], axis=0)
    n_cells = int(len(ys))

    el_m = ms[:, SLICE_ELEMENT[0]] > 0.5
    el_c = ys[el_m, SLICE_ELEMENT[0] : SLICE_ELEMENT[1]].argmax(-1) if el_m.any() else np.array([], dtype=int)
    va_m = ms[:, SLICE_VARIANT[0]] > 0.5
    va_c = ys[va_m, SLICE_VARIANT[0] : SLICE_VARIANT[1]].argmax(-1) if va_m.any() else np.array([], dtype=int)
    ra_m = ms[:, SLICE_RACE[0]] > 0.5
    ra_c = ys[ra_m, SLICE_RACE[0] : SLICE_RACE[1]].argmax(-1) if ra_m.any() else np.array([], dtype=int)
    mk_m = ms[:, SLICE_CORNER_MARKS_V4[0]] > 0.5
    mk_c = ys[mk_m, SLICE_CORNER_MARKS_V4[0] : SLICE_CORNER_MARKS_V4[1]].argmax(-1) if mk_m.any() else np.array([], dtype=int)

    buoy_counts = Counter(
        TEAM_BAR_BUOY_NAMES[int(r["buoy_label"])]
        for r in recs
        if r.get("team_bar_a") is not None and float(r.get("buoy_mask", 0.0)) > 0.5
    )

    return {
        "boards": len(recs),
        "total_cells": n_cells,
        "unique_videos": len(set(r["video_id"] for r in recs)),
        "with_team_bar": sum(1 for r in recs if r.get("team_bar_a") is not None),
        "buoy_supervised_counts": dict(buoy_counts),
        "source_tags": dict(Counter(r["source_tag"] for r in recs)),
        "elements": {ELEMENT_NAMES[i]: int((el_c == i).sum()) for i in range(len(ELEMENT_NAMES))},
        "variants": {VARIANT_NAMES[i]: int((va_c == i).sum()) for i in range(len(VARIANT_NAMES))},
        "races": {RACE_NAMES[i]: int((ra_c == i).sum()) for i in range(len(RACE_NAMES))},
        "hazards_pos": {
            HAZARD_NAMES[i]: int(((ys[:, SLICE_HAZARDS[0] + i] > 0.5) & (ms[:, SLICE_HAZARDS[0] + i] > 0.5)).sum())
            for i in range(NUM_HAZARDS)
        },
        "tile_overlays_pos": {
            TILE_OVERLAY_NAMES[i]: int(((ys[:, SLICE_TILE_OVERLAY[0] + i] > 0.5) & (ms[:, SLICE_TILE_OVERLAY[0] + i] > 0.5)).sum())
            for i in range(NUM_TILE_OVERLAYS)
        },
        "extra_states_pos": {
            EXTRA_STATE_NAMES_V4[i]: int(((ys[:, SLICE_EXTRA_STATES_V4[0] + i] > 0.5) & (ms[:, SLICE_EXTRA_STATES_V4[0] + i] > 0.5)).sum())
            for i in range(NUM_EXTRA_STATES_V4)
        },
        "extra_states_supervised_cells": {
            EXTRA_STATE_NAMES_V4[i]: int((ms[:, SLICE_EXTRA_STATES_V4[0] + i] > 0.5).sum())
            for i in range(NUM_EXTRA_STATES_V4)
        },
        "corner_marks": {CORNER_MARK_NAMES_V4[i]: int((mk_c == i).sum()) for i in range(NUM_CORNER_MARKS_V4)},
    }


@torch.no_grad()
def build_pure_real_v4_dataset() -> dict[str, Any]:
    t0 = time.time()
    OUT_V4_DIR.mkdir(parents=True, exist_ok=True)
    QA_DIR.mkdir(parents=True, exist_ok=True)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    use_amp = device.type == "cuda"
    amp_dtype = torch.bfloat16 if (use_amp and torch.cuda.is_bf16_supported()) else torch.float16
    print(f"[PureRealV4Builder] device={device} amp={amp_dtype}", flush=True)

    # Load all 4 GPU read-only labeling/scouting experts
    v3_net = BoardMasterGridNetV3XL().to(device).eval()
    v3_st = torch.load(REPO_ROOT / "ml/runs/board_master_v3/board_master_v3_best.pt", map_location=device, weights_only=True)
    v3_net.load_state_dict(v3_st.get("model_state", v3_st))

    v2_net = BoardMasterGridNet().to(device).eval()
    v2_st = torch.load(REPO_ROOT / "ml/runs/board_master_v2_real/board_master_v2_real_best.pt", map_location=device, weights_only=True)
    v2_net.load_state_dict(v2_st.get("model_state", v2_st))

    micro_net = BadgeMicroNetXL().to(device).eval()
    m_st = torch.load(REPO_ROOT / "ml/runs/badge_micro_v3/badge_micro_v3_best.pt", map_location=device, weights_only=True)
    micro_net.load_state_dict(m_st.get("model_state", m_st))

    hud_net = EnemyIconUnifiedV4().to(device).eval()
    h_st = torch.load(REPO_ROOT / "ml/runs/enemy_icon_v4/enemy_icon_v4_best.pt", map_location=device, weights_only=True)
    hud_net.load_state_dict(h_st.get("model_state", h_st))
    hud_meta = json.loads((REPO_ROOT / "android/app/src/main/assets/models/enemy_icon_meta.json").read_text(encoding="utf-8"))
    hud_ths = np.array([float(hud_meta["class_thresholds"].get(c, 1.01)) for c in ENEMY_ICON_V4_CLASSES], dtype=np.float32)

    golden_tokens = _load_golden_blocked_tokens()
    qtag_map = _load_query_tag_map()

    def _run_micro_on_board(board_a: np.ndarray, rows: int, cols: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        patches = []
        for r in range(rows):
            for c in range(cols):
                patches.append(board_a[r * 64 : (r + 1) * 64, c * 64 : (c + 1) * 64])
        x = torch.from_numpy(np.stack(patches, axis=0)).to(device).permute(0, 3, 1, 2).float().mul_(1.0 / 255.0)
        with torch.amp.autocast("cuda", dtype=amp_dtype, enabled=use_amp):
            r_p, mk_p, _tr_p, _mo_p, ax_p = micro_net(x)
        return r_p.float().cpu().numpy(), mk_p.float().cpu().numpy(), ax_p.float().cpu().numpy()

    recs_6x5: dict[str, list[dict[str, Any]]] = {"train": [], "val": []}
    recs_6x8: dict[str, list[dict[str, Any]]] = {"train": [], "val": []}
    seen_phase4_vids: set[str] = set()
    synthetic_excluded_count = 0

    # =========================================================================
    # SOURCE 1: Pure-Real Verified Base from `phase4_v3` (ZERO synth / ZERO enc_status_comp!)
    # =========================================================================
    for rows, bucket in ((5, recs_6x5), (8, recs_6x8)):
        for split in ("train", "val"):
            npz_p = PHASE4_V3_DIR / f"boards_6x{rows}_{split}.npz"
            if not npz_p.is_file():
                continue
            with np.load(npz_p, allow_pickle=False) as d:
                fa_all = d["frame_a"]
                fb_all = d["frame_b"]
                t_all = d["targets"].astype(np.float32)
                m_all = d["masks"].astype(np.float32)
                w_all = d["weights"].astype(np.float32)
                vids_all = [str(v) for v in d["video_ids"]]

            for i, vid in enumerate(vids_all):
                if not is_pure_real_video_id(vid) or "bm_human" in vid.lower():
                    synthetic_excluded_count += 1
                    continue
                if any(tok in vid.lower() for tok in ("real_xm15_00_", "real_xm15_01_", "real_xm15_02_", "real_xm15_03_", "real_xm15_04_")):
                    # Avoid golden holdout Xiaomi 15 clips in train!
                    if split == "train":
                        continue
                a = fa_all[i]
                b = fb_all[i]
                t68 = np.zeros((rows * 6, OUTPUT_DIM_V4), dtype=np.float32)
                m68 = np.zeros((rows * 6, OUTPUT_DIM_V4), dtype=np.float32)
                t68[:, :OUTPUT_DIM] = t_all[i]
                m68[:, :OUTPUT_DIM] = m_all[i]
                t68[:, SLICE_CORNER_MARKS_V4[0]] = 1.0  # default NONE (masked unless verified below)

                # Enrich [47..67] using `#2 BadgeMicroNet-XL` on real boards (if active board, not A2 popup)
                is_board_cell = (t68[:, 0] > 0.5) & (m68[:, 0] > 0.5)
                if is_board_cell.mean() >= 0.80:
                    _, mk_p, ax_p = _run_micro_on_board(a, rows, 6)
                    has_any_haz = (t68[:, SLICE_HAZARDS[0] : SLICE_HAZARDS[1]].sum(axis=-1) > 0.5)
                    has_any_ovl = (t68[:, SLICE_TILE_OVERLAY[0] : SLICE_TILE_OVERLAY[1]].sum(axis=-1) > 0.5)
                    for ci in range(rows * 6):
                        # Blessed shield positive / clean negative
                        if float(ax_p[ci, 1]) >= 0.85:
                            t68[ci, SLICE_EXTRA_STATES_V4[0] + EXTRA_STATE_TO_IDX_V4["BLESSED_SHIELD"]] = 1.0
                            m68[ci, SLICE_EXTRA_STATES_V4[0] + EXTRA_STATE_TO_IDX_V4["BLESSED_SHIELD"]] = 1.0
                        elif float(ax_p[ci, 1]) <= 0.04 and not has_any_haz[ci] and not has_any_ovl[ci]:
                            m68[ci, SLICE_EXTRA_STATES_V4[0] + EXTRA_STATE_TO_IDX_V4["BLESSED_SHIELD"]] = 1.0
                        # Legacy BadgeMicroV3 had no MUSIC_ORB training head; never stamp MUSIC_ORB=0 from ax_p[:,2]!
                        # Corner mark positive / clean negative (idx 1..6 = CHASE..POWER_MARK)
                        mk_cls = int(mk_p[ci].argmax())
                        mk_conf = float(mk_p[ci, mk_cls])
                        if mk_cls > 0 and mk_conf >= 0.86:
                            t68[ci, SLICE_CORNER_MARKS_V4[0] : SLICE_CORNER_MARKS_V4[1]] = 0.0
                            t68[ci, SLICE_CORNER_MARKS_V4[0] + mk_cls] = 1.0
                            m68[ci, SLICE_CORNER_MARKS_V4[0] : SLICE_CORNER_MARKS_V4[1]] = 1.0
                        elif mk_cls == 0 and mk_conf >= 0.94 and not has_any_haz[ci] and not has_any_ovl[ci]:
                            m68[ci, SLICE_CORNER_MARKS_V4[0] : SLICE_CORNER_MARKS_V4[1]] = 1.0

                tag = f"phase4_v3_real_{vid.split('_')[0]}"
                bucket[split].append({
                    "split": split,
                    "rows": rows,
                    "frame_a": a,
                    "frame_b": b,
                    "team_bar_a": None,
                    "team_bar_b": None,
                    "buoy_label": 0,
                    "buoy_mask": 0.0,
                    "attr_label": None,
                    "attr_mask": None,
                    "target": t68,
                    "mask": m68,
                    "weight": float(np.clip(w_all[i], 0.8, 3.5)),
                    "video_id": vid,
                    "source_tag": tag,
                })
                if vid.startswith(("db_", "lt1080p_")):
                    seen_phase4_vids.add(vid.split("_", 1)[1])

    print(
        f"[Source 1 phase4_v3 pure-real] 6x5 tr={len(recs_6x5['train'])} va={len(recs_6x5['val'])} | "
        f"6x8 tr={len(recs_6x8['train'])} va={len(recs_6x8['val'])} | synthetic_excluded={synthetic_excluded_count}",
        flush=True,
    )

    # =========================================================================
    # SOURCE 2: Hand-Verified Curated Real Special Screenshots (6-color Music/Blessed, VoidMark, Q30)
    # =========================================================================
    curated = _build_curated_special_boards()
    for r in curated:
        recs_6x5[r["split"]].append(r)
    print(f"[Source 2 curated real specials] added={len(curated)}", flush=True)

    # =========================================================================
    # SOURCE 3: Full ToS Corpus Lake (`backups/corpus_lake/tos/corpus_registry.sqlite`, ALL 8 batches!)
    # =========================================================================
    conn = sqlite3.connect(str(SQLITE_PATH))
    conn.row_factory = sqlite3.Row
    rows_sql = conn.execute(
        """
        SELECT a.*, COALESCE(s.split, '') AS locked_split
        FROM assets a
        LEFT JOIN split_locks s ON a.group_id = s.group_id
        WHERE a.game = 'tos' AND a.review_status != 'reject'
        ORDER BY a.batch_id, a.source_id, a.asset_id
        """
    ).fetchall()
    conn.close()

    # Deterministic stratified train/val assignment for unlocked new videos (zero video leakage!)
    unlocked_by_tag: dict[str, list[str]] = defaultdict(list)
    for row in rows_sql:
        if not row["locked_split"]:
            gid = str(row["group_id"])
            sid = str(row["source_id"])
            qtag = qtag_map.get(sid, str(row["batch_id"]))
            if gid not in unlocked_by_tag[qtag]:
                unlocked_by_tag[qtag].append(gid)

    dynamic_split_map: dict[str, str] = {}
    for qtag, gids in sorted(unlocked_by_tag.items()):
        gids_sorted = sorted(gids, key=lambda g: hashlib.sha1(f"{qtag}:{g}".encode()).hexdigest())
        if len(gids_sorted) == 1:
            dynamic_split_map[gids_sorted[0]] = "train"
        else:
            n_val = max(1, round(len(gids_sorted) * 0.22))
            for idx, g in enumerate(gids_sorted):
                dynamic_split_map[g] = "val" if idx < n_val else "train"

    skipped_golden = 0
    skipped_non_playable = 0
    skipped_low_agree = 0
    lake_added = Counter()
    buoy_positive_recs: list[dict[str, Any]] = []
    rare_review_queue: list[dict[str, Any]] = []
    physical_cv_hits = Counter()

    for idx_row, row in enumerate(rows_sql, start=1):
        gid = str(row["group_id"])
        sid = str(row["source_id"])
        bid = str(row["batch_id"])
        locked = str(row["locked_split"])
        if locked == "golden_holdout":
            skipped_golden += 1
            continue
        if any(tok in sid.lower() or tok in gid.lower() for tok in ("real_xm15_00_", "real_xm15_01_", "real_xm15_02_", "real_xm15_03_", "real_xm15_04_")):
            skipped_golden += 1
            continue
        split = locked if locked in ("train", "val") else dynamic_split_map.get(gid, "train")
        cols = int(row["cols"])
        rows = int(row["rows"])
        if cols != 6 or rows not in (5, 8):
            continue

        pa = _resolve_asset_path(row["board_a_path"])
        pb = _resolve_asset_path(row["board_b_path"]) or pa
        if pa is None:
            continue
        w_px, h_px = cols * 64, rows * 64
        ia = np.asarray(Image.open(pa).convert("RGB").resize((w_px, h_px), Image.Resampling.BILINEAR), dtype=np.uint8)
        ib = np.asarray(Image.open(pb).convert("RGB").resize((w_px, h_px), Image.Resampling.BILINEAR), dtype=np.uint8)

        # Dual-frame board inference on GPU (`#1 V3-XL` + `#1B V2-Real`)
        x6 = torch.cat([
            torch.from_numpy(ia).to(device).permute(2, 0, 1).float().mul_(1.0 / 255.0),
            torch.from_numpy(ib).to(device).permute(2, 0, 1).float().mul_(1.0 / 255.0),
        ], dim=0).unsqueeze(0)
        with torch.amp.autocast("cuda", dtype=amp_dtype, enabled=use_amp):
            p3 = v3_net(x6)[0].float().cpu().numpy()
            p2 = v2_net(x6)[0].float().cpu().numpy()

        # Crop clean Team Portrait Bar (strictly bounded by `board_box` so zero sidebar leakage!)
        meta = json.loads(row["meta_json"] or "{}")
        vpa = _resolve_asset_path(row["viewport_a_path"])
        vpb = _resolve_asset_path(row["viewport_b_path"])
        tb_pair = crop_clean_team_bar(vpa, vpb, meta, rows=rows, cols=cols)

        buoy_col = -1
        buoy_sc = 0.0
        attr_lbl = np.full(6, 5, dtype=np.int8)
        attr_msk = np.zeros(6, dtype=np.float32)
        buoy_lbl = 0
        buoy_msk = 0.0

        if tb_pair is not None:
            buoy_col, buoy_sc, a_list, a_confs = detect_portrait_starting_buoy_cv(tb_pair[0], tb_pair[1], ia)
            attr_lbl = np.array(a_list, dtype=np.int8)
            attr_msk = np.array([1.0 if c >= 0.48 else 0.0 for c in a_confs], dtype=np.float32)
            _, _, bv_arr = _rgb_to_hsv_np(ia)
            mean_v_board = float(bv_arr.mean())
            if buoy_col >= 0:
                buoy_lbl = buoy_col + 1
                buoy_msk = 1.0
            elif mean_v_board >= 0.56 and buoy_sc < 0.09:
                buoy_lbl = 0
                buoy_msk = 1.0

        is_6x8 = rows == 8
        min_rune = 0.80 if buoy_col >= 0 else 0.88
        if float(p3[:, 0].mean()) < min_rune or ((not is_6x8) and buoy_col < 0 and float(p2[:, 0].mean()) < 0.82):
            skipped_non_playable += 1
            continue

        # Run `#2 BadgeMicroNet-XL` on all cells & `#3 EnemyIconUnifiedV4` on clean portrait HUD
        r_micro, mk_micro, ax_micro = _run_micro_on_board(ia, rows, cols)
        fired_hud_icons: list[str] = []
        hud_p = _resolve_asset_path(row["hud_path"])
        # Only trust HUD when viewport is pure portrait (not wide sidebar `3vkMqn7Dj48` / `HhJN5FtepXM`)
        vp_box = meta.get("viewport_box")
        vp_is_pure_portrait = (vp_box is None) or ((float(vp_box[2]) - float(vp_box[0])) / max(1.0, float(vp_box[3]) - float(vp_box[1])) <= 0.72)
        if hud_p is not None and vp_is_pure_portrait:
            him = np.asarray(Image.open(hud_p).convert("RGB").resize((STRIP_V4_W, STRIP_V4_H), Image.Resampling.BOX), dtype=np.uint8)
            xh = torch.from_numpy(him).to(device).permute(2, 0, 1).float().mul_(1.0 / 255.0).unsqueeze(0)
            with torch.amp.autocast("cuda", dtype=amp_dtype, enabled=use_amp):
                hp = hud_net(xh)[0][0].float().cpu().numpy()
            fired_hud_icons = [ENEMY_ICON_V4_CLASSES[k] for k in range(len(ENEMY_ICON_V4_CLASSES)) if float(hp[k]) >= float(hud_ths[k])]

        qtag = qtag_map.get(sid, "")
        protected_names: set[str] = set(QUERY_TAG_PROTECTED_BITS.get(qtag, []))
        for ic in fired_hud_icons:
            protected_names.update(HUD_ICON_PROTECTED_BITS.get(ic, []))
        protected_bits: set[int] = {b for nm in protected_names if (b := _name_to_bit_index(nm)) is not None}
        protect_marks = any(nm in CORNER_MARK_TO_IDX_V4 for nm in protected_names)

        # Build 68-dim consensus targets & masks
        ncells = rows * cols
        tgt = np.zeros((ncells, OUTPUT_DIM_V4), dtype=np.float32)
        msk = np.zeros((ncells, OUTPUT_DIM_V4), dtype=np.float32)
        tgt[:, SLICE_CORNER_MARKS_V4[0]] = 1.0  # default NONE

        elem_agree = 0
        for ci in range(ncells):
            ir3, ir2 = float(p3[ci, 0]), float(p2[ci, 0])
            if (ir3 >= 0.85 and ir2 >= 0.78) or (is_6x8 and ir3 >= 0.90) or (buoy_col >= 0 and ir3 >= 0.82):
                tgt[ci, 0] = 1.0
                msk[ci, 0] = 1.0

            e3 = int(np.argmax(p3[ci, SLICE_ELEMENT[0] : SLICE_ELEMENT[1]]))
            e2 = int(np.argmax(p2[ci, SLICE_ELEMENT[0] : SLICE_ELEMENT[1]]))
            c3, c2 = float(p3[ci, SLICE_ELEMENT[0] + e3]), float(p2[ci, SLICE_ELEMENT[0] + e2])
            ok_elem = (
                (e3 == e2 and ((c3 >= 0.80 and c2 >= 0.80) or (c3 >= 0.95 and c2 >= 0.65)))
                or (is_6x8 and (c3 >= 0.91 or (e3 == e2 and c3 >= 0.78)))
                or (buoy_col >= 0 and e3 == e2 and c3 >= 0.75)
            )
            if ok_elem:
                tgt[ci, SLICE_ELEMENT[0] + e3] = 1.0
                msk[ci, SLICE_ELEMENT[0] : SLICE_ELEMENT[1]] = 1.0
                elem_agree += 1

            v3 = int(np.argmax(p3[ci, SLICE_VARIANT[0] : SLICE_VARIANT[1]]))
            v2 = int(np.argmax(p2[ci, SLICE_VARIANT[0] : SLICE_VARIANT[1]]))
            cv3 = float(p3[ci, SLICE_VARIANT[0] + v3])
            if (v3 == v2 and cv3 >= 0.82) or (is_6x8 and cv3 >= 0.90):
                tgt[ci, SLICE_VARIANT[0] + v3] = 1.0
                msk[ci, SLICE_VARIANT[0] : SLICE_VARIANT[1]] = 1.0

            # Race: triple consensus (`V3` + `V2` or `#2 BadgeMicro`) -> zero race hallucinations!
            r3 = int(np.argmax(p3[ci, SLICE_RACE[0] : SLICE_RACE[1]]))
            r2 = int(np.argmax(p2[ci, SLICE_RACE[0] : SLICE_RACE[1]]))
            rm = int(np.argmax(r_micro[ci]))
            cr3 = float(p3[ci, SLICE_RACE[0] + r3])
            crm = float(r_micro[ci, rm])
            if (r3 == rm and cr3 >= 0.82 and crm >= 0.78) or (r3 == r2 == 0 and cr3 >= 0.92 and crm >= 0.85 and rm == 0):
                tgt[ci, SLICE_RACE[0] + r3] = 1.0
                msk[ci, SLICE_RACE[0] : SLICE_RACE[1]] = 1.0
            elif is_6x8 and r3 == rm and cr3 >= 0.85 and crm >= 0.72:
                tgt[ci, SLICE_RACE[0] + r3] = 1.0
                msk[ci, SLICE_RACE[0] : SLICE_RACE[1]] = 1.0

            # Legacy 17 hazards & 8 tile overlays (strictly protecting topic/HUD active bits from false 0!)
            for bit in list(range(SLICE_HAZARDS[0], SLICE_HAZARDS[1])) + list(range(SLICE_TILE_OVERLAY[0], SLICE_TILE_OVERLAY[1])):
                h3, h2 = float(p3[ci, bit]), float(p2[ci, bit])
                if (h3 >= 0.82 and h2 >= 0.55) or (is_6x8 and h3 >= 0.90):
                    tgt[ci, bit] = 1.0
                    msk[ci, bit] = 1.0
                elif bit not in protected_bits and ((h3 <= 0.05 and h2 <= 0.12) or (is_6x8 and h3 <= 0.04)):
                    tgt[ci, bit] = 0.0
                    msk[ci, bit] = 1.0

            # V4 Extra states: Blessed Shield via `#2 BadgeMicroNet-XL`
            bs_bit = SLICE_EXTRA_STATES_V4[0] + EXTRA_STATE_TO_IDX_V4["BLESSED_SHIELD"]
            if float(ax_micro[ci, 1]) >= 0.82:
                tgt[ci, bs_bit] = 1.0
                msk[ci, bs_bit] = 1.0
                physical_cv_hits["BLESSED_SHIELD_micro"] += 1
            elif bs_bit not in protected_bits and float(ax_micro[ci, 1]) <= 0.04 and not fired_hud_icons:
                tgt[ci, bs_bit] = 0.0
                msk[ci, bs_bit] = 1.0

            # Clean negatives for remaining extra states ONLY when board has zero topic/HUD active flags!
            if not protected_bits and not fired_hud_icons and float(p3[ci, SLICE_HAZARDS[0] : SLICE_TILE_OVERLAY[1]].max()) < 0.08:
                for ei in range(NUM_EXTRA_STATES_V4):
                    ebit = SLICE_EXTRA_STATES_V4[0] + ei
                    if msk[ci, ebit] < 0.5 and ei != EXTRA_STATE_TO_IDX_V4["MUSIC_ORB"]:
                        tgt[ci, ebit] = 0.0
                        msk[ci, ebit] = 1.0

            # Corner marks via `#2 BadgeMicroNet-XL`
            mk_cls = int(mk_micro[ci].argmax())
            mk_conf = float(mk_micro[ci, mk_cls])
            if mk_cls > 0 and mk_conf >= 0.88:
                tgt[ci, SLICE_CORNER_MARKS_V4[0] : SLICE_CORNER_MARKS_V4[1]] = 0.0
                tgt[ci, SLICE_CORNER_MARKS_V4[0] + mk_cls] = 1.0
                msk[ci, SLICE_CORNER_MARKS_V4[0] : SLICE_CORNER_MARKS_V4[1]] = 1.0
            elif not protect_marks and mk_cls == 0 and mk_conf >= 0.95 and not fired_hud_icons:
                msk[ci, SLICE_CORNER_MARKS_V4[0] : SLICE_CORNER_MARKS_V4[1]] = 1.0

        agree_rate = elem_agree / float(ncells)
        if agree_rate < (0.64 if (is_6x8 or buoy_col >= 0) else 0.70):
            skipped_low_agree += 1
            continue

        # Physical CV detectors scoped cleanly to targeted videos (zero V3-XL blindness!)
        if qtag in ("storm", "thorn_orb_r2"):
            s_hits = detect_physical_storm_cells(ia, ib, rows, cols)
            if s_hits:
                s_bit = SLICE_TILE_OVERLAY[0] + TILE_OVERLAY_TO_IDX["STORM"]
                for ci in s_hits:
                    tgt[ci, s_bit] = 1.0
                    msk[ci, s_bit] = 1.0
                physical_cv_hits["STORM_cv"] += len(s_hits)

        if qtag in ("starting_buoy", "starting_buoy_r2") or "ICON_STARTING_BUOY" in fired_hud_icons:
            bb_hits = detect_physical_board_buoy_cells(ia, ib, rows, cols)
            if bb_hits:
                bb_bit = SLICE_EXTRA_STATES_V4[0] + EXTRA_STATE_TO_IDX_V4["BOARD_STARTING_BUOY"]
                for ci in bb_hits:
                    tgt[ci, bb_bit] = 1.0
                    msk[ci, bb_bit] = 1.0
                physical_cv_hits["BOARD_STARTING_BUOY_cv"] += len(bb_hits)

        if qtag in ("light_prison", "sticky", "trail_corrosion"):
            lp_hits = detect_physical_light_prison_cells(ia, rows, cols)
            if lp_hits:
                lp_bit = SLICE_EXTRA_STATES_V4[0] + EXTRA_STATE_TO_IDX_V4["LIGHT_PRISON"]
                for ci in lp_hits:
                    tgt[ci, lp_bit] = 1.0
                    msk[ci, lp_bit] = 1.0
                physical_cv_hits["LIGHT_PRISON_cv"] += len(lp_hits)

        # Weight boosts: real 6x8, member buoy positives, and new 1080p gap harvests
        w_sample = 1.0
        if is_6x8:
            w_sample = 2.4
        elif buoy_col >= 0:
            w_sample = 3.2
        elif bid.startswith("tos_yt_board_gap"):
            w_sample = 1.6
        elif bid == "tos_xiaomi15_clean_vp_v1":
            w_sample = 2.5

        rec = {
            "split": split,
            "rows": rows,
            "frame_a": ia,
            "frame_b": ib,
            "team_bar_a": tb_pair[0] if tb_pair is not None else None,
            "team_bar_b": tb_pair[1] if tb_pair is not None else None,
            "buoy_label": buoy_lbl,
            "buoy_mask": buoy_msk,
            "buoy_score": buoy_sc,
            "attr_label": attr_lbl,
            "attr_mask": attr_msk,
            "target": tgt,
            "mask": msk,
            "weight": w_sample,
            "video_id": sid,
            "source_tag": qtag or bid,
        }

        if is_6x8:
            recs_6x8[split].append(rec)
        else:
            recs_6x5[split].append(rec)
        lake_added[f"{'6x8' if is_6x8 else '6x5'}_{split}"] += 1

        if buoy_col >= 0:
            buoy_positive_recs.append(rec)

        # Populate optional human review queue for new rare-state topic frames (capped per video for crisp review)
        if qtag in (
            "music_orb", "miasma", "mud_swamp", "time_reduce", "sticky", "trail_corrosion",
            "char_orb_terrain_r2", "foam_orb_r2", "thorn_orb_r2", "burning_bloodbath_r2",
            "power_mark_qi", "void_mark", "light_prison", "starting_buoy", "starting_buoy_r2",
        ):
            rare_review_queue.append({
                "asset_id": str(row["asset_id"]),
                "video_id": sid,
                "split": split,
                "query_tag": qtag,
                "board_a_path": str(pa),
                "hud_icons": fired_hud_icons,
                "buoy_col": buoy_col,
            })

        if idx_row % 500 == 0 or idx_row == len(rows_sql):
            print(
                f"  [CorpusLake {idx_row}/{len(rows_sql)}] added={dict(lake_added)} "
                f"buoy_pos={len(buoy_positive_recs)} skipped_np={skipped_non_playable} skipped_lo={skipped_low_agree}",
                flush=True,
            )

    # Verify ZERO video leakage between train & val on newly built splits!
    tr65_vids = set(r["video_id"] for r in recs_6x5["train"])
    va65_vids = set(r["video_id"] for r in recs_6x5["val"])
    overlap_6x5 = sorted(tr65_vids & va65_vids)
    # Remove any accidental duplicate video overlap from train (keep val pristine!)
    if overlap_6x5:
        ov_set = set(overlap_6x5)
        recs_6x5["train"] = [r for r in recs_6x5["train"] if r["video_id"] not in ov_set]
        overlap_6x5 = []

    tr68_vids = set(r["video_id"] for r in recs_6x8["train"])
    va68_vids = set(r["video_id"] for r in recs_6x8["val"])
    overlap_6x8 = sorted(tr68_vids & va68_vids)
    if overlap_6x8:
        ov_set = set(overlap_6x8)
        recs_6x8["train"] = [r for r in recs_6x8["train"] if r["video_id"] not in ov_set]
        overlap_6x8 = []

    # Save 4 pure-real V4 NPZ packs
    _pack_split_npz(OUT_V4_DIR / "boards_6x5_pure_real_v4_train.npz", recs_6x5["train"], rows=5)
    _pack_split_npz(OUT_V4_DIR / "boards_6x5_pure_real_v4_val.npz", recs_6x5["val"], rows=5)
    _pack_split_npz(OUT_V4_DIR / "boards_6x8_pure_real_v4_train.npz", recs_6x8["train"], rows=8)
    _pack_split_npz(OUT_V4_DIR / "boards_6x8_pure_real_v4_val.npz", recs_6x8["val"], rows=8)

    # Save visual QA sheets & rare-state review queue
    _save_buoy_qa_sheet(buoy_positive_recs, QA_DIR / "team_bar_buoy_positives_qa.jpg")
    _save_samples_qa_sheet(recs_6x5["train"] + recs_6x5["val"] + recs_6x8["train"], QA_DIR / "pure_real_v4_samples_qa.jpg")

    # Compact rare review queue (up to 6 frames per video)
    per_vid_q: dict[str, int] = defaultdict(int)
    compact_q = []
    for item in rare_review_queue:
        if per_vid_q[item["video_id"]] < 6:
            per_vid_q[item["video_id"]] += 1
            compact_q.append(item)
    (OUT_V4_DIR / "rare_state_review_queue.json").write_text(
        json.dumps({"total_candidates": len(compact_q), "items": compact_q}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    audit = {
        "schema_version": 4,
        "output_dim": OUTPUT_DIM_V4,
        "training_domain": "100_percent_pure_real",
        "synthetic_boards_included": 0,
        "synthetic_and_composite_excluded": synthetic_excluded_count,
        "golden_holdout_excluded": skipped_golden,
        "non_playable_filtered": skipped_non_playable,
        "low_consensus_filtered": skipped_low_agree,
        "zero_video_leakage_6x5": len(overlap_6x5) == 0,
        "zero_video_leakage_6x8": len(overlap_6x8) == 0,
        "physical_cv_and_micro_hits": dict(physical_cv_hits),
        "rare_review_queue_count": len(compact_q),
        "elapsed_sec": round(time.time() - t0, 1),
        "splits": {
            "6x5_train": _summarize_68dim(recs_6x5["train"]),
            "6x5_val": _summarize_68dim(recs_6x5["val"]),
            "6x8_train": _summarize_68dim(recs_6x8["train"]),
            "6x8_val": _summarize_68dim(recs_6x8["val"]),
        },
    }
    audit_path = OUT_V4_DIR / "pure_real_v4_dataset_audit.json"
    audit_path.write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        f"[DONE PureRealV4Builder] elapsed={audit['elapsed_sec']}s | "
        f"6x5=({audit['splits']['6x5_train']['boards']} tr / {audit['splits']['6x5_val']['boards']} va) | "
        f"6x8=({audit['splits']['6x8_train']['boards']} tr / {audit['splits']['6x8_val']['boards']} va) | "
        f"buoy_pos={len(buoy_positive_recs)} | synth=0 | audit={audit_path}",
        flush=True,
    )
    return audit


if __name__ == "__main__":
    build_pure_real_v4_dataset()
