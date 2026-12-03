import tempfile
import unittest
from pathlib import Path

import numpy as np
import torch

from ml.export_onnx import export_pad_classic_board_to_onnx
from ml.pad_classic_board_arch import PadClassicBoardNetV1
from ml.pad_classic_schema import (
    PAD_CLASSIC_ELEMENT_NAMES,
    PAD_CLASSIC_FLAG_NAMES,
    PAD_CLASSIC_OUTPUT_DIM,
    PAD_CLASSIC_SLICE_ELEMENT,
    PAD_CLASSIC_SLICE_FLAGS,
)
from ml.tools.download_pad_classic_corpus import (
    CURATED_PAD_CLASSIC_VIDEOS,
    is_authentic_pad_classic_title,
)


class TestPadClassicMlPipeline(unittest.TestCase):
    def test_schema_dimensions_and_flags(self) -> None:
        self.assertEqual(PAD_CLASSIC_OUTPUT_DIM, 25)
        self.assertEqual(len(PAD_CLASSIC_ELEMENT_NAMES), 12)
        self.assertEqual(len(PAD_CLASSIC_FLAG_NAMES), 12)
        for required in ("SUPER_BLIND", "NAIL", "COMBO_DROP", "UNMATCHABLE", "THORN", "MINUS", "ROULETTE"):
            self.assertIn(required, PAD_CLASSIC_FLAG_NAMES)

    def test_strict_title_filter_blocks_pad0_and_tos(self) -> None:
        self.assertTrue(is_authentic_pad_classic_title("【パズドラ】新凶兆チャレンジ攻略"))
        self.assertTrue(is_authentic_pad_classic_title("Puzzle & Dragons UN5 clear"))
        self.assertFalse(is_authentic_pad_classic_title("【パズドラゼロ】EX7 攻略"))
        self.assertFalse(is_authentic_pad_classic_title("Puzzle & Dragons 0 gameplay"))
        self.assertFalse(is_authentic_pad_classic_title("神魔之塔 夢魘級攻略"))
        self.assertGreaterEqual(len(CURATED_PAD_CLASSIC_VIDEOS), 20)

    def test_dynamic_multigrid_forward_and_onnx_parity(self) -> None:
        model = PadClassicBoardNetV1(embed_dim=96, n_heads=4, n_layers=2).eval()
        for rows, cols in [(4, 5), (5, 6), (6, 7)]:
            x = torch.rand(1, 6, rows * 64, cols * 64, dtype=torch.float32)
            with torch.no_grad():
                out = model(x)
            self.assertEqual(tuple(out.shape), (1, rows * cols, PAD_CLASSIC_OUTPUT_DIM))
            elem_sums = out[0, :, PAD_CLASSIC_SLICE_ELEMENT[0] : PAD_CLASSIC_SLICE_ELEMENT[1]].sum(dim=-1)
            self.assertTrue(torch.allclose(elem_sums, torch.ones_like(elem_sums), atol=1e-4))
            fl = out[0, :, PAD_CLASSIC_SLICE_FLAGS[0] : PAD_CLASSIC_SLICE_FLAGS[1]]
            self.assertTrue(bool(((fl >= 0.0) & (fl <= 1.0)).all()))

        with tempfile.TemporaryDirectory() as tmp:
            onnx_path = Path(tmp) / "pad_classic_test.onnx"
            diff = export_pad_classic_board_to_onnx(model, onnx_path)
            self.assertLess(diff, 1e-4)
            self.assertTrue(onnx_path.is_file())


if __name__ == "__main__":
    unittest.main()
