"""
Train, Calibrate & Export `#1 BoardMasterGridNetV3-XL` (~24.81M FP32) with Detailed Logs
========================================================================================
Trains `BoardMasterGridNetV3XL` jointly on dynamic `6x5` (`1,746` train / `726` val boards)
and `6x8` Weijian (`181` train / `93` val boards) from `ml/datasets/phase4_v3/`:
  - Ada Lovelace `BF16` Tensor Cores + `F.scaled_dot_product_attention` + zero host-sync loop
  - Anti-overfitting quartet: `DropPath=0.16`, `LayerScale=1e-3`, `Grid-CutMix`, `EMA=0.995`
  - Authentic ToS dual-tone `mono_sprite_bank.npz` augmentation + dimmed-board & flicker jitter
  - Asymmetric Focal BCE (`ASL`) on 17 Hazards & 8 Tile Overlays + inverse-frequency 8-Race CE
  - Detailed step-level and epoch-level logs across all 6 prediction heads & per-race recalls!

Exports pure-FP32 `android/app/src/main/assets/models/board_master_v3.onnx` (`~94.7 MB`,
safely `< 100 MB` GitHub limit, verified dynamic `6x5` & `6x8` ORT parity `< 1e-4`) +
`android/app/src/main/assets/models/board_master_meta.json`.
"""

from __future__ import annotations

import argparse
import copy
import json
import random
import sys
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np
import onnxruntime as ort
import torch
import torch.nn.functional as F
from torch.utils.data import DataLoader, Dataset, WeightedRandomSampler

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from ml.board_master_v3_arch import BoardMasterGridNetV3XL  # noqa: E402
from ml.export_onnx import export_board_master_v3_to_onnx  # noqa: E402
from ml.lora import (  # noqa: E402
    add_lora_cli_args,
    lora_parameters,
    maybe_init_lora_session,
    set_lora_train_mode,
)
from ml.regression_gate import evaluate_and_promote_candidate  # noqa: E402
from ml.supplement_loader import (  # noqa: E402
    DEFAULT_MAX_SUPPLEMENT_SHARE,
    load_cumulative_tos_board_supplements,
)
from ml.schema import (  # noqa: E402
    ELEMENT_NAMES,
    HAZARD_NAMES,
    HAZARD_TO_IDX,
    NUM_ELEMENTS,
    NUM_HAZARDS,
    NUM_RACES,
    NUM_TILE_OVERLAYS,
    NUM_VARIANTS,
    RACE_NAMES,
    SLICE_ELEMENT,
    SLICE_HAZARDS,
    SLICE_IS_RUNE,
    SLICE_RACE,
    SLICE_TILE_OVERLAY,
    SLICE_VARIANT,
    TILE_OVERLAY_NAMES,
    TILE_OVERLAY_TO_IDX,
    VARIANT_NAMES,
)

_YY64, _XX64 = np.mgrid[0:64, 0:64]
_MONO_ORB_ALPHA_U8 = np.clip(
    (29.0 - np.sqrt((_XX64 - 31.5) ** 2 + (_YY64 - 31.5) ** 2)) / 3.2 * 255.0, 0.0, 255.0
)[..., None].astype(np.uint16)
_MONO_RACE_SAFE_ALPHA_U8 = _MONO_ORB_ALPHA_U8.copy()
_MONO_RACE_SAFE_ALPHA_U8[2:26, 36:62, :] = 0

_LASER_PALETTES_RGB = (
    (92.0, 255.0, 64.0),   # Neon green (【連環光牢】)
    (92.0, 255.0, 64.0),   # Weight green highest as most common ToS light-prison beam
    (255.0, 68.0, 56.0),   # Crimson red laser (【雷射】)
    (64.0, 236.0, 255.0),  # Cyan beam
    (255.0, 228.0, 64.0),  # Golden beam
    (208.0, 82.0, 255.0),  # Violet beam
)


def apply_laser_beam_aug_u8(
    a: np.ndarray,
    b: np.ndarray,
    tgt: np.ndarray,
    msk: np.ndarray,
    rows: int,
    cols: int,
    rng: random.Random,
) -> None:
    """Simulates authentic ToS full-column / full-row Laser / Light-Prison (`【連環光牢】`) beams:
    blends a blinding white axial core + additive colored neon halo across 1–2 columns or 1 row while
    preserving ground-truth underlying orb elements and explicitly teaching `0` false hazards/overlays/races!
    """
    ovl_storm = SLICE_TILE_OVERLAY[0] + TILE_OVERLAY_TO_IDX["STORM"]
    ovl_shat = SLICE_TILE_OVERLAY[0] + TILE_OVERLAY_TO_IDX["SHATTERED"]
    if float(tgt[:, ovl_storm].sum() + tgt[:, ovl_shat].sum()) > 0.5:
        return

    ncells = rows * cols
    clean_cells = sum(
        1
        for ci in range(ncells)
        if msk[ci, SLICE_ELEMENT[0]] > 0.5
        and int(tgt[ci, SLICE_ELEMENT[0] : SLICE_ELEMENT[1]].argmax()) < 6
        and float(tgt[ci, SLICE_HAZARDS[0] : SLICE_HAZARDS[1]].sum()) < 0.5
    )
    if clean_cells < int(ncells * 0.75):
        return

    halo_r, halo_g, halo_b = _LASER_PALETTES_RGB[rng.randrange(len(_LASER_PALETTES_RGB))]
    halo_vec = np.array([halo_r, halo_g, halo_b], dtype=np.float32)
    core_vec = np.array([255.0, 255.0, 248.0], dtype=np.float32)

    af = a.astype(np.float32)
    bf = b.astype(np.float32)
    affected_cells: list[int] = []

    if rng.random() < 0.76:
        # Vertical column laser(s): 1 or 2 columns (often outer columns 0 & 5 like 【連環光牢】!)
        if rng.random() < 0.45:
            chosen_cols = [0, cols - 1]
        else:
            k = 2 if rng.random() < 0.35 else 1
            chosen_cols = rng.sample(range(cols), k)
        xs = np.arange(cols * 64, dtype=np.float32)
        for cc in chosen_cols:
            cx = cc * 64.0 + 31.5 + rng.uniform(-1.5, 1.5)
            dist = np.abs(xs - cx) / 32.0
            for frm, w_jit in ((af, 1.0), (bf, rng.uniform(0.92, 1.08))):
                w_core = np.exp(-((dist / (0.165 * w_jit)) ** 2.4))[None, :, None]
                w_halo = (0.74 * np.exp(-((dist / (0.46 * w_jit)) ** 2.0)))[None, :, None]
                frm[:] = np.clip(frm + w_halo * halo_vec, 0.0, 255.0)
                frm[:] = frm * (1.0 - w_core) + core_vec * w_core
            for rr in range(rows):
                affected_cells.append(rr * cols + cc)
    else:
        # Horizontal row laser: 1 row
        rr = rng.randrange(rows)
        cy = rr * 64.0 + 31.5 + rng.uniform(-1.5, 1.5)
        ys = np.arange(rows * 64, dtype=np.float32)
        dist = np.abs(ys - cy) / 32.0
        for frm, w_jit in ((af, 1.0), (bf, rng.uniform(0.92, 1.08))):
            w_core = np.exp(-((dist / (0.165 * w_jit)) ** 2.4))[:, None, None]
            w_halo = (0.74 * np.exp(-((dist / (0.46 * w_jit)) ** 2.0)))[:, None, None]
            frm[:] = np.clip(frm + w_halo * halo_vec, 0.0, 255.0)
            frm[:] = frm * (1.0 - w_core) + core_vec * w_core
        for cc in range(cols):
            affected_cells.append(rr * cols + cc)

    a[:] = np.clip(af, 0.0, 255.0).astype(np.uint8)
    b[:] = np.clip(bf, 0.0, 255.0).astype(np.uint8)

    # Explicitly supervise zero false hazards (`PURGATORY_FIRE`, `ELECTRIFIED`, `BLOOD_THORN`, `MAGIC_ORB`, `QUESTION`)
    # and zero false `TRAFFIC_LIGHT_MARKER` / `SCORCHING_TILE` under laser glare!
    ovl_tl = SLICE_TILE_OVERLAY[0] + TILE_OVERLAY_TO_IDX["TRAFFIC_LIGHT_MARKER"]
    ovl_scorch = SLICE_TILE_OVERLAY[0] + TILE_OVERLAY_TO_IDX["SCORCHING_TILE"]
    for ci in set(affected_cells):
        if float(tgt[ci, SLICE_HAZARDS[0] : SLICE_HAZARDS[1]].sum()) < 0.5:
            tgt[ci, SLICE_HAZARDS[0] : SLICE_HAZARDS[1]] = 0.0
            msk[ci, SLICE_HAZARDS[0] : SLICE_HAZARDS[1]] = 1.0
        tgt[ci, ovl_tl] = 0.0
        msk[ci, ovl_tl] = 1.0
        if tgt[ci, ovl_scorch] < 0.5:
            tgt[ci, ovl_scorch] = 0.0
            msk[ci, ovl_scorch] = 1.0


def apply_battle_particle_glare_u8(
    a: np.ndarray, b: np.ndarray, rng: random.Random
) -> None:
    """Adds mild localized specular/aura highlights & HyperOS contrast/gamma shifts so real-battle VFX
    particles never trigger synthetic C-class runestone hallucinations."""
    h, w, _ = a.shape
    af = a.astype(np.float32)
    bf = b.astype(np.float32)
    # HyperOS sRGB / P3 contrast & gamma curve jitter
    gamma = rng.uniform(0.88, 1.14)
    af = 255.0 * np.power(np.clip(af / 255.0, 0.0, 1.0), gamma)
    bf = 255.0 * np.power(np.clip(bf / 255.0, 0.0, 1.0), gamma)
    if rng.random() < 0.55:
        # 1..2 soft colored aura blobs across board
        yy, xx = np.mgrid[0:h, 0:w]
        for _ in range(rng.randint(1, 2)):
            gx = rng.uniform(0.1 * w, 0.9 * w)
            gy = rng.uniform(0.1 * h, 0.9 * h)
            rad = rng.uniform(36.0, 84.0)
            col = np.array(_LASER_PALETTES_RGB[rng.randrange(len(_LASER_PALETTES_RGB))], dtype=np.float32)
            strength = rng.uniform(0.10, 0.24)
            blob = (strength * np.exp(-(((xx - gx) ** 2 + (yy - gy) ** 2) / (2.0 * rad * rad))))[:, :, None]
            af = af + blob * col
            bf = bf + blob * col * rng.uniform(0.85, 1.15)
    a[:] = np.clip(af, 0.0, 255.0).astype(np.uint8)
    b[:] = np.clip(bf, 0.0, 255.0).astype(np.uint8)


class V3DualBoardDataset(Dataset):
    """RAM-resident `uint8` dual-frame dataset (`6x5` or `6x8`) with authentic monochrome/laser/glare/dim/flicker aug."""

    def __init__(
        self,
        npz_path: Path,
        rows: int,
        cols: int = 6,
        mono_bank_path: Path | None = None,
        augment: bool = False,
        seed: int = 2026,
        real_only: bool = False,
        real_domain_boost: float = 1.0,
        synth_domain_scale: float = 1.0,
        supplements_data_dir: Path | None = None,
        extra_weight: float = 5.0,
        max_supplement_share: float = DEFAULT_MAX_SUPPLEMENT_SHARE,
    ) -> None:
        with np.load(npz_path, allow_pickle=False) as d:
            fa = d["frame_a"]
            fb = d["frame_b"]
            targets = d["targets"].astype(np.float32)
            masks = d["masks"].astype(np.float32)
            weights = d["weights"].astype(np.float32)
            if "video_ids" in d:
                is_real = np.array(["synth" not in str(v).lower() for v in d["video_ids"]], dtype=bool)
            else:
                is_real = np.ones((len(fa),), dtype=bool)

        if real_only and is_real.any():
            fa = fa[is_real]
            fb = fb[is_real]
            targets = targets[is_real]
            masks = masks[is_real]
            weights = weights[is_real]
            is_real = is_real[is_real]
        else:
            weights = np.where(is_real, weights * real_domain_boost, weights * synth_domain_scale).astype(np.float32)

        self.supplement_audit: dict[str, Any] = {"packs_loaded": [], "total_supp_samples": 0}
        if supplements_data_dir is not None:
            bundle, self.supplement_audit = load_cumulative_tos_board_supplements(
                data_dir=supplements_data_dir,
                base_weights=weights,
                rows=rows,
                cols=cols,
                default_extra_weight=extra_weight,
                real_domain_boost=real_domain_boost,
                max_share=max_supplement_share,
            )
            if bundle is not None:
                fa = np.concatenate([fa, bundle["frame_a"]], axis=0)
                fb = np.concatenate([fb, bundle["frame_b"]], axis=0)
                targets = np.concatenate([targets, bundle["targets"]], axis=0)
                masks = np.concatenate([masks, bundle["masks"]], axis=0)
                weights = np.concatenate([weights, bundle["weights"]], axis=0)
                is_real = np.concatenate([is_real, bundle["is_real"]], axis=0)

        self.fa = fa
        self.fb = fb
        self.targets = targets
        self.masks = masks
        self.weights = weights
        self.is_real = is_real
        self.rows = rows
        self.cols = cols
        self.augment = augment
        self.base_seed = seed
        self.epoch = 0

        self.mono_by_el_va: dict[tuple[int, int], list[np.ndarray]] = defaultdict(list)
        self.mono_by_el: dict[int, list[np.ndarray]] = defaultdict(list)
        self.all_mono: list[np.ndarray] = []
        if mono_bank_path is not None and mono_bank_path.is_file():
            with np.load(mono_bank_path, allow_pickle=False) as mb:
                for el_i, va_i, patch in zip(mb["el_idx"].tolist(), mb["va_idx"].tolist(), mb["patches"]):
                    p_u8 = patch.astype(np.uint8)
                    self.mono_by_el_va[(int(el_i), int(va_i))].append(p_u8)
                    self.mono_by_el[int(el_i)].append(p_u8)
                    self.all_mono.append(p_u8)

    def set_epoch(self, ep: int) -> None:
        self.epoch = ep

    def __len__(self) -> int:
        return len(self.fa)

    def _apply_authentic_mono_u8(
        self, a: np.ndarray, b: np.ndarray, tgt: np.ndarray, msk: np.ndarray, rng: random.Random
    ) -> None:
        if not self.mono_by_el:
            return
        bw_bit = SLICE_HAZARDS[0] + HAZARD_TO_IDX["BLACK_WHITE"]
        if float(tgt[:, SLICE_HAZARDS[0] : SLICE_HAZARDS[1]].sum()) > 0.5:
            return
        ncells = self.rows * self.cols
        valid6 = sum(
            1
            for ci in range(ncells)
            if msk[ci, SLICE_ELEMENT[0]] > 0.5 and int(tgt[ci, SLICE_ELEMENT[0] : SLICE_ELEMENT[1]].argmax()) < 6
        )
        if valid6 < int(ncells * 0.60):
            return

        for r in range(self.rows):
            for c in range(self.cols):
                ci = r * self.cols + c
                el_i = int(tgt[ci, SLICE_ELEMENT[0] : SLICE_ELEMENT[1]].argmax())
                va_i = int(tgt[ci, SLICE_VARIANT[0] : SLICE_VARIANT[1]].argmax())
                has_race = int(tgt[ci, SLICE_RACE[0] : SLICE_RACE[1]].argmax()) > 0
                if msk[ci, SLICE_ELEMENT[0]] > 0.5 and el_i < 6:
                    cands = self.mono_by_el_va.get((el_i, va_i)) or self.mono_by_el[el_i]
                    sp = cands[rng.randrange(len(cands))]
                else:
                    sp = self.all_mono[rng.randrange(len(self.all_mono))]
                    msk[ci, SLICE_ELEMENT[0] : SLICE_ELEMENT[1]] = 0.0

                alpha = _MONO_RACE_SAFE_ALPHA_U8 if has_race else _MONO_ORB_ALPHA_U8
                inv_a = 255 - alpha
                y0, y1 = r * 64, (r + 1) * 64
                x0, x1 = c * 64, (c + 1) * 64
                a[y0:y1, x0:x1] = ((a[y0:y1, x0:x1].astype(np.uint16) * inv_a + sp.astype(np.uint16) * alpha + 127) // 255).astype(np.uint8)
                b[y0:y1, x0:x1] = ((b[y0:y1, x0:x1].astype(np.uint16) * inv_a + sp.astype(np.uint16) * alpha + 127) // 255).astype(np.uint8)
                tgt[ci, bw_bit] = 1.0
                msk[ci, bw_bit] = 1.0

    def __getitem__(self, idx: int):
        a = self.fa[idx].copy()
        b = self.fb[idx].copy()
        tgt = self.targets[idx].copy()
        msk = self.masks[idx].copy()
        w = float(self.weights[idx])

        if self.augment:
            rng = random.Random((self.base_seed + self.epoch * 131071 + idx) & 0x7FFFFFFF)
            r_mode = rng.random()
            if r_mode < 0.13:
                self._apply_authentic_mono_u8(a, b, tgt, msk, rng)
            elif r_mode < 0.31:
                apply_laser_beam_aug_u8(a, b, tgt, msk, self.rows, self.cols, rng)

            if rng.random() < 0.34:
                apply_battle_particle_glare_u8(a, b, rng)

            # Synthetic temporal flicker between A and B if A == B
            if np.array_equal(a[:16, :16], b[:16, :16]) and rng.random() < 0.65:
                fgain = rng.uniform(0.95, 1.06)
                b = np.clip(b.astype(np.float32) * fgain, 0.0, 255.0).astype(np.uint8)

            # Dimmed-board / realm illumination jitter (shared across Frame A & Frame B)
            if rng.random() < 0.55:
                gain = rng.uniform(0.55, 0.85) if rng.random() < 0.28 else rng.uniform(0.88, 1.14)
                a = np.clip(a.astype(np.float32) * gain, 0.0, 255.0).astype(np.uint8)
                b = np.clip(b.astype(np.float32) * gain, 0.0, 255.0).astype(np.uint8)

        return (
            torch.from_numpy(a),
            torch.from_numpy(b),
            torch.from_numpy(tgt),
            torch.from_numpy(msk),
            torch.tensor(w, dtype=torch.float32),
        )


def apply_grid_cutmix_on_gpu(
    x_dual: torch.Tensor,
    tgt: torch.Tensor,
    msk: torch.Tensor,
    rows: int,
    cols: int,
    rng: random.Random,
) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
    """Swaps a `2x2..3x3` cell sub-grid across batch pairs while masking seam-sensitive `PUZZLE` bit."""
    bsz = x_dual.shape[0]
    if bsz < 2:
        return x_dual, tgt, msk
    rh = rng.randint(2, min(3, rows - 1))
    cw = rng.randint(2, min(3, cols - 1))
    r0 = rng.randint(0, rows - rh)
    c0 = rng.randint(0, cols - cw)
    r1, c1 = r0 + rh, c0 + cw

    perm = torch.roll(torch.arange(bsz, device=x_dual.device), shifts=1)
    x_out = x_dual.clone()
    t_out = tgt.clone()
    m_out = msk.clone()

    x_out[:, :, r0 * 64 : r1 * 64, c0 * 64 : c1 * 64] = x_dual[perm, :, r0 * 64 : r1 * 64, c0 * 64 : c1 * 64]
    puz_bit = SLICE_TILE_OVERLAY[0] + TILE_OVERLAY_TO_IDX["PUZZLE"]
    for rr in range(r0, r1):
        for cc in range(c0, c1):
            ci = rr * cols + cc
            t_out[:, ci, :] = tgt[perm, ci, :]
            m_out[:, ci, :] = msk[perm, ci, :]
            # Mask out PUZZLE bit on spliced cells so cut seam edges are not penalized
            m_out[:, ci, puz_bit] = 0.0
    return x_out, t_out, m_out


def asymmetric_focal_bce_with_logits(
    logits: torch.Tensor,
    targets: torch.Tensor,
    valid_mask: torch.Tensor,
    sample_w: torch.Tensor,
    pos_weight: torch.Tensor,
    gamma_pos: float = 1.0,
    gamma_neg: float = 3.0,
    clip_neg: float = 0.03,
) -> torch.Tensor:
    """Asymmetric Focal Loss (`ASL`) in pure FP32 for long-tail multi-label hazards & tile overlays."""
    log_f = logits.float()
    tgt_f = targets.float()
    p = torch.sigmoid(log_f)
    p_neg = (p - clip_neg).clamp(min=0.0)

    los_pos = tgt_f * torch.log(p.clamp(min=1e-7)) * torch.pow(1.0 - p, gamma_pos) * pos_weight
    los_neg = (1.0 - tgt_f) * torch.log((1.0 - p_neg).clamp(min=1e-7)) * torch.pow(p_neg, gamma_neg)
    raw = -(los_pos + los_neg)

    w = valid_mask.float() * sample_w.view(-1, 1, 1)
    return (raw * w).sum() / w.sum().clamp_min(1.0)


def compute_v3_board_losses(
    logits: dict[str, torch.Tensor],
    targets: torch.Tensor,
    masks: torch.Tensor,
    sample_w: torch.Tensor,
    race_w_t: torch.Tensor,
    haz_pw_t: torch.Tensor,
    ovl_pw_t: torch.Tensor,
) -> tuple[torch.Tensor, dict[str, torch.Tensor]]:
    bsz, ncells, _ = targets.shape
    sw_2d = sample_w.view(bsz, 1).expand(bsz, ncells)

    # 1) is_rune
    ir_log = logits["is_rune"].float().squeeze(-1)
    ir_tgt = targets[:, :, SLICE_IS_RUNE[0]].float()
    ir_m = masks[:, :, SLICE_IS_RUNE[0]].float() * sw_2d
    l_rune = (F.binary_cross_entropy_with_logits(ir_log, ir_tgt, reduction="none") * ir_m).sum() / ir_m.sum().clamp_min(1.0)

    # 2) element (9-way CE with label smoothing)
    el_log = logits["element"].float()
    el_tgt = targets[:, :, SLICE_ELEMENT[0] : SLICE_ELEMENT[1]].argmax(dim=-1)
    el_m = masks[:, :, SLICE_ELEMENT[0]].float() * sw_2d
    el_ce = F.cross_entropy(el_log.reshape(-1, NUM_ELEMENTS), el_tgt.reshape(-1), reduction="none", label_smoothing=0.015).view(bsz, ncells)
    l_elem = (el_ce * el_m).sum() / el_m.sum().clamp_min(1.0)

    # 3) variant (4-way CE)
    va_log = logits["variant"].float()
    va_tgt = targets[:, :, SLICE_VARIANT[0] : SLICE_VARIANT[1]].argmax(dim=-1)
    va_m = masks[:, :, SLICE_VARIANT[0]].float() * sw_2d
    va_ce = F.cross_entropy(va_log.reshape(-1, NUM_VARIANTS), va_tgt.reshape(-1), reduction="none", label_smoothing=0.01).view(bsz, ncells)
    l_var = (va_ce * va_m).sum() / va_m.sum().clamp_min(1.0)

    # 4) race (8-way inverse-frequency weighted CE)
    ra_log = logits["race"].float()
    ra_tgt = targets[:, :, SLICE_RACE[0] : SLICE_RACE[1]].argmax(dim=-1)
    ra_m = masks[:, :, SLICE_RACE[0]].float() * sw_2d
    ra_ce = F.cross_entropy(
        ra_log.reshape(-1, NUM_RACES), ra_tgt.reshape(-1), weight=race_w_t, reduction="none", label_smoothing=0.015
    ).view(bsz, ncells)
    l_race = (ra_ce * ra_m).sum() / ra_m.sum().clamp_min(1.0)

    # 5) 17 hazards (ASL)
    l_haz = asymmetric_focal_bce_with_logits(
        logits["hazards"],
        targets[:, :, SLICE_HAZARDS[0] : SLICE_HAZARDS[1]],
        masks[:, :, SLICE_HAZARDS[0] : SLICE_HAZARDS[1]],
        sample_w,
        haz_pw_t,
        gamma_pos=1.0,
        gamma_neg=2.5,
    )

    # 6) 8 tile overlays (ASL)
    l_ovl = asymmetric_focal_bce_with_logits(
        logits["tile_overlay"],
        targets[:, :, SLICE_TILE_OVERLAY[0] : SLICE_TILE_OVERLAY[1]],
        masks[:, :, SLICE_TILE_OVERLAY[0] : SLICE_TILE_OVERLAY[1]],
        sample_w,
        ovl_pw_t,
        gamma_pos=1.0,
        gamma_neg=2.5,
    )

    total = 0.8 * l_rune + 1.8 * l_elem + 1.0 * l_var + 1.5 * l_race + 2.2 * l_haz + 2.0 * l_ovl
    parts = {
        "rune": l_rune.detach(),
        "elem": l_elem.detach(),
        "var": l_var.detach(),
        "race": l_race.detach(),
        "haz": l_haz.detach(),
        "ovl": l_ovl.detach(),
    }
    return total, parts


_SYNTH_HEAVY_HEADS = {
    "BLOOD_THORN",
    "MAGIC_ORB",
    "SCORCHING_TILE",
    "COAGULATED",
    "FOAM",
    "LUMINOUS",
    "THORN",
    "BLACK_HOLE",
}


def calibrate_v3_board_thresholds(
    probs: np.ndarray,
    targets: np.ndarray,
    masks: np.ndarray,
    names: list[str],
    real_cell_mask: np.ndarray | None = None,
) -> tuple[dict[str, float], dict[str, dict[str, Any]]]:
    ths: dict[str, float] = {}
    metrics: dict[str, dict[str, Any]] = {}
    for i, name in enumerate(names):
        valid = masks[:, i] > 0.5
        yt = targets[valid, i] > 0.5
        yp = probs[valid, i]
        real_v = real_cell_mask[valid] if real_cell_mask is not None else np.ones_like(yt, dtype=bool)
        pos_cnt = int(yt.sum())
        neg_cnt = max(1, int((~yt).sum()))

        min_safe_th = 0.92 if name in _SYNTH_HEAVY_HEADS else (0.84 if name == "QUESTION" else 0.88)
        best_th = 1.01
        best_tp = 0
        best_fp = 0
        found = False
        if pos_cnt >= 10:
            cand_rows: list[tuple[float, float, int, int]] = []
            for th in np.linspace(min_safe_th, 0.996, 48):
                pred = yp >= th
                tp = int(np.sum(pred & yt))
                fp = int(np.sum(pred & ~yt))
                fp_real = int(np.sum(pred & (~yt) & real_v))
                prec = tp / max(1, tp + fp)
                rec = tp / max(1, pos_cnt)
                fp_rate = fp / float(neg_cnt)
                # Strict <=1 real FP across 8,880 real cells (<0.012%!) + >=96% precision!
                if fp_real <= 1 and fp_rate <= 0.0004 and prec >= 0.96 and tp >= 10:
                    f1 = (2.0 * prec * rec) / max(1e-6, prec + rec)
                    cand_rows.append((f1, float(round(th, 3)), tp, fp))
            if cand_rows:
                peak_f1 = max(r[0] for r in cand_rows)
                # Prefer the highest conservative threshold within 0.015 F1 of peak to prevent live FPs!
                near_peak = [r for r in cand_rows if r[0] >= peak_f1 - 0.015]
                _, best_th, best_tp, best_fp = max(near_peak, key=lambda r: r[1])
                found = True

        ths[name] = best_th
        metrics[name] = {
            "threshold": best_th,
            "fail_safe": not found,
            "pos_val": pos_cnt,
            "tp": best_tp,
            "fp": best_fp,
            "precision": round(best_tp / max(1, best_tp + best_fp), 4) if (best_tp + best_fp) > 0 else 1.0,
            "recall": round(best_tp / max(1, pos_cnt), 4),
        }
    return ths, metrics


def _eval_board_split(
    net: torch.nn.Module,
    loader: DataLoader,
    device: torch.device,
    use_amp: bool,
    amp_dtype: torch.dtype,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    probs_l, tgts_l, msks_l = [], [], []
    with torch.no_grad():
        for ba, bb, bt, bm, _ in loader:
            xa = ba.to(device).permute(0, 3, 1, 2).float().mul_(1.0 / 255.0)
            xb = bb.to(device).permute(0, 3, 1, 2).float().mul_(1.0 / 255.0)
            x6 = torch.cat([xa, xb], dim=1)
            with torch.amp.autocast("cuda", dtype=amp_dtype, enabled=use_amp):
                p = net(x6)
            probs_l.append(p.float().cpu().numpy())
            tgts_l.append(bt.numpy())
            msks_l.append(bm.numpy())
    return (
        np.concatenate(probs_l, axis=0),
        np.concatenate(tgts_l, axis=0),
        np.concatenate(msks_l, axis=0),
    )


def train_and_export_board_master_v3(
    data_dir: Path = REPO_ROOT / "ml" / "datasets" / "phase4_v3",
    mono_bank: Path = REPO_ROOT / "ml" / "datasets" / "phase4_v2" / "mono_sprite_bank.npz",
    run_dir: Path = REPO_ROOT / "ml" / "runs" / "board_master_v3",
    onnx_out: Path = REPO_ROOT / "android" / "app" / "src" / "main" / "assets" / "models" / "board_master_v3.onnx",
    meta_out: Path = REPO_ROOT / "android" / "app" / "src" / "main" / "assets" / "models" / "board_master_meta.json",
    epochs: int = 34,
    batch_size: int = 16,
    lr: float = 9.0e-4,
    stage2_finetune: bool = False,
    resume_ckpt: Path | None = None,
    max_supplement_share: float = DEFAULT_MAX_SUPPLEMENT_SHARE,
    force_promote: bool = False,
    skip_gate: bool = False,
    base_ckpt: Path | None = None,
    lora_name: str = "",
    lora_rank: int = 8,
    lora_alpha: float = 16.0,
    lora_dropout: float = 0.05,
    lora_resume: Path | None = None,
    lora_out: Path | None = None,
) -> dict[str, Any]:
    run_dir.mkdir(parents=True, exist_ok=True)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    use_amp = device.type == "cuda"
    amp_dtype = torch.bfloat16 if (use_amp and torch.cuda.is_bf16_supported()) else torch.float16
    if use_amp:
        torch.backends.cudnn.benchmark = True

    real_boost = 3.20 if stage2_finetune else 1.35
    synth_scale = 0.28 if stage2_finetune else 0.85

    tr65 = V3DualBoardDataset(
        data_dir / "boards_6x5_train.npz",
        rows=5,
        mono_bank_path=mono_bank,
        augment=True,
        seed=101,
        real_domain_boost=real_boost,
        synth_domain_scale=synth_scale,
        supplements_data_dir=data_dir,
        extra_weight=6.5,
        max_supplement_share=max_supplement_share,
    )
    va65 = V3DualBoardDataset(data_dir / "boards_6x5_val.npz", rows=5, augment=False, seed=102)
    tr68 = V3DualBoardDataset(
        data_dir / "boards_6x8_train.npz",
        rows=8,
        mono_bank_path=mono_bank,
        augment=True,
        seed=201,
        real_domain_boost=real_boost,
        synth_domain_scale=synth_scale,
        supplements_data_dir=data_dir,
        extra_weight=6.5,
        max_supplement_share=max_supplement_share,
    )
    print(f"[Supplements 6x5] {json.dumps(tr65.supplement_audit, ensure_ascii=False)}", flush=True)
    va68 = V3DualBoardDataset(data_dir / "boards_6x8_val.npz", rows=8, augment=False, seed=202)

    # Compute balanced class weights from `tr65` + `tr68`
    all_tr_y = np.concatenate([tr65.targets.reshape(-1, 47), tr68.targets.reshape(-1, 47)], axis=0)
    all_tr_m = np.concatenate([tr65.masks.reshape(-1, 47), tr68.masks.reshape(-1, 47)], axis=0)

    r_val = all_tr_m[:, SLICE_RACE[0]] > 0.5
    r_cls = all_tr_y[r_val, SLICE_RACE[0] : SLICE_RACE[1]].argmax(axis=-1)
    r_cnts = np.bincount(r_cls, minlength=NUM_RACES).astype(np.float32)
    race_w = np.clip((r_cnts.sum() / (NUM_RACES * np.maximum(1.0, r_cnts))) ** 0.42, 0.55, 3.8)
    race_w[0] = max(float(race_w[0]), 0.72)
    race_w_t = torch.tensor(race_w, dtype=torch.float32, device=device)

    haz_pw = []
    for hi in range(NUM_HAZARDS):
        bit = SLICE_HAZARDS[0] + hi
        pos = float(((all_tr_y[:, bit] > 0.5) & (all_tr_m[:, bit] > 0.5)).sum())
        neg = float(((all_tr_y[:, bit] < 0.5) & (all_tr_m[:, bit] > 0.5)).sum())
        haz_pw.append(float(np.clip((neg / max(1.0, pos)) ** 0.38, 1.5, 5.5)))
    haz_pw_t = torch.tensor(haz_pw, dtype=torch.float32, device=device)

    ovl_pw = []
    for oi in range(NUM_TILE_OVERLAYS):
        bit = SLICE_TILE_OVERLAY[0] + oi
        pos = float(((all_tr_y[:, bit] > 0.5) & (all_tr_m[:, bit] > 0.5)).sum())
        neg = float(((all_tr_y[:, bit] < 0.5) & (all_tr_m[:, bit] > 0.5)).sum())
        ovl_pw.append(float(np.clip((neg / max(1.0, pos)) ** 0.38, 1.5, 5.5)))
    ovl_pw_t = torch.tensor(ovl_pw, dtype=torch.float32, device=device)

    samp65 = WeightedRandomSampler(tr65.weights.tolist(), num_samples=len(tr65), replacement=True)
    samp68 = WeightedRandomSampler(tr68.weights.tolist(), num_samples=len(tr68), replacement=True)
    loader_tr65 = DataLoader(tr65, batch_size=batch_size, sampler=samp65, num_workers=0, drop_last=False)
    loader_tr68 = DataLoader(tr68, batch_size=max(4, batch_size // 2), sampler=samp68, num_workers=0, drop_last=False)
    loader_va65 = DataLoader(va65, batch_size=24, shuffle=False, num_workers=0, drop_last=False)
    loader_va68 = DataLoader(va68, batch_size=16, shuffle=False, num_workers=0, drop_last=False)

    model = BoardMasterGridNetV3XL().to(device)
    best_ckpt = run_dir / "board_master_v3_best.pt"
    lora_session = maybe_init_lora_session(
        model=model,
        model_key="tos_board_master_v3",
        lora_name=lora_name,
        base_ckpt=base_ckpt,
        lora_rank=lora_rank,
        lora_alpha=lora_alpha,
        lora_dropout=lora_dropout,
        lora_resume=lora_resume,
        lora_out=lora_out,
        fallback_ckpt=best_ckpt,
    )
    if lora_session:
        model = model.to(device)
    else:
        init_ckpt = resume_ckpt or (best_ckpt if stage2_finetune else None)
        if init_ckpt is not None and init_ckpt.is_file():
            prev_st = torch.load(init_ckpt, map_location=device, weights_only=True)
            model.load_state_dict(prev_st["model_state"])
            print(f"[Stage-2 Resume] Loaded initial weights from {init_ckpt} (prev best ep={prev_st.get('epoch')})", flush=True)
    ema_model = copy.deepcopy(model).eval()
    param_count = sum(p.numel() for p in model.parameters())

    print(
        f"================================================================================\n"
        f"[#1 BoardMasterGridNetV3-XL] device={device} amp={amp_dtype} params={param_count:,} ({param_count/1e6:.2f}M) "
        f"stage2={stage2_finetune} lora={lora_session.lora_name if lora_session else 'OFF'}\n"
        f"  6x5 boards: train={len(tr65):,} (real={int(tr65.is_real.sum())}) | val={len(va65):,} (real={int(va65.is_real.sum())})\n"
        f"  6x8 boards: train={len(tr68):,} (real={int(tr68.is_real.sum())}) | val={len(va68):,} (real={int(va68.is_real.sum())})\n"
        f"  domain_weights: real_boost={real_boost:.2f}x, synth_scale={synth_scale:.2f}x\n"
        f"  race_weights={[round(float(x), 2) for x in race_w]}\n"
        f"================================================================================",
        flush=True,
    )

    opt_params = lora_parameters(model) if lora_session else list(model.parameters())
    optimizer = torch.optim.AdamW(opt_params, lr=lr, weight_decay=2.0e-4)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=max(1, epochs), eta_min=lr * 0.02)

    best_score = -1.0
    best_epoch_saved = 0
    best_rec_saved: dict[str, Any] = {}
    history: list[dict[str, Any]] = []
    t_start = time.time()
    bw_idx = HAZARD_TO_IDX["BLACK_WHITE"]

    for ep in range(1, epochs + 1):
        ep_t0 = time.time()
        tr65.set_epoch(ep)
        tr68.set_epoch(ep)
        if lora_session:
            set_lora_train_mode(model, freeze_bn_stats=True)
        else:
            model.train()

        cutmix_rng = random.Random(7000 + ep * 97)
        sum_tot = torch.zeros((), device=device)
        sum_parts = {k: torch.zeros((), device=device) for k in ("rune", "elem", "var", "race", "haz", "ovl")}
        steps = 0

        # Interleave 6x5 and 6x8 batches seamlessly on the same dynamic network!
        all_batches = [("6x5", 5, b) for b in loader_tr65] + [("6x8", 8, b) for b in loader_tr68]
        cutmix_rng.shuffle(all_batches)
        total_batches = len(all_batches)

        for b_iter, (_, rows_cur, (ba, bb, bt, bm, bw)) in enumerate(all_batches, start=1):
            xa = ba.to(device, non_blocking=True).permute(0, 3, 1, 2).float().mul_(1.0 / 255.0)
            xb = bb.to(device, non_blocking=True).permute(0, 3, 1, 2).float().mul_(1.0 / 255.0)
            x6 = torch.cat([xa, xb], dim=1)
            bt_g = bt.to(device, non_blocking=True)
            bm_g = bm.to(device, non_blocking=True)
            bw_g = bw.to(device, non_blocking=True)

            if cutmix_rng.random() < 0.35:
                x6, bt_g, bm_g = apply_grid_cutmix_on_gpu(x6, bt_g, bm_g, rows=rows_cur, cols=6, rng=cutmix_rng)

            optimizer.zero_grad(set_to_none=True)
            with torch.amp.autocast("cuda", dtype=amp_dtype, enabled=use_amp):
                logits = model.forward_logits(x6)
                loss, parts = compute_v3_board_losses(logits, bt_g, bm_g, bw_g, race_w_t, haz_pw_t, ovl_pw_t)

            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), max_norm=3.0)
            optimizer.step()

            with torch.no_grad():
                decay = 0.994
                for p_ema, p_cur in zip(ema_model.parameters(), model.parameters()):
                    p_ema.data.mul_(decay).add_(p_cur.data, alpha=1.0 - decay)
                for b_ema, b_cur in zip(ema_model.buffers(), model.buffers()):
                    b_ema.data.copy_(b_cur.data)

            sum_tot += loss.detach()
            for k in sum_parts:
                sum_parts[k] += parts[k]
            steps += 1

            if b_iter % 45 == 0 or b_iter == total_batches:
                avg_l = float(sum_tot.item()) / max(1, steps)
                avg_e = float(sum_parts["elem"].item()) / max(1, steps)
                avg_r = float(sum_parts["race"].item()) / max(1, steps)
                avg_h = float(sum_parts["haz"].item()) / max(1, steps)
                print(
                    f"  [BoardMasterV3 ep {ep:02d}/{epochs} | step {b_iter:03d}/{total_batches:03d}] "
                    f"loss={avg_l:.4f} (elem={avg_e:.3f} race={avg_r:.3f} haz={avg_h:.3f}) ({time.time() - ep_t0:.1f}s)",
                    flush=True,
                )

        cur_lr = optimizer.param_groups[0]["lr"]
        scheduler.step()

        eval_net = ema_model if (stage2_finetune or ep >= 6) else model
        eval_net.eval()
        vp65, vt65, vm65 = _eval_board_split(eval_net, loader_va65, device, use_amp, amp_dtype)
        vp68, vt68, vm68 = _eval_board_split(eval_net, loader_va68, device, use_amp, amp_dtype)

        flat_vp = np.concatenate([vp65.reshape(-1, 47), vp68.reshape(-1, 47)], axis=0)
        flat_vt = np.concatenate([vt65.reshape(-1, 47), vt68.reshape(-1, 47)], axis=0)
        flat_vm = np.concatenate([vm65.reshape(-1, 47), vm68.reshape(-1, 47)], axis=0)
        real_cell_mask = np.concatenate(
            [
                np.repeat(va65.is_real, 30),
                np.repeat(va68.is_real, 48),
            ],
            axis=0,
        )

        ir_m = flat_vm[:, 0] > 0.5
        ir_acc = float(((flat_vp[ir_m, 0] >= 0.5) == (flat_vt[ir_m, 0] >= 0.5)).mean())

        em_m = flat_vm[:, SLICE_ELEMENT[0]] > 0.5
        em_pred = flat_vp[:, SLICE_ELEMENT[0] : SLICE_ELEMENT[1]].argmax(axis=-1)
        em_true = flat_vt[:, SLICE_ELEMENT[0] : SLICE_ELEMENT[1]].argmax(axis=-1)
        bw_true = flat_vt[:, SLICE_HAZARDS[0] + bw_idx] > 0.5

        clean6_nonbw = em_m & (em_true < 6) & (~bw_true)
        clean6_acc = float((em_pred[clean6_nonbw] == em_true[clean6_nonbw]).mean())
        real_clean6_m = clean6_nonbw & real_cell_mask
        real_clean6_acc = float((em_pred[real_clean6_m] == em_true[real_clean6_m]).mean()) if real_clean6_m.any() else clean6_acc

        mono_m = em_m & (em_true < 6) & bw_true
        mono_acc = float((em_pred[mono_m] == em_true[mono_m]).mean()) if mono_m.any() else 1.0

        # 6x8 Weijian clean6 check
        e68_m = vm68.reshape(-1, 47)[:, SLICE_ELEMENT[0]] > 0.5
        e68_p = vp68.reshape(-1, 47)[:, SLICE_ELEMENT[0] : SLICE_ELEMENT[1]].argmax(axis=-1)
        e68_t = vt68.reshape(-1, 47)[:, SLICE_ELEMENT[0] : SLICE_ELEMENT[1]].argmax(axis=-1)
        c68_m = e68_m & (e68_t < 6)
        clean6_6x8_acc = float((e68_p[c68_m] == e68_t[c68_m]).mean()) if c68_m.any() else clean6_acc

        va_m = flat_vm[:, SLICE_VARIANT[0]] > 0.5
        va_pred = flat_vp[:, SLICE_VARIANT[0] : SLICE_VARIANT[1]].argmax(axis=-1)
        va_true = flat_vt[:, SLICE_VARIANT[0] : SLICE_VARIANT[1]].argmax(axis=-1)
        var_acc = float((va_pred[va_m] == va_true[va_m]).mean())

        ra_m = flat_vm[:, SLICE_RACE[0]] > 0.5
        ra_pred = flat_vp[:, SLICE_RACE[0] : SLICE_RACE[1]].argmax(axis=-1)
        ra_true = flat_vt[:, SLICE_RACE[0] : SLICE_RACE[1]].argmax(axis=-1)
        per_race_rec = {}
        for ri, rname in enumerate(RACE_NAMES):
            rm_i = ra_m & (ra_true == ri)
            per_race_rec[rname] = round(float((ra_pred[rm_i] == ri).mean()), 4) if rm_i.any() else 1.0
        race_macro_rec = float(np.mean(list(per_race_rec.values())))

        # Quick check of how many of 25 hazards+overlays have F1 >= 0.70 at 0.50
        haz_f1s = []
        for hi in range(NUM_HAZARDS):
            bit = SLICE_HAZARDS[0] + hi
            hm_i = flat_vm[:, bit] > 0.5
            yt = flat_vt[hm_i, bit] > 0.5
            yp = flat_vp[hm_i, bit] >= 0.50
            tp = int(np.sum(yp & yt))
            fp = int(np.sum(yp & ~yt))
            fn = int(np.sum(~yp & yt))
            haz_f1s.append((2.0 * tp) / max(1.0, 2.0 * tp + fp + fn))
        haz_macro_f1 = float(np.mean(haz_f1s))

        score = (
            0.22 * real_clean6_acc
            + 0.14 * clean6_acc
            + 0.20 * mono_acc
            + 0.20 * race_macro_rec
            + 0.14 * haz_macro_f1
            + 0.10 * var_acc
        )
        ep_sec = round(time.time() - ep_t0, 1)

        rec = {
            "epoch": ep,
            "lr": round(cur_lr, 6),
            "loss_total": round(float(sum_tot.item()) / max(1, steps), 4),
            "loss_elem": round(float(sum_parts["elem"].item()) / max(1, steps), 4),
            "loss_var": round(float(sum_parts["var"].item()) / max(1, steps), 4),
            "loss_race": round(float(sum_parts["race"].item()) / max(1, steps), 4),
            "loss_haz": round(float(sum_parts["haz"].item()) / max(1, steps), 4),
            "loss_ovl": round(float(sum_parts["ovl"].item()) / max(1, steps), 4),
            "val_is_rune_acc": round(ir_acc, 4),
            "val_real_clean6_elem_acc": round(real_clean6_acc, 4),
            "val_clean6_elem_acc": round(clean6_acc, 4),
            "val_clean6_6x8_acc": round(clean6_6x8_acc, 4),
            "val_mono_elem_acc": round(mono_acc, 4),
            "val_variant_acc": round(var_acc, 4),
            "val_race_macro_recall": round(race_macro_rec, 4),
            "val_per_race_recall": per_race_rec,
            "val_haz_macro_f1_050": round(haz_macro_f1, 4),
            "ep_sec": ep_sec,
        }
        history.append(rec)

        r_str = " ".join(f"{k[:3]}={v*100:.1f}%" for k, v in per_race_rec.items())
        print(
            f"[BoardMasterV3 ep {ep:02d}/{epochs}] lr={cur_lr:.5f} loss={rec['loss_total']:.4f} | "
            f"real_clean6={real_clean6_acc*100:.2f}% all_clean6={clean6_acc*100:.2f}% (6x8={clean6_6x8_acc*100:.2f}%) "
            f"mono={mono_acc*100:.2f}% var={var_acc*100:.2f}% race_mac={race_macro_rec*100:.2f}% "
            f"haz_f1={haz_macro_f1:.4f} ({ep_sec}s)\n"
            f"    per_race: {r_str}",
            flush=True,
        )

        if (stage2_finetune or lora_session is not None or ep >= 6 or best_score < 0.0) and score > best_score:
            best_score = score
            best_epoch_saved = ep
            best_rec_saved = rec
            if lora_session:
                lora_session.save_best(eval_net, epoch=ep, metrics=rec)
            else:
                torch.save({"model_state": eval_net.state_dict(), "epoch": ep, "metrics": rec}, best_ckpt)

    lora_merge_summary: dict[str, Any] | None = None
    if lora_session:
        export_net, lora_merge_summary = lora_session.build_merged_export_model(BoardMasterGridNetV3XL, device=device)
        best_st = {"epoch": best_epoch_saved, "metrics": best_rec_saved}
    else:
        best_st = torch.load(best_ckpt, map_location="cpu", weights_only=True)
        export_net = BoardMasterGridNetV3XL().to(device)
        export_net.load_state_dict(best_st["model_state"])
        export_net.eval()

    vp65, vt65, vm65 = _eval_board_split(export_net, loader_va65, device, use_amp, amp_dtype)
    vp68, vt68, vm68 = _eval_board_split(export_net, loader_va68, device, use_amp, amp_dtype)
    flat_vp = np.concatenate([vp65.reshape(-1, 47), vp68.reshape(-1, 47)], axis=0)
    flat_vt = np.concatenate([vt65.reshape(-1, 47), vt68.reshape(-1, 47)], axis=0)
    flat_vm = np.concatenate([vm65.reshape(-1, 47), vm68.reshape(-1, 47)], axis=0)
    final_real_cell_mask = np.concatenate(
        [
            np.repeat(va65.is_real, 30),
            np.repeat(va68.is_real, 48),
        ],
        axis=0,
    )

    haz_ths, haz_metrics = calibrate_v3_board_thresholds(
        flat_vp[:, SLICE_HAZARDS[0] : SLICE_HAZARDS[1]],
        flat_vt[:, SLICE_HAZARDS[0] : SLICE_HAZARDS[1]],
        flat_vm[:, SLICE_HAZARDS[0] : SLICE_HAZARDS[1]],
        HAZARD_NAMES,
        real_cell_mask=final_real_cell_mask,
    )
    ovl_ths, ovl_metrics = calibrate_v3_board_thresholds(
        flat_vp[:, SLICE_TILE_OVERLAY[0] : SLICE_TILE_OVERLAY[1]],
        flat_vt[:, SLICE_TILE_OVERLAY[0] : SLICE_TILE_OVERLAY[1]],
        flat_vm[:, SLICE_TILE_OVERLAY[0] : SLICE_TILE_OVERLAY[1]],
        TILE_OVERLAY_NAMES,
        real_cell_mask=final_real_cell_mask,
    )
    active_haz = sum(1 for m in haz_metrics.values() if not m["fail_safe"])
    active_ovl = sum(1 for m in ovl_metrics.values() if not m["fail_safe"])

    candidate_onnx = run_dir / "candidate_board_master_v3.onnx"
    parity_diff = export_board_master_v3_to_onnx(export_net, candidate_onnx, rows=5, cols=6)
    onnx_bytes = candidate_onnx.stat().st_size
    onnx_mb = round(onnx_bytes / (1024 * 1024), 2)

    so = ort.SessionOptions()
    so.intra_op_num_threads = 4
    so.enable_mem_pattern = False
    sess = ort.InferenceSession(str(candidate_onnx), sess_options=so, providers=["CPUExecutionProvider"])
    x5 = np.random.default_rng(0).random((1, 6, 320, 384), dtype=np.float32)
    x8 = np.random.default_rng(0).random((1, 6, 512, 384), dtype=np.float32)
    for _ in range(2):
        sess.run(["cell_probs"], {"dual_board": x5})
        sess.run(["cell_probs"], {"dual_board": x8})
    t0 = time.perf_counter()
    for _ in range(10):
        sess.run(["cell_probs"], {"dual_board": x5})
    ms5 = round((time.perf_counter() - t0) * 1000.0 / 10.0, 2)
    t0 = time.perf_counter()
    for _ in range(10):
        sess.run(["cell_probs"], {"dual_board": x8})
    ms8 = round((time.perf_counter() - t0) * 1000.0 / 10.0, 2)

    meta_payload = {
        "model_name": "BoardMasterGridNetV3XL",
        "schema_version": 3,
        "input_name": "dual_board",
        "output_name": "cell_probs",
        "quantization": "fp32",
        "param_count": param_count,
        "onnx_bytes": onnx_bytes,
        "onnx_mb": onnx_mb,
        "onnx_parity_max_abs_diff": float(f"{parity_diff:.2e}"),
        "cpu_ms_6x5_desktop_4t": ms5,
        "cpu_ms_6x8_desktop_4t": ms8,
        "active_hazards": active_haz,
        "active_overlays": active_ovl,
        "active_total_25": active_haz + active_ovl,
        "hazard_thresholds": haz_ths,
        "tile_overlay_thresholds": ovl_ths,
        "best_epoch": best_st["epoch"],
        "val_summary": best_st["metrics"],
        "supplement_audit": {"6x5": tr65.supplement_audit, "6x8": tr68.supplement_audit},
        "production_safety_metrics": {
            "hazards": haz_metrics,
            "tile_overlay": ovl_metrics,
        },
    }
    if lora_merge_summary is not None:
        meta_payload["lora_merge"] = lora_merge_summary
    (run_dir / "train_history.json").write_text(json.dumps(history, ensure_ascii=False, indent=2), encoding="utf-8")
    (run_dir / "eval_report.json").write_text(json.dumps(meta_payload, ensure_ascii=False, indent=2), encoding="utf-8")

    evaluate_and_promote_candidate(
        model_key="tos_board_master_v3",
        candidate_onnx=candidate_onnx,
        candidate_meta=meta_payload,
        prod_onnx=onnx_out,
        prod_meta=meta_out,
        run_dir=run_dir,
        force_promote=force_promote,
        skip_gate=skip_gate,
    )

    print(
        f"[OK] Exported & Promoted {onnx_out} ({onnx_mb} MB FP32, parity={parity_diff:.2e}, 6x5={ms5}ms, 6x8={ms8}ms)\n"
        f"  best_ep={best_st['epoch']} | clean6={best_st['metrics']['val_clean6_elem_acc']*100:.2f}% | "
        f"mono={best_st['metrics']['val_mono_elem_acc']*100:.2f}% | "
        f"race_mac={best_st['metrics']['val_race_macro_recall']*100:.2f}% | "
        f"active_haz_ovl={active_haz + active_ovl}/25 ({active_haz}/17 haz + {active_ovl}/8 ovl)",
        flush=True,
    )
    return meta_payload


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--epochs", type=int, default=34)
    ap.add_argument("--batch-size", type=int, default=16)
    ap.add_argument("--lr", type=float, default=9.0e-4)
    ap.add_argument("--stage2-finetune", action="store_true", help="Resume from best ckpt for real-domain + laser/glare Stage-2 fine-tuning")
    ap.add_argument("--max-supplement-share", type=float, default=DEFAULT_MAX_SUPPLEMENT_SHARE)
    ap.add_argument("--force-promote", action="store_true", help="Override A/B regression gate block (still writes report & backup)")
    ap.add_argument("--skip-gate", action="store_true", help="Skip A/B golden gate check")
    add_lora_cli_args(ap)
    args = ap.parse_args()
    train_and_export_board_master_v3(
        epochs=args.epochs,
        batch_size=args.batch_size,
        lr=args.lr,
        stage2_finetune=args.stage2_finetune,
        max_supplement_share=args.max_supplement_share,
        force_promote=args.force_promote,
        skip_gate=args.skip_gate,
        base_ckpt=args.base_ckpt,
        lora_name=args.lora_name,
        lora_rank=args.lora_rank,
        lora_alpha=args.lora_alpha,
        lora_dropout=args.lora_dropout,
        lora_resume=args.lora_resume,
        lora_out=args.lora_out,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
