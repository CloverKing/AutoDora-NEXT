#!/usr/bin/env python3
"""
CLI Entry Point for Unified 3-Game Supervised Review & Active Learning Workbench
================================================================================
Examples:
  python -m ml.tools.review_workbench --game tos --mode random --limit 30
  python -m ml.tools.review_workbench --game pad0 --mode uncertain --limit 25
  python -m ml.tools.review_workbench --game pad_classic --mode random --limit 25
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys
import webbrowser

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from ml.tools.corpus_registry import VALID_GAMES  # noqa: E402
from ml.tools.review_workbench.server import ReviewWorkbenchServer  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description="AutoDora-NEXT 3-Game Supervised Review & Active Learning Workbench.")
    ap.add_argument("--game", required=True, choices=VALID_GAMES)
    ap.add_argument("--mode", default="random", choices=["random", "uncertain"])
    ap.add_argument("--limit", type=int, default=30)
    ap.add_argument("--batch-id", type=str, default=None)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--model", type=Path, default=None, help="Optional candidate .onnx override.")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args()

    srv = ReviewWorkbenchServer(
        game=args.game,
        mode=args.mode,
        limit=args.limit,
        batch_id=args.batch_id,
        seed=args.seed,
        model_onnx=args.model,
        port=args.port,
    )
    print(
        f"[ReviewWorkbench] game={args.game} mode={args.mode} queued={len(srv.queue)} -> {srv.url}",
        flush=True,
    )
    if not args.no_browser:
        webbrowser.open(srv.url)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n[ReviewWorkbench] Stopped cleanly.")
    finally:
        srv.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
