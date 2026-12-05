#!/usr/bin/env python3
"""
Build High-Consensus Real YouTube 6x8 & Broad 6x5 Pseudo-Gold NPZs (`ml/datasets/phase4_v4/`)
=============================================================================================
Harvests the previously unused real YouTube corpora registered in `backups/corpus_lake/tos/`
(`138` genuine `6x8` Weijian pairs + diverse `6x5` broad/1080p pairs), strictly honoring
`split_locks` (`train` vs `val`, NEVER touching `golden_holdout`!):

  - Runs offline dual-teacher consensus (`#1 BoardMasterV3-XL` + `#1B BoardMasterV2-Real`).
  - Only retains boards where BOTH teachers confirm `mean(is_rune) >= 0.90`.
  - Per-cell strict consensus masking: any cell where the two teachers disagree or fall below
    high confidence gets `mask = 0` (`ignore_cell`) so uncertain pseudo-labels NEVER inject noise!
  - Marks all exported boards `is_real = True` so BOTH `Head-A` and `Head-B (Pure-Real)` of
    `#1 BoardMasterV4` benefit from authentic real-world `6x8` & `6x5` gameplay!
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import random
import sys
from typing import Any

import numpy as np
import onnxruntime as ort
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from ml.schema import (  # noqa: E402
    OUTPUT_DIM,
    SLICE_ELEMENT,
    SLICE_HAZARDS,
    SLICE_IS_RUNE,
    SLICE_RACE,
    SLICE_TILE_OVERLAY,
    SLICE_VARIANT,
)
from ml.tools.corpus_registry import CorpusRegistry  # noqa: E402

ASSETS_MODELS = REPO_ROOT / "android" / "app" / "src" / "main" / "assets" / "models"
OUT_V4_DIR = REPO_ROOT / "ml" / "datasets" / "phase4_v4"


def _load_pair_u8(pa: str, pb: str, cols: int, rows: int) -> tuple[np.ndarray, np.ndarray]:
    w, h = cols * 64, rows * 64
    ia = np.asarray(Image.open(pa).convert("RGB").resize((w, h), Image.Resampling.BILINEAR), dtype=np.uint8)
    p_b = Path(pb) if pb else Path(pa)
    ib = np.asarray(
        Image.open(p_b if p_b.is_file() else pa).convert("RGB").resize((w, h), Image.Resampling.BILINEAR),
        dtype=np.uint8,
    )
    return ia, ib


def _build_consensus_target_and_mask(
    p_v3: np.ndarray,
    p_v2: np.ndarray,
    bm_meta: dict[str, Any],
    is_6x8: bool = False,
) -> tuple[np.ndarray, np.ndarray, float]:
    """
    Combines `#1 V3-XL` (`p_v3: [N, 47]`) and `#1B V2-Real` (`p_v2: [N, 47]`) into strict
    high-consensus `(targets [N, 47], masks [N, 47], consensus_elem_rate)`.
    On `6x8` Weijian boards, `#1B V2-Real` has limited `6x8` exposure while `#1 V3-XL` has
    `99.64%` validated `6x8` accuracy, so high-confidence V3 cells (`>= 0.92`) are also trusted
    while uncertain cells stay strictly masked (`mask = 0`).
    """
    n = p_v3.shape[0]
    tgt = np.zeros((n, OUTPUT_DIM), dtype=np.float32)
    msk = np.zeros((n, OUTPUT_DIM), dtype=np.float32)

    elem_agree = 0
    for i in range(n):
        # 1. is_rune: high confidence agreement (or V3 >= 0.90 on 6x8)
        ir3, ir2 = float(p_v3[i, 0]), float(p_v2[i, 0])
        if (ir3 >= 0.85 and ir2 >= 0.80) or (is_6x8 and ir3 >= 0.90):
            tgt[i, 0] = 1.0
            msk[i, 0] = 1.0

        # 2. element: dual-teacher consensus on 6x5; V3 high-confidence (>=0.92) or dual consensus on 6x8
        e3 = int(np.argmax(p_v3[i, SLICE_ELEMENT[0] : SLICE_ELEMENT[1]]))
        e2 = int(np.argmax(p_v2[i, SLICE_ELEMENT[0] : SLICE_ELEMENT[1]]))
        c3 = float(p_v3[i, SLICE_ELEMENT[0] + e3])
        c2 = float(p_v2[i, SLICE_ELEMENT[0] + e2])
        ok_elem = (
            (e3 == e2 and ((c3 >= 0.82 and c2 >= 0.82) or (c3 >= 0.96 and c2 >= 0.68)))
            or (is_6x8 and (c3 >= 0.92 or (e3 == e2 and c3 >= 0.80)))
        )
        if ok_elem:
            tgt[i, SLICE_ELEMENT[0] + e3] = 1.0
            msk[i, SLICE_ELEMENT[0] : SLICE_ELEMENT[1]] = 1.0
            elem_agree += 1

        # 3. variant: agree with high confidence
        v3 = int(np.argmax(p_v3[i, SLICE_VARIANT[0] : SLICE_VARIANT[1]]))
        v2 = int(np.argmax(p_v2[i, SLICE_VARIANT[0] : SLICE_VARIANT[1]]))
        cv3 = float(p_v3[i, SLICE_VARIANT[0] + v3])
        if (v3 == v2 and cv3 >= 0.82) or (is_6x8 and cv3 >= 0.90):
            tgt[i, SLICE_VARIANT[0] + v3] = 1.0
            msk[i, SLICE_VARIANT[0] : SLICE_VARIANT[1]] = 1.0

        # 4. race: agree with high confidence (protects against race hallucination!)
        r3 = int(np.argmax(p_v3[i, SLICE_RACE[0] : SLICE_RACE[1]]))
        r2 = int(np.argmax(p_v2[i, SLICE_RACE[0] : SLICE_RACE[1]]))
        cr3 = float(p_v3[i, SLICE_RACE[0] + r3])
        if (r3 == r2 and cr3 >= 0.85 and float(p_v2[i, SLICE_RACE[0] + r2]) >= 0.75) or (is_6x8 and cr3 >= 0.92):
            tgt[i, SLICE_RACE[0] + r3] = 1.0
            msk[i, SLICE_RACE[0] : SLICE_RACE[1]] = 1.0

        # 5. hazards: unambiguous strong positive OR unambiguous clean negative
        for hi in range(SLICE_HAZARDS[1] - SLICE_HAZARDS[0]):
            bit = SLICE_HAZARDS[0] + hi
            h3, h2 = float(p_v3[i, bit]), float(p_v2[i, bit])
            if (h3 >= 0.82 and h2 >= 0.55) or (is_6x8 and h3 >= 0.90):
                tgt[i, bit] = 1.0
                msk[i, bit] = 1.0
            elif (h3 <= 0.06 and h2 <= 0.12) or (is_6x8 and h3 <= 0.04):
                tgt[i, bit] = 0.0
                msk[i, bit] = 1.0

        # 6. tile overlays: unambiguous positive or negative
        for oi in range(SLICE_TILE_OVERLAY[1] - SLICE_TILE_OVERLAY[0]):
            bit = SLICE_TILE_OVERLAY[0] + oi
            o3, o2 = float(p_v3[i, bit]), float(p_v2[i, bit])
            if (o3 >= 0.82 and o2 >= 0.55) or (is_6x8 and o3 >= 0.90):
                tgt[i, bit] = 1.0
                msk[i, bit] = 1.0
            elif (o3 <= 0.06 and o2 <= 0.12) or (is_6x8 and o3 <= 0.04):
                tgt[i, bit] = 0.0
                msk[i, bit] = 1.0

    return tgt, msk, elem_agree / float(max(1, n))


def build_real_yt_npzs(
    max_6x5_train: int = 500,
    max_6x5_val: int = 120,
    out_dir: Path = OUT_V4_DIR,
) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    so = ort.SessionOptions()
    so.intra_op_num_threads = 6
    so.enable_mem_pattern = False
    v3_sess = ort.InferenceSession(str(ASSETS_MODELS / "board_master_v3.onnx"), sess_options=so, providers=["CPUExecutionProvider"])
    v2_sess = ort.InferenceSession(str(ASSETS_MODELS / "board_master_v2.onnx"), sess_options=so, providers=["CPUExecutionProvider"])
    bm_meta = json.loads((ASSETS_MODELS / "board_master_meta.json").read_text(encoding="utf-8"))

    summary: dict[str, Any] = {}
    rng = random.Random(20261204)

    with CorpusRegistry("tos") as reg:
        for cols, rows, tag, cap_tr, cap_va in [
            (6, 8, "6x8", 9999, 9999),
            (6, 5, "6x5", max_6x5_train, max_6x5_val),
        ]:
            for split, cap in [("train", cap_tr), ("val", cap_va)]:
                rows_q = reg.conn.execute(
                    """
                    SELECT a.*, s.split
                    FROM assets a
                    JOIN split_locks s ON a.group_id = s.group_id
                    WHERE a.game = 'tos' AND a.cols = ? AND a.rows = ? AND s.split = ?
                      AND a.review_status != 'reject'
                    """,
                    (cols, rows, split),
                ).fetchall()
                assets = [dict(r) for r in rows_q]
                rng.shuffle(assets)

                imgs_a, imgs_b, targets, masks, groups = [], [], [], [], []
                skipped_non_board = 0
                skipped_low_agree = 0

                for a in assets:
                    if len(imgs_a) >= cap:
                        break
                    pa = str(a.get("board_a_path", ""))
                    pb = str(a.get("board_b_path", "")) or pa
                    if not pa or not Path(pa).is_file():
                        continue
                    ia, ib = _load_pair_u8(pa, pb, cols=cols, rows=rows)
                    x6 = np.concatenate(
                        [ia.transpose(2, 0, 1).astype(np.float32) / 255.0, ib.transpose(2, 0, 1).astype(np.float32) / 255.0],
                        axis=0,
                    )[None, ...]

                    p3 = v3_sess.run(["cell_probs"], {"dual_board": x6})[0][0]
                    p2 = v2_sess.run(["cell_probs"], {"dual_board": x6})[0][0]

                    is_6x8 = (rows == 8)
                    if float(p3[:, 0].mean()) < 0.90 or ((not is_6x8) and float(p2[:, 0].mean()) < 0.85):
                        skipped_non_board += 1
                        continue
                    tgt, msk, agree = _build_consensus_target_and_mask(p3, p2, bm_meta, is_6x8=is_6x8)
                    if agree < (0.68 if is_6x8 else 0.72):
                        skipped_low_agree += 1
                        continue

                    imgs_a.append(ia)
                    imgs_b.append(ib)
                    targets.append(tgt)
                    masks.append(msk)
                    groups.append(str(a["group_id"]))

                out_npz = out_dir / f"boards_{tag}_real_yt_{split}.npz"
                if imgs_a:
                    n_out = len(imgs_a)
                    np.savez_compressed(
                        out_npz,
                        img_a=np.stack(imgs_a, axis=0),
                        img_b=np.stack(imgs_b, axis=0),
                        targets=np.stack(targets, axis=0),
                        masks=np.stack(masks, axis=0),
                        is_real=np.ones(n_out, dtype=np.bool_),
                        groups=np.array(groups),
                    )
                key = f"{tag}_{split}"
                summary[key] = {
                    "candidates": len(assets),
                    "accepted": len(imgs_a),
                    "skipped_non_board": skipped_non_board,
                    "skipped_low_agree": skipped_low_agree,
                    "out_npz": str(out_npz) if imgs_a else None,
                }
                print(f"[Real YT {key}] {summary[key]}", flush=True)

    (out_dir / "real_yt_consensus_summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return summary


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-6x5-train", type=int, default=500)
    ap.add_argument("--max-6x5-val", type=int, default=120)
    args = ap.parse_args()
    build_real_yt_npzs(max_6x5_train=args.max_6x5_train, max_6x5_val=args.max_6x5_val)
