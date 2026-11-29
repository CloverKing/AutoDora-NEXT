#!/usr/bin/env python3
"""
Step 2.2 — Targeted `1080p60` Long-Tail Sparse Mechanic YouTube Corpus Downloader (V3)
======================================================================================
Acquires ~25-35 high-bitrate `1080p60` (`height >= 1080`) Tower of Saviors gameplay videos
specifically targeting the sparsest V3 long-tail mechanics:
  - 10 sparse board hazards & terrains (`暴风 / 荆棘钢线 / 方形冻结 / 燃烧地形 / 灼热地形 /
    碎裂地形 / 拼图框 / 石化 / 血浴地形 / 黑洞地形` + bright-base `神族/兽族/机械族` medallions)
  - Newly separated V3 shields (`正方 3x3 / 十之诅咒 / 单属消珠上限 / 奇偶连击 / 符石加护 / 6x8 违建`)

Key upgrades over v1 downloader:
  1. Strictly prioritizes `1080p60` (`height>=1080, fps>=50`) streams so `#2 BadgeMicroNet-XL`
     and `#3 EnemyIconNetV3-XL` (`512x288`) get crisp native pixel fidelity!
  2. Preserves **BOTH**:
       - `boards/{stem}_{a,b}.webp` (`384x320` aligned 6x5 pair)
       - `boards_native/{stem}_native.webp` (full native `1080p` board crop for zero-upscale `64x64` micro patches!)
       - `upper_strips/{stem}_strip.webp` (`512x288` native box-downsampled upper battle strip!)
       - `enemy_popups/{stem}_popup.webp` (dark long-press enemy skill modal)
  3. Writes strictly into isolated `backups/phase4_v2_inbox/youtube_v3_longtail_1080p60/` —
     NEVER touches or locks `annotations.sqlite` while the user is actively annotating!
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
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "ml" / "tools"))
_OCR_SITE = REPO_ROOT / "backups" / "phase4_v2_inbox" / ".ocr_venv" / "Lib" / "site-packages"
if _OCR_SITE.is_dir() and str(_OCR_SITE) not in sys.path:
    sys.path.append(str(_OCR_SITE))

from download_broad_youtube_corpus import (  # noqa: E402
    collect_all_known_video_ids,
    detect_refined_board_coords,
    has_6x5_grid_periodicity,
    is_dark_enemy_skill_modal,
)
from extract_tos_dataset import find_game_column_span, sanitize_tag, search_youtube  # noqa: E402
from extract_youtube_frames import compute_dhash64, hamming_distance  # noqa: E402
from ml.tools.v3_annotator.prelabel_engine import _resolve_ffmpeg_robust  # noqa: E402

OUT_ROOT = REPO_ROOT / "backups" / "phase4_v2_inbox" / "youtube_v3_longtail_1080p60"

LONGTAIL_V3_QUERIES: list[tuple[str, str, str | None]] = [
    # 1. Sparsest Overlays (`STORM`, `SHATTERED`, `PUZZLE`, `BURNING`, `SCORCHING`, `BLOODBATH`, `BLACK_HOLE`)
    ("v3_storm_shattered", "神魔之塔 暴風 碎裂 災厄級 通關", None),
    ("v3_storm_shattered", "神魔之塔 暴風地型 地獄級 0石", None),
    ("v3_puzzle_strict", "神魔之塔 嚴格拼圖盾 強化拼圖 災厄級", None),
    ("v3_burning_scorching", "神魔之塔 燃燒地型 灼熱地型 夢魘級", None),
    ("v3_bloodbath_blackhole", "神魔之塔 血浴地型 黑洞地型 災厄級", None),
    # 2. Sparsest Hazards (`THORN`, `FROZEN`, `PETRIFIED`, `COAGULATED`, `FOAM`, `MAGIC_ORB`, `BLOOD_THORN`)
    ("v3_thorn_frozen", "神魔之塔 荊棘符石 凍結符石 災厄級", None),
    ("v3_thorn_frozen", "神魔之塔 鋼線符石 冰封符石 通關", None),
    ("v3_petrified_coag", "神魔之塔 石化符石 雙重凝結 災厄級", None),
    ("v3_foam_magic_blood", "神魔之塔 泡沫符石 魔力符石 刺血符石", None),
    # 3. Bright-base God / Beast / Machina / Elf Race Runestone Leaders
    ("v3_race_god_light", "神魔之塔 光神隊 神族符石 災厄級", "GOD"),
    ("v3_race_god_light", "神魔之塔 帝鴻 純神隊 通關", "GOD"),
    ("v3_race_beast_machina", "神魔之塔 獸隊 獸族符石 2025 通關", "BEAST"),
    ("v3_race_beast_machina", "神魔之塔 機械族符石 機械隊 2025", "MACHINA"),
    # 4. Newly separated V3 Shield Icons (`SQUARE_3X3`, `FORBID_CROSS`, `ORB_PROTECTION`, `ODD_EVEN`, `MAX_ELEM_ORBS`)
    ("v3_new_shields", "神魔之塔 九宮盾 正方盾 災厄級", None),
    ("v3_new_shields", "神魔之塔 十之詛咒 符石加護 通關", None),
    ("v3_new_shields", "神魔之塔 奇數連擊盾 偶數連擊盾 地獄級", None),
    ("v3_new_shields", "神魔之塔 單屬消珠上限 同屬連擊相等 災厄級", None),
    # 5. 6x8 Expanded Weijian & Multi-Monster Boss Strips
    ("v3_weijian_6x8", "神魔之塔 6x8 違建 災厄級 2025", None),
    ("v3_multimonster_strip", "神魔之塔 雙血 多怪 災厄級 通關", None),
]


def download_1080p60_video(url: str, dest_dir: Path) -> tuple[Path, dict[str, Any]]:
    import yt_dlp  # type: ignore

    dest_dir.mkdir(parents=True, exist_ok=True)
    ydl_opts: dict[str, Any] = {
        "format": (
            "bestvideo[ext=mp4][height>=1080][height<=1440][fps>=50]/"
            "bestvideo[height>=1080][height<=1440][fps>=50]/"
            "bestvideo[ext=mp4][height>=1080][height<=1440]/"
            "bestvideo[height>=720][height<=1440]/"
            "best[height<=1440]/best"
        ),
        "outtmpl": str(dest_dir / "%(id)s.%(ext)s"),
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "concurrent_fragment_downloads": 4,
        "retries": 2,
        "socket_timeout": 20,
    }
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=True)
        fname = Path(ydl.prepare_filename(info))
        if not fname.exists():
            matches = list(dest_dir.glob(f"{info['id']}.*"))
            if not matches:
                raise FileNotFoundError(f"Missing video file for {url}")
            fname = matches[0]
        return fname, {
            "video_id": info.get("id"),
            "title": info.get("title"),
            "uploader": info.get("uploader"),
            "webpage_url": info.get("webpage_url") or url,
            "duration": float(info.get("duration") or 180.0),
            "width": info.get("width"),
            "height": info.get("height"),
            "fps": info.get("fps"),
        }


def extract_windows_ffmpeg(video_path: Path, raw_dir: Path, duration: float) -> list[Path]:
    ffmpeg = _resolve_ffmpeg_robust()
    raw_dir.mkdir(parents=True, exist_ok=True)
    windows: list[tuple[float, float]] = []
    if duration <= 200:
        windows.append((max(0.0, min(8.0, duration * 0.05)), max(25.0, duration - 3.0)))
    else:
        windows.append((14.0, min(88.0, duration * 0.34)))
        mid_s = max(92.0, duration * 0.45)
        windows.append((mid_s, min(mid_s + 72.0, duration * 0.72)))
        boss_s = max(duration * 0.75, duration - 95.0)
        windows.append((boss_s, max(boss_s + 20.0, duration - 5.0)))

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


def process_native_dual_pairs(raw_paths: list[Path], batch_dir: Path, max_pairs: int = 20) -> dict[str, int]:
    boards_dir = batch_dir / "boards"
    native_dir = batch_dir / "boards_native"
    strips_dir = batch_dir / "upper_strips"
    popups_dir = batch_dir / "enemy_popups"

    seen_board_hashes: list[int] = []
    seen_popup_hashes: list[int] = []
    cached_coords: tuple[int, int, int, int, int, int] | None = None

    kept_pairs = 0
    kept_popups = 0
    idx = 0
    n = len(raw_paths)

    while idx + 1 < n and kept_pairs < max_pairs:
        pa, pb = raw_paths[idx], raw_paths[idx + 1]
        if pa.name[:3] != pb.name[:3]:
            idx += 1
            continue
        try:
            ima = Image.open(pa).convert("RGB")
        except Exception:
            idx += 1
            continue

        vx0_p, vx1_p = find_game_column_span(np.asarray(ima))
        vp_a = ima.crop((vx0_p, 0, vx1_p, ima.height))
        if kept_popups < 4 and is_dark_enemy_skill_modal(np.asarray(vp_a)):
            hp = compute_dhash64(vp_a)
            if all(hamming_distance(hp, prev) > 6 for prev in seen_popup_hashes):
                popups_dir.mkdir(parents=True, exist_ok=True)
                vp_a.save(popups_dir / f"popup_{kept_popups:02d}_{hp:016x}.webp", format="WEBP", quality=92)
                seen_popup_hashes.append(hp)
                kept_popups += 1
            idx += 3
            continue

        coords = None
        if cached_coords is not None:
            x0, y0, x1, y1, vx0, vx1 = cached_coords
            if x1 <= ima.width and y1 <= ima.height:
                cand_a = np.asarray(ima.crop((x0, y0, x1, y1)).resize((384, 320), Image.Resampling.BILINEAR), dtype=np.uint8)
                if has_6x5_grid_periodicity(cand_a)[0]:
                    coords = cached_coords
        if coords is None:
            coords = detect_refined_board_coords(ima)
            if coords is not None:
                cached_coords = coords
        if coords is None:
            idx += 2
            continue

        x0, y0, x1, y1, vx0, vx1 = coords
        native_crop_a = ima.crop((x0, y0, x1, y1))
        ba_pil = native_crop_a.resize((384, 320), Image.Resampling.BOX)
        ha = compute_dhash64(ba_pil)
        if any(hamming_distance(ha, prev) <= 5 for prev in seen_board_hashes):
            idx += 2
            continue

        try:
            imb = Image.open(pb).convert("RGB")
        except Exception:
            idx += 2
            continue

        bb_pil = imb.crop((x0, y0, x1, y1)).resize((384, 320), Image.Resampling.BOX)
        hb = compute_dhash64(bb_pil)
        if hamming_distance(ha, hb) > 4:
            idx += 1
            continue
        if not has_6x5_grid_periodicity(np.asarray(bb_pil, dtype=np.uint8))[0]:
            idx += 1
            continue

        boards_dir.mkdir(parents=True, exist_ok=True)
        native_dir.mkdir(parents=True, exist_ok=True)
        strips_dir.mkdir(parents=True, exist_ok=True)

        stem = f"p{kept_pairs:03d}_{ha:016x}"
        ba_pil.save(boards_dir / f"{stem}_a.webp", format="WEBP", quality=93)
        bb_pil.save(boards_dir / f"{stem}_b.webp", format="WEBP", quality=93)
        if native_crop_a.width >= 480:
            native_crop_a.save(native_dir / f"{stem}_native.webp", format="WEBP", quality=94)

        # Native aspect-preserving upper enemy icon strip (`[0.04..0.96] x [0.08..0.42]` -> `512x288` BOX)
        vp = ima.crop((x0, 0, x1, ima.height))
        vw, vh = vp.size
        st_crop = vp.crop((int(vw * 0.04), int(vh * 0.08), int(vw * 0.96), int(vh * 0.42))).resize(
            (512, 288), Image.Resampling.BOX
        )
        st_crop.save(strips_dir / f"{stem}_strip.webp", format="WEBP", quality=94)

        seen_board_hashes.append(ha)
        kept_pairs += 1
        idx += 3

    return {"pairs_6x5": kept_pairs, "popups": kept_popups}


def run_acquisition(target_videos: int = 28, workers: int = 3, max_per_query: int = 2) -> dict[str, Any]:
    OUT_ROOT.mkdir(parents=True, exist_ok=True)
    seen_ids = collect_all_known_video_ids()
    # Also include already-downloaded videos in OUT_ROOT for seamless resume
    for mf in OUT_ROOT.rglob("metadata.json"):
        try:
            d = json.loads(mf.read_text(encoding="utf-8"))
            vid = (d.get("source") or {}).get("video_id")
            if vid:
                seen_ids.add(str(vid))
        except Exception:
            pass

    candidates: list[tuple[str, str, str | None, dict[str, Any]]] = []
    for dim, query, race_hint in LONGTAIL_V3_QUERIES:
        if len(candidates) >= target_videos + 10:
            break
        try:
            hits = search_youtube(query, max_results=max_per_query * 4)
        except Exception as exc:
            print(f"[WARN] Search failed for '{query}': {exc}", flush=True)
            continue
        added_q = 0
        for h in hits:
            vid = str(h.get("id") or "")
            dur = float(h.get("duration") or 0.0)
            # Keep crisp 45s..900s gameplay runs (skip 3-hour livestreams)
            if not vid or vid in seen_ids or dur < 35 or dur > 960:
                continue
            seen_ids.add(vid)
            candidates.append((dim, query, race_hint, h))
            added_q += 1
            if added_q >= max_per_query:
                break

    candidates = candidates[:target_videos]
    print(f"[PLAN] Queued {len(candidates)} new 1080p60 long-tail candidate videos -> {OUT_ROOT}", flush=True)

    stats_lock = threading.Lock()
    done_videos = 0
    tot_pairs = 0
    tot_popups = 0

    def _worker(job: tuple[str, str, str | None, dict[str, Any]]) -> None:
        nonlocal done_videos, tot_pairs, tot_popups
        dim, query, race_hint, hit = job
        vid = str(hit["id"])
        url = hit.get("url") or f"https://www.youtube.com/watch?v={vid}"
        batch_dir = OUT_ROOT / dim / f"{vid}_{sanitize_tag(hit.get('title', vid))[:28]}"
        if (batch_dir / "metadata.json").is_file():
            return
        with tempfile.TemporaryDirectory(prefix=f"tos_v3_{vid}_") as td:
            tpath = Path(td)
            try:
                vfile, vmeta = download_1080p60_video(url, tpath / "dl")
                raw_frames = extract_windows_ffmpeg(vfile, tpath / "raw", float(vmeta.get("duration") or 180.0))
                counts = process_native_dual_pairs(raw_frames, batch_dir, max_pairs=20)
                if counts["pairs_6x5"] == 0 and counts["popups"] == 0:
                    if batch_dir.exists():
                        shutil.rmtree(batch_dir, ignore_errors=True)
                    return
                batch_dir.mkdir(parents=True, exist_ok=True)
                meta_doc = {
                    "schema_version": 3,
                    "extracted_at": datetime.now(timezone.utc).isoformat(),
                    "dimension": dim,
                    "query": query,
                    "verified_race_hint": race_hint,
                    "source": vmeta,
                    "counts": counts,
                }
                (batch_dir / "metadata.json").write_text(json.dumps(meta_doc, ensure_ascii=False, indent=2), encoding="utf-8")
                with stats_lock:
                    done_videos += 1
                    tot_pairs += counts["pairs_6x5"]
                    tot_popups += counts["popups"]
                    print(
                        f"  [OK #{done_videos}] {vid} ({vmeta.get('width')}x{vmeta.get('height')}@{vmeta.get('fps')}fps) "
                        f"-> +{counts['pairs_6x5']} pairs, +{counts['popups']} popups | {vmeta.get('title', '')[:38]}",
                        flush=True,
                    )
            except Exception as exc:
                print(f"  [SKIP] {vid}: {exc}", flush=True)

    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = [ex.submit(_worker, j) for j in candidates]
        for f in as_completed(futs):
            _ = f.result()

    # Summarize entire `OUT_ROOT`
    all_metas = list(OUT_ROOT.rglob("metadata.json"))
    sum_pairs = 0
    sum_popups = 0
    for mf in all_metas:
        try:
            c = json.loads(mf.read_text(encoding="utf-8")).get("counts", {})
            sum_pairs += int(c.get("pairs_6x5", 0))
            sum_popups += int(c.get("popups", 0))
        except Exception:
            pass
    summary = {
        "total_videos": len(all_metas),
        "total_native_pairs_6x5": sum_pairs,
        "total_popups": sum_popups,
        "out_root": str(OUT_ROOT),
    }
    (OUT_ROOT / "corpus_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[DONE] V3 Long-Tail 1080p60 Corpus: {summary}", flush=True)
    return summary


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--target-videos", type=int, default=28)
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--max-per-query", type=int, default=2)
    args = ap.parse_args()
    run_acquisition(target_videos=args.target_videos, workers=args.workers, max_per_query=args.max_per_query)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
