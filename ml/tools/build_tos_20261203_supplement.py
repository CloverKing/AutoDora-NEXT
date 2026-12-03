"""
Builds gitignored real-device hard-case supplements from 2026-12-03 Xiaomi 15 ToS recordings
into `ml/datasets/phase4_v3/supplement_20261203/` for Stage-2 GPU fine-tuning of:
  1. `#1 BoardMasterGridNetV3-XL` (dark 30/30 Blood-Drain Heart/all-6 + Blessed Shield + 0-FP Traffic Light)
  2. `#2 BadgeMicroNet-XL` (Blessed Shield aux head + 0-FP Race=NONE on normal & Blood-Drain orbs)
  3. `#3 EnemyIconNetV3-XL` (real cyan ICON_ORB_PROTECTION sprite + gothic-hall hard negatives)
"""

from __future__ import annotations

import json
import math
import random
import sys
from pathlib import Path

import numpy as np
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from ml.schema import (  # noqa: E402
    ELEMENT_TO_IDX,
    HAZARD_TO_IDX,
    SLICE_ELEMENT,
    SLICE_HAZARDS,
    SLICE_IS_RUNE,
    SLICE_RACE,
    SLICE_TILE_OVERLAY,
    SLICE_VARIANT,
    TILE_OVERLAY_TO_IDX,
    VARIANT_TO_IDX,
)

REC_DIR = REPO_ROOT / "backups" / "tos_user_recordings" / "20261203"
OUT_DIR = REPO_ROOT / "ml" / "datasets" / "phase4_v3" / "supplement_20261203"

TOP, CW, CH = 841, 120, 120

EL_MAP = {"W": 0, "F": 1, "G": 2, "L": 3, "D": 4, "H": 5}

GT_112634 = [
    ["W", "L", "D", "H", "L", "L"],
    ["L", "D", "W", "D", "H", "W"],
    ["D", "F", "D", "G", "F", "G"],
    ["G", "G", "H", "F", "H", "G"],
    ["F", "G", "G", "H", "G", "H"],
]

GT_111402 = [
    ["W", "L", "L", "G", "D", "F"],
    ["D", "W", "W", "F", "G", "L"],
    ["F", "L", "H", "H", "W", "H"],
    ["D", "H", "L", "D", "F", "W"],
    ["L", "G", "L", "D", "D", "H"],
]
BLESSED_111402 = {(0, 5), (1, 3), (2, 0), (3, 4)}


def crop_board_384x320(img_path: Path) -> np.ndarray:
    im = Image.open(img_path).convert("RGB")
    board = im.crop((0, TOP, 720, TOP + 5 * CH)).resize((384, 320), Image.Resampling.BILINEAR)
    return np.asarray(board, dtype=np.uint8)


def extract_64_cells(board_rgb: np.ndarray) -> list[np.ndarray]:
    cells = []
    for r in range(5):
        for c in range(6):
            cells.append(board_rgb[r * 64 : (r + 1) * 64, c * 64 : (c + 1) * 64].copy())
    return cells


def build_blessed_shield_overlay(blessed_patches: list[np.ndarray]) -> tuple[np.ndarray, np.ndarray]:
    """Extracts the average metallic white-cyan Blessed Shield outer frame (RGB + alpha [0..1])
    from the 4 authentic Fire Blessed Shield cells of 111402 so we can composite it cleanly onto
    ALL 6 rune elements without altering their vivid inner rune core!"""
    avg = np.mean([p.astype(np.float32) for p in blessed_patches], axis=0)
    yy, xx = np.mgrid[0:64, 0:64]
    rr = np.sqrt((xx - 31.5) ** 2 + (yy - 31.5) ** 2)
    mx = avg.max(axis=2) / 255.0
    mn = avg.min(axis=2) / 255.0
    sat = np.where(mx > 1e-4, (mx - mn) / np.maximum(mx, 1e-4), 0.0)
    # Metallic shield frame lives in r in [18..30] with bright white-cyan low saturation!
    in_ring = (rr >= 18.0) & (rr <= 30.5)
    shield_mask = in_ring & (mx >= 0.56) & (sat <= 0.45)
    # Soft feather 3x3
    alpha = shield_mask.astype(np.float32)
    for _ in range(2):
        pad = np.pad(alpha, 1, mode="edge")
        alpha = (
            pad[:-2, :-2] + pad[:-2, 1:-1] + pad[:-2, 2:]
            + pad[1:-1, :-2] + pad[1:-1, 1:-1] + pad[1:-1, 2:]
            + pad[2:, :-2] + pad[2:, 1:-1] + pad[2:, 2:]
        ) / 9.0
    alpha = np.clip(alpha * 1.15, 0.0, 1.0)
    # Keep inner core (r < 17) strictly untouched so the target orb's color/symbol shines through
    alpha[rr < 17.0] = 0.0
    return avg, alpha[..., None]


def make_cell_target_and_mask(el_idx: int, is_blood_drain: bool) -> tuple[np.ndarray, np.ndarray]:
    t = np.zeros((47,), dtype=np.float32)
    m = np.zeros((47,), dtype=np.float32)
    t[SLICE_IS_RUNE[0]] = 1.0
    m[SLICE_IS_RUNE[0]] = 1.0
    t[SLICE_ELEMENT[0] + el_idx] = 1.0
    m[SLICE_ELEMENT[0] : SLICE_ELEMENT[1]] = 1.0
    t[SLICE_VARIANT[0] + VARIANT_TO_IDX["NORMAL"]] = 1.0
    m[SLICE_VARIANT[0] : SLICE_VARIANT[1]] = 1.0
    t[SLICE_RACE[0] + 0] = 1.0  # NONE
    m[SLICE_RACE[0] : SLICE_RACE[1]] = 1.0
    m[SLICE_HAZARDS[0] : SLICE_HAZARDS[1]] = 1.0
    if is_blood_drain:
        t[SLICE_HAZARDS[0] + HAZARD_TO_IDX["BLOOD_DRAIN_LOCKED"]] = 1.0
    m[SLICE_TILE_OVERLAY[0] : SLICE_TILE_OVERLAY[1]] = 1.0
    return t, m


def jitter_patch(p: np.ndarray, rng: random.Random) -> np.ndarray:
    arr = p.astype(np.float32)
    gain = rng.uniform(0.88, 1.14)
    bias = rng.uniform(-8.0, 8.0)
    arr = np.clip(arr * gain + bias, 0.0, 255.0)
    if rng.random() < 0.35:
        dx, dy = rng.randint(-2, 2), rng.randint(-2, 2)
        arr = np.roll(np.roll(arr, dy, axis=0), dx, axis=1)
    return arr.astype(np.uint8)


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    rng = random.Random(20261203)

    # 1. Load clean frames from 112634 (f_0001..f_0015 before overlay!) and 111402 (f_0001..f_0008 before overlay!)
    bd_frames = [
        crop_board_384x320(REC_DIR / "scan3fps_112634" / f"f_{i:04d}.jpg")
        for i in range(1, 13)
    ]
    bd_val_frames = [
        crop_board_384x320(REC_DIR / "scan3fps_112634" / f"f_{i:04d}.jpg")
        for i in range(13, 16)
    ]
    bl_frames = [
        crop_board_384x320(REC_DIR / "scan3fps_111402" / f"f_{i:04d}.jpg")
        for i in range(1, 9)
    ]

    # Collect per-element real Blood-Drain cell pools from 112634 train frames
    bd_cells_pool: list[tuple[np.ndarray, int]] = []
    for frm in bd_frames:
        cells = extract_64_cells(frm)
        for ci, cell in enumerate(cells):
            r, c = divmod(ci, 6)
            bd_cells_pool.append((cell, EL_MAP[GT_112634[r][c]]))

    # Collect real Blessed Shield patches and clean normal cell pools from 111402
    bl_pos_patches: list[np.ndarray] = []
    norm_cells_pool: list[tuple[np.ndarray, int]] = []
    for frm in bl_frames:
        cells = extract_64_cells(frm)
        for ci, cell in enumerate(cells):
            r, c = divmod(ci, 6)
            el_i = EL_MAP[GT_111402[r][c]]
            if (r, c) in BLESSED_111402:
                bl_pos_patches.append(cell)
            else:
                norm_cells_pool.append((cell, el_i))

    shield_rgb, shield_alpha = build_blessed_shield_overlay(bl_pos_patches)

    # =========================================================
    # A. Build boards_6x5_20261203.npz for BoardMasterV3-XL
    # =========================================================
    fa_l, fb_l, tg_l, mk_l, grp_l = [], [], [], [], []

    # A1. Real 112634 full pairs (6 pairs)
    for k in range(0, len(bd_frames) - 1, 2):
        fa_l.append(bd_frames[k])
        fb_l.append(bd_frames[k + 1])
        t_arr = np.zeros((30, 47), dtype=np.float32)
        m_arr = np.zeros((30, 47), dtype=np.float32)
        for ci in range(30):
            r, c = divmod(ci, 6)
            t_arr[ci], m_arr[ci] = make_cell_target_and_mask(EL_MAP[GT_112634[r][c]], True)
        tg_l.append(t_arr)
        mk_l.append(m_arr)
        grp_l.append("real_xm15_20261203_112634")

    # A2. 80 cell-shuffled 30/30 authentic Blood-Drain boards (oversampling Hearts & Fires evenly!)
    by_el_bd = {e: [p for (p, ei) in bd_cells_pool if ei == e] for e in range(6)}
    for s_i in range(80):
        ba = np.zeros((320, 384, 3), dtype=np.uint8)
        bb = np.zeros((320, 384, 3), dtype=np.uint8)
        t_arr = np.zeros((30, 47), dtype=np.float32)
        m_arr = np.zeros((30, 47), dtype=np.float32)
        # Balanced random element layout across all 6 colors (heavy Heart/Fire coverage!)
        for ci in range(30):
            r, c = divmod(ci, 6)
            el_i = rng.choices([0, 1, 2, 3, 4, 5], weights=[1.1, 1.3, 1.0, 1.1, 1.1, 1.6], k=1)[0]
            p1 = jitter_patch(rng.choice(by_el_bd[el_i]), rng)
            p2 = jitter_patch(p1, rng)
            ba[r * 64 : (r + 1) * 64, c * 64 : (c + 1) * 64] = p1
            bb[r * 64 : (r + 1) * 64, c * 64 : (c + 1) * 64] = p2
            t_arr[ci], m_arr[ci] = make_cell_target_and_mask(el_i, True)
        fa_l.append(ba)
        fb_l.append(bb)
        tg_l.append(t_arr)
        mk_l.append(m_arr)
        grp_l.append(f"real_xm15_20261203_bd_shuf_{s_i:02d}")

    # A3. Real 111402 Blessed Shield pairs (4 pairs) + 30 shuffled multi-color Blessed Shield boards
    for k in range(0, len(bl_frames) - 1, 2):
        fa_l.append(bl_frames[k])
        fb_l.append(bl_frames[k + 1])
        t_arr = np.zeros((30, 47), dtype=np.float32)
        m_arr = np.zeros((30, 47), dtype=np.float32)
        for ci in range(30):
            r, c = divmod(ci, 6)
            t_arr[ci], m_arr[ci] = make_cell_target_and_mask(EL_MAP[GT_111402[r][c]], False)
        tg_l.append(t_arr)
        mk_l.append(m_arr)
        grp_l.append("real_xm15_20261203_111402")

    by_el_norm = {e: [p for (p, ei) in norm_cells_pool if ei == e] for e in range(6)}
    # Fire orbs in 111402 are all blessed, so borrow clean Fire cells from boards_6x5_train if needed
    by_el_norm[1] = list(bl_pos_patches)
    for s_i in range(30):
        ba = np.zeros((320, 384, 3), dtype=np.uint8)
        bb = np.zeros((320, 384, 3), dtype=np.uint8)
        t_arr = np.zeros((30, 47), dtype=np.float32)
        m_arr = np.zeros((30, 47), dtype=np.float32)
        blessed_el = rng.randrange(6)
        for ci in range(30):
            r, c = divmod(ci, 6)
            el_i = rng.randrange(6)
            base_p = rng.choice(by_el_norm[el_i])
            if el_i == blessed_el and el_i != 1:
                comp = base_p.astype(np.float32) * (1.0 - shield_alpha) + shield_rgb * shield_alpha
                base_p = np.clip(comp, 0.0, 255.0).astype(np.uint8)
            p1 = jitter_patch(base_p, rng)
            p2 = jitter_patch(p1, rng)
            ba[r * 64 : (r + 1) * 64, c * 64 : (c + 1) * 64] = p1
            bb[r * 64 : (r + 1) * 64, c * 64 : (c + 1) * 64] = p2
            t_arr[ci], m_arr[ci] = make_cell_target_and_mask(el_i, False)
        fa_l.append(ba)
        fb_l.append(bb)
        tg_l.append(t_arr)
        mk_l.append(m_arr)
        grp_l.append(f"real_xm15_20261203_bl_shuf_{s_i:02d}")

    np.savez_compressed(
        OUT_DIR / "boards_6x5_20261203.npz",
        frame_a=np.stack(fa_l, axis=0),
        frame_b=np.stack(fb_l, axis=0),
        targets=np.stack(tg_l, axis=0),
        masks=np.stack(mk_l, axis=0),
        groups=np.asarray(grp_l),
    )
    print(f"[Supplement] Saved boards_6x5_20261203.npz: {len(fa_l)} boards (86 Blood-Drain + 34 Blessed/Normal)")

    # =========================================================
    # B. Build badge_micro_20261203_{train,val}.npz for BadgeMicroNet-XL
    # =========================================================
    def build_micro_split(n_bl_synth: int, n_norm_neg: int, n_bd_neg: int, use_val_bd: bool) -> dict[str, np.ndarray]:
        imgs, races, marks, trafs, monos, qs, bls, mus = [], [], [], [], [], [], [], []
        # 1) Real Fire Blessed Shield patches (4 per frame)
        src_bl = bl_pos_patches[-8:] if use_val_bd else bl_pos_patches[:-8]
        for p in src_bl:
            for _ in range(1 if use_val_bd else 3):
                imgs.append(p.copy() if use_val_bd else jitter_patch(p, rng))
                races.append(0); marks.append(0); trafs.append(0); monos.append(-1)
                qs.append(0.0); bls.append(1.0); mus.append(0.0)
        # 2) Multi-color Blessed Shield patches (all 6 elements with real metallic shield rim!)
        for _ in range(n_bl_synth):
            el_i = rng.choice([0, 2, 3, 4, 5])
            base_p = rng.choice(by_el_norm[el_i]).astype(np.float32)
            a_scale = rng.uniform(0.88, 1.0)
            comp = base_p * (1.0 - shield_alpha * a_scale) + shield_rgb * (shield_alpha * a_scale)
            imgs.append(jitter_patch(np.clip(comp, 0.0, 255.0).astype(np.uint8), rng))
            races.append(0); marks.append(0); trafs.append(0); monos.append(-1)
            qs.append(0.0); bls.append(1.0); mus.append(0.0)
        # 3) Hard-negative real Xiaomi 15 normal orbs (fixes false BEAST race on Heart/Wood/Water/Light/Dark!)
        for _ in range(n_norm_neg):
            el_i = rng.choice([0, 2, 3, 4, 5])
            p = rng.choice(by_el_norm[el_i])
            imgs.append(p.copy() if use_val_bd else jitter_patch(p, rng))
            races.append(0); marks.append(0); trafs.append(0); monos.append(-1)
            qs.append(0.0); bls.append(0.0); mus.append(0.0)
        # 4) Hard-negative real Xiaomi 15 dark Blood-Drain orbs (fixes false Race/Traffic on Blood-Drain!)
        bd_src = [c for frm in bd_val_frames for c in extract_64_cells(frm)] if use_val_bd else [p for (p, _) in bd_cells_pool]
        for _ in range(n_bd_neg):
            p = rng.choice(bd_src)
            imgs.append(p.copy() if use_val_bd else jitter_patch(p, rng))
            races.append(0); marks.append(0); trafs.append(0); monos.append(-1)
            qs.append(0.0); bls.append(0.0); mus.append(0.0)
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

    micro_tr = build_micro_split(n_bl_synth=240, n_norm_neg=360, n_bd_neg=360, use_val_bd=False)
    micro_va = build_micro_split(n_bl_synth=40, n_norm_neg=80, n_bd_neg=80, use_val_bd=True)
    np.savez_compressed(OUT_DIR / "badge_micro_20261203_train.npz", **micro_tr)
    np.savez_compressed(OUT_DIR / "badge_micro_20261203_val.npz", **micro_va)
    print(f"[Supplement] Saved badge_micro_20261203: train={len(micro_tr['images'])} (blessed={int(micro_tr['is_blessed'].sum())}), val={len(micro_va['images'])} (blessed={int(micro_va['is_blessed'].sum())})")

    # =========================================================
    # C. Extract real cyan ICON_ORB_PROTECTION RGBA sprite + clean strips for EnemyIconV3
    # =========================================================
    ei_dir = OUT_DIR / "enemy_icon_20261203"
    ei_dir.mkdir(parents=True, exist_ok=True)
    im14_full = np.asarray(Image.open(REC_DIR / "scan3fps_111402" / "f_0001.jpg").convert("RGB"))
    # Exact shield icon sits at x=114..144, y=362..393 on 720x1600
    patch = im14_full[361:394, 113:145]  # (33, 32, 3)
    sh_h, sh_w = patch.shape[:2]
    # Build clean shield silhouette alpha mask (interior bright cyan/white + dark teal outline)
    r_c, g_c, b_c = patch[:, :, 0].astype(int), patch[:, :, 1].astype(int), patch[:, :, 2].astype(int)
    is_shield_fg = ((b_c > r_c + 12) & (g_c > r_c + 4) & (b_c >= 95)) | ((b_c >= 45) & (g_c >= 45) & (r_c <= 55) & (b_c >= r_c + 8))
    # Morphological 1-px dilate to keep crisp dark outline, exclude outer 1px border
    yy, xx = np.mgrid[0:sh_h, 0:sh_w]
    in_oval = (((xx - sh_w * 0.48) / (sh_w * 0.46)) ** 2 + ((yy - sh_h * 0.48) / (sh_h * 0.48)) ** 2) <= 1.05
    alpha_sh = (is_shield_fg & in_oval).astype(np.uint8) * 255
    rgba = np.concatenate([patch, alpha_sh[..., None]], axis=-1)
    Image.fromarray(rgba, mode="RGBA").save(ei_dir / "real_cyan_orb_protection.png")

    # Save clean upper strips (y=0.06..0.44 resized to 512x288) for 111402 (pos), 111802 (neg), 112634 (neg)
    strip_records = []
    for tag, src_frames, is_pos in [
        ("111402", [1, 3, 5, 7], True),
        ("111802", [1, 10, 20], False),
        ("112634", [1, 6, 12], False),
    ]:
        for fi in src_frames:
            fp = REC_DIR / f"scan3fps_{tag}" / f"f_{fi:04d}.jpg"
            im = Image.open(fp).convert("RGB")
            W0, H0 = im.size
            y0, y1 = int(H0 * 0.06), int(H0 * 0.44)
            strip = im.crop((0, y0, W0, y1)).resize((512, 288), Image.Resampling.BILINEAR)
            out_sp = ei_dir / f"strip_{tag}_{fi:04d}.png"
            strip.save(out_sp)
            boxes = []
            if is_pos:
                # Shield box in full 720x1600: x=113..145, y=361..394 -> normalized inside strip [0..W0, y0..y1]
                bx1, bx2 = 113.0 / W0, 145.0 / W0
                by1, by2 = (361.0 - y0) / (y1 - y0), (394.0 - y0) / (y1 - y0)
                boxes.append({
                    "class_id": "ICON_ORB_PROTECTION",
                    "bbox_norm": [round(bx1, 4), round(by1, 4), round(bx2, 4), round(by2, 4)],
                    "elem_mask": [0, 0, 0, 0, 0, 0],
                    "is_strict": False,
                    "is_enchanted": False,
                    "has_digit": False,
                })
            strip_records.append({
                "media_path": str(out_sp),
                "split": "train",
                "is_clean_negative": not is_pos,
                "boxes": boxes,
            })
    (ei_dir / "strips_20261203.json").write_text(json.dumps(strip_records, indent=2), encoding="utf-8")
    print(f"[Supplement] Saved enemy_icon_20261203: 1 real cyan shield RGBA sprite + {len(strip_records)} strips")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
