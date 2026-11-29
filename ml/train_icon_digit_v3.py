"""
Train & Export `#4 IconDigitRoIHead-XL` (~3.38M FP32) on RTX 4050 GPU
====================================================================
Trains `IconDigitRoIHeadXL` on `[B, 3, 48, 64]` RoI patches combining:
  1. `ml/datasets/phase4_v3/icon_digits_{train,val}.npz` (`0..99`, `>= / = / <=`, `COM / NUM / STEP / PCT / CD_IGNORE`)
  2. Real & authentic icon-box crops (`bbox_norm` + 4% context margin -> `64x48`) extracted from
     `ml/datasets/phase4_v3/enemy_strips_manifest.json` (`train` -> `train`, `val` -> `val`, zero leakage!),
     covering internal combo/step badges (`>=7 COM`), side-by-side `[NUM] 17` boxes, and non-digit icons (`val=100`).
  3. On-the-fly multi-font / multi-layout / jittered `48x64` synthetic battle badge augmentations.

Exports pure-FP32 `android/app/src/main/assets/models/icon_digit_v3.onnx` + `icon_digit_meta.json`.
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
from PIL import Image, ImageDraw, ImageEnhance, ImageFont
import torch
import torch.nn as nn
import torch.nn.functional as F
from torch.utils.data import DataLoader, Dataset

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from ml.export_onnx import export_icon_digit_v3_to_onnx  # noqa: E402
from ml.icon_digit_arch import (  # noqa: E402
    DIGIT_ROI_H,
    DIGIT_ROI_W,
    NUM_DIGIT_VALUES,
    IconDigitRoIHeadXL,
)
from ml.tools.v3_annotator.schema_v3 import DIGIT_OPS, DIGIT_UNITS  # noqa: E402

OP_TO_IDX = {k: i for i, k in enumerate(DIGIT_OPS)}
UNIT_TO_IDX = {k: i for i, k in enumerate(DIGIT_UNITS)}


def _load_fonts() -> list[tuple[str, int]]:
    candidates = [
        "C:/Windows/Fonts/arialbd.ttf",
        "C:/Windows/Fonts/timesbd.ttf",
        "C:/Windows/Fonts/calibrib.ttf",
        "C:/Windows/Fonts/consolab.ttf",
        "C:/Windows/Fonts/msyhbd.ttc",
    ]
    avail = [p for p in candidates if Path(p).is_file()]
    return avail


def crop_badge_roi_64x48(
    rgb_img: np.ndarray,
    bbox_norm: list[float],
    pad_frac: float = 0.04,
) -> np.ndarray:
    """
    Shared 1:1 crop convention with Android `IconDigitOnnxRecognizer.cropBadgeRoiNchw`:
    expands `[x1, y1, x2, y2]` by `pad_frac` and resamples to `(H=48, W=64)`.
    """
    h, w, _ = rgb_img.shape
    x1, y1, x2, y2 = bbox_norm
    bw = max(1e-3, x2 - x1)
    bh = max(1e-3, y2 - y1)
    px0 = max(0, int(round((x1 - bw * pad_frac) * w)))
    py0 = max(0, int(round((y1 - bh * pad_frac) * h)))
    px1 = min(w, max(px0 + 4, int(round((x2 + bw * pad_frac) * w))))
    py1 = min(h, max(py0 + 4, int(round((y2 + bh * pad_frac) * h))))
    sub = Image.fromarray(rgb_img[py0:py1, px0:px1], mode="RGB").resize(
        (DIGIT_ROI_W, DIGIT_ROI_H), Image.Resampling.BILINEAR
    )
    return np.asarray(sub, dtype=np.uint8)


def _extract_strip_digit_crops(
    manifest_path: Path, split: str, max_non_digit: int = 350
) -> tuple[list[np.ndarray], list[int], list[int], list[int]]:
    imgs, vals, ops, units = [], [], [], []
    if not manifest_path.is_file():
        return imgs, vals, ops, units
    records = json.loads(manifest_path.read_text(encoding="utf-8"))
    non_digit_cnt = 0
    rng = random.Random(777 + (1 if split == "val" else 0))

    for rec in records:
        if rec.get("split") != split:
            continue
        mp = Path(rec["media_path"])
        if not mp.is_file():
            continue
        boxes = rec.get("boxes", [])
        if not boxes:
            continue
        rgb = np.asarray(Image.open(mp).convert("RGB"), dtype=np.uint8)
        for b in boxes:
            if b.get("is_ignore_region") or b.get("digit_uncertain"):
                continue
            bn = b.get("bbox_norm")
            if not bn or len(bn) != 4:
                continue
            if b.get("has_digit") and b.get("digit_value") is not None:
                v = max(0, min(99, int(b["digit_value"])))
                op_i = OP_TO_IDX.get(str(b.get("digit_op", "NONE")), 0)
                un_i = UNIT_TO_IDX.get(str(b.get("digit_unit", "NONE")), 0)
                if un_i == UNIT_TO_IDX["CD_IGNORE"]:
                    v = 100
                imgs.append(crop_badge_roi_64x48(rgb, bn, pad_frac=0.04))
                vals.append(v)
                ops.append(op_i)
                units.append(un_i)
                if split == "train":
                    # Add jittered bounding-box crop on train to simulate imperfect detector boxes
                    jx = rng.uniform(-0.008, 0.008)
                    jy = rng.uniform(-0.010, 0.010)
                    jbn = [
                        max(0.0, bn[0] + jx),
                        max(0.0, bn[1] + jy),
                        min(1.0, bn[2] + jx),
                        min(1.0, bn[3] + jy),
                    ]
                    imgs.append(crop_badge_roi_64x48(rgb, jbn, pad_frac=rng.uniform(0.02, 0.08)))
                    vals.append(v)
                    ops.append(op_i)
                    units.append(un_i)
            elif non_digit_cnt < max_non_digit and rng.random() < 0.28:
                non_digit_cnt += 1
                imgs.append(crop_badge_roi_64x48(rgb, bn, pad_frac=0.04))
                vals.append(100)
                ops.append(0)
                units.append(0)
    return imgs, vals, ops, units


class DynamicIconDigitTrainDataset(Dataset):
    """Combines compiled static `48x64` samples with procedural multi-layout battle badge synthesis."""

    def __init__(
        self,
        static_imgs: np.ndarray,
        static_vals: np.ndarray,
        static_ops: np.ndarray,
        static_units: np.ndarray,
        dynamic_per_epoch: int = 4000,
        seed: int = 2026,
    ) -> None:
        self.static_imgs = static_imgs
        self.static_vals = static_vals
        self.static_ops = static_ops
        self.static_units = static_units
        self.dynamic_per_epoch = dynamic_per_epoch
        self.base_seed = seed
        self.epoch = 0
        self.font_paths = _load_fonts()
        self.font_cache: dict[tuple[str, int], Any] = {}

    def set_epoch(self, ep: int) -> None:
        self.epoch = ep

    def _get_font(self, rng: random.Random, size: int) -> Any:
        if not self.font_paths:
            return ImageFont.load_default()
        fp = rng.choice(self.font_paths)
        key = (fp, size)
        if key not in self.font_cache:
            try:
                self.font_cache[key] = ImageFont.truetype(fp, size=size)
            except Exception:
                self.font_cache[key] = ImageFont.load_default()
        return self.font_cache[key]

    def __len__(self) -> int:
        return len(self.static_imgs) + self.dynamic_per_epoch

    def _draw_outlined_text(
        self, dr: ImageDraw.ImageDraw, xy: tuple[int, int], txt: str, fnt: Any, fg: tuple[int, int, int]
    ) -> None:
        x, y = xy
        for ox in (-2, -1, 0, 1, 2):
            for oy in (-2, -1, 0, 1, 2):
                if ox == 0 and oy == 0:
                    continue
                dr.text((x + ox, y + oy), txt, font=fnt, fill=(8, 10, 15))
        dr.text((x, y), txt, font=fnt, fill=fg)

    def _synth_one(self, idx: int) -> tuple[np.ndarray, int, int, int]:
        rng = random.Random((self.base_seed + self.epoch * 99991 + idx) & 0x7FFFFFFF)
        # Borrow a real dark battle patch from static_imgs corners and heavily blur/darken as realistic host
        bg_ref = self.static_imgs[rng.randrange(len(self.static_imgs))]
        bg_color = tuple(int(c) for c in np.clip(bg_ref.mean(axis=(0, 1)) * rng.uniform(0.5, 1.1), 12, 95))
        im = Image.new("RGB", (DIGIT_ROI_W, DIGIT_ROI_H), bg_color)
        dr = ImageDraw.Draw(im)
        # Subtle boss background sparks/bars
        for _ in range(rng.randint(1, 3)):
            rx0, ry0 = rng.randint(0, 48), rng.randint(0, 36)
            dr.rectangle(
                (rx0, ry0, rx0 + rng.randint(6, 20), ry0 + rng.randint(4, 14)),
                fill=(rng.randint(20, 110), rng.randint(20, 100), rng.randint(25, 120)),
            )

        mode = idx % 12
        if mode == 0:
            # Hard distractor: Enemy `CD 1..9` counter
            cd_v = rng.randint(1, 9)
            txt = f"CD {cd_v}" if rng.random() < 0.7 else f"CD{cd_v}"
            fnt = self._get_font(rng, rng.randint(16, 22))
            self._draw_outlined_text(
                dr,
                (rng.randint(3, 12), rng.randint(10, 18)),
                txt,
                fnt,
                fg=rng.choice([(248, 113, 113), (251, 146, 60), (253, 224, 71)]),
            )
            val_i, op_i, un_i = 100, 0, UNIT_TO_IDX["CD_IGNORE"]
        elif mode == 1:
            # Clean non-digit icon crop (shield/orb crest only -> value=100)
            cx, cy = rng.randint(22, 42), rng.randint(18, 30)
            rad = rng.randint(12, 18)
            col = rng.choice([(56, 189, 248), (244, 63, 94), (34, 197, 94), (250, 204, 21), (168, 85, 247)])
            dr.ellipse((cx - rad, cy - rad, cx + rad, cy + rad), fill=col, outline=(230, 230, 240), width=2)
            val_i, op_i, un_i = 100, 0, 0
        else:
            num_v = (idx * 37 + self.epoch * 13) % 100
            layout = rng.choice(["TWO_LINE_COM", "ICON_LEFT_NUM_RIGHT", "INLINE_FULL"])
            if layout == "TWO_LINE_COM":
                op_s = rng.choice([">=", "=", "<=", "NONE"])
                un_s = rng.choice(["COM", "STEP"])
                top_txt = f"{'' if op_s == 'NONE' else op_s}{num_v}"
                bot_txt = "COM" if un_s == "COM" else "STEP"
                dr.rounded_rectangle((6, 3, 58, 45), radius=6, fill=(28, 32, 44), outline=(180, 160, 95), width=2)
                self._draw_outlined_text(
                    dr, (rng.randint(10, 16), rng.randint(4, 8)), top_txt, self._get_font(rng, rng.randint(16, 20)), (255, 250, 210)
                )
                self._draw_outlined_text(
                    dr, (rng.randint(12, 18), rng.randint(26, 30)), bot_txt, self._get_font(rng, rng.randint(11, 13)), (250, 204, 21)
                )
            elif layout == "ICON_LEFT_NUM_RIGHT":
                op_s = rng.choice(["NONE", "<=", ">=", "="])
                un_s = rng.choice(["NUM", "STEP", "NONE"])
                col = rng.choice([(56, 189, 248), (244, 63, 94), (34, 197, 94), (250, 204, 21), (168, 85, 247)])
                dr.rounded_rectangle((3, 8, 27, 40), radius=5, fill=col, outline=(240, 240, 245), width=2)
                if un_s == "NUM":
                    self._draw_outlined_text(dr, (5, 17), "NUM", self._get_font(rng, 9), (255, 255, 255))
                txt = f"{'' if op_s == 'NONE' else op_s}{num_v}"
                self._draw_outlined_text(
                    dr, (rng.randint(28, 32), rng.randint(12, 17)), txt, self._get_font(rng, rng.randint(15, 19)), (255, 255, 255)
                )
            else:
                op_s = rng.choice(["NONE", ">=", "=", "<="])
                un_s = rng.choice(["COM", "NUM", "STEP", "PCT", "NONE"])
                pfx = "" if op_s == "NONE" else op_s
                sfx = "%" if un_s == "PCT" else ("" if un_s == "NONE" else f" {un_s[:3]}")
                txt = f"{pfx}{num_v}{sfx}"
                fnt = self._get_font(rng, 18 if len(txt) <= 5 else 14)
                fg = (254, 249, 195) if un_s == "COM" else (255, 255, 255)
                self._draw_outlined_text(dr, (rng.randint(3, 8), rng.randint(12, 17)), txt, fnt, fg)
            val_i = num_v
            op_i = OP_TO_IDX[op_s]
            un_i = UNIT_TO_IDX[un_s]

        if rng.random() < 0.65:
            im = ImageEnhance.Brightness(im).enhance(rng.uniform(0.62, 1.16))
            im = ImageEnhance.Contrast(im).enhance(rng.uniform(0.82, 1.18))
        arr = np.asarray(im, dtype=np.uint8)
        return arr, val_i, op_i, un_i

    def __getitem__(self, idx: int):
        if idx < len(self.static_imgs):
            arr = self.static_imgs[idx]
            val_i = int(self.static_vals[idx])
            op_i = int(self.static_ops[idx])
            un_i = int(self.static_units[idx])
            rng = random.Random((self.base_seed + self.epoch * 31337 + idx) & 0x7FFFFFFF)
            if rng.random() < 0.55:
                pil = Image.fromarray(arr, mode="RGB")
                pil = ImageEnhance.Brightness(pil).enhance(rng.uniform(0.75, 1.15))
                arr = np.asarray(pil, dtype=np.uint8)
        else:
            arr, val_i, op_i, un_i = self._synth_one(idx - len(self.static_imgs))

        x = torch.from_numpy(np.transpose(arr, (2, 0, 1)).astype(np.float32) * (1.0 / 255.0))
        return x, val_i, op_i, un_i


def train_and_export_icon_digit(
    data_dir: Path = REPO_ROOT / "ml" / "datasets" / "phase4_v3",
    run_dir: Path = REPO_ROOT / "ml" / "runs" / "icon_digit_v3",
    onnx_out: Path = REPO_ROOT / "android" / "app" / "src" / "main" / "assets" / "models" / "icon_digit_v3.onnx",
    meta_out: Path = REPO_ROOT / "android" / "app" / "src" / "main" / "assets" / "models" / "icon_digit_meta.json",
    epochs: int = 28,
    batch_size: int = 96,
    lr: float = 1.8e-3,
    dynamic_per_epoch: int = 4500,
) -> dict[str, Any]:
    run_dir.mkdir(parents=True, exist_ok=True)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    use_amp = device.type == "cuda"

    tr_z = np.load(data_dir / "icon_digits_train.npz", allow_pickle=False)
    va_z = np.load(data_dir / "icon_digits_val.npz", allow_pickle=False)

    s_tr_i, s_tr_v, s_tr_o, s_tr_u = _extract_strip_digit_crops(data_dir / "enemy_strips_manifest.json", "train", max_non_digit=400)
    s_va_i, s_va_v, s_va_o, s_va_u = _extract_strip_digit_crops(data_dir / "enemy_strips_manifest.json", "val", max_non_digit=180)

    tr_imgs = np.concatenate([tr_z["images"], np.stack(s_tr_i, axis=0)], axis=0) if s_tr_i else tr_z["images"]
    tr_vals = np.concatenate([tr_z["digit_value"], np.asarray(s_tr_v, dtype=np.int64)], axis=0) if s_tr_v else tr_z["digit_value"]
    tr_ops = np.concatenate([tr_z["op_idx"], np.asarray(s_tr_o, dtype=np.int64)], axis=0) if s_tr_o else tr_z["op_idx"]
    tr_units = np.concatenate([tr_z["unit_idx"], np.asarray(s_tr_u, dtype=np.int64)], axis=0) if s_tr_u else tr_z["unit_idx"]

    va_imgs = np.concatenate([va_z["images"], np.stack(s_va_i, axis=0)], axis=0) if s_va_i else va_z["images"]
    va_vals = np.concatenate([va_z["digit_value"], np.asarray(s_va_v, dtype=np.int64)], axis=0) if s_va_v else va_z["digit_value"]
    va_ops = np.concatenate([va_z["op_idx"], np.asarray(s_va_o, dtype=np.int64)], axis=0) if s_va_o else va_z["op_idx"]
    va_units = np.concatenate([va_z["unit_idx"], np.asarray(s_va_u, dtype=np.int64)], axis=0) if s_va_u else va_z["unit_idx"]

    n_std_val = len(va_z["images"])
    val_x = torch.from_numpy(np.transpose(va_imgs, (0, 3, 1, 2)).astype(np.float32) * (1.0 / 255.0))

    train_ds = DynamicIconDigitTrainDataset(
        tr_imgs, tr_vals, tr_ops, tr_units, dynamic_per_epoch=dynamic_per_epoch
    )
    loader = DataLoader(train_ds, batch_size=batch_size, shuffle=True, num_workers=0, drop_last=False)

    model = IconDigitRoIHeadXL().to(device)
    ema_model = copy.deepcopy(model).eval()
    param_count = sum(p.numel() for p in model.parameters())
    print(
        f"[IconDigitRoIHeadXL] device={device} params={param_count:,} ({param_count/1e6:.2f}M) "
        f"train_len={len(train_ds)} val_len={len(va_imgs)} (std={n_std_val}, strip_crops={len(s_va_i)})",
        flush=True,
    )

    optimizer = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=1.5e-4)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=max(1, epochs), eta_min=lr * 0.02)
    scaler = torch.amp.GradScaler("cuda", enabled=use_amp)

    best_score = -1.0
    best_ckpt = run_dir / "icon_digit_v3_best.pt"
    history: list[dict[str, Any]] = []
    t_start = time.time()

    for ep in range(1, epochs + 1):
        train_ds.set_epoch(ep)
        model.train()
        tr_loss = 0.0
        steps = 0
        for bx, b_val, b_op, b_un in loader:
            bx = bx.to(device, non_blocking=True)
            b_val = b_val.to(device, dtype=torch.long, non_blocking=True)
            b_op = b_op.to(device, dtype=torch.long, non_blocking=True)
            b_un = b_un.to(device, dtype=torch.long, non_blocking=True)

            optimizer.zero_grad(set_to_none=True)
            with torch.amp.autocast("cuda", enabled=use_amp):
                v_log, o_log, u_log = model(bx)
                loss_v = F.cross_entropy(v_log.float(), b_val, label_smoothing=0.02)
                loss_o = F.cross_entropy(o_log.float(), b_op, label_smoothing=0.01)
                loss_u = F.cross_entropy(u_log.float(), b_un, label_smoothing=0.01)
                loss = loss_v + 0.65 * loss_o + 0.65 * loss_u

            scaler.scale(loss).backward()
            scaler.step(optimizer)
            scaler.update()

            with torch.no_grad():
                decay = 0.992
                for p_ema, p_cur in zip(ema_model.parameters(), model.parameters()):
                    p_ema.data.mul_(decay).add_(p_cur.data, alpha=1.0 - decay)
                for b_ema, b_cur in zip(ema_model.buffers(), model.buffers()):
                    b_ema.data.copy_(b_cur.data)

            tr_loss += float(loss.detach().cpu())
            steps += 1
        scheduler.step()

        eval_net = ema_model if ep >= 5 else model
        eval_net.eval()
        pv_list, po_list, pu_list = [], [], []
        with torch.no_grad():
            for s in range(0, len(val_x), 128):
                xb = val_x[s : s + 128].to(device)
                vl, ol, ul = eval_net(xb)
                pv_list.append(vl.argmax(dim=-1).cpu().numpy())
                po_list.append(ol.argmax(dim=-1).cpu().numpy())
                pu_list.append(ul.argmax(dim=-1).cpu().numpy())
        pv = np.concatenate(pv_list)
        po = np.concatenate(po_list)
        pu = np.concatenate(pu_list)

        val_acc_all = float((pv == va_vals).mean())
        val_acc_std = float((pv[:n_std_val] == va_vals[:n_std_val]).mean())
        op_acc = float((po == va_ops).mean())
        unit_acc = float((pu == va_units).mean())
        cd_mask = va_units == UNIT_TO_IDX["CD_IGNORE"]
        cd_rej = float((pu[cd_mask] == UNIT_TO_IDX["CD_IGNORE"]).mean()) if cd_mask.any() else 1.0

        joint_score = 0.65 * val_acc_all + 0.20 * val_acc_std + 0.075 * op_acc + 0.075 * unit_acc
        rec = {
            "epoch": ep,
            "train_loss": round(tr_loss / max(1, steps), 4),
            "val_digit_acc_all": round(val_acc_all, 4),
            "val_digit_acc_std": round(val_acc_std, 4),
            "val_op_acc": round(op_acc, 4),
            "val_unit_acc": round(unit_acc, 4),
            "val_cd_ignore_recall": round(cd_rej, 4),
        }
        history.append(rec)
        print(
            f"[IconDigit ep {ep:02d}/{epochs}] loss={rec['train_loss']:.4f} "
            f"digit_all={val_acc_all*100:.2f}% (std={val_acc_std*100:.2f}%) "
            f"op={op_acc*100:.2f}% unit={unit_acc*100:.2f}% cd_rej={cd_rej*100:.2f}%",
            flush=True,
        )
        if joint_score > best_score:
            best_score = joint_score
            torch.save(
                {
                    "model_state": eval_net.state_dict(),
                    "epoch": ep,
                    "metrics": rec,
                },
                best_ckpt,
            )

    best_state = torch.load(best_ckpt, map_location="cpu", weights_only=True)
    export_model = IconDigitRoIHeadXL()
    export_model.load_state_dict(best_state["model_state"])
    parity_diff = export_icon_digit_v3_to_onnx(export_model, onnx_out)
    onnx_mb = round(onnx_out.stat().st_size / (1024 * 1024), 2)

    meta_payload = {
        "schema_version": 3,
        "arch": "IconDigitRoIHeadXL",
        "precision": "FP32",
        "input_shape": [1, 3, DIGIT_ROI_H, DIGIT_ROI_W],
        "num_digit_values": NUM_DIGIT_VALUES,
        "no_digit_index": 100,
        "ops": DIGIT_OPS,
        "units": DIGIT_UNITS,
        "min_value_confidence": 0.55,
        "best_epoch": best_state["epoch"],
        "metrics": best_state["metrics"],
        "onnx_max_abs_diff": parity_diff,
        "onnx_size_mb": onnx_mb,
        "param_count": param_count,
    }
    meta_out.parent.mkdir(parents=True, exist_ok=True)
    meta_out.write_text(json.dumps(meta_payload, ensure_ascii=False, indent=2), encoding="utf-8")

    summary = {
        **meta_payload,
        "elapsed_sec": round(time.time() - t_start, 1),
        "history": history,
    }
    (run_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        f"[OK] Exported {onnx_out} ({onnx_mb} MB FP32, parity={parity_diff:.2e}) | "
        f"best={json.dumps(best_state['metrics'])}",
        flush=True,
    )
    return summary


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--epochs", type=int, default=28)
    ap.add_argument("--batch-size", type=int, default=96)
    ap.add_argument("--lr", type=float, default=1.8e-3)
    ap.add_argument("--dynamic-per-epoch", type=int, default=4500)
    args = ap.parse_args()
    train_and_export_icon_digit(
        epochs=args.epochs,
        batch_size=args.batch_size,
        lr=args.lr,
        dynamic_per_epoch=args.dynamic_per_epoch,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
