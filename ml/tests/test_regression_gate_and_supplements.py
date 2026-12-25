"""
Unit Tests for 3-Game Isolated Anti-Regression Infrastructure
=============================================================
Verifies:
  1. Cumulative supplement loader across all 3 games (`tos`, `pad0`, `pad_classic`),
     legacy-pack deduplication, and strict `<= 15%` combined effective weight cap.
  2. Metadata delta regression budgets across all 5 trainable ONNX models.
  3. End-to-end A/B promotion gate blocking regressions (leaving production `.onnx`
     100% untouched) and atomically promoting + archiving backups on passing candidates.
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import torch

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from ml.enemy_icon_v4_arch import RETIRED_ENEMY_ICON_V4_CLASSES  # noqa: E402
from ml.export_onnx import export_pad0_board_to_onnx  # noqa: E402
from ml.pad0_board_arch import Pad0BoardNetV1  # noqa: E402
from ml.regression_gate import (  # noqa: E402
    RegressionGateError,
    compare_golden_ab,
    compare_validation_metadata,
    evaluate_and_promote_candidate,
)
from ml.tools.v3_annotator.exporter import assign_stratified_video_splits  # noqa: E402
from ml.tools.v3_annotator.schema_v3 import ENEMY_ICON_V4_CLASSES  # noqa: E402
from ml.supplement_loader import (  # noqa: E402
    cap_supplement_weights,
    discover_supplement_pack_dirs,
    load_cumulative_badge_micro_supplements,
    load_cumulative_enemy_icon_supplements,
    load_cumulative_pad_board_supplements,
    load_cumulative_tos_board_supplements,
)


class TestRegressionGateAndSupplements(unittest.TestCase):
    def test_weight_cap_strictly_enforces_15_percent_ceiling(self) -> None:
        base_w = np.ones((100,), dtype=np.float32)  # sum = 100
        # Raw supplement sum = 200 -> 66.7% share -> MUST be capped to 15.0%
        supp_w = np.array([10.0] * 10 + [5.0] * 20, dtype=np.float32)
        res = cap_supplement_weights(base_w, supp_w, max_share=0.15)
        self.assertTrue(res.was_capped)
        self.assertAlmostEqual(res.capped_share, 0.15, places=4)
        # Relative ratio between pack A (10.0) and pack B (5.0) must stay exactly 2:1!
        self.assertAlmostEqual(float(res.weights[0] / res.weights[-1]), 2.0, places=4)

        # Small supplement (sum = 5 -> 4.76%) -> MUST NOT be altered
        small_w = np.ones((5,), dtype=np.float32)
        res_small = cap_supplement_weights(base_w, small_w, max_share=0.15)
        self.assertFalse(res_small.was_capped)
        self.assertAlmostEqual(res_small.scale_factor, 1.0, places=6)

    def test_cumulative_loaders_all_three_games_and_legacy_dedup(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)

            # --- 1) TOS: legacy supplement_20261203 + migrated supplements/20261203 (dedup!) + supplements/20261210 ---
            tos_dir = root / "phase4_v3"
            for sub in ("supplement_20261203", "supplements/20261203", "supplements/20261210"):
                p = tos_dir / sub
                p.mkdir(parents=True, exist_ok=True)
                np.savez_compressed(
                    p / "boards_6x5_pack.npz",
                    frame_a=np.zeros((4, 320, 384, 3), dtype=np.uint8),
                    frame_b=np.zeros((4, 320, 384, 3), dtype=np.uint8),
                    targets=np.zeros((4, 30, 47), dtype=np.float32),
                    masks=np.ones((4, 30, 47), dtype=np.float32),
                )
                np.savez_compressed(
                    p / "badge_micro_pack_train.npz",
                    images=np.zeros((50, 64, 64, 3), dtype=np.uint8),
                    race_idx=np.zeros((50,), dtype=np.int64),
                    mark_idx=np.zeros((50,), dtype=np.int64),
                    traffic_idx=np.zeros((50,), dtype=np.int64),
                    mono_elem_idx=np.full((50,), -1, dtype=np.int64),
                    is_question=np.zeros((50,), dtype=np.float32),
                    is_blessed=np.zeros((50,), dtype=np.float32),
                    is_music=np.zeros((50,), dtype=np.float32),
                )
                ei = p / "enemy_icon_pack"
                ei.mkdir(parents=True, exist_ok=True)
                (ei / "strips_pack.json").write_text(
                    json.dumps([{"split": "train", "media_path": "dummy.webp", "boxes": [], "is_clean_negative": True}] * 10),
                    encoding="utf-8",
                )

            # Dedup MUST keep only 2 packs (20261203 + 20261210), never double-counting legacy!
            packs = discover_supplement_pack_dirs(tos_dir)
            self.assertEqual([p.name for p in packs], ["20261203", "20261210"])

            b_bundle, b_audit = load_cumulative_tos_board_supplements(
                tos_dir, base_weights=np.ones((20,), dtype=np.float32), default_extra_weight=10.0, max_share=0.15
            )
            self.assertIsNotNone(b_bundle)
            self.assertEqual(b_audit["total_supp_samples"], 8)  # 4 + 4 (deduped!)
            self.assertTrue(b_audit["cap_info"]["was_capped"])
            self.assertLessEqual(b_audit["cap_info"]["capped_share"], 0.1501)

            m_bundle, m_audit = load_cumulative_badge_micro_supplements(
                tos_dir, split="train", base_count=100, max_share=0.15
            )
            self.assertIsNotNone(m_bundle)
            self.assertEqual(m_audit["total_supp_samples"], 100)  # 50 + 50
            self.assertTrue(m_audit["cap_info"]["was_capped"])
            self.assertLessEqual(m_audit["cap_info"]["capped_share"], 0.1501)

            ei_tr, ei_va, _, ei_audit = load_cumulative_enemy_icon_supplements(
                tos_dir, base_train_count=200, max_share=0.15, max_repeat_per_strip=12
            )
            self.assertEqual(ei_audit["unique_train_strips"], 20)
            self.assertTrue(ei_audit["was_capped"])
            self.assertLessEqual(ei_audit["effective_share"], 0.1501)
            self.assertEqual(len(ei_va), 20)
            self.assertGreater(len(ei_tr), 0)

            # --- 2) P&D 0 & Classic P&D isolated cumulative board packs ---
            for gname, odim in (("pad0_v1", 21), ("pad_classic_v1", 25)):
                gdir = root / gname
                for pid in ("20261203", "20261210"):
                    sp = gdir / "supplements" / pid
                    sp.mkdir(parents=True, exist_ok=True)
                    np.savez_compressed(
                        sp / "boards_6x5_fix.npz",
                        images_a=np.zeros((5, 320, 384, 3), dtype=np.uint8),
                        images_b=np.zeros((5, 320, 384, 3), dtype=np.uint8),
                        targets=np.zeros((5, 30, odim), dtype=np.float32),
                        masks=np.ones((5, 30, odim), dtype=np.float32),
                        weights=np.full((5,), 5.0, dtype=np.float32),
                    )
                pb, pa = load_cumulative_pad_board_supplements(
                    gdir, base_weights=np.ones((50,), dtype=np.float32), max_share=0.15
                )
                self.assertIsNotNone(pb)
                self.assertEqual(pa["total_supp_samples"], 10)
                self.assertTrue(pa["cap_info"]["was_capped"])
                self.assertLessEqual(pa["cap_info"]["capped_share"], 0.1501)

    def test_metadata_delta_and_golden_ab_block_regressions_across_all_models(self) -> None:
        # 1) EnemyIcon: dropping active classes 42->41 or neg_fp 0->1 MUST FAIL
        ei_base = {"active_zero_fp_classes": 42, "val_calibrated_neg_fp": 0, "val_macro_f1_at_0_50": 0.96}
        ei_bad = {"active_zero_fp_classes": 41, "val_calibrated_neg_fp": 1, "val_macro_f1_at_0_50": 0.96}
        res = compare_validation_metadata("tos_enemy_icon_v3", ei_base, ei_bad)
        self.assertFalse(res["passed"])
        self.assertEqual(len(res["violations"]), 2)

        # 2) PadClassic: dropping 7x6 real multigrid accuracy > 0.8% MUST FAIL
        pc_base = {
            "val_metrics": {"is_board_acc": 0.983, "element_acc": 0.971, "basic6_acc": 0.983, "flag_macro_f1": 0.937},
            "real_val_metrics": {"basic6_acc": 0.984},
            "real_multigrid_eval": {"7x6": {"basic6_acc": 0.979}, "5x4": {"basic6_acc": 0.960}},
        }
        pc_bad = json.loads(json.dumps(pc_base))
        pc_bad["real_multigrid_eval"]["7x6"]["basic6_acc"] = 0.960
        res_pc = compare_validation_metadata("pad_classic_board_v1", pc_base, pc_bad)
        self.assertFalse(res_pc["passed"])
        self.assertTrue(any("real_7x6_basic6_acc" in v for v in res_pc["violations"]))

        # 3) Golden A/B comparison: PASS->FAIL or FP increase MUST FAIL
        base_g = {
            "total_cases": 2,
            "passed_cases": 2,
            "cases": [
                {"id": "c1", "passed": True, "failures": [], "element_acc": 1.0, "element_mismatches": 0, "fp_total": 0},
                {"id": "c2", "passed": True, "failures": [], "element_acc": 0.9667, "element_mismatches": 1, "fp_total": 0},
            ],
        }
        cand_g = {
            "total_cases": 2,
            "passed_cases": 2,
            "cases": [
                {"id": "c1", "passed": True, "failures": [], "element_acc": 0.9667, "element_mismatches": 1, "fp_total": 0},
                {"id": "c2", "passed": True, "failures": [], "element_acc": 0.9667, "element_mismatches": 1, "fp_total": 1},
            ],
        }
        ab = compare_golden_ab(base_g, cand_g)
        self.assertFalse(ab["passed"])
        self.assertEqual(len(ab["regressions"]), 2)

    def test_end_to_end_promotion_blocks_regression_and_preserves_production(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            prod_onnx = root / "prod" / "pad0_board_v1.onnx"
            prod_meta = root / "prod" / "pad0_board_meta.json"
            cand_onnx = root / "run" / "candidate_pad0_board_v1.onnx"
            run_dir = root / "run"
            suite_dir = root / "golden_pad0"

            torch.manual_seed(0)
            m = Pad0BoardNetV1().eval()
            export_pad0_board_to_onnx(m, prod_onnx)
            export_pad0_board_to_onnx(m, cand_onnx)
            orig_bytes = prod_onnx.read_bytes()

            good_meta = {
                "is_board_threshold": 0.50,
                "flag_thresholds": {k: 0.72 for k in ("ENHANCED", "MINUS", "LOCKED", "BLIND", "THORN", "CLOUD", "TAPE", "ROULETTE")},
                "val_metrics": {"is_board_acc": 0.97, "element_acc": 0.975, "basic6_acc": 0.978, "flag_macro_f1": 0.934},
                "real_val_metrics": {"basic6_acc": 0.974},
            }
            prod_meta.write_text(json.dumps(good_meta), encoding="utf-8")

            # Candidate regresses real_basic6_acc by -3% -> MUST block and keep production untouched!
            bad_meta = json.loads(json.dumps(good_meta))
            bad_meta["real_val_metrics"]["basic6_acc"] = 0.940
            with self.assertRaises(RegressionGateError):
                evaluate_and_promote_candidate(
                    model_key="pad0_board_v1",
                    candidate_onnx=cand_onnx,
                    candidate_meta=bad_meta,
                    prod_onnx=prod_onnx,
                    prod_meta=prod_meta,
                    run_dir=run_dir,
                    suite_dir=suite_dir,
                )
            self.assertEqual(prod_onnx.read_bytes(), orig_bytes)
            self.assertEqual(json.loads(prod_meta.read_text(encoding="utf-8"))["real_val_metrics"]["basic6_acc"], 0.974)

            # Candidate improves real_basic6_acc -> MUST promote and create backup!
            better_meta = json.loads(json.dumps(good_meta))
            better_meta["real_val_metrics"]["basic6_acc"] = 0.981
            rep = evaluate_and_promote_candidate(
                model_key="pad0_board_v1",
                candidate_onnx=cand_onnx,
                candidate_meta=better_meta,
                prod_onnx=prod_onnx,
                prod_meta=prod_meta,
                run_dir=run_dir,
                suite_dir=suite_dir,
            )
            self.assertTrue(rep["passed"])
            self.assertTrue(rep["promoted"])
            self.assertIsNotNone(rep["backup_dir"])
            self.assertTrue((Path(rep["backup_dir"]) / "pad0_board_v1.onnx").is_file())
            self.assertEqual(json.loads(prod_meta.read_text(encoding="utf-8"))["real_val_metrics"]["basic6_acc"], 0.981)

    def test_enemy_icon_v4_audited_abi_retirement_and_dual_track_digit_gate(self) -> None:
        legacy_classes = [c for c in ENEMY_ICON_V4_CLASSES if c != "ICON_VOID_MARK"]  # 42 legacy classes
        legacy_base = {
            "classes": legacy_classes,
            "active_zero_fp_classes": 42,
            "val_calibrated_neg_fp": 0,
            "val_digit_metrics": {"val_acc": 0.9804, "op_acc": 0.9858, "unit_acc": 0.9831},
            "val_race7_acc": 1.0,
        }
        cand_ok = {
            "classes": list(ENEMY_ICON_V4_CLASSES),  # 43 classes (36 active + 7 audited retired)
            "active_zero_fp_classes": 36,
            "active_bank_classes": 36,
            "retired_abi_classes": list(RETIRED_ENEMY_ICON_V4_CLASSES),
            "val_calibrated_neg_fp": 0,
            "val_digit_metrics": {"val_acc": 0.7500, "source": "verified_real", "count": 70},
            "val_digit_real_metrics": {"val_acc": 0.7500, "source": "verified_real", "count": 70},
            "val_digit_synth_metrics": {"val_acc": 0.9750, "source": "synthetic_benchmark", "count": 400},
            "val_race7_acc": 1.0,
        }
        res_ok = compare_validation_metadata("tos_enemy_icon_v4", legacy_base, cand_ok)
        self.assertTrue(res_ok["passed"], f"Expected PASS, got violations: {res_ok['violations']}")
        self.assertEqual(res_ok["deltas"]["active_zero_fp_classes"]["retired_abi_slots_exempted"], 7)

        # Dropping 1 active class (35/36) MUST still FAIL!
        cand_drop = json.loads(json.dumps(cand_ok))
        cand_drop["active_zero_fp_classes"] = 35
        res_drop = compare_validation_metadata("tos_enemy_icon_v4", legacy_base, cand_drop)
        self.assertFalse(res_drop["passed"])

        # Attempting to retire an unauthorized active class MUST FAIL!
        cand_unauth = json.loads(json.dumps(cand_ok))
        cand_unauth["retired_abi_classes"] = [*RETIRED_ENEMY_ICON_V4_CLASSES, "ICON_PUZZLE"]
        res_unauth = compare_validation_metadata("tos_enemy_icon_v4", legacy_base, cand_unauth)
        self.assertFalse(res_unauth["passed"])
        self.assertTrue(any("Unauthorized" in v for v in res_unauth["violations"]))

        # Real-digit bootstrap below 0.70 floor MUST FAIL!
        cand_low_real = json.loads(json.dumps(cand_ok))
        cand_low_real["val_digit_real_metrics"]["val_acc"] = 0.62
        res_low_real = compare_validation_metadata("tos_enemy_icon_v4", legacy_base, cand_low_real)
        self.assertFalse(res_low_real["passed"])

        # Synthetic digit benchmark regressing > 0.020 MUST FAIL!
        cand_low_synth = json.loads(json.dumps(cand_ok))
        cand_low_synth["val_digit_synth_metrics"]["val_acc"] = 0.950
        res_low_synth = compare_validation_metadata("tos_enemy_icon_v4", legacy_base, cand_low_synth)
        self.assertFalse(res_low_synth["passed"])

    def test_stratified_video_split_balances_rare_mechanics_with_zero_leakage(self) -> None:
        rows = []
        # 1 singleton video with ICE_SEALED -> MUST land in train (never train=0!)
        rows.append({
            "game": "tos", "kind": "BOARD_PAIR", "video_id": "v_singleton_ice", "cols": 6, "rows": 5,
            "annotation_json": json.dumps({"cols": 6, "rows": 5, "cells": [{"hazards": ["ICE_SEALED"], "overlays": [], "race": "NONE", "corner_mark": "NONE"}]}),
        })
        # 2 videos with WEATHERED -> MUST land 1 in train AND 1 in val!
        for i in range(2):
            rows.append({
                "game": "tos", "kind": "BOARD_PAIR", "video_id": f"v_weathered_{i}", "cols": 6, "rows": 5,
                "annotation_json": json.dumps({"cols": 6, "rows": 5, "cells": [{"hazards": ["WEATHERED"], "overlays": [], "race": "NONE", "corner_mark": "NONE"}]}),
            })
        # 3 videos with BLACK_WHITE -> MUST cover BOTH train and val!
        for i in range(3):
            rows.append({
                "game": "tos", "kind": "BOARD_PAIR", "video_id": f"v_bw_{i}", "cols": 6, "rows": 5,
                "annotation_json": json.dumps({"cols": 6, "rows": 5, "cells": [{"hazards": ["BLACK_WHITE"], "overlays": [], "race": "NONE", "corner_mark": "NONE"}]}),
            })
        # 2 videos with pure negative UPPER_STRIP -> MUST cover BOTH train and val!
        for i in range(2):
            rows.append({
                "game": "tos", "kind": "UPPER_STRIP", "video_id": f"v_pure_neg_{i}", "cols": 6, "rows": 5,
                "annotation_json": json.dumps({"boxes": [], "is_clean_negative": True}),
            })
        # Add 12 plain videos so overall ratio stays well-behaved
        for i in range(12):
            rows.append({
                "game": "tos", "kind": "BOARD_PAIR", "video_id": f"v_plain_{i:02d}", "cols": 6, "rows": 5,
                "annotation_json": json.dumps({"cols": 6, "rows": 5, "cells": [{"hazards": [], "overlays": [], "race": "NONE", "corner_mark": "NONE"}]}),
            })

        split_map, stats = assign_stratified_video_splits(rows, val_ratio=0.20)
        self.assertEqual(split_map[("tos", "v_singleton_ice")], "train")
        self.assertEqual({split_map[("tos", "v_weathered_0")], split_map[("tos", "v_weathered_1")]}, {"train", "val"})
        self.assertEqual({split_map[("tos", f"v_bw_{i}")] for i in range(3)}, {"train", "val"})
        self.assertEqual({split_map[("tos", "v_pure_neg_0")], split_map[("tos", "v_pure_neg_1")]}, {"train", "val"})
        self.assertEqual(stats["tos"]["multi_video_tags_both_splits"], stats["tos"]["multi_video_tags_total"])
        self.assertEqual(stats["tos"]["singleton_tags_in_train"], stats["tos"]["singleton_tags_total"])


if __name__ == "__main__":
    unittest.main()
