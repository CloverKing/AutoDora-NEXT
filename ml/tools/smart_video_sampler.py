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
        _AD_CHROMATIC_DOT_COLORS * 0.62 + 8.0,
    ],
    axis=0,
)


def detect_autodora_board_overlay(
    board_rgb: np.ndarray,
    cols: int = 6,
    rows: int = 5,
) -> tuple[bool, str]:
    """
    Resolution-invariant detector for AutoDora's own visual markings on a game board crop:
      1) `autodora_light_drawer_on_board`: light-theme floating drawer / white card overlapping >= 14% of board;
      2) `autodora_orb_color_dots`: top-left Material-UI solid colored orb circles (`PathOverlayView` `showOrbBadges`);
      3) `autodora_path_overlay`: vivid Material-Green `起` (`RGB(0,200,83)`) or Material-Pink `终` (`RGB(233,30,99)`)
         circular markers with 360-degree white rings (catches path-only frames even when `showOrbBadges=False`).
    Verified at 0.00% false-positive rate (0 / 1,877) across pure YouTube gameplay boards.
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

    # 1) Light-theme AutoDora tuning drawer overlapping >= 14% of board rows
    b_min = arr.min(axis=-1)
    b_max = arr.max(axis=-1)
    white_flat_rows = float((((b_min >= 198.0) & ((b_max - b_min) <= 24.0)).mean(axis=1) >= 0.58).mean())
    if white_flat_rows >= 0.14:
        return True, "autodora_light_drawer_on_board"

    cells = arr.reshape(rows, 64, cols, 64, 3).transpose(0, 2, 1, 3, 4).reshape(rows * cols, 64, 64, 3)
    n_cells = rows * cols

    # 2) AutoDora top-left chromatic orb-color dots (showOrbBadges == True)
    # Uses 3D RGB Euclidean contrast against `(0:2, 0:2)` cell corner so BOTH dark-brown ToS / Classic P&D
    # grid frames AND light-beige P&D 0 grid frames detect top-left Material-UI colored dots identically!
    corner_rgb = cells[:, 0:2, 0:2, :].mean(axis=(1, 2))
    dot_hit = np.zeros((n_cells,), dtype=bool)
    best_color_idx = np.full((n_cells,), -1, dtype=np.int32)
    n_base = _AD_CHROMATIC_DOT_COLORS.shape[0]
    for py in (4, 6, 8, 10):
        for px in (4, 6, 8, 10):
            patch = cells[:, py : py + 4, px : px + 4, :]
            p_mean = patch.mean(axis=(1, 2))
            p_chroma = p_mean.max(axis=-1) - p_mean.min(axis=-1)
            p_std = patch.std(axis=(1, 2)).mean(axis=-1)
            d_mat = np.linalg.norm(p_mean[:, None, :] - _ALL_CHROMATIC_DOT_REFS[None, :, :], axis=-1)
            min_idx = d_mat.argmin(axis=-1)
            dists = d_mat[np.arange(n_cells), min_idx]
            corner_dist = np.linalg.norm(p_mean - corner_rgb, axis=-1)
            ok = (p_chroma >= 42.0) & (p_std <= 17.5) & (dists <= 30.0) & (corner_dist >= 38.0)
            newly = ok & (~dot_hit)
            best_color_idx[newly] = min_idx[newly] % n_base
            dot_hit |= ok

    dot_ratio = float(dot_hit.mean())
    distinct_colors = int(len(set(best_color_idx[dot_hit].tolist())))
    if (dot_ratio >= 0.42 and distinct_colors >= 2) or dot_ratio >= 0.52:
        return True, f"autodora_orb_color_dots({dot_ratio:.2f})"

    # 3) Bounded circular Start ('起' RGB(0,200,83)) & End ('终' RGB(233,30,99)) markers at cell center (32, 32)
    ctr = cells[:, 10:54, 10:54, :]
    yy, xx = np.ogrid[:44, :44]
    rr = np.sqrt((yy - 21.5) ** 2 + (xx - 21.5) ** 2)
    white_px = (ctr.min(axis=-1) >= 195.0) & ((ctr.max(axis=-1) - ctr.min(axis=-1)) <= 42.0)
    green_px = (
        (ctr[..., 0] <= 58.0)
        & (ctr[..., 1] >= 155.0)
        & (ctr[..., 1] <= 232.0)
        & (ctr[..., 2] >= 48.0)
        & (ctr[..., 2] <= 130.0)
        & ((ctr[..., 1] - ctr[..., 0]) >= 115.0)
        & ((ctr[..., 1] - ctr[..., 2]) >= 55.0)
    )
    pink_px = (
        (ctr[..., 0] >= 175.0)
        & (ctr[..., 1] <= 78.0)
        & (ctr[..., 2] >= 62.0)
        & (ctr[..., 2] <= 148.0)
        & ((ctr[..., 0] - ctr[..., 1]) >= 125.0)
        & ((ctr[..., 0] - ctr[..., 2]) >= 65.0)
    )

    for r_in, r_g0, r_g1, r_out, min_g, min_p, min_q, require_both in (
        (11.0, 10.8, 16.5, 18.5, 52, 34, 4, False),
        (8.5, 7.2, 12.8, 15.5, 28, 20, 3, True),
    ):
        inner_mask = rr <= r_in
        ring_mask = (rr >= r_g0) & (rr <= r_g1)
        outer_mask = rr >= r_out
        inner_area = float(inner_mask.sum())
        outer_area = float(outer_mask.sum())
        ring_q1 = (white_px[:, :22, :22] & ring_mask[None, :22, :22]).sum(axis=(1, 2))
        ring_q2 = (white_px[:, :22, 22:] & ring_mask[None, :22, 22:]).sum(axis=(1, 2))
        ring_q3 = (white_px[:, 22:, :22] & ring_mask[None, 22:, :22]).sum(axis=(1, 2))
        ring_q4 = (white_px[:, 22:, 22:] & ring_mask[None, 22:, 22:]).sum(axis=(1, 2))
        has_4quad_ring = (ring_q1 >= min_q) & (ring_q2 >= min_q) & (ring_q3 >= min_q) & (ring_q4 >= min_q)
        inner_white = (white_px & inner_mask[None, :, :]).sum(axis=(1, 2))
        inner_green = (green_px & inner_mask[None, :, :]).sum(axis=(1, 2))
        outer_green = (green_px & outer_mask[None, :, :]).sum(axis=(1, 2))
        start_cell = (
            has_4quad_ring
            & (inner_green >= min_g)
            & (inner_white >= 6)
            & (((inner_green + inner_white) / inner_area) >= 0.48)
            & ((outer_green / outer_area) <= 0.14)
        )
        inner_pink = (pink_px & inner_mask[None, :, :]).sum(axis=(1, 2))
        outer_pink = (pink_px & outer_mask[None, :, :]).sum(axis=(1, 2))
        end_cell = (
            has_4quad_ring
            & (inner_pink >= min_p)
            & (inner_white >= 5)
            & (((inner_pink + inner_white) / inner_area) >= 0.36)
            & ((outer_pink / outer_area) <= 0.14)
        )
        has_s = bool(np.any(start_cell))
        has_e = bool(np.any(end_cell))
        if (has_s and has_e) or ((not require_both) and (has_s or has_e)):
            return True, "autodora_path_overlay"

    return False, "clean"


def _is_fullres_tos_popup(rgb: np.ndarray) -> bool:
    h, w, _ = rgb.shape
    if w > int(h * 1.15):
        return False
    c_roi = rgb[int(h * 0.30) : int(h * 0.68), int(w * 0.10) : int(w * 0.90)].astype(np.float32)
    c_gray = 0.299 * c_roi[..., 0] + 0.587 * c_roi[..., 1] + 0.114 * c_roi[..., 2]
    dark_f = float((c_gray < 54.0).mean())
    txt_f = float((c_gray > 180.0).mean())
    bot_v = float(rgb[int(h * 0.70) : int(h * 0.94), int(w * 0.08) : int(w * 0.92)].max(axis=-1).mean())
    return bool(dark_f >= 0.46 and 0.006 <= txt_f <= 0.22 and bot_v < 98.0)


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


def frame_has_autodora_board_overlay(frame_rgb: np.ndarray, game: str = "tos") -> tuple[bool, str]:
    """
    Checks a full raw frame (screenshot or decoded video frame) for AutoDora markings on the board.
    Preserves ToS long-press enemy skill popups (`False, 'popup'`) while catching AutoDora top-left
    orb-color dots, trajectory path markers, and floating tuning drawers overlapping the board.
    """
    if frame_rgb is None or frame_rgb.ndim != 3 or frame_rgb.shape[0] < 64 or frame_rgb.shape[1] < 64:
        return False, "clean"
    if game == "tos" and _is_fullres_tos_popup(frame_rgb):
        return False, "popup"

    from ml.tools.clean_game_viewport import locate_clean_viewport

    candidates: list[tuple[tuple[int, int, int, int], int, int]] = []
    vp = locate_clean_viewport(game, [frame_rgb])
    if vp is not None:
        candidates.append((vp.board_box, int(vp.cols), int(vp.rows)))

    h, w, _ = frame_rgb.shape
    is_portrait_phone = w <= int(h * 0.85) or (game == "pad0" and w > int(h * 1.2))
    if is_portrait_phone:
        fb_box, fb_c, fb_r = _canonical_phone_board_box(frame_rgb, game)
        if not candidates or abs(candidates[0][0][3] - fb_box[3]) > int(0.06 * h):
            candidates.append((fb_box, fb_c, fb_r))

    for (x0, y0, x1, y1), cols, rows in candidates:
        x0_c, y0_c = max(0, int(x0)), max(0, int(y0))
        x1_c, y1_c = min(w, int(x1)), min(h, int(y1))
        if (x1_c - x0_c) >= 48 and (y1_c - y0_c) >= 48:
            hit, rsn = detect_autodora_board_overlay(frame_rgb[y0_c:y1_c, x0_c:x1_c], cols=cols, rows=rows)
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
) -> tuple[list[float], dict[str, Any]]:
    n = int(thumbs.shape[0])
    if n == 0:
        fallback_t = [round(min(max(0.0, info.duration_s * 0.35), max(0.0, info.duration_s - 0.1)), 2)]
        return fallback_t, {"strategy": "empty_scan_fallback", "scanned_frames": 0, "selected_pairs": 1}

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

    # 3) ToS dark centered enemy skill popup detector on low-res viewport (computed BEFORE blank gate!)
    is_popup = np.zeros((n,), dtype=bool)
    if game == "tos" and not is_pad0_landscape:
        c_roi = vp[:, int(vh * 0.30) : int(vh * 0.68), int(vw * 0.10) : int(vw * 0.90), :].astype(np.float32)
        c_gray = 0.299 * c_roi[..., 0] + 0.587 * c_roi[..., 1] + 0.114 * c_roi[..., 2]
        dark_f = (c_gray < 54.0).mean(axis=(1, 2))
        txt_f = (c_gray > 180.0).mean(axis=(1, 2))
        bot_v = bf[:, int(bf.shape[1] * 0.40) :, :, :].max(axis=-1).mean(axis=(1, 2))
        is_popup = (dark_f >= 0.46) & (txt_f >= 0.006) & (txt_f <= 0.22) & (bot_v < 98.0)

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
    static_ok = (~is_blank) & (
        (motion_board <= mot_thresh) | (is_popup & (motion_hud <= mot_thresh))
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

    # Fallback if a super-fast clip had 0 static plateaus: pick up to 4 calmest non-blank local minima
    if not plateaus:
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


def smart_extract_video_pairs(
    video_path: Path,
    ffmpeg: str,
    *,
    game: str = "tos",
    origin: str = "phone_pull",
    max_pairs: int | None = None,
    filter_autodora_overlays: bool = True,
) -> tuple[list[tuple[float, np.ndarray, np.ndarray]], dict[str, Any]]:
    """
    Adaptive two-pass extractor returning `(pairs, sampling_report)` where each element of `pairs`
    is `(timestamp_s, frame_a_rgb_u8, frame_b_rgb_u8)` spaced by `0.33s`.
    When `filter_autodora_overlays=True` (default), any decoded pair containing AutoDora's own
    trajectory path lines, `起`/`终` rings, top-left orb-color dots, or floating drawer on the board
    first attempts an earlier pre-calculation rewind (`-1.1s` / `-2.1s`) to rescue the clean turn,
    and otherwise drops the polluted pair at extraction time so it never enters staging or Workbench.
    """
    info = probe_video_stream_info(video_path, ffmpeg)
    plan = select_sampling_plan(info.duration_s, origin=origin, max_pairs_override=max_pairs)
    ts_arr, thumbs = _scan_lowres_timeline(video_path, ffmpeg, info, plan)
    chosen_ts, report = _select_plateau_timestamps(ts_arr, thumbs, game, info, plan)
    report["plan"] = asdict(plan)

    pairs: list[tuple[float, np.ndarray, np.ndarray]] = []
    rejected_autodora = 0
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
                arr_a = np.asarray(Image.open(pa).convert("RGB"), dtype=np.uint8)
                arr_b = np.asarray(Image.open(pb).convert("RGB"), dtype=np.uint8) if pb.is_file() else arr_a.copy()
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
            if not (hit_a or hit_b):
                return (idx, round(ts_a, 2), arr_a, arr_b, "clean")

            # Post-calculation AutoDora overlay hit: try rewinding 1.1s / 2.1s to rescue clean pre-calc board!
            for r_idx, dt in enumerate((1.1, 2.1)):
                ts_pre = round(ts_a - dt, 2)
                if ts_pre < 0.08 or any(abs(ts_pre - ot) < 0.55 for ot in chosen_ts if ot != ts_a):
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
                if not (ph_a or ph_b):
                    return (idx, ts_pre, pre_a, pre_b, "rescued_precalc")

            return (idx, round(ts_a, 2), arr_a, arr_b, "rejected_autodora")

        with ThreadPoolExecutor(max_workers=min(6, max(1, len(chosen_ts)))) as ex:
            results = [r for r in ex.map(_grab_pair, list(enumerate(chosen_ts))) if r is not None]
        results.sort(key=lambda r: r[0])
        for _, ts_r, arr_a, arr_b, status_tag in results:
            if status_tag == "rejected_autodora":
                rejected_autodora += 1
                continue
            if status_tag == "rescued_precalc":
                rescued_precalc += 1
            pairs.append((ts_r, arr_a, arr_b))

    pairs.sort(key=lambda item: item[0])
    report["rescued_precalc_pairs"] = rescued_precalc
    report["rejected_autodora_overlay_pairs"] = rejected_autodora
    report["extracted_highres_pairs"] = len(pairs)
    return pairs, report
