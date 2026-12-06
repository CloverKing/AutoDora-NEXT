#!/usr/bin/env python3
"""
Targeted 1080p YouTube Board Gap Harvester & Pure-Viewport Cleaner (`tos_yt_board_gap_1080p_v4`)
================================================================================================
Targets EVERY scarce & brand-new ToS special runestone, board terrain, and corner mark for the
full-coverage 64-dim `#1 BoardMasterV4`:
  - Brand-new in V4: `BLESSED_SHIELD`, `MUSIC_ORB`, `STICKY_CORROSION`, `MIASMA`,
    `CHAR_ORB_TERRAIN`, `LIGHT_PRISON`, `CORRODED`, `WITHERED_VINE`, `SLEEP`, `MUD_SWAMP`,
    and all 6 corner marks (`CHASE`, `GAZE`, `SCORCH_MARK`, `WEATHER_OMEN`, `VOID_MARK`, `POWER_MARK`).
  - Scarce real-domain classes: `SHATTERED`, `FROZEN`, `THORN`, `STORM`, `PUZZLE`, `BURNING_TILE`,
    `BLOODBATH`, `PETRIFIED`, `COAGULATED`, `FOAM`, `BLACK_HOLE`, `QUESTION`, `ELF`.

Pipeline (100% aligned with Corpus Lake governance):
  1. Deduplicates `video_id` against `backups/corpus_lake/tos/corpus_registry.sqlite`.
  2. Downloads 1080p H.264 `.mp4` into temp dir -> immediately deletes raw `.mp4` after cleaning.
  3. Extracts evenly spaced `(t, t+0.33s)` static pairs across the ENTIRE dungeon run (`-fps_mode vfr`).
  4. Runs `clean_game_viewport.process_frame_sequence` to crop PURE game viewport + native `6x5/6x8`
     dual-frame boards + `768x448` HD HUDs + QA contact sheet.
  5. Built-in `#1 BoardMasterV3` col-0 / col-5 `is_rune` symmetry alignment gate automatically flags
     any horizontally drifted streamer side-panel video as `review_status='reject'`!
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import tempfile
import time
from typing import Any

import numpy as np
import onnxruntime as ort
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from ml.tools.clean_game_viewport import process_frame_sequence  # noqa: E402
from ml.tools.corpus_registry import CorpusRegistry  # noqa: E402
from ml.tools.fetch_tos_gap_youtube_1080p import (  # noqa: E402
    _download_1080p_mp4,
    _sample_full_dungeon_pairs_ffmpeg,
    _search_youtube,
)

BOARD_GAP_QUERIES: list[tuple[str, str]] = [
    ("member_starting_buoy", "神魔之塔 起動浮標"),
    ("sticky_orb", "神魔之塔 黏腐"),
    ("trail_corrosion", "神魔之塔 軌跡腐蝕"),
    ("miasma_terrain", "神魔之塔 瘴氣"),
    ("mud_swamp", "神魔之塔 泥沼"),
    ("light_prison_laser", "神魔之塔 連環光牢"),
    ("barrier_terrain", "神魔之塔 結界地型"),
    ("time_reduce_terrain", "神魔之塔 縮時地型"),
    ("storm_terrain", "神魔之塔 暴風"),
    ("shattered_terrain", "神魔之塔 碎裂"),
    ("char_orb_terrain", "神魔之塔 角色符石地型"),
    ("music_orb", "神魔之塔 音樂符石"),
    ("blessed_shield_orb", "神魔之塔 加護符石"),
    ("void_power_marks", "神魔之塔 虛之印記"),
    ("power_mark_qi", "神魔之塔 力的印記"),
    ("frozen_coag_foam", "神魔之塔 凍結符石"),
    ("coagulated_foam", "神魔之塔 凝結符石"),
    ("thorn_burning_blood", "神魔之塔 荊棘符石"),
    ("corroded_vine", "神魔之塔 腐化符石"),
    ("real_6x8_expansion", "神魔之塔 擴充版面 6x8"),
]


ROUND2_GAP_QUERIES: list[tuple[str, str]] = [
    ("member_buoy_r2", "神魔之塔 成員起動浮標"),
    ("starting_buoy_r2", "神魔之塔 起動浮標 通關"),
    ("barrier_terrain_r2", "神魔之塔 結界地型 通關"),
    ("shattered_terrain_r2", "神魔之塔 碎裂地型 通關"),
    ("char_orb_terrain_r2", "神魔之塔 角色符石地型 零石"),
    ("blessed_shield_r2", "神魔之塔 加護符石 零石"),
    ("coagulated_r2", "神魔之塔 凝結符石 零石"),
    ("foam_orb_r2", "神魔之塔 泡沫符石 通關"),
    ("thorn_orb_r2", "神魔之塔 荊棘符石 通關"),
    ("burning_bloodbath_r2", "神魔之塔 燃燒 血浴 通關"),
    ("corroded_r2", "神魔之塔 腐化 零石"),
    ("real_6x8_expand_r2", "神魔之塔 擴充版面"),
    ("real_6x8_weijian_r2", "神魔之塔 違建 通關"),
]


ROUND3_GAP_QUERIES: list[tuple[str, str]] = [
    # High-priority real 6x8 expanded boards (to push pure-real 6x8 from 64 -> 120+ boards!)
    ("real_6x8_r3_a", "神魔之塔 6x8 通關"),
    ("real_6x8_r3_b", "神魔之塔 違建 零石"),
    ("real_6x8_r3_c", "神魔之塔 擴充版面 零石"),
    ("real_6x8_r3_d", "神魔之塔 擴版 災厄級"),
    # High-priority real BLACK_WHITE monochrome boards (to push pure-real mono from 5 -> 15+ boards!)
    ("black_white_r3_a", "神魔之塔 黑白符石 通關"),
    ("black_white_r3_b", "神魔之塔 黑白符石 零石"),
    ("black_white_r3_c", "神魔之塔 雙重黑白 通關"),
    # High-priority #87 Member Starting Buoy across diverse teams
    ("member_buoy_r3_a", "神魔之塔 成員起動浮標 零石"),
    ("member_buoy_r3_b", "神魔之塔 起動浮標 災厄級"),
    ("member_buoy_r3_c", "神魔之塔 起動浮標 地獄級"),
    # Bonus dark full-board BLOOD_DRAIN_LOCKED & ultra-rare zero-count states
    ("blood_drain_r3", "神魔之塔 化血鎖定 通關"),
    ("miasma_r3", "神魔之塔 瘴氣地型 通關"),
    ("mud_swamp_r3", "神魔之塔 泥沼地型 通關"),
    ("corroded_r3", "神魔之塔 腐化符石 通關"),
    ("flame_terrain_r3", "神魔之塔 烈焰地型 通關"),
]


def _check_video_board_alignment(
    sess: ort.InferenceSession,
    board_rows_meta: list[tuple[str, int, int]],
) -> tuple[bool, float, float]:
    """Verifies left-most (col 0) & right-most (col 5) `is_rune` >= 0.94 to catch streamer horizontal drift."""
    sample = board_rows_meta[: min(10, len(board_rows_meta))]
    if not sample:
        return False, 0.0, 0.0
    col0_vals: list[float] = []
    col5_vals: list[float] = []
    in_names = [inp.name for inp in sess.get_inputs()]
    in_name = in_names[0]
    has_tb = "team_bar" in in_names
    zero_tb = np.zeros((1, 6, 72, 384), dtype=np.float32) if has_tb else None
    for p_str, rows, cols in sample:
        p = Path(p_str)
        if not p.is_file() or cols != 6 or rows not in (5, 8):
            continue
        im = Image.open(p).convert("RGB").resize((cols * 64, rows * 64), Image.Resampling.BOX)
        arr = np.transpose(np.asarray(im, dtype=np.float32) / 255.0, (2, 0, 1))
        x6 = np.concatenate([arr, arr], axis=0)[None, ...]
        feeds = {in_name: x6, "team_bar": zero_tb} if has_tb else {in_name: x6}
        probs = sess.run(None, feeds)[0][0]  # [rows*6, 68 or 47]
        grid = probs[:, 0].reshape(rows, cols)
        col0_vals.append(float(grid[:, 0].mean()))
        col5_vals.append(float(grid[:, cols - 1].mean()))
    if not col0_vals:
        return True, 1.0, 1.0
    c0, c5 = float(np.mean(col0_vals)), float(np.mean(col5_vals))
    return (c0 >= 0.94 and c5 >= 0.94), round(c0, 4), round(c5, 4)


def fetch_and_clean_board_gap_videos(
    batch_id: str = "tos_yt_board_gap_1080p_v4",
    per_query: int = 2,
    max_total_videos: int = 40,
    max_pairs_per_video: int = 40,
    queries_override: list[tuple[str, str]] | None = None,
    summary_filename: str = "youtube_board_gap_1080p_summary.json",
) -> dict[str, Any]:
    t0 = time.time()
    summary: dict[str, Any] = {
        "batch_id": batch_id,
        "selected": [],
        "processed": [],
        "total_accepted_clean": 0,
        "total_rejected_drift": 0,
    }

    bm_onnx = REPO_ROOT / "android" / "app" / "src" / "main" / "assets" / "models" / "board_master_v4.onnx"
    if not bm_onnx.is_file():
        bm_onnx = REPO_ROOT / "android" / "app" / "src" / "main" / "assets" / "models" / "board_master_v3.onnx"
    so = ort.SessionOptions()
    so.intra_op_num_threads = 4
    so.enable_mem_pattern = False
    align_sess = ort.InferenceSession(str(bm_onnx), sess_options=so, providers=["CPUExecutionProvider"]) if bm_onnx.is_file() else None

    with CorpusRegistry("tos") as reg:
        reg.register_batch(
            batch_id=batch_id,
            source_type="youtube",
            description="Targeted 1080p ToS full-coverage board special orb/terrain/mark gap corpus (pure viewport + aligned boards)",
        )
        existing_vids: set[str] = set()
        for row in reg.conn.execute("SELECT video_id, source_id FROM sources"):
            for raw in (row[0] or "", row[1] or ""):
                if raw:
                    existing_vids.add(raw)
                    if "yt_" in raw:
                        tok = raw.split("yt_", 1)[1].split("__", 1)[0]
                        if len(tok) >= 8:
                            existing_vids.add(tok)
        for row in reg.conn.execute("SELECT group_id FROM split_locks"):
            gid = row[0] or ""
            if "yt_" in gid:
                tok = gid.split("yt_", 1)[1].split("__", 1)[0]
                if len(tok) >= 8:
                    existing_vids.add(tok)

        print(f"[BoardGap1080p] Existing deduped video IDs in Corpus Lake: {len(existing_vids)}", flush=True)

        chosen: list[dict[str, Any]] = []
        seen_new: set[str] = set()
        active_queries = queries_override if queries_override is not None else BOARD_GAP_QUERIES
        for q_tag, q_str in active_queries:
            if len(chosen) >= max_total_videos:
                break
            cands = _search_youtube(q_str, limit=14)
            picked = 0
            for c in cands:
                vid = c["video_id"]
                if vid in existing_vids or vid in seen_new:
                    continue
                tl = c["title"].lower()
                if any(
                    bad in tl
                    for bad in (
                        "pad", "パズドラ", "智龍", "龍族拼圖", "抽卡", "實測開抽", "直播", "音樂盒",
                        "搶先看", "精屁", "資訊分析", "關卡資訊", "全面分析", "小教室",
                    )
                ):
                    continue
                seen_new.add(vid)
                chosen.append({**c, "query_tag": q_tag, "query": q_str})
                picked += 1
                if picked >= per_query or len(chosen) >= max_total_videos:
                    break
            print(f"  [Search {q_tag:22s}] found={len(cands)} -> selected={picked}", flush=True)

        summary["selected"] = chosen
        print(f"[BoardGap1080p] Total fresh 1080p videos queued: {len(chosen)}", flush=True)

        for idx, item in enumerate(chosen, start=1):
            vid = item["video_id"]
            title = item["title"]
            dur = float(item["duration"])
            q_tag = item["query_tag"]
            print(f"\n[{idx:02d}/{len(chosen):02d}] ({q_tag}) {vid} ({dur:.0f}s) | {title}", flush=True)

            with tempfile.TemporaryDirectory(prefix=f"ad_b1080_{vid}_") as dl_tmp:
                mp4_path = _download_1080p_mp4(vid, Path(dl_tmp))
                if mp4_path is None or not mp4_path.is_file():
                    print("  -> download skipped/failed", flush=True)
                    summary["processed"].append({"video_id": vid, "query_tag": q_tag, "status": "download_failed", "accepted": 0})
                    continue

                mb = mp4_path.stat().st_size / (1024 * 1024)
                try:
                    frames = _sample_full_dungeon_pairs_ffmpeg(mp4_path, dur, target_pairs=88)
                    if len(frames) < 10:
                        print(f"  -> too few frames ({len(frames)})", flush=True)
                        summary["processed"].append({"video_id": vid, "query_tag": q_tag, "status": "too_few_frames", "accepted": 0})
                        continue

                    source_id = f"yt_{vid}"
                    group_id = f"youtube:{vid}"
                    # For 6x8 queries, filter pairs where the board has actually expanded to 6x8 so wave-1 6x5
                    # frames don't outvote the 6x8 layout inside locate_clean_viewport!
                    seq_frames = frames
                    pref_grid = None
                    if "6x8" in q_tag:
                        from ml.tools.extract_tos_dataset import detect_tos_board as _det_tos
                        pairs_6x8: list[np.ndarray] = []
                        for pi in range(0, len(frames) - 1, 2):
                            b_det = _det_tos(frames[pi])
                            if b_det is not None and int(getattr(b_det, "rows", 5)) == 8:
                                pairs_6x8.extend([frames[pi], frames[pi + 1]])
                        if len(pairs_6x8) >= 4:
                            seq_frames = pairs_6x8
                            pref_grid = (6, 8)
                    res = process_frame_sequence(
                        registry=reg,
                        batch_id=batch_id,
                        source_id=source_id,
                        group_id=group_id,
                        frames_rgb=seq_frames,
                        source_type="youtube",
                        video_id=vid,
                        title=f"[{q_tag}] {title}",
                        origin_path=f"https://www.youtube.com/watch?v={vid}",
                        preferred_grid=pref_grid,
                        max_pairs=max_pairs_per_video,
                        min_cell_px=38.0,
                        min_sharpness=32.0,
                    )
                    acc = int(res.get("accepted", 0))
                    cell_px = res.get("cell_px")

                    # Built-in col-0 / col-5 pixel-alignment verification gate!
                    aligned = True
                    c0, c5 = 1.0, 1.0
                    if acc > 0 and align_sess is not None:
                        rows_meta = [
                            (r[0], int(r[1] or 5), int(r[2] or 6))
                            for r in reg.conn.execute(
                                "SELECT board_a_path, rows, cols FROM assets WHERE batch_id=? AND group_id=? AND board_a_path!=''",
                                (batch_id, group_id),
                            ).fetchall()
                        ]
                        aligned, c0, c5 = _check_video_board_alignment(align_sess, rows_meta)
                        if not aligned:
                            reg.conn.execute(
                                "UPDATE assets SET review_status='reject' WHERE batch_id=? AND group_id=?",
                                (batch_id, group_id),
                            )
                            reg.conn.commit()
                            summary["total_rejected_drift"] += acc
                            print(
                                f"  -> {mb:.1f}MB | DRIFT REJECTED (col0={c0}, col5={c5} < 0.94) | rejected={acc}",
                                flush=True,
                            )
                        else:
                            summary["total_accepted_clean"] += acc
                            print(
                                f"  -> {mb:.1f}MB | ALIGNED OK (col0={c0}, col5={c5}) | accepted={acc} | cell={cell_px}px | QA={res.get('qa_grid')}",
                                flush=True,
                            )
                    else:
                        print(f"  -> {mb:.1f}MB | accepted={acc} | reason={res.get('reason')}", flush=True)

                    summary["processed"].append(
                        {
                            "video_id": vid,
                            "query_tag": q_tag,
                            "title": title,
                            "status": "ok" if (acc > 0 and aligned) else ("drift_rejected" if not aligned else res.get("status", "empty")),
                            "accepted": acc if aligned else 0,
                            "col0_rune": c0,
                            "col5_rune": c5,
                            "cell_px": cell_px,
                            "qa_grid": res.get("qa_grid"),
                        }
                    )
                except Exception as exc:
                    print(f"  -> error: {exc}", flush=True)
                    summary["processed"].append({"video_id": vid, "query_tag": q_tag, "status": f"error:{exc}", "accepted": 0})

    summary["elapsed_sec"] = round(time.time() - t0, 1)
    out_p = REPO_ROOT / "ml" / "datasets" / "phase4_v4" / summary_filename
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        f"\n[DONE BoardGap1080p] clean_aligned_assets={summary['total_accepted_clean']} "
        f"(drift_rejected={summary['total_rejected_drift']}) | elapsed={summary['elapsed_sec']}s | {out_p}",
        flush=True,
    )
    return summary


def main() -> int:
    ap = argparse.ArgumentParser(description="Harvest & clean targeted 1080p ToS board gap videos into Corpus Lake.")
    ap.add_argument("--batch-id", type=str, default="tos_yt_board_gap_1080p_v4")
    ap.add_argument("--round2", action="store_true", help="Run Round 2 gap-fill queries only")
    ap.add_argument("--round3", action="store_true", help="Run Round 3 targeted 6x8 / monochrome / buoy / rare queries")
    ap.add_argument("--per-query", type=int, default=2)
    ap.add_argument("--max-total-videos", type=int, default=40)
    ap.add_argument("--max-pairs-per-video", type=int, default=40)
    args = ap.parse_args()
    if args.round3:
        bid = args.batch_id if args.batch_id != "tos_yt_board_gap_1080p_v4" else "tos_yt_board_gap_round3_1080p_v4"
        fetch_and_clean_board_gap_videos(
            batch_id=bid,
            per_query=args.per_query,
            max_total_videos=args.max_total_videos,
            max_pairs_per_video=args.max_pairs_per_video,
            queries_override=ROUND3_GAP_QUERIES,
            summary_filename="youtube_board_gap_round3_summary.json",
        )
    elif args.round2:
        bid = args.batch_id if args.batch_id != "tos_yt_board_gap_1080p_v4" else "tos_yt_board_gap_round2_1080p_v4"
        fetch_and_clean_board_gap_videos(
            batch_id=bid,
            per_query=args.per_query,
            max_total_videos=args.max_total_videos,
            max_pairs_per_video=args.max_pairs_per_video,
            queries_override=ROUND2_GAP_QUERIES,
            summary_filename="youtube_board_gap_round2_summary.json",
        )
    else:
        fetch_and_clean_board_gap_videos(
            batch_id=args.batch_id,
            per_query=args.per_query,
            max_total_videos=args.max_total_videos,
            max_pairs_per_video=args.max_pairs_per_video,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
