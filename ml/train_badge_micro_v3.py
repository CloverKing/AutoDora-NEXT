"""
Train & Export `#2 BadgeMicroNet-XL` (~5.39M FP32) on RTX 4050 GPU with Detailed Logs
====================================================================================
Trains `BadgeMicroNetXL` (`[B, 3, 64, 64]` native single-cell high-res input) on:
  1. `ml/datasets/phase4_v3/badge_micro_{train,val}.npz` (`5,858` train / `1,469` val)
  2. Real verified `64x64` full-cell crops sampled directly from `boards_6x5_{train,val}.npz`
     and `boards_6x8_{train,val}.npz` (strictly `train` -> `train`, `val` -> `val`, zero leakage!)
     covering all 8 Races, 6-color `BLACK_WHITE` monochrome cells, `QUESTION`, and `TRAFFIC_LIGHT`.

Prints detailed per-epoch loss breakdowns and per-head / per-race validation metrics,
and exports pure-FP32 `android/app/src/main/assets/models/badge_micro_v3.onnx` + `badge_micro_meta.json`.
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

from ml.badge_micro_arch import (  # noqa: E402
    MICRO_MARK_NAMES,
    MICRO_PATCH_SIZE,
    NUM_MICRO_MARKS,
    NUM_MICRO_RACES,
    BadgeMicroNetXL,
)
from ml.export_onnx import export_badge_micro_v3_to_onnx  # noqa: E402
from ml.lora import (  # noqa: E402
    add_lora_cli_args,
    lora_parameters,
    maybe_init_lora_session,
    set_lora_train_mode,
)
from ml.regression_gate import evaluate_and_promote_candidate  # noqa: E402
from ml.supplement_loader import (  # noqa: E402
    DEFAULT_MAX_SUPPLEMENT_SHARE,
    load_cumulative_badge_micro_supplements,
)
from ml.train_logger import UnifiedTrainLogger  # noqa: E402
from ml.schema import (  # noqa: E402
    HAZARD_TO_IDX,
    RACE_NAMES,
    SLICE_ELEMENT,
    SLICE_HAZARDS,
    SLICE_IS_RUNE,
    SLICE_RACE,
    SLICE_TILE_OVERLAY,
    TILE_OVERLAY_TO_IDX,
)
from ml.tools.v3_annotator.schema_v3 import TRAFFIC_SUBMODES  # noqa: E402


def _extract_board_cell_micro_samples(
    npz_path: Path, rows: int, cols: int = 6, max_none_cells: int = 1800, seed: int = 101
) -> dict[str, np.ndarray]:
    empty = {
        "images": np.zeros((0, 64, 64, 3), dtype=np.uint8),
        "race_idx": np.zeros((0,), dtype=np.int64),
        "mark_idx": np.zeros((0,), dtype=np.int64),
        "traffic_idx": np.zeros((0,), dtype=np.int64),
        "mono_elem_idx": np.zeros((0,), dtype=np.int64),
        "is_question": np.zeros((0,), dtype=np.float32),
        "is_blessed": np.zeros((0,), dtype=np.float32),
        "is_music": np.zeros((0,), dtype=np.float32),
    }
    if not npz_path.is_file():
        return empty

    rng = random.Random(seed)
    bw_i = SLICE_HAZARDS[0] + HAZARD_TO_IDX["BLACK_WHITE"]
    q_i = SLICE_HAZARDS[0] + HAZARD_TO_IDX["QUESTION"]
    tr_i = SLICE_TILE_OVERLAY[0] + TILE_OVERLAY_TO_IDX["TRAFFIC_LIGHT_MARKER"]

    imgs, races, marks, trafs, monos, qs, bls, mus = [], [], [], [], [], [], [], []
    none_kept = 0

    with np.load(npz_path, allow_pickle=False) as d:
        fa = d["frame_a"]
        tg = d["targets"]
        mk = d["masks"]
        for b_i in range(len(fa)):
            board_rgb = fa[b_i]
            for ci in range(rows * cols):
                if mk[b_i, ci, SLICE_IS_RUNE[0]] < 0.5 or tg[b_i, ci, SLICE_IS_RUNE[0]] < 0.5:
                    continue
                r_known = mk[b_i, ci, SLICE_RACE[0]] > 0.5
                e_known = mk[b_i, ci, SLICE_ELEMENT[0]] > 0.5
                h_bw_known = mk[b_i, ci, bw_i] > 0.5
                h_q_known = mk[b_i, ci, q_i] > 0.5
                o_tr_known = mk[b_i, ci, tr_i] > 0.5
                if not r_known:
                    continue

                r_cls = int(tg[b_i, ci, SLICE_RACE[0] : SLICE_RACE[1]].argmax())
                e_cls = int(tg[b_i, ci, SLICE_ELEMENT[0] : SLICE_ELEMENT[1]].argmax())
                is_bw = h_bw_known and (tg[b_i, ci, bw_i] > 0.5)
                is_q = 1.0 if (h_q_known and tg[b_i, ci, q_i] > 0.5) else 0.0
                is_tr = 1 if (o_tr_known and tg[b_i, ci, tr_i] > 0.5) else 0
                mono_el = e_cls if (is_bw and e_known and e_cls < 6) else -1

                interesting = (r_cls > 0) or (mono_el >= 0) or (is_q > 0.5) or (is_tr > 0)
                if not interesting:
                    if none_kept >= max_none_cells or rng.random() > 0.16:
                        continue
                    none_kept += 1

                rr, cc = divmod(ci, cols)
                patch = board_rgb[rr * 64 : (rr + 1) * 64, cc * 64 : (cc + 1) * 64].copy()
                imgs.append(patch)
                races.append(r_cls)
                marks.append(0)
                trafs.append(is_tr)
                monos.append(mono_el)
                qs.append(is_q)
                bls.append(0.0)
                mus.append(0.0)

    if not imgs:
        return empty
    return {
        "images": np.stack(imgs, axis=0),
        "race_idx": np.asarray(races, dtype=np.int64),
        "mark_idx": np.asarray(marks, dtype=np.int64),
        "traffic_idx": np.asarray(trafs, dtype=np.int64),
        "mono_elem_idx": np.asarray(monos, dtype=np.int64),
        "is_question": np.asarray(qs, dtype=np.float32),
        "is_blessed": np.asarray(bls, dtype=np.float32),
        "is_music": np.asarray(mus, dtype=np.float32),
    }


class BadgeMicroDataset(Dataset):
    def __init__(self, arrays: dict[str, np.ndarray], augment: bool = False, seed: int = 42) -> None:
        self.imgs = arrays["images"]
        self.race = arrays["race_idx"]
        self.mark = arrays["mark_idx"]
        self.traf = arrays["traffic_idx"]
        self.mono = arrays["mono_elem_idx"]
        self.aux = np.stack(
            [arrays["is_question"], arrays["is_blessed"], arrays["is_music"]], axis=-1
        ).astype(np.float32)
        self.augment = augment
        self.base_seed = seed
        self.epoch = 0

    def set_epoch(self, ep: int) -> None:
        self.epoch = ep

    def __len__(self) -> int:
        return len(self.imgs)

    def __getitem__(self, idx: int):
        arr = self.imgs[idx]
        if self.augment:
            rng = random.Random((self.base_seed + self.epoch * 99991 + idx) & 0x7FFFFFFF)
            arr = arr.copy()
            # On clean NONE orbs, inject vertical/horizontal laser glare (p=0.22) so laser beams NEVER trigger false Race/Traffic!
            if (
                int(self.race[idx]) == 0
                and int(self.mark[idx]) == 0
                and int(self.traf[idx]) == 0
                and int(self.mono[idx]) < 0
                and rng.random() < 0.22
            ):
                palettes = (
                    (92.0, 255.0, 64.0),
                    (255.0, 68.0, 56.0),
                    (64.0, 236.0, 255.0),
                    (255.0, 228.0, 64.0),
                    (208.0, 82.0, 255.0),
                )
                halo = np.array(palettes[rng.randrange(len(palettes))], dtype=np.float32)
                core = np.array([255.0, 255.0, 248.0], dtype=np.float32)
                af = arr.astype(np.float32)
                coord = np.arange(64, dtype=np.float32)
                dist = np.abs(coord - (31.5 + rng.uniform(-2.0, 2.0))) / 32.0
                if rng.random() < 0.75:
                    wc = np.exp(-((dist / 0.165) ** 2.4))[None, :, None]
                    wh = (0.74 * np.exp(-((dist / 0.46) ** 2.0)))[None, :, None]
                else:
                    wc = np.exp(-((dist / 0.165) ** 2.4))[:, None, None]
                    wh = (0.74 * np.exp(-((dist / 0.46) ** 2.0)))[:, None, None]
                af = np.clip(af + wh * halo, 0.0, 255.0)
                af = af * (1.0 - wc) + core * wc
                arr = np.clip(af, 0.0, 255.0).astype(np.uint8)
            # Slight sub-cell translation (+/- 2px) + brightness/contrast jitter
            dx = rng.randint(-2, 2)
            dy = rng.randint(-2, 2)
            if dx != 0 or dy != 0:
                padded = np.pad(arr, ((3, 3), (3, 3), (0, 0)), mode="edge")
                arr = padded[3 + dy : 67 + dy, 3 + dx : 67 + dx]
            if rng.random() < 0.65:
                gain = rng.uniform(0.68, 1.18)
                bias = rng.uniform(-8.0, 8.0)
                arr = np.clip(arr.astype(np.float32) * gain + bias, 0.0, 255.0).astype(np.uint8)
        else:
            arr = arr.copy()

        return (
            torch.from_numpy(arr),
            int(self.race[idx]),
            int(self.mark[idx]),
            int(self.traf[idx]),
            int(self.mono[idx]),
            torch.from_numpy(self.aux[idx]),
        )


def _merge_micro_dicts(a: dict[str, np.ndarray], b: dict[str, np.ndarray]) -> dict[str, np.ndarray]:
    if len(b["images"]) == 0:
        return a
    return {k: np.concatenate([a[k], b[k]], axis=0) for k in a}


def _binary_f1(probs: np.ndarray, targets: np.ndarray, th: float = 0.5) -> float:
    pred = probs >= th
    yt = targets >= 0.5
    tp = int(np.sum(pred & yt))
    fp = int(np.sum(pred & ~yt))
    fn = int(np.sum(~pred & yt))
    return (2.0 * tp) / max(1.0, 2.0 * tp + fp + fn)


def train_and_export_badge_micro(
    data_dir: Path = REPO_ROOT / "ml" / "datasets" / "phase4_v3",
    run_dir: Path = REPO_ROOT / "ml" / "runs" / "badge_micro_v3",
    onnx_out: Path = REPO_ROOT / "android" / "app" / "src" / "main" / "assets" / "models" / "badge_micro_v3.onnx",
    meta_out: Path = REPO_ROOT / "android" / "app" / "src" / "main" / "assets" / "models" / "badge_micro_meta.json",
    epochs: int = 26,
    batch_size: int = 128,
    lr: float = 1.6e-3,
    stage2_finetune: bool = False,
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

    tr_base = dict(np.load(data_dir / "badge_micro_train.npz", allow_pickle=False))
    va_base = dict(np.load(data_dir / "badge_micro_val.npz", allow_pickle=False))

    tr_b65 = _extract_board_cell_micro_samples(data_dir / "boards_6x5_train.npz", rows=5, max_none_cells=4500, seed=11)
    tr_b68 = _extract_board_cell_micro_samples(data_dir / "boards_6x8_train.npz", rows=8, max_none_cells=800, seed=12)
    va_b65 = _extract_board_cell_micro_samples(data_dir / "boards_6x5_val.npz", rows=5, max_none_cells=1800, seed=21)
    va_b68 = _extract_board_cell_micro_samples(data_dir / "boards_6x8_val.npz", rows=8, max_none_cells=350, seed=22)

    tr_all = _merge_micro_dicts(_merge_micro_dicts(tr_base, tr_b65), tr_b68)
    va_all = _merge_micro_dicts(_merge_micro_dicts(va_base, va_b65), va_b68)

    base_tr_count = len(tr_all["images"])
    supp_tr_bundle, supp_tr_audit = load_cumulative_badge_micro_supplements(
        data_dir=data_dir,
        split="train",
        base_count=base_tr_count,
        max_share=max_supplement_share,
    )
    supp_va_bundle, supp_va_audit = load_cumulative_badge_micro_supplements(
        data_dir=data_dir,
        split="val",
        base_count=len(va_all["images"]),
        max_share=max_supplement_share,
    )
    sample_weights = np.ones((base_tr_count,), dtype=np.float32)
    if supp_tr_bundle is not None:
        sw = supp_tr_bundle.pop("sample_weights")
        tr_all = _merge_micro_dicts(tr_all, supp_tr_bundle)
        sample_weights = np.concatenate([sample_weights, sw], axis=0)
    if supp_va_bundle is not None:
        supp_va_bundle.pop("sample_weights", None)
        va_all = _merge_micro_dicts(va_all, supp_va_bundle)

    # Gentle inverse-frequency class weights for 8 Races & 7 Corner Marks (`NONE` kept >= 0.75 for zero normal-orb FP!)
    race_counts = np.bincount(tr_all["race_idx"], minlength=NUM_MICRO_RACES).astype(np.float32)
    race_w = np.clip((race_counts.sum() / (NUM_MICRO_RACES * np.maximum(1.0, race_counts))) ** 0.42, 0.65, 3.6)
    race_w[0] = max(float(race_w[0]), 0.78)
    race_w_t = torch.tensor(race_w, dtype=torch.float32, device=device)

    mark_counts = np.bincount(tr_all["mark_idx"], minlength=NUM_MICRO_MARKS).astype(np.float32)
    mark_w = np.clip((mark_counts.sum() / (NUM_MICRO_MARKS * np.maximum(1.0, mark_counts))) ** 0.42, 0.65, 3.6)
    mark_w[0] = max(float(mark_w[0]), 0.78)
    mark_w_t = torch.tensor(mark_w, dtype=torch.float32, device=device)

    tr_ds = BadgeMicroDataset(tr_all, augment=True)
    va_ds = BadgeMicroDataset(va_all, augment=False)
    tr_sampler = WeightedRandomSampler(sample_weights.tolist(), num_samples=len(tr_ds), replacement=True)
    tr_loader = DataLoader(tr_ds, batch_size=batch_size, sampler=tr_sampler, num_workers=0, drop_last=False)
    va_loader = DataLoader(va_ds, batch_size=256, shuffle=False, num_workers=0, drop_last=False)

    model = BadgeMicroNetXL().to(device)
    best_ckpt = run_dir / "badge_micro_v3_best.pt"
    lora_session = maybe_init_lora_session(
        model=model,
        model_key="tos_badge_micro_v3",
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
    elif stage2_finetune and best_ckpt.is_file():
        prev_st = torch.load(best_ckpt, map_location=device, weights_only=True)
        model.load_state_dict(prev_st["model_state"])
        resumed_from = f"{best_ckpt.name}@ep{prev_st.get('epoch')}"
    ema_model = copy.deepcopy(model).eval()
    param_count = sum(p.numel() for p in model.parameters())

    tlog = UnifiedTrainLogger(game="tos", model_key="tos_badge_micro_v3", run_dir=run_dir)
    tlog.run_start(
        device=str(device),
        amp=str(amp_dtype).replace("torch.", ""),
        param_count=param_count,
        mode="lora" if lora_session else ("stage2" if stage2_finetune else "full"),
        lora_name=lora_session.lora_name if lora_session else "",
        extra={"epochs": epochs, "batch_size": batch_size, "lr": lr, "resume": resumed_from},
    )
    tlog.data(
        train_patches=len(tr_ds),
        val_patches=len(va_ds),
        supp_packs=len(supp_tr_audit.get("packs_loaded", [])),
        supp_share=f"{supp_tr_audit.get('effective_share', 0.0)*100:.2f}%",
    )

    opt_params = lora_parameters(model) if lora_session else list(model.parameters())
    optimizer = torch.optim.AdamW(opt_params, lr=lr, weight_decay=1.5e-4)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=max(1, epochs), eta_min=lr * 0.02)
    tlog.phase_start("main", epochs=epochs, batches_per_ep=len(tr_loader))

    best_score = -1.0
    best_epoch_saved = 0
    best_rec_saved: dict[str, Any] = {}
    history: list[dict[str, Any]] = []
    t_start = time.time()

    for ep in range(1, epochs + 1):
        ep_t0 = time.time()
        tr_ds.set_epoch(ep)
        if lora_session:
            set_lora_train_mode(model, freeze_bn_stats=True)
        else:
            model.train()

        sum_tot = torch.zeros((), device=device)
        sum_r = torch.zeros((), device=device)
        sum_m = torch.zeros((), device=device)
        sum_t = torch.zeros((), device=device)
        sum_mo = torch.zeros((), device=device)
        sum_ax = torch.zeros((), device=device)
        steps = 0

        total_steps = len(tr_loader)
        for st_i, (b_u8, b_race, b_mark, b_traf, b_mono, b_aux) in enumerate(tr_loader, start=1):
            bx = b_u8.to(device, non_blocking=True).permute(0, 3, 1, 2).float().mul_(1.0 / 255.0)
            b_race = b_race.to(device, dtype=torch.long, non_blocking=True)
            b_mark = b_mark.to(device, dtype=torch.long, non_blocking=True)
            b_traf = b_traf.to(device, dtype=torch.long, non_blocking=True)
            b_mono = b_mono.to(device, dtype=torch.long, non_blocking=True)
            b_aux = b_aux.to(device, dtype=torch.float32, non_blocking=True)

            optimizer.zero_grad(set_to_none=True)
            with torch.amp.autocast("cuda", dtype=amp_dtype, enabled=use_amp):
                r_log, m_log, t_log, mo_log, ax_log = model.forward_logits(bx)
                l_race = F.cross_entropy(r_log.float(), b_race, weight=race_w_t, label_smoothing=0.02)
                l_mark = F.cross_entropy(m_log.float(), b_mark, weight=mark_w_t, label_smoothing=0.01)
                l_traf = F.cross_entropy(t_log.float(), b_traf, label_smoothing=0.01)
                # `b_mono == -1` ignored cleanly via `ignore_index=-1`!
                has_mo = (b_mono >= 0).any()
                l_mono = (
                    F.cross_entropy(mo_log.float(), b_mono, ignore_index=-1, label_smoothing=0.02)
                    if has_mo
                    else r_log.float().sum() * 0.0
                )
                l_aux = F.binary_cross_entropy_with_logits(
                    ax_log.float(), b_aux, pos_weight=torch.tensor([3.0, 3.0, 3.0], device=device)
                )
                loss = 1.4 * l_race + 1.0 * l_mark + 0.8 * l_traf + 1.2 * l_mono + 0.9 * l_aux

            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), max_norm=3.0)
            optimizer.step()

            with torch.no_grad():
                decay = 0.992
                for p_ema, p_cur in zip(ema_model.parameters(), model.parameters()):
                    p_ema.data.mul_(decay).add_(p_cur.data, alpha=1.0 - decay)
                for b_ema, b_cur in zip(ema_model.buffers(), model.buffers()):
                    b_ema.data.copy_(b_cur.data)

            sum_tot += loss.detach()
            sum_r += l_race.detach()
            sum_m += l_mark.detach()
            sum_t += l_traf.detach()
            sum_mo += l_mono.detach()
            sum_ax += l_aux.detach()
            steps += 1
            if st_i % 60 == 0 or st_i == total_steps:
                tlog.step(
                    phase="main",
                    epoch=ep,
                    total_epochs=epochs,
                    step=st_i,
                    total_steps=total_steps,
                    elapsed_sec=time.time() - ep_t0,
                    lr=optimizer.param_groups[0]["lr"],
                    metrics={
                        "loss": round(float(sum_tot.item()) / max(1, steps), 4),
                        "loss_race": round(float(sum_r.item()) / max(1, steps), 4),
                        "loss_mono": round(float(sum_mo.item()) / max(1, steps), 4),
                    },
                )

        cur_lr = optimizer.param_groups[0]["lr"]
        scheduler.step()

        eval_net = ema_model if ep >= 5 else model
        eval_net.eval()
        pr_l, pm_l, pt_l, pmo_l, pax_l = [], [], [], [], []
        with torch.no_grad():
            for b_u8, _, _, _, _, _ in va_loader:
                xb = b_u8.to(device).permute(0, 3, 1, 2).float().mul_(1.0 / 255.0)
                with torch.amp.autocast("cuda", dtype=amp_dtype, enabled=use_amp):
                    rp, mp, tp, mop, axp = eval_net(xb)
                pr_l.append(rp.float().cpu().numpy())
                pm_l.append(mp.float().cpu().numpy())
                pt_l.append(tp.float().cpu().numpy())
                pmo_l.append(mop.float().cpu().numpy())
                pax_l.append(axp.float().cpu().numpy())

        pr = np.concatenate(pr_l, axis=0)
        pm = np.concatenate(pm_l, axis=0)
        pt = np.concatenate(pt_l, axis=0)
        pmo = np.concatenate(pmo_l, axis=0)
        pax = np.concatenate(pax_l, axis=0)

        r_pred = pr.argmax(axis=-1)
        r_true = va_all["race_idx"]
        race_acc = float((r_pred == r_true).mean())
        per_race_rec = {}
        for ri, rname in enumerate(RACE_NAMES):
            m_ri = r_true == ri
            per_race_rec[rname] = round(float((r_pred[m_ri] == ri).mean()), 4) if m_ri.any() else 1.0
        race_macro_rec = float(np.mean(list(per_race_rec.values())))

        m_pred = pm.argmax(axis=-1)
        m_true = va_all["mark_idx"]
        mark_acc = float((m_pred == m_true).mean())
        mark_recs = [
            float((m_pred[m_true == mi] == mi).mean())
            for mi in range(NUM_MICRO_MARKS)
            if (m_true == mi).any()
        ]
        mark_macro_rec = float(np.mean(mark_recs))

        t_pred = pt.argmax(axis=-1)
        traf_acc = float((t_pred == va_all["traffic_idx"]).mean())

        mo_mask = va_all["mono_elem_idx"] >= 0
        mono_acc = float((pmo[mo_mask].argmax(axis=-1) == va_all["mono_elem_idx"][mo_mask]).mean()) if mo_mask.any() else 1.0

        q_f1 = _binary_f1(pax[:, 0], va_all["is_question"])
        bl_f1 = _binary_f1(pax[:, 1], va_all["is_blessed"])
        mu_f1 = _binary_f1(pax[:, 2], va_all["is_music"])

        joint_score = 0.42 * race_macro_rec + 0.22 * mono_acc + 0.16 * mark_macro_rec + 0.10 * traf_acc + 0.10 * ((q_f1 + bl_f1 + mu_f1) / 3.0)
        ep_sec = round(time.time() - ep_t0, 1)

        rec = {
            "epoch": ep,
            "lr": round(cur_lr, 6),
            "loss_total": round(float(sum_tot.item()) / max(1, steps), 4),
            "loss_race": round(float(sum_r.item()) / max(1, steps), 4),
            "loss_mark": round(float(sum_m.item()) / max(1, steps), 4),
            "loss_traf": round(float(sum_t.item()) / max(1, steps), 4),
            "loss_mono": round(float(sum_mo.item()) / max(1, steps), 4),
            "loss_aux": round(float(sum_ax.item()) / max(1, steps), 4),
            "val_race_acc": round(race_acc, 4),
            "val_race_macro_recall": round(race_macro_rec, 4),
            "val_per_race_recall": per_race_rec,
            "val_mark_acc": round(mark_acc, 4),
            "val_mark_macro_recall": round(mark_macro_rec, 4),
            "val_traffic_acc": round(traf_acc, 4),
            "val_mono_elem_acc": round(mono_acc, 4),
            "val_question_f1": round(q_f1, 4),
            "val_blessed_f1": round(bl_f1, 4),
            "val_music_f1": round(mu_f1, 4),
            "ep_sec": ep_sec,
        }
        history.append(rec)

        is_best = False
        saved_p: Path | str = best_ckpt
        if joint_score > best_score:
            best_score = joint_score
            best_epoch_saved = ep
            best_rec_saved = rec
            is_best = True
            if lora_session:
                saved_p = lora_session.save_best(eval_net, epoch=ep, metrics=rec)
            else:
                torch.save({"model_state": eval_net.state_dict(), "epoch": ep, "metrics": rec}, best_ckpt)

        tlog.epoch(
            phase="main",
            epoch=ep,
            total_epochs=epochs,
            metrics={
                "loss": rec["loss_total"],
                "loss_race": rec["loss_race"],
                "loss_mark": rec["loss_mark"],
                "loss_mono": rec["loss_mono"],
                "loss_aux": rec["loss_aux"],
                "race_mac": round(race_macro_rec, 4),
                "mark_mac": round(mark_macro_rec, 4),
                "mono": round(mono_acc, 4),
                "traf": round(traf_acc, 4),
                "q_f1": round(q_f1, 4),
                "blessed_f1": round(bl_f1, 4),
                "music_f1": round(mu_f1, 4),
            },
            score=joint_score,
            is_best=is_best,
            ep_sec=ep_sec,
            lr=cur_lr,
        )
        if is_best:
            tlog.best_saved(epoch=ep, score=joint_score, path=saved_p)

    lora_merge_summary: dict[str, Any] | None = None
    if lora_session:
        export_net, lora_merge_summary = lora_session.build_merged_export_model(BadgeMicroNetXL, device="cpu")
        best_st = {"epoch": best_epoch_saved, "metrics": best_rec_saved}
    else:
        best_st = torch.load(best_ckpt, map_location="cpu", weights_only=True)
        export_net = BadgeMicroNetXL()
        export_net.load_state_dict(best_st["model_state"])
    candidate_onnx = run_dir / "candidate_badge_micro_v3.onnx"
    parity_diff = export_badge_micro_v3_to_onnx(export_net, candidate_onnx)
    onnx_mb = round(candidate_onnx.stat().st_size / (1024 * 1024), 2)

    so = ort.SessionOptions()
    so.intra_op_num_threads = 4
    so.enable_mem_pattern = False
    sess = ort.InferenceSession(str(candidate_onnx), sess_options=so, providers=["CPUExecutionProvider"])
    x_b4 = np.random.default_rng(0).random((4, 3, MICRO_PATCH_SIZE, MICRO_PATCH_SIZE), dtype=np.float32)
    for _ in range(3):
        sess.run(None, {"micro_patches": x_b4})
    t0 = time.perf_counter()
    for _ in range(25):
        sess.run(None, {"micro_patches": x_b4})
    ms_b4 = round((time.perf_counter() - t0) * 1000.0 / 25.0, 2)

    meta_payload = {
        "schema_version": 3,
        "arch": "BadgeMicroNetXL",
        "precision": "FP32",
        "patch_size": MICRO_PATCH_SIZE,
        "races": RACE_NAMES,
        "marks": MICRO_MARK_NAMES,
        "traffic_submodes": TRAFFIC_SUBMODES,
        "aux_fields": ["is_question", "is_blessed_shield", "is_music_orb"],
        "accept_race_prob": 0.72,
        "accept_mono_prob": 0.60,
        "best_epoch": best_st["epoch"],
        "metrics": best_st["metrics"],
        "supplement_audit": {"train": supp_tr_audit, "val": supp_va_audit},
        "cpu_ms_batch4_desktop_4t": ms_b4,
        "onnx_max_abs_diff": parity_diff,
        "onnx_size_mb": onnx_mb,
        "param_count": param_count,
    }
    if lora_merge_summary is not None:
        meta_payload["lora_merge"] = lora_merge_summary
    summary = {**meta_payload, "elapsed_sec": round(time.time() - t_start, 1), "history": history}
    (run_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    tlog.export(
        onnx_mb=onnx_mb,
        parity=float(f"{parity_diff:.2e}"),
        cpu_b4_ms=ms_b4,
        path=candidate_onnx,
    )

    gate_rep = evaluate_and_promote_candidate(
        model_key="tos_badge_micro_v3",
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
    return summary


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--epochs", type=int, default=26)
    ap.add_argument("--batch-size", type=int, default=128)
    ap.add_argument("--lr", type=float, default=1.6e-3)
    ap.add_argument("--stage2-finetune", action="store_true")
    ap.add_argument("--max-supplement-share", type=float, default=DEFAULT_MAX_SUPPLEMENT_SHARE)
    ap.add_argument("--force-promote", action="store_true")
    ap.add_argument("--skip-gate", action="store_true")
    add_lora_cli_args(ap)
    args = ap.parse_args()
    train_and_export_badge_micro(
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
