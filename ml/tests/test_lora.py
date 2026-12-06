"""
Unit Tests for Two-Level Multi-LoRA Framework (`ml/lora.py` & `ml/model_factory.py`)
====================================================================================
Verifies mathematical equivalence of LoRA injection & zero-overhead ONNX merge,
frozen base SHA-256 locking, BatchNorm running-stat protection, TIES-Merging &
weighted multi-adapter fusion, and coverage across ALL 5 3-game model architectures.
"""

from __future__ import annotations

import copy
from pathlib import Path
import tempfile
import unittest

import numpy as np
import onnxruntime as ort
import torch
import torch.nn as nn

from ml.badge_micro_arch import BadgeMicroNetXL
from ml.badge_micro_v4_arch import BadgeMicroV4
from ml.board_master_v3_arch import BoardMasterGridNetV3XL
from ml.board_master_v4_arch import BoardMasterV4
from ml.enemy_icon_v3_arch import EnemyIconNetV3XL
from ml.enemy_icon_v4_arch import EnemyIconUnifiedV4
from ml.export_onnx import export_pad0_board_to_onnx
from ml.lora import (
    LoRAConv1x1,
    LoRALinear,
    compute_state_dict_sha256,
    inject_lora,
    load_base_state_dict,
    load_lora_adapter,
    lora_parameters,
    maybe_init_lora_session,
    merge_and_unload,
    merge_lora_adapters_into_state_dict,
    save_frozen_base_checkpoint,
    save_lora_adapter,
    set_lora_train_mode,
    ties_merge_deltas,
)
from ml.pad0_board_arch import Pad0BoardNetV1
from ml.pad_classic_board_arch import PadClassicBoardNetV1


class TestTwoLevelMultiLoRA(unittest.TestCase):
    def test_linear_and_conv1x1_exact_merge_equivalence(self) -> None:
        torch.manual_seed(42)
        net = nn.Sequential(
            nn.Conv2d(16, 32, kernel_size=1, stride=1, bias=True),
            nn.BatchNorm2d(32),
            nn.GELU(),
            nn.Conv2d(32, 32, kernel_size=3, padding=1, groups=32, bias=False),  # depthwise: NOT wrapped
            nn.Conv2d(32, 24, kernel_size=1, stride=2, bias=False),
            nn.AdaptiveAvgPool2d(1),
            nn.Flatten(),
            nn.Linear(24, 12, bias=True),
        )
        net.eval()

        x = torch.randn(3, 16, 8, 8)
        with torch.no_grad():
            y_base = net(x).clone()

        report = inject_lora(net, rank=4, alpha=8.0, dropout=0.0)
        self.assertEqual(report.conv1x1_count, 2)
        self.assertEqual(report.linear_count, 1)
        self.assertGreater(report.trainable_params, 0)
        self.assertLess(report.trainable_params, report.total_params)

        # At step 0 (B=0), output MUST be identically equal to frozen base!
        net.eval()
        with torch.no_grad():
            y_init = net(x)
        self.assertLess(float((y_init - y_base).abs().max().item()), 1e-6)

        # Populate non-zero LoRA B weights and verify merge_and_unload matches exact forward!
        for mod in net.modules():
            if isinstance(mod, (LoRALinear, LoRAConv1x1)):
                with torch.no_grad():
                    mod.lora_B.normal_(0.0, 0.1)

        with torch.no_grad():
            y_lora = net(x).clone()
        self.assertGreater(float((y_lora - y_base).abs().max().item()), 1e-3)

        merge_and_unload(net)
        # Ensure zero wrapper modules remain
        for mod in net.modules():
            self.assertNotIsInstance(mod, (LoRALinear, LoRAConv1x1))

        net.eval()
        with torch.no_grad():
            y_merged = net(x)
        self.assertLess(float((y_merged - y_lora).abs().max().item()), 1e-5)

    def test_batchnorm_running_stats_frozen_during_lora_training(self) -> None:
        torch.manual_seed(7)
        net = Pad0BoardNetV1()
        inject_lora(net, rank=4, alpha=8.0, dropout=0.05, freeze_base=True)

        # Record all base non-LoRA params and BN running stats
        base_bn_means = {
            name: mod.running_mean.clone()
            for name, mod in net.named_modules()
            if isinstance(mod, nn.BatchNorm2d) and mod.running_mean is not None
        }
        non_lora_trainable = [
            n for n, p in net.named_parameters() if p.requires_grad and ("lora_A" not in n and "lora_B" not in n)
        ]
        self.assertEqual(non_lora_trainable, [])

        # Run a training step with wildly shifted extreme inputs (value=10.0) under set_lora_train_mode
        set_lora_train_mode(net, freeze_bn_stats=True)
        opt = torch.optim.AdamW(lora_parameters(net), lr=1e-2)
        x = torch.full((2, 6, 320, 384), 10.0)
        out = net(x)
        loss = out.mean()
        loss.backward()
        opt.step()

        for name, mod in net.named_modules():
            if name in base_bn_means:
                diff = float((mod.running_mean - base_bn_means[name]).abs().max().item())
                self.assertEqual(diff, 0.0, f"BN running_mean drifted on {name}")

    def test_all_5_three_game_architectures_support_lora_injection(self) -> None:
        specs = [
            ("pad0_board_v1", Pad0BoardNetV1),
            ("pad_classic_board_v1", PadClassicBoardNetV1),
            ("tos_badge_micro_v3", BadgeMicroNetXL),
            ("tos_badge_micro_v4", BadgeMicroV4),
            ("tos_enemy_icon_v3", EnemyIconNetV3XL),
            ("tos_enemy_icon_v4", EnemyIconUnifiedV4),
            ("tos_board_master_v3", BoardMasterGridNetV3XL),
            ("tos_board_master_v4", BoardMasterV4),
        ]
        for key, cls in specs:
            net = cls()
            rep = inject_lora(net, rank=8, alpha=16.0, dropout=0.0)
            self.assertGreater(len(rep.injected_layers), 10, f"{key} should inject >10 layers")
            self.assertGreater(rep.trainable_params, 0)
            self.assertLess(rep.trainable_ratio, 0.20, f"{key} LoRA trainable ratio unexpectedly high: {rep.trainable_ratio}")
            # Base parameters strictly frozen
            for n, p in net.named_parameters():
                if "lora_A" in n or "lora_B" in n:
                    self.assertTrue(p.requires_grad, f"{key}:{n} should be trainable")
                else:
                    self.assertFalse(p.requires_grad, f"{key}:{n} base param must be frozen")

    def test_multi_lora_weighted_ties_and_onnx_parity(self) -> None:
        torch.manual_seed(123)
        base_net = Pad0BoardNetV1().eval()
        base_state = copy.deepcopy(base_net.state_dict())

        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            base_path = tdir / "pad0_board_v1_base_v1.pt"
            base_info = save_frozen_base_checkpoint(
                out_path=base_path,
                model_key="pad0_board_v1",
                game="pad0",
                arch="Pad0BoardNetV1",
                model_state=base_state,
            )
            loaded_state, loaded_sha, _ = load_base_state_dict(base_path)
            self.assertEqual(loaded_sha, base_info["base_sha256"])

            # Create two heterogeneous-rank topic LoRAs (rank=4 and rank=8)
            net_a = Pad0BoardNetV1()
            net_a.load_state_dict(loaded_state)
            inject_lora(net_a, rank=4, alpha=8.0, dropout=0.0)
            for m in net_a.modules():
                if isinstance(m, (LoRALinear, LoRAConv1x1)):
                    with torch.no_grad():
                        m.lora_B.normal_(0.0, 0.02)
            path_a = tdir / "lora_topic_a.pt"
            save_lora_adapter(net_a, path_a, "pad0_board_v1", "topic_a", loaded_sha)

            net_b = Pad0BoardNetV1()
            net_b.load_state_dict(loaded_state)
            inject_lora(net_b, rank=8, alpha=16.0, dropout=0.0)
            for m in net_b.modules():
                if isinstance(m, (LoRALinear, LoRAConv1x1)):
                    with torch.no_grad():
                        m.lora_B.normal_(0.0, 0.02)
            path_b = tdir / "lora_topic_b.pt"
            save_lora_adapter(net_b, path_b, "pad0_board_v1", "topic_b", loaded_sha)

            ad_a = load_lora_adapter(path_a, expected_model_key="pad0_board_v1", expected_base_sha256=loaded_sha)
            ad_b = load_lora_adapter(path_b, expected_model_key="pad0_board_v1", expected_base_sha256=loaded_sha)

            # Wrong base SHA-256 MUST raise ValueError!
            with self.assertRaises(ValueError):
                load_lora_adapter(path_a, expected_model_key="pad0_board_v1", expected_base_sha256="deadbeef" * 8)

            # Verify exact single-adapter ONNX parity: active LoRA net_a == merged vanilla ONNX in ORT!
            merged_a_state, sum_a = merge_lora_adapters_into_state_dict(
                loaded_state, [(ad_a, 1.0)], method="weighted", expected_model_key="pad0_board_v1"
            )
            self.assertEqual(len(sum_a["adapters_merged"]), 1)
            vanilla_a = Pad0BoardNetV1().eval()
            vanilla_a.load_state_dict(merged_a_state, strict=True)
            onnx_a = tdir / "merged_a.onnx"
            export_pad0_board_to_onnx(vanilla_a, onnx_a)

            x_np = np.random.default_rng(9).random((1, 6, 320, 384), dtype=np.float32)
            net_a.eval()
            with torch.no_grad():
                y_torch_lora = net_a(torch.from_numpy(x_np)).numpy()
            sess = ort.InferenceSession(str(onnx_a), providers=["CPUExecutionProvider"])
            y_ort = sess.run(None, {"dual_board": x_np})[0]
            self.assertLess(float(np.abs(y_torch_lora - y_ort).max()), 1e-4)

            # Verify heterogeneous-rank multi-LoRA TIES merge runs cleanly and modifies weights
            merged_ties_state, sum_ties = merge_lora_adapters_into_state_dict(
                loaded_state,
                [(ad_a, 1.0), (ad_b, 0.7)],
                method="ties",
                ties_density=0.25,
                expected_model_key="pad0_board_v1",
            )
            self.assertEqual(len(sum_ties["adapters_merged"]), 2)
            self.assertGreater(sum_ties["max_abs_weight_delta"], 0.0)
            self.assertNotEqual(sum_ties["merged_sha256"], loaded_sha)

            # Verify LoraTrainSession end-to-end save & rebuild
            sess_model = Pad0BoardNetV1()
            lora_sess = maybe_init_lora_session(
                model=sess_model,
                model_key="pad0_board_v1",
                lora_name="unit_roundtrip",
                base_ckpt=base_path,
                lora_rank=4,
                lora_alpha=8.0,
                lora_out=tdir / "lora_unit_roundtrip.pt",
            )
            assert lora_sess is not None
            lora_sess.save_best(sess_model, epoch=1, metrics={"acc": 0.99})
            rebuilt, _ = lora_sess.build_merged_export_model(Pad0BoardNetV1, device="cpu")
            with torch.no_grad():
                y_rebuilt = rebuilt(torch.from_numpy(x_np)).numpy()
                y_base = base_net(torch.from_numpy(x_np)).numpy()
            self.assertLess(float(np.abs(y_rebuilt - y_base).max()), 1e-6)

    def test_ties_merge_orthogonal_preservation_and_sign_election(self) -> None:
        # Orthogonal non-overlapping deltas should keep FULL amplitude (not diluted by 1/2!)
        d1 = torch.tensor([1.0, 0.0, 0.0, 0.0])
        d2 = torch.tensor([0.0, -2.0, 0.0, 0.0])
        merged = ties_merge_deltas([d1, d2], density=0.5)
        self.assertAlmostEqual(float(merged[0]), 1.0, places=5)
        self.assertAlmostEqual(float(merged[1]), -2.0, places=5)

        # Opposing signs on same coordinate: dominant mass (+3.0 vs -1.0) elects positive sign -> +3.0
        c1 = torch.tensor([3.0, 0.0])
        c2 = torch.tensor([-1.0, 0.0])
        elected = ties_merge_deltas([c1, c2], density=1.0)
        self.assertAlmostEqual(float(elected[0]), 3.0, places=5)


if __name__ == "__main__":
    unittest.main()
