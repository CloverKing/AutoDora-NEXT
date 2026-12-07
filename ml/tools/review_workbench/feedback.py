"""
Closed-Loop Human Review Feedback Exporters (`ml/tools/review_workbench/feedback.py`)
=====================================================================================
Connects human review verdicts recorded in `CorpusRegistry` directly to the 3 closed-loop tracks:
  1. `export_review_supplements(registry, tag)` -> exports all human `fix` corrections into
     `ml/datasets/<game_ds>/supplements/<tag>/` ready for Multi-LoRA fine-tuning (<=15% cap).
  2. `sync_pinned_golden_cases(registry)` -> appends human-starred (`★`) frames into
     `ml/datasets/golden_regression/<game>/manifest.json` while keeping `split_locks=golden_holdout`.
  3. `build_blind_audit_report(registry)` -> computes real human-verified blind audit accuracy,
     pass/fix/reject breakdown, and top confusion pairs.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
from typing import Any

from ml.tools.corpus_registry import CorpusRegistry, REPO_ROOT

GAME_DATASET_DIRS: dict[str, Path] = {
    "tos": REPO_ROOT / "ml" / "datasets" / "phase4_v3",
    "pad0": REPO_ROOT / "ml" / "datasets" / "pad0_v1",
    "pad_classic": REPO_ROOT / "ml" / "datasets" / "pad_classic_v1",
}
GOLDEN_ROOT = REPO_ROOT / "ml" / "datasets" / "golden_regression"


def _elem_short_code(game: str, elem_name: str) -> str:
    m = {
        "WATER": "W",
        "FIRE": "F",
        "WOOD": "G",
        "LIGHT": "L",
        "DARK": "D",
        "HEART": "H",
        "JAMMER": "J",
        "POISON": "P",
        "MORTAL_POISON": "M",
        "BOMB": "B",
        "HIDDEN": "?",
        "EMPTY": ".",
        "UNKNOWN": "?",
    }
    return m.get(elem_name.upper(), "?")


def export_review_supplements(
    registry: CorpusRegistry,
    tag: str | None = None,
    datasets_root_override: Path | None = None,
) -> dict[str, Any]:
    """
    Exports all `fix`-verdict human-corrected assets into a clean cumulative supplement folder:
      `<dataset_dir>/supplements/<tag>/review_manifest.json` + copied dual board frames!
    """
    rows = registry.conn.execute(
        """
        SELECT a.*, re.correction_json, re.notes, re.model_version, re.created_at AS reviewed_at
        FROM assets a
        JOIN review_events re ON re.event_id = (
            SELECT MAX(event_id) FROM review_events WHERE asset_id = a.asset_id AND verdict = 'fix'
        )
        WHERE a.review_status = 'fix'
        ORDER BY re.created_at ASC
        """
    ).fetchall()

    tag_str = tag or f"{datetime.now(timezone.utc).strftime('%Y%m%d')}_human_review"
    base_ds = datasets_root_override or GAME_DATASET_DIRS[registry.game]
    out_dir = base_ds / "supplements" / tag_str
    frames_dir = out_dir / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)

    items: list[dict[str, Any]] = []
    for r in rows:
        a = dict(r)
        corr = json.loads(a.get("correction_json") or "{}")
        src_a = Path(a["board_a_path"]) if a.get("board_a_path") else None
        src_b = Path(a["board_b_path"]) if a.get("board_b_path") else src_a
        dst_a_str, dst_b_str = "", ""
        if src_a and src_a.is_file():
            dst_a = frames_dir / f"{a['asset_id']}_a{src_a.suffix}"
            shutil.copy2(src_a, dst_a)
            dst_a_str = str(dst_a)
        if src_b and src_b.is_file():
            dst_b = frames_dir / f"{a['asset_id']}_b{src_b.suffix}"
            shutil.copy2(src_b, dst_b)
            dst_b_str = str(dst_b)

        items.append(
            {
                "asset_id": a["asset_id"],
                "group_id": a["group_id"],
                "game": registry.game,
                "cols": int(a["cols"]),
                "rows": int(a["rows"]),
                "board_a_path": dst_a_str,
                "board_b_path": dst_b_str,
                "hud_path": a.get("hud_path", ""),
                "correction": corr,
                "notes": a.get("notes", ""),
                "model_version": a.get("model_version", ""),
                "reviewed_at": a.get("reviewed_at", ""),
            }
        )

    manifest = {
        "schema_version": 1,
        "game": registry.game,
        "tag": tag_str,
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "count": len(items),
        "items": items,
    }
    manifest_path = out_dir / "review_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return {"game": registry.game, "tag": tag_str, "exported_count": len(items), "manifest_path": str(manifest_path)}


def sync_pinned_golden_cases(
    registry: CorpusRegistry,
    golden_root_override: Path | None = None,
) -> dict[str, Any]:
    """
    Promotes all human-starred (`pinned_golden = 1`) reviewed assets into the game's
    `golden_regression/<game>/manifest.json` without duplicating existing case IDs.
    """
    rows = registry.conn.execute(
        """
        SELECT a.*,
               (SELECT correction_json FROM review_events WHERE asset_id = a.asset_id AND verdict IN ('pass', 'fix') ORDER BY event_id DESC LIMIT 1) AS corr_json
        FROM assets a
        WHERE a.pinned_golden = 1 AND a.review_status IN ('pass', 'fix')
        ORDER BY a.created_at ASC
        """
    ).fetchall()

    g_root = golden_root_override or GOLDEN_ROOT
    manifest_path = g_root / registry.game / "manifest.json"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    if manifest_path.is_file():
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
    else:
        data = {"schema_version": 1, "game": registry.game, "models": {}}

    model_key = {
        "tos": "tos_board_master_v3",
        "pad0": "pad0_board_v1",
        "pad_classic": "pad_classic_board_v1",
    }[registry.game]
    cases: list[dict[str, Any]] = data.setdefault("models", {}).setdefault(model_key, [])
    existing_ids = {str(c.get("id", "")) for c in cases}

    added = 0
    for r in rows:
        a = dict(r)
        cid = f"human_golden_{a['asset_id']}"
        if cid in existing_ids:
            continue
        corr = json.loads(a.get("corr_json") or "{}")
        cols, rows_n = int(a["cols"]), int(a["rows"])
        entry: dict[str, Any] = {
            "id": cid,
            "tag": "human_review_pinned",
            "group_id": a["group_id"],
            "rows": rows_n,
            "cols": cols,
            "frame_a": a["board_a_path"],
            "frame_b": a["board_b_path"] or a["board_a_path"],
        }
        # If exact cell elements were recorded in correction/verified cells, encode expected_elements!
        cells = corr.get("cells")
        if isinstance(cells, list) and len(cells) == cols * rows_n:
            row_strs = []
            for rr in range(rows_n):
                codes = [_elem_short_code(registry.game, str(cells[rr * cols + cc].get("element", "?"))) for cc in range(cols)]
                row_strs.append(" ".join(codes))
            entry["expected_elements"] = " / ".join(row_strs)
            entry["min_element_acc"] = 1.0
        cases.append(entry)
        existing_ids.add(cid)
        added += 1

    data["updated_at"] = datetime.now(timezone.utc).isoformat()
    manifest_path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return {"game": registry.game, "model_key": model_key, "added_golden": added, "total_golden_for_model": len(cases), "manifest_path": str(manifest_path)}


def build_blind_audit_report(registry: CorpusRegistry) -> dict[str, Any]:
    counts = {
        str(r["review_status"]): int(r["cnt"])
        for r in registry.conn.execute("SELECT review_status, COUNT(*) AS cnt FROM assets GROUP BY review_status").fetchall()
    }
    n_pass = counts.get("pass", 0)
    n_fix = counts.get("fix", 0)
    n_reject = counts.get("reject", 0)
    n_unrev = counts.get("unreviewed", 0)
    valid_judged = n_pass + n_fix
    pass_rate = (n_pass / float(valid_judged)) if valid_judged > 0 else None

    # Tally top correction categories from review_events
    fix_events = registry.conn.execute(
        "SELECT correction_json, notes FROM review_events WHERE verdict = 'fix'"
    ).fetchall()
    total_cells_fixed = 0
    confusion_pairs: dict[str, int] = {}
    for ev in fix_events:
        corr = json.loads(ev["correction_json"] or "{}")
        edits = corr.get("edited_cells", [])
        if isinstance(edits, list):
            total_cells_fixed += len(edits)
            for ed in edits:
                pair = f"{ed.get('pred_element', '?')}->{ed.get('true_element', '?')}"
                confusion_pairs[pair] = confusion_pairs.get(pair, 0) + 1

    top_confusions = sorted(confusion_pairs.items(), key=lambda kv: kv[1], reverse=True)[:10]
    report = {
        "game": registry.game,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "counts": {
            "pass": n_pass,
            "fix": n_fix,
            "reject": n_reject,
            "unreviewed": n_unrev,
            "valid_judged": valid_judged,
        },
        "full_board_pass_rate": round(pass_rate, 4) if pass_rate is not None else None,
        "total_cells_corrected": total_cells_fixed,
        "top_confusion_pairs": [{"pair": k, "count": v} for k, v in top_confusions],
    }
    out_p = registry.game_root / "qa_grids" / "latest_review_report.json"
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return report
