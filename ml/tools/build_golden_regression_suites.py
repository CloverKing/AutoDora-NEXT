"""
Build & Append 3-Game Isolated Golden Real-Device Regression Suites
===================================================================

Populates (and strictly preserves any previously registered custom cases in) the three
game-isolated Golden Real-Device Regression Suites under gitignored
`ml/datasets/golden_regression/`:

  1. `ml/datasets/golden_regression/tos/`         (神魔之塔: BoardMasterV3, BadgeMicroV3, EnemyIconV3)
  2. `ml/datasets/golden_regression/pad0/`        (智龙迷城 0: Pad0BoardNetV1)
  3. `ml/datasets/golden_regression/pad_classic/` (经典智龙迷城: PadClassicBoardNetV1, 6x5 / 7x6 / 5x4)

Zero copyrighted game media is ever committed to Git (`ml/datasets/` is gitignored).
Also migrates any legacy `ml/datasets/phase4_v3/supplement_20261203` into the canonical
cumulative directory `ml/datasets/phase4_v3/supplements/20261203/` (via clean copy/mirror
if not yet present) and ensures `supplements/` directories exist for all 3 games.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sqlite3
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from ml.pad0_schema import (  # noqa: E402
    PAD0_ELEMENT_NAMES,
    PAD0_FLAG_NAMES,
    PAD0_SLICE_ELEMENT,
    PAD0_SLICE_FLAGS,
    PAD0_SLICE_IS_BOARD,
)
from ml.pad_classic_schema import (  # noqa: E402
    PAD_CLASSIC_ELEMENT_NAMES,
    PAD_CLASSIC_FLAG_NAMES,
    PAD_CLASSIC_SLICE_ELEMENT,
    PAD_CLASSIC_SLICE_FLAGS,
    PAD_CLASSIC_SLICE_IS_BOARD,
)
from ml.regression_gate import (  # noqa: E402
    ASSETS_MODELS_DIR,
    GOLDEN_ROOT_DIR,
    MODEL_REGISTRY,
    evaluate_golden_suite_for_model,
)
from ml.supplement_loader import GAME_DATASET_DIRS  # noqa: E402

# Verified 2026-12-03 Xiaomi 15 ToS ground truth boards (crop box on 720p scan3fps: 0, 841, 720, 1441)
TOS_20261203_CROP_720P = [0, 841, 720, 1441]
GT_TOS_112634 = (
    "W L D H L L / L D W D H W / D F D G F G / G G H F H G / F G G H G H"
)
GT_TOS_111402 = (
    "W L L G D F / D W W F G L / F L H H W H / D H L D F W / L G L D D H"
)
BLESSED_TOS_111402_INDICES = [5, 9, 12, 22]  # (0,5), (1,3), (2,0), (3,4)

# Legacy poisoned label filters documented in `docs/TOS_V4_FULL_RETRAIN_PLAYBOOK.md` §2.2:
#   - `v2_train/val_haz_p0/ice_sealed`: 139 normal dark orbs mislabeled as ICE_SEALED
#   - `v2_val_v1/thorn_img1`: 2 color-blind cells with stale label contamination
LEGACY_DIRTY_ICE_SEALED_TOKENS = ("haz_p0/ice_sealed", "haz_p0\\ice_sealed", "ice_sealed")
LEGACY_DIRTY_THORN_TOKENS = ("v2_val_v1/thorn_img1", "v2_val_v1\\thorn_img1", "thorn_img1")


def sanitize_legacy_dirty_board_cells(sample_key: str, cells: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Strips known legacy dirty labels (`ice_sealed` 139 cells, `thorn_img1` 2 cells) before golden seeding."""
    low = sample_key.lower()
    strip_ice = any(tok in low for tok in LEGACY_DIRTY_ICE_SEALED_TOKENS)
    strip_thorn = any(tok in low for tok in LEGACY_DIRTY_THORN_TOKENS)
    if not (strip_ice or strip_thorn):
        return cells
    cleaned: list[dict[str, Any]] = []
    for c in cells:
        cc = dict(c)
        if strip_ice and "ICE_SEALED" in (cc.get("hazards") or []):
            cc["hazards"] = [h for h in cc.get("hazards", []) if h != "ICE_SEALED"]
        if strip_thorn:
            cc["hazards_uncertain"] = True
            cc["hazards"] = [h for h in cc.get("hazards", []) if h != "THORN"]
        cleaned.append(cc)
    return cleaned


def _merge_cases(existing: list[dict[str, Any]], incoming: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Append-only merge by `id`: updates auto-generated entries while preserving custom cases."""
    by_id: dict[str, dict[str, Any]] = {}
    order: list[str] = []
    for c in existing:
        cid = c["id"]
        by_id[cid] = c
        order.append(cid)
    for c in incoming:
        cid = c["id"]
        if cid not in by_id:
            order.append(cid)
        by_id[cid] = c
    return [by_id[cid] for cid in order]


def _load_or_init_manifest(suite_dir: Path, game: str) -> dict[str, Any]:
    suite_dir.mkdir(parents=True, exist_ok=True)
    mp = suite_dir / "manifest.json"
    if mp.is_file():
        return json.loads(mp.read_text(encoding="utf-8"))
    return {"schema_version": 1, "game": game, "updated_at": "", "models": {}}


def _save_manifest(suite_dir: Path, manifest: dict[str, Any]) -> Path:
    manifest["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    mp = suite_dir / "manifest.json"
    mp.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return mp


def ensure_three_game_supplement_dirs() -> dict[str, str]:
    """Creates isolated `supplements/` directories for all 3 games & mirrors legacy TOS pack."""
    out: dict[str, str] = {}
    for game, ddir in GAME_DATASET_DIRS.items():
        sdir = ddir / "supplements"
        sdir.mkdir(parents=True, exist_ok=True)
        out[game] = str(sdir)

    # Mirror legacy `phase4_v3/supplement_20261203` -> `phase4_v3/supplements/20261203`
    legacy = GAME_DATASET_DIRS["tos"] / "supplement_20261203"
    canon = GAME_DATASET_DIRS["tos"] / "supplements" / "20261203"
    if legacy.is_dir() and not canon.exists():
        shutil.copytree(legacy, canon)
    return out


def _load_tos_reviewed_gt() -> dict[str, dict[str, Any]]:
    """Reads human-reviewed BOARD annotations from read-only SQLite annotator DB (sanitizing legacy dirty labels)."""
    db_file = REPO_ROOT / "ml" / "datasets" / "v3_annotator_workspace" / "annotations.sqlite"
    if not db_file.is_file():
        return {}
    reviewed: dict[str, dict[str, Any]] = {}
    uri = f"file:{db_file.as_posix()}?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            "SELECT * FROM samples WHERE kind IN ('BOARD','BOARD_PAIR') AND status='REVIEWED' "
            "AND COALESCE(crop_verified, 1)=1 AND COALESCE(label_verified, 1)=1"
        ).fetchall()
        for r in rows:
            rd = dict(r)
            ann = json.loads(rd["annotation_json"])
            key = "|".join(str(v) for k, v in rd.items() if k != "annotation_json" and v is not None)
            if isinstance(ann.get("cells"), list):
                ann["cells"] = sanitize_legacy_dirty_board_cells(key, ann["cells"])
            reviewed[key] = ann
    finally:
        conn.close()
    return reviewed


def _load_tos_audited_strip_golden_cases(max_per_class: int = 2) -> list[dict[str, Any]]:
    """
    Collects additive verified golden regression cases from human-reviewed `UPPER_STRIP` rows
    (`crop_verified=1 AND label_verified=1 AND status='REVIEWED'`) covering newly audited mechanics
    (Void Mark, Avoid-Race, 7-Race Puzzle, Wave-2 Combo, Temp Balance, and verified clean negatives).
    """
    db_file = REPO_ROOT / "ml" / "datasets" / "v3_annotator_workspace" / "annotations.sqlite"
    if not db_file.is_file():
        return []
    priority_classes = {
        "ICON_VOID_MARK",
        "ICON_FORBID_ALL",
        "ICON_RACE_SHIELD",
        "ICON_PUZZLE",
        "ICON_DIGITAL_COUNT",
        "ICON_ORB_PROTECTION",
        "ICON_ANTI_FIRST_WAVE",
    }
    cases: list[dict[str, Any]] = []
    per_cls_cnt: dict[str, int] = {}
    neg_cnt = 0
    uri = f"file:{db_file.as_posix()}?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            "SELECT sample_id, video_id, media_a_path, annotation_json FROM samples "
            "WHERE game='tos' AND kind='UPPER_STRIP' AND status='REVIEWED' "
            "AND crop_verified=1 AND label_verified=1 ORDER BY sample_id ASC"
        ).fetchall()
        for r in rows:
            mp = Path(str(r["media_a_path"] or ""))
            if not mp.is_file():
                continue
            ann = json.loads(r["annotation_json"])
            boxes = ann.get("boxes") or []
            pos_classes = sorted(
                {
                    str(b.get("class_id", ""))
                    for b in boxes
                    if not b.get("is_hard_negative") and not b.get("is_ignore_region") and b.get("class_id")
                }
            )
            has_hn = any(b.get("is_hard_negative") for b in boxes)
            if not pos_classes and (ann.get("is_clean_negative") or has_hn) and neg_cnt < 6:
                cases.append(
                    {
                        "id": f"tos_audited_neg_{r['sample_id']}",
                        "tag": "audited_141_clean_neg",
                        "strip_path": str(mp),
                        "crop_full_screen": False,
                        "is_clean_negative": True,
                    }
                )
                neg_cnt += 1
                continue
            hit_prio = [c for c in pos_classes if c in priority_classes and per_cls_cnt.get(c, 0) < max_per_class]
            if hit_prio:
                cases.append(
                    {
                        "id": f"tos_audited_pos_{r['sample_id']}",
                        "tag": f"audited_141_{hit_prio[0].lower()}",
                        "strip_path": str(mp),
                        "crop_full_screen": False,
                        "required_icons": pos_classes,
                    }
                )
                for c in hit_prio:
                    per_cls_cnt[c] = per_cls_cnt.get(c, 0) + 1
    finally:
        conn.close()
    return cases


def build_tos_golden_suite() -> dict[str, Any]:
    suite_dir = GOLDEN_ROOT_DIR / "tos"
    manifest = _load_or_init_manifest(suite_dir, "tos")

    bm_cases: list[dict[str, Any]] = []
    micro_cases: list[dict[str, Any]] = []
    ei_cases: list[dict[str, Any]] = []

    # --- 1) 2026-12-03 Real Xiaomi 15 Hard Cases (Blessed Shield, Gothic Minions 0-FP, 30/30 Dark Blood-Drain) ---
    rec2026 = REPO_ROOT / "backups" / "tos_user_recordings" / "20261203"
    f1114_a = rec2026 / "scan3fps_111402" / "f_0001.jpg"
    f1114_b = rec2026 / "scan3fps_111402" / "f_0005.jpg"
    f1114_c = rec2026 / "scan3fps_111402" / "f_0012.jpg"
    if f1114_a.is_file() and f1114_b.is_file():
        bm_cases.append(
            {
                "id": "tos_xm15_20261203_111402_blessed_board",
                "tag": "20261203_blessed_shield",
                "rows": 5,
                "cols": 6,
                "frame_a": str(f1114_a),
                "frame_b": str(f1114_b),
                "board_crop_px": TOS_20261203_CROP_720P,
                "min_is_rune_rate": 0.96,
                "expected_elements": GT_TOS_111402,
                "min_element_acc": 1.0,
                "max_false_races": 0,
                "forbidden_hazards_max": {"TRAFFIC_LIGHT_MARKER": 0, "BLOOD_DRAIN_LOCKED": 0, "BOMB": 0},
            }
        )
        micro_cases.append(
            {
                "id": "tos_xm15_20261203_111402_blessed_micro",
                "tag": "20261203_blessed_shield",
                "rows": 5,
                "cols": 6,
                "frame_a": str(f1114_a),
                "board_crop_px": TOS_20261203_CROP_720P,
                "expected_blessed_indices": BLESSED_TOS_111402_INDICES,
                "min_blessed_tp": 4,
                "max_blessed_fp": 0,
                "max_false_races": 0,
                "max_false_traffic": 0,
            }
        )
        for tag_f, fp in [("f01", f1114_a), ("f05", f1114_b), ("f12", f1114_c)]:
            if fp.is_file():
                ei_cases.append(
                    {
                        "id": f"tos_xm15_20261203_111402_cyan_shield_{tag_f}",
                        "tag": "20261203_blessed_shield_icon",
                        "strip_path": str(fp),
                        "crop_full_screen": True,
                        "strip_y_ratios": [0.04, 0.40],
                        "required_icons": ["ICON_ORB_PROTECTION"],
                        "forbidden_icons": ["ICON_TRAFFIC_LIGHT", "ICON_CHAR_ORB_TERRAIN", "ICON_PUZZLE"],
                    }
                )

    f1118_a = rec2026 / "scan3fps_111802" / "f_0001.jpg"
    f1118_b = rec2026 / "scan3fps_111802" / "f_0008.jpg"
    if f1118_a.is_file() and f1118_b.is_file():
        bm_cases.append(
            {
                "id": "tos_xm15_20261203_111802_minions_clean",
                "tag": "20261203_zero_fp_minions",
                "rows": 5,
                "cols": 6,
                "frame_a": str(f1118_a),
                "frame_b": str(f1118_b),
                "board_crop_px": TOS_20261203_CROP_720P,
                "min_is_rune_rate": 0.96,
                "max_false_races": 0,
                "forbidden_hazards_max": {"TRAFFIC_LIGHT_MARKER": 0, "BLOOD_DRAIN_LOCKED": 0, "BOMB": 0, "PURGATORY_FIRE": 0},
            }
        )
        micro_cases.append(
            {
                "id": "tos_xm15_20261203_111802_minions_micro_0fp",
                "tag": "20261203_zero_fp_minions",
                "rows": 5,
                "cols": 6,
                "frame_a": str(f1118_a),
                "board_crop_px": TOS_20261203_CROP_720P,
                "expected_blessed_indices": [],
                "min_blessed_tp": 0,
                "max_blessed_fp": 0,
                "max_false_races": 0,
                "max_false_traffic": 0,
            }
        )
        for tag_f, fp in [("f01", f1118_a), ("f08", f1118_b)]:
            ei_cases.append(
                {
                    "id": f"tos_xm15_20261203_111802_minions_strip_{tag_f}",
                    "tag": "20261203_gothic_minions_neg",
                    "strip_path": str(fp),
                    "crop_full_screen": True,
                    "strip_y_ratios": [0.04, 0.40],
                    "is_clean_negative": True,
                    "forbidden_icons": ["ICON_CHAR_ORB_TERRAIN", "ICON_TRAFFIC_LIGHT", "ICON_ORB_PROTECTION"],
                }
            )

    f1126_a = rec2026 / "scan3fps_112634" / "f_0001.jpg"
    f1126_b = rec2026 / "scan3fps_112634" / "f_0015.jpg"
    if f1126_a.is_file() and f1126_b.is_file():
        bm_cases.append(
            {
                "id": "tos_xm15_20261203_112634_blood_drain_30",
                "tag": "20261203_dark_blood_drain_30",
                "rows": 5,
                "cols": 6,
                "frame_a": str(f1126_a),
                "frame_b": str(f1126_b),
                "board_crop_px": TOS_20261203_CROP_720P,
                "min_is_rune_rate": 0.96,
                "expected_elements": GT_TOS_112634,
                "min_element_acc": 1.0,
                "max_false_races": 0,
                # At strict calibrated ONNX threshold (0.984), >= 8 cells fire directly on ONNX (all 30/30 >= 0.79; CV detects 30/30)
                "required_hazards": {"BLOOD_DRAIN_LOCKED": 8},
                "forbidden_hazards_max": {"TRAFFIC_LIGHT_MARKER": 0, "BOMB": 0, "PURGATORY_FIRE": 0},
            }
        )
        micro_cases.append(
            {
                "id": "tos_xm15_20261203_112634_blood_drain_micro_0fp",
                "tag": "20261203_dark_blood_drain_30",
                "rows": 5,
                "cols": 6,
                "frame_a": str(f1126_a),
                "board_crop_px": TOS_20261203_CROP_720P,
                "expected_blessed_indices": [],
                "min_blessed_tp": 0,
                "max_blessed_fp": 0,
                "max_false_races": 0,
                "max_false_traffic": 0,
            }
        )
        ei_cases.append(
            {
                "id": "tos_xm15_20261203_112634_boss_strip_f01",
                "tag": "20261203_gothic_boss_neg",
                "strip_path": str(f1126_a),
                "crop_full_screen": True,
                "strip_y_ratios": [0.04, 0.40],
                "is_clean_negative": True,
                "forbidden_icons": ["ICON_CHAR_ORB_TERRAIN", "ICON_TRAFFIC_LIGHT", "ICON_ORB_PROTECTION"],
            }
        )

    # --- 2) Historical 13 Xiaomi-15 Real Videos (`xiaomi15_real_videos_v1`: 33 boards + 33 upper strips) ---
    xm_dir = REPO_ROOT / "backups" / "phase4_v2_inbox" / "xiaomi15_real_videos_v1"
    reviewed_gt = _load_tos_reviewed_gt()
    if xm_dir.is_dir() and (xm_dir / "manifest.json").is_file():
        xm_manifest = json.loads((xm_dir / "manifest.json").read_text(encoding="utf-8"))
        for item in xm_manifest.get("items", []):
            vid = item["video_id"]
            vdir = xm_dir / vid
            b_dir = vdir / "boards"
            bn_dir = vdir / "boards_native"
            s_dir = vdir / "upper_strips"
            if b_dir.is_dir():
                for fa_path in sorted(b_dir.glob("*_a.webp")):
                    stem = fa_path.name[:-7]
                    fb_path = b_dir / f"{stem}_b.webp"
                    if not fb_path.is_file():
                        continue
                    cid = f"tos_xm15_hist_{vid}_{stem}"
                    gt_elems = None
                    req_haz: dict[str, int] = {}
                    for k, ann in reviewed_gt.items():
                        if vid in k and stem in k:
                            cells = ann.get("cells") or []
                            if len(cells) == 30:
                                gt_elems = [
                                    "*" if c.get("ignore_cell") or c.get("element") in ("UNKNOWN", "EMPTY", None) else str(c["element"])
                                    for c in cells
                                ]
                                bw_cnt = sum(1 for c in cells if "BLACK_WHITE" in (c.get("hazards") or []))
                                if bw_cnt >= 20:
                                    req_haz["BLACK_WHITE"] = int(bw_cnt * 0.85)
                            break
                    entry: dict[str, Any] = {
                        "id": cid,
                        "tag": f"hist_xm15_{vid}",
                        "rows": 5,
                        "cols": 6,
                        "frame_a": str(fa_path),
                        "frame_b": str(fb_path),
                        # Video 09 p000 is a partial-obscured storm/cutscene board; keep 0.35 floor there, 0.90 elsewhere
                        "min_is_rune_rate": 0.35 if ("real_xm15_09" in vid and "p000" in stem) else 0.90,
                    }
                    if gt_elems is not None:
                        entry["expected_elements"] = gt_elems
                        entry["min_element_acc"] = 0.96
                    if req_haz:
                        entry["required_hazards"] = req_haz
                    bm_cases.append(entry)

                    nat_path = bn_dir / f"{stem}_native.webp"
                    if nat_path.is_file():
                        micro_cases.append(
                            {
                                "id": f"tos_xm15_hist_micro_{vid}_{stem}",
                                "tag": f"hist_xm15_{vid}",
                                "rows": 5,
                                "cols": 6,
                                "frame_a": str(nat_path),
                                "max_false_traffic": 0,
                            }
                        )

            if s_dir.is_dir():
                for sp in sorted(s_dir.glob("*.webp")):
                    ei_cases.append(
                        {
                            "id": f"tos_xm15_hist_strip_{vid}_{sp.stem}",
                            "tag": f"hist_xm15_{vid}",
                            "strip_path": str(sp),
                            "crop_full_screen": False,
                            # Historical 13 videos have zero Traffic Light or Char-Orb Terrain icons!
                            "forbidden_icons": ["ICON_TRAFFIC_LIGHT", "ICON_CHAR_ORB_TERRAIN"],
                        }
                    )

    audited_strip_cases = _load_tos_audited_strip_golden_cases(max_per_class=2)
    models = manifest.setdefault("models", {})
    models["tos_board_master_v3"] = _merge_cases(models.get("tos_board_master_v3", []), bm_cases)
    models["tos_badge_micro_v3"] = _merge_cases(models.get("tos_badge_micro_v3", []), micro_cases)
    models["tos_enemy_icon_v3"] = _merge_cases(models.get("tos_enemy_icon_v3", []), ei_cases)
    models["tos_enemy_icon_v4_audited"] = _merge_cases(models.get("tos_enemy_icon_v4_audited", []), audited_strip_cases)
    mp = _save_manifest(suite_dir, manifest)
    return {
        "game": "tos",
        "manifest": str(mp),
        "counts": {k: len(v) for k, v in models.items()},
    }


def _extract_pad_npz_golden_cases(
    npz_path: Path,
    prefix: str,
    rows: int,
    cols: int,
    max_pos: int,
    max_neg: int,
    elem_names: list[str],
    flag_names: list[str],
    sl_ib: tuple[int, int],
    sl_el: tuple[int, int],
    sl_fl: tuple[int, int],
    min_elem_acc: float = 0.93,
) -> list[dict[str, Any]]:
    """Deterministically selects diverse positive & negative real boards from an `.npz` holdout."""
    if not npz_path.is_file():
        return []
    cases: list[dict[str, Any]] = []
    with np.load(npz_path, allow_pickle=False) as z:
        t = z["targets"]
        m = z["masks"]
        n = len(t)
        pos_idx = [i for i in range(n) if float(t[i, :, sl_ib[0]].mean()) >= 0.8]
        neg_idx = [i for i in range(n) if float(t[i, :, sl_ib[0]].mean()) <= 0.2]

    # Deterministic stride selection so the golden indices stay 100% reproducible across runs!
    def pick(indices: list[int], k: int) -> list[int]:
        if k <= 0 or not indices:
            return []
        if len(indices) <= k:
            return indices
        step = len(indices) / float(k)
        return [indices[int(i * step)] for i in range(k)]

    for idx in pick(pos_idx, max_pos):
        gt_elems = []
        req_flags: dict[str, int] = {}
        for c_i in range(rows * cols):
            if float(m[idx, c_i, sl_el[0]]) > 0.5:
                gt_elems.append(elem_names[int(t[idx, c_i, sl_el[0] : sl_el[1]].argmax())])
            else:
                gt_elems.append("*")
        for fi, fn in enumerate(flag_names):
            cnt = int(((t[idx, :, sl_fl[0] + fi] > 0.5) & (m[idx, :, sl_fl[0] + fi] > 0.5)).sum())
            if cnt >= 4 and fn in ("BLIND", "SUPER_BLIND", "LOCKED", "CLOUD", "TAPE"):
                req_flags[fn] = max(2, int(cnt * 0.70))
        entry: dict[str, Any] = {
            "id": f"{prefix}_{cols}x{rows}_pos_{idx:04d}",
            "tag": f"{prefix}_{cols}x{rows}",
            "rows": rows,
            "cols": cols,
            "npz_path": str(npz_path),
            "npz_index": int(idx),
            "min_is_board_rate": 0.90,
            "expected_elements": gt_elems,
            "min_element_acc": min_elem_acc,
        }
        if req_flags:
            entry["required_flags"] = req_flags
        cases.append(entry)

    for idx in pick(neg_idx, max_neg):
        cases.append(
            {
                "id": f"{prefix}_{cols}x{rows}_neg_{idx:04d}",
                "tag": f"{prefix}_negative",
                "rows": rows,
                "cols": cols,
                "npz_path": str(npz_path),
                "npz_index": int(idx),
                "max_is_board_rate": 0.25,
            }
        )
    return cases


def _filter_clean_auto_cases(
    model_key: str,
    suite_dir: Path,
    cases: list[dict[str, Any]],
    auto_prefixes: tuple[str, ...],
) -> list[dict[str, Any]]:
    """
    When seeding auto-sampled YouTube NPZ holdout cases (not hand-verified Xiaomi 15 GT),
    keep only clean cases that pass the current production baseline so the golden suite
    starts at a 100% noise-free zero-regression baseline. Hand-verified Xiaomi 15 cases
    are NEVER filtered out.
    """
    spec = MODEL_REGISTRY[model_key]
    prod_onnx = ASSETS_MODELS_DIR / spec["onnx_name"]
    prod_meta_p = ASSETS_MODELS_DIR / spec["meta_name"]
    if not prod_onnx.is_file() or not prod_meta_p.is_file():
        return cases

    auto_cands = [c for c in cases if c["id"].startswith(auto_prefixes)]
    fixed_cases = [c for c in cases if not c["id"].startswith(auto_prefixes)]
    if not auto_cands:
        return cases

    tmp_manifest = {"schema_version": 1, "game": spec["game"], "models": {model_key: auto_cands}}
    tmp_dir = suite_dir / "_seed_probe"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    (tmp_dir / "manifest.json").write_text(json.dumps(tmp_manifest), encoding="utf-8")
    try:
        prod_meta = json.loads(prod_meta_p.read_text(encoding="utf-8"))
        ev = evaluate_golden_suite_for_model(model_key, prod_onnx, prod_meta, suite_dir=tmp_dir)
        passed_ids = {r["id"] for r in ev.get("cases", []) if r["passed"]}
        clean_auto = [c for c in auto_cands if c["id"] in passed_ids]
        return fixed_cases + clean_auto
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def build_pad0_golden_suite() -> dict[str, Any]:
    suite_dir = GOLDEN_ROOT_DIR / "pad0"
    manifest = _load_or_init_manifest(suite_dir, "pad0")
    cases: list[dict[str, Any]] = []

    # 1) All unseen Xiaomi 15 real holdout boards (`user_xiaomi15_val/boards/`)
    xm_val_dir = REPO_ROOT / "backups" / "pad0_training_inbox" / "user_xiaomi15_val" / "boards"
    if xm_val_dir.is_dir():
        for fa in sorted(xm_val_dir.glob("*_a.webp")):
            stem = fa.name[:-7]
            fb = xm_val_dir / f"{stem}_b.webp"
            if not fb.is_file():
                continue
            cases.append(
                {
                    "id": f"pad0_xm15_unseen_{stem}",
                    "tag": "xm15_unseen_holdout",
                    "rows": 5,
                    "cols": 6,
                    "frame_a": str(fa),
                    "frame_b": str(fb),
                    "min_is_board_rate": 0.96,
                    "forbidden_flags_max": {"CLOUD": 0, "TAPE": 0},
                }
            )

    xm_neg_dir = REPO_ROOT / "backups" / "pad0_training_inbox" / "user_xiaomi15_val" / "non_boards"
    if xm_neg_dir.is_dir():
        for fp in sorted(xm_neg_dir.glob("*.webp"))[:8]:
            cases.append(
                {
                    "id": f"pad0_xm15_nonboard_{fp.stem}",
                    "tag": "xm15_non_board_neg",
                    "rows": 5,
                    "cols": 6,
                    "frame_a": str(fp),
                    "frame_b": str(fp),
                    "max_is_board_rate": 0.25,
                }
            )

    # 2) Pure real-gameplay 6x5 holdout boards & val negatives from `ml/datasets/pad0_v1/`
    pad0_dir = GAME_DATASET_DIRS["pad0"]
    cases.extend(
        _extract_pad_npz_golden_cases(
            pad0_dir / "boards_6x5_val_real.npz",
            "pad0_real_val",
            rows=5,
            cols=6,
            max_pos=24,
            max_neg=0,
            elem_names=PAD0_ELEMENT_NAMES,
            flag_names=PAD0_FLAG_NAMES,
            sl_ib=PAD0_SLICE_IS_BOARD,
            sl_el=PAD0_SLICE_ELEMENT,
            sl_fl=PAD0_SLICE_FLAGS,
            min_elem_acc=0.90,
        )
    )
    cases.extend(
        _extract_pad_npz_golden_cases(
            pad0_dir / "boards_6x5_val.npz",
            "pad0_val_neg",
            rows=5,
            cols=6,
            max_pos=0,
            max_neg=12,
            elem_names=PAD0_ELEMENT_NAMES,
            flag_names=PAD0_FLAG_NAMES,
            sl_ib=PAD0_SLICE_IS_BOARD,
            sl_el=PAD0_SLICE_ELEMENT,
            sl_fl=PAD0_SLICE_FLAGS,
        )
    )
    cases = _filter_clean_auto_cases("pad0_board_v1", suite_dir, cases, ("pad0_real_val_", "pad0_val_neg_"))

    models = manifest.setdefault("models", {})
    # Replace previously seeded auto-sampled entries cleanly while keeping custom user entries
    existing_custom = [c for c in models.get("pad0_board_v1", []) if not c["id"].startswith(("pad0_real_val_", "pad0_val_neg_"))]
    models["pad0_board_v1"] = _merge_cases(existing_custom, cases)
    mp = _save_manifest(suite_dir, manifest)
    return {"game": "pad0", "manifest": str(mp), "counts": {k: len(v) for k, v in models.items()}}


def build_pad_classic_golden_suite() -> dict[str, Any]:
    suite_dir = GOLDEN_ROOT_DIR / "pad_classic"
    manifest = _load_or_init_manifest(suite_dir, "pad_classic")
    cases: list[dict[str, Any]] = []

    # 1) Real Xiaomi 15 Classic P&D boards (`xiaomi15_real_boards/`)
    xm_dir = REPO_ROOT / "backups" / "pad_classic_training_inbox" / "xiaomi15_real_boards"
    if xm_dir.is_dir():
        for fa in sorted(xm_dir.glob("*_a.webp")):
            stem = fa.name[:-7]
            fb = xm_dir / f"{stem}_b.webp"
            if not fb.is_file():
                continue
            entry: dict[str, Any] = {
                "id": f"pad_classic_xm15_{stem}",
                "tag": "xm15_real_board",
                "rows": 5,
                "cols": 6,
                "frame_a": str(fa),
                "frame_b": str(fb),
                "min_is_board_rate": 0.96,
            }
            if "edam" in stem:
                entry["required_flags"] = {"COMBO_DROP": 2}
            elif "lock" in stem:
                entry["required_flags"] = {"LOCKED": 10}
            cases.append(entry)

    # 2) Pure real-gameplay multi-grid holdout boards (`6x5`, `7x6`, `5x4`) + val negatives
    pc_dir = GAME_DATASET_DIRS["pad_classic"]
    for npz_name, rows, cols, max_pos, min_acc in [
        ("boards_6x5_val_real.npz", 5, 6, 16, 0.90),
        ("boards_7x6_real.npz", 6, 7, 14, 0.90),
        ("boards_5x4_real.npz", 4, 5, 12, 0.88),
    ]:
        cases.extend(
            _extract_pad_npz_golden_cases(
                pc_dir / npz_name,
                "pad_classic_real",
                rows=rows,
                cols=cols,
                max_pos=max_pos,
                max_neg=0,
                elem_names=PAD_CLASSIC_ELEMENT_NAMES,
                flag_names=PAD_CLASSIC_FLAG_NAMES,
                sl_ib=PAD_CLASSIC_SLICE_IS_BOARD,
                sl_el=PAD_CLASSIC_SLICE_ELEMENT,
                sl_fl=PAD_CLASSIC_SLICE_FLAGS,
                min_elem_acc=min_acc,
            )
        )
    cases.extend(
        _extract_pad_npz_golden_cases(
            pc_dir / "boards_6x5_val.npz",
            "pad_classic_val_neg",
            rows=5,
            cols=6,
            max_pos=0,
            max_neg=12,
            elem_names=PAD_CLASSIC_ELEMENT_NAMES,
            flag_names=PAD_CLASSIC_FLAG_NAMES,
            sl_ib=PAD_CLASSIC_SLICE_IS_BOARD,
            sl_el=PAD_CLASSIC_SLICE_ELEMENT,
            sl_fl=PAD_CLASSIC_SLICE_FLAGS,
        )
    )
    cases = _filter_clean_auto_cases("pad_classic_board_v1", suite_dir, cases, ("pad_classic_real_", "pad_classic_val_neg_"))

    models = manifest.setdefault("models", {})
    existing_custom = [c for c in models.get("pad_classic_board_v1", []) if not c["id"].startswith(("pad_classic_real_", "pad_classic_val_neg_"))]
    models["pad_classic_board_v1"] = _merge_cases(existing_custom, cases)
    mp = _save_manifest(suite_dir, manifest)
    return {"game": "pad_classic", "manifest": str(mp), "counts": {k: len(v) for k, v in models.items()}}


def main() -> int:
    ap = argparse.ArgumentParser(description="Build 3-game isolated Golden Real-Device Regression Suites")
    ap.add_argument("--game", choices=["all", "tos", "pad0", "pad_classic"], default="all")
    args = ap.parse_args()

    supp_dirs = ensure_three_game_supplement_dirs()
    print("[Supplements] Isolated cumulative directories ready:", json.dumps(supp_dirs, ensure_ascii=False))

    reports = []
    if args.game in ("all", "tos"):
        reports.append(build_tos_golden_suite())
    if args.game in ("all", "pad0"):
        reports.append(build_pad0_golden_suite())
    if args.game in ("all", "pad_classic"):
        reports.append(build_pad_classic_golden_suite())

    print("[Golden Suites Built]")
    for r in reports:
        print(f"  {r['game']:11s} -> {r['manifest']} | {r['counts']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
