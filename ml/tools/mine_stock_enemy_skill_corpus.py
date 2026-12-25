#!/usr/bin/env python3
"""
Stock Enemy-Skill Corpus & Legacy Video Re-Mining Pipeline (`ml/tools/mine_stock_enemy_skill_corpus.py`)
========================================================================================================
Implements Phase 3 Module J of the 141-Item ToS Enemy Skill Audit Plan:

  - **Strict `AGENTS.md` Policy Enforcement**:
      1. **100% Full-Screen `⓪ -> ① -> ②` Closed Loop**: ONLY enqueues full-screen battle frame pairs
         as Stage-1 `RAW_SCENE` (`status='PENDING', crop_verified=0, label_verified=0`).
      2. **Explicitly SKIPS `legacy_tos_yt_longtail_1080p`** (337 strip-only images without full viewports).
      3. **Zero Unverified Pseudo-Labels**: NEVER marks any mined sample as `REVIEWED` or `AUTO_GREEN`.
      4. **Zero Destructive File Deletion**: Reports redundant duplicate `.mp4` copies ONLY without
         deleting any raw user recording.
      5. **SHA-256 + `dHash64` Cross-DB Deduplication & Zero-Leakage `split_locks`**: Skips duplicates
         (HUD Hamming distance `<= 6`) and never touches `golden_holdout` locked videos.

  - **Batch P1 (`--p1`)**:
      - P1a: Curated high-diversity full-screen pairs (`~300–450` pairs) from the 5 dormant `v4` 1080p
        corpus_lake batches (`tos_yt_gap_1080p_v4`, `tos_yt_enemy_gap_r2_1080p_v4`,
        `tos_yt_board_gap_1080p_v4`, `tos_yt_board_gap_round2_1080p_v4`,
        `tos_yt_board_gap_round3_1080p_v4`), prioritized by 0-sample enemy skill topics & distinct
        enemy waves (`hud_dhash64` Hamming > 6).
      - P1b: Curated full-screen screenshots from `backups/user_training_media/20261125_yt_*`
        (`batch2`, `batch3`, `verified_batch`; excluding `*_orbs` board crops & contact sheets).
  - **Batch P2 (`--p2`)**:
      - Re-mines the 18 high-value stock `.mp4` videos (2 zero-pass YouTube long videos, 3 never-ingested
        clips, 1 zero-pass phone recording, 12 `>=50s` long phone recordings) using Smart Sampler V2
        (pre-calculation AutoDora overlay rewind + 16:9 sidebar crop + full-length wave plateau scan),
        enqueuing ONLY newly discovered clean non-duplicate waves (`dHash64` Hamming > 6 vs existing DB).
  - **Outputs**:
      - Visual QA contact sheets (`qa_p1_corpus_lake_sample.jpg`, `qa_p1_20261125_sample.jpg`,
        `qa_p2_remine_sample.jpg`) under gitignored `backups/corpus_lake/tos/user_media_staging/stock_mine_<YYYYMMDD>/`.
      - `duplicate_mp4_report.json` (read-only audit of all duplicate `.mp4` copies across `backups/`).
      - `batch_p3_gap_report.json` (updated 128-item verified coverage & `<5`-sample target list for Batch P3).
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import sys
from typing import Any

import numpy as np
from PIL import Image, ImageDraw

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from ml.tools.clean_game_viewport import (  # noqa: E402
    compute_laplacian_sharpness,
    dhash64_hex,
    locate_clean_viewport,
    resolve_ffmpeg,
    verify_tos_turn_gap_and_crop,
)
from ml.tools.corpus_registry import CorpusRegistry, hamming_hex64  # noqa: E402
from ml.tools.ingest_user_game_media import (  # noqa: E402
    _classify_region_cleanliness,
    _detect_popup_modal,
)
from ml.tools.smart_video_sampler import (  # noqa: E402
    frame_has_autodora_board_overlay,
    smart_extract_video_pairs,
)
from ml.tools.v3_annotator.db import AnnotatorDB  # noqa: E402
from ml.tools.v3_annotator.prelabel_engine import enqueue_raw_frame_pair_into_db  # noqa: E402
from ml.tools.v3_annotator.schema_v3 import ENEMY_ICON_UI_CATALOG  # noqa: E402

DEFAULT_WB_DB = REPO_ROOT / "ml" / "datasets" / "v3_annotator_workspace" / "annotations.sqlite"
DEFAULT_LAKE_DB = REPO_ROOT / "backups" / "corpus_lake" / "tos" / "corpus_registry.sqlite"
DEFAULT_STAGING_ROOT = REPO_ROOT / "backups" / "corpus_lake" / "tos" / "user_media_staging"

# 5 Full-Screen 1080p Corpus Lake V4 Batches (EXPLICITLY EXCLUDES `legacy_tos_yt_longtail_1080p`!)
P1_V4_CORPUS_BATCHES: tuple[str, ...] = (
    "tos_yt_gap_1080p_v4",
    "tos_yt_enemy_gap_r2_1080p_v4",
    "tos_yt_board_gap_1080p_v4",
    "tos_yt_board_gap_round2_1080p_v4",
    "tos_yt_board_gap_round3_1080p_v4",
)
EXPLICITLY_SKIPPED_BATCHES: tuple[str, ...] = ("legacy_tos_yt_longtail_1080p",)

# Full-screen 20261125 user-curated screenshot folders (excludes `*_orbs` pure-board crops!)
P1_20261125_DIRS: tuple[str, ...] = (
    "20261125_yt_user_batch2",
    "20261125_yt_user_batch3",
    "20261125_yt_verified_batch",
)

# 18 High-Value Stock .mp4 Videos for Batch P2 Smart Sampler V2 Re-Mining (Module J.2)
P2_TARGET_VIDEO_TOKENS: list[tuple[str, str, str]] = [
    # (match_token, origin, group_label)
    ("zPCpN96MTy4", "youtube_download", "zero_pass_yt_long"),
    ("Gr1KcGucXs8", "youtube_download", "zero_pass_yt_long"),
    ("media_1796546251915_3ad18497", "chat_attachment", "never_ingested_clip"),
    ("media_1795318295889_6d70f8df", "chat_attachment", "never_ingested_clip"),
    ("AutoDora_20261207_095357", "phone_pull", "never_ingested_clip"),
    ("AutoDora_20261207_095533", "phone_pull", "zero_pass_phone"),
    ("AutoDora_20261206_092255", "phone_pull", "long_phone_remine"),
    ("AutoDora_20261206_092910", "phone_pull", "long_phone_remine"),
    ("AutoDora_20261206_093411", "phone_pull", "long_phone_remine"),
    ("xm15_long_2min_04c42105", "chat_attachment", "long_phone_remine"),
    ("AutoDora_20261206_214416", "phone_pull", "long_phone_remine"),
    ("AutoDora_20261207_095739", "phone_pull", "long_phone_remine"),
    ("AutoDora_20261206_092027", "phone_pull", "long_phone_remine"),
    ("AutoDora_20261206_214236", "phone_pull", "long_phone_remine"),
    ("AutoDora_20261206_093748", "phone_pull", "long_phone_remine"),
    ("AutoDora_20261206_093208", "phone_pull", "long_phone_remine"),
    ("AutoDora_20261206_092734", "phone_pull", "long_phone_remine"),
    ("AutoDora_20261206_213957", "phone_pull", "long_phone_remine"),
]

# Priority weight for corpus_lake topic tags targeting 0-sample & scarce enemy skills
HIGH_PRIORITY_TOPIC_KEYWORDS: tuple[str, ...] = (
    "race_7_shields",
    "shapes_cross",
    "puzzle_strict",
    "mud_swamp",
    "time_reduce",
    "miasma",
    "burning_scorching",
    "scorching",
    "flame_terrain",
    "light_prison",
    "music_orb",
    "foam_orb",
    "coagulated",
    "thorn",
    "power_mark",
    "void_mark",
    "step_limit",
    "luminous",
    "elem5_elem3",
    "bloodbath",
    "black_hole",
    "storm",
    "shattered",
    "evil_energy",
    "bomb",
    "barrier",
    "disguise",
    "mono",
    "char_orb",
    "buoy",
    "wave2",
    "temp",
    "forbid",
)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _is_clean_tos_battle_frame(
    rgb: np.ndarray,
    rgb_b: np.ndarray | None = None,
    *,
    require_cropped_portrait: bool = False,
) -> tuple[bool, Any, str]:
    """
    Verifies a ToS full-screen candidate frame pair is an actual un-occluded, properly aligned
    turn-gap static battle scene (rejects shifted/cut-off crops, bad aspect ratios, menus,
    team-edit screens, active-skill modals, dimmed non-turn transitions, WARNING banners,
    mid-attack/cascade motion, YouTube subtitles, floating toasts, and AutoDora overlays).
    Returns `(is_clean, viewport_result_or_None, reason)`.
    """
    ok_tg, vp, reason = verify_tos_turn_gap_and_crop(
        rgb, rgb_b, allow_popup=False, require_cropped_portrait=require_cropped_portrait
    )
    if not ok_tg or vp is None:
        return False, vp, reason
    bx0, by0, bx1, by1 = vp.board_box
    hx0, hy0, hx1, hy1 = vp.hud_box
    board_a = rgb[by0:by1, bx0:bx1]
    hud_a = rgb[hy0:hy1, hx0:hx1]
    board_b = rgb_b[by0:by1, bx0:bx1] if (rgb_b is not None and rgb_b.shape == rgb.shape) else None
    bc, hc, br, hr = _classify_region_cleanliness(
        board_a,
        hud_a,
        used_fallback_geom=False,
        cols=int(vp.cols),
        rows=int(vp.rows),
        board_b=board_b,
    )
    if not bc:
        return False, vp, f"dirty_board:{br}"
    if not hc:
        return False, vp, f"dirty_hud:{hr}"
    return True, vp, "clean"


def _compute_hud_and_board_dhash(rgb: np.ndarray) -> tuple[str, str]:
    h, w, _ = rgb.shape
    hud_crop = rgb[int(h * 0.06) : max(int(h * 0.06) + 8, int(h * 0.42)), int(w * 0.04) : max(int(w * 0.04) + 8, int(w * 0.96))]
    brd_crop = rgb[int(h * 0.50) : max(int(h * 0.50) + 8, int(h * 0.95)), int(w * 0.02) : max(int(w * 0.02) + 8, int(w * 0.98))]
    return dhash64_hex(hud_crop), dhash64_hex(brd_crop)


def _topic_priority_score(batch_id: str, title: str) -> tuple[int, str]:
    low = f"{batch_id} {title}".lower()
    m = re.search(r"\[([a-z0-9_]+)\]", title.lower())
    tag = m.group(1) if m else batch_id
    score = 1
    if "enemy_gap" in batch_id or "yt_gap" in batch_id:
        score += 3
    for kw in HIGH_PRIORITY_TOPIC_KEYWORDS:
        if kw in low:
            score += 4
            break
    return score, tag


def _load_existing_wb_raw_hashes(wb_db_path: Path) -> tuple[set[str], dict[str, list[tuple[str, str]]], list[str]]:
    """
    Loads existing `RAW_SCENE` sample IDs and `(hud_dhash, board_dhash)` pairs from `annotations.sqlite`
    for fast cross-DB deduplication.
    Notes:
      - `existing_sids` tracks ALL statuses (avoiding SQLite primary-key collisions).
      - `by_video` / `all_hud_hashes` exclude `REJECTED` rows from prior automated `stock_p*` or
        `youtube_download` batches (whose broken legacy crops were intentionally retired and should
        be re-mined with the fixed viewport/turn-gap extractor), while still honoring every
        `REVIEWED` / `PENDING` frame AND manually rejected `phone_pull` / `chat_attachment` frames.
    """
    existing_sids: set[str] = set()
    by_video: dict[str, list[tuple[str, str]]] = defaultdict(list)
    all_hud_hashes: list[str] = []
    if not wb_db_path.is_file():
        return existing_sids, by_video, all_hud_hashes

    conn = sqlite3.connect(f"file:{wb_db_path.as_posix()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            "SELECT sample_id, video_id, source_dataset, media_a_path, status FROM samples WHERE game='tos' AND kind='RAW_SCENE'"
        ).fetchall()
        for r in rows:
            existing_sids.add(str(r["sample_id"]))
            st = str(r["status"] or "")
            src_ds = str(r["source_dataset"] or "")
            if st == "REJECTED" and (src_ds.startswith("stock_p") or src_ds == "youtube_download"):
                continue
            mp = Path(str(r["media_a_path"] or ""))
            if not mp.is_file():
                continue
            try:
                rgb = np.asarray(Image.open(mp).convert("RGB"), dtype=np.uint8)
                hh, bh = _compute_hud_and_board_dhash(rgb)
                vid = str(r["video_id"] or "")
                by_video[vid].append((hh, bh))
                all_hud_hashes.append(hh)
            except Exception:
                continue
    finally:
        conn.close()
    return existing_sids, by_video, all_hud_hashes


def _is_near_duplicate(
    hud_h: str,
    brd_h: str,
    existing_pairs: list[tuple[str, str]],
    hud_thresh: int = 6,
    brd_thresh: int = 6,
) -> bool:
    for eh, eb in existing_pairs:
        hd = hamming_hex64(hud_h, eh)
        bd = hamming_hex64(brd_h, eb)
        # Same enemy wave AND very similar board, OR virtually identical enemy HUD within the same video
        if (hd <= hud_thresh and bd <= brd_thresh) or hd <= 4:
            return True
    return False


def _save_contact_sheet(
    items: list[tuple[Path, str]],
    out_path: Path,
    *,
    cols: int = 6,
    cell_w: int = 216,
    cell_h: int = 384,
    max_items: int = 48,
) -> Path | None:
    if not items:
        return None
    picked = items
    if len(items) > max_items:
        step = len(items) / float(max_items)
        picked = [items[int(i * step)] for i in range(max_items)]
    rows = (len(picked) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * cell_w, rows * cell_h), (16, 19, 28))
    draw = ImageDraw.Draw(sheet)
    for idx, (img_p, caption) in enumerate(picked):
        r, c = divmod(idx, cols)
        x0, y0 = c * cell_w, r * cell_h
        try:
            im = Image.open(img_p).convert("RGB")
            im.thumbnail((cell_w - 6, cell_h - 26), Image.Resampling.BILINEAR)
            ox = x0 + (cell_w - im.width) // 2
            oy = y0 + 2
            sheet.paste(im, (ox, oy))
        except Exception:
            pass
        draw.rectangle((x0, y0, x0 + cell_w - 1, y0 + cell_h - 1), outline=(56, 72, 98), width=1)
        draw.rectangle((x0 + 1, y0 + cell_h - 24, x0 + cell_w - 2, y0 + cell_h - 2), fill=(12, 16, 24))
        draw.text((x0 + 5, y0 + cell_h - 20), caption[:30], fill=(226, 232, 240))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, format="JPEG", quality=86)
    return out_path


def scan_duplicate_mp4_report(backups_root: Path | None = None) -> dict[str, Any]:
    """Read-only scan of all `.mp4` files under `backups/` reporting exact SHA-256 duplicates (ZERO deletions!)."""
    root = backups_root or (REPO_ROOT / "backups")
    by_sha: dict[str, list[dict[str, Any]]] = defaultdict(list)
    total_files = 0
    if root.is_dir():
        for mp4 in sorted(root.rglob("*.mp4")):
            if not mp4.is_file():
                continue
            total_files += 1
            try:
                sha = _sha256_file(mp4)
                sz_mb = round(mp4.stat().st_size / (1024 * 1024), 2)
                rel = mp4.relative_to(REPO_ROOT).as_posix()
                by_sha[sha].append({"rel_path": rel, "size_mb": sz_mb, "name": mp4.name})
            except Exception:
                continue

    dup_groups: list[dict[str, Any]] = []
    extra_copies = 0
    reclaimable_mb = 0.0
    for sha, entries in sorted(by_sha.items(), key=lambda kv: (-len(kv[1]), kv[1][0]["name"])):
        if len(entries) <= 1:
            continue
        # Prefer `ingested_inbox/<stem>_<sha8>/` as canonical copy
        entries_sorted = sorted(
            entries,
            key=lambda e: (0 if "ingested_inbox" in e["rel_path"] and "/raw/" not in e["rel_path"] else 1, e["rel_path"]),
        )
        canonical = entries_sorted[0]
        redundant = entries_sorted[1:]
        extra_copies += len(redundant)
        reclaimable_mb += sum(r["size_mb"] for r in redundant)
        dup_groups.append(
            {
                "sha256_16": sha[:16],
                "name": canonical["name"],
                "size_mb": canonical["size_mb"],
                "copies": len(entries_sorted),
                "canonical_keep": canonical["rel_path"],
                "redundant_copies_report_only": [r["rel_path"] for r in redundant],
            }
        )

    return {
        "report_only_zero_files_deleted": True,
        "total_mp4_files_scanned": total_files,
        "unique_sha256_videos": len(by_sha),
        "duplicate_groups": len(dup_groups),
        "extra_redundant_copies": extra_copies,
        "reclaimable_mb_if_user_cleans": round(reclaimable_mb, 2),
        "groups": dup_groups,
    }


def compute_batch_p3_gap_report(wb_db_path: Path, mined_summary: dict[str, Any]) -> dict[str, Any]:
    """Computes live 128-item verified coverage & remaining `<5`-sample gap list for Batch P3."""
    ui_verified_cnt: Counter = Counter()
    cls_verified_cnt: Counter = Counter()
    total_rev_strips = 0
    total_pend_raw = 0
    if wb_db_path.is_file():
        conn = sqlite3.connect(f"file:{wb_db_path.as_posix()}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
        try:
            total_pend_raw = int(
                conn.execute(
                    "SELECT COUNT(*) FROM samples WHERE game='tos' AND kind='RAW_SCENE' AND status='PENDING'"
                ).fetchone()[0]
            )
            rows = conn.execute(
                "SELECT annotation_json FROM samples "
                "WHERE game='tos' AND kind='UPPER_STRIP' AND status='REVIEWED' "
                "AND crop_verified=1 AND label_verified=1"
            ).fetchall()
            total_rev_strips = len(rows)
            for r in rows:
                ann = json.loads(r["annotation_json"])
                for b in ann.get("boxes", []):
                    if b.get("is_ignore_region"):
                        continue
                    ui_id = str(b.get("ui_id") or b.get("fine_skill_id") or b.get("class_id") or "")
                    cid = str(b.get("class_id") or "")
                    if ui_id:
                        ui_verified_cnt[ui_id] += 1
                    if cid and not b.get("is_hard_negative"):
                        cls_verified_cnt[cid] += 1
        finally:
            conn.close()

    board_items = [it for it in ENEMY_ICON_UI_CATALOG if not it.get("is_non_board_neg")]
    non_board_items = [it for it in ENEMY_ICON_UI_CATALOG if it.get("is_non_board_neg")]

    def _entry(it: dict[str, Any]) -> dict[str, Any]:
        uid = str(it["ui_id"])
        cnt = int(ui_verified_cnt.get(uid, 0))
        return {
            "ui_id": uid,
            "class_id": str(it["class_id"]),
            "cat": str(it["cat"]),
            "zh": str(it["zh"]),
            "enc": str(it.get("enc", "")),
            "verified_boxes": cnt,
        }

    board_gap_lt5 = [_entry(it) for it in board_items if ui_verified_cnt.get(str(it["ui_id"]), 0) < 5]
    board_zero = [e for e in board_gap_lt5 if e["verified_boxes"] == 0]
    non_board_gap_lt5 = [_entry(it) for it in non_board_items if ui_verified_cnt.get(str(it["ui_id"]), 0) < 5]

    return {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "verified_upper_strips": total_rev_strips,
        "pending_stage1_raw_scenes": total_pend_raw,
        "total_active_ui_items": len(ENEMY_ICON_UI_CATALOG),
        "board_relevant_items": len(board_items),
        "board_items_with_ge5_verified": len(board_items) - len(board_gap_lt5),
        "board_items_with_lt5_verified": len(board_gap_lt5),
        "board_items_with_0_verified": len(board_zero),
        "non_board_items_with_lt5_verified": len(non_board_gap_lt5),
        "verified_v4_class_counts": dict(cls_verified_cnt.most_common()),
        "batch_p3_priority_board_gaps_lt5": board_gap_lt5,
        "batch_p3_non_board_gaps_lt5": non_board_gap_lt5,
        "mined_this_run": mined_summary,
    }


def mine_batch_p1a_corpus_lake(
    *,
    lake_db_path: Path,
    wb_db: AnnotatorDB | None,
    existing_sids: set[str],
    existing_by_vid: dict[str, list[tuple[str, str]]],
    budget: int = 380,
    max_per_video_hi: int = 6,
    max_per_video_lo: int = 4,
    apply: bool = False,
) -> tuple[dict[str, Any], list[tuple[Path, str]]]:
    """Selects diverse full-screen pairs from the 5 `v4` corpus_lake batches (skipping `legacy_tos_yt_longtail_1080p`)."""
    if not lake_db_path.is_file():
        return {"error": f"Missing corpus registry: {lake_db_path}", "selected": 0, "enqueued": 0}, []

    conn = sqlite3.connect(f"file:{lake_db_path.as_posix()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        # Respect golden_holdout split_locks strictly!
        golden_groups = {
            str(r["group_id"])
            for r in conn.execute("SELECT group_id FROM split_locks WHERE split='golden_holdout'").fetchall()
        }
        placeholders = ",".join("?" for _ in P1_V4_CORPUS_BATCHES)
        rows = conn.execute(
            f"""
            SELECT a.asset_id, a.batch_id, a.group_id, a.source_id, a.asset_kind,
                   a.cols, a.rows, a.viewport_a_path, a.viewport_b_path, a.hud_path,
                   a.sharpness, a.review_status, s.video_id, s.title
            FROM assets a
            LEFT JOIN sources s ON a.source_id = s.source_id
            WHERE a.batch_id IN ({placeholders})
              AND COALESCE(a.review_status, 'unreviewed') != 'reject'
              AND COALESCE(a.asset_kind, 'battle') = 'battle'
            ORDER BY a.sharpness DESC
            """,
            P1_V4_CORPUS_BATCHES,
        ).fetchall()
    finally:
        conn.close()

    by_vid: dict[str, list[dict[str, Any]]] = defaultdict(list)
    skipped_golden = 0
    skipped_missing_vp = 0
    for r in rows:
        rd = dict(r)
        if str(rd.get("group_id") or "") in golden_groups:
            skipped_golden += 1
            continue
        va = Path(str(rd.get("viewport_a_path") or ""))
        vb = Path(str(rd.get("viewport_b_path") or ""))
        if not va.is_file():
            skipped_missing_vp += 1
            continue
        if not vb.is_file():
            vb = va
        rd["_va"] = va
        rd["_vb"] = vb
        vid = str(rd.get("video_id") or rd.get("source_id") or "unknown")
        by_vid[vid].append(rd)

    # Rank videos: prioritize high-value 0-sample enemy skill topics first, round-robin across topics
    vid_ranked: list[tuple[int, str, str, str]] = []
    for vid, items in by_vid.items():
        b_id = str(items[0]["batch_id"])
        ttl = str(items[0].get("title") or "")
        prio, tag = _topic_priority_score(b_id, ttl)
        vid_ranked.append((prio, tag, vid, b_id))
    vid_ranked.sort(key=lambda t: (-t[0], t[1], t[2]))

    selected_candidates: list[dict[str, Any]] = []
    topic_counts: Counter = Counter()
    batch_counts: Counter = Counter()
    skipped_already_enqueued = 0
    skipped_dup_wave = 0
    skipped_autodora = 0
    skipped_non_battle = 0
    qa_thumbs: list[tuple[Path, str]] = []

    for prio, tag, vid, b_id in vid_ranked:
        if len(selected_candidates) >= budget:
            break
        cap = max_per_video_hi if prio >= 5 else max_per_video_lo
        vid_wb_id = f"yt_{vid}" if not vid.startswith("yt_") else vid
        seen_hashes: list[tuple[str, str]] = list(existing_by_vid.get(vid_wb_id, []))
        picked_for_vid = 0

        # Sort video's frames by filename index for wave order, keeping high sharpness first on ties
        cands = sorted(by_vid[vid], key=lambda x: (-float(x.get("sharpness") or 0.0), str(x["asset_id"])))
        for cand in cands:
            if picked_for_vid >= cap or len(selected_candidates) >= budget:
                break
            aid = str(cand["asset_id"])
            sid = f"raw__tos__stock_p1__{aid}"
            if sid in existing_sids:
                skipped_already_enqueued += 1
                continue
            va: Path = cand["_va"]
            vb: Path = cand["_vb"]
            try:
                rgb = np.asarray(Image.open(va).convert("RGB"), dtype=np.uint8)
                rgb_b = np.asarray(Image.open(vb).convert("RGB"), dtype=np.uint8) if (vb.is_file() and vb != va) else None
            except Exception:
                continue
            # Reject shifted/cut-off crops, dimmed non-turn frames, attacks, modals, subtitles, or AutoDora overlays
            ok_battle, _vp, reason = _is_clean_tos_battle_frame(rgb, rgb_b, require_cropped_portrait=True)
            if not ok_battle:
                if reason.startswith("autodora:"):
                    skipped_autodora += 1
                else:
                    skipped_non_battle += 1
                continue
            hh, bh = _compute_hud_and_board_dhash(rgb)
            if _is_near_duplicate(hh, bh, seen_hashes, hud_thresh=6, brd_thresh=6):
                skipped_dup_wave += 1
                continue
            seen_hashes.append((hh, bh))
            selected_candidates.append(
                {
                    "sample_id": sid,
                    "video_id": vid_wb_id,
                    "batch_id": b_id,
                    "topic_tag": tag,
                    "title": str(cand.get("title") or aid),
                    "va": va,
                    "vb": cand["_vb"],
                }
            )
            picked_for_vid += 1
            topic_counts[tag] += 1
            batch_counts[b_id] += 1

    enqueued = 0
    if apply and wb_db is not None:
        for item in selected_candidates:
            sid_out = enqueue_raw_frame_pair_into_db(
                wb_db,
                raw_a_path=item["va"],
                raw_b_path=item["vb"],
                game="tos",
                video_id=item["video_id"],
                source_dataset=f"stock_p1:{item['batch_id']}",
                title=item["title"],
                sample_id=item["sample_id"],
                sample_weight=2.0,
                skip_autodora_overlays=True,
            )
            if sid_out:
                enqueued += 1
                existing_sids.add(sid_out)
                qa_thumbs.append((item["va"], f"{item['topic_tag']}:{item['video_id'][:10]}"))
        wb_db.commit()
    else:
        for item in selected_candidates:
            qa_thumbs.append((item["va"], f"{item['topic_tag']}:{item['video_id'][:10]}"))

    summary = {
        "batches_scanned": list(P1_V4_CORPUS_BATCHES),
        "explicitly_skipped_batches": list(EXPLICITLY_SKIPPED_BATCHES),
        "total_candidate_assets_in_lake": len(rows),
        "distinct_videos_available": len(by_vid),
        "skipped_golden_holdout": skipped_golden,
        "skipped_missing_viewport": skipped_missing_vp,
        "skipped_already_enqueued": skipped_already_enqueued,
        "skipped_dup_wave_dhash": skipped_dup_wave,
        "skipped_autodora_overlay": skipped_autodora,
        "skipped_non_battle_or_modal": skipped_non_battle,
        "selected": len(selected_candidates),
        "enqueued": enqueued,
        "by_batch": dict(batch_counts),
        "by_topic_top20": dict(topic_counts.most_common(20)),
    }
    return summary, qa_thumbs


def mine_batch_p1b_20261125_screenshots(
    *,
    wb_db: AnnotatorDB | None,
    existing_sids: set[str],
    existing_all_huds: list[str],
    apply: bool = False,
) -> tuple[dict[str, Any], list[tuple[Path, str]]]:
    """Selects clean full-screen 1080p/2K screenshots from `backups/user_training_media/20261125_yt_*`."""
    utm = REPO_ROOT / "backups" / "user_training_media"
    selected: list[dict[str, Any]] = []
    seen_sha: set[str] = set()
    seen_huds: list[str] = list(existing_all_huds)
    skipped_crops = 0
    skipped_dup = 0
    skipped_no_vp = 0
    skipped_autodora = 0
    by_folder: Counter = Counter()
    qa_thumbs: list[tuple[Path, str]] = []

    for dirname in P1_20261125_DIRS:
        d = utm / dirname
        if not d.is_dir():
            continue
        for p in sorted(d.rglob("*")):
            if p.suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp"}:
                continue
            low_name = p.name.lower()
            if any(tok in low_name for tok in ("contact_sheet", "preview", "grid_check", "qa_")):
                continue
            try:
                im = Image.open(p).convert("RGB")
            except Exception:
                continue
            w, h = im.size
            aspect = h / max(1.0, float(w))
            # Reject square board crops (`6:5` -> aspect ~0.83) and tiny thumbnails
            if not ((w >= 280 and h >= 580 and aspect >= 1.05) or (w >= 1000 and h >= 650)):
                skipped_crops += 1
                continue
            sha16 = _sha256_file(p)[:16]
            if sha16 in seen_sha:
                skipped_dup += 1
                continue
            seen_sha.add(sha16)
            sid = f"raw__tos__stock_20261125__{sha16}"
            if sid in existing_sids:
                skipped_dup += 1
                continue
            rgb = np.asarray(im, dtype=np.uint8)
            ok_battle, _vp, reason = _is_clean_tos_battle_frame(rgb, require_cropped_portrait=True)
            if not ok_battle:
                if reason.startswith("autodora:"):
                    skipped_autodora += 1
                else:
                    skipped_no_vp += 1
                continue
            hh, _ = _compute_hud_and_board_dhash(rgb)
            if any(hamming_hex64(hh, eh) <= 5 for eh in seen_huds):
                skipped_dup += 1
                continue
            seen_huds.append(hh)
            rel_sub = p.parent.name
            vid_group = f"20261125_{re.sub(r'[^a-zA-Z0-9_]+', '_', rel_sub)[:32]}"
            selected.append(
                {
                    "sample_id": sid,
                    "video_id": vid_group,
                    "title": f"[{rel_sub}] {p.name}",
                    "path": p,
                    "folder": f"{dirname}/{rel_sub}",
                }
            )
            by_folder[f"{dirname}/{rel_sub}"] += 1

    enqueued = 0
    if apply and wb_db is not None:
        for item in selected:
            sid_out = enqueue_raw_frame_pair_into_db(
                wb_db,
                raw_a_path=item["path"],
                raw_b_path=item["path"],
                game="tos",
                video_id=item["video_id"],
                source_dataset="stock_p1:20261125_yt",
                title=item["title"],
                sample_id=item["sample_id"],
                sample_weight=2.2,
                skip_autodora_overlays=True,
            )
            if sid_out:
                enqueued += 1
                existing_sids.add(sid_out)
                qa_thumbs.append((item["path"], item["folder"].split("/")[-1]))
        wb_db.commit()
    else:
        for item in selected:
            qa_thumbs.append((item["path"], item["folder"].split("/")[-1]))

    summary = {
        "dirs_scanned": list(P1_20261125_DIRS),
        "skipped_non_fullscreen_crops": skipped_crops,
        "skipped_no_board_viewport": skipped_no_vp,
        "skipped_autodora_overlay": skipped_autodora,
        "skipped_duplicate": skipped_dup,
        "selected": len(selected),
        "enqueued": enqueued,
        "by_folder": dict(by_folder),
    }
    return summary, qa_thumbs


def _resolve_p2_target_videos() -> list[dict[str, Any]]:
    """Resolves canonical paths on disk for all 18 Batch P2 target `.mp4` videos."""
    roots = [
        REPO_ROOT / "backups" / "tos_user_recordings",
        REPO_ROOT / "backups" / "phase4_training_dataset" / "raw_uploads" / "videos",
        REPO_ROOT / "backups" / "user_training_media",
    ]
    all_mp4s: list[Path] = []
    for r in roots:
        if r.is_dir():
            all_mp4s.extend(sorted(r.rglob("*.mp4")))

    resolved: list[dict[str, Any]] = []
    for tok, origin, group_lbl in P2_TARGET_VIDEO_TOKENS:
        matches = [p for p in all_mp4s if tok in p.name or tok in str(p)]
        if not matches:
            resolved.append({"token": tok, "origin": origin, "group": group_lbl, "path": None})
            continue
        # Prefer ingested_inbox canonical copy over raw/ or nested copies
        matches.sort(
            key=lambda p: (
                0 if ("ingested_inbox" in str(p) and "\\raw\\" not in str(p) and "/raw/" not in str(p)) else 1,
                len(str(p)),
            )
        )
        resolved.append({"token": tok, "origin": origin, "group": group_lbl, "path": matches[0]})
    return resolved


def mine_batch_p2_remine_videos(
    *,
    wb_db: AnnotatorDB | None,
    existing_sids: set[str],
    existing_by_vid: dict[str, list[tuple[str, str]]],
    staging_dir: Path,
    apply: bool = False,
) -> tuple[dict[str, Any], list[tuple[Path, str]]]:
    """Re-mines the 18 high-value stock `.mp4` videos using Smart Sampler V2 with cross-DB `dHash64` dedup."""
    targets = _resolve_p2_target_videos()
    if not apply:
        return (
            {
                "mode": "dry_run",
                "target_videos": len(targets),
                "found_on_disk": sum(1 for t in targets if t["path"] is not None),
                "missing_on_disk": [t["token"] for t in targets if t["path"] is None],
                "videos": [
                    {
                        "token": t["token"],
                        "origin": t["origin"],
                        "group": t["group"],
                        "path": t["path"].relative_to(REPO_ROOT).as_posix() if t["path"] else None,
                    }
                    for t in targets
                ],
                "enqueued": 0,
            },
            [],
        )

    ffmpeg = resolve_ffmpeg()
    p2_dir = staging_dir / "p2_remine_frames"
    p2_dir.mkdir(parents=True, exist_ok=True)

    # Pre-build a global lookup of existing RAW_SCENE hashes per normalized stem token so
    # existing video_ids (with/without sha8 suffix) are accurately matched!
    all_existing_pairs_by_tok: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for vid_k, pair_list in existing_by_vid.items():
        for tok, _, _ in P2_TARGET_VIDEO_TOKENS:
            if tok in vid_k:
                all_existing_pairs_by_tok[tok].extend(pair_list)

    per_video_reports: list[dict[str, Any]] = []
    total_extracted = 0
    total_new_enqueued = 0
    total_skipped_dup = 0
    total_skipped_autodora = 0
    total_skipped_no_vp = 0
    qa_thumbs: list[tuple[Path, str]] = []

    for idx_v, t in enumerate(targets, start=1):
        tok = t["token"]
        vp_path: Path | None = t["path"]
        if vp_path is None or not vp_path.is_file():
            per_video_reports.append({"token": tok, "status": "MISSING"})
            continue
        sha8 = _sha256_file(vp_path)[:8]
        stem_clean = re.sub(r"[^a-zA-Z0-9_]+", "_", vp_path.stem).strip("_")[:42]
        vid_id = f"{stem_clean}_{sha8}" if sha8 not in stem_clean else stem_clean
        seen_hashes: list[tuple[str, str]] = list(all_existing_pairs_by_tok.get(tok, []))
        seen_hashes.extend(existing_by_vid.get(vid_id, []))

        try:
            pairs, srep = smart_extract_video_pairs(
                video_path=vp_path,
                ffmpeg=ffmpeg,
                game="tos",
                origin=t["origin"],
            )
        except Exception as exc:
            per_video_reports.append({"token": tok, "status": f"ERROR: {exc}"})
            continue

        total_extracted += len(pairs)
        v_dir = p2_dir / vid_id
        v_dir.mkdir(parents=True, exist_ok=True)
        v_enq = 0
        v_dup = 0
        v_ad = 0
        v_novp = 0

        for p_i, (ts_s, fa, fb) in enumerate(pairs):
            ok_a, vp, reason_a = _is_clean_tos_battle_frame(fa, fb)
            if not ok_a or vp is None:
                if reason_a.startswith("autodora:"):
                    v_ad += 1
                    total_skipped_autodora += 1
                else:
                    v_novp += 1
                    total_skipped_no_vp += 1
                continue
            # Keep full native portrait height on phone videos; crop 16:9 YouTube sidebars tightly!
            vx0, vy0, vx1, vy1 = vp.viewport_box
            va_rgb = fa[vy0:vy1, vx0:vx1]
            vb_rgb = fb[vy0:vy1, vx0:vx1]
            sharp = float(compute_laplacian_sharpness(va_rgb))
            if sharp < 14.0:
                v_novp += 1
                total_skipped_no_vp += 1
                continue
            hh, bh = _compute_hud_and_board_dhash(va_rgb)
            if _is_near_duplicate(hh, bh, seen_hashes, hud_thresh=6, brd_thresh=6):
                v_dup += 1
                total_skipped_dup += 1
                continue

            sid = f"raw__tos__stock_p2__{vid_id}__r{p_i:03d}_{hh[:6]}"
            if sid in existing_sids:
                sid = f"raw__tos__stock_p2v2__{vid_id}__r{p_i:03d}_{hh[:6]}_{bh[:4]}"
                if sid in existing_sids:
                    v_dup += 1
                    total_skipped_dup += 1
                    continue

            pa = v_dir / f"r{p_i:03d}_t{int(round(ts_s * 10)):05d}_a.png"
            pb = v_dir / f"r{p_i:03d}_t{int(round(ts_s * 10)):05d}_b.png"
            Image.fromarray(va_rgb).save(pa)
            Image.fromarray(vb_rgb).save(pb)

            if wb_db is not None:
                sid_out = enqueue_raw_frame_pair_into_db(
                    wb_db,
                    raw_a_path=pa,
                    raw_b_path=pb,
                    game="tos",
                    video_id=vid_id,
                    source_dataset=f"stock_p2:{t['group']}",
                    title=f"[P2-Remine:{t['group']}] {vp_path.name}",
                    sample_id=sid,
                    ts_s=float(ts_s),
                    sample_weight=2.2,
                    skip_autodora_overlays=True,
                )
                if sid_out:
                    seen_hashes.append((hh, bh))
                    existing_sids.add(sid_out)
                    v_enq += 1
                    total_new_enqueued += 1
                    qa_thumbs.append((pa, f"{tok[:14]}@{ts_s:.0f}s"))

        if wb_db is not None and v_enq > 0:
            wb_db.commit()

        per_video_reports.append(
            {
                "idx": idx_v,
                "token": tok,
                "group": t["group"],
                "origin": t["origin"],
                "duration_s": round(float(srep.get("duration_s", 0.0)), 1),
                "extracted_pairs": len(pairs),
                "new_enqueued": v_enq,
                "skipped_dup": v_dup,
                "skipped_autodora": v_ad,
                "skipped_no_vp": v_novp,
            }
        )
        print(
            f"  [P2 {idx_v:02d}/{len(targets)}] {tok:28s} dur={srep.get('duration_s',0):5.1f}s "
            f"pairs={len(pairs):2d} -> +new={v_enq:2d} (dup={v_dup}, ad={v_ad}, novp={v_novp})"
        )

    summary = {
        "mode": "apply",
        "target_videos": len(targets),
        "total_extracted_pairs": total_extracted,
        "new_enqueued": total_new_enqueued,
        "skipped_dup": total_skipped_dup,
        "skipped_autodora": total_skipped_autodora,
        "skipped_no_vp": total_skipped_no_vp,
        "per_video": per_video_reports,
    }
    return summary, qa_thumbs


def main() -> int:
    ap = argparse.ArgumentParser(description="Stock Enemy-Skill Corpus & Legacy Video Re-Mining Tool (Module J).")
    ap.add_argument("--dry-run", action="store_true", help="Plan and report without modifying annotations.sqlite.")
    ap.add_argument("--apply", action="store_true", help="Execute mining and enqueue clean Stage-1 RAW_SCENE rows.")
    ap.add_argument("--p1", action="store_true", help="Run Batch P1 (5 v4 corpus_lake batches + 20261125 screenshots).")
    ap.add_argument("--p2", action="store_true", help="Run Batch P2 (18 target .mp4 Smart Sampler V2 re-mining).")
    ap.add_argument("--p1-budget", type=int, default=380, help="Max pairs to enqueue from the 5 v4 corpus_lake batches.")
    ap.add_argument("--wb-db", type=Path, default=DEFAULT_WB_DB)
    ap.add_argument("--lake-db", type=Path, default=DEFAULT_LAKE_DB)
    args = ap.parse_args()

    do_apply = bool(args.apply) and not bool(args.dry_run)
    run_p1 = bool(args.p1) or (not args.p1 and not args.p2)
    run_p2 = bool(args.p2) or (not args.p1 and not args.p2)

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    staging_dir = DEFAULT_STAGING_ROOT / f"stock_mine_{stamp}_{'apply' if do_apply else 'dryrun'}"
    staging_dir.mkdir(parents=True, exist_ok=True)

    print(f"[StockMine] mode={'APPLY' if do_apply else 'DRY-RUN'} | P1={run_p1} (budget={args.p1_budget}) | P2={run_p2}")
    print(f"[StockMine] Explicitly skipping strip-only batch: {EXPLICITLY_SKIPPED_BATCHES}")

    existing_sids, existing_by_vid, existing_all_huds = _load_existing_wb_raw_hashes(args.wb_db)
    print(f"[StockMine] Loaded existing Workbench RAW_SCENE index: {len(existing_sids)} rows, {len(existing_all_huds)} hashes")

    wb_db = AnnotatorDB(args.wb_db) if do_apply else None
    try:
        p1a_rep: dict[str, Any] = {}
        p1b_rep: dict[str, Any] = {}
        p2_rep: dict[str, Any] = {}
        qa_paths: dict[str, str] = {}

        if run_p1:
            p1a_rep, p1a_thumbs = mine_batch_p1a_corpus_lake(
                lake_db_path=args.lake_db,
                wb_db=wb_db,
                existing_sids=existing_sids,
                existing_by_vid=existing_by_vid,
                budget=args.p1_budget,
                apply=do_apply,
            )
            print(
                f"[P1a CorpusLake] selected={p1a_rep.get('selected', 0)} enqueued={p1a_rep.get('enqueued', 0)} "
                f"by_batch={p1a_rep.get('by_batch', {})}"
            )
            p1b_rep, p1b_thumbs = mine_batch_p1b_20261125_screenshots(
                wb_db=wb_db,
                existing_sids=existing_sids,
                existing_all_huds=existing_all_huds,
                apply=do_apply,
            )
            print(
                f"[P1b 20261125]   selected={p1b_rep.get('selected', 0)} enqueued={p1b_rep.get('enqueued', 0)} "
                f"(skipped crops={p1b_rep.get('skipped_non_fullscreen_crops', 0)}, dup={p1b_rep.get('skipped_duplicate', 0)})"
            )
            if p1a_thumbs:
                qa_a = _save_contact_sheet(p1a_thumbs, staging_dir / "qa" / "qa_p1_corpus_lake_sample.jpg")
                if qa_a:
                    qa_paths["qa_p1_corpus_lake"] = str(qa_a)
            if p1b_thumbs:
                qa_b = _save_contact_sheet(p1b_thumbs, staging_dir / "qa" / "qa_p1_20261125_sample.jpg")
                if qa_b:
                    qa_paths["qa_p1_20261125"] = str(qa_b)

        if run_p2:
            p2_rep, p2_thumbs = mine_batch_p2_remine_videos(
                wb_db=wb_db,
                existing_sids=existing_sids,
                existing_by_vid=existing_by_vid,
                staging_dir=staging_dir,
                apply=do_apply,
            )
            print(
                f"[P2 ReMine-18]   enqueued={p2_rep.get('new_enqueued', 0)} "
                f"(extracted={p2_rep.get('total_extracted_pairs', 0)}, dup={p2_rep.get('skipped_dup', 0)})"
            )
            if p2_thumbs:
                qa_p2 = _save_contact_sheet(p2_thumbs, staging_dir / "qa" / "qa_p2_remine_sample.jpg")
                if qa_p2:
                    qa_paths["qa_p2_remine"] = str(qa_p2)
    finally:
        if wb_db is not None:
            wb_db.close()

    # Duplicate .mp4 read-only report + Batch P3 gap report
    dup_report = scan_duplicate_mp4_report()
    dup_p = staging_dir / "duplicate_mp4_report.json"
    dup_p.write_text(json.dumps(dup_report, ensure_ascii=False, indent=2), encoding="utf-8")

    full_report = {
        "mode": "apply" if do_apply else "dry_run",
        "staging_dir": str(staging_dir),
        "p1a_corpus_lake": p1a_rep,
        "p1b_20261125_screenshots": p1b_rep,
        "p2_remine_18_mp4": p2_rep,
        "qa_sheets": qa_paths,
        "duplicate_mp4_report_path": str(dup_p),
        "duplicate_mp4_summary": {
            "total_mp4_files_scanned": dup_report["total_mp4_files_scanned"],
            "unique_sha256_videos": dup_report["unique_sha256_videos"],
            "duplicate_groups": dup_report["duplicate_groups"],
            "extra_redundant_copies": dup_report["extra_redundant_copies"],
            "reclaimable_mb_if_user_cleans": dup_report["reclaimable_mb_if_user_cleans"],
        },
    }
    gap_report = compute_batch_p3_gap_report(args.wb_db, full_report)
    gap_p = staging_dir / "batch_p3_gap_report.json"
    gap_p.write_text(json.dumps(gap_report, ensure_ascii=False, indent=2), encoding="utf-8")

    summary_p = staging_dir / "mine_summary.json"
    summary_p.write_text(json.dumps(full_report, ensure_ascii=False, indent=2), encoding="utf-8")

    print("=" * 76)
    print(f"[StockMine DONE] Report: {summary_p}")
    print(
        f"  Duplicate MP4 Report (0 deleted): {dup_report['extra_redundant_copies']} extra copies "
        f"({dup_report['reclaimable_mb_if_user_cleans']} MB across {dup_report['duplicate_groups']} groups) -> {dup_p}"
    )
    print(
        f"  Batch P3 Gap Report: {gap_report['board_items_with_ge5_verified']}/{gap_report['board_relevant_items']} "
        f"board skills >=5 verified; {gap_report['board_items_with_0_verified']} at 0; "
        f"pending Stage-1 RAW_SCENE={gap_report['pending_stage1_raw_scenes']} -> {gap_p}"
    )
    for k, v in qa_paths.items():
        print(f"  QA [{k}]: {v}")
    print("=" * 76)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
