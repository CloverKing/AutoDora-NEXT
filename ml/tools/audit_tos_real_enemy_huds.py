#!/usr/bin/env python3
"""
Audit All Local Real ToS Battle Enemy HUDs Across All 42 Official Icon Classes
==============================================================================
Scans every real battle HUD strip registered in `backups/corpus_lake/tos/corpus_registry.sqlite`
(strictly respecting `split_locks`, NEVER leaking `golden_holdout` into train mining!) using the
verified `42/42` zero-FP `#3 EnemyIconNetV3-XL` + `#4 IconDigitRoIHead-XL` on GPU/CPU to produce:

  1. Exact per-class detection counts across all 42 `ENEMY_ICON_V3_CLASSES` (broken down by
     `train` / `val` / `golden_holdout`, strict calibrated zero-FP hits vs `>= 0.45` candidates).
  2. Multi-enemy concurrency histogram (`0, 1, 2, 3, 4, 5+` simultaneous verified icons per frame).
  3. Element bitmask, strict/enchanted, and numeric (`0..99` + `>=/=/<=` + `COM/NUM/STEP`) coverage.
  4. Prioritized YouTube 1080p download gap list (`Tier 0 = 0 real hits`, `Tier 1 = 1..9 hits`,
     `Tier 2 = 10..29 hits`, `Tier 3 = 30+ hits`).
  5. Writes:
       - `ml/datasets/phase4_v4/real_enemy_hud_audit.json`
       - `ml/datasets/phase4_v4/mined_real_enemy_huds.json` (clean non-golden mined candidates!)
"""

from __future__ import annotations

from collections import Counter, defaultdict
import json
from pathlib import Path
import sys
import time
from typing import Any

import numpy as np
from PIL import Image
import torch
import torch.nn.functional as F

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from ml.enemy_icon_v3_arch import EnemyIconNetV3XL, STRIP_V3_H, STRIP_V3_W  # noqa: E402
from ml.enemy_icon_v4_arch import in_graph_roi_crop  # noqa: E402
from ml.icon_digit_arch import IconDigitRoIHeadXL  # noqa: E402
from ml.tools.corpus_registry import CorpusRegistry  # noqa: E402
from ml.tools.v3_annotator.schema_v3 import DIGIT_OPS, DIGIT_UNITS, ENEMY_ICON_V3_CLASSES  # noqa: E402

ASSETS_MODELS = REPO_ROOT / "android" / "app" / "src" / "main" / "assets" / "models"
OUT_DIR = REPO_ROOT / "ml" / "datasets" / "phase4_v4"

CLASS_ZH_HINT: dict[str, str] = {
    "ICON_PUZZLE": "拼图盾(普通/严格/强化/指定属)",
    "ICON_EXACT_COMBO": "首消指定C盾",
    "ICON_MIN_COMBO": "≥NC高康盾",
    "ICON_MAX_COMBO": "≤NC限康盾",
    "ICON_EQUAL_COMBO": "双属/三属同C盾",
    "ICON_NO_CASCADE": "禁天降/无落珠",
    "ICON_ANTI_FIRST_WAVE": "反首消指定属",
    "ICON_FORBID_ALL": "禁消指定属",
    "ICON_FIVE_ELEMENTS": "五属盾/五属强化盾",
    "ICON_THREE_ELEMENTS": "三属/多属同消盾",
    "ICON_ENCHANTED_BREAKTHROUGH": "强化突破/指定强化盾",
    "ICON_CROSS_SHIELD": "十字盾",
    "ICON_FORBID_CROSS": "十之诅咒/禁十字",
    "ICON_L_SHAPE": "L字盾",
    "ICON_T_SHAPE": "T字盾",
    "ICON_SQUARE_2X2": "田字2x2盾",
    "ICON_SQUARE_3X3": "正方3x3盾",
    "ICON_DIGITAL_COUNT": "首消指定粒数盾",
    "ICON_MAX_ELEM_ORBS": "指定属≤N粒盾",
    "ICON_FULL_BOARD_CLEAR": "首消全版盾",
    "ICON_CLEAR_ALL_ELEMENT": "首消全指定属盾",
    "ICON_ORB_PROTECTION": "护珠/留底≥1盾",
    "ICON_RACE_SHIELD": "7种族符石盾",
    "ICON_UNMATCHABLE": "属性禁咒",
    "ICON_STEP_LIMIT": "步数限制盾",
    "ICON_TRAFFIC_LIGHT": "红绿灯/起结有序",
    "ICON_CHAR_ORB_TERRAIN": "角色符石地形",
    "ICON_STARTING_BUOY": "起动浮标",
    "ICON_BURNING_TRAIL": "燃烧轨迹/地形",
    "ICON_CORROSION_TRAIL": "黏腐/腐蚀轨迹",
    "ICON_MONOCHROME_DISGUISE": "黑白伪装",
    "ICON_COLUMN_CLEAR": "纵横轮转/每列消除",
    "ICON_LUMINOUS": "流光符石盾",
    "ICON_WEAKENED_FORBID": "禁消弱化珠",
    "ICON_ORB_GROUP_SIZE": "仅限≥N消盾",
    "ICON_WAVE1_KIND": "首消种类盾",
    "ICON_ELEM_BURST": "属性暴劫盾",
    "ICON_ODD_EVEN_COMBO": "奇偶康盾",
    "ICON_ELECTRIFIED_HINT": "电击符石提示",
    "ICON_FROZEN_PETRIFIED_HINT": "冻结/石化提示",
    "ICON_WEATHERED_BOMB_HINT": "风化/炸弹提示",
    "ICON_TERRAIN_HAZARD_HINT": "特殊地形危害提示",
}


def run_audit(batch_size: int = 32) -> dict[str, Any]:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

    meta = json.loads((ASSETS_MODELS / "enemy_icon_meta.json").read_text(encoding="utf-8"))
    classes = list(meta.get("classes") or ENEMY_ICON_V3_CLASSES)
    th_map = meta["class_thresholds"]

    v3_ckpt = REPO_ROOT / "ml" / "base_checkpoints" / "tos_enemy_icon_v3_base_v1.pt"
    if not v3_ckpt.is_file():
        v3_ckpt = REPO_ROOT / "ml" / "runs" / "enemy_icon_v3" / "enemy_icon_v3_best.pt"
    dig_ckpt = REPO_ROOT / "ml" / "runs" / "icon_digit_v3" / "icon_digit_v3_best.pt"

    net = EnemyIconNetV3XL().to(device).eval()
    ck = torch.load(v3_ckpt, map_location="cpu", weights_only=True)
    net.load_state_dict(ck["model_state"])

    dig_net = IconDigitRoIHeadXL().to(device).eval()
    dck = torch.load(dig_ckpt, map_location="cpu", weights_only=True)
    dig_net.load_state_dict(dck["model_state"])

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
    assets = [dict(r) for r in rows if Path(r["hud_path"]).is_file()]

    # Also include existing human-verified real boxes from enemy_strips_manifest.json for complete accounting
    existing_real_boxes = Counter()
    m_path = REPO_ROOT / "ml" / "datasets" / "phase4_v3" / "enemy_strips_manifest.json"
    if m_path.is_file():
        for rec in json.loads(m_path.read_text(encoding="utf-8")):
            src = str(rec.get("source", "") + " " + rec.get("video_id", "") + " " + rec.get("media_path", "")).lower()
            is_syn = ("synth" in src) or ("phase4_v3" in src and "strip_" in src)
            if not is_syn and rec.get("split") == "train":
                for b in rec.get("boxes", []):
                    if not b.get("is_hard_negative") and not b.get("is_ignore_region"):
                        existing_real_boxes[b.get("class_id", "")] += 1

    strict_train = Counter()
    strict_val = Counter()
    strict_golden = Counter()
    cand45_all = Counter()
    strict_videos: dict[str, set[str]] = defaultdict(set)
    multi_hist = Counter()
    elem_bit_hits = Counter()
    strict_flag_hits = 0
    ench_flag_hits = 0
    digit_hits = 0
    cd_vetoed = 0
    mined_records: list[dict[str, Any]] = []

    with torch.no_grad():
        for s in range(0, len(assets), batch_size):
            batch = assets[s : s + batch_size]
            imgs = []
            for a in batch:
                im = Image.open(a["hud_path"]).convert("RGB").resize((STRIP_V3_W, STRIP_V3_H), Image.Resampling.BOX)
                imgs.append(np.asarray(im, dtype=np.uint8))
            xb = torch.from_numpy(np.stack(imgs, axis=0)).to(device).permute(0, 3, 1, 2).float().mul_(1.0 / 255.0)
            icon_probs, det_boxes, det_scores, det_classes, det_attrs = net(xb)

            # Verify numeric & CD_IGNORE via #4 IconDigitRoIHeadXL on all top-8 boxes in parallel!
            rois = in_graph_roi_crop(xb, det_boxes)
            v_log, o_log, u_log = dig_net(rois)
            bsz = len(batch)
            v_p = torch.softmax(v_log, dim=-1).reshape(bsz, 8, -1).cpu().numpy()
            o_p = torch.softmax(o_log, dim=-1).reshape(bsz, 8, -1).cpu().numpy()
            u_p = torch.softmax(u_log, dim=-1).reshape(bsz, 8, -1).cpu().numpy()

            ip_np = icon_probs.cpu().numpy()
            bx_np = det_boxes.cpu().numpy()
            sc_np = det_scores.cpu().numpy()
            cl_np = det_classes.cpu().numpy()
            at_np = det_attrs.cpu().numpy()

            for i, a in enumerate(batch):
                sp = str(a["split"])
                gid = str(a["group_id"])
                for ci, cname in enumerate(classes):
                    if float(ip_np[i, ci]) >= 0.45:
                        cand45_all[cname] += 1

                frame_boxes: list[dict[str, Any]] = []
                for k in range(8):
                    ci = int(cl_np[i, k])
                    cname = classes[ci]
                    th = float(th_map.get(cname, 1.01))
                    sc = float(sc_np[i, k])
                    gp = float(ip_np[i, ci])
                    if gp < th or sc < max(0.45, th - 0.04):
                        continue
                    # Ignore monster-foot / team portrait zone (`cy > 0.76` of strip ~ yScreen > 0.34)
                    cy = 0.5 * (float(bx_np[i, k, 1]) + float(bx_np[i, k, 3]))
                    if cy > 0.77:
                        continue
                    ui = int(u_p[i, k].argmax())
                    u_str = DIGIT_UNITS[ui]
                    if u_str == "CD_IGNORE" and float(u_p[i, k, ui]) >= 0.55:
                        cd_vetoed += 1
                        continue

                    vi = int(v_p[i, k].argmax())
                    oi = int(o_p[i, k].argmax())
                    dv = vi if (0 <= vi <= 99 and float(v_p[i, k, vi]) >= 0.60) else None
                    do = DIGIT_OPS[oi] if float(o_p[i, k, oi]) >= 0.55 else "NONE"
                    du = u_str if float(u_p[i, k, ui]) >= 0.55 else "NONE"

                    em = 0
                    for bit in range(6):
                        if float(at_np[i, k, bit]) >= 0.50:
                            em |= 1 << bit
                            elem_bit_hits[bit] += 1
                    is_st = bool(float(at_np[i, k, 6]) >= 0.50)
                    is_en = bool(float(at_np[i, k, 7]) >= 0.50)
                    has_d = bool(float(at_np[i, k, 8]) >= 0.45) or (dv is not None)
                    if is_st:
                        strict_flag_hits += 1
                    if is_en:
                        ench_flag_hits += 1
                    if dv is not None:
                        digit_hits += 1

                    if sp == "golden_holdout":
                        strict_golden[cname] += 1
                    elif sp == "val":
                        strict_val[cname] += 1
                    else:
                        strict_train[cname] += 1
                    strict_videos[cname].add(gid)

                    frame_boxes.append(
                        {
                            "class_id": cname,
                            "score": round(sc, 4),
                            "bbox_norm": [round(float(v), 4) for v in bx_np[i, k].tolist()],
                            "elem_mask": em,
                            "is_strict": is_st,
                            "is_enchanted": is_en,
                            "has_digit": has_d,
                            "digit_value": dv,
                            "digit_op": do,
                            "digit_unit": du,
                        }
                    )

                n_det = len(frame_boxes)
                multi_hist[str(n_det if n_det < 5 else "5+")] += 1
                if sp != "golden_holdout" and frame_boxes:
                    mined_records.append(
                        {
                            "asset_id": a["asset_id"],
                            "batch_id": a["batch_id"],
                            "group_id": gid,
                            "split": sp,
                            "media_path": a["hud_path"],
                            "viewport_path": a["viewport_a_path"],
                            "boxes": frame_boxes,
                        }
                    )

    per_class: list[dict[str, Any]] = []
    tier0_zero, tier1_low, tier2_mid, tier3_rich = [], [], [], []
    for cname in classes:
        tr_n = strict_train[cname]
        va_n = strict_val[cname]
        go_n = strict_golden[cname]
        tot_n = tr_n + va_n + go_n
        ex_n = existing_real_boxes[cname]
        v_cnt = len(strict_videos[cname])
        row = {
            "class_id": cname,
            "zh": CLASS_ZH_HINT.get(cname, ""),
            "existing_manifest_real": ex_n,
            "mined_train_strict": tr_n,
            "mined_val_strict": va_n,
            "mined_golden_strict": go_n,
            "mined_total_strict": tot_n,
            "distinct_videos": v_cnt,
            "cand_ge_045": cand45_all[cname],
        }
        per_class.append(row)
        if tot_n + ex_n == 0:
            tier0_zero.append(row)
        elif tot_n + ex_n < 10:
            tier1_low.append(row)
        elif tot_n + ex_n < 30:
            tier2_mid.append(row)
        else:
            tier3_rich.append(row)

    report = {
        "scanned_real_huds": len(assets),
        "elapsed_sec": round(time.time() - t0, 1),
        "mined_positive_frames_non_golden": len(mined_records),
        "total_strict_boxes_mined": sum(len(r["boxes"]) for r in mined_records),
        "multi_enemy_frame_histogram": dict(sorted(multi_hist.items())),
        "attribute_counts": {
            "elem_bits": {str(k): v for k, v in sorted(elem_bit_hits.items())},
            "is_strict_hits": strict_flag_hits,
            "is_enchanted_hits": ench_flag_hits,
            "digit_value_hits": digit_hits,
            "cd_vetoed": cd_vetoed,
        },
        "summary_tiers": {
            "tier0_zero_real": len(tier0_zero),
            "tier1_low_1_to_9": len(tier1_low),
            "tier2_mid_10_to_29": len(tier2_mid),
            "tier3_rich_ge_30": len(tier3_rich),
        },
        "tier0_zero_classes": [r["class_id"] for r in tier0_zero],
        "tier1_low_classes": [(r["class_id"], r["mined_total_strict"] + r["existing_manifest_real"]) for r in tier1_low],
        "per_class": per_class,
    }

    (OUT_DIR / "real_enemy_hud_audit.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT_DIR / "mined_real_enemy_huds.json").write_text(json.dumps(mined_records, ensure_ascii=False, indent=2), encoding="utf-8")

    print(
        f"========================================================================\n"
        f"[Real ToS Enemy HUD Audit] scanned={len(assets):,} real HUDs in {report['elapsed_sec']}s\n"
        f"  mined non-golden positive frames={len(mined_records):,} | total verified boxes={report['total_strict_boxes_mined']:,} | cd_vetoed={cd_vetoed}\n"
        f"  multi-icon frames histogram: {report['multi_enemy_frame_histogram']}\n"
        f"  attrs: strict={strict_flag_hits}, enchanted={ench_flag_hits}, digits={digit_hits}, elem_bits={dict(sorted(elem_bit_hits.items()))}\n"
        f"  TIERS: Rich(>=30)={len(tier3_rich)} | Mid(10..29)={len(tier2_mid)} | Low(1..9)={len(tier1_low)} | ZERO(0)={len(tier0_zero)}\n"
        f"========================================================================",
        flush=True,
    )
    print("\n--- TIER 3: RICH (>=30 real hits) ---")
    for r in sorted(tier3_rich, key=lambda x: -(x["mined_total_strict"] + x["existing_manifest_real"])):
        print(f"  {r['class_id']:28s} total={r['mined_total_strict']+r['existing_manifest_real']:4d} (tr={r['mined_train_strict']:3d} va={r['mined_val_strict']:3d} vid={r['distinct_videos']:2d}) | {r['zh']}")
    print("\n--- TIER 2: MID (10..29 real hits) ---")
    for r in sorted(tier2_mid, key=lambda x: -(x["mined_total_strict"] + x["existing_manifest_real"])):
        print(f"  {r['class_id']:28s} total={r['mined_total_strict']+r['existing_manifest_real']:4d} (tr={r['mined_train_strict']:3d} va={r['mined_val_strict']:3d} vid={r['distinct_videos']:2d}) | {r['zh']}")
    print("\n--- TIER 1: LOW (1..9 real hits -> SUPPLEMENT VIA YT) ---")
    for r in sorted(tier1_low, key=lambda x: -(x["mined_total_strict"] + x["existing_manifest_real"])):
        print(f"  {r['class_id']:28s} total={r['mined_total_strict']+r['existing_manifest_real']:4d} (tr={r['mined_train_strict']:3d} va={r['mined_val_strict']:3d} cand45={r['cand_ge_045']:3d}) | {r['zh']}")
    print("\n--- TIER 0: ZERO REAL HITS (0 -> PRIORITY YT DOWNLOAD!) ---")
    for r in tier0_zero:
        print(f"  {r['class_id']:28s} total=   0 (cand45={r['cand_ge_045']:3d}) | {r['zh']}")
    return report


if __name__ == "__main__":
    run_audit()
