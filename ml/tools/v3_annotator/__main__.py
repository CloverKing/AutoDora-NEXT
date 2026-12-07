r"""
CLI entrypoint for `ml.tools.v3_annotator`:

  # 1. Extract real Xiaomi 15 videos + prelabel local broad corpus into SQLite:
  ml\.venv\Scripts\python.exe -m ml.tools.v3_annotator ingest

  # 2. Launch interactive 4-view web workbench at http://127.0.0.1:7870:
  ml\.venv\Scripts\python.exe -m ml.tools.v3_annotator serve --port 7870

  # 3. Export group-disjoint V3 golden dataset + sub-patches:
  ml\.venv\Scripts\python.exe -m ml.tools.v3_annotator export
"""

from __future__ import annotations

import argparse
import json
import webbrowser
from pathlib import Path

from ml.tools.v3_annotator.db import AnnotatorDB
from ml.tools.v3_annotator.exporter import export_v3_golden_dataset, export_verified_v4_dataset
from ml.tools.v3_annotator.prelabel_engine import (
    FourTeacherPrelabeler,
    extract_real_videos_to_inbox,
    ingest_corpus_into_db,
    ingest_raw_videos_or_staging_to_workbench,
)
from ml.tools.v3_annotator.server import create_workbench_server

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_DB = REPO_ROOT / "ml" / "datasets" / "v3_annotator_workspace" / "annotations.sqlite"
DEFAULT_EXPORT = REPO_ROOT / "ml" / "datasets" / "phase4_v3"
DEFAULT_V4_EXPORT = REPO_ROOT / "ml" / "datasets" / "verified_v4"


def main() -> int:
    ap = argparse.ArgumentParser(description="AutoDora V3 Semi-Automatic Annotator & Active-Learning Workbench")
    sub = ap.add_subparsers(dest="cmd")

    p_ing = sub.add_parser("ingest", help="Extract optional real videos and prelabel local corpora into SQLite")
    p_ing.add_argument("--db", type=Path, default=DEFAULT_DB)
    p_ing.add_argument("--real-videos-dir", type=Path, default=None, help="Optional folder of real device .mp4 videos")
    p_ing.add_argument("--skip-broad", action="store_true", help="Skip youtube_broad_corpus_v1 ingestion")
    p_ing.add_argument("--only-longtail-v3", action="store_true", help="Only append youtube_v3_longtail_1080p60")

    p_raw = sub.add_parser("ingest-raw", help="Extract raw dual frames from videos/images into Stage-1 RAW_SCENE queue")
    p_raw.add_argument("--db", type=Path, default=DEFAULT_DB)
    p_raw.add_argument("--game", choices=["tos", "pad0", "pad_classic"], default="tos")
    p_raw.add_argument("--origin", default="phone_pull")
    p_raw.add_argument("--target-pairs", type=int, default=16)
    p_raw.add_argument("paths", nargs="+", type=Path, help="Video/image files or directories to enqueue into Stage 1")

    p_srv = sub.add_parser("serve", help="Start local web workbench server")
    p_srv.add_argument("--db", type=Path, default=DEFAULT_DB)
    p_srv.add_argument("--host", default="127.0.0.1")
    p_srv.add_argument("--port", type=int, default=7870)
    p_srv.add_argument("--export-dir", type=Path, default=DEFAULT_EXPORT)
    p_srv.add_argument("--v4-export-dir", type=Path, default=DEFAULT_V4_EXPORT)
    p_srv.add_argument("--open-browser", action="store_true")

    p_exp = sub.add_parser("export", help="Export group-disjoint V3 golden dataset")
    p_exp.add_argument("--db", type=Path, default=DEFAULT_DB)
    p_exp.add_argument("--out", type=Path, default=DEFAULT_EXPORT)
    p_exp.add_argument("--reviewed-only", action="store_true")

    p_exp4 = sub.add_parser("export-v4", help="Export strictly verified V4 3-game dataset + training certificate")
    p_exp4.add_argument("--db", type=Path, default=DEFAULT_DB)
    p_exp4.add_argument("--out", type=Path, default=DEFAULT_V4_EXPORT)

    p_st = sub.add_parser("stats", help="Print SQLite workspace statistics")
    p_st.add_argument("--db", type=Path, default=DEFAULT_DB)

    args = ap.parse_args()
    cmd = args.cmd or "serve"

    if cmd == "ingest":
        inbox = REPO_ROOT / "backups" / "phase4_v2_inbox"
        roots: list[tuple[str, Path, float]] = []
        xm_out = inbox / "xiaomi15_real_videos_v1"
        if args.real_videos_dir and args.real_videos_dir.is_dir():
            vids = sorted(args.real_videos_dir.glob("*.mp4"))
            print(f"[INGEST] Extracting {len(vids)} real device videos -> {xm_out} ...", flush=True)
            xm_mf = extract_real_videos_to_inbox(vids, xm_out)
            print(f"[INGEST] Extracted real videos: {json.dumps({k: v for k, v in xm_mf.items() if k != 'items'})}", flush=True)
        if args.only_longtail_v3:
            lt_dir = inbox / "youtube_v3_longtail_1080p60"
            if lt_dir.is_dir():
                roots.append(("yt_longtail_1080p60", lt_dir, 1.5))
        else:
            if xm_out.is_dir():
                roots.append(("xiaomi15_real_v1", xm_out, 3.0))
            if not args.skip_broad:
                broad_dir = inbox / "youtube_broad_corpus_v1"
                if broad_dir.is_dir():
                    roots.append(("yt_broad_v1", broad_dir, 1.0))
            lt_dir = inbox / "youtube_v3_longtail_1080p60"
            if lt_dir.is_dir():
                roots.append(("yt_longtail_1080p60", lt_dir, 1.5))

        db = AnnotatorDB(args.db)
        try:
            pre = FourTeacherPrelabeler(REPO_ROOT)
            counts = ingest_corpus_into_db(db, pre, roots)
            stats = db.get_dashboard_stats()
            print(f"[INGEST-DONE] Ingested={counts}")
            print(json.dumps(stats, ensure_ascii=False, indent=2))
        finally:
            db.close()
        return 0

    if cmd == "ingest-raw":
        db = AnnotatorDB(args.db)
        try:
            res = ingest_raw_videos_or_staging_to_workbench(
                db, list(args.paths), game=args.game, origin=args.origin, target_pairs=args.target_pairs
            )
            print(json.dumps({"ok": True, **res, "stats": db.get_dashboard_stats()}, ensure_ascii=False, indent=2))
        finally:
            db.close()
        return 0

    if cmd == "export":
        db = AnnotatorDB(args.db)
        try:
            summary = export_v3_golden_dataset(db, args.out, reviewed_only=args.reviewed_only)
            print(json.dumps(summary, ensure_ascii=False, indent=2))
        finally:
            db.close()
        return 0

    if cmd == "export-v4":
        db = AnnotatorDB(args.db)
        try:
            cert = export_verified_v4_dataset(db, args.out)
            print(json.dumps(cert, ensure_ascii=False, indent=2))
        finally:
            db.close()
        return 0

    if cmd == "stats":
        db = AnnotatorDB(args.db)
        try:
            print(json.dumps(db.get_dashboard_stats(), ensure_ascii=False, indent=2))
        finally:
            db.close()
        return 0

    # Default: `serve`
    db = AnnotatorDB(args.db)
    srv = create_workbench_server(
        db,
        host=args.host,
        port=args.port,
        export_dir=args.export_dir,
        v4_export_dir=getattr(args, "v4_export_dir", DEFAULT_V4_EXPORT),
    )
    url = f"http://{args.host}:{args.port}"
    print(f"[V3-ANNOTATOR] Workbench listening on {url} (DB: {args.db})", flush=True)
    if getattr(args, "open_browser", False):
        webbrowser.open(url)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
        db.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
