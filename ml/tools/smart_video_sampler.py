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
        while j < n and static_ok[j] and (bool(is_popup[j]) == bool(is_popup[i])):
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

    # 7) Global perceptual deduplication across the entire video (eliminates repeated identical turns)
    unique_plateaus: list[dict[str, Any]] = []
    for cand in sorted(plateaus, key=lambda p: (p["is_occluded"], p["motion"], -p["texture"])):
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
        for p in sorted([r for r in remaining if not r["is_popup"]], key=lambda x: (x["is_occluded"], x["motion"], -x["texture"])):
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
                occ_pen = -14.0 if r["is_occluded"] else 0.0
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
) -> tuple[list[tuple[float, np.ndarray, np.ndarray]], dict[str, Any]]:
    """
    Adaptive two-pass extractor returning `(pairs, sampling_report)` where each element of `pairs`
    is `(timestamp_s, frame_a_rgb_u8, frame_b_rgb_u8)` spaced by `0.33s`.
    """
    info = probe_video_stream_info(video_path, ffmpeg)
    plan = select_sampling_plan(info.duration_s, origin=origin, max_pairs_override=max_pairs)
    ts_arr, thumbs = _scan_lowres_timeline(video_path, ffmpeg, info, plan)
    chosen_ts, report = _select_plateau_timestamps(ts_arr, thumbs, game, info, plan)
    report["plan"] = asdict(plan)

    pairs: list[tuple[float, np.ndarray, np.ndarray]] = []
    with tempfile.TemporaryDirectory(prefix="ad_smart_pairs_") as tmp:
        tmp_p = Path(tmp)

        def _grab_pair(idx_ts: tuple[int, float]) -> tuple[int, float, np.ndarray, np.ndarray] | None:
            idx, ts_a = idx_ts
            pa = tmp_p / f"f_{idx:03d}_a.jpg"
            pb = tmp_p / f"f_{idx:03d}_b.jpg"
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
                return (idx, round(ts_a, 2), arr_a, arr_b)
            return None

        with ThreadPoolExecutor(max_workers=min(6, max(1, len(chosen_ts)))) as ex:
            results = [r for r in ex.map(_grab_pair, list(enumerate(chosen_ts))) if r is not None]
        results.sort(key=lambda r: r[0])
        for _, ts_r, arr_a, arr_b in results:
            pairs.append((ts_r, arr_a, arr_b))

    report["extracted_highres_pairs"] = len(pairs)
    return pairs, report
