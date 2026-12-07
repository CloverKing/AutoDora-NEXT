#!/usr/bin/env python3
"""
Multi-LoRA Merger, Zero-Overhead ONNX Exporter & Mandatory Golden A/B Promotion Gate
====================================================================================
Reads `ml/loras/<model_key>/merge_recipe.json`, loads the SHA-256 locked frozen base
checkpoint, merges 0..M enabled topic LoRAs (`weighted` or `ties`), exports a clean vanilla
FP32 ONNX model with ZERO runtime LoRA overhead, and automatically runs the game's isolated
Golden Real-Device A/B Regression Gate before touching `android/app/src/main/assets/models/`.

Usage:
  python ml/tools/merge_loras_and_export.py --model pad0_board_v1
  python ml/tools/merge_loras_and_export.py --model tos_board_master_v3 --dry-run
  python ml/tools/merge_loras_and_export.py --game all --dry-run
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from ml.lora import (  # noqa: E402
    default_recipe_path,
    load_base_state_dict,
    load_lora_adapter,
    merge_lora_adapters_into_state_dict,
)
from ml.model_factory import get_model_spec, list_model_keys  # noqa: E402
from ml.regression_gate import evaluate_and_promote_candidate  # noqa: E402


def _resolve_repo_path(raw: str) -> Path:
    p = Path(raw)
    if p.is_absolute():
        return p
    return (REPO_ROOT / p).resolve()


def merge_and_export_one(
    model_key: str,
    recipe_path: Path | None = None,
    out_onnx: Path | None = None,
    dry_run: bool = False,
    skip_gate: bool = False,
    force_promote: bool = False,
    allow_base_hash_mismatch: bool = False,
) -> dict[str, Any]:
    spec = get_model_spec(model_key)
    rpath = recipe_path or default_recipe_path(model_key)
    if not rpath.is_file():
        raise FileNotFoundError(
            f"[{model_key}] merge_recipe.json not found at {rpath}. "
            f"Run `python ml/tools/freeze_base_checkpoints.py --model {model_key}` first."
        )

    recipe = json.loads(rpath.read_text(encoding="utf-8"))
    if recipe.get("model_key") != model_key:
        raise ValueError(f"Recipe model_key={recipe.get('model_key')} != {model_key}")

    base_path = _resolve_repo_path(recipe["base_checkpoint"])
    if not base_path.is_file():
        raise FileNotFoundError(f"[{model_key}] Frozen base checkpoint missing: {base_path}")

    base_state, actual_base_sha, base_meta = load_base_state_dict(base_path)
    recipe_sha = recipe.get("base_sha256")
    if recipe_sha and recipe_sha != actual_base_sha and not allow_base_hash_mismatch:
        raise ValueError(
            f"[{model_key}] Recipe base_sha256={recipe_sha[:12]} != actual base={actual_base_sha[:12]}"
        )

    adapter_pairs: list[tuple[dict[str, Any], float]] = []
    for entry in recipe.get("adapters", []):
        if not entry.get("enabled", True):
            continue
        weight = float(entry.get("weight", 1.0))
        if weight == 0.0:
            continue
        ad_path = _resolve_repo_path(entry["path"])
        if not ad_path.is_file():
            raise FileNotFoundError(f"[{model_key}] Enabled LoRA adapter not found: {ad_path}")
        payload = load_lora_adapter(
            ad_path,
            expected_model_key=model_key,
            expected_base_sha256=actual_base_sha,
            strict_base_hash=not allow_base_hash_mismatch,
        )
        adapter_pairs.append((payload, weight))

    method = str(recipe.get("merge_method", "ties"))
    ties_density = float(recipe.get("ties_density", 0.25))

    merged_state, merge_summary = merge_lora_adapters_into_state_dict(
        base_state_dict=base_state,
        adapters=adapter_pairs,
        method=method,
        ties_density=ties_density,
        expected_model_key=model_key,
        strict_base_hash=not allow_base_hash_mismatch,
    )

    if model_key == "tos_enemy_icon_v4" and "prop_cls_head.1.weight" in merged_state:
        from ml.enemy_icon_v4_arch import EnemyIconUnifiedV4
        net = EnemyIconUnifiedV4(num_classes=int(merged_state["prop_cls_head.1.weight"].shape[0]))
    else:
        net = spec.builder()
    net.load_state_dict(merged_state, strict=True)
    net.eval()

    spec.run_dir.mkdir(parents=True, exist_ok=True)
    candidate_onnx = out_onnx or (spec.run_dir / f"candidate_merged_{model_key}.onnx")
    parity_diff = float(spec.exporter(net, candidate_onnx))
    onnx_mb = round(candidate_onnx.stat().st_size / (1024 * 1024), 2)

    # Carry forward current prod metadata (augmented with LoRA merge provenance)
    candidate_meta: dict[str, Any] = {}
    if spec.prod_meta_path.is_file():
        candidate_meta = json.loads(spec.prod_meta_path.read_text(encoding="utf-8"))
    candidate_meta["onnx_size_mb"] = onnx_mb
    candidate_meta["onnx_max_abs_diff"] = parity_diff
    candidate_meta["lora_merge"] = {
        **merge_summary,
        "recipe_path": str(rpath.relative_to(REPO_ROOT)).replace("\\", "/")
        if rpath.resolve().is_relative_to(REPO_ROOT.resolve())
        else str(rpath),
        "exported_at": datetime.now(timezone.utc).isoformat(),
    }

    print(
        f"[{model_key}] Merged {len(merge_summary['adapters_merged'])} LoRA(s) via '{method}' -> "
        f"{candidate_onnx.name} ({onnx_mb:.2f} MB, parity_diff={parity_diff:.2e}, "
        f"max_dW={merge_summary['max_abs_weight_delta']:.5f})"
    )

    gate_report: dict[str, Any] | None = None
    if not skip_gate:
        gate_report = evaluate_and_promote_candidate(
            model_key=model_key,
            candidate_onnx=candidate_onnx,
            candidate_meta=candidate_meta,
            prod_onnx=spec.prod_onnx_path,
            prod_meta=spec.prod_meta_path,
            run_dir=spec.run_dir,
            force_promote=force_promote,
            skip_gate=False,
            dry_run=dry_run,
        )
        status = "PASS" if gate_report.get("passed") else "BLOCKED"
        promoted = gate_report.get("promoted", False)
        print(f"[{model_key}] Regression Gate: {status} (promoted={promoted}, dry_run={dry_run})")

    return {
        "model_key": model_key,
        "game": spec.game,
        "candidate_onnx": str(candidate_onnx),
        "onnx_mb": onnx_mb,
        "parity_diff": parity_diff,
        "merge_summary": merge_summary,
        "gate_passed": None if gate_report is None else bool(gate_report.get("passed")),
        "promoted": False if gate_report is None else bool(gate_report.get("promoted")),
    }


def main() -> None:
    ap = argparse.ArgumentParser(description="Merge Multi-LoRA recipe onto frozen base, export ONNX, and run Golden Gate.")
    ap.add_argument("--game", type=str, default="all", choices=["all", "tos", "pad0", "pad_classic"])
    ap.add_argument("--model", type=str, default="", help="Single model_key to merge & export.")
    ap.add_argument("--recipe", type=Path, default=None, help="Explicit merge_recipe.json path (single model).")
    ap.add_argument("--out-onnx", type=Path, default=None, help="Explicit candidate ONNX path (single model).")
    ap.add_argument("--dry-run", action="store_true", help="Run full export & Golden A/B Gate without overwriting assets/models/.")
    ap.add_argument("--skip-gate", action="store_true", help="Export candidate ONNX only (skip Golden Gate).")
    ap.add_argument("--force-promote", action="store_true", help="Override gate block (emergency only).")
    args = ap.parse_args()

    keys = [args.model] if args.model else list_model_keys(args.game)
    results = []
    any_failed = False
    for k in keys:
        res = merge_and_export_one(
            model_key=k,
            recipe_path=args.recipe if args.model else None,
            out_onnx=args.out_onnx if args.model else None,
            dry_run=args.dry_run,
            skip_gate=args.skip_gate,
            force_promote=args.force_promote,
        )
        results.append(res)
        if res["gate_passed"] is False:
            any_failed = True

    print("\n=== Multi-LoRA Merge & Export Summary ===")
    print(json.dumps(results, indent=2, ensure_ascii=False))
    if any_failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
