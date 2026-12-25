#!/usr/bin/env python3
"""
Standardized Three-Game Media Ingestion, Region Separation & Visual Audit Pipeline
==================================================================================
Unified mandatory pipeline for ALL videos and screenshots from ALL 3 origins —
chat attachments (`chat_attachment`), ADB phone pulls (`phone_pull`), AND YouTube /
internet downloads (`youtube_download` / `web_download`) — across all 3 isolated games:
  - `tos`         : Tower of Saviors (`6x5` / `6x8` board + team portrait bar + `768x448` enemy HUD + popups)
  - `pad0`        : Puzzle & Dragons 0 (`5x4` / `6x5` / `7x6` portrait/landscape board + enemy header)
  - `pad_classic` : Classic Puzzle & Dragons (`5x4` / `6x5` / `7x6` board + enemy header)

Outputs (all strictly under gitignored `backups/`):
  1. Deduplicated raw archive (`phone_pull`/`chat_attachment`, or optional for web downloads):
     `backups/<game>_user_recordings/ingested_inbox/<stem>_<sha8>/`
  2. Training-ready separated staging folder:
     `backups/corpus_lake/<game>/user_media_staging/<batch_id>/`
       - `boards/`        : cropped pure dual-frame boards (`*_board_a.png`, `*_board_b.png`)
       - `team_bars/`     : (ToS) cropped team portrait bar pairs (`*_team_a.png`, `*_team_b.png`)
       - `enemy_huds/`    : cropped enemy & skill-icon strips (`768x448` HD for ToS, native for P&D)
       - `popups/`        : detected long-press enemy skill popup / modal frames
       - `ui_audit_frames/`: occluded AutoDora UI / modal / attack-flash frames (kept out of training dirs)
       - `qa/`            : visual audit contact sheets (`qa_full_timeline.jpg`, `qa_boards_grid.jpg`,
                            `qa_enemy_huds_grid.jpg`, `qa_popups.jpg`)
       - `manifest.json`  : structured per-scene geometry, provenance, and ONNX baseline model predictions
  3. Registers clean board+HUD assets into `backups/corpus_lake/<game>/corpus_registry.sqlite`
     (respecting `split_locks` & `video_id` zero-leakage grouping, NEVER touching `golden_holdout`).
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from typing import Any

import numpy as np
import onnxruntime as ort
from PIL import Image, ImageDraw

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from ml.schema import (  # noqa: E402
    ELEMENT_NAMES,
    EXTRA_STATE_NAMES_V4,
    HAZARD_NAMES,
    RACE_NAMES,
    SLICE_ELEMENT,
    SLICE_EXTRA_STATES_V4,
    SLICE_HAZARDS,
    SLICE_IS_RUNE,
    SLICE_RACE,
    SLICE_TILE_OVERLAY,
    TEAM_BAR_H,
    TEAM_BAR_W,
    TILE_OVERLAY_NAMES,
)
from ml.pad0_schema import (  # noqa: E402
    PAD0_ELEMENT_NAMES,
    PAD0_FLAG_NAMES,
    PAD0_SLICE_ELEMENT,
    PAD0_SLICE_FLAGS,
    PAD0_SLICE_IS_BOARD,
)
from ml.pad_classic_schema import (  # noqa: E402
    PAD_CLASSIC_ELEMENT_NAMES,
    PAD_CLASSIC_FLAG_NAMES,
    PAD_CLASSIC_SLICE_ELEMENT,
    PAD_CLASSIC_SLICE_FLAGS,
    PAD_CLASSIC_SLICE_IS_BOARD,
)
from ml.tools.build_phase4_v2_board_dataset import has_6x5_grid_periodicity  # noqa: E402
from ml.tools.clean_game_viewport import (  # noqa: E402
    compute_laplacian_sharpness,
    dhash64_hex,
    is_authentic_title,
    locate_clean_viewport,
    resolve_ffmpeg,
    verify_tos_turn_gap_and_crop,
)
from ml.tools.corpus_registry import CorpusRegistry, VALID_GAMES  # noqa: E402
from ml.tools.smart_video_sampler import probe_video_stream_info, smart_extract_video_pairs  # noqa: E402

ASSETS_MODELS = REPO_ROOT / "android" / "app" / "src" / "main" / "assets" / "models"
VIDEO_EXTS = {".mp4", ".mkv", ".webm", ".mov", ".avi"}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
VALID_ORIGINS = ("phone_pull", "chat_attachment", "youtube_download", "web_download")

GAME_RAW_DIRS: dict[str, Path] = {
    "tos": REPO_ROOT / "backups" / "tos_user_recordings" / "ingested_inbox",
    "pad0": REPO_ROOT / "backups" / "pad0_user_recordings" / "ingested_inbox",
    "pad_classic": REPO_ROOT / "backups" / "pad_classic_user_recordings" / "ingested_inbox",
}


def _sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _probe_video_duration(video_path: Path, ffmpeg: str) -> float:
    return probe_video_stream_info(video_path, ffmpeg).duration_s


def _extract_video_pairs(
    video_path: Path,
    ffmpeg: str,
    *,
    game: str = "tos",
    origin: str = "phone_pull",
    target_pairs: int = 0,
) -> tuple[list[tuple[float, np.ndarray, np.ndarray]], dict[str, Any]]:
    max_override = int(target_pairs) if (target_pairs and int(target_pairs) > 0) else None
    return smart_extract_video_pairs(
        video_path=video_path,
        ffmpeg=ffmpeg,
        game=game,
        origin=origin,
        max_pairs=max_override,
    )


def _detect_popup_modal(rgb: np.ndarray) -> bool:
    """Detects ToS dark centered enemy long-press skill modal box (dark uniform center panel + dimmed board)."""
    h, w, _ = rgb.shape
    # Long-press skill dialog sits roughly in y in [0.22..0.75], x in [0.10..0.90] with dark brown/charcoal fill
    center = rgb[int(h * 0.32) : int(h * 0.66), int(w * 0.12) : int(w * 0.88)]
    gray = 0.299 * center[..., 0] + 0.587 * center[..., 1] + 0.114 * center[..., 2]
    dark_frac = float((gray < 52.0).mean())
    bright_text_frac = float((gray > 185.0).mean())
    # Also check dimmed board area at bottom (saturation drops strongly when ToS popup modal dims the board)
    bot = rgb[int(h * 0.72) : int(h * 0.90), int(w * 0.10) : int(w * 0.90)].astype(np.float32)
    bot_v = bot.max(axis=-1).mean()
    return dark_frac >= 0.48 and 0.008 <= bright_text_frac <= 0.18 and bot_v < 95.0


def _classify_region_cleanliness(
    board_a: np.ndarray,
    hud_a: np.ndarray,
    *,
    used_fallback_geom: bool = False,
    cols: int = 6,
    rows: int = 5,
    board_b: np.ndarray | None = None,
) -> tuple[bool, bool, str, str]:
    """
    Independently evaluates whether `board_a` and `hud_a` are pure un-occluded game regions
    suitable for training staging (`boards/`, `enemy_huds/`, `CorpusRegistry`), separating
    out AutoDora floating drawers (both dark-slate AND light-white themes!), Board Editor
    badge overlays, active-skill modals, combo-damage flashes, and non-battle Android launcher
    wallpapers into `ui_audit_frames/`.
    Returns `(board_clean, hud_clean, board_reason, hud_reason)`.
    """
    hf = hud_a.astype(np.float32)
    bf = board_a.astype(np.float32)

    # 1a) AutoDora dark-slate floating drawer / board editor panel covering upper enemy HUD
    hud_slate = float(
        ((hf[..., 2] > hf[..., 0] + 4.0)
         & (hf[..., 0] >= 14.0) & (hf[..., 0] <= 62.0)
         & (hf[..., 1] >= 18.0) & (hf[..., 1] <= 72.0)
         & (hf[..., 2] >= 26.0) & (hf[..., 2] <= 92.0)).mean()
    )
    hud_flat = float((np.abs(hf[:, 1:] - hf[:, :-1]).mean(axis=-1) < 2.5).mean()) if hf.shape[1] > 1 else 0.0
    hud_dark_drawer = (hud_slate >= 0.25 and hud_flat >= 0.65)
    board_editor_open = (hud_slate >= 0.54 and hud_flat >= 0.82)

    # 1b) AutoDora light-theme white/grey floating drawer covering upper enemy HUD
    hud_light_neutral = float(
        ((hf.min(axis=-1) >= 195.0) & ((hf.max(axis=-1) - hf.min(axis=-1)) <= 24.0)).mean()
    )
    hud_light_drawer = (hud_light_neutral >= 0.24 and hud_flat >= 0.60)
    board_light_neutral = float(
        ((bf.min(axis=-1) >= 198.0) & ((bf.max(axis=-1) - bf.min(axis=-1)) <= 24.0)).mean()
    )
    board_flat = float((np.abs(bf[:, 1:] - bf[:, :-1]).mean(axis=-1) < 3.0).mean()) if bf.shape[1] > 1 else 0.0
    board_light_drawer = (board_light_neutral >= 0.26 and board_flat >= 0.58)

    # 1c) Non-game Android launcher / wallpaper detection when board detector returned None
    no_board_wallpaper = False
    if used_fallback_geom and board_flat >= 0.52:
        b384 = np.asarray(Image.fromarray(board_a).resize((384, 320), Image.Resampling.BILINEAR), dtype=np.uint8)
        ok_grid, _ = has_6x5_grid_periodicity(b384)
        if not ok_grid:
            no_board_wallpaper = True

    # 2) Board modal / combo damage flash
    bh, bw = bf.shape[:2]
    bc = bf[: max(1, int(bh * 0.72)), int(bw * 0.12) : max(int(bw * 0.12) + 1, int(bw * 0.88))]
    b_modal_dark = float((bc.max(axis=-1) < 62.0).mean())
    b_top = float(bf[: max(1, bh // 3)].mean())
    b_bot = float(bf[bh // 2 :].mean())
    combo_flash = abs(b_top - b_bot) > 35.0
    skill_modal = b_modal_dark >= 0.55

    hud_clean = True
    hud_reason = "clean"
    if hud_dark_drawer:
        hud_clean, hud_reason = False, "autodora_drawer_overlay"
    elif hud_light_drawer:
        hud_clean, hud_reason = False, "autodora_light_drawer_overlay"
    elif no_board_wallpaper:
        hud_clean, hud_reason = False, "no_game_board_detected"
    elif combo_flash:
        hud_clean, hud_reason = False, "combo_attack_flash"
    elif skill_modal:
        hud_clean, hud_reason = False, "skill_modal_overlay"

    from ml.tools.smart_video_sampler import detect_autodora_board_overlay

    ad_hit_a, ad_reason_a = detect_autodora_board_overlay(board_a, cols=cols, rows=rows)
    ad_hit_b, ad_reason_b = (
        detect_autodora_board_overlay(board_b, cols=cols, rows=rows)
        if (board_b is not None and not ad_hit_a)
        else (False, "clean")
    )
    ad_board_hit = ad_hit_a or ad_hit_b
    ad_board_reason = ad_reason_a if ad_hit_a else ad_reason_b

    board_clean = True
    board_reason = "clean"
    if no_board_wallpaper:
        board_clean, board_reason = False, "no_game_board_detected"
    elif board_light_drawer:
        board_clean, board_reason = False, "autodora_light_drawer_overlay"
    elif skill_modal and ad_board_reason == "autodora_dark_drawer_on_board":
        board_clean, board_reason = False, "skill_modal_overlay"
    elif ad_board_hit:
        board_clean, board_reason = False, ad_board_reason
    elif skill_modal:
        board_clean, board_reason = False, "skill_modal_overlay"
    elif combo_flash:
        board_clean, board_reason = False, "combo_attack_flash"
    elif board_editor_open:
        board_clean, board_reason = False, "board_editor_overlay"

    return board_clean, hud_clean, board_reason, hud_reason


def _fallback_phone_geometry(game: str, rgb: np.ndarray) -> dict[str, Any]:
    """Deterministic portrait phone fallback when overlays/banners prevent automatic viewport detector."""
    h, w, _ = rgb.shape
    if game == "tos":
        # Standard ToS portrait 6x5 board geometry on 16:9 ~ 20:9 phones (matching Android BoardGeometryDetector)
        cell = w / 6.0
        board_h = cell * 5.0
        # On 20:9 (aspect >= 2.05) ToS centers a 16:9-ish gameplay frame with small top/bottom bezels
        aspect = h / float(max(1, w))
        by1 = int(round(h * (0.935 if aspect >= 2.05 else 0.985)))
        by0 = max(0, int(round(by1 - board_h)))
        bx0, bx1 = 0, w
        hud = (int(round(w * 0.04)), int(round(h * 0.08)), int(round(w * 0.96)), int(round(h * 0.42)))
        return {"rows": 5, "cols": 6, "board_box": (bx0, by0, bx1, by1), "hud_box": hud, "cell_px": cell, "vp_box": (0, 0, w, h)}
    # P&D 0 / Classic P&D portrait 6x5 fallback
    cell = w / 6.0
    board_h = cell * 5.0
    by1 = int(round(h * 0.96))
    by0 = max(0, int(round(by1 - board_h)))
    hud = (0, int(round(h * 0.04)), w, int(round(h * 0.44)))
    return {"rows": 5, "cols": 6, "board_box": (0, by0, w, by1), "hud_box": hud, "cell_px": cell, "vp_box": (0, 0, w, h)}


_ORT_SESSION_CACHE: dict[str, ort.InferenceSession] = {}
_JSON_META_CACHE: dict[str, dict[str, Any]] = {}


def _make_ort(onnx_p: Path) -> ort.InferenceSession | None:
    if not onnx_p.is_file():
        return None
    key = str(onnx_p.resolve())
    cached = _ORT_SESSION_CACHE.get(key)
    if cached is not None:
        return cached
    so = ort.SessionOptions()
    so.intra_op_num_threads = 4
    so.enable_mem_pattern = False
    sess = ort.InferenceSession(key, sess_options=so, providers=["CPUExecutionProvider"])
    _ORT_SESSION_CACHE[key] = sess
    return sess


def _read_json_cached(meta_p: Path) -> dict[str, Any]:
    if not meta_p.is_file():
        return {}
    key = str(meta_p.resolve())
    cached = _JSON_META_CACHE.get(key)
    if cached is not None:
        return cached
    data = json.loads(meta_p.read_text(encoding="utf-8"))
    _JSON_META_CACHE[key] = data
    return data


def _run_tos_baseline_models(
    scenes: list[dict[str, Any]],
) -> None:
    bm_sess = _make_ort(ASSETS_MODELS / "board_master_v4.onnx")
    ei_sess = _make_ort(ASSETS_MODELS / "enemy_icon_v4.onnx")
    bm_meta = _read_json_cached(ASSETS_MODELS / "board_master_meta.json")
    ei_meta = _read_json_cached(ASSETS_MODELS / "enemy_icon_meta.json")
    elem_short = ["W", "F", "G", "L", "D", "H", "?", "U"]
    elem_zh = ["水", "火", "木", "光", "暗", "心"]

    for sc in scenes:
        preds: dict[str, Any] = {}
        # 1) BoardMasterV4 readout
        if bm_sess is not None and sc.get("board_a_path") and Path(sc["board_a_path"]).is_file():
            rows, cols = int(sc["rows"]), int(sc["cols"])
            tw, th = cols * 64, rows * 64
            ba = np.asarray(Image.open(sc["board_a_path"]).convert("RGB").resize((tw, th), Image.Resampling.BOX), dtype=np.float32) / 255.0
            bb = np.asarray(Image.open(sc["board_b_path"]).convert("RGB").resize((tw, th), Image.Resampling.BOX), dtype=np.float32) / 255.0
            dual = np.concatenate([np.transpose(ba, (2, 0, 1)), np.transpose(bb, (2, 0, 1))], axis=0)[None, ...]
            tb = np.zeros((1, 6, TEAM_BAR_H, TEAM_BAR_W), dtype=np.float32)
            if sc.get("team_a_path") and Path(sc["team_a_path"]).is_file():
                ta = np.asarray(Image.open(sc["team_a_path"]).convert("RGB").resize((TEAM_BAR_W, TEAM_BAR_H), Image.Resampling.BOX), dtype=np.float32) / 255.0
                tb_i = np.asarray(Image.open(sc["team_b_path"]).convert("RGB").resize((TEAM_BAR_W, TEAM_BAR_H), Image.Resampling.BOX), dtype=np.float32) / 255.0
                tb = np.concatenate([np.transpose(ta, (2, 0, 1)), np.transpose(tb_i, (2, 0, 1))], axis=0)[None, ...]
            in_names = [i.name for i in bm_sess.get_inputs()]
            feeds = {in_names[0]: dual}
            if "team_bar" in in_names:
                feeds["team_bar"] = tb
            outs = bm_sess.run(None, feeds)
            probs = outs[0][0]  # [R*C, 68]
            is_rune = float((probs[:, SLICE_IS_RUNE[0]] >= 0.50).mean())
            grid_str = "".join(elem_short[int(probs[i, SLICE_ELEMENT[0] : SLICE_ELEMENT[1]].argmax())] for i in range(rows * cols))
            haz_ths = bm_meta.get("hazard_thresholds", {})
            ovl_ths = bm_meta.get("tile_overlay_thresholds", {})
            ext_ths = bm_meta.get("extra_state_thresholds", {})
            active_states: dict[str, int] = {}
            for hi, hnm in enumerate(HAZARD_NAMES):
                cnt = int((probs[:, SLICE_HAZARDS[0] + hi] >= float(haz_ths.get(hnm, 0.70))).sum())
                if cnt > 0:
                    active_states[hnm] = cnt
            for oi, onm in enumerate(TILE_OVERLAY_NAMES):
                cnt = int((probs[:, SLICE_TILE_OVERLAY[0] + oi] >= float(ovl_ths.get(onm, 0.70))).sum())
                if cnt > 0:
                    active_states[onm] = cnt
            if probs.shape[-1] >= SLICE_EXTRA_STATES_V4[1]:
                for ei_i, enm in enumerate(EXTRA_STATE_NAMES_V4):
                    cnt = int((probs[:, SLICE_EXTRA_STATES_V4[0] + ei_i] >= float(ext_ths.get(enm, 1.01))).sum())
                    if cnt > 0:
                        active_states[enm] = cnt
            races_hit = [RACE_NAMES[int(probs[i, SLICE_RACE[0] : SLICE_RACE[1]].argmax())] for i in range(rows * cols)]
            race_cnts = {r: races_hit.count(r) for r in set(races_hit) if r != "NONE"}
            preds["board_master_v4"] = {
                "is_rune_rate": round(is_rune, 4),
                "element_grid": grid_str,
                "active_states": active_states,
                "active_races": race_cnts,
            }

        # 2) EnemyIconUnifiedV4 readout
        if ei_sess is not None and sc.get("hud_path") and Path(sc["hud_path"]).is_file():
            im_h = Image.open(sc["hud_path"]).convert("RGB").resize((768, 448), Image.Resampling.BILINEAR)
            xh = np.transpose(np.asarray(im_h, dtype=np.float32) / 255.0, (2, 0, 1))[None, ...]
            outs = ei_sess.run(None, {ei_sess.get_inputs()[0].name: xh})
            _, boxes, scores, cls_idx, attrs, bg_p, race_p, dv_p, do_p, du_p = [o[0] for o in outs]
            classes = ei_meta.get("classes", [])
            th_map = ei_meta.get("class_thresholds", {})
            ops = ei_meta.get("digit_ops", [])
            units = ei_meta.get("digit_units", [])
            races = ei_meta.get("races", [])
            dets = []
            for k in range(len(scores)):
                ci = int(cls_idx[k])
                cname = classes[ci]
                sc_v = float(scores[k])
                bg_v = float(bg_p[k])
                th = float(th_map.get(cname, 1.01))
                if sc_v >= th and bg_v < 0.45:
                    els = [elem_zh[b] for b in range(6) if float(attrs[k, b]) >= 0.50]
                    vi, oi, ui = int(dv_p[k].argmax()), int(do_p[k].argmax()), int(du_p[k].argmax())
                    dig = f"{ops[oi]}{vi}{units[ui]}" if (0 <= vi <= 99 and float(dv_p[k, vi]) >= 0.55 and units[ui] != "CD_IGNORE") else ""
                    ri = int(race_p[k].argmax())
                    rc = races[ri] if (ri > 0 and float(race_p[k, ri]) >= 0.60) else ""
                    dets.append({
                        "class_id": cname,
                        "score": round(sc_v, 4),
                        "bg": round(bg_v, 4),
                        "elements": "".join(els),
                        "digit": dig,
                        "race": rc,
                        "bbox_norm": [round(float(v), 4) for v in boxes[k].tolist()],
                    })
            top2_raw = [
                {"class_id": classes[int(cls_idx[k])], "score": round(float(scores[k]), 4), "bg": round(float(bg_p[k]), 4)}
                for k in range(min(3, len(scores)))
            ]
            preds["enemy_icon_v4"] = {"detections": dets, "top3_raw": top2_raw}
        sc["model_predictions"] = preds


def _run_pad_baseline_models(game: str, scenes: list[dict[str, Any]]) -> None:
    is_c = game == "pad_classic"
    onnx_p = ASSETS_MODELS / ("pad_classic_board_v1.onnx" if is_c else "pad0_board_v1.onnx")
    meta_p = ASSETS_MODELS / ("pad_classic_board_meta.json" if is_c else "pad0_board_meta.json")
    sess = _make_ort(onnx_p)
    if sess is None:
        return
    meta = _read_json_cached(meta_p)
    enames = PAD_CLASSIC_ELEMENT_NAMES if is_c else PAD0_ELEMENT_NAMES
    fnames = PAD_CLASSIC_FLAG_NAMES if is_c else PAD0_FLAG_NAMES
    sl_ib = PAD_CLASSIC_SLICE_IS_BOARD if is_c else PAD0_SLICE_IS_BOARD
    sl_el = PAD_CLASSIC_SLICE_ELEMENT if is_c else PAD0_SLICE_ELEMENT
    sl_fl = PAD_CLASSIC_SLICE_FLAGS if is_c else PAD0_SLICE_FLAGS
    fl_ths = meta.get("flag_thresholds", {})

    for sc in scenes:
        if not sc.get("board_a_path") or not Path(sc["board_a_path"]).is_file():
            continue
        rows, cols = int(sc["rows"]), int(sc["cols"])
        tw, th = cols * 64, rows * 64
        ba = np.asarray(Image.open(sc["board_a_path"]).convert("RGB").resize((tw, th), Image.Resampling.BOX), dtype=np.float32) / 255.0
        bb = np.asarray(Image.open(sc["board_b_path"]).convert("RGB").resize((tw, th), Image.Resampling.BOX), dtype=np.float32) / 255.0
        dual = np.concatenate([np.transpose(ba, (2, 0, 1)), np.transpose(bb, (2, 0, 1))], axis=0)[None, ...]
        probs = sess.run(None, {sess.get_inputs()[0].name: dual})[0][0]
        is_b = float((probs[:, sl_ib[0]] >= 0.50).mean())
        flags_hit = {}
        for fi, fnm in enumerate(fnames):
            cnt = int((probs[:, sl_fl[0] + fi] >= float(fl_ths.get(fnm, 0.72))).sum())
            if cnt > 0:
                flags_hit[fnm] = cnt
        sc["model_predictions"] = {
            f"{game}_board_v1": {
                "is_board_rate": round(is_b, 4),
                "element_counts": {enames[int(probs[i, sl_el[0] : sl_el[1]].argmax())]: 0 for i in range(rows * cols)},
                "active_flags": flags_hit,
            }
        }
        ec = sc["model_predictions"][f"{game}_board_v1"]["element_counts"]
        for i in range(rows * cols):
            en = enames[int(probs[i, sl_el[0] : sl_el[1]].argmax())]
            ec[en] = ec.get(en, 0) + 1


def _build_qa_sheets(staging_dir: Path, scenes: list[dict[str, Any]], popups: list[dict[str, Any]], full_thumbs: list[tuple[str, Image.Image]]) -> dict[str, str]:
    qa_dir = staging_dir / "qa"
    qa_dir.mkdir(parents=True, exist_ok=True)
    out: dict[str, str] = {}

    # 1) Timeline of full frames
    if full_thumbs:
        cols = min(6, max(1, len(full_thumbs)))
        tw, th = 220, 440
        rows = (len(full_thumbs) + cols - 1) // cols
        sh = Image.new("RGB", (cols * tw, rows * th), (14, 14, 18))
        dr = ImageDraw.Draw(sh)
        for i, (lbl, im) in enumerate(full_thumbs):
            r0, c0 = divmod(i, cols)
            sh.paste(im.resize((tw - 4, th - 22), Image.Resampling.BILINEAR), (c0 * tw + 2, r0 * th + 20))
            dr.text((c0 * tw + 4, r0 * th + 3), lbl[:28], fill=(255, 240, 80))
        p_tl = qa_dir / "qa_full_timeline.jpg"
        sh.save(p_tl, quality=88)
        out["timeline"] = str(p_tl)

    # 2) Separated Boards Grid
    board_scenes = [s for s in scenes if s.get("board_a_path") and Path(s["board_a_path"]).is_file()]
    if board_scenes:
        cols = min(4, len(board_scenes))
        bw, bh = 320, 290
        rows = (len(board_scenes) + cols - 1) // cols
        sh = Image.new("RGB", (cols * bw, rows * bh), (14, 14, 18))
        dr = ImageDraw.Draw(sh)
        for i, sc in enumerate(board_scenes):
            r0, c0 = divmod(i, cols)
            im = Image.open(sc["board_a_path"]).convert("RGB").resize((bw - 8, bh - 34), Image.Resampling.BILINEAR)
            sh.paste(im, (c0 * bw + 4, r0 * bh + 30))
            bm = (sc.get("model_predictions") or {}).get("board_master_v4") or {}
            st_s = ",".join(f"{k[:6]}:{v}" for k, v in list((bm.get("active_states") or {}).items())[:3])
            dr.text((c0 * bw + 4, r0 * bh + 2), f"#{i:02d} t={sc['ts']}s {sc['cols']}x{sc['rows']} r={bm.get('is_rune_rate','?')}", fill=(0, 255, 180))
            if st_s:
                dr.text((c0 * bw + 4, r0 * bh + 15), st_s[:42], fill=(255, 220, 80))
        p_bd = qa_dir / "qa_boards_grid.jpg"
        sh.save(p_bd, quality=90)
        out["boards"] = str(p_bd)

    # 3) Separated Enemy HUDs Grid with detected boxes drawn!
    hud_scenes = [s for s in scenes if s.get("hud_path") and Path(s["hud_path"]).is_file()]
    if hud_scenes:
        cols = min(3, len(hud_scenes))
        hw, hh = 512, 318
        rows = (len(hud_scenes) + cols - 1) // cols
        sh = Image.new("RGB", (cols * hw, rows * hh), (14, 14, 18))
        dr = ImageDraw.Draw(sh)
        for i, sc in enumerate(hud_scenes):
            r0, c0 = divmod(i, cols)
            im = Image.open(sc["hud_path"]).convert("RGB").resize((hw - 4, hh - 22), Image.Resampling.BILINEAR)
            d_im = ImageDraw.Draw(im)
            ei = (sc.get("model_predictions") or {}).get("enemy_icon_v4") or {}
            dets = ei.get("detections") or []
            for det in dets:
                x1, y1, x2, y2 = det["bbox_norm"]
                iw, ih = im.size
                d_im.rectangle([x1 * iw, y1 * ih, x2 * iw, y2 * ih], outline=(0, 255, 80), width=2)
                d_im.text((x1 * iw, max(0, y1 * ih - 13)), f"{det['class_id'].replace('ICON_','')[:12]} {det['score']:.2f}", fill=(255, 255, 0))
            sh.paste(im, (c0 * hw + 2, r0 * hh + 20))
            det_s = ";".join(f"{d['class_id'].replace('ICON_','')[:10]}={d['score']:.2f}" for d in dets[:3]) or "NONE"
            dr.text((c0 * hw + 4, r0 * hh + 3), f"#{i:02d} t={sc['ts']}s | {det_s[:56]}", fill=(255, 230, 90))
        p_hd = qa_dir / "qa_enemy_huds_grid.jpg"
        sh.save(p_hd, quality=90)
        out["enemy_huds"] = str(p_hd)

    # 4) Detected Long-Press Popups
    if popups:
        cols = min(3, len(popups))
        pw, ph = 420, 620
        rows = (len(popups) + cols - 1) // cols
        sh = Image.new("RGB", (cols * pw, rows * ph), (14, 14, 18))
        dr = ImageDraw.Draw(sh)
        for i, pp in enumerate(popups):
            r0, c0 = divmod(i, cols)
            im = Image.open(pp["popup_path"]).convert("RGB")
            w0, h0 = im.size
            # Crop middle dialog band for crystal-clear reading!
            crop = im.crop((0, int(h0 * 0.14), w0, int(h0 * 0.78))).resize((pw - 6, ph - 24), Image.Resampling.BILINEAR)
            sh.paste(crop, (c0 * pw + 3, r0 * ph + 22))
            dr.text((c0 * pw + 4, r0 * ph + 4), f"POPUP #{i:02d} t={pp['ts']}s", fill=(0, 255, 200))
        p_pp = qa_dir / "qa_popups.jpg"
        sh.save(p_pp, quality=92)
        out["popups"] = str(p_pp)

    return out


def ingest_user_game_media(
    input_path: Path,
    game: str,
    origin: str = "phone_pull",
    note: str = "",
    target_pairs: int = 0,
    register_corpus: bool = True,
    source_url: str = "",
    video_id: str = "",
    title: str = "",
    delete_raw_after_ingest: bool = False,
    enqueue_workbench: bool | None = None,
    workbench_db_path: Path | None = None,
    source_crop_first: bool = False,
) -> dict[str, Any]:
    assert game in VALID_GAMES, f"Unsupported game: {game}"
    assert origin in VALID_ORIGINS, f"Unsupported origin: {origin} (expected one of {VALID_ORIGINS})"
    input_path = Path(input_path).resolve()
    if not input_path.is_file():
        raise FileNotFoundError(f"Input media not found: {input_path}")

    # Cross-game title authenticity firewall for YouTube / web downloads
    if origin in ("youtube_download", "web_download") and title.strip():
        if not is_authentic_title(game, title.strip(), strict_youtube=(origin == "youtube_download")):
            raise ValueError(
                f"Cross-game title firewall rejected {origin} asset for game={game!r}: title={title!r}"
            )

    ext = input_path.suffix.lower()
    is_video = ext in VIDEO_EXTS
    is_image = ext in IMAGE_EXTS
    if not (is_video or is_image):
        raise ValueError(f"Unsupported media extension: {ext}")

    file_sha = _sha256_file(input_path)
    ts_tag = datetime.now().strftime("%Y%m%d_%H%M%S")
    stem_clean = re.sub(r"[^A-Za-z0-9_\-]+", "_", input_path.stem)[:48]
    id_tok = re.sub(r"[^A-Za-z0-9_\-]+", "_", video_id.strip())[:20] if video_id.strip() else file_sha[:8]
    batch_id = f"{origin}_{ts_tag}_{stem_clean}_{id_tok}"

    # 1) Archive raw media into gitignored backups/<game>_user_recordings/ingested_inbox/
    #    (Skipped when delete_raw_after_ingest=True, e.g. temporary YouTube/internet video downloads.)
    archived_raw_str = ""
    working_media_path = input_path
    if not delete_raw_after_ingest:
        raw_root = GAME_RAW_DIRS[game]
        raw_dir = raw_root / f"{stem_clean}_{file_sha[:8]}"
        raw_dir.mkdir(parents=True, exist_ok=True)
        archived_raw = raw_dir / input_path.name
        if not archived_raw.is_file() or _sha256_file(archived_raw) != file_sha:
            shutil.copy2(input_path, archived_raw)
        archived_raw_str = str(archived_raw)
        working_media_path = archived_raw

    # 2) Extract frame pairs via duration-adaptive Two-Pass Smart Sampler (`2s` clips -> `60m+` videos!)
    if is_video:
        ffmpeg = resolve_ffmpeg()
        pairs, sampling_report = _extract_video_pairs(
            working_media_path,
            ffmpeg,
            game=game,
            origin=origin,
            target_pairs=target_pairs,
        )
    else:
        im_arr = np.asarray(Image.open(working_media_path).convert("RGB"), dtype=np.uint8)
        pairs = [(0.0, im_arr, im_arr.copy())]
        sampling_report = {"strategy": "single_image", "selected_pairs": 1}

    # 3) Separate Board vs Enemy HUD vs Popups into training-ready staging directory
    staging_dir = REPO_ROOT / "backups" / "corpus_lake" / game / "user_media_staging" / batch_id
    raw_frames_dir = staging_dir / "raw_frames"
    boards_dir = staging_dir / "boards"
    teams_dir = staging_dir / "team_bars"
    huds_dir = staging_dir / "enemy_huds"
    popups_dir = staging_dir / "popups"
    audit_dir = staging_dir / "ui_audit_frames"
    for d in (raw_frames_dir, boards_dir, teams_dir, huds_dir, popups_dir, audit_dir):
        d.mkdir(parents=True, exist_ok=True)

    scenes: list[dict[str, Any]] = []
    popups: list[dict[str, Any]] = []
    full_thumbs: list[tuple[str, Image.Image]] = []
    seen_hashes: set[str] = set()

    for idx, (ts_s, fa, fb) in enumerate(pairs):
        full_thumbs.append((f"#{idx:02d} t={ts_s:.1f}s", Image.fromarray(fa)))
        raw_a_p = raw_frames_dir / f"raw_{idx:03d}_t{ts_s:.1f}s_a.jpg"
        raw_b_p = raw_frames_dir / f"raw_{idx:03d}_t{ts_s:.1f}s_b.jpg"
        Image.fromarray(fa).save(raw_a_p, quality=92)
        Image.fromarray(fb).save(raw_b_p, quality=92)
        # Detect enemy long-press skill popup modal (ToS)
        if game == "tos" and _detect_popup_modal(fa):
            pp_p = popups_dir / f"popup_{idx:03d}_t{ts_s:.1f}s.png"
            Image.fromarray(fa).save(pp_p)
            popups.append({"index": idx, "ts": ts_s, "popup_path": str(pp_p), "raw_a_path": str(raw_a_p), "raw_b_path": str(raw_b_p)})
            continue

        # Locate pure viewport + board + enemy HUD (with deterministic phone fallback if overlay covers edges)
        vp = locate_clean_viewport(game, [fa])
        if vp is not None:
            bx0, by0, bx1, by1 = vp.board_box
            hx0, hy0, hx1, hy1 = vp.hud_box
            rows, cols = vp.rows, vp.cols
            cell_px = vp.cell_px
            layout = vp.layout
            board_a = fa[by0:by1, bx0:bx1]
            board_b = fb[by0:by1, bx0:bx1]
            hud_a = fa[hy0:hy1, hx0:hx1]
            used_fallback = False
            abs_board = (bx0, by0, bx1, by1)
            abs_hud = (hx0, hy0, hx1, hy1)
        else:
            fb_g = _fallback_phone_geometry(game, fa)
            rows, cols, cell_px = fb_g["rows"], fb_g["cols"], fb_g["cell_px"]
            layout = "landscape" if fa.shape[1] > fa.shape[0] else "portrait"
            bx0, by0, bx1, by1 = fb_g["board_box"]
            hx0, hy0, hx1, hy1 = fb_g["hud_box"]
            board_a, board_b = fa[by0:by1, bx0:bx1], fb[by0:by1, bx0:bx1]
            hud_a = fa[hy0:hy1, hx0:hx1]
            used_fallback = True
            abs_board, abs_hud = (bx0, by0, bx1, by1), (hx0, hy0, hx1, hy1)

        if board_a.size == 0 or hud_a.size == 0:
            continue

        # Deduplicate near-identical consecutive scenes by combined board+hud hash
        dh_b = dhash64_hex(board_a)
        dh_h = dhash64_hex(hud_a)
        combo_h = f"{dh_b[:10]}_{dh_h[:10]}"
        if combo_h in seen_hashes and len(pairs) > 1:
            continue
        seen_hashes.add(combo_h)

        # Classify cleanliness independently for board vs enemy HUD so occluded AutoDora UI
        # frames & non-battle wallpapers NEVER contaminate training staging (`boards/`, `enemy_huds/`, `CorpusRegistry`).
        board_clean, hud_clean, board_reason, hud_reason = _classify_region_cleanliness(
            board_a,
            hud_a,
            used_fallback_geom=used_fallback,
            cols=cols,
            rows=rows,
            board_b=board_b,
        )
        # For ToS real battle frames, also enforce calibrated turn-gap & crop-alignment gate
        if game == "tos" and not used_fallback and board_clean and hud_clean:
            ok_tg, _vp_tg, tg_reason = verify_tos_turn_gap_and_crop(fa, fb, vp=vp, allow_popup=False)
            if not ok_tg:
                board_clean, hud_clean = False, False
                board_reason, hud_reason = tg_reason, tg_reason

        ba_p_str, bb_p_str, hd_p_str, ta_p_str, tb_p_str, audit_p_str = "", "", "", "", "", ""
        if board_clean:
            ba_p = boards_dir / f"scene_{idx:03d}_t{ts_s:.1f}s_{cols}x{rows}_a.png"
            bb_p = boards_dir / f"scene_{idx:03d}_t{ts_s:.1f}s_{cols}x{rows}_b.png"
            Image.fromarray(board_a).save(ba_p)
            Image.fromarray(board_b).save(bb_p)
            ba_p_str, bb_p_str = str(ba_p), str(bb_p)
            if game == "tos":
                ch = (abs_board[3] - abs_board[1]) / float(max(1, rows))
                ty0 = max(0, int(round(abs_board[1] - 1.50 * ch)))
                ty1 = max(ty0 + 8, int(round(abs_board[1] - 0.38 * ch)))
                if ty1 <= fa.shape[0] and abs_board[2] <= fa.shape[1]:
                    ta_p = teams_dir / f"scene_{idx:03d}_t{ts_s:.1f}s_team_a.png"
                    tb_p = teams_dir / f"scene_{idx:03d}_t{ts_s:.1f}s_team_b.png"
                    Image.fromarray(fa[ty0:ty1, abs_board[0] : abs_board[2]]).save(ta_p)
                    Image.fromarray(fb[ty0:ty1, abs_board[0] : abs_board[2]]).save(tb_p)
                    ta_p_str, tb_p_str = str(ta_p), str(tb_p)

        if hud_clean:
            hd_p = huds_dir / f"scene_{idx:03d}_t{ts_s:.1f}s_hud.png"
            if game == "tos":
                Image.fromarray(hud_a).resize((768, 448), Image.Resampling.BILINEAR).save(hd_p)
            else:
                Image.fromarray(hud_a).save(hd_p)
            hd_p_str = str(hd_p)

        if not (board_clean and hud_clean):
            au_p = audit_dir / f"audit_{idx:03d}_t{ts_s:.1f}s.png"
            Image.fromarray(fa).save(au_p)
            audit_p_str = str(au_p)

        scenes.append({
            "index": idx,
            "ts": ts_s,
            "layout": layout,
            "rows": rows,
            "cols": cols,
            "cell_px": round(float(cell_px), 1),
            "sharpness": round(float(compute_laplacian_sharpness(board_a)), 1),
            "used_fallback_geom": used_fallback,
            "board_clean": board_clean,
            "hud_clean": hud_clean,
            "board_reason": board_reason,
            "hud_reason": hud_reason,
            "board_box_px": list(abs_board),
            "hud_box_px": list(abs_hud),
            "board_dhash": dh_b,
            "hud_dhash": dh_h,
            "raw_a_path": str(raw_a_p),
            "raw_b_path": str(raw_b_p),
            "board_a_path": ba_p_str,
            "board_b_path": bb_p_str,
            "team_a_path": ta_p_str,
            "team_b_path": tb_p_str,
            "hud_path": hd_p_str,
            "ui_audit_path": audit_p_str,
        })

    # 4) Run latest ONNX baseline models for automatic cross-verification
    if game == "tos":
        _run_tos_baseline_models(scenes)
    else:
        _run_pad_baseline_models(game, scenes)

    # 5) Register staged clean pairs into CorpusRegistry (respecting split_locks, NEVER touching golden_holdout)
    registered_cnt = 0
    if register_corpus and scenes:
        reg_batch = f"media_ingested_{origin}_{game}_{datetime.now().strftime('%Y%m%d')}"
        with CorpusRegistry(game) as reg:
            reg.register_batch(
                batch_id=reg_batch,
                source_type=origin,
                description=f"Standard ingested {game} media ({origin}): {title or input_path.name} {note}".strip(),
            )
            eff_vid = video_id.strip() or file_sha[:12]
            src_id = f"{origin}_{eff_vid}"
            if origin == "youtube_download" and video_id.strip():
                grp_id = f"yt:{video_id.strip()}"
            elif origin == "web_download" and video_id.strip():
                grp_id = f"web:{video_id.strip()}"
            else:
                grp_id = f"media:{origin}:{eff_vid}"
            reg.register_source(
                source_id=src_id,
                batch_id=reg_batch,
                source_type=origin,
                video_id=eff_vid,
                title=f"[{origin}] {title or input_path.name} {note}".strip(),
                origin_path=source_url.strip() or archived_raw_str or str(input_path),
                layout=str(scenes[0].get("layout", "portrait")),
                metadata={"source_url": source_url.strip(), "raw_deleted": delete_raw_after_ingest},
            )
            reg.assign_or_get_split(group_id=grp_id, preferred_split="train", reason=f"media_ingest:{origin}")
            for sc in scenes:
                if not sc.get("board_clean"):
                    continue
                mp_sc = sc.get("model_predictions") or {}
                b_rate = (
                    float((mp_sc.get("board_master_v4") or {}).get("is_rune_rate", 1.0))
                    if game == "tos"
                    else float((mp_sc.get(f"{game}_board_v1") or {}).get("is_board_rate", 1.0))
                )
                if b_rate < 0.25:
                    continue
                aid = f"{src_id}_s{sc['index']:03d}"
                reg.register_asset(
                    asset_id=aid,
                    batch_id=reg_batch,
                    group_id=grp_id,
                    source_id=src_id,
                    asset_kind="battle",
                    layout=str(sc.get("layout", "portrait")),
                    cols=int(sc["cols"]),
                    rows=int(sc["rows"]),
                    is_real=True,
                    viewport_a_path=(archived_raw_str or sc["board_a_path"]) if is_image else sc["board_a_path"],
                    viewport_b_path=(archived_raw_str or sc["board_b_path"]) if is_image else sc["board_b_path"],
                    board_a_path=sc["board_a_path"],
                    board_b_path=sc["board_b_path"],
                    hud_path=sc["hud_path"] if sc.get("hud_clean") else "",
                    dhash_board=sc["board_dhash"],
                    sharpness=float(sc["sharpness"]),
                    cell_px=float(sc["cell_px"]),
                    meta={
                        "origin": origin,
                        "source_url": source_url.strip(),
                        "video_id": video_id.strip(),
                        "title": title.strip(),
                        "ts": sc["ts"],
                        "note": note,
                        "team_a_path": sc.get("team_a_path", ""),
                        "team_b_path": sc.get("team_b_path", ""),
                        "hud_clean": bool(sc.get("hud_clean")),
                        "used_fallback_geom": sc.get("used_fallback_geom", False),
                        "review_status": "unreviewed",
                    },
                    preferred_split="train",
                )
                registered_cnt += 1

    # 5b) Enqueue into Annotator Workbench (either Pre-Stage-0 `SOURCE_CROP` or Stage-0 `RAW_SCENE`)
    do_wb = register_corpus if enqueue_workbench is None else bool(enqueue_workbench)
    enqueued_wb_cnt = 0
    if do_wb and source_crop_first:
        from ml.tools.v3_annotator.db import AnnotatorDB
        from ml.tools.v3_annotator.prelabel_engine import enqueue_source_crop_into_db

        wb_db_file = workbench_db_path or (REPO_ROOT / "ml" / "datasets" / "v3_annotator_workspace" / "annotations.sqlite")
        wb_db = AnnotatorDB(wb_db_file)
        try:
            eff_vid_wb = video_id.strip() or f"{stem_clean}_{file_sha[:8]}"
            src_for_crop = archived_raw if (archived_raw and archived_raw.is_file()) else input_path
            sid_c = enqueue_source_crop_into_db(
                wb_db,
                source_path=src_for_crop,
                game=game,
                video_id=eff_vid_wb,
                origin=origin,
                title=title.strip() or input_path.name,
                target_pairs=int(target_pairs or 0),
            )
            if sid_c:
                enqueued_wb_cnt = 1
            wb_db.commit()
        finally:
            wb_db.close()
    elif do_wb and (scenes or popups):
        from ml.tools.v3_annotator.db import AnnotatorDB
        from ml.tools.v3_annotator.prelabel_engine import enqueue_raw_frame_pair_into_db

        wb_db_file = workbench_db_path or (REPO_ROOT / "ml" / "datasets" / "v3_annotator_workspace" / "annotations.sqlite")
        wb_db = AnnotatorDB(wb_db_file)
        try:
            eff_vid_wb = video_id.strip() or f"{stem_clean}_{file_sha[:8]}"
            for sc in scenes:
                b_rsn = str(sc.get("board_reason", ""))
                if b_rsn == "no_game_board_detected" and not sc.get("hud_clean"):
                    continue
                if b_rsn.startswith((
                    "autodora_", "autodora:", "dimmed_non_turn:", "warning_banner:",
                    "attack_explosion:", "hud_attack_motion:", "board_swipe_cascade:",
                    "skyfall_holes:", "static_skyfall_holes:", "bad_aspect:", "shifted_cols:", "shifted_rows:",
                    "partial_width:", "floating_toast_pill:", "subtitle_overlay:",
                    "asymmetric_black_sidebar:", "uncropped_black_sidebars:",
                    "asymmetric_sidebar_edge:", "shifted_board_phase:",
                )):
                    continue
                sid_enq = enqueue_raw_frame_pair_into_db(
                    wb_db,
                    raw_a_path=Path(sc["raw_a_path"]),
                    raw_b_path=Path(sc["raw_b_path"]),
                    game=game,
                    video_id=eff_vid_wb,
                    source_dataset=origin,
                    title=title.strip() or input_path.name,
                    sample_id=f"raw__{game}__{eff_vid_wb}__s{sc['index']:03d}",
                    ts_s=float(sc["ts"]),
                )
                if sid_enq:
                    enqueued_wb_cnt += 1
            for pp in popups:
                enqueue_raw_frame_pair_into_db(
                    wb_db,
                    raw_a_path=Path(pp["raw_a_path"]),
                    raw_b_path=Path(pp["raw_b_path"]),
                    game=game,
                    video_id=eff_vid_wb,
                    source_dataset=origin,
                    title=title.strip() or input_path.name,
                    sample_id=f"raw__{game}__{eff_vid_wb}__p{pp['index']:03d}",
                    ts_s=float(pp["ts"]),
                )
                enqueued_wb_cnt += 1
            wb_db.commit()
        finally:
            wb_db.close()

    # 6) Build Visual Audit Contact Sheets
    qa_paths = _build_qa_sheets(staging_dir, scenes, popups, full_thumbs)

    raw_deleted = False
    if delete_raw_after_ingest and input_path.is_file():
        input_path.unlink(missing_ok=True)
        raw_deleted = True

    clean_boards = sum(1 for s in scenes if s.get("board_clean"))
    clean_huds = sum(1 for s in scenes if s.get("hud_clean"))
    ui_audit_cnt = sum(1 for s in scenes if s.get("ui_audit_path"))
    manifest = {
        "schema_version": 3,
        "batch_id": batch_id,
        "game": game,
        "origin": origin,
        "source_url": source_url.strip(),
        "video_id": video_id.strip(),
        "title": title.strip(),
        "note": note,
        "input_name": input_path.name,
        "archived_raw_path": archived_raw_str,
        "raw_deleted_after_ingest": raw_deleted,
        "sha256": file_sha,
        "media_type": "video" if is_video else "image",
        "staging_dir": str(staging_dir),
        "sampling_report": sampling_report,
        "total_extracted_pairs": len(pairs),
        "saved_scenes": len(scenes),
        "clean_boards": clean_boards,
        "clean_enemy_huds": clean_huds,
        "ui_audit_frames": ui_audit_cnt,
        "saved_popups": len(popups),
        "registered_corpus_assets": registered_cnt,
        "enqueued_workbench_raw_scenes": enqueued_wb_cnt,
        "qa_sheets": qa_paths,
        "scenes": scenes,
        "popups": popups,
    }
    man_p = staging_dir / "manifest.json"
    man_p.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    print("=" * 76)
    print(f"[MEDIA INGESTED | {game.upper()} | {origin}] {input_path.name}")
    print(f"  Raw Archive : {archived_raw_str or ('DELETED_AFTER_INGEST' if raw_deleted else 'SKIPPED')}")
    if is_video:
        print(
            f"  Smart Sample: tier={sampling_report.get('tier')} dur={sampling_report.get('duration_s')}s "
            f"scan={sampling_report.get('scanned_frames')}f@{sampling_report.get('scan_fps')}fps "
            f"plateaus={sampling_report.get('unique_plateaus')}/{sampling_report.get('detected_plateaus')} "
            f"waves~={sampling_report.get('distinct_waves_est', 0)} selected={len(pairs)}"
        )
    print(f"  Staging Dir : {staging_dir}")
    print(f"  Separated   : {clean_boards} clean boards | {clean_huds} clean enemy HUDs | {len(popups)} popups | {ui_audit_cnt} UI-audit | corpus_reg={registered_cnt}")
    for k, v in qa_paths.items():
        print(f"  QA [{k:10s}]: {v}")
    print("=" * 76)
    for sc in scenes:
        mp = sc.get("model_predictions") or {}
        if game == "tos":
            bm = mp.get("board_master_v4") or {}
            ei = mp.get("enemy_icon_v4") or {}
            dets = ei.get("detections") or []
            d_txt = "; ".join(f"{d['class_id'].replace('ICON_','')}={d['score']:.2f}(el={d['elements'] or '-'},d={d['digit'] or '-'})" for d in dets) or "NONE"
            top1 = ei.get("top3_raw", [{}])[0]
            t1_txt = f"{top1.get('class_id','').replace('ICON_','')}:{top1.get('score',0):.2f}(bg={top1.get('bg',1):.2f})" if top1 else ""
            print(f"  [s{sc['index']:02d} t={sc['ts']:5.1f}s] {sc['cols']}x{sc['rows']} rune={bm.get('is_rune_rate','?')} states={bm.get('active_states',{})} | ICONS: {d_txt} [raw1={t1_txt}]")
        else:
            pm = mp.get(f"{game}_board_v1") or {}
            print(f"  [s{sc['index']:02d} t={sc['ts']:5.1f}s] {sc['cols']}x{sc['rows']} is_board={pm.get('is_board_rate','?')} flags={pm.get('active_flags',{})}")
    return manifest


def _download_url_with_ytdlp(url: str, game: str, strict_youtube: bool, tmp_dir: Path) -> tuple[Path, str, str]:
    """
    Pre-probes metadata (`id`, `title`) to enforce the cross-game title firewall BEFORE downloading
    video bytes, then downloads `<=1080p` mp4 into `tmp_dir`.
    """
    probe_cmd = [
        sys.executable,
        "-m",
        "yt_dlp",
        "--no-playlist",
        "--skip-download",
        "--print",
        "%(id)s",
        "--print",
        "%(title)s",
        url,
    ]
    pr = subprocess.run(probe_cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=45)
    p_lines = [ln.strip() for ln in (pr.stdout or "").splitlines() if ln.strip()]
    vid_id = p_lines[0] if len(p_lines) >= 1 else ""
    vid_title = p_lines[1] if len(p_lines) >= 2 else ""
    if vid_title and not is_authentic_title(game, vid_title, strict_youtube=strict_youtube):
        raise ValueError(f"Cross-game title firewall blocked URL before download for game={game!r}: {vid_title!r}")

    out_tmpl = str(tmp_dir / "%(id)s.%(ext)s")
    dl_cmd = [
        sys.executable,
        "-m",
        "yt_dlp",
        "--no-playlist",
        "-f",
        "bestvideo[height<=1080][ext=mp4]+bestaudio[ext=m4a]/best[height<=1080][ext=mp4]/best[height<=1080]",
        "--merge-output-format",
        "mp4",
        "--print",
        "after_move:filepath",
        "-o",
        out_tmpl,
        url,
    ]
    dl = subprocess.run(dl_cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=900)
    if dl.returncode != 0:
        raise RuntimeError(f"yt-dlp download failed for {url}: {(dl.stderr or '')[:320]}")
    d_lines = [ln.strip() for ln in (dl.stdout or "").splitlines() if ln.strip()]
    fpath = Path(d_lines[-1]) if d_lines else Path()
    if not fpath.is_file():
        cands = list(tmp_dir.glob("*.*"))
        if not cands:
            raise FileNotFoundError(f"Downloaded media file not found for {url}")
        fpath = cands[0]
    return fpath, vid_id, vid_title


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Standard 3-game video/screenshot ingestion (phone pull, chat attachment, YouTube/web download), adaptive smart sampling & visual audit."
    )
    ap.add_argument("--input", type=Path, default=None, help="Path to local video or screenshot (omit when using --download-url).")
    ap.add_argument("--download-url", default="", help="Optional YouTube / internet video URL to download, smart-extract, and auto-clean.")
    ap.add_argument("--game", choices=sorted(VALID_GAMES), required=True, help="Target game (tos | pad0 | pad_classic).")
    ap.add_argument("--origin", choices=VALID_ORIGINS, default="phone_pull")
    ap.add_argument("--source-url", default="", help="Optional source URL (e.g. YouTube or wiki link).")
    ap.add_argument("--video-id", default="", help="Optional stable video ID for zero-leakage split_locks.")
    ap.add_argument("--title", default="", help="Optional source title checked by cross-game firewall.")
    ap.add_argument("--note", default="", help="Brief context note.")
    ap.add_argument("--target-pairs", type=int, default=0, help="Max pairs override (0 = automatic duration- & origin-adaptive smart budget).")
    ap.add_argument("--delete-raw-after-ingest", action="store_true", help="Delete input raw media after separated clean assets are saved (default for --download-url).")
    ap.add_argument("--no-register", action="store_true", help="Skip CorpusRegistry SQLite registration.")
    ap.add_argument("--no-workbench", action="store_true", help="Skip Annotator Workbench enqueueing.")
    ap.add_argument("--source-crop-first", action="store_true", help="Register uncropped raw media in Pre-Stage-0 `SOURCE_CROP` so human confirms outer screen crop before Stage-0 extraction.")
    args = ap.parse_args()

    if args.download_url.strip():
        eff_origin = args.origin if args.origin in ("youtube_download", "web_download") else (
            "youtube_download" if ("youtube.com" in args.download_url or "youtu.be" in args.download_url) else "web_download"
        )
        with tempfile.TemporaryDirectory(prefix="ad_web_dl_") as tmp_dl:
            dl_path, dl_vid, dl_title = _download_url_with_ytdlp(
                args.download_url.strip(),
                game=args.game,
                strict_youtube=(eff_origin == "youtube_download"),
                tmp_dir=Path(tmp_dl),
            )
            ingest_user_game_media(
                input_path=dl_path,
                game=args.game,
                origin=eff_origin,
                note=args.note,
                target_pairs=args.target_pairs,
                register_corpus=not args.no_register,
                source_url=args.source_url.strip() or args.download_url.strip(),
                video_id=args.video_id.strip() or dl_vid,
                title=args.title.strip() or dl_title,
                delete_raw_after_ingest=True,
                enqueue_workbench=(False if args.no_workbench else not args.no_register),
            )
        return 0

    if args.input is None:
        ap.error("Either --input or --download-url must be provided.")
    ingest_user_game_media(
        input_path=args.input,
        game=args.game,
        origin=args.origin,
        note=args.note,
        target_pairs=args.target_pairs,
        register_corpus=not args.no_register,
        source_url=args.source_url,
        video_id=args.video_id,
        title=args.title,
        delete_raw_after_ingest=args.delete_raw_after_ingest,
        enqueue_workbench=(False if args.no_workbench else not args.no_register),
        source_crop_first=bool(args.source_crop_first),
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
