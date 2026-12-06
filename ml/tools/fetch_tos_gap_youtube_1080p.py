#!/usr/bin/env python3
"""
Targeted 1080p YouTube Gap Fetcher & Pure-Viewport Cleaner for ToS 42-Class Enemy Skills
=========================================================================================
Targets the exact Tier-0 / Tier-1 real-data gaps uncovered by `audit_tos_real_enemy_huds.py`
(Puzzle/Strict/Enchanted, 7-Race Shields, Cross/Forbid-Cross/L/T/2x2/3x3, 5-Elem/3-Elem/Light,
Luminous/Starting-Buoy/Char-Terrain, Orb-Protection/Full-Board/Clear-All, Digital-Count/Step/
Group-Size/Max-Orbs, Frozen/Petrified/Odd-Even/Wave1-Kind, and Multi-Enemy waves):

  1. Searches YouTube via `yt-dlp`, strictly deduplicating against all existing `video_id`s in
     `backups/corpus_lake/tos/corpus_registry.sqlite`.
  2. Downloads pure 1080p H.264 video-only `.mp4` into a temporary directory (auto-deleted after
     each video is cleaned -> zero disk bloat!).
  3. Extracts ~85-95 evenly spaced `(t, t + 0.33s)` static pairs spanning the ENTIRE dungeon run
     (Wave 1 -> Boss!) in ONE fast `ffmpeg` pass.
  4. Runs Phase 2 `clean_game_viewport.process_frame_sequence` to save native `768x448` HD
     `battle_hud` + pure `clean_viewports` + `boards_{6x5,6x8}` + QA contact sheets + video-level
     `split_locks` (never touching `golden_holdout`).
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
from typing import Any

import numpy as np
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from ml.tools.clean_game_viewport import process_frame_sequence, resolve_ffmpeg  # noqa: E402
from ml.tools.corpus_registry import CorpusRegistry  # noqa: E402

YTDLP_EXE = REPO_ROOT / "backups" / "phase4_v2_inbox" / ".ocr_venv" / "Scripts" / "yt-dlp.exe"

TARGET_QUERIES: list[tuple[str, str]] = [
    ("puzzle_strict_ench", "神魔之塔 夢魘級 拼圖盾 強化拼圖"),
    ("race_7_shields", "神魔之塔 災厄級 種族符石盾"),
    ("shapes_cross_2x2_lt", "神魔之塔 地獄級 十字盾 田字盾 L字盾"),
    ("forbid_cross_3x3", "神魔之塔 夢魘級 十之詛咒 十字"),
    ("elem5_elem3_light", "神魔之塔 輪迴 五屬強化盾 三屬盾"),
    ("luminous_shield", "神魔之塔 流光符石 夢魘級"),
    ("char_orb_buoy", "神魔之塔 角色符石 地形 夢魘級"),
    ("protect_full_clear", "神魔之塔 護珠盾 首消全版"),
    ("digits_steps_group", "神魔之塔 粒數盾 步數限制"),
    ("frozen_oddeven_lv10", "神魔之塔 挑戰 LV10 凍結 石化"),
    ("light_burst_multienemy", "神魔之塔 夢魘級 光屬性 連擊相等"),
]

# Round 2 targeted queries specifically addressing the 9 zero-real classes + scarce real classes
ROUND2_ENEMY_GAP_QUERIES: list[tuple[str, str]] = [
    ("r2_forbid_cross", "神魔之塔 不可首消十字 通關"),
    ("r2_square_2x2", "神魔之塔 首消田字 夢魘級"),
    ("r2_square_3x3", "神魔之塔 3x3 符石盾 通關"),
    ("r2_max_elem_orbs", "神魔之塔 限消 粒數上限 通關"),
    ("r2_full_board_clear", "神魔之塔 首消全版 夢魘級"),
    ("r2_starting_buoy", "神魔之塔 起動浮標 夢魘級"),
    ("r2_luminous_shield", "神魔之塔 流光符石盾 通關"),
    ("r2_odd_even_combo", "神魔之塔 奇數連擊 偶數連擊 通關"),
    ("r2_frozen_petrified", "神魔之塔 凍結 石化 災厄級"),
    ("r2_l_t_shape", "神魔之塔 L字盾 T字盾 通關"),
    ("r2_step_group_size", "神魔之塔 步數限制 只限4消 通關"),
    ("r2_wave1_column", "神魔之塔 首消異種 縱橫輪轉 通關"),
    ("r2_race_shields", "神魔之塔 種族符石盾 災厄級 通關"),
    ("r2_clear_all_unmatch", "神魔之塔 首消全光 禁咒 災厄級"),
    ("r2_digital_3elem", "神魔之塔 首消粒數盾 三屬強化盾 通關"),
]


def _resolve_ytdlp() -> list[str]:
    if YTDLP_EXE.is_file():
        return [str(YTDLP_EXE)]
    return [sys.executable, "-m", "yt_dlp"]


def _search_youtube(query: str, limit: int = 8) -> list[dict[str, Any]]:
    cmd = [
        *_resolve_ytdlp(),
        "--flat-playlist",
        "--no-warnings",
        "--print",
        "%(id)s\t%(duration)s\t%(title)s",
        f"ytsearch{limit}:{query}",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=45)
    out: list[dict[str, Any]] = []
    if proc.returncode != 0:
        return out
    for line in proc.stdout.splitlines():
        parts = line.split("\t", 2)
        if len(parts) < 3:
            continue
        vid = parts[0].strip()
        try:
            dur = float(parts[1].strip())
        except Exception:
            dur = 0.0
        title = parts[2].strip()
        if not vid or len(vid) < 8:
            continue
        # Keep 2min..16min full dungeon runs (skip Shorts & multi-hour livestreams)
        if 110.0 <= dur <= 960.0:
            out.append({"video_id": vid, "duration": dur, "title": title})
    return out


def _download_1080p_mp4(video_id: str, out_dir: Path) -> Path | None:
    url = f"https://www.youtube.com/watch?v={video_id}"
    out_tmpl = str(out_dir / f"{video_id}.%(ext)s")
    cmd = [
        *_resolve_ytdlp(),
        "--no-playlist",
        "--no-warnings",
        "-f",
        "bestvideo[height<=1080][vcodec^=avc1][ext=mp4]/bestvideo[height<=1080][ext=mp4]/best[height<=1080][ext=mp4]/best[height<=1080]",
        "--print",
        "after_move:filepath",
        "-o",
        out_tmpl,
        url,
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=240)
    if proc.returncode != 0:
        return None
    lines = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]
    if lines and Path(lines[-1]).is_file():
        return Path(lines[-1])
    cands = list(out_dir.glob(f"{video_id}.*"))
    return cands[0] if cands else None


def _sample_full_dungeon_pairs_ffmpeg(video_path: Path, duration_sec: float, target_pairs: int = 85) -> list[np.ndarray]:
    """
    Samples ~`target_pairs` crisp `0.33s`-spaced static frame pairs `(t, t + 0.33s)` evenly across
    the ENTIRE dungeon run (skipping first 8s intro) in ONE fast `ffmpeg` pass!
    """
    ffmpeg = resolve_ffmpeg()
    eff_dur = max(30.0, duration_sec - 12.0)
    stride_sec = max(3.0, eff_dur / float(max(20, target_pairs)))
    stride_n = max(6, int(round(stride_sec * 3.0)))  # at fps=3, 3 frames = 1.0s

    with tempfile.TemporaryDirectory(prefix="ad_yt_pairs_") as tmp:
        out_pat = str(Path(tmp) / "p_%05d.jpg")
        cmd = [
            ffmpeg,
            "-hide_banner",
            "-loglevel",
            "error",
            "-ss",
            "8",
            "-i",
            str(video_path),
            "-vf",
            f"fps=3,select='lt(mod(n,{stride_n}),2)'",
            "-fps_mode",
            "vfr",
            "-frames:v",
            str(target_pairs * 2),
            "-q:v",
            "2",
            out_pat,
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
        if proc.returncode != 0:
            raise RuntimeError(f"ffmpeg failed ({proc.returncode}): {proc.stderr[:240]}")
        files = sorted(Path(tmp).glob("p_*.jpg"))
        return [np.asarray(Image.open(p).convert("RGB")) for p in files]


def fetch_and_clean_gap_videos(
    batch_id: str = "tos_yt_gap_1080p_v4",
    per_query: int = 2,
    max_total_videos: int = 16,
    max_pairs_per_video: int = 38,
    queries_override: list[tuple[str, str]] | None = None,
) -> dict[str, Any]:
    t0 = time.time()
    summary: dict[str, Any] = {
        "batch_id": batch_id,
        "selected": [],
        "processed": [],
        "total_accepted_assets": 0,
    }

    with CorpusRegistry("tos") as reg:
        reg.register_batch(
            batch_id=batch_id,
            source_type="youtube",
            description="Targeted 1080p ToS Tier-0/Tier-1 enemy skill gap corpus (native 768x448 HD HUDs + pure boards)",
        )
        # Collect ALL existing video_ids so we never re-download duplicates
        existing_vids: set[str] = set()
        for r in reg.conn.execute("SELECT video_id, source_id FROM sources").fetchall():
            if r["video_id"]:
                existing_vids.add(str(r["video_id"]))
        for r in reg.conn.execute("SELECT DISTINCT group_id FROM split_locks").fetchall():
            gid = str(r["group_id"] or "")
            if ":" in gid:
                existing_vids.add(gid.split(":")[-1])
        # Also check existing YouTube folder names in legacy inbox
        for p in (REPO_ROOT / "backups" / "phase4_v2_inbox").rglob("*"):
            if p.is_dir() and p.name.startswith("yt_"):
                parts = p.name.split("__")[0].replace("yt_", "")
                if len(parts) == 11:
                    existing_vids.add(parts)

        selected: list[dict[str, Any]] = []
        seen_now = set(existing_vids)
        active_queries = queries_override if queries_override is not None else TARGET_QUERIES
        for tag, q in active_queries:
            if len(selected) >= max_total_videos:
                break
            cands = _search_youtube(q, limit=8)
            added = 0
            for c in cands:
                vid = c["video_id"]
                if vid in seen_now:
                    continue
                seen_now.add(vid)
                selected.append({**c, "tag": tag, "query": q})
                added += 1
                if added >= per_query or len(selected) >= max_total_videos:
                    break
            print(f"[Search {tag:22s}] found={len(cands)} selected={added} (total={len(selected)}/{max_total_videos})", flush=True)

        summary["selected"] = selected

        for idx, item in enumerate(selected, start=1):
            vid = item["video_id"]
            title = item["title"]
            dur = float(item["duration"])
            tag = item["tag"]
            vt0 = time.time()
            print(f"\n[{idx:02d}/{len(selected):02d}] ({tag}) Downloading {vid} ({dur:.0f}s): {title[:65]}", flush=True)

            with tempfile.TemporaryDirectory(prefix=f"ad_dl_{vid}_") as dl_tmp:
                mp4_p = _download_1080p_mp4(vid, Path(dl_tmp))
                if mp4_p is None or not mp4_p.is_file():
                    print(f"  [SKIP] Download failed for {vid}", flush=True)
                    summary["processed"].append({"video_id": vid, "tag": tag, "status": "download_failed"})
                    continue

                mb = mp4_p.stat().st_size / (1024.0 * 1024.0)
                try:
                    frames = _sample_full_dungeon_pairs_ffmpeg(mp4_p, duration_sec=dur, target_pairs=85)
                    res = process_frame_sequence(
                        registry=reg,
                        batch_id=batch_id,
                        source_id=f"yt_{vid}",
                        group_id=f"youtube:{vid}",
                        frames_rgb=frames,
                        source_type="youtube",
                        video_id=vid,
                        title=f"[{tag}] {title}",
                        origin_path=f"https://www.youtube.com/watch?v={vid}",
                        max_pairs=max_pairs_per_video,
                        min_cell_px=38.0,
                        min_sharpness=32.0,
                    )
                    acc = int(res.get("accepted", 0))
                    summary["total_accepted_assets"] += acc
                    res_rec = {
                        "video_id": vid,
                        "tag": tag,
                        "title": title,
                        "mp4_mb": round(mb, 1),
                        "sampled_frames": len(frames),
                        "elapsed_sec": round(time.time() - vt0, 1),
                        **res,
                    }
                    summary["processed"].append(res_rec)
                    print(
                        f"  [OK] {vid} ({mb:.1f} MB, {len(frames)} frames -> accepted={acc}, rejected={res.get('rejected',0)}, "
                        f"grid={res.get('grid')}, cell={res.get('cell_px')}px, {res_rec['elapsed_sec']}s)",
                        flush=True,
                    )
                except Exception as exc:
                    print(f"  [ERROR] {vid}: {exc}", flush=True)
                    summary["processed"].append({"video_id": vid, "tag": tag, "status": f"error: {exc}"})

    summary["elapsed_sec"] = round(time.time() - t0, 1)
    out_p = REPO_ROOT / "ml" / "datasets" / "phase4_v4" / f"{batch_id}_summary.json"
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        f"\n========================================================================\n"
        f"[DONE {batch_id}] videos={len(summary['processed'])} | total_accepted_HD_assets={summary['total_accepted_assets']} | elapsed={summary['elapsed_sec']}s\n"
        f"  Summary: {out_p}\n"
        f"========================================================================",
        flush=True,
    )
    return summary


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Fetch & clean targeted 1080p ToS gap videos into Corpus Lake.")
    ap.add_argument("--batch-id", default="tos_yt_gap_1080p_v4")
    ap.add_argument("--per-query", type=int, default=2)
    ap.add_argument("--max-videos", type=int, default=16)
    ap.add_argument("--max-pairs", type=int, default=38)
    ap.add_argument("--round2", action="store_true", help="Use Round 2 zero-real + scarce enemy-icon gap queries.")
    args = ap.parse_args()
    fetch_and_clean_gap_videos(
        batch_id=args.batch_id,
        per_query=args.per_query,
        max_total_videos=args.max_videos,
        max_pairs_per_video=args.max_pairs,
        queries_override=ROUND2_ENEMY_GAP_QUERIES if args.round2 else None,
    )
