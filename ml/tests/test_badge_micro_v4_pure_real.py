"""
Unit tests for 100% Pure-Real `#2 BadgeMicroV4` (`96x96` Dual-Frame 1.20x Seam-Aware
Heterogeneous Full-State + Color-Blind Relief + `#87` Portrait Buoy Microscope):
  1. Schema constants (`96x96`, `1.20x`, 68-dim, 4 traffic sub-modes, 7 portrait buoy slots).
  2. Architecture forward shapes, exact mathematical color-blind invariance of `mono_elem_probs`,
     dynamic-batch pure-FP32 ONNX export parity (`< 1e-5`), and LoRA injection + zero-loss merge.
  3. `1.20x` seam-aware board cell & portrait slot cropping, traffic sub-mode & `#87` buoy label
     derivation, and masked partial supervision zero-grad verification.
  4. Pure-real dataset coverage status JSON integrity (`synth == 0`, all 39 states accounted for).
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import numpy as np
import torch

from ml.badge_micro_v4_arch import BadgeMicroV4
from ml.export_onnx import export_badge_micro_v4_to_onnx
from ml.lora import inject_lora, merge_and_unload
from ml.schema import (
    MICRO_V4_CONTEXT_SCALE,
    MICRO_V4_PATCH_SIZE,
    NUM_CORNER_MARKS_V4,
    NUM_EXTRA_STATES_V4,
    NUM_HAZARDS,
    NUM_MICRO_V4_MONO_ELEMS,
    NUM_MICRO_V4_PORTRAIT_BUOY,
    NUM_MICRO_V4_TRAFFIC,
    NUM_RACES,
    NUM_TILE_OVERLAYS,
    OUTPUT_DIM_V4,
    SLICE_EXTRA_STATES_V4,
    SLICE_HAZARDS,
)
from ml.tools.build_tos_badge_micro_v4_pure_real_dataset import (
    V4_DIR,
    crop_dual_cell_96_seam_aware,
    crop_dual_portrait_slot_96,
    infer_portrait_slot_buoy_class,
    infer_traffic_submode_from_cell,
)
from ml.train_badge_micro_v4 import compute_badge_micro_v4_losses


class TestBadgeMicroV4PureReal(unittest.TestCase):
    def test_arch_shapes_colorblind_invariance_onnx_parity_and_lora(self) -> None:
        torch.manual_seed(7)
        net = BadgeMicroV4().eval()

        # Verify strict mathematical chroma-invariance of the color-blind `mono_elem_probs` head!
        # Construct two dual-frame inputs with wildly different RGB chroma but IDENTICAL luminance Y = 0.299R+0.587G+0.114B.
        y_a = torch.rand(2, 1, MICRO_V4_PATCH_SIZE, MICRO_V4_PATCH_SIZE) * 0.4 + 0.3
        y_b = torch.rand(2, 1, MICRO_V4_PATCH_SIZE, MICRO_V4_PATCH_SIZE) * 0.4 + 0.3
        # Pure gray input: R=G=B=Y
        x_gray = torch.cat([y_a, y_a, y_a, y_b, y_b, y_b], dim=1)
        # Shifted chroma keeping 0.299*dR + 0.587*dG + 0.114*dB == 0 exactly!
        d_r = torch.full_like(y_a, 0.20)
        d_b = torch.full_like(y_a, -0.20)
        d_g = -(0.299 * d_r + 0.114 * d_b) / 0.587
        x_chroma = torch.cat(
            [y_a + d_r, y_a + d_g, y_a + d_b, y_b + d_r, y_b + d_g, y_b + d_b],
            dim=1,
        )
        with torch.no_grad():
            c_g, t_g, m_g, b_g = net(x_gray)
            c_c, t_c, m_c, b_c = net(x_chroma)

        self.assertEqual(tuple(c_g.shape), (2, OUTPUT_DIM_V4))
        self.assertEqual(tuple(t_g.shape), (2, NUM_MICRO_V4_TRAFFIC))
        self.assertEqual(tuple(m_g.shape), (2, NUM_MICRO_V4_MONO_ELEMS))
        self.assertEqual(tuple(b_g.shape), (2, NUM_MICRO_V4_PORTRAIT_BUOY))

        # Color-blind mono relief output MUST be numerically identical (< 1e-6) despite massive chroma shift!
        mono_diff = float((m_g - m_c).abs().max().item())
        self.assertLess(mono_diff, 1e-6, f"Color-blind relief head leaked chroma! diff={mono_diff}")
        # Meanwhile RGB cell head MUST respond to chroma difference!
        self.assertGreater(float((c_g - c_c).abs().max().item()), 1e-4)

        # Pure FP32 ONNX dynamic-batch export & numerical parity
        with tempfile.TemporaryDirectory() as td:
            onnx_p = Path(td) / "badge_micro_v4.onnx"
            diff = export_badge_micro_v4_to_onnx(net, onnx_p)
            self.assertLess(diff, 1e-5)
            self.assertLess(onnx_p.stat().st_size, 100 * 1024 * 1024)

        # LoRA injection + zero-loss merge equivalence
        injected = inject_lora(net, rank=4, alpha=8.0, dropout=0.0)
        self.assertGreater(len(injected.injected_layers), 25)
        for p in net.parameters():
            if p.requires_grad:
                with torch.no_grad():
                    p.normal_(0.0, 0.02)
        net.eval()
        with torch.no_grad():
            out_before = net(x_chroma)
        merge_and_unload(net)
        with torch.no_grad():
            out_after = net(x_chroma)
        for a, b in zip(out_before, out_after):
            self.assertLess(float((a - b).abs().max().item()), 1e-5)

    def test_seam_aware_crops_traffic_submodes_portrait_buoy_and_masked_losses(self) -> None:
        self.assertAlmostEqual(MICRO_V4_CONTEXT_SCALE, 1.20)
        board_a = np.full((320, 384, 3), 80, dtype=np.uint8)
        board_b = np.full((320, 384, 3), 120, dtype=np.uint8)
        pa, pb = crop_dual_cell_96_seam_aware(board_a, board_b, rows=5, cols=6, cell_idx=0)
        self.assertEqual(pa.shape, (MICRO_V4_PATCH_SIZE, MICRO_V4_PATCH_SIZE, 3))
        self.assertEqual(pb.shape, (MICRO_V4_PATCH_SIZE, MICRO_V4_PATCH_SIZE, 3))

        tb_a = np.full((72, 384, 3), 60, dtype=np.uint8)
        tb_b = np.full((72, 384, 3), 90, dtype=np.uint8)
        sa, sb = crop_dual_portrait_slot_96(tb_a, tb_b, slot_col=3)
        self.assertEqual(sa.shape, (MICRO_V4_PATCH_SIZE, MICRO_V4_PATCH_SIZE, 3))
        self.assertEqual(sb.shape, (MICRO_V4_PATCH_SIZE, MICRO_V4_PATCH_SIZE, 3))

        # Green perimeter -> START_GO (1), Red perimeter -> END_STOP (2)
        c_green = np.zeros((64, 64, 3), dtype=np.uint8)
        c_green[:10, :, 1] = 220
        self.assertEqual(infer_traffic_submode_from_cell(c_green, c_green, 1.0, 1.0), (1, 1.0))
        c_red = np.zeros((64, 64, 3), dtype=np.uint8)
        c_red[:10, :, 0] = 230
        self.assertEqual(infer_traffic_submode_from_cell(c_red, c_red, 1.0, 1.0), (2, 1.0))

        # Portrait buoy slot mapping (`col 2` active FIRE -> class 2; other cols -> 0 NO_BUOY)
        attr_l = np.array([5, 5, 1, 5, 5, 5], dtype=np.int64)
        attr_m = np.array([0, 0, 1, 0, 0, 0], dtype=np.float32)
        self.assertEqual(infer_portrait_slot_buoy_class(3, 1.0, attr_l, attr_m, 2), (2, 1.0))
        self.assertEqual(infer_portrait_slot_buoy_class(3, 1.0, attr_l, attr_m, 0), (0, 1.0))

        # Verify masked partial supervision produces ZERO gradient on masked-out bits!
        net = BadgeMicroV4()
        x = torch.rand(4, 6, MICRO_V4_PATCH_SIZE, MICRO_V4_PATCH_SIZE)
        logits = net.forward_logits(x)
        c_log = logits[0].detach().requires_grad_(True)
        tgt = torch.zeros(4, OUTPUT_DIM_V4)
        tgt[:, 1] = 1.0
        tgt[:, 10] = 1.0
        tgt[:, 14] = 1.0
        tgt[:, 61] = 1.0
        msk = torch.ones(4, OUTPUT_DIM_V4)
        msk[:, SLICE_EXTRA_STATES_V4[0] : SLICE_EXTRA_STATES_V4[1]] = 0.0  # Mask ALL extra states out
        loss, _ = compute_badge_micro_v4_losses(
            (c_log, logits[1], logits[2], logits[3]),
            tgt,
            msk,
            torch.zeros(4, dtype=torch.long),
            torch.ones(4),
            torch.zeros(4, dtype=torch.long),
            torch.ones(4),
            torch.zeros(4, dtype=torch.long),
            torch.ones(4),
            torch.ones(NUM_RACES),
            torch.ones(NUM_CORNER_MARKS_V4),
            torch.ones(NUM_MICRO_V4_TRAFFIC),
            torch.ones(NUM_MICRO_V4_PORTRAIT_BUOY),
            torch.ones(NUM_HAZARDS),
            torch.ones(NUM_TILE_OVERLAYS),
            torch.ones(NUM_EXTRA_STATES_V4),
        )
        loss.backward()
        self.assertEqual(
            float(c_log.grad[:, SLICE_EXTRA_STATES_V4[0] : SLICE_EXTRA_STATES_V4[1]].abs().max().item()),
            0.0,
        )
        self.assertGreater(
            float(c_log.grad[:, SLICE_HAZARDS[0] : SLICE_HAZARDS[1]].abs().max().item()),
            0.0,
        )

    def test_unified_v4_coverage_status_json_if_present(self) -> None:
        p = V4_DIR / "v4_coverage_status.json"
        if not p.is_file():
            return
        rep = json.loads(p.read_text(encoding="utf-8"))
        self.assertEqual(rep["training_domain"], "100_percent_pure_real")
        self.assertEqual(rep["synthetic_boards_included"], 0)
        self.assertEqual(len(rep["all_39_states"]), 39)
        self.assertGreater(rep["total_train_cells"], 90_000)


if __name__ == "__main__":
    unittest.main()
