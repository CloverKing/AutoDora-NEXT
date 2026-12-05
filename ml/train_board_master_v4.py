#!/usr/bin/env python3
"""
Train, Calibrate & Export `#1 BoardMasterV4` (~10.67M / ~40.7 MB FP32, Single-Backbone Dual-Head)
=================================================================================================
Replaces BOTH `#1 BoardMasterGridNetV3-XL` (95.46 MB) AND `#1B BoardMasterGridNetV2-Real` (2.08 MB)
with a SINGLE dynamic `6x5 / 6x8` pure-FP32 ONNX model (`~4.7x` faster CPU inference!):

  - `Head-A` (`cell_probs`): Full-spectrum 47-dim predictor trained on `phase4_v3` (`6x5 + 6x8`) +
    cumulative real-device supplements (`<= 15%` share cap) + NEW `phase4_v4` real YouTube `6x8` &
    broad `6x5` consensus corpora + authentic dual-tone monochrome & laser/glare augmentations.
  - `Head-B` (`cell_probs_real`): Pure-Real Conservative head trained STRICTLY with `loss_mask = 0`
    on ALL synthetic boards and synthetic hazard/mono/laser overlays! Directly replaces retired
    `#1B board_master_v2.onnx` at ZERO extra backbone compute AND supports `6x8` real boards natively!

Supports full training, Stage-2 real-domain refinement, AND frozen-base LoRA specialization via
`--lora-name` + mandatory Golden Real-Device A/B Gate before promoting to `assets/models/`.
"""

from __future__ import annotations

import argparse
from collections import defaultdict
import copy
import json
from pathlib import Path
import random
import sys
import time
from typing import Any

import numpy as np
import onnxruntime as ort
import torch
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
from ml.schema import (  # noqa: E402
    HAZARD_NAMES,
    HAZARD_TO_IDX,
    NUM_HAZARDS,
    NUM_RACES,
    NUM_TILE_OVERLAYS,
    RACE_NAMES,
    SLICE_ELEMENT,
    SLICE_HAZARDS,
    SLICE_RACE,
    SLICE_TILE_OVERLAY,
    SLICE_VARIANT,
    TILE_OVERLAY_NAMES,
    TILE_OVERLAY_TO_IDX,
)
from ml.supplement_loader import (  # noqa: E402
    DEFAULT_MAX_SUPPLEMENT_SHARE,
    load_cumulative_tos_board_supplements,
)
from ml.train_logger import UnifiedTrainLogger  # noqa: E402
from ml.train_board_master_v3 import (  # noqa: E402
    _MONO_ORB_ALPHA_U8,
    _MONO_RACE_SAFE_ALPHA_U8,
    apply_battle_particle_glare_u8,
    apply_laser_beam_aug_u8,
    calibrate_v3_board_thresholds,
    compute_v3_board_losses,
)


class V4DualBoardDataset(Dataset):
    """
    RAM-resident `uint8` dual-frame dataset (`6x5` or `6x8`) combining:
      1. Base `phase4_v3` boards (`boards_6x5_*.npz` or `boards_6x8_*.npz`)
      2. Optional real YouTube consensus `phase4_v4` boards (`boards_{6x5,6x8}_real_yt_*.npz`, `is_real=True`)
      3. Cumulative real-device supplements (`<= max_supplement_share`)
    Returns `(img_a, img_b, target, mask, sample_weight, is_pure_real)` so `Head-B` strictly
    masks out (`0.0`) every synthetic board and every synthetic mono/laser overlay!
    """

    def __init__(
        self,
        npz_path: Path,
        rows: int,
        cols: int = 6,
        extra_real_yt_npz: Path | None = None,
        extra_real_yt_weight: float = 1.6,
        mono_bank_path: Path | None = None,
        augment: bool = False,
        seed: int = 2026,
        real_domain_boost: float = 1.45,
        synth_domain_scale: float = 0.85,
        supplements_data_dir: Path | None = None,
        extra_weight: float = 6.5,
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
            elif "is_real" in d:
                is_real = d["is_real"].astype(bool)
            else:
                is_real = np.ones((len(fa),), dtype=bool)

        weights = np.where(is_real, weights * real_domain_boost, weights * synth_domain_scale).astype(np.float32)

        self.real_yt_count = 0
        if extra_real_yt_npz is not None and extra_real_yt_npz.is_file():
            with np.load(extra_real_yt_npz, allow_pickle=False) as yd:
                y_a = yd["img_a"] if "img_a" in yd else yd["frame_a"]
                y_b = yd["img_b"] if "img_b" in yd else yd["frame_b"]
                y_t = yd["targets"].astype(np.float32)
                y_m = yd["masks"].astype(np.float32)
                n_y = len(y_a)
                if n_y > 0:
                    y_w = np.full((n_y,), float(extra_real_yt_weight * real_domain_boost), dtype=np.float32)
                    y_r = np.ones((n_y,), dtype=bool)
                    fa = np.concatenate([fa, y_a], axis=0)
                    fb = np.concatenate([fb, y_b], axis=0)
                    targets = np.concatenate([targets, y_t], axis=0)
                    masks = np.concatenate([masks, y_m], axis=0)
                    weights = np.concatenate([weights, y_w], axis=0)
                    is_real = np.concatenate([is_real, y_r], axis=0)
                    self.real_yt_count = n_y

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
    ) -> bool:
        if not self.mono_by_el:
            return False
        bw_bit = SLICE_HAZARDS[0] + HAZARD_TO_IDX["BLACK_WHITE"]
        if float(tgt[:, SLICE_HAZARDS[0] : SLICE_HAZARDS[1]].sum()) > 0.5:
            return False
        ncells = self.rows * self.cols
        valid6 = sum(
            1
            for ci in range(ncells)
            if msk[ci, SLICE_ELEMENT[0]] > 0.5 and int(tgt[ci, SLICE_ELEMENT[0] : SLICE_ELEMENT[1]].argmax()) < 6
        )
        if valid6 < int(ncells * 0.60):
            return False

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
        return True

    def __getitem__(self, idx: int):
        a = self.fa[idx].copy()
        b = self.fb[idx].copy()
        tgt = self.targets[idx].copy()
        msk = self.masks[idx].copy()
        w = float(self.weights[idx])
        pure_real = 1.0 if bool(self.is_real[idx]) else 0.0

        if self.augment:
            rng = random.Random((self.base_seed + self.epoch * 131071 + idx) & 0x7FFFFFFF)
            r_mode = rng.random()
            if r_mode < 0.13:
                if self._apply_authentic_mono_u8(a, b, tgt, msk, rng):
                    pure_real = 0.0  # Synthetic monochrome overlay excluded from Head-B!
            elif r_mode < 0.30:
                apply_laser_beam_aug_u8(a, b, tgt, msk, self.rows, self.cols, rng)
                pure_real = 0.0  # Synthetic laser beam excluded from Head-B!

            if rng.random() < 0.30:
                apply_battle_particle_glare_u8(a, b, rng)

            if np.array_equal(a[:16, :16], b[:16, :16]) and rng.random() < 0.65:
                fgain = rng.uniform(0.95, 1.06)
                b = np.clip(b.astype(np.float32) * fgain, 0.0, 255.0).astype(np.uint8)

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
            torch.tensor(pure_real, dtype=torch.float32),
        )


def apply_v4_grid_cutmix_on_gpu(
    x_dual: torch.Tensor,
    tgt: torch.Tensor,
    msk: torch.Tensor,
    pure_real: torch.Tensor,
    rows: int,
    cols: int,
    rng: random.Random,
) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor, torch.Tensor]:
    bsz = x_dual.shape[0]
    if bsz < 2:
        return x_dual, tgt, msk, pure_real
    rh = rng.randint(2, min(3, rows - 1))
    cw = rng.randint(2, min(3, cols - 1))
    r0 = rng.randint(0, rows - rh)
    c0 = rng.randint(0, cols - cw)
    r1, c1 = r0 + rh, c0 + cw

    perm = torch.roll(torch.arange(bsz, device=x_dual.device), shifts=1)
    x_out = x_dual.clone()
    t_out = tgt.clone()
    m_out = msk.clone()
    # Sample stays pure_real ONLY if BOTH mixed boards are pure_real!
    r_out = pure_real * pure_real[perm]

    x_out[:, :, r0 * 64 : r1 * 64, c0 * 64 : c1 * 64] = x_dual[perm, :, r0 * 64 : r1 * 64, c0 * 64 : c1 * 64]
    puz_bit = SLICE_TILE_OVERLAY[0] + TILE_OVERLAY_TO_IDX["PUZZLE"]
    for rr in range(r0, r1):
        for cc in range(c0, c1):
            ci = rr * cols + cc
            t_out[:, ci, :] = tgt[perm, ci, :]
            m_out[:, ci, :] = msk[perm, ci, :]
            m_out[:, ci, puz_bit] = 0.0
    return x_out, t_out, m_out, r_out


@torch.no_grad()
def _eval_board_v4_split(
    net: BoardMasterV4,
    loader: DataLoader,
    device: torch.device,
    use_amp: bool,
    amp_dtype: torch.dtype,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    pf_l, pr_l, tgts_l, msks_l = [], [], [], []
    for ba, bb, bt, bm, _, _ in loader:
        xa = ba.to(device).permute(0, 3, 1, 2).float().mul_(1.0 / 255.0)
        xb = bb.to(device).permute(0, 3, 1, 2).float().mul_(1.0 / 255.0)
        x6 = torch.cat([xa, xb], dim=1)
        with torch.amp.autocast("cuda", dtype=amp_dtype, enabled=use_amp):
            p_full, p_real = net(x6)
        pf_l.append(p_full.float().cpu().numpy())
        pr_l.append(p_real.float().cpu().numpy())
        tgts_l.append(bt.numpy())
        msks_l.append(bm.numpy())
    return (
        np.concatenate(pf_l, axis=0),
        np.concatenate(pr_l, axis=0),
        np.concatenate(tgts_l, axis=0),
        np.concatenate(msks_l, axis=0),
    )


def train_and_export_board_master_v4(
    data_dir: Path = REPO_ROOT / "ml" / "datasets" / "phase4_v3",
    v4_data_dir: Path = REPO_ROOT / "ml" / "datasets" / "phase4_v4",
    mono_bank: Path = REPO_ROOT / "ml" / "datasets" / "phase4_v2" / "mono_sprite_bank.npz",
    run_dir: Path = REPO_ROOT / "ml" / "runs" / "board_master_v4",
    onnx_out: Path = REPO_ROOT / "android" / "app" / "src" / "main" / "assets" / "models" / "board_master_v4.onnx",
    meta_out: Path = REPO_ROOT / "android" / "app" / "src" / "main" / "assets" / "models" / "board_master_meta.json",
    epochs: int = 45,
    batch_size: int = 16,
    lr: float = 1.1e-3,
    stage2_finetune: bool = False,
    resume_ckpt: Path | None = None,
    max_supplement_share: float = DEFAULT_MAX_SUPPLEMENT_SHARE,
    promote_to_assets: bool = False,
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

    real_boost = 3.0 if stage2_finetune else 1.45
    synth_scale = 0.30 if stage2_finetune else 0.85

    yt_65_tr = v4_data_dir / "boards_6x5_real_yt_train.npz"
    yt_68_tr = v4_data_dir / "boards_6x8_real_yt_train.npz"
    yt_68_va = v4_data_dir / "boards_6x8_real_yt_val.npz"

    tr65 = V4DualBoardDataset(
        data_dir / "boards_6x5_train.npz",
        rows=5,
        extra_real_yt_npz=yt_65_tr if yt_65_tr.is_file() else None,
        extra_real_yt_weight=1.35,
        mono_bank_path=mono_bank,
        augment=True,
        seed=101,
        real_domain_boost=real_boost,
        synth_domain_scale=synth_scale,
        supplements_data_dir=data_dir,
        extra_weight=6.5,
        max_supplement_share=max_supplement_share,
    )
    va65 = V4DualBoardDataset(data_dir / "boards_6x5_val.npz", rows=5, augment=False, seed=102)
    tr68 = V4DualBoardDataset(
        data_dir / "boards_6x8_train.npz",
        rows=8,
        extra_real_yt_npz=yt_68_tr if yt_68_tr.is_file() else None,
        extra_real_yt_weight=2.40,  # Give authentic real YouTube 6x8 boards strong voice!
        mono_bank_path=mono_bank,
        augment=True,
        seed=201,
        real_domain_boost=real_boost,
        synth_domain_scale=synth_scale,
        supplements_data_dir=data_dir,
        extra_weight=6.5,
        max_supplement_share=max_supplement_share,
    )
    va68 = V4DualBoardDataset(data_dir / "boards_6x8_val.npz", rows=8, augment=False, seed=202)
    va68_yt = (
        V4DualBoardDataset(yt_68_va, rows=8, augment=False, seed=203)
        if yt_68_va.is_file()
        else None
    )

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
    loader_va68_yt = DataLoader(va68_yt, batch_size=16, shuffle=False, num_workers=0) if va68_yt is not None else None

    model = BoardMasterV4().to(device)
    best_ckpt = run_dir / "board_master_v4_best.pt"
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
        mode="lora" if lora_session else ("stage2" if stage2_finetune else "full"),
        lora_name=lora_session.lora_name if lora_session else "",
        extra={"epochs": epochs, "batch_size": batch_size, "lr": lr, "resume": resumed_from},
    )
    tlog.data(
        train_6x5=len(tr65),
        train_6x5_real=int(tr65.is_real.sum()),
        train_6x5_yt=tr65.real_yt_count,
        val_6x5=len(va65),
        train_6x8=len(tr68),
        train_6x8_real=int(tr68.is_real.sum()),
        train_6x8_yt=tr68.real_yt_count,
        val_6x8=len(va68),
        val_6x8_yt=len(va68_yt) if va68_yt else 0,
        supp_packs=len(tr65.supplement_audit.get("packs_loaded", [])),
        supp_share_6x5=f"{tr65.supplement_audit.get('effective_share', 0.0)*100:.2f}%",
    )

    opt_params = lora_parameters(model) if lora_session else list(model.parameters())
    optimizer = torch.optim.AdamW(opt_params, lr=lr, weight_decay=2.0e-4)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=max(1, epochs), eta_min=lr * 0.02)
    tlog.phase_start("main", epochs=epochs, batches_per_ep=len(loader_tr65) + len(loader_tr68))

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
        sum_real = torch.zeros((), device=device)
        sum_parts = {k: torch.zeros((), device=device) for k in ("rune", "elem", "var", "race", "haz", "ovl")}
        steps = 0

        all_batches = [("6x5", 5, b) for b in loader_tr65] + [("6x8", 8, b) for b in loader_tr68]
        cutmix_rng.shuffle(all_batches)
        total_batches = len(all_batches)

        for b_iter, (_, rows_cur, (ba, bb, bt, bm, bw, br)) in enumerate(all_batches, start=1):
            xa = ba.to(device, non_blocking=True).permute(0, 3, 1, 2).float().mul_(1.0 / 255.0)
            xb = bb.to(device, non_blocking=True).permute(0, 3, 1, 2).float().mul_(1.0 / 255.0)
            x6 = torch.cat([xa, xb], dim=1)
            bt_g = bt.to(device, non_blocking=True)
            bm_g = bm.to(device, non_blocking=True)
            bw_g = bw.to(device, non_blocking=True)
            br_g = br.to(device, non_blocking=True)

            if cutmix_rng.random() < 0.35:
                x6, bt_g, bm_g, br_g = apply_v4_grid_cutmix_on_gpu(x6, bt_g, bm_g, br_g, rows=rows_cur, cols=6, rng=cutmix_rng)

            optimizer.zero_grad(set_to_none=True)
            with torch.amp.autocast("cuda", dtype=amp_dtype, enabled=use_amp):
                full_logits, real_logits = model.forward_dual_logits(x6)
                loss_full, parts = compute_v3_board_losses(full_logits, bt_g, bm_g, bw_g, race_w_t, haz_pw_t, ovl_pw_t)
                real_sw = bw_g * br_g
                if float(real_sw.sum().item()) > 1e-6:
                    loss_real, _ = compute_v3_board_losses(real_logits, bt_g, bm_g, real_sw, race_w_t, haz_pw_t, ovl_pw_t)
                    loss = loss_full + 0.65 * loss_real
                else:
                    loss_real = loss_full.detach() * 0.0
                    loss = loss_full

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
            sum_real += loss_real.detach()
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
                        "loss_headB": round(float(sum_real.item()) / max(1, steps), 4),
                        "loss_elem": round(float(sum_parts["elem"].item()) / max(1, steps), 4),
                        "loss_haz": round(float(sum_parts["haz"].item()) / max(1, steps), 4),
                    },
                )

        cur_lr = optimizer.param_groups[0]["lr"]
        scheduler.step()

        eval_net = ema_model if (stage2_finetune or ep >= 6) else model
        eval_net.eval()
        vp65_f, vp65_r, vt65, vm65 = _eval_board_v4_split(eval_net, loader_va65, device, use_amp, amp_dtype)
        vp68_f, vp68_r, vt68, vm68 = _eval_board_v4_split(eval_net, loader_va68, device, use_amp, amp_dtype)

        flat_vp = np.concatenate([vp65_f.reshape(-1, 47), vp68_f.reshape(-1, 47)], axis=0)
        flat_vpr = np.concatenate([vp65_r.reshape(-1, 47), vp68_r.reshape(-1, 47)], axis=0)
        flat_vt = np.concatenate([vt65.reshape(-1, 47), vt68.reshape(-1, 47)], axis=0)
        flat_vm = np.concatenate([vm65.reshape(-1, 47), vm68.reshape(-1, 47)], axis=0)
        real_cell_mask = np.concatenate([np.repeat(va65.is_real, 30), np.repeat(va68.is_real, 48)], axis=0)

        ir_m = flat_vm[:, 0] > 0.5
        ir_acc = float(((flat_vp[ir_m, 0] >= 0.5) == (flat_vt[ir_m, 0] >= 0.5)).mean())

        em_m = flat_vm[:, SLICE_ELEMENT[0]] > 0.5
        em_pred = flat_vp[:, SLICE_ELEMENT[0] : SLICE_ELEMENT[1]].argmax(axis=-1)
        em_pred_r = flat_vpr[:, SLICE_ELEMENT[0] : SLICE_ELEMENT[1]].argmax(axis=-1)
        em_true = flat_vt[:, SLICE_ELEMENT[0] : SLICE_ELEMENT[1]].argmax(axis=-1)
        bw_true = flat_vt[:, SLICE_HAZARDS[0] + bw_idx] > 0.5

        clean6_nonbw = em_m & (em_true < 6) & (~bw_true)
        clean6_acc = float((em_pred[clean6_nonbw] == em_true[clean6_nonbw]).mean())
        real_clean6_m = clean6_nonbw & real_cell_mask
        real_clean6_acc = float((em_pred[real_clean6_m] == em_true[real_clean6_m]).mean()) if real_clean6_m.any() else clean6_acc
        headb_real_clean6_acc = float((em_pred_r[real_clean6_m] == em_true[real_clean6_m]).mean()) if real_clean6_m.any() else clean6_acc

        mono_m = em_m & (em_true < 6) & bw_true
        mono_acc = float((em_pred[mono_m] == em_true[mono_m]).mean()) if mono_m.any() else 1.0

        e68_m = vm68.reshape(-1, 47)[:, SLICE_ELEMENT[0]] > 0.5
        e68_p = vp68_f.reshape(-1, 47)[:, SLICE_ELEMENT[0] : SLICE_ELEMENT[1]].argmax(axis=-1)
        e68_t = vt68.reshape(-1, 47)[:, SLICE_ELEMENT[0] : SLICE_ELEMENT[1]].argmax(axis=-1)
        c68_m = e68_m & (e68_t < 6)
        clean6_6x8_acc = float((e68_p[c68_m] == e68_t[c68_m]).mean()) if c68_m.any() else clean6_acc

        real_yt_6x8_acc = None
        if loader_va68_yt is not None:
            vpy_f, vpy_r, vty, vmy = _eval_board_v4_split(eval_net, loader_va68_yt, device, use_amp, amp_dtype)
            ym = vmy.reshape(-1, 47)[:, SLICE_ELEMENT[0]] > 0.5
            yp = vpy_f.reshape(-1, 47)[:, SLICE_ELEMENT[0] : SLICE_ELEMENT[1]].argmax(axis=-1)
            yt = vty.reshape(-1, 47)[:, SLICE_ELEMENT[0] : SLICE_ELEMENT[1]].argmax(axis=-1)
            cm = ym & (yt < 6)
            if cm.any():
                real_yt_6x8_acc = round(float((yp[cm] == yt[cm]).mean()), 4)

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
            0.20 * real_clean6_acc
            + 0.14 * headb_real_clean6_acc
            + 0.14 * clean6_acc
            + 0.18 * mono_acc
            + 0.16 * race_macro_rec
            + 0.12 * haz_macro_f1
            + 0.06 * var_acc
        )
        ep_sec = round(time.time() - ep_t0, 1)

        rec = {
            "epoch": ep,
            "lr": round(cur_lr, 6),
            "loss_total": round(float(sum_tot.item()) / max(1, steps), 4),
            "loss_headB": round(float(sum_real.item()) / max(1, steps), 4),
            "val_is_rune_acc": round(ir_acc, 4),
            "val_real_clean6_elem_acc": round(real_clean6_acc, 4),
            "val_headB_real_clean6_acc": round(headb_real_clean6_acc, 4),
            "val_clean6_elem_acc": round(clean6_acc, 4),
            "val_clean6_6x8_acc": round(clean6_6x8_acc, 4),
            "val_real_yt_6x8_acc": real_yt_6x8_acc,
            "val_mono_elem_acc": round(mono_acc, 4),
            "val_variant_acc": round(var_acc, 4),
            "val_race_macro_recall": round(race_macro_rec, 4),
            "val_per_race_recall": per_race_rec,
            "val_haz_macro_f1_050": round(haz_macro_f1, 4),
            "ep_sec": ep_sec,
        }
        history.append(rec)

        is_best = False
        if (stage2_finetune or lora_session is not None or ep >= 6 or best_score < 0.0) and score > best_score:
            best_score = score
            best_epoch_saved = ep
            best_rec_saved = rec
            is_best = True
            if lora_session:
                saved_p = lora_session.save_best(eval_net, epoch=ep, metrics=rec)
            else:
                torch.save({"model_state": eval_net.state_dict(), "epoch": ep, "metrics": rec}, best_ckpt)
                saved_p = best_ckpt

        ep_metrics = {
            "loss": rec["loss_total"],
            "loss_headB": rec["loss_headB"],
            "real_clean6": round(real_clean6_acc, 4),
            "headB_real6": round(headb_real_clean6_acc, 4),
            "all_clean6": round(clean6_acc, 4),
            "clean6_6x8": round(clean6_6x8_acc, 4),
            "yt_6x8": real_yt_6x8_acc,
            "mono": round(mono_acc, 4),
            "var": round(var_acc, 4),
            "race_mac": round(race_macro_rec, 4),
            "haz_f1": round(haz_macro_f1, 4),
        }
        tlog.epoch(
            phase="main",
            epoch=ep,
            total_epochs=epochs,
            metrics=ep_metrics,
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

    vp65_f, vp65_r, vt65, vm65 = _eval_board_v4_split(export_net, loader_va65, device, False, amp_dtype)
    vp68_f, vp68_r, vt68, vm68 = _eval_board_v4_split(export_net, loader_va68, device, False, amp_dtype)
    flat_vp = np.concatenate([vp65_f.reshape(-1, 47), vp68_f.reshape(-1, 47)], axis=0)
    flat_vt = np.concatenate([vt65.reshape(-1, 47), vt68.reshape(-1, 47)], axis=0)
    flat_vm = np.concatenate([vm65.reshape(-1, 47), vm68.reshape(-1, 47)], axis=0)
    final_real_cell_mask = np.concatenate([np.repeat(va65.is_real, 30), np.repeat(va68.is_real, 48)], axis=0)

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

    candidate_onnx = run_dir / "candidate_board_master_v4.onnx"
    parity_diff = export_board_master_v4_to_onnx(export_net, candidate_onnx, rows=5, cols=6)
    onnx_bytes = candidate_onnx.stat().st_size
    onnx_mb = round(onnx_bytes / (1024 * 1024), 2)

    so = ort.SessionOptions()
    so.intra_op_num_threads = 4
    so.enable_mem_pattern = False
    sess = ort.InferenceSession(str(candidate_onnx), sess_options=so, providers=["CPUExecutionProvider"])
    x5 = np.random.default_rng(0).random((1, 6, 320, 384), dtype=np.float32)
    x8 = np.random.default_rng(0).random((1, 6, 512, 384), dtype=np.float32)
    for _ in range(2):
        sess.run(["cell_probs", "cell_probs_real"], {"dual_board": x5})
        sess.run(["cell_probs", "cell_probs_real"], {"dual_board": x8})
    t0 = time.perf_counter()
    for _ in range(10):
        sess.run(["cell_probs", "cell_probs_real"], {"dual_board": x5})
    ms5 = round((time.perf_counter() - t0) * 1000.0 / 10.0, 2)
    t0 = time.perf_counter()
    for _ in range(10):
        sess.run(["cell_probs", "cell_probs_real"], {"dual_board": x8})
    ms8 = round((time.perf_counter() - t0) * 1000.0 / 10.0, 2)

    meta_payload: dict[str, Any] = {
        "model_name": "BoardMasterV4",
        "schema_version": 4,
        "input_name": "dual_board",
        "output_name": "cell_probs",
        "real_head_output_name": "cell_probs_real",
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
        "real_yt_corpus_counts": {"6x5_train": tr65.real_yt_count, "6x8_train": tr68.real_yt_count, "6x8_val": len(va68_yt) if va68_yt else 0},
        "supplement_audit": {"6x5": tr65.supplement_audit, "6x8": tr68.supplement_audit},
        "production_safety_metrics": {"hazards": haz_metrics, "tile_overlay": ovl_metrics},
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
        active_haz_ovl=f"{active_haz + active_ovl}/25",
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
    ap = argparse.ArgumentParser(description="Train & export lightweight dual-head #1 BoardMasterV4.")
    ap.add_argument("--epochs", type=int, default=45)
    ap.add_argument("--batch-size", type=int, default=16)
    ap.add_argument("--lr", type=float, default=1.1e-3)
    ap.add_argument("--stage2-finetune", action="store_true")
    ap.add_argument("--max-supplement-share", type=float, default=DEFAULT_MAX_SUPPLEMENT_SHARE)
    ap.add_argument("--promote-to-assets", action="store_true")
    ap.add_argument("--force-promote", action="store_true")
    ap.add_argument("--skip-gate", action="store_true")
    add_lora_cli_args(ap)
    args = ap.parse_args()
    train_and_export_board_master_v4(
        epochs=args.epochs,
        batch_size=args.batch_size,
        lr=args.lr,
        stage2_finetune=args.stage2_finetune,
        max_supplement_share=args.max_supplement_share,
        promote_to_assets=args.promote_to_assets,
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
