"""
Standalone CLI for 3-Game Isolated Golden Real-Device A/B Regression Gate
=========================================================================

Examples:
  # Audit current production ONNX models across ALL 3 games against their golden suites:
  ml\\.venv\\Scripts\\python.exe ml/tools/run_regression_gate.py --game all

  # True A/B comparison of current production TOS models vs previous git commit `05b2a40`:
  ml\\.venv\\Scripts\\python.exe ml/tools/run_regression_gate.py --game tos --baseline-git-ref 05b2a40
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from ml.regression_gate import (  # noqa: E402
    ASSETS_MODELS_DIR,
    MODEL_REGISTRY,
    compare_golden_ab,
    compare_validation_metadata,
    evaluate_golden_suite_for_model,
    verify_onnx_asset_integrity,
)


def _extract_from_git(ref: str, rel_path: str, out_path: Path) -> bool:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        ["git", "show", f"{ref}:{rel_path}"],
        cwd=str(REPO_ROOT),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    if proc.returncode != 0 or not proc.stdout:
        return False
    out_path.write_bytes(proc.stdout)
    return True


def audit_model(
    model_key: str,
    baseline_git_ref: str | None = None,
    baseline_dir: Path | None = None,
) -> dict[str, Any]:
    spec = MODEL_REGISTRY[model_key]
    prod_onnx = ASSETS_MODELS_DIR / spec["onnx_name"]
    prod_meta_path = ASSETS_MODELS_DIR / spec["meta_name"]
    prod_meta = json.loads(prod_meta_path.read_text(encoding="utf-8"))

    integrity = verify_onnx_asset_integrity(prod_onnx)
    cand_golden = evaluate_golden_suite_for_model(model_key, prod_onnx, prod_meta)

    base_meta = None
    base_golden = None
    with tempfile.TemporaryDirectory(prefix=f"ab_{model_key}_") as td:
        tdir = Path(td)
        base_onnx: Path | None = None
        base_meta_p: Path | None = None
        if baseline_git_ref:
            rel_onnx = f"android/app/src/main/assets/models/{spec['onnx_name']}"
            rel_meta = f"android/app/src/main/assets/models/{spec['meta_name']}"
            p_o = tdir / spec["onnx_name"]
            p_m = tdir / spec["meta_name"]
            if _extract_from_git(baseline_git_ref, rel_onnx, p_o) and _extract_from_git(baseline_git_ref, rel_meta, p_m):
                base_onnx, base_meta_p = p_o, p_m
        elif baseline_dir is not None:
            p_o = baseline_dir / spec["onnx_name"]
            p_m = baseline_dir / spec["meta_name"]
            if p_o.is_file() and p_m.is_file():
                base_onnx, base_meta_p = p_o, p_m

        if base_onnx is not None and base_meta_p is not None:
            base_meta = json.loads(base_meta_p.read_text(encoding="utf-8"))
            base_golden = evaluate_golden_suite_for_model(model_key, base_onnx, base_meta)

    meta_cmp = compare_validation_metadata(model_key, base_meta, prod_meta)
    golden_ab = compare_golden_ab(base_golden, cand_golden)

    all_ok = bool(integrity["passed"] and meta_cmp["passed"] and golden_ab["passed"])
    print(f"\n================ [{spec['game'].upper()}] {model_key} ================")
    print(f"  Asset Integrity : {'PASS' if integrity['passed'] else 'FAIL'} ({integrity.get('size_mb')} MiB FP32)")
    if not meta_cmp.get("skipped"):
        print(f"  Val Meta Delta  : {'PASS' if meta_cmp['passed'] else 'FAIL'}")
        for k, d in meta_cmp["deltas"].items():
            mark = "OK" if d["passed"] else "REGRESSED!"
            print(f"    - {k:24s}: {d['baseline']:.4f} -> {d['candidate']:.4f} ({d['delta']:+.4f}) [{mark}]")
    mode = golden_ab["mode"]
    print(
        f"  Golden Suite    : {'PASS' if golden_ab['passed'] else 'FAIL'} "
        f"(mode={mode}, passed={golden_ab.get('candidate_passed')}/{golden_ab.get('total_cases')})"
    )
    if base_golden is not None:
        print(f"    baseline passed = {base_golden['passed_cases']}/{base_golden['total_cases']} -> current = {cand_golden['passed_cases']}/{cand_golden['total_cases']}")
    for imp in golden_ab.get("improvements", []):
        print(f"    + {imp}")
    for sf in golden_ab.get("still_failing", [])[:8]:
        print(f"    ~ {sf}")
    for reg in golden_ab.get("regressions", []):
        print(f"    ! {reg}")

    return {
        "model_key": model_key,
        "game": spec["game"],
        "passed": all_ok,
        "integrity": integrity,
        "meta_delta": meta_cmp,
        "golden_ab": golden_ab,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Run 3-Game Isolated Golden A/B Regression Gate")
    ap.add_argument("--game", choices=["all", "tos", "pad0", "pad_classic"], default="all")
    ap.add_argument("--model", choices=list(MODEL_REGISTRY.keys()), default=None)
    ap.add_argument("--baseline-git-ref", type=str, default=None, help="Git ref (e.g. 05b2a40) to extract baseline ONNX+meta for true A/B diff")
    ap.add_argument("--baseline-dir", type=Path, default=None, help="Directory holding baseline .onnx + _meta.json")
    ap.add_argument("--out-json", type=Path, default=None)
    args = ap.parse_args()

    if args.model:
        keys = [args.model]
    else:
        # Automatically audit active production models (preferring promoted V4 over retired V3!)
        keys = []
        for k, v in MODEL_REGISTRY.items():
            if not (args.game == "all" or v["game"] == args.game):
                continue
            if (ASSETS_MODELS_DIR / v["onnx_name"]).is_file():
                keys.append(k)
    results = [audit_model(k, baseline_git_ref=args.baseline_git_ref, baseline_dir=args.baseline_dir) for k in keys]

    if args.out_json:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")

    failed = [r["model_key"] for r in results if not r["passed"]]
    print(f"\n[SUMMARY] {len(results) - len(failed)}/{len(results)} models PASSED regression gate." + (f" FAILED={failed}" if failed else ""))
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
