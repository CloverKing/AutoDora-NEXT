#!/usr/bin/env python3
"""
Train, Calibrate & Export `#1 BoardMasterV4` (~17.64M / ~67.3 MiB Pure FP32)
============================================================================
100% Pure-Real Single-Head 68-Dim Board + `#87` Team Portrait Bar Member Starting Buoy:
  - ZERO synthetic sticker boards, ZERO synthetic monochrome/laser overlays!
  - Trains exclusively on real phone recordings + cleaned 1080p YouTube gameplay (`6x5` & `6x8`)
    built into `ml/datasets/phase4_v4/boards_{6x5,6x8}_pure_real_v4_{train,val}.npz`, plus
    cumulative real-device supplements (`<= 15%` share cap).
  - Strict Masked Partial Supervision on `[47..67]` (`14` V4 extra states + `7` corner marks)
    and `team_bar` (`7`-class member buoy + `6x6` member attributes), ensuring legacy boards
    without those labels NEVER inject false negatives.
  - Supports full training (`--epochs 55`), Stage-2 refinement, and frozen-base Multi-LoRA
    specialization via `--lora-name` + mandatory Golden Real-Device A/B Gate before promotion.
"""

from __future__ import annotations

import argparse
import copy
import json
import os
from pathlib import Path
import random
import sys
import time
from typing import Any

# Guard against Windows 6 GB CUDA allocator fragmentation across mixed 6x5 / 6x8 batches.
os.environ.setdefault("PYTORCH_CUDA_ALLOC_CONF", "max_split_size_mb:128")

import numpy as np
import onnxruntime as ort
import torch
import torch.nn.functional as F
from torch.utils.data import DataLoader, Dataset, WeightedRandomSampler

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from ml.board_master_v4_arch import BoardMasterV4  # noqa: E402
from ml.export_onnx import export_board_master_v4_to_onnx  # noqa: E402
from ml.lora import (  # noqa: E402
    add_lora_cli_args,
    lora_parameters,
    maybe_init_lora_session,
    set_lora_train_mode,
)
from ml.regression_gate import evaluate_and_promote_candidate  # noqa: E402
from ml.verified_gate import add_verified_gate_cli_args, require_verified_dataset_gate  # noqa: E402
from ml.schema import (  # noqa: E402
    CORNER_MARK_NAMES_V4,
    EXTRA_STATE_NAMES_V4,
    HAZARD_NAMES,
    HAZARD_TO_IDX,
    NUM_CORNER_MARKS_V4,
    NUM_ELEMENTS,
    NUM_EXTRA_STATES_V4,
    NUM_HAZARDS,
    NUM_RACES,
    NUM_TEAM_BAR_ATTR,
    NUM_TEAM_BAR_BUOY,
    NUM_TILE_OVERLAYS,
    NUM_VARIANTS,
    OUTPUT_DIM,
    OUTPUT_DIM_V4,
    RACE_NAMES,
    SLICE_CORNER_MARKS_V4,
    SLICE_ELEMENT,
    SLICE_EXTRA_STATES_V4,
    SLICE_HAZARDS,
    SLICE_IS_RUNE,
    SLICE_RACE,
    SLICE_TILE_OVERLAY,
    SLICE_VARIANT,
    TEAM_BAR_H,
    TEAM_BAR_W,
    TILE_OVERLAY_NAMES,
    TILE_OVERLAY_TO_IDX,
)
from ml.supplement_loader import (  # noqa: E402
    DEFAULT_MAX_SUPPLEMENT_SHARE,
    load_cumulative_tos_board_supplements,
)
from ml.train_board_master_v3 import (  # noqa: E402
    asymmetric_focal_bce_with_logits,
    calibrate_v3_board_thresholds,
)
from ml.train_logger import UnifiedTrainLogger  # noqa: E402


def _safe_torch_save(payload: Any, dst: Path, retries: int = 5) -> None:
    """OneDrive-safe atomic checkpoint save with short retry backoff on Windows file locks."""
    tmp = dst.with_name(f"{dst.stem}.tmp_{os.getpid()}.pt")
    for attempt in range(retries):
        try:
            torch.save(payload, tmp)
            os.replace(tmp, dst)
            return
        except (OSError, RuntimeError):
            if attempt + 1 >= retries:
                raise
            time.sleep(0.5 * (attempt + 1))


def _pad_47_to_68(targets: np.ndarray, masks: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Pads legacy 47-dim `(N, cells, 47)` arrays to 68-dim with `mask[:, :, 47:68] = 0.0`."""
    if targets.shape[-1] == OUTPUT_DIM_V4:
        return targets.astype(np.float32, copy=False), masks.astype(np.float32, copy=False)
    if targets.shape[-1] != OUTPUT_DIM:
        raise ValueError(f"Unsupported board target dim {targets.shape[-1]} (expected {OUTPUT_DIM} or {OUTPUT_DIM_V4})")
    n, cells, _ = targets.shape
    t68 = np.zeros((n, cells, OUTPUT_DIM_V4), dtype=np.float32)
    m68 = np.zeros((n, cells, OUTPUT_DIM_V4), dtype=np.float32)
    t68[:, :, :OUTPUT_DIM] = targets
    m68[:, :, :OUTPUT_DIM] = masks
    # Default corner_mark class index 0 (`NONE`) in target, kept strictly masked out (`m68 = 0`)
    t68[:, :, SLICE_CORNER_MARKS_V4[0]] = 1.0
    return t68, m68


class V4PureRealBoardDataset(Dataset):
    """
    100% Pure-Real RAM-resident `uint8` dual-frame dataset (`6x5` or `6x8`) + compact indexed
    `team_bar` (`72x384` dual-frame) for `#87` Member Starting Buoy & Member Attribute training.
    ZERO synthetic boards or synthetic sticker overlays are ever loaded or injected!
    """

    def __init__(
        self,
        npz_path: Path,
        rows: int,
        cols: int = 6,
        augment: bool = False,
        seed: int = 2026,
        supplements_data_dir: Path | None = None,
        extra_weight: float = 5.5,
        max_supplement_share: float = DEFAULT_MAX_SUPPLEMENT_SHARE,
    ) -> None:
        with np.load(npz_path, allow_pickle=False) as d:
            fa = d["frame_a"]
            fb = d["frame_b"]
            targets, masks = _pad_47_to_68(d["targets"], d["masks"])
            weights = d["weights"].astype(np.float32) if "weights" in d else np.ones((len(fa),), dtype=np.float32)

            if "team_bar_a" in d and "team_bar_idx" in d and len(d["team_bar_a"]) > 0:
                tb_a = d["team_bar_a"]
                tb_b = d["team_bar_b"]
                tb_idx = d["team_bar_idx"].astype(np.int32)
                buoy_label = d["buoy_label"].astype(np.int64)
                buoy_mask = d["buoy_mask"].astype(np.float32)
                attr_label = d["member_attr_label"].astype(np.int64)
                attr_mask = d["member_attr_mask"].astype(np.float32)
            else:
                n0 = len(fa)
                tb_a = np.zeros((0, TEAM_BAR_H, TEAM_BAR_W, 3), dtype=np.uint8)
                tb_b = np.zeros((0, TEAM_BAR_H, TEAM_BAR_W, 3), dtype=np.uint8)
                tb_idx = np.full((n0,), -1, dtype=np.int32)
                buoy_label = np.zeros((n0,), dtype=np.int64)
                buoy_mask = np.zeros((n0,), dtype=np.float32)
                attr_label = np.full((n0, 6), 5, dtype=np.int64)
                attr_mask = np.zeros((n0, 6), dtype=np.float32)

            # Enforce strict zero-synthetic invariant even if a legacy file is passed
            if "video_ids" in d:
                real_sel = np.array(["synth" not in str(v).lower() for v in d["video_ids"]], dtype=bool)
                if not real_sel.all():
                    fa = fa[real_sel]
                    fb = fb[real_sel]
                    targets = targets[real_sel]
                    masks = masks[real_sel]
                    weights = weights[real_sel]
                    tb_idx = tb_idx[real_sel]
                    buoy_label = buoy_label[real_sel]
                    buoy_mask = buoy_mask[real_sel]
                    attr_label = attr_label[real_sel]
                    attr_mask = attr_mask[real_sel]

        self.supplement_audit: dict[str, Any] = {"packs_loaded": [], "total_supp_samples": 0}
        if supplements_data_dir is not None:
            bundle, self.supplement_audit = load_cumulative_tos_board_supplements(
                data_dir=supplements_data_dir,
                base_weights=weights,
                rows=rows,
                cols=cols,
                default_extra_weight=extra_weight,
                real_domain_boost=1.0,
                max_share=max_supplement_share,
            )
            if bundle is not None:
                st68, sm68 = _pad_47_to_68(bundle["targets"], bundle["masks"])
                ns = len(bundle["frame_a"])
                fa = np.concatenate([fa, bundle["frame_a"]], axis=0)
                fb = np.concatenate([fb, bundle["frame_b"]], axis=0)
                targets = np.concatenate([targets, st68], axis=0)
                masks = np.concatenate([masks, sm68], axis=0)
                weights = np.concatenate([weights, bundle["weights"]], axis=0)
                tb_idx = np.concatenate([tb_idx, np.full((ns,), -1, dtype=np.int32)], axis=0)
                buoy_label = np.concatenate([buoy_label, np.zeros((ns,), dtype=np.int64)], axis=0)
                buoy_mask = np.concatenate([buoy_mask, np.zeros((ns,), dtype=np.float32)], axis=0)
                attr_label = np.concatenate([attr_label, np.full((ns, 6), 5, dtype=np.int64)], axis=0)
                attr_mask = np.concatenate([attr_mask, np.zeros((ns, 6), dtype=np.float32)], axis=0)

        self.fa = fa
        self.fb = fb
        self.targets = targets
        self.masks = masks
        # Keep loss weights (`self.weights`) clean (~1.0) while using a separate `self.sampler_weights`
        # for WeightedRandomSampler so rare pure-real boards are never double-weighted in loss!
        self.weights = weights.astype(np.float32, copy=True)
        sampler_w = weights.astype(np.float32, copy=True)
        if augment and len(fa) > 0:
            n_b = len(fa)
            # 100% pure-real rare-board balanced oversampling (ZERO synthetic boards!):
            # Ensures scarce authentic hazards, overlays, V4 extra states, corner marks,
            # rare races (`GOD`/`ELF`), `BLACK_WHITE` monochrome boards, and `#87` buoy positives
            # appear reliably every epoch while normal boards still retain ~60-65% epoch share.
            for sl, names in (
                (SLICE_HAZARDS, HAZARD_NAMES),
                (SLICE_TILE_OVERLAY, TILE_OVERLAY_NAMES),
                (SLICE_EXTRA_STATES_V4, EXTRA_STATE_NAMES_V4),
            ):
                for ci, cname in enumerate(names):
                    bit = sl[0] + ci
                    has_b = ((targets[:, :, bit] > 0.5) & (masks[:, :, bit] > 0.5)).any(axis=1)
                    cnt = int(has_b.sum())
                    if 0 < cnt <= 120:
                        boost = float(np.clip((100.0 / max(1.0, float(cnt))) ** 0.55, 1.5, 10.0))
                        if cname == "BLACK_WHITE":
                            boost = max(boost, 12.0)
                        elif cname == "BLOOD_DRAIN_LOCKED":
                            boost = max(boost, 12.0)
                        sampler_w = np.where(has_b, np.maximum(sampler_w, boost), sampler_w)

            mk_m = masks[:, :, SLICE_CORNER_MARKS_V4[0]] > 0.5
            mk_cls = targets[:, :, SLICE_CORNER_MARKS_V4[0] : SLICE_CORNER_MARKS_V4[1]].argmax(axis=-1)
            for ci in range(1, NUM_CORNER_MARKS_V4):
                has_b = (mk_m & (mk_cls == ci)).any(axis=1)
                cnt = int(has_b.sum())
                if cnt > 0:
                    boost = float(np.clip((100.0 / max(1.0, float(cnt))) ** 0.55, 1.5, 10.0))
                    sampler_w = np.where(has_b, np.maximum(sampler_w, boost), sampler_w)

            ra_m = masks[:, :, SLICE_RACE[0]] > 0.5
            ra_cls = targets[:, :, SLICE_RACE[0] : SLICE_RACE[1]].argmax(axis=-1)
            for ri in (1, 6):  # Scarce races: GOD(1), ELF(6)
                has_b = (ra_m & (ra_cls == ri)).any(axis=1)
                cnt = int(has_b.sum())
                if 0 < cnt <= 180:
                    sampler_w = np.where(has_b, np.maximum(sampler_w, 2.2), sampler_w)

            buoy_pos_mask = (tb_idx >= 0) & (buoy_mask > 0.5) & (buoy_label > 0)
            if buoy_pos_mask.any():
                sampler_w = np.where(buoy_pos_mask, np.maximum(sampler_w, 10.0), sampler_w)
            _ = n_b
        self.sampler_weights = sampler_w.astype(np.float32)
        # Cache indices of authentic real non-board (`is_rune=0`) frames inside this pure-real dataset
        # for real partial-UI-occlusion splicing (ZERO synthetic art — 100% real UI/non-board pixels!).
        ir_zero_cnt = ((masks[:, :, 0] > 0.5) & (targets[:, :, 0] < 0.5)).sum(axis=1)
        self.real_neg_board_indices = np.where(ir_zero_cnt >= max(1, (rows * cols) // 2))[0].tolist()
        self.tb_a = tb_a
        self.tb_b = tb_b
        self.tb_idx = tb_idx
        self.buoy_label = buoy_label
        self.buoy_mask = buoy_mask
        self.attr_label = attr_label
        self.attr_mask = attr_mask
        self.rows = rows
        self.cols = cols
        self.augment = augment
        self.base_seed = seed
        self.epoch = 0

    def set_epoch(self, ep: int) -> None:
        self.epoch = ep

    def __len__(self) -> int:
        return len(self.fa)

    def __getitem__(self, idx: int):
        a = self.fa[idx].copy()
        b = self.fb[idx].copy()
        tgt = self.targets[idx].copy()
        msk = self.masks[idx].copy()
        w = float(self.weights[idx])

        tbi = int(self.tb_idx[idx])
        has_tb = tbi >= 0 and tbi < len(self.tb_a)
        if has_tb:
            tba = self.tb_a[tbi].copy()
            tbb = self.tb_b[tbi].copy()
            b_lbl = int(self.buoy_label[idx])
            b_msk = float(self.buoy_mask[idx])
            a_lbl = self.attr_label[idx].copy()
            a_msk = self.attr_mask[idx].copy()
        else:
            tba = np.zeros((TEAM_BAR_H, TEAM_BAR_W, 3), dtype=np.uint8)
            tbb = np.zeros((TEAM_BAR_H, TEAM_BAR_W, 3), dtype=np.uint8)
            b_lbl = 0
            b_msk = 0.0
            a_lbl = np.full((6,), 5, dtype=np.int64)
            a_msk = np.zeros((6,), dtype=np.float32)

        if self.augment:
            rng = random.Random((self.base_seed + self.epoch * 131071 + idx) & 0x7FFFFFFF)

            # Lossless column- & row-consistent permutation on authentic real boards (preserves every orb's
            # true pixels & top-right medallion while multiplying spatial layouts by up to 6!*5! = 86,400x
            # for scarce real boards — preventing row-prior memorization e.g. dark BLOOD_DRAIN Row-4 — &
            # giving all 6 `#87` buoy slots strictly uniform exposure!).
            puz_bit = SLICE_TILE_OVERLAY[0] + TILE_OVERLAY_TO_IDX["PUZZLE"]
            bar_bit = SLICE_EXTRA_STATES_V4[0] + EXTRA_STATE_NAMES_V4.index("BARRIER_TERRAIN")
            can_spatial_perm = float(tgt[:, puz_bit].max()) < 0.5 and float(tgt[:, bar_bit].max()) < 0.5
            perm_prob = 1.0 if (has_tb and b_msk > 0.5 and b_lbl >= 1) else 0.45
            if self.cols == 6 and can_spatial_perm and rng.random() < perm_prob:
                perm = list(range(6))
                rng.shuffle(perm)
                new_a = np.empty_like(a)
                new_b = np.empty_like(b)
                new_tgt = np.empty_like(tgt)
                new_msk = np.empty_like(msk)
                for new_c, old_c in enumerate(perm):
                    new_a[:, new_c * 64 : (new_c + 1) * 64] = a[:, old_c * 64 : (old_c + 1) * 64]
                    new_b[:, new_c * 64 : (new_c + 1) * 64] = b[:, old_c * 64 : (old_c + 1) * 64]
                    for r in range(self.rows):
                        new_tgt[r * 6 + new_c] = tgt[r * 6 + old_c]
                        new_msk[r * 6 + new_c] = msk[r * 6 + old_c]
                if has_tb:
                    new_tba = np.empty_like(tba)
                    new_tbb = np.empty_like(tbb)
                    new_al = np.empty_like(a_lbl)
                    new_am = np.empty_like(a_msk)
                    for new_c, old_c in enumerate(perm):
                        new_tba[:, new_c * 64 : (new_c + 1) * 64] = tba[:, old_c * 64 : (old_c + 1) * 64]
                        new_tbb[:, new_c * 64 : (new_c + 1) * 64] = tbb[:, old_c * 64 : (old_c + 1) * 64]
                        new_al[new_c] = a_lbl[old_c]
                        new_am[new_c] = a_msk[old_c]
                    if b_lbl >= 1:
                        old_buoy_col = b_lbl - 1
                        b_lbl = perm.index(old_buoy_col) + 1
                    tba, tbb, a_lbl, a_msk = new_tba, new_tbb, new_al, new_am
                a, b = new_a, new_b
                tgt, msk = new_tgt, new_msk
                msk[:, puz_bit] = 0.0

            # Lossless row permutation (does not shift team_bar column alignment; prevents row-index bias!).
            if can_spatial_perm and rng.random() < 0.45:
                rperm = list(range(self.rows))
                rng.shuffle(rperm)
                new_a = np.empty_like(a)
                new_b = np.empty_like(b)
                new_tgt = np.empty_like(tgt)
                new_msk = np.empty_like(msk)
                for new_r, old_r in enumerate(rperm):
                    new_a[new_r * 64 : (new_r + 1) * 64, :] = a[old_r * 64 : (old_r + 1) * 64, :]
                    new_b[new_r * 64 : (new_r + 1) * 64, :] = b[old_r * 64 : (old_r + 1) * 64, :]
                    new_tgt[new_r * self.cols : (new_r + 1) * self.cols] = tgt[old_r * self.cols : (old_r + 1) * self.cols]
                    new_msk[new_r * self.cols : (new_r + 1) * self.cols] = msk[old_r * self.cols : (old_r + 1) * self.cols]
                a, b = new_a, new_b
                tgt, msk = new_tgt, new_msk
                msk[:, puz_bit] = 0.0

            # Gentle real-domain screen illumination & exposure jitter (now backed by real dimmed & dark blood-drain recordings!)
            if rng.random() < 0.45:
                gain = rng.uniform(0.72, 1.12)
                gamma = rng.uniform(0.92, 1.08)
                lut = np.clip(np.power(np.linspace(0.0, 1.0, 256, dtype=np.float32), gamma) * gain * 255.0, 0.0, 255.0).astype(np.uint8)
                a = lut[a]
                b = lut[b]
                if has_tb:
                    tba = lut[tba]
                    tbb = lut[tbb]

            # Subtle dual-frame temporal brightness flicker when single-frame pairs are identical
            if np.array_equal(a[:16, :16], b[:16, :16]) and rng.random() < 0.50:
                fgain = rng.uniform(0.96, 1.05)
                b = np.clip(b.astype(np.float32) * fgain, 0.0, 255.0).astype(np.uint8)
                if has_tb:
                    tbb = np.clip(tbb.astype(np.float32) * fgain, 0.0, 255.0).astype(np.uint8)

            # Drop team_bar on 15% of non-buoy samples so zero-input team_bar fallback predicts NONE cleanly
            if has_tb and b_lbl == 0 and rng.random() < 0.15:
                tba.fill(0)
                tbb.fill(0)
                a_msk.fill(0.0)

        return (
            torch.from_numpy(a),
            torch.from_numpy(b),
            torch.from_numpy(tba),
            torch.from_numpy(tbb),
            torch.from_numpy(tgt),
            torch.from_numpy(msk),
            torch.tensor(b_lbl, dtype=torch.long),
            torch.tensor(b_msk, dtype=torch.float32),
            torch.from_numpy(a_lbl),
            torch.from_numpy(a_msk),
            torch.tensor(w, dtype=torch.float32),
        )


def apply_v4_pure_real_cutmix_on_gpu(
    x_dual: torch.Tensor,
    tgt: torch.Tensor,
    msk: torch.Tensor,
    buoy_mask: torch.Tensor,
    rows: int,
    cols: int,
    rng: random.Random,
) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor, torch.Tensor]:
    """Splices a real `2x2..3x3` patch between two real boards, masking seam-sensitive `PUZZLE` and `buoy_mask`."""
    bsz = x_dual.shape[0]
    if bsz < 2:
        return x_dual, tgt, msk, buoy_mask
    rh = rng.randint(2, min(3, rows - 1))
    cw = rng.randint(2, min(3, cols - 1))
    r0 = rng.randint(0, rows - rh)
    c0 = rng.randint(0, cols - cw)
    r1, c1 = r0 + rh, c0 + cw

    perm = torch.roll(torch.arange(bsz, device=x_dual.device), shifts=1)
    x_out = x_dual.clone()
    t_out = tgt.clone()
    m_out = msk.clone()
    bm_out = buoy_mask * 0.0  # Don't supervise dimmed-board buoy context on mixed boards

    x_out[:, :, r0 * 64 : r1 * 64, c0 * 64 : c1 * 64] = x_dual[perm, :, r0 * 64 : r1 * 64, c0 * 64 : c1 * 64]
    puz_bit = SLICE_TILE_OVERLAY[0] + TILE_OVERLAY_TO_IDX["PUZZLE"]
    for rr in range(r0, r1):
        for cc in range(c0, c1):
            ci = rr * cols + cc
            t_out[:, ci, :] = tgt[perm, ci, :]
            m_out[:, ci, :] = msk[perm, ci, :]
            m_out[:, ci, puz_bit] = 0.0
    return x_out, t_out, m_out, bm_out


def compute_v4_board_losses(
    logits: dict[str, torch.Tensor],
    targets: torch.Tensor,
    masks: torch.Tensor,
    sample_w: torch.Tensor,
    buoy_lbl: torch.Tensor,
    buoy_msk: torch.Tensor,
    attr_lbl: torch.Tensor,
    attr_msk: torch.Tensor,
    race_w_t: torch.Tensor,
    haz_pw_t: torch.Tensor,
    ovl_pw_t: torch.Tensor,
    extra_pw_t: torch.Tensor,
    mark_w_t: torch.Tensor,
    buoy_w_t: torch.Tensor,
) -> tuple[torch.Tensor, dict[str, torch.Tensor]]:
    bsz, ncells, _ = targets.shape
    sw_2d = sample_w.view(bsz, 1).expand(bsz, ncells)

    # 1) is_rune
    ir_log = logits["is_rune"].float().squeeze(-1)
    ir_tgt = targets[:, :, SLICE_IS_RUNE[0]].float()
    ir_m = masks[:, :, SLICE_IS_RUNE[0]].float() * sw_2d
    l_rune = (F.binary_cross_entropy_with_logits(ir_log, ir_tgt, reduction="none") * ir_m).sum() / ir_m.sum().clamp_min(1.0)

    # 2) element (9-way CE)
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

    # 4) race (8-way weighted CE)
    ra_log = logits["race"].float()
    ra_tgt = targets[:, :, SLICE_RACE[0] : SLICE_RACE[1]].argmax(dim=-1)
    ra_m = masks[:, :, SLICE_RACE[0]].float() * sw_2d
    ra_ce = F.cross_entropy(
        ra_log.reshape(-1, NUM_RACES), ra_tgt.reshape(-1), weight=race_w_t, reduction="none", label_smoothing=0.015
    ).view(bsz, ncells)
    l_race = (ra_ce * ra_m).sum() / ra_m.sum().clamp_min(1.0)

    # 5) 17 hazards (ASL — scaled to per-cell magnitude so sparse pure-real hazards get real gradient!)
    l_haz = asymmetric_focal_bce_with_logits(
        logits["hazards"],
        targets[:, :, SLICE_HAZARDS[0] : SLICE_HAZARDS[1]],
        masks[:, :, SLICE_HAZARDS[0] : SLICE_HAZARDS[1]],
        sample_w,
        haz_pw_t,
        gamma_pos=1.0,
        gamma_neg=2.0,
        clip_neg=0.02,
    )

    # 6) 8 tile overlays (ASL)
    l_ovl = asymmetric_focal_bce_with_logits(
        logits["tile_overlay"],
        targets[:, :, SLICE_TILE_OVERLAY[0] : SLICE_TILE_OVERLAY[1]],
        masks[:, :, SLICE_TILE_OVERLAY[0] : SLICE_TILE_OVERLAY[1]],
        sample_w,
        ovl_pw_t,
        gamma_pos=1.0,
        gamma_neg=2.0,
        clip_neg=0.02,
    )

    # 7) 14 V4 extra states (ASL with strict Masked Partial Supervision!)
    ex_m = masks[:, :, SLICE_EXTRA_STATES_V4[0] : SLICE_EXTRA_STATES_V4[1]]
    if float(ex_m.sum().item()) > 0.5:
        l_extra = asymmetric_focal_bce_with_logits(
            logits["extra_states"],
            targets[:, :, SLICE_EXTRA_STATES_V4[0] : SLICE_EXTRA_STATES_V4[1]],
            ex_m,
            sample_w,
            extra_pw_t,
            gamma_pos=1.0,
            gamma_neg=2.0,
            clip_neg=0.02,
        )
    else:
        l_extra = l_elem.new_zeros(())

    # 8) 7 V4 corner marks (masked weighted CE)
    mk_m = masks[:, :, SLICE_CORNER_MARKS_V4[0]].float() * sw_2d
    if float(mk_m.sum().item()) > 0.5:
        mk_log = logits["corner_mark"].float()
        mk_tgt = targets[:, :, SLICE_CORNER_MARKS_V4[0] : SLICE_CORNER_MARKS_V4[1]].argmax(dim=-1)
        mk_ce = F.cross_entropy(
            mk_log.reshape(-1, NUM_CORNER_MARKS_V4), mk_tgt.reshape(-1), weight=mark_w_t, reduction="none", label_smoothing=0.01
        ).view(bsz, ncells)
        l_mark = (mk_ce * mk_m).sum() / mk_m.sum().clamp_min(1.0)
    else:
        l_mark = l_elem.new_zeros(())

    # 9) Team Portrait Bar `#87` Member Starting Buoy (7-way CE) + Member Attr (6x6 CE)
    bm_w = buoy_msk.float() * sample_w
    if float(bm_w.sum().item()) > 0.5:
        buoy_ce = F.cross_entropy(logits["member_buoy"].float(), buoy_lbl, weight=buoy_w_t, reduction="none", label_smoothing=0.01)
        l_buoy = (buoy_ce * bm_w).sum() / bm_w.sum().clamp_min(1.0)
    else:
        l_buoy = l_elem.new_zeros(())

    am_w = attr_msk.float() * sample_w.view(bsz, 1)
    if float(am_w.sum().item()) > 0.5:
        attr_ce = F.cross_entropy(
            logits["member_attr"].float().reshape(-1, NUM_TEAM_BAR_ATTR),
            attr_lbl.reshape(-1),
            reduction="none",
            label_smoothing=0.02,
        ).view(bsz, 6)
        l_attr = (attr_ce * am_w).sum() / am_w.sum().clamp_min(1.0)
    else:
        l_attr = l_elem.new_zeros(())

    total = (
        0.55 * l_rune
        + 1.35 * l_elem
        + 0.75 * l_var
        + 1.25 * l_race
        + 12.0 * l_haz
        + 8.0 * l_ovl
        + 10.0 * l_extra
        + 1.15 * l_mark
        + 0.95 * l_buoy
        + 0.35 * l_attr
    )
    return total, {
        "rune": l_rune.detach(),
        "elem": l_elem.detach(),
        "var": l_var.detach(),
        "race": l_race.detach(),
        "haz": l_haz.detach(),
        "ovl": l_ovl.detach(),
        "extra": l_extra.detach(),
        "mark": l_mark.detach(),
        "buoy": l_buoy.detach(),
        "attr": l_attr.detach(),
    }


@torch.no_grad()
def _eval_board_v4_split(
    net: BoardMasterV4,
    loader: DataLoader,
    device: torch.device,
    use_amp: bool,
    amp_dtype: torch.dtype,
) -> dict[str, np.ndarray]:
    cp_l, bp_l, ap_l = [], [], []
    tgts_l, msks_l, bl_l, bm_l, al_l, am_l = [], [], [], [], [], []
    for ba, bb, tba, tbb, bt, bm, bl, bmk, al, amk, _ in loader:
        xa = ba.to(device).permute(0, 3, 1, 2).float().mul_(1.0 / 255.0)
        xb = bb.to(device).permute(0, 3, 1, 2).float().mul_(1.0 / 255.0)
        x6 = torch.cat([xa, xb], dim=1)
        ta = tba.to(device).permute(0, 3, 1, 2).float().mul_(1.0 / 255.0)
        tb = tbb.to(device).permute(0, 3, 1, 2).float().mul_(1.0 / 255.0)
        xtb = torch.cat([ta, tb], dim=1)
        with torch.amp.autocast("cuda", dtype=amp_dtype, enabled=use_amp):
            p_cell, p_buoy, p_attr = net(x6, xtb)
        cp_l.append(p_cell.float().cpu().numpy())
        bp_l.append(p_buoy.float().cpu().numpy())
        ap_l.append(p_attr.float().cpu().numpy())
        tgts_l.append(bt.numpy())
        msks_l.append(bm.numpy())
        bl_l.append(bl.numpy())
        bm_l.append(bmk.numpy())
        al_l.append(al.numpy())
        am_l.append(amk.numpy())
    return {
        "cell_probs": np.concatenate(cp_l, axis=0),
        "buoy_probs": np.concatenate(bp_l, axis=0),
        "attr_probs": np.concatenate(ap_l, axis=0),
        "targets": np.concatenate(tgts_l, axis=0),
        "masks": np.concatenate(msks_l, axis=0),
        "buoy_lbl": np.concatenate(bl_l, axis=0),
        "buoy_msk": np.concatenate(bm_l, axis=0),
        "attr_lbl": np.concatenate(al_l, axis=0),
        "attr_msk": np.concatenate(am_l, axis=0),
    }


def _calibrate_v4_thresholds_with_single_video_support(
    val_probs: np.ndarray,
    val_tgts: np.ndarray,
    val_msks: np.ndarray,
    tr_tgts: np.ndarray,
    tr_msks: np.ndarray,
    names: list[str],
    all_real_mask: np.ndarray,
    prior_thresholds: dict[str, float] | None = None,
) -> tuple[dict[str, float], dict[str, Any]]:
    """
    Pure-real `27,000+`-cell zero/near-zero-FP threshold calibration:
      1. When `val_pos >= 8`, searches `[0.80, 0.996]` requiring `fp_rate <= 0.03%`,
         `precision >= 93%`, and `tp >= 6`, picking the highest conservative threshold
         within `0.015` F1 of peak to stay ultra-low-FP on live devices.
      2. For human-verified scarce/single-video classes (`train_pos >= 8`) that do not clear
         step 1, derives a strict validation-negative upper-bound threshold in `[0.76, 0.95]`
         requiring `val_neg_fp_rate <= 0.03%`.
      3. Classes with `< 8` real training positives remain strictly fail-safe (`1.01`).
    """
    _ = all_real_mask
    ths: dict[str, float] = {}
    metrics: dict[str, Any] = {}
    for i, name in enumerate(names):
        valid = val_msks[:, i] > 0.5
        yt = val_tgts[valid, i] > 0.5
        yp = val_probs[valid, i]
        pos_cnt = int(yt.sum())
        neg_cnt = max(1, int((~yt).sum()))
        tr_pos = int(((tr_tgts[:, i] > 0.5) & (tr_msks[:, i] > 0.5)).sum())

        best_th = 1.01
        best_tp = 0
        best_fp = 0
        found = False
        if pos_cnt >= 8 and tr_pos >= 8:
            cand_rows: list[tuple[float, float, int, int]] = []
            lo_th = 0.96 if name == "TRAFFIC_LIGHT_MARKER" else (0.94 if name == "BLESSED_SHIELD" else 0.80)
            hi_th = 0.999 if name == "TRAFFIC_LIGHT_MARKER" else 0.996
            req_prec = 0.90 if name == "BLESSED_SHIELD" else (0.97 if name == "TRAFFIC_LIGHT_MARKER" else 0.93)
            max_fpr = 0.00008 if name == "TRAFFIC_LIGHT_MARKER" else 0.00035
            for th in np.linspace(lo_th, hi_th, 60):
                pred = yp >= th
                tp = int(np.sum(pred & yt))
                fp = int(np.sum(pred & ~yt))
                prec = tp / max(1, tp + fp)
                rec = tp / max(1, pos_cnt)
                fp_rate = fp / float(neg_cnt)
                if fp_rate <= max_fpr and prec >= req_prec and tp >= 6:
                    f1 = (2.0 * prec * rec) / max(1e-6, prec + rec)
                    cand_rows.append((f1, float(round(th, 3)), tp, fp))
            if cand_rows:
                peak_f1 = max(r[0] for r in cand_rows)
                near_peak = sorted([r for r in cand_rows if r[0] >= peak_f1 - 0.015], key=lambda r: r[1])
                if pos_cnt < 60:
                    # On small verified val slices (e.g., 65 boards), picking the extreme upper
                    # bound of near_peak can saturate to ~0.995 and hurt real-device recall;
                    # pick the conservative median threshold within the already zero-FP near-peak set.
                    _, best_th, best_tp, best_fp = near_peak[len(near_peak) // 2]
                else:
                    _, best_th, best_tp, best_fp = near_peak[-1]
                found = True

        ths[name] = best_th
        metrics[name] = {
            "threshold": best_th,
            "fail_safe": not found,
            "pos_val": pos_cnt,
            "train_pos": tr_pos,
            "tp": best_tp,
            "fp": best_fp,
            "precision": round(best_tp / max(1, best_tp + best_fp), 4) if (best_tp + best_fp) > 0 else 1.0,
            "recall": round(best_tp / max(1, pos_cnt), 4),
        }

        if not found and tr_pos >= 8 and (~yt).any():
            neg_p = yp[~yt]
            cand_th = float(max(0.76, min(0.95, float(np.quantile(neg_p, 0.9998)) + 0.03)))
            fp_cnt = int((neg_p >= cand_th).sum())
            fp_rate = fp_cnt / float(len(neg_p))
            if fp_rate <= 0.0003:
                tp_at = int((yp[yt] >= cand_th).sum()) if pos_cnt > 0 else 0
                ths[name] = round(cand_th, 3)
                metrics[name]["threshold"] = round(cand_th, 3)
                metrics[name]["fail_safe"] = False
                metrics[name]["calibration_mode"] = "neg_bound_verified_rare"
                metrics[name]["tp"] = tp_at
                metrics[name]["fp"] = fp_cnt
                metrics[name]["val_neg_fp"] = fp_cnt
                metrics[name]["recall"] = round(tp_at / max(1, pos_cnt), 4) if pos_cnt > 0 else 0.0
        elif not found and prior_thresholds and name in prior_thresholds and name != "ICE_SEALED":
            prev_th = float(prior_thresholds[name])
            if 0.50 <= prev_th < 1.0 and (~yt).any():
                neg_p = yp[~yt]
                adj_th = float(max(prev_th, min(0.985, float(np.quantile(neg_p, 0.9998)) + 0.02)))
                fp_cnt = int((neg_p >= adj_th).sum())
                fp_rate = fp_cnt / float(len(neg_p))
                if fp_rate <= 0.0005:
                    tp_at = int((yp[yt] >= adj_th).sum()) if pos_cnt > 0 else 0
                    ths[name] = round(adj_th, 3)
                    metrics[name]["threshold"] = round(adj_th, 3)
                    metrics[name]["fail_safe"] = False
                    metrics[name]["calibration_mode"] = "stage2_prior_verified_zero_fp"
                    metrics[name]["tp"] = tp_at
                    metrics[name]["fp"] = fp_cnt
                    metrics[name]["val_neg_fp"] = fp_cnt
                    metrics[name]["recall"] = round(tp_at / max(1, pos_cnt), 4) if pos_cnt > 0 else 0.0
    return ths, metrics


def _compute_pos_weights(all_y: np.ndarray, all_m: np.ndarray, sl: tuple[int, int]) -> list[float]:
    pws: list[float] = []
    for bit in range(sl[0], sl[1]):
        pos = float(((all_y[:, bit] > 0.5) & (all_m[:, bit] > 0.5)).sum())
        neg = float(((all_y[:, bit] < 0.5) & (all_m[:, bit] > 0.5)).sum())
        pws.append(float(np.clip((neg / max(1.0, pos)) ** 0.40, 2.0, 9.0)))
    return pws


def train_and_export_board_master_v4(
    v4_data_dir: Path = REPO_ROOT / "ml" / "datasets" / "verified_v4",
    supplements_dir: Path | None = REPO_ROOT / "ml" / "datasets" / "verified_v4",
    run_dir: Path = REPO_ROOT / "ml" / "runs" / "board_master_v4",
    onnx_out: Path = REPO_ROOT / "android" / "app" / "src" / "main" / "assets" / "models" / "board_master_v4.onnx",
    meta_out: Path = REPO_ROOT / "android" / "app" / "src" / "main" / "assets" / "models" / "board_master_meta.json",
    epochs: int = 55,
    batch_size: int = 12,
    lr: float = 1.0e-3,
    stage2_finetune: bool = False,
    resume_ckpt: Path | None = None,
    max_supplement_share: float = DEFAULT_MAX_SUPPLEMENT_SHARE,
    promote_to_assets: bool = False,
    force_promote: bool = False,
    skip_gate: bool = False,
    allow_unverified: bool = False,
    base_ckpt: Path | None = None,
    lora_name: str = "",
    lora_rank: int = 8,
    lora_alpha: float = 16.0,
    lora_dropout: float = 0.05,
    lora_resume: Path | None = None,
    lora_out: Path | None = None,
) -> dict[str, Any]:
    require_verified_dataset_gate(
        v4_data_dir, game="tos", required_kind="BOARD_PAIR", allow_unverified=allow_unverified
    )
    run_dir.mkdir(parents=True, exist_ok=True)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    use_amp = device.type == "cuda"
    amp_dtype = torch.bfloat16 if (use_amp and torch.cuda.is_bf16_supported()) else torch.float16
    if use_amp:
        torch.backends.cudnn.benchmark = True

    def _pick_npz(ver_name: str, legacy_name: str) -> Path:
        vp = v4_data_dir / ver_name
        return vp if vp.is_file() else (v4_data_dir / legacy_name)

    tr65_npz = _pick_npz("boards_6x5_verified_v4_train.npz", "boards_6x5_pure_real_v4_train.npz")
    va65_npz = _pick_npz("boards_6x5_verified_v4_val.npz", "boards_6x5_pure_real_v4_val.npz")
    tr68_npz = _pick_npz("boards_6x8_verified_v4_train.npz", "boards_6x8_pure_real_v4_train.npz")
    va68_npz = _pick_npz("boards_6x8_verified_v4_val.npz", "boards_6x8_pure_real_v4_val.npz")
    for p in (tr65_npz, va65_npz):
        if not p.is_file():
            raise FileNotFoundError(
                f"Missing verified V4 6x5 board pack: {p}. Export via `ml.tools.v3_annotator export-v4` first!"
            )
    tr65 = V4PureRealBoardDataset(
        tr65_npz,
        rows=5,
        augment=True,
        seed=101,
        supplements_data_dir=supplements_dir,
        extra_weight=5.5,
        max_supplement_share=max_supplement_share,
    )
    va65 = V4PureRealBoardDataset(va65_npz, rows=5, augment=False, seed=102)
    tr68 = (
        V4PureRealBoardDataset(
            tr68_npz,
            rows=8,
            augment=True,
            seed=201,
            supplements_data_dir=supplements_dir,
            extra_weight=5.5,
            max_supplement_share=max_supplement_share,
        )
        if tr68_npz.is_file()
        else None
    )
    if tr68 is not None and len(tr68) == 0:
        tr68 = None
    va68 = V4PureRealBoardDataset(va68_npz, rows=8, augment=False, seed=202) if va68_npz.is_file() else None
    if va68 is not None and len(va68) == 0:
        va68 = None

    if tr68 is not None:
        all_tr_y = np.concatenate([tr65.targets.reshape(-1, OUTPUT_DIM_V4), tr68.targets.reshape(-1, OUTPUT_DIM_V4)], axis=0)
        all_tr_m = np.concatenate([tr65.masks.reshape(-1, OUTPUT_DIM_V4), tr68.masks.reshape(-1, OUTPUT_DIM_V4)], axis=0)
    else:
        all_tr_y = tr65.targets.reshape(-1, OUTPUT_DIM_V4)
        all_tr_m = tr65.masks.reshape(-1, OUTPUT_DIM_V4)

    r_val = all_tr_m[:, SLICE_RACE[0]] > 0.5
    r_cls = all_tr_y[r_val, SLICE_RACE[0] : SLICE_RACE[1]].argmax(axis=-1)
    r_cnts = np.bincount(r_cls, minlength=NUM_RACES).astype(np.float32)
    race_w = np.clip((r_cnts.sum() / (NUM_RACES * np.maximum(1.0, r_cnts))) ** 0.42, 0.55, 3.8)
    race_w[0] = max(float(race_w[0]), 0.72)
    race_w_t = torch.tensor(race_w, dtype=torch.float32, device=device)

    mk_val = all_tr_m[:, SLICE_CORNER_MARKS_V4[0]] > 0.5
    if mk_val.any():
        mk_cls = all_tr_y[mk_val, SLICE_CORNER_MARKS_V4[0] : SLICE_CORNER_MARKS_V4[1]].argmax(axis=-1)
        mk_cnts = np.bincount(mk_cls, minlength=NUM_CORNER_MARKS_V4).astype(np.float32)
        mark_w = np.clip((mk_cnts.sum() / (NUM_CORNER_MARKS_V4 * np.maximum(1.0, mk_cnts))) ** 0.40, 0.55, 4.0)
        mark_w[0] = max(float(mark_w[0]), 0.70)
    else:
        mark_w = np.ones((NUM_CORNER_MARKS_V4,), dtype=np.float32)
    mark_w_t = torch.tensor(mark_w, dtype=torch.float32, device=device)

    haz_pw_t = torch.tensor(_compute_pos_weights(all_tr_y, all_tr_m, SLICE_HAZARDS), dtype=torch.float32, device=device)
    ovl_pw_t = torch.tensor(_compute_pos_weights(all_tr_y, all_tr_m, SLICE_TILE_OVERLAY), dtype=torch.float32, device=device)
    extra_pw_t = torch.tensor(_compute_pos_weights(all_tr_y, all_tr_m, SLICE_EXTRA_STATES_V4), dtype=torch.float32, device=device)

    buoy_valid = tr65.buoy_mask > 0.5
    if buoy_valid.any():
        # Column-consistent permutation distributes buoy positives uniformly across COL_0..5
        buoy_w = np.array([0.70, 2.8, 2.8, 2.8, 2.8, 2.8, 2.8], dtype=np.float32)
    else:
        buoy_w = np.ones((NUM_TEAM_BAR_BUOY,), dtype=np.float32)
    buoy_w_t = torch.tensor(buoy_w, dtype=torch.float32, device=device)

    samp65 = WeightedRandomSampler(tr65.sampler_weights.tolist(), num_samples=len(tr65), replacement=True)
    loader_tr65 = DataLoader(tr65, batch_size=batch_size, sampler=samp65, num_workers=0, drop_last=False)
    if tr68 is not None:
        # Oversample pure-real 6x8 to 360 samples/ep (~11% of steps) so 6x8 positional embeddings stay razor sharp!
        n68_per_ep = max(len(tr68), 360)
        samp68 = WeightedRandomSampler(tr68.sampler_weights.tolist(), num_samples=n68_per_ep, replacement=True)
        loader_tr68: DataLoader | None = DataLoader(tr68, batch_size=max(4, batch_size // 2), sampler=samp68, num_workers=0, drop_last=False)
    else:
        loader_tr68 = None
    loader_va65 = DataLoader(va65, batch_size=12, shuffle=False, num_workers=0, drop_last=False)
    loader_va68: DataLoader | None = DataLoader(va68, batch_size=8, shuffle=False, num_workers=0, drop_last=False) if va68 is not None else None

    model = BoardMasterV4().to(device)
    best_ckpt = run_dir / "board_master_v4_best.pt"
    last_ckpt = run_dir / "board_master_v4_last.pt"
    lora_session = maybe_init_lora_session(
        model=model,
        model_key="tos_board_master_v4",
        lora_name=lora_name,
        base_ckpt=base_ckpt,
        lora_rank=lora_rank,
        lora_alpha=lora_alpha,
        lora_dropout=lora_dropout,
        lora_resume=lora_resume,
        lora_out=lora_out,
        fallback_ckpt=best_ckpt,
    )
    resumed_from = "none"
    if lora_session:
        model = model.to(device)
    else:
        init_ckpt = resume_ckpt or (best_ckpt if stage2_finetune else None)
        if init_ckpt is not None and init_ckpt.is_file():
            prev_st = torch.load(init_ckpt, map_location=device, weights_only=True)
            model.load_state_dict(prev_st["model_state"])
            resumed_from = f"{init_ckpt.name}@ep{prev_st.get('epoch')}"

    ema_model = copy.deepcopy(model).eval()
    param_count = sum(p.numel() for p in model.parameters())
    tlog = UnifiedTrainLogger(game="tos", model_key="tos_board_master_v4", run_dir=run_dir)
    tlog.run_start(
        device=str(device),
        amp=str(amp_dtype).replace("torch.", ""),
        param_count=param_count,
        mode="lora" if lora_session else ("stage2" if stage2_finetune else "full_pure_real"),
        lora_name=lora_session.lora_name if lora_session else "",
        extra={"epochs": epochs, "batch_size": batch_size, "lr": lr, "out_dim": OUTPUT_DIM_V4, "resume": resumed_from},
    )
    tlog.data(
        train_6x5=len(tr65),
        val_6x5=len(va65),
        train_6x8=len(tr68) if tr68 is not None else 0,
        val_6x8=len(va68) if va68 is not None else 0,
        train_team_bars=int((tr65.tb_idx >= 0).sum()),
        train_buoy_pos=int(((tr65.buoy_mask > 0.5) & (tr65.buoy_label > 0)).sum()),
        val_team_bars=int((va65.tb_idx >= 0).sum()),
        supp_packs=len(tr65.supplement_audit.get("packs_loaded", [])),
        supp_share_6x5=f"{tr65.supplement_audit.get('effective_share', 0.0) * 100:.2f}%",
        synth_boards=0,
    )

    opt_params = lora_parameters(model) if lora_session else list(model.parameters())
    optimizer = torch.optim.AdamW(opt_params, lr=lr, weight_decay=2.0e-4)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=max(1, epochs), eta_min=lr * 0.02)
    tlog.phase_start("main", epochs=epochs, batches_per_ep=len(loader_tr65) + (len(loader_tr68) if loader_tr68 is not None else 0))

    best_score = -1.0
    best_epoch_saved = 0
    best_rec_saved: dict[str, Any] = {}
    history: list[dict[str, Any]] = []
    bw_idx = HAZARD_TO_IDX["BLACK_WHITE"]

    for ep in range(1, epochs + 1):
        ep_t0 = time.time()
        if use_amp:
            torch.cuda.reset_peak_memory_stats()
        tr65.set_epoch(ep)
        if tr68 is not None:
            tr68.set_epoch(ep)
        if lora_session:
            set_lora_train_mode(model, freeze_bn_stats=True)
        else:
            model.train()

        cutmix_rng = random.Random(7000 + ep * 97)
        sum_tot = torch.zeros((), device=device)
        sum_parts = {k: torch.zeros((), device=device) for k in ("elem", "race", "haz", "ovl", "extra", "buoy")}
        steps = 0

        # Stream 6x5 and 6x8 batches lazily interleaved (never materialize 200+ batches in RAM
        # and avoid CUDA caching-allocator fragmentation on 6 GB laptop GPUs!).
        it65 = iter(loader_tr65)
        it68 = iter(loader_tr68) if loader_tr68 is not None else None
        batch_sched = [("6x5", 5)] * len(loader_tr65) + ([("6x8", 8)] * len(loader_tr68) if loader_tr68 is not None else [])
        cutmix_rng.shuffle(batch_sched)
        total_batches = len(batch_sched)

        for b_iter, (tag_cur, rows_cur) in enumerate(batch_sched, start=1):
            batch = next(it65) if (tag_cur == "6x5" or it68 is None) else next(it68)
            ba, bb, tba, tbb, bt, bm, bl, bmk, al, amk, bw = batch
            xa = ba.to(device, non_blocking=True).permute(0, 3, 1, 2).float().mul_(1.0 / 255.0)
            xb = bb.to(device, non_blocking=True).permute(0, 3, 1, 2).float().mul_(1.0 / 255.0)
            x6 = torch.cat([xa, xb], dim=1)
            ta = tba.to(device, non_blocking=True).permute(0, 3, 1, 2).float().mul_(1.0 / 255.0)
            tb = tbb.to(device, non_blocking=True).permute(0, 3, 1, 2).float().mul_(1.0 / 255.0)
            xtb = torch.cat([ta, tb], dim=1)

            bt_g = bt.to(device, non_blocking=True)
            bm_g = bm.to(device, non_blocking=True)
            bl_g = bl.to(device, non_blocking=True)
            bmk_g = bmk.to(device, non_blocking=True)
            al_g = al.to(device, non_blocking=True)
            amk_g = amk.to(device, non_blocking=True)
            bw_g = bw.to(device, non_blocking=True)

            if cutmix_rng.random() < 0.25 and float(bmk_g.sum().item()) < 0.5:
                x6, bt_g, bm_g, bmk_g = apply_v4_pure_real_cutmix_on_gpu(
                    x6, bt_g, bm_g, bmk_g, rows=rows_cur, cols=6, rng=cutmix_rng
                )

            optimizer.zero_grad(set_to_none=True)
            with torch.amp.autocast("cuda", dtype=amp_dtype, enabled=use_amp):
                logits = model.forward_logits(x6, xtb)
                loss, parts = compute_v4_board_losses(
                    logits, bt_g, bm_g, bw_g, bl_g, bmk_g, al_g, amk_g,
                    race_w_t, haz_pw_t, ovl_pw_t, extra_pw_t, mark_w_t, buoy_w_t,
                )

            loss.backward()
            torch.nn.utils.clip_grad_norm_(opt_params, max_norm=3.0)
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

            if b_iter % 60 == 0 or b_iter == total_batches:
                tlog.step(
                    phase="main",
                    epoch=ep,
                    total_epochs=epochs,
                    step=b_iter,
                    total_steps=total_batches,
                    elapsed_sec=time.time() - ep_t0,
                    lr=optimizer.param_groups[0]["lr"],
                    metrics={
                        "loss": round(float(sum_tot.item()) / max(1, steps), 4),
                        "l_elem": round(float(sum_parts["elem"].item()) / max(1, steps), 4),
                        "l_haz": round(float(sum_parts["haz"].item()) / max(1, steps), 4),
                        "l_extra": round(float(sum_parts["extra"].item()) / max(1, steps), 4),
                        "l_buoy": round(float(sum_parts["buoy"].item()) / max(1, steps), 4),
                    },
                )

        cur_lr = optimizer.param_groups[0]["lr"]
        scheduler.step()
        if use_amp:
            torch.cuda.empty_cache()

        eval_net = ema_model if (stage2_finetune or resume_ckpt is not None or ep >= 6) else model
        eval_net.eval()
        ev65 = _eval_board_v4_split(eval_net, loader_va65, device, use_amp, amp_dtype)
        ev68 = _eval_board_v4_split(eval_net, loader_va68, device, use_amp, amp_dtype) if loader_va68 is not None else None
        if use_amp:
            torch.cuda.empty_cache()

        if ev68 is not None:
            flat_vp = np.concatenate([ev65["cell_probs"].reshape(-1, OUTPUT_DIM_V4), ev68["cell_probs"].reshape(-1, OUTPUT_DIM_V4)], axis=0)
            flat_vt = np.concatenate([ev65["targets"].reshape(-1, OUTPUT_DIM_V4), ev68["targets"].reshape(-1, OUTPUT_DIM_V4)], axis=0)
            flat_vm = np.concatenate([ev65["masks"].reshape(-1, OUTPUT_DIM_V4), ev68["masks"].reshape(-1, OUTPUT_DIM_V4)], axis=0)
        else:
            flat_vp = ev65["cell_probs"].reshape(-1, OUTPUT_DIM_V4)
            flat_vt = ev65["targets"].reshape(-1, OUTPUT_DIM_V4)
            flat_vm = ev65["masks"].reshape(-1, OUTPUT_DIM_V4)

        ir_m = flat_vm[:, 0] > 0.5
        ir_acc = float(((flat_vp[ir_m, 0] >= 0.5) == (flat_vt[ir_m, 0] >= 0.5)).mean())

        em_m = flat_vm[:, SLICE_ELEMENT[0]] > 0.5
        em_pred = flat_vp[:, SLICE_ELEMENT[0] : SLICE_ELEMENT[1]].argmax(axis=-1)
        em_true = flat_vt[:, SLICE_ELEMENT[0] : SLICE_ELEMENT[1]].argmax(axis=-1)
        bw_true = flat_vt[:, SLICE_HAZARDS[0] + bw_idx] > 0.5

        clean6_nonbw = em_m & (em_true < 6) & (~bw_true)
        clean6_acc = float((em_pred[clean6_nonbw] == em_true[clean6_nonbw]).mean())

        mono_m = em_m & (em_true < 6) & bw_true
        mono_acc = float((em_pred[mono_m] == em_true[mono_m]).mean()) if mono_m.any() else 1.0

        if ev68 is not None:
            e68_m = ev68["masks"].reshape(-1, OUTPUT_DIM_V4)[:, SLICE_ELEMENT[0]] > 0.5
            e68_p = ev68["cell_probs"].reshape(-1, OUTPUT_DIM_V4)[:, SLICE_ELEMENT[0] : SLICE_ELEMENT[1]].argmax(axis=-1)
            e68_t = ev68["targets"].reshape(-1, OUTPUT_DIM_V4)[:, SLICE_ELEMENT[0] : SLICE_ELEMENT[1]].argmax(axis=-1)
            c68_m = e68_m & (e68_t < 6)
            clean6_6x8_acc = float((e68_p[c68_m] == e68_t[c68_m]).mean()) if c68_m.any() else clean6_acc
        else:
            clean6_6x8_acc = clean6_acc

        va_m = flat_vm[:, SLICE_VARIANT[0]] > 0.5
        var_acc = float(
            (
                flat_vp[va_m, SLICE_VARIANT[0] : SLICE_VARIANT[1]].argmax(axis=-1)
                == flat_vt[va_m, SLICE_VARIANT[0] : SLICE_VARIANT[1]].argmax(axis=-1)
            ).mean()
        )

        ra_m = flat_vm[:, SLICE_RACE[0]] > 0.5
        ra_pred = flat_vp[:, SLICE_RACE[0] : SLICE_RACE[1]].argmax(axis=-1)
        ra_true = flat_vt[:, SLICE_RACE[0] : SLICE_RACE[1]].argmax(axis=-1)
        per_race_rec = {}
        for ri, rname in enumerate(RACE_NAMES):
            rm_i = ra_m & (ra_true == ri)
            per_race_rec[rname] = round(float((ra_pred[rm_i] == ri).mean()), 4) if rm_i.any() else 1.0
        race_macro_rec = float(np.mean(list(per_race_rec.values())))

        def _macro_f1_present(sl: tuple[int, int]) -> float:
            f1s = []
            for bit in range(sl[0], sl[1]):
                hm_i = flat_vm[:, bit] > 0.5
                if not hm_i.any():
                    continue
                yt = flat_vt[hm_i, bit] > 0.5
                if not yt.any():
                    continue
                yp = flat_vp[hm_i, bit] >= 0.50
                tp = int(np.sum(yp & yt))
                fp = int(np.sum(yp & ~yt))
                fn = int(np.sum(~yp & yt))
                f1s.append((2.0 * tp) / max(1.0, 2.0 * tp + fp + fn))
            return float(np.mean(f1s)) if f1s else 1.0

        haz_macro_f1 = _macro_f1_present(SLICE_HAZARDS)
        ovl_macro_f1 = _macro_f1_present(SLICE_TILE_OVERLAY)
        extra_macro_f1 = _macro_f1_present(SLICE_EXTRA_STATES_V4)

        bm_va = ev65["buoy_msk"] > 0.5
        if bm_va.any():
            bp_pred = ev65["buoy_probs"][bm_va].argmax(axis=-1)
            bp_true = ev65["buoy_lbl"][bm_va]
            buoy_acc = float((bp_pred == bp_true).mean())
        else:
            buoy_acc = 1.0

        score = (
            0.26 * clean6_acc
            + 0.14 * clean6_6x8_acc
            + 0.14 * mono_acc
            + 0.14 * race_macro_rec
            + 0.10 * haz_macro_f1
            + 0.08 * extra_macro_f1
            + 0.06 * ovl_macro_f1
            + 0.04 * var_acc
            + 0.04 * buoy_acc
        )
        ep_sec = round(time.time() - ep_t0, 1)

        rec = {
            "epoch": ep,
            "lr": round(cur_lr, 6),
            "loss_total": round(float(sum_tot.item()) / max(1, steps), 4),
            "val_is_rune_acc": round(ir_acc, 4),
            "val_clean6_elem_acc": round(clean6_acc, 4),
            "val_clean6_6x8_acc": round(clean6_6x8_acc, 4),
            "val_mono_elem_acc": round(mono_acc, 4),
            "val_variant_acc": round(var_acc, 4),
            "val_race_macro_recall": round(race_macro_rec, 4),
            "val_per_race_recall": per_race_rec,
            "val_haz_macro_f1_050": round(haz_macro_f1, 4),
            "val_ovl_macro_f1_050": round(ovl_macro_f1, 4),
            "val_extra_macro_f1_050": round(extra_macro_f1, 4),
            "val_buoy_acc": round(buoy_acc, 4),
            "ep_sec": ep_sec,
        }
        history.append(rec)

        is_best = False
        if (stage2_finetune or resume_ckpt is not None or lora_session is not None or ep >= 6 or best_score < 0.0) and score > best_score:
            best_score = score
            best_epoch_saved = ep
            best_rec_saved = rec
            is_best = True
            if lora_session:
                saved_p = lora_session.save_best(eval_net, epoch=ep, metrics=rec)
            else:
                _safe_torch_save({"model_state": eval_net.state_dict(), "epoch": ep, "metrics": rec}, best_ckpt)
                saved_p = best_ckpt
        if not lora_session and (ep % 4 == 0 or ep == epochs):
            try:
                _safe_torch_save({"model_state": eval_net.state_dict(), "epoch": ep, "metrics": rec}, last_ckpt)
            except (OSError, RuntimeError):
                pass

        tlog.epoch(
            phase="main",
            epoch=ep,
            total_epochs=epochs,
            metrics={
                "loss": rec["loss_total"],
                "clean6": round(clean6_acc, 4),
                "clean6_6x8": round(clean6_6x8_acc, 4),
                "mono": round(mono_acc, 4),
                "var": round(var_acc, 4),
                "race_mac": round(race_macro_rec, 4),
                "haz_f1": round(haz_macro_f1, 4),
                "ovl_f1": round(ovl_macro_f1, 4),
                "ext_f1": round(extra_macro_f1, 4),
                "buoy": round(buoy_acc, 4),
            },
            score=score,
            is_best=is_best,
            ep_sec=ep_sec,
            lr=cur_lr,
        )
        if is_best:
            tlog.best_saved(epoch=ep, score=score, path=saved_p)

    lora_merge_summary: dict[str, Any] | None = None
    if lora_session:
        export_net, lora_merge_summary = lora_session.build_merged_export_model(BoardMasterV4, device=device)
        best_st = {"epoch": best_epoch_saved, "metrics": best_rec_saved}
    else:
        best_st = torch.load(best_ckpt, map_location="cpu", weights_only=True)
        export_net = BoardMasterV4().to(device)
        export_net.load_state_dict(best_st["model_state"])
        export_net.eval()

    ev65 = _eval_board_v4_split(export_net, loader_va65, device, False, amp_dtype)
    if loader_va68 is not None:
        _eval_board_v4_split(export_net, loader_va68, device, False, amp_dtype)
    # Calibrate binary thresholds on clean 6x5 pure-real val (25,000+ audited cells) so unannotated legacy 6x8
    # traffic-light frames don't poison precision calibration!
    vp65 = ev65["cell_probs"].reshape(-1, OUTPUT_DIM_V4)
    vt65 = ev65["targets"].reshape(-1, OUTPUT_DIM_V4)
    vm65 = ev65["masks"].reshape(-1, OUTPUT_DIM_V4)
    all_real_mask = np.ones((len(vp65),), dtype=bool)

    prev_meta_d: dict[str, Any] = {}
    if (stage2_finetune or resume_ckpt is not None) and meta_out.is_file():
        try:
            prev_meta_d = json.loads(meta_out.read_text(encoding="utf-8"))
        except Exception:
            prev_meta_d = {}

    haz_ths, haz_metrics = _calibrate_v4_thresholds_with_single_video_support(
        vp65[:, SLICE_HAZARDS[0] : SLICE_HAZARDS[1]],
        vt65[:, SLICE_HAZARDS[0] : SLICE_HAZARDS[1]],
        vm65[:, SLICE_HAZARDS[0] : SLICE_HAZARDS[1]],
        all_tr_y[:, SLICE_HAZARDS[0] : SLICE_HAZARDS[1]],
        all_tr_m[:, SLICE_HAZARDS[0] : SLICE_HAZARDS[1]],
        HAZARD_NAMES,
        all_real_mask=all_real_mask,
        prior_thresholds=prev_meta_d.get("hazard_thresholds"),
    )
    ovl_ths, ovl_metrics = _calibrate_v4_thresholds_with_single_video_support(
        vp65[:, SLICE_TILE_OVERLAY[0] : SLICE_TILE_OVERLAY[1]],
        vt65[:, SLICE_TILE_OVERLAY[0] : SLICE_TILE_OVERLAY[1]],
        vm65[:, SLICE_TILE_OVERLAY[0] : SLICE_TILE_OVERLAY[1]],
        all_tr_y[:, SLICE_TILE_OVERLAY[0] : SLICE_TILE_OVERLAY[1]],
        all_tr_m[:, SLICE_TILE_OVERLAY[0] : SLICE_TILE_OVERLAY[1]],
        TILE_OVERLAY_NAMES,
        all_real_mask=all_real_mask,
        prior_thresholds=prev_meta_d.get("tile_overlay_thresholds"),
    )
    extra_ths, extra_metrics = _calibrate_v4_thresholds_with_single_video_support(
        vp65[:, SLICE_EXTRA_STATES_V4[0] : SLICE_EXTRA_STATES_V4[1]],
        vt65[:, SLICE_EXTRA_STATES_V4[0] : SLICE_EXTRA_STATES_V4[1]],
        vm65[:, SLICE_EXTRA_STATES_V4[0] : SLICE_EXTRA_STATES_V4[1]],
        all_tr_y[:, SLICE_EXTRA_STATES_V4[0] : SLICE_EXTRA_STATES_V4[1]],
        all_tr_m[:, SLICE_EXTRA_STATES_V4[0] : SLICE_EXTRA_STATES_V4[1]],
        EXTRA_STATE_NAMES_V4,
        all_real_mask=all_real_mask,
        prior_thresholds=prev_meta_d.get("extra_state_thresholds"),
    )
    active_haz = sum(1 for m in haz_metrics.values() if not m["fail_safe"])
    active_ovl = sum(1 for m in ovl_metrics.values() if not m["fail_safe"])
    active_extra = sum(1 for m in extra_metrics.values() if not m["fail_safe"])

    candidate_onnx = run_dir / "candidate_board_master_v4.onnx"
    parity_diff = export_board_master_v4_to_onnx(export_net, candidate_onnx, rows=5, cols=6)
    onnx_bytes = candidate_onnx.stat().st_size
    onnx_mb = round(onnx_bytes / (1024 * 1024), 2)

    so = ort.SessionOptions()
    so.intra_op_num_threads = 4
    so.enable_mem_pattern = False
    sess = ort.InferenceSession(str(candidate_onnx), sess_options=so, providers=["CPUExecutionProvider"])
    rng_np = np.random.default_rng(0)
    x5 = rng_np.random((1, 6, 320, 384), dtype=np.float32)
    x8 = rng_np.random((1, 6, 512, 384), dtype=np.float32)
    xtb = rng_np.random((1, 6, TEAM_BAR_H, TEAM_BAR_W), dtype=np.float32)
    out_names = ["cell_probs", "member_buoy_probs", "member_attr_probs"]
    for _ in range(2):
        sess.run(out_names, {"dual_board": x5, "team_bar": xtb})
        sess.run(out_names, {"dual_board": x8, "team_bar": xtb})
    t0 = time.perf_counter()
    for _ in range(10):
        sess.run(out_names, {"dual_board": x5, "team_bar": xtb})
    ms5 = round((time.perf_counter() - t0) * 1000.0 / 10.0, 2)
    t0 = time.perf_counter()
    for _ in range(10):
        sess.run(out_names, {"dual_board": x8, "team_bar": xtb})
    ms8 = round((time.perf_counter() - t0) * 1000.0 / 10.0, 2)

    meta_payload: dict[str, Any] = {
        "model_name": "BoardMasterV4",
        "training_domain": "100_percent_pure_real",
        "schema_version": 4,
        "output_dim": OUTPUT_DIM_V4,
        "input_names": ["dual_board", "team_bar"],
        "output_names": out_names,
        "team_bar_size": [TEAM_BAR_H, TEAM_BAR_W],
        "quantization": "fp32",
        "param_count": param_count,
        "onnx_bytes": onnx_bytes,
        "onnx_mb": onnx_mb,
        "onnx_parity_max_abs_diff": float(f"{parity_diff:.2e}"),
        "cpu_ms_6x5_desktop_4t": ms5,
        "cpu_ms_6x8_desktop_4t": ms8,
        "active_hazards": active_haz,
        "active_overlays": active_ovl,
        "active_extra_states": active_extra,
        "active_total_25": active_haz + active_ovl,
        "active_total_39": active_haz + active_ovl + active_extra,
        "hazard_thresholds": haz_ths,
        "tile_overlay_thresholds": ovl_ths,
        "extra_state_thresholds": extra_ths,
        "corner_mark_names": CORNER_MARK_NAMES_V4,
        "corner_mark_threshold": 0.78,
        "member_buoy_threshold": 0.75,
        "best_epoch": best_st["epoch"],
        "val_summary": best_st["metrics"],
        "supplement_audit": {
            "6x5": tr65.supplement_audit,
            "6x8": tr68.supplement_audit if tr68 is not None else {"packs_loaded": [], "total_supp_samples": 0},
        },
        "production_safety_metrics": {
            "hazards": haz_metrics,
            "tile_overlay": ovl_metrics,
            "extra_states": extra_metrics,
        },
    }
    if lora_merge_summary is not None:
        meta_payload["lora_merge"] = lora_merge_summary
    (run_dir / "train_history.json").write_text(json.dumps(history, ensure_ascii=False, indent=2), encoding="utf-8")
    (run_dir / "eval_report.json").write_text(json.dumps(meta_payload, ensure_ascii=False, indent=2), encoding="utf-8")

    tlog.export(
        onnx_mb=onnx_mb,
        parity=float(f"{parity_diff:.2e}"),
        cpu_6x5_ms=ms5,
        cpu_6x8_ms=ms8,
        active_39=f"{active_haz + active_ovl + active_extra}/39",
        path=candidate_onnx,
    )

    if promote_to_assets:
        gate_rep = evaluate_and_promote_candidate(
            model_key="tos_board_master_v4",
            candidate_onnx=candidate_onnx,
            candidate_meta=meta_payload,
            prod_onnx=onnx_out,
            prod_meta=meta_out,
            run_dir=run_dir,
            force_promote=force_promote,
            skip_gate=skip_gate,
        )
        tlog.gate(
            verdict="PASS_PROMOTED" if gate_rep.get("promoted") else "BLOCKED",
            golden=f"{gate_rep['golden_ab_gate'].get('candidate_passed', 0)}/{gate_rep['golden_ab_gate'].get('total_cases', 0)}",
            regressions=len(gate_rep["golden_ab_gate"].get("regressions", [])),
            improvements=len(gate_rep["golden_ab_gate"].get("improvements", [])),
            report=run_dir / "ab_gate_report.json",
        )

    tlog.run_end(status="OK", best_epoch=int(best_st["epoch"]), extra={"onnx_mb": onnx_mb})
    return meta_payload


def main() -> int:
    ap = argparse.ArgumentParser(description="Train & export 100% verified 68-dim + TeamBar #1 BoardMasterV4.")
    ap.add_argument("--data-dir", type=Path, default=REPO_ROOT / "ml" / "datasets" / "verified_v4")
    ap.add_argument("--epochs", type=int, default=55)
    ap.add_argument("--batch-size", type=int, default=12)
    ap.add_argument("--lr", type=float, default=1.0e-3)
    ap.add_argument("--stage2-finetune", action="store_true")
    ap.add_argument("--resume-ckpt", type=Path, default=None)
    ap.add_argument("--max-supplement-share", type=float, default=DEFAULT_MAX_SUPPLEMENT_SHARE)
    ap.add_argument("--promote-to-assets", action="store_true")
    ap.add_argument("--force-promote", action="store_true")
    ap.add_argument("--skip-gate", action="store_true")
    add_verified_gate_cli_args(ap)
    add_lora_cli_args(ap)
    args = ap.parse_args()
    train_and_export_board_master_v4(
        v4_data_dir=args.data_dir,
        supplements_dir=args.data_dir,
        epochs=args.epochs,
        batch_size=args.batch_size,
        lr=args.lr,
        stage2_finetune=args.stage2_finetune,
        resume_ckpt=args.resume_ckpt,
        max_supplement_share=args.max_supplement_share,
        promote_to_assets=args.promote_to_assets,
        force_promote=args.force_promote,
        skip_gate=args.skip_gate,
        allow_unverified=args.allow_unverified,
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
