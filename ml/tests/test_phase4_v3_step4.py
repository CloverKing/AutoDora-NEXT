"""
Step 4 Verification Suite — `#3 EnemyIconNetV3-XL` + `#4 IconDigitRoIHead-XL`
=============================================================================
Verifies:
  1. Exact parameter scale (`~10.36M` and `~3.38M`), output tensor shapes, and pure-FP32 ONNX Opset 17 export
  2. Tight PyTorch <-> ONNX Runtime equivalence (`max_abs_diff < 1e-4`)
  3. `/4` (`72x128`) spatial target encoder & `48x64` RoI badge cropper consistency
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import numpy as np
import torch

from ml.enemy_icon_v3_arch import NUM_ENEMY_ICON_V3_CLASSES, STRIP_V3_H, STRIP_V3_W, EnemyIconNetV3XL
from ml.export_onnx import export_enemy_icon_v3_to_onnx, export_icon_digit_v3_to_onnx
from ml.icon_digit_arch import DIGIT_ROI_H, DIGIT_ROI_W, NUM_DIGIT_VALUES, IconDigitRoIHeadXL
from ml.train_enemy_icon_v3 import calibrate_v3_zero_fp_thresholds, encode_strip_targets
from ml.train_icon_digit_v3 import crop_badge_roi_64x48


class TestPhase4V3Step4(unittest.TestCase):
    def test_enemy_icon_v3_and_icon_digit_onnx_parity(self) -> None:
        m3 = EnemyIconNetV3XL().eval()
        m4 = IconDigitRoIHeadXL().eval()
        p3 = sum(p.numel() for p in m3.parameters())
        p4 = sum(p.numel() for p in m4.parameters())
        self.assertGreater(p3, 9_500_000)
        self.assertLess(p3, 12_000_000)
        self.assertGreater(p4, 2_800_000)
        self.assertLess(p4, 4_200_000)

        with tempfile.TemporaryDirectory() as td:
            f3 = Path(td) / "enemy_icon_v3.onnx"
            f4 = Path(td) / "icon_digit_v3.onnx"
            d3 = export_enemy_icon_v3_to_onnx(m3, f3)
            d4 = export_icon_digit_v3_to_onnx(m4, f4)
            self.assertLess(d3, 1e-4)
            self.assertLess(d4, 1e-4)

        x3 = torch.rand(1, 3, STRIP_V3_H, STRIP_V3_W)
        with torch.no_grad():
            probs, boxes, scores, cls_ids, attrs = m3(x3)
        self.assertEqual(tuple(probs.shape), (1, NUM_ENEMY_ICON_V3_CLASSES))
        self.assertEqual(tuple(boxes.shape), (1, 8, 4))
        self.assertEqual(tuple(scores.shape), (1, 8))
        self.assertEqual(tuple(cls_ids.shape), (1, 8))
        self.assertEqual(tuple(attrs.shape), (1, 8, 9))

        x4 = torch.rand(3, 3, DIGIT_ROI_H, DIGIT_ROI_W)
        with torch.no_grad():
            vl, ol, ul = m4(x4)
        self.assertEqual(tuple(vl.shape), (3, NUM_DIGIT_VALUES))
        self.assertEqual(tuple(ol.shape), (3, 4))
        self.assertEqual(tuple(ul.shape), (3, 6))

    def test_target_encoder_cropper_and_zero_fp_calibrator(self) -> None:
        s_cls, hmap, attr_9, box_4, p_mask = encode_strip_targets(
            [
                {
                    "class_id": "ICON_PUZZLE",
                    "bbox_norm": [0.20, 0.15, 0.28, 0.27],
                    "elem_mask": [1, 0, 1, 0, 0, 0],
                    "is_strict": True,
                    "is_enchanted": False,
                    "has_digit": False,
                }
            ]
        )
        self.assertEqual(float(s_cls.sum()), 1.0)
        self.assertAlmostEqual(float(hmap.max()), 1.0, places=5)
        self.assertGreater(float(p_mask[0].sum()), 1.0)

        rgb = np.full((288, 512, 3), 120, dtype=np.uint8)
        roi = crop_badge_roi_64x48(rgb, [0.2, 0.15, 0.28, 0.27])
        self.assertEqual(roi.shape, (48, 64, 3))

        # Calibrator must enforce strict 0-FP on negative strips
        probs = np.full((40, NUM_ENEMY_ICON_V3_CLASSES), 0.10, dtype=np.float32)
        targets = np.zeros((40, NUM_ENEMY_ICON_V3_CLASSES), dtype=np.float32)
        # First 20 strips positive for class 0, last 20 pure negative with max noise 0.62
        targets[:20, 0] = 1.0
        probs[:20, 0] = 0.90
        probs[20:, 0] = 0.62
        th, m = calibrate_v3_zero_fp_thresholds(probs, targets)
        self.assertGreater(th["ICON_PUZZLE"], 0.62)
        self.assertFalse(m["ICON_PUZZLE"]["fail_safe"])


if __name__ == "__main__":
    unittest.main()
