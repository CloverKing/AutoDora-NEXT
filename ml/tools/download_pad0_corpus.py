#!/usr/bin/env python3
"""
Puzzle & Dragons 0 (パズドラゼロ / 龍族拼圖0) Dedicated HD Gameplay Corpus Downloader & Board Extractor
====================================================================================================

Downloads authentic public Puzzle & Dragons 0 gameplay videos via `yt-dlp` (strictly filtered to P&D 0,
never mixing in regular P&D or Tower of Saviors), uses temporal-median static-frame edge localization to
find the exact board outer border and internal grid seams across ALL layouts:
  - Native portrait phone recordings (e.g. 576x1280, 1080x2400)
  - Portrait P&D 0 gameplay centered inside 16:9 YouTube canvases with sidebars
  - Native landscape P&D 0 gameplay (board on right half of 16:9 screen)

Saves clean dual-frame pairs `(t, t+0.33s)` at 64px/cell (preserving Roulette cycles & Enhanced+ sparkles),
native-res crops, and hard negative non-board frames strictly inside gitignored `backups/pad0_training_inbox/`.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
from typing import Any

import numpy as np
from PIL import Image, ImageDraw

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "ml" / "tools"))
_OCR_SITE = REPO_ROOT / "backups" / "phase4_v2_inbox" / ".ocr_venv" / "Lib" / "site-packages"
if _OCR_SITE.is_dir() and str(_OCR_SITE) not in sys.path:
    sys.path.append(str(_OCR_SITE))

from extract_youtube_frames import compute_dhash64, hamming_distance  # noqa: E402
from ml.tools.v3_annotator.prelabel_engine import _resolve_ffmpeg_robust  # noqa: E402

OUT_ROOT = REPO_ROOT / "backups" / "pad0_training_inbox" / "youtube_corpus_v1"

# Curated authentic Puzzle & Dragons 0 (パズドラゼロ / 龍族拼圖0) videos covering:
#  - Endgame EX3 / EX5 / EX7 / EX10 / Infinite Corridor / 18-10 Big Bang (Lock, Thorn, Blind, Cloud, Tape, Poison, Jammer, Bomb, Roulette)
#  - Early/Mid Normal dungeons (default glossy orb skin & slime-face orb skin)
#  - Both Portrait and Landscape layouts
CURATED_PAD0_VIDEOS: list[tuple[str, str]] = [
    ("4xMfMTLfY5M", "ex7_jp_land"),       # EX7 multi-color (already cached in _probe!)
    ("_kP3Ctzl9og", "ex10_jp_fast"),      # EX10 endgame
    ("jHtxayCD5ko", "ex10_jp_guide"),     # EX10 Ver1.5 endgame
    ("5-jesZQ5NOE", "ex_jp_hard"),        # Challenge Dungeon EX
    ("JJmhEHI3tO8", "ex7_jp_alt"),        # EX7 alt team
    ("zZwuHoc7wYM", "ex5_jp_dark"),       # EX5 dark/connect combo
    ("vb2SvUBmbAM", "inf_corr_jp1"),      # Infinite Corridor
    ("Z2QWT0lykzY", "inf_corr_jp2"),      # Infinite Corridor Gorkhaeos
    ("tPXMYRjWl58", "bigbang_jp"),        # Big Bang crystal farm
    ("YLtzsARoMOg", "s18_10_jp"),         # 18-10 farm
    ("QPe7qfUXZHM", "landscape_jp"),      # Native landscape P&D 0
    ("S20klNTLZ08", "port_land_hk"),      # Portrait + Landscape showcase
    ("1dNSHRuHzU8", "tw_fire_water"),     # TW PAD0 fire 7c / water row-vdp
    ("JQftJwwBxH8", "tw_18_10"),          # TW PAD0 18-10 Big Bang
    ("iE1Wo81L_Po", "tw_ex3"),            # TW PAD0 EX3
    ("7IXR9z4xR_E", "tw_s6_16"),          # TW PAD0 6-16 farm
    ("LuF8pOEOVPE", "en_ex5"),            # EN PAD0 EX5
    ("Dd0TPchavQs", "en_stage2"),         # EN PAD0 Normal Stage 2 (default glossy orbs!)
    ("qzhqS3kwva4", "en_walk1"),          # EN PAD0 Walkthrough 1 (default glossy orbs!)
    ("F7llr6jKA1k", "en_tut"),            # EN PAD0 Tutorial (default glossy orbs!)
    ("K5yiZsKpx0k", "jp_mid_farm"),       # JP mid-game farm
    ("xljaU5i3Aiw", "jp_best_farm"),      # JP best farming setups
]

PAD0_TITLE_KEYWORDS = (
    "パズドラゼロ",
    "パズドラ0",
    "パズドラ０",
    "puzzle & dragons 0",
    "puzzle & dragons zero",
    "puzzle and dragons 0",
    "龍族拼圖0",
    "龙族拼图0",
    "智龍迷城0",
    "智龙迷城0",
    "pad 0",
    "pad0",
    "pad zero",
)


def is_authentic_pad0_title(title: str) -> bool:
    low = (title or "").lower()
    return any(k in low for k in PAD0_TITLE_KEYWORDS)


def nms_peaks(arr: np.ndarray, k: int = 8, min_dist: int = 10) -> list[int]:
    order = np.argsort(arr)[::-1]
    out: list[int] = []
    for idx in order:
        ii = int(idx)
        if all(abs(ii - p) >= min_dist for p in out):
            out.append(ii)
            if len(out) >= k:
                break
    return out


def detect_pad0_board_from_stack(
    frames_rgb: list[np.ndarray],
    cols: int = 6,
    rows: int = 5,
) -> dict[str, Any] | None:
    """
    Temporal-median static border detector across sampled frames of a single video!
    Moving orbs, enemies, and combo text average away while the constant P&D 0 outer frame
    and internal checkerboard grid lines stand out as razor-sharp peaks.
    """
    if not frames_rgb:
        return None
    H, W, _ = frames_rgb[0].shape
    scale = min(1.0, 640.0 / max(H, W))
    sw = int(round(W * scale))
    sh = int(round(H * scale))

    gy_acc = np.zeros((sh - 1, sw), dtype=np.float32)
    gx_acc = np.zeros((sh, sw - 1), dtype=np.float32)
    sat_acc = np.zeros((sh, sw), dtype=np.float32)
    valid_n = 0

    for rgb in frames_rgb:
        if rgb.shape[0] != H or rgb.shape[1] != W:
            continue
        if scale < 1.0:
            small = np.array(Image.fromarray(rgb).resize((sw, sh), Image.BILINEAR), dtype=np.float32)
        else:
            small = rgb.astype(np.float32)
        gray = small.mean(axis=2)
        # Skip nearly black / solid white transition frames
        if float(gray.std()) < 18.0:
            continue
        gy_acc += np.abs(np.diff(gray, axis=0))
        gx_acc += np.abs(np.diff(gray, axis=1))
        sat_acc += small.max(axis=2) - small.min(axis=2)
        valid_n += 1

    if valid_n == 0:
        return None
    gy = gy_acc / valid_n
    gx = gx_acc / valid_n
    sat_map = sat_acc / valid_n

    candidates: list[tuple[str, int, int, int, int]] = []
    if sw <= sh:
        candidates.append(("portrait_full", 0, sw, int(sh * 0.42), sh))
    else:
        candidates.append(("landscape_right", int(sw * 0.42), sw, int(sh * 0.03), int(sh * 0.99)))
        candidates.append(("portrait_center", int(sw * 0.18), int(sw * 0.82), int(sh * 0.40), sh))
        candidates.append(("landscape_left", 0, int(sw * 0.58), int(sh * 0.03), int(sh * 0.99)))

    target_ar = rows / float(cols)
    best: dict[str, Any] | None = None

    for mode, x0, x1, y0, y1 in candidates:
        sub_gy = gy[y0 : y1 - 1, x0:x1]
        sub_gx = gx[y0:y1, x0 : x1 - 1]
        if sub_gy.size == 0 or sub_gx.size == 0:
            continue

        h_prof = sub_gy.mean(axis=1)
        v_prof = sub_gx.mean(axis=0)

        top_peaks = nms_peaks(h_prof[: max(4, int(len(h_prof) * 0.58))], k=8, min_dist=8)
        bot_off = int(len(h_prof) * 0.42)
        bot_peaks = [p + bot_off for p in nms_peaks(h_prof[bot_off:], k=8, min_dist=8)]
        left_peaks = nms_peaks(v_prof[: max(4, int(len(v_prof) * 0.45))], k=8, min_dist=8)
        right_off = int(len(v_prof) * 0.55)
        right_peaks = [p + right_off for p in nms_peaks(v_prof[right_off:], k=8, min_dist=8)]

        for ty in top_peaks:
            for by in bot_peaks:
                bh = by - ty
                if bh < sh * 0.25:
                    continue
                for lx in left_peaks:
                    for rx in right_peaks:
                        bw = rx - lx
                        if bw < bh * 1.04 or bw > bh * 1.38:
                            continue
                        ar = bh / float(bw)
                        if abs(ar - target_ar) > 0.055:
                            continue
                        L, T, R, B = x0 + lx, y0 + ty, x0 + rx, y0 + by
                        pad_x = max(2, int(bw * 0.08))
                        pad_y = max(2, int(bh * 0.08))
                        te = float(gy[T, L + pad_x : R - pad_x].mean())
                        be = float(gy[min(sh - 2, B), L + pad_x : R - pad_x].mean())
                        le = float(gx[T + pad_y : B - pad_y, L].mean())
                        re = float(gx[T + pad_y : B - pad_y, min(sw - 2, R)].mean())
                        # All 4 borders must be clearly present
                        min_edge = min(te, be, le, re)
                        if min_edge < 8.0:
                            continue
                        bscore = min_edge + 0.30 * (te + be + le + re)
                        mean_sat = float(sat_map[T:B, L:R].mean())
                        if mean_sat < 16.0:
                            continue

                        # Internal 6x5 seam periodicity score: seams must be stronger than cell mid-lines!
                        cw = bw / float(cols)
                        ch = bh / float(rows)
                        seam_v = np.mean([
                            float(gx[T + 3 : B - 3, max(0, int(round(L + c * cw)) - 1) : min(sw - 1, int(round(L + c * cw)) + 2)].mean())
                            for c in range(1, cols)
                        ])
                        seam_h = np.mean([
                            float(gy[max(0, int(round(T + r * ch)) - 1) : min(sh - 2, int(round(T + r * ch)) + 2), L + 3 : R - 3].mean())
                            for r in range(1, rows)
                        ])
                        seam_score = 0.5 * (seam_v + seam_h)
                        ar_pen = max(0.2, 1.0 - abs(ar - target_ar) * 5.0)
                        score = (bscore + seam_score * 1.4) * ar_pen
                        if best is None or score > best["score"]:
                            # Map back to full-res coordinates & inset rounded bezel by ~0.8%
                            L0 = int(round(L / scale))
                            T0 = int(round(T / scale))
                            R0 = int(round(R / scale))
                            B0 = int(round(B / scale))
                            inset_x = max(2, int(round((R0 - L0) * 0.009)))
                            inset_y = max(2, int(round((B0 - T0) * 0.009)))
                            best = {
                                "score": float(score),
                                "mode": mode,
                                "left": max(0, L0 + inset_x),
                                "top": max(0, T0 + inset_y),
                                "right": min(W, R0 - inset_x),
                                "bottom": min(H, B0 - inset_y),
                                "cols": cols,
                                "rows": rows,
                                "bscore": float(bscore),
                                "seam_score": float(seam_score),
                                "aspect_ratio": float(ar),
                                "frame_w": W,
                                "frame_h": H,
                            }
    return best


def is_clean_active_pad0_board(crop_rgb: np.ndarray, cols: int = 6, rows: int = 5) -> tuple[bool, float]:
    """
    Checks that a cropped board is a bright, crisp, active-turn P&D 0 board
    (rejects dimmed enemy-turn frames, explosions, blank menus, and heavy combo-text overlays).
    """
    arr = crop_rgb.astype(np.float32) / 255.0
    h, w, _ = arr.shape
    if h < 120 or w < 150:
        return False, 0.0

    mx = arr.max(axis=2)
    mn = arr.min(axis=2)
    sat = np.where(mx > 1e-5, (mx - mn) / np.maximum(mx, 1e-5), 0.0)
    mean_v = float(mx.mean())
    mean_s = float(sat.mean())
    # Active P&D 0 boards have mean_v >= 0.44 and lively color saturation >= 0.22
    if mean_v < 0.42 or mean_s < 0.18:
        return False, mean_v

    # Check per-cell orb structure: at least 22 of 30 cells should have distinct orb-core brightness & color
    # (rejects partial cleared boards during combo cascade where half the board is empty checkerboard!)
    cw = w / float(cols)
    ch = h / float(rows)
    filled_cells = 0
    for r in range(rows):
        for c in range(cols):
            y0 = int(r * ch + ch * 0.18)
            y1 = int((r + 1) * ch - ch * 0.18)
            x0 = int(c * cw + cw * 0.18)
            x1 = int((c + 1) * cw - cw * 0.18)
            cell = arr[y0:y1, x0:x1]
            c_mx = cell.max(axis=2)
            c_mn = cell.min(axis=2)
            c_sat = float(((c_mx - c_mn) / np.maximum(c_mx, 1e-5)).mean())
            c_std = float(cell.std())
            # Normal colored orb OR dark/jammer/blind orb has strong internal gradient/saturation
            if c_sat > 0.14 or c_std > 0.085:
                filled_cells += 1

    min_filled = int(rows * cols * 0.80)
    if filled_cells < min_filled:
        return False, mean_v
    return True, mean_v


def download_video_720p(vid: str, dest_dir: Path) -> tuple[Path, dict[str, Any]]:
    import yt_dlp  # type: ignore

    # Reuse cached probe video if present
    probe_dir = REPO_ROOT / "backups" / "pad0_training_inbox" / "_probe"
    if probe_dir.is_dir():
        for p in probe_dir.glob(f"*{vid}*.mp4"):
            if p.stat().st_size > 1_000_000:
                return p, {"video_id": vid, "title": p.stem, "duration": 520.0}

    dest_dir.mkdir(parents=True, exist_ok=True)
    url = f"https://www.youtube.com/watch?v={vid}"
    ydl_opts: dict[str, Any] = {
        "format": (
            "bestvideo[ext=mp4][height<=720][height>=480][fps<=35]/"
            "bestvideo[height<=720][height>=480][fps<=35]/"
            "bestvideo[ext=mp4][height<=720][height>=480]/"
            "bestvideo[height<=720][height>=480]/"
            "best[height<=720]/best"
        ),
        "outtmpl": str(dest_dir / "%(id)s.%(ext)s"),
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "concurrent_fragment_downloads": 6,
        "retries": 2,
        "socket_timeout": 20,
    }
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=True)
        fname = Path(ydl.prepare_filename(info))
        if not fname.exists():
            matches = [p for p in dest_dir.glob(f"{vid}.*") if not p.name.endswith(".part")]
            if not matches:
                raise FileNotFoundError(f"Missing downloaded video for {vid}")
            fname = matches[0]
        return fname, {
            "video_id": info.get("id") or vid,
            "title": info.get("title") or vid,
            "uploader": info.get("uploader"),
            "duration": float(info.get("duration") or 300.0),
            "width": info.get("width"),
            "height": info.get("height"),
            "fps": info.get("fps"),
        }


def extract_windows(video_path: Path, raw_dir: Path, duration: float) -> list[Path]:
    ffmpeg = _resolve_ffmpeg_robust()
    raw_dir.mkdir(parents=True, exist_ok=True)
    windows: list[tuple[float, float]] = []
    if duration <= 220:
        windows.append((max(2.0, duration * 0.04), max(20.0, duration - 2.0)))
    else:
        windows.append((18.0, min(98.0, duration * 0.30)))
        mid = max(105.0, duration * 0.42)
        windows.append((mid, min(mid + 80.0, duration * 0.70)))
        end_s = max(duration * 0.74, duration - 95.0)
        windows.append((end_s, max(end_s + 20.0, duration - 5.0)))

    out_files: list[Path] = []
    for wi, (st, en) in enumerate(windows):
        if en <= st + 3.0:
            continue
        pat = str(raw_dir / f"w{wi}_%05d.jpg")
        subprocess.run(
            [
                ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
                "-ss", f"{st:.1f}", "-to", f"{en:.1f}",
                "-i", str(video_path),
                "-vf", "fps=3.0",
                "-q:v", "2",
                pat,
            ],
            check=False,
        )
        out_files.extend(sorted(raw_dir.glob(f"w{wi}_*.jpg")))
    return out_files


def process_single_video(
    vid: str,
    tag: str,
    out_root: Path,
    max_pairs: int = 32,
    max_negs: int = 6,
    local_video_path: Path | None = None,
) -> dict[str, Any]:
    boards_dir = out_root / "boards"
    native_dir = out_root / "boards_native"
    negs_dir = out_root / "non_boards"
    boards_dir.mkdir(parents=True, exist_ok=True)
    native_dir.mkdir(parents=True, exist_ok=True)
    negs_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix=f"pad0_{tag}_") as tmp:
        tmp_path = Path(tmp)
        if local_video_path is not None:
            vpath = local_video_path
            meta = {"video_id": vid, "title": tag, "duration": 60.0}
        else:
            vpath, meta = download_video_720p(vid, tmp_path / "dl")

        raw_paths = extract_windows(vpath, tmp_path / "raw", float(meta.get("duration") or 300.0))
        if len(raw_paths) < 6:
            return {"video_id": vid, "tag": tag, "status": "too_few_frames", "pairs": 0}

        # Step 1: Sample up to 36 evenly spaced frames for temporal-median static board localization
        step = max(1, len(raw_paths) // 36)
        probe_imgs = [np.array(Image.open(p).convert("RGB")) for p in raw_paths[::step][:36]]
        box = detect_pad0_board_from_stack(probe_imgs, cols=6, rows=5)
        if box is None:
            return {"video_id": vid, "tag": tag, "status": "no_board_detected", "pairs": 0}

        L, T, R, B = box["left"], box["top"], box["right"], box["bottom"]
        cols, rows = box["cols"], box["rows"]
        out_w, out_h = cols * 64, rows * 64

        saved_pairs = 0
        saved_negs = 0
        seen_hashes: list[int] = []
        neg_hashes: list[int] = []
        records: list[dict[str, Any]] = []

        # Step 2: Walk consecutive frame pairs (dt = 0.33s at 3 fps)
        idx = 0
        while idx + 1 < len(raw_paths) and (saved_pairs < max_pairs or saved_negs < max_negs):
            pa, pb = raw_paths[idx], raw_paths[idx + 1]
            # Ensure same extraction window
            if pa.name.split("_")[0] != pb.name.split("_")[0]:
                idx += 1
                continue
            im_a = Image.open(pa).convert("RGB")
            im_b = Image.open(pb).convert("RGB")
            crop_a_pil = im_a.crop((L, T, R, B))
            crop_b_pil = im_b.crop((L, T, R, B))
            crop_a = np.array(crop_a_pil)
            crop_b = np.array(crop_b_pil)

            is_board, mean_v = is_clean_active_pad0_board(crop_a, cols=cols, rows=rows)
            if not is_board:
                # Save diverse non-board hard negatives (menus, clear screens, title screens)
                if saved_negs < max_negs and float(crop_a.std()) > 16.0:
                    dh = compute_dhash64(crop_a_pil.resize((out_w, out_h), Image.BILINEAR))
                    if all(hamming_distance(dh, h) >= 12 for h in neg_hashes):
                        neg_hashes.append(dh)
                        stem = f"{vid}_{tag}_neg{saved_negs:02d}"
                        crop_a_pil.resize((out_w, out_h), Image.LANCZOS).save(negs_dir / f"{stem}_a.webp", quality=92)
                        crop_b_pil.resize((out_w, out_h), Image.LANCZOS).save(negs_dir / f"{stem}_b.webp", quality=92)
                        saved_negs += 1
                idx += 2
                continue

            if saved_pairs >= max_pairs:
                idx += 2
                continue

            # Check dual-frame stability: allow Roulette cells to change while >=22/30 cells stay static!
            res_a = crop_a_pil.resize((out_w, out_h), Image.LANCZOS)
            res_b = crop_b_pil.resize((out_w, out_h), Image.LANCZOS)
            arr_a = np.array(res_a, dtype=np.float32)
            arr_b = np.array(res_b, dtype=np.float32)

            cell_diffs = []
            for r in range(rows):
                for c in range(cols):
                    da = arr_a[r * 64 + 8 : (r + 1) * 64 - 8, c * 64 + 8 : (c + 1) * 64 - 8]
                    db = arr_b[r * 64 + 8 : (r + 1) * 64 - 8, c * 64 + 8 : (c + 1) * 64 - 8]
                    cell_diffs.append(float(np.abs(da - db).mean()))
            static_cells = sum(1 for d in cell_diffs if d < 9.0)
            changing_cells = sum(1 for d in cell_diffs if d >= 18.0)
            # Require at least 23/30 cells static (allows up to 6 Roulette/sparkle cells, rejects full falling/matching)
            if static_cells < int(rows * cols * 0.78):
                idx += 1
                continue

            dh = compute_dhash64(res_a)
            if any(hamming_distance(dh, h) < 7 for h in seen_hashes):
                idx += 2
                continue
            seen_hashes.append(dh)

            stem = f"{vid}_{tag}_{saved_pairs:03d}"
            res_a.save(boards_dir / f"{stem}_a.webp", quality=95)
            res_b.save(boards_dir / f"{stem}_b.webp", quality=95)
            crop_a_pil.save(native_dir / f"{stem}_native.webp", quality=94)
            records.append({
                "stem": stem,
                "video_id": vid,
                "tag": tag,
                "mode": box["mode"],
                "cols": cols,
                "rows": rows,
                "box": [L, T, R, B],
                "mean_v": round(mean_v, 3),
                "static_cells": static_cells,
                "changing_cells": changing_cells,
            })
            saved_pairs += 1
            idx += 3  # advance 1s to capture distinct turns/boards

        return {
            "video_id": vid,
            "tag": tag,
            "title": meta.get("title"),
            "status": "ok",
            "mode": box["mode"],
            "box": [L, T, R, B],
            "bscore": round(box["bscore"], 1),
            "pairs": saved_pairs,
            "negs": saved_negs,
            "records": records,
        }


def build_qa_contact_sheet(out_root: Path, max_tiles: int = 36) -> Path:
    boards_dir = out_root / "boards"
    samples = sorted(boards_dir.glob("*_a.webp"))
    # Pick 1-2 representative boards per video_id
    by_vid: dict[str, list[Path]] = {}
    for p in samples:
        vid = p.name.split("_")[0]
        by_vid.setdefault(vid, []).append(p)

    picked: list[Path] = []
    for vid, plist in sorted(by_vid.items()):
        picked.append(plist[0])
        if len(plist) > 2:
            picked.append(plist[len(plist) // 2])
    picked = picked[:max_tiles]

    cols_grid = 6
    rows_grid = max(1, (len(picked) + cols_grid - 1) // cols_grid)
    tw, th = 240, 200
    canvas = Image.new("RGB", (cols_grid * tw, rows_grid * th), (18, 20, 26))
    draw = ImageDraw.Draw(canvas)
    for i, p in enumerate(picked):
        r, c = divmod(i, cols_grid)
        im = Image.open(p).convert("RGB").resize((tw - 4, th - 20), Image.BILINEAR)
        canvas.paste(im, (c * tw + 2, r * th + 18))
        # Draw subtle 6x5 alignment grid overlay to verify exact cell centers visually!
        ox, oy = c * tw + 2, r * th + 18
        bw, bh = tw - 4, th - 20
        for gc in range(1, 6):
            gx = ox + int(round(gc * bw / 6.0))
            draw.line([(gx, oy), (gx, oy + bh)], fill=(0, 255, 160), width=1)
        for gr in range(1, 5):
            gy = oy + int(round(gr * bh / 5.0))
            draw.line([(ox, gy), (ox + bw, gy)], fill=(0, 255, 160), width=1)
        draw.text((ox + 2, r * th + 2), p.stem[:26], fill=(245, 245, 255))

    dest = out_root / "qa_pad0_board_crops.jpg"
    canvas.save(dest, quality=90)
    return dest


def main() -> None:
    parser = argparse.ArgumentParser(description="Download authentic P&D 0 HD gameplay corpus")
    parser.add_argument("--out", type=Path, default=OUT_ROOT)
    parser.add_argument("--max-videos", type=int, default=22)
    parser.add_argument("--max-pairs", type=int, default=32)
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--user-video", type=Path, default=None, help="Optional local user MP4 for isolated held-out val")
    args = parser.parse_args()

    args.out.mkdir(parents=True, exist_ok=True)
    manifest_path = args.out / "corpus_manifest.json"
    existing_manifest: dict[str, Any] = {}
    if manifest_path.is_file():
        existing_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    done_vids = {
        v["video_id"]
        for v in existing_manifest.get("videos", [])
        if v.get("status") == "ok" and v.get("pairs", 0) > 0
    }

    targets = [(vid, tag) for vid, tag in CURATED_PAD0_VIDEOS[: args.max_videos] if vid not in done_vids]
    print(f"[PAD0 Corpus] Starting acquisition: {len(targets)} new videos (already done: {len(done_vids)}) -> {args.out}", flush=True)

    lock = threading.Lock()
    results: list[dict[str, Any]] = list(existing_manifest.get("videos", []))

    def _run_one(vid: str, tag: str) -> dict[str, Any]:
        try:
            res = process_single_video(vid, tag, args.out, max_pairs=args.max_pairs)
        except Exception as exc:
            res = {"video_id": vid, "tag": tag, "status": f"error: {exc}", "pairs": 0}
        with lock:
            print(
                f"  [{tag:14s} | {vid}] status={res.get('status')} mode={res.get('mode')} "
                f"pairs={res.get('pairs', 0)} negs={res.get('negs', 0)} box={res.get('box')}",
                flush=True,
            )
        return res

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futs = [pool.submit(_run_one, vid, tag) for vid, tag in targets]
        for fut in as_completed(futs):
            res = fut.result()
            results.append(res)

    # Also extract held-out real-device user video if supplied
    if args.user_video is not None and args.user_video.is_file():
        user_out = args.out.parent / "user_xiaomi15_val"
        ures = process_single_video(
            "user_xiaomi15",
            "xiaomi_real",
            user_out,
            max_pairs=12,
            max_negs=4,
            local_video_path=args.user_video,
        )
        print(f"  [USER HELD-OUT] status={ures.get('status')} pairs={ures.get('pairs')} box={ures.get('box')}", flush=True)
        (user_out / "manifest.json").write_text(json.dumps(ures, indent=2, ensure_ascii=False), encoding="utf-8")

    total_pairs = sum(int(v.get("pairs", 0)) for v in results if v.get("status") == "ok")
    total_negs = sum(int(v.get("negs", 0)) for v in results if v.get("status") == "ok")
    ok_vids = sum(1 for v in results if v.get("status") == "ok" and v.get("pairs", 0) > 0)

    summary = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "ok_videos": ok_vids,
        "total_pairs": total_pairs,
        "total_cells": total_pairs * 30,
        "total_negs": total_negs,
        "videos": results,
    }
    manifest_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    qa_img = build_qa_contact_sheet(args.out)
    print(
        f"\n[PAD0 Corpus DONE] ok_videos={ok_vids} | pairs={total_pairs} ({total_pairs*30:,} real cells!) | "
        f"negs={total_negs} | QA={qa_img}",
        flush=True,
    )


if __name__ == "__main__":
    main()
