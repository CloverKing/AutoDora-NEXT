#!/usr/bin/env python3
"""
Audit & Clean Defective Pending Stock-Mined `RAW_SCENE` Samples (`ml/tools/audit_and_clean_pending_raw_scenes.py`)
==================================================================================================================
Runs the calibrated `verify_tos_turn_gap_and_crop` gate across currently `PENDING` `stock_p1:*` and
`stock_p2:*` `RAW_SCENE` rows in `annotations.sqlite`:
  - NEVER touches `REVIEWED`, `FLAGGED`/`DOUBTFUL`, or manual `phone_pull`/`chat_attachment` rows!
  - Default mode is `--dry-run` (read-only audit + generates KEEP vs REJECT visual QA contact sheets).
  - `--apply` safely marks ONLY confirmed defective `PENDING` `stock_p*` rows as `REJECTED` using
    a short SQLite busy-timeout transaction (safe even while the Workbench HTTP server is open).
"""

from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
import sys

import numpy as np
from PIL import Image, ImageDraw

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from ml.tools.clean_game_viewport import verify_tos_turn_gap_and_crop  # noqa: E402

DEFAULT_DB = REPO_ROOT / "ml" / "datasets" / "v3_annotator_workspace" / "annotations.sqlite"


def _save_qa_sheet(items: list[tuple[Path, str, str]], out_path: Path, max_items: int = 48) -> Path | None:
    if not items:
        return None
    picked = items
    if len(items) > max_items:
        step = len(items) / float(max_items)
        picked = [items[int(i * step)] for i in range(max_items)]
    cols, cell_w, cell_h = 6, 216, 390
    rows = (len(picked) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * cell_w, rows * cell_h), (16, 19, 28))
    draw = ImageDraw.Draw(sheet)
    for idx, (img_p, line1, line2) in enumerate(picked):
        r, c = divmod(idx, cols)
        x0, y0 = c * cell_w, r * cell_h
        try:
            im = Image.open(img_p).convert("RGB")
            im.thumbnail((cell_w - 6, cell_h - 32), Image.Resampling.BILINEAR)
            sheet.paste(im, (x0 + (cell_w - im.width) // 2, y0 + 2))
        except Exception:
            pass
        draw.rectangle((x0, y0, x0 + cell_w - 1, y0 + cell_h - 1), outline=(66, 82, 108), width=1)
        draw.rectangle((x0 + 1, y0 + cell_h - 30, x0 + cell_w - 2, y0 + cell_h - 2), fill=(12, 16, 24))
        draw.text((x0 + 4, y0 + cell_h - 28), line1[:31], fill=(220, 240, 255))
        draw.text((x0 + 4, y0 + cell_h - 14), line2[:31], fill=(252, 180, 160))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, format="JPEG", quality=86)
    return out_path


def main() -> int:
    ap = argparse.ArgumentParser(description="Audit & optionally clean defective PENDING stock_p1/stock_p2 RAW_SCENE rows.")
    ap.add_argument("--db", type=Path, default=DEFAULT_DB)
    ap.add_argument("--qa-dir", type=Path, default=REPO_ROOT / "backups" / "corpus_lake" / "tos" / "user_media_staging" / "pending_stock_audit")
    ap.add_argument("--apply", action="store_true", help="Mark confirmed defective PENDING stock_p* rows as REJECTED.")
    ap.add_argument("--include-clipped-p2-1282", action="store_true", help="Also reject old 720x1282 chopped P2 phone crops so fixed full-20:9 P2 re-mining can replace them.")
    args = ap.parse_args()

    conn = sqlite3.connect(f"file:{args.db.as_posix()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        """
        SELECT sample_id, source_dataset, video_id, media_a_path, media_b_path
        FROM samples
        WHERE game='tos' AND kind='RAW_SCENE' AND status='PENDING' AND source_dataset LIKE 'stock_p%'
        ORDER BY source_dataset, sample_id
        """
    ).fetchall()
    conn.close()

    keep_items: list[tuple[Path, str, str]] = []
    bad_items: list[tuple[Path, str, str]] = []
    bad_ids: list[tuple[str, str]] = []
    rc: Counter = Counter()
    by_src_keep: Counter = Counter()
    by_src_bad: Counter = Counter()

    for r in rows:
        sid = str(r["sample_id"])
        sd = str(r["source_dataset"] or "")
        pa = Path(str(r["media_a_path"] or ""))
        pb = Path(str(r["media_b_path"] or r["media_a_path"] or ""))
        if not pa.is_file():
            bad_ids.append((sid, "missing_file"))
            rc["missing_file"] += 1
            by_src_bad[sd] += 1
            continue
        ra = np.asarray(Image.open(pa).convert("RGB"), dtype=np.uint8)
        rb = np.asarray(Image.open(pb).convert("RGB"), dtype=np.uint8) if (pb.is_file() and pb != pa) else None
        h, w, _ = ra.shape
        if args.include_clipped_p2_1282 and sd.startswith("stock_p2:long_phone_remine") and w == 720 and h == 1282:
            ok, reason = False, "chopped_20_9_phone_720x1282"
        else:
            ok, _vp, reason = verify_tos_turn_gap_and_crop(ra, rb, allow_popup=False, require_cropped_portrait=True)
        short_sd = sd.replace("stock_p1:", "p1:").replace("stock_p2:", "p2:")
        if ok:
            keep_items.append((pa, f"{short_sd[:18]}|{w}x{h}", "CLEAN"))
            by_src_keep[sd] += 1
        else:
            bad_items.append((pa, f"{short_sd[:18]}|{w}x{h}", reason))
            bad_ids.append((sid, reason))
            rc[reason.split(":")[0]] += 1
            by_src_bad[sd] += 1

    args.qa_dir.mkdir(parents=True, exist_ok=True)
    p_keep = _save_qa_sheet(keep_items, args.qa_dir / "qa_pending_audit_KEEP.jpg")
    p_bad = _save_qa_sheet(bad_items, args.qa_dir / "qa_pending_audit_BAD.jpg")

    applied = 0
    if args.apply and bad_ids:
        wconn = sqlite3.connect(str(args.db), timeout=30.0)
        now = datetime.now(timezone.utc).isoformat()
        try:
            with wconn:
                for sid, rsn in bad_ids:
                    cur = wconn.execute(
                        "UPDATE samples SET status='REJECTED', updated_at=? WHERE sample_id=? AND status='PENDING' AND kind='RAW_SCENE' AND source_dataset LIKE 'stock_p%'",
                        (now, sid),
                    )
                    applied += int(cur.rowcount or 0)
        finally:
            wconn.close()

    summary = {
        "mode": "APPLY" if args.apply else "DRY_RUN",
        "total_pending_stock": len(rows),
        "clean_keep": len(keep_items),
        "defective_bad": len(bad_ids),
        "applied_rejected": applied,
        "reasons": dict(rc.most_common()),
        "by_source_keep": dict(by_src_keep),
        "by_source_bad": dict(by_src_bad),
        "qa_keep": str(p_keep) if p_keep else None,
        "qa_bad": str(p_bad) if p_bad else None,
    }
    (args.qa_dir / "pending_audit_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
