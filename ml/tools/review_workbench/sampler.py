"""
Dual-Mode Sampling & Live ONNX Prediction Engine for the 3-Game Review Workbench
================================================================================
Supports ALL 3 games (`tos`, `pad0`, `pad_classic`):
  - `--mode random`    : Unbiased random blind audit from unreviewed real corpus assets
  - `--mode uncertain` : Active Learning uncertainty mining (ranks lowest-margin /
                         highest-entropy / head-disagreement frames first!)
"""

from __future__ import annotations

import json
from pathlib import Path
import random
from typing import Any

import numpy as np
import onnxruntime as ort
from PIL import Image

from ml.enemy_icon_v3_arch import ENEMY_ICON_V3_CLASSES, STRIP_V3_H, STRIP_V3_W
from ml.model_factory import ASSETS_MODELS_DIR
from ml.pad0_schema import PAD0_ELEMENT_NAMES, PAD0_FLAG_NAMES, PAD0_SLICE_ELEMENT, PAD0_SLICE_FLAGS
from ml.pad_classic_schema import (
    PAD_CLASSIC_ELEMENT_NAMES,
    PAD_CLASSIC_FLAG_NAMES,
    PAD_CLASSIC_SLICE_ELEMENT,
    PAD_CLASSIC_SLICE_FLAGS,
)
from ml.schema import (
    ELEMENT_NAMES,
    HAZARD_NAMES,
    RACE_NAMES,
    SLICE_ELEMENT,
    SLICE_HAZARDS,
    SLICE_RACE,
    SLICE_TILE_OVERLAY,
    SLICE_VARIANT,
    TILE_OVERLAY_NAMES,
    VARIANT_NAMES,
)
from ml.tools.corpus_registry import CorpusRegistry, VALID_GAMES


def _load_dual_board_tensor(board_a_path: str, board_b_path: str, cols: int, rows: int) -> np.ndarray:
    im_a = Image.open(board_a_path).convert("RGB").resize((cols * 64, rows * 64), Image.BILINEAR)
    p_b = Path(board_b_path) if board_b_path else Path(board_a_path)
    im_b = Image.open(p_b if p_b.is_file() else board_a_path).convert("RGB").resize((cols * 64, rows * 64), Image.BILINEAR)
    a = np.asarray(im_a, dtype=np.float32).transpose(2, 0, 1) / 255.0
    b = np.asarray(im_b, dtype=np.float32).transpose(2, 0, 1) / 255.0
    return np.concatenate([a, b], axis=0)[None, ...].astype(np.float32)


class MultiGameModelPredictor:
    """Runs active ONNX models for a single game and computes per-cell predictions + uncertainty."""

    def __init__(self, game: str, model_onnx: Path | None = None) -> None:
        if game not in VALID_GAMES:
            raise ValueError(f"Unsupported game: {game}")
        self.game = game
        so = ort.SessionOptions()
        so.intra_op_num_threads = 4
        so.enable_mem_pattern = False

        if game == "tos":
            bm_path = model_onnx or (ASSETS_MODELS_DIR / "board_master_v4.onnx")
            if not bm_path.is_file():
                bm_path = ASSETS_MODELS_DIR / "board_master_v3.onnx"
            meta_p = ASSETS_MODELS_DIR / "board_master_meta.json"
            self.board_model_name = bm_path.name
            self.board_sess = ort.InferenceSession(str(bm_path), sess_options=so, providers=["CPUExecutionProvider"]) if bm_path.is_file() else None
            self.board_meta = json.loads(meta_p.read_text(encoding="utf-8")) if meta_p.is_file() else {}

            ei_path = ASSETS_MODELS_DIR / "enemy_icon_v4.onnx"
            if not ei_path.is_file():
                ei_path = ASSETS_MODELS_DIR / "enemy_icon_v3.onnx"
            ei_meta_p = ASSETS_MODELS_DIR / "enemy_icon_meta.json"
            self.icon_sess = ort.InferenceSession(str(ei_path), sess_options=so, providers=["CPUExecutionProvider"]) if ei_path.is_file() else None
            self.icon_meta = json.loads(ei_meta_p.read_text(encoding="utf-8")) if ei_meta_p.is_file() else {}
        elif game == "pad0":
            p = model_onnx or (ASSETS_MODELS_DIR / "pad0_board_v1.onnx")
            m = ASSETS_MODELS_DIR / "pad0_board_meta.json"
            self.board_model_name = p.name
            self.board_sess = ort.InferenceSession(str(p), sess_options=so, providers=["CPUExecutionProvider"]) if p.is_file() else None
            self.board_meta = json.loads(m.read_text(encoding="utf-8")) if m.is_file() else {}
            self.icon_sess = None
            self.icon_meta = {}
        else:
            p = model_onnx or (ASSETS_MODELS_DIR / "pad_classic_board_v1.onnx")
            m = ASSETS_MODELS_DIR / "pad_classic_board_meta.json"
            self.board_model_name = p.name
            self.board_sess = ort.InferenceSession(str(p), sess_options=so, providers=["CPUExecutionProvider"]) if p.is_file() else None
            self.board_meta = json.loads(m.read_text(encoding="utf-8")) if m.is_file() else {}
            self.icon_sess = None
            self.icon_meta = {}

    def schema_info(self) -> dict[str, Any]:
        if self.game == "tos":
            return {
                "game": "tos",
                "elements": list(ELEMENT_NAMES),
                "variants": list(VARIANT_NAMES),
                "races": list(RACE_NAMES),
                "flags": list(HAZARD_NAMES) + list(TILE_OVERLAY_NAMES),
                "icon_classes": list(ENEMY_ICON_V3_CLASSES),
            }
        if self.game == "pad0":
            return {
                "game": "pad0",
                "elements": list(PAD0_ELEMENT_NAMES),
                "variants": [],
                "races": [],
                "flags": list(PAD0_FLAG_NAMES),
                "icon_classes": [],
            }
        return {
            "game": "pad_classic",
            "elements": list(PAD_CLASSIC_ELEMENT_NAMES),
            "variants": [],
            "races": [],
            "flags": list(PAD_CLASSIC_FLAG_NAMES),
            "icon_classes": [],
        }

    def predict_asset(self, asset: dict[str, Any]) -> dict[str, Any]:
        cols = int(asset.get("cols", 6))
        rows = int(asset.get("rows", 5))
        board_a = str(asset.get("board_a_path", ""))
        board_b = str(asset.get("board_b_path", "")) or board_a

        cells: list[dict[str, Any]] = []
        uncertainty = 0.0
        low_conf_cells: list[int] = []
        icons_pred: list[dict[str, Any]] = []

        if self.board_sess is not None and board_a and Path(board_a).is_file():
            x6 = _load_dual_board_tensor(board_a, board_b, cols=cols, rows=rows)
            in_name = self.board_sess.get_inputs()[0].name
            outs = self.board_sess.run(None, {in_name: x6})
            probs = outs[0][0]  # [R*C, D]
            probs_real = outs[1][0] if len(outs) >= 2 and outs[1].shape == outs[0].shape else None

            if self.game == "tos":
                cells, uncertainty, low_conf_cells = self._decode_tos_cells(probs, probs_real)
            elif self.game == "pad0":
                cells, uncertainty, low_conf_cells = self._decode_pad_cells(
                    probs, PAD0_ELEMENT_NAMES, PAD0_FLAG_NAMES, PAD0_SLICE_ELEMENT, PAD0_SLICE_FLAGS
                )
            else:
                cells, uncertainty, low_conf_cells = self._decode_pad_cells(
                    probs,
                    PAD_CLASSIC_ELEMENT_NAMES,
                    PAD_CLASSIC_FLAG_NAMES,
                    PAD_CLASSIC_SLICE_ELEMENT,
                    PAD_CLASSIC_SLICE_FLAGS,
                )

        hud_path = str(asset.get("hud_path", ""))
        if self.game == "tos" and self.icon_sess is not None and hud_path and Path(hud_path).is_file():
            icons_pred, icon_unc = self._predict_tos_icons(hud_path)
            uncertainty = max(uncertainty, icon_unc)

        return {
            "model_version": self.board_model_name,
            "cols": cols,
            "rows": rows,
            "uncertainty": round(float(uncertainty), 4),
            "low_conf_cells": low_conf_cells,
            "cells": cells,
            "icons": icons_pred,
        }

    def _decode_tos_cells(
        self, probs: np.ndarray, probs_real: np.ndarray | None
    ) -> tuple[list[dict[str, Any]], float, list[int]]:
        haz_ths = self.board_meta.get("hazard_thresholds", {})
        ovl_ths = self.board_meta.get("tile_overlay_thresholds", {})
        cells: list[dict[str, Any]] = []
        unc_vals: list[float] = []
        low_cells: list[int] = []

        for idx in range(probs.shape[0]):
            p = probs[idx]
            el_p = p[SLICE_ELEMENT[0] : SLICE_ELEMENT[1]]
            el_i = int(np.argmax(el_p))
            el_conf = float(el_p[el_i])

            va_p = p[SLICE_VARIANT[0] : SLICE_VARIANT[1]]
            va_i = int(np.argmax(va_p))
            ra_p = p[SLICE_RACE[0] : SLICE_RACE[1]]
            ra_i = int(np.argmax(ra_p))

            active_flags: list[str] = []
            for hi, hname in enumerate(HAZARD_NAMES):
                th = float(haz_ths.get(hname, 0.55))
                if float(p[SLICE_HAZARDS[0] + hi]) >= th:
                    active_flags.append(hname)
            for oi, oname in enumerate(TILE_OVERLAY_NAMES):
                th = float(ovl_ths.get(oname, 0.55))
                if float(p[SLICE_TILE_OVERLAY[0] + oi]) >= th:
                    active_flags.append(oname)

            # Disagreement bonus when dual-head V4 is active
            head_disagree = 0.0
            if probs_real is not None:
                pr_el = int(np.argmax(probs_real[idx, SLICE_ELEMENT[0] : SLICE_ELEMENT[1]]))
                if pr_el != el_i:
                    head_disagree = 0.45

            cell_unc = max(1.0 - el_conf, head_disagree)
            unc_vals.append(cell_unc)
            if cell_unc >= 0.22:
                low_cells.append(idx)

            cells.append(
                {
                    "idx": idx,
                    "element": ELEMENT_NAMES[el_i],
                    "element_conf": round(el_conf, 3),
                    "variant": VARIANT_NAMES[va_i],
                    "race": RACE_NAMES[ra_i],
                    "flags": active_flags,
                    "uncertain": cell_unc >= 0.22,
                }
            )
        board_unc = float(max(unc_vals)) if unc_vals else 0.0
        return cells, board_unc, low_cells

    def _decode_pad_cells(
        self,
        probs: np.ndarray,
        elem_names: list[str],
        flag_names: list[str],
        sl_elem: tuple[int, int],
        sl_flags: tuple[int, int],
    ) -> tuple[list[dict[str, Any]], float, list[int]]:
        flag_ths = self.board_meta.get("flag_thresholds", {})
        cells: list[dict[str, Any]] = []
        unc_vals: list[float] = []
        low_cells: list[int] = []
        for idx in range(probs.shape[0]):
            p = probs[idx]
            el_p = p[sl_elem[0] : sl_elem[1]]
            el_i = int(np.argmax(el_p))
            el_conf = float(el_p[el_i])

            active_flags: list[str] = []
            flag_border_unc = 0.0
            for fi, fname in enumerate(flag_names):
                fp = float(p[sl_flags[0] + fi])
                th = float(flag_ths.get(fname, 0.50))
                if fp >= th:
                    active_flags.append(fname)
                if abs(fp - th) < 0.14:
                    flag_border_unc = max(flag_border_unc, 0.35 - abs(fp - th))

            cell_unc = max(1.0 - el_conf, flag_border_unc)
            unc_vals.append(cell_unc)
            if cell_unc >= 0.22:
                low_cells.append(idx)

            cells.append(
                {
                    "idx": idx,
                    "element": elem_names[el_i],
                    "element_conf": round(el_conf, 3),
                    "variant": "",
                    "race": "",
                    "flags": active_flags,
                    "uncertain": cell_unc >= 0.22,
                }
            )
        board_unc = float(max(unc_vals)) if unc_vals else 0.0
        return cells, board_unc, low_cells

    def _predict_tos_icons(self, hud_path: str) -> tuple[list[dict[str, Any]], float]:
        assert self.icon_sess is not None
        in_spec = self.icon_sess.get_inputs()[0]
        in_shape = in_spec.shape
        ih = int(in_shape[2]) if isinstance(in_shape[2], int) else STRIP_V3_H
        iw = int(in_shape[3]) if isinstance(in_shape[3], int) else STRIP_V3_W
        im = Image.open(hud_path).convert("RGB").resize((iw, ih), Image.BILINEAR)
        x = (np.asarray(im, dtype=np.float32).transpose(2, 0, 1) / 255.0)[None, ...]
        outs = self.icon_sess.run(None, {in_spec.name: x})
        ths = self.icon_meta.get("class_thresholds", {})

        # Supports both V3 (5 outputs) and future V4 unified outputs gracefully
        det_boxes = outs[1][0]
        det_scores = outs[2][0]
        det_classes = outs[3][0]
        icons: list[dict[str, Any]] = []
        max_unc = 0.0
        for k in range(len(det_scores)):
            sc = float(det_scores[k])
            ci = int(det_classes[k])
            if ci < 0 or ci >= len(ENEMY_ICON_V3_CLASSES):
                continue
            cname = ENEMY_ICON_V3_CLASSES[ci]
            th = float(ths.get(cname, 0.55))
            if sc < max(0.28, th - 0.15):
                continue
            border = max(0.0, 0.45 - abs(sc - th))
            max_unc = max(max_unc, border)
            icons.append(
                {
                    "slot": k,
                    "class_id": cname,
                    "score": round(sc, 3),
                    "threshold": round(th, 3),
                    "above_thresh": sc >= th,
                    "bbox_norm": [round(float(v), 4) for v in det_boxes[k].tolist()],
                }
            )
        return icons, max_unc


def build_review_queue(
    registry: CorpusRegistry,
    predictor: MultiGameModelPredictor,
    mode: str = "random",
    limit: int = 30,
    batch_id: str | None = None,
    seed: int = 42,
    scan_pool: int = 120,
) -> list[dict[str, Any]]:
    """
    Samples up to `limit` unreviewed assets from `registry` using either:
      - `mode="random"`    : uniform random blind sample
      - `mode="uncertain"` : Active Learning uncertainty ranking over `scan_pool` candidates
    """
    if mode not in ("random", "uncertain"):
        raise ValueError(f"Unsupported review sampling mode: {mode}")

    pool = registry.query_assets(
        review_status="unreviewed",
        batch_id=batch_id,
        limit=max(limit, scan_pool) if mode == "uncertain" else max(limit * 4, 200),
    )
    # Only keep assets whose board file exists on disk
    valid_pool = [a for a in pool if a.get("board_a_path") and Path(a["board_a_path"]).is_file()]
    if not valid_pool:
        return []

    rng = random.Random(seed)
    if mode == "random":
        rng.shuffle(valid_pool)
        chosen = valid_pool[:limit]
        queue = []
        for a in chosen:
            pred = predictor.predict_asset(a)
            queue.append({"asset": a, "prediction": pred})
        return queue

    # Active Learning (`uncertain`): score up to `scan_pool` shuffled candidates, return highest uncertainty first!
    rng.shuffle(valid_pool)
    candidates = valid_pool[:scan_pool]
    scored = []
    for a in candidates:
        pred = predictor.predict_asset(a)
        scored.append({"asset": a, "prediction": pred})
    scored.sort(key=lambda item: float(item["prediction"].get("uncertainty", 0.0)), reverse=True)
    return scored[:limit]
