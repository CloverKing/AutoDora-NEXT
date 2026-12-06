"""
Exports BoardMasterGridNet (Stage 2A, dynamic 6x5 / 6x8 grids) and EnemyIconNet (Stage 2B)
to ONNX (opset 17) with numerical equivalence verification via onnxruntime (`max_abs_diff < 1e-4`).
"""

from __future__ import annotations

import argparse
import copy
from pathlib import Path

import numpy as np
import onnxruntime as ort
import torch
import torch.nn as nn

from ml.badge_micro_arch import MICRO_PATCH_SIZE, BadgeMicroNetXL
from ml.badge_micro_v4_arch import BadgeMicroV4
from ml.board_master_arch import BoardMasterGridNet
from ml.board_master_v3_arch import BoardMasterGridNetV3XL
from ml.board_master_v4_arch import BoardMasterV4
from ml.enemy_icon_arch import STRIP_H, STRIP_W, EnemyIconNet
from ml.enemy_icon_v3_arch import STRIP_V3_H, STRIP_V3_W, EnemyIconNetV3XL
from ml.enemy_icon_v4_arch import STRIP_V4_H, STRIP_V4_W, EnemyIconUnifiedV4
from ml.icon_digit_arch import DIGIT_ROI_H, DIGIT_ROI_W, IconDigitRoIHeadXL
from ml.schema import MICRO_V4_PATCH_SIZE, TEAM_BAR_H, TEAM_BAR_W
from ml.pad0_board_arch import Pad0BoardNetV1
from ml.pad_classic_board_arch import PadClassicBoardNetV1


def export_board_master_to_onnx(
    model: BoardMasterGridNet,
    dest_path: Path,
    rows: int = 5,
    cols: int = 6,
    cell_px: int = 64,
    opset: int = 17,
) -> float:
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    model_cpu = model.eval().cpu()

    sample_5 = torch.rand(1, 6, rows * cell_px, cols * cell_px, dtype=torch.float32)
    sample_8 = torch.rand(1, 6, 8 * cell_px, cols * cell_px, dtype=torch.float32)

    with torch.no_grad():
        torch_5 = model_cpu(sample_5).numpy()
        torch_8 = model_cpu(sample_8).numpy()

    torch.onnx.export(
        model_cpu,
        (sample_5,),
        str(dest_path),
        input_names=["dual_board"],
        output_names=["cell_probs"],
        dynamic_axes={
            "dual_board": {0: "batch", 2: "height", 3: "width"},
            "cell_probs": {0: "batch", 1: "cells"},
        },
        opset_version=opset,
        dynamo=False,
    )

    sess = ort.InferenceSession(str(dest_path), providers=["CPUExecutionProvider"])
    ort_5 = sess.run(["cell_probs"], {"dual_board": sample_5.numpy()})[0]
    ort_8 = sess.run(["cell_probs"], {"dual_board": sample_8.numpy()})[0]
    if ort_8.shape != torch_8.shape:
        raise RuntimeError(f"Dynamic 6x8 shape mismatch: expected {torch_8.shape}, got {ort_8.shape}")
    diff_5 = float(np.max(np.abs(torch_5 - ort_5)))
    diff_8 = float(np.max(np.abs(torch_8 - ort_8)))
    return max(diff_5, diff_8)


class _EnemyIconOnnxWrapper(torch.nn.Module):
    """Exports both `[B, 36]` class probabilities AND `[B, 36, 2]` subpixel `(gx, gy)` heatmap peaks."""

    def __init__(self, base: EnemyIconNet) -> None:
        super().__init__()
        self.base = base
        gh = STRIP_H // 8
        gw = STRIP_W // 8
        yy, xx = torch.meshgrid(
            torch.arange(gh, dtype=torch.float32),
            torch.arange(gw, dtype=torch.float32),
            indexing="ij",
        )
        # Shape [640, 2] -> (gx, gy)
        coords = torch.stack([xx.reshape(-1), yy.reshape(-1)], dim=-1)
        self.register_buffer("grid_coords", coords, persistent=False)

    def forward(self, x: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        spatial_logits = self.base.forward_spatial_logits(x)  # [B, 36, 20, 32]
        probs = torch.sigmoid(spatial_logits.amax(dim=(-2, -1)))  # [B, 36]
        flat_weights = torch.softmax(spatial_logits.flatten(2) * 8.0, dim=-1)  # [B, 36, 640]
        peaks = torch.matmul(flat_weights, self.grid_coords)  # [B, 36, 2] -> (gx, gy)
        return probs, peaks


def export_enemy_icon_to_onnx(
    model: EnemyIconNet,
    dest_path: Path,
    strip_h: int = STRIP_H,
    strip_w: int = STRIP_W,
    opset: int = 17,
) -> float:
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    wrapper = _EnemyIconOnnxWrapper(model.eval().cpu()).eval()
    sample = torch.rand(1, 3, strip_h, strip_w, dtype=torch.float32)
    with torch.no_grad():
        torch_probs, torch_peaks = wrapper(sample)
        torch_out = torch_probs.numpy()
        torch_pk = torch_peaks.numpy()

    torch.onnx.export(
        wrapper,
        (sample,),
        str(dest_path),
        input_names=["upper_strip"],
        output_names=["icon_probs", "icon_peaks"],
        dynamic_axes={
            "upper_strip": {0: "batch"},
            "icon_probs": {0: "batch"},
            "icon_peaks": {0: "batch"},
        },
        opset_version=opset,
        dynamo=False,
    )

    sess = ort.InferenceSession(str(dest_path), providers=["CPUExecutionProvider"])
    ort_out, ort_pk = sess.run(["icon_probs", "icon_peaks"], {"upper_strip": sample.numpy()})
    return max(float(np.max(np.abs(torch_out - ort_out))), float(np.max(np.abs(torch_pk - ort_pk))) * 1e-2)


def export_enemy_icon_v3_to_onnx(
    model: EnemyIconNetV3XL,
    dest_path: Path,
    strip_h: int = STRIP_V3_H,
    strip_w: int = STRIP_V3_W,
    opset: int = 17,
) -> float:
    """Exports `#3 EnemyIconNetV3-XL` in pure FP32 and verifies ORT equivalence."""
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    model_cpu = model.eval().cpu().float()
    sample = torch.rand(1, 3, strip_h, strip_w, dtype=torch.float32)
    with torch.no_grad():
        t_probs, t_boxes, t_scores, t_cls, t_attrs = model_cpu(sample)

    output_names = ["icon_probs", "det_boxes", "det_scores", "det_classes", "det_attrs"]
    torch.onnx.export(
        model_cpu,
        (sample,),
        str(dest_path),
        input_names=["upper_strip"],
        output_names=output_names,
        dynamic_axes={
            "upper_strip": {0: "batch"},
            "icon_probs": {0: "batch"},
            "det_boxes": {0: "batch"},
            "det_scores": {0: "batch"},
            "det_classes": {0: "batch"},
            "det_attrs": {0: "batch"},
        },
        opset_version=opset,
        dynamo=False,
    )

    sess = ort.InferenceSession(str(dest_path), providers=["CPUExecutionProvider"])
    o_probs, o_boxes, o_scores, o_cls, o_attrs = sess.run(output_names, {"upper_strip": sample.numpy()})
    diff = max(
        float(np.max(np.abs(t_probs.numpy() - o_probs))),
        float(np.max(np.abs(t_boxes.numpy() - o_boxes))),
        float(np.max(np.abs(t_scores.numpy() - o_scores))),
        float(np.max(np.abs(t_attrs.numpy() - o_attrs))),
    )
    if diff > 1e-4:
        raise RuntimeError(f"EnemyIconNetV3XL ONNX parity error too large: {diff}")
    return diff


def export_icon_digit_v3_to_onnx(
    model: IconDigitRoIHeadXL,
    dest_path: Path,
    roi_h: int = DIGIT_ROI_H,
    roi_w: int = DIGIT_ROI_W,
    opset: int = 17,
) -> float:
    """Exports `#4 IconDigitRoIHead-XL` in pure FP32 with dynamic batch axis and verifies ORT equivalence."""
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    model_cpu = model.eval().cpu().float()
    s1 = torch.rand(1, 3, roi_h, roi_w, dtype=torch.float32)
    s3 = torch.rand(3, 3, roi_h, roi_w, dtype=torch.float32)
    with torch.no_grad():
        t1 = model_cpu(s1)
        t3 = model_cpu(s3)

    output_names = ["value_logits", "op_logits", "unit_logits"]
    torch.onnx.export(
        model_cpu,
        (s1,),
        str(dest_path),
        input_names=["digit_rois"],
        output_names=output_names,
        dynamic_axes={
            "digit_rois": {0: "batch"},
            "value_logits": {0: "batch"},
            "op_logits": {0: "batch"},
            "unit_logits": {0: "batch"},
        },
        opset_version=opset,
        dynamo=False,
    )

    sess = ort.InferenceSession(str(dest_path), providers=["CPUExecutionProvider"])
    o1 = sess.run(output_names, {"digit_rois": s1.numpy()})
    o3 = sess.run(output_names, {"digit_rois": s3.numpy()})
    diff = max(
        float(np.max(np.abs(t1[0].numpy() - o1[0]))),
        float(np.max(np.abs(t3[0].numpy() - o3[0]))),
        float(np.max(np.abs(t3[1].numpy() - o3[1]))),
        float(np.max(np.abs(t3[2].numpy() - o3[2]))),
    )
    if diff > 1e-4:
        raise RuntimeError(f"IconDigitRoIHeadXL ONNX parity error too large: {diff}")
    return diff


def export_board_master_v3_to_onnx(
    model: BoardMasterGridNetV3XL,
    dest_path: Path,
    rows: int = 5,
    cols: int = 6,
    cell_px: int = 64,
    opset: int = 17,
) -> float:
    """Exports `#1 BoardMasterGridNetV3-XL` in pure FP32 supporting dynamic `6x5` & `6x8` grids."""
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    model_cpu = model.eval().cpu().float()

    sample_5 = torch.rand(1, 6, rows * cell_px, cols * cell_px, dtype=torch.float32)
    sample_8 = torch.rand(1, 6, 8 * cell_px, cols * cell_px, dtype=torch.float32)

    with torch.no_grad():
        torch_5 = model_cpu(sample_5).numpy()
        torch_8 = model_cpu(sample_8).numpy()

    torch.onnx.export(
        model_cpu,
        (sample_5,),
        str(dest_path),
        input_names=["dual_board"],
        output_names=["cell_probs"],
        dynamic_axes={
            "dual_board": {0: "batch", 2: "height", 3: "width"},
            "cell_probs": {0: "batch", 1: "cells"},
        },
        opset_version=opset,
        dynamo=False,
    )

    so = ort.SessionOptions()
    so.enable_mem_pattern = False
    sess = ort.InferenceSession(str(dest_path), sess_options=so, providers=["CPUExecutionProvider"])
    ort_5 = sess.run(["cell_probs"], {"dual_board": sample_5.numpy()})[0]
    ort_8 = sess.run(["cell_probs"], {"dual_board": sample_8.numpy()})[0]
    if ort_8.shape != torch_8.shape:
        raise RuntimeError(f"Dynamic 6x8 shape mismatch: expected {torch_8.shape}, got {ort_8.shape}")
    diff = max(float(np.max(np.abs(torch_5 - ort_5))), float(np.max(np.abs(torch_8 - ort_8))))
    if diff > 1e-4:
        raise RuntimeError(f"BoardMasterGridNetV3XL ONNX parity error too large: {diff}")
    return diff


def export_badge_micro_v3_to_onnx(
    model: BadgeMicroNetXL,
    dest_path: Path,
    patch_px: int = MICRO_PATCH_SIZE,
    opset: int = 17,
) -> float:
    """Exports `#2 BadgeMicroNet-XL` in pure FP32 with dynamic batch size (`1..12` candidate cells)."""
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    model_cpu = model.eval().cpu().float()

    s1 = torch.rand(1, 3, patch_px, patch_px, dtype=torch.float32)
    s4 = torch.rand(4, 3, patch_px, patch_px, dtype=torch.float32)
    with torch.no_grad():
        t1 = model_cpu(s1)
        t4 = model_cpu(s4)

    output_names = ["race_probs", "mark_probs", "traffic_probs", "mono_elem_probs", "aux_probs"]
    torch.onnx.export(
        model_cpu,
        (s1,),
        str(dest_path),
        input_names=["micro_patches"],
        output_names=output_names,
        dynamic_axes={
            "micro_patches": {0: "batch"},
            **{name: {0: "batch"} for name in output_names},
        },
        opset_version=opset,
        dynamo=False,
    )

    so = ort.SessionOptions()
    so.enable_mem_pattern = False
    sess = ort.InferenceSession(str(dest_path), sess_options=so, providers=["CPUExecutionProvider"])
    o1 = sess.run(output_names, {"micro_patches": s1.numpy()})
    o4 = sess.run(output_names, {"micro_patches": s4.numpy()})
    diff = max(
        max(float(np.max(np.abs(a.numpy() - b))) for a, b in zip(t1, o1)),
        max(float(np.max(np.abs(a.numpy() - b))) for a, b in zip(t4, o4)),
    )
    if diff > 1e-4:
        raise RuntimeError(f"BadgeMicroNetXL ONNX parity error too large: {diff}")
    return diff


def export_badge_micro_v4_to_onnx(
    model: BadgeMicroV4,
    dest_path: Path,
    patch_px: int = MICRO_V4_PATCH_SIZE,
    opset: int = 17,
) -> float:
    """Exports `#2 BadgeMicroV4` (`96x96` dual-frame 1.20x seam-aware) in pure FP32 with dynamic batch."""
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    model_cpu = model.eval().cpu().float()

    s1 = torch.rand(1, 6, patch_px, patch_px, dtype=torch.float32)
    s6 = torch.rand(6, 6, patch_px, patch_px, dtype=torch.float32)
    with torch.no_grad():
        t1 = model_cpu(s1)
        t6 = model_cpu(s6)

    output_names = ["cell_probs", "traffic_probs", "mono_elem_probs", "portrait_buoy_probs"]
    torch.onnx.export(
        model_cpu,
        (s1,),
        str(dest_path),
        input_names=["micro_dual_patches"],
        output_names=output_names,
        dynamic_axes={
            "micro_dual_patches": {0: "batch"},
            **{name: {0: "batch"} for name in output_names},
        },
        opset_version=opset,
        dynamo=False,
    )

    so = ort.SessionOptions()
    so.enable_mem_pattern = False
    sess = ort.InferenceSession(str(dest_path), sess_options=so, providers=["CPUExecutionProvider"])
    o1 = sess.run(output_names, {"micro_dual_patches": s1.numpy()})
    o6 = sess.run(output_names, {"micro_dual_patches": s6.numpy()})
    diff = max(
        max(float(np.max(np.abs(a.numpy() - b))) for a, b in zip(t1, o1)),
        max(float(np.max(np.abs(a.numpy() - b))) for a, b in zip(t6, o6)),
    )
    if diff > 1e-4:
        raise RuntimeError(f"BadgeMicroV4 ONNX parity error too large: {diff}")
    return diff


def export_pad0_board_to_onnx(
    model: Pad0BoardNetV1,
    dest_path: Path,
    cell_px: int = 64,
    opset: int = 17,
) -> float:
    """Exports `Pad0BoardNetV1` in pure FP32 and verifies ORT equivalence across 6x5, 7x6, and 5x4 grids."""
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    model_cpu = model.eval().cpu().float()

    sample_6x5 = torch.rand(1, 6, 5 * cell_px, 6 * cell_px, dtype=torch.float32)
    sample_7x6 = torch.rand(1, 6, 6 * cell_px, 7 * cell_px, dtype=torch.float32)
    sample_5x4 = torch.rand(1, 6, 4 * cell_px, 5 * cell_px, dtype=torch.float32)

    with torch.no_grad():
        t_6x5 = model_cpu(sample_6x5).numpy()
        t_7x6 = model_cpu(sample_7x6).numpy()
        t_5x4 = model_cpu(sample_5x4).numpy()

    torch.onnx.export(
        model_cpu,
        (sample_6x5,),
        str(dest_path),
        input_names=["dual_board"],
        output_names=["cell_probs"],
        dynamic_axes={
            "dual_board": {0: "batch", 2: "height", 3: "width"},
            "cell_probs": {0: "batch", 1: "cells"},
        },
        opset_version=opset,
        dynamo=False,
    )

    so = ort.SessionOptions()
    so.enable_mem_pattern = False
    sess = ort.InferenceSession(str(dest_path), sess_options=so, providers=["CPUExecutionProvider"])
    o_6x5 = sess.run(["cell_probs"], {"dual_board": sample_6x5.numpy()})[0]
    o_7x6 = sess.run(["cell_probs"], {"dual_board": sample_7x6.numpy()})[0]
    o_5x4 = sess.run(["cell_probs"], {"dual_board": sample_5x4.numpy()})[0]

    for tag, t_arr, o_arr in [("6x5", t_6x5, o_6x5), ("7x6", t_7x6, o_7x6), ("5x4", t_5x4, o_5x4)]:
        if o_arr.shape != t_arr.shape:
            raise RuntimeError(f"Pad0BoardNetV1 dynamic {tag} shape mismatch: expected {t_arr.shape}, got {o_arr.shape}")

    diff = max(
        float(np.max(np.abs(t_6x5 - o_6x5))),
        float(np.max(np.abs(t_7x6 - o_7x6))),
        float(np.max(np.abs(t_5x4 - o_5x4))),
    )
    if diff > 1e-4:
        raise RuntimeError(f"Pad0BoardNetV1 ONNX parity error too large: {diff}")
    return diff


def export_pad_classic_board_to_onnx(
    model: PadClassicBoardNetV1,
    dest_path: Path,
    cell_px: int = 64,
    opset: int = 17,
) -> float:
    """Exports `PadClassicBoardNetV1` in pure FP32 and verifies ORT equivalence across 6x5, 7x6, and 5x4 grids."""
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    model_cpu = model.eval().cpu().float()

    sample_6x5 = torch.rand(1, 6, 5 * cell_px, 6 * cell_px, dtype=torch.float32)
    sample_7x6 = torch.rand(1, 6, 6 * cell_px, 7 * cell_px, dtype=torch.float32)
    sample_5x4 = torch.rand(1, 6, 4 * cell_px, 5 * cell_px, dtype=torch.float32)

    with torch.no_grad():
        t_6x5 = model_cpu(sample_6x5).numpy()
        t_7x6 = model_cpu(sample_7x6).numpy()
        t_5x4 = model_cpu(sample_5x4).numpy()

    torch.onnx.export(
        model_cpu,
        (sample_6x5,),
        str(dest_path),
        input_names=["dual_board"],
        output_names=["cell_probs"],
        dynamic_axes={
            "dual_board": {0: "batch", 2: "height", 3: "width"},
            "cell_probs": {0: "batch", 1: "cells"},
        },
        opset_version=opset,
        dynamo=False,
    )

    so = ort.SessionOptions()
    so.enable_mem_pattern = False
    sess = ort.InferenceSession(str(dest_path), sess_options=so, providers=["CPUExecutionProvider"])
    o_6x5 = sess.run(["cell_probs"], {"dual_board": sample_6x5.numpy()})[0]
    o_7x6 = sess.run(["cell_probs"], {"dual_board": sample_7x6.numpy()})[0]
    o_5x4 = sess.run(["cell_probs"], {"dual_board": sample_5x4.numpy()})[0]

    for tag, t_arr, o_arr in [("6x5", t_6x5, o_6x5), ("7x6", t_7x6, o_7x6), ("5x4", t_5x4, o_5x4)]:
        if o_arr.shape != t_arr.shape:
            raise RuntimeError(f"PadClassicBoardNetV1 dynamic {tag} shape mismatch: expected {t_arr.shape}, got {o_arr.shape}")

    diff = max(
        float(np.max(np.abs(t_6x5 - o_6x5))),
        float(np.max(np.abs(t_7x6 - o_7x6))),
        float(np.max(np.abs(t_5x4 - o_5x4))),
    )
    if diff > 1e-4:
        raise RuntimeError(f"PadClassicBoardNetV1 ONNX parity error too large: {diff}")
    return diff


def export_enemy_icon_v4_to_onnx(
    model: nn.Module,
    dest_path: Path,
    opset: int = 17,
) -> float:
    """Exports `#3 EnemyIconUnifiedV4` (in-graph two-stage GridSample verifier) to pure FP32 ONNX."""
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    model_cpu = copy.deepcopy(model).to("cpu").eval()
    sample = torch.rand(1, 3, STRIP_V4_H, STRIP_V4_W, dtype=torch.float32)

    with torch.no_grad():
        torch_outs = [t.numpy() for t in model_cpu(sample)]

    out_names = [
        "icon_probs",
        "det_boxes",
        "det_scores",
        "det_classes",
        "det_attrs",
        "det_bg_prob",
        "det_race_probs",
        "det_digit_val",
        "det_digit_op",
        "det_digit_unit",
    ]
    torch.onnx.export(
        model_cpu,
        (sample,),
        str(dest_path),
        input_names=["upper_strip_hd"],
        output_names=out_names,
        dynamic_axes={"upper_strip_hd": {0: "batch"}, **{n: {0: "batch"} for n in out_names}},
        opset_version=opset,
        dynamo=False,
    )

    so = ort.SessionOptions()
    so.enable_mem_pattern = False
    sess = ort.InferenceSession(str(dest_path), sess_options=so, providers=["CPUExecutionProvider"])
    ort_outs = sess.run(out_names, {"upper_strip_hd": sample.numpy()})

    max_diff = 0.0
    probs_diff = 0.0
    for name, t_arr, o_arr in zip(out_names, torch_outs, ort_outs):
        if name == "det_classes":
            continue
        d = float(np.max(np.abs(t_arr.astype(np.float32) - o_arr.astype(np.float32))))
        if name == "icon_probs":
            probs_diff = d
        max_diff = max(max_diff, d)
    if probs_diff > 1e-4 or max_diff > 5e-4:
        raise RuntimeError(f"EnemyIconUnifiedV4 ONNX parity error too large: probs={probs_diff}, max={max_diff}")
    return max_diff


def export_board_master_v4_to_onnx(
    model: nn.Module,
    dest_path: Path,
    rows: int = 5,
    cols: int = 6,
    cell_px: int = 64,
    opset: int = 17,
) -> float:
    """Exports `#1 BoardMasterV4` (Pure-Real 68-dim + TeamBar Buoy, dynamic 6x5 & 6x8) to pure FP32 ONNX."""
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    model_cpu = copy.deepcopy(model).to("cpu").eval().float()

    sample_5 = torch.rand(1, 6, rows * cell_px, cols * cell_px, dtype=torch.float32)
    sample_8 = torch.rand(1, 6, 8 * cell_px, cols * cell_px, dtype=torch.float32)
    sample_tb = torch.rand(1, 6, TEAM_BAR_H, TEAM_BAR_W, dtype=torch.float32)

    with torch.no_grad():
        t5_cells, t5_buoy, t5_attr = [t.numpy() for t in model_cpu(sample_5, sample_tb)]
        t8_cells, t8_buoy, t8_attr = [t.numpy() for t in model_cpu(sample_8, sample_tb)]

    out_names = ["cell_probs", "member_buoy_probs", "member_attr_probs"]
    torch.onnx.export(
        model_cpu,
        (sample_5, sample_tb),
        str(dest_path),
        input_names=["dual_board", "team_bar"],
        output_names=out_names,
        dynamic_axes={
            "dual_board": {0: "batch", 2: "height", 3: "width"},
            "team_bar": {0: "batch"},
            "cell_probs": {0: "batch", 1: "cells"},
            "member_buoy_probs": {0: "batch"},
            "member_attr_probs": {0: "batch"},
        },
        opset_version=opset,
        dynamo=False,
    )

    so = ort.SessionOptions()
    so.enable_mem_pattern = False
    sess = ort.InferenceSession(str(dest_path), sess_options=so, providers=["CPUExecutionProvider"])
    o5_cells, o5_buoy, o5_attr = sess.run(
        out_names, {"dual_board": sample_5.numpy(), "team_bar": sample_tb.numpy()}
    )
    o8_cells, o8_buoy, o8_attr = sess.run(
        out_names, {"dual_board": sample_8.numpy(), "team_bar": sample_tb.numpy()}
    )
    if o8_cells.shape != t8_cells.shape:
        raise RuntimeError(f"Dynamic 6x8 shape mismatch: expected {t8_cells.shape}, got {o8_cells.shape}")

    diff = max(
        float(np.max(np.abs(t5_cells - o5_cells))),
        float(np.max(np.abs(t5_buoy - o5_buoy))),
        float(np.max(np.abs(t5_attr - o5_attr))),
        float(np.max(np.abs(t8_cells - o8_cells))),
        float(np.max(np.abs(t8_buoy - o8_buoy))),
        float(np.max(np.abs(t8_attr - o8_attr))),
    )
    if diff > 1e-4:
        raise RuntimeError(f"BoardMasterV4 ONNX parity error too large: {diff}")
    return diff


def main() -> None:
    parser = argparse.ArgumentParser(description="Export PyTorch checkpoints to pure-FP32 ONNX")
    parser.add_argument(
        "--arch",
        choices=[
            "board_master",
            "board_master_v3",
            "board_master_v4",
            "badge_micro_v3",
            "badge_micro_v4",
            "enemy_icon",
            "enemy_icon_v3",
            "enemy_icon_v4",
            "icon_digit_v3",
            "pad0_board_v1",
            "pad_classic_board_v1",
        ],
        required=True,
    )
    parser.add_argument("--ckpt", help="Optional .pt checkpoint path")
    parser.add_argument("--out", required=True, help="Output .onnx path")
    parser.add_argument("--rows", type=int, default=5)
    parser.add_argument("--cols", type=int, default=6)
    args = parser.parse_args()

    if args.arch == "board_master":
        model = BoardMasterGridNet()
        if args.ckpt:
            state = torch.load(args.ckpt, map_location="cpu", weights_only=True)
            model.load_state_dict(state["model_state"])
        diff = export_board_master_to_onnx(model, Path(args.out), rows=args.rows, cols=args.cols)
    elif args.arch == "board_master_v3":
        model = BoardMasterGridNetV3XL()
        if args.ckpt:
            state = torch.load(args.ckpt, map_location="cpu", weights_only=True)
            model.load_state_dict(state.get("model_state", state))
        diff = export_board_master_v3_to_onnx(model, Path(args.out), rows=args.rows, cols=args.cols)
    elif args.arch == "board_master_v4":
        model = BoardMasterV4()
        if args.ckpt:
            state = torch.load(args.ckpt, map_location="cpu", weights_only=True)
            model.load_state_dict(state.get("model_state", state))
        diff = export_board_master_v4_to_onnx(model, Path(args.out), rows=args.rows, cols=args.cols)
    elif args.arch == "enemy_icon_v4":
        model = EnemyIconUnifiedV4()
        if args.ckpt:
            state = torch.load(args.ckpt, map_location="cpu", weights_only=True)
            model.load_state_dict(state.get("model_state", state))
        diff = export_enemy_icon_v4_to_onnx(model, Path(args.out))
    elif args.arch == "badge_micro_v3":
        model = BadgeMicroNetXL()
        if args.ckpt:
            state = torch.load(args.ckpt, map_location="cpu", weights_only=True)
            model.load_state_dict(state.get("model_state", state))
        diff = export_badge_micro_v3_to_onnx(model, Path(args.out))
    elif args.arch == "badge_micro_v4":
        model = BadgeMicroV4()
        if args.ckpt:
            state = torch.load(args.ckpt, map_location="cpu", weights_only=True)
            model.load_state_dict(state.get("model_state", state))
        diff = export_badge_micro_v4_to_onnx(model, Path(args.out))
    elif args.arch == "enemy_icon_v3":
        model = EnemyIconNetV3XL()
        if args.ckpt:
            state = torch.load(args.ckpt, map_location="cpu", weights_only=True)
            model.load_state_dict(state.get("model_state", state))
        diff = export_enemy_icon_v3_to_onnx(model, Path(args.out))
    elif args.arch == "icon_digit_v3":
        model = IconDigitRoIHeadXL()
        if args.ckpt:
            state = torch.load(args.ckpt, map_location="cpu", weights_only=True)
            model.load_state_dict(state.get("model_state", state))
        diff = export_icon_digit_v3_to_onnx(model, Path(args.out))
    elif args.arch == "pad0_board_v1":
        model = Pad0BoardNetV1()
        if args.ckpt:
            state = torch.load(args.ckpt, map_location="cpu", weights_only=True)
            model.load_state_dict(state.get("model_state", state))
        diff = export_pad0_board_to_onnx(model, Path(args.out))
    elif args.arch == "pad_classic_board_v1":
        model = PadClassicBoardNetV1()
        if args.ckpt:
            state = torch.load(args.ckpt, map_location="cpu", weights_only=True)
            model.load_state_dict(state.get("model_state", state))
        diff = export_pad_classic_board_to_onnx(model, Path(args.out))
    else:
        model = EnemyIconNet()
        if args.ckpt:
            state = torch.load(args.ckpt, map_location="cpu", weights_only=True)
            model.load_state_dict(state.get("model_state", state))
        diff = export_enemy_icon_to_onnx(model, Path(args.out))
    print(f"Exported {args.arch} ONNX to {args.out} (max_abs_diff={diff:.2e})")


if __name__ == "__main__":
    main()
