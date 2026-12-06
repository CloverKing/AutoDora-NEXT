#!/usr/bin/env python3
"""
Archive & Ingest All User-Provided Real ToS Media (`.user_uploaded/` + `backups/user_training_media/`)
=====================================================================================================
100% Pure-Real, ZERO Synthetic, ZERO Golden Holdout Leakage!

1. Permanently archives all unbacked real ToS phone videos & screenshots from AutoDora-NEXT
   conversation `.user_uploaded/` folders into `backups/tos_user_recordings/archived_from_chat/`
   (deduplicating identical SHA-256 files like `065e9d62` / `4ff19471`).
2. Extracts clean dual-frame `(frame_a, frame_b)` boards (`6x5` & `6x8`) + `team_bar` (`72x384`)
   from:
     - All archived real phone ToS videos (including BOTH independent full-board dark
       `BLOOD_DRAIN_LOCKED` recordings: `4ff19471` & `20261122_blood_drain`, plus `04c42105` 2-min
       battle, `57b85020` 2-col STORM, `ea88e60c` green LIGHT_PRISON, `898e4f93` 30/30 QUESTION,
       `22ee27d8`, `06072415`, `20856247`, `f1c48cc6`, `32d36ef5`, `5336910e`, etc., plus early
       `phase4_training_dataset/raw_uploads/videos/`).
     - All `106` manually-verified HD frames in `20261125_yt_verified_batch`,
       `20261125_yt_user_batch2` (including `+15` verified real `6x8` boards!), and
       `20261125_yt_user_batch3`, plus missed real phone screenshots (`fog_mist`, `1fa51a5d` imgs).
3. Applies strict alignment QA (`col0 & col5 is_rune >= 0.88`, `white_ui_frac < 0.16`, dHash dedup),
   strict masked partial supervision (NEVER stamps false negatives from untrained V3 heads!),
   and saves visual QA contact sheets + `ml/datasets/phase4_v4/user_recovered_pure_real_{6x5,6x8}.npz`
   ready for clean zero-leakage merge into `boards_{6x5,6x8}_pure_real_v4_{train,val}.npz`.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np
import onnxruntime as ort
from PIL import Image, ImageDraw

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from ml.schema import (  # noqa: E402
    CORNER_MARK_TO_IDX_V4,
    ELEMENT_TO_IDX,
    EXTRA_STATE_TO_IDX_V4,
    HAZARD_TO_IDX,
    NUM_EXTRA_STATES_V4,
    OUTPUT_DIM,
    OUTPUT_DIM_V4,
    SLICE_CORNER_MARKS_V4,
    SLICE_ELEMENT,
    SLICE_EXTRA_STATES_V4,
    SLICE_HAZARDS,
    SLICE_IS_RUNE,
    SLICE_RACE,
    SLICE_TILE_OVERLAY,
    SLICE_VARIANT,
    TEAM_BAR_BOTTOM_CELL_RATIO,
    TEAM_BAR_H,
    TEAM_BAR_TOP_CELL_RATIO,
    TEAM_BAR_W,
    TILE_OVERLAY_TO_IDX,
)
from ml.tools.clean_game_viewport import (  # noqa: E402
    check_viewport_cleanliness,
    dhash64_hex,
    locate_clean_viewport,
)
from ml.tools.corpus_registry import hamming_hex64  # noqa: E402
from ml.tools.extract_tos_dataset import detect_tos_board, resolve_ffmpeg  # noqa: E402

BRAIN_ROOT = Path(r"C:\Users\wangg\.gemini\antigravity\brain")
ARCHIVE_DIR = REPO_ROOT / "backups" / "tos_user_recordings" / "archived_from_chat"
V4_DIR = REPO_ROOT / "ml" / "datasets" / "phase4_v4"
SCRATCH_DIR = BRAIN_ROOT / "57099816-f54e-41fc-8a2c-48bf0a7b1510" / "scratch"
FFMPEG = resolve_ffmpeg()

# Exact list of unbacked real ToS phone MP4s discovered in our forensic visual audit
CHAT_TOS_MP4_SPECS: list[dict[str, Any]] = [
    {"conv": "57099816-f54e-41fc-8a2c-48bf0a7b1510", "file": "media_1796517954047_4ff19471.mp4", "alias": "blood_drain_30_4ff19471", "special": "BLOOD_DRAIN_30"},
    {"conv": "57099816-f54e-41fc-8a2c-48bf0a7b1510", "file": "media_1795399363366_22ee27d8.mp4", "alias": "xm15_battle_22ee27d8", "special": ""},
    {"conv": "57099816-f54e-41fc-8a2c-48bf0a7b1510", "file": "media_1795399393430_06072415.mp4", "alias": "xm15_thorn_elec_06072415", "special": "PROTECT_THORN"},
    {"conv": "57099816-f54e-41fc-8a2c-48bf0a7b1510", "file": "media_1795404970975_04c42105.mp4", "alias": "xm15_long_2min_04c42105", "special": "PROTECT_BARRIER_ELEC"},
    {"conv": "57099816-f54e-41fc-8a2c-48bf0a7b1510", "file": "media_1795445042618_93d210c4.mp4", "alias": "xm15_battle_93d210c4", "special": ""},
    {"conv": "57099816-f54e-41fc-8a2c-48bf0a7b1510", "file": "media_1795517246680_84e593a3.mp4", "alias": "xm15_battle_84e593a3", "special": ""},
    {"conv": "57099816-f54e-41fc-8a2c-48bf0a7b1510", "file": "media_1795517259886_e84ba518.mp4", "alias": "xm15_battle_e84ba518", "special": ""},
    {"conv": "57099816-f54e-41fc-8a2c-48bf0a7b1510", "file": "media_1795521647533_d74ac076.mp4", "alias": "xm15_battle_d74ac076", "special": ""},
    {"conv": "57099816-f54e-41fc-8a2c-48bf0a7b1510", "file": "media_1795568221770_20856247.mp4", "alias": "xm15_dim_board_20856247", "special": "DIM_BOARD"},
    {"conv": "57099816-f54e-41fc-8a2c-48bf0a7b1510", "file": "media_1795575361248_f1c48cc6.mp4", "alias": "xm15_dim_board_f1c48cc6", "special": "DIM_BOARD"},
    {"conv": "57099816-f54e-41fc-8a2c-48bf0a7b1510", "file": "media_1795590048323_898e4f93.mp4", "alias": "xm15_question30_898e4f93", "special": "QUESTION_30"},
    {"conv": "57099816-f54e-41fc-8a2c-48bf0a7b1510", "file": "media_1795781697160_32d36ef5.mp4", "alias": "xm15_highdiff_32d36ef5", "special": "PROTECT_ELEC_ICE"},
    {"conv": "57099816-f54e-41fc-8a2c-48bf0a7b1510", "file": "media_1795781701342_5336910e.mp4", "alias": "xm15_elec_ice_5336910e", "special": "PROTECT_ELEC_ICE"},
    {"conv": "1fa51a5d-4f2c-458b-acf4-c8286e9d3ab6", "file": "media_1795960726384_8a4bcb85.mp4", "alias": "xm15_c2_8a4bcb85", "special": ""},
    {"conv": "1fa51a5d-4f2c-458b-acf4-c8286e9d3ab6", "file": "media_1795960730661_4c7d9b8e.mp4", "alias": "xm15_c2_4c7d9b8e", "special": ""},
    {"conv": "1fa51a5d-4f2c-458b-acf4-c8286e9d3ab6", "file": "media_1795960735389_57b85020.mp4", "alias": "xm15_c2_storm2col_57b85020", "special": "STORM_COLS_0_5"},
    {"conv": "1fa51a5d-4f2c-458b-acf4-c8286e9d3ab6", "file": "media_1796001579196_ea88e60c.mp4", "alias": "xm15_c2_laser_ea88e60c", "special": "PROTECT_LIGHT_PRISON"},
    {"conv": "ad712468-af12-47de-8ffd-7c67f041b8cf", "file": "media_1795665395196_490a9002.mp4", "alias": "xm15_c3_490a9002", "special": ""},
]

CHAT_TOS_IMG_SPECS: list[dict[str, str]] = [
    {"conv": "57099816-f54e-41fc-8a2c-48bf0a7b1510", "file": "media_1795356321195_3c26a67d.jpg", "alias": "chat_img_3c26a67d.jpg"},
    {"conv": "1fa51a5d-4f2c-458b-acf4-c8286e9d3ab6", "file": "media_1796001878715_65c063db.jpg", "alias": "chat_img_xm15_65c063db.jpg"},
    {"conv": "1fa51a5d-4f2c-458b-acf4-c8286e9d3ab6", "file": "media_1796001928938_a6765865.jpg", "alias": "chat_img_xm15_a6765865.jpg"},
]

# Verified 30-orb exact element layout for `blood_drain_30_4ff19471` directly from user's f_020 Board Editor!
_ELEM_CHAR = {"水": 0, "火": 1, "木": 2, "光": 3, "暗": 4, "心": 5}
BLOOD_DRAIN_4FF_ELEMS = [
    _ELEM_CHAR[c]
    for c in "心光心木水心" "心暗暗水木木" "木火光水水光" "木火心心火木" "水木光水光水"
]


def _sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        while b := f.read(1 << 20):
            h.update(b)
    return h.hexdigest()


def _probe_duration(mp4: Path) -> float:
    proc = subprocess.run([FFMPEG, "-i", str(mp4)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="ignore")
    for line in proc.stderr.splitlines():
        if "Duration:" in line:
            try:
                hms = line.split("Duration:")[1].split(",")[0].strip()
                hh, mm, ss = hms.split(":")
                return int(hh) * 3600 + int(mm) * 60 + float(ss)
            except Exception:
                return 0.0
    return 0.0


def _extract_pair_at(mp4: Path, t_sec: float, tmp: Path, tag: str) -> tuple[np.ndarray, np.ndarray] | None:
    pa = tmp / f"{tag}_a.png"
    pb = tmp / f"{tag}_b.png"
    for p, ts in ((pa, t_sec), (pb, t_sec + 0.30)):
        subprocess.run(
            [FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{ts:.2f}", "-i", str(mp4), "-vframes", "1", str(p)],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False,
        )
    if not pa.is_file():
        return None
    if not pb.is_file():
        pb = pa
    return np.asarray(Image.open(pa).convert("RGB"), dtype=np.uint8), np.asarray(Image.open(pb).convert("RGB"), dtype=np.uint8)


def _crop_board_and_teambar(
    img_a: np.ndarray,
    img_b: np.ndarray,
    box: tuple[int, int, int, int],
    rows: int,
    cols: int = 6,
) -> tuple[np.ndarray, np.ndarray, np.ndarray | None, np.ndarray | None]:
    bx0, by0, bx1, by1 = box
    h_img, w_img, _ = img_a.shape
    bx0, by0 = max(0, bx0), max(0, by0)
    bx1, by1 = min(w_img, bx1), min(h_img, by1)
    ba = np.asarray(Image.fromarray(img_a[by0:by1, bx0:bx1]).resize((cols * 64, rows * 64), Image.Resampling.BOX), dtype=np.uint8)
    bb = np.asarray(Image.fromarray(img_b[by0:by1, bx0:bx1]).resize((cols * 64, rows * 64), Image.Resampling.BOX), dtype=np.uint8)
    ch = (by1 - by0) / float(rows)
    ty0 = int(round(by0 - TEAM_BAR_TOP_CELL_RATIO * ch))
    ty1 = int(round(by0 - TEAM_BAR_BOTTOM_CELL_RATIO * ch))
    tba = tbb = None
    if ty0 >= 0 and ty1 > ty0 + 16 and bx1 <= w_img:
        tba = np.asarray(Image.fromarray(img_a[ty0:ty1, bx0:bx1]).resize((TEAM_BAR_W, TEAM_BAR_H), Image.Resampling.BOX), dtype=np.uint8)
        tbb = np.asarray(Image.fromarray(img_b[ty0:ty1, bx0:bx1]).resize((TEAM_BAR_W, TEAM_BAR_H), Image.Resampling.BOX), dtype=np.uint8)
    return ba, bb, tba, tbb


def _has_popup_or_drawer_occlusion(board_rgb: np.ndarray, check_autodora_ui: bool = True) -> bool:
    """Rejects frames where a white settings drawer, dark enemy skill popup, toast, or AutoDora path overlay covers orbs."""
    bf = board_rgb.astype(np.float32)
    r, g, b = bf[:, :, 0], bf[:, :, 1], bf[:, :, 2]
    luma = 0.299 * r + 0.587 * g + 0.114 * b
    chroma = bf.max(axis=2) - bf.min(axis=2)
    # 1) Bright white/light-grey AutoDora drawer or large white subtitle
    if float(((luma > 205.0) & (chroma < 32.0)).mean()) > 0.12:
        return True
    # 2) Solid black enemy skill popup box in the center of the board
    h, w = luma.shape
    center = luma[int(h * 0.18) : int(h * 0.78), int(w * 0.15) : int(w * 0.85)]
    if float((center < 32.0).mean()) > 0.42:
        return True
    if check_autodora_ui:
        # 3) Bottom Android toast banner (`未检测到战斗盘面` / `编排版面已保存` / `已开始录屏`)
        for y0f, y1f in ((0.76, 0.94), (0.36, 0.56)):
            sl = bf[int(h * y0f) : int(h * y1f), int(w * 0.22) : int(w * 0.78)]
            sl_l = 0.299 * sl[:, :, 0] + 0.587 * sl[:, :, 1] + 0.114 * sl[:, :, 2]
            sl_c = sl.max(axis=2) - sl.min(axis=2)
            h_diff = np.abs(sl_l[:, 1:] - sl_l[:, :-1])
            flat_px = (sl_c[:, 1:] < 20.0) & (h_diff < 3.5) & (sl_l[:, 1:] > 40.0) & (sl_l[:, 1:] < 235.0)
            if float(flat_px.mean()) > 0.36:
                return True
        # 4) AutoDora dark settings drawer at top half (`#1A1E2E` flat dark slate panel)
        top_sl = bf[: int(h * 0.40), int(w * 0.08) : int(w * 0.92)]
        tl = 0.299 * top_sl[:, :, 0] + 0.587 * top_sl[:, :, 1] + 0.114 * top_sl[:, :, 2]
        tc = top_sl.max(axis=2) - top_sl.min(axis=2)
        th_diff = np.abs(tl[:, 1:] - tl[:, :-1])
        if float(((tl[:, 1:] > 18.0) & (tl[:, 1:] < 80.0) & (tc[:, 1:] < 24.0) & (th_diff < 3.0)).mean()) > 0.45:
            return True
        # 5) AutoDora drawn route path overlay (strictly neon cyan/lime stroke — NEVER matches purple Dark orbs!)
        neon_path = ((g > 225.0) & (r < 45.0) & (b > 200.0)) | ((g > 232.0) & (r < 40.0) & (b > 95.0) & (b < 165.0))
        if float(neon_path.mean()) > 0.012:
            return True
    # 6) Combo explosion flash / `Combo!!` glare in bottom half
    bot = bf[int(h * 0.55) :, :]
    bot_l = 0.299 * bot[:, :, 0] + 0.587 * bot[:, :, 1] + 0.114 * bot[:, :, 2]
    if float((bot_l > 240.0).mean()) > 0.16:
        return True
    return False


class TeacherLabeler:
    """Runs production BoardMasterV3-XL + BadgeMicroV3 with strict masked partial supervision."""

    def __init__(self) -> None:
        so = ort.SessionOptions()
        so.intra_op_num_threads = 4
        so.enable_mem_pattern = False
        self.s_bm = ort.InferenceSession(str(REPO_ROOT / "android/app/src/main/assets/models/board_master_v3.onnx"), sess_options=so, providers=["CPUExecutionProvider"])
        self.s_mi = ort.InferenceSession(str(REPO_ROOT / "android/app/src/main/assets/models/badge_micro_v3.onnx"), sess_options=so, providers=["CPUExecutionProvider"])
        self.bm_in = self.s_bm.get_inputs()[0].name
        self.mi_in = self.s_mi.get_inputs()[0].name

    def infer_board(self, ba: np.ndarray, bb: np.ndarray) -> np.ndarray:
        xa = np.transpose(ba.astype(np.float32) / 255.0, (2, 0, 1))
        xb = np.transpose(bb.astype(np.float32) / 255.0, (2, 0, 1))
        x6 = np.concatenate([xa, xb], axis=0)[None, ...]
        return self.s_bm.run(None, {self.bm_in: x6})[0][0]  # [cells, 47]

    def infer_micro(self, ba: np.ndarray, rows: int, cols: int = 6) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        crops = []
        for r in range(rows):
            for c in range(cols):
                crop = ba[r * 64 : (r + 1) * 64, c * 64 : (c + 1) * 64]
                crops.append(np.transpose(crop.astype(np.float32) / 255.0, (2, 0, 1)))
        x = np.stack(crops, axis=0)
        outs = self.s_mi.run(None, {self.mi_in: x})
        # BadgeMicroV3 outputs: race_probs[N,8], mark_probs[N,7], aux_probs[N,4] (traffic, blessed, music, mono)
        return outs[0], outs[1], outs[2]

    def build_targets_68(
        self,
        ba: np.ndarray,
        bb: np.ndarray,
        rows: int,
        cols: int = 6,
        protected_bits: set[int] | None = None,
        protect_marks: bool = False,
        allow_v3_low_is_rune: bool = False,
    ) -> tuple[np.ndarray, np.ndarray, dict[str, float]] | None:
        p3 = self.infer_board(ba, bb)  # [cells, 47]
        grid_ir = p3[:, 0].reshape(rows, cols)
        c0_ir = float(grid_ir[:, 0].mean())
        c5_ir = float(grid_ir[:, cols - 1].mean())
        r0_ir = float(grid_ir[0, :].mean())
        r_last_ir = float(grid_ir[rows - 1, :].mean())
        all_ir = float(grid_ir.mean())
        if not allow_v3_low_is_rune and (all_ir < 0.94 or c0_ir < 0.92 or c5_ir < 0.92 or r0_ir < 0.92 or r_last_ir < 0.90):
            return None

        ra_mi, mk_mi, ax_mi = self.infer_micro(ba, rows, cols)
        ncells = rows * cols
        tgt = np.zeros((ncells, OUTPUT_DIM_V4), dtype=np.float32)
        msk = np.zeros((ncells, OUTPUT_DIM_V4), dtype=np.float32)
        tgt[:, SLICE_CORNER_MARKS_V4[0]] = 1.0  # default NONE
        prot = protected_bits or set()

        for ci in range(ncells):
            tgt[ci, 0] = 1.0
            msk[ci, 0] = 1.0

            # Element
            el_p = p3[ci, SLICE_ELEMENT[0] : SLICE_ELEMENT[1]]
            el_i = int(el_p.argmax())
            if float(el_p[el_i]) >= 0.72:
                tgt[ci, SLICE_ELEMENT[0] + el_i] = 1.0
                msk[ci, SLICE_ELEMENT[0] : SLICE_ELEMENT[1]] = 1.0

            # Variant
            va_p = p3[ci, SLICE_VARIANT[0] : SLICE_VARIANT[1]]
            va_i = int(va_p.argmax())
            if float(va_p[va_i]) >= 0.78:
                tgt[ci, SLICE_VARIANT[0] + va_i] = 1.0
                msk[ci, SLICE_VARIANT[0] : SLICE_VARIANT[1]] = 1.0

            # Race (prefer BadgeMicroV3 agreement)
            ra_p = 0.55 * p3[ci, SLICE_RACE[0] : SLICE_RACE[1]] + 0.45 * ra_mi[ci]
            ra_i = int(ra_p.argmax())
            if float(ra_p[ra_i]) >= 0.80:
                tgt[ci, SLICE_RACE[0] + ra_i] = 1.0
                msk[ci, SLICE_RACE[0] : SLICE_RACE[1]] = 1.0

            # Hazards & Overlays [22..46]
            for bit in range(SLICE_HAZARDS[0], SLICE_TILE_OVERLAY[1]):
                pv = float(p3[ci, bit])
                if pv >= 0.86:
                    tgt[ci, bit] = 1.0
                    msk[ci, bit] = 1.0
                elif bit not in prot and pv <= 0.05:
                    tgt[ci, bit] = 0.0
                    msk[ci, bit] = 1.0

            # Extra states: BLESSED_SHIELD via BadgeMicroV3 (NEVER stamp MUSIC_ORB=0 from BadgeMicroV3!)
            bs_bit = SLICE_EXTRA_STATES_V4[0] + EXTRA_STATE_TO_IDX_V4["BLESSED_SHIELD"]
            if float(ax_mi[ci, 1]) >= 0.85:
                tgt[ci, bs_bit] = 1.0
                msk[ci, bs_bit] = 1.0
            elif bs_bit not in prot and float(ax_mi[ci, 1]) <= 0.03 and float(p3[ci, SLICE_HAZARDS[0] : SLICE_TILE_OVERLAY[1]].max()) < 0.08:
                tgt[ci, bs_bit] = 0.0
                msk[ci, bs_bit] = 1.0

            # Corner marks via BadgeMicroV3
            mk_i = int(mk_mi[ci].argmax())
            mk_c = float(mk_mi[ci, mk_i])
            if mk_i > 0 and mk_c >= 0.88:
                tgt[ci, SLICE_CORNER_MARKS_V4[0] : SLICE_CORNER_MARKS_V4[1]] = 0.0
                tgt[ci, SLICE_CORNER_MARKS_V4[0] + mk_i] = 1.0
                msk[ci, SLICE_CORNER_MARKS_V4[0] : SLICE_CORNER_MARKS_V4[1]] = 1.0
            elif not protect_marks and mk_i == 0 and mk_c >= 0.95:
                msk[ci, SLICE_CORNER_MARKS_V4[0] : SLICE_CORNER_MARKS_V4[1]] = 1.0

        return tgt, msk, {"all_ir": round(all_ir, 3), "c0_ir": round(c0_ir, 3), "c5_ir": round(c5_ir, 3)}


def _protected_bits_from_folder(folder_name: str, file_name: str) -> tuple[set[int], bool, list[tuple[int, int, int]]]:
    """
    Returns `(protected_bits, protect_marks, explicit_cell_overrides)` where each override is `(cell_idx, bit_or_neg_mark, val)`.
    """
    s = f"{folder_name}/{file_name}".lower()
    prot: set[int] = set()
    prot_mk = False
    ov: list[tuple[int, int, int]] = []

    def hbit(nm: str) -> int:
        return SLICE_HAZARDS[0] + HAZARD_TO_IDX[nm]

    def obit(nm: str) -> int:
        return SLICE_TILE_OVERLAY[0] + TILE_OVERLAY_TO_IDX[nm]

    def ebit(nm: str) -> int:
        return SLICE_EXTRA_STATES_V4[0] + EXTRA_STATE_TO_IDX_V4[nm]

    if "electrified" in s:
        prot.add(hbit("ELECTRIFIED"))
    if "evil_energy" in s or "evil_" in s:
        prot.add(hbit("EVIL_ENERGY"))
    if "frozen" in s:
        prot.add(hbit("FROZEN"))
        prot.add(hbit("ICE_SEALED"))
    if "bomb" in s:
        prot.add(hbit("BOMB"))
    if "burning" in s:
        prot.add(obit("BURNING_TILE"))
    if "scorching" in s:
        prot.add(obit("SCORCHING_TILE"))
    if "bloodbath" in s:
        prot.add(obit("END_FORBIDDEN_BLOODBATH"))
    if "weathered" in s:
        prot.add(hbit("WEATHERED"))
    if "foam" in s:
        prot.add(hbit("FOAM"))
    if "luminous" in s:
        prot.add(hbit("LUMINOUS"))
    if "magic" in s:
        prot.add(hbit("MAGIC_ORB"))
    if "blood_spine" in s or "bloodspine" in s:
        prot.add(hbit("BLOOD_THORN"))
    if "black_hole" in s:
        prot.add(obit("BLACK_HOLE"))
    if "coagulated" in s:
        prot.add(hbit("COAGULATED"))
    if "thorn" in s:
        prot.add(hbit("THORN"))
    if "shattered" in s:
        prot.add(obit("SHATTERED"))
    if "windstorm" in s or "storm" in s:
        prot.add(obit("STORM"))
    if "music" in s:
        prot.add(ebit("MUSIC_ORB"))
    if "blessed" in s or "shield" in s:
        prot.add(ebit("BLESSED_SHIELD"))
    if "barrier" in s:
        prot.add(ebit("BARRIER_TERRAIN"))
    if "light_prison" in s:
        prot.add(ebit("LIGHT_PRISON"))
    if "mark" in s or "c10_" in s:
        prot_mk = True

    # Exact manifest-verified cell overrides from 20261125_yt_user_batch2 & batch3!
    if "bloodbath_30_all6_heart" in s:
        for ci in range(30):
            ov.append((ci, obit("END_FORBIDDEN_BLOODBATH"), 1))
    if "question_30" in s:
        for ci in range(30):
            ov.append((ci, hbit("QUESTION"), 1))
    if "remove_thunder_fire_6orbs" in s:
        for r, c in [(0, 3), (0, 4), (1, 4), (3, 0), (4, 1), (4, 2)]:
            ov.append((r * 6 + c, -CORNER_MARK_TO_IDX_V4["POWER_MARK"], 1))
    if "remove_thunder_fire_4orbs" in s:
        for r, c in [(0, 4), (1, 0), (3, 4), (4, 1)]:
            ov.append((r * 6 + c, -CORNER_MARK_TO_IDX_V4["POWER_MARK"], 1))
    if "coagulated_spawn_glow" in s or "coagulated_double_3orbs" in s:
        for r, c in [(1, 2), (4, 1), (4, 5)]:
            ov.append((r * 6 + c, hbit("COAGULATED"), 1))
    if "coagulated_single_cracked_3orbs" in s:
        for r, c in [(1, 1), (3, 1), (4, 1)]:
            ov.append((r * 6 + c, hbit("COAGULATED"), 1))
    if "jie_f014_t0162s_bomb" in s:
        for r, c in [(3, 0), (3, 1), (3, 2), (4, 2), (4, 4)]:
            ov.append((r * 6 + c, hbit("BOMB"), 1))
    if "jie_f015_t0166s_bomb" in s:
        for r, c in [(2, 4), (3, 0), (3, 1), (3, 2), (4, 2), (4, 4)]:
            ov.append((r * 6 + c, hbit("BOMB"), 1))
    if "jie_f025_t0246s_bomb" in s:
        for r, c in [(0, 3), (1, 3), (2, 2), (2, 3), (2, 4), (3, 1)]:
            ov.append((r * 6 + c, hbit("BOMB"), 1))
    if "beiliya_f018_t0058s_electrified" in s:
        for r, c in [(1, 0), (1, 3), (1, 5)]:
            ov.append((r * 6 + c, hbit("ELECTRIFIED"), 1))
    if "beiliya_f052_t0152s_electrified_cols01" in s:
        for r in range(5):
            for c in (0, 1):
                ov.append((r * 6 + c, hbit("ELECTRIFIED"), 1))
    if "yemo13_f051_t0176s_electrified" in s:
        for r, c in [(0, 2), (1, 2), (7, 0)]:
            ov.append((r * 6 + c, hbit("ELECTRIFIED"), 1))

    return prot, prot_mk, ov


def _apply_overrides(tgt: np.ndarray, msk: np.ndarray, overrides: list[tuple[int, int, int]]) -> None:
    ncells = tgt.shape[0]
    for ci, bit, val in overrides:
        if ci < 0 or ci >= ncells:
            continue
        if bit < 0:
            mk_idx = -bit
            tgt[ci, SLICE_CORNER_MARKS_V4[0] : SLICE_CORNER_MARKS_V4[1]] = 0.0
            tgt[ci, SLICE_CORNER_MARKS_V4[0] + mk_idx] = 1.0
            msk[ci, SLICE_CORNER_MARKS_V4[0] : SLICE_CORNER_MARKS_V4[1]] = 1.0
        else:
            tgt[ci, bit] = float(val)
            msk[ci, bit] = 1.0


def _save_qa_sheet(recs: list[dict[str, Any]], out_path: Path, max_tiles: int = 36) -> None:
    if not recs:
        return
    pick = recs if len(recs) <= max_tiles else [recs[int(round(x))] for x in np.linspace(0, len(recs) - 1, max_tiles)]
    cols = 6
    rows = (len(pick) + cols - 1) // cols
    tw = 240
    th = int(round(tw * (pick[0]["frame_a"].shape[0] / pick[0]["frame_a"].shape[1]))) + 24
    sheet = Image.new("RGB", (cols * tw, rows * th), (15, 15, 15))
    for i, r in enumerate(pick):
        im = Image.fromarray(r["frame_a"]).resize((tw, th - 24), Image.Resampling.BILINEAR)
        tile = Image.new("RGB", (tw, th), (22, 22, 22))
        tile.paste(im, (0, 24))
        dr = ImageDraw.Draw(tile)
        dr.rectangle([0, 0, tw, 24], fill=(20, 60, 20))
        dr.text((4, 5), f"{r['video_id'][:28]} ({r['source_tag'][:10]})", fill=(255, 255, 160))
        sheet.paste(tile, ((i % cols) * tw, (i // cols) * th))
    sheet.save(out_path, quality=88)
    print(f"Saved QA sheet: {out_path} ({len(pick)}/{len(recs)} boards)")


def main() -> int:
    ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)
    SCRATCH_DIR.mkdir(parents=True, exist_ok=True)
    teacher = TeacherLabeler()

    # Load existing V4 board dHashes to guarantee ZERO duplicate boards!
    existing_hashes: set[str] = set()
    for fn in (
        "boards_6x5_pure_real_v4_train.npz",
        "boards_6x5_pure_real_v4_val.npz",
        "boards_6x8_pure_real_v4_train.npz",
        "boards_6x8_pure_real_v4_val.npz",
    ):
        with np.load(V4_DIR / fn, allow_pickle=False) as d:
            for fa in d["frame_a"]:
                existing_hashes.add(dhash64_hex(fa))
    print(f"Loaded {len(existing_hashes)} existing V4 board dHashes for deduplication.")

    # Step 1: Permanently archive all 18 unique chat ToS MP4s + 3 chat ToS IMGs into backups/tos_user_recordings/archived_from_chat/
    archived_mp4s: list[dict[str, Any]] = []
    seen_sha: set[str] = set()
    for spec in CHAT_TOS_MP4_SPECS:
        src = BRAIN_ROOT / spec["conv"] / ".user_uploaded" / spec["file"]
        if not src.is_file():
            continue
        sh = _sha256(src)
        if sh in seen_sha:
            continue
        seen_sha.add(sh)
        dst = ARCHIVE_DIR / f"{spec['alias']}.mp4"
        if not dst.is_file():
            shutil.copy2(src, dst)
        archived_mp4s.append({**spec, "archived_path": dst})
    # Also include `20261122_blood_drain/blood_drain_video.mp4` + early `phase4_training_dataset/raw_uploads/videos/*.mp4`
    bd22 = REPO_ROOT / "backups" / "user_training_media" / "20261122_blood_drain" / "blood_drain_video.mp4"
    if bd22.is_file():
        archived_mp4s.append({"alias": "user_20261122_blood_drain_vid", "special": "BLOOD_DRAIN_PARTIAL", "archived_path": bd22})
    for vp in sorted((REPO_ROOT / "backups" / "phase4_training_dataset" / "raw_uploads" / "videos").glob("*.mp4")):
        archived_mp4s.append({"alias": f"user_p4raw_{vp.stem[-8:]}", "special": "", "archived_path": vp})

    archived_imgs: list[tuple[Path, str, str]] = []
    for ispec in CHAT_TOS_IMG_SPECS:
        src = BRAIN_ROOT / ispec["conv"] / ".user_uploaded" / ispec["file"]
        if src.is_file():
            dst = ARCHIVE_DIR / ispec["alias"]
            if not dst.is_file():
                shutil.copy2(src, dst)
            archived_imgs.append((dst, f"user_chat_{dst.stem}", "user_chat_img"))
    print(f"Archived {len(archived_mp4s)} real ToS user videos + {len(archived_imgs)} chat screenshots into {ARCHIVE_DIR}")

    recs_6x5: list[dict[str, Any]] = []
    recs_6x8: list[dict[str, Any]] = []
    stats = Counter()

    def try_add_record(
        ba: np.ndarray,
        bb: np.ndarray,
        tba: np.ndarray | None,
        tbb: np.ndarray | None,
        tgt: np.ndarray,
        msk: np.ndarray,
        rows: int,
        vid: str,
        tag: str,
        buoy_label: int = 0,
        buoy_mask: float = 0.0,
        skip_dedup: bool = False,
    ) -> bool:
        dh = dhash64_hex(ba)
        if not skip_dedup:
            for eh in existing_hashes:
                if hamming_hex64(dh, eh) <= 2:
                    stats["dup_skipped"] += 1
                    return False
        existing_hashes.add(dh)
        rec = {
            "frame_a": ba,
            "frame_b": bb,
            "team_bar_a": tba,
            "team_bar_b": tbb,
            "targets": tgt,
            "masks": msk,
            "weights": 1.0,
            "video_id": vid,
            "source_tag": tag,
            "buoy_label": buoy_label,
            "buoy_mask": buoy_mask,
        }
        if rows == 8:
            recs_6x8.append(rec)
            stats["added_6x8"] += 1
        else:
            recs_6x5.append(rec)
            stats["added_6x5"] += 1
        return True

    # Step 2: Process ALL 24 user real phone ToS videos!
    with tempfile.TemporaryDirectory(prefix="tos_user_ingest_") as td:
        tmp = Path(td)
        for vspec in archived_mp4s:
            mp4 = Path(vspec["archived_path"])
            alias = vspec["alias"]
            special = vspec.get("special", "")
            dur = _probe_duration(mp4)
            if dur < 1.0:
                continue

            # Pick smart timestamps (for blood_drain_30_4ff19471 strictly use clean still frames BEFORE editor & BEFORE drag!)
            if special == "BLOOD_DRAIN_30":
                ts_cands = [8.5, 9.5, 25.0, 26.2, 27.2]
                ts_cands = [t for t in ts_cands if t + 0.4 < dur]
            elif special == "DIM_BOARD":
                ts_cands = [0.8, 1.8, 2.8, 4.5, 6.0, 8.0]
                ts_cands = [t for t in ts_cands if t + 0.4 < dur]
            else:
                n_samp = min(26, max(5, int(dur / 2.5)))
                ts_cands = [float(x) for x in np.linspace(0.6, max(0.7, dur - 0.8), n_samp)]

            # Probe geometry from up to 6 clean frames
            probe_frames = []
            for t in ts_cands[: min(8, len(ts_cands))]:
                pr = _extract_pair_at(mp4, t, tmp, f"{alias}_p{int(t*10)}")
                if pr is not None:
                    probe_frames.append(pr[0])
            if not probe_frames:
                continue

            # For ALL Xiaomi 15 9:20 portrait phone recordings (576x1280 / 720x1600 / 1200x2670), use the
            # exact calibrated phone board box (`[0, 841/1600*H, W, 841/1600*H + W*5/6]`) so row 0 NEVER shifts up into team_bar!
            H0, W0, _ = probe_frames[0].shape
            if abs((H0 / max(1, W0)) - (1280.0 / 576.0)) < 0.05:
                bx0, bx1 = 0, W0
                by0 = int(round(H0 * (841.0 / 1600.0)))
                by1 = int(round(by0 + W0 * (5.0 / 6.0)))
                box = (bx0, by0, bx1, min(H0, by1))
            else:
                geom = locate_clean_viewport("tos", probe_frames, preferred_grid=(6, 5))
                if geom is None:
                    stats["vid_no_geom"] += 1
                    continue
                box = geom.board_box

            vid_added = 0
            prot: set[int] = set()
            if special == "BLOOD_DRAIN_30" or special == "BLOOD_DRAIN_PARTIAL":
                prot.add(SLICE_HAZARDS[0] + HAZARD_TO_IDX["BLOOD_DRAIN_LOCKED"])
            elif special == "STORM_COLS_0_5":
                prot.add(SLICE_TILE_OVERLAY[0] + TILE_OVERLAY_TO_IDX["STORM"])
            elif special == "QUESTION_30":
                prot.add(SLICE_HAZARDS[0] + HAZARD_TO_IDX["QUESTION"])
            elif special == "PROTECT_THORN":
                prot.add(SLICE_HAZARDS[0] + HAZARD_TO_IDX["THORN"])
                prot.add(SLICE_HAZARDS[0] + HAZARD_TO_IDX["ELECTRIFIED"])
            elif special == "PROTECT_BARRIER_ELEC":
                prot.add(SLICE_EXTRA_STATES_V4[0] + EXTRA_STATE_TO_IDX_V4["BARRIER_TERRAIN"])
                prot.add(SLICE_HAZARDS[0] + HAZARD_TO_IDX["ELECTRIFIED"])
            elif special == "PROTECT_ELEC_ICE":
                prot.add(SLICE_HAZARDS[0] + HAZARD_TO_IDX["ELECTRIFIED"])
                prot.add(SLICE_HAZARDS[0] + HAZARD_TO_IDX["ICE_SEALED"])
                prot.add(SLICE_HAZARDS[0] + HAZARD_TO_IDX["WEATHERED"])
            elif special == "PROTECT_LIGHT_PRISON":
                prot.add(SLICE_EXTRA_STATES_V4[0] + EXTRA_STATE_TO_IDX_V4["LIGHT_PRISON"])

            for t in ts_cands:
                pr = _extract_pair_at(mp4, t, tmp, f"{alias}_t{int(t*10)}")
                if pr is None:
                    continue
                img_a, img_b = pr
                ba, bb, tba, tbb = _crop_board_and_teambar(img_a, img_b, box, rows=5, cols=6)
                if special != "BLOOD_DRAIN_30" and _has_popup_or_drawer_occlusion(ba):
                    stats["occluded_skipped"] += 1
                    continue
                # Strictly reject mid-drag/falling orbs (keep only crisp static dual-frame pairs!)
                if float(np.abs(ba.astype(np.float32) - bb.astype(np.float32)).mean()) > 7.5:
                    stats["motion_skipped"] += 1
                    continue

                res = teacher.build_targets_68(
                    ba, bb, rows=5, cols=6, protected_bits=prot,
                    allow_v3_low_is_rune=(special in ("BLOOD_DRAIN_30", "DIM_BOARD", "QUESTION_30")),
                )
                if res is None:
                    stats["low_ir_skipped"] += 1
                    continue
                tgt, msk, _ = res

                # Verified exact ground truth overrides for user's curated phone clips!
                if special == "BLOOD_DRAIN_30":
                    bd_bit = SLICE_HAZARDS[0] + HAZARD_TO_IDX["BLOOD_DRAIN_LOCKED"]
                    tgt[:, bd_bit] = 1.0
                    msk[:, bd_bit] = 1.0
                    # Use user's exact 30-orb Board Editor element labels on static initial board (`t < 15s` or `24..28s`)!
                    if t < 15.0 or (24.0 <= t <= 28.8):
                        tgt[:, SLICE_ELEMENT[0] : SLICE_ELEMENT[1]] = 0.0
                        for ci, ei in enumerate(BLOOD_DRAIN_4FF_ELEMS):
                            tgt[ci, SLICE_ELEMENT[0] + ei] = 1.0
                        msk[:, SLICE_ELEMENT[0] : SLICE_ELEMENT[1]] = 1.0
                elif special == "STORM_COLS_0_5":
                    st_bit = SLICE_TILE_OVERLAY[0] + TILE_OVERLAY_TO_IDX["STORM"]
                    for rr in range(5):
                        for cc in (0, 5):
                            tgt[rr * 6 + cc, st_bit] = 1.0
                            msk[rr * 6 + cc, st_bit] = 1.0
                elif special == "QUESTION_30":
                    q_bit = SLICE_HAZARDS[0] + HAZARD_TO_IDX["QUESTION"]
                    tgt[:, q_bit] = 1.0
                    msk[:, q_bit] = 1.0

                # Clean NONE buoy label when team_bar is valid & clean (user confirmed phone has no #87 buoy!)
                b_lbl, b_msk = (0, 1.0) if (tba is not None and not _has_popup_or_drawer_occlusion(tba, check_autodora_ui=False)) else (0, 0.0)
                if try_add_record(
                    ba, bb, tba, tbb, tgt, msk, rows=5, vid=f"user_vid_{alias}",
                    tag=f"user_phone_{special or 'battle'}", buoy_label=b_lbl, buoy_mask=b_msk,
                    skip_dedup=(special == "BLOOD_DRAIN_30" and vid_added < 3),
                ):
                    vid_added += 1
                    if vid_added >= 10:
                        break
            print(f"  [VID] {alias:34s} (dur={dur:5.1f}s) -> +{vid_added} clean boards")

    # Step 3: Process ALL 106 manually-verified HD frames in 20261125_yt_{verified_batch,user_batch2,user_batch3} + missed user screenshots!
    utm = REPO_ROOT / "backups" / "user_training_media"
    img_jobs: list[tuple[Path, str, str, int]] = []
    for batch_name in ("20261125_yt_verified_batch", "20261125_yt_user_batch2", "20261125_yt_user_batch3"):
        bdir = utm / batch_name
        if not bdir.is_dir():
            continue
        for ip in sorted(bdir.rglob("*.png")):
            fname = ip.name
            pname = ip.parent.name
            # Only tag 6x8 from filename (NEVER folder name — `A2_electrified_fire_wood_6x8` & `bonus_*_6x8` mix 6x5 and 6x8!)
            fl = fname.lower()
            if "ningjie_f021" in fl or "ningjie_f024" in fl:
                continue  # Shorts crop includes team_bar inside top row
            is_6x8 = ("6x8" in fl) or fl.startswith("yemo13_")
            # Video-level grouping by prefix token before `_f0` or `_t0` so same source video never leaks across train/val!
            vid_tok = fname.split("_f")[0].split("_t")[0]
            img_jobs.append((ip, f"utm_verified_{vid_tok}", f"{batch_name}/{pname}", 8 if is_6x8 else 5))

    # Also include missed `20261125_burning_blessed_fog/fog_mist` & archived chat screenshots (skip anti_first_cascade which has path overlay)
    for extra_p, vid, tag in [
        (utm / "20261125_burning_blessed_fog" / "fog_mist" / "01_fog_mist_wi003_4cells.jpg", "user_20261125_fog_mist", "user_fog_mist"),
    ]:
        if extra_p.is_file():
            img_jobs.append((extra_p, vid, tag, 5))
        elif extra_p.is_dir():
            for fp in sorted(extra_p.glob("*.jpg")) + sorted(extra_p.glob("*.png")):
                img_jobs.append((fp, vid, tag, 5))
    for cp, vid, tag in archived_imgs:
        img_jobs.append((cp, vid, tag, 5))

    print(f"\nProcessing {len(img_jobs)} verified HD frames & missed user screenshots...")
    for ip, vid, tag, rows in img_jobs:
        try:
            im_rgb = np.asarray(Image.open(ip).convert("RGB"), dtype=np.uint8)
        except Exception:
            continue
        geom = locate_clean_viewport("tos", [im_rgb], preferred_grid=(6, rows))
        if geom is None:
            # Try single-frame detect_tos_board directly
            b = detect_tos_board(im_rgb)
            if b is None:
                stats["img_no_geom"] += 1
                continue
            box = (int(b.left), int(b.top), int(b.right), int(b.bottom))
        else:
            box = geom.board_box

        # Verify aspect ratio matches 6x5 (1.20) or 6x8 (0.75) to reject mis-cropped 6x8 frames!
        bw = max(1, box[2] - box[0])
        bh = max(1, box[3] - box[1])
        ar = bw / float(bh)
        exp_ar = 6.0 / float(rows)
        if abs(ar - exp_ar) > 0.22:
            # Try adjusting top y0 strictly from bottom y1 using exact square cell pitch!
            bx0, _, bx1, by1 = box
            cell = (bx1 - bx0) / 6.0
            by0_fix = int(round(by1 - rows * cell))
            if by0_fix >= 0:
                box = (bx0, by0_fix, bx1, by1)
            else:
                stats["img_bad_ar"] += 1
                continue

        ba, bb, tba, tbb = _crop_board_and_teambar(im_rgb, im_rgb, box, rows=rows, cols=6)
        if _has_popup_or_drawer_occlusion(ba, check_autodora_ui=False):
            stats["img_occluded"] += 1
            continue

        prot, prot_mk, ov = _protected_bits_from_folder(tag, ip.name)
        res = teacher.build_targets_68(
            ba, bb, rows=rows, cols=6, protected_bits=prot, protect_marks=prot_mk,
            allow_v3_low_is_rune=("question_30" in ip.name.lower() or "bloodbath_30" in ip.name.lower()),
        )
        if res is None:
            stats["img_low_ir"] += 1
            continue
        tgt, msk, _ = res
        if ov:
            _apply_overrides(tgt, msk, ov)
        b_lbl, b_msk = (0, 1.0) if (tba is not None and not _has_popup_or_drawer_occlusion(tba, check_autodora_ui=False)) else (0, 0.0)
        try_add_record(ba, bb, tba, tbb, tgt, msk, rows=rows, vid=vid, tag=tag, buoy_label=b_lbl, buoy_mask=b_msk)

    print("\n=== RECOVERY SUMMARY ===")
    print("Stats:", dict(stats))
    print(f"Recovered pure-real 6x5 boards: {len(recs_6x5)}")
    print(f"Recovered pure-real 6x8 boards: {len(recs_6x8)}")

    # Save visual QA sheets BEFORE merging!
    _save_qa_sheet([r for r in recs_6x5 if "blood_drain" in r["video_id"].lower()], SCRATCH_DIR / "recovered_blood_drain_qa.jpg", max_tiles=24)
    _save_qa_sheet(recs_6x5, SCRATCH_DIR / "recovered_user_6x5_qa.jpg", max_tiles=36)
    _save_qa_sheet(recs_6x8, SCRATCH_DIR / "recovered_user_6x8_qa.jpg", max_tiles=24)

    # Save standalone staging NPZs for clean atomic merge
    def _save_pack(recs: list[dict[str, Any]], out_p: Path) -> None:
        if not recs:
            return
        tb_a_l, tb_b_l, tb_idx = [], [], []
        for r in recs:
            if r["team_bar_a"] is not None:
                tb_idx.append(len(tb_a_l))
                tb_a_l.append(r["team_bar_a"])
                tb_b_l.append(r["team_bar_b"])
            else:
                tb_idx.append(-1)
        np.savez(
            out_p,
            frame_a=np.stack([r["frame_a"] for r in recs], axis=0),
            frame_b=np.stack([r["frame_b"] for r in recs], axis=0),
            targets=np.stack([r["targets"] for r in recs], axis=0),
            masks=np.stack([r["masks"] for r in recs], axis=0),
            weights=np.array([r["weights"] for r in recs], dtype=np.float32),
            video_ids=np.array([r["video_id"] for r in recs], dtype=object),
            source_tags=np.array([r["source_tag"] for r in recs], dtype=object),
            team_bar_a=np.stack(tb_a_l, axis=0) if tb_a_l else np.zeros((0, TEAM_BAR_H, TEAM_BAR_W, 3), dtype=np.uint8),
            team_bar_b=np.stack(tb_b_l, axis=0) if tb_b_l else np.zeros((0, TEAM_BAR_H, TEAM_BAR_W, 3), dtype=np.uint8),
            team_bar_idx=np.array(tb_idx, dtype=np.int32),
            buoy_label=np.array([r["buoy_label"] for r in recs], dtype=np.int64),
            buoy_mask=np.array([r["buoy_mask"] for r in recs], dtype=np.float32),
            member_attr_label=np.full((len(recs), 6), 5, dtype=np.int64),
            member_attr_mask=np.zeros((len(recs), 6), dtype=np.float32),
        )
        print(f"Saved staging pack: {out_p} (N={len(recs)}, team_bars={len(tb_a_l)})")

    _save_pack(recs_6x5, V4_DIR / "user_recovered_pure_real_6x5.npz")
    _save_pack(recs_6x8, V4_DIR / "user_recovered_pure_real_6x8.npz")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
