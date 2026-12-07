"""
Unified 3-Game Model Factory (`ml/model_factory.py`)
====================================================
Single source of truth mapping every registered `model_key` across all 3 games
(`tos`, `pad0`, `pad_classic`) to its PyTorch architecture builder, active training
checkpoint, frozen base checkpoint, ONNX export routine, and metadata artifact.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import torch.nn as nn

from ml.badge_micro_arch import BadgeMicroNetXL
from ml.badge_micro_v4_arch import BadgeMicroV4
from ml.board_master_v3_arch import BoardMasterGridNetV3XL
from ml.board_master_v4_arch import BoardMasterV4
from ml.enemy_icon_v3_arch import EnemyIconNetV3XL
from ml.enemy_icon_v4_arch import EnemyIconUnifiedV4
from ml.export_onnx import (
    export_badge_micro_v3_to_onnx,
    export_badge_micro_v4_to_onnx,
    export_board_master_v3_to_onnx,
    export_board_master_v4_to_onnx,
    export_enemy_icon_v3_to_onnx,
    export_enemy_icon_v4_to_onnx,
    export_pad0_board_to_onnx,
    export_pad_classic_board_to_onnx,
)
from ml.pad0_board_arch import Pad0BoardNetV1
from ml.pad_classic_board_arch import PadClassicBoardNetV1

REPO_ROOT = Path(__file__).resolve().parents[1]
ASSETS_MODELS_DIR = REPO_ROOT / "android" / "app" / "src" / "main" / "assets" / "models"


@dataclass(frozen=True)
class ModelSpec:
    model_key: str
    game: str
    arch_name: str
    builder: Callable[[], nn.Module]
    exporter: Callable[[nn.Module, Path], float]
    default_train_ckpt: Path
    prod_onnx_path: Path
    prod_meta_path: Path
    run_dir: Path
    base_version: str = "v1"


def _export_board_v3(model: nn.Module, out_path: Path) -> float:
    return float(export_board_master_v3_to_onnx(model, out_path, rows=5, cols=6))


def _export_board_v4(model: nn.Module, out_path: Path) -> float:
    return float(export_board_master_v4_to_onnx(model, out_path, rows=5, cols=6))


MODEL_SPECS: dict[str, ModelSpec] = {
    "tos_board_master_v3": ModelSpec(
        model_key="tos_board_master_v3",
        game="tos",
        arch_name="BoardMasterGridNetV3XL",
        builder=BoardMasterGridNetV3XL,
        exporter=_export_board_v3,
        default_train_ckpt=REPO_ROOT / "ml" / "runs" / "board_master_v3" / "board_master_v3_best.pt",
        prod_onnx_path=ASSETS_MODELS_DIR / "board_master_v3.onnx",
        prod_meta_path=ASSETS_MODELS_DIR / "board_master_meta.json",
        run_dir=REPO_ROOT / "ml" / "runs" / "board_master_v3",
        base_version="v1",
    ),
    "tos_badge_micro_v3": ModelSpec(
        model_key="tos_badge_micro_v3",
        game="tos",
        arch_name="BadgeMicroNetXL",
        builder=BadgeMicroNetXL,
        exporter=export_badge_micro_v3_to_onnx,
        default_train_ckpt=REPO_ROOT / "ml" / "runs" / "badge_micro_v3" / "badge_micro_v3_best.pt",
        prod_onnx_path=ASSETS_MODELS_DIR / "badge_micro_v3.onnx",
        prod_meta_path=ASSETS_MODELS_DIR / "badge_micro_meta.json",
        run_dir=REPO_ROOT / "ml" / "runs" / "badge_micro_v3",
        base_version="v1",
    ),
    "tos_enemy_icon_v3": ModelSpec(
        model_key="tos_enemy_icon_v3",
        game="tos",
        arch_name="EnemyIconNetV3XL",
        builder=EnemyIconNetV3XL,
        exporter=export_enemy_icon_v3_to_onnx,
        default_train_ckpt=REPO_ROOT / "ml" / "runs" / "enemy_icon_v3" / "enemy_icon_v3_best.pt",
        prod_onnx_path=ASSETS_MODELS_DIR / "enemy_icon_v3.onnx",
        prod_meta_path=ASSETS_MODELS_DIR / "enemy_icon_meta.json",
        run_dir=REPO_ROOT / "ml" / "runs" / "enemy_icon_v3",
        base_version="v1",
    ),
    "tos_board_master_v4": ModelSpec(
        model_key="tos_board_master_v4",
        game="tos",
        arch_name="BoardMasterV4",
        builder=BoardMasterV4,
        exporter=_export_board_v4,
        default_train_ckpt=REPO_ROOT / "ml" / "runs" / "board_master_v4" / "board_master_v4_best.pt",
        prod_onnx_path=ASSETS_MODELS_DIR / "board_master_v4.onnx",
        prod_meta_path=ASSETS_MODELS_DIR / "board_master_meta.json",
        run_dir=REPO_ROOT / "ml" / "runs" / "board_master_v4",
        base_version="v1",
    ),
    "tos_badge_micro_v4": ModelSpec(
        model_key="tos_badge_micro_v4",
        game="tos",
        arch_name="BadgeMicroV4",
        builder=BadgeMicroV4,
        exporter=export_badge_micro_v4_to_onnx,
        default_train_ckpt=REPO_ROOT / "ml" / "runs" / "badge_micro_v4" / "badge_micro_v4_best.pt",
        prod_onnx_path=ASSETS_MODELS_DIR / "badge_micro_v4.onnx",
        prod_meta_path=ASSETS_MODELS_DIR / "badge_micro_meta.json",
        run_dir=REPO_ROOT / "ml" / "runs" / "badge_micro_v4",
        base_version="v1",
    ),
    "tos_enemy_icon_v4": ModelSpec(
        model_key="tos_enemy_icon_v4",
        game="tos",
        arch_name="EnemyIconUnifiedV4",
        builder=EnemyIconUnifiedV4,
        exporter=export_enemy_icon_v4_to_onnx,
        default_train_ckpt=REPO_ROOT / "ml" / "runs" / "enemy_icon_v4" / "enemy_icon_v4_best.pt",
        prod_onnx_path=ASSETS_MODELS_DIR / "enemy_icon_v4.onnx",
        prod_meta_path=ASSETS_MODELS_DIR / "enemy_icon_meta.json",
        run_dir=REPO_ROOT / "ml" / "runs" / "enemy_icon_v4",
        base_version="v1",
    ),
    "pad0_board_v1": ModelSpec(
        model_key="pad0_board_v1",
        game="pad0",
        arch_name="Pad0BoardNetV1",
        builder=Pad0BoardNetV1,
        exporter=export_pad0_board_to_onnx,
        default_train_ckpt=REPO_ROOT / "ml" / "runs" / "pad0_board_v1" / "pad0_board_v1_best.pt",
        prod_onnx_path=ASSETS_MODELS_DIR / "pad0_board_v1.onnx",
        prod_meta_path=ASSETS_MODELS_DIR / "pad0_board_meta.json",
        run_dir=REPO_ROOT / "ml" / "runs" / "pad0_board_v1",
        base_version="v1",
    ),
    "pad_classic_board_v1": ModelSpec(
        model_key="pad_classic_board_v1",
        game="pad_classic",
        arch_name="PadClassicBoardNetV1",
        builder=PadClassicBoardNetV1,
        exporter=export_pad_classic_board_to_onnx,
        default_train_ckpt=REPO_ROOT / "ml" / "runs" / "pad_classic_board_v1" / "pad_classic_board_v1_best.pt",
        prod_onnx_path=ASSETS_MODELS_DIR / "pad_classic_board_v1.onnx",
        prod_meta_path=ASSETS_MODELS_DIR / "pad_classic_board_meta.json",
        run_dir=REPO_ROOT / "ml" / "runs" / "pad_classic_board_v1",
        base_version="v1",
    ),
}


def get_model_spec(model_key: str) -> ModelSpec:
    if model_key not in MODEL_SPECS:
        raise KeyError(f"Unknown model_key '{model_key}'. Valid keys: {sorted(MODEL_SPECS.keys())}")
    return MODEL_SPECS[model_key]


def list_model_keys(game: str | None = None) -> list[str]:
    if not game or game == "all":
        return list(MODEL_SPECS.keys())
    return [k for k, v in MODEL_SPECS.items() if v.game == game]
