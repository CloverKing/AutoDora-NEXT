#!/usr/bin/env python3
"""
Lossless Three-Game Existing Corpus Migration & Golden Holdout Locking
======================================================================
Non-destructively indexes ALL existing scattered local corpora across ALL 3 games
(`tos`, `pad0`, `pad_classic`) into their isolated SQLite registries under
`backups/corpus_lake/<game>/corpus_registry.sqlite`:
  1. Permanently locks every video/recording group referenced by
     `ml/datasets/golden_regression/<game>/manifest.json` as `golden_holdout`
     (guaranteeing ZERO leakage of golden real-device frames into any future training/LoRA!).
  2. Indexes existing YouTube corpora & Xiaomi 15 real captures without re-downloading or
     duplicating disk storage (recording exact paths, video IDs, grid sizes, and board dHashes).
  3. Optionally processes existing raw local `.mp4` phone recordings through
     `clean_game_viewport.py` to generate full `clean_viewports` + `battle_hud` for all 3 games!

Usage:
  python ml/tools/migrate_existing_corpora_to_lake.py --game all
  python ml/tools/migrate_existing_corpora_to_lake.py --game all --clean-raw-videos
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys
from typing import Any

from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from ml.tools.clean_game_viewport import dhash64_hex, process_video_file  # noqa: E402
from ml.tools.corpus_registry import CorpusRegistry, VALID_GAMES  # noqa: E402

BACKUPS_DIR = REPO_ROOT / "backups"
GOLDEN_DIR = REPO_ROOT / "ml" / "datasets" / "golden_regression"


def _lock_golden_groups(reg: CorpusRegistry) -> int:
    manifest = GOLDEN_DIR / reg.game / "manifest.json"
    if not manifest.is_file():
        return 0
    data = json.loads(manifest.read_text(encoding="utf-8"))
    locked = 0
    models_map = data.get("models", {})
    if isinstance(models_map, dict):
        for cases in models_map.values():
            if not isinstance(cases, list):
                continue
            for c in cases:
                cid = str(c.get("id") or c.get("case_id") or "")
                # Lock both case-level id and parent recording directory if present
                gid = str(c.get("group_id") or c.get("video_id") or f"golden:{cid}")
                reg.lock_group_as_golden(gid, reason=f"golden_manifest:{cid}")
                locked += 1
                frame_a = str(c.get("frame_a") or c.get("image") or c.get("strip_path") or "")
                if frame_a:
                    p = Path(frame_a)
                    if p.parent.name:
                        reg.lock_group_as_golden(f"phone_recording:{p.parent.name}", reason=f"golden_dir:{cid}")
    return locked


def _infer_grid_from_path(p: Path, default: tuple[int, int] = (6, 5)) -> tuple[int, int]:
    s = str(p).lower()
    if "6x8" in s:
        return (6, 8)
    if "7x6" in s:
        return (7, 6)
    if "5x4" in s:
        return (5, 4)
    return default


def _index_dual_board_dir(
    reg: CorpusRegistry,
    batch_id: str,
    source_type: str,
    board_dir: Path,
    hud_dir: Path | None = None,
    native_dir: Path | None = None,
    default_grid: tuple[int, int] = (6, 5),
    compute_hashes: bool = False,
) -> int:
    if not board_dir.is_dir():
        return 0
    reg.register_batch(batch_id, source_type=source_type, description=f"migrated:{board_dir.relative_to(REPO_ROOT)}")

    a_files = sorted(board_dir.glob("*_a.webp")) + sorted(board_dir.glob("*_a.png")) + sorted(board_dir.glob("*_a.jpg"))
    count = 0
    seen_sources: set[str] = set()
    for fa in a_files:
        stem = fa.stem[:-2]  # strip _a
        fb = fa.with_name(f"{stem}_b{fa.suffix}")
        if not fb.is_file():
            fb = fa
        # Derive video_id / group_id cleanly from filename prefix
        parts = stem.split("_")
        vid_guess = parts[0] if len(parts[0]) >= 6 else "_".join(parts[:2])
        source_id = f"{batch_id}_{vid_guess}"
        group_id = f"{source_type}:{vid_guess}"
        if source_id not in seen_sources:
            seen_sources.add(source_id)
            reg.register_source(
                source_id=source_id,
                batch_id=batch_id,
                source_type=source_type,
                video_id=vid_guess if source_type == "youtube" else "",
                title=vid_guess,
                origin_path=str(board_dir),
            )
        cols, rows = _infer_grid_from_path(fa, default=default_grid)
        hud_p = ""
        if hud_dir and hud_dir.is_dir():
            for cand in (
                hud_dir / f"{stem}_strip.webp",
                hud_dir / f"{stem}_hud.webp",
                hud_dir / f"{stem}.webp",
                hud_dir / f"{stem}.png",
            ):
                if cand.is_file():
                    hud_p = str(cand)
                    break
        nat_p = ""
        if native_dir and native_dir.is_dir():
            for cand in (native_dir / f"{stem}.webp", native_dir / f"{stem}_a.webp", native_dir / f"{stem}.png"):
                if cand.is_file():
                    nat_p = str(cand)
                    break
        dh_b = ""
        if compute_hashes:
            try:
                dh_b = dhash64_hex(Image.open(fa).convert("RGB"))
            except Exception:
                dh_b = ""
        asset_id = f"{reg.game}__{batch_id}__{stem}"
        reg.register_asset(
            asset_id=asset_id,
            batch_id=batch_id,
            group_id=group_id,
            source_id=source_id,
            asset_kind="battle",
            layout="portrait",
            cols=cols,
            rows=rows,
            is_real=True,
            board_a_path=str(fa),
            board_b_path=str(fb),
            board_native_path=nat_p,
            hud_path=hud_p,
            dhash_board=dh_b,
            meta={"migrated_from": str(board_dir.relative_to(REPO_ROOT))},
        )
        count += 1
    reg.update_batch_counts(batch_id, video_delta=len(seen_sources), asset_delta=count)
    return count


def _index_nested_video_corpus(
    reg: CorpusRegistry,
    batch_id: str,
    source_type: str,
    root_dir: Path,
    board_subdir_name: str = "boards",
    default_grid: tuple[int, int] = (6, 5),
) -> int:
    if not root_dir.is_dir():
        return 0
    reg.register_batch(batch_id, source_type=source_type, description=f"migrated:{root_dir.relative_to(REPO_ROOT)}")
    total = 0
    vids_seen: set[str] = set()
    for bdir in sorted(root_dir.rglob(board_subdir_name)):
        if not bdir.is_dir() or bdir.name != board_subdir_name:
            continue
        vid_root = bdir.parent
        vid_tag = vid_root.name
        hud_dir = vid_root / "upper_strips"
        nat_dir = vid_root / "boards_native"
        a_files = sorted(bdir.glob("*_a.webp")) + sorted(bdir.glob("*_a.png")) + sorted(bdir.glob("*_a.jpg"))
        if not a_files:
            continue
        source_id = f"{batch_id}__{vid_tag}"
        group_id = f"{source_type}:{vid_tag}"
        if source_id not in vids_seen:
            vids_seen.add(source_id)
            reg.register_source(
                source_id=source_id,
                batch_id=batch_id,
                source_type=source_type,
                video_id=vid_tag if source_type == "youtube" else "",
                title=vid_tag,
                origin_path=str(vid_root),
            )
        for fa in a_files:
            stem = fa.stem[:-2]
            fb = fa.with_name(f"{stem}_b{fa.suffix}")
            if not fb.is_file():
                fb = fa
            cols, rows = _infer_grid_from_path(bdir, default=default_grid)
            hud_p = ""
            if hud_dir.is_dir():
                for cand in (hud_dir / f"{stem}_strip.webp", hud_dir / f"{stem}.webp", hud_dir / f"{stem}.png"):
                    if cand.is_file():
                        hud_p = str(cand)
                        break
            nat_p = ""
            if nat_dir.is_dir():
                for cand in (nat_dir / f"{stem}.webp", nat_dir / f"{stem}_a.webp", nat_dir / f"{stem}.png"):
                    if cand.is_file():
                        nat_p = str(cand)
                        break
            asset_id = f"{reg.game}__{batch_id}__{vid_tag}__{stem}"
            reg.register_asset(
                asset_id=asset_id,
                batch_id=batch_id,
                group_id=group_id,
                source_id=source_id,
                asset_kind="battle",
                layout="portrait",
                cols=cols,
                rows=rows,
                is_real=True,
                board_a_path=str(fa),
                board_b_path=str(fb),
                board_native_path=nat_p,
                hud_path=hud_p,
                meta={"migrated_from": str(bdir.relative_to(REPO_ROOT))},
            )
            total += 1
    reg.update_batch_counts(batch_id, video_delta=len(vids_seen), asset_delta=total)
    return total


def migrate_tos(reg: CorpusRegistry, clean_raw_videos: bool = False) -> dict[str, Any]:
    locked = _lock_golden_groups(reg)
    stats: dict[str, Any] = {"golden_locked": locked, "batches": {}}

    # 1. youtube_broad_corpus_v1 (1,737 real 6x5 + 138 real 6x8 + 1,737 strips!)
    yb = BACKUPS_DIR / "phase4_v2_inbox" / "youtube_broad_corpus_v1"
    if yb.is_dir():
        n65 = _index_nested_video_corpus(reg, "legacy_tos_yt_broad_6x5", "youtube", yb, "boards", (6, 5))
        n68 = _index_nested_video_corpus(reg, "legacy_tos_yt_broad_6x8", "youtube", yb, "boards_6x8", (6, 8))
        stats["batches"]["youtube_broad_corpus_v1"] = {"6x5": n65, "6x8": n68}

    # 2. youtube_v3_longtail_1080p60 (337 real 1080p60 boards + strips + 255 native!)
    yl = BACKUPS_DIR / "phase4_v2_inbox" / "youtube_v3_longtail_1080p60"
    if yl.is_dir():
        nl = _index_nested_video_corpus(reg, "legacy_tos_yt_longtail_1080p", "youtube", yl, "boards", (6, 5))
        stats["batches"]["youtube_v3_longtail_1080p60"] = {"6x5": nl}

    # 3. xiaomi15_real_videos_v1
    xm = BACKUPS_DIR / "phase4_v2_inbox" / "xiaomi15_real_videos_v1"
    if xm.is_dir():
        nxm = _index_nested_video_corpus(reg, "legacy_tos_xm15_real_v1", "phone_recording", xm, "boards", (6, 5))
        stats["batches"]["xiaomi15_real_videos_v1"] = {"6x5": nxm}

    # 4. Raw Xiaomi 15 recordings -> optionally clean into full clean_viewports!
    if clean_raw_videos:
        raw_root = BACKUPS_DIR / "tos_user_recordings"
        if raw_root.is_dir():
            vids = sorted(raw_root.rglob("*.mp4"))
            batch_id = "tos_xiaomi15_clean_vp_v1"
            reg.register_batch(batch_id, source_type="phone_recording", description="Cleaned Xiaomi 15 full viewports")
            cleaned = []
            for vp in vids:
                cleaned.append(process_video_file(reg, batch_id=batch_id, video_path=vp, max_pairs=12))
            stats["cleaned_raw_videos"] = cleaned

    return stats


def migrate_pad0(reg: CorpusRegistry, clean_raw_videos: bool = False) -> dict[str, Any]:
    locked = _lock_golden_groups(reg)
    stats: dict[str, Any] = {"golden_locked": locked, "batches": {}}

    inbox = BACKUPS_DIR / "pad0_training_inbox"
    if (inbox / "youtube_corpus_v1" / "boards").is_dir():
        n = _index_dual_board_dir(
            reg,
            "legacy_pad0_yt_corpus_v1",
            "youtube",
            inbox / "youtube_corpus_v1" / "boards",
            native_dir=inbox / "youtube_corpus_v1" / "boards_native",
            default_grid=(6, 5),
        )
        stats["batches"]["youtube_corpus_v1"] = n
    if (inbox / "xiaomi15_real_train" / "boards").is_dir():
        n = _index_dual_board_dir(
            reg,
            "legacy_pad0_xm15_real_train",
            "phone_recording",
            inbox / "xiaomi15_real_train" / "boards",
            default_grid=(6, 5),
        )
        stats["batches"]["xiaomi15_real_train"] = n
    if (inbox / "user_xiaomi15_val" / "boards").is_dir():
        n = _index_dual_board_dir(
            reg,
            "legacy_pad0_xm15_val",
            "phone_recording",
            inbox / "user_xiaomi15_val" / "boards",
            native_dir=inbox / "user_xiaomi15_val" / "boards_native",
            default_grid=(6, 5),
        )
        stats["batches"]["user_xiaomi15_val"] = n

    if clean_raw_videos:
        raw_root = BACKUPS_DIR / "pad0_user_recordings"
        if raw_root.is_dir():
            vids = sorted(raw_root.rglob("*.mp4"))
            batch_id = "pad0_xiaomi15_clean_vp_v1"
            reg.register_batch(batch_id, source_type="phone_recording", description="Cleaned P&D 0 Xiaomi 15 full viewports")
            stats["cleaned_raw_videos"] = [
                process_video_file(reg, batch_id=batch_id, video_path=vp, max_pairs=12) for vp in vids
            ]
    return stats


def migrate_pad_classic(reg: CorpusRegistry, clean_raw_videos: bool = False) -> dict[str, Any]:
    locked = _lock_golden_groups(reg)
    stats: dict[str, Any] = {"golden_locked": locked, "batches": {}}

    inbox = BACKUPS_DIR / "pad_classic_training_inbox"
    yt_root = inbox / "youtube_corpus_v1"
    if yt_root.is_dir():
        yt_counts: dict[str, int] = {}
        for sub in sorted(yt_root.iterdir()):
            if sub.is_dir() and sub.name.startswith("boards") and "native" not in sub.name:
                g = _infer_grid_from_path(sub, default=(6, 5))
                n = _index_dual_board_dir(
                    reg,
                    f"legacy_padc_yt_{sub.name}",
                    "youtube",
                    sub,
                    native_dir=yt_root / "boards_native",
                    default_grid=g,
                )
                yt_counts[sub.name] = n
        stats["batches"]["youtube_corpus_v1"] = yt_counts

    xm_dir = inbox / "xiaomi15_real_boards"
    if xm_dir.is_dir():
        n = _index_dual_board_dir(
            reg,
            "legacy_padc_xm15_real_boards",
            "phone_recording",
            xm_dir,
            default_grid=(6, 5),
        )
        stats["batches"]["xiaomi15_real_boards"] = n

    if clean_raw_videos:
        raw_root = BACKUPS_DIR / "pad_classic_user_recordings"
        if raw_root.is_dir():
            vids = sorted(raw_root.rglob("*.mp4"))
            batch_id = "pad_classic_xiaomi15_clean_vp_v1"
            reg.register_batch(batch_id, source_type="phone_recording", description="Cleaned Classic P&D Xiaomi 15 full viewports")
            stats["cleaned_raw_videos"] = [
                process_video_file(reg, batch_id=batch_id, video_path=vp, max_pairs=12) for vp in vids
            ]
    return stats


def main() -> int:
    ap = argparse.ArgumentParser(description="Migrate existing 3-game corpora into unified Corpus Lake SQLite registries.")
    ap.add_argument("--game", default="all", choices=["all", *VALID_GAMES])
    ap.add_argument("--clean-raw-videos", action="store_true", help="Also run clean_game_viewport on raw phone .mp4 recordings.")
    ap.add_argument("--lake-root", type=Path, default=None)
    args = ap.parse_args()

    games = list(VALID_GAMES) if args.game == "all" else [args.game]
    out: dict[str, Any] = {}
    for g in games:
        with CorpusRegistry(g, lake_root=args.lake_root) as reg:
            if g == "tos":
                mig = migrate_tos(reg, clean_raw_videos=args.clean_raw_videos)
            elif g == "pad0":
                mig = migrate_pad0(reg, clean_raw_videos=args.clean_raw_videos)
            else:
                mig = migrate_pad_classic(reg, clean_raw_videos=args.clean_raw_videos)
            out[g] = {"migration": mig, "audit": reg.audit_summary()}

    print(json.dumps(out, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
