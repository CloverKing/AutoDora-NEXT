"""
Offline 4-Teacher Pre-Labeling Engine, Real Xiaomi Video Extractor, and Active-Learning
Triage / KMeans Patch Clusterer for `ml.tools.v3_annotator`.
"""

from __future__ import annotations

import json
import math
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import numpy as np
import onnxruntime as ort
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(REPO_ROOT / "ml" / "tools") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "ml" / "tools"))

from extract_tos_dataset import detect_tos_board, find_game_column_span, resolve_ffmpeg, rgb_to_hsv_np  # noqa: E402
from extract_youtube_frames import compute_dhash64, hamming_distance  # noqa: E402
from ml.enemy_icon_arch import ENEMY_ICON_CLASSES as V2_ICON_CLASSES  # noqa: E402
from ml.schema import (  # noqa: E402
    ELEMENT_NAMES,
    HAZARD_NAMES,
    RACE_NAMES,
    SLICE_ELEMENT,
    SLICE_HAZARDS,
    SLICE_IS_RUNE,
    SLICE_RACE,
    SLICE_TILE_OVERLAY,
    SLICE_VARIANT,
    TEAM_BAR_H,
    TEAM_BAR_W,
    TILE_OVERLAY_NAMES,
    VARIANT_NAMES,
)
from ml.tools.build_phase4_dataset import hsv_base_classify_cell  # noqa: E402
from ml.tools.build_phase4_v2_board_dataset import (  # noqa: E402
    detect_race_medallion_cell64,
    has_6x5_grid_periodicity,
)
from ml.tools.v3_annotator.db import AnnotatorDB  # noqa: E402
from ml.tools.v3_annotator.schema_v3 import (  # noqa: E402
    ENEMY_ICON_V3_CLASSES,
    ENEMY_ICON_V4_CLASSES,
    make_default_board_annotation,
    make_default_cell,
    make_default_raw_scene_annotation,
    make_default_source_crop_annotation,
    vec_47_to_cell_dict,
    vec_68_to_cell_dict,
    vec_pad_to_cell_dict,
)

TITLE_RACE_KEYWORDS = {
    "GOD": ("神隊", "神族", "帝鴻", "刻琿", "阿努比斯"),
    "DEMON": ("魔隊", "魔族", "宿儺", "無慘", "零覓", "莉莉絲"),
    "HUMAN": ("人類", "人隊", "芙莉蓮", "魯迪", "炭治郎", "綠谷", "五條悟", "埼玉"),
    "BEAST": ("獸隊", "獸族", "純獸", "凱撒", "賈比爾", "尼祿", "鈴子"),
    "DRAGON": ("龍隊", "龍族", "尼德霍格", "卑彌呼", "青眼白龍", "毒龍"),
    "ELF": ("妖精", "妖隊", "琉彩", "克洛怡", "潘朵拉"),
    "MACHINA": ("機械", "純機械", "初音", "阿圖姆", "歐幾里得", "魯路修"),
}

TITLE_RARE_KEYWORDS = (
    "黑白", "幽閉", "移形換影", "問號", "浮標", "拼圖", "紅綠燈", "起結",
    "荊棘", "鋼線", "暴風", "碎裂", "燃燒", "灼熱", "血浴", "黑洞",
    "石化", "凍結", "冰封", "凝結", "泡沫", "流光", "煉獄", "刺血",
)


def infer_prior_from_metadata(dimension: str, title: str, verified_hint: str | None = None) -> dict[str, Any]:
    race_prior = verified_hint or ""
    if not race_prior:
        dim_map = {
            "03_race_god": "GOD",
            "03_race_demon": "DEMON",
            "03_race_human": "HUMAN",
            "03_race_beast": "BEAST",
            "03_race_dragon": "DRAGON",
            "03_race_elf": "ELF",
            "03_race_machina": "MACHINA",
        }
        race_prior = dim_map.get(dimension, "")
    if not race_prior:
        for rname, kws in TITLE_RACE_KEYWORDS.items():
            if any(kw in title for kw in kws):
                race_prior = rname
                break
    has_rare_kw = any(kw in title for kw in TITLE_RARE_KEYWORDS) or dimension in (
        "05_mono_question_buoy",
        "06_hazards_marks",
        "07_overlays_terrain",
    )
    return {"race_prior": race_prior, "has_rare_kw": has_rare_kw}


def _is_dark_modal_frame(vp_rgb: np.ndarray) -> bool:
    h, w, _ = vp_rgb.shape
    if h < 120 or w < 100:
        return False
    _, ss, vv = rgb_to_hsv_np(vp_rgb)
    mid_dark = float((vv[int(h * 0.42):int(h * 0.76), int(w * 0.08):int(w * 0.92)] < 0.26).mean())
    bright_glyphs = float(
        ((vv[int(h * 0.42):int(h * 0.76), int(w * 0.10):int(w * 0.90)] > 0.62)
         & (ss[int(h * 0.42):int(h * 0.76), int(w * 0.10):int(w * 0.90)] < 0.35)).mean()
    )
    return mid_dark >= 0.56 and 0.012 <= bright_glyphs <= 0.25


def _resolve_ffmpeg_robust() -> str:
    try:
        return resolve_ffmpeg()
    except RuntimeError:
        cands = sorted((REPO_ROOT / "backups").rglob("ffmpeg*.exe"))
        if cands:
            return str(cands[0])
        raise


def extract_real_videos_to_inbox(
    video_paths: list[Path],
    out_dir: Path,
    fps: float = 3.0,
    max_pairs_per_video: int = 24,
) -> dict[str, Any]:
    """
    Extracts native static dual-frame `(FrameA, FrameB)` boards (+ full-res native board crop!),
    `512x288` upper battle strips (+ native upper strip!), and dark enemy popups from real device `.mp4` videos.
    """
    ffmpeg_bin = _resolve_ffmpeg_robust()
    out_dir.mkdir(parents=True, exist_ok=True)
    summary_items: list[dict[str, Any]] = []
    tot_65, tot_68, tot_strips, tot_popups = 0, 0, 0, 0

    for idx_v, vpath in enumerate(sorted(video_paths)):
        if not vpath.is_file():
            continue
        vid_id = f"real_xm15_{idx_v:02d}_{vpath.stem[-8:]}"
        v_out = out_dir / vid_id
        meta_file = v_out / "metadata.json"
        if meta_file.is_file():
            m = json.loads(meta_file.read_text(encoding="utf-8"))
            summary_items.append(m)
            tot_65 += int(m.get("pairs_6x5", 0))
            tot_68 += int(m.get("pairs_6x8", 0))
            tot_strips += int(m.get("upper_strips", 0))
            tot_popups += int(m.get("enemy_popups", 0))
            continue

        boards_dir = v_out / "boards"
        native_dir = v_out / "boards_native"
        b68_dir = v_out / "boards_6x8"
        strips_dir = v_out / "upper_strips"
        popups_dir = v_out / "enemy_popups"

        kept_65, kept_68, kept_popups = 0, 0, 0
        seen_b_hashes: list[int] = []
        seen_p_hashes: list[int] = []

        with tempfile.TemporaryDirectory(prefix=f"xm15_{idx_v:02d}_") as tmp:
            raw_dir = Path(tmp)
            cmd = [
                ffmpeg_bin, "-hide_banner", "-loglevel", "error",
                "-i", str(vpath),
                "-vf", f"fps={fps:.2f}",
                "-q:v", "2",
                str(raw_dir / "f_%05d.jpg"),
            ]
            subprocess.run(cmd, check=False)
            frames = sorted(raw_dir.glob("f_*.jpg"))

            cached_box: tuple[int, int, int, int, int, int] | None = None
            fi = 0
            while fi + 1 < len(frames) and kept_65 < max_pairs_per_video:
                pa, pb = frames[fi], frames[fi + 1]
                try:
                    ima = Image.open(pa).convert("RGB")
                except Exception:
                    fi += 1
                    continue

                arr_a = np.asarray(ima, dtype=np.uint8)
                vx0, vx1 = find_game_column_span(arr_a)
                vp_a = ima.crop((vx0, 0, vx1, ima.height))
                if kept_popups < 6 and _is_dark_modal_frame(np.asarray(vp_a, dtype=np.uint8)):
                    hp = compute_dhash64(vp_a)
                    if all(hamming_distance(hp, prev) > 5 for prev in seen_p_hashes):
                        popups_dir.mkdir(parents=True, exist_ok=True)
                        vp_a.save(popups_dir / f"popup_{kept_popups:02d}_{hp:016x}.webp", format="WEBP", quality=94)
                        seen_p_hashes.append(hp)
                        kept_popups += 1
                    fi += 2
                    continue

                coords = None
                if cached_box is not None:
                    bx0, by0, bx1, by1, cvx0, cvx1 = cached_box
                    if bx1 <= ima.width and by1 <= ima.height:
                        cand = np.asarray(ima.crop((bx0, by0, bx1, by1)).resize((384, 320), Image.Resampling.BILINEAR), dtype=np.uint8)
                        ok_p, _ = has_6x5_grid_periodicity(cand)
                        if ok_p:
                            coords = cached_box

                if coords is None:
                    det = detect_tos_board(arr_a)
                    if det is not None:
                        cand = np.asarray(ima.crop((det.left, det.top, det.right, det.bottom)).resize((384, 320), Image.Resampling.BILINEAR), dtype=np.uint8)
                        ok_p, _ = has_6x5_grid_periodicity(cand)
                        if ok_p:
                            coords = (det.left, det.top, det.right, det.bottom, vx0, vx1)
                            cached_box = coords

                if coords is None:
                    fi += 1
                    continue

                x0, y0, x1, y1, vx0, vx1 = coords
                crop_a_native = ima.crop((x0, y0, x1, y1))
                ba_pil = crop_a_native.resize((384, 320), Image.Resampling.BILINEAR)
                ha = compute_dhash64(ba_pil)
                if any(hamming_distance(ha, prev) <= 4 for prev in seen_b_hashes):
                    fi += 1
                    continue

                try:
                    imb = Image.open(pb).convert("RGB")
                except Exception:
                    fi += 1
                    continue
                crop_b_native = imb.crop((x0, y0, x1, y1))
                bb_pil = crop_b_native.resize((384, 320), Image.Resampling.BILINEAR)
                hb = compute_dhash64(bb_pil)
                if hamming_distance(ha, hb) > 4:
                    fi += 1
                    continue
                ok_b, _ = has_6x5_grid_periodicity(np.asarray(bb_pil, dtype=np.uint8))
                if not ok_b:
                    fi += 1
                    continue

                boards_dir.mkdir(parents=True, exist_ok=True)
                native_dir.mkdir(parents=True, exist_ok=True)
                strips_dir.mkdir(parents=True, exist_ok=True)

                stem = f"p{kept_65:03d}_{ha:016x}"
                ba_pil.save(boards_dir / f"{stem}_a.webp", format="WEBP", quality=94)
                bb_pil.save(boards_dir / f"{stem}_b.webp", format="WEBP", quality=94)
                crop_a_native.save(native_dir / f"{stem}_native.webp", format="WEBP", quality=95)

                vw = vx1 - vx0
                vh = ima.height
                sx0 = max(0, vx0 + int(vw * 0.04))
                sx1 = min(ima.width, vx0 + int(vw * 0.96))
                sy0 = int(vh * 0.08)
                sy1 = max(sy0 + 40, min(y0, int(vh * 0.42)))
                strip_native = ima.crop((sx0, sy0, sx1, sy1))
                strip_native.resize((512, 288), Image.Resampling.BOX).save(
                    strips_dir / f"{stem}_strip.webp", format="WEBP", quality=94
                )
                strip_native.save(strips_dir / f"{stem}_strip_native.webp", format="WEBP", quality=95)

                ch_px = (y1 - y0) / 5.0
                y0_68 = int(round(y0 - 3.0 * ch_px))
                if y0_68 >= int(vh * 0.18):
                    upper3 = np.asarray(ima.crop((x0, y0_68, x1, y0)).resize((384, 192), Image.Resampling.BILINEAR), dtype=np.uint8)
                    uh, us, uv = rgb_to_hsv_np(upper3)
                    pink_band = float((((uh >= 328.0) | (uh <= 20.0)) & (us >= 0.28) & (uv >= 0.45)).mean(axis=1).max())
                    u_inters = [float(uv[r * 64 - 4:r * 64 + 4, c * 64 - 4:c * 64 + 4].mean()) for r in (1, 2) for c in range(1, 6)]
                    if pink_band < 0.22 and sum(1 for v in u_inters if v < 0.44) >= 7:
                        b68_dir.mkdir(parents=True, exist_ok=True)
                        ima.crop((x0, y0_68, x1, y1)).resize((384, 512), Image.Resampling.BILINEAR).save(
                            b68_dir / f"{stem}_6x8_a.webp", format="WEBP", quality=94
                        )
                        imb.crop((x0, y0_68, x1, y1)).resize((384, 512), Image.Resampling.BILINEAR).save(
                            b68_dir / f"{stem}_6x8_b.webp", format="WEBP", quality=94
                        )
                        kept_68 += 1

                seen_b_hashes.append(ha)
                kept_65 += 1
                fi += 3

        rec = {
            "video_id": vid_id,
            "source_file": vpath.name,
            "dimension": "00_xiaomi15_real",
            "title": f"Xiaomi 15 Real Capture {vpath.name}",
            "pairs_6x5": kept_65,
            "pairs_6x8": kept_68,
            "upper_strips": kept_65,
            "enemy_popups": kept_popups,
        }
        v_out.mkdir(parents=True, exist_ok=True)
        meta_file.write_text(json.dumps(rec, ensure_ascii=False, indent=2), encoding="utf-8")
        summary_items.append(rec)
        tot_65 += kept_65
        tot_68 += kept_68
        tot_strips += kept_65
        tot_popups += kept_popups

    manifest = {
        "total_videos": len(summary_items),
        "total_pairs_6x5": tot_65,
        "total_pairs_6x8": tot_68,
        "total_upper_strips": tot_strips,
        "total_enemy_popups": tot_popups,
        "items": summary_items,
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


class FourTeacherPrelabeler:
    """
    Combines:
      1) CV-Rule baseline (HSV + shift-tolerant race medallion + flicker diff + seam detector)
      2) BoardMasterGridNetV2 (`board_master_v2.onnx`) & EnemyIconNetV2 (`enemy_icon_v1.onnx`)
      3) PP-OCRv5 Mobile ONNX popup text detector/recognizer (for `ENEMY_POPUP`)
      4) Video title & corpus dimension prior propagator
    """

    def __init__(self, repo_root: Path = REPO_ROOT) -> None:
        self.repo_root = Path(repo_root)
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 4
        opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL

        bm_v3 = self.repo_root / "android/app/src/main/assets/models/board_master_v3.onnx"
        bm_path = bm_v3 if bm_v3.is_file() else (self.repo_root / "android/app/src/main/assets/models/board_master_v2.onnx")
        ei_path = self.repo_root / "android/app/src/main/assets/models/enemy_icon_v1.onnx"
        ei_meta_path = self.repo_root / "android/app/src/main/assets/models/enemy_icon_meta.json"
        det_srv_offline = self.repo_root / "backups/offline_ocr_tools/ch_PP-OCRv5_det_server.onnx"
        det_srv_legacy = self.repo_root / "android/app/src/main/assets/ocr/ch_PP-OCRv5_det_server.onnx"
        det_mob = self.repo_root / "android/app/src/main/assets/ocr/ch_PP-OCRv5_det_mobile.onnx"
        det_path = det_srv_offline if det_srv_offline.is_file() else (det_srv_legacy if det_srv_legacy.is_file() else det_mob)
        rec_srv_offline = self.repo_root / "backups/offline_ocr_tools/ch_PP-OCRv5_rec_server.onnx"
        rec_srv_legacy = self.repo_root / "android/app/src/main/assets/ocr/ch_PP-OCRv5_rec_server.onnx"
        rec_mob = self.repo_root / "android/app/src/main/assets/ocr/ch_PP-OCRv5_rec_mobile.onnx"
        rec_path = rec_srv_offline if rec_srv_offline.is_file() else (rec_srv_legacy if rec_srv_legacy.is_file() else rec_mob)
        dict_path = self.repo_root / "android/app/src/main/assets/ocr/ppocrv5_dict.txt"

        self.bm_sess = ort.InferenceSession(str(bm_path), sess_options=opts, providers=["CPUExecutionProvider"]) if bm_path.is_file() else None
        self.ei_sess = ort.InferenceSession(str(ei_path), sess_options=opts, providers=["CPUExecutionProvider"]) if ei_path.is_file() else None
        self.ei_thresholds: dict[str, float] = {}
        if ei_meta_path.is_file():
            meta = json.loads(ei_meta_path.read_text(encoding="utf-8"))
            self.ei_thresholds = {k: float(v) for k, v in meta.get("class_thresholds", {}).items()}

        self.det_sess = ort.InferenceSession(str(det_path), sess_options=opts, providers=["CPUExecutionProvider"]) if det_path.is_file() else None
        self.rec_sess = ort.InferenceSession(str(rec_path), sess_options=opts, providers=["CPUExecutionProvider"]) if rec_path.is_file() else None
        self.ocr_vocab: list[str] = ["blank"]
        if dict_path.is_file():
            self.ocr_vocab.extend(dict_path.read_text(encoding="utf-8").splitlines())
            self.ocr_vocab.append(" ")

    def prelabel_board_pair(
        self,
        img_a: Image.Image,
        img_b: Image.Image,
        cols: int = 6,
        rows: int = 5,
        prior: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any], str, float, list[int], list[dict[str, Any]]]:
        """
        Returns `(annotation, triage_tier, uncertainty_score, disagreement_indices, patch_candidates)`.
        """
        prior = prior or {}
        w_px, h_px = cols * 64, rows * 64
        arr_a = np.asarray(img_a.resize((w_px, h_px), Image.Resampling.BILINEAR), dtype=np.uint8)
        arr_b = np.asarray(img_b.resize((w_px, h_px), Image.Resampling.BILINEAR), dtype=np.uint8)

        dual = np.concatenate(
            [
                np.transpose(arr_a.astype(np.float32) / 255.0, (2, 0, 1)),
                np.transpose(arr_b.astype(np.float32) / 255.0, (2, 0, 1)),
            ],
            axis=0,
        )[None, ...]

        onnx_probs: np.ndarray | None = None
        if self.bm_sess is not None:
            inp_name = self.bm_sess.get_inputs()[0].name
            onnx_probs = self.bm_sess.run(None, {inp_name: dual})[0][0]  # [R*C, 47]

        ann = make_default_board_annotation(cols=cols, rows=rows, is_valid_board=True)
        h_board, s_board, v_board = rgb_to_hsv_np(arr_a)
        is_mono_board = float(np.percentile(s_board, 80)) < 0.16 and float(v_board.mean()) > 0.22
        ann["is_monochrome_space"] = bool(is_mono_board)
        ann["is_dimmed_board"] = bool(float(np.percentile(v_board, 85)) < 0.52)

        disagreement_indices: list[int] = []
        patch_candidates: list[dict[str, Any]] = []
        cell_uncertainties: list[float] = []
        race_prior = str(prior.get("race_prior") or "")
        yy_c, xx_c = np.mgrid[0:64, 0:64]
        ring_mask = (((xx_c - 31.5) ** 2 + (yy_c - 31.5) ** 2) <= (21.0 ** 2)) & ~((xx_c > 34.0) & (yy_c < 29.0))

        for idx in range(cols * rows):
            r_i, c_i = divmod(idx, cols)
            ca = arr_a[r_i * 64:(r_i + 1) * 64, c_i * 64:(c_i + 1) * 64]
            cb = arr_b[r_i * 64:(r_i + 1) * 64, c_i * 64:(c_i + 1) * 64]
            ch_h = h_board[r_i * 64:(r_i + 1) * 64, c_i * 64:(c_i + 1) * 64]
            ch_s = s_board[r_i * 64:(r_i + 1) * 64, c_i * 64:(c_i + 1) * 64]
            ch_v = v_board[r_i * 64:(r_i + 1) * 64, c_i * 64:(c_i + 1) * 64]

            viv_m = ring_mask & (ch_s >= 0.22) & (ch_v >= 0.18)
            if float(viv_m.mean()) >= 0.08:
                hv = ch_h[viv_m]
                wv = ch_s[viv_m] * (0.4 + 0.6 * ch_v[viv_m])
                votes = [
                    float(wv[(hv > 162.0) & (hv <= 248.0)].sum()),  # WATER
                    float(wv[(hv < 22.0) | (hv >= 346.0)].sum()),   # FIRE
                    float(wv[(hv > 74.0) & (hv <= 162.0)].sum()),   # WOOD
                    float(wv[(hv >= 22.0) & (hv <= 74.0)].sum()),   # LIGHT
                    float(wv[(hv > 248.0) & (hv <= 316.0)].sum()),  # DARK
                    float(wv[(hv > 316.0) & (hv < 346.0)].sum()),   # HEART
                ]
                cv_elem = ELEMENT_NAMES[int(np.argmax(votes))]
            else:
                cv_elem = "UNKNOWN"
            cv_ench = float(((ch_v >= 0.94) & (ch_s <= 0.16) & ring_mask).mean()) >= 0.045
            has_med, conf_no_med = detect_race_medallion_cell64(ca)
            abs_diff = np.abs(ca.astype(np.float32) - cb.astype(np.float32)).mean(axis=2) / 255.0
            flicker_diff = float(np.percentile(abs_diff, 95))

            if onnx_probs is not None:
                row47 = onnx_probs[idx]
                cell = vec_47_to_cell_dict(row47)
                elem_probs = row47[SLICE_ELEMENT[0]:SLICE_ELEMENT[1]]
                max_elem_p = float(elem_probs.max())
                race_probs = row47[SLICE_RACE[0]:SLICE_RACE[1]]
                non_none_sum = float(1.0 - race_probs[0])
                best_non_none_idx = int(1 + np.argmax(race_probs[1:]))
                best_non_none_p = float(race_probs[best_non_none_idx])
            else:
                cell = make_default_cell(cv_elem)
                if cv_ench:
                    cell["variant"] = "ENCHANTED"
                max_elem_p = 0.85
                non_none_sum = 0.0
                best_non_none_idx = 1
                best_non_none_p = 0.0

            if is_mono_board and "BLACK_WHITE" not in cell["hazards"]:
                cell["hazards"].append("BLACK_WHITE")

            # Reconcile Race Medallion between geometric CV, ONNX, and video title prior
            disagreed = False
            u_cell = max(0.0, 1.0 - max_elem_p)

            if not is_mono_board and cv_elem in ("WATER", "FIRE", "WOOD", "LIGHT", "DARK", "HEART"):
                if cell["element"] != cv_elem and max_elem_p < 0.85 and "QUESTION" not in cell["hazards"]:
                    disagreed = True
                    u_cell = max(u_cell, 0.78)

            medallion_plausible = has_med and (bool(race_prior) or non_none_sum >= 0.22)
            if medallion_plausible and cell["race"] == "NONE":
                if race_prior in RACE_NAMES and race_prior != "NONE":
                    cell["race"] = race_prior
                else:
                    cell["race"] = RACE_NAMES[best_non_none_idx] if best_non_none_p >= 0.14 else "GOD"
                cell["variant"] = "RACE"
                u_cell = max(u_cell, 0.44 if race_prior else 0.72)
                if not race_prior and best_non_none_p < 0.50:
                    disagreed = True
            elif cell["race"] != "NONE" and conf_no_med:
                disagreed = True
                u_cell = max(u_cell, 0.72)

            if medallion_plausible or cell["race"] != "NONE":
                tr_patch = ca[0:32, 32:64].astype(np.float32) / 255.0
                feat = np.concatenate([
                    tr_patch.mean(axis=(0, 1)),
                    tr_patch.std(axis=(0, 1)),
                    np.histogram(tr_patch.mean(axis=2), bins=8, range=(0.0, 1.0))[0] / 1024.0,
                ]).tolist()
                patch_candidates.append({
                    "cell_idx": idx,
                    "target_group": "RACE",
                    "pred_label": cell["race"] if cell["race"] != "NONE" else (race_prior or "GOD"),
                    "confidence": float(best_non_none_p if best_non_none_p > 0 else 0.5),
                    "feature": [round(float(x), 4) for x in feat],
                })

            if flicker_diff >= 0.28 and not cell["hazards"] and not cell["overlays"]:
                u_cell = max(u_cell, 0.68)
                disagreed = True

            if cell["hazards"] or cell["overlays"]:
                c_norm = ca.astype(np.float32) / 255.0
                feat_h = np.concatenate([
                    c_norm.mean(axis=(0, 1)),
                    c_norm.std(axis=(0, 1)),
                    [flicker_diff],
                ]).tolist()
                lbl_h = (cell["hazards"] + cell["overlays"])[0]
                patch_candidates.append({
                    "cell_idx": idx,
                    "target_group": "HAZARD",
                    "pred_label": lbl_h,
                    "confidence": 0.65,
                    "feature": [round(float(x), 4) for x in feat_h],
                })
                u_cell = max(u_cell, 0.48)

            if disagreed:
                disagreement_indices.append(idx)
            ann["cells"][idx] = cell
            cell_uncertainties.append(u_cell)

        max_u = float(max(cell_uncertainties)) if cell_uncertainties else 0.0
        mean_u = float(np.mean(cell_uncertainties)) if cell_uncertainties else 0.0
        board_u = round(0.7 * max_u + 0.3 * mean_u, 4)

        if len(disagreement_indices) >= 2 or is_mono_board or any(c["overlays"] for c in ann["cells"]):
            tier = "RED"
            board_u = max(board_u, 0.70)
        elif disagreement_indices or patch_candidates or prior.get("has_rare_kw"):
            tier = "AMBER"
            board_u = max(board_u, 0.42)
        elif max_u <= 0.24:
            tier = "GREEN"
        else:
            tier = "AMBER"

        return ann, tier, board_u, disagreement_indices, patch_candidates

    def prelabel_upper_strip(self, strip_img: Image.Image) -> tuple[dict[str, Any], str, float]:
        """
        Runs EnemyIconNetV2 (`enemy_icon_v1.onnx`) with relaxed proposal threshold (`0.38`) so
        even uncalibrated icon classes surface pre-drawn candidate boxes in Mode 3!
        """
        boxes: list[dict[str, Any]] = []
        max_uncert = 0.15

        if self.ei_sess is not None:
            s160 = np.asarray(strip_img.resize((256, 160), Image.Resampling.BOX), dtype=np.float32) / 255.0
            inp = np.transpose(s160, (2, 0, 1))[None, ...]
            outs = self.ei_sess.run(None, {self.ei_sess.get_inputs()[0].name: inp})
            probs = outs[0][0]  # [36]
            peaks = outs[1][0] if len(outs) >= 2 else np.full((len(probs), 2), 0.5, dtype=np.float32)

            arr_full = np.asarray(strip_img.resize((512, 288), Image.Resampling.BOX), dtype=np.uint8)
            for ci, p_val in enumerate(probs):
                p = float(p_val)
                if p < 0.38 or ci >= len(V2_ICON_CLASSES):
                    continue
                v2_cls = V2_ICON_CLASSES[ci]
                gx, gy = float(peaks[ci][0]), float(peaks[ci][1])
                cx = max(0.0, min(1.0, (gx + 0.5) / 32.0))
                cy = max(0.0, min(1.0, (gy + 0.5) / 20.0))
                # Skip lower monster portrait zone (`cy > 0.76` in upper_strip == `yRatio > 0.34` full screen)
                if cy > 0.76 or (cx > 0.89 and cy > 0.56):
                    continue

                v3_cls = "ICON_CLEAR_ALL_ELEMENT" if v2_cls == "ICON_FULL_CLEAR" else v2_cls
                if v3_cls not in ENEMY_ICON_V3_CLASSES:
                    v3_cls = "ICON_MIN_COMBO"

                bw, bh = 0.075, 0.135
                x1, y1 = max(0.0, cx - bw / 2), max(0.0, cy - bh / 2)
                x2, y2 = min(1.0, cx + bw / 2), min(1.0, cy + bh / 2)

                # Estimate dominant element HSV inside box if applicable
                px0, py0 = int(x1 * 512), int(y1 * 288)
                px1, py1 = max(px0 + 4, int(x2 * 512)), max(py0 + 4, int(y2 * 288))
                patch = arr_full[py0:py1, px0:px1]
                elem_mask = [0, 0, 0, 0, 0, 0]
                if patch.size > 0 and v3_cls in (
                    "ICON_PUZZLE", "ICON_ANTI_FIRST_WAVE", "ICON_FORBID_ALL",
                    "ICON_CLEAR_ALL_ELEMENT", "ICON_CROSS_SHIELD", "ICON_EQUAL_COMBO",
                ):
                    hh, ss, vv = rgb_to_hsv_np(patch)
                    vivid = (ss >= 0.45) & (vv >= 0.42)
                    if vivid.mean() >= 0.12:
                        med_h = float(np.median(hh[vivid]))
                        e_idx = (
                            1 if (med_h < 22 or med_h >= 342) else
                            3 if med_h < 72 else
                            2 if med_h < 162 else
                            0 if med_h < 248 else
                            4 if med_h < 312 else 5
                        )
                        elem_mask[e_idx] = 1
                        if v2_cls == "ICON_FULL_CLEAR" and vivid.mean() >= 0.42 and float(np.std(hh[vivid])) >= 55.0:
                            v3_cls = "ICON_FULL_BOARD_CLEAR"
                            elem_mask = [0, 0, 0, 0, 0, 0]

                has_digit = v3_cls in (
                    "ICON_MIN_COMBO", "ICON_EXACT_COMBO", "ICON_MAX_COMBO",
                    "ICON_DIGITAL_COUNT", "ICON_STEP_LIMIT",
                )
                default_op = ">=" if v3_cls == "ICON_MIN_COMBO" else ("<=" if v3_cls in ("ICON_MAX_COMBO", "ICON_STEP_LIMIT") else ("=" if v3_cls == "ICON_EXACT_COMBO" else "NONE"))
                default_unit = "COM" if "COMBO" in v3_cls else ("NUM" if v3_cls == "ICON_DIGITAL_COUNT" else ("STEP" if v3_cls == "ICON_STEP_LIMIT" else "NONE"))

                boxes.append({
                    "class_id": v3_cls,
                    "is_hard_negative": False,
                    "bbox_norm": [round(x1, 4), round(y1, 4), round(x2, 4), round(y2, 4)],
                    "elem_mask": elem_mask,
                    "is_strict": False,
                    "is_enchanted": False,
                    "has_digit": has_digit,
                    "digit_op": default_op,
                    "digit_value": None,
                    "digit_unit": default_unit,
                    "pre_score": round(p, 3),
                })
                th = self.ei_thresholds.get(v2_cls, 0.85)
                if p < th or th > 1.0 or has_digit:
                    max_uncert = max(max_uncert, 0.82)
                else:
                    max_uncert = max(max_uncert, 0.55)

        boxes.sort(key=lambda b: b.get("pre_score", 0.0), reverse=True)
        boxes = boxes[:8]
        ann = {
            "schema_version": 3,
            "is_clean_negative": len(boxes) == 0,
            "boxes": boxes,
        }
        if boxes:
            tier = "RED" if max_uncert >= 0.65 else "AMBER"
        else:
            tier = "GREEN"
            max_uncert = 0.08
        return ann, tier, round(max_uncert, 4)

    def prelabel_popup(
        self,
        popup_img: Image.Image,
        box_norm: list[float] | None = None,
    ) -> tuple[dict[str, Any], str, float]:
        """
        Runs full `PP-OCRv5 Mobile` (`det_mobile.onnx` DBNet + `rec_mobile.onnx` SVTRv2, 1:1 matched
        to Android `PaddleOcrOnnxEngine.kt`) inside `box_norm` (or auto-detected tight dark card),
        extracting clean skill lines + greyed-out bypassed status with ZERO manual typing needed!
        """
        from collections import deque

        arr = np.asarray(popup_img.convert("RGB"), dtype=np.uint8)
        h, w, _ = arr.shape
        _, ss, vv = rgb_to_hsv_np(arr)

        if box_norm and len(box_norm) == 4 and (box_norm[2] - box_norm[0]) >= 0.15 and (box_norm[3] - box_norm[1]) >= 0.08:
            rx0 = max(0, min(w - 16, int(round(box_norm[0] * w))))
            ry0 = max(0, min(h - 16, int(round(box_norm[1] * h))))
            rx1 = max(rx0 + 16, min(w, int(round(box_norm[2] * w))))
            ry1 = max(ry0 + 16, min(h, int(round(box_norm[3] * h))))
        else:
            row_dark = (vv[:, int(w * 0.08) : int(w * 0.92)] < 0.25).mean(axis=1)
            dark_ys = np.where(row_dark >= 0.52)[0]
            if len(dark_ys) >= 20:
                ry0 = max(0, int(dark_ys[0]) - 8)
                ry1 = min(h, int(dark_ys[-1]) + 8)
            else:
                ry0, ry1 = int(h * 0.16), int(h * 0.84)
            rx0, rx1 = int(w * 0.05), int(w * 0.95)

        roi = arr[ry0:ry1, rx0:rx1]
        rh, rw, _ = roi.shape
        lines_out: list[dict[str, Any]] = []

        cand_boxes: list[tuple[int, int, int, int]] = []
        if self.det_sess is not None and rh >= 32 and rw >= 64:
            max_side = max(rw, rh)
            scale = 1.0 if max_side <= 960 else (960.0 / float(max_side))
            det_w = max(32, int(round((rw * scale) / 32.0)) * 32)
            det_h = max(32, int(round((rh * scale) / 32.0)) * 32)
            det_im = Image.fromarray(roi).resize((det_w, det_h), Image.Resampling.BILINEAR)
            bgr = np.asarray(det_im, dtype=np.float32)[:, :, ::-1] / 255.0
            mean = np.array([[[0.406, 0.456, 0.485]]], dtype=np.float32)
            std = np.array([[[0.225, 0.224, 0.229]]], dtype=np.float32)
            det_in = np.transpose((bgr - mean) / std, (2, 0, 1))[None, ...]
            prob = self.det_sess.run(None, {self.det_sess.get_inputs()[0].name: det_in})[0][0, 0]
            mh, mw = prob.shape
            mask = prob >= 0.30
            vis = np.zeros((mh, mw), dtype=bool)
            raw_boxes: list[tuple[int, int, int, int]] = []
            for py in range(mh):
                row_m = mask[py]
                if not row_m.any():
                    continue
                for px in range(mw):
                    if not row_m[px] or vis[py, px]:
                        continue
                    q: deque[tuple[int, int]] = deque([(py, px)])
                    vis[py, px] = True
                    bx0 = bx1 = px
                    by0 = by1 = py
                    cnt = 0
                    sc_sum = 0.0
                    while q:
                        cy, cx = q.popleft()
                        cnt += 1
                        sc_sum += float(prob[cy, cx])
                        if cx < bx0: bx0 = cx
                        if cx > bx1: bx1 = cx
                        if cy < by0: by0 = cy
                        if cy > by1: by1 = cy
                        for ny in range(max(0, cy - 1), min(mh, cy + 2)):
                            for nx in range(max(0, cx - 1), min(mw, cx + 2)):
                                if not vis[ny, nx] and mask[ny, nx]:
                                    vis[ny, nx] = True
                                    q.append((ny, nx))
                    if cnt < 10 or (sc_sum / cnt) < 0.42:
                        continue
                    bh_m = by1 - by0 + 1
                    bw_m = bx1 - bx0 + 1
                    if bh_m < 4 or bw_m < 6:
                        continue
                    # Unclip expansion matching DBNet `unclipRatio ~ 1.6`
                    pad_y = max(3.0, bh_m * 0.45)
                    pad_x = max(4.0, bh_m * 0.65)
                    ox0 = max(0, int(round((bx0 - pad_x) * rw / mw)))
                    oy0 = max(0, int(round((by0 - pad_y) * rh / mh)))
                    ox1 = min(rw, int(round((bx1 + 1 + pad_x) * rw / mw)))
                    oy1 = min(rh, int(round((by1 + 1 + pad_y) * rh / mh)))
                    if (ox1 - ox0) >= 14 and (oy1 - oy0) >= 10:
                        raw_boxes.append((ox0, oy0, ox1, oy1))

            # Sort top-to-bottom, left-to-right and merge fragments on the same horizontal text line
            raw_boxes.sort(key=lambda b: ((b[1] + b[3]) * 0.5, b[0]))
            merged: list[list[int]] = []
            for bx in raw_boxes:
                if not merged:
                    merged.append(list(bx))
                    continue
                # Try merging with any existing line sharing strong vertical overlap
                did_merge = False
                b_cy = (bx[1] + bx[3]) * 0.5
                b_h = max(1, bx[3] - bx[1])
                for m in reversed(merged[-4:]):
                    m_cy = (m[1] + m[3]) * 0.5
                    m_h = max(1, m[3] - m[1])
                    gap_x = bx[0] - m[2] if bx[0] >= m[0] else m[0] - bx[2]
                    if abs(b_cy - m_cy) <= 0.45 * min(b_h, m_h) and gap_x <= 2.2 * max(b_h, m_h):
                        m[0] = min(m[0], bx[0])
                        m[1] = min(m[1], bx[1])
                        m[2] = max(m[2], bx[2])
                        m[3] = max(m[3], bx[3])
                        did_merge = True
                        break
                if not did_merge:
                    merged.append(list(bx))
            merged.sort(key=lambda b: (b[1], b[0]))
            cand_boxes = [(m[0], m[1], m[2], m[3]) for m in merged[:32]]

        # Fallback luminance band slicer only when `det_sess` is unavailable
        if not cand_boxes and rh >= 24 and rw >= 64:
            luma = roi.max(axis=2)
            text_mask = (luma >= 82).mean(axis=1) >= 0.025
            in_band = False
            b0 = 0
            for y_i, active in enumerate(text_mask):
                if active and not in_band:
                    b0 = y_i
                    in_band = True
                elif not active and in_band:
                    if y_i - b0 >= 10:
                        cand_boxes.append((0, max(0, b0 - 3), rw, min(rh, y_i + 3)))
                    in_band = False
            if in_band and rh - b0 >= 10:
                cand_boxes.append((0, max(0, b0 - 3), rw, rh))

        for lx0, ly0, lx1, ly1 in cand_boxes[:30]:
            band_rgb = roi[ly0:ly1, lx0:lx1]
            if band_rgb.size == 0:
                continue
            # Sample foreground stroke pixels (`max_ch >= 82`) for accurate active vs grey-bypassed classification
            max_ch = band_rgb.max(axis=2)
            min_ch = band_rgb.min(axis=2)
            fg_mask = max_ch >= 80
            if int(fg_mask.sum()) >= 8:
                fg_vals = max_ch[fg_mask]
                fg_chroma = (max_ch[fg_mask].astype(np.float32) - min_ch[fg_mask].astype(np.float32))
                p92 = float(np.percentile(fg_vals, 92))
                vivid = float(((fg_chroma >= 42.0) & (fg_vals >= 110)).mean())
            else:
                p92 = float(np.percentile(max_ch, 92))
                vivid = 0.0
            is_grey = bool(p92 < 176.0 and vivid < 0.08)
            text_str, conf = self._run_svtr_line_with_conf(band_rgb)
            clean_txt = text_str.strip()
            if len(clean_txt) >= 2 and conf >= 0.42:
                lines_out.append({
                    "bbox_norm": [
                        round((rx0 + lx0) / w, 4),
                        round((ry0 + ly0) / h, 4),
                        round((rx0 + lx1) / w, 4),
                        round((ry0 + ly1) / h, 4),
                    ],
                    "text": clean_txt,
                    "confidence": round(float(conf), 3),
                    "is_greyed": is_grey,
                })

        ann = {
            "schema_version": 4,
            "tight_box_norm": [round(rx0 / w, 4), round(ry0 / h, 4), round(rx1 / w, 4), round(ry1 / h, 4)],
            "lines": lines_out,
        }
        tier = "AMBER" if lines_out else "RED"
        return ann, tier, (0.35 if lines_out else 0.85)

    def _run_svtr_line(self, band_rgb: np.ndarray) -> str:
        txt, _ = self._run_svtr_line_with_conf(band_rgb)
        return txt

    def _run_svtr_line_with_conf(self, band_rgb: np.ndarray) -> tuple[str, float]:
        if self.rec_sess is None or band_rgb.shape[0] < 6 or band_rgb.shape[1] < 12:
            return "", 0.0
        bh, bw, _ = band_rgb.shape
        target_h = 48
        content_w = max(16, min(1024, int(round(bw * (target_h / float(bh))))))
        pad_w = max(32, min(1024, ((content_w + 15) // 16) * 16))
        pil_line = Image.fromarray(band_rgb).resize((content_w, target_h), Image.Resampling.BILINEAR)
        # Aspect-preserving BGR normalized `(x / 255 - 0.5) / 0.5` with zero right-padding (`REC_MAX_W = 1024`)
        x_content = (np.transpose(np.asarray(pil_line, dtype=np.float32)[:, :, ::-1] / 255.0, (2, 0, 1)) - 0.5) / 0.5
        x_pad = np.zeros((3, target_h, pad_w), dtype=np.float32)
        x_pad[:, :, :content_w] = x_content
        probs = self.rec_sess.run(None, {self.rec_sess.get_inputs()[0].name: x_pad[None, ...]})[0][0]  # [T, V]
        indices = probs.argmax(axis=-1)
        max_p = probs.max(axis=-1)
        chars: list[str] = []
        confs: list[float] = []
        prev = 0
        for idx, pv in zip(indices, max_p):
            ii = int(idx)
            if ii != 0 and ii != prev and ii < len(self.ocr_vocab):
                chars.append(self.ocr_vocab[ii])
                confs.append(float(pv))
            prev = ii
        mean_conf = float(np.mean(confs)) if confs else 0.0
        return "".join(chars), mean_conf


def cluster_and_store_patches(db: AnnotatorDB, raw_patches: list[dict[str, Any]]) -> int:
    if not raw_patches:
        db.replace_patch_items([])
        return 0

    from sklearn.cluster import MiniBatchKMeans

    out_items: list[dict[str, Any]] = []
    for group_name in ("RACE", "HAZARD"):
        sub = [p for p in raw_patches if p["target_group"] == group_name]
        if not sub:
            continue
        feats = np.asarray([p["feature"] for p in sub], dtype=np.float32)
        n_clusters = max(1, min(16, int(math.sqrt(len(sub) / 2)) + 1))
        if len(sub) >= n_clusters * 2 and n_clusters > 1:
            km = MiniBatchKMeans(n_clusters=n_clusters, random_state=42, batch_size=256, n_init=3)
            labels = km.fit_predict(feats)
        else:
            labels = np.zeros(len(sub), dtype=np.int32)
        for p, cid in zip(sub, labels):
            p_copy = dict(p)
            p_copy["cluster_id"] = int(cid)
            out_items.append(p_copy)

    db.replace_patch_items(out_items)
    return len(out_items)


def ingest_corpus_into_db(
    db: AnnotatorDB,
    prelabeler: FourTeacherPrelabeler,
    corpus_roots: list[tuple[str, Path, float]],
) -> dict[str, int]:
    """
    Scans each `(source_name, root_path, sample_weight)` folder (matching `youtube_broad_corpus_v1`
    and `xiaomi15_real_videos_v1` layout), pre-labels all `6x5`/`6x8` board pairs, `upper_strips`,
    and `enemy_popups`, and builds Mode 2 feature clusters!
    """
    counts = {"boards": 0, "strips": 0, "popups": 0, "patches": 0}
    all_patches: list[dict[str, Any]] = []

    for source_name, root_dir, base_weight in corpus_roots:
        if not root_dir.is_dir():
            continue
        meta_files = sorted(root_dir.rglob("metadata.json"))
        for mf in meta_files:
            v_dir = mf.parent
            meta = json.loads(mf.read_text(encoding="utf-8"))
            vid_id = str(meta.get("video_id") or v_dir.name)
            dim = str(meta.get("dimension") or v_dir.parent.name)
            src_info = meta.get("source", {})
            title = str(meta.get("title") or src_info.get("title") or v_dir.name)
            prior = infer_prior_from_metadata(dim, title, meta.get("verified_race_hint"))

            # 1) 6x5 Board Pairs
            b_dir = v_dir / "boards"
            native_dir = v_dir / "boards_native"
            if b_dir.is_dir():
                for pa in sorted(b_dir.glob("*_a.webp")):
                    stem = pa.name[:-7]
                    pb = b_dir / f"{stem}_b.webp"
                    if not pb.is_file():
                        continue
                    p_nat = native_dir / f"{stem}_native.webp"
                    sid = f"{source_name}__{vid_id}__{stem}"
                    ima, imb = Image.open(pa).convert("RGB"), Image.open(pb).convert("RGB")
                    ann, tier, u_score, dis_idx, cands = prelabeler.prelabel_board_pair(ima, imb, 6, 5, prior)
                    tags = list(db._extract_tags_from_annotation("BOARD_PAIR", ann))
                    db.upsert_prelabeled_sample(
                        sample_id=sid,
                        kind="BOARD_PAIR",
                        video_id=vid_id,
                        source_dataset=source_name,
                        dimension=dim,
                        title=title,
                        cols=6,
                        rows=5,
                        media_a_path=str(pa.resolve()),
                        media_b_path=str(pb.resolve()),
                        extra_media_path=str(p_nat.resolve()) if p_nat.is_file() else "",
                        triage_tier=tier,
                        uncertainty_score=u_score,
                        mechanic_tags=tags,
                        annotation=ann,
                        disagreement_indices=dis_idx,
                        sample_weight=base_weight,
                    )
                    for c in cands:
                        all_patches.append({
                            **c,
                            "patch_id": f"{sid}__c{c['cell_idx']:02d}_{c['target_group']}",
                            "sample_id": sid,
                        })
                    counts["boards"] += 1

            # 2) 6x8 Expanded Weijian Board Pairs
            b68_dir = v_dir / "boards_6x8"
            if b68_dir.is_dir():
                for pa in sorted(b68_dir.glob("*_6x8_a.webp")):
                    stem68 = pa.name[:-7]
                    pb = b68_dir / f"{stem68}_b.webp"
                    if not pb.is_file():
                        continue
                    sid = f"{source_name}__{vid_id}__{stem68}"
                    ima, imb = Image.open(pa).convert("RGB"), Image.open(pb).convert("RGB")
                    ann, tier, u_score, dis_idx, _ = prelabeler.prelabel_board_pair(ima, imb, 6, 8, prior)
                    tags = list(db._extract_tags_from_annotation("BOARD_PAIR", ann))
                    db.upsert_prelabeled_sample(
                        sample_id=sid,
                        kind="BOARD_PAIR",
                        video_id=vid_id,
                        source_dataset=source_name,
                        dimension=dim,
                        title=title,
                        cols=6,
                        rows=8,
                        media_a_path=str(pa.resolve()),
                        media_b_path=str(pb.resolve()),
                        triage_tier=tier,
                        uncertainty_score=u_score,
                        mechanic_tags=tags,
                        annotation=ann,
                        disagreement_indices=dis_idx,
                        sample_weight=base_weight * 1.25,
                    )
                    counts["boards"] += 1

            # 3) Upper Enemy Icon Strips
            s_dir = v_dir / "upper_strips"
            if s_dir.is_dir():
                for ps in sorted(s_dir.glob("*_strip.webp")):
                    stem_s = ps.name[:-11]
                    p_snat = s_dir / f"{stem_s}_strip_native.webp"
                    sid = f"{source_name}__{vid_id}__strip_{stem_s}"
                    ims = Image.open(ps).convert("RGB")
                    ann_s, tier_s, u_s = prelabeler.prelabel_upper_strip(ims)
                    tags_s = list(db._extract_tags_from_annotation("UPPER_STRIP", ann_s))
                    db.upsert_prelabeled_sample(
                        sample_id=sid,
                        kind="UPPER_STRIP",
                        video_id=vid_id,
                        source_dataset=source_name,
                        dimension=dim,
                        title=title,
                        cols=1,
                        rows=1,
                        media_a_path=str(ps.resolve()),
                        extra_media_path=str(p_snat.resolve()) if p_snat.is_file() else "",
                        triage_tier=tier_s,
                        uncertainty_score=u_s,
                        mechanic_tags=tags_s,
                        annotation=ann_s,
                        sample_weight=base_weight,
                    )
                    counts["strips"] += 1

            # 4) Dark Enemy Popups
            p_dir = v_dir / "enemy_popups"
            if p_dir.is_dir():
                for pp in sorted(p_dir.glob("*.webp")):
                    sid = f"{source_name}__{vid_id}__popup_{pp.stem}"
                    imp = Image.open(pp).convert("RGB")
                    ann_p, tier_p, u_p = prelabeler.prelabel_popup(imp)
                    tags_p = list(db._extract_tags_from_annotation("ENEMY_POPUP", ann_p))
                    db.upsert_prelabeled_sample(
                        sample_id=sid,
                        kind="ENEMY_POPUP",
                        video_id=vid_id,
                        source_dataset=source_name,
                        dimension=dim,
                        title=title,
                        cols=1,
                        rows=1,
                        media_a_path=str(pp.resolve()),
                        triage_tier=tier_p,
                        uncertainty_score=u_p,
                        mechanic_tags=tags_p,
                        annotation=ann_p,
                        sample_weight=base_weight * 1.5,
                    )
                    counts["popups"] += 1

            db.commit()

    counts["patches"] = cluster_and_store_patches(db, all_patches)
    return counts


class V4OnnxPrelabeler:
    """
    Lightweight V4 3-Game ONNX Draft Pre-Labeler for Stage-1 -> Stage-2 crop handoff.
    Never marks samples as verified (`label_verified` remains `0` and `status` remains `'PENDING'`),
    only pre-populates editable Stage-2 drafts to accelerate human verification.
    """

    def __init__(self, repo_root: Path = REPO_ROOT) -> None:
        self.repo_root = Path(repo_root)
        models_dir = self.repo_root / "android" / "app" / "src" / "main" / "assets" / "models"
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 4
        opts.enable_mem_pattern = False

        def _load(name: str) -> ort.InferenceSession | None:
            p = models_dir / name
            return ort.InferenceSession(str(p), sess_options=opts, providers=["CPUExecutionProvider"]) if p.is_file() else None

        self.bm_v4 = _load("board_master_v4.onnx")
        self.ei_v4 = _load("enemy_icon_v4.onnx")
        self.pad0_v1 = _load("pad0_board_v1.onnx")
        self.padc_v1 = _load("pad_classic_board_v1.onnx")
        ei_meta_p = models_dir / "enemy_icon_meta.json"
        self.ei_meta = json.loads(ei_meta_p.read_text(encoding="utf-8")) if ei_meta_p.is_file() else {}
        self._popup_helper: FourTeacherPrelabeler | None = None

    def prelabel_v4_board(
        self,
        img_a: Image.Image,
        img_b: Image.Image,
        cols: int = 6,
        rows: int = 5,
        game: str = "tos",
        team_a: Image.Image | None = None,
        team_b: Image.Image | None = None,
    ) -> tuple[dict[str, Any], str, float, list[int]]:
        ann = make_default_board_annotation(cols=cols, rows=rows, is_valid_board=True)
        ann["game"] = game
        w_px, h_px = cols * 64, rows * 64
        ba = np.asarray(img_a.resize((w_px, h_px), Image.Resampling.BOX), dtype=np.float32) / 255.0
        bb = np.asarray(img_b.resize((w_px, h_px), Image.Resampling.BOX), dtype=np.float32) / 255.0
        dual = np.concatenate([np.transpose(ba, (2, 0, 1)), np.transpose(bb, (2, 0, 1))], axis=0)[None, ...]

        if game == "tos" and self.bm_v4 is not None:
            tb = np.zeros((1, 6, TEAM_BAR_H, TEAM_BAR_W), dtype=np.float32)
            if team_a is not None:
                ta_np = np.asarray(team_a.resize((TEAM_BAR_W, TEAM_BAR_H), Image.Resampling.BOX), dtype=np.float32) / 255.0
                tb_np = (
                    np.asarray(team_b.resize((TEAM_BAR_W, TEAM_BAR_H), Image.Resampling.BOX), dtype=np.float32) / 255.0
                    if team_b is not None
                    else ta_np
                )
                tb = np.concatenate([np.transpose(ta_np, (2, 0, 1)), np.transpose(tb_np, (2, 0, 1))], axis=0)[None, ...]
            in_names = [i.name for i in self.bm_v4.get_inputs()]
            feeds = {in_names[0]: dual}
            if "team_bar" in in_names:
                feeds["team_bar"] = tb
            outs = self.bm_v4.run(None, feeds)
            probs = outs[0][0]  # [R*C, 68]
            if len(outs) >= 2 and team_a is not None:
                buoy_p = outs[1][0]
                b_idx = int(np.argmax(buoy_p))
                if b_idx > 0 and float(buoy_p[b_idx]) >= 0.55:
                    ann["starting_buoy_col"] = b_idx
            if len(outs) >= 3 and team_a is not None:
                slot_p = outs[2][0]  # [6, 6] -> WATER, FIRE, WOOD, LIGHT, DARK, EMPTY
                slot_names = ["WATER", "FIRE", "WOOD", "LIGHT", "DARK", "EMPTY"]
                pred_slots: list[str] = []
                for si in range(min(6, slot_p.shape[0])):
                    ai = int(np.argmax(slot_p[si]))
                    pred_slots.append(slot_names[ai] if (0 <= ai < 6 and float(slot_p[si, ai]) >= 0.52) else "UNKNOWN")
                while len(pred_slots) < 6:
                    pred_slots.append("UNKNOWN")
                ann["team_slot_elements"] = pred_slots

            dis_idx: list[int] = []
            u_vals: list[float] = []
            for idx in range(cols * rows):
                c = vec_68_to_cell_dict(probs[idx])
                ann["cells"][idx] = c
                el_max = float(probs[idx, SLICE_ELEMENT[0] : SLICE_ELEMENT[1]].max())
                u_c = max(0.0, 1.0 - el_max)
                if c["hazards"] or c["overlays"] or c.get("corner_mark", "NONE") != "NONE":
                    u_c = max(u_c, 0.55)
                if el_max < 0.72 or float(probs[idx, SLICE_IS_RUNE[0]]) < 0.55:
                    dis_idx.append(idx)
                    u_c = max(u_c, 0.80)
                u_vals.append(u_c)
            u_sc = round(float(max(u_vals)) if u_vals else 0.5, 4)
            tier = "RED" if (dis_idx or u_sc >= 0.55) else "AMBER"
            return ann, tier, u_sc, dis_idx

        sess = self.padc_v1 if game == "pad_classic" else self.pad0_v1
        if game in ("pad0", "pad_classic") and sess is not None:
            probs = sess.run(None, {sess.get_inputs()[0].name: dual})[0][0]
            for idx in range(cols * rows):
                ann["cells"][idx] = vec_pad_to_cell_dict(probs[idx], game=game)
            return ann, "AMBER", 0.50, []

        return ann, "RED", 0.80, []

    def prelabel_v4_strip(self, strip_img: Image.Image) -> tuple[dict[str, Any], str, float]:
        boxes_out: list[dict[str, Any]] = []
        if self.ei_v4 is not None:
            im768 = strip_img.convert("RGB").resize((768, 448), Image.Resampling.BILINEAR)
            x = np.transpose(np.asarray(im768, dtype=np.float32) / 255.0, (2, 0, 1))[None, ...]
            outs = self.ei_v4.run(None, {self.ei_v4.get_inputs()[0].name: x})
            _, boxes, scores, cls_idx, attrs, bg_p, _, dv_p, do_p, du_p = [o[0] for o in outs]
            classes = self.ei_meta.get("classes", ENEMY_ICON_V4_CLASSES)
            th_map = self.ei_meta.get("class_thresholds", {})
            ops = self.ei_meta.get("digit_ops", ["NONE", ">=", "=", "<="])
            units = self.ei_meta.get("digit_units", ["NONE", "COM", "NUM", "STEP", "PCT", "CD_IGNORE"])
            for k in range(len(scores)):
                ci = int(cls_idx[k])
                if ci < 0 or ci >= len(classes):
                    continue
                cname = classes[ci]
                sc_v = float(scores[k])
                bg_v = float(bg_p[k])
                # Relaxed proposal threshold so candidate icons appear as editable draft boxes
                th = min(0.45, float(th_map.get(cname, 0.65)))
                if sc_v < th or bg_v >= 0.62:
                    continue
                x1, y1, x2, y2 = [max(0.0, min(1.0, float(v))) for v in boxes[k].tolist()]
                if (x2 - x1) < 0.015 or (y2 - y1) < 0.02:
                    continue
                elem_mask = [1 if float(attrs[k, b]) >= 0.50 else 0 for b in range(6)]
                is_strict = bool(float(attrs[k, 6]) >= 0.50) if attrs.shape[-1] > 6 else False
                is_ench = bool(float(attrs[k, 7]) >= 0.50) if attrs.shape[-1] > 7 else False
                vi, oi, ui = int(dv_p[k].argmax()), int(do_p[k].argmax()), int(du_p[k].argmax())
                has_dig = bool(0 <= vi <= 99 and float(dv_p[k, vi]) >= 0.50 and units[ui] not in ("NONE", "CD_IGNORE"))
                boxes_out.append({
                    "class_id": cname if cname in ENEMY_ICON_V4_CLASSES else "ICON_MIN_COMBO",
                    "is_hard_negative": False,
                    "is_ignore_region": False,
                    "bbox_norm": [round(x1, 4), round(y1, 4), round(x2, 4), round(y2, 4)],
                    "elem_mask": elem_mask,
                    "elem_uncertain": False,
                    "is_strict": is_strict,
                    "is_enchanted": is_ench,
                    "has_digit": has_dig,
                    "digit_uncertain": False,
                    "digit_op": ops[oi] if has_dig else "NONE",
                    "digit_value": vi if has_dig else None,
                    "digit_unit": units[ui] if has_dig else "NONE",
                    "pre_score": round(sc_v, 3),
                })
        boxes_out = boxes_out[:8]
        ann = {
            "schema_version": 4,
            "is_clean_negative": len(boxes_out) == 0,
            "is_exhaustive": True,
            "boxes": boxes_out,
        }
        return ann, ("RED" if boxes_out else "AMBER"), (0.75 if boxes_out else 0.45)

    def prelabel_popup(
        self,
        popup_img: Image.Image,
        box_norm: list[float] | None = None,
    ) -> tuple[dict[str, Any], str, float]:
        if self._popup_helper is None:
            self._popup_helper = FourTeacherPrelabeler(self.repo_root)
        return self._popup_helper.prelabel_popup(popup_img, box_norm=box_norm)


def enqueue_source_crop_into_db(
    db: AnnotatorDB,
    *,
    source_path: Path,
    game: str = "tos",
    video_id: str,
    origin: str = "phone_pull",
    title: str = "",
    sample_id: str = "",
    sample_weight: float = 2.0,
    target_pairs: int = 0,
) -> str:
    """
    Pre-Stage-0 (`SOURCE_CROP`) Registration:
      - Preserves the 100% UNCROPPED full raw canvas (never pre-chops 16:9 sidebars!).
      - For videos: rapidly grabs 2 representative uncropped full-canvas frames (~20% and ~55% of
        duration via ffmpeg `-ss`) so the user can align the outer game screen box ONCE per video.
      - For images: uses the full uncropped image directly.
      - Pre-fills an editable initial `viewport_box_norm` via `locate_clean_viewport` (defaulting to
        `[0, 0, 1, 1]` when undetected).
    """
    from ml.tools.clean_game_viewport import locate_clean_viewport
    import subprocess

    sp = Path(source_path).resolve()
    if not sp.is_file():
        return ""
    video_exts = {".mp4", ".mkv", ".webm", ".mov", ".avi"}
    is_vid = sp.suffix.lower() in video_exts
    media_type = "video" if is_vid else "image"

    prev_dir = db.db_path.parent / "source_crop_previews" / game / video_id
    prev_dir.mkdir(parents=True, exist_ok=True)
    duration_s = 0.0

    if is_vid:
        ffmpeg_bin = _resolve_ffmpeg_robust()
        try:
            proc = subprocess.run(
                [ffmpeg_bin, "-i", str(sp)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=15,
            )
            import re as _re
            m_dur = _re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", proc.stderr or "")
            if m_dur:
                duration_s = int(m_dur.group(1)) * 3600 + int(m_dur.group(2)) * 60 + float(m_dur.group(3))
        except Exception:
            duration_s = 0.0

        t1 = max(0.3, min(duration_s * 0.22, max(0.3, duration_s - 0.5))) if duration_s > 1.5 else 0.2
        t2 = max(t1 + 0.5, min(duration_s * 0.58, max(0.5, duration_s - 0.5))) if duration_s > 3.0 else t1
        pa = prev_dir / "preview_a.jpg"
        pb = prev_dir / "preview_b.jpg"

        def _grab_uncropped(ts_sec: float, out_jpg: Path) -> bool:
            try:
                subprocess.run(
                    [
                        ffmpeg_bin, "-y", "-ss", f"{ts_sec:.2f}", "-i", str(sp),
                        "-frames:v", "1", "-q:v", "2", str(out_jpg),
                    ],
                    capture_output=True,
                    timeout=20,
                )
                return out_jpg.is_file() and out_jpg.stat().st_size > 200
            except Exception:
                return False

        ok_a = _grab_uncropped(t1, pa)
        if not ok_a:
            ok_a = _grab_uncropped(0.0, pa)
        if not ok_a:
            return ""
        ok_b = _grab_uncropped(t2, pb)
        if not ok_b:
            pb = pa
    else:
        pa = sp
        pb = sp

    fa = np.asarray(Image.open(pa).convert("RGB"), dtype=np.uint8)
    h, w, _ = fa.shape
    vp = locate_clean_viewport(game, [fa])
    if vp is not None:
        vx0, vy0, vx1, vy1 = vp.viewport_box
        vp_norm = [
            round(vx0 / float(w), 5),
            round(vy0 / float(h), 5),
            round(vx1 / float(w), 5),
            round(vy1 / float(h), 5),
        ]
        cols, rows = int(vp.cols), int(vp.rows)
        tier, u_sc = "AMBER", 0.45
    else:
        vp_norm = [0.0, 0.0, 1.0, 1.0]
        cols, rows = 6, 5
        tier, u_sc = "RED", 0.85

    ann = make_default_source_crop_annotation(
        game=game,
        media_type=media_type,
        source_media_path=str(sp),
        origin=origin,
        viewport_box_norm=vp_norm,
        cols=cols,
        rows=rows,
        canvas_width=w,
        canvas_height=h,
        duration_s=duration_s,
        target_pairs=target_pairs,
    )
    sid = sample_id or f"crop__{game}__{video_id}"
    dim_str = f"{w}x{h}" + (f" · {duration_s:.0f}s" if is_vid and duration_s > 0 else " · 图")
    db.upsert_prelabeled_sample(
        sample_id=sid,
        kind="SOURCE_CROP",
        video_id=video_id,
        source_dataset=origin,
        dimension=dim_str,
        title=title or sp.name,
        cols=cols,
        rows=rows,
        media_a_path=str(pa.resolve()),
        media_b_path=str(pb.resolve()),
        extra_media_path=str(sp),
        triage_tier=tier,
        uncertainty_score=u_sc,
        mechanic_tags=[f"SOURCE_{media_type.upper()}", f"{cols}x{rows}"],
        annotation=ann,
        sample_weight=sample_weight,
        game=game,
        crop_verified=0,
        label_verified=0,
        force_pending=True,
    )
    return sid


def enqueue_raw_frame_pair_into_db(
    db: AnnotatorDB,
    *,
    raw_a_path: Path,
    raw_b_path: Path | None = None,
    game: str = "tos",
    video_id: str,
    source_dataset: str = "phone_pull",
    title: str = "",
    sample_id: str = "",
    ts_s: float = 0.0,
    sample_weight: float = 2.0,
    skip_autodora_overlays: bool = True,
    parent_raw_id: str = "",
) -> str:
    """
    Computes initial Stage-1 crop box proposals (`board_box_norm`, `team_bar_box_norm`,
    `enemy_hud_box_norm`, `popup_box_norm`), sharpness, and dual-frame stability diff on a raw
    frame pair, and upserts a `RAW_SCENE` (`status='PENDING', crop_verified=0, label_verified=0`)!
    Automatically skips AutoDora-marked frames (path lines, `起`/`终`, top-left orb-color dots,
    or floating tuning drawer on board) when `skip_autodora_overlays=True`.
    """
    from ml.tools.clean_game_viewport import compute_laplacian_sharpness, locate_clean_viewport
    from ml.tools.smart_video_sampler import frame_has_autodora_board_overlay

    pa = Path(raw_a_path).resolve()
    pb = Path(raw_b_path).resolve() if raw_b_path and Path(raw_b_path).is_file() else pa
    fa = np.asarray(Image.open(pa).convert("RGB"), dtype=np.uint8)
    fb = np.asarray(Image.open(pb).convert("RGB"), dtype=np.uint8)
    h, w, _ = fa.shape

    frame_diff = float(np.abs(fa.astype(np.float32) - fb.astype(np.float32)).mean() / 255.0)
    has_popup = bool(game == "tos" and _is_dark_modal_frame(fa))
    if skip_autodora_overlays and not has_popup:
        ad_a, _ = frame_has_autodora_board_overlay(fa, game)
        ad_b, _ = frame_has_autodora_board_overlay(fb, game) if not ad_a else (True, "autodora")
        if ad_a or ad_b:
            return ""
    vp = locate_clean_viewport(game, [fa])

    if vp is not None:
        bx0, by0, bx1, by1 = vp.board_box
        hx0, hy0, hx1, hy1 = vp.hud_box
        cols, rows = int(vp.cols), int(vp.rows)
        has_board = not has_popup
        has_hud = not has_popup
        sharp = float(compute_laplacian_sharpness(fa[by0:by1, bx0:bx1]))
        board_norm = [round(bx0 / w, 5), round(by0 / h, 5), round(bx1 / w, 5), round(by1 / h, 5)]
        hud_norm = [round(hx0 / w, 5), round(hy0 / h, 5), round(hx1 / w, 5), round(hy1 / h, 5)]
        is_clear = bool(frame_diff <= 0.085 and sharp >= 18.0)
    else:
        cols, rows = 6, 5
        aspect = h / float(max(1, w))
        by1_r = 0.935 if (game == "tos" and aspect >= 2.05) else 0.965
        by0_r = max(0.35, by1_r - (w * 5.0 / 6.0) / float(max(1, h)))
        board_norm = [0.0, round(by0_r, 5), 1.0, round(by1_r, 5)]
        hud_norm = [0.04, 0.08, 0.96, 0.42]
        sharp = float(compute_laplacian_sharpness(fa))
        has_board = False
        has_hud = False
        is_clear = has_popup

    ch_n = (board_norm[3] - board_norm[1]) / float(max(1, rows))
    team_norm = (
        [
            board_norm[0],
            round(max(0.0, board_norm[1] - 1.50 * ch_n), 5),
            board_norm[2],
            round(max(0.02, board_norm[1] - 0.38 * ch_n), 5),
        ]
        if game == "tos"
        else [0.0, 0.0, 0.0, 0.0]
    )

    ann = make_default_raw_scene_annotation(
        game=game,
        cols=cols,
        rows=rows,
        board_box_norm=board_norm,
        team_bar_box_norm=team_norm,
        enemy_hud_box_norm=hud_norm,
        popup_box_norm=[0.05, 0.14, 0.95, 0.78],
        has_popup=has_popup,
        sharpness=sharp,
        frame_diff=frame_diff,
    )
    ann["is_clear_and_stable"] = is_clear
    ann["has_board"] = has_board
    ann["has_enemy_hud"] = has_hud

    sid = sample_id or f"raw__{game}__{video_id}__{pa.stem}"
    u_score = 0.90 if (not is_clear or vp is None) else (0.55 if frame_diff > 0.03 else 0.35)
    tier = "RED" if u_score >= 0.55 else "AMBER"
    tags = list(db._extract_tags_from_annotation("RAW_SCENE", ann))
    db.upsert_prelabeled_sample(
        sample_id=sid,
        kind="RAW_SCENE",
        video_id=video_id,
        source_dataset=source_dataset,
        dimension=f"t={ts_s:.1f}s",
        title=title or pa.name,
        cols=cols,
        rows=rows,
        media_a_path=str(pa),
        media_b_path=str(pb),
        triage_tier=tier,
        uncertainty_score=u_score,
        mechanic_tags=tags,
        annotation=ann,
        sample_weight=sample_weight,
        game=game,
        crop_verified=0,
        label_verified=0,
        parent_raw_id=parent_raw_id,
        force_pending=True,
    )
    return sid


def ingest_raw_videos_or_staging_to_workbench(
    db: AnnotatorDB,
    paths: list[Path],
    game: str = "tos",
    origin: str = "phone_pull",
    target_pairs: int = 0,
    stage: str = "raw_scene",
) -> dict[str, int]:
    """
    Imports raw `.mp4` videos / screenshots (or folders thereof) into the Workbench:
      - `stage == "source_crop"`: registers each uncropped raw video / image into Pre-Stage-0
        `SOURCE_CROP` (`✂ 素材截取范围标定`) first so the user locks the exact outer game screen
        box ONCE per video before extracting frames into Stage-0 `RAW_SCENE`.
      - `stage == "raw_scene"` (legacy direct path): extracts `(raw_a, raw_b)` pairs via Smart Video
        Sampler into `<workspace>/raw_inbox/<game>/` and enqueues Stage-0 `RAW_SCENE` items directly.
    """
    from ml.tools.smart_video_sampler import smart_extract_video_pairs
    video_exts = {".mp4", ".mkv", ".webm", ".mov", ".avi"}
    image_exts = {".png", ".jpg", ".jpeg", ".webp"}
    files: list[Path] = []
    for p in paths:
        rp = Path(p)
        if rp.is_file():
            files.append(rp)
        elif rp.is_dir():
            for ext in (*video_exts, *image_exts):
                files.extend(sorted(rp.rglob(f"*{ext}")))

    raw_inbox = db.db_path.parent / "raw_inbox" / game
    raw_inbox.mkdir(parents=True, exist_ok=True)
    ffmpeg_bin: str | None = None
    enqueued_scenes = 0
    enqueued_source_crops = 0
    processed_files = 0

    for fp in files:
        if fp.parent.name in ("boards", "team_bars", "enemy_huds", "qa", "verified_crops", "raw_inbox", "source_crop_previews", "verified_viewports"):
            continue
        ext = fp.suffix.lower()
        vid_id = f"{game}_{fp.stem[-28:]}"

        if stage == "source_crop":
            sid_c = enqueue_source_crop_into_db(
                db,
                source_path=fp,
                game=game,
                video_id=vid_id,
                origin=origin,
                title=fp.name,
                target_pairs=int(target_pairs or 0),
            )
            if sid_c:
                enqueued_source_crops += 1
            processed_files += 1
            continue

        out_sub = raw_inbox / vid_id
        out_sub.mkdir(parents=True, exist_ok=True)

        if ext in video_exts:
            if ffmpeg_bin is None:
                ffmpeg_bin = _resolve_ffmpeg_robust()
            max_ovr = int(target_pairs) if (target_pairs and int(target_pairs) > 0) else None
            pairs, _ = smart_extract_video_pairs(
                video_path=fp,
                ffmpeg=ffmpeg_bin,
                game=game,
                origin=origin,
                max_pairs=max_ovr,
            )
            for idx, (ts, arr_a, arr_b) in enumerate(pairs):
                pa = out_sub / f"f_{idx:03d}_t{ts:.1f}s_a.jpg"
                pb = out_sub / f"f_{idx:03d}_t{ts:.1f}s_b.jpg"
                Image.fromarray(arr_a).save(pa, quality=92)
                Image.fromarray(arr_b).save(pb, quality=92)
                sid_v = enqueue_raw_frame_pair_into_db(
                    db,
                    raw_a_path=pa,
                    raw_b_path=pb,
                    game=game,
                    video_id=vid_id,
                    source_dataset=origin,
                    title=fp.name,
                    sample_id=f"raw__{game}__{vid_id}__f{idx:03d}",
                    ts_s=float(ts),
                )
                if sid_v:
                    enqueued_scenes += 1
            processed_files += 1
        elif ext in image_exts:
            sid_i = enqueue_raw_frame_pair_into_db(
                db,
                raw_a_path=fp,
                raw_b_path=fp,
                game=game,
                video_id=vid_id,
                source_dataset=origin,
                title=fp.name,
                sample_id=f"raw__{game}__{vid_id}__img",
                ts_s=0.0,
            )
            if sid_i:
                enqueued_scenes += 1
            processed_files += 1

    db.commit()
    return {
        "processed_files": processed_files,
        "enqueued_raw_scenes": enqueued_scenes,
        "enqueued_source_crops": enqueued_source_crops,
    }
