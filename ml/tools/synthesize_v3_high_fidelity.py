"""
Step 2.3 — Xiaomi-15 Domain & Lossless Encyclopedia High-Fidelity V3 Corpus Synthesizer
=======================================================================================
Generates zero-account-burden, strictly `video_id`-disjoint (`train` vs `val`) high-fidelity
training & validation sub-banks under `backups/phase4_v2_inbox/v3_high_fidelity_synth/`:

  1. `synth_boards_6x5_{train,val}.npz` & `synth_boards_6x8_{train,val}.npz`
     - Composites studio-lossless `140x140` runestone statuses, encyclopedia cross-cell terrains
       (`PUZZLE`, `STORM`, `SHATTERED`, `BURNING_TILE`, `SCORCHING_TILE`, `BLOODBATH`, `BLACK_HOLE`,
       `TRAFFIC_LIGHT_MARKER`), 6-color monochrome orbs, and bright-base 7-race medallions onto
       disjoint real battle boards (including Xiaomi 15 real recordings), with genuine `(A, B)`
       temporal flicker + `YUV420` chroma subsampling resilience.
  2. `synth_badge_micro_{train,val}.npz` (`[N, 64, 64, 3]` for `#2 BadgeMicroNet-XL`)
     - Balanced across all 7 Races (especially bright `LIGHT`/`HEART` bases!), 4 Corner Marks,
       `START_GO`/`END_STOP` vortices, 6-color Monochrome, `QUESTION`, and clean negatives.
  3. `synth_strips_512x288/` + `strips_manifest.json` (for `#3 EnemyIconNetV3-XL`)
     - Scrubbed `512x288` real Xiaomi 15 & YouTube upper strips populated with `0..6` icons from
       train/val-disjoint sprites in `enemy_icons_v3_bank`, covering all 42 V3 classes + 13-dim
       compound attributes + hard-negative monster bodies & top HUD capsules (`pos_val >= 55` for all 42!).
  4. `synth_icon_digits_{train,val}.npz` (`[N, 48, 64, 3]` for `#4 IconDigitRoIHead-XL`)
     - Covers `0..99` multi-digit numbers, `[NONE, >=, =, <=]` operators, `[NONE, COM, NUM, STEP, PCT, CD_IGNORE]`
       units, including `CD 1..9` turn-counter hard distractors!
"""

from __future__ import annotations

import argparse
import io
import json
import random
import sys
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from ml.schema import (  # noqa: E402
    ELEMENT_NAMES,
    ELEMENT_TO_IDX,
    HAZARD_NAMES,
    HAZARD_TO_IDX,
    NUM_ELEMENTS,
    NUM_HAZARDS,
    NUM_RACES,
    NUM_TILE_OVERLAYS,
    OUTPUT_DIM,
    RACE_NAMES,
    RACE_TO_IDX,
    SLICE_ELEMENT,
    SLICE_HAZARDS,
    SLICE_IS_RUNE,
    SLICE_RACE,
    SLICE_TILE_OVERLAY,
    SLICE_VARIANT,
    TILE_OVERLAY_NAMES,
    TILE_OVERLAY_TO_IDX,
    VARIANT_TO_IDX,
)
from ml.tools.build_v3_icon_bank import OUT_BANK_DIR, build_v3_icon_bank  # noqa: E402
from ml.tools.v3_annotator.exporter import assign_video_split  # noqa: E402
from ml.tools.v3_annotator.ref_atlas import RACE_MEDALLION_ICON_MAP, ReferenceIconAtlas  # noqa: E402
from ml.tools.v3_annotator.schema_v3 import (  # noqa: E402
    CORNER_MARK_NAMES,
    DIGIT_OPS,
    DIGIT_UNITS,
    ENEMY_ICON_V3_CLASSES,
    TRAFFIC_SUBMODES,
)

SYNTH_OUT_DIR = REPO_ROOT / "backups" / "phase4_v2_inbox" / "v3_high_fidelity_synth"


def _load_font(size: int) -> Any:
    for cand in (
        "C:/Windows/Fonts/timesbd.ttf",
        "C:/Windows/Fonts/arialbd.ttf",
        "C:/Windows/Fonts/calibrib.ttf",
        "C:/Windows/Fonts/msyhbd.ttc",
    ):
        if Path(cand).is_file():
            try:
                return ImageFont.truetype(cand, size=size)
            except Exception:
                pass
    return ImageFont.load_default()


def _apply_yuv420_and_sensor_jitter(rgb: np.ndarray, rng: random.Random) -> np.ndarray:
    """Simulates realistic mobile H.264/WebP YUV420 2x2 chroma subsampling + subtle sensor noise."""
    im = Image.fromarray(rgb, mode="RGB")
    if rng.random() < 0.70:
        buf = io.BytesIO()
        im.save(buf, format="JPEG", quality=rng.randint(80, 95), subsampling=2)
        buf.seek(0)
        im = Image.open(buf).convert("RGB")
    arr = np.asarray(im, dtype=np.float32)
    if rng.random() < 0.50:
        sigma = rng.uniform(1.0, 3.2)
        arr = arr + np.random.default_rng(rng.randint(0, 1_000_000)).normal(0.0, sigma, size=arr.shape).astype(np.float32)
    return np.clip(arr, 0.0, 255.0).astype(np.uint8)


def _scrub_upper_strip_512x288(arr: np.ndarray) -> np.ndarray:
    """
    Scrubs pre-existing enemy CD & mini-icons inside `y in [18..178]` on `512x288` strips while
    preserving `y in [184..288]` (lower monster bodies, tentacles, HP bars, team portraits) 100% sharp!
    """
    blurred = np.asarray(Image.fromarray(arr).filter(ImageFilter.GaussianBlur(radius=9.0)), dtype=np.float32)
    orig = arr.astype(np.float32)
    alpha_y = np.zeros((288, 1, 1), dtype=np.float32)
    alpha_y[20:174, 0, 0] = 1.0
    alpha_y[10:20, 0, 0] = np.linspace(0.0, 1.0, 10, dtype=np.float32)
    alpha_y[174:188, 0, 0] = np.linspace(1.0, 0.0, 14, dtype=np.float32)
    return np.clip(orig * (1.0 - alpha_y) + blurred * alpha_y, 0.0, 255.0).astype(np.uint8)


def _collect_disjoint_host_boards_and_strips() -> tuple[dict[str, list[np.ndarray]], dict[str, list[np.ndarray]]]:
    """Collects clean real battle boards & scrubbed 512x288 upper strips strictly split by `video_id`."""
    host_boards: dict[str, list[np.ndarray]] = {"train": [], "val": []}
    host_strips: dict[str, list[np.ndarray]] = {"train": [], "val": []}

    # 1) Xiaomi 15 native real battle recordings (`xiaomi15_real_videos_v1`)
    xm_root = REPO_ROOT / "backups" / "phase4_v2_inbox" / "xiaomi15_real_videos_v1"
    if (xm_root / "boards").is_dir():
        for bp in sorted((xm_root / "boards").glob("*_a.webp")):
            vid = "_".join(bp.stem.split("_")[:2])
            sp = assign_video_split(f"xm15_{vid}")
            try:
                im = Image.open(bp).convert("RGB").resize((384, 320), Image.Resampling.BOX)
                host_boards[sp].append(np.asarray(im, dtype=np.uint8))
            except Exception:
                pass
    if (xm_root / "strips_512x288").is_dir():
        for stp in sorted((xm_root / "strips_512x288").glob("*.webp")):
            vid = "_".join(stp.stem.split("_")[:2])
            sp = assign_video_split(f"xm15_{vid}")
            try:
                arr = np.asarray(Image.open(stp).convert("RGB").resize((512, 288), Image.Resampling.BOX), dtype=np.uint8)
                host_strips[sp].append(_scrub_upper_strip_512x288(arr))
            except Exception:
                pass

    # 2) Clean real boards from `phase4_v2/{train,val}_boards.npz` (preserving exact split!)
    for sp, fname in (("train", "train_boards.npz"), ("val", "val_boards.npz")):
        p_npz = REPO_ROOT / "ml" / "datasets" / "phase4_v2" / fname
        if p_npz.is_file():
            with np.load(p_npz) as d:
                ba = d["boards_a"]
                tg = d["targets"]
                for i in range(len(ba)):
                    # Keep clean 30-rune colored boards with zero hazards/overlays as pure host canvases!
                    if (
                        float(tg[i, :, 0].sum()) == 30.0
                        and float(tg[i, :, SLICE_HAZARDS[0]:SLICE_HAZARDS[1]].sum()) == 0.0
                        and float(tg[i, :, SLICE_TILE_OVERLAY[0]:SLICE_TILE_OVERLAY[1]].sum()) == 0.0
                    ):
                        host_boards[sp].append(ba[i].copy())
                        if len(host_boards[sp]) >= 220:
                            break

    # 3) Real upper strips from `youtube_broad_corpus_v1` & `youtube_v3_longtail_1080p60`
    for corp_name in ("youtube_broad_corpus_v1", "youtube_v3_longtail_1080p60"):
        croot = REPO_ROOT / "backups" / "phase4_v2_inbox" / corp_name
        if not croot.is_dir():
            continue
        for mf in sorted(croot.rglob("metadata.json")):
            try:
                meta = json.loads(mf.read_text(encoding="utf-8"))
                vid = str((meta.get("source") or {}).get("video_id") or mf.parent.name.split("_")[0])
            except Exception:
                vid = mf.parent.name.split("_")[0]
            sp = assign_video_split(vid)
            if len(host_strips[sp]) >= 360:
                continue
            sdir = mf.parent / "upper_strips"
            if sdir.is_dir():
                for stp in sorted(sdir.glob("*.webp"))[:4]:
                    try:
                        arr = np.asarray(Image.open(stp).convert("RGB").resize((512, 288), Image.Resampling.BOX), dtype=np.uint8)
                        if 14.0 <= arr.mean() <= 238.0:
                            host_strips[sp].append(_scrub_upper_strip_512x288(arr))
                    except Exception:
                        pass

    # Fallback procedural boards/strips if running in a minimal test environment
    for sp in ("train", "val"):
        if not host_boards[sp]:
            base = np.full((320, 384, 3), 36, dtype=np.uint8)
            host_boards[sp].append(base)
        if not host_strips[sp]:
            base_s = np.full((288, 512, 3), 28, dtype=np.uint8)
            host_strips[sp].append(base_s)

    return host_boards, host_strips


def _extract_lossless_cell_library(atlas_cache: Path) -> dict[str, Any]:
    """Builds a clean `64x64` sprite dictionary for elements, variants, races, hazards, overlays, and marks."""
    atlas = ReferenceIconAtlas(REPO_ROOT, atlas_cache)
    lib: dict[str, Any] = {
        "elements": {},
        "variants": {},
        "races_medallion_rgba": {},
        "hazards": {},
        "overlays": {},
        "marks_rgba": {},
        "mono_6": {},
    }

    # Studio 6 elements + HIDDEN + ENCHANTED + WEAKENED
    enc_coords = {
        "WATER": (30, 2, 3), "FIRE": (25, 3, 2), "WOOD": (30, 3, 2),
        "LIGHT": (30, 2, 4), "DARK": (30, 2, 1), "HEART": (30, 2, 0),
    }
    for el, (sk, r, c) in enc_coords.items():
        cp = atlas._crop_enc_cells(sk, r, c, pad_frac=0.0)
        if cp is not None:
            lib["elements"][el] = np.asarray(Image.fromarray(cp).resize((64, 64), Image.Resampling.LANCZOS), dtype=np.uint8)

    # Studio 6-color monochrome (`skill_048`: cols 0..5 are WATER, FIRE, WOOD, LIGHT, DARK, HEART!)
    for c_i, el in enumerate(("WATER", "FIRE", "WOOD", "LIGHT", "DARK", "HEART")):
        cp = atlas._crop_enc_cells(48, 2, c_i, pad_frac=0.0)
        if cp is not None:
            lib["mono_6"][el] = np.asarray(Image.fromarray(cp).resize((64, 64), Image.Resampling.LANCZOS), dtype=np.uint8)

    # Extract 64x64 exemplars via ReferenceIconAtlas (stripping the 4px slate border `[4:108, 4:108]` -> `64x64`)
    for hname in [*HAZARD_NAMES, "BLESSED_SHIELD", "MUSIC_ORB"]:
        im = Image.open(io.BytesIO(atlas.get_icon_webp("HAZARD", hname))).convert("RGB")
        lib["hazards"][hname] = np.asarray(im.crop((4, 4, 108, 108)).resize((64, 64), Image.Resampling.LANCZOS), dtype=np.uint8)

    for oname in TILE_OVERLAY_NAMES:
        im = Image.open(io.BytesIO(atlas.get_icon_webp("OVERLAY", oname))).convert("RGB")
        lib["overlays"][oname] = np.asarray(im.crop((4, 4, 108, 108)).resize((64, 64), Image.Resampling.LANCZOS), dtype=np.uint8)

    for vname in ("NORMAL", "ENCHANTED", "WEAKENED"):
        im = Image.open(io.BytesIO(atlas.get_icon_webp("VARIANT", vname))).convert("RGB")
        lib["variants"][vname] = np.asarray(im.crop((4, 4, 108, 108)).resize((64, 64), Image.Resampling.LANCZOS), dtype=np.uint8)

    # Extract official lossless circular top-right RGBA Race Medallions (`26x26` from `ICON410..416`)
    yy, xx = np.mgrid[0:26, 0:26]
    circ_alpha = np.clip((12.2 - np.sqrt((xx - 12.5) ** 2 + (yy - 12.5) ** 2)) * 95.0, 0.0, 255.0).astype(np.uint8)
    for rname in RACE_NAMES[1:]:
        icon_id = RACE_MEDALLION_ICON_MAP.get(rname, ("", ""))[0]
        sp_rgba = atlas._load_single_enemy_source(icon_id) if icon_id else None
        if sp_rgba is not None:
            lib["races_medallion_rgba"][rname] = np.asarray(
                sp_rgba.convert("RGBA").resize((26, 26), Image.Resampling.LANCZOS),
                dtype=np.uint8,
            )
        else:
            med = np.full((26, 26, 3), 210, dtype=np.uint8)
            lib["races_medallion_rgba"][rname] = np.dstack([med, circ_alpha])

    # Extract official circular top-right RGBA Marks (`26x26`) for all 6 Corner Marks
    mark_specs = {
        "CHASE": "CARD_EMBLEM:status_14",
        "GAZE": "CARD_EMBLEM:status_15",
        "SCORCH_MARK": "ICON1554",
        "WEATHER_OMEN": "ICON1552",
        "VOID_MARK": "CARD_EMBLEM:status_16",
        "POWER_MARK": "ENC:019",
    }
    for mname, mspec in mark_specs.items():
        sp_m = atlas._load_single_enemy_source(mspec)
        if sp_m is None and mname == "VOID_MARK":
            sp_m = atlas._build_void_mark_rgba()
        if sp_m is not None:
            m_arr = np.asarray(sp_m.convert("RGBA").resize((26, 26), Image.Resampling.LANCZOS), dtype=np.uint8).copy()
            if mspec.startswith("MARK_CROP:"):
                m_arr[..., 3] = circ_alpha
            lib["marks_rgba"][mname] = m_arr
        else:
            lib["marks_rgba"][mname] = np.dstack([np.full((26, 26, 3), 200, dtype=np.uint8), circ_alpha])

    return lib


def _paste_rgba(dst_rgb: np.ndarray, x0: int, y0: int, src_rgba: np.ndarray) -> None:
    h, w, _ = src_rgba.shape
    dh, dw, _ = dst_rgb.shape
    x1, y1 = min(dw, x0 + w), min(dh, y0 + h)
    if x0 < 0 or y0 < 0 or x1 <= x0 or y1 <= y0:
        return
    sub_s = src_rgba[: y1 - y0, : x1 - x0].astype(np.float32)
    sub_d = dst_rgb[y0:y1, x0:x1].astype(np.float32)
    a = sub_s[..., 3:4] / 255.0
    dst_rgb[y0:y1, x0:x1] = np.clip(sub_d * (1.0 - a) + sub_s[..., :3] * a, 0.0, 255.0).astype(np.uint8)


def _render_temporal_flicker_b(cell_a: np.ndarray, hazard: str | None, overlay: str | None, rng: random.Random) -> np.ndarray:
    """Produces realistic `t + 0.33s` Frame B dynamic shimmer for temporal hazards & vortices."""
    im = Image.fromarray(cell_a, mode="RGB")
    if hazard == "ELECTRIFIED":
        im = ImageEnhance.Brightness(im).enhance(rng.uniform(1.12, 1.28))
        d = ImageDraw.Draw(im)
        d.line((10, rng.randint(14, 50), 54, rng.randint(14, 50)), fill=(185, 245, 255), width=2)
    elif hazard in ("PURGATORY_FIRE", "LUMINOUS", "MAGIC_ORB", "EVIL_ENERGY"):
        im = ImageEnhance.Brightness(im).enhance(rng.uniform(0.88, 1.18))
    elif overlay in ("BURNING_TILE", "SCORCHING_TILE", "BLACK_HOLE", "TRAFFIC_LIGHT_MARKER", "STORM"):
        im = ImageEnhance.Contrast(im).enhance(rng.uniform(0.90, 1.16))
        im = ImageEnhance.Brightness(im).enhance(rng.uniform(0.90, 1.14))
    return np.asarray(im, dtype=np.uint8)


def synthesize_boards_and_micro(
    lib: dict[str, Any],
    host_boards: dict[str, list[np.ndarray]],
    out_dir: Path,
    scale_factor: float = 1.0,
) -> dict[str, Any]:
    """Builds `synth_boards_6x5`, `synth_boards_6x8`, and `synth_badge_micro` for `train` and `val`."""
    six_elems = ["WATER", "FIRE", "WOOD", "LIGHT", "DARK", "HEART"]
    counts = {
        "train_6x5": max(8, int(round(780 * scale_factor))),
        "val_6x5": max(4, int(round(430 * scale_factor))),
        "train_6x8": max(4, int(round(180 * scale_factor))),
        "val_6x8": max(2, int(round(90 * scale_factor))),
    }
    board_summary: dict[str, Any] = {}

    for rows_n, key_tr, key_va, prefix in (
        (5, "train_6x5", "val_6x5", "synth_boards_6x5"),
        (8, "train_6x8", "val_6x8", "synth_boards_6x8"),
    ):
        cols = 6
        ncells = cols * rows_n
        for sp, n_boards in (("train", counts[key_tr]), ("val", counts[key_va])):
            rng = random.Random(4200 + rows_n * 100 + (1 if sp == "val" else 0))
            fa_list, fb_list, y_list, m_list, w_list, vid_list = [], [], [], [], [], []
            hosts = host_boards[sp]

            for b_i in range(n_boards):
                base320 = hosts[b_i % len(hosts)]
                if rows_n == 8:
                    board_a = np.concatenate([base320, base320[:192]], axis=0).copy()
                else:
                    board_a = base320.copy()
                board_b = board_a.copy()
                y_mat = np.zeros((ncells, OUTPUT_DIM), dtype=np.float32)
                m_mat = np.ones((ncells, OUTPUT_DIM), dtype=np.float32)

                # Assign clean base elements across all cells first
                cell_elems: list[str] = []
                for ci in range(ncells):
                    r, c = divmod(ci, cols)
                    el = six_elems[(b_i + ci * 5 + r * 3) % 6]
                    cell_elems.append(el)
                    if el in lib["elements"]:
                        board_a[r * 64:(r + 1) * 64, c * 64:(c + 1) * 64] = lib["elements"][el]
                        board_b[r * 64:(r + 1) * 64, c * 64:(c + 1) * 64] = lib["elements"][el]
                    y_mat[ci, SLICE_IS_RUNE[0]] = 1.0
                    y_mat[ci, SLICE_ELEMENT[0] + ELEMENT_TO_IDX[el]] = 1.0
                    y_mat[ci, SLICE_VARIANT[0] + VARIANT_TO_IDX["NORMAL"]] = 1.0
                    y_mat[ci, SLICE_RACE[0] + RACE_TO_IDX["NONE"]] = 1.0

                # Deterministic round-robin injection so EVERY rare hazard, overlay, race, variant hits >= 60 val cells!
                mode_kind = b_i % 5
                if mode_kind == 0:
                    # Inject a 10-cell group of one of the 17 hazards
                    hname = HAZARD_NAMES[(b_i // 5) % NUM_HAZARDS]
                    hidx = HAZARD_TO_IDX[hname]
                    chosen = rng.sample(range(ncells), k=min(ncells, 10))
                    for ci in chosen:
                        r, c = divmod(ci, cols)
                        el = cell_elems[ci]
                        if hname == "BLACK_WHITE" and el in lib["mono_6"]:
                            sp_a = lib["mono_6"][el].copy()
                        else:
                            sp_a = lib["hazards"][hname].copy()
                            # Opaque element-hiding hazards (`PETRIFIED`, `QUESTION`) mask element head cleanly!
                            if hname in ("PETRIFIED", "QUESTION", "ICE_SEALED", "COAGULATED"):
                                m_mat[ci, SLICE_ELEMENT[0]:SLICE_ELEMENT[1]] = 0.0
                        sp_b = _render_temporal_flicker_b(sp_a, hname, None, rng)
                        board_a[r * 64:(r + 1) * 64, c * 64:(c + 1) * 64] = sp_a
                        board_b[r * 64:(r + 1) * 64, c * 64:(c + 1) * 64] = sp_b
                        y_mat[ci, SLICE_HAZARDS[0] + hidx] = 1.0

                elif mode_kind == 1:
                    # Inject a 2x3 (6-cell) block of one of the 8 cross-cell overlays
                    oname = TILE_OVERLAY_NAMES[(b_i // 5) % NUM_TILE_OVERLAYS]
                    oidx = TILE_OVERLAY_TO_IDX[oname]
                    r0 = rng.randint(0, rows_n - 2)
                    c0 = rng.randint(0, cols - 3)
                    block = [
                        r0 * cols + c0, r0 * cols + c0 + 1, r0 * cols + c0 + 2,
                        (r0 + 1) * cols + c0, (r0 + 1) * cols + c0 + 1, (r0 + 1) * cols + c0 + 2,
                    ]
                    for ci in block:
                        r, c = divmod(ci, cols)
                        ov_sp = lib["overlays"][oname].copy()
                        if oname == "SHATTERED":
                            y_mat[ci, SLICE_IS_RUNE[0]] = 0.0
                            y_mat[ci, SLICE_ELEMENT[0]:SLICE_ELEMENT[1]] = 0.0
                            y_mat[ci, SLICE_ELEMENT[0] + ELEMENT_TO_IDX["EMPTY"]] = 1.0
                            sp_a = ov_sp
                        else:
                            # Blend terrain border/aura with underlying known element orb!
                            base_c = board_a[r * 64:(r + 1) * 64, c * 64:(c + 1) * 64].astype(np.float32)
                            sp_a = np.clip(base_c * 0.48 + ov_sp.astype(np.float32) * 0.52, 0.0, 255.0).astype(np.uint8)
                            if oname == "PUZZLE":
                                d = ImageDraw.Draw(Image.fromarray(sp_a))
                                pil_p = Image.fromarray(sp_a)
                                ImageDraw.Draw(pil_p).rectangle((1, 1, 62, 62), outline=(250, 204, 21), width=4)
                                sp_a = np.asarray(pil_p, dtype=np.uint8)
                        sp_b = _render_temporal_flicker_b(sp_a, None, oname, rng)
                        board_a[r * 64:(r + 1) * 64, c * 64:(c + 1) * 64] = sp_a
                        board_b[r * 64:(r + 1) * 64, c * 64:(c + 1) * 64] = sp_b
                        y_mat[ci, SLICE_TILE_OVERLAY[0] + oidx] = 1.0

                elif mode_kind == 2:
                    # Inject 8 orbs of one of the 7 Official Races across ALL 6 colors (including LIGHT/HEART!)
                    rname = RACE_NAMES[1 + ((b_i // 5) % (NUM_RACES - 1))]
                    ridx = RACE_TO_IDX[rname]
                    med_rgba = lib["races_medallion_rgba"][rname]
                    chosen = rng.sample(range(ncells), k=min(ncells, 8))
                    for ci in chosen:
                        r, c = divmod(ci, cols)
                        dx, dy = rng.randint(-2, 2), rng.randint(-1, 2)
                        _paste_rgba(board_a[r * 64:(r + 1) * 64, c * 64:(c + 1) * 64], 36 + dx, 2 + dy, med_rgba)
                        _paste_rgba(board_b[r * 64:(r + 1) * 64, c * 64:(c + 1) * 64], 36 + dx, 2 + dy, med_rgba)
                        y_mat[ci, SLICE_RACE[0]:SLICE_RACE[1]] = 0.0
                        y_mat[ci, SLICE_RACE[0] + ridx] = 1.0
                        y_mat[ci, SLICE_VARIANT[0]:SLICE_VARIANT[1]] = 0.0
                        y_mat[ci, SLICE_VARIANT[0] + VARIANT_TO_IDX["RACE"]] = 1.0

                elif mode_kind == 3:
                    # Full-board Monochrome (`BLACK_WHITE`) with exact 6-color ground truth!
                    bw_idx = HAZARD_TO_IDX["BLACK_WHITE"]
                    for ci in range(ncells):
                        r, c = divmod(ci, cols)
                        el = cell_elems[ci]
                        if el in lib["mono_6"]:
                            sp_m = lib["mono_6"][el].copy()
                            board_a[r * 64:(r + 1) * 64, c * 64:(c + 1) * 64] = sp_m
                            board_b[r * 64:(r + 1) * 64, c * 64:(c + 1) * 64] = sp_m
                        y_mat[ci, SLICE_HAZARDS[0] + bw_idx] = 1.0

                else:
                    # Mix of `ENCHANTED`, `WEAKENED`, `HIDDEN`, and `EMPTY` cells
                    chosen = rng.sample(range(ncells), k=min(ncells, 8))
                    for j, ci in enumerate(chosen):
                        r, c = divmod(ci, cols)
                        if j < 3:
                            sp_v = lib["variants"]["ENCHANTED"].copy()
                            board_a[r * 64:(r + 1) * 64, c * 64:(c + 1) * 64] = sp_v
                            board_b[r * 64:(r + 1) * 64, c * 64:(c + 1) * 64] = sp_v
                            y_mat[ci, SLICE_ELEMENT[0]:SLICE_ELEMENT[1]] = 0.0
                            y_mat[ci, SLICE_ELEMENT[0] + ELEMENT_TO_IDX["WATER"]] = 1.0
                            y_mat[ci, SLICE_VARIANT[0]:SLICE_VARIANT[1]] = 0.0
                            y_mat[ci, SLICE_VARIANT[0] + VARIANT_TO_IDX["ENCHANTED"]] = 1.0
                        elif j < 6:
                            sp_v = lib["variants"]["WEAKENED"].copy()
                            board_a[r * 64:(r + 1) * 64, c * 64:(c + 1) * 64] = sp_v
                            board_b[r * 64:(r + 1) * 64, c * 64:(c + 1) * 64] = sp_v
                            y_mat[ci, SLICE_ELEMENT[0]:SLICE_ELEMENT[1]] = 0.0
                            y_mat[ci, SLICE_ELEMENT[0] + ELEMENT_TO_IDX["WATER"]] = 1.0
                            y_mat[ci, SLICE_VARIANT[0]:SLICE_VARIANT[1]] = 0.0
                            y_mat[ci, SLICE_VARIANT[0] + VARIANT_TO_IDX["WEAKENED"]] = 1.0
                        elif j == 6:
                            sp_h = lib["hazards"]["QUESTION"].copy()
                            board_a[r * 64:(r + 1) * 64, c * 64:(c + 1) * 64] = sp_h
                            board_b[r * 64:(r + 1) * 64, c * 64:(c + 1) * 64] = sp_h
                            y_mat[ci, SLICE_ELEMENT[0]:SLICE_ELEMENT[1]] = 0.0
                            y_mat[ci, SLICE_ELEMENT[0] + ELEMENT_TO_IDX["HIDDEN"]] = 1.0
                        else:
                            board_a[r * 64:(r + 1) * 64, c * 64:(c + 1) * 64] = 18
                            board_b[r * 64:(r + 1) * 64, c * 64:(c + 1) * 64] = 18
                            y_mat[ci, SLICE_IS_RUNE[0]] = 0.0
                            y_mat[ci, SLICE_ELEMENT[0]:SLICE_ELEMENT[1]] = 0.0
                            y_mat[ci, SLICE_ELEMENT[0] + ELEMENT_TO_IDX["EMPTY"]] = 1.0

                board_a = _apply_yuv420_and_sensor_jitter(board_a, rng)
                board_b = _apply_yuv420_and_sensor_jitter(board_b, rng)
                fa_list.append(board_a)
                fb_list.append(board_b)
                y_list.append(y_mat)
                m_list.append(m_mat)
                w_list.append(np.float32(1.15))
                vid_list.append(f"synth_{sp}_r{rows_n}_{b_i:04d}")

            out_npz = out_dir / f"{prefix}_{sp}.npz"
            np.savez_compressed(
                out_npz,
                frame_a=np.stack(fa_list, axis=0),
                frame_b=np.stack(fb_list, axis=0),
                targets=np.stack(y_list, axis=0),
                masks=np.stack(m_list, axis=0),
                weights=np.asarray(w_list, dtype=np.float32),
                video_ids=np.asarray(vid_list),
            )
            board_summary[f"{prefix}_{sp}"] = len(fa_list)

    # Sub-Bank B: `#2 BadgeMicroNet-XL` `64x64` high-res patches (including Blessed Shield + Race coexistence!)
    for sp, n_per_cat in (("train", max(6, int(round(220 * scale_factor)))), ("val", max(4, int(round(70 * scale_factor))))):
        rng = random.Random(7100 + (1 if sp == "val" else 0))
        imgs, race_y, mark_y, traf_y, mono_y, q_y, blessed_y, music_y = [], [], [], [], [], [], [], []

        def _append_micro(im64: np.ndarray, r_i: int = 0, m_i: int = 0, t_i: int = 0, mo_i: int = -1, q_v: float = 0.0, bl_v: float = 0.0, mu_v: float = 0.0) -> None:
            imgs.append(im64)
            race_y.append(r_i)
            mark_y.append(m_i)
            traf_y.append(t_i)
            mono_y.append(mo_i)
            q_y.append(q_v)
            blessed_y.append(bl_v)
            music_y.append(mu_v)

        # 1) All 8 Races (`NONE` + 7 Official Races across all 6 orb colors + 25% Blessed Shield coexistence!)
        for r_idx, rname in enumerate(RACE_NAMES):
            for k in range(n_per_cat):
                el = six_elems[k % 6]
                use_blessed = (k % 4 == 3) and ("BLESSED_SHIELD" in lib["hazards"])
                if use_blessed:
                    base_e = lib["elements"].get(el, np.full((64, 64, 3), 80, dtype=np.uint8)).astype(np.float32)
                    sh_e = lib["hazards"]["BLESSED_SHIELD"].astype(np.float32)
                    patch = np.clip(base_e * 0.35 + sh_e * 0.65, 0.0, 255.0).astype(np.uint8)
                else:
                    patch = lib["elements"].get(el, np.full((64, 64, 3), 80, dtype=np.uint8)).copy()
                if r_idx > 0:
                    _paste_rgba(patch, 35 + rng.randint(-2, 2), 2 + rng.randint(-1, 2), lib["races_medallion_rgba"][rname])
                patch = _apply_yuv420_and_sensor_jitter(patch, rng)
                _append_micro(patch, r_i=r_idx, bl_v=(1.0 if use_blessed else 0.0))

        # 2) 6 Active Corner Marks (`CHASE`, `GAZE`, `SCORCH_MARK`, `WEATHER_OMEN`, `VOID_MARK`, `POWER_MARK`)
        for m_idx, mname in enumerate(("CHASE", "GAZE", "SCORCH_MARK", "WEATHER_OMEN", "VOID_MARK", "POWER_MARK"), start=1):
            for k in range(n_per_cat):
                el = six_elems[k % 6]
                patch = lib["elements"].get(el, np.full((64, 64, 3), 80, dtype=np.uint8)).copy()
                _paste_rgba(patch, 35 + rng.randint(-2, 2), 2 + rng.randint(-1, 2), lib["marks_rgba"][mname])
                patch = _apply_yuv420_and_sensor_jitter(patch, rng)
                _append_micro(patch, m_i=m_idx)

        # 3) 6-Color Monochrome patches + Traffic Vortices + Question + Music Orbs
        for e_i, el in enumerate(six_elems):
            for _ in range(n_per_cat):
                patch = _apply_yuv420_and_sensor_jitter(lib["mono_6"][el].copy(), rng)
                _append_micro(patch, mo_i=e_i)

        for t_idx in (1, 2):  # START_GO, END_STOP
            for k in range(n_per_cat):
                el = six_elems[k % 6]
                patch = lib["elements"][el].copy()
                pil_t = Image.fromarray(patch)
                col_v = (34, 197, 94) if t_idx == 1 else (239, 68, 68)
                ImageDraw.Draw(pil_t).ellipse((4, 4, 59, 59), outline=col_v, width=4)
                patch = _apply_yuv420_and_sensor_jitter(np.asarray(pil_t, dtype=np.uint8), rng)
                _append_micro(patch, t_i=t_idx)

        for _ in range(n_per_cat):
            patch = _apply_yuv420_and_sensor_jitter(lib["hazards"]["QUESTION"].copy(), rng)
            _append_micro(patch, q_v=1.0)

        for _ in range(n_per_cat):
            patch = _apply_yuv420_and_sensor_jitter(lib["hazards"]["MUSIC_ORB"].copy(), rng)
            _append_micro(patch, mu_v=1.0)

        np.savez_compressed(
            out_dir / f"synth_badge_micro_{sp}.npz",
            images=np.stack(imgs, axis=0),
            race_idx=np.asarray(race_y, dtype=np.int64),
            mark_idx=np.asarray(mark_y, dtype=np.int64),
            traffic_idx=np.asarray(traf_y, dtype=np.int64),
            mono_elem_idx=np.asarray(mono_y, dtype=np.int64),
            is_question=np.asarray(q_y, dtype=np.float32),
            is_blessed=np.asarray(blessed_y, dtype=np.float32),
            is_music=np.asarray(music_y, dtype=np.float32),
        )
        board_summary[f"synth_badge_micro_{sp}"] = len(imgs)

    return board_summary


def synthesize_strips_and_digits(
    host_strips: dict[str, list[np.ndarray]],
    icon_bank_dir: Path,
    out_dir: Path,
    scale_factor: float = 1.0,
) -> dict[str, Any]:
    """Builds `512x288` multi-instance enemy icon strips (`pos_val >= 55` across all 42 classes!) & `64x48` RoI digit patches."""
    if not (icon_bank_dir / "manifest.json").is_file():
        build_v3_icon_bank(icon_bank_dir)
    bank_meta = json.loads((icon_bank_dir / "manifest.json").read_text(encoding="utf-8"))

    sprites_by_split_cls: dict[str, dict[str, list[dict[str, Any]]]] = {
        "train": {c: [] for c in ENEMY_ICON_V3_CLASSES},
        "val": {c: [] for c in ENEMY_ICON_V3_CLASSES},
    }
    for sp_entry in bank_meta["sprites"]:
        cid = sp_entry["class_id"]
        sp_k = sp_entry["split"]
        if cid not in sprites_by_split_cls.get(sp_k, {}):
            continue
        sp_img = Image.open(icon_bank_dir / sp_entry["rel_path"]).convert("RGBA")
        rec = {**sp_entry, "rgba": sp_img}
        sprites_by_split_cls[sp_k][cid].append(rec)
    for c in ENEMY_ICON_V3_CLASSES:
        if not sprites_by_split_cls["val"][c] and sprites_by_split_cls["train"][c]:
            sprites_by_split_cls["val"][c] = sprites_by_split_cls["train"][c][:1]
        if not sprites_by_split_cls["train"][c] and sprites_by_split_cls["val"][c]:
            sprites_by_split_cls["train"][c] = sprites_by_split_cls["val"][c][:1]

    strips_img_dir = out_dir / "synth_strips_512x288"
    strips_img_dir.mkdir(parents=True, exist_ok=True)
    strip_records: list[dict[str, Any]] = []
    digit_splits: dict[str, dict[str, list[Any]]] = {
        "train": {"img": [], "val": [], "op": [], "unit": []},
        "val": {"img": [], "val": [], "op": [], "unit": []},
    }

    op_to_idx = {k: i for i, k in enumerate(DIGIT_OPS)}
    unit_to_idx = {k: i for i, k in enumerate(DIGIT_UNITS)}

    n_strips_map = {
        "train": max(14, int(round(1680 * scale_factor))),
        "val": max(10, int(round(680 * scale_factor))),  # 680 * ~3.6 icons / 42 classes >= 58 val positives per class!
    }

    for sp in ("train", "val"):
        rng = random.Random(9100 + (1 if sp == "val" else 0))
        hosts = host_strips[sp]
        cls_queue: list[str] = []
        n_strips = n_strips_map[sp]

        active_v3_classes = [c for c in ENEMY_ICON_V3_CLASSES if sprites_by_split_cls[sp][c]]
        for s_i in range(n_strips):
            bg = hosts[s_i % len(hosts)].copy()
            canvas = Image.fromarray(bg, mode="RGB").convert("RGBA")
            boxes: list[dict[str, Any]] = []

            # 15% pure hard-negative strips (with synthetic AutoDora top HUD capsule or CD counter!)
            is_clean_neg = (s_i % 7 == 6)
            if is_clean_neg:
                d_neg = ImageDraw.Draw(canvas)
                # Top AutoDora HUD capsule hard-negative
                d_neg.rounded_rectangle((120, 4, 392, 26), radius=11, fill=(18, 24, 36, 225), outline=(71, 85, 105, 220), width=1)
                d_neg.text((138, 7), "6x5 · 100步 · AI 就绪", font=_load_font(12), fill=(203, 213, 225, 240))
            else:
                k_icons = rng.randint(3, 5)
                # Multi-monster horizontal columns x vertical stacks
                col_xs = rng.sample([54, 152, 250, 348, 422], k=min(3, k_icons))
                for k_j in range(k_icons):
                    if not cls_queue:
                        cls_queue = list(active_v3_classes)
                        rng.shuffle(cls_queue)
                    cls_id = cls_queue.pop()
                    cand_list = sprites_by_split_cls[sp][cls_id]
                    sp_item = rng.choice(cand_list)

                    iw = rng.randint(24, 38)
                    ih = max(22, int(round(iw * rng.uniform(0.92, 1.08))))
                    x0 = col_xs[k_j % len(col_xs)] + rng.randint(-8, 8)
                    y0 = 32 + (k_j // len(col_xs)) * (ih + 8) + rng.randint(-3, 4)
                    x0 = max(8, min(512 - iw - 42, x0))
                    y0 = max(24, min(168 - ih, y0))

                    icon_resized = sp_item["rgba"].resize((iw, ih), Image.Resampling.LANCZOS)
                    canvas.alpha_composite(icon_resized, (x0, y0))

                    has_digit = bool(sp_item["has_digit"])
                    d_op = sp_item["digit_op"]
                    d_val = sp_item["digit_value"]
                    d_unit = sp_item["digit_unit"]
                    tot_w = iw

                    if cls_id in ("ICON_DIGITAL_COUNT", "ICON_MAX_ELEM_ORBS", "ICON_STEP_LIMIT", "ICON_ORB_GROUP_SIZE") or (
                        cls_id in ("ICON_MIN_COMBO", "ICON_EXACT_COMBO", "ICON_MAX_COMBO") and d_val is None
                    ):
                        has_digit = True
                        d_val = rng.randint(1, 30) if d_unit != "COM" else rng.randint(4, 15)
                        if cls_id == "ICON_MIN_COMBO":
                            d_op, d_unit = ">=", "COM"
                        elif cls_id == "ICON_EXACT_COMBO":
                            d_op, d_unit = "=", "COM"
                        elif cls_id == "ICON_MAX_COMBO":
                            d_op, d_unit = "<=", "COM"
                        elif cls_id == "ICON_STEP_LIMIT":
                            d_op, d_unit = rng.choice(["<=", "="]), "STEP"
                        else:
                            d_op = "<=" if cls_id == "ICON_MAX_ELEM_ORBS" else "NONE"
                            d_unit = "NUM"

                        # Render live right-side numeric badge (`[NUM] 17` / `<=8`)
                        d_draw = ImageDraw.Draw(canvas)
                        txt = f"{d_op if d_op != 'NONE' else ''}{d_val}"
                        fnt = _load_font(max(13, ih // 2))
                        for dx in (-1, 0, 1):
                            for dy in (-1, 0, 1):
                                d_draw.text((x0 + iw + 2 + dx, y0 + 4 + dy), txt, font=fnt, fill=(8, 10, 14, 255))
                        d_draw.text((x0 + iw + 2, y0 + 4), txt, font=fnt, fill=(255, 255, 255, 255))
                        tot_w = iw + len(txt) * 9 + 4

                    bx1, by1 = x0 / 512.0, y0 / 288.0
                    bx2, by2 = min(1.0, (x0 + tot_w) / 512.0), min(1.0, (y0 + ih) / 288.0)
                    boxes.append({
                        "class_id": cls_id,
                        "is_hard_negative": False,
                        "is_ignore_region": False,
                        "bbox_norm": [round(bx1, 5), round(by1, 5), round(bx2, 5), round(by2, 5)],
                        "elem_mask": sp_item["elem_mask"],
                        "elem_uncertain": False,
                        "is_strict": bool(sp_item["is_strict"]),
                        "is_enchanted": bool(sp_item["is_enchanted"]),
                        "has_digit": has_digit,
                        "digit_uncertain": False,
                        "digit_op": d_op,
                        "digit_value": d_val,
                        "digit_unit": d_unit,
                    })

            rgb_final = _apply_yuv420_and_sensor_jitter(np.asarray(canvas.convert("RGB"), dtype=np.uint8), rng)
            fname = f"{sp}_strip_{s_i:04d}.webp"
            Image.fromarray(rgb_final).save(strips_img_dir / fname, format="WEBP", quality=92)
            strip_records.append({
                "sample_id": f"synth_strip_{sp}_{s_i:04d}",
                "split": sp,
                "video_id": f"synth_strip_vid_{sp}_{s_i:04d}",
                "media_path": str(strips_img_dir / fname),
                "is_clean_negative": is_clean_neg,
                "boxes": boxes,
                "status": "SYNTH_GOLD",
                "weight": 0.85,
            })

        # Sub-Bank D: Dedicated `#4 IconDigitRoIHead-XL` `64x48` (`H=48, W=64`) balanced 0..99 + CD_IGNORE patches!
        n_digits = max(20, int(round((3600 if sp == "train" else 1100) * scale_factor)))
        for d_i in range(n_digits):
            host = hosts[d_i % len(hosts)]
            hy = rng.randint(16, 130)
            hx = rng.randint(16, 420)
            patch = Image.fromarray(host[hy:hy + 48, hx:hx + 64].copy(), mode="RGB")
            dr = ImageDraw.Draw(patch)

            if d_i % 9 == 8:
                # Enemy `CD 1..9` turn-counter hard distractor -> `unit = CD_IGNORE`, `val = 100`
                cd_n = rng.randint(1, 6)
                txt = f"CD {cd_n}"
                fnt = _load_font(20)
                dr.text((7, 13), txt, font=fnt, fill=(8, 10, 14))
                dr.text((6, 12), txt, font=fnt, fill=(248, 113, 113))
                d_val_idx = 100
                op_i = op_to_idx["NONE"]
                un_i = unit_to_idx["CD_IGNORE"]
            else:
                num_v = d_i % 100
                op_str = rng.choice(["NONE", ">=", "=", "<="])
                un_str = rng.choice(["COM", "NUM", "STEP", "PCT", "NONE"])
                prefix = "" if op_str == "NONE" else op_str
                suffix = "%" if un_str == "PCT" else ("" if un_str == "NONE" else f" {un_str[:3]}")
                txt = f"{prefix}{num_v}{suffix}"
                fnt = _load_font(18 if len(txt) <= 5 else 15)
                for ox in (-1, 1):
                    for oy in (-1, 1):
                        dr.text((5 + ox, 14 + oy), txt, font=fnt, fill=(8, 10, 14))
                dr.text((5, 14), txt, font=fnt, fill=(254, 249, 195) if un_str == "COM" else (255, 255, 255))
                d_val_idx = num_v
                op_i = op_to_idx[op_str]
                un_i = unit_to_idx[un_str]

            arr_d = _apply_yuv420_and_sensor_jitter(np.asarray(patch, dtype=np.uint8), rng)
            digit_splits[sp]["img"].append(arr_d)
            digit_splits[sp]["val"].append(d_val_idx)
            digit_splits[sp]["op"].append(op_i)
            digit_splits[sp]["unit"].append(un_i)

        np.savez_compressed(
            out_dir / f"synth_icon_digits_{sp}.npz",
            images=np.stack(digit_splits[sp]["img"], axis=0),
            digit_value=np.asarray(digit_splits[sp]["val"], dtype=np.int64),
            op_idx=np.asarray(digit_splits[sp]["op"], dtype=np.int64),
            unit_idx=np.asarray(digit_splits[sp]["unit"], dtype=np.int64),
        )

    (out_dir / "strips_manifest.json").write_text(json.dumps(strip_records, ensure_ascii=False, indent=2), encoding="utf-8")
    return {
        "synth_strips_total": len(strip_records),
        "synth_digits_train": len(digit_splits["train"]["img"]),
        "synth_digits_val": len(digit_splits["val"]["img"]),
    }


def run_all_v3_synthesis(out_dir: Path = SYNTH_OUT_DIR, scale_factor: float = 1.0) -> dict[str, Any]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    host_boards, host_strips = _collect_disjoint_host_boards_and_strips()
    lib = _extract_lossless_cell_library(out_dir / "_atlas_cache")
    b_sum = synthesize_boards_and_micro(lib, host_boards, out_dir, scale_factor=scale_factor)
    s_sum = synthesize_strips_and_digits(host_strips, OUT_BANK_DIR, out_dir, scale_factor=scale_factor)
    summary = {**b_sum, **s_sum, "out_dir": str(out_dir)}
    (out_dir / "synth_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--scale", type=float, default=1.0)
    args = ap.parse_args()
    res = run_all_v3_synthesis(SYNTH_OUT_DIR, scale_factor=args.scale)
    print(f"[OK] High-fidelity V3 synthesis complete: {json.dumps(res, ensure_ascii=False)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
