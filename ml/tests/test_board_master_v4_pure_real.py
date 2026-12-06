"""
Unit Tests for 100% Pure-Real 68-Dim + TeamBar `#1 BoardMasterV4`
=================================================================
Verifies:
  1. 68-dim schema layout (`[0..46]` legacy + `[47..60]` 14 extra states + `[61..67]` 7 corner marks)
  2. `BoardMasterV4` dynamic `6x5` & `6x8` + `team_bar (72x384)` forward & pure-FP32 ONNX parity `< 1e-4`
  3. LoRA injection across board & team-bar branches + exact zero-overhead `merge_and_unload`
  4. Masked partial supervision (`mask[:, :, 47:68] == 0` and `buoy_mask == 0` produce zero NaNs / clean loss)
  5. Strict zero-synthetic firewall (`is_pure_real_video_id` & `V4PureRealBoardDataset`)
  6. Portrait `#87` Member Starting Buoy physical CV detector & column-permutation augmentation consistency
"""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

import numpy as np
import onnx
import torch

from ml.board_master_v4_arch import BoardMasterV4
from ml.export_onnx import export_board_master_v4_to_onnx
from ml.lora import LoRAConv1x1, LoRALinear, inject_lora, merge_and_unload
from ml.schema import (
    CORNER_MARK_NAMES_V4,
    EXTRA_STATE_NAMES_V4,
    NUM_CORNER_MARKS_V4,
    NUM_EXTRA_STATES_V4,
    NUM_TEAM_BAR_ATTR,
    NUM_TEAM_BAR_BUOY,
    OUTPUT_DIM,
    OUTPUT_DIM_V4,
    SLICE_CORNER_MARKS_V4,
    SLICE_ELEMENT,
    SLICE_EXTRA_STATES_V4,
    SLICE_RACE,
    SLICE_VARIANT,
    TEAM_BAR_H,
    TEAM_BAR_W,
)
from ml.tools.build_tos_board_v4_pure_real_dataset import (
    detect_portrait_starting_buoy_cv,
    is_pure_real_video_id,
)
from ml.train_board_master_v4 import (
    V4PureRealBoardDataset,
    _pad_47_to_68,
    compute_v4_board_losses,
)


class TestBoardMasterV4PureReal(unittest.TestCase):
    def test_68_dim_schema_and_pad_helper(self) -> None:
        self.assertEqual(OUTPUT_DIM, 47)
        self.assertEqual(OUTPUT_DIM_V4, 68)
        self.assertEqual(NUM_EXTRA_STATES_V4, 14)
        self.assertEqual(NUM_CORNER_MARKS_V4, 7)
        self.assertEqual(len(EXTRA_STATE_NAMES_V4), 14)
        self.assertEqual(len(CORNER_MARK_NAMES_V4), 7)
        self.assertEqual(SLICE_EXTRA_STATES_V4, (47, 61))
        self.assertEqual(SLICE_CORNER_MARKS_V4, (61, 68))

        t47 = np.zeros((2, 30, 47), dtype=np.float32)
        m47 = np.ones((2, 30, 47), dtype=np.float32)
        t68, m68 = _pad_47_to_68(t47, m47)
        self.assertEqual(t68.shape, (2, 30, 68))
        self.assertEqual(m68.shape, (2, 30, 68))
        self.assertEqual(float(m68[:, :, 47:].sum()), 0.0)
        self.assertEqual(float(t68[:, :, SLICE_CORNER_MARKS_V4[0]].mean()), 1.0)

    def test_arch_forward_dynamic_6x5_6x8_onnx_parity_and_lora(self) -> None:
        torch.manual_seed(17)
        model = BoardMasterV4().eval()
        param_count = sum(p.numel() for p in model.parameters())
        self.assertGreater(param_count, 15_000_000)
        self.assertLess(param_count, 21_000_000)

        x5 = torch.rand(1, 6, 320, 384)
        x8 = torch.rand(1, 6, 512, 384)
        tb = torch.rand(1, 6, TEAM_BAR_H, TEAM_BAR_W)
        with torch.no_grad():
            c5, b5, a5 = model(x5, tb)
            c8, b8, a8 = model(x8, None)

        self.assertEqual(tuple(c5.shape), (1, 30, 68))
        self.assertEqual(tuple(b5.shape), (1, NUM_TEAM_BAR_BUOY))
        self.assertEqual(tuple(a5.shape), (1, 6, NUM_TEAM_BAR_ATTR))
        self.assertEqual(tuple(c8.shape), (1, 48, 68))
        self.assertAlmostEqual(float(b5.sum().item()), 1.0, places=4)
        self.assertAlmostEqual(float(c5[0, 0, SLICE_CORNER_MARKS_V4[0] : SLICE_CORNER_MARKS_V4[1]].sum().item()), 1.0, places=4)

        with tempfile.TemporaryDirectory() as td:
            op = Path(td) / "board_master_v4_unit.onnx"
            diff = export_board_master_v4_to_onnx(model, op)
            self.assertLess(diff, 1e-4)
            self.assertLess(op.stat().st_size, 100 * 1024 * 1024)
            proto = onnx.load(str(op), load_external_data=False)
            ops = {n.op_type for n in proto.graph.node}
            self.assertFalse(ops & {"DynamicQuantizeLinear", "QuantizeLinear", "DequantizeLinear"})

        # Verify LoRA injection & exact merge_and_unload equivalence
        rep = inject_lora(model, rank=4, alpha=8.0, dropout=0.0)
        self.assertGreater(len(rep.injected_layers), 40)
        for mod in model.modules():
            if isinstance(mod, (LoRALinear, LoRAConv1x1)):
                with torch.no_grad():
                    mod.lora_B.normal_(0.0, 0.02)
        model.eval()
        with torch.no_grad():
            y_lora = model(x5, tb)
        merge_and_unload(model)
        with torch.no_grad():
            y_merged = model(x5, tb)
        for a, b in zip(y_lora, y_merged):
            self.assertLess(float((a - b).abs().max().item()), 1e-4)

    def test_masked_partial_supervision_losses_and_pure_real_dataset(self) -> None:
        self.assertFalse(is_pure_real_video_id("synth_train_001"))
        self.assertFalse(is_pure_real_video_id("v2_train_enc_status_comp/trn_12"))
        self.assertTrue(is_pure_real_video_id("yt_tFjT9pwyVqE"))
        self.assertTrue(is_pure_real_video_id("v2_train_haz_p0/yt_foo"))

        # Test dataset strictly filters out synth rows & runs column-consistent permutation
        with tempfile.TemporaryDirectory() as td:
            npz = Path(td) / "mini_v4.npz"
            fa = np.random.default_rng(1).integers(0, 255, size=(3, 320, 384, 3), dtype=np.uint8)
            fb = fa.copy()
            t68 = np.zeros((3, 30, 68), dtype=np.float32)
            t68[:, :, 0] = 1.0
            t68[:, :, SLICE_ELEMENT[0] + 1] = 1.0
            t68[:, :, SLICE_VARIANT[0]] = 1.0
            t68[:, :, SLICE_RACE[0]] = 1.0
            t68[:, :, SLICE_CORNER_MARKS_V4[0]] = 1.0
            m68 = np.zeros((3, 30, 68), dtype=np.float32)
            m68[:, :, :47] = 1.0
            tb = np.random.default_rng(2).integers(0, 255, size=(2, TEAM_BAR_H, TEAM_BAR_W, 3), dtype=np.uint8)
            np.savez(
                npz,
                frame_a=fa,
                frame_b=fb,
                targets=t68,
                masks=m68,
                weights=np.ones(3, dtype=np.float32),
                video_ids=np.array(["yt_real_a", "synth_bad_b", "yt_real_c"]),
                team_bar_a=tb,
                team_bar_b=tb,
                team_bar_idx=np.array([0, -1, 1], dtype=np.int32),
                buoy_label=np.array([3, 0, 0], dtype=np.int8),
                buoy_mask=np.array([1.0, 0.0, 1.0], dtype=np.float32),
                member_attr_label=np.zeros((3, 6), dtype=np.int8),
                member_attr_mask=np.ones((3, 6), dtype=np.float32),
            )
            ds = V4PureRealBoardDataset(npz, rows=5, augment=True, seed=7)
            self.assertEqual(len(ds), 2)  # synth_bad_b strictly dropped!
            sample = ds[0]
            self.assertEqual(tuple(sample[0].shape), (320, 384, 3))
            self.assertEqual(tuple(sample[2].shape), (TEAM_BAR_H, TEAM_BAR_W, 3))
            self.assertEqual(tuple(sample[4].shape), (30, 68))

        # Test compute_v4_board_losses with masked extra states / corner marks / team bar
        model = BoardMasterV4().train()
        x5 = torch.rand(2, 6, 320, 384)
        xtb = torch.zeros(2, 6, TEAM_BAR_H, TEAM_BAR_W)
        logits = model.forward_logits(x5, xtb)
        tgt = torch.from_numpy(t68[:2])
        msk = torch.from_numpy(m68[:2])
        loss, parts = compute_v4_board_losses(
            logits,
            tgt,
            msk,
            sample_w=torch.ones(2),
            buoy_lbl=torch.zeros(2, dtype=torch.long),
            buoy_msk=torch.zeros(2),
            attr_lbl=torch.zeros((2, 6), dtype=torch.long),
            attr_msk=torch.zeros((2, 6)),
            race_w_t=torch.ones(8),
            haz_pw_t=torch.ones(17),
            ovl_pw_t=torch.ones(8),
            extra_pw_t=torch.ones(14),
            mark_w_t=torch.ones(7),
            buoy_w_t=torch.ones(7),
        )
        self.assertTrue(torch.isfinite(loss))
        self.assertEqual(float(parts["extra"].item()), 0.0)
        self.assertEqual(float(parts["mark"].item()), 0.0)
        self.assertEqual(float(parts["buoy"].item()), 0.0)

    def test_portrait_buoy_cv_detector_positive_and_negative(self) -> None:
        # Synthetic dimmed board + vivid gold/white diamond buoy over col 3 only
        dim_board = np.full((320, 384, 3), 80, dtype=np.uint8)
        tb = np.full((TEAM_BAR_H, TEAM_BAR_W, 3), 70, dtype=np.uint8)
        # Draw vivid golden rim + white core centered in col 3 (x in [210..238], y in [4..28])
        tb[4:28, 210:238] = np.array([250, 225, 45], dtype=np.uint8)
        tb[10:22, 217:231] = np.array([255, 255, 245], dtype=np.uint8)
        col, sc, _, _ = detect_portrait_starting_buoy_cv(tb, tb, dim_board)
        self.assertEqual(col, 3)
        self.assertGreater(sc, 0.30)

        # Bright board (not dimmed) must reject!
        bright_board = np.full((320, 384, 3), 210, dtype=np.uint8)
        col_b, _, _, _ = detect_portrait_starting_buoy_cv(tb, tb, bright_board)
        self.assertEqual(col_b, -1)


if __name__ == "__main__":
    unittest.main()
