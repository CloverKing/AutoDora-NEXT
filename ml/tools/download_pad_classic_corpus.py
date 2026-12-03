#!/usr/bin/env python3
"""
Classic Puzzle & Dragons (パズル＆ドラゴンズ / 智龙迷城) Dedicated HD Gameplay Corpus Downloader
==============================================================================================

Downloads authentic public Classic Puzzle & Dragons gameplay videos via `yt-dlp` (strictly
filtered to Classic P&D — NEVER mixing in P&D 0 / パズドラゼロ or Tower of Saviors!), uses
temporal-median static-frame edge localization + radial orb-grid periodicity scoring to locate
the exact Classic P&D board bounding box across ALL YouTube canvas formats:
  - Native portrait recordings (e.g. 720x1280, 1080x1920, 1080x2400)
  - Centered portrait P&D gameplay embedded inside 16:9 YouTube canvases with sidebars
  - 6x5 (standard), 7x6 (expanded), and 5x4 (shrunken) grids

Saves clean dual-frame pairs `(t, t+0.33s)` at 64px/cell, native-res crops, and hard negative
non-board frames strictly inside gitignored `backups/pad_classic_training_inbox/`.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
import tempfile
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

OUT_ROOT = REPO_ROOT / "backups" / "pad_classic_training_inbox" / "youtube_corpus_v1"

# Strict Classic P&D authentication filter (rejects P&D 0 / Zero / TOS)
_FORBIDDEN_TITLE_TOKENS = (
    "パズドラゼロ", "パズドラ0", "pad0", "pad 0", "p&d 0", "p&d0",
    "puzzle & dragons 0", "puzzle and dragons 0", "龍族拼圖0", "智龙迷城0",
    "神魔之塔", "tower of saviors",
)


def is_authentic_pad_classic_title(title: str) -> bool:
    tl = (title or "").lower()
    if any(bad in tl for bad in _FORBIDDEN_TITLE_TOKENS):
        return False
    return True


# Curated 24 authentic Classic Puzzle & Dragons gameplay videos:
# Tuple: (video_id, tag, expected_cols, expected_rows, description)
CURATED_PAD_CLASSIC_VIDEOS: list[tuple[str, str, int, int, str]] = [
    # --- Modern 2024-2026 JP 6x5 Endgame (Weakened -, Thorn, Super Blind, Lock, Cloud, Tape, Roulette, Unmatchable) ---
    ("jYaKNNw1Wuo", "jp_shinkyocho_6x5", 6, 5, "JP 新凶兆 星砕の兆龍 (Omegamon endgame)"),
    ("bn9f0r_8-mE", "jp_shinkyocho_fast", 6, 5, "JP 新凶兆 7min clear (Yuukoru)"),
    ("KvKM6QcI9IQ", "jp_shinokucho_6x5", 6, 5, "JP 新億兆 伍窮の億兆龍 (Oga Channel)"),
    ("MDbiGME6EXw", "jp_shinokucho_alt", 6, 5, "JP 新億兆 Bakugo full gimmick clear"),
    ("jlTEytoqLcM", "jp_shinsenju_6x5", 6, 5, "JP 新千手チャレンジ (Rimuru clear)"),
    ("o9xSZk50GDA", "jp_shinsenju_ta", 6, 5, "JP 新千手 TA speedrun"),
    ("nYeOsFOOISU", "jp_urahyakushiki", 6, 5, "JP 裏未知の新星 裏業炎の百龍 (GameWith)"),
    ("xmFUZ6eo2k4", "jp_hyakuryu_farm", 6, 5, "JP 業炎の百龍 Connect-12 farm"),
    # --- Dedicated Classic P&D Special Orb & Gimmick Showcases (Thorn, Nail, Edamame, Bomb, Super Blind, Unmatchable) ---
    ("f0kAzo5Tlso", "jp_all_gimmicks", 6, 5, "JP Thorn+Nail+Edamame+Lock+Plus+Unmatchable showcase"),
    ("LcX_nfJZlzs", "jp_thorn_kyocho", 6, 5, "JP 潰滅の兆龍 Thorn drop dungeon"),
    ("TRdRgkn1IQg", "jp_thorn_un0", 6, 5, "JP 裏零次元の創造主 Thorn + Minus"),
    ("5tjNVtUINyE", "jp_nail_maro", 6, 5, "JP 裏魔廊の支配者 Nail drop team"),
    ("C1FsWUxjiG4", "jp_nail_md2", 6, 5, "JP 四次元の探訪者 Nail loop team"),
    ("nJXA3zpc0Ic", "jp_bomb_lab", 6, 5, "JP Bomb orb lab showcase"),
    ("ZSUWRcY_JYw", "jp_superblind_lv10", 6, 5, "JP 操作検定 Lv10 Super Blind puzzle"),
    ("1Kulh8bc_2w", "jp_superblind_alt", 6, 5, "JP 操作検定 Lv10 Super Blind alt"),
    # --- 7x6 Expanded Classic P&D Boards ---
    ("nJF2wbGi6fE", "jp_7x6_colo", 7, 6, "JP 壊滅極限コロシアム 7x6 Leader Swap"),
    ("HVE8f0JvfPU", "jp_7x6_lilia", 7, 6, "JP 7x6 Leader Swap (Yuukoru)"),
    ("Md-Z_UiU_BU", "jp_7x6_quest", 7, 6, "JP 7x6 Quest Lv30"),
    # --- 5x4 Shrunken Classic P&D Boards ---
    ("qrDRSnyMRGg", "jp_5x4_thoth", 5, 4, "JP Thoth & Sothis 5x4 board"),
    ("KVF-FPMy6No", "jp_5x4_hera", 5, 4, "JP Hera-Ur 5x4 speed farm"),
    # --- Regional EN (jp.gungho.padEN) & HK/TW (jp.gungho.padHT) & Classic Clean Orbs ---
    ("QTbBZwFYVXU", "en_aun1_6x5", 6, 5, "EN Alt. UN1 AUN1 clear (BiraPAD)"),
    ("ppMb-VY-2zU", "en_un5_6x5", 6, 5, "EN UN5 Speed Run (sgt502)"),
    ("rowEY90yhbE", "tw_shura_6x5", 6, 5, "HK/TW 裏修羅 Captain Marvel (6x5)"),
]


def _score_grid_orb_structure(crop_rgb: np.ndarray, cols: int, rows: int) -> float:
    """
    Scores how well a candidate board rectangle aligns with a true `cols x rows` Classic P&D
    orb grid: Classic P&D has dark brown/charcoal checkerboard squares at cell corners and vivid
    circular orbs in cell centers -> strong center-vs-corner saturation & brightness contrast!
    """
    ch_px = 32
    tw, th = cols * ch_px, rows * ch_px
    arr = np.array(Image.fromarray(crop_rgb).resize((tw, th), Image.BILINEAR), dtype=np.float32) / 255.0
    mx = arr.max(axis=2)
    mn = arr.min(axis=2)
    sat = np.where(mx > 1e-5, (mx - mn) / np.maximum(mx, 1e-5), 0.0)
    chroma = mx - mn

    cells_chr = chroma.reshape(rows, ch_px, cols, ch_px).transpose(0, 2, 1, 3).reshape(rows * cols, ch_px, ch_px)
    cells_val = mx.reshape(rows, ch_px, cols, ch_px).transpose(0, 2, 1, 3).reshape(rows * cols, ch_px, ch_px)

    yy, xx = np.ogrid[:ch_px, :ch_px]
    dist2 = (yy - (ch_px - 1) * 0.5) ** 2 + (xx - (ch_px - 1) * 0.5) ** 2
    core_m = dist2 <= (ch_px * 0.33) ** 2
    corner_m = dist2 >= (ch_px * 0.53) ** 2

    core_c = cells_chr[:, core_m].mean(axis=1)
    corner_c = cells_chr[:, corner_m].mean(axis=1)
    core_v = cells_val[:, core_m].mean(axis=1)
    corner_v = cells_val[:, corner_m].mean(axis=1)

    diff_c = core_c - corner_c
    diff_v = core_v - corner_v
    # Classic P&D dark checkerboard corners have noticeably lower V (<0.42) than glowing orb centers
    good_cells = int(((diff_c > 0.12) | ((diff_v > 0.18) & (corner_v < 0.45))).sum())
    frac_good = good_cells / float(rows * cols)
    mean_gain = float(np.clip(diff_c, -0.15, 0.65).mean() + 0.5 * np.clip(diff_v, -0.15, 0.65).mean())
    # Penalize bright white backgrounds at corners (menus/text panels)
    corner_dark_bonus = 0.25 if float(corner_v.mean()) < 0.38 else -0.20
    return mean_gain + 0.75 * frac_good + corner_dark_bonus


def detect_pad_classic_board_from_stack(
    frames_rgb: list[np.ndarray],
    cols: int = 6,
    rows: int = 5,
) -> dict[str, Any] | None:
    """
    Locates the exact Classic P&D board bounding box across portrait OR 16:9 side-barred YouTube
    videos using temporal-median static bezel edge detection + multi-frame orb-grid validation!
    """
    if not frames_rgb:
        return None
    H, W, _ = frames_rgb[0].shape
    scale = min(1.0, 480.0 / max(W, H))
    sw, sh = max(160, int(round(W * scale))), max(160, int(round(H * scale)))
    small_stack = np.stack(
        [np.array(Image.fromarray(f).resize((sw, sh), Image.BILINEAR), dtype=np.float32) for f in frames_rgb],
        axis=0,
    )
    # Temporal median isolates static outer board bezel & phone screen edges while blurring moving orbs
    med = np.median(small_stack, axis=0)
    gray = 0.299 * med[:, :, 0] + 0.587 * med[:, :, 1] + 0.114 * med[:, :, 2]

    # Temporal standard deviation highlights the active gameplay region (board orbs change between turns!)
    tstd = small_stack.std(axis=0).mean(axis=2)

    gy = np.abs(np.diff(gray, axis=0))  # [sh-1, sw]
    gx = np.abs(np.diff(gray, axis=1))  # [sh, sw-1]

    target_ar = rows / float(cols)  # 0.833 for 6x5, 0.857 for 7x6, 0.800 for 5x4
    is_landscape = W > H * 1.08

    # Estimate phone viewport X-span inside 16:9 side-barred videos (or full width for portrait)
    # Classic P&D gameplay is ALWAYS portrait (9:16 to 9:20) — centered (or slightly shifted) in 16:9 videos!
    search_x_ranges: list[tuple[int, int]] = []
    if is_landscape:
        # Scan horizontal activity profile in lower half to locate the portrait phone strip
        lower_act = tstd[int(sh * 0.45) : int(sh * 0.96), :].mean(axis=0)
        # Expected phone width in 16:9 is 25%..50% of video width
        est_pw_min = int(sw * 0.24)
        est_pw_max = int(sw * 0.52)
        best_strip = (int(sw * 0.28), int(sw * 0.72))
        best_act = -1.0
        for pw in range(est_pw_min, est_pw_max, max(4, sw // 60)):
            cs = np.concatenate([[0.0], np.cumsum(lower_act)])
            win_means = (cs[pw:] - cs[:-pw]) / float(pw)
            xi = int(np.argmax(win_means))
            # Prefer strips with sharp static vertical edges at xi and xi+pw
            edge_bonus = float(gx[int(sh * 0.25) : int(sh * 0.92), max(0, xi - 1) : min(sw - 1, xi + 2)].mean()) + \
                         float(gx[int(sh * 0.25) : int(sh * 0.92), max(0, xi + pw - 2) : min(sw - 1, xi + pw + 1)].mean())
            sc = float(win_means[xi]) + 0.35 * edge_bonus
            if sc > best_act:
                best_act = sc
                best_strip = (xi, xi + pw)
        sx0 = max(0, best_strip[0] - int(sw * 0.05))
        sx1 = min(sw, best_strip[1] + int(sw * 0.05))
        search_x_ranges.append((sx0, sx1))
        # Always include center fallback
        search_x_ranges.append((int(sw * 0.20), int(sw * 0.80)))
    else:
        search_x_ranges.append((0, sw))

    # Pick 6 high-saturation probe frames for direct orb-structure validation
    probe_idxs = np.linspace(0, len(frames_rgb) - 1, min(8, len(frames_rgb)), dtype=int)
    probe_frames = [frames_rgb[i] for i in probe_idxs]

    candidates: list[tuple[float, int, int, int, int]] = []
    for x0, x1 in search_x_ranges:
        y0 = int(sh * 0.40)
        y1 = sh
        roi_gx = gx[y0:y1, x0 : min(sw - 1, x1)]
        roi_gy = gy[y0 : min(sh - 1, y1), x0:x1]
        if roi_gx.size == 0 or roi_gy.size == 0:
            continue

        h_prof = roi_gy.mean(axis=1)
        v_prof = roi_gx.mean(axis=0)

        def top_peaks(prof: np.ndarray, lo: int, hi: int, k: int = 8, min_gap: int = 4) -> list[int]:
            hi = min(len(prof), hi)
            if hi <= lo:
                return []
            order = np.argsort(prof[lo:hi])[::-1]
            out: list[int] = []
            for idx in order:
                p = lo + int(idx)
                if all(abs(p - q) >= min_gap for q in out):
                    out.append(p)
                    if len(out) >= k:
                        break
            return out

        rh, rw = roi_gy.shape[0], roi_gx.shape[1]
        top_peaks_y = top_peaks(h_prof, 0, int(rh * 0.45), k=8)
        bot_peaks_y = top_peaks(h_prof, int(rh * 0.60), rh, k=8)
        # Include bottom of frame as candidate for full-bleed phone captures
        if rh - 2 not in bot_peaks_y:
            bot_peaks_y.append(rh - 2)
        left_peaks_x = top_peaks(v_prof, 0, int(rw * 0.30), k=8)
        right_peaks_x = top_peaks(v_prof, int(rw * 0.70), rw, k=8)
        if not is_landscape:
            if 1 not in left_peaks_x:
                left_peaks_x.append(1)
            if rw - 2 not in right_peaks_x:
                right_peaks_x.append(rw - 2)

        for ty in top_peaks_y:
            for by in bot_peaks_y:
                bh = by - ty
                if bh < sh * 0.24:
                    continue
                for lx in left_peaks_x:
                    for rx in right_peaks_x:
                        bw = rx - lx
                        if bw < sh * 0.24:
                            continue
                        ar = bh / float(bw)
                        if abs(ar - target_ar) > 0.065:
                            continue
                        L, T, R, B = x0 + lx, y0 + ty, x0 + rx, y0 + by
                        if R - L < 40 or B - T < 35:
                            continue
                        pad_x = max(2, int(bw * 0.08))
                        pad_y = max(2, int(bh * 0.08))
                        te = float(gy[min(sh - 2, T), L + pad_x : R - pad_x].mean())
                        be = float(gy[min(sh - 2, B), L + pad_x : R - pad_x].mean())
                        le = float(gx[T + pad_y : B - pad_y, min(sw - 2, L)].mean())
                        re = float(gx[T + pad_y : B - pad_y, min(sw - 2, R)].mean())
                        bscore = min(te, be, le, re) + 0.25 * (te + be + le + re)
                        act = float(tstd[T:B, L:R].mean())
                        ar_pen = max(0.25, 1.0 - abs(ar - target_ar) * 5.0)
                        prior_score = (bscore + act * 0.9) * ar_pen
                        candidates.append((prior_score, L, T, R, B))

    if not candidates:
        return None

    # Re-rank top 28 candidates using true multi-frame circular orb-grid structure!
    candidates.sort(key=lambda t: t[0], reverse=True)
    # Deduplicate nearby boxes
    pruned: list[tuple[float, int, int, int, int]] = []
    for cand in candidates:
        _, L, T, R, B = cand
        if all(abs(L - p[1]) + abs(T - p[2]) + abs(R - p[3]) + abs(B - p[4]) > 14 for p in pruned):
            pruned.append(cand)
            if len(pruned) >= 28:
                break

    best: dict[str, Any] | None = None
    for prior_sc, L, T, R, B in pruned:
        L0 = max(0, int(round(L / scale)))
        T0 = max(0, int(round(T / scale)))
        R0 = min(W, int(round(R / scale)))
        B0 = min(H, int(round(B / scale)))
        if R0 - L0 < 150 or B0 - T0 < 120:
            continue
        # Evaluate top-3 frames' orb alignment (ignores 1-2 menu/fade frames)
        orb_scores = sorted(
            (_score_grid_orb_structure(f[T0:B0, L0:R0], cols=cols, rows=rows) for f in probe_frames),
            reverse=True,
        )
        orb_top3 = float(np.mean(orb_scores[: min(3, len(orb_scores))]))
        if orb_top3 < 0.48:
            continue

        # Local fine refinement around (L0, T0, R0, B0) in full-res space (±2.5%) to lock exact cell seams!
        bw0, bh0 = R0 - L0, B0 - T0
        best_ref = (orb_top3, L0, T0, R0, B0)
        for dl_f in (-0.015, 0.0, 0.015):
            for dt_f in (-0.015, 0.0, 0.015):
                for dr_f in (-0.015, 0.0, 0.015):
                    for db_f in (-0.015, 0.0, 0.015):
                        nl = max(0, int(round(L0 + bw0 * dl_f)))
                        nt = max(0, int(round(T0 + bh0 * dt_f)))
                        nr = min(W, int(round(R0 + bw0 * dr_f)))
                        nb = min(H, int(round(B0 + bh0 * db_f)))
                        if nr - nl < 150 or nb - nt < 120:
                            continue
                        ar = (nb - nt) / float(nr - nl)
                        if abs(ar - target_ar) > 0.045:
                            continue
                        s_ref = float(
                            np.mean(
                                sorted(
                                    (_score_grid_orb_structure(f[nt:nb, nl:nr], cols=cols, rows=rows) for f in probe_frames[:5]),
                                    reverse=True,
                                )[:3]
                            )
                        )
                        if s_ref > best_ref[0] + 0.004:
                            best_ref = (s_ref, nl, nt, nr, nb)

        ref_sc, rL, rT, rR, rB = best_ref
        total_sc = ref_sc * 100.0 + prior_sc * 0.25
        if best is None or total_sc > best["score"]:
            best = {
                "score": float(total_sc),
                "orb_align": float(ref_sc),
                "left": rL,
                "top": rT,
                "right": rR,
                "bottom": rB,
                "cols": cols,
                "rows": rows,
                "aspect_ratio": float((rB - rT) / float(rR - rL)),
                "frame_w": W,
                "frame_h": H,
            }
    return best


def is_clean_active_pad_classic_board(crop_rgb: np.ndarray, cols: int = 6, rows: int = 5) -> tuple[bool, float]:
    """
    Verifies a cropped board is a crisp, active-turn Classic P&D board (rejects enemy-turn dimouts,
    victory/menu screens, skyfall mid-clear gaps, and title cards).
    """
    arr = crop_rgb.astype(np.float32) / 255.0
    h, w, _ = arr.shape
    if h < 120 or w < 150:
        return False, 0.0

    mx = arr.max(axis=2)
    mn = arr.min(axis=2)
    chroma = mx - mn
    mean_v = float(mx.mean())
    mean_c = float(chroma.mean())
    # Classic P&D dark checkerboard background pulls mean_v lower than P&D 0 (typically 0.30..0.68)
    if mean_v < 0.24 or mean_c < 0.10:
        return False, mean_v

    cw = w / float(cols)
    ch = h / float(rows)
    filled_cells = 0
    for r in range(rows):
        for c in range(cols):
            y0 = int(r * ch + ch * 0.16)
            y1 = int((r + 1) * ch - ch * 0.16)
            x0 = int(c * cw + cw * 0.16)
            x1 = int((c + 1) * cw - cw * 0.16)
            cell = arr[y0:y1, x0:x1]
            c_chr = float((cell.max(axis=2) - cell.min(axis=2)).mean())
            c_std = float(cell.std())
            # Accepts colored orbs, Jammer, Bomb, and Blind/Super-Blind silhouettes (strong internal edge std)
            if c_chr > 0.11 or c_std > 0.075:
                filled_cells += 1

    if filled_cells < int(rows * cols * 0.80):
        return False, mean_v
    return True, mean_v


def download_video_720p(vid: str, dest_dir: Path) -> tuple[Path, dict[str, Any]]:
    import yt_dlp  # type: ignore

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
        title = info.get("title") or vid
        if not is_authentic_pad_classic_title(title):
            raise ValueError(f"Rejected non-Classic-P&D title: {title}")
        fname = Path(ydl.prepare_filename(info))
        if not fname.exists():
            matches = [p for p in dest_dir.glob(f"{vid}.*") if not p.name.endswith(".part")]
            if not matches:
                raise FileNotFoundError(f"Missing downloaded video for {vid}")
            fname = matches[0]
        return fname, {
            "video_id": info.get("id") or vid,
            "title": title,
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
        windows.append((max(3.0, duration * 0.05), max(20.0, duration - 3.0)))
    else:
        windows.append((25.0, min(105.0, duration * 0.30)))
        mid = max(115.0, duration * 0.45)
        windows.append((mid, min(mid + 80.0, duration * 0.72)))
        end_s = max(duration * 0.75, duration - 95.0)
        windows.append((end_s, max(end_s + 20.0, duration - 6.0)))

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
    cols: int,
    rows: int,
    out_root: Path,
    max_pairs: int = 28,
    max_negs: int = 5,
) -> dict[str, Any]:
    boards_dir = out_root / f"boards_{cols}x{rows}"
    native_dir = out_root / f"boards_native_{cols}x{rows}"
    negs_dir = out_root / "non_boards"
    boards_dir.mkdir(parents=True, exist_ok=True)
    native_dir.mkdir(parents=True, exist_ok=True)
    negs_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix=f"padc_{tag}_") as tmp:
        tmp_path = Path(tmp)
        vpath, meta = download_video_720p(vid, tmp_path / "dl")
        raw_paths = extract_windows(vpath, tmp_path / "raw", float(meta.get("duration") or 300.0))
        if len(raw_paths) < 6:
            return {"video_id": vid, "tag": tag, "grid": f"{cols}x{rows}", "status": "too_few_frames", "pairs": 0}

        step = max(1, len(raw_paths) // 36)
        probe_imgs = [np.array(Image.open(p).convert("RGB")) for p in raw_paths[::step][:36]]
        box = detect_pad_classic_board_from_stack(probe_imgs, cols=cols, rows=rows)
        if box is None:
            return {"video_id": vid, "tag": tag, "grid": f"{cols}x{rows}", "status": "no_board_detected", "pairs": 0}

        L, T, R, B = box["left"], box["top"], box["right"], box["bottom"]
        out_w, out_h = cols * 64, rows * 64

        saved_pairs = 0
        saved_negs = 0
        seen_hashes: list[int] = []
        neg_hashes: list[int] = []
        records: list[dict[str, Any]] = []

        idx = 0
        while idx + 1 < len(raw_paths) and (saved_pairs < max_pairs or saved_negs < max_negs):
            pa, pb = raw_paths[idx], raw_paths[idx + 1]
            if pa.name.split("_")[0] != pb.name.split("_")[0]:
                idx += 1
                continue
            im_a = Image.open(pa).convert("RGB")
            im_b = Image.open(pb).convert("RGB")
            crop_a_pil = im_a.crop((L, T, R, B))
            crop_b_pil = im_b.crop((L, T, R, B))
            crop_a = np.array(crop_a_pil)
            crop_b = np.array(crop_b_pil)

            is_board, mean_v = is_clean_active_pad_classic_board(crop_a, cols=cols, rows=rows)
            if not is_board:
                if saved_negs < max_negs and float(crop_a.std()) > 16.0:
                    dh = compute_dhash64(crop_a_pil.resize((out_w, out_h), Image.BILINEAR))
                    if all(hamming_distance(dh, h) >= 12 for h in neg_hashes):
                        neg_hashes.append(dh)
                        stem = f"{vid}_{tag}_{cols}x{rows}_neg{saved_negs:02d}"
                        crop_a_pil.resize((out_w, out_h), Image.LANCZOS).save(negs_dir / f"{stem}_a.webp", quality=92)
                        crop_b_pil.resize((out_w, out_h), Image.LANCZOS).save(negs_dir / f"{stem}_b.webp", quality=92)
                        saved_negs += 1
                idx += 2
                continue

            if saved_pairs >= max_pairs:
                idx += 2
                continue

            # Reject mid-swipe frames where >40% of board pixels moved dramatically
            diff_ab = float(np.abs(crop_b.astype(np.float32) - crop_a.astype(np.float32)).mean())
            if diff_ab > 34.0:
                idx += 1
                continue

            # Deduplicate identical turns via dHash
            res_a = crop_a_pil.resize((out_w, out_h), Image.LANCZOS)
            dh = compute_dhash64(res_a)
            if any(hamming_distance(dh, h) < 8 for h in seen_hashes):
                idx += 2
                continue

            seen_hashes.append(dh)
            res_b = crop_b_pil.resize((out_w, out_h), Image.LANCZOS)
            stem = f"{vid}_{tag}_{cols}x{rows}_{saved_pairs:03d}"
            pa_out = boards_dir / f"{stem}_a.webp"
            pb_out = boards_dir / f"{stem}_b.webp"
            res_a.save(pa_out, quality=94)
            res_b.save(pb_out, quality=94)
            if saved_pairs < 6:
                crop_b_pil.save(native_dir / f"{stem}_native.webp", quality=92)
            records.append(
                {
                    "stem": stem,
                    "video_id": vid,
                    "tag": tag,
                    "cols": cols,
                    "rows": rows,
                    "frame_a": str(pa_out.relative_to(out_root)),
                    "frame_b": str(pb_out.relative_to(out_root)),
                    "diff_ab": round(diff_ab, 2),
                    "mean_v": round(mean_v, 3),
                }
            )
            saved_pairs += 1
            idx += 3

        return {
            "video_id": vid,
            "tag": tag,
            "grid": f"{cols}x{rows}",
            "title": meta.get("title"),
            "uploader": meta.get("uploader"),
            "status": "ok" if saved_pairs > 0 else "no_clean_boards",
            "box": box,
            "pairs": saved_pairs,
            "negs": saved_negs,
            "records": records,
        }


def build_contact_sheet(out_root: Path, all_records: list[dict[str, Any]]) -> Path | None:
    if not all_records:
        return None
    # Pick 1 representative frame per video (up to 24 tiles -> 6 cols x 4 rows)
    by_vid: dict[str, dict[str, Any]] = {}
    for rec in all_records:
        by_vid.setdefault(rec["video_id"], rec)
    reps = list(by_vid.values())[:24]
    tw, th = 240, 200
    gcols = 6
    grows = (len(reps) + gcols - 1) // gcols
    sheet = Image.new("RGB", (gcols * tw, grows * th), (18, 18, 22))
    draw = ImageDraw.Draw(sheet)
    for i, rec in enumerate(reps):
        r, c = divmod(i, gcols)
        im = Image.open(out_root / rec["frame_b"]).convert("RGB").resize((tw, th), Image.LANCZOS)
        # Overlay subtle grid lines to visually verify 1px alignment!
        d_im = ImageDraw.Draw(im)
        for cc in range(1, rec["cols"]):
            x = int(round(cc * tw / float(rec["cols"])))
            d_im.line([(x, 0), (x, th)], fill=(0, 255, 128), width=1)
        for rr in range(1, rec["rows"]):
            y = int(round(rr * th / float(rec["rows"])))
            d_im.line([(0, y), (tw, y)], fill=(0, 255, 128), width=1)
        sheet.paste(im, (c * tw, r * th))
        draw.rectangle((c * tw, r * th, c * tw + tw, r * th + 16), fill=(0, 0, 0))
        draw.text((c * tw + 4, r * th + 2), f"{rec['tag']} ({rec['cols']}x{rec['rows']})", fill=(255, 240, 120))
    dest = out_root / "qa_pad_classic_contact_sheet.jpg"
    sheet.save(dest, quality=92)
    return dest


def main() -> None:
    parser = argparse.ArgumentParser(description="Download Classic P&D HD YouTube gameplay corpus")
    parser.add_argument("--out", type=Path, default=OUT_ROOT)
    parser.add_argument("--max-pairs", type=int, default=28)
    parser.add_argument("--max-negs", type=int, default=5)
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--limit", type=int, default=0, help="Optional limit on number of curated videos")
    args = parser.parse_args()

    out_root: Path = args.out
    out_root.mkdir(parents=True, exist_ok=True)
    videos = CURATED_PAD_CLASSIC_VIDEOS[: args.limit] if args.limit > 0 else CURATED_PAD_CLASSIC_VIDEOS

    print(f"[pad_classic_corpus] Downloading & extracting {len(videos)} authentic Classic P&D videos -> {out_root}")
    summaries: list[dict[str, Any]] = []
    all_records: list[dict[str, Any]] = []

    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        futs = {
            pool.submit(process_single_video, vid, tag, cols, rows, out_root, args.max_pairs, args.max_negs): (vid, tag)
            for vid, tag, cols, rows, _desc in videos
        }
        for fut in as_completed(futs):
            vid, tag = futs[fut]
            try:
                res = fut.result()
                summaries.append(res)
                recs = res.pop("records", [])
                all_records.extend(recs)
                print(
                    f"  [{res['status']:18s}] {tag:22s} ({res['grid']}) vid={vid} "
                    f"pairs={res.get('pairs', 0):2d} negs={res.get('negs', 0)}"
                )
            except Exception as exc:
                print(f"  [ERROR             ] {tag:22s} vid={vid} -> {exc}")
                summaries.append({"video_id": vid, "tag": tag, "status": f"error: {exc}", "pairs": 0})

    qa_sheet = build_contact_sheet(out_root, all_records)
    manifest = {
        "schema": "pad_classic_youtube_corpus_v1",
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "videos_attempted": len(videos),
        "videos_ok": sum(1 for s in summaries if s.get("status") == "ok"),
        "total_pairs": len(all_records),
        "grid_breakdown": {
            g: sum(1 for r in all_records if f"{r['cols']}x{r['rows']}" == g)
            for g in ("6x5", "7x6", "5x4")
        },
        "qa_sheet": str(qa_sheet) if qa_sheet else None,
        "videos": summaries,
        "records": all_records,
    }
    manifest_path = out_root / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        f"[pad_classic_corpus] DONE: {manifest['videos_ok']}/{len(videos)} videos OK, "
        f"{manifest['total_pairs']} dual-frame pairs ({manifest['grid_breakdown']}), QA={qa_sheet}"
    )


if __name__ == "__main__":
    main()
