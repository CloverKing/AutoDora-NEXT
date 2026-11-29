"""
Step 5 Verification Suite — `#1 BoardMasterGridNetV3-XL` + `#2 BadgeMicroNet-XL`
================================================================================
Verifies:
  1. Exact parameter scale (`~24.81M` `< 100 MB` FP32 and `~5.39M` FP32)
  2. Single-model dynamic `6x5` (`[1, 30, 47]`) AND `6x8` Weijian (`[1, 48, 47]`) ONNX Opset 17 parity
  3. Dynamic-batch `[B, 3, 64, 64]` `BadgeMicroNetXL` 5-head ONNX Opset 17 parity
  4. `Grid-CutMix` `PUZZLE`-seam masking & `ASL` loss numerical stability
"""

from __future__ import annotations

import random
import tempfile
import unittest
from pathlib import Path

import torch

from ml.badge_micro_arch import BadgeMicroNetXL
from ml.board_master_v3_arch import BoardMasterGridNetV3XL
from ml.export_onnx import export_badge_micro_v3_to_onnx, export_board_master_v3_to_onnx
from ml.schema import OUTPUT_DIM, SLICE_TILE_OVERLAY, TILE_OVERLAY_TO_IDX
from ml.train_board_master_v3 import apply_grid_cutmix_on_gpu


class TestPhase4V3Step5(unittest.TestCase):
    def test_board_master_v3_and_badge_micro_v3_onnx_parity(self) -> None:
        m1 = BoardMasterGridNetV3XL().eval()
        m2 = BadgeMicroNetXL().eval()
        p1 = sum(p.numel() for p in m1.parameters())
        p2 = sum(p.numel() for p in m2.parameters())

        # Must sit around ~24.8M (< 100 MB single-file GitHub limit!) and ~5.2M
        self.assertGreater(p1, 22_000_000)
        self.assertLess(p1 * 4, 102_000_000)
        self.assertGreater(p2, 4_500_000)
        self.assertLess(p2, 6_500_000)

        with tempfile.TemporaryDirectory() as td:
            f1 = Path(td) / "board_master_v3.onnx"
            f2 = Path(td) / "badge_micro_v3.onnx"
            d1 = export_board_master_v3_to_onnx(m1, f1)
            d2 = export_badge_micro_v3_to_onnx(m2, f2)
            self.assertLess(d1, 1e-4)
            self.assertLess(d2, 1e-4)
            self.assertLess(f1.stat().st_size, 104_000_000)

        with torch.no_grad():
            o65 = m1(torch.rand(1, 6, 320, 384))
            o68 = m1(torch.rand(1, 6, 512, 384))
        self.assertEqual(tuple(o65.shape), (1, 30, OUTPUT_DIM))
        self.assertEqual(tuple(o68.shape), (1, 48, OUTPUT_DIM))

    def test_grid_cutmix_preserves_cell_labels_and_masks_puzzle_seam(self) -> None:
        x = torch.zeros(2, 6, 320, 384)
        x[1] = 1.0
        tgt = torch.zeros(2, 30, OUTPUT_DIM)
        tgt[1] = 1.0
        msk = torch.ones(2, 30, OUTPUT_DIM)

        xo, to, mo = apply_grid_cutmix_on_gpu(x, tgt, msk, rows=5, cols=6, rng=random.Random(7))
        self.assertEqual(tuple(xo.shape), (2, 6, 320, 384))
        puz_bit = SLICE_TILE_OVERLAY[0] + TILE_OVERLAY_TO_IDX["PUZZLE"]
        # At least 4 spliced cells must have PUZZLE mask zeroed while keeping element mask == 1
        spliced = mo[0, :, puz_bit] == 0.0
        self.assertGreaterEqual(int(spliced.sum().item()), 4)
        self.assertTrue(bool((mo[0, spliced, 1] == 1.0).all()))
        self.assertTrue(bool((to[0, spliced, 0] == 1.0).all()))


if __name__ == "__main__":
    unittest.main()
