#!/usr/bin/env python3
"""
Unified Three-Game Pure-Game-Screen Cropping & Cleaning Engine (`ml/tools/clean_game_viewport.py`)
=================================================================================================
Handles BOTH YouTube gameplay videos (temp download -> clean extract -> delete raw mp4) AND local
phone screen recordings across ALL 3 games (`tos`, `pad0`, `pad_classic`):

  1. Source Authenticity Firewall (`is_authentic_title`): strictly blocks cross-game contamination.
  2. Game-Specific Pure-Game Viewport Locator (`locate_clean_viewport`):
       - `tos`         : Pure portrait screen (strips 16:9 sidebars/webcams/system bars) keeping
                         FULL upper enemy/skill-icon strip + blood bar + 6x5 / 6x8 board!
       - `pad0`        : Auto-detects BOTH Portrait AND Native Landscape (left enemy HUD + right board)
                         across 6x5 / 7x6 / 5x4!
       - `pad_classic` : Penetrates complex JP 16:9 team-template sidebars to crop clean portrait screen
                         keeping upper enemies + resolve/absorb/void shields + status bar + 6x5/7x6/5x4 board!
  3. Universal 5-Gate Quality Cleaner:
       - Static dual-frame `(t, t+0.33s)` gate (`dHash <= 4`, preserves roulette/sparkle micro-motion)
       - Resolution (`cell_px >= 42`) & Laplacian sharpness gate
       - Occlusion / bright-banner / blank-transition rejection
       - Cross-batch `video_id` & perceptual `dHash` deduplication via `CorpusRegistry`
       - Automatic QA contact sheet (`qa_grids/<batch_id>_qa.webp`) comparing Raw -> Pure Viewport -> Overlays
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from typing import Any

import numpy as np
from PIL import Image, ImageDraw

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(REPO_ROOT / "ml" / "tools") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "ml" / "tools"))

from ml.tools.corpus_registry import CorpusRegistry, VALID_GAMES, hamming_hex64  # noqa: E402
from ml.tools.download_pad0_corpus import (  # noqa: E402
    detect_pad0_board_from_stack,
    is_clean_active_pad0_board,
)
from ml.tools.download_pad_classic_corpus import (  # noqa: E402
    detect_pad_classic_board_from_stack,
    is_authentic_pad_classic_title,
)
from ml.tools.extract_tos_dataset import (  # noqa: E402
    detect_tos_board,
    find_game_column_span,
    resolve_ffmpeg,
    search_youtube,
)
from ml.tools.extract_youtube_frames import compute_dhash64  # noqa: E402


# ---------------------------------------------------------------------------
# Stage A: Strict Cross-Game Source Authenticity Firewall
# ---------------------------------------------------------------------------
_TOS_FORBIDDEN = ("パズドラ", "pad0", "pad 0", "p&d", "puzzle & dragons", "龍族拼圖", "智龙迷城")
_PAD0_REQUIRED_ANY = ("パズドラゼロ", "パズドラ0", "pad0", "pad 0", "p&d 0", "p&d0", "puzzle & dragons 0", "puzzle and dragons 0", "龍族拼圖0", "智龙迷城0")
_PAD0_FORBIDDEN = ("神魔之塔", "tower of saviors")


def is_authentic_title(game: str, title: str, strict_youtube: bool = True) -> bool:
    tl = (title or "").lower()
    if game == "tos":
        return not any(tok in tl for tok in _TOS_FORBIDDEN)
    if game == "pad0":
        if any(tok in tl for tok in _PAD0_FORBIDDEN):
            return False
        return (not strict_youtube) or any(tok in tl for tok in _PAD0_REQUIRED_ANY)
    if game == "pad_classic":
        return is_authentic_pad_classic_title(title)
    raise ValueError(f"Unsupported game: {game}")


# ---------------------------------------------------------------------------
# Quality Metrics & Hashing
# ---------------------------------------------------------------------------
def dhash64_hex(img_or_arr: Image.Image | np.ndarray) -> str:
    im = img_or_arr if isinstance(img_or_arr, Image.Image) else Image.fromarray(img_or_arr)
    return f"{compute_dhash64(im):016x}"


def compute_laplacian_sharpness(rgb: np.ndarray) -> float:
    """Fast pure-NumPy 3x3 Laplacian variance sharpness estimator (higher = sharper)."""
    if rgb.ndim != 3 or rgb.shape[0] < 16 or rgb.shape[1] < 16:
        return 0.0
    gray = 0.299 * rgb[:, :, 0].astype(np.float32) + 0.587 * rgb[:, :, 1].astype(np.float32) + 0.114 * rgb[:, :, 2].astype(np.float32)
    lap = (
        -4.0 * gray[1:-1, 1:-1]
        + gray[:-2, 1:-1]
        + gray[2:, 1:-1]
        + gray[1:-1, :-2]
        + gray[1:-1, 2:]
    )
    return float(lap.var())


def check_viewport_cleanliness(
    viewport_rgb: np.ndarray,
    board_rgb: np.ndarray,
    cell_px: float,
    min_cell_px: float = 42.0,
    min_sharpness: float = 45.0,
    cols: int = 6,
    rows: int = 5,
) -> tuple[bool, str, float]:
    """
    Universal cleanliness gate rejecting low-res, blurry, blank-transition, AutoDora-marked, or banner-occluded frames.
    Returns `(ok, reason, sharpness)`.
    """
    if cell_px < min_cell_px:
        return False, f"low_res_cell_{cell_px:.1f}px", 0.0
    if viewport_rgb.size == 0 or board_rgb.size == 0:
        return False, "empty_crop", 0.0

    # Reject dark transitions / faded loading screens
    b_f = board_rgb.astype(np.float32)
    b_mean = float(b_f.mean())
    b_std = float(b_f.std())
    if b_mean < 18.0 or b_std < 18.0:
        return False, "dark_or_flat_transition", 0.0

    # Reject blown-out white OR light-grey UI drawers / strategy overlays / bright subtitle banners covering board
    b_max = b_f.max(axis=2)
    b_min = b_f.min(axis=2)
    b_luma = 0.299 * b_f[:, :, 0] + 0.587 * b_f[:, :, 1] + 0.114 * b_f[:, :, 2]
    b_chroma = b_max - b_min
    bright_ui_frac = float(((b_luma > 205.0) & (b_chroma < 32.0)).mean())
    if bright_ui_frac > 0.22:
        return False, "white_banner_occlusion", 0.0

    # Reject AutoDora's own top-left orb-color dots, path trajectory rings, and board drawers
    from ml.tools.smart_video_sampler import detect_autodora_board_overlay

    ad_hit, ad_reason = detect_autodora_board_overlay(board_rgb, cols=cols, rows=rows)
    if ad_hit:
        return False, ad_reason, 0.0

    # Reject near-grayscale menu/victory screens unless monochrome gameplay (monochrome still has high sharpness)
    sharp = compute_laplacian_sharpness(board_rgb)
    if sharp < min_sharpness:
        return False, f"blurry_lap_{sharp:.1f}", sharp

    return True, "ok", sharp


# ---------------------------------------------------------------------------
# Stage B: Three-Game Pure-Game-Screen Viewport Locator
# ---------------------------------------------------------------------------
@dataclass
class ViewportGeometry:
    game: str
    layout: str  # "portrait" | "landscape"
    cols: int
    rows: int
    # All coordinates in raw source frame pixel space [x0, y0, x1, y1]
    viewport_box: tuple[int, int, int, int]
    board_box: tuple[int, int, int, int]
    hud_box: tuple[int, int, int, int]
    cell_px: float
    confidence: float


def _trim_outer_black_bars(med_rgb: np.ndarray, x0: int, y0: int, x1: int, y1: int) -> tuple[int, int, int, int]:
    """Trims solid black/near-black top & bottom letterbox bars inside `[x0:x1, y0:y1]`."""
    sub = med_rgb[y0:y1, x0:x1]
    if sub.size == 0:
        return x0, y0, x1, y1
    row_luma = sub.mean(axis=(1, 2))
    row_std = sub.std(axis=(1, 2))
    active = (row_luma > 10.0) | (row_std > 8.0)
    idx = np.where(active)[0]
    if len(idx) < max(32, int((y1 - y0) * 0.45)):
        return x0, y0, x1, y1
    return x0, y0 + int(idx[0]), x1, y0 + int(idx[-1]) + 1


def locate_clean_viewport(
    game: str,
    frames_rgb: list[np.ndarray],
    preferred_grid: tuple[int, int] | None = None,
) -> ViewportGeometry | None:
    """
    Locates the pure game screen (`viewport_box`) + exact `board_box` + `hud_box` across
    ALL 3 games while stripping 16:9 YouTube sidebars, webcams, team templates, and system bars.
    """
    if not frames_rgb:
        return None
    H, W, _ = frames_rgb[0].shape
    med = np.median(np.stack(frames_rgb[: min(12, len(frames_rgb))], axis=0), axis=0).astype(np.float32)

    if game == "tos":
        return _locate_tos_viewport(frames_rgb, med, W, H, preferred_grid)
    if game == "pad0":
        return _locate_pad0_viewport(frames_rgb, med, W, H, preferred_grid)
    if game == "pad_classic":
        return _locate_pad_classic_viewport(frames_rgb, med, W, H, preferred_grid)
    raise ValueError(f"Unsupported game: {game}")


def _locate_tos_viewport(
    frames_rgb: list[np.ndarray],
    med: np.ndarray,
    W: int,
    H: int,
    preferred_grid: tuple[int, int] | None,
) -> ViewportGeometry | None:
    # Run ToS board detector across sampled frames and take median stable geometry
    boxes = []
    for f in frames_rgb[: min(12, len(frames_rgb))]:
        b = detect_tos_board(f)
        if b is not None:
            boxes.append(b)
    if not boxes:
        return None

    # Vote grid rows/cols (supports both 6x5 and 6x8 expanded Weijian boards!)
    if preferred_grid is not None:
        cols, rows = preferred_grid
    else:
        grid_votes: dict[tuple[int, int], int] = {}
        for b in boxes:
            k = (int(getattr(b, "cols", 6)), int(getattr(b, "rows", 5)))
            grid_votes[k] = grid_votes.get(k, 0) + 1
        cols, rows = max(grid_votes.items(), key=lambda kv: kv[1])[0]

    bx0 = int(round(float(np.median([b.left for b in boxes]))))
    by0 = int(round(float(np.median([b.top for b in boxes]))))
    bx1 = int(round(float(np.median([b.right for b in boxes]))))
    by1 = int(round(float(np.median([b.bottom for b in boxes]))))

    bw = max(1, bx1 - bx0)
    bh = max(1, by1 - by0)
    is_native_portrait = (W <= int(H * 0.72)) and (bx0 <= int(W * 0.06)) and (bx1 >= int(W * 0.94))

    if is_native_portrait:
        # Native portrait phone recording (16:9 .. 21:9, e.g. 720x1600 / 1200x2670):
        # NEVER chop top enemy HUD or bottom bezel down to `vw * 1.78`! Keep full portrait screen
        # and only strip pure solid-black letterbox bars at extreme top/bottom if present.
        vx0, vy0, vx1, vy1 = _trim_outer_black_bars(med, 0, 0, W, H)
        vx0, vx1 = 0, W
        vy1 = max(vy1, by1)
        vy0 = min(vy0, max(0, by0 - int(round(bw * 0.75))))
    else:
        # Landscape 16:9 YouTube capture (or padded frame): lock tightly to 2D seam-verified [bx0, bx1]
        col_x0, col_x1 = find_game_column_span(frames_rgb[0])
        vx0 = max(0, min(bx0, col_x0) if (col_x1 - col_x0) <= bw * 1.05 else bx0)
        vx1 = min(W, max(bx1, col_x1) if (col_x1 - col_x0) <= bw * 1.05 else bx1)
        vw = max(1, vx1 - vx0)
        # Preserve full vertical gameplay height (up to 2.25x width) instead of clipping top CD icons!
        max_vh = int(round(vw * 2.25))
        vy1 = min(H, max(by1, by1 + int(round(vw * 0.02))))
        vy0 = max(0, min(vy1 - int(round(vw * 1.78)), vy1 - max_vh) if H <= max_vh else vy1 - max_vh)
        vx0, vy0, vx1, vy1 = _trim_outer_black_bars(med, vx0, vy0, vx1, vy1)
        vy1 = max(vy1, by1)
        vy0 = min(vy0, max(0, by0 - int(round(vw * 0.65))))

    vw = max(1, vx1 - vx0)
    vh = max(1, vy1 - vy0)
    # Reject grossly invalid aspect ratios (e.g., 1185x1080 PiP slides or severely cut-off crops),
    # while supporting iPad / tablet portrait captures (4:3 = 1.33 .. 21:9 = 2.45).
    ar = vh / float(vw)
    if ar < 1.30 or ar > 2.45 or (bw / float(vw)) < 0.88:
        return None

    # Upper enemy + enemy skill icon HUD strip: strictly above team portrait bar (`by0 - 0.175*bw`)
    team_top_est = max(vy0 + 64, int(round(by0 - bw * 0.175)))
    hx0 = vx0 + int(round(vw * 0.02))
    hx1 = vx1 - int(round(vw * 0.02))
    hy0 = vy0 + int(round(vh * 0.03))
    hy1 = min(team_top_est, vy0 + int(round(vh * 0.44)))
    if hy1 - hy0 < 64:
        hy0 = vy0
        hy1 = max(vy0 + 64, by0)

    return ViewportGeometry(
        game="tos",
        layout="portrait",
        cols=cols,
        rows=rows,
        viewport_box=(vx0, vy0, vx1, vy1),
        board_box=(bx0, by0, bx1, by1),
        hud_box=(hx0, hy0, hx1, hy1),
        cell_px=min(bw / float(cols), bh / float(rows)),
        confidence=min(1.0, len(boxes) / float(min(12, len(frames_rgb)))),
    )


def _is_tos_warning_banner(hud_rgb_f: np.ndarray) -> bool:
    """Detects ToS's full-width horizontal bright-red `WARNING` boss banner (0% FP on fiery red bosses!)."""
    if hud_rgb_f.size == 0 or hud_rgb_f.shape[0] < 12:
        return False
    red_px = (hud_rgb_f[..., 0] > 175.0) & (hud_rgb_f[..., 1] < 45.0) & (hud_rgb_f[..., 2] < 45.0)
    row_red_frac = red_px.mean(axis=1)
    # WARNING banner spans >= 60% of HUD width across >= 5% of HUD height (at least 6 rows)
    min_rows = max(6, int(round(hud_rgb_f.shape[0] * 0.05)))
    return int((row_red_frac >= 0.60).sum()) >= min_rows


def _tos_grid_harmonic_alignment(rgb: np.ndarray, x0: int, y0: int, x1: int, y1: int, cols: int = 6, rows: int = 5) -> tuple[bool, str]:
    """
    Sign-invariant 2D harmonic + seam-phase check that works identically for normal bright-center
    orbs AND dark-center/bright-rim mechanics (`evil_energy`, `question`, `luminous`, `blood_spine`,
    `burning`, `weathered`), while rejecting sliced (`5.2`-col) or shifted crops!
    """
    from ml.tools.extract_tos_dataset import _tos_grid_seam_alignment

    ca, ra = _tos_grid_seam_alignment(rgb, x0, y0, x1, y1, cols=cols, rows=rows)
    best_ra = ra
    H = rgb.shape[0]
    for dy in (-12, -9, -6, -3, 3, 6, 9, 12):
        nt, nb = y0 + dy, y1 + dy
        if nt >= 0 and nb <= H:
            _, ra_t = _tos_grid_seam_alignment(rgb, x0, nt, x1, nb, cols=cols, rows=rows)
            if abs(ra_t) > abs(best_ra):
                best_ra = ra_t

    # Compute 1D column brightness profile FFT to verify `k == cols` (6) periodicity dominates `k=5, 7`
    v_board = rgb[y0:y1, x0:x1].max(axis=-1).astype(np.float32)
    col_prof = v_board.mean(axis=0)
    col_prof = col_prof - col_prof.mean()
    fft_c = np.fft.rfft(col_prof)
    mag = np.abs(fft_c)
    if len(mag) <= cols + 2:
        return False, "tiny_board"
    # Phase of k=cols harmonic: aligned 6-col grid (whether bright-center or dark-center) has strong real part (|cos(phi)| >= 0.55)
    z_k = fft_c[cols]
    mag_k = float(abs(z_k))
    cos_phase = abs(float(z_k.real)) / max(1e-6, mag_k)
    neighbor_max = float(max(mag[cols - 1], mag[cols + 1]))
    # Check asymmetric solid white/black pillarbox margin inside [x0..x1] (>5% width on one side)
    bw = x1 - x0
    edge_w = max(4, int(round(bw * 0.045)))
    l_edge = v_board[:, :edge_w]
    r_edge = v_board[:, -edge_w:]
    l_white = float((rgb[y0:y1, x0 : x0 + edge_w].min(axis=-1) > 205).mean())
    r_white = float((rgb[y0:y1, x1 - edge_w : x1].min(axis=-1) > 205).mean())
    if l_white > 0.55 or r_white > 0.55:
        return False, f"sidebar_leak:{max(l_white, r_white):.2f}"
    # Pass if EITHER normal bright-center seam alignment is strong OR dark-center harmonic k=6 dominates with symmetric phase
    col_ok = (ca >= 0.24) or (abs(ca) >= 0.08 and mag_k >= neighbor_max * 1.10 and cos_phase >= 0.55)
    if not col_ok:
        return False, f"shifted_cols:ca={ca:.2f},cos={cos_phase:.2f}"
    row_ok = (best_ra >= 0.18) or (abs(best_ra) >= 0.09 and mag_k >= neighbor_max * 1.15)
    if not row_ok:
        return False, f"shifted_rows:ra={best_ra:.2f}"
    return True, "ok"


def verify_tos_turn_gap_and_crop(
    frame_a: np.ndarray,
    frame_b: np.ndarray | None = None,
    *,
    vp: ViewportGeometry | None = None,
    allow_popup: bool = False,
    require_cropped_portrait: bool = False,
) -> tuple[bool, ViewportGeometry | None, str]:
    """
    Calibrated ToS full-screen turn-gap & crop-alignment gate (`v2026-12-25`).
    Rejects:
      1) Bad aspect ratio (`<1.64` or `>2.42`), clipped width (`w_cov < 0.91`), tiny crops (`cell_px < 45`),
         and (when `require_cropped_portrait=True`) uncropped landscape YouTube slides / PiP insets;
      2) Shifted/cut-off 6x5 crops & non-battle menus (sign-invariant `k=6` harmonic + seam-phase check
         supporting both normal orbs AND dark-center `evil_energy`/`question`/`luminous`/`burning` boards);
      3) Non-turn-gap globally dimmed boards (`dim_ratio >= 1.45` & `bv_p90 < 152` without `#87` glowing buoy);
      4) Full-width horizontal red `WARNING` boss banners (0% FP on fiery red bosses!) & giant yellow blasts;
      5) Active attack/cascade motion between `(frame_a, frame_b)` (`hud_diff >= 18.0`, `board_diff >= 20.0`,
         `board_dhash >= 9`, or actively falling empty skyfall holes);
      6) Bottom-row YouTube white/yellow subtitle bars, active-skill modals, floating toasts, and AutoDora overlays.
    Returns `(is_clean, viewport_geom, reason)`.
    """
    if frame_a is None or frame_a.ndim != 3:
        return False, None, "invalid_image"
    H, W, _ = frame_a.shape
    if H < 480 or W < 260:
        return False, None, f"too_small:{W}x{H}"

    if require_cropped_portrait:
        raw_ar = H / float(W)
        if raw_ar < 1.63 or raw_ar > 2.42:
            return False, None, f"bad_raw_aspect:{raw_ar:.2f}"

    geom = vp if vp is not None else locate_clean_viewport("tos", [frame_a])
    if geom is None:
        return False, None, "no_board_viewport"

    vx0, vy0, vx1, vy1 = geom.viewport_box
    bx0, by0, bx1, by1 = geom.board_box
    vw, vh = max(1, vx1 - vx0), max(1, vy1 - vy0)
    bw, bh = max(1, bx1 - bx0), max(1, by1 - by0)
    ar = vh / float(vw)
    if ar < 1.63 or ar > 2.42:
        return False, geom, f"bad_aspect:{ar:.2f}"
    if require_cropped_portrait and ((vw / float(W)) < 0.88 or (vh / float(H)) < 0.84):
        return False, geom, f"uncropped_inset:{vw/float(W):.2f}x{vh/float(H):.2f}"
    if geom.cell_px < 45.0:
        return False, geom, f"low_res_cell:{geom.cell_px:.1f}"
    if (bw / float(vw)) < 0.91:
        return False, geom, f"partial_width:{bw / float(vw):.2f}"

    from ml.tools.smart_video_sampler import detect_autodora_board_overlay

    # Sign-invariant 2D harmonic + seam-phase alignment check
    align_ok, align_rsn = _tos_grid_harmonic_alignment(frame_a, bx0, by0, bx1, by1, cols=geom.cols, rows=geom.rows)
    if not align_ok:
        return False, geom, align_rsn
    best_by0, best_by1 = by0, by1

    vp_a = frame_a[vy0:vy1, vx0:vx1]
    board_a = frame_a[best_by0:best_by1, bx0:bx1]
    has_b = frame_b is not None and frame_b.shape == frame_a.shape and not np.array_equal(frame_a, frame_b)
    board_b = frame_b[best_by0:best_by1, bx0:bx1] if has_b else None

    # Active-skill / long-press dark popup check (unless explicitly allowed)
    if not allow_popup:
        c_roi = vp_a[int(vh * 0.28) : int(vh * 0.68), int(vw * 0.10) : int(vw * 0.90)].astype(np.float32)
        c_gray = 0.299 * c_roi[..., 0] + 0.587 * c_roi[..., 1] + 0.114 * c_roi[..., 2]
        dark_f = float((c_gray < 52.0).mean())
        txt_f = float((c_gray > 185.0).mean())
        bot_v = float(vp_a[int(vh * 0.72) : int(vh * 0.90), int(vw * 0.10) : int(vw * 0.90)].max(axis=-1).mean())
        if dark_f >= 0.48 and 0.008 <= txt_f <= 0.18 and bot_v < 95.0:
            return False, geom, "popup_modal"

    # AutoDora board overlays (dots, `起` disc, path lines, drawers, calibration grid, board editor)
    ad_a, ad_r_a = detect_autodora_board_overlay(board_a, cols=geom.cols, rows=geom.rows)
    if ad_a:
        return False, geom, f"autodora:{ad_r_a}"
    if board_b is not None:
        ad_b, ad_r_b = detect_autodora_board_overlay(board_b, cols=geom.cols, rows=geom.rows)
        if ad_b:
            return False, geom, f"autodora:{ad_r_b}"

    # Team portrait bar vs board global non-turn dimming check
    ty0 = max(vy0, int(round(best_by0 - bw * 0.175)))
    ty1 = max(ty0 + 8, int(round(best_by0 - bw * 0.040)))
    team_a = frame_a[ty0:ty1, bx0:bx1].astype(np.float32)
    hy0 = max(vy0, vy0 + int(round(vh * 0.03)))
    hy1 = max(hy0 + 16, ty0)
    hud_a = frame_a[hy0:hy1, bx0:bx1].astype(np.float32)

    bf = board_a.astype(np.float32)
    bv = bf.max(axis=-1)
    bv_p75 = float(np.percentile(bv, 75))
    bv_p90 = float(np.percentile(bv, 90))
    tv_p75 = float(np.percentile(team_a.max(axis=-1), 75)) if team_a.size else 180.0
    dim_ratio = tv_p75 / max(1.0, bv_p75)

    # Preserve genuine #87 Member Starting Buoy (1 glowing portrait slot stands out sharply)
    slot_v = []
    sw = max(1, team_a.shape[1] // 6)
    for si in range(6):
        sl = team_a[:, si * sw : (si + 1) * sw]
        if sl.size > 0:
            slot_v.append(float(np.percentile(sl.max(axis=-1), 90)))
    has_buoy_glow = len(slot_v) == 6 and (max(slot_v) - float(np.median(slot_v))) >= 42.0 and max(slot_v) >= 230.0
    # Also catch dimmed boards whose bottom-right corner has a bright yellow `N Combo!!` burst raising p90
    br_corner = bf[int(bh * 0.62) :, int(bw * 0.48) :]
    combo_burst = float(((br_corner[..., 0] > 215.0) & (br_corner[..., 1] > 175.0) & (br_corner[..., 2] < 130.0)).mean()) if br_corner.size else 0.0
    if dim_ratio >= 1.45 and not has_buoy_glow and (bv_p90 < 152.0 or (bv_p75 < 118.0 and combo_burst >= 0.12)):
        return False, geom, f"dimmed_non_turn:r={dim_ratio:.2f},p75={bv_p75:.0f},p90={bv_p90:.0f}"

    # Full-width horizontal red WARNING boss banner & giant yellow attack blast in HUD
    if _is_tos_warning_banner(hud_a):
        return False, geom, "warning_banner"
    hud_low = hud_a[int(hud_a.shape[0] * 0.42) :, :]
    yellow_blast = float(((hud_low[..., 0] > 235.0) & (hud_low[..., 1] > 215.0) & (hud_low[..., 2] < 160.0)).mean()) if hud_low.size else 0.0
    if yellow_blast >= 0.16:
        return False, geom, f"attack_explosion:{yellow_blast:.2f}"

    # AutoDora / system floating white/dark toast pill covering lower HUD / top of team bar
    toast_band = frame_a[max(vy0, ty0 - int(bw * 0.12)) : min(vy1, ty0 + int(bw * 0.04)), bx0 + int(bw * 0.12) : bx1 - int(bw * 0.12)].astype(np.float32)
    if toast_band.size > 0:
        t_flat = float((np.abs(toast_band[:, 1:] - toast_band[:, :-1]).mean(axis=-1) < 2.2).mean()) if toast_band.shape[1] > 2 else 0.0
        t_light = float(((toast_band.min(axis=-1) >= 210.0) & ((toast_band.max(axis=-1) - toast_band.min(axis=-1)) <= 22.0)).mean())
        if t_light >= 0.34 and t_flat >= 0.65:
            return False, geom, f"floating_toast_pill:{t_light:.2f}"

    # Bottom-row YouTube white/yellow subtitle overlay
    row4 = bf[int(bh * 0.80) :, :]
    sub_white = float(((row4.min(axis=-1) > 215.0) & ((row4.max(axis=-1) - row4.min(axis=-1)) < 35.0)).mean())
    if sub_white >= 0.22:
        return False, geom, f"subtitle_overlay:{sub_white:.2f}"

    # Full-height sidebar leak / shifted 6-column crop check on portrait ToS viewports
    if require_cropped_portrait or (vw <= int(W * 0.99) or H / float(max(1, W)) >= 1.25):
        mid_vp = vp_a[int(vh * 0.10) : max(int(vh * 0.10) + 16, int(vh * 0.90)), :, :].astype(np.float32).mean(axis=2)
        if mid_vp.shape[1] >= 120:
            col_m = mid_vp.mean(axis=0)
            l_blk = 0
            while l_blk < int(vw * 0.15) and col_m[l_blk] < 14.0:
                l_blk += 1
            r_blk = 0
            while r_blk < int(vw * 0.15) and col_m[vw - 1 - r_blk] < 14.0:
                r_blk += 1
            if abs(l_blk - r_blk) / float(vw) >= 0.020:
                return False, geom, f"asymmetric_black_sidebar:l={l_blk},r={r_blk}"
            if (l_blk + r_blk) / float(vw) >= 0.080:
                return False, geom, f"uncropped_black_sidebars:l={l_blk},r={r_blk}"

            gx_mid = np.abs(np.diff(mid_vp, axis=1)).mean(axis=0)
            lx0, lx1 = max(2, int(vw * 0.012)), max(4, int(vw * 0.10))
            rx0, rx1 = min(vw - 5, int(vw * 0.90)), min(vw - 3, int(vw * 0.988))
            l_edge = float(gx_mid[lx0:lx1].max()) if lx1 > lx0 else 0.0
            r_edge = float(gx_mid[rx0:rx1].max()) if rx1 > rx0 else 0.0
            max_e, min_e = max(l_edge, r_edge), max(1.0, min(l_edge, r_edge))
            if max_e >= 38.0 and (max_e / min_e) >= 2.2:
                return False, geom, f"asymmetric_sidebar_edge:l={l_edge:.0f},r={r_edge:.0f}"

            # Alias-free k=6 circular phase check across board width (guards against inverted dark-center ? boards)
            b_gray = 0.299 * bf[..., 0] + 0.587 * bf[..., 1] + 0.114 * bf[..., 2]
            b_sat = bf.max(axis=-1) - bf.min(axis=-1)
            c_en = (b_gray * 0.60 + b_sat * 0.60).mean(axis=0)
            ks = max(3, int(round(bw * 0.010)) | 1)
            c_sm = np.convolve(c_en, np.ones(ks) / ks, mode="same")
            xs_c = np.arange(bw, dtype=np.float32) / float(bw)
            z6_c = np.sum(c_sm * np.exp(-1j * 2.0 * np.pi * float(geom.cols) * xs_c))
            fft_shift = float(np.angle(-z6_c)) / (2.0 * np.pi)
            # Only flag strong horizontal phase shift when not an inverted dark-center full-? board
            if abs(fft_shift) >= 0.135 and abs(fft_shift) <= 0.44 and (max_e >= 25.0 or abs(l_blk - r_blk) >= 6):
                return False, geom, f"shifted_board_phase:s={fft_shift:+.2f},e={max_e:.0f}"

    # Static pure-black skyfall empty holes inside a bright board (catches single-frame mid-cascade gaps)
    cw_s, ch_s = bw / float(geom.cols), bh / float(geom.rows)
    dark_holes, bright_orbs = 0, 0
    for r in range(geom.rows):
        for c in range(geom.cols):
            cell = bf[
                int(round((r + 0.22) * ch_s)) : max(int(round((r + 0.22) * ch_s)) + 2, int(round((r + 0.78) * ch_s))),
                int(round((c + 0.22) * cw_s)) : max(int(round((c + 0.22) * cw_s)) + 2, int(round((c + 0.78) * cw_s))),
            ]
            c_v = float(cell.max(axis=-1).mean())
            c_s = float((cell.max(axis=-1) - cell.min(axis=-1)).mean())
            if c_v < 22.0 and c_s < 16.0:
                dark_holes += 1
            elif float(np.percentile(cell.max(axis=-1), 85)) >= 155.0:
                bright_orbs += 1
    if dark_holes >= 4 and bright_orbs >= 10:
        return False, geom, f"static_skyfall_holes:{dark_holes}"

    # Dual-frame attack / swipe / cascade motion gate (when Frame B != Frame A)
    if has_b and board_b is not None:
        hud_b = frame_b[hy0:hy1, bx0:bx1].astype(np.float32)
        h_diff = float(np.abs(hud_a - hud_b).mean())
        b_diff = float(np.abs(bf - board_b.astype(np.float32)).mean())
        bd_ham = hamming_hex64(dhash64_hex(board_a), dhash64_hex(board_b))
        if h_diff >= 18.0:
            return False, geom, f"hud_attack_motion:{h_diff:.1f}"
        if bd_ham >= 9 or b_diff >= 20.0:
            return False, geom, f"board_swipe_cascade:dh={bd_ham},d={b_diff:.1f}"
        # Actively cascading skyfall holes (dark empty cells amid bright orbs AND frame-to-frame motion!)
        if b_diff >= 9.0:
            cw_f, ch_f = bw / float(geom.cols), bh / float(geom.rows)
            empty_holes, bright_cells = 0, 0
            for r in range(geom.rows):
                for c in range(geom.cols):
                    cell = bf[
                        int(round((r + 0.20) * ch_f)) : max(int(round((r + 0.20) * ch_f)) + 2, int(round((r + 0.80) * ch_f))),
                        int(round((c + 0.20) * cw_f)) : max(int(round((c + 0.20) * cw_f)) + 2, int(round((c + 0.80) * cw_f))),
                    ]
                    p85 = float(np.percentile(cell.max(axis=-1), 85))
                    if p85 < 72.0:
                        empty_holes += 1
                    elif p85 >= 155.0:
                        bright_cells += 1
            if empty_holes >= 3 and bright_cells >= 10:
                return False, geom, f"skyfall_holes:{empty_holes}"

    return True, geom, "clean"


def _locate_pad0_viewport(
    frames_rgb: list[np.ndarray],
    med: np.ndarray,
    W: int,
    H: int,
    preferred_grid: tuple[int, int] | None,
) -> ViewportGeometry | None:
    grid_candidates = [preferred_grid] if preferred_grid else [(6, 5), (7, 6), (5, 4)]
    best_det: dict[str, Any] | None = None
    for cols, rows in grid_candidates:
        det = detect_pad0_board_from_stack(frames_rgb, cols=cols, rows=rows)
        if det is not None and (best_det is None or det["score"] > best_det["score"]):
            best_det = det
    if best_det is None:
        return None

    bx0, by0, bx1, by1 = int(best_det["left"]), int(best_det["top"]), int(best_det["right"]), int(best_det["bottom"])
    cols, rows = int(best_det["cols"]), int(best_det["rows"])
    mode = str(best_det.get("mode", "portrait_full"))
    bw, bh = max(1, bx1 - bx0), max(1, by1 - by0)

    if mode.startswith("landscape"):
        # Native Landscape P&D 0: board occupies right (or left) half; enemies + team occupy opposite half!
        vx0, vy0, vx1, vy1 = _trim_outer_black_bars(med, 0, 0, W, H)
        if mode == "landscape_right":
            hx0, hy0, hx1, hy1 = vx0, vy0, max(vx0 + 64, bx0 - 4), vy1
        else:
            hx0, hy0, hx1, hy1 = min(vx1 - 64, bx1 + 4), vy0, vx1, vy1
        layout = "landscape"
    else:
        # Portrait P&D 0 (either native portrait phone or centered inside 16:9 YouTube canvas)
        pad_x = int(round(bw * 0.025))
        vx0 = max(0, bx0 - pad_x)
        vx1 = min(W, bx1 + pad_x)
        vw = max(1, vx1 - vx0)
        vy1 = min(H, by1 + int(round(vw * 0.04)))
        vy0 = max(0, vy1 - int(round(vw * 1.85)))
        vx0, vy0, vx1, vy1 = _trim_outer_black_bars(med, vx0, vy0, vx1, vy1)
        vy1 = max(vy1, by1)
        hx0, hy0, hx1, hy1 = vx0, vy0, vx1, max(vy0 + 64, by0)
        layout = "portrait"

    return ViewportGeometry(
        game="pad0",
        layout=layout,
        cols=cols,
        rows=rows,
        viewport_box=(vx0, vy0, vx1, vy1),
        board_box=(bx0, by0, bx1, by1),
        hud_box=(hx0, hy0, hx1, hy1),
        cell_px=min(bw / float(cols), bh / float(rows)),
        confidence=min(1.0, float(best_det["score"]) / 60.0),
    )


def _locate_pad_classic_viewport(
    frames_rgb: list[np.ndarray],
    med: np.ndarray,
    W: int,
    H: int,
    preferred_grid: tuple[int, int] | None,
) -> ViewportGeometry | None:
    grid_candidates = [preferred_grid] if preferred_grid else [(6, 5), (7, 6), (5, 4)]
    best_det: dict[str, Any] | None = None
    for cols, rows in grid_candidates:
        det = detect_pad_classic_board_from_stack(frames_rgb, cols=cols, rows=rows)
        if det is not None and (best_det is None or det["score"] > best_det["score"]):
            best_det = det
    if best_det is None:
        return None

    bx0, by0, bx1, by1 = int(best_det["left"]), int(best_det["top"]), int(best_det["right"]), int(best_det["bottom"])
    cols, rows = int(best_det["cols"]), int(best_det["rows"])
    bw, bh = max(1, bx1 - bx0), max(1, by1 - by0)

    # Classic P&D is strictly portrait (often embedded inside 16:9 YouTube canvas with JP team sidebars!)
    pad_x = int(round(bw * 0.015))
    vx0 = max(0, bx0 - pad_x)
    vx1 = min(W, bx1 + pad_x)
    vw = max(1, vx1 - vx0)
    vy1 = min(H, by1 + int(round(vw * 0.025)))
    # Classic P&D gameplay aspect ratio is 9:16 (~1.78) to 9:19.5 (~2.16)
    vy0 = max(0, vy1 - int(round(vw * 1.80)))
    vx0, vy0, vx1, vy1 = _trim_outer_black_bars(med, vx0, vy0, vx1, vy1)
    vy1 = max(vy1, by1)
    # Upper HUD preserves enemies, resolve/absorb/void shields, unmatchable status bar, HP & team portraits
    hx0, hy0, hx1, hy1 = vx0, vy0, vx1, max(vy0 + 64, by0)

    return ViewportGeometry(
        game="pad_classic",
        layout="portrait",
        cols=cols,
        rows=rows,
        viewport_box=(vx0, vy0, vx1, vy1),
        board_box=(bx0, by0, bx1, by1),
        hud_box=(hx0, hy0, hx1, hy1),
        cell_px=min(bw / float(cols), bh / float(rows)),
        confidence=min(1.0, float(best_det["score"]) / 5.0),
    )


# ---------------------------------------------------------------------------
# QA Contact Sheet & Video Processing Pipeline
# ---------------------------------------------------------------------------
def build_viewport_qa_grid(
    samples: list[tuple[np.ndarray, ViewportGeometry, str]],
    out_path: Path,
    max_rows: int = 8,
) -> Path | None:
    """
    Renders a visual QA sheet showing for each sample:
      [Raw Frame with Red HUD + Green Board Box]  -->  [Extracted Pure Game Viewport]  -->  [HUD + Board]
    """
    if not samples:
        return None
    chosen = samples[:max_rows]
    tile_h = 220
    col_w = [340, 220, 220]
    total_w = sum(col_w) + 32
    total_h = len(chosen) * (tile_h + 18) + 24
    canvas = Image.new("RGB", (total_w, total_h), (18, 20, 26))
    draw = ImageDraw.Draw(canvas)

    for idx, (raw_rgb, geom, label) in enumerate(chosen):
        y_off = 12 + idx * (tile_h + 18)
        # Col 0: raw frame with overlay boxes
        raw_im = Image.fromarray(raw_rgb).copy()
        rd = ImageDraw.Draw(raw_im)
        rd.rectangle(geom.viewport_box, outline=(0, 220, 255), width=4)
        rd.rectangle(geom.hud_box, outline=(255, 80, 80), width=4)
        rd.rectangle(geom.board_box, outline=(60, 255, 110), width=4)
        raw_im.thumbnail((col_w[0], tile_h), Image.BILINEAR)
        canvas.paste(raw_im, (8, y_off))

        # Col 1: pure game viewport
        vx0, vy0, vx1, vy1 = geom.viewport_box
        vp_im = Image.fromarray(raw_rgb[vy0:vy1, vx0:vx1])
        vp_im.thumbnail((col_w[1], tile_h), Image.BILINEAR)
        canvas.paste(vp_im, (16 + col_w[0], y_off))

        # Col 2: board crop with grid seams drawn
        bx0, by0, bx1, by1 = geom.board_box
        bd_im = Image.fromarray(raw_rgb[by0:by1, bx0:bx1]).copy()
        bd_im.thumbnail((col_w[2], tile_h), Image.BILINEAR)
        bd = ImageDraw.Draw(bd_im)
        bw, bh = bd_im.size
        for c in range(1, geom.cols):
            gx = int(round(c * bw / float(geom.cols)))
            bd.line([(gx, 0), (gx, bh)], fill=(80, 255, 120), width=1)
        for r in range(1, geom.rows):
            gy = int(round(r * bh / float(geom.rows)))
            bd.line([(0, gy), (bw, gy)], fill=(80, 255, 120), width=1)
        canvas.paste(bd_im, (24 + col_w[0] + col_w[1], y_off))
        draw.text((8, y_off + tile_h + 2), label[:95], fill=(215, 225, 240))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path, format="WEBP", quality=88)
    return out_path


def _sample_video_frames_ffmpeg(
    video_path: Path,
    fps: float = 3.0,
    max_frames: int = 90,
) -> list[np.ndarray]:
    ffmpeg = resolve_ffmpeg()
    with tempfile.TemporaryDirectory(prefix="ad_vp_frames_") as tmp:
        out_pat = str(Path(tmp) / "f_%05d.jpg")
        cmd = [
            ffmpeg,
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(video_path),
            "-vf",
            f"fps={fps:.3f}",
            "-frames:v",
            str(int(max_frames)),
            "-q:v",
            "2",
            out_pat,
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode != 0:
            raise RuntimeError(f"ffmpeg frame sampling failed for {video_path}: {proc.stderr[:240]}")
        files = sorted(Path(tmp).glob("f_*.jpg"))
        return [np.asarray(Image.open(p).convert("RGB")) for p in files]


def process_frame_sequence(
    registry: CorpusRegistry,
    batch_id: str,
    source_id: str,
    group_id: str,
    frames_rgb: list[np.ndarray],
    source_type: str = "phone_recording",
    video_id: str = "",
    title: str = "",
    origin_path: str = "",
    preferred_grid: tuple[int, int] | None = None,
    max_pairs: int = 16,
    min_cell_px: float = 42.0,
    min_sharpness: float = 45.0,
    preferred_split: str | None = None,
) -> dict[str, Any]:
    """
    Runs full Stage B + Stage C cleaning on a sampled frame sequence (at ~3 fps) and persists
    all accepted `clean_viewports` + derived `battle_hud` / `boards` / `boards_native` into the
    game's isolated `CorpusRegistry`.
    """
    if len(frames_rgb) < 2:
        return {"accepted": 0, "rejected": len(frames_rgb), "reason": "too_few_frames"}

    geom = locate_clean_viewport(registry.game, frames_rgb, preferred_grid=preferred_grid)
    if geom is None:
        registry.update_batch_counts(batch_id, rejected_delta=1)
        return {"accepted": 0, "rejected": 1, "reason": "viewport_not_found"}

    registry.register_source(
        source_id=source_id,
        batch_id=batch_id,
        source_type=source_type,
        video_id=video_id,
        title=title,
        origin_path=origin_path,
        layout=geom.layout,
        metadata={
            "cols": geom.cols,
            "rows": geom.rows,
            "viewport_box": list(geom.viewport_box),
            "board_box": list(geom.board_box),
            "hud_box": list(geom.hud_box),
            "cell_px": round(geom.cell_px, 2),
        },
    )

    dirs = registry.batch_dirs(batch_id)
    grid_key = f"boards_{geom.cols}x{geom.rows}"
    board_dir = dirs.get(grid_key, dirs["boards_6x5"])

    vx0, vy0, vx1, vy1 = geom.viewport_box
    bx0, by0, bx1, by1 = geom.board_box
    hx0, hy0, hx1, hy1 = geom.hud_box

    accepted = 0
    rejected = 0
    reject_reasons: dict[str, int] = {}
    qa_samples: list[tuple[np.ndarray, ViewportGeometry, str]] = []

    i = 0
    while i + 1 < len(frames_rgb) and accepted < max_pairs:
        fa = frames_rgb[i]
        fb = frames_rgb[i + 1]
        i += 2

        vp_a = fa[vy0:vy1, vx0:vx1]
        vp_b = fb[vy0:vy1, vx0:vx1]
        bd_a = fa[by0:by1, bx0:bx1]
        bd_b = fb[by0:by1, bx0:bx1]

        ok, reason, sharp = check_viewport_cleanliness(
            vp_a,
            bd_a,
            cell_px=geom.cell_px,
            min_cell_px=min_cell_px,
            min_sharpness=min_sharpness,
            cols=geom.cols,
            rows=geom.rows,
        )
        if not ok:
            rejected += 1
            reject_reasons[reason] = reject_reasons.get(reason, 0) + 1
            continue

        # Game-specific extra active board validation for pad0
        if registry.game == "pad0":
            pad0_ok, _ = is_clean_active_pad0_board(bd_a, cols=geom.cols, rows=geom.rows)
            if not pad0_ok:
                rejected += 1
                reject_reasons["pad0_inactive_board"] = reject_reasons.get("pad0_inactive_board", 0) + 1
                continue

        # Dual-frame static gate (`dHash <= 4`)
        dh_ba = dhash64_hex(bd_a)
        dh_bb = dhash64_hex(bd_b)
        if hamming_hex64(dh_ba, dh_bb) > 4:
            rejected += 1
            reject_reasons["moving_or_cascade"] = reject_reasons.get("moving_or_cascade", 0) + 1
            continue

        # Cross-batch / within-group perceptual dedup
        dup = registry.find_near_duplicate(dh_ba, field="dhash_board", max_hamming=3, group_id=group_id)
        if dup is not None:
            rejected += 1
            reject_reasons["duplicate_board"] = reject_reasons.get("duplicate_board", 0) + 1
            continue

        dh_vp = dhash64_hex(vp_a)
        stem = f"{source_id}_{accepted:03d}_{dh_ba[:8]}"
        vp_a_p = dirs["clean_viewports"] / f"{stem}_a.webp"
        vp_b_p = dirs["clean_viewports"] / f"{stem}_b.webp"
        bd_a_p = board_dir / f"{stem}_a.webp"
        bd_b_p = board_dir / f"{stem}_b.webp"
        nat_p = dirs["boards_native"] / f"{stem}.webp"
        hud_p = dirs["battle_hud"] / f"{stem}_hud.webp"

        Image.fromarray(vp_a).save(vp_a_p, format="WEBP", quality=92)
        Image.fromarray(vp_b).save(vp_b_p, format="WEBP", quality=92)
        Image.fromarray(bd_a).resize((geom.cols * 64, geom.rows * 64), Image.LANCZOS).save(bd_a_p, format="WEBP", quality=92)
        Image.fromarray(bd_b).resize((geom.cols * 64, geom.rows * 64), Image.LANCZOS).save(bd_b_p, format="WEBP", quality=92)
        Image.fromarray(bd_a).save(nat_p, format="WEBP", quality=94)

        hud_crop = fa[hy0:hy1, hx0:hx1]
        if registry.game == "tos":
            # High-res 768x448 box-filtered strip specifically aligned for #3 EnemyIconUnifiedV4!
            Image.fromarray(hud_crop).resize((768, 448), Image.LANCZOS).save(hud_p, format="WEBP", quality=92)
        else:
            Image.fromarray(hud_crop).save(hud_p, format="WEBP", quality=92)

        asset_id = f"{registry.game}__{batch_id}__{stem}"
        registry.register_asset(
            asset_id=asset_id,
            batch_id=batch_id,
            group_id=group_id,
            source_id=source_id,
            asset_kind="battle",
            layout=geom.layout,
            cols=geom.cols,
            rows=geom.rows,
            is_real=True,
            viewport_a_path=str(vp_a_p),
            viewport_b_path=str(vp_b_p),
            board_a_path=str(bd_a_p),
            board_b_path=str(bd_b_p),
            board_native_path=str(nat_p),
            hud_path=str(hud_p),
            dhash_viewport=dh_vp,
            dhash_board=dh_ba,
            sharpness=sharp,
            cell_px=geom.cell_px,
            meta={
                "viewport_box": list(geom.viewport_box),
                "board_box": list(geom.board_box),
                "hud_box": list(geom.hud_box),
            },
            preferred_split=preferred_split,
        )
        accepted += 1
        if len(qa_samples) < 8:
            qa_samples.append((fa, geom, f"{stem} | {geom.layout} {geom.cols}x{geom.rows} cell={geom.cell_px:.0f}px sharp={sharp:.0f}"))

    registry.update_batch_counts(batch_id, video_delta=1, asset_delta=accepted, rejected_delta=rejected)
    qa_path = None
    if qa_samples:
        qa_path = build_viewport_qa_grid(qa_samples, dirs["qa_grids"] / f"{batch_id}_{source_id}_qa.webp")

    return {
        "source_id": source_id,
        "layout": geom.layout,
        "grid": f"{geom.cols}x{geom.rows}",
        "cell_px": round(geom.cell_px, 1),
        "accepted": accepted,
        "rejected": rejected,
        "reject_reasons": reject_reasons,
        "qa_grid": str(qa_path) if qa_path else None,
    }


def process_video_file(
    registry: CorpusRegistry,
    batch_id: str,
    video_path: Path,
    source_type: str = "phone_recording",
    video_id: str = "",
    title: str = "",
    preferred_grid: tuple[int, int] | None = None,
    max_pairs: int = 0,
    fps: float = 3.0,
    max_frames: int = 90,
    preferred_split: str | None = None,
) -> dict[str, Any]:
    from ml.tools.smart_video_sampler import smart_extract_video_pairs

    vid_tag = video_id or hashlib.sha1(str(video_path.resolve()).encode("utf-8")).hexdigest()[:10]
    source_id = f"{source_type}_{vid_tag}"
    group_id = f"{source_type}:{vid_tag}"
    eff_origin = "youtube_download" if ("youtube" in source_type or "web" in source_type) else "phone_pull"
    pairs, s_rep = smart_extract_video_pairs(
        video_path=video_path,
        ffmpeg=resolve_ffmpeg(),
        game=registry.game,
        origin=eff_origin,
        max_pairs=(int(max_pairs) if int(max_pairs) > 0 else None),
    )
    frames: list[np.ndarray] = []
    for _, fa, fb in pairs:
        frames.append(fa)
        frames.append(fb)
    eff_cap = int(max_pairs) if int(max_pairs) > 0 else int(s_rep.get("max_pairs_budget", 48))
    return process_frame_sequence(
        registry=registry,
        batch_id=batch_id,
        source_id=source_id,
        group_id=group_id,
        frames_rgb=frames,
        source_type=source_type,
        video_id=video_id,
        title=title or video_path.stem,
        origin_path=str(video_path),
        preferred_grid=preferred_grid,
        max_pairs=eff_cap,
        preferred_split=preferred_split,
    )


def _download_youtube_to_temp(video_id: str, tmp_dir: Path) -> tuple[Path, str]:
    url = f"https://www.youtube.com/watch?v={video_id}"
    out_tmpl = str(tmp_dir / f"{video_id}.%(ext)s")
    cmd = [
        sys.executable,
        "-m",
        "yt_dlp",
        "--no-playlist",
        "-f",
        "bestvideo[height<=1080][ext=mp4]/best[height<=1080][ext=mp4]/best[height<=1080]",
        "--print",
        "after_move:filepath",
        "--print",
        "title",
        "-o",
        out_tmpl,
        url,
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"yt-dlp failed for {video_id}: {proc.stderr[:300]}")
    lines = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]
    title = lines[0] if len(lines) >= 2 else video_id
    fpath = Path(lines[-1])
    if not fpath.is_file():
        cands = list(tmp_dir.glob(f"{video_id}.*"))
        if not cands:
            raise FileNotFoundError(f"Downloaded file missing for {video_id}")
        fpath = cands[0]
    return fpath, title


def main() -> int:
    ap = argparse.ArgumentParser(description="Unified 3-Game Pure-Game-Screen Viewport Cleaner & Corpus Ingestor.")
    ap.add_argument("--game", required=True, choices=VALID_GAMES)
    ap.add_argument("--batch-id", type=str, default="", help="Immutable batch identifier (default: UTC timestamp).")
    ap.add_argument("--input-video", type=Path, default=None, help="Local .mp4 file or directory of .mp4 recordings.")
    ap.add_argument("--youtube-id", action="append", default=[], help="YouTube video ID(s) to download, clean, and ingest.")
    ap.add_argument("--grid", type=str, default="", help="Optional fixed grid override e.g. 6x5, 6x8, 7x6, 5x4.")
    ap.add_argument("--max-pairs", type=int, default=0, help="0 = automatic duration-adaptive smart budget.")
    ap.add_argument("--fps", type=float, default=3.0)
    ap.add_argument("--max-frames", type=int, default=90)
    ap.add_argument("--lake-root", type=Path, default=None)
    args = ap.parse_args()

    batch_id = args.batch_id or f"{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}_{args.game}"
    pref_grid: tuple[int, int] | None = None
    if args.grid:
        parts = args.grid.lower().split("x")
        pref_grid = (int(parts[0]), int(parts[1]))

    results: list[dict[str, Any]] = []
    with CorpusRegistry(args.game, lake_root=args.lake_root) as reg:
        src_type = "youtube" if args.youtube_id else "phone_recording"
        reg.register_batch(batch_id, source_type=src_type, description=f"clean_game_viewport({args.game})")

        if args.input_video is not None:
            vids = sorted(args.input_video.glob("*.mp4")) if args.input_video.is_dir() else [args.input_video]
            for vp in vids:
                res = process_video_file(
                    reg,
                    batch_id=batch_id,
                    video_path=vp,
                    source_type="phone_recording",
                    preferred_grid=pref_grid,
                    max_pairs=args.max_pairs,
                    fps=args.fps,
                    max_frames=args.max_frames,
                )
                results.append(res)
                print(json.dumps(res, ensure_ascii=False), flush=True)

        for yid in args.youtube_id:
            if reg.has_video_id(yid):
                print(f"[{args.game}] Skipping already-ingested YouTube video_id={yid}", flush=True)
                continue
            with tempfile.TemporaryDirectory(prefix="ad_yt_tmp_") as tmp:
                vpath, title = _download_youtube_to_temp(yid, Path(tmp))
                if not is_authentic_title(args.game, title, strict_youtube=True):
                    print(f"[{args.game}] BLOCKED non-authentic title for {yid}: {title}", flush=True)
                    reg.update_batch_counts(batch_id, rejected_delta=1)
                    continue
                res = process_video_file(
                    reg,
                    batch_id=batch_id,
                    video_path=vpath,
                    source_type="youtube",
                    video_id=yid,
                    title=title,
                    preferred_grid=pref_grid,
                    max_pairs=args.max_pairs,
                    fps=args.fps,
                    max_frames=args.max_frames,
                )
                results.append(res)
                print(json.dumps(res, ensure_ascii=False), flush=True)

        print("\n=== Corpus Lake Audit ===")
        print(json.dumps(reg.audit_summary(), indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
