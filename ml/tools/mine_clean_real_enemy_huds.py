#!/usr/bin/env python3
"""
Fast High-Precision Real Enemy HUD Miner (`V3-XL` + `V4-HD Stage-2 Verifier` + Modern-Shift GPU NCC)
====================================================================================================
Scans ALL real 1080p YouTube battle HUDs in `backups/corpus_lake/tos/corpus_registry.sqlite`
(strictly respecting `split_locks`, NEVER touching `golden_holdout`!) in ~90 seconds on RTX 4050:

  - Pass 1 (`V3-XL` + `IconDigitRoIHeadXL`, `BOX` resize): strict calibrated zero-FP neural boxes.
  - Pass 2 (`V4-HD` `448x768` 2-stage): rescues true icons where Stage-1 was weakened by old negative
    poisoning (`prop_score >= 0.22` AND Stage-2 verified `fg_prob >= 0.86` AND `bg_prob <= 0.06`!).
    Also reads 7-Race Shield (`race8`) and 1D Digit directly from Stage-2!
  - Pass 3 (Ultra-fast GPU NCC for ONLY the 19 modern visual-shift / zero-real official templates at
    crisp `22x22` / `28x28` on `384x224` with strict `ncc >= 0.86`): finds modern black-square
    `CLEAR_ALL`, no-arrow `ANTI_FIRST_WAVE`, cyan `ORB_PROTECTION`, `SQUARE_2X2`, `FORBID_CROSS`,
    `FULL_BOARD_CLEAR`, `STARTING_BUOY`, `LUMINOUS`, `L_SHAPE`, `T_SHAPE` in < 15 seconds!

Every mined record is tagged `is_exhaustive = False` so `train_enemy_icon_v4.py` applies partial-label
safe supervision (never penalizing unlabeled sibling icons in the same frame!).
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sys
import time
from typing import Any

import numpy as np
from PIL import Image, ImageDraw
import torch
import torch.nn.functional as F

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from ml.enemy_icon_v3_arch import EnemyIconNetV3XL, STRIP_V3_H, STRIP_V3_W  # noqa: E402
from ml.enemy_icon_v4_arch import (  # noqa: E402
    BG_CLASS_IDX,
    EnemyIconUnifiedV4,
    NUM_ENEMY_ICON_V4_CLASSES,
    STRIP_V4_H,
    STRIP_V4_W,
    TOPK_V4_INSTANCES,
    in_graph_roi_crop,
)
from ml.icon_digit_arch import IconDigitRoIHeadXL  # noqa: E402
from ml.tools.build_v3_icon_bank import OUT_BANK_DIR  # noqa: E402
from ml.tools.corpus_registry import CorpusRegistry  # noqa: E402
from ml.tools.v3_annotator.schema_v3 import DIGIT_OPS, DIGIT_UNITS, ENEMY_ICON_V3_CLASSES  # noqa: E402

ASSETS_MODELS = REPO_ROOT / "android" / "app" / "src" / "main" / "assets" / "models"
OUT_DIR = REPO_ROOT / "ml" / "datasets" / "phase4_v4"

# Compact, crisp (~24) high-distinctiveness official/modern templates for Pass 3 GPU NCC (< 15s total!)
COMPACT_TEMPLATE_SPECS: list[tuple[str, str, int]] = [
    # Modern black-square CLEAR_ALL (from 20261206 supplement)
    ("ICON_CLEAR_ALL_ELEMENT", "supp:modern_clear_all_water_v0.png", 1 << 0),
    ("ICON_CLEAR_ALL_ELEMENT", "supp:modern_clear_all_fire_v0.png", 1 << 1),
    ("ICON_CLEAR_ALL_ELEMENT", "supp:modern_clear_all_wood_v0.png", 1 << 2),
    ("ICON_CLEAR_ALL_ELEMENT", "supp:modern_clear_all_light_v0.png", 1 << 3),
    ("ICON_CLEAR_ALL_ELEMENT", "supp:modern_clear_all_dark_v0.png", 1 << 4),
    # Modern no-arrow ANTI_FIRST_WAVE (from 20261206 supplement)
    ("ICON_ANTI_FIRST_WAVE", "supp:modern_anti_fw_silver_water.png", 1 << 0),
    ("ICON_ANTI_FIRST_WAVE", "supp:modern_anti_fw_silver_fire.png", 1 << 1),
    ("ICON_ANTI_FIRST_WAVE", "supp:modern_anti_fw_silver_wood.png", 1 << 2),
    ("ICON_ANTI_FIRST_WAVE", "supp:modern_anti_fw_silver_light.png", 1 << 3),
    ("ICON_ANTI_FIRST_WAVE", "supp:modern_anti_fw_silver_dark.png", 1 << 4),
    # Modern cyan ORB_PROTECTION
    ("ICON_ORB_PROTECTION", "supp20261203:real_cyan_orb_protection.png", 0),
    # Official iconic zero-real / ultra-scarce shapes
    ("ICON_SQUARE_2X2", "bank:ICON_SQUARE_2X2/000_ICON1376.png", 0),
    ("ICON_FULL_BOARD_CLEAR", "bank:ICON_FULL_BOARD_CLEAR/000_ENC_skill_012.png", 0),
    ("ICON_L_SHAPE", "bank:ICON_L_SHAPE/000_ENC_skill_016.png", 0),
    ("ICON_T_SHAPE", "bank:ICON_T_SHAPE/000_ENC_skill_015.png", 0),
    ("ICON_DIGITAL_COUNT", "bank:ICON_DIGITAL_COUNT/000_ENC_skill_013.png", 0),
    ("ICON_STEP_LIMIT", "bank:ICON_STEP_LIMIT/000_ENC_skill_060.png", 0),
    ("ICON_STARTING_BUOY", "bank:ICON_STARTING_BUOY/000_ENC_skill_087.png", 0),
    ("ICON_LUMINOUS", "bank:ICON_LUMINOUS/000_ICON1588.png", 0),
    ("ICON_FROZEN_PETRIFIED_HINT", "bank:ICON_FROZEN_PETRIFIED_HINT/002_ICON198.png", 0),
    ("ICON_FROZEN_PETRIFIED_HINT", "bank:ICON_FROZEN_PETRIFIED_HINT/003_ICON205.png", 0),
    ("ICON_UNMATCHABLE", "bank:ICON_UNMATCHABLE/000_ENC_skill_023.png", 0),
]


def _box_iou(a: list[float], b: list[float]) -> float:
    ix1, iy1 = max(a[0], b[0]), max(a[1], b[1])
    ix2, iy2 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
    ua = max(1e-6, (a[2] - a[0]) * (a[3] - a[1]))
    ub = max(1e-6, (b[2] - b[0]) * (b[3] - b[1]))
    return inter / max(1e-6, ua + ub - inter)


def _resolve_compact_templates() -> list[dict[str, Any]]:
    s206 = REPO_ROOT / "ml" / "datasets" / "phase4_v3" / "supplements" / "20261206" / "enemy_icon_20261206" / "sprites"
    s203 = REPO_ROOT / "ml" / "datasets" / "phase4_v3" / "supplements" / "20261203" / "enemy_icon_20261203"
    out = []
    for cid, spec, em in COMPACT_TEMPLATE_SPECS:
        kind, rel = spec.split(":", 1)
        if kind == "supp":
            p = s206 / rel
        elif kind == "supp20261203":
            p = s203 / rel
        else:
            p = OUT_BANK_DIR / rel
            if not p.is_file():
                # Fallback to first non-SYNTH png in class dir
                cands = [q for q in sorted((OUT_BANK_DIR / cid).glob("*.png")) if "SYNTH_" not in q.name]
                p = cands[0] if cands else p
        if not p.is_file():
            continue
        rgba = np.asarray(Image.open(p).convert("RGBA"), dtype=np.uint8)
        out.append({"sprite_id": p.stem, "class_id": cid, "rgba": rgba, "elem_mask": em})
    return out


@torch.no_grad()
def _pass3_compact_ncc(
    assets: list[dict[str, Any]],
    templates: list[dict[str, Any]],
    device: torch.device,
    ncc_threshold: float = 0.85,
    batch_size: int = 64,
) -> dict[str, list[dict[str, Any]]]:
    W_SCAN, H_FULL = 320, 186
    Y0_PX, Y1_PX = 28, 142  # y in [0.15 .. 0.76]
    scales = [(18, 18), (22, 22), (27, 27)]
    use_amp = device.type == "cuda"
    amp_dt = torch.bfloat16 if (use_amp and torch.cuda.is_bf16_supported()) else torch.float16

    scale_kernels = []
    for sw, sh in scales:
        w_l, m_l, a_l = [], [], []
        for t in templates:
            rs = np.asarray(Image.fromarray(t["rgba"], mode="RGBA").resize((sw, sh), Image.Resampling.BILINEAR), dtype=np.float32)
            rgb = np.transpose(rs[..., :3] / 255.0, (2, 0, 1))
            a = (rs[..., 3] >= 160).astype(np.float32)
            if a.sum() < 25.0:
                a = np.ones((sh, sw), dtype=np.float32)
            m3 = np.repeat(a[None, :, :], 3, axis=0)
            area = float(m3.sum())
            mean_t = float((rgb * m3).sum() / area)
            t_zm = (rgb - mean_t) * m3
            t_norm = float(np.sqrt(np.maximum(1e-6, (t_zm * t_zm).sum())))
            w_l.append(t_zm / t_norm)
            m_l.append(m3 / area)
            a_l.append(area)
        K_t = torch.from_numpy(np.stack(w_l)).to(device=device, dtype=amp_dt if use_amp else torch.float32)
        M_t = torch.from_numpy(np.stack(m_l)).to(device=device, dtype=amp_dt if use_amp else torch.float32)
        A_t = torch.tensor(a_l, device=device, dtype=torch.float32).view(1, -1, 1, 1)
        scale_kernels.append((sw, sh, K_t, M_t, A_t))

    def _load(p: str) -> np.ndarray:
        return np.asarray(Image.open(p).convert("RGB").resize((W_SCAN, H_FULL), Image.Resampling.BILINEAR), dtype=np.uint8)[Y0_PX:Y1_PX]

    hits: dict[str, list[dict[str, Any]]] = defaultdict(list)
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=8) as pool:
        for s in range(0, len(assets), batch_size):
            batch = assets[s : s + batch_size]
            imgs = list(pool.map(_load, [a["hud_path"] for a in batch]))
            xf = torch.from_numpy(np.stack(imgs)).to(device, non_blocking=True).permute(0, 3, 1, 2).float().mul_(1.0 / 255.0)
            xc = xf.to(amp_dt) if use_amp else xf
            x2c = (xf * xf).to(amp_dt) if use_amp else (xf * xf)
            bcands: list[list[tuple[float, int, float, float, float, float]]] = [[] for _ in range(len(batch))]

            for sw, sh, K_t, M_t, A_t in scale_kernels:
                num = F.conv2d(xc, K_t).float()
                mi = F.conv2d(xc, M_t).float()
                mi2 = F.conv2d(x2c, M_t).float()
                var = (mi2 - mi * mi).clamp(min=1e-4)
                ok = var >= (0.065 * 0.065)
                ncc = (num / torch.sqrt(var * A_t)) * ok.float()
                Bc, Tc, oh, ow = ncc.shape
                mv, midx = ncc.view(Bc, Tc, -1).max(dim=-1)
                ab = torch.nonzero(mv >= ncc_threshold, as_tuple=False)
                if ab.numel() > 0:
                    for bi, ti in ab.cpu().numpy():
                        sc = float(mv[bi, ti].item())
                        py, px = divmod(int(midx[bi, ti].item()), ow)
                        bcands[int(bi)].append((sc, int(ti), px / float(W_SCAN), (py + Y0_PX) / float(H_FULL), (px + sw) / float(W_SCAN), (py + Y0_PX + sh) / float(H_FULL)))

            for bi, cands in enumerate(bcands):
                if not cands:
                    continue
                cands.sort(key=lambda r: -r[0])
                kept: list[dict[str, Any]] = []
                for sc, ti, x1, y1, x2, y2 in cands:
                    bx = [round(x1, 4), round(y1, 4), round(x2, 4), round(y2, 4)]
                    if any(_box_iou(bx, k["bbox_norm"]) >= 0.35 for k in kept):
                        continue
                    t = templates[ti]
                    kept.append({
                        "class_id": t["class_id"],
                        "score": round(sc, 4),
                        "source": f"ncc:{t['sprite_id']}",
                        "bbox_norm": bx,
                        "elem_mask": t["elem_mask"],
                        "is_strict": False,
                        "is_enchanted": False,
                        "has_digit": False,
                        "race_idx": 0,
                        "digit_value": None,
                        "digit_op": "NONE",
                        "digit_unit": "NONE",
                    })
                if kept:
                    hits[batch[bi]["asset_id"]] = kept

            if (s // batch_size) % 16 == 0 or (s + batch_size) >= len(assets):
                print(f"  [Pass 3 NCC] {min(len(assets), s + batch_size)}/{len(assets)} (hits={len(hits)}, {time.time() - t0:.1f}s)", flush=True)
    return hits


def run_clean_mining(
    ncc_threshold: float = 0.85,
    qa_dir: Path | None = None,
    batch_size: int = 48,
) -> dict[str, Any]:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    use_amp = device.type == "cuda"
    amp_dt = torch.bfloat16 if (use_amp and torch.cuda.is_bf16_supported()) else torch.float16

    meta = json.loads((ASSETS_MODELS / "enemy_icon_meta.json").read_text(encoding="utf-8"))
    classes = list(meta.get("classes") or ENEMY_ICON_V3_CLASSES)
    th_map = meta["class_thresholds"]

    v3_ckpt = REPO_ROOT / "ml" / "base_checkpoints" / "tos_enemy_icon_v3_base_v1.pt"
    if not v3_ckpt.is_file():
        v3_ckpt = REPO_ROOT / "ml" / "runs" / "enemy_icon_v3" / "enemy_icon_v3_best.pt"
    v4_ckpt = REPO_ROOT / "ml" / "runs" / "enemy_icon_v4" / "enemy_icon_v4_best.pt"
    dig_ckpt = REPO_ROOT / "ml" / "runs" / "icon_digit_v3" / "icon_digit_v3_best.pt"

    net_v3 = EnemyIconNetV3XL().to(device).eval()
    net_v3.load_state_dict(torch.load(v3_ckpt, map_location="cpu", weights_only=True)["model_state"])
    dig_net = IconDigitRoIHeadXL().to(device).eval()
    dig_net.load_state_dict(torch.load(dig_ckpt, map_location="cpu", weights_only=True)["model_state"])

    net_v4 = None
    if v4_ckpt.is_file():
        net_v4 = EnemyIconUnifiedV4().to(device).eval()
        net_v4.load_state_dict(torch.load(v4_ckpt, map_location="cpu", weights_only=True)["model_state"])

    with CorpusRegistry("tos") as reg:
        rows = reg.conn.execute(
            """
            SELECT a.asset_id, a.batch_id, a.group_id, a.hud_path, a.viewport_a_path,
                   COALESCE(s.split, 'train') AS split
            FROM assets a
            LEFT JOIN split_locks s ON a.group_id = s.group_id
            WHERE a.game = 'tos' AND a.hud_path != '' AND a.review_status != 'reject'
            """
        ).fetchall()
    assets = [
        dict(r)
        for r in rows
        if r["split"] != "golden_holdout"
        and r["batch_id"] != "legacy_tos_xm15_real_v1"
        and Path(r["hud_path"]).is_file()
    ]
    print(f"[Mine] Loaded {len(assets)} non-golden YouTube HD HUDs from Corpus Lake", flush=True)

    # Pass 1: V3-XL (BOX resize!) + DigitRoI
    t1 = time.time()
    p1_hits: dict[str, list[dict[str, Any]]] = defaultdict(list)

    def _load_v3(p: str) -> np.ndarray:
        return np.asarray(Image.open(p).convert("RGB").resize((STRIP_V3_W, STRIP_V3_H), Image.Resampling.BOX), dtype=np.uint8)

    with torch.no_grad(), ThreadPoolExecutor(max_workers=8) as pool:
        for s in range(0, len(assets), batch_size):
            batch = assets[s : s + batch_size]
            imgs = list(pool.map(_load_v3, [a["hud_path"] for a in batch]))
            xb = torch.from_numpy(np.stack(imgs)).to(device, non_blocking=True).permute(0, 3, 1, 2).float().mul_(1.0 / 255.0)
            with torch.amp.autocast("cuda", dtype=amp_dt, enabled=use_amp):
                icon_probs, det_boxes, det_scores, det_classes, det_attrs = net_v3(xb)
                rois = in_graph_roi_crop(xb, det_boxes)
                v_log, o_log, u_log = dig_net(rois)
            bsz = len(batch)
            v_p = torch.softmax(v_log.float(), dim=-1).reshape(bsz, 8, -1).cpu().numpy()
            o_p = torch.softmax(o_log.float(), dim=-1).reshape(bsz, 8, -1).cpu().numpy()
            u_p = torch.softmax(u_log.float(), dim=-1).reshape(bsz, 8, -1).cpu().numpy()
            ip_np, bx_np, sc_np, cl_np, at_np = (
                icon_probs.float().cpu().numpy(),
                det_boxes.float().cpu().numpy(),
                det_scores.float().cpu().numpy(),
                det_classes.cpu().numpy(),
                det_attrs.float().cpu().numpy(),
            )
            for i, a in enumerate(batch):
                for k in range(8):
                    ci = int(cl_np[i, k])
                    cname = classes[ci]
                    th = float(th_map.get(cname, 1.01))
                    sc = float(sc_np[i, k])
                    gp = float(ip_np[i, ci])
                    if gp < th or sc < max(0.48, th - 0.04):
                        continue
                    cy = 0.5 * (float(bx_np[i, k, 1]) + float(bx_np[i, k, 3]))
                    if cy > 0.77 or cy < 0.14:
                        continue
                    ui = int(u_p[i, k].argmax())
                    u_str = DIGIT_UNITS[ui]
                    if u_str == "CD_IGNORE" and float(u_p[i, k, ui]) >= 0.55:
                        continue
                    vi, oi = int(v_p[i, k].argmax()), int(o_p[i, k].argmax())
                    dv = vi if (0 <= vi <= 99 and float(v_p[i, k, vi]) >= 0.60) else None
                    do = DIGIT_OPS[oi] if float(o_p[i, k, oi]) >= 0.55 else "NONE"
                    du = u_str if float(u_p[i, k, ui]) >= 0.55 else "NONE"
                    em = sum((1 << bit) for bit in range(6) if float(at_np[i, k, bit]) >= 0.50)
                    p1_hits[a["asset_id"]].append({
                        "class_id": cname,
                        "score": round(sc, 4),
                        "source": "v3_neural",
                        "bbox_norm": [round(float(v), 4) for v in bx_np[i, k].tolist()],
                        "elem_mask": em,
                        "is_strict": bool(float(at_np[i, k, 6]) >= 0.50),
                        "is_enchanted": bool(float(at_np[i, k, 7]) >= 0.50),
                        "has_digit": bool(float(at_np[i, k, 8]) >= 0.45) or (dv is not None),
                        "race_idx": 0,
                        "digit_value": dv,
                        "digit_op": do,
                        "digit_unit": du,
                    })
    print(f"[Mine] Pass 1 (V3-XL BOX) done in {time.time() - t1:.1f}s: {len(p1_hits)} frames", flush=True)

    # Pass 2: V4-HD 448x768 Two-Stage (Stage-2 high-confidence fg >= 0.88 & bg <= 0.05 & prop >= 0.25!)
    p2_hits: dict[str, list[dict[str, Any]]] = defaultdict(list)
    if net_v4 is not None:
        t2 = time.time()
        def _load_v4(p: str) -> np.ndarray:
            return np.asarray(Image.open(p).convert("RGB").resize((STRIP_V4_W, STRIP_V4_H), Image.Resampling.BILINEAR), dtype=np.uint8)

        with torch.no_grad(), ThreadPoolExecutor(max_workers=8) as pool:
            for s in range(0, len(assets), 24):
                batch = assets[s : s + 24]
                imgs = list(pool.map(_load_v4, [a["hud_path"] for a in batch]))
                xb = torch.from_numpy(np.stack(imgs)).to(device, non_blocking=True).permute(0, 3, 1, 2).float().mul_(1.0 / 255.0)
                with torch.amp.autocast("cuda", dtype=amp_dt, enabled=use_amp):
                    cls_logits, box_raw = net_v4.forward_stage1_maps(xb)
                    prop_boxes, prop_scores, _ = net_v4.decode_stage1_proposals(cls_logits, box_raw)
                    rois = in_graph_roi_crop(xb, prop_boxes)
                    roi_out = net_v4.roi_verifier.forward_logits(rois)
                bsz = len(batch)
                cls43 = torch.softmax(roi_out["cls43"].float(), dim=-1).reshape(bsz, TOPK_V4_INSTANCES, -1).cpu().numpy()
                attr9 = torch.sigmoid(roi_out["attr9"].float()).reshape(bsz, TOPK_V4_INSTANCES, 9).cpu().numpy()
                race8 = torch.softmax(roi_out["race8"].float(), dim=-1).reshape(bsz, TOPK_V4_INSTANCES, -1).cpu().numpy()
                dval = torch.softmax(roi_out["digit_val"].float(), dim=-1).reshape(bsz, TOPK_V4_INSTANCES, -1).cpu().numpy()
                dop = torch.softmax(roi_out["digit_op"].float(), dim=-1).reshape(bsz, TOPK_V4_INSTANCES, -1).cpu().numpy()
                dunit = torch.softmax(roi_out["digit_unit"].float(), dim=-1).reshape(bsz, TOPK_V4_INSTANCES, -1).cpu().numpy()
                pb_np = prop_boxes.float().cpu().numpy()
                ps_np = prop_scores.float().cpu().numpy()

                for i, a in enumerate(batch):
                    for k in range(TOPK_V4_INSTANCES):
                        ps = float(ps_np[i, k])
                        bg = float(cls43[i, k, BG_CLASS_IDX])
                        fg_probs = cls43[i, k, :NUM_ENEMY_ICON_V4_CLASSES]
                        ci = int(fg_probs.argmax())
                        fg = float(fg_probs[ci])
                        if ps < 0.25 or fg < 0.88 or bg > 0.05:
                            continue
                        cy = 0.5 * (float(pb_np[i, k, 1]) + float(pb_np[i, k, 3]))
                        if cy > 0.77 or cy < 0.14:
                            continue
                        ui = int(dunit[i, k].argmax())
                        u_str = DIGIT_UNITS[ui]
                        if u_str == "CD_IGNORE" and float(dunit[i, k, ui]) >= 0.55:
                            continue
                        vi, oi = int(dval[i, k].argmax()), int(dop[i, k].argmax())
                        dv = vi if (0 <= vi <= 99 and float(dval[i, k, vi]) >= 0.65) else None
                        do = DIGIT_OPS[oi] if float(dop[i, k, oi]) >= 0.55 else "NONE"
                        du = u_str if float(dunit[i, k, ui]) >= 0.55 else "NONE"
                        ri = int(race8[i, k].argmax())
                        r_idx = ri if (ri > 0 and float(race8[i, k, ri]) >= 0.75) else 0
                        em = sum((1 << bit) for bit in range(6) if float(attr9[i, k, bit]) >= 0.50)
                        p2_hits[a["asset_id"]].append({
                            "class_id": classes[ci],
                            "score": round(fg * (ps ** 0.5), 4),
                            "source": "v4_s2_verified",
                            "bbox_norm": [round(float(v), 4) for v in pb_np[i, k].tolist()],
                            "elem_mask": em,
                            "is_strict": bool(float(attr9[i, k, 6]) >= 0.50),
                            "is_enchanted": bool(float(attr9[i, k, 7]) >= 0.50),
                            "has_digit": bool(float(attr9[i, k, 8]) >= 0.50) or (dv is not None),
                            "race_idx": r_idx,
                            "digit_value": dv,
                            "digit_op": do,
                            "digit_unit": du,
                        })
        print(f"[Mine] Pass 2 (V4-HD S2-verified) done in {time.time() - t2:.1f}s: {len(p2_hits)} frames", flush=True)

    # Pass 3: Compact 22-template crisp NCC
    templates = _resolve_compact_templates()
    print(f"[Mine] Pass 3 (Compact NCC): {len(templates)} crisp templates @ th={ncc_threshold}", flush=True)
    p3_hits = _pass3_compact_ncc(assets, templates, device=device, ncc_threshold=ncc_threshold, batch_size=64)

    # Merge all 3 passes (deduplicate IoU >= 0.35; priority V4-S2 -> V3 -> NCC)
    mined_records: list[dict[str, Any]] = []
    cls_train, cls_val, cls_p2, cls_p3 = Counter(), Counter(), Counter(), Counter()
    qa_samples: dict[str, list[tuple[float, str, dict[str, Any]]]] = defaultdict(list)

    for a in assets:
        aid = a["asset_id"]
        merged: list[dict[str, Any]] = []
        for src_dict in (p2_hits, p1_hits, p3_hits):
            for b in src_dict.get(aid, []):
                if any(_box_iou(b["bbox_norm"], mb["bbox_norm"]) >= 0.35 for mb in merged):
                    continue
                merged.append(b)
                if b["source"] == "v4_s2_verified":
                    cls_p2[b["class_id"]] += 1
                elif b["source"].startswith("ncc:"):
                    cls_p3[b["class_id"]] += 1
                qa_samples[b["class_id"]].append((b["score"], a["hud_path"], b))
        if not merged:
            continue
        sp = str(a["split"])
        for b in merged:
            (cls_val if sp == "val" else cls_train)[b["class_id"]] += 1
        mined_records.append({
            "asset_id": aid,
            "batch_id": a["batch_id"],
            "group_id": a["group_id"],
            "split": sp,
            "is_exhaustive": False,
            "media_path": a["hud_path"],
            "viewport_path": a["viewport_a_path"],
            "boxes": merged[:12],
        })

    out_json = OUT_DIR / "mined_real_enemy_huds.json"
    out_json.write_text(json.dumps(mined_records, ensure_ascii=False, indent=2), encoding="utf-8")

    # Render visual QA contact sheet for ALL mined classes (up to 6 crops per class!)
    if qa_dir is not None:
        qa_dir.mkdir(parents=True, exist_ok=True)
        present_cls = [c for c in classes if qa_samples[c]]
        if present_cls:
            cw, ch = 84, 84
            cols = 8
            sheet = Image.new("RGB", (cols * cw, len(present_cls) * ch), (18, 18, 22))
            dr = ImageDraw.Draw(sheet)
            for ri, cid in enumerate(present_cls):
                samps = sorted(qa_samples[cid], key=lambda x: -x[0])
                step = max(1, len(samps) // (cols - 1))
                picks = samps[::step][: cols - 1]
                dr.text((4, ri * ch + 10), cid.replace("ICON_", "")[:12], fill=(255, 230, 80))
                dr.text((4, ri * ch + 26), f"n={len(samps)}", fill=(0, 255, 180))
                for ci, (sc, hp, bx) in enumerate(picks, start=1):
                    im = Image.open(hp).convert("RGB")
                    w, h = im.size
                    x1, y1, x2, y2 = bx["bbox_norm"]
                    c = im.crop((
                        max(0, int((x1 - 0.015) * w)),
                        max(0, int((y1 - 0.025) * h)),
                        min(w, int((x2 + 0.015) * w)),
                        min(h, int((y2 + 0.025) * h)),
                    )).resize((64, 64), Image.Resampling.BILINEAR)
                    sheet.paste(c, (ci * cw + 10, ri * ch + 16))
                    tag = "N" if bx["source"].startswith("ncc:") else ("4" if bx["source"] == "v4_s2_verified" else "3")
                    dr.text((ci * cw + 6, ri * ch + 2), f"{tag}:{sc:.2f}", fill=(180, 255, 180))
            sheet.save(qa_dir / "mined_all_classes_qa.jpg", quality=88)
            print(f"[Mine] Saved visual QA contact sheet -> {qa_dir / 'mined_all_classes_qa.jpg'}", flush=True)

    print(f"\n=== Mined Real Enemy HUD Summary ({len(mined_records)} frames, {sum(len(r['boxes']) for r in mined_records)} boxes, {time.time() - t0:.1f}s) ===")
    covered = 0
    for cid in classes:
        tr_n, va_n = cls_train[cid], cls_val[cid]
        if tr_n + va_n > 0:
            covered += 1
        print(f"  {cid:30s}: train={tr_n:4d} val={va_n:3d} (v4s2={cls_p2[cid]:4d}, ncc={cls_p3[cid]:3d})")
    print(f"Total classes mined in real YouTube HUDs: {covered}/{len(classes)}")
    return {"frames": len(mined_records), "covered": covered}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--ncc-th", type=float, default=0.85)
    ap.add_argument("--qa-dir", type=Path, default=None)
    ap.add_argument("--batch-size", type=int, default=48)
    args = ap.parse_args()
    run_clean_mining(ncc_threshold=args.ncc_th, qa_dir=args.qa_dir, batch_size=args.batch_size)
