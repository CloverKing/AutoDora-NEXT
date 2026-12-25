#!/usr/bin/env python3
"""
Train, Calibrate & Export `#2 BadgeMicroV4` (~7.64M / ~29.17 MiB Pure FP32)
===========================================================================
100% Pure-Real Heterogeneous Dual-Frame `96x96` (`1.20x` Seam-Aware) Full-State
& `#87` Out-of-Board Team Portrait Bar Buoy Microscope Base Model:
  - ZERO synthetic patches, ZERO pasted encyclopedia sprites, ZERO global Transformer bias!
  - Trains exclusively on pure-real boards (`boards_{6x5,6x8}_pure_real_v4_{train,val}.npz`)
    and authentic `#87` Team Portrait Bar strips (`team_bar_{a,b}`), sharing the exact
    video-level zero-leakage split with `#1 BoardMasterV4`.
  - Color-blind high-pass relief branch supervises `mono_elem_probs` (`WATER..HEART`) on ALL
    `100,000+` real matchable orbs + oversampled real `BLACK_WHITE` cells (zero chroma leak!).
  - Full-retrain first-class CLI (`--epochs 42 --batch-size 64 --lr 1.2e-3`), plus Stage-2
    resume (`--stage2-finetune --resume-ckpt`) and optional Multi-LoRA (`--lora-name`) +
    mandatory Golden Real-Device A/B Gate (`36/36`) before promotion.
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

os.environ.setdefault("PYTORCH_CUDA_ALLOC_CONF", "max_split_size_mb:128")

import numpy as np
import onnxruntime as ort
import torch
import torch.nn.functional as F
from torch.utils.data import DataLoader, Dataset, WeightedRandomSampler

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from ml.badge_micro_v4_arch import BadgeMicroV4  # noqa: E402
from ml.export_onnx import export_badge_micro_v4_to_onnx  # noqa: E402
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
    MICRO_V4_CONTEXT_SCALE,
    MICRO_V4_PATCH_SIZE,
    NUM_CORNER_MARKS_V4,
    NUM_ELEMENTS,
    NUM_EXTRA_STATES_V4,
    NUM_HAZARDS,
    NUM_MICRO_V4_MONO_ELEMS,
    NUM_MICRO_V4_PORTRAIT_BUOY,
    NUM_MICRO_V4_TRAFFIC,
    NUM_RACES,
    NUM_TILE_OVERLAYS,
    NUM_VARIANTS,
    OUTPUT_DIM_V4,
    PORTRAIT_BUOY_SLOT_NAMES_V4,
    RACE_NAMES,
    SLICE_CORNER_MARKS_V4,
    SLICE_ELEMENT,
    SLICE_EXTRA_STATES_V4,
    SLICE_HAZARDS,
    SLICE_IS_RUNE,
    SLICE_RACE,
    SLICE_TILE_OVERLAY,
    SLICE_VARIANT,
    TILE_OVERLAY_NAMES,
    TILE_OVERLAY_TO_IDX,
    TRAFFIC_SUBMODE_NAMES_V4,
)
from ml.supplement_loader import DEFAULT_MAX_SUPPLEMENT_SHARE  # noqa: E402
from ml.tools.build_tos_badge_micro_v4_pure_real_dataset import (  # noqa: E402
    crop_dual_cell_96_seam_aware,
    crop_dual_portrait_slot_96,
    crop_seam_aware_box_u8,
    infer_portrait_slot_buoy_class,
    infer_traffic_submode_from_cell,
)
from ml.train_board_master_v3 import asymmetric_focal_bce_with_logits  # noqa: E402
from ml.train_board_master_v4 import (  # noqa: E402
    _calibrate_v4_thresholds_with_single_video_support,
    _compute_pos_weights,
    _pad_47_to_68,
    _safe_torch_save,
)
from ml.train_logger import UnifiedTrainLogger  # noqa: E402


class _BoardSplitPool:
    """Compact RAM-resident pure-real board + team_bar pool for zero-bloat 96x96 dual-frame cropping."""

    def __init__(self, npz_path: Path, rows: int) -> None:
        self.rows = rows
        self.cols = 6
        with np.load(npz_path, allow_pickle=False) as d:
            fa = d["frame_a"]
            fb = d["frame_b"]
            tgt, msk = _pad_47_to_68(d["targets"], d["masks"])
            tba = d["team_bar_a"]
            tbb = d["team_bar_b"]
            tbi = d["team_bar_idx"].astype(np.int32)
            bl = d["buoy_label"].astype(np.int64)
            bm = d["buoy_mask"].astype(np.float32)
            al = d["member_attr_label"].astype(np.int64)
            am = d["member_attr_mask"].astype(np.float32)
            if "video_ids" in d:
                sel = np.array(["synth" not in str(v).lower() for v in d["video_ids"]], dtype=bool)
                if not sel.all():
                    fa, fb = fa[sel], fb[sel]
                    tgt, msk = tgt[sel], msk[sel]
                    tbi, bl, bm, al, am = tbi[sel], bl[sel], bm[sel], al[sel], am[sel]
        self.fa = fa
        self.fb = fb
        self.tgt = tgt
        self.msk = msk
        self.tba = tba
        self.tbb = tbb
        self.tbi = tbi
        self.bl = bl
        self.bm = bm
        self.al = al
        self.am = am


class BadgeMicroV4PureRealDataset(Dataset):
    """
    100% Pure-Real Dual-Frame `96x96` (`1.20x` Seam-Aware) Single-Slot Dataset covering:
      - ALL board cells across `6x5` & `6x8` pure-real splits (`kind == 0`)
      - ALL out-of-board `#87` Team Portrait Bar slots (`kind == 1`, `col 0..5`)
    """

    def __init__(
        self,
        pools: list[_BoardSplitPool],
        augment: bool = False,
        seed: int = 2026,
        val_max_clean_neg: int | None = None,
    ) -> None:
        self.pools = pools
        self.augment = augment
        self.base_seed = seed
        self.epoch = 0

        tl_bit = SLICE_TILE_OVERLAY[0] + TILE_OVERLAY_TO_IDX["TRAFFIC_LIGHT_MARKER"]
        bw_bit = SLICE_HAZARDS[0] + HAZARD_TO_IDX["BLACK_WHITE"]
        bd_bit = SLICE_HAZARDS[0] + HAZARD_TO_IDX["BLOOD_DRAIN_LOCKED"]

        # Compact item index: `(kind, pool_idx, board_idx, slot_idx)`
        #   kind=0: board cell (`slot_idx in 0..rows*6-1`)
        #   kind=1: team portrait slot (`slot_idx in 0..5`)
        items: list[tuple[int, int, int, int]] = []
        traf_lbls: list[int] = []
        traf_msks: list[float] = []
        buoy_lbls: list[int] = []
        buoy_msks: list[float] = []
        is_special: list[bool] = []
        sampler_w: list[float] = []

        # Pass 1: collect exact per-class cell counts for balanced pure-real oversampling
        haz_cnt = np.zeros((NUM_HAZARDS,), dtype=np.int64)
        ovl_cnt = np.zeros((NUM_TILE_OVERLAYS,), dtype=np.int64)
        ext_cnt = np.zeros((NUM_EXTRA_STATES_V4,), dtype=np.int64)
        mk_cnt = np.zeros((NUM_CORNER_MARKS_V4,), dtype=np.int64)
        ra_cnt = np.zeros((NUM_RACES,), dtype=np.int64)
        var_cnt = np.zeros((NUM_VARIANTS,), dtype=np.int64)
        buoy_pos_cnt = 0

        for pool in pools:
            ys = pool.tgt.reshape(-1, OUTPUT_DIM_V4)
            ms = pool.msk.reshape(-1, OUTPUT_DIM_V4)
            for i in range(NUM_HAZARDS):
                haz_cnt[i] += int(((ys[:, SLICE_HAZARDS[0] + i] > 0.5) & (ms[:, SLICE_HAZARDS[0] + i] > 0.5)).sum())
            for i in range(NUM_TILE_OVERLAYS):
                ovl_cnt[i] += int(((ys[:, SLICE_TILE_OVERLAY[0] + i] > 0.5) & (ms[:, SLICE_TILE_OVERLAY[0] + i] > 0.5)).sum())
            for i in range(NUM_EXTRA_STATES_V4):
                ext_cnt[i] += int(((ys[:, SLICE_EXTRA_STATES_V4[0] + i] > 0.5) & (ms[:, SLICE_EXTRA_STATES_V4[0] + i] > 0.5)).sum())
            rm = ms[:, SLICE_RACE[0]] > 0.5
            if rm.any():
                ra_cnt += np.bincount(ys[rm, SLICE_RACE[0] : SLICE_RACE[1]].argmax(-1), minlength=NUM_RACES)
            mm = ms[:, SLICE_CORNER_MARKS_V4[0]] > 0.5
            if mm.any():
                mk_cnt += np.bincount(ys[mm, SLICE_CORNER_MARKS_V4[0] : SLICE_CORNER_MARKS_V4[1]].argmax(-1), minlength=NUM_CORNER_MARKS_V4)
            vm = ms[:, SLICE_VARIANT[0]] > 0.5
            if vm.any():
                var_cnt += np.bincount(ys[vm, SLICE_VARIANT[0] : SLICE_VARIANT[1]].argmax(-1), minlength=NUM_VARIANTS)
            buoy_pos_cnt += int(((pool.tbi >= 0) & (pool.bm > 0.5) & (pool.bl > 0)).sum())

        self.class_counts = {
            "hazards": haz_cnt,
            "overlays": ovl_cnt,
            "extras": ext_cnt,
            "marks": mk_cnt,
            "races": ra_cnt,
            "variants": var_cnt,
            "buoy_pos": buoy_pos_cnt,
        }

        rng_val = random.Random(seed + 19)
        clean_neg_indices: list[int] = []

        for pi, pool in enumerate(pools):
            n_b = len(pool.fa)
            n_cells = pool.rows * pool.cols
            for bi in range(n_b):
                t_b = pool.tgt[bi]
                m_b = pool.msk[bi]
                for ci in range(n_cells):
                    t_c = t_b[ci]
                    m_c = m_b[ci]
                    r, c = ci // pool.cols, ci % pool.cols

                    # Derive traffic sub-mode cleanly
                    if m_c[tl_bit] > 0.5 and t_c[tl_bit] > 0.5:
                        ca = pool.fa[bi, r * 64 : (r + 1) * 64, c * 64 : (c + 1) * 64]
                        cb = pool.fb[bi, r * 64 : (r + 1) * 64, c * 64 : (c + 1) * 64]
                        tl_cls, tl_m = infer_traffic_submode_from_cell(ca, cb, 1.0, 1.0)
                    elif m_c[tl_bit] > 0.5:
                        tl_cls, tl_m = 0, 1.0
                    else:
                        tl_cls, tl_m = 0, 0.0

                    # Determine rarity boost (pure-real class balancing!)
                    w = 1.0
                    spec = False
                    if m_c[0] > 0.5 and t_c[0] < 0.5:
                        w = max(w, 6.0)
                        spec = True
                    # Variant WEAKENED(-) or ENCHANTED(+)
                    if m_c[SLICE_VARIANT[0]] > 0.5:
                        v_i = int(t_c[SLICE_VARIANT[0] : SLICE_VARIANT[1]].argmax())
                        if v_i == 3:  # WEAKENED
                            w = max(w, float(np.clip(800.0 / max(1, var_cnt[3]), 2.0, 18.0)))
                            spec = True
                        elif v_i == 1:  # ENCHANTED
                            w = max(w, 1.4)
                    # Race != NONE
                    if m_c[SLICE_RACE[0]] > 0.5:
                        r_i = int(t_c[SLICE_RACE[0] : SLICE_RACE[1]].argmax())
                        if r_i > 0:
                            w = max(w, float(np.clip(1600.0 / max(1, ra_cnt[r_i]), 2.0, 28.0)))
                            spec = True
                    # Corner marks != NONE
                    if m_c[SLICE_CORNER_MARKS_V4[0]] > 0.5:
                        mk_i = int(t_c[SLICE_CORNER_MARKS_V4[0] : SLICE_CORNER_MARKS_V4[1]].argmax())
                        if mk_i > 0:
                            w = max(w, float(np.clip(900.0 / max(1, mk_cnt[mk_i]), 5.0, 65.0)))
                            spec = True
                    # Hazards / Overlays / Extra states
                    for i in range(NUM_HAZARDS):
                        bit = SLICE_HAZARDS[0] + i
                        if m_c[bit] > 0.5 and t_c[bit] > 0.5:
                            b_w = float(np.clip(1100.0 / max(1, haz_cnt[i]), 3.0, 60.0))
                            if bit in (bw_bit, bd_bit):
                                b_w = max(b_w, 18.0)
                            w = max(w, b_w)
                            spec = True
                    for i in range(NUM_TILE_OVERLAYS):
                        bit = SLICE_TILE_OVERLAY[0] + i
                        if m_c[bit] > 0.5 and t_c[bit] > 0.5:
                            w = max(w, float(np.clip(1100.0 / max(1, ovl_cnt[i]), 3.0, 55.0)))
                            spec = True
                    for i in range(NUM_EXTRA_STATES_V4):
                        bit = SLICE_EXTRA_STATES_V4[0] + i
                        if m_c[bit] > 0.5 and t_c[bit] > 0.5:
                            w = max(w, float(np.clip(1100.0 / max(1, ext_cnt[i]), 2.5, 55.0)))
                            spec = True
                    if pool.rows == 8:
                        w = max(w, 2.5)

                    idx_now = len(items)
                    items.append((0, pi, bi, ci))
                    traf_lbls.append(tl_cls)
                    traf_msks.append(tl_m)
                    buoy_lbls.append(0)
                    buoy_msks.append(1.0)  # Board orbs are ALWAYS verified NO_BUOY!
                    is_special.append(spec)
                    sampler_w.append(w)
                    if not spec:
                        clean_neg_indices.append(idx_now)

                # Add authentic out-of-board `#87` Team Portrait Bar slots (`kind = 1`)
                ti = int(pool.tbi[bi])
                if ti >= 0 and float(pool.bm[bi]) > 0.5:
                    for sc in range(6):
                        pc, pm = infer_portrait_slot_buoy_class(
                            int(pool.bl[bi]), float(pool.bm[bi]), pool.al[bi], pool.am[bi], sc
                        )
                        if pm <= 0.5:
                            continue
                        pw = float(np.clip(600.0 / max(1, buoy_pos_cnt), 25.0, 180.0)) if pc > 0 else 1.8
                        items.append((1, pi, bi, sc))
                        traf_lbls.append(0)
                        traf_msks.append(0.0)
                        buoy_lbls.append(pc)
                        buoy_msks.append(1.0)
                        is_special.append(True)
                        sampler_w.append(pw)

        # Optional deterministic subsetting for fast per-epoch validation (keeps 100% of special/rare cells + portrait slots!)
        if val_max_clean_neg is not None and len(clean_neg_indices) > val_max_clean_neg:
            keep_clean = set(rng_val.sample(clean_neg_indices, val_max_clean_neg))
            keep_idx = [i for i in range(len(items)) if is_special[i] or (i in keep_clean)]
            items = [items[i] for i in keep_idx]
            traf_lbls = [traf_lbls[i] for i in keep_idx]
            traf_msks = [traf_msks[i] for i in keep_idx]
            buoy_lbls = [buoy_lbls[i] for i in keep_idx]
            buoy_msks = [buoy_msks[i] for i in keep_idx]
            sampler_w = [sampler_w[i] for i in keep_idx]

        self.items = items
        self.traf_lbls = np.array(traf_lbls, dtype=np.int64)
        self.traf_msks = np.array(traf_msks, dtype=np.float32)
        self.buoy_lbls = np.array(buoy_lbls, dtype=np.int64)
        self.buoy_msks = np.array(buoy_msks, dtype=np.float32)
        self.sampler_weights = np.array(sampler_w, dtype=np.float32)

    def set_epoch(self, ep: int) -> None:
        self.epoch = ep

    def __len__(self) -> int:
        return len(self.items)

    def __getitem__(self, idx: int):
        kind, pi, bi, slot = self.items[idx]
        pool = self.pools[pi]
        rng = random.Random((self.base_seed + self.epoch * 131071 + idx) & 0x7FFFFFFF) if self.augment else None

        if kind == 0:
            r, c = slot // pool.cols, slot % pool.cols
            cw = pool.fa.shape[2] / float(pool.cols)
            ch = pool.fa.shape[1] / float(pool.rows)
            jx = rng.uniform(-0.045, 0.045) * cw if rng is not None else 0.0
            jy = rng.uniform(-0.045, 0.045) * ch if rng is not None else 0.0
            sc = MICRO_V4_CONTEXT_SCALE * (rng.uniform(0.96, 1.04) if rng is not None else 1.0)
            x0, y0, x1, y1 = c * cw + jx, r * ch + jy, (c + 1) * cw + jx, (r + 1) * ch + jy
            pa = crop_seam_aware_box_u8(pool.fa[bi], x0, y0, x1, y1, context_scale=sc, out_size=MICRO_V4_PATCH_SIZE)
            pb = crop_seam_aware_box_u8(pool.fb[bi], x0, y0, x1, y1, context_scale=sc, out_size=MICRO_V4_PATCH_SIZE)
            tgt = pool.tgt[bi, slot].copy()
            msk = pool.msk[bi, slot].copy()
            em_i = int(tgt[SLICE_ELEMENT[0] : SLICE_ELEMENT[1]].argmax())
            # Color-blind mono relief learns from ALL pure-real matchable 6-element orbs!
            if msk[SLICE_ELEMENT[0]] > 0.5 and em_i < 6:
                mono_lbl = em_i
                mono_msk = 1.0
            else:
                mono_lbl = 0
                mono_msk = 0.0
        else:
            ti = int(pool.tbi[bi])
            tba, tbb = pool.tba[ti], pool.tbb[ti]
            cw = tba.shape[1] / 6.0
            ch = float(tba.shape[0])
            jx = rng.uniform(-0.045, 0.045) * cw if rng is not None else 0.0
            jy = rng.uniform(-0.045, 0.045) * ch if rng is not None else 0.0
            sc = MICRO_V4_CONTEXT_SCALE * (rng.uniform(0.96, 1.04) if rng is not None else 1.0)
            x0, y0, x1, y1 = slot * cw + jx, jy, (slot + 1) * cw + jx, ch + jy
            pa = crop_seam_aware_box_u8(tba, x0, y0, x1, y1, context_scale=sc, out_size=MICRO_V4_PATCH_SIZE)
            pb = crop_seam_aware_box_u8(tbb, x0, y0, x1, y1, context_scale=sc, out_size=MICRO_V4_PATCH_SIZE)
            # Out-of-board team portrait slot: `is_rune = 0.0` (mask=1), orb heads strictly masked out!
            tgt = np.zeros((OUTPUT_DIM_V4,), dtype=np.float32)
            msk = np.zeros((OUTPUT_DIM_V4,), dtype=np.float32)
            msk[0] = 1.0
            tgt[SLICE_CORNER_MARKS_V4[0]] = 1.0
            mono_lbl = 0
            mono_msk = 0.0

        if rng is not None:
            # Exact temporal swap symmetry
            if rng.random() < 0.30:
                pa, pb = pb, pa
            # Gentle realistic screen brightness & gamma jitter (ZERO synthetic art!)
            if rng.random() < 0.45:
                gain = rng.uniform(0.74, 1.12)
                gamma = rng.uniform(0.92, 1.08)
                lut = np.clip(
                    np.power(np.linspace(0.0, 1.0, 256, dtype=np.float32), gamma) * gain * 255.0, 0.0, 255.0
                ).astype(np.uint8)
                pa = lut[pa]
                pb = lut[pb]

        return (
            torch.from_numpy(np.ascontiguousarray(pa.copy())),
            torch.from_numpy(np.ascontiguousarray(pb.copy())),
            torch.from_numpy(np.ascontiguousarray(tgt.copy())),
            torch.from_numpy(np.ascontiguousarray(msk.copy())),
            torch.tensor(int(self.traf_lbls[idx]), dtype=torch.long),
            torch.tensor(float(self.traf_msks[idx]), dtype=torch.float32),
            torch.tensor(mono_lbl, dtype=torch.long),
            torch.tensor(mono_msk, dtype=torch.float32),
            torch.tensor(int(self.buoy_lbls[idx]), dtype=torch.long),
            torch.tensor(float(self.buoy_msks[idx]), dtype=torch.float32),
            torch.tensor(kind, dtype=torch.long),
        )


def compute_badge_micro_v4_losses(
    logits: tuple[torch.Tensor, torch.Tensor, torch.Tensor, torch.Tensor],
    tgt: torch.Tensor,
    msk: torch.Tensor,
    traf_lbl: torch.Tensor,
    traf_msk: torch.Tensor,
    mono_lbl: torch.Tensor,
    mono_msk: torch.Tensor,
    buoy_lbl: torch.Tensor,
    buoy_msk: torch.Tensor,
    race_w: torch.Tensor,
    mark_w: torch.Tensor,
    traf_w: torch.Tensor,
    buoy_w: torch.Tensor,
    haz_pw: torch.Tensor,
    ovl_pw: torch.Tensor,
    extra_pw: torch.Tensor,
) -> tuple[torch.Tensor, dict[str, torch.Tensor]]:
    c_log, t_log, m_log, b_log = logits

    # 1. is_rune `[0]`
    ir_m = msk[:, 0]
    ir_bce = F.binary_cross_entropy_with_logits(c_log[:, 0], tgt[:, 0], reduction="none")
    l_rune = (ir_bce * ir_m).sum() / ir_m.sum().clamp_min(1.0)

    # 2. element `[1..10)`
    em_m = msk[:, SLICE_ELEMENT[0]]
    em_t = tgt[:, SLICE_ELEMENT[0] : SLICE_ELEMENT[1]].argmax(dim=-1)
    l_elem = (
        F.cross_entropy(c_log[:, SLICE_ELEMENT[0] : SLICE_ELEMENT[1]], em_t, reduction="none", label_smoothing=0.02)
        * em_m
    ).sum() / em_m.sum().clamp_min(1.0)

    # 3. variant `[10..14)`
    va_m = msk[:, SLICE_VARIANT[0]]
    va_t = tgt[:, SLICE_VARIANT[0] : SLICE_VARIANT[1]].argmax(dim=-1)
    l_var = (
        F.cross_entropy(c_log[:, SLICE_VARIANT[0] : SLICE_VARIANT[1]], va_t, reduction="none", label_smoothing=0.02)
        * va_m
    ).sum() / va_m.sum().clamp_min(1.0)

    # 4. race `[14..22)`
    ra_m = msk[:, SLICE_RACE[0]]
    ra_t = tgt[:, SLICE_RACE[0] : SLICE_RACE[1]].argmax(dim=-1)
    l_race = (
        F.cross_entropy(
            c_log[:, SLICE_RACE[0] : SLICE_RACE[1]], ra_t, weight=race_w, reduction="none", label_smoothing=0.015
        )
        * ra_m
    ).sum() / ra_m.sum().clamp_min(1.0)

    # 5. hazards `[22..39)`, tile_overlays `[39..47)`, V4 extra_states `[47..61)` (strictly masked ASL!)
    sw_ones = torch.ones((c_log.shape[0],), dtype=torch.float32, device=c_log.device)

    def _asl_masked(sl: tuple[int, int], pw: torch.Tensor) -> torch.Tensor:
        hm = msk[:, sl[0] : sl[1]]
        if float(hm.sum().item()) <= 0.5:
            return c_log.new_zeros(())
        return asymmetric_focal_bce_with_logits(
            c_log[:, sl[0] : sl[1]].unsqueeze(1),
            tgt[:, sl[0] : sl[1]].unsqueeze(1),
            hm.unsqueeze(1),
            sw_ones,
            pw,
            gamma_pos=1.0,
            gamma_neg=2.0,
            clip_neg=0.02,
        )

    l_haz = _asl_masked(SLICE_HAZARDS, haz_pw)
    l_ovl = _asl_masked(SLICE_TILE_OVERLAY, ovl_pw)
    l_extra = _asl_masked(SLICE_EXTRA_STATES_V4, extra_pw)

    # 6. corner marks `[61..68)`
    mk_m = msk[:, SLICE_CORNER_MARKS_V4[0]]
    if float(mk_m.sum().item()) > 0.5:
        mk_t = tgt[:, SLICE_CORNER_MARKS_V4[0] : SLICE_CORNER_MARKS_V4[1]].argmax(dim=-1)
        l_mark = (
            F.cross_entropy(
                c_log[:, SLICE_CORNER_MARKS_V4[0] : SLICE_CORNER_MARKS_V4[1]],
                mk_t,
                weight=mark_w,
                reduction="none",
                label_smoothing=0.01,
            )
            * mk_m
        ).sum() / mk_m.sum().clamp_min(1.0)
    else:
        l_mark = torch.zeros((), device=c_log.device)

    # 7. traffic sub-mode (`NONE, START_GO, END_STOP, BOTH`)
    if float(traf_msk.sum().item()) > 0.5:
        l_traf = (
            F.cross_entropy(t_log, traf_lbl, weight=traf_w, reduction="none", label_smoothing=0.01) * traf_msk
        ).sum() / traf_msk.sum().clamp_min(1.0)
    else:
        l_traf = torch.zeros((), device=c_log.device)

    # 8. Color-blind relief monochrome 6-color element head (extra weight on true real BLACK_WHITE cells!)
    bw_bit = SLICE_HAZARDS[0] + HAZARD_TO_IDX["BLACK_WHITE"]
    is_bw = ((tgt[:, bw_bit] > 0.5) & (msk[:, bw_bit] > 0.5)).float()
    mono_eff = mono_msk * (1.0 + 3.0 * is_bw)
    if float(mono_eff.sum().item()) > 0.5:
        l_mono = (F.cross_entropy(m_log, mono_lbl, reduction="none", label_smoothing=0.02) * mono_eff).sum() / mono_eff.sum().clamp_min(1.0)
    else:
        l_mono = torch.zeros((), device=c_log.device)

    # 9. Out-of-board `#87` Team Portrait Bar Member Starting Buoy head
    if float(buoy_msk.sum().item()) > 0.5:
        l_buoy = (F.cross_entropy(b_log, buoy_lbl, weight=buoy_w, reduction="none") * buoy_msk).sum() / buoy_msk.sum().clamp_min(1.0)
    else:
        l_buoy = torch.zeros((), device=c_log.device)

    total = (
        0.55 * l_rune
        + 1.60 * l_elem
        + 0.70 * l_var
        + 1.35 * l_race
        + 10.0 * l_haz
        + 7.0 * l_ovl
        + 9.0 * l_extra
        + 1.20 * l_mark
        + 0.90 * l_traf
        + 1.45 * l_mono
        + 0.85 * l_buoy
    )
    return total, {
        "rune": l_rune.detach(),
        "elem": l_elem.detach(),
        "race": l_race.detach(),
        "haz": l_haz.detach(),
        "extra": l_extra.detach(),
        "mono": l_mono.detach(),
        "buoy": l_buoy.detach(),
    }


@torch.no_grad()
def _eval_micro_v4_split(
    net: BadgeMicroV4,
    loader: DataLoader,
    device: torch.device,
    use_amp: bool,
    amp_dtype: torch.dtype,
) -> dict[str, np.ndarray]:
    cp_l, tp_l, mp_l, bp_l = [], [], [], []
    tgt_l, msk_l, tl_l, tm_l, ml_l, mm_l, bl_l, bm_l, kd_l = [], [], [], [], [], [], [], [], []
    for pa, pb, tgt, msk, tl, tm, ml, mm, bl, bm, kd in loader:
        xa = pa.to(device).permute(0, 3, 1, 2).float().mul_(1.0 / 255.0)
        xb = pb.to(device).permute(0, 3, 1, 2).float().mul_(1.0 / 255.0)
        x6 = torch.cat([xa, xb], dim=1)
        with torch.amp.autocast("cuda", dtype=amp_dtype, enabled=use_amp):
            cp, tp, mp, bp = net(x6)
        cp_l.append(cp.float().cpu().numpy())
        tp_l.append(tp.float().cpu().numpy())
        mp_l.append(mp.float().cpu().numpy())
        bp_l.append(bp.float().cpu().numpy())
        tgt_l.append(tgt.numpy())
        msk_l.append(msk.numpy())
        tl_l.append(tl.numpy())
        tm_l.append(tm.numpy())
        ml_l.append(ml.numpy())
        mm_l.append(mm.numpy())
        bl_l.append(bl.numpy())
        bm_l.append(bm.numpy())
        kd_l.append(kd.numpy())
    return {
        "cell_probs": np.concatenate(cp_l, axis=0),
        "traffic_probs": np.concatenate(tp_l, axis=0),
        "mono_probs": np.concatenate(mp_l, axis=0),
        "buoy_probs": np.concatenate(bp_l, axis=0),
        "targets": np.concatenate(tgt_l, axis=0),
        "masks": np.concatenate(msk_l, axis=0),
        "traf_lbl": np.concatenate(tl_l, axis=0),
        "traf_msk": np.concatenate(tm_l, axis=0),
        "mono_lbl": np.concatenate(ml_l, axis=0),
        "mono_msk": np.concatenate(mm_l, axis=0),
        "buoy_lbl": np.concatenate(bl_l, axis=0),
        "buoy_msk": np.concatenate(bm_l, axis=0),
        "kind": np.concatenate(kd_l, axis=0),
    }


def train_and_export_badge_micro_v4(
    v4_data_dir: Path = REPO_ROOT / "ml" / "datasets" / "verified_v4",
    run_dir: Path = REPO_ROOT / "ml" / "runs" / "badge_micro_v4",
    onnx_out: Path = REPO_ROOT / "android" / "app" / "src" / "main" / "assets" / "models" / "badge_micro_v4.onnx",
    meta_out: Path = REPO_ROOT / "android" / "app" / "src" / "main" / "assets" / "models" / "badge_micro_meta.json",
    epochs: int = 42,
    batch_size: int = 64,
    samples_per_epoch: int = 24000,
    lr: float = 1.2e-3,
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
    _ = max_supplement_share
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

    tr65_p = _pick_npz("boards_6x5_verified_v4_train.npz", "boards_6x5_pure_real_v4_train.npz")
    va65_p = _pick_npz("boards_6x5_verified_v4_val.npz", "boards_6x5_pure_real_v4_val.npz")
    tr68_p = _pick_npz("boards_6x8_verified_v4_train.npz", "boards_6x8_pure_real_v4_train.npz")
    va68_p = _pick_npz("boards_6x8_verified_v4_val.npz", "boards_6x8_pure_real_v4_val.npz")
    for p in (tr65_p, va65_p):
        if not p.is_file():
            raise FileNotFoundError(f"Missing verified V4 board pack: {p}")

    tr_pools = [_BoardSplitPool(tr65_p, rows=5)] + ([_BoardSplitPool(tr68_p, rows=8)] if tr68_p.is_file() else [])
    va_pools = [_BoardSplitPool(va65_p, rows=5)] + ([_BoardSplitPool(va68_p, rows=8)] if va68_p.is_file() else [])

    ds_tr = BadgeMicroV4PureRealDataset(tr_pools, augment=True, seed=301)
    # Fast stratified epoch val (~11k cells: 100% of rare/positive cells + portrait slots + 6k clean negatives)
    ds_va_fast = BadgeMicroV4PureRealDataset(va_pools, augment=False, seed=302, val_max_clean_neg=6000)
    # Complete full pure-real 6x5 val (ALL 6x5 board cells + ALL portrait slots, excluding legacy unannotated 6x8
    # traffic-light frames — matching train_board_master_v4.py!) for final zero-FP 39-state calibration.
    ds_va_full = BadgeMicroV4PureRealDataset([va_pools[0]], augment=False, seed=303, val_max_clean_neg=None)

    all_tr_y = np.concatenate([p.tgt.reshape(-1, OUTPUT_DIM_V4) for p in tr_pools], axis=0)
    all_tr_m = np.concatenate([p.msk.reshape(-1, OUTPUT_DIM_V4) for p in tr_pools], axis=0)

    r_cnts = ds_tr.class_counts["races"].astype(np.float32)
    race_w = np.clip((r_cnts.sum() / (NUM_RACES * np.maximum(1.0, r_cnts))) ** 0.35, 0.65, 3.2)
    race_w[0] = max(float(race_w[0]), 0.85)
    race_w_t = torch.tensor(race_w, dtype=torch.float32, device=device)

    mk_cnts = ds_tr.class_counts["marks"].astype(np.float32)
    mark_w = np.clip((mk_cnts.sum() / (NUM_CORNER_MARKS_V4 * np.maximum(1.0, mk_cnts))) ** 0.35, 0.65, 3.5)
    mark_w[0] = max(float(mark_w[0]), 0.80)
    mark_w_t = torch.tensor(mark_w, dtype=torch.float32, device=device)

    # Balanced conservative prior on traffic sub-mode (TRAFFIC_LIGHT_MARKER is already ~3x oversampled by sampler_w;
    # keeping NONE weight >= positive prevents false START_GO/END_STOP spikes on shiny Wood/Fire orbs).
    traf_w_t = torch.tensor([1.50, 1.10, 1.10, 1.40], dtype=torch.float32, device=device)
    buoy_w_t = torch.tensor([0.65, 2.6, 2.6, 2.6, 2.6, 2.6, 2.6], dtype=torch.float32, device=device)

    haz_pw_t = torch.tensor(_compute_pos_weights(all_tr_y, all_tr_m, SLICE_HAZARDS), dtype=torch.float32, device=device)
    ovl_pw_t = torch.tensor(_compute_pos_weights(all_tr_y, all_tr_m, SLICE_TILE_OVERLAY), dtype=torch.float32, device=device)
    extra_pw_t = torch.tensor(_compute_pos_weights(all_tr_y, all_tr_m, SLICE_EXTRA_STATES_V4), dtype=torch.float32, device=device)

    n_per_ep = min(len(ds_tr), max(batch_size * 4, int(samples_per_epoch)))
    sampler = WeightedRandomSampler(ds_tr.sampler_weights.tolist(), num_samples=n_per_ep, replacement=True)
    loader_tr = DataLoader(ds_tr, batch_size=batch_size, sampler=sampler, num_workers=0, drop_last=False)
    loader_va_fast = DataLoader(ds_va_fast, batch_size=128, shuffle=False, num_workers=0, drop_last=False)
    loader_va_full = DataLoader(ds_va_full, batch_size=128, shuffle=False, num_workers=0, drop_last=False)

    model = BadgeMicroV4().to(device)
    best_ckpt = run_dir / "badge_micro_v4_best.pt"
    last_ckpt = run_dir / "badge_micro_v4_last.pt"
    lora_session = maybe_init_lora_session(
        model=model,
        model_key="tos_badge_micro_v4",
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
    tlog = UnifiedTrainLogger(game="tos", model_key="tos_badge_micro_v4", run_dir=run_dir)
    tlog.run_start(
        device=str(device),
        amp=str(amp_dtype).replace("torch.", ""),
        param_count=param_count,
        mode="lora" if lora_session else ("stage2" if stage2_finetune else "full_pure_real"),
        lora_name=lora_session.lora_name if lora_session else "",
        extra={
            "epochs": epochs,
            "batch_size": batch_size,
            "samples_per_ep": n_per_ep,
            "lr": lr,
            "patch_px": MICRO_V4_PATCH_SIZE,
            "ctx_scale": MICRO_V4_CONTEXT_SCALE,
            "resume": resumed_from,
        },
    )
    tlog.data(
        train_slots=len(ds_tr),
        val_fast_slots=len(ds_va_fast),
        val_full_slots=len(ds_va_full),
        buoy_pos=int(ds_tr.class_counts["buoy_pos"]),
        synth_patches=0,
    )

    opt_params = lora_parameters(model) if lora_session else list(model.parameters())
    optimizer = torch.optim.AdamW(opt_params, lr=lr, weight_decay=2.0e-4)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=max(1, epochs), eta_min=lr * 0.02)
    tlog.phase_start("main", epochs=epochs, batches_per_ep=len(loader_tr))

    best_score = -1.0
    best_epoch_saved = 0
    best_rec_saved: dict[str, Any] = {}
    history: list[dict[str, Any]] = []
    bw_bit = SLICE_HAZARDS[0] + HAZARD_TO_IDX["BLACK_WHITE"]
    total_batches = len(loader_tr)

    for ep in range(1, epochs + 1):
        ep_t0 = time.time()
        if use_amp:
            torch.cuda.reset_peak_memory_stats()
        ds_tr.set_epoch(ep)
        if lora_session:
            set_lora_train_mode(model, freeze_bn_stats=True)
        else:
            model.train()

        sum_tot = torch.zeros((), device=device)
        sum_parts = {k: torch.zeros((), device=device) for k in ("elem", "race", "haz", "extra", "mono", "buoy")}
        steps = 0

        for b_iter, batch in enumerate(loader_tr, start=1):
            pa, pb, tgt, msk, tl, tm, ml, mm, bl, bm, _kd = batch
            xa = pa.to(device, non_blocking=True).permute(0, 3, 1, 2).float().mul_(1.0 / 255.0)
            xb = pb.to(device, non_blocking=True).permute(0, 3, 1, 2).float().mul_(1.0 / 255.0)
            x6 = torch.cat([xa, xb], dim=1)
            tgt_g = tgt.to(device, non_blocking=True)
            msk_g = msk.to(device, non_blocking=True)
            tl_g = tl.to(device, non_blocking=True)
            tm_g = tm.to(device, non_blocking=True)
            ml_g = ml.to(device, non_blocking=True)
            mm_g = mm.to(device, non_blocking=True)
            bl_g = bl.to(device, non_blocking=True)
            bm_g = bm.to(device, non_blocking=True)

            optimizer.zero_grad(set_to_none=True)
            with torch.amp.autocast("cuda", dtype=amp_dtype, enabled=use_amp):
                logits = model.forward_logits(x6)
                loss, parts = compute_badge_micro_v4_losses(
                    logits,
                    tgt_g,
                    msk_g,
                    tl_g,
                    tm_g,
                    ml_g,
                    mm_g,
                    bl_g,
                    bm_g,
                    race_w_t,
                    mark_w_t,
                    traf_w_t,
                    buoy_w_t,
                    haz_pw_t,
                    ovl_pw_t,
                    extra_pw_t,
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

            if b_iter % 90 == 0 or b_iter == total_batches:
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
                        "l_race": round(float(sum_parts["race"].item()) / max(1, steps), 4),
                        "l_mono": round(float(sum_parts["mono"].item()) / max(1, steps), 4),
                        "l_buoy": round(float(sum_parts["buoy"].item()) / max(1, steps), 4),
                    },
                )

        cur_lr = optimizer.param_groups[0]["lr"]
        scheduler.step()
        if use_amp:
            torch.cuda.empty_cache()

        eval_net = ema_model if (stage2_finetune or resume_ckpt is not None or ep >= 5) else model
        eval_net.eval()
        ev = _eval_micro_v4_split(eval_net, loader_va_fast, device, use_amp, amp_dtype)

        cp = ev["cell_probs"]
        vt = ev["targets"]
        vm = ev["masks"]

        em_m = vm[:, SLICE_ELEMENT[0]] > 0.5
        em_p = cp[:, SLICE_ELEMENT[0] : SLICE_ELEMENT[1]].argmax(axis=-1)
        em_t = vt[:, SLICE_ELEMENT[0] : SLICE_ELEMENT[1]].argmax(axis=-1)
        bw_t = (vt[:, bw_bit] > 0.5) & (vm[:, bw_bit] > 0.5)
        clean6_m = em_m & (em_t < 6) & (~bw_t)
        clean6_acc = float((em_p[clean6_m] == em_t[clean6_m]).mean()) if clean6_m.any() else 1.0

        # Color-blind relief head accuracy on ALL real orbs & specifically on real BLACK_WHITE orbs!
        mm_all = ev["mono_msk"] > 0.5
        mp_arg = ev["mono_probs"].argmax(axis=-1)
        relief_all_acc = float((mp_arg[mm_all] == ev["mono_lbl"][mm_all]).mean()) if mm_all.any() else 1.0
        mm_bw = mm_all & bw_t
        mono_bw_acc = float((mp_arg[mm_bw] == ev["mono_lbl"][mm_bw]).mean()) if mm_bw.any() else relief_all_acc

        ra_m = vm[:, SLICE_RACE[0]] > 0.5
        ra_p = cp[:, SLICE_RACE[0] : SLICE_RACE[1]].argmax(axis=-1)
        ra_t = vt[:, SLICE_RACE[0] : SLICE_RACE[1]].argmax(axis=-1)
        per_race = {
            RACE_NAMES[ri]: round(float((ra_p[ra_m & (ra_t == ri)] == ri).mean()), 4)
            if (ra_m & (ra_t == ri)).any()
            else 1.0
            for ri in range(NUM_RACES)
        }
        race_mac = float(np.mean(list(per_race.values())))

        mk_m = vm[:, SLICE_CORNER_MARKS_V4[0]] > 0.5
        mk_p = cp[:, SLICE_CORNER_MARKS_V4[0] : SLICE_CORNER_MARKS_V4[1]].argmax(axis=-1)
        mk_t = vt[:, SLICE_CORNER_MARKS_V4[0] : SLICE_CORNER_MARKS_V4[1]].argmax(axis=-1)
        mk_recs = [float((mk_p[mk_m & (mk_t == mi)] == mi).mean()) for mi in range(NUM_CORNER_MARKS_V4) if (mk_m & (mk_t == mi)).any()]
        mark_mac = float(np.mean(mk_recs)) if mk_recs else 1.0

        tm_m = ev["traf_msk"] > 0.5
        traf_acc = float((ev["traffic_probs"][tm_m].argmax(axis=-1) == ev["traf_lbl"][tm_m]).mean()) if tm_m.any() else 1.0

        bm_m = ev["buoy_msk"] > 0.5
        buoy_acc = float((ev["buoy_probs"][bm_m].argmax(axis=-1) == ev["buoy_lbl"][bm_m]).mean()) if bm_m.any() else 1.0

        def _f1_slice(sl: tuple[int, int]) -> float:
            f1s = []
            for bit in range(sl[0], sl[1]):
                hm = vm[:, bit] > 0.5
                if not hm.any():
                    continue
                yt = vt[hm, bit] > 0.5
                if not yt.any():
                    continue
                yp = cp[hm, bit] >= 0.50
                tp = int(np.sum(yp & yt))
                fp = int(np.sum(yp & ~yt))
                fn = int(np.sum(~yp & yt))
                f1s.append((2.0 * tp) / max(1.0, 2.0 * tp + fp + fn))
            return float(np.mean(f1s)) if f1s else 1.0

        haz_f1 = _f1_slice(SLICE_HAZARDS)
        ext_f1 = _f1_slice(SLICE_EXTRA_STATES_V4)

        score = (
            0.22 * clean6_acc
            + 0.16 * mono_bw_acc
            + 0.16 * race_mac
            + 0.10 * relief_all_acc
            + 0.10 * mark_mac
            + 0.08 * haz_f1
            + 0.08 * ext_f1
            + 0.05 * traf_acc
            + 0.05 * buoy_acc
        )
        ep_sec = round(time.time() - ep_t0, 1)
        rec = {
            "epoch": ep,
            "lr": round(cur_lr, 6),
            "loss_total": round(float(sum_tot.item()) / max(1, steps), 4),
            "val_clean6_elem_acc": round(clean6_acc, 4),
            "val_relief_all_acc": round(relief_all_acc, 4),
            "val_mono_elem_acc": round(mono_bw_acc, 4),
            "val_race_macro_recall": round(race_mac, 4),
            "val_per_race_recall": per_race,
            "val_mark_macro_recall": round(mark_mac, 4),
            "val_traffic_acc": round(traf_acc, 4),
            "val_haz_macro_f1_050": round(haz_f1, 4),
            "val_extra_macro_f1_050": round(ext_f1, 4),
            "val_portrait_buoy_acc": round(buoy_acc, 4),
            "ep_sec": ep_sec,
        }
        history.append(rec)

        is_best = False
        if (stage2_finetune or resume_ckpt is not None or lora_session is not None or ep >= 5 or best_score < 0.0) and score > best_score:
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
                "relief": round(relief_all_acc, 4),
                "mono_bw": round(mono_bw_acc, 4),
                "race_mac": round(race_mac, 4),
                "mark_mac": round(mark_mac, 4),
                "haz_f1": round(haz_f1, 4),
                "ext_f1": round(ext_f1, 4),
                "traf": round(traf_acc, 4),
                "buoy": round(buoy_acc, 4),
            },
            score=score,
            is_best=is_best,
            ep_sec=ep_sec,
            lr=cur_lr,
        )
        if is_best:
            tlog.best_saved(epoch=ep, score=score, path=saved_p)

    # Final full-val calibration across ALL 28,860 board cells + ALL 1,440 portrait slots!
    lora_merge_summary: dict[str, Any] | None = None
    if lora_session:
        export_net, lora_merge_summary = lora_session.build_merged_export_model(BadgeMicroV4, device=device)
        best_st = {"epoch": best_epoch_saved, "metrics": best_rec_saved}
    else:
        best_st = torch.load(best_ckpt, map_location="cpu", weights_only=True)
        export_net = BadgeMicroV4().to(device)
        export_net.load_state_dict(best_st["model_state"])
        export_net.eval()

    ev_full = _eval_micro_v4_split(export_net, loader_va_full, device, False, amp_dtype)
    is_board_cell = ev_full["kind"] == 0
    vp = ev_full["cell_probs"][is_board_cell]
    vt = ev_full["targets"][is_board_cell]
    vm = ev_full["masks"][is_board_cell]
    all_real = np.ones((len(vp),), dtype=bool)

    prev_meta_d: dict[str, Any] = {}
    if (stage2_finetune or resume_ckpt is not None) and meta_out.is_file():
        try:
            prev_meta_d = json.loads(meta_out.read_text(encoding="utf-8"))
        except Exception:
            prev_meta_d = {}

    haz_ths, haz_metrics = _calibrate_v4_thresholds_with_single_video_support(
        vp[:, SLICE_HAZARDS[0] : SLICE_HAZARDS[1]],
        vt[:, SLICE_HAZARDS[0] : SLICE_HAZARDS[1]],
        vm[:, SLICE_HAZARDS[0] : SLICE_HAZARDS[1]],
        all_tr_y[:, SLICE_HAZARDS[0] : SLICE_HAZARDS[1]],
        all_tr_m[:, SLICE_HAZARDS[0] : SLICE_HAZARDS[1]],
        HAZARD_NAMES,
        all_real_mask=all_real,
        prior_thresholds=prev_meta_d.get("hazard_thresholds"),
    )
    ovl_ths, ovl_metrics = _calibrate_v4_thresholds_with_single_video_support(
        vp[:, SLICE_TILE_OVERLAY[0] : SLICE_TILE_OVERLAY[1]],
        vt[:, SLICE_TILE_OVERLAY[0] : SLICE_TILE_OVERLAY[1]],
        vm[:, SLICE_TILE_OVERLAY[0] : SLICE_TILE_OVERLAY[1]],
        all_tr_y[:, SLICE_TILE_OVERLAY[0] : SLICE_TILE_OVERLAY[1]],
        all_tr_m[:, SLICE_TILE_OVERLAY[0] : SLICE_TILE_OVERLAY[1]],
        TILE_OVERLAY_NAMES,
        all_real_mask=all_real,
        prior_thresholds=prev_meta_d.get("tile_overlay_thresholds"),
    )
    extra_ths, extra_metrics = _calibrate_v4_thresholds_with_single_video_support(
        vp[:, SLICE_EXTRA_STATES_V4[0] : SLICE_EXTRA_STATES_V4[1]],
        vt[:, SLICE_EXTRA_STATES_V4[0] : SLICE_EXTRA_STATES_V4[1]],
        vm[:, SLICE_EXTRA_STATES_V4[0] : SLICE_EXTRA_STATES_V4[1]],
        all_tr_y[:, SLICE_EXTRA_STATES_V4[0] : SLICE_EXTRA_STATES_V4[1]],
        all_tr_m[:, SLICE_EXTRA_STATES_V4[0] : SLICE_EXTRA_STATES_V4[1]],
        EXTRA_STATE_NAMES_V4,
        all_real_mask=all_real,
        prior_thresholds=prev_meta_d.get("extra_state_thresholds"),
    )
    active_haz = sum(1 for m in haz_metrics.values() if not m["fail_safe"])
    active_ovl = sum(1 for m in ovl_metrics.values() if not m["fail_safe"])
    active_extra = sum(1 for m in extra_metrics.values() if not m["fail_safe"])

    candidate_onnx = run_dir / "candidate_badge_micro_v4.onnx"
    parity_diff = export_badge_micro_v4_to_onnx(export_net, candidate_onnx)
    onnx_bytes = candidate_onnx.stat().st_size
    onnx_mb = round(onnx_bytes / (1024 * 1024), 2)

    so = ort.SessionOptions()
    so.intra_op_num_threads = 4
    so.enable_mem_pattern = False
    sess = ort.InferenceSession(str(candidate_onnx), sess_options=so, providers=["CPUExecutionProvider"])
    rng_np = np.random.default_rng(0)
    x4 = rng_np.random((4, 6, MICRO_V4_PATCH_SIZE, MICRO_V4_PATCH_SIZE), dtype=np.float32)
    x6 = rng_np.random((6, 6, MICRO_V4_PATCH_SIZE, MICRO_V4_PATCH_SIZE), dtype=np.float32)
    out_names = ["cell_probs", "traffic_probs", "mono_elem_probs", "portrait_buoy_probs"]
    for _ in range(2):
        sess.run(out_names, {"micro_dual_patches": x4})
    t0 = time.perf_counter()
    for _ in range(15):
        sess.run(out_names, {"micro_dual_patches": x4})
    ms4 = round((time.perf_counter() - t0) * 1000.0 / 15.0, 2)
    t0 = time.perf_counter()
    for _ in range(15):
        sess.run(out_names, {"micro_dual_patches": x6})
    ms6 = round((time.perf_counter() - t0) * 1000.0 / 15.0, 2)

    meta_payload: dict[str, Any] = {
        "model_name": "BadgeMicroV4",
        "training_domain": "100_percent_pure_real",
        "schema_version": 4,
        "output_dim": OUTPUT_DIM_V4,
        "patch_size": MICRO_V4_PATCH_SIZE,
        "context_scale": MICRO_V4_CONTEXT_SCALE,
        "input_names": ["micro_dual_patches"],
        "output_names": out_names,
        "quantization": "fp32",
        "param_count": param_count,
        "onnx_bytes": onnx_bytes,
        "onnx_mb": onnx_mb,
        "onnx_parity_max_abs_diff": float(f"{parity_diff:.2e}"),
        "cpu_ms_batch4_desktop_4t": ms4,
        "cpu_ms_batch6_desktop_4t": ms6,
        "races": RACE_NAMES,
        "marks": CORNER_MARK_NAMES_V4,
        "traffic_submodes": TRAFFIC_SUBMODE_NAMES_V4,
        "portrait_buoy_slots": PORTRAIT_BUOY_SLOT_NAMES_V4,
        "accept_race_prob": 0.78,
        "accept_mono_prob": 0.62,
        "accept_portrait_buoy_prob": 0.75,
        "active_hazards": active_haz,
        "active_overlays": active_ovl,
        "active_extra_states": active_extra,
        "active_total_25": active_haz + active_ovl,
        "active_total_39": active_haz + active_ovl + active_extra,
        "hazard_thresholds": haz_ths,
        "tile_overlay_thresholds": ovl_ths,
        "extra_state_thresholds": extra_ths,
        "best_epoch": best_st["epoch"],
        "metrics": best_st["metrics"],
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
        cpu_b4_ms=ms4,
        cpu_b6_ms=ms6,
        active_39=f"{active_haz + active_ovl + active_extra}/39",
        path=candidate_onnx,
    )

    if promote_to_assets:
        gate_rep = evaluate_and_promote_candidate(
            model_key="tos_badge_micro_v4",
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
    ap = argparse.ArgumentParser(description="Train & export 100% verified 96x96 dual-frame #2 BadgeMicroV4.")
    ap.add_argument("--data-dir", type=Path, default=REPO_ROOT / "ml" / "datasets" / "verified_v4")
    ap.add_argument("--epochs", type=int, default=42)
    ap.add_argument("--batch-size", type=int, default=64)
    ap.add_argument("--samples-per-epoch", type=int, default=24000)
    ap.add_argument("--lr", type=float, default=1.2e-3)
    ap.add_argument("--stage2-finetune", action="store_true")
    ap.add_argument("--resume-ckpt", type=Path, default=None)
    ap.add_argument("--max-supplement-share", type=float, default=DEFAULT_MAX_SUPPLEMENT_SHARE)
    ap.add_argument("--promote-to-assets", action="store_true")
    ap.add_argument("--force-promote", action="store_true")
    ap.add_argument("--skip-gate", action="store_true")
    add_verified_gate_cli_args(ap)
    add_lora_cli_args(ap)
    args = ap.parse_args()
    train_and_export_badge_micro_v4(
        v4_data_dir=args.data_dir,
        epochs=args.epochs,
        batch_size=args.batch_size,
        samples_per_epoch=args.samples_per_epoch,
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
