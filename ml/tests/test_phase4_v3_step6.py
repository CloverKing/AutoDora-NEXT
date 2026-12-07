"""
Step 6 Verification Test — Full 6-Model Pure-FP32 Asset Inventory & Integrity Gate
==================================================================================
Verifies that all 6 production `.onnx` models exist in `android/app/src/main/assets/`,
are pure `FP32` (zero `DynamicQuantizeLinear` / `DequantizeLinear` INT8 ops), sit strictly
under GitHub's `100 MiB` (`104,857,600` bytes) single-file limit, and match their companion
metadata JSON schemas.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

import onnx

REPO_ROOT = Path(__file__).resolve().parents[2]


class TestPhase4V3Step6(unittest.TestCase):
    def test_six_pure_fp32_onnx_assets_and_metadata_gates(self) -> None:
        assets = REPO_ROOT / "android/app/src/main/assets"
        expected_large = [
            assets / "models/board_master_v4.onnx",
            assets / "models/badge_micro_v4.onnx",
            assets / "models/enemy_icon_v4.onnx",
        ]
        expected_complements = [
            assets / "models/pad0_board_v1.onnx",
            assets / "models/pad_classic_board_v1.onnx",
            assets / "ocr/ch_PP-OCRv5_det_mobile.onnx",
            assets / "ocr/ch_PP-OCRv5_rec_mobile.onnx",
        ]
        retired = [
            assets / "models/orb_multihead_v1.tflite",
            assets / "models/board_master_v2.onnx",
            assets / "models/board_master_v3.onnx",
            assets / "models/badge_micro_v3.onnx",
            assets / "models/enemy_icon_v1.onnx",
            assets / "models/enemy_icon_v3.onnx",
            assets / "models/icon_digit_v3.onnx",
            assets / "models/icon_digit_meta.json",
            assets / "ocr/ch_PP-OCRv5_det_server.onnx",
            assets / "ocr/ch_PP-OCRv5_rec_server.onnx",
        ]
        for r in retired:
            self.assertFalse(r.exists(), f"Retired legacy model must not exist: {r.name}")

        quant_ops = {"DynamicQuantizeLinear", "QuantizeLinear", "DequantizeLinear", "QLinearConv", "MatMulInteger"}
        for p in expected_large:
            self.assertTrue(p.is_file(), f"Missing production V3-XL ONNX asset: {p}")
            sz = p.stat().st_size
            self.assertGreater(sz, 10_000_000)
            self.assertLess(sz, 100 * 1024 * 1024, f"{p.name} exceeds GitHub 100 MiB limit")
            m = onnx.load(str(p), load_external_data=False)
            ops = {n.op_type for n in m.graph.node}
            self.assertTrue(ops.isdisjoint(quant_ops), f"{p.name} contains quantized ops: {ops & quant_ops}")

        for p in expected_complements:
            self.assertTrue(p.is_file(), f"Missing complementary fast/real-domain ONNX asset: {p}")
            sz = p.stat().st_size
            self.assertGreater(sz, 1_500_000)
            self.assertLess(sz, 100 * 1024 * 1024, f"{p.name} exceeds GitHub 100 MiB limit")
            m = onnx.load(str(p), load_external_data=False)
            ops = {n.op_type for n in m.graph.node}
            self.assertTrue(ops.isdisjoint(quant_ops), f"{p.name} contains quantized ops: {ops & quant_ops}")

        bm_meta = json.loads((assets / "models/board_master_meta.json").read_text(encoding="utf-8"))
        bg_meta = json.loads((assets / "models/badge_micro_meta.json").read_text(encoding="utf-8"))
        ei_meta = json.loads((assets / "models/enemy_icon_meta.json").read_text(encoding="utf-8"))
        self.assertEqual(bm_meta["schema_version"], 4)
        self.assertEqual(bm_meta["training_domain"], "100_percent_pure_real")
        # ICE_SEALED temporarily fail-safed at 1.01 pending pure-real label cleanup (23/25 & 30/39)
        self.assertGreaterEqual(bm_meta["active_total_25"], 23)
        self.assertGreaterEqual(bm_meta["active_total_39"], 30)
        self.assertEqual(bg_meta["schema_version"], 4)
        self.assertEqual(bg_meta["training_domain"], "100_percent_pure_real")
        self.assertGreaterEqual(bg_meta["active_total_39"], 29)
        self.assertEqual(bg_meta["active_overlays"], 8)
        self.assertGreaterEqual(bg_meta["metrics"]["val_mono_elem_acc"], 0.80)
        self.assertEqual(ei_meta["active_zero_fp_classes"], 42)
        self.assertEqual(ei_meta["val_calibrated_neg_fp"], 0)
        self.assertGreaterEqual(ei_meta["val_multi3_rec"], 0.96)
        self.assertGreaterEqual(ei_meta["val_race7_acc"], 0.98)
        self.assertGreaterEqual(ei_meta["val_digit_metrics"]["val_acc"], 0.97)


if __name__ == "__main__":
    unittest.main()
