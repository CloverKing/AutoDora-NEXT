"""
Train, Calibrate & Export Dedicated `Pad0BoardNetV1` (`pad0_board_v1.onnx`, ~7.4 MB Pure FP32)
==============================================================================================

Strictly isolated Puzzle & Dragons 0 (智龙迷城 0) full-board dual-frame multi-head trainer:
  - Trains on real P&D 0 dual-frame gameplay boards (`ml/datasets/pad0_v1/`) with strict
    `video_id` zero-leakage train/val separation.
  - Multi-grid dynamic training (`6x5`, `5x4`, and `7x6`) so a SINGLE exported ONNX file
    handles all three P&D 0 board specifications natively!
  - Online photometric, sub-cell alignment jitter (`±3px`), OLED/HyperOS gamma, particle glare,
    and dual-frame Roulette temporal augmentation.
  - Calibrates conservative near-zero-FP per-flag thresholds on independent `val` split and
    verifies PyTorch vs ONNX Runtime parity (`< 1e-4`) across 6x5, 7x6, and 5x4.
"""

from __future__ import annotations

import argparse
import copy
import json
import random
import sys
import time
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

from ml.export_onnx import export_pad0_board_to_onnx  # noqa: E402
from ml.lora import (  # noqa: E402
    add_lora_cli_args,
    lora_parameters,
    maybe_init_lora_session,
    set_lora_train_mode,
)
from ml.pad0_board_arch import Pad0BoardNetV1  # noqa: E402
from ml.regression_gate import evaluate_and_promote_candidate  # noqa: E402
from ml.verified_gate import add_verified_gate_cli_args, require_verified_dataset_gate  # noqa: E402
from ml.supplement_loader import (  # noqa: E402
    DEFAULT_MAX_SUPPLEMENT_SHARE,
    load_cumulative_pad_board_supplements,
)
from ml.train_logger import UnifiedTrainLogger  # noqa: E402
from ml.pad0_schema import (  # noqa: E402
    PAD0_ELEMENT_NAMES,
    PAD0_FLAG_NAMES,
    PAD0_FLAG_TO_IDX,
    PAD0_NUM_ELEMENTS,
    PAD0_NUM_FLAGS,
    PAD0_OUTPUT_DIM,
    PAD0_SLICE_ELEMENT,
    PAD0_SLICE_FLAGS,
    PAD0_SLICE_IS_BOARD,
)


class Pad0DualBoardDataset(Dataset):
    """
    Loads pre-built `boards_6x5_{train,val}.npz` containing:
      - `images_a`: uint8 [N, H, W, 3]
      - `images_b`: uint8 [N, H, W, 3]
      - `targets`:  float32 [N, R*C, 21]
      - `masks`:    float32 [N, R*C, 21]
      - `weights`:  float32 [N]
      - `is_real`:  uint8 [N]
    """

    def __init__(
        self,
        npz_path: Path,
        rows: int = 5,
        cols: int = 6,
        augment: bool = False,
        seed: int = 42,
        supplements_data_dir: Path | None = None,
        max_supplement_share: float = DEFAULT_MAX_SUPPLEMENT_SHARE,
    ) -> None:
        d = np.load(npz_path, allow_pickle=False)
        self.images_a = d["images_a"]  # [N, H, W, 3] uint8
        self.images_b = d["images_b"]
        self.targets = d["targets"].astype(np.float32)  # [N, R*C, 21]
        self.masks = d["masks"].astype(np.float32)
        self.weights = d["weights"].astype(np.float32)
        self.is_real = d["is_real"] if "is_real" in d else np.ones(len(self.images_a), dtype=np.uint8)
        self.supplement_audit: dict[str, Any] = {"packs_loaded": [], "total_supp_samples": 0}
        if supplements_data_dir is not None:
            bundle, self.supplement_audit = load_cumulative_pad_board_supplements(
                data_dir=supplements_data_dir,
                base_weights=self.weights,
                rows=rows,
                cols=cols,
                max_share=max_supplement_share,
            )
            if bundle is not None:
                self.images_a = np.concatenate([self.images_a, bundle["images_a"]], axis=0)
                self.images_b = np.concatenate([self.images_b, bundle["images_b"]], axis=0)
                self.targets = np.concatenate([self.targets, bundle["targets"]], axis=0)
                self.masks = np.concatenate([self.masks, bundle["masks"]], axis=0)
                self.weights = np.concatenate([self.weights, bundle["weights"]], axis=0)
                self.is_real = np.concatenate([self.is_real, bundle["is_real"]], axis=0)
        self.rows = rows
        self.cols = cols
        self.augment = augment
        self.seed = seed
        self.epoch = 0

    def set_epoch(self, ep: int) -> None:
        self.epoch = ep

    def __len__(self) -> int:
        return len(self.images_a)

    def _augment_pair(
        self,
        img_a: np.ndarray,
        img_b: np.ndarray,
        tgt: np.ndarray,
        msk: np.ndarray,
        rng: random.Random,
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        a = img_a.astype(np.float32) / 255.0
        b = img_b.astype(np.float32) / 255.0

        # 1. Random horizontal flip (preserves orb color/shape; flips cell grid horizontally)
        # Note: Top-Left Lock badge stays valid only when NOT flipped, so flip only boards without Lock/+/− badges!
        has_corner_badge = bool(
            (tgt[:, PAD0_SLICE_FLAGS[0] + PAD0_FLAG_TO_IDX["LOCKED"]] > 0.5).any()
            or (tgt[:, PAD0_SLICE_FLAGS[0] + PAD0_FLAG_TO_IDX["ENHANCED"]] > 0.5).any()
            or (tgt[:, PAD0_SLICE_FLAGS[0] + PAD0_FLAG_TO_IDX["MINUS"]] > 0.5).any()
        )
        if not has_corner_badge and rng.random() < 0.35:
            a = a[:, ::-1, :].copy()
            b = b[:, ::-1, :].copy()
            tgt = tgt.reshape(self.rows, self.cols, PAD0_OUTPUT_DIM)[:, ::-1, :].reshape(-1, PAD0_OUTPUT_DIM).copy()
            msk = msk.reshape(self.rows, self.cols, PAD0_OUTPUT_DIM)[:, ::-1, :].reshape(-1, PAD0_OUTPUT_DIM).copy()

        # 2. Sub-cell alignment jitter (±3 px simulating small calibration drift on real phones!)
        if rng.random() < 0.70:
            dy = rng.randint(-3, 3)
            dx = rng.randint(-3, 3)
            if dy != 0 or dx != 0:
                a = np.roll(a, shift=(dy, dx), axis=(0, 1))
                b = np.roll(b, shift=(dy, dx), axis=(0, 1))

        # 3. Photometric device/OLED domain shift (brightness, contrast, gamma, mild color temp)
        if rng.random() < 0.80:
            gain = rng.uniform(0.76, 1.18)
            bias = rng.uniform(-0.05, 0.05)
            gamma = rng.uniform(0.84, 1.22)
            a = np.clip(a * gain + bias, 0.0, 1.0) ** gamma
            b = np.clip(b * gain + bias, 0.0, 1.0) ** gamma

        # 4. Simulate dimmed board (just before/after enemy turn or overlay dim)
        if rng.random() < 0.14:
            dim = rng.uniform(0.55, 0.78)
            a = a * dim
            b = b * dim

        # 5. Subtle battle particle glare / Gaussian noise
        if rng.random() < 0.45:
            np_rng = np.random.default_rng(rng.randint(0, 2**31 - 1))
            sigma = rng.uniform(0.006, 0.025)
            a = np.clip(a + np_rng.normal(0.0, sigma, a.shape).astype(np.float32), 0.0, 1.0)
            b = np.clip(b + np_rng.normal(0.0, sigma, b.shape).astype(np.float32), 0.0, 1.0)

        # 6. Occasional identical-frame pair (when user solves from single frame capture!)
        has_roulette = bool((tgt[:, PAD0_SLICE_FLAGS[0] + PAD0_FLAG_TO_IDX["ROULETTE"]] > 0.5).any())
        if not has_roulette and rng.random() < 0.25:
            b = a.copy()

        return a, b, tgt, msk

    def __getitem__(self, idx: int):
        img_a = self.images_a[idx]
        img_b = self.images_b[idx]
        tgt = self.targets[idx].copy()
        msk = self.masks[idx].copy()
        w = float(self.weights[idx])

        if self.augment:
            rng = random.Random(self.seed + self.epoch * 100003 + idx * 7919)
            a, b, tgt, msk = self._augment_pair(img_a, img_b, tgt, msk, rng)
        else:
            a = img_a.astype(np.float32) / 255.0
            b = img_b.astype(np.float32) / 255.0

        # NCHW [6, H, W]
        dual = np.concatenate([a.transpose(2, 0, 1), b.transpose(2, 0, 1)], axis=0).astype(np.float32)
        return (
            torch.from_numpy(dual),
            torch.from_numpy(tgt),
            torch.from_numpy(msk),
            torch.tensor(w, dtype=torch.float32),
        )


def make_dynamic_grid_batch(
    dual: torch.Tensor,
    tgt: torch.Tensor,
    msk: torch.Tensor,
    target_rows: int,
    target_cols: int,
    src_rows: int = 5,
    src_cols: int = 6,
    cell_px: int = 64,
    rng: random.Random | None = None,
) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
    """
    Constructs exact `5x4` sub-grid crops or `7x6` extended grids on GPU from `6x5` real batches
    so the single dynamic `Pad0BoardNetV1` masters 5x4, 6x5, and 7x6 boards simultaneously!
    """
    if target_rows == src_rows and target_cols == src_cols:
        return dual, tgt, msk
    rng = rng or random.Random(0)
    B, C, H, W = dual.shape
    tgt_g = tgt.reshape(B, src_rows, src_cols, PAD0_OUTPUT_DIM)
    msk_g = msk.reshape(B, src_rows, src_cols, PAD0_OUTPUT_DIM)

    if target_rows <= src_rows and target_cols <= src_cols:
        r0 = rng.randint(0, src_rows - target_rows)
        c0 = rng.randint(0, src_cols - target_cols)
        d_out = dual[:, :, r0 * cell_px : (r0 + target_rows) * cell_px, c0 * cell_px : (c0 + target_cols) * cell_px]
        t_out = tgt_g[:, r0 : r0 + target_rows, c0 : c0 + target_cols, :].reshape(B, -1, PAD0_OUTPUT_DIM)
        m_out = msk_g[:, r0 : r0 + target_rows, c0 : c0 + target_cols, :].reshape(B, -1, PAD0_OUTPUT_DIM)
        return d_out.contiguous(), t_out.contiguous(), m_out.contiguous()

    # Expand to 7x6 by tiling real cells from rolled batch neighbors (zero synthetic artifacts!)
    perm = torch.roll(torch.arange(B, device=dual.device), shifts=1)
    extra_row_img = dual[perm, :, :cell_px, :]  # [B, 6, 64, 6*64]
    d_6x6 = torch.cat([dual, extra_row_img], dim=2)  # [B, 6, 6*64, 6*64]
    extra_col_img = d_6x6[perm, :, :, :cell_px]  # [B, 6, 6*64, 64]
    d_out = torch.cat([d_6x6, extra_col_img], dim=3)  # [B, 6, 6*64, 7*64]

    t_6x6 = torch.cat([tgt_g, tgt_g[perm, :1, :, :]], dim=1)
    t_out = torch.cat([t_6x6, t_6x6[perm, :, :1, :]], dim=2).reshape(B, -1, PAD0_OUTPUT_DIM)
    m_6x6 = torch.cat([msk_g, msk_g[perm, :1, :, :]], dim=1)
    m_out = torch.cat([m_6x6, m_6x6[perm, :, :1, :]], dim=2).reshape(B, -1, PAD0_OUTPUT_DIM)
    return d_out.contiguous(), t_out.contiguous(), m_out.contiguous()


def compute_pad0_losses(
    logits: dict[str, torch.Tensor],
    tgt: torch.Tensor,
    msk: torch.Tensor,
    elem_weights: torch.Tensor,
    flag_pos_weights: torch.Tensor,
) -> tuple[torch.Tensor, dict[str, float]]:
    # 1. is_board BCE [B, N, 1]
    t_ib = tgt[..., PAD0_SLICE_IS_BOARD[0] : PAD0_SLICE_IS_BOARD[1]]
    m_ib = msk[..., PAD0_SLICE_IS_BOARD[0] : PAD0_SLICE_IS_BOARD[1]]
    l_ib_raw = F.binary_cross_entropy_with_logits(logits["is_board"], t_ib, reduction="none")
    l_ib = (l_ib_raw * m_ib).sum() / m_ib.sum().clamp_min(1.0)

    # 2. element CE [B, N, 12] (only on valid board cells where m_elem > 0.5)
    t_el = tgt[..., PAD0_SLICE_ELEMENT[0] : PAD0_SLICE_ELEMENT[1]]
    m_el = msk[..., PAD0_SLICE_ELEMENT[0]]  # [B, N]
    el_cls = t_el.argmax(dim=-1)  # [B, N]
    l_el_raw = F.cross_entropy(
        logits["element"].reshape(-1, PAD0_NUM_ELEMENTS),
        el_cls.reshape(-1),
        weight=elem_weights,
        reduction="none",
        label_smoothing=0.02,
    ).reshape_as(m_el)
    l_el = (l_el_raw * m_el).sum() / m_el.sum().clamp_min(1.0)

    # 3. flags multi-label BCE [B, N, 8] with focal weighting for crisp near-zero FP
    t_fl = tgt[..., PAD0_SLICE_FLAGS[0] : PAD0_SLICE_FLAGS[1]]
    m_fl = msk[..., PAD0_SLICE_FLAGS[0] : PAD0_SLICE_FLAGS[1]]
    bce_fl = F.binary_cross_entropy_with_logits(
        logits["flags"], t_fl, pos_weight=flag_pos_weights, reduction="none"
    )
    probs_fl = torch.sigmoid(logits["flags"])
    pt = torch.where(t_fl > 0.5, probs_fl, 1.0 - probs_fl)
    focal = (1.0 - pt).pow(1.5)
    l_fl = (bce_fl * focal * m_fl).sum() / m_fl.sum().clamp_min(1.0)

    total = 0.8 * l_ib + 2.2 * l_el + 1.8 * l_fl
    return total, {
        "total": float(total.detach().item()),
        "is_board": float(l_ib.detach().item()),
        "element": float(l_el.detach().item()),
        "flags": float(l_fl.detach().item()),
    }


@torch.no_grad()
def evaluate_pad0_split(
    model: Pad0BoardNetV1,
    loader: DataLoader,
    device: torch.device,
) -> tuple[dict[str, Any], np.ndarray, np.ndarray, np.ndarray]:
    model.eval()
    all_probs = []
    all_tgts = []
    all_msks = []

    for dual, tgt, msk, _ in loader:
        dual = dual.to(device, non_blocking=True)
        probs = model(dual).cpu().numpy()  # [B, N, 21]
        all_probs.append(probs.reshape(-1, PAD0_OUTPUT_DIM))
        all_tgts.append(tgt.numpy().reshape(-1, PAD0_OUTPUT_DIM))
        all_msks.append(msk.numpy().reshape(-1, PAD0_OUTPUT_DIM))

    P = np.concatenate(all_probs, axis=0)
    T = np.concatenate(all_tgts, axis=0)
    M = np.concatenate(all_msks, axis=0)

    # is_board accuracy
    ib_m = M[:, 0] > 0.5
    ib_acc = float(((P[ib_m, 0] >= 0.5) == (T[ib_m, 0] > 0.5)).mean()) if ib_m.any() else 0.0

    # element accuracy overall & per-class
    el_m = M[:, PAD0_SLICE_ELEMENT[0]] > 0.5
    el_pred = P[el_m, PAD0_SLICE_ELEMENT[0] : PAD0_SLICE_ELEMENT[1]].argmax(axis=-1)
    el_true = T[el_m, PAD0_SLICE_ELEMENT[0] : PAD0_SLICE_ELEMENT[1]].argmax(axis=-1)
    el_acc = float((el_pred == el_true).mean()) if el_m.any() else 0.0

    basic6_m = el_true < 6
    basic6_acc = float((el_pred[basic6_m] == el_true[basic6_m]).mean()) if basic6_m.any() else 0.0

    per_elem: dict[str, dict[str, Any]] = {}
    for k, name in enumerate(PAD0_ELEMENT_NAMES):
        pos = el_true == k
        n_pos = int(pos.sum())
        if n_pos > 0:
            rec = float((el_pred[pos] == k).mean())
            pred_k = el_pred == k
            prec = float((el_true[pred_k] == k).mean()) if pred_k.any() else 0.0
            per_elem[name] = {"n": n_pos, "recall": round(rec, 4), "precision": round(prec, 4)}

    # flag F1 @ 0.5
    flag_f1s = []
    per_flag: dict[str, dict[str, Any]] = {}
    for fi, fname in enumerate(PAD0_FLAG_NAMES):
        col = PAD0_SLICE_FLAGS[0] + fi
        fm = M[:, col] > 0.5
        if not fm.any():
            continue
        yt = T[fm, col] > 0.5
        yp = P[fm, col] >= 0.5
        tp = int((yt & yp).sum())
        fp = int((~yt & yp).sum())
        fn = int((yt & ~yp).sum())
        prec = tp / max(1, tp + fp)
        rec = tp / max(1, tp + fn)
        f1 = 2 * prec * rec / max(1e-8, prec + rec)
        per_flag[fname] = {"pos": int(yt.sum()), "tp": tp, "fp": fp, "fn": fn, "f1": round(f1, 4)}
        if yt.sum() > 0:
            flag_f1s.append(f1)

    metrics = {
        "is_board_acc": round(ib_acc, 4),
        "element_acc": round(el_acc, 4),
        "basic6_acc": round(basic6_acc, 4),
        "flag_macro_f1": round(float(np.mean(flag_f1s)) if flag_f1s else 0.0, 4),
        "per_element": per_elem,
        "per_flag": per_flag,
    }
    return metrics, P, T, M


def calibrate_pad0_thresholds(P: np.ndarray, T: np.ndarray, M: np.ndarray) -> dict[str, Any]:
    """
    Scans `[0.50..0.97]` on independent val split to pick conservative near-zero-FP thresholds
    for each P&D 0 flag head. Flags with insufficient val positives default to safe `0.92`.
    """
    flag_thresholds: dict[str, float] = {}
    flag_audit: dict[str, dict[str, Any]] = {}

    for fi, fname in enumerate(PAD0_FLAG_NAMES):
        col = PAD0_SLICE_FLAGS[0] + fi
        fm = M[:, col] > 0.5
        yt = T[fm, col] > 0.5
        probs = P[fm, col]
        n_pos = int(yt.sum())
        n_neg = int((~yt).sum())

        best_th = 0.92
        best_f1 = -1.0
        best_stats = {"pos": n_pos, "neg": n_neg, "tp": 0, "fp": 0, "precision": 0.0, "recall": 0.0, "f1": 0.0}

        if n_pos >= 5:
            # Production safety floor (>= 0.72) prevents spurious badge hallucinations on flashy battle effects
            for th in np.linspace(0.72, 0.96, 25):
                yp = probs >= th
                tp = int((yt & yp).sum())
                fp = int((~yt & yp).sum())
                fn = int((yt & ~yp).sum())
                prec = tp / max(1, tp + fp)
                rec = tp / max(1, tp + fn)
                fp_rate = fp / max(1, n_neg)
                # Strict near-zero FP constraint (precision >= 0.94 and fp_rate <= 0.0025)
                if prec >= 0.94 and fp_rate <= 0.0025 and tp >= 3:
                    f1 = 2 * prec * rec / max(1e-8, prec + rec)
                    if f1 > best_f1:
                        best_f1 = f1
                        best_th = float(round(th, 2))
                        best_stats = {
                            "pos": n_pos,
                            "neg": n_neg,
                            "tp": tp,
                            "fp": fp,
                            "precision": round(prec, 4),
                            "recall": round(rec, 4),
                            "f1": round(f1, 4),
                        }
        flag_thresholds[fname] = best_th
        flag_audit[fname] = best_stats

    return {
        "schema_version": 1,
        "model_name": "Pad0BoardNetV1",
        "is_board_threshold": 0.50,
        "flag_thresholds": flag_thresholds,
        "flag_audit": flag_audit,
    }


def train_and_export_pad0(
    data_dir: Path = REPO_ROOT / "ml" / "datasets" / "verified_v4",
    run_dir: Path = REPO_ROOT / "ml" / "runs" / "pad0_board_v1",
    onnx_out: Path = REPO_ROOT / "android" / "app" / "src" / "main" / "assets" / "models" / "pad0_board_v1.onnx",
    meta_out: Path = REPO_ROOT / "android" / "app" / "src" / "main" / "assets" / "models" / "pad0_board_meta.json",
    epochs: int = 36,
    batch_size: int = 24,
    lr: float = 1.2e-3,
    max_supplement_share: float = DEFAULT_MAX_SUPPLEMENT_SHARE,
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
        data_dir, game="pad0", required_kind="BOARD_PAIR", allow_unverified=allow_unverified
    )
    run_dir.mkdir(parents=True, exist_ok=True)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    use_amp = device.type == "cuda"
    amp_dtype = torch.bfloat16 if (use_amp and torch.cuda.is_bf16_supported()) else torch.float16
    if use_amp:
        torch.backends.cudnn.benchmark = True

    tr_npz = data_dir / "pad0_6x5_verified_v1_train.npz"
    if not tr_npz.is_file():
        tr_npz = data_dir / "boards_6x5_train.npz"
    va_npz = data_dir / "pad0_6x5_verified_v1_val.npz"
    if not va_npz.is_file():
        va_npz = data_dir / "boards_6x5_val.npz"

    tr_ds = Pad0DualBoardDataset(
        tr_npz,
        augment=True,
        seed=101,
        supplements_data_dir=data_dir,
        max_supplement_share=max_supplement_share,
    )
    va_ds = Pad0DualBoardDataset(va_npz, augment=False, seed=202)
    real_va_path = data_dir / "boards_6x5_val_real.npz"
    real_va_ds = Pad0DualBoardDataset(real_va_path, augment=False, seed=303) if real_va_path.is_file() else None

    # Compute class weights from train split
    tr_y = tr_ds.targets.reshape(-1, PAD0_OUTPUT_DIM)
    tr_m = tr_ds.masks.reshape(-1, PAD0_OUTPUT_DIM)

    el_valid = tr_m[:, PAD0_SLICE_ELEMENT[0]] > 0.5
    el_cls = tr_y[el_valid, PAD0_SLICE_ELEMENT[0] : PAD0_SLICE_ELEMENT[1]].argmax(axis=-1)
    el_cnt = np.bincount(el_cls, minlength=PAD0_NUM_ELEMENTS).astype(np.float32)
    el_w = np.clip((el_cnt.sum() / (PAD0_NUM_ELEMENTS * np.maximum(1.0, el_cnt))) ** 0.35, 0.70, 3.2)
    el_w[11] = 0.8  # UNKNOWN
    el_w_t = torch.tensor(el_w, dtype=torch.float32, device=device)

    fl_pw = []
    for fi in range(PAD0_NUM_FLAGS):
        col = PAD0_SLICE_FLAGS[0] + fi
        pos = float(((tr_y[:, col] > 0.5) & (tr_m[:, col] > 0.5)).sum())
        neg = float(((tr_y[:, col] < 0.5) & (tr_m[:, col] > 0.5)).sum())
        fl_pw.append(float(np.clip((neg / max(1.0, pos)) ** 0.38, 1.2, 5.5)))
    fl_pw_t = torch.tensor(fl_pw, dtype=torch.float32, device=device)

    sampler = WeightedRandomSampler(tr_ds.weights.tolist(), num_samples=len(tr_ds), replacement=True)
    tr_loader = DataLoader(tr_ds, batch_size=batch_size, sampler=sampler, num_workers=0, drop_last=False)
    va_loader = DataLoader(va_ds, batch_size=32, shuffle=False, num_workers=0, drop_last=False)
    real_va_loader = DataLoader(real_va_ds, batch_size=32, shuffle=False, num_workers=0) if real_va_ds else None

    best_ckpt = run_dir / "pad0_board_v1_best.pt"
    model = Pad0BoardNetV1().to(device)
    lora_session = maybe_init_lora_session(
        model=model,
        model_key="pad0_board_v1",
        lora_name=lora_name,
        base_ckpt=base_ckpt,
        lora_rank=lora_rank,
        lora_alpha=lora_alpha,
        lora_dropout=lora_dropout,
        lora_resume=lora_resume,
        lora_out=lora_out,
        fallback_ckpt=best_ckpt,
    )
    model = model.to(device)
    ema_model = copy.deepcopy(model).eval()
    n_params = sum(p.numel() for p in model.parameters())
    tlog = UnifiedTrainLogger(game="pad0", model_key="pad0_board_v1", run_dir=run_dir)
    tlog.run_start(
        device=str(device),
        amp=str(amp_dtype).replace("torch.", ""),
        param_count=n_params,
        mode="lora" if lora_session else "full",
        lora_name=lora_session.lora_name if lora_session else "",
        extra={"epochs": epochs, "batch_size": batch_size, "lr": lr},
    )
    tlog.data(
        train_boards=len(tr_ds),
        val_boards=len(va_ds),
        real_val_boards=len(real_va_ds) if real_va_ds else 0,
        supp_packs=len(tr_ds.supplement_audit.get("packs_loaded", [])),
        supp_share=f"{tr_ds.supplement_audit.get('effective_share', 0.0)*100:.2f}%",
    )

    opt_params = lora_parameters(model) if lora_session else list(model.parameters())
    optimizer = torch.optim.AdamW(opt_params, lr=lr, weight_decay=2e-4)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=max(1, epochs), eta_min=lr * 0.02)
    tlog.phase_start("main", epochs=epochs, batches_per_ep=len(tr_loader))

    best_score = -1.0
    best_epoch_saved = 0
    history: list[dict[str, Any]] = []

    for ep in range(1, epochs + 1):
        t0 = time.time()
        tr_ds.set_epoch(ep)
        if lora_session:
            set_lora_train_mode(model, freeze_bn_stats=True)
        else:
            model.train()
        grid_rng = random.Random(7000 + ep * 97)
        loss_sum = 0.0
        steps = 0

        total_steps = len(tr_loader)
        for step_idx, (dual, tgt, msk, _) in enumerate(tr_loader, start=1):
            dual = dual.to(device, non_blocking=True)
            tgt = tgt.to(device, non_blocking=True)
            msk = msk.to(device, non_blocking=True)

            # Multi-grid dynamic training: 70% 6x5, 15% 5x4, 15% 7x6!
            p_grid = grid_rng.random()
            if p_grid < 0.15:
                dual, tgt, msk = make_dynamic_grid_batch(dual, tgt, msk, 4, 5, rng=grid_rng)
            elif p_grid < 0.30 and dual.shape[0] >= 2:
                dual, tgt, msk = make_dynamic_grid_batch(dual, tgt, msk, 6, 7, rng=grid_rng)

            optimizer.zero_grad(set_to_none=True)
            with torch.amp.autocast(device_type=device.type, dtype=amp_dtype, enabled=use_amp):
                logits = model.forward_logits(dual)
                loss, _ = compute_pad0_losses(logits, tgt, msk, el_w_t, fl_pw_t)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 2.0)
            optimizer.step()

            # EMA update
            ema_decay = 0.985 if ep > 4 else 0.92
            with torch.no_grad():
                for ep_p, p in zip(ema_model.parameters(), model.parameters()):
                    ep_p.data.mul_(ema_decay).add_(p.data, alpha=1.0 - ema_decay)
                for eb, b in zip(ema_model.buffers(), model.buffers()):
                    eb.data.copy_(b.data)

            loss_sum += float(loss.detach().item())
            steps += 1
            if step_idx % 40 == 0 or step_idx == total_steps:
                tlog.step(
                    phase="main",
                    epoch=ep,
                    total_epochs=epochs,
                    step=step_idx,
                    total_steps=total_steps,
                    elapsed_sec=time.time() - t0,
                    lr=optimizer.param_groups[0]["lr"],
                    metrics={"loss": round(loss_sum / max(1, steps), 4)},
                )

        scheduler.step()
        val_m, _, _, _ = evaluate_pad0_split(ema_model, va_loader, device)
        real_str = ""
        real_bonus = 0.0
        if real_va_loader is not None:
            rm, _, _, _ = evaluate_pad0_split(ema_model, real_va_loader, device)
            real_str = f" | real_basic6={rm['basic6_acc']:.4f} real_el={rm['element_acc']:.4f}"
            real_bonus = rm["basic6_acc"] * 0.40

        score = val_m["element_acc"] * 0.45 + val_m["flag_macro_f1"] * 0.35 + val_m["is_board_acc"] * 0.20 + real_bonus
        dt = time.time() - t0
        history.append({"epoch": ep, "train_loss": round(loss_sum / max(1, steps), 4), "val": val_m, "score": round(score, 4)})

        is_best = False
        saved_p: Path | str = best_ckpt
        if score > best_score:
            best_score = score
            best_epoch_saved = ep
            is_best = True
            if lora_session:
                saved_p = lora_session.save_best(ema_model, epoch=ep, metrics=val_m)
            else:
                torch.save({"model_state": ema_model.state_dict(), "epoch": ep, "val": val_m}, best_ckpt)

        ep_metrics = {
            "loss": round(loss_sum / max(1, steps), 4),
            "is_board": val_m["is_board_acc"],
            "elem": val_m["element_acc"],
            "basic6": val_m["basic6_acc"],
            "flag_f1": val_m["flag_macro_f1"],
        }
        if real_va_loader is not None:
            ep_metrics["real_basic6"] = rm["basic6_acc"]
            ep_metrics["real_elem"] = rm["element_acc"]
        tlog.epoch(
            phase="main",
            epoch=ep,
            total_epochs=epochs,
            metrics=ep_metrics,
            score=score,
            is_best=is_best,
            ep_sec=dt,
            lr=optimizer.param_groups[0]["lr"],
        )
        if is_best:
            tlog.best_saved(epoch=ep, score=score, path=saved_p)

    # Load best EMA checkpoint (or merge trained LoRA onto frozen base), calibrate thresholds, export ONNX, and verify!
    lora_merge_summary: dict[str, Any] | None = None
    if lora_session:
        ema_model, lora_merge_summary = lora_session.build_merged_export_model(Pad0BoardNetV1, device=device)
        best_ep_num = best_epoch_saved
    else:
        best_st = torch.load(best_ckpt, map_location=device, weights_only=True)
        ema_model.load_state_dict(best_st["model_state"])
        best_ep_num = int(best_st["epoch"])
    final_val, P_val, T_val, M_val = evaluate_pad0_split(ema_model, va_loader, device)
    meta = calibrate_pad0_thresholds(P_val, T_val, M_val)
    meta["trained_epochs"] = epochs
    meta["best_epoch"] = best_ep_num
    meta["val_metrics"] = final_val
    if lora_merge_summary is not None:
        meta["lora_merge"] = lora_merge_summary

    if real_va_loader is not None:
        final_real, _, _, _ = evaluate_pad0_split(ema_model, real_va_loader, device)
        meta["real_val_metrics"] = final_real

    candidate_onnx = run_dir / "candidate_pad0_board_v1.onnx"
    onnx_diff = export_pad0_board_to_onnx(ema_model, candidate_onnx)
    onnx_mb = candidate_onnx.stat().st_size / (1024 * 1024)
    meta["onnx_size_mb"] = round(onnx_mb, 2)
    meta["onnx_max_abs_diff"] = float(onnx_diff)
    meta["supplement_audit"] = tr_ds.supplement_audit

    (run_dir / "eval_report.json").write_text(
        json.dumps({"meta": meta, "history": history}, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    tlog.export(onnx_mb=round(onnx_mb, 2), parity=float(f"{onnx_diff:.2e}"), path=candidate_onnx)
    gate_rep = evaluate_and_promote_candidate(
        model_key="pad0_board_v1",
        candidate_onnx=candidate_onnx,
        candidate_meta=meta,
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
    tlog.run_end(status="OK", best_epoch=best_ep_num, extra={"onnx_mb": round(onnx_mb, 2)})
    return meta


def main() -> None:
    parser = argparse.ArgumentParser(description="Train and export Pad0BoardNetV1 ONNX")
    parser.add_argument("--data-dir", type=Path, default=REPO_ROOT / "ml" / "datasets" / "verified_v4")
    parser.add_argument("--run-dir", type=Path, default=REPO_ROOT / "ml" / "runs" / "pad0_board_v1")
    parser.add_argument("--epochs", type=int, default=36)
    parser.add_argument("--batch-size", type=int, default=24)
    parser.add_argument("--lr", type=float, default=1.2e-3)
    parser.add_argument("--max-supplement-share", type=float, default=DEFAULT_MAX_SUPPLEMENT_SHARE)
    parser.add_argument("--force-promote", action="store_true")
    parser.add_argument("--skip-gate", action="store_true")
    add_verified_gate_cli_args(parser)
    add_lora_cli_args(parser)
    args = parser.parse_args()
    train_and_export_pad0(
        data_dir=args.data_dir,
        run_dir=args.run_dir,
        epochs=args.epochs,
        batch_size=args.batch_size,
        lr=args.lr,
        max_supplement_share=args.max_supplement_share,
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


if __name__ == "__main__":
    main()
