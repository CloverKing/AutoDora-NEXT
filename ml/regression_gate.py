"""
3-Game Isolated Golden Real-Device Regression Suite & Mandatory A/B ONNX Promotion Gate
=======================================================================================

Strictly isolated per game (`tos`, `pad0`, `pad_classic`) so iterative fine-tuning on one
real-device bugfix can NEVER silently degrade previously mastered boards, badges, icons,
or multi-grid layouts:

  - TOS (`tos`):
      `ml/datasets/golden_regression/tos/manifest.json`
      Covers `#1 BoardMasterGridNetV3-XL` (`tos_board_master_v3`),
             `#2 BadgeMicroNet-XL` (`tos_badge_micro_v3`),
             `#3 EnemyIconNetV3-XL` (`tos_enemy_icon_v3`).
  - P&D 0 (`pad0`):
      `ml/datasets/golden_regression/pad0/manifest.json`
      Covers `Pad0BoardNetV1` (`pad0_board_v1`).
  - Classic P&D (`pad_classic`):
      `ml/datasets/golden_regression/pad_classic/manifest.json`
      Covers `PadClassicBoardNetV1` (`pad_classic_board_v1`, 6x5 + 7x6 + 5x4).

Promotion protocol (called automatically by all 5 trainers before touching `assets/models/`):
  1. Pure-FP32 & `< 100 MiB` ONNX asset integrity gate.
  2. Validation metadata delta gate against current production `*_meta.json`
     (per-metric drop budgets; 0 drop on active classes; 0 increase on calibrated neg FP).
  3. Golden Real-Device A/B Gate: runs BOTH current production `.onnx` and new candidate
     `.onnx` across every registered golden case. Any case regression (PASS->FAIL, lower
     exact-GT cell accuracy, or higher FP count) BLOCKS promotion and leaves production
     assets 100% untouched!
"""

from __future__ import annotations

import json
import shutil
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import onnx
import onnxruntime as ort
from PIL import Image

from ml.enemy_icon_v3_arch import ENEMY_ICON_V3_CLASSES, STRIP_V3_H, STRIP_V3_W
from ml.enemy_icon_v4_arch import RETIRED_ENEMY_ICON_V4_CLASSES
from ml.pad0_schema import (
    PAD0_ELEMENT_NAMES,
    PAD0_FLAG_NAMES,
    PAD0_SLICE_ELEMENT,
    PAD0_SLICE_FLAGS,
    PAD0_SLICE_IS_BOARD,
)
from ml.pad_classic_schema import (
    PAD_CLASSIC_ELEMENT_NAMES,
    PAD_CLASSIC_FLAG_NAMES,
    PAD_CLASSIC_SLICE_ELEMENT,
    PAD_CLASSIC_SLICE_FLAGS,
    PAD_CLASSIC_SLICE_IS_BOARD,
)
from ml.schema import (
    CORNER_MARK_NAMES_V4,
    ELEMENT_NAMES,
    EXTRA_STATE_NAMES_V4,
    HAZARD_NAMES,
    RACE_NAMES,
    SLICE_CORNER_MARKS_V4,
    SLICE_ELEMENT,
    SLICE_EXTRA_STATES_V4,
    SLICE_HAZARDS,
    SLICE_IS_RUNE,
    SLICE_RACE,
    SLICE_TILE_OVERLAY,
    TEAM_BAR_H,
    TEAM_BAR_W,
    TILE_OVERLAY_NAMES,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
ASSETS_MODELS_DIR = REPO_ROOT / "android" / "app" / "src" / "main" / "assets" / "models"
GOLDEN_ROOT_DIR = REPO_ROOT / "ml" / "datasets" / "golden_regression"

GITHUB_SINGLE_FILE_LIMIT = 100 * 1024 * 1024  # 100 MiB
QUANTIZED_ONNX_OPS = {
    "DynamicQuantizeLinear",
    "QuantizeLinear",
    "DequantizeLinear",
    "QLinearConv",
    "MatMulInteger",
}

MODEL_REGISTRY: dict[str, dict[str, Any]] = {
    "tos_board_master_v3": {
        "game": "tos",
        "onnx_name": "board_master_v3.onnx",
        "meta_name": "board_master_meta.json",
        "run_dir": REPO_ROOT / "ml" / "runs" / "board_master_v3",
    },
    "tos_badge_micro_v3": {
        "game": "tos",
        "onnx_name": "badge_micro_v3.onnx",
        "meta_name": "badge_micro_meta.json",
        "run_dir": REPO_ROOT / "ml" / "runs" / "badge_micro_v3",
    },
    "tos_enemy_icon_v3": {
        "game": "tos",
        "onnx_name": "enemy_icon_v3.onnx",
        "meta_name": "enemy_icon_meta.json",
        "run_dir": REPO_ROOT / "ml" / "runs" / "enemy_icon_v3",
    },
    "tos_board_master_v4": {
        "game": "tos",
        "onnx_name": "board_master_v4.onnx",
        "meta_name": "board_master_meta.json",
        "run_dir": REPO_ROOT / "ml" / "runs" / "board_master_v4",
        "golden_manifest_key": "tos_board_master_v3",
    },
    "tos_badge_micro_v4": {
        "game": "tos",
        "onnx_name": "badge_micro_v4.onnx",
        "meta_name": "badge_micro_meta.json",
        "run_dir": REPO_ROOT / "ml" / "runs" / "badge_micro_v4",
        "golden_manifest_key": "tos_badge_micro_v3",
    },
    "tos_enemy_icon_v4": {
        "game": "tos",
        "onnx_name": "enemy_icon_v4.onnx",
        "meta_name": "enemy_icon_meta.json",
        "run_dir": REPO_ROOT / "ml" / "runs" / "enemy_icon_v4",
        "golden_manifest_key": "tos_enemy_icon_v3",
    },
    "pad0_board_v1": {
        "game": "pad0",
        "onnx_name": "pad0_board_v1.onnx",
        "meta_name": "pad0_board_meta.json",
        "run_dir": REPO_ROOT / "ml" / "runs" / "pad0_board_v1",
    },
    "pad_classic_board_v1": {
        "game": "pad_classic",
        "onnx_name": "pad_classic_board_v1.onnx",
        "meta_name": "pad_classic_board_meta.json",
        "run_dir": REPO_ROOT / "ml" / "runs" / "pad_classic_board_v1",
    },
}

# Strict per-metric regression budgets: (direction, max_regression)
#   direction == "higher": candidate >= baseline - max_regression
#   direction == "lower":  candidate <= baseline + max_regression
METADATA_BUDGETS: dict[str, dict[str, tuple[str, float]]] = {
    "tos_board_master_v3": {
        "active_total_25": ("higher", 0.0),
        "val_is_rune_acc": ("higher", 0.003),
        "val_clean6_elem_acc": ("higher", 0.005),
        "val_clean6_6x8_acc": ("higher", 0.005),
        "val_mono_elem_acc": ("higher", 0.005),
        "val_race_macro_recall": ("higher", 0.010),
        "val_haz_macro_f1_050": ("higher", 0.010),
    },
    "tos_badge_micro_v3": {
        "val_race_macro_recall": ("higher", 0.008),
        "val_race_none_recall": ("higher", 0.005),
        "val_mark_macro_recall": ("higher", 0.005),
        "val_traffic_acc": ("higher", 0.005),
        "val_mono_elem_acc": ("higher", 0.005),
        "val_blessed_f1": ("higher", 0.015),
    },
    "tos_enemy_icon_v3": {
        "active_zero_fp_classes": ("higher", 0.0),
        "val_calibrated_neg_fp": ("lower", 0.0),
        "val_macro_f1_at_0_50": ("higher", 0.005),
        "strict_acc": ("higher", 0.005),
        "enchanted_acc": ("higher", 0.010),
        "has_digit_acc": ("higher", 0.008),
    },
    "tos_board_master_v4": {
        "active_total_25": ("higher", 0.0),
        "val_is_rune_acc": ("higher", 0.005),
        "val_clean6_elem_acc": ("higher", 0.008),
        "val_clean6_6x8_acc": ("higher", 0.010),
        "val_mono_elem_acc": ("higher", 0.010),
        "val_race_macro_recall": ("higher", 0.012),
        "val_haz_macro_f1_050": ("higher", 0.015),
    },
    "tos_badge_micro_v4": {
        "val_clean6_elem_acc": ("higher", 0.008),
        "val_relief_all_acc": ("higher", 0.010),
        "val_mono_elem_acc": ("higher", 0.015),
        "val_race_macro_recall": ("higher", 0.012),
        "val_race_none_recall": ("higher", 0.006),
        "val_mark_macro_recall": ("higher", 0.012),
        "val_traffic_acc": ("higher", 0.008),
        "val_portrait_buoy_acc": ("higher", 0.010),
    },
    "tos_enemy_icon_v4": {
        "active_zero_fp_classes": ("higher", 0.0),
        "val_calibrated_neg_fp": ("lower", 0.0),
        "val_macro_f1_at_0_50": ("higher", 0.015),
        "val_digit_synth_acc": ("higher", 0.020),
        "val_digit_real_acc": ("higher", 0.015),
        "val_race7_acc": ("higher", 0.020),
    },
    "pad0_board_v1": {
        "is_board_acc": ("higher", 0.005),
        "element_acc": ("higher", 0.005),
        "basic6_acc": ("higher", 0.005),
        "flag_macro_f1": ("higher", 0.008),
        "real_basic6_acc": ("higher", 0.005),
    },
    "pad_classic_board_v1": {
        "is_board_acc": ("higher", 0.005),
        "element_acc": ("higher", 0.005),
        "basic6_acc": ("higher", 0.005),
        "flag_macro_f1": ("higher", 0.008),
        "real_basic6_acc": ("higher", 0.005),
        "real_7x6_basic6_acc": ("higher", 0.008),
        "real_5x4_basic6_acc": ("higher", 0.008),
    },
}

# Short single-char element codes for human-readable golden board GT strings
TOS_SHORT_TO_ELEM = {"W": "WATER", "F": "FIRE", "G": "WOOD", "L": "LIGHT", "D": "DARK", "H": "HEART", "?": "QUESTION", "U": "UNKNOWN"}
PAD_SHORT_TO_ELEM = {
    "W": "WATER", "F": "FIRE", "G": "WOOD", "L": "LIGHT", "D": "DARK", "H": "HEART",
    "J": "JAMMER", "P": "POISON", "M": "MORTAL_POISON", "B": "BOMB", "?": "HIDDEN", "U": "UNKNOWN",
}


class RegressionGateError(RuntimeError):
    """Raised when a candidate ONNX model fails integrity, metadata, or golden A/B gates."""


def _make_ort_session(onnx_path: Path, threads: int = 4) -> ort.InferenceSession:
    so = ort.SessionOptions()
    so.intra_op_num_threads = threads
    so.inter_op_num_threads = 1
    so.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
    so.enable_mem_pattern = False
    return ort.InferenceSession(str(onnx_path), sess_options=so, providers=["CPUExecutionProvider"])


def verify_onnx_asset_integrity(onnx_path: Path) -> dict[str, Any]:
    """Check 1: pure FP32, < 100 MiB, valid ONNX graph & ORT loadable."""
    issues: list[str] = []
    if not onnx_path.is_file():
        return {"passed": False, "issues": [f"Missing ONNX file: {onnx_path}"]}

    size_bytes = onnx_path.stat().st_size
    size_mb = round(size_bytes / (1024.0 * 1024.0), 2)
    if size_bytes <= 0:
        issues.append("Empty ONNX file (0 bytes)")
    if size_bytes >= GITHUB_SINGLE_FILE_LIMIT:
        issues.append(f"Exceeds GitHub 100 MiB single-file limit ({size_mb} MiB)")

    try:
        model = onnx.load(str(onnx_path), load_external_data=False)
        ops = {n.op_type for n in model.graph.node}
        bad_ops = sorted(ops & QUANTIZED_ONNX_OPS)
        if bad_ops:
            issues.append(f"Contains quantized ops (must be pure FP32): {bad_ops}")
    except Exception as exc:
        issues.append(f"ONNX protobuf parse error: {exc}")

    try:
        sess = _make_ort_session(onnx_path, threads=2)
        inputs = [(i.name, i.shape) for i in sess.get_inputs()]
        outputs = [(o.name, o.shape) for o in sess.get_outputs()]
    except Exception as exc:
        issues.append(f"ONNX Runtime load error: {exc}")
        inputs, outputs = [], []

    return {
        "passed": len(issues) == 0,
        "size_bytes": size_bytes,
        "size_mb": size_mb,
        "inputs": inputs,
        "outputs": outputs,
        "issues": issues,
    }


def extract_canonical_metrics(model_key: str, meta: dict[str, Any]) -> dict[str, float]:
    """Normalizes per-model metadata JSON into flat canonical metric keys."""
    out: dict[str, float] = {}
    if model_key in ("tos_board_master_v3", "tos_board_master_v4"):
        if "active_total_25" in meta:
            out["active_total_25"] = float(meta["active_total_25"])
        vs = meta.get("val_summary") or {}
        for k in (
            "val_is_rune_acc",
            "val_clean6_elem_acc",
            "val_clean6_6x8_acc",
            "val_mono_elem_acc",
            "val_race_macro_recall",
            "val_haz_macro_f1_050",
        ):
            if k in vs and vs[k] is not None:
                out[k] = float(vs[k])
    elif model_key in ("tos_badge_micro_v3", "tos_badge_micro_v4"):
        m = meta.get("metrics") or {}
        for k in (
            "val_clean6_elem_acc",
            "val_relief_all_acc",
            "val_race_macro_recall",
            "val_mark_macro_recall",
            "val_traffic_acc",
            "val_mono_elem_acc",
            "val_blessed_f1",
            "val_portrait_buoy_acc",
        ):
            if k in m and m[k] is not None:
                out[k] = float(m[k])
        pr = m.get("val_per_race_recall") or {}
        if "NONE" in pr:
            out["val_race_none_recall"] = float(pr["NONE"])
    elif model_key == "tos_enemy_icon_v3":
        for k in ("active_zero_fp_classes", "val_calibrated_neg_fp", "val_macro_f1_at_0_50", "val_race7_acc"):
            if k in meta and meta[k] is not None:
                out[k] = float(meta[k])
        dm = meta.get("val_digit_metrics") or {}
        if "val_acc" in dm and dm["val_acc"] is not None:
            out["val_digit_acc"] = float(dm["val_acc"])
        am = meta.get("attribute_metrics") or {}
        for k in ("strict_acc", "enchanted_acc", "has_digit_acc"):
            if k in am and am[k] is not None:
                out[k] = float(am[k])
    elif model_key == "tos_enemy_icon_v4":
        for k in ("active_zero_fp_classes", "val_calibrated_neg_fp", "val_macro_f1_at_0_50", "val_race7_acc"):
            if k in meta and meta[k] is not None:
                out[k] = float(meta[k])
        dm_synth = meta.get("val_digit_synth_metrics") or {}
        if "val_acc" in dm_synth and dm_synth["val_acc"] is not None and int(dm_synth.get("count", 1)) > 0:
            out["val_digit_synth_acc"] = float(dm_synth["val_acc"])
        dm_real = meta.get("val_digit_real_metrics") or {}
        if "val_acc" in dm_real and dm_real["val_acc"] is not None and int(dm_real.get("count", 1)) > 0:
            out["val_digit_real_acc"] = float(dm_real["val_acc"])
        # Backward compatibility with legacy `enemy_icon_meta.json` (which only stored synthetic `val_digit_metrics`)
        dm = meta.get("val_digit_metrics") or {}
        if "val_acc" in dm and dm["val_acc"] is not None:
            src = str(dm.get("source", "synthetic")).lower()
            if src == "verified_real":
                out.setdefault("val_digit_real_acc", float(dm["val_acc"]))
            else:
                out.setdefault("val_digit_synth_acc", float(dm["val_acc"]))
        am = meta.get("attribute_metrics") or {}
        for k in ("strict_acc", "enchanted_acc", "has_digit_acc"):
            if k in am and am[k] is not None:
                out[k] = float(am[k])
    elif model_key in ("pad0_board_v1", "pad_classic_board_v1"):
        vm = meta.get("val_metrics") or {}
        for k in ("is_board_acc", "element_acc", "basic6_acc", "flag_macro_f1"):
            if k in vm and vm[k] is not None:
                out[k] = float(vm[k])
        rm = meta.get("real_val_metrics") or {}
        if "basic6_acc" in rm:
            out["real_basic6_acc"] = float(rm["basic6_acc"])
        mg = meta.get("real_multigrid_eval") or {}
        if "7x6" in mg and "basic6_acc" in mg["7x6"]:
            out["real_7x6_basic6_acc"] = float(mg["7x6"]["basic6_acc"])
        if "5x4" in mg and "basic6_acc" in mg["5x4"]:
            out["real_5x4_basic6_acc"] = float(mg["5x4"]["basic6_acc"])
    return out


def compare_validation_metadata(
    model_key: str,
    baseline_meta: dict[str, Any] | None,
    candidate_meta: dict[str, Any],
) -> dict[str, Any]:
    """Check 2: ensures no core validation metric regresses past its budget."""
    if baseline_meta is None:
        return {"passed": True, "skipped": True, "reason": "No baseline metadata (initial bootstrap)", "deltas": {}, "violations": []}

    budgets = METADATA_BUDGETS.get(model_key, {})
    b_flat = extract_canonical_metrics(model_key, baseline_meta)
    c_flat = extract_canonical_metrics(model_key, candidate_meta)

    deltas: dict[str, dict[str, Any]] = {}
    violations: list[str] = []

    # Audited ABI-slot transition guard for `tos_enemy_icon_v4`:
    # Allows the 141->128 audited retirement of `RETIRED_ENEMY_ICON_V4_CLASSES` (7 empty ABI slots)
    # while STILL requiring 100% zero-FP coverage of all remaining active bank classes (`36/36`).
    effective_base_override: dict[str, float] = {}
    extra_delta_notes: dict[str, dict[str, Any]] = {}
    if model_key == "tos_enemy_icon_v4":
        cand_retired = [str(x) for x in (candidate_meta.get("retired_abi_classes") or [])]
        base_retired = [str(x) for x in (baseline_meta.get("retired_abi_classes") or [])]
        allowed_retired = set(RETIRED_ENEMY_ICON_V4_CLASSES)
        unauthorized = sorted(set(cand_retired) - allowed_retired)
        if unauthorized:
            violations.append(
                f"Unauthorized retired_abi_classes in candidate metadata (must be subset of audited retired ABI slots): {unauthorized}"
            )
        elif cand_retired:
            cand_classes = [str(x) for x in (candidate_meta.get("classes") or [])]
            cand_active_bank = int(
                candidate_meta.get("active_bank_classes")
                or max(0, len(cand_classes) - len(set(cand_retired)))
            )
            cand_active = c_flat.get("active_zero_fp_classes")
            if cand_active is not None and cand_active_bank > 0:
                if cand_active + 1e-9 < float(cand_active_bank):
                    violations.append(
                        f"Metric 'active_zero_fp_classes' below 100% active bank coverage: "
                        f"{int(round(cand_active))}/{cand_active_bank} (retired_abi_slots={len(set(cand_retired))})"
                    )
                if not base_retired and "active_zero_fp_classes" in b_flat:
                    base_classes = [str(x) for x in (baseline_meta.get("classes") or [])]
                    base_non_retired = len([c for c in base_classes if c not in set(cand_retired)])
                    eff_base = float(max(base_non_retired, cand_active_bank))
                    effective_base_override["active_zero_fp_classes"] = eff_base
                    extra_delta_notes["active_zero_fp_classes"] = {
                        "raw_baseline": round(b_flat["active_zero_fp_classes"], 5),
                        "retired_abi_slots_exempted": len(set(cand_retired)),
                        "active_bank_classes": cand_active_bank,
                    }

        # Initial real-digit bootstrap floor: when migrating from legacy synthetic-only baseline
        # (no `val_digit_real_acc` in baseline), enforce minimum verified real digit accuracy >= 0.70.
        if "val_digit_real_acc" in c_flat and "val_digit_real_acc" not in b_flat:
            real_cnt = int((candidate_meta.get("val_digit_real_metrics") or {}).get("count", 10))
            if real_cnt >= 10:
                floor_acc = 0.70
                cv_real = c_flat["val_digit_real_acc"]
                ok_floor = (cv_real + 1e-9) >= floor_acc
                deltas["val_digit_real_acc"] = {
                    "baseline": None,
                    "bootstrap_floor": floor_acc,
                    "candidate": round(cv_real, 5),
                    "delta": round(cv_real - floor_acc, 5),
                    "budget": 0.0,
                    "passed": ok_floor,
                }
                if not ok_floor:
                    violations.append(
                        f"Metric 'val_digit_real_acc' below verified-real bootstrap floor: "
                        f"candidate={cv_real:.4f} < floor={floor_acc:.4f}"
                    )

    for k, (direction, max_reg) in budgets.items():
        if k not in b_flat or k not in c_flat:
            continue
        bv = effective_base_override.get(k, b_flat[k])
        cv = c_flat[k]
        diff = cv - bv
        if direction == "higher":
            ok = (cv + 1e-9) >= (bv - max_reg)
        else:
            ok = (cv - 1e-9) <= (bv + max_reg)
        entry = {"baseline": round(bv, 5), "candidate": round(cv, 5), "delta": round(diff, 5), "budget": max_reg, "passed": ok}
        if k in extra_delta_notes:
            entry.update(extra_delta_notes[k])
        deltas[k] = entry
        if not ok:
            violations.append(
                f"Metric '{k}' regressed: baseline={bv:.4f} -> candidate={cv:.4f} (delta={diff:+.4f}, allowed={direction} within {max_reg:.4f})"
            )

    return {"passed": len(violations) == 0, "skipped": False, "deltas": deltas, "violations": violations}


def _parse_gt_elements(raw: Any, short_map: dict[str, str]) -> list[str] | None:
    if raw is None:
        return None
    if isinstance(raw, list):
        return [short_map.get(str(x).upper(), str(x).upper()) for x in raw]
    if isinstance(raw, str):
        tokens = [t for t in raw.replace("/", " ").replace(",", " ").split() if t]
        if len(tokens) == 1 and len(tokens[0]) >= 20:
            tokens = list(tokens[0])
        return [short_map.get(t.upper(), t.upper()) for t in tokens]
    return None


def _load_board_pair(case: dict[str, Any], suite_dir: Path, rows: int, cols: int) -> tuple[np.ndarray, np.ndarray]:
    """Loads `(frame_a, frame_b)` as float32 `[0,1]` `(rows*64, cols*64, 3)` RGB."""
    tw, th = cols * 64, rows * 64
    if "npz_path" in case:
        npz_p = Path(case["npz_path"])
        if not npz_p.is_absolute():
            npz_p = suite_dir / npz_p
        idx = int(case.get("npz_index", 0))
        with np.load(npz_p, allow_pickle=False) as z:
            ka = "frame_a" if "frame_a" in z else "images_a"
            kb = "frame_b" if "frame_b" in z else "images_b"
            a = z[ka][idx]
            b = z[kb][idx]
        if a.shape[0] != th or a.shape[1] != tw:
            a = np.asarray(Image.fromarray(a).resize((tw, th), Image.Resampling.BOX), dtype=np.uint8)
            b = np.asarray(Image.fromarray(b).resize((tw, th), Image.Resampling.BOX), dtype=np.uint8)
        return a.astype(np.float32) / 255.0, b.astype(np.float32) / 255.0

    pa = Path(case["frame_a"])
    pb = Path(case.get("frame_b", case["frame_a"]))
    if not pa.is_absolute():
        pa = suite_dir / pa
    if not pb.is_absolute():
        pb = suite_dir / pb
    im_a = Image.open(pa).convert("RGB")
    im_b = Image.open(pb).convert("RGB")
    crop = case.get("board_crop_px")
    if crop is not None:
        im_a = im_a.crop(tuple(int(v) for v in crop))
        im_b = im_b.crop(tuple(int(v) for v in crop))
    if im_a.size != (tw, th):
        im_a = im_a.resize((tw, th), Image.Resampling.BOX)
    if im_b.size != (tw, th):
        im_b = im_b.resize((tw, th), Image.Resampling.BOX)
    return np.asarray(im_a, dtype=np.float32) / 255.0, np.asarray(im_b, dtype=np.float32) / 255.0


def _eval_tos_board_master(onnx_path: Path, meta: dict[str, Any], cases: list[dict[str, Any]], suite_dir: Path) -> dict[str, Any]:
    sess = _make_ort_session(onnx_path)
    in_names = [i.name for i in sess.get_inputs()]
    in_name = in_names[0]
    has_team_bar = "team_bar" in in_names
    haz_ths = [float(meta["hazard_thresholds"][h]) for h in HAZARD_NAMES]
    ovl_ths = [float(meta["tile_overlay_thresholds"][o]) for o in TILE_OVERLAY_NAMES]
    extra_th_map = meta.get("extra_state_thresholds") or {}
    extra_ths = [float(extra_th_map.get(e, 1.01)) for e in EXTRA_STATE_NAMES_V4]
    haz_idx = {h: i for i, h in enumerate(HAZARD_NAMES)}
    ovl_idx = {o: i for i, o in enumerate(TILE_OVERLAY_NAMES)}
    extra_idx = {e: i for i, e in enumerate(EXTRA_STATE_NAMES_V4)}

    results: list[dict[str, Any]] = []
    for case in cases:
        cid = case["id"]
        rows = int(case.get("rows", 5))
        cols = int(case.get("cols", 6))
        a, b = _load_board_pair(case, suite_dir, rows, cols)
        dual = np.concatenate([np.transpose(a, (2, 0, 1)), np.transpose(b, (2, 0, 1))], axis=0)[None, ...]
        feed: dict[str, np.ndarray] = {in_name: dual}
        if has_team_bar:
            tb = np.zeros((1, 6, TEAM_BAR_H, TEAM_BAR_W), dtype=np.float32)
            if "frame_a" in case and case.get("board_crop_px") is not None:
                pa = Path(case["frame_a"])
                pb = Path(case.get("frame_b", case["frame_a"]))
                if not pa.is_absolute():
                    pa = suite_dir / pa
                if not pb.is_absolute():
                    pb = suite_dir / pb
                if pa.is_file() and pb.is_file():
                    bx0, by0, bx1, by1 = [float(v) for v in case["board_crop_px"]]
                    ch = (by1 - by0) / float(max(1, rows))
                    ty0 = int(round(by0 - 1.50 * ch))
                    ty1 = int(round(by0 - 0.38 * ch))
                    im_a = Image.open(pa).convert("RGB")
                    im_b = Image.open(pb).convert("RGB")
                    if ty0 >= 0 and ty1 > ty0 + 8 and bx1 <= im_a.width:
                        ca = im_a.crop((int(round(bx0)), ty0, int(round(bx1)), ty1)).resize((TEAM_BAR_W, TEAM_BAR_H), Image.Resampling.BOX)
                        cb = im_b.crop((int(round(bx0)), ty0, int(round(bx1)), ty1)).resize((TEAM_BAR_W, TEAM_BAR_H), Image.Resampling.BOX)
                        ta = np.transpose(np.asarray(ca, dtype=np.float32) / 255.0, (2, 0, 1))
                        tb_arr = np.transpose(np.asarray(cb, dtype=np.float32) / 255.0, (2, 0, 1))
                        tb = np.concatenate([ta, tb_arr], axis=0)[None, ...]
            feed["team_bar"] = tb
        raw_outs = sess.run(None, feed)
        probs = raw_outs[0][0]  # [R*C, 47 or 68]
        ncells = rows * cols

        is_rune_rate = float((probs[:, SLICE_IS_RUNE[0]] >= 0.50).mean())
        pred_elems = [ELEMENT_NAMES[int(probs[i, SLICE_ELEMENT[0] : SLICE_ELEMENT[1]].argmax())] for i in range(ncells)]
        pred_races = [RACE_NAMES[int(probs[i, SLICE_RACE[0] : SLICE_RACE[1]].argmax())] for i in range(ncells)]
        race_non_none = sum(1 for r in pred_races if r != "NONE")

        haz_counts = {
            h: int((probs[:, SLICE_HAZARDS[0] + hi] >= haz_ths[hi]).sum())
            for h, hi in haz_idx.items()
        }
        ovl_counts = {
            o: int((probs[:, SLICE_TILE_OVERLAY[0] + oi] >= ovl_ths[oi]).sum())
            for o, oi in ovl_idx.items()
        }
        extra_counts = (
            {
                e: int((probs[:, SLICE_EXTRA_STATES_V4[0] + ei] >= extra_ths[ei]).sum())
                for e, ei in extra_idx.items()
            }
            if probs.shape[-1] >= SLICE_EXTRA_STATES_V4[1]
            else {}
        )
        all_state_counts = {**haz_counts, **ovl_counts, **extra_counts}

        failures: list[str] = []
        gt_elems = _parse_gt_elements(case.get("expected_elements"), TOS_SHORT_TO_ELEM)
        elem_acc = None
        elem_mismatches = 0
        if gt_elems is not None and len(gt_elems) == ncells:
            ignore_set = {"*", "IGNORE"}
            valid_idx = [i for i, g in enumerate(gt_elems) if g not in ignore_set]
            matched = sum(1 for i in valid_idx if pred_elems[i] == gt_elems[i])
            elem_mismatches = len(valid_idx) - matched
            elem_acc = matched / max(1, len(valid_idx))
            min_acc = float(case.get("min_element_acc", 1.0))
            if elem_acc + 1e-9 < min_acc:
                failures.append(f"element_acc={elem_acc:.4f} ({matched}/{len(valid_idx)}) < {min_acc:.4f}")

        if "min_is_rune_rate" in case and is_rune_rate + 1e-9 < float(case["min_is_rune_rate"]):
            failures.append(f"is_rune_rate={is_rune_rate:.3f} < {case['min_is_rune_rate']}")
        if "max_is_rune_rate" in case and is_rune_rate - 1e-9 > float(case["max_is_rune_rate"]):
            failures.append(f"is_rune_rate={is_rune_rate:.3f} > {case['max_is_rune_rate']}")

        if "max_false_races" in case and race_non_none > int(case["max_false_races"]):
            failures.append(f"false_races={race_non_none} > {case['max_false_races']}")

        fp_total = 0
        if "max_false_races" in case:
            fp_total += race_non_none

        for hname, min_cnt in (case.get("required_hazards") or {}).items():
            cnt = all_state_counts.get(hname, 0)
            if cnt < int(min_cnt):
                failures.append(f"required {hname}={cnt} < {min_cnt}")

        for hname, max_cnt in (case.get("forbidden_hazards_max") or {}).items():
            cnt = all_state_counts.get(hname, 0)
            fp_total += cnt
            if cnt > int(max_cnt):
                failures.append(f"forbidden {hname}={cnt} > {max_cnt}")

        if "expected_starting_buoy_col" in case and len(raw_outs) >= 2:
            buoy_p = raw_outs[1][0]  # [7]
            pred_cls = int(buoy_p.argmax())
            pred_col = pred_cls - 1  # -1 for NONE, 0..5 for col
            exp_col = int(case["expected_starting_buoy_col"])
            if pred_col != exp_col:
                failures.append(f"starting_buoy_col={pred_col} (p={float(buoy_p[pred_cls]):.3f}) != expected {exp_col}")

        results.append(
            {
                "id": cid,
                "passed": len(failures) == 0,
                "failures": failures,
                "is_rune_rate": round(is_rune_rate, 4),
                "element_acc": round(elem_acc, 4) if elem_acc is not None else None,
                "element_mismatches": elem_mismatches,
                "fp_total": fp_total,
                "race_non_none": race_non_none,
                "active_hazards": {k: v for k, v in all_state_counts.items() if v > 0},
            }
        )
    return _summarize_case_results("tos_board_master_v3", results)


def _eval_tos_badge_micro(
    onnx_path: Path,
    meta: dict[str, Any],
    cases: list[dict[str, Any]],
    suite_dir: Path,
    model_key: str = "tos_badge_micro_v3",
) -> dict[str, Any]:
    sess = _make_ort_session(onnx_path)
    inp0 = sess.get_inputs()[0]
    in_name = inp0.name
    in_ch = int(inp0.shape[1]) if (len(inp0.shape) >= 2 and isinstance(inp0.shape[1], int)) else 3
    is_v4_dual = in_ch == 6 or len(sess.get_outputs()) == 4
    patch_px = int(meta.get("patch_size", 96 if is_v4_dual else 64))
    ctx_scale = float(meta.get("context_scale", 1.20 if is_v4_dual else 1.0))
    race_th = float(meta.get("accept_race_prob", 0.78 if is_v4_dual else 0.72))
    extra_ths = meta.get("extra_state_thresholds") or {}
    from ml.schema import EXTRA_STATE_NAMES_V4, SLICE_EXTRA_STATES_V4, SLICE_RACE
    from ml.tools.build_tos_badge_micro_v4_pure_real_dataset import crop_dual_cell_96_seam_aware

    bs_bit = SLICE_EXTRA_STATES_V4[0] + EXTRA_STATE_NAMES_V4.index("BLESSED_SHIELD")

    results: list[dict[str, Any]] = []
    for case in cases:
        cid = case["id"]
        rows = int(case.get("rows", 5))
        cols = int(case.get("cols", 6))
        if "npz_path" in case:
            npz_p = Path(case["npz_path"])
            if not npz_p.is_absolute():
                npz_p = suite_dir / npz_p
            with np.load(npz_p, allow_pickle=False) as z:
                patches_u8 = z["images"] if "images" in z else z["patches"]
            if is_v4_dual:
                p_rs = np.stack(
                    [np.asarray(Image.fromarray(img).resize((patch_px, patch_px), Image.Resampling.BOX), dtype=np.uint8) for img in patches_u8],
                    axis=0,
                )
                xa = np.transpose(p_rs.astype(np.float32) / 255.0, (0, 3, 1, 2))
                x = np.concatenate([xa, xa], axis=1)
            else:
                x = np.transpose(patches_u8.astype(np.float32) / 255.0, (0, 3, 1, 2))
            n = len(patches_u8)
        else:
            pa = Path(case["frame_a"])
            if not pa.is_absolute():
                pa = suite_dir / pa
            im_a = Image.open(pa).convert("RGB")
            pb_s = case.get("frame_b")
            if pb_s:
                pb = Path(pb_s)
                if not pb.is_absolute():
                    pb = suite_dir / pb
                im_b = Image.open(pb).convert("RGB") if pb.is_file() else im_a
            else:
                im_b = im_a
            if case.get("board_crop_px") is not None:
                box = tuple(int(v) for v in case["board_crop_px"])
                im_a = im_a.crop(box)
                im_b = im_b.crop(box)
            if is_v4_dual:
                arr_a = np.asarray(im_a, dtype=np.uint8)
                arr_b = np.asarray(im_b, dtype=np.uint8)
                pa_l, pb_l = [], []
                for ci in range(rows * cols):
                    ca, cb = crop_dual_cell_96_seam_aware(arr_a, arr_b, rows, cols, ci, context_scale=ctx_scale, out_size=patch_px)
                    pa_l.append(ca)
                    pb_l.append(cb)
                xa = np.transpose(np.stack(pa_l, axis=0).astype(np.float32) / 255.0, (0, 3, 1, 2))
                xb = np.transpose(np.stack(pb_l, axis=0).astype(np.float32) / 255.0, (0, 3, 1, 2))
                x = np.concatenate([xa, xb], axis=1)
                n = rows * cols
            else:
                w, h = im_a.size
                cw, ch = w / float(cols), h / float(rows)
                plist = []
                for r in range(rows):
                    for c in range(cols):
                        crop = im_a.crop((int(round(c * cw)), int(round(r * ch)), int(round((c + 1) * cw)), int(round((r + 1) * ch))))
                        plist.append(np.asarray(crop.resize((64, 64), Image.Resampling.BOX), dtype=np.uint8))
                patches_u8 = np.stack(plist, axis=0)
                x = np.transpose(patches_u8.astype(np.float32) / 255.0, (0, 3, 1, 2))
                n = len(patches_u8)

        if is_v4_dual:
            cell_p, traf_p, _mono_p, _buoy_p = sess.run(None, {in_name: x})
            race_p = cell_p[:, SLICE_RACE[0] : SLICE_RACE[1]]
            blessed_probs = cell_p[:, bs_bit]
            blessed_th = float(extra_ths.get("BLESSED_SHIELD", case.get("blessed_threshold", 0.70)))
            if blessed_th > 1.0:
                blessed_th = float(case.get("blessed_threshold", 0.70))
        else:
            race_p, _mark_p, traf_p, _mono_p, aux_p = sess.run(None, {in_name: x})
            blessed_probs = aux_p[:, 1]
            blessed_th = float(case.get("blessed_threshold", 0.70))

        race_pred = [RACE_NAMES[int(race_p[i].argmax())] if float(race_p[i].max()) >= race_th else "NONE" for i in range(n)]
        false_races = sum(1 for r in race_pred if r != "NONE")
        traf_hits = sum(1 for i in range(n) if int(traf_p[i].argmax()) != 0 and float(traf_p[i].max()) >= 0.75)
        blessed_indices = [i for i in range(n) if float(blessed_probs[i]) >= blessed_th]

        failures: list[str] = []
        fp_total = 0
        if "expected_blessed_indices" in case:
            exp_set = set(int(i) for i in case["expected_blessed_indices"])
            got_set = set(blessed_indices)
            tp = len(exp_set & got_set)
            fp = len(got_set - exp_set)
            fp_total += fp
            min_tp = int(case.get("min_blessed_tp", len(exp_set)))
            max_fp = int(case.get("max_blessed_fp", 0))
            if tp < min_tp:
                failures.append(f"blessed_tp={tp} < {min_tp}")
            if fp > max_fp:
                failures.append(f"blessed_fp={fp} > {max_fp} (got={sorted(got_set - exp_set)})")

        if "max_false_races" in case:
            fp_total += false_races
            if false_races > int(case["max_false_races"]):
                failures.append(f"false_races={false_races} > {case['max_false_races']}")

        if "max_false_traffic" in case:
            fp_total += traf_hits
            if traf_hits > int(case["max_false_traffic"]):
                failures.append(f"false_traffic={traf_hits} > {case['max_false_traffic']}")

        results.append(
            {
                "id": cid,
                "passed": len(failures) == 0,
                "failures": failures,
                "element_acc": None,
                "element_mismatches": 0,
                "fp_total": fp_total,
                "blessed_indices": blessed_indices,
                "false_races": false_races,
                "traf_hits": traf_hits,
            }
        )
    return _summarize_case_results(model_key, results)


def _eval_tos_enemy_icon(
    onnx_path: Path,
    meta: dict[str, Any],
    cases: list[dict[str, Any]],
    suite_dir: Path,
    model_key: str = "tos_enemy_icon_v3",
) -> dict[str, Any]:
    sess = _make_ort_session(onnx_path)
    in_name = sess.get_inputs()[0].name
    classes = list(meta.get("classes") or ENEMY_ICON_V3_CLASSES)
    th_map = meta["class_thresholds"]
    strip_sz = meta.get("strip_size") or [STRIP_V3_H, STRIP_V3_W]
    strip_h, strip_w = int(strip_sz[0]), int(strip_sz[1])

    results: list[dict[str, Any]] = []
    for case in cases:
        cid = case["id"]
        sp = Path(case["strip_path"])
        if not sp.is_absolute():
            sp = suite_dir / sp
        im = Image.open(sp).convert("RGB")
        if case.get("crop_full_screen"):
            w, h = im.size
            y0_r, y1_r = case.get("strip_y_ratios", [0.04, 0.40])
            im = im.crop((0, int(h * y0_r), w, int(h * y1_r)))
        im = im.resize((strip_w, strip_h), Image.Resampling.BOX)
        x = np.transpose(np.asarray(im, dtype=np.float32) / 255.0, (2, 0, 1))[None, ...]
        probs = sess.run(None, {in_name: x})[0][0]
        fired = [classes[i] for i in range(len(classes)) if float(probs[i]) >= float(th_map.get(classes[i], 1.01))]

        failures: list[str] = []
        req = list(case.get("required_icons") or [])
        forb = set(case.get("forbidden_icons") or [])
        is_clean_neg = bool(case.get("is_clean_negative", False))

        for r in req:
            if r not in fired:
                ri = classes.index(r)
                failures.append(f"missing required {r} (prob={float(probs[ri]):.3f} < th={th_map.get(r)})")

        fp_icons = [f for f in fired if (is_clean_neg and f not in req) or (f in forb)]
        if fp_icons:
            failures.append(f"unexpected fired icons: {fp_icons}")

        results.append(
            {
                "id": cid,
                "passed": len(failures) == 0,
                "failures": failures,
                "element_acc": None,
                "element_mismatches": 0,
                "fp_total": len(fp_icons),
                "fired_icons": fired,
            }
        )
    return _summarize_case_results(model_key, results)


def _eval_pad_board(
    model_key: str,
    onnx_path: Path,
    meta: dict[str, Any],
    cases: list[dict[str, Any]],
    suite_dir: Path,
    elem_names: list[str],
    flag_names: list[str],
    sl_is_board: tuple[int, int],
    sl_elem: tuple[int, int],
    sl_flags: tuple[int, int],
) -> dict[str, Any]:
    sess = _make_ort_session(onnx_path)
    in_name = sess.get_inputs()[0].name
    ib_th = float(meta.get("is_board_threshold", 0.50))
    fl_ths = [float(meta["flag_thresholds"].get(f, 0.72)) for f in flag_names]
    fl_idx = {f: i for i, f in enumerate(flag_names)}

    results: list[dict[str, Any]] = []
    for case in cases:
        cid = case["id"]
        rows = int(case.get("rows", 5))
        cols = int(case.get("cols", 6))
        a, b = _load_board_pair(case, suite_dir, rows, cols)
        dual = np.concatenate([np.transpose(a, (2, 0, 1)), np.transpose(b, (2, 0, 1))], axis=0)[None, ...]
        probs = sess.run(None, {in_name: dual})[0][0]  # [R*C, D]
        ncells = rows * cols

        is_board_rate = float((probs[:, sl_is_board[0]] >= ib_th).mean())
        pred_elems = [elem_names[int(probs[i, sl_elem[0] : sl_elem[1]].argmax())] for i in range(ncells)]
        flag_counts = {
            f: int((probs[:, sl_flags[0] + fi] >= fl_ths[fi]).sum())
            for f, fi in fl_idx.items()
        }

        failures: list[str] = []
        gt_elems = _parse_gt_elements(case.get("expected_elements"), PAD_SHORT_TO_ELEM)
        elem_acc = None
        elem_mismatches = 0
        if gt_elems is not None and len(gt_elems) == ncells:
            ignore_set = {"*", "IGNORE"}
            valid_idx = [i for i, g in enumerate(gt_elems) if g not in ignore_set]
            matched = sum(1 for i in valid_idx if pred_elems[i] == gt_elems[i])
            elem_mismatches = len(valid_idx) - matched
            elem_acc = matched / max(1, len(valid_idx))
            min_acc = float(case.get("min_element_acc", 1.0))
            if elem_acc + 1e-9 < min_acc:
                failures.append(f"element_acc={elem_acc:.4f} ({matched}/{len(valid_idx)}) < {min_acc:.4f}")

        if "min_is_board_rate" in case and is_board_rate + 1e-9 < float(case["min_is_board_rate"]):
            failures.append(f"is_board_rate={is_board_rate:.3f} < {case['min_is_board_rate']}")
        if "max_is_board_rate" in case and is_board_rate - 1e-9 > float(case["max_is_board_rate"]):
            failures.append(f"is_board_rate={is_board_rate:.3f} > {case['max_is_board_rate']}")

        for fname, min_cnt in (case.get("required_flags") or {}).items():
            cnt = flag_counts.get(fname, 0)
            if cnt < int(min_cnt):
                failures.append(f"required {fname}={cnt} < {min_cnt}")

        fp_total = 0
        for fname, max_cnt in (case.get("forbidden_flags_max") or {}).items():
            cnt = flag_counts.get(fname, 0)
            fp_total += cnt
            if cnt > int(max_cnt):
                failures.append(f"forbidden {fname}={cnt} > {max_cnt}")

        results.append(
            {
                "id": cid,
                "grid": f"{cols}x{rows}",
                "passed": len(failures) == 0,
                "failures": failures,
                "is_board_rate": round(is_board_rate, 4),
                "element_acc": round(elem_acc, 4) if elem_acc is not None else None,
                "element_mismatches": elem_mismatches,
                "fp_total": fp_total,
                "active_flags": {k: v for k, v in flag_counts.items() if v > 0},
            }
        )
    return _summarize_case_results(model_key, results)


def _summarize_case_results(model_key: str, results: list[dict[str, Any]]) -> dict[str, Any]:
    total = len(results)
    passed = sum(1 for r in results if r["passed"])
    return {
        "model_key": model_key,
        "total_cases": total,
        "passed_cases": passed,
        "failed_cases": total - passed,
        "all_passed": passed == total,
        "cases": results,
    }


def evaluate_golden_suite_for_model(
    model_key: str,
    onnx_path: Path,
    meta: dict[str, Any],
    suite_dir: Path | None = None,
) -> dict[str, Any]:
    """Evaluates all registered golden cases for `model_key` inside its isolated game suite."""
    if model_key not in MODEL_REGISTRY:
        raise ValueError(f"Unknown model_key: {model_key}")
    game = MODEL_REGISTRY[model_key]["game"]
    sdir = suite_dir or (GOLDEN_ROOT_DIR / game)
    manifest_path = sdir / "manifest.json"
    if not manifest_path.is_file():
        return {"model_key": model_key, "total_cases": 0, "passed_cases": 0, "failed_cases": 0, "all_passed": True, "cases": [], "missing_manifest": True}

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    reg_cfg = MODEL_REGISTRY[model_key]
    all_cases = manifest.get("models", {}).get(model_key) or manifest.get("models", {}).get(
        reg_cfg.get("golden_manifest_key", ""), []
    )
    if not all_cases:
        return {"model_key": model_key, "total_cases": 0, "passed_cases": 0, "failed_cases": 0, "all_passed": True, "cases": []}

    if model_key in ("tos_board_master_v3", "tos_board_master_v4"):
        res = _eval_tos_board_master(onnx_path, meta, all_cases, sdir)
        res["model_key"] = model_key
        return res
    if model_key in ("tos_badge_micro_v3", "tos_badge_micro_v4"):
        return _eval_tos_badge_micro(onnx_path, meta, all_cases, sdir, model_key=model_key)
    if model_key in ("tos_enemy_icon_v3", "tos_enemy_icon_v4"):
        return _eval_tos_enemy_icon(onnx_path, meta, all_cases, sdir, model_key=model_key)
    if model_key == "pad0_board_v1":
        return _eval_pad_board(
            model_key, onnx_path, meta, all_cases, sdir,
            PAD0_ELEMENT_NAMES, PAD0_FLAG_NAMES,
            PAD0_SLICE_IS_BOARD, PAD0_SLICE_ELEMENT, PAD0_SLICE_FLAGS,
        )
    if model_key == "pad_classic_board_v1":
        return _eval_pad_board(
            model_key, onnx_path, meta, all_cases, sdir,
            PAD_CLASSIC_ELEMENT_NAMES, PAD_CLASSIC_FLAG_NAMES,
            PAD_CLASSIC_SLICE_IS_BOARD, PAD_CLASSIC_SLICE_ELEMENT, PAD_CLASSIC_SLICE_FLAGS,
        )
    raise ValueError(f"Unsupported model_key: {model_key}")


def compare_golden_ab(
    baseline_eval: dict[str, Any] | None,
    candidate_eval: dict[str, Any],
) -> dict[str, Any]:
    """
    Check 3: Enforces strict Zero-Regression across every golden real-device case:
      - PASS -> FAIL on any case: BLOCK
      - Lower element accuracy on any exact-GT case vs baseline: BLOCK
      - Higher FP count on any case vs baseline: BLOCK
    """
    regressions: list[str] = []
    improvements: list[str] = []
    still_failing: list[str] = []

    if baseline_eval is None or baseline_eval.get("total_cases", 0) == 0:
        for c in candidate_eval.get("cases", []):
            if not c["passed"]:
                regressions.append(f"[{c['id']}] FAILED initial golden check: {c['failures']}")
        return {
            "passed": len(regressions) == 0,
            "mode": "initial_baseline",
            "regressions": regressions,
            "improvements": improvements,
            "still_failing": still_failing,
            "candidate_passed": candidate_eval.get("passed_cases", 0),
            "total_cases": candidate_eval.get("total_cases", 0),
        }

    b_map = {c["id"]: c for c in baseline_eval.get("cases", [])}
    for cc in candidate_eval.get("cases", []):
        cid = cc["id"]
        bc = b_map.get(cid)
        if bc is None:
            if not cc["passed"]:
                regressions.append(f"[{cid}] NEW golden case failed: {cc['failures']}")
            continue

        if bc["passed"] and not cc["passed"]:
            regressions.append(f"[{cid}] PASS -> FAIL regression: {cc['failures']}")
            continue

        if not bc["passed"] and cc["passed"]:
            improvements.append(f"[{cid}] FAIL -> PASS fixed!")
            continue

        if not bc["passed"] and not cc["passed"]:
            still_failing.append(f"[{cid}] still failing: {cc['failures']}")

        # Even when both pass, block cell accuracy drops or FP increases!
        b_acc = bc.get("element_acc")
        c_acc = cc.get("element_acc")
        if b_acc is not None and c_acc is not None and (c_acc + 1e-6) < b_acc:
            regressions.append(
                f"[{cid}] element_acc regressed: {b_acc:.4f} -> {c_acc:.4f} (mismatches {bc.get('element_mismatches')} -> {cc.get('element_mismatches')})"
            )
        elif b_acc is not None and c_acc is not None and (c_acc - 1e-6) > b_acc:
            improvements.append(f"[{cid}] element_acc improved: {b_acc:.4f} -> {c_acc:.4f}")

        b_fp = int(bc.get("fp_total", 0))
        c_fp = int(cc.get("fp_total", 0))
        if c_fp > b_fp:
            regressions.append(f"[{cid}] FP count regressed: {b_fp} -> {c_fp}")
        elif c_fp < b_fp:
            improvements.append(f"[{cid}] FP count improved: {b_fp} -> {c_fp}")

    return {
        "passed": len(regressions) == 0,
        "mode": "ab_comparison",
        "baseline_passed": baseline_eval.get("passed_cases", 0),
        "candidate_passed": candidate_eval.get("passed_cases", 0),
        "total_cases": candidate_eval.get("total_cases", 0),
        "regressions": regressions,
        "improvements": improvements,
        "still_failing": still_failing,
    }


def evaluate_and_promote_candidate(
    model_key: str,
    candidate_onnx: Path,
    candidate_meta: dict[str, Any],
    prod_onnx: Path,
    prod_meta: Path,
    run_dir: Path,
    suite_dir: Path | None = None,
    force_promote: bool = False,
    skip_gate: bool = False,
    dry_run: bool = False,
) -> dict[str, Any]:
    """
    Runs all 3 gates (Integrity, Validation Metadata Delta, Golden Real-Device A/B)
    and atomically promotes `candidate_onnx` + `candidate_meta` to production ONLY if all
    gates pass (or `force_promote=True`) and `dry_run=False`. Otherwise leaves production
    assets untouched and raises `RegressionGateError` when blocked!
    """
    run_dir.mkdir(parents=True, exist_ok=True)
    report_path = run_dir / "ab_gate_report.json"

    integrity = verify_onnx_asset_integrity(candidate_onnx)
    has_baseline = prod_onnx.is_file() and prod_meta.is_file()
    baseline_meta = json.loads(prod_meta.read_text(encoding="utf-8")) if has_baseline else None

    meta_cmp = compare_validation_metadata(model_key, baseline_meta, candidate_meta)

    cand_golden = evaluate_golden_suite_for_model(model_key, candidate_onnx, candidate_meta, suite_dir=suite_dir)
    base_golden = (
        evaluate_golden_suite_for_model(model_key, prod_onnx, baseline_meta, suite_dir=suite_dir)
        if (has_baseline and baseline_meta is not None and cand_golden.get("total_cases", 0) > 0)
        else None
    )
    golden_ab = compare_golden_ab(base_golden, cand_golden)

    all_passed = bool(integrity["passed"] and meta_cmp["passed"] and golden_ab["passed"])
    promoted = False
    backup_dir: str | None = None

    if (all_passed or force_promote or skip_gate) and not dry_run:
        if has_baseline:
            ts = time.strftime("%Y%m%d_%H%M%S")
            bdir = run_dir / "backups" / ts
            bdir.mkdir(parents=True, exist_ok=True)
            shutil.copy2(prod_onnx, bdir / prod_onnx.name)
            shutil.copy2(prod_meta, bdir / prod_meta.name)
            backup_dir = str(bdir)
        prod_onnx.parent.mkdir(parents=True, exist_ok=True)
        tmp_onnx = prod_onnx.with_suffix(".onnx.promoting")
        shutil.copy2(candidate_onnx, tmp_onnx)
        tmp_onnx.replace(prod_onnx)
        prod_meta.parent.mkdir(parents=True, exist_ok=True)
        prod_meta.write_text(json.dumps(candidate_meta, ensure_ascii=False, indent=2), encoding="utf-8")
        promoted = True

    report = {
        "model_key": model_key,
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "passed": all_passed,
        "promoted": promoted,
        "dry_run": dry_run,
        "force_promote": force_promote,
        "skip_gate": skip_gate,
        "backup_dir": backup_dir,
        "integrity_gate": integrity,
        "metadata_delta_gate": meta_cmp,
        "golden_ab_gate": golden_ab,
        "baseline_golden_eval": base_golden,
        "candidate_golden_eval": cand_golden,
    }
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    status_tag = (
        "PASS (DRY-RUN)"
        if (all_passed and dry_run)
        else ("PASS -> PROMOTED" if (all_passed and promoted) else ("FORCED PROMOTION" if promoted else "BLOCKED (PRODUCTION UNTOUCHED)"))
    )
    print(
        f"\n[A/B Regression Gate | {model_key}] {status_tag}\n"
        f"  Integrity : {'OK' if integrity['passed'] else 'FAIL'} ({integrity.get('size_mb')} MiB FP32)\n"
        f"  Val Delta : {'OK' if meta_cmp['passed'] else 'FAIL'} (violations={len(meta_cmp['violations'])})\n"
        f"  Golden A/B: {'OK' if golden_ab['passed'] else 'FAIL'} "
        f"(candidate={golden_ab.get('candidate_passed', 0)}/{golden_ab.get('total_cases', 0)}, "
        f"improvements={len(golden_ab.get('improvements', []))}, regressions={len(golden_ab.get('regressions', []))})\n"
        f"  Report    : {report_path}",
        flush=True,
    )
    for line in golden_ab.get("improvements", [])[:8]:
        print(f"    + {line}", flush=True)
    for line in integrity.get("issues", []) + meta_cmp.get("violations", []) + golden_ab.get("regressions", []):
        print(f"    ! {line}", flush=True)

    if not all_passed and not force_promote and not skip_gate:
        reasons = integrity.get("issues", []) + meta_cmp.get("violations", []) + golden_ab.get("regressions", [])
        raise RegressionGateError(
            f"Promotion BLOCKED for {model_key} ({len(reasons)} regression(s)). "
            f"Production assets kept intact. Details in {report_path}:\n  - " + "\n  - ".join(reasons[:10])
        )
    return report
