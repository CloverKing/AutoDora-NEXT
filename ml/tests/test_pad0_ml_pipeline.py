"""Unit tests for the dedicated Puzzle & Dragons 0 ONNX vision pipeline (Pad0BoardNetV1)."""

from __future__ import annotations

import random
import tempfile
import unittest
from pathlib import Path

import numpy as np
import torch

from ml.export_onnx import export_pad0_board_to_onnx
from ml.pad0_board_arch import Pad0BoardNetV1
from ml.pad0_schema import (
    PAD0_ELEMENT_NAMES,
    PAD0_FLAG_NAMES,
    PAD0_OUTPUT_DIM,
    PAD0_SLICE_ELEMENT,
    PAD0_SLICE_FLAGS,
    PAD0_SLICE_IS_BOARD,
)
from ml.tools.build_pad0_dataset import (
    prelabel_real_pad0_board,
    score_6x5_orb_alignment,
    synthesize_gimmick_board_variant,
)
from ml.train_pad0_board import make_dynamic_grid_batch


class TestPad0MlPipeline(unittest.TestCase):
    def test_schema_and_dynamic_onnx_parity_all_grid_sizes(self) -> None:
        self.assertEqual(PAD0_OUTPUT_DIM, 21)
        self.assertEqual(len(PAD0_ELEMENT_NAMES), 12)
        self.assertEqual(len(PAD0_FLAG_NAMES), 8)
        self.assertEqual(PAD0_SLICE_IS_BOARD, (0, 1))
        self.assertEqual(PAD0_SLICE_ELEMENT, (1, 13))
        self.assertEqual(PAD0_SLICE_FLAGS, (13, 21))

        model = Pad0BoardNetV1(embed_dim=96, n_heads=4, n_layers=1)
        with tempfile.TemporaryDirectory() as td:
            out_path = Path(td) / "pad0_test.onnx"
            diff = export_pad0_board_to_onnx(model, out_path)
            self.assertLess(diff, 1e-4)
            self.assertTrue(out_path.is_file())

    def test_dynamic_grid_batch_shapes(self) -> None:
        dual = torch.rand(2, 6, 5 * 64, 6 * 64)
        tgt = torch.zeros(2, 30, PAD0_OUTPUT_DIM)
        msk = torch.ones(2, 30, PAD0_OUTPUT_DIM)

        d54, t54, m54 = make_dynamic_grid_batch(dual, tgt, msk, 4, 5, rng=random.Random(1))
        self.assertEqual(tuple(d54.shape), (2, 6, 4 * 64, 5 * 64))
        self.assertEqual(tuple(t54.shape), (2, 20, PAD0_OUTPUT_DIM))
        self.assertEqual(tuple(m54.shape), (2, 20, PAD0_OUTPUT_DIM))

        d76, t76, m76 = make_dynamic_grid_batch(dual, tgt, msk, 6, 7, rng=random.Random(2))
        self.assertEqual(tuple(d76.shape), (2, 6, 6 * 64, 7 * 64))
        self.assertEqual(tuple(t76.shape), (2, 42, PAD0_OUTPUT_DIM))
        self.assertEqual(tuple(m76.shape), (2, 42, PAD0_OUTPUT_DIM))

    def test_prelabeler_and_gimmick_compositor_synthetic_board(self) -> None:
        # Build a clean 384x320 board with 6 vivid P&D 0 basic orbs on neutral grey checkerboard
        palette = [
            (235, 70, 55),   # FIRE
            (65, 165, 240),  # WATER
            (70, 195, 95),   # WOOD
            (240, 220, 75),  # LIGHT
            (165, 65, 215),  # DARK
            (235, 95, 165),  # HEART
        ]
        board = np.full((320, 384, 3), 85, dtype=np.uint8)
        yy, xx = np.ogrid[:64, :64]
        orb_m = (yy - 31.5) ** 2 + (xx - 31.5) ** 2 <= 25.0 ** 2
        for r in range(5):
            for c in range(6):
                col = palette[(r * 6 + c) % 6]
                cell = board[r * 64 : (r + 1) * 64, c * 64 : (c + 1) * 64]
                cell[orb_m] = col

        align_sc = score_6x5_orb_alignment(board)
        self.assertGreater(align_sc, 0.70)

        t, m, st = prelabel_real_pad0_board(board, board)
        self.assertEqual(st["valid_cells"], 30)
        self.assertEqual(int(t[0, PAD0_SLICE_ELEMENT[0] : PAD0_SLICE_ELEMENT[1]].argmax()), 1)  # FIRE
        self.assertEqual(int(t[1, PAD0_SLICE_ELEMENT[0] : PAD0_SLICE_ELEMENT[1]].argmax()), 0)  # WATER
        self.assertEqual(int(t[4, PAD0_SLICE_ELEMENT[0] : PAD0_SLICE_ELEMENT[1]].argmax()), 4)  # DARK
        self.assertEqual(int(t[5, PAD0_SLICE_ELEMENT[0] : PAD0_SLICE_ELEMENT[1]].argmax()), 5)  # HEART

        sa, sb, st_t, st_m = synthesize_gimmick_board_variant(board, board, t, m, random.Random(123))
        self.assertEqual(sa.shape, (320, 384, 3))
        self.assertEqual(sb.shape, (320, 384, 3))
        self.assertEqual(st_t.shape, (30, PAD0_OUTPUT_DIM))
        self.assertFalse(np.isnan(st_t).any())
        self.assertTrue((st_m[:, 0] > 0.5).all())


if __name__ == "__main__":
    unittest.main()
