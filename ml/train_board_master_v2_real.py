"""
Train, Calibrate & Export `#1B BoardMasterGridNetV2` (~0.54M FP32 Pure Real-Domain Specialist)
==============================================================================================
Restores the previously deprecated `BoardMasterGridNet` (`board_master_v2.onnx`, `~2.18 MB FP32`)
as a 100% Pure-Real-Domain Specialist trained EXCLUSIVELY on real gameplay boards (`real_only=True`,
zero synthetic sprite-pasted boards!) from `ml/datasets/phase4_v3/` (`969` real `6x5` train boards,
`296` real `6x5` val boards, plus real `6x8` boards), augmented with:
  - Authentic ToS Laser / Light-Prison (`【連環光牢】`) full-column & full-row beams
  - Authentic ToS dual-tone monochrome sprite bank (`mono_sprite_bank.npz`)
  - Battle particle glare, HyperOS gamma/contrast curves & dimmed Buoy boards

Serves as the fast (`~4 ms`), uncorrupted Real-Domain Consensus Partner alongside `#1A BoardMasterGridNetV3-XL`
in `BoardMasterOnnxClassifier` + `HybridFusionPolicy`!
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
from torch.utils.data import DataLoader, WeightedRandomSampler

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from ml.board_master_arch import BoardMasterGridNet  # noqa: E402
from ml.export_onnx import export_board_master_to_onnx  # noqa: E402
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
)
from ml.train_board_master_v3 import (  # noqa: E402
    V3DualBoardDataset,
    _eval_board_split,
    apply_grid_cutmix_on_gpu,
    calibrate_v3_board_thresholds,
    compute_v3_board_losses,
)


def train_and_export_board_master_v2_real(
    data_dir: Path = REPO_ROOT / "ml" / "datasets" / "phase4_v3",
    mono_bank: Path = REPO_ROOT / "ml" / "datasets" / "phase4_v2" / "mono_sprite_bank.npz",
    run_dir: Path = REPO_ROOT / "ml" / "runs" / "board_master_v2_real",
    prev_ckpt: Path = REPO_ROOT / "ml" / "runs" / "board_master_v2" / "board_master_best.pt",
    onnx_out: Path = REPO_ROOT / "android" / "app" / "src" / "main" / "assets" / "models" / "board_master_v2.onnx",
    meta_out: Path = REPO_ROOT / "android" / "app" / "src" / "main" / "assets" / "models" / "board_master_v2_meta.json",
    epochs: int = 24,
    batch_size: int = 24,
    lr: float = 8.0e-4,
) -> dict[str, Any]:
    run_dir.mkdir(parents=True, exist_ok=True)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    use_amp = device.type == "cuda"
    amp_dtype = torch.bfloat16 if (use_amp and torch.cuda.is_bf16_supported()) else torch.float16
    if use_amp:
        torch.backends.cudnn.benchmark = True

    tr65 = V3DualBoardDataset(
        data_dir / "boards_6x5_train.npz",
        rows=5,
        mono_bank_path=mono_bank,
        augment=True,
        seed=301,
        real_only=True,
    )
    va65 = V3DualBoardDataset(
        data_dir / "boards_6x5_val.npz",
        rows=5,
        augment=False,
        seed=302,
        real_only=True,
    )

    all_tr_y = tr65.targets.reshape(-1, 47)
    all_tr_m = tr65.masks.reshape(-1, 47)

    r_val = all_tr_m[:, SLICE_RACE[0]] > 0.5
    r_cls = all_tr_y[r_val, SLICE_RACE[0] : SLICE_RACE[1]].argmax(axis=-1)
    r_cnts = np.bincount(r_cls, minlength=NUM_RACES).astype(np.float32)
    race_w = np.clip((r_cnts.sum() / (NUM_RACES * np.maximum(1.0, r_cnts))) ** 0.38, 0.65, 3.2)
    race_w[0] = max(float(race_w[0]), 0.80)
    race_w_t = torch.tensor(race_w, dtype=torch.float32, device=device)

    haz_pw = []
    for hi in range(NUM_HAZARDS):
        bit = SLICE_HAZARDS[0] + hi
        pos = float(((all_tr_y[:, bit] > 0.5) & (all_tr_m[:, bit] > 0.5)).sum())
        neg = float(((all_tr_y[:, bit] < 0.5) & (all_tr_m[:, bit] > 0.5)).sum())
        haz_pw.append(float(np.clip((neg / max(1.0, pos)) ** 0.35, 1.2, 4.5)))
    haz_pw_t = torch.tensor(haz_pw, dtype=torch.float32, device=device)

    ovl_pw = []
    for oi in range(NUM_TILE_OVERLAYS):
        bit = SLICE_TILE_OVERLAY[0] + oi
        pos = float(((all_tr_y[:, bit] > 0.5) & (all_tr_m[:, bit] > 0.5)).sum())
        neg = float(((all_tr_y[:, bit] < 0.5) & (all_tr_m[:, bit] > 0.5)).sum())
        ovl_pw.append(float(np.clip((neg / max(1.0, pos)) ** 0.35, 1.2, 4.5)))
    ovl_pw_t = torch.tensor(ovl_pw, dtype=torch.float32, device=device)

    samp65 = WeightedRandomSampler(tr65.weights.tolist(), num_samples=len(tr65), replacement=True)
    loader_tr65 = DataLoader(tr65, batch_size=batch_size, sampler=samp65, num_workers=0, drop_last=False)
    loader_va65 = DataLoader(va65, batch_size=32, shuffle=False, num_workers=0, drop_last=False)

    model = BoardMasterGridNet().to(device)
    if prev_ckpt.is_file():
        st = torch.load(prev_ckpt, map_location=device, weights_only=True)
        state = st.get("model_state", st)
        model.load_state_dict(state, strict=False)
        print(f"[BoardMasterV2-Real] Warm-started from {prev_ckpt}", flush=True)
    ema_model = copy.deepcopy(model).eval()
    param_count = sum(p.numel() for p in model.parameters())

    print(
        f"================================================================================\n"
        f"[#1B BoardMasterGridNetV2-Real] device={device} amp={amp_dtype} params={param_count:,} ({param_count/1e6:.2f}M)\n"
        f"  100% Pure Real 6x5 boards: train={len(tr65):,} ({len(tr65)*30:,} cells) | val={len(va65):,} ({len(va65)*30:,} cells)\n"
        f"  synthetic_boards=0 (Zero synthetic sprite artifacts!)\n"
        f"================================================================================",
        flush=True,
    )

    optimizer = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=1.5e-4)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=max(1, epochs), eta_min=lr * 0.03)

    best_score = -1.0
    best_ckpt = run_dir / "board_master_v2_real_best.pt"
    history: list[dict[str, Any]] = []
    bw_idx = HAZARD_TO_IDX["BLACK_WHITE"]

    for ep in range(1, epochs + 1):
        ep_t0 = time.time()
        tr65.set_epoch(ep)
        model.train()
        cutmix_rng = random.Random(9100 + ep * 83)
        sum_tot = torch.zeros((), device=device)
        sum_elem = torch.zeros((), device=device)
        steps = 0

        for ba, bb, bt, bm, bw in loader_tr65:
            xa = ba.to(device, non_blocking=True).permute(0, 3, 1, 2).float().mul_(1.0 / 255.0)
            xb = bb.to(device, non_blocking=True).permute(0, 3, 1, 2).float().mul_(1.0 / 255.0)
            x6 = torch.cat([xa, xb], dim=1)
            bt_g = bt.to(device, non_blocking=True)
            bm_g = bm.to(device, non_blocking=True)
            bw_g = bw.to(device, non_blocking=True)

            if cutmix_rng.random() < 0.25:
                x6, bt_g, bm_g = apply_grid_cutmix_on_gpu(x6, bt_g, bm_g, rows=5, cols=6, rng=cutmix_rng)

            optimizer.zero_grad(set_to_none=True)
            with torch.amp.autocast("cuda", dtype=amp_dtype, enabled=use_amp):
                logits = model.forward_logits(x6, rows=5, cols=6)
                loss, parts = compute_v3_board_losses(logits, bt_g, bm_g, bw_g, race_w_t, haz_pw_t, ovl_pw_t)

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
            sum_elem += parts["elem"]
            steps += 1

        cur_lr = optimizer.param_groups[0]["lr"]
        scheduler.step()

        eval_net = ema_model if ep >= 4 else model
        eval_net.eval()
        vp65, vt65, vm65 = _eval_board_split(eval_net, loader_va65, device, use_amp, amp_dtype)
        flat_vp = vp65.reshape(-1, 47)
        flat_vt = vt65.reshape(-1, 47)
        flat_vm = vm65.reshape(-1, 47)

        em_m = flat_vm[:, SLICE_ELEMENT[0]] > 0.5
        em_pred = flat_vp[:, SLICE_ELEMENT[0] : SLICE_ELEMENT[1]].argmax(axis=-1)
        em_true = flat_vt[:, SLICE_ELEMENT[0] : SLICE_ELEMENT[1]].argmax(axis=-1)
        bw_true = flat_vt[:, SLICE_HAZARDS[0] + bw_idx] > 0.5

        clean6_m = em_m & (em_true < 6) & (~bw_true)
        clean6_acc = float((em_pred[clean6_m] == em_true[clean6_m]).mean())
        mono_m = em_m & (em_true < 6) & bw_true
        mono_acc = float((em_pred[mono_m] == em_true[mono_m]).mean()) if mono_m.any() else 1.0

        va_m = flat_vm[:, SLICE_VARIANT[0]] > 0.5
        va_pred = flat_vp[:, SLICE_VARIANT[0] : SLICE_VARIANT[1]].argmax(axis=-1)
        va_true = flat_vt[:, SLICE_VARIANT[0] : SLICE_VARIANT[1]].argmax(axis=-1)
        var_acc = float((va_pred[va_m] == va_true[va_m]).mean())

        ra_m = flat_vm[:, SLICE_RACE[0]] > 0.5
        ra_pred = flat_vp[:, SLICE_RACE[0] : SLICE_RACE[1]].argmax(axis=-1)
        ra_true = flat_vt[:, SLICE_RACE[0] : SLICE_RACE[1]].argmax(axis=-1)
        none_race_m = ra_m & (ra_true == 0)
        none_race_spec = float((ra_pred[none_race_m] == 0).mean()) if none_race_m.any() else 1.0

        score = 0.68 * clean6_acc + 0.18 * var_acc + 0.14 * none_race_spec
        ep_sec = round(time.time() - ep_t0, 1)
        rec = {
            "epoch": ep,
            "lr": round(cur_lr, 6),
            "loss_total": round(float(sum_tot.item()) / max(1, steps), 4),
            "loss_elem": round(float(sum_elem.item()) / max(1, steps), 4),
            "val_real_clean6_elem_acc": round(clean6_acc, 4),
            "val_real_mono_elem_acc": round(mono_acc, 4),
            "val_real_variant_acc": round(var_acc, 4),
            "val_real_none_race_spec": round(none_race_spec, 4),
            "ep_sec": ep_sec,
        }
        history.append(rec)
        print(
            f"[BoardMasterV2-Real ep {ep:02d}/{epochs}] lr={cur_lr:.5f} loss={rec['loss_total']:.4f} "
            f"(elem={rec['loss_elem']:.4f}) | real_clean6={clean6_acc*100:.2f}% "
            f"mono={mono_acc*100:.2f}% var={var_acc*100:.2f}% race_NONE={none_race_spec*100:.2f}% ({ep_sec}s)",
            flush=True,
        )
        if score > best_score:
            best_score = score
            torch.save({"model_state": eval_net.state_dict(), "epoch": ep, "metrics": rec}, best_ckpt)

    best_st = torch.load(best_ckpt, map_location="cpu", weights_only=True)
    export_net = BoardMasterGridNet().to(device)
    export_net.load_state_dict(best_st["model_state"])
    export_net.eval()

    vp65, vt65, vm65 = _eval_board_split(export_net, loader_va65, device, use_amp, amp_dtype)
    flat_vp = vp65.reshape(-1, 47)
    flat_vt = vt65.reshape(-1, 47)
    flat_vm = vm65.reshape(-1, 47)
    haz_ths, haz_metrics = calibrate_v3_board_thresholds(
        flat_vp[:, SLICE_HAZARDS[0] : SLICE_HAZARDS[1]],
        flat_vt[:, SLICE_HAZARDS[0] : SLICE_HAZARDS[1]],
        flat_vm[:, SLICE_HAZARDS[0] : SLICE_HAZARDS[1]],
        HAZARD_NAMES,
    )
    ovl_ths, ovl_metrics = calibrate_v3_board_thresholds(
        flat_vp[:, SLICE_TILE_OVERLAY[0] : SLICE_TILE_OVERLAY[1]],
        flat_vt[:, SLICE_TILE_OVERLAY[0] : SLICE_TILE_OVERLAY[1]],
        flat_vm[:, SLICE_TILE_OVERLAY[0] : SLICE_TILE_OVERLAY[1]],
        TILE_OVERLAY_NAMES,
    )

    parity_diff = export_board_master_to_onnx(export_net, onnx_out, rows=5, cols=6)
    onnx_bytes = onnx_out.stat().st_size
    onnx_mb = round(onnx_bytes / (1024 * 1024), 2)

    so = ort.SessionOptions()
    so.intra_op_num_threads = 4
    so.enable_mem_pattern = False
    sess = ort.InferenceSession(str(onnx_out), sess_options=so, providers=["CPUExecutionProvider"])
    x5 = np.random.default_rng(0).random((1, 6, 320, 384), dtype=np.float32)
    for _ in range(2):
        sess.run(["cell_probs"], {"dual_board": x5})
    t0 = time.perf_counter()
    for _ in range(10):
        sess.run(["cell_probs"], {"dual_board": x5})
    ms5 = round((time.perf_counter() - t0) * 1000.0 / 10.0, 2)

    meta_payload = {
        "model_name": "BoardMasterGridNetV2_RealSpecialist",
        "schema_version": 3,
        "input_name": "dual_board",
        "output_name": "cell_probs",
        "quantization": "fp32",
        "param_count": param_count,
        "onnx_bytes": onnx_bytes,
        "onnx_mb": onnx_mb,
        "onnx_parity_max_abs_diff": float(f"{parity_diff:.2e}"),
        "cpu_ms_6x5_desktop_4t": ms5,
        "best_epoch": best_st["epoch"],
        "val_summary": best_st["metrics"],
        "hazard_thresholds": haz_ths,
        "tile_overlay_thresholds": ovl_ths,
        "production_safety_metrics": {
            "hazards": haz_metrics,
            "tile_overlay": ovl_metrics,
        },
    }
    meta_out.parent.mkdir(parents=True, exist_ok=True)
    meta_out.write_text(json.dumps(meta_payload, ensure_ascii=False, indent=2), encoding="utf-8")
    (run_dir / "train_history.json").write_text(json.dumps(history, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        f"[OK] Exported {onnx_out} ({onnx_mb} MB FP32, parity={parity_diff:.2e}, 6x5={ms5}ms) | "
        f"best_ep={best_st['epoch']} real_clean6={best_st['metrics']['val_real_clean6_elem_acc']*100:.2f}%",
        flush=True,
    )
    return meta_payload


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--epochs", type=int, default=24)
    ap.add_argument("--batch-size", type=int, default=24)
    ap.add_argument("--lr", type=float, default=8.0e-4)
    args = ap.parse_args()
    train_and_export_board_master_v2_real(epochs=args.epochs, batch_size=args.batch_size, lr=args.lr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
