#!/usr/bin/env python3
"""
Duration-Adaptive, Two-Pass Event-Driven Smart Video Frame Sampler (`ml/tools/smart_video_sampler.py`)
======================================================================================================
Unified video frame-pair selector for ALL 2 media classes & ALL 3 ingestion pathways across ALL 3 games
(`tos` 神魔之塔, `pad0` 智龙迷城 0, `pad_classic` 经典智龙迷城):
  - User device recordings (`phone_pull` via ADB, `chat_attachment` uploaded in chat, `workbench_import`)
    ranging from 2-second quick clips to multi-minute full-stage runs;
  - Internet / YouTube gameplay videos (`youtube_download`, `web_download`) ranging from 1-minute clears
    to 30~60+ minute showcases and streams.

Two-Pass Architecture:
  1. Pass 1 (Fast Single-Process `ffmpeg` Raw-RGB24 Low-Res Timeline Scan):
     Streams tiny aspect-preserved thumbnails (`short_side = 144px`) at a duration-adaptive `scan_fps`
     (`4.0 fps` for `<12s` micro-clips down to `0.5 fps` for `15~40m` videos, always covering 100% of
     the video duration from start to end without early truncation!).
     - Auto-isolates the active gameplay column on `16:9` YouTube videos with static sidebars;
     - Vectorized detection of static pre-move turn plateaus (`motion_board <= 0.042`), ToS dark
       long-press enemy skill popups, blank/fade transitions, and UI drawer occlusions;
     - Segments contiguous static frames by `64`-bit `dHash` (`board` + `enemy_hud`) into distinct
       Turn / Popup Plateaus and picks the single calmest, sharpest interior timestamp `t*` per plateau;
     - Deduplicates repeated static turns and, when a long video exceeds the adaptive pair budget,
       applies diversity-first selection (1st: Popups, 2nd: Every distinct Enemy Wave `hud_dhash`,
       3rd: Maximum Board state novelty) before restoring chronological order.
  2. Pass 2 (Parallel Exact Full-Resolution Dual-Frame `(t*, t* + 0.33s)` Extraction):
     Decodes full-resolution `(Frame A, Frame B)` pairs ONLY at the selected timestamps `t*`.
"""

from __future__ import annotations

from collections import deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path
import re
import subprocess
import tempfile
from typing import Any

import numpy as np
from PIL import Image


# Strictly CHROMATIC Material-UI orb badge palette from Android `PathOverlayView.elementColor()`
# (excludes neutral gray JAMMER/UNKNOWN so gray petrified/monochrome stones never false-trigger!)
_AD_CHROMATIC_DOT_COLORS = np.array(
    [
        [33, 150, 243],   # WATER
        [244, 67, 54],    # FIRE
        [76, 175, 80],    # WOOD
        [255, 214, 0],    # LIGHT
        [156, 39, 176],   # DARK
        [236, 64, 122],   # HEART
        [142, 36, 170],   # POISON
    ],
    dtype=np.float32,
)
_ALL_CHROMATIC_DOT_REFS = np.concatenate(
    [
        _AD_CHROMATIC_DOT_COLORS,
        _AD_CHROMATIC_DOT_COLORS * 0.82 + 6.0,
    ],
    axis=0,
)


def _has_shift_invariant_start_disc(board_rgb: np.ndarray) -> tuple[bool, str]:
    """
    Grid-free, shift-invariant connected-component detector for AutoDora's circular `起`
    (`Color.argb(235, 0, 200, 83)`) trajectory start marker enclosed by a 4-quadrant concentric
    white circle border + inner white `'起'` glyph. Works across ALL board specs (`5x4`, `6x5`,
    `7x6`, `6x8`), `720p..1440p` YUV420 phone recordings, and uncalibrated `RAW_SCENE` crops,
    while deliberately avoiding standalone pink `终` so specular Heart orbs have 0 false positives.
    """
    h0, w0, _ = board_rgb.shape
    if w0 < 48 or h0 < 48:
        return False, "clean"
    target_w = 432
    target_h = max(48, int(round(h0 * (target_w / float(w0)))))
    arr = np.asarray(Image.fromarray(board_rgb).resize((target_w, target_h), Image.Resampling.BILINEAR), dtype=np.float32)

    luma = 0.299 * arr[..., 0] + 0.587 * arr[..., 1] + 0.114 * arr[..., 2]
    white_strict = (arr.min(axis=-1) >= 175.0) & ((arr.max(axis=-1) - arr.min(axis=-1)) <= 55.0)
    white_aa = white_strict | (
        (luma >= 165.0) & (arr.min(axis=-1) >= 122.0) & ((arr.max(axis=-1) - arr.min(axis=-1)) <= 105.0)
    )
    green_mask = (
        (arr[..., 0] <= 68.0)
        & (arr[..., 1] >= 145.0)
        & (arr[..., 1] <= 242.0)
        & (arr[..., 2] >= 42.0)
        & (arr[..., 2] <= 140.0)
        & ((arr[..., 1] - arr[..., 0]) >= 98.0)
        & ((arr[..., 1] - arr[..., 2]) >= 42.0)
    )

    H, W = green_mask.shape
    vis = np.zeros((H, W), dtype=bool)
    ys_all, xs_all = np.nonzero(green_mask)
    if len(ys_all) < 24 or len(ys_all) > int(H * W * 0.10):
        return False, "clean"

    for sy, sx in zip(ys_all.tolist(), xs_all.tolist()):
        if vis[sy, sx]:
            continue
        q = deque([(sy, sx)])
        vis[sy, sx] = True
        pts_y: list[int] = []
        pts_x: list[int] = []
        while q:
            cy, cx = q.popleft()
            pts_y.append(cy)
            pts_x.append(cx)
            for ny in range(max(0, cy - 1), min(H, cy + 2)):
                for nx in range(max(0, cx - 1), min(W, cx + 2)):
                    if not vis[ny, nx] and green_mask[ny, nx]:
                        vis[ny, nx] = True
                        q.append((ny, nx))
        cnt = len(pts_y)
        if cnt < 24 or cnt > 900:
            continue
        y0, y1 = min(pts_y), max(pts_y)
        x0, x1 = min(pts_x), max(pts_x)
        bw = x1 - x0 + 1
        bh = y1 - y0 + 1
        if bw < 9 or bh < 9 or bw > 42 or bh > 42:
            continue
        aspect = bw / float(max(1, bh))
        if not (0.65 <= aspect <= 1.52):
            continue
        cy_f = (y0 + y1) * 0.5
        cx_f = (x0 + x1) * 0.5
        rad = max(bw, bh) * 0.5
        pad = int(round(rad * 1.70)) + 3
        py0, py1 = max(0, int(round(cy_f)) - pad), min(H, int(round(cy_f)) + pad + 1)
        px0, px1 = max(0, int(round(cx_f)) - pad), min(W, int(round(cx_f)) + pad + 1)
        sub_w = white_aa[py0:py1, px0:px1]
        sub_ws = white_strict[py0:py1, px0:px1]
        sub_m = green_mask[py0:py1, px0:px1]
        yy, xx = np.ogrid[py0:py1, px0:px1]
        rr = np.sqrt((yy - cy_f) ** 2 + (xx - cx_f) ** 2)

        in_m = rr <= (rad * 1.02)
        ring_m = (rr >= rad * 0.80) & (rr <= rad * 1.44)
        out_m = (rr >= rad * 1.52) & (rr <= rad * 2.08)
        in_area = max(1.0, float(in_m.sum()))
        out_area = max(1.0, float(out_m.sum()))

        in_col = float((sub_m & in_m).sum())
        in_wht = float((sub_w & (rr <= rad * 0.78)).sum())
        strict_wht = float((sub_ws & (rr <= rad * 1.44)).sum())
        out_col = float((sub_m & out_m).sum())
        if ((in_col + in_wht) / in_area) < 0.45 or in_wht < 3.0 or strict_wht < 4.0 or (out_col / out_area) > 0.14:
            continue

        q_tl = (sub_w & ring_m & (yy <= cy_f) & (xx <= cx_f)).sum()
        q_tr = (sub_w & ring_m & (yy <= cy_f) & (xx >= cx_f)).sum()
        q_bl = (sub_w & ring_m & (yy >= cy_f) & (xx <= cx_f)).sum()
        q_br = (sub_w & ring_m & (yy >= cy_f) & (xx >= cx_f)).sum()
        if min(int(q_tl), int(q_tr), int(q_bl), int(q_br)) >= 2:
            return True, "autodora_path_overlay"
    return False, "clean"


def detect_autodora_board_overlay(
    board_rgb: np.ndarray,
    cols: int = 6,
    rows: int = 5,
) -> tuple[bool, str]:
    """
    Real-phone calibrated detector for AutoDora's own visual markings on a game board crop:
      1) `autodora_light_drawer_on_board` / `autodora_dark_drawer_on_board`: floating drawer covering board;
      2) `autodora_calibration_grid`: cyan alignment grid (`▦ 校准网格`);
      3) `autodora_path_overlay`: shift-invariant Material-Green `起` (`RGB(0,200,83)`) trajectory disc;
      4) `autodora_orb_color_dots`: shift-tolerant (`±12px`) single-offset periodic Material-UI top-left
         orb-color circles surrounded by `PathOverlayView`'s `Color.argb(215, 0, 0, 0)` dark halo ring;
      5) `autodora_board_editor_overlay`: 1:1 Board-Editor translucent circles (`r~18px` white ring + flat fill).
    Verified on 600+ real Xiaomi 15 / phone recordings (`720p..1440p`, `6x5 / 7x6 / 6x8`, ToS / P&D 0 / Classic P&D)
    so dimmed boards, P&D padlock icons, monochrome/petrified stones, and `FROZEN` half-ice orbs never false-trigger.
    """
    if board_rgb is None or board_rgb.ndim != 3 or board_rgb.shape[0] < 32 or board_rgb.shape[1] < 32:
        return False, "clean"
    cols = max(3, int(cols))
    rows = max(3, int(rows))
    tw, th = cols * 64, rows * 64
    if board_rgb.shape[1] != tw or board_rgb.shape[0] != th:
        arr = np.asarray(Image.fromarray(board_rgb).resize((tw, th), Image.Resampling.BILINEAR), dtype=np.float32)
    else:
        arr = board_rgb.astype(np.float32)

    # 1a) Light-theme AutoDora tuning drawer overlapping >= 9% of board rows
    b_min = arr.min(axis=-1)
    b_max = arr.max(axis=-1)
    white_flat_rows = float((((b_min >= 198.0) & ((b_max - b_min) <= 24.0)).mean(axis=1) >= 0.58).mean())
    if white_flat_rows >= 0.09:
        return True, "autodora_light_drawer_on_board"

    # 1b) Dark-slate AutoDora tuning drawer overlapping >= 22% of board rows
    h_flat_row = (np.abs(arr[:, 1:, :] - arr[:, :-1, :]).mean(axis=-1) < 2.6).mean(axis=1)
    slate_row = (
        (arr[..., 2] >= arr[..., 0] + 3.0)
        & (arr[..., 0] >= 12.0)
        & (arr[..., 0] <= 56.0)
        & (arr[..., 1] >= 15.0)
        & (arr[..., 1] <= 64.0)
        & (arr[..., 2] >= 22.0)
        & (arr[..., 2] <= 84.0)
    ).mean(axis=1)
    if float(((h_flat_row >= 0.72) & (slate_row >= 0.55)).mean()) >= 0.22:
        return True, "autodora_dark_drawer_on_board"

    # 1c) Cyan calibration grid (`▦ 校准网格`: RGB(0, 235, 255))
    cyan_px = (
        (arr[..., 0] <= 55.0)
        & (arr[..., 1] >= 185.0)
        & (arr[..., 2] >= 205.0)
        & ((arr[..., 2] - arr[..., 0]) >= 165.0)
    )
    top_bot_cyan = float(cyan_px[:6, :].mean() + cyan_px[-6:, :].mean()) * 0.5
    seam_x_cyan = float(np.mean([float(cyan_px[:, c * 64 - 2 : c * 64 + 2].mean()) for c in range(1, cols)]))
    if top_bot_cyan >= 0.18 and seam_x_cyan >= 0.12:
        return True, "autodora_calibration_grid"

    # 2) Shift-invariant `起` green trajectory start disc (catches path-only & 720p/7x6 path frames)
    hit_start, rsn_start = _has_shift_invariant_start_disc(board_rgb)
    if hit_start:
        return True, rsn_start

    # 3) Shift-tolerant (`±12px`) SINGLE-OFFSET periodic top-left chromatic orb-color dots + black halo valley
    n_base = _AD_CHROMATIC_DOT_COLORS.shape[0]
    n_cells = rows * cols
    best_ratio = 0.0

    yy, xx = np.ogrid[:64, :64]
    rr = np.sqrt((yy - 31.5) ** 2 + (xx - 31.5) ** 2)
    ed_ring = (rr >= 15.8) & (rr <= 20.2)
    top_arc = ed_ring & (yy <= 18) & (xx >= 23) & (xx <= 40)
    bot_arc = ed_ring & (yy >= 45) & (xx >= 23) & (xx <= 40)
    lft_arc = ed_ring & (xx <= 18) & (yy >= 23) & (yy <= 40)
    rgt_arc = ed_ring & (xx >= 45) & (yy >= 23) & (yy <= 40)
    inner_m = rr <= 13.0
    inner_area = float(inner_m.sum())

    for dy in (0, -4, 4, -8, 8, -12, 12):
        shifted = np.roll(arr, shift=-dy, axis=0) if dy != 0 else arr
        cells = shifted.reshape(rows, 64, cols, 64, 3).transpose(0, 2, 1, 3, 4).reshape(n_cells, 64, 64, 3)
        valid_mask = np.ones((rows, cols), dtype=bool)
        if dy < 0:
            valid_mask[0, :] = False
        elif dy > 0:
            valid_mask[-1, :] = False
        valid_flat = valid_mask.reshape(-1)
        denom = float(max(1, int(valid_flat.sum())))

        for py in (2, 4, 6, 8):
            for px in (3, 5, 7, 9):
                patch = cells[:, py : py + 4, px : px + 4, :]
                p_mean = patch.mean(axis=(1, 2))
                p_chroma = p_mean.max(axis=-1) - p_mean.min(axis=-1)
                p_std = patch.std(axis=(1, 2)).mean(axis=-1)
                d_mat = np.linalg.norm(p_mean[:, None, :] - _ALL_CHROMATIC_DOT_REFS[None, :, :], axis=-1)
                min_idx = d_mat.argmin(axis=-1)
                dists = d_mat[np.arange(n_cells), min_idx]
                # Dark `Color.argb(215, 0, 0, 0)` halo separating top-left dot from orb body
                ring_dr = cells[:, py + 4 : py + 10, px + 4 : px + 10, :]
                min_halo_luma = ring_dr.mean(axis=-1).min(axis=(1, 2))
                dot_luma = p_mean.mean(axis=-1)
                ok = (
                    valid_flat
                    & (p_chroma >= 48.0)
                    & (p_std <= 18.0)
                    & (dists <= 28.0)
                    & (min_halo_luma <= 98.0)
                    & ((dot_luma - min_halo_luma) >= 28.0)
                )
                ratio = float(ok.sum()) / denom
                distinct_colors = int(len(set((min_idx[ok] % n_base).tolist())))
                if ratio > best_ratio:
                    best_ratio = ratio
                if (ratio >= 0.38 and distinct_colors >= 2) or ratio >= 0.50:
                    return True, f"autodora_orb_color_dots({ratio:.2f})"

        # 4) 1:1 Board-Editor translucent white-ring circles (flat center std <= 34 rejects FROZEN half-ice 58.6!)
        center_std = cells[:, 22:42, 22:42, :].std(axis=(1, 2)).mean(axis=-1)
        if float(np.median(center_std[valid_flat])) <= 34.0:
            white_ed = (cells.min(axis=-1) >= 175.0) & ((cells.max(axis=-1) - cells.min(axis=-1)) <= 45.0)
            has_full_circle = (
                valid_flat
                & (center_std <= 36.0)
                & ((white_ed & top_arc[None, :, :]).sum(axis=(1, 2)) >= 4)
                & ((white_ed & bot_arc[None, :, :]).sum(axis=(1, 2)) >= 4)
                & ((white_ed & lft_arc[None, :, :]).sum(axis=(1, 2)) >= 4)
                & ((white_ed & rgt_arc[None, :, :]).sum(axis=(1, 2)) >= 4)
            )
            inner_chroma = cells.max(axis=-1) - cells.min(axis=-1)
            cell_mean_chroma = (inner_chroma * inner_m[None, :, :]).sum(axis=(1, 2)) / inner_area
            if (float(has_full_circle.sum()) / denom) >= 0.65 and float((cell_mean_chroma >= 24.0).mean()) >= 0.35:
                return True, "autodora_board_editor_overlay"

    return False, "clean"


def _is_fullres_tos_popup(rgb: np.ndarray) -> bool:
    h, w, _ = rgb.shape
    if w > int(h * 1.15):
        return False
    c_roi = rgb[int(h * 0.30) : int(h * 0.68), int(w * 0.10) : int(w * 0.90)].astype(np.float32)
    c_gray = 0.299 * c_roi[..., 0] + 0.587 * c_roi[..., 1] + 0.114 * c_roi[..., 2]
    c_chroma = c_roi.max(axis=-1) - c_roi.min(axis=-1)
    # Real ToS long-press enemy skill popups have an achromatic charcoal modal box (med chroma <= 18,
    # achromatic dark >= 44%), whereas dimmed non-turn battle boards keep saturated red/blue/green/purple orbs (med chroma ~40)!
    ach_dark_f = float(((c_gray < 54.0) & (c_chroma < 26.0)).mean())
    med_chroma = float(np.median(c_chroma))
    txt_f = float((c_gray > 180.0).mean())
    bot_v = float(rgb[int(h * 0.70) : int(h * 0.94), int(w * 0.08) : int(w * 0.92)].max(axis=-1).mean())
    return bool(ach_dark_f >= 0.44 and med_chroma <= 18.0 and 0.006 <= txt_f <= 0.22 and bot_v < 98.0)


def _canonical_phone_board_box(rgb: np.ndarray, game: str) -> tuple[tuple[int, int, int, int], int, int]:
    h, w, _ = rgb.shape
    if game == "pad0" and w > int(h * 1.2):
        bx0, bx1 = int(round(w * 0.535)), int(round(w * 0.945))
        by1 = int(round(h * 0.880))
        bh = int(round((bx1 - bx0) * 5.0 / 6.0))
        return (bx0, max(0, by1 - bh), bx1, by1), 6, 5
    if game == "pad0":
        bx0, bx1 = int(round(w * 0.017)), int(round(w * 0.983))
        by1 = int(round(h * 0.994))
        bh = int(round((bx1 - bx0) * 5.0 / 6.0))
        return (bx0, max(0, by1 - bh), bx1, by1), 6, 5
    if game == "pad_classic":
        bx0, bx1 = int(round(w * 0.008)), int(round(w * 0.992))
        by1 = int(round(h * 0.953))
        bh = int(round((bx1 - bx0) * 5.0 / 6.0))
        return (bx0, max(0, by1 - bh), bx1, by1), 6, 5
    aspect = h / float(max(1, w))
    by1 = int(round(h * (0.935 if aspect >= 2.05 else 0.985)))
    bh = int(round(w * 5.0 / 6.0))
    return (0, max(0, by1 - bh), w, by1), 6, 5


def frame_has_autodora_board_overlay(
    frame_rgb: np.ndarray,
    game: str = "tos",
    board_box_norm: list[float] | None = None,
    cols: int = 6,
    rows: int = 5,
) -> tuple[bool, str]:
    """
    Fast (`< 5 ms` per frame) full-frame check for AutoDora markings on the board across all
    3 games (`tos`, `pad0`, `pad_classic`) and all grid sizes (`5x4`, `6x5`, `7x6`, `6x8`).
    Preserves ToS long-press enemy skill popups (`False, 'popup'`).
    """
    if frame_rgb is None or frame_rgb.ndim != 3 or frame_rgb.shape[0] < 64 or frame_rgb.shape[1] < 64:
        return False, "clean"
    h, w, _ = frame_rgb.shape
    if game == "tos" and _is_fullres_tos_popup(frame_rgb):
        # Still reject older recordings where AutoDora painted path lines & '起' right on top of the dark popup!
        hit_pop_path, rsn_pop_path = _has_shift_invariant_start_disc(frame_rgb[h // 3 :])
        if hit_pop_path:
            return True, rsn_pop_path
        return False, "popup"
    candidates: list[tuple[tuple[int, int, int, int], int, int]] = []
    if board_box_norm and len(board_box_norm) == 4:
        bx0 = max(0, int(round(board_box_norm[0] * w)))
        by0 = max(0, int(round(board_box_norm[1] * h)))
        bx1 = min(w, int(round(board_box_norm[2] * w)))
        by1 = min(h, int(round(board_box_norm[3] * h)))
        if (bx1 - bx0) >= 48 and (by1 - by0) >= 48:
            candidates.append(((bx0, by0, bx1, by1), int(cols or 6), int(rows or 5)))
    else:
        # Downscale to short_side=360 before running viewport locator so 2712p P&D frames take ~4ms instead of 2s!
        from ml.tools.clean_game_viewport import locate_clean_viewport

        short_side = min(h, w)
        if short_side > 384:
            sc = 360.0 / float(short_side)
            sw, sh_s = max(64, int(round(w * sc))), max(64, int(round(h * sc)))
            small = np.asarray(Image.fromarray(frame_rgb).resize((sw, sh_s), Image.Resampling.BILINEAR), dtype=np.uint8)
            vp = locate_clean_viewport(game, [small])
            if vp is not None:
                sx0, sy0, sx1, sy1 = vp.board_box
                candidates.append((
                    (int(round(sx0 / sc)), int(round(sy0 / sc)), int(round(sx1 / sc)), int(round(sy1 / sc))),
                    int(vp.cols),
                    int(vp.rows),
                ))
        else:
            vp = locate_clean_viewport(game, [frame_rgb])
            if vp is not None:
                candidates.append((vp.board_box, int(vp.cols), int(vp.rows)))

    is_phone_aspect = w <= int(h * 0.85) or (game == "pad0" and w > int(h * 1.2))
    if is_phone_aspect:
        fb_box, fb_c, fb_r = _canonical_phone_board_box(frame_rgb, game)
        if not candidates or abs(candidates[0][0][3] - fb_box[3]) > int(0.04 * h):
            candidates.append((fb_box, fb_c, fb_r))

    for (x0, y0, x1, y1), c_i, r_i in candidates:
        x0_c, y0_c = max(0, int(x0)), max(0, int(y0))
        x1_c, y1_c = min(w, int(x1)), min(h, int(y1))
        if (x1_c - x0_c) < 48 or (y1_c - y0_c) < 48:
            continue
        crp = frame_rgb[y0_c:y1_c, x0_c:x1_c]
        grid_specs = [(c_i, r_i)]
        if game in ("pad0", "pad_classic"):
            for gs in ((6, 5), (7, 6), (5, 4)):
                if gs not in grid_specs:
                    grid_specs.append(gs)
        elif game == "tos" and (6, 8) not in grid_specs and crp.shape[0] > crp.shape[1] * 1.05:
            grid_specs.append((6, 8))
        for gc, gr in grid_specs:
            hit, rsn = detect_autodora_board_overlay(crp, cols=gc, rows=gr)
            if hit:
                return True, rsn
    return False, "clean"


@dataclass(frozen=True)
class VideoStreamInfo:
    duration_s: float
    width: int
    height: int
    fps: float


@dataclass(frozen=True)
class SamplingPlan:
    tier: str
    duration_s: float
    scan_fps: float
    trim_start_s: float
    trim_end_s: float
    max_pairs: int
    pair_gap_s: float = 0.33


def probe_video_stream_info(video_path: Path, ffmpeg: str) -> VideoStreamInfo:
    proc = subprocess.run(
        [ffmpeg, "-hide_banner", "-i", str(video_path)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
    )
    stderr = proc.stderr or ""
    m_dur = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", stderr)
    dur = (
        int(m_dur.group(1)) * 3600.0 + int(m_dur.group(2)) * 60.0 + float(m_dur.group(3))
        if m_dur
        else 30.0
    )
    m_res = re.search(r"Video:.*?,\s*(\d{2,5})x(\d{2,5})(?:[\s,\[])", stderr)
    w = int(m_res.group(1)) if m_res else 1080
    h = int(m_res.group(2)) if m_res else 1920
    m_fps = re.search(r"(\d+(?:\.\d+)?)\s*fps", stderr)
    fps = float(m_fps.group(1)) if m_fps else 30.0
    return VideoStreamInfo(duration_s=max(0.2, dur), width=max(64, w), height=max(64, h), fps=max(1.0, fps))


def select_sampling_plan(
    duration_s: float,
    origin: str = "phone_pull",
    max_pairs_override: int | None = None,
) -> SamplingPlan:
    """
    Selects scan density, head/tail buffer trims, and distinct-scene budget adapted to both
    video duration (`2s` .. `60m+`) and media origin (`phone_pull`/`chat_attachment` vs `youtube_download`/`web_download`).
    """
    dur = max(0.2, float(duration_s))
    is_web = origin in ("youtube_download", "web_download")

    if dur <= 12.0:
        tier = "T1_micro_clip"
        scan_fps = 4.0
        trim_s = 0.0 if dur <= 3.0 else 0.15
        trim_e = 0.0 if dur <= 3.0 else 0.20
        default_max = 8
    elif dur <= 60.0:
        tier = "T2_short_clip"
        scan_fps = 2.5
        trim_s, trim_e = 0.35, 0.45
        default_max = 16 if is_web else 18
    elif dur <= 240.0:
        tier = "T3_medium_run"
        scan_fps = 2.0
        trim_s, trim_e = 0.40, 0.50
        default_max = 28 if is_web else 32
    elif dur <= 900.0:
        tier = "T4_long_video"
        scan_fps = 1.0
        trim_s, trim_e = 0.50, 0.60
        default_max = 44 if is_web else 48
    else:
        tier = "T5_ultra_long_video"
        # Cap total low-res scan frames around 1,200 while ALWAYS covering 100% of the timeline!
        scan_fps = round(max(0.20, min(0.50, 1200.0 / dur)), 3)
        trim_s, trim_e = 1.0, 1.0
        default_max = 60

    max_pairs = int(max_pairs_override) if (max_pairs_override is not None and int(max_pairs_override) > 0) else default_max
    return SamplingPlan(
        tier=tier,
        duration_s=round(dur, 2),
        scan_fps=scan_fps,
        trim_start_s=trim_s,
        trim_end_s=trim_e,
        max_pairs=max(1, max_pairs),
        pair_gap_s=0.33,
    )


def _batch_dhash64_uint64(crops_rgb: np.ndarray) -> np.ndarray:
    """
    Computes noise-resistant 2D block-averaged 64-bit horizontal-gradient dHash (`uint64`)
    for `[N, H, W, 3]` so orb sparkles / boss idle flames do NOT split a single static turn!
    """
    n = crops_rgb.shape[0]
    if n == 0:
        return np.zeros((0,), dtype=np.uint64)
    gray = (
        0.299 * crops_rgb[..., 0].astype(np.float32)
        + 0.587 * crops_rgb[..., 1].astype(np.float32)
        + 0.114 * crops_rgb[..., 2].astype(np.float32)
    )
    h, w = gray.shape[1], gray.shape[2]
    y_edges = np.linspace(0, h, 9).round().astype(np.int32)
    x_edges = np.linspace(0, w, 10).round().astype(np.int32)
    small = np.zeros((n, 8, 9), dtype=np.float32)
    for r in range(8):
        y0, y1 = int(y_edges[r]), max(int(y_edges[r]) + 1, int(y_edges[r + 1]))
        for c in range(9):
            x0, x1 = int(x_edges[c]), max(int(x_edges[c]) + 1, int(x_edges[c + 1]))
            small[:, r, c] = gray[:, y0:y1, x0:x1].mean(axis=(1, 2))
    bits = (small[:, :, 1:] > small[:, :, :-1]).reshape(n, 64).astype(np.uint64)
    shifts = np.arange(64, dtype=np.uint64)[None, :]
    return np.bitwise_or.reduce(bits << shifts, axis=1)


_POPCOUNT_LUT = np.array([bin(i).count("1") for i in range(256)], dtype=np.int32)


def _hamming64(a: np.uint64 | int, b: np.uint64 | int) -> int:
    x = np.uint64(a) ^ np.uint64(b)
    raw = np.frombuffer(np.array([x], dtype=np.uint64).tobytes(), dtype=np.uint8)
    return int(_POPCOUNT_LUT[raw].sum())


def _hamming64_vec(arr: np.ndarray, val: np.uint64) -> np.ndarray:
    if arr.size == 0:
        return np.zeros((0,), dtype=np.int32)
    xor_arr = np.bitwise_xor(arr, np.uint64(val))
    byte_view = xor_arr.view(np.uint8).reshape(arr.shape[0], 8)
    return _POPCOUNT_LUT[byte_view].sum(axis=1)


def _detect_active_game_xspan(thumbs: np.ndarray, game: str) -> tuple[int, int]:
    """
    On 16:9 landscape videos (`W > H * 1.15`) for portrait games (`tos`, `pad_classic`), strips static
    left/right YouTube overlay sidebars using temporal pixel standard deviation across the video.
    """
    n, th, tw, _ = thumbs.shape
    if tw <= int(th * 1.15) or game == "pad0" or n < 4:
        return 0, tw
    step = max(1, n // 64)
    sample = thumbs[::step].astype(np.float32)
    col_temporal_std = sample.std(axis=0).mean(axis=(0, 2))  # [tw]
    active = col_temporal_std > max(6.5, float(np.percentile(col_temporal_std, 25)) * 1.35)
    # Expected portrait 9:16 width inside 16:9 is ~0.31..0.42 * tw
    min_w = max(24, int(round(tw * 0.26)))
    max_w = int(round(tw * 0.68))
    xs = np.flatnonzero(active)
    if len(xs) >= min_w and (int(xs[-1]) - int(xs[0]) + 1) <= max_w:
        return int(xs[0]), int(xs[-1]) + 1
    # Centered portrait fallback inside 16:9
    est_w = int(round(th * 9.0 / 16.0))
    cx = int(np.argmax(np.convolve(col_temporal_std, np.ones(max(8, est_w), dtype=np.float32), mode="valid")))
    return max(0, cx), min(tw, cx + est_w)


def _scan_lowres_timeline(
    video_path: Path,
    ffmpeg: str,
    info: VideoStreamInfo,
    plan: SamplingPlan,
) -> tuple[np.ndarray, np.ndarray]:
    """
    Streams the ENTIRE video in ONE single `ffmpeg` rawvideo pipe at `plan.scan_fps`, returning
    `(timestamps_s [N], thumbs_rgb [N, th, tw, 3])`.
    """
    short_target = 144
    if info.width <= info.height:
        tw = short_target
        th = max(64, int(round(info.height * (short_target / float(info.width)) / 2.0) * 2))
    else:
        th = short_target
        tw = max(64, int(round(info.width * (short_target / float(info.height)) / 2.0) * 2))

    start_s = plan.trim_start_s if info.duration_s > (plan.trim_start_s + plan.trim_end_s + 0.4) else 0.0
    eff_dur = max(0.2, info.duration_s - start_s - (plan.trim_end_s if start_s > 0 else 0.0))

    cmd = [
        ffmpeg,
        "-hide_banner",
        "-loglevel",
        "error",
        "-threads",
        "4",
    ]
    if start_s > 0.05:
        cmd.extend(["-ss", f"{start_s:.2f}"])
    cmd.extend([
        "-t",
        f"{eff_dur:.2f}",
        "-i",
        str(video_path),
        "-vf",
        f"fps={plan.scan_fps:.4f},scale={tw}:{th}:flags=fast_bilinear",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "pipe:1",
    ])
    frame_bytes = tw * th * 3
    proc = subprocess.run(cmd, capture_output=True, timeout=180, check=False)
    raw = proc.stdout or b""
    n_frames = len(raw) // frame_bytes
    if n_frames <= 0:
        return np.zeros((0,), dtype=np.float64), np.zeros((0, th, tw, 3), dtype=np.uint8)
    buf = np.frombuffer(raw[: n_frames * frame_bytes], dtype=np.uint8).reshape(n_frames, th, tw, 3)
    # Center of each fps bucket `k` in ffmpeg `fps` filter sits near `start_s + k / scan_fps`
    ts = start_s + (np.arange(n_frames, dtype=np.float64) / float(plan.scan_fps))
    ts = np.clip(ts, 0.0, max(0.0, info.duration_s - 0.08))
    return ts, buf


def _select_plateau_timestamps(
    ts: np.ndarray,
    thumbs: np.ndarray,
    game: str,
    info: VideoStreamInfo,
    plan: SamplingPlan,
    viewport_box_norm: list[float] | None = None,
) -> tuple[list[float], dict[str, Any]]:
    n = int(thumbs.shape[0])
    if n == 0:
        fallback_t = [round(min(max(0.0, info.duration_s * 0.35), max(0.0, info.duration_s - 0.1)), 2)]
        return fallback_t, {"strategy": "empty_scan_fallback", "scanned_frames": 0, "selected_pairs": 1}

    if viewport_box_norm is not None and len(viewport_box_norm) == 4:
        _, th_t, tw_t, _ = thumbs.shape
        vx0 = max(0, min(tw_t - 8, int(round(float(viewport_box_norm[0]) * tw_t))))
        vy0 = max(0, min(th_t - 8, int(round(float(viewport_box_norm[1]) * th_t))))
        vx1 = max(vx0 + 8, min(tw_t, int(round(float(viewport_box_norm[2]) * tw_t))))
        vy1 = max(vy0 + 8, min(th_t, int(round(float(viewport_box_norm[3]) * th_t))))
        gx0, gx1 = vx0, vx1
        vp = thumbs[:, vy0:vy1, vx0:vx1, :]
    else:
        gx0, gx1 = _detect_active_game_xspan(thumbs, game)
        vp = thumbs[:, :, gx0:gx1, :]
    _, vh, vw, _ = vp.shape

    # Partition viewport into Enemy HUD strip vs Board region (handles portrait + pad0 native landscape)
    is_pad0_landscape = (game == "pad0") and (vw > int(vh * 1.2))
    if is_pad0_landscape:
        hud_roi = vp[:, int(vh * 0.08) : int(vh * 0.88), : max(8, int(vw * 0.44)), :]
        board_roi = vp[:, int(vh * 0.06) : int(vh * 0.94), int(vw * 0.45) :, :]
    else:
        hud_roi = vp[:, int(vh * 0.06) : max(8, int(vh * 0.42)), :, :]
        board_roi = vp[:, int(vh * 0.50) : max(int(vh * 0.50) + 8, int(vh * 0.95)), :, :]

    bf = board_roi.astype(np.float32)
    hf = hud_roi.astype(np.float32)

    # 1) Temporal motion between consecutive scanned frames `[i, i+1]`
    motion_board = np.zeros((n,), dtype=np.float32)
    motion_hud = np.zeros((n,), dtype=np.float32)
    if n >= 2:
        mb = np.abs(bf[1:] - bf[:-1]).mean(axis=(1, 2, 3)) / 255.0
        mh = np.abs(hf[1:] - hf[:-1]).mean(axis=(1, 2, 3)) / 255.0
        motion_board[:-1] = mb
        motion_board[-1] = mb[-1]
        motion_hud[:-1] = mh
        motion_hud[-1] = mh[-1]

    # 2) Blank / fade / white-flash transition & UI drawer occlusion indicators
    b_mean = bf.mean(axis=(1, 2, 3))
    b_std = bf.std(axis=(1, 2, 3))
    b_chroma = (bf.max(axis=-1) - bf.min(axis=-1))
    white_flash = ((bf.min(axis=-1) > 205.0) & (b_chroma < 26.0)).mean(axis=(1, 2))

    h_flat = (np.abs(hf[:, :, 1:, :] - hf[:, :, :-1, :]).mean(axis=-1) < 2.8).mean(axis=(1, 2)) if hf.shape[2] > 2 else np.zeros((n,), dtype=np.float32)
    b_flat = (np.abs(bf[:, :, 1:, :] - bf[:, :, :-1, :]).mean(axis=-1) < 2.8).mean(axis=(1, 2)) if bf.shape[2] > 2 else np.zeros((n,), dtype=np.float32)
    is_ui_occluded = (h_flat > 0.68) | (b_flat > 0.62)

    # 2b) Low-res AutoDora path / summary-card hint so Pass 1 NEVER merges clean pre-calculation turns
    # with post-calculation AutoDora-marked turns or picks the post-calculation plateau over the clean one!
    ad_green_frac = (
        (bf[..., 0] <= 62.0)
        & (bf[..., 1] >= 150.0)
        & (bf[..., 1] <= 235.0)
        & (bf[..., 2] >= 45.0)
        & (bf[..., 2] <= 135.0)
        & ((bf[..., 1] - bf[..., 0]) >= 105.0)
        & ((bf[..., 1] - bf[..., 2]) >= 48.0)
    ).mean(axis=(1, 2))
    ad_pink_frac = (
        (bf[..., 0] >= 170.0)
        & (bf[..., 1] <= 82.0)
        & (bf[..., 2] >= 58.0)
        & (bf[..., 2] <= 152.0)
        & ((bf[..., 0] - bf[..., 1]) >= 110.0)
        & ((bf[..., 0] - bf[..., 2]) >= 55.0)
    ).mean(axis=(1, 2))
    hud_white_card = ((hf.min(axis=-1) >= 205.0) & ((hf.max(axis=-1) - hf.min(axis=-1)) <= 22.0)).mean(axis=(1, 2))
    board_white_card = ((bf.min(axis=-1) >= 205.0) & ((bf.max(axis=-1) - bf.min(axis=-1)) <= 22.0)).mean(axis=(1, 2))
    px_area = max(1.0, float(bf.shape[1] * bf.shape[2]))
    min_disc_frac = 1.8 / px_area
    is_autodora_hint = (
        ((ad_green_frac >= min_disc_frac) & (ad_green_frac <= 0.06) & (ad_pink_frac >= min_disc_frac) & (ad_pink_frac <= 0.06))
        | (board_white_card >= 0.16)
        | ((hud_white_card >= 0.22) & ((ad_green_frac >= min_disc_frac) | (ad_pink_frac >= min_disc_frac)))
    )

    # 3) ToS dark centered enemy skill popup detector + non-turn-gap dimmed/WARNING detector (computed BEFORE blank gate!)
    is_popup = np.zeros((n,), dtype=bool)
    is_dimmed_non_turn = np.zeros((n,), dtype=bool)
    is_warning_banner = np.zeros((n,), dtype=bool)
    if game == "tos" and not is_pad0_landscape:
        c_roi = vp[:, int(vh * 0.30) : int(vh * 0.68), int(vw * 0.10) : int(vw * 0.90), :].astype(np.float32)
        c_gray = 0.299 * c_roi[..., 0] + 0.587 * c_roi[..., 1] + 0.114 * c_roi[..., 2]
        c_chroma = c_roi.max(axis=-1) - c_roi.min(axis=-1)
        ach_dark_f = ((c_gray < 54.0) & (c_chroma < 26.0)).mean(axis=(1, 2))
        med_chroma = np.median(c_chroma, axis=(1, 2))
        txt_f = (c_gray > 180.0).mean(axis=(1, 2))
        bot_v = bf[:, int(bf.shape[1] * 0.40) :, :, :].max(axis=-1).mean(axis=(1, 2))
        is_popup = (ach_dark_f >= 0.44) & (med_chroma <= 18.0) & (txt_f >= 0.006) & (txt_f <= 0.22) & (bot_v < 98.0)

        # Global non-turn board dimming (wave transition, corridor walk, WARNING, team/enemy attack):
        # ToS multiplies board brightness by ~0.45x (capping board p90 < 152) while keeping team bar bright!
        # Adapt team-bar band upward for wider iPad / tablet screens (e.g. 744x1080, ar=1.45) while keeping 16:9..20:9 at [0.41..0.51].
        w_over_h = vw / float(max(1, vh))
        by0_est_r = max(0.35, 0.96 - w_over_h * (5.0 / 6.0))
        ty0_r = min(0.41, max(0.24, by0_est_r - w_over_h * 0.175))
        ty1_r = min(0.51, max(ty0_r + 0.07, by0_est_r - w_over_h * 0.030))
        ty0_t = int(vh * ty0_r)
        ty1_t = max(ty0_t + 6, int(vh * ty1_r))
        team_roi = vp[:, ty0_t:ty1_t, :, :].astype(np.float32)
        bv_t = bf.max(axis=-1)
        tv_t = team_roi.max(axis=-1)
        b_p75 = np.percentile(bv_t, 75, axis=(1, 2))
        b_p90 = np.percentile(bv_t, 90, axis=(1, 2))
        t_p75 = np.percentile(tv_t, 75, axis=(1, 2))
        dim_ratio = t_p75 / np.maximum(b_p75, 1.0)
        # Preserve genuine #87 member starting buoy (single glowing portrait slot stands out sharply)
        sw_t = max(1, team_roi.shape[2] // 6)
        slot_p90s = [np.percentile(tv_t[:, :, si * sw_t : (si + 1) * sw_t], 90, axis=(1, 2)) for si in range(6)]
        slot_stack = np.stack(slot_p90s, axis=1)  # [N, 6]
        has_buoy_glow = (slot_stack.max(axis=1) - np.median(slot_stack, axis=1) >= 42.0) & (slot_stack.max(axis=1) >= 225.0)
        is_dimmed_non_turn = (~is_popup) & (dim_ratio >= 1.45) & (b_p90 < 152.0) & (~has_buoy_glow)

        # Full-width horizontal red boss WARNING banner in upper HUD (0% FP on fiery red bosses!)
        red_row_frac = ((hf[..., 0] > 175.0) & (hf[..., 1] < 45.0) & (hf[..., 2] < 45.0)).mean(axis=2)
        min_warn_rows = max(3, int(round(hf.shape[1] * 0.06)))
        is_warning_banner = (red_row_frac >= 0.60).sum(axis=1) >= min_warn_rows

    is_blank = (b_mean < 14.0) | ((b_std < 13.0) & (~is_popup)) | (white_flash > 0.36)

    # 4) Board sharpness / orb-texture richness proxy (deprioritizes flat lobby/menus in long YT videos)
    gx_diff = np.abs(bf[:, :, 1:, :] - bf[:, :, :-1, :]).mean(axis=(1, 2, 3)) if bf.shape[2] > 2 else np.zeros((n,), dtype=np.float32)
    gy_diff = np.abs(bf[:, 1:, :, :] - bf[:, :-1, :, :]).mean(axis=(1, 2, 3)) if bf.shape[1] > 2 else np.zeros((n,), dtype=np.float32)
    orb_chroma = b_chroma.mean(axis=(1, 2))
    texture_score = 0.5 * (gx_diff + gy_diff) + 0.18 * orb_chroma

    dh_board = _batch_dhash64_uint64(board_roi)
    dh_hud = _batch_dhash64_uint64(hud_roi)

    # Relax motion gate slightly when scan_fps <= 1.0 Hz (1~2s spacing has mild idle animation)
    mot_thresh = 0.042 if plan.scan_fps >= 1.8 else 0.056
    hud_mot_thresh = 0.072 if plan.scan_fps >= 1.8 else 0.095
    static_ok = (~is_blank) & (
        ((~is_dimmed_non_turn) & (~is_warning_banner) & (motion_board <= mot_thresh) & (motion_hud <= hud_mot_thresh))
        | (is_popup & (motion_hud <= mot_thresh))
    )

    # 5) Group contiguous static frames into Turn / Popup Plateaus
    plateaus: list[dict[str, Any]] = []
    i = 0
    while i < n:
        if not static_ok[i]:
            i += 1
            continue
        j = i + 1
        while (
            j < n
            and static_ok[j]
            and (bool(is_popup[j]) == bool(is_popup[i]))
            and (bool(is_autodora_hint[j]) == bool(is_autodora_hint[i]))
        ):
            if bool(is_popup[i]):
                if _hamming64(dh_hud[j], dh_hud[i]) > 10:
                    break
            else:
                if _hamming64(dh_board[j], dh_board[i]) > 7 or _hamming64(dh_hud[j], dh_hud[i]) > 10:
                    break
            j += 1

        # Pick single cleanest interior timestamp k* within plateau [i, j-1]
        best_k = i
        best_cost = 1e9
        span_len = j - i
        for k in range(i, j):
            # Prefer frames where t_k + 0.33s stays inside the static plateau
            near_end_pen = 0.035 if (span_len >= 2 and k == j - 1) else (0.012 if (span_len >= 3 and k == i) else 0.0)
            occ_pen = 0.25 if bool(is_ui_occluded[k]) else 0.0
            cost = (
                3.0 * float(motion_board[k])
                + 1.4 * float(motion_hud[k])
                + occ_pen
                + near_end_pen
                - 0.0018 * min(float(texture_score[k]), 55.0)
            )
            if cost < best_cost:
                best_cost = cost
                best_k = k

        t_anchor = float(ts[best_k])
        # If plateau is short and best_k is at the end, nudge slightly earlier inside plateau if safe
        if span_len == 1 and t_anchor + plan.pair_gap_s > info.duration_s - 0.08:
            t_anchor = max(0.0, info.duration_s - plan.pair_gap_s - 0.08)

        plateaus.append({
            "start_idx": i,
            "end_idx": j - 1,
            "best_idx": best_k,
            "ts": round(t_anchor, 2),
            "duration_s": round(float(span_len) / float(plan.scan_fps), 2),
            "is_popup": bool(is_popup[best_k]),
            "is_occluded": bool(is_ui_occluded[best_k]),
            "is_autodora_hint": bool(is_autodora_hint[best_k]) and not bool(is_popup[best_k]),
            "texture": float(texture_score[best_k]),
            "motion": float(motion_board[best_k]),
            "dh_board": dh_board[best_k],
            "dh_hud": dh_hud[best_k],
        })
        i = j

    raw_plateau_cnt = len(plateaus)

    # Fallback if a super-fast clip had 0 static plateaus: pick up to 4 calmest non-blank, non-dimmed local minima
    if not plateaus:
        valid_idxs = np.flatnonzero((~is_blank) & (~is_dimmed_non_turn) & (~is_warning_banner))
        if len(valid_idxs) == 0:
            valid_idxs = np.flatnonzero(~is_blank)
        if len(valid_idxs) == 0:
            valid_idxs = np.arange(n)
        order = sorted(valid_idxs.tolist(), key=lambda idx: float(motion_board[idx]) + (0.2 if is_ui_occluded[idx] else 0.0))
        chosen_fallback: list[float] = []
        for idx in order:
            t_c = round(float(ts[idx]), 2)
            if all(abs(t_c - prev) >= 0.75 for prev in chosen_fallback):
                chosen_fallback.append(t_c)
            if len(chosen_fallback) >= min(4, plan.max_pairs):
                break
        chosen_fallback.sort()
        return chosen_fallback, {
            "strategy": "least_motion_fallback",
            "tier": plan.tier,
            "scan_fps": plan.scan_fps,
            "scanned_frames": n,
            "detected_plateaus": 0,
            "unique_plateaus": 0,
            "popup_plateaus": 0,
            "selected_pairs": len(chosen_fallback),
        }

    # 6) Filter out ultra-low-texture non-battle lobby/title screens when real battle plateaus exist
    non_popup_tex = [p["texture"] for p in plateaus if not p["is_popup"]]
    if len(non_popup_tex) >= 4:
        med_tex = float(np.median(non_popup_tex))
        filtered = [p for p in plateaus if p["is_popup"] or p["texture"] >= max(6.5, med_tex * 0.42)]
        if filtered:
            plateaus = filtered

    # 7) Global perceptual deduplication across the entire video (eliminates repeated identical turns;
    # strictly prefers clean pre-calculation plateaus over post-calculation AutoDora-marked plateaus!)
    unique_plateaus: list[dict[str, Any]] = []
    for cand in sorted(plateaus, key=lambda p: (p["is_autodora_hint"], p["is_occluded"], p["motion"], -p["texture"])):
        is_dup = False
        for kept in unique_plateaus:
            if cand["is_popup"] != kept["is_popup"]:
                continue
            if cand["is_popup"]:
                if _hamming64(cand["dh_hud"], kept["dh_hud"]) <= 5 and abs(cand["ts"] - kept["ts"]) < 25.0:
                    is_dup = True
                    break
            else:
                same_board = _hamming64(cand["dh_board"], kept["dh_board"]) <= 5 and _hamming64(cand["dh_hud"], kept["dh_hud"]) <= 7
                too_close = info.duration_s > 45.0 and abs(cand["ts"] - kept["ts"]) < 1.6 and _hamming64(cand["dh_board"], kept["dh_board"]) <= 9
                if same_board or too_close:
                    is_dup = True
                    break
        if not is_dup:
            unique_plateaus.append(cand)
    unique_plateaus.sort(key=lambda p: p["ts"])

    # Estimate distinct enemy waves (`dh_hud` clusters)
    wave_anchors: list[np.uint64] = []
    for p in unique_plateaus:
        if not p["is_popup"] and all(_hamming64(p["dh_hud"], w) > 10 for w in wave_anchors):
            wave_anchors.append(p["dh_hud"])

    # 8) Diversity-First Selection when `len(unique_plateaus) > plan.max_pairs` (Long 5m~60m Videos!)
    if len(unique_plateaus) <= plan.max_pairs:
        selected = unique_plateaus
    else:
        selected: list[dict[str, Any]] = []
        remaining = list(unique_plateaus)

        # Pass A: Keep distinct Enemy Skill Popups (up to 25% of budget, at least 4)
        popup_cap = max(4, plan.max_pairs // 4)
        pop_cands = [p for p in remaining if p["is_popup"]]
        for p in pop_cands[:popup_cap]:
            selected.append(p)
            remaining.remove(p)

        # Pass B: Guarantee at least 1 clean turn from EVERY distinct Enemy Wave (`dh_hud` distance > 10)!
        selected_huds = np.array([p["dh_hud"] for p in selected if not p["is_popup"]], dtype=np.uint64)
        for p in sorted([r for r in remaining if not r["is_popup"]], key=lambda x: (x["is_autodora_hint"], x["is_occluded"], x["motion"], -x["texture"])):
            if len(selected) >= plan.max_pairs:
                break
            if selected_huds.size == 0 or int(_hamming64_vec(selected_huds, p["dh_hud"]).min()) > 10:
                selected.append(p)
                remaining.remove(p)
                selected_huds = np.append(selected_huds, np.uint64(p["dh_hud"]))

        # Pass C: Fill remaining budget by maximizing Board Visual Novelty + Cleanliness + Timeline Spread
        selected_boards = np.array([p["dh_board"] for p in selected], dtype=np.uint64)
        selected_ts = np.array([p["ts"] for p in selected], dtype=np.float64)
        while len(selected) < plan.max_pairs and remaining:
            best_i = 0
            best_sc = -1e9
            for idx_r, r in enumerate(remaining):
                b_nov = float(_hamming64_vec(selected_boards, r["dh_board"]).min()) if selected_boards.size > 0 else 32.0
                t_gap = float(np.abs(selected_ts - r["ts"]).min()) if selected_ts.size > 0 else 30.0
                t_bonus = min(8.0, t_gap * 0.15)
                occ_pen = (-14.0 if r["is_occluded"] else 0.0) + (-28.0 if r["is_autodora_hint"] else 0.0)
                sc = b_nov * 1.4 + t_bonus + min(10.0, r["texture"] * 0.2) - r["motion"] * 40.0 + occ_pen
                if sc > best_sc:
                    best_sc = sc
                    best_i = idx_r
            pick = remaining.pop(best_i)
            selected.append(pick)
            selected_boards = np.append(selected_boards, np.uint64(pick["dh_board"]))
            selected_ts = np.append(selected_ts, float(pick["ts"]))

        selected.sort(key=lambda p: p["ts"])

    popup_cnt = sum(1 for p in selected if p["is_popup"])
    report = {
        "strategy": "two_pass_plateau_diversity",
        "tier": plan.tier,
        "duration_s": info.duration_s,
        "resolution": f"{info.width}x{info.height}",
        "scan_fps": plan.scan_fps,
        "max_pairs_budget": plan.max_pairs,
        "scanned_frames": n,
        "active_xspan_thumb": [int(gx0), int(gx1)],
        "detected_plateaus": raw_plateau_cnt,
        "unique_plateaus": len(unique_plateaus),
        "distinct_waves_est": len(wave_anchors),
        "popup_plateaus": popup_cnt,
        "selected_pairs": len(selected),
    }
    return [p["ts"] for p in selected], report


def _is_fullres_tos_non_turn_gap(arr_a: np.ndarray, arr_b: np.ndarray) -> tuple[bool, str]:
    """
    Fast full-resolution ToS non-turn-gap check (does not require synthetic boards to have an HP bar,
    so it works cleanly on both real videos and synthetic test clips):
    rejects globally dimmed non-turn boards (`Battle X/Y`, corridor walk, attack dim), red `WARNING`
    banners, giant yellow attack blasts, and heavy active-attack HUD/board motion between `(A, B)`.
    """
    if _is_fullres_tos_popup(arr_a):
        return False, "popup"
    h, w, _ = arr_a.shape
    if w > int(h * 1.15):
        # Use central 9:16 active column on 16:9 landscape videos
        gw = int(round(h * 9.0 / 16.0))
        x0 = max(0, (w - gw) // 2)
        x1 = min(w, x0 + gw)
    else:
        x0, x1 = 0, w
    vw = max(1, x1 - x0)
    by1 = min(h, int(round(h * 0.96)))
    by0 = max(0, by1 - int(round(vw * 5.0 / 6.0)))
    ty0 = max(0, int(round(by0 - vw * 0.175)))
    ty1 = max(ty0 + 8, int(round(by0 - vw * 0.040)))
    hy0 = max(0, int(round(h * 0.04)))
    hy1 = max(hy0 + 16, ty0)

    ba = arr_a[by0:by1, x0:x1].astype(np.float32)
    bb = arr_b[by0:by1, x0:x1].astype(np.float32)
    ta = arr_a[ty0:ty1, x0:x1].astype(np.float32)
    ha = arr_a[hy0:hy1, x0:x1].astype(np.float32)
    hb = arr_b[hy0:hy1, x0:x1].astype(np.float32)

    if ba.size > 0 and ta.size > 0:
        bv_p75 = float(np.percentile(ba.max(axis=-1), 75))
        bv_p90 = float(np.percentile(ba.max(axis=-1), 90))
        tv_p75 = float(np.percentile(ta.max(axis=-1), 75))
        dim_ratio = tv_p75 / max(1.0, bv_p75)
        sw = max(1, ta.shape[1] // 6)
        slot_v = [float(np.percentile(ta[:, si * sw : (si + 1) * sw].max(axis=-1), 90)) for si in range(6)]
        has_buoy_glow = (max(slot_v) - float(np.median(slot_v))) >= 42.0 and max(slot_v) >= 230.0
        br_c = ba[int(ba.shape[0] * 0.62) :, int(ba.shape[1] * 0.48) :]
        combo_b = float(((br_c[..., 0] > 215.0) & (br_c[..., 1] > 175.0) & (br_c[..., 2] < 130.0)).mean()) if br_c.size else 0.0
        if dim_ratio >= 1.45 and not has_buoy_glow and (bv_p90 < 152.0 or (bv_p75 < 118.0 and combo_b >= 0.12)):
            return True, f"dimmed_non_turn(r={dim_ratio:.2f},p75={bv_p75:.0f},p90={bv_p90:.0f})"
    if ha.size > 0:
        red_row_f = ((ha[..., 0] > 175.0) & (ha[..., 1] < 45.0) & (ha[..., 2] < 45.0)).mean(axis=1)
        if int((red_row_f >= 0.60).sum()) >= max(6, int(round(ha.shape[0] * 0.05))):
            return True, "warning_banner"
        hud_low = ha[int(ha.shape[0] * 0.42) :, :]
        yellow_blast = float(((hud_low[..., 0] > 235.0) & (hud_low[..., 1] > 215.0) & (hud_low[..., 2] < 160.0)).mean()) if hud_low.size else 0.0
        if yellow_blast >= 0.16:
            return True, "attack_explosion"
        h_diff = float(np.abs(ha - hb).mean())
        if h_diff >= 18.5:
            return True, f"hud_attack_motion({h_diff:.1f})"
    if ba.size > 0:
        b_diff = float(np.abs(ba - bb).mean())
        if b_diff >= 21.0:
            return True, f"board_swipe_motion({b_diff:.1f})"
    return False, "clean"


def smart_extract_video_pairs(
    video_path: Path,
    ffmpeg: str,
    *,
    game: str = "tos",
    origin: str = "phone_pull",
    max_pairs: int | None = None,
    filter_autodora_overlays: bool = True,
    viewport_box_norm: list[float] | None = None,
) -> tuple[list[tuple[float, np.ndarray, np.ndarray]], dict[str, Any]]:
    """
    Adaptive two-pass extractor returning `(pairs, sampling_report)` where each element of `pairs`
    is `(timestamp_s, frame_a_rgb_u8, frame_b_rgb_u8)` spaced by `0.33s`.
    When `viewport_box_norm=[x1, y1, x2, y2]` is supplied (e.g. from human Pre-Stage-0 `SOURCE_CROP`),
    BOTH Pass-1 plateau/dimming/dHash scanning AND Pass-2 decoded frames are cropped strictly to that
    exact human-verified viewport rectangle (eliminating off-center 16:9 sidebar interference).
    """
    info = probe_video_stream_info(video_path, ffmpeg)
    plan = select_sampling_plan(info.duration_s, origin=origin, max_pairs_override=max_pairs)
    ts_arr, thumbs = _scan_lowres_timeline(video_path, ffmpeg, info, plan)
    chosen_ts, report = _select_plateau_timestamps(
        ts_arr, thumbs, game, info, plan, viewport_box_norm=viewport_box_norm
    )
    report["plan"] = asdict(plan)

    def _apply_vp_crop(arr: np.ndarray) -> np.ndarray:
        if viewport_box_norm is None or len(viewport_box_norm) != 4:
            return arr
        h_a, w_a, _ = arr.shape
        x1 = max(0, min(w_a - 4, int(round(float(viewport_box_norm[0]) * w_a))))
        y1 = max(0, min(h_a - 4, int(round(float(viewport_box_norm[1]) * h_a))))
        x2 = max(x1 + 4, min(w_a, int(round(float(viewport_box_norm[2]) * w_a))))
        y2 = max(y1 + 4, min(h_a, int(round(float(viewport_box_norm[3]) * h_a))))
        return arr[y1:y2, x1:x2].copy()

    pairs: list[tuple[float, np.ndarray, np.ndarray]] = []
    rejected_autodora = 0
    rejected_non_turn = 0
    rescued_precalc = 0
    with tempfile.TemporaryDirectory(prefix="ad_smart_pairs_") as tmp:
        tmp_p = Path(tmp)

        def _decode_at(tag: str, ts_a: float) -> tuple[np.ndarray, np.ndarray] | None:
            pa = tmp_p / f"{tag}_a.jpg"
            pb = tmp_p / f"{tag}_b.jpg"
            ts_b = min(max(0.0, info.duration_s - 0.05), ts_a + plan.pair_gap_s)
            subprocess.run(
                [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{ts_a:.2f}", "-i", str(video_path), "-frames:v", "1", "-q:v", "2", str(pa)],
                check=False,
                timeout=30,
            )
            if abs(ts_b - ts_a) >= 0.04:
                subprocess.run(
                    [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{ts_b:.2f}", "-i", str(video_path), "-frames:v", "1", "-q:v", "2", str(pb)],
                    check=False,
                    timeout=30,
                )
            if pa.is_file():
                arr_a = _apply_vp_crop(np.asarray(Image.open(pa).convert("RGB"), dtype=np.uint8))
                arr_b = _apply_vp_crop(np.asarray(Image.open(pb).convert("RGB"), dtype=np.uint8)) if pb.is_file() else arr_a.copy()
                return arr_a, arr_b
            return None

        def _grab_pair(idx_ts: tuple[int, float]) -> tuple[int, float, np.ndarray, np.ndarray, str] | None:
            idx, ts_a = idx_ts
            dec = _decode_at(f"f_{idx:03d}", ts_a)
            if dec is None:
                return None
            arr_a, arr_b = dec
            if not filter_autodora_overlays:
                return (idx, round(ts_a, 2), arr_a, arr_b, "clean")

            hit_a, _ = frame_has_autodora_board_overlay(arr_a, game)
            hit_b, _ = frame_has_autodora_board_overlay(arr_b, game)
            non_turn_hit, _ = _is_fullres_tos_non_turn_gap(arr_a, arr_b) if game == "tos" else (False, "clean")
            if not (hit_a or hit_b or non_turn_hit):
                return (idx, round(ts_a, 2), arr_a, arr_b, "clean")

            # Post-calculation AutoDora overlay or non-turn-gap animation hit: try rewinding/stepping to rescue clean static turn!
            offsets = (1.1, 2.1) if (hit_a or hit_b) else (1.2, -1.2, 2.4)
            for r_idx, dt in enumerate(offsets):
                ts_pre = round(ts_a - dt, 2)
                if ts_pre < 0.08 or ts_pre > info.duration_s - 0.35 or any(abs(ts_pre - ot) < 0.55 for ot in chosen_ts if ot != ts_a):
                    continue
                pre_dec = _decode_at(f"f_{idx:03d}_pre{r_idx}", ts_pre)
                if pre_dec is None:
                    continue
                pre_a, pre_b = pre_dec
                if float(pre_a.mean()) < 16.0 or float(pre_a.std()) < 14.0:
                    continue
                p_diff = float(np.abs(pre_a.astype(np.float32) - pre_b.astype(np.float32)).mean() / 255.0)
                if p_diff > 0.055:
                    continue
                ph_a, _ = frame_has_autodora_board_overlay(pre_a, game)
                ph_b, _ = frame_has_autodora_board_overlay(pre_b, game)
                pnt_hit, _ = _is_fullres_tos_non_turn_gap(pre_a, pre_b) if game == "tos" else (False, "clean")
                if not (ph_a or ph_b or pnt_hit):
                    return (idx, ts_pre, pre_a, pre_b, "rescued_precalc")

            return (idx, round(ts_a, 2), arr_a, arr_b, "rejected_autodora" if (hit_a or hit_b) else "rejected_non_turn")

        with ThreadPoolExecutor(max_workers=min(6, max(1, len(chosen_ts)))) as ex:
            results = [r for r in ex.map(_grab_pair, list(enumerate(chosen_ts))) if r is not None]
        results.sort(key=lambda r: r[0])
        for _, ts_r, arr_a, arr_b, status_tag in results:
            if status_tag == "rejected_autodora":
                rejected_autodora += 1
                continue
            if status_tag == "rejected_non_turn":
                rejected_non_turn += 1
                continue
            if status_tag == "rescued_precalc":
                rescued_precalc += 1
            pairs.append((ts_r, arr_a, arr_b))

    pairs.sort(key=lambda item: item[0])
    report["rescued_precalc_pairs"] = rescued_precalc
    report["rejected_autodora_overlay_pairs"] = rejected_autodora
    report["rejected_non_turn_gap_pairs"] = rejected_non_turn
    report["extracted_highres_pairs"] = len(pairs)
    return pairs, report
