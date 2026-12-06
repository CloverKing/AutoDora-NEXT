#!/usr/bin/env python3
"""
Phase 6B Offline OCR Stress Benchmark (1:1 Android PaddleOcrOnnxEngine Mirror)
==============================================================================
Evaluates `ch_PP-OCRv5_rec_mobile.onnx` (`15.86 MiB`) vs `ch_PP-OCRv5_rec_server.onnx`
(`80.66 MiB`) and the current two-tier cascade (`mobile + server`) across ALL real ToS
enemy long-press popups & Stage Info screenshots:
  - Tier A: 23 full-res (1080x2400) live captures (bright white, yellow, red Phase, grey bypassed)
  - Tier B: 15 real Xiaomi 15 recordings (576x1280)
  - Tier C: 66 multi-resolution YouTube battle popups (270x480 .. 1072x1920)

Controlled ablations:
  1. Channel order: RGB (`bgr=False`, current Android) vs BGR (`bgr=True`, PaddleOCR native)
  2. Resize geometry: stretch-to-16x (current Android) vs aspect-preserving + right-pad
  3. Dim greyed-out line contrast lift (on `p95Lum < 165` only; color stats stay on raw ROI)
  4. Domain CTC prior strength (`1.00`, `0.80`, `0.65`, `0.50`)
  5. Width-bucketed mini-batching vs batch=1 sequential latency (4T CPU)
  6. Downstream ToS skill bracket `【...】` & `tos_enemy_skill_rules_v2.json` rule-match parity
"""

from __future__ import annotations

import json
import math
import re
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import numpy as np
import onnxruntime as ort
from PIL import Image
from scipy import ndimage

REPO_ROOT = Path(__file__).resolve().parents[2]
OCR_DIR = REPO_ROOT / "android" / "app" / "src" / "main" / "assets" / "ocr"
ASSETS_DIR = REPO_ROOT / "android" / "app" / "src" / "main" / "assets"

DET_ONNX = OCR_DIR / "ch_PP-OCRv5_det_mobile.onnx"
REC_MOBILE_ONNX = OCR_DIR / "ch_PP-OCRv5_rec_mobile.onnx"
_REC_SERVER_BACKUP = REPO_ROOT / "backups" / "offline_ocr_tools" / "ch_PP-OCRv5_rec_server.onnx"
REC_SERVER_ONNX = (OCR_DIR / "ch_PP-OCRv5_rec_server.onnx") if (OCR_DIR / "ch_PP-OCRv5_rec_server.onnx").is_file() else _REC_SERVER_BACKUP
DICT_PATH = OCR_DIR / "ppocrv5_dict.txt"
DOMAIN_CHARS_PATH = OCR_DIR / "tos_domain_chars.txt"
RULES_V2_PATH = ASSETS_DIR / "tos_enemy_skill_rules_v2.json"

DET_MAX_SIDE = 736
REC_IMG_H = 48


def _make_session(path: Path, threads: int = 4) -> ort.InferenceSession:
    so = ort.SessionOptions()
    so.intra_op_num_threads = threads
    so.inter_op_num_threads = 1
    so.enable_mem_pattern = False
    return ort.InferenceSession(str(path), sess_options=so, providers=["CPUExecutionProvider"])


def _load_vocab(rec_sess: ort.InferenceSession) -> list[str]:
    meta = rec_sess.get_modelmeta().custom_metadata_map
    raw = meta.get("character", "")
    if not raw.strip() and DICT_PATH.is_file():
        raw = DICT_PATH.read_text(encoding="utf-8")
    chars = [line.rstrip("\r") for line in raw.splitlines()]
    return ["blank"] + chars + [" "]


def _build_domain_mask(vocab: list[str]) -> np.ndarray:
    dom_chars = set(
        line for line in DOMAIN_CHARS_PATH.read_text(encoding="utf-8").splitlines() if len(line) == 1
    )
    mask = np.zeros((len(vocab),), dtype=bool)
    for i, tok in enumerate(vocab):
        mask[i] = (i == 0) or (tok == "blank") or (tok == " ") or (len(tok) == 1 and tok in dom_chars)
    return mask


def _find_tight_dark_card(rgb: np.ndarray, coarse: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    h, w, _ = rgb.shape
    x0 = max(0, min(w - 1, coarse[0]))
    y0 = max(0, min(h - 1, coarse[1]))
    x1 = max(min(x0 + 1, w), min(w, coarse[2]))
    y1 = max(min(y0 + 1, h), min(h, coarse[3]))
    sw, sh = x1 - x0, y1 - y0
    if sw < 96 or sh < 96:
        return (x0, y0, x1, y1)
    step_y = max(2, sh // 140)
    step_x = max(2, sw // 100)
    sub = rgb[y0:y1:step_y, x0:x1:step_x]
    n_rows, n_cols, _ = sub.shape
    if n_rows < 12 or n_cols < 12:
        return (x0, y0, x1, y1)
    r = sub[:, :, 0].astype(np.int32)
    g = sub[:, :, 1].astype(np.int32)
    b = sub[:, :, 2].astype(np.int32)
    max_ch = np.maximum(np.maximum(r, g), b)
    min_ch = np.minimum(np.minimum(r, g), b)
    chroma = max_ch - min_ch
    lum = (r * 30 + g * 59 + b * 11) // 100
    is_dark = (lum <= 64) & (chroma <= 44)
    is_fg = (~is_dark) & ((lum >= 82) | (max_ch >= 110))
    row_dark = is_dark.sum(axis=1) >= (n_cols * 48) // 100
    dark_cnt = int(row_dark.sum())
    if dark_cnt < 6:
        return (x0, y0, x1, y1)
    row_txt = row_dark & (is_fg.sum(axis=1) >= max(2, n_cols // 30))
    col_hits = is_dark[row_dark].sum(axis=0)

    # Longest contiguous run with <=2 row gap
    best_s, best_e, best_len = -1, -1, 0
    ri = 0
    while ri < n_rows:
        if not row_dark[ri]:
            ri += 1
            continue
        s, e, gap, k = ri, ri, 0, ri + 1
        while k < n_rows:
            if row_dark[k]:
                e = k
                gap = 0
            else:
                gap += 1
                if gap > 2:
                    break
            k += 1
        if e - s + 1 > best_len:
            best_len = e - s + 1
            best_s, best_e = s, e
        ri = e + 1
    if best_s < 0 or best_len * step_y < 72:
        return (x0, y0, x1, y1)
    txt_rows = [i for i in range(best_s, best_e + 1) if row_txt[i]]
    if not txt_rows:
        return (x0, y0, x1, y1)
    pad_y = max(24, (sh * 45) // 1000)
    pad_x = max(16, (sw * 25) // 1000)
    card_top = max(y0, y0 + best_s * step_y)
    card_bot = min(y1, y0 + (best_e + 1) * step_y)
    tight_top = max(y0, min(y1 - 64, max(card_top, y0 + txt_rows[0] * step_y - pad_y)))
    tight_bot = max(tight_top + 64, min(y1, min(card_bot, y0 + (txt_rows[-1] + 1) * step_y + pad_y)))
    min_col = max(3, (dark_cnt * 35) // 100)
    valid_cols = np.where(col_hits >= min_col)[0]
    if len(valid_cols) >= 2 and (valid_cols[-1] - valid_cols[0]) >= n_cols // 2:
        tight_l = max(x0, min(x1 - 96, x0 + int(valid_cols[0]) * step_x - pad_x))
        tight_r = max(tight_l + 96, min(x1, x0 + (int(valid_cols[-1]) + 1) * step_x + pad_x))
    else:
        tight_l, tight_r = x0, x1
    if tight_r - tight_l < 96 or tight_bot - tight_top < 72:
        return (x0, y0, x1, y1)
    return (int(tight_l), int(tight_top), int(tight_r), int(tight_bot))


def _sample_fg_stats(rgb: np.ndarray, box: tuple[int, int, int, int]) -> dict[str, Any]:
    h, w, _ = rgb.shape
    x0 = max(0, min(w - 1, box[0]))
    y0 = max(0, min(h - 1, box[1]))
    x1 = max(x0 + 1, min(w, box[2]))
    y1 = max(y0 + 1, min(h, box[3]))
    bw, bh = x1 - x0, y1 - y0
    if bw < 8 or bh < 8:
        return {"p50": 220, "p95": 250, "is_grey": False}
    sx = max(1, bw // 32)
    sy = max(1, bh // 12)
    sub = rgb[y0:y1:sy, x0:x1:sx]
    r = sub[:, :, 0].astype(np.int32).ravel()
    g = sub[:, :, 1].astype(np.int32).ravel()
    b = sub[:, :, 2].astype(np.int32).ravel()
    max_ch = np.maximum(np.maximum(r, g), b)
    min_ch = np.minimum(np.minimum(r, g), b)
    chroma = max_ch - min_ch
    lum = (r * 30 + g * 59 + b * 11) // 100
    total = len(lum)
    if total < 12:
        return {"p50": 220, "p95": 250, "is_grey": False}
    s_all = np.sort(lum)
    p50 = int(s_all[total // 2])
    p92 = int(s_all[(total * 92) // 100])
    p95 = int(s_all[(total * 95) // 100])
    fg = lum[lum >= 45]
    if len(fg) >= 8:
        s_fg = np.sort(fg)
        fg_p92 = int(s_fg[(len(fg) * 92) // 100])
        fg_p95 = int(s_fg[(len(fg) * 95) // 100])
    else:
        fg_p92, fg_p95 = p92, p95
    eff_p92 = max(p92, fg_p92)
    eff_p95 = max(p95, fg_p95)
    vivid = float(((max_ch >= 130) & (chroma >= 45)).mean())
    ch_sel = chroma[(lum >= 70) | (max_ch >= 85)]
    fg_ch = float(ch_sel.mean()) if len(ch_sel) else 0.0
    is_grey = (len(fg) >= 8) and (p50 < 120) and (75 <= eff_p92 <= 178) and (eff_p95 <= 182) and (vivid < 0.05) and (fg_ch <= 38.0)
    return {"p50": p50, "p95": eff_p95, "is_grey": is_grey}


def _detect_boxes(det_sess: ort.InferenceSession, roi_rgb: np.ndarray, rec_max_w: int = 832) -> list[tuple[int, int, int, int, float]]:
    rh, rw, _ = roi_rgb.shape
    max_side = max(rw, rh)
    scale = 1.0 if max_side <= DET_MAX_SIDE else DET_MAX_SIDE / float(max_side)
    det_w = max(32, int(round((rw * scale) / 32.0)) * 32)
    det_h = max(32, int(round((rh * scale) / 32.0)) * 32)
    resized = roi_rgb if (det_w == rw and det_h == rh) else np.asarray(
        Image.fromarray(roi_rgb).resize((det_w, det_h), Image.Resampling.BILINEAR), dtype=np.uint8
    )
    # Match Android det preprocessing (BGR, ImageNet mean/std)
    bgr = resized[:, :, ::-1].astype(np.float32) / 255.0
    bgr[:, :, 0] = (bgr[:, :, 0] - 0.406) / 0.225
    bgr[:, :, 1] = (bgr[:, :, 1] - 0.456) / 0.224
    bgr[:, :, 2] = (bgr[:, :, 2] - 0.485) / 0.229
    inp = np.transpose(bgr, (2, 0, 1))[None, ...]
    in_name = det_sess.get_inputs()[0].name
    prob = det_sess.run(None, {in_name: inp})[0][0, 0]
    mh, mw = prob.shape
    bw_mask = (prob >= 0.30).astype(np.uint8)
    labels, num_l = ndimage.label(bw_mask)  # default 4-connectivity matching Android BFS
    slices = ndimage.find_objects(labels)
    sx, sy = rw / float(mw), rh / float(mh)
    raw = []
    for li, sl in enumerate(slices, start=1):
        if sl is None:
            continue
        ys, xs = sl
        y, y2 = int(ys.start), int(ys.stop)
        x, x2 = int(xs.start), int(xs.stop)
        w_c, h_c = x2 - x, y2 - y
        area = int((labels[ys, xs] == li).sum())
        if w_c < 2 or h_c < 2 or area < 4:
            continue
        score = float(prob[y:y2, x:x2].mean())
        if score < 0.45:
            continue
        unclip_d = (w_c * h_c * 1.6) / (2.0 * (w_c + h_c))
        px = max(1.5, unclip_d * 1.1)
        py = max(1.0, unclip_d * 0.9)
        ox0 = max(0, min(rw - 1, int(round(max(0.0, x - px) * sx))))
        oy0 = max(0, min(rh - 1, int(round(max(0.0, y - py) * sy))))
        ox1 = max(ox0, min(rw, int(round(min(float(mw), x + w_c + px) * sx))))
        oy1 = max(oy0, min(rh, int(round(min(float(mh), y + h_c + py) * sy))))
        if ox1 - ox0 >= 8 and oy1 - oy0 >= 8:
            raw.append((ox0, oy0, ox1, oy1, score))
    if not raw:
        return []
    # Sort reading order (same as PaddleOcrPostprocess.sortReadingOrder)
    raw.sort(key=lambda b: ((b[1] + b[3]) * 0.5, b[0]))
    rows: list[list[tuple[int, int, int, int, float]]] = []
    for b in raw:
        mid_y = (b[1] + b[3]) * 0.5
        if rows:
            ref = rows[-1][0]
            ref_h = max(8, min(ref[3] - ref[1], b[3] - b[1]))
            if abs(mid_y - (ref[1] + ref[3]) * 0.5) <= ref_h * 0.55:
                rows[-1].append(b)
                continue
        rows.append([b])
    ordered = []
    for r in rows:
        r.sort(key=lambda b: b[0])
        ordered.extend(r)

    # Merge horizontal boxes before rec (matching mergeHorizontalBoxesBeforeRec)
    merged: list[tuple[int, int, int, int, float]] = []
    prev_grey = None
    for cur in ordered:
        st = _sample_fg_stats(roi_rgb, cur[:4])
        if merged and prev_grey == st["is_grey"]:
            prev = merged[-1]
            ref_h = max(8, min(prev[3] - prev[1], cur[3] - cur[1]))
            h_gap = cur[0] - prev[2]
            mw2 = max(prev[2], cur[2]) - min(prev[0], cur[0])
            mh2 = max(8, max(prev[3], cur[3]) - min(prev[1], cur[1]))
            est_w = int(round(mw2 * (REC_IMG_H / float(mh2))))
            if (
                abs(((cur[1] + cur[3]) - (prev[1] + prev[3])) * 0.5) <= ref_h * 0.50
                and -ref_h * 0.35 <= h_gap <= ref_h * 1.05
                and est_w <= rec_max_w
            ):
                merged[-1] = (min(prev[0], cur[0]), min(prev[1], cur[1]), max(prev[2], cur[2]), max(prev[3], cur[3]), (prev[4] + cur[4]) * 0.5)
                continue
        merged.append(cur)
        prev_grey = st["is_grey"]
    return merged[:64]


def _prep_crop(
    crop_rgb: np.ndarray,
    bgr: bool,
    aspect_pad: bool,
    rec_max_w: int,
    boost_dim_grey: bool,
    target_pad_w: int | None = None,
) -> np.ndarray:
    if boost_dim_grey:
        p95 = float(np.percentile(crop_rgb, 95))
        if 55.0 <= p95 <= 165.0:
            # Gentle linear highlight lift preserving dark matte background (~18) while raising muted grey text (102 -> 215)
            f = crop_rgb.astype(np.float32)
            bg = float(np.percentile(f, 20))
            gain = min(2.4, 210.0 / max(25.0, p95 - bg))
            crop_rgb = np.clip((f - bg) * gain + bg, 0, 255).astype(np.uint8)

    bh, bw, _ = crop_rgb.shape
    raw_w = max(1, int(round(bw * (REC_IMG_H / float(max(1, bh))))))
    if aspect_pad:
        # Official PaddleOCR aspect-preserving resize + right zero-padding to multiple of 16 (or batch width)
        content_w = max(8, min(rec_max_w, raw_w))
        resized = np.asarray(Image.fromarray(crop_rgb).resize((content_w, REC_IMG_H), Image.Resampling.BILINEAR), dtype=np.uint8)
        pad_w = target_pad_w if target_pad_w is not None else max(32, min(rec_max_w, ((content_w + 15) // 16) * 16))
        if pad_w < content_w:
            pad_w = content_w
        img = resized[:, :, ::-1] if bgr else resized
        arr = (img.astype(np.float32) / 255.0 - 0.5) / 0.5
        out = np.zeros((3, REC_IMG_H, pad_w), dtype=np.float32)
        out[:, :, :content_w] = np.transpose(arr, (2, 0, 1))
        return out
    else:
        # Current Android behavior: stretch to multiple of 16
        rec_w = max(32, min(rec_max_w, ((raw_w + 15) // 16) * 16))
        resized = np.asarray(Image.fromarray(crop_rgb).resize((rec_w, REC_IMG_H), Image.Resampling.BILINEAR), dtype=np.uint8)
        img = resized[:, :, ::-1] if bgr else resized
        arr = (img.astype(np.float32) / 255.0 - 0.5) / 0.5
        out = np.transpose(arr, (2, 0, 1))
        if target_pad_w is not None and target_pad_w > rec_w:
            padded = np.zeros((3, REC_IMG_H, target_pad_w), dtype=np.float32)
            padded[:, :, :rec_w] = out
            return padded
        return out


def _ctc_decode(
    probs: np.ndarray,
    vocab: list[str],
    domain_mask: np.ndarray | None = None,
    non_domain_penalty: float = 0.80,
) -> tuple[str, float]:
    # probs: [T, V] already post-softmax
    T, V = probs.shape
    if domain_mask is not None and 0.05 <= non_domain_penalty < 0.999:
        mult = np.where(domain_mask[:V], 1.0, non_domain_penalty).astype(np.float32)
        scored = probs * mult[None, :]
    else:
        scored = probs
    idxs = scored.argmax(axis=-1)
    chars = []
    confs = []
    prev = -1
    for t in range(T):
        idx = int(idxs[t])
        if idx != 0 and idx != prev and idx < len(vocab):
            tok = vocab[idx]
            if tok and tok != "blank":
                chars.append(tok)
                confs.append(float(probs[t, idx]))
        prev = idx
    return "".join(chars).strip(), (float(np.mean(confs)) if confs else 0.0)


def _levenshtein(a: str, b: str) -> int:
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, start=1):
        cur = [i] + [0] * len(b)
        for j, cb in enumerate(b, start=1):
            cost = 0 if ca == cb else 1
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost)
        prev = cur
    return prev[-1]


def _normalize_for_tos(s: str) -> str:
    # Mirror TosEnemySkillParserV2 light normalization for downstream equivalence check
    s = s.replace(" ", "").replace("　", "")
    s = s.replace("擊", "击").replace("撃", "击").replace("連", "连").replace("轉", "转").replace("転", "转")
    s = s.replace("氣", "气").replace("気", "气").replace("變", "变").replace("変", "变").replace("護", "护")
    s = s.replace("風", "风").replace("電", "电").replace("鎖", "锁").replace("圖", "图").replace("數", "数")
    s = s.replace("體", "体").replace("無", "无").replace("視", "视").replace("點", "点").replace("結", "结")
    s = s.replace("強", "强").replace("傷", "伤").replace("敵", "敌").replace("動", "动").replace("屬", "属")
    s = s.replace("種", "种").replace("隊", "队").replace("員", "员").replace("頭", "头").replace("疊", "叠")
    s = s.replace("橫", "横").replace("縱", "纵").replace("雙", "双").replace("單", "单").replace("與", "与")
    s = s.replace("為", "为").replace("會", "会").replace("時", "时").replace("後", "后").replace("進", "进")
    s = s.replace("發", "发").replace("觸", "触").replace("開", "开").replace("關", "关").replace("閉", "闭")
    s = s.replace("隱", "隐").replace("軌", "轨").replace("跡", "迹").replace("蝕", "蚀").replace("煉", "炼")
    s = s.replace("獄", "狱").replace("燒", "烧").replace("凍", "冻").replace("彈", "弹").replace("問", "问")
    s = s.replace("號", "号").replace("荊", "荆").replace("貫", "贯").replace("穿", "穿").replace("禦", "御")
    s = s.replace("異", "异").replace("態", "态").replace("額", "额").replace("減", "减").replace("歸", "归")
    s = s.replace("零", "0").replace("％", "%").replace("＋", "+").replace("－", "-")
    return s


def _collect_corpus() -> list[dict[str, Any]]:
    samples: list[dict[str, Any]] = []
    # Tier A: 23 full-res live captures with manifest
    emu_dir = REPO_ROOT / "backups/phase4_v2_inbox/enemy_popups_live/emu_live_calibration_v1"
    m = json.loads((emu_dir / "manifest.json").read_text(encoding="utf-8"))
    for it in m["items"]:
        p = emu_dir / it["filename"]
        if p.is_file():
            kind = "STAGE_INFO" if "gear" in it["capture_kind"] else "ENEMY_POPUP"
            samples.append({
                "tier": "A_live_1080p",
                "id": it["filename"],
                "path": p,
                "kind": kind,
                "has_grey": bool(it.get("has_grey_bypassed_lines")),
                "gt_bright": it.get("bright_active_lines", []),
                "gt_grey": it.get("grey_bypassed_lines", []),
            })
    # Tier B: 15 real Xiaomi 15 popups
    xm_root = REPO_ROOT / "backups/phase4_v2_inbox/xiaomi15_real_videos_v1"
    for p in sorted(xm_root.rglob("*.webp")):
        if "enemy_popups" in str(p):
            samples.append({
                "tier": "B_xiaomi15",
                "id": f"{p.parent.parent.name}/{p.name}",
                "path": p,
                "kind": "ENEMY_POPUP",
                "has_grey": False,
            })
    # Tier C: YouTube broad + longtail popups
    for root in (
        REPO_ROOT / "backups/phase4_v2_inbox/youtube_broad_corpus_v1",
        REPO_ROOT / "backups/phase4_v2_inbox/youtube_v3_longtail_1080p60",
    ):
        if not root.exists():
            continue
        for p in sorted(root.rglob("*")):
            if p.suffix.lower() in {".png", ".jpg", ".webp"} and "popup" in str(p).lower():
                samples.append({
                    "tier": "C_youtube",
                    "id": f"{p.parent.parent.name}/{p.name}",
                    "path": p,
                    "kind": "ENEMY_POPUP",
                    "has_grey": False,
                })
    return samples


def _run_rec_batch(
    sess: ort.InferenceSession,
    crops: list[np.ndarray],
    vocab: list[str],
    domain_mask: np.ndarray | None,
    non_domain_penalty: float,
    bgr: bool,
    aspect_pad: bool,
    rec_max_w: int,
    boost_dim_grey: bool,
    bucket_batch: bool = False,
) -> tuple[list[tuple[str, float]], float]:
    in_name = sess.get_inputs()[0].name
    if not crops:
        return [], 0.0
    t0 = time.perf_counter()
    if not bucket_batch:
        out: list[tuple[str, float]] = []
        for c in crops:
            arr = _prep_crop(c, bgr, aspect_pad, rec_max_w, boost_dim_grey)[None, ...]
            probs = sess.run(None, {in_name: arr})[0][0]
            out.append(_ctc_decode(probs, vocab, domain_mask, non_domain_penalty))
        return out, (time.perf_counter() - t0) * 1000.0
    else:
        # Width-bucketed mini-batching (buckets <= 8 items, max pad ratio <= 1.35)
        metas = []
        for i, c in enumerate(crops):
            bh, bw, _ = c.shape
            raw_w = max(1, int(round(bw * (REC_IMG_H / float(max(1, bh))))))
            rec_w = max(32, min(rec_max_w, ((raw_w + 15) // 16) * 16))
            metas.append((rec_w, i, c))
        metas.sort(key=lambda x: x[0])
        buckets: list[list[tuple[int, int, np.ndarray]]] = []
        for item in metas:
            if buckets and len(buckets[-1]) < 8 and item[0] <= int(buckets[-1][0][0] * 1.35) + 32:
                buckets[-1].append(item)
            else:
                buckets.append([item])
        out = [("", 0.0)] * len(crops)
        for bk in buckets:
            max_w = max(x[0] for x in bk)
            batch_arr = np.stack([
                _prep_crop(x[2], bgr, aspect_pad, rec_max_w, boost_dim_grey, target_pad_w=max_w)
                for x in bk
            ], axis=0)
            probs_b = sess.run(None, {in_name: batch_arr})[0]
            for bi, (_, orig_i, _) in enumerate(bk):
                out[orig_i] = _ctc_decode(probs_b[bi], vocab, domain_mask, non_domain_penalty)
        return out, (time.perf_counter() - t0) * 1000.0


def main() -> int:
    det_sess = _make_session(DET_ONNX, threads=4)
    mob_sess = _make_session(REC_MOBILE_ONNX, threads=4)
    srv_sess = _make_session(REC_SERVER_ONNX, threads=4)
    vocab = _load_vocab(mob_sess)
    dom_mask = _build_domain_mask(vocab)

    rules_raw = json.loads(RULES_V2_PATH.read_text(encoding="utf-8"))["rules"]
    compiled_rules = []
    for r in rules_raw:
        try:
            compiled_rules.append((r["id"], r["chipId"], re.compile(r["pattern"], re.IGNORECASE)))
        except re.error:
            pass

    samples = _collect_corpus()
    print(f"Loaded {len(samples)} real ToS popup images (Tier counts: {Counter(s['tier'] for s in samples)})")
    print(f"Vocab={len(vocab)}, DomainChars={int(dom_mask.sum())}, RulesV2={len(compiled_rules)}")

    # Step 1: Detect boxes ONCE per image using exact Android tight-crop + det_mobile pipeline
    # (Also track det latency and save crops)
    extracted: list[dict[str, Any]] = []
    det_ms_list = []
    total_crops = 0
    for s in samples:
        im = Image.open(s["path"]).convert("RGB")
        rgb = np.asarray(im, dtype=np.uint8)
        h, w, _ = rgb.shape
        if s["kind"] == "STAGE_INFO":
            coarse = (int(w * 0.04), int(h * 0.14), int(w * 0.96), int(h * 0.86))
        else:
            coarse = (int(w * 0.05), int(h * 0.405), int(w * 0.95), int(h * 0.89))
        t0 = time.perf_counter()
        rx0, ry0, rx1, ry1 = _find_tight_dark_card(rgb, coarse)
        roi = rgb[ry0:ry1, rx0:rx1]
        boxes = _detect_boxes(det_sess, roi, rec_max_w=1024)
        det_ms = (time.perf_counter() - t0) * 1000.0
        det_ms_list.append(det_ms)
        crops = [roi[b[1]:b[3], b[0]:b[2]] for b in boxes]
        grey_flags = [_sample_fg_stats(roi, b[:4])["is_grey"] for b in boxes]
        total_crops += len(crops)
        extracted.append({**s, "size": (w, h), "det_ms": det_ms, "boxes": boxes, "crops": crops, "grey_flags": grey_flags})

    print(f"Detection complete: total_crops={total_crops} across {len(extracted)} images, det_ms p50={np.median(det_ms_list):.1f}ms p95={np.percentile(det_ms_list,95):.1f}ms")

    # Step 2: Run (or load cached) Server Oracle (BGR + aspect_pad + rec_max_w=1024 + dom_prior=0.80)
    oracle_cache = REPO_ROOT / "ml/runs/ocr_phase6b_server_oracle.json"
    oracle_cache.parent.mkdir(parents=True, exist_ok=True)
    oracle_lines_per_img: list[list[tuple[str, float]]] = []
    if oracle_cache.is_file():
        cached = json.loads(oracle_cache.read_text(encoding="utf-8"))
        if len(cached.get("images", [])) == len(extracted) and cached.get("total_crops") == total_crops:
            oracle_lines_per_img = [[(x[0], float(x[1])) for x in img_lines] for img_lines in cached["images"]]
            print(f"Loaded cached Server Oracle ({len(oracle_lines_per_img)} images, {total_crops} crops)")

    if not oracle_lines_per_img:
        print("Computing Server Oracle across 4 parallel 4T workers (cached for instant re-runs)...")
        t_ora0 = time.perf_counter()
        srv_workers = [srv_sess] + [_make_session(REC_SERVER_ONNX, threads=4) for _ in range(3)]
        oracle_lines_per_img = [[] for _ in range(len(extracted))]
        oracle_ms = [0.0] * len(extracted)

        def _worker(wi: int) -> None:
            ws = srv_workers[wi]
            for idx in range(wi, len(extracted), len(srv_workers)):
                res, ms = _run_rec_batch(
                    ws, extracted[idx]["crops"], vocab, dom_mask, 0.80,
                    bgr=True, aspect_pad=True, rec_max_w=1024, boost_dim_grey=False, bucket_batch=True,
                )
                oracle_lines_per_img[idx] = res
                oracle_ms[idx] = ms
                if (idx + 1) % 20 == 0 or idx == len(extracted) - 1:
                    print(f"  [Oracle] idx={idx+1}/{len(extracted)} crops={len(extracted[idx]['crops'])} ms={ms:.0f}")

        with ThreadPoolExecutor(max_workers=len(srv_workers)) as ex_pool:
            list(ex_pool.map(_worker, range(len(srv_workers))))
        oracle_cache.write_text(
            json.dumps({"total_crops": total_crops, "images": oracle_lines_per_img}, ensure_ascii=False),
            encoding="utf-8",
        )
        print(f"Server Oracle finished in {time.perf_counter()-t_ora0:.1f}s (batched 4T rec_ms p50={np.median(oracle_ms):.1f}ms p95={np.percentile(oracle_ms,95):.1f}ms)")

    # Step 3: Compare configurations systematically (strict single-process 4T CPU timing!)
    configs = [
        # name, mode, bgr, aspect_pad, rec_max_w, boost_grey, pen, bucket_batch
        ("1_prod_mobile_RGB_stretch_832", "mobile", False, False, 832, False, 0.80, False),
        ("2_prod_cascade_mob+srv_084", "cascade", False, False, 832, False, 0.80, False),
        ("3_mobile_BGR_stretch_832", "mobile", True, False, 832, False, 0.80, False),
        ("4_mobile_RGB_pad_1024", "mobile", False, True, 1024, False, 0.80, False),
        ("5_mobile_BGR_pad_1024", "mobile", True, True, 1024, False, 0.80, False),
        ("6_mobile_BGR_pad_1024_greyBoost", "mobile", True, True, 1024, True, 0.80, False),
        ("7_mobile_BGR_pad_1024_pen065", "mobile", True, True, 1024, False, 0.65, False),
        ("8_mobile_BGR_pad_1024_noPrior", "mobile", True, True, 1024, False, 1.00, False),
        ("9_mobile_BGR_pad_1024_batched", "mobile", True, True, 1024, False, 0.80, True),
        ("10_cascade_BGR_pad_1024_084", "cascade", True, True, 1024, False, 0.80, False),
    ]

    def _matched_rules(lines: list[tuple[str, float]], grey_flags: list[bool]) -> set[str]:
        active_txt = "\n".join(t for (t, c), g in zip(lines, grey_flags) if t and c >= 0.45 and not g)
        chips = set()
        for rid, cid, rx in compiled_rules:
            if rx.search(active_txt):
                chips.add(cid)
        return chips

    oracle_rules = [_matched_rules(oracle_lines_per_img[i], extracted[i]["grey_flags"]) for i in range(len(extracted))]

    print("\n" + "=" * 128)
    print(f"{'Config':34s} | {'AllCER%':>7s} {'A_CER%':>6s} {'B_CER%':>6s} {'C_CER%':>6s} | {'GreyCER':>7s} | {'【】Eq%':>6s} | {'RuleEq':>7s} | {'RecP50':>6s} {'RecP95':>6s} {'SrvCalls':>8s}")
    print("-" * 128)

    detailed_diffs: dict[str, list[dict[str, Any]]] = {}

    for cname, mode, bgr, apad, max_w, bgrey, pen, bbatch in configs:
        tier_ed = Counter()
        tier_len = Counter()
        grey_ed, grey_len = 0, 0
        bracket_tot, bracket_eq = 0, 0
        rule_img_eq, rule_img_tot = 0, 0
        rec_ms_all = []
        srv_calls = 0
        diffs = []

        for idx, ex in enumerate(extracted):
            if mode == "mobile":
                res, ms = _run_rec_batch(mob_sess, ex["crops"], vocab, dom_mask, pen, bgr, apad, max_w, bgrey, bbatch)
            elif mode == "server":
                res, ms = _run_rec_batch(srv_sess, ex["crops"], vocab, dom_mask, pen, bgr, apad, max_w, bgrey, bbatch)
            else:  # cascade
                res, ms = _run_rec_batch(mob_sess, ex["crops"], vocab, dom_mask, pen, bgr, apad, max_w, bgrey, bbatch)
                t_s = time.perf_counter()
                used = 0
                res = list(res)
                for li, (txt, conf) in enumerate(res):
                    if (not txt or conf < 0.84) and used < 2:
                        used += 1
                        srv_calls += 1
                        s_res, _ = _run_rec_batch(srv_sess, [ex["crops"][li]], vocab, dom_mask, pen, bgr, apad, max_w, bgrey, False)
                        if s_res and s_res[0][0] and s_res[0][1] > conf:
                            res[li] = s_res[0]
                ms += (time.perf_counter() - t_s) * 1000.0
            rec_ms_all.append(ms)

            ora = oracle_lines_per_img[idx]
            for li, ((pt, pc), (ot, oc), is_g) in enumerate(zip(res, ora, ex["grey_flags"])):
                if not ot or oc < 0.55:
                    continue
                pn = _normalize_for_tos(pt)
                on = _normalize_for_tos(ot)
                ed = _levenshtein(pn, on)
                tier_ed[ex["tier"]] += ed
                tier_len[ex["tier"]] += max(1, len(on))
                if is_g:
                    grey_ed += ed
                    grey_len += max(1, len(on))
                if "【" in ot and "】" in ot:
                    bracket_tot += 1
                    if pn == on:
                        bracket_eq += 1
                if ed > 0 and ex["tier"] in ("A_live_1080p", "B_xiaomi15") and cname in ("1_prod_mobile_RGB_stretch_832", "5_mobile_BGR_pad_1024", "2_prod_cascade_mob+srv_084"):
                    diffs.append({
                        "tier": ex["tier"],
                        "id": ex["id"],
                        "grey": is_g,
                        "pred": pt,
                        "pconf": round(pc, 3),
                        "oracle": ot,
                        "oconf": round(oc, 3),
                        "ed": ed,
                    })

            if oracle_rules[idx]:
                rule_img_tot += 1
                got_r = _matched_rules(res, ex["grey_flags"])
                if got_r == oracle_rules[idx]:
                    rule_img_eq += 1
                elif cname in ("1_prod_mobile_RGB_stretch_832", "5_mobile_BGR_pad_1024", "2_prod_cascade_mob+srv_084"):
                    diffs.append({
                        "tier": ex["tier"],
                        "id": ex["id"],
                        "RULE_MISMATCH": True,
                        "got_rules": sorted(got_r),
                        "oracle_rules": sorted(oracle_rules[idx]),
                    })

        tot_ed = sum(tier_ed.values())
        tot_len = max(1, sum(tier_len.values()))
        a_cer = 100.0 * tier_ed["A_live_1080p"] / max(1, tier_len["A_live_1080p"])
        b_cer = 100.0 * tier_ed["B_xiaomi15"] / max(1, tier_len["B_xiaomi15"])
        c_cer = 100.0 * tier_ed["C_youtube"] / max(1, tier_len["C_youtube"])
        all_cer = 100.0 * tot_ed / tot_len
        g_cer = 100.0 * grey_ed / max(1, grey_len)
        brk_pct = 100.0 * bracket_eq / max(1, bracket_tot)
        print(
            f"{cname:34s} | {all_cer:6.2f}% {a_cer:5.2f}% {b_cer:5.2f}% {c_cer:5.2f}% | "
            f"{g_cer:6.2f}% | {brk_pct:5.1f}% | {rule_img_eq:3d}/{rule_img_tot:<3d} | "
            f"{np.median(rec_ms_all):5.1f}  {np.percentile(rec_ms_all,95):5.1f}  {srv_calls:8d}"
        )
        if diffs:
            detailed_diffs[cname] = diffs

    print("=" * 128)
    for cname, dlist in detailed_diffs.items():
        rule_m = [d for d in dlist if d.get("RULE_MISMATCH")]
        text_d = [d for d in dlist if not d.get("RULE_MISMATCH")]
        print(f"\n--- DIFFS for {cname}: text_diffs(A+B)={len(text_d)}, rule_mismatches(ALL)={len(rule_m)} ---")
        for rm in rule_m[:10]:
            print("  RULE_DIFF:", rm)
        for td in sorted(text_d, key=lambda x: -x["ed"])[:15]:
            print(f"  [{td['tier']:12s}] grey={str(td['grey']):5s} ed={td['ed']:2d} | pred({td['pconf']:.2f})={td['pred']!r}  vs  srv({td['oconf']:.2f})={td['oracle']!r}")

    out_path = REPO_ROOT / "ml/runs/ocr_phase6b_benchmark.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(detailed_diffs, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nDetailed diffs saved to: {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
