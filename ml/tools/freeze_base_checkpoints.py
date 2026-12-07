#!/usr/bin/env python3
"""
Freeze Verified Active Checkpoints into Read-Only Base Checkpoints (`ml/base_checkpoints/`)
===========================================================================================
Snapshots the current Golden-Gate-verified best `.pt` checkpoint for each registered model
across all 3 games (`tos`, `pad0`, `pad_classic`) into immutable SHA-256 locked base files
and creates clean `ml/loras/<model_key>/merge_recipe.json` templates.

Usage:
  python ml/tools/freeze_base_checkpoints.py --game all
  python ml/tools/freeze_base_checkpoints.py --model pad0_board_v1 --version v1
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any

import torch

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from ml.lora import (  # noqa: E402
    compute_file_sha256,
    default_base_checkpoint_path,
    default_recipe_path,
    load_base_state_dict,
    save_frozen_base_checkpoint,
    write_merge_recipe,
)
from ml.model_factory import get_model_spec, list_model_keys  # noqa: E402


def freeze_one(
    model_key: str,
    src_ckpt: Path | None = None,
    version: str | None = None,
    force: bool = False,
    init_recipe: bool = True,
) -> dict[str, Any]:
    spec = get_model_spec(model_key)
    ckpt_path = src_ckpt or spec.default_train_ckpt
    if not ckpt_path.is_file():
        raise FileNotFoundError(f"[{model_key}] Source checkpoint not found: {ckpt_path}")

    ver = version or spec.base_version
    out_path = default_base_checkpoint_path(model_key, version=ver)
    if out_path.exists() and not force:
        state, sha, meta = load_base_state_dict(out_path)
        print(f"[{model_key}] Already frozen at {out_path.name} (sha256={sha[:12]}). Use --force to overwrite.")
        recipe_path = default_recipe_path(model_key)
        if init_recipe and not recipe_path.exists():
            write_merge_recipe(
                recipe_path=recipe_path,
                model_key=model_key,
                game=spec.game,
                base_checkpoint=str(out_path.relative_to(REPO_ROOT)).replace("\\", "/"),
                base_sha256=sha,
                merge_method="ties",
                ties_density=0.25,
                adapters=[],
            )
            print(f"[{model_key}] Initialized recipe: {recipe_path.relative_to(REPO_ROOT)}")
        return {"model_key": model_key, "status": "existing", "base_path": str(out_path), "base_sha256": sha}

    state, raw_sha, src_meta = load_base_state_dict(ckpt_path)

    # Verify architecture compatibility cleanly before freezing
    net = spec.builder()
    net.load_state_dict(state, strict=True)

    extra_meta: dict[str, Any] = {
        "source_ckpt": str(ckpt_path.relative_to(REPO_ROOT)).replace("\\", "/")
        if ckpt_path.resolve().is_relative_to(REPO_ROOT.resolve())
        else str(ckpt_path),
        "source_epoch": src_meta.get("epoch"),
        "prod_onnx_sha256": compute_file_sha256(spec.prod_onnx_path) if spec.prod_onnx_path.is_file() else None,
        "prod_meta": json.loads(spec.prod_meta_path.read_text(encoding="utf-8"))
        if spec.prod_meta_path.is_file()
        else None,
    }
    summary = save_frozen_base_checkpoint(
        out_path=out_path,
        model_key=model_key,
        game=spec.game,
        arch=spec.arch_name,
        model_state=state,
        extra_meta=extra_meta,
    )
    assert summary["base_sha256"] == raw_sha

    recipe_path = default_recipe_path(model_key)
    if init_recipe and (force or not recipe_path.exists()):
        write_merge_recipe(
            recipe_path=recipe_path,
            model_key=model_key,
            game=spec.game,
            base_checkpoint=str(out_path.relative_to(REPO_ROOT)).replace("\\", "/"),
            base_sha256=raw_sha,
            merge_method="ties",
            ties_density=0.25,
            adapters=[],
        )

    mb = out_path.stat().st_size / (1024 * 1024)
    print(
        f"[{model_key}] FROZEN -> {out_path.relative_to(REPO_ROOT)} "
        f"({mb:.2f} MB, params={summary['total_params']:,}, sha256={raw_sha[:12]})"
    )
    return {
        "model_key": model_key,
        "status": "frozen",
        "base_path": str(out_path),
        "base_sha256": raw_sha,
        "size_mb": round(mb, 2),
        "total_params": summary["total_params"],
    }


def main() -> None:
    ap = argparse.ArgumentParser(description="Freeze active checkpoints as immutable LoRA base checkpoints.")
    ap.add_argument("--game", type=str, default="all", choices=["all", "tos", "pad0", "pad_classic"])
    ap.add_argument("--model", type=str, default="", help="Optional single model_key override.")
    ap.add_argument("--src-ckpt", type=Path, default=None, help="Optional explicit checkpoint path (single model).")
    ap.add_argument("--version", type=str, default="", help="Base version tag (e.g. v1, v4).")
    ap.add_argument("--force", action="store_true", help="Overwrite existing frozen base checkpoint & recipe.")
    args = ap.parse_args()

    keys = [args.model] if args.model else list_model_keys(args.game)
    results = []
    for k in keys:
        res = freeze_one(
            model_key=k,
            src_ckpt=args.src_ckpt if args.model else None,
            version=args.version or None,
            force=args.force,
        )
        results.append(res)

    print("\n=== Freeze Base Checkpoints Summary ===")
    print(json.dumps(results, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
