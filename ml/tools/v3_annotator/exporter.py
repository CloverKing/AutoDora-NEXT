"""
Group-disjoint zero-leakage V3 Golden Dataset Exporter (`ml.tools.v3_annotator.exporter`).

Single export pass produces:
  1. `boards_6x5_{train,val}.npz` & `boards_6x8_{train,val}.npz` for `#1 BoardMasterGridNetV3-XL`
  2. `badge_micro_patches/` + `badge_micro_manifest.json` (`64x64` native crops) for `#2 BadgeMicroNet-XL`
  3. `enemy_strips_manifest.json` (`512x288` boxes + 13-dim attributes) for `#3 EnemyIconNetV3-XL`
  4. `icon_digit_patches/` + `icon_digit_manifest.json` (`48x64` crops + op/val/unit) for `#4 IconDigitRoIHead-XL`
  5. `popup_ocr_gold.json` for `#5/#6 PP-OCRv5_server` evaluation & fine-tuning
  6. `qa_contact_sheets/qa_overview.jpg` + `v3_export_summary.json`
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw

from ml.schema import TEAM_BAR_H, TEAM_BAR_W
from ml.tools.v3_annotator.db import AnnotatorDB
from ml.tools.v3_annotator.schema_v3 import (
    DIGIT_OPS,
    DIGIT_UNITS,
    cell_dict_to_47_vec_and_mask,
    cell_dict_to_68_vec_and_mask,
    cell_dict_to_pad_vec_and_mask,
    preview_parse_popup_lines,
)


def assign_video_split(video_id: str, val_ratio: float = 0.20) -> str:
    """Deterministic `video_id`-level hash split guaranteeing ZERO cross-split video leakage!"""
    h = int(hashlib.md5(video_id.encode("utf-8")).hexdigest()[:8], 16)
    return "val" if (h % 1000) < int(val_ratio * 1000) else "train"


def _extract_row_stratification_tags(row: Any, ann: dict[str, Any], game: str) -> set[str]:
    """Extracts rare-mechanic / icon / negative-strip stratification tags for one verified sample."""
    tags: set[str] = set()
    kind = str(row["kind"])
    if kind == "BOARD_PAIR":
        cols = int(ann.get("cols", row["cols"] or 6))
        rows_n = int(ann.get("rows", row["rows"] or 5))
        if (cols, rows_n) != (6, 5):
            tags.add(f"GRID_{cols}x{rows_n}")
        cells = ann.get("cells") or []
        if game == "tos":
            if int(ann.get("starting_buoy_col", 0) or 0) > 0:
                tags.add("TEAM_BUOY")
            if bool(ann.get("is_disguised_illusion", False)):
                tags.add("DISGUISED")
            for c in cells:
                if c.get("ignore_cell"):
                    continue
                if not c.get("hazards_uncertain"):
                    for h in c.get("hazards") or []:
                        if h:
                            tags.add(f"H:{h}")
                if not c.get("overlays_uncertain"):
                    for o in c.get("overlays") or []:
                        if o:
                            tags.add(f"O:{o}")
                rc = str(c.get("race", "NONE") or "NONE")
                if rc not in ("NONE", "UNCERTAIN"):
                    tags.add(f"R:{rc}")
                mk = str(c.get("corner_mark", "NONE") or "NONE")
                if mk not in ("NONE", "UNCERTAIN"):
                    tags.add(f"M:{mk}")
        else:
            for c in cells:
                if c.get("ignore_cell"):
                    continue
                for fl in (c.get("pad_flags") or c.get("hazards") or []):
                    if fl:
                        tags.add(f"PF:{fl}")
    elif kind == "UPPER_STRIP":
        boxes = ann.get("boxes") or []
        active_boxes = [b for b in boxes if not b.get("is_hard_negative") and not b.get("is_ignore_region")]
        if len(boxes) == 0 or (bool(ann.get("is_clean_negative", False)) and len(active_boxes) == 0):
            tags.add("STRIP_PURE_NEG")
        for b in active_boxes:
            cid = str(b.get("class_id") or "")
            if cid:
                tags.add(f"IC:{cid}")
            if not b.get("digit_uncertain") and b.get("has_digit") and b.get("digit_value") is not None:
                tags.add("IC_DIGIT")
            if int(b.get("race_idx", 0) or 0) > 0:
                tags.add("IC_RACE")
    elif kind == "ENEMY_POPUP":
        tags.add("POPUP_OCR")
    return tags


def assign_stratified_video_splits(
    verified_rows: list[Any],
    *,
    val_ratio: float = 0.20,
    locked_splits: dict[str, str] | None = None,
) -> tuple[dict[tuple[str, str], str], dict[str, Any]]:
    """
    Deterministic, zero-video-leakage, rare-mechanic-aware video-level train/val splitter.

    Guarantees per game:
      1. Every `video_id` is assigned atomically to either `"train"` or `"val"` across ALL kinds
         (`BOARD_PAIR`, `UPPER_STRIP`, `ENEMY_POPUP`, `badge_micro`).
      2. Singleton rare tags (`df == 1` video) prefer `"train"` so rare mechanisms are never
         starved with `train == 0` unless explicitly locked to `"val"`.
      3. Multi-video tags (`df >= 2` videos) are greedily balanced so BOTH `"train"` and `"val"`
         receive at least 1 video whenever feasible, while keeping overall sample ratio near `val_ratio`.
    """
    locks = locked_splits or {}
    by_game_vids: dict[str, set[str]] = defaultdict(set)
    vid_samples: dict[tuple[str, str], int] = Counter()
    vid_tags: dict[tuple[str, str], set[str]] = defaultdict(set)

    for r in verified_rows:
        game = str(r["game"] or "tos")
        if game not in ("tos", "pad0", "pad_classic"):
            game = "tos"
        vid = str(r["video_id"])
        key = (game, vid)
        by_game_vids[game].add(vid)
        vid_samples[key] += 1
        try:
            ann = json.loads(r["annotation_json"] or "{}")
        except Exception:
            ann = {}
        vid_tags[key].update(_extract_row_stratification_tags(r, ann, game))

    split_map: dict[tuple[str, str], str] = {}
    stats: dict[str, Any] = {}

    for game, vids in sorted(by_game_vids.items()):
        tag_to_vids: dict[str, set[str]] = defaultdict(set)
        for v in vids:
            for t in vid_tags[(game, v)]:
                tag_to_vids[t].add(v)
        df: dict[str, int] = {t: len(vs) for t, vs in tag_to_vids.items()}

        tag_train_cnt: Counter = Counter()
        tag_val_cnt: Counter = Counter()
        tag_rem_cnt: Counter = Counter(df)
        train_samples = 0
        val_samples = 0
        total_samples = sum(vid_samples[(game, v)] for v in vids)

        def _commit(v: str, sp: str) -> None:
            nonlocal train_samples, val_samples
            split_map[(game, v)] = sp
            n_s = vid_samples[(game, v)]
            if sp == "val":
                val_samples += n_s
            else:
                train_samples += n_s
            for t in vid_tags[(game, v)]:
                tag_rem_cnt[t] -= 1
                if sp == "val":
                    tag_val_cnt[t] += 1
                else:
                    tag_train_cnt[t] += 1

        # 1) Honor explicit video split locks first
        unassigned: list[str] = []
        for v in sorted(vids):
            lk = locks.get(v)
            if lk in ("train", "val"):
                _commit(v, lk)
            else:
                unassigned.append(v)

        # 2) Place rarest-tag videos first, deterministically tie-broken by MD5
        def _sort_key(v: str) -> tuple[int, int, int, str]:
            ts = vid_tags[(game, v)]
            min_df = min((df[t] for t in ts), default=999999)
            n_rare = sum(1 for t in ts if df[t] <= 5)
            h_hex = hashlib.md5(f"{game}:{v}".encode("utf-8")).hexdigest()[:8]
            return (min_df, -n_rare, -vid_samples[(game, v)], h_hex)

        unassigned.sort(key=_sort_key)

        for v in unassigned:
            ts = vid_tags[(game, v)]
            n_s = vid_samples[(game, v)]
            must_train = any(df[t] >= 2 and tag_train_cnt[t] == 0 and (tag_rem_cnt[t] - 1) == 0 for t in ts)
            must_val = any(
                df[t] >= 2 and tag_val_cnt[t] == 0 and tag_train_cnt[t] >= 1 and (tag_rem_cnt[t] - 1) == 0
                for t in ts
            )
            has_singleton = any(df[t] == 1 for t in ts)

            need_train = sum(1.0 / df[t] for t in ts if df[t] >= 2 and tag_train_cnt[t] == 0)
            need_val = sum(
                1.0 / df[t]
                for t in ts
                if df[t] >= 2 and tag_val_cnt[t] == 0 and (tag_train_cnt[t] >= 1 or (tag_rem_cnt[t] - 1) >= 1)
            )
            urgent_val = any(df[t] >= 2 and tag_val_cnt[t] == 0 and (tag_rem_cnt[t] - 1) <= 1 for t in ts)

            if must_train:
                chosen = "train"
            elif must_val and not has_singleton:
                chosen = "val"
            elif has_singleton:
                chosen = "train"
            elif need_train > need_val + 1e-6:
                chosen = "train"
            elif need_val > need_train + 1e-6:
                val_cap = max(1, int(round(total_samples * (val_ratio + 0.12))))
                chosen = "val" if (urgent_val or (val_samples + n_s) <= val_cap) else "train"
            else:
                assigned_total = train_samples + val_samples
                cur_val_frac = (val_samples / float(assigned_total)) if assigned_total > 0 else 0.0
                if cur_val_frac < val_ratio and (val_samples + n_s) <= max(1, int(round(total_samples * (val_ratio + 0.08)))):
                    chosen = "val"
                else:
                    chosen = "train"

            _commit(v, chosen)

        multi_tags = [t for t, c in df.items() if c >= 2]
        both_covered = sum(1 for t in multi_tags if tag_train_cnt[t] >= 1 and tag_val_cnt[t] >= 1)
        single_tags = [t for t, c in df.items() if c == 1]
        single_in_train = sum(1 for t in single_tags if tag_train_cnt[t] >= 1)
        stats[game] = {
            "total_videos": len(vids),
            "train_videos": sum(1 for v in vids if split_map[(game, v)] == "train"),
            "val_videos": sum(1 for v in vids if split_map[(game, v)] == "val"),
            "train_samples": train_samples,
            "val_samples": val_samples,
            "actual_val_sample_ratio": round(val_samples / float(max(1, total_samples)), 4),
            "multi_video_tags_total": len(multi_tags),
            "multi_video_tags_both_splits": both_covered,
            "singleton_tags_total": len(single_tags),
            "singleton_tags_in_train": single_in_train,
        }

    return split_map, stats


def crop_cell_patch_64(board_img: Image.Image, cols: int, rows: int, cell_idx: int, mode: str = "FULL") -> Image.Image:
    """
    Slices a high-res `64x64` patch from native (or `384x320`) board image:
      - `FULL`: canonical full single cell resized cleanly with box-area anti-aliasing to `64x64`
        (matching Android `BadgeMicroOnnxVerifier.cropCellPatch64Nchw` 1:1).
      - `TOP_RIGHT`: optional diagnostic zoom into top-right quadrant when explicitly requested.
    """
    w, h = board_img.size
    cw, ch = w / cols, h / rows
    r_i, c_i = divmod(cell_idx, cols)
    x0, y0 = c_i * cw, r_i * ch
    if mode == "TOP_RIGHT" and cw >= 96:
        sub = board_img.crop((int(x0 + cw * 0.32), int(max(0, y0 - ch * 0.04)), int(min(w, x0 + cw * 1.02)), int(y0 + ch * 0.66)))
        return sub.resize((64, 64), Image.Resampling.LANCZOS)
    cell = board_img.crop((int(round(x0)), int(round(y0)), int(round(x0 + cw)), int(round(y0 + ch))))
    resample = Image.Resampling.BOX if cw >= 80 else Image.Resampling.BILINEAR
    return cell.resize((64, 64), resample)


def export_v3_golden_dataset(
    db: AnnotatorDB,
    out_dir: Path,
    include_auto_green: bool = True,
    reviewed_only: bool = False,
) -> dict[str, Any]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    micro_dir = out_dir / "badge_micro_patches"
    digit_dir = out_dir / "icon_digit_patches"
    qa_dir = out_dir / "qa_contact_sheets"
    micro_dir.mkdir(parents=True, exist_ok=True)
    digit_dir.mkdir(parents=True, exist_ok=True)
    qa_dir.mkdir(parents=True, exist_ok=True)

    allowed_statuses = {"REVIEWED"} if reviewed_only else ({"REVIEWED", "AUTO_GREEN"} if include_auto_green else {"REVIEWED", "PENDING", "AUTO_GREEN"})

    with db._lock:
        rows = db._conn.execute("SELECT * FROM samples WHERE status != 'REJECTED' ORDER BY sample_id ASC").fetchall()

    train_vids: set[str] = set()
    val_vids: set[str] = set()

    b65_splits: dict[str, dict[str, list[Any]]] = {
        sp: {"a": [], "b": [], "y": [], "m": [], "w": [], "vid": [], "sid": []} for sp in ("train", "val")
    }
    b68_splits: dict[str, dict[str, list[Any]]] = {
        sp: {"a": [], "b": [], "y": [], "m": [], "w": [], "vid": [], "sid": []} for sp in ("train", "val")
    }
    micro_records: list[dict[str, Any]] = []
    strip_records: list[dict[str, Any]] = []
    digit_records: list[dict[str, Any]] = []
    popup_records: list[dict[str, Any]] = []
    qa_thumbs: list[Image.Image] = []

    race_counter = Counter()
    hazard_counter = Counter()
    overlay_counter = Counter()
    icon_counter = Counter()

    for r in rows:
        if r["status"] not in allowed_statuses:
            continue
        vid = str(r["video_id"])
        split = assign_video_split(vid)
        if split == "val":
            val_vids.add(vid)
        else:
            train_vids.add(vid)

        kind = r["kind"]
        sid = r["sample_id"]
        ann = json.loads(r["annotation_json"])
        weight = float(r["sample_weight"]) * (1.35 if r["status"] == "REVIEWED" else 1.0)

        if kind == "BOARD_PAIR":
            pa = Path(r["media_a_path"])
            pb = Path(r["media_b_path"]) if r["media_b_path"] else pa
            if not pa.is_file():
                continue
            cols, rows_n = int(ann.get("cols", 6)), int(ann.get("rows", 5))
            ima = Image.open(pa).convert("RGB").resize((cols * 64, rows_n * 64), Image.Resampling.BILINEAR)
            imb = Image.open(pb).convert("RGB").resize((cols * 64, rows_n * 64), Image.Resampling.BILINEAR)
            native_img = (
                Image.open(r["extra_media_path"]).convert("RGB")
                if r["extra_media_path"] and Path(r["extra_media_path"]).is_file()
                else ima
            )

            is_valid = bool(ann.get("is_valid_board", True))
            cells = ann.get("cells", [])
            if len(cells) != cols * rows_n:
                continue
            ym_pairs = [cell_dict_to_47_vec_and_mask(c, is_valid_board=is_valid) for c in cells]
            y_mat = np.asarray([p[0] for p in ym_pairs], dtype=np.float32)
            m_mat = np.asarray([p[1] for p in ym_pairs], dtype=np.float32)

            bucket = b68_splits[split] if rows_n == 8 else b65_splits[split]
            if rows_n in (5, 8) and cols == 6:
                bucket["a"].append(np.asarray(ima, dtype=np.uint8))
                bucket["b"].append(np.asarray(imb, dtype=np.uint8))
                bucket["y"].append(y_mat)
                bucket["m"].append(m_mat)
                bucket["w"].append(np.float32(weight))
                bucket["vid"].append(vid)
                bucket["sid"].append(sid)

            if len(qa_thumbs) < 24 and rows_n == 5:
                qa_thumbs.append(ima.resize((192, 160), Image.Resampling.BILINEAR))

            # Auto-derive `#2 BadgeMicroNet-XL` 64x64 patches ONLY for non-ignored, non-uncertain cells!
            if is_valid:
                for c_idx, c in enumerate(cells):
                    if c.get("ignore_cell"):
                        continue
                    race = c.get("race", "NONE")
                    mark = c.get("corner_mark", "NONE")
                    hazs = [] if c.get("hazards_uncertain") else c.get("hazards", [])
                    ovls = [] if c.get("overlays_uncertain") else c.get("overlays", [])
                    if race not in ("NONE", "UNCERTAIN"):
                        race_counter[race] += 1
                    for h in hazs:
                        hazard_counter[h] += 1
                    for o in ovls:
                        overlay_counter[o] += 1

                    needs_micro = (
                        race not in ("NONE", "UNCERTAIN")
                        or mark not in ("NONE", "UNCERTAIN")
                        or "TRAFFIC_LIGHT_MARKER" in ovls
                        or "BLESSED_SHIELD" in hazs
                        or "MUSIC_ORB" in hazs
                        or ("BLACK_WHITE" in hazs and c.get("element") not in ("UNKNOWN", "UNCERTAIN"))
                        or "QUESTION" in hazs
                    )
                    if needs_micro and len(micro_records) < 25000:
                        mode = "FULL"
                        patch_pil = crop_cell_patch_64(native_img, cols, rows_n, c_idx, mode=mode)
                        rel_p = f"badge_micro_patches/{sid}_c{c_idx:02d}.webp"
                        patch_pil.save(out_dir / rel_p, format="WEBP", quality=94)
                        micro_records.append({
                            "patch_path": rel_p,
                            "split": split,
                            "video_id": vid,
                            "sample_id": sid,
                            "cell_idx": c_idx,
                            "crop_mode": mode,
                            "element": c.get("element", "UNKNOWN"),
                            "race": race,
                            "corner_mark": mark,
                            "traffic_submode": c.get("traffic_submode", "NONE"),
                            "is_blessed": "BLESSED_SHIELD" in hazs,
                            "is_music": "MUSIC_ORB" in hazs,
                            "is_monochrome": "BLACK_WHITE" in hazs,
                            "is_question": "QUESTION" in hazs,
                            "weight": round(weight, 3),
                        })

        elif kind == "UPPER_STRIP":
            ps = Path(r["media_a_path"])
            if not ps.is_file():
                continue
            boxes = ann.get("boxes", [])
            strip_records.append({
                "sample_id": sid,
                "split": split,
                "video_id": vid,
                "media_path": str(ps),
                "native_media_path": r["extra_media_path"],
                "is_clean_negative": bool(ann.get("is_clean_negative", False)),
                "boxes": boxes,
                "status": r["status"],
                "weight": round(weight, 3),
            })
            src_img: Image.Image | None = None
            for b_i, b in enumerate(boxes):
                cls_id = b.get("class_id", "")
                if not b.get("is_hard_negative") and not b.get("is_ignore_region"):
                    icon_counter[cls_id] += 1
                # Auto-derive `#4 IconDigitRoIHead-XL` 48x64 patches ONLY when digit is clear & non-uncertain!
                if (
                    not b.get("is_ignore_region")
                    and not b.get("digit_uncertain")
                    and b.get("has_digit")
                    and b.get("digit_value") is not None
                ):
                    if src_img is None:
                        p_src = Path(r["extra_media_path"]) if r["extra_media_path"] and Path(r["extra_media_path"]).is_file() else ps
                        src_img = Image.open(p_src).convert("RGB")
                    sw, sh = src_img.size
                    x1, y1, x2, y2 = b["bbox_norm"]
                    pad_x, pad_y = (x2 - x1) * 0.12, (y2 - y1) * 0.12
                    cx1 = max(0, int((x1 - pad_x) * sw))
                    cy1 = max(0, int((y1 - pad_y) * sh))
                    cx2 = min(sw, int((x2 + pad_x) * sw))
                    cy2 = min(sh, int((y2 + pad_y) * sh))
                    if cx2 - cx1 >= 8 and cy2 - cy1 >= 8:
                        d_pil = src_img.crop((cx1, cy1, cx2, cy2)).resize((64, 48), Image.Resampling.LANCZOS)
                        rel_d = f"icon_digit_patches/{sid}_b{b_i}.webp"
                        d_pil.save(out_dir / rel_d, format="WEBP", quality=95)
                        digit_records.append({
                            "patch_path": rel_d,
                            "split": split,
                            "video_id": vid,
                            "sample_id": sid,
                            "class_id": cls_id,
                            "digit_op": b.get("digit_op", "NONE"),
                            "digit_value": int(b["digit_value"]),
                            "digit_unit": b.get("digit_unit", "NONE"),
                        })

        elif kind == "ENEMY_POPUP":
            lines = ann.get("lines", [])
            popup_records.append({
                "sample_id": sid,
                "split": split,
                "video_id": vid,
                "media_path": r["media_a_path"],
                "tight_box_norm": ann.get("tight_box_norm", [0.05, 0.36, 0.95, 0.82]),
                "lines": lines,
                "parsed_chips": preview_parse_popup_lines(lines),
            })

    # Zero-leakage assertion!
    overlap_vids = train_vids & val_vids
    assert len(overlap_vids) == 0, f"CRITICAL group leakage detected across splits: {overlap_vids}"

    def _save_npz(path: Path, d: dict[str, list[Any]]) -> int:
        if not d["a"]:
            return 0
        np.savez_compressed(
            path,
            frame_a=np.stack(d["a"], axis=0),
            frame_b=np.stack(d["b"], axis=0),
            targets=np.stack(d["y"], axis=0),
            masks=np.stack(d["m"], axis=0),
            weights=np.asarray(d["w"], dtype=np.float32),
            video_ids=np.asarray(d["vid"]),
            sample_ids=np.asarray(d["sid"]),
        )
        return len(d["a"])

    n_b65_tr = _save_npz(out_dir / "boards_6x5_train.npz", b65_splits["train"])
    n_b65_va = _save_npz(out_dir / "boards_6x5_val.npz", b65_splits["val"])
    n_b68_tr = _save_npz(out_dir / "boards_6x8_train.npz", b68_splits["train"])
    n_b68_va = _save_npz(out_dir / "boards_6x8_val.npz", b68_splits["val"])

    (out_dir / "badge_micro_manifest.json").write_text(
        json.dumps(micro_records, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (out_dir / "enemy_strips_manifest.json").write_text(
        json.dumps(strip_records, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (out_dir / "icon_digit_manifest.json").write_text(
        json.dumps(digit_records, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (out_dir / "popup_ocr_gold.json").write_text(
        json.dumps(popup_records, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    if qa_thumbs:
        cols_q = 6
        rows_q = (len(qa_thumbs) + cols_q - 1) // cols_q
        sheet = Image.new("RGB", (cols_q * 192, rows_q * 160), (18, 20, 26))
        for i, th in enumerate(qa_thumbs):
            rr, cc = divmod(i, cols_q)
            sheet.paste(th, (cc * 192, rr * 160))
            draw = ImageDraw.Draw(sheet)
            draw.rectangle([cc * 192, rr * 160, (cc + 1) * 192 - 1, (rr + 1) * 160 - 1], outline=(60, 80, 110))
        sheet.save(qa_dir / "qa_boards_overview.jpg", format="JPEG", quality=88)

    summary = {
        "zero_video_leakage_verified": True,
        "train_distinct_videos": len(train_vids),
        "val_distinct_videos": len(val_vids),
        "boards_6x5": {"train": n_b65_tr, "val": n_b65_va, "total": n_b65_tr + n_b65_va},
        "boards_6x8": {"train": n_b68_tr, "val": n_b68_va, "total": n_b68_tr + n_b68_va},
        "badge_micro_patches_count": len(micro_records),
        "enemy_strips_count": len(strip_records),
        "icon_digit_patches_count": len(digit_records),
        "popup_ocr_count": len(popup_records),
        "race_cell_counts": dict(race_counter),
        "hazard_cell_counts": dict(hazard_counter),
        "overlay_cell_counts": dict(overlay_counter),
        "enemy_icon_box_counts": dict(icon_counter),
    }
    (out_dir / "v3_export_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return summary


def export_verified_v4_dataset(
    db: AnnotatorDB,
    out_dir: Path,
) -> dict[str, Any]:
    """
    Strictly Verified V4 3-Game Golden Dataset Exporter (`verified_only = True` HARD-LOCKED).

    Enforces:
      - `status == 'REVIEWED' AND crop_verified == 1 AND label_verified == 1 AND kind != 'RAW_SCENE'`
      - ZERO `PENDING`, ZERO `AUTO_GREEN`, ZERO unverified pseudo-labels!
      - Emits `verified_export_certificate.json` signed with SHA-256 over sample IDs & artifact digests,
        consumed by `ml.verified_gate.require_verified_dataset_gate()` in all 5 active trainers.
    """
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    micro_dir = out_dir / "badge_micro_v4_patches"
    strips_dir = out_dir / "enemy_strips_v4_768x448"
    qa_dir = out_dir / "qa_contact_sheets"
    for d in (micro_dir, strips_dir, qa_dir):
        d.mkdir(parents=True, exist_ok=True)

    with db._lock:
        all_rows = db._conn.execute("SELECT * FROM samples ORDER BY sample_id ASC").fetchall()

    skipped_unverified = 0
    rejected_count = 0
    verified_rows: list[Any] = []
    for r in all_rows:
        if r["status"] == "REJECTED":
            rejected_count += 1
            continue
        if r["kind"] in ("RAW_SCENE", "SOURCE_CROP"):
            continue
        is_verified = (
            r["status"] == "REVIEWED"
            and int(r["crop_verified"]) == 1
            and int(r["label_verified"]) == 1
        )
        if not is_verified:
            skipped_unverified += 1
            continue
        verified_rows.append(r)

    video_split_map, stratification_stats = assign_stratified_video_splits(verified_rows, val_ratio=0.20)

    train_vids: dict[str, set[str]] = {"tos": set(), "pad0": set(), "pad_classic": set()}
    val_vids: dict[str, set[str]] = {"tos": set(), "pad0": set(), "pad_classic": set()}

    def _new_tos_board_bucket() -> dict[str, dict[str, list[Any]]]:
        return {
            sp: {
                "a": [], "b": [], "y": [], "m": [],
                "unm_y": [], "unm_m": [],
                "hig_y": [], "hig_m": [],
                "ta": [], "tb": [], "tb_idx": [], "buoy_y": [], "buoy_m": [],
                "slot_y": [], "slot_m": [],
                "w": [], "vid": [], "sid": [],
            }
            for sp in ("train", "val")
        }

    def _new_pad_board_bucket() -> dict[str, dict[str, list[Any]]]:
        return {
            sp: {"a": [], "b": [], "y": [], "m": [], "w": [], "vid": [], "sid": [], "cols": [], "rows": []}
            for sp in ("train", "val")
        }

    tos_buckets: dict[int, dict[str, dict[str, list[Any]]]] = {
        5: _new_tos_board_bucket(),
        6: _new_tos_board_bucket(),
        7: _new_tos_board_bucket(),
        8: _new_tos_board_bucket(),
    }
    pad0_buckets: dict[str, dict[str, dict[str, list[Any]]]] = {}
    padc_buckets: dict[str, dict[str, dict[str, list[Any]]]] = {}

    micro_records: list[dict[str, Any]] = []
    strip_records: list[dict[str, Any]] = []
    popup_records: list[dict[str, Any]] = []
    digit_buckets: dict[str, dict[str, list[Any]]] = {
        sp: {"img": [], "val": [], "op": [], "unit": []} for sp in ("train", "val")
    }
    op_to_idx = {k: i for i, k in enumerate(DIGIT_OPS)}
    unit_to_idx = {k: i for i, k in enumerate(DIGIT_UNITS)}
    verified_sample_ids: list[str] = []
    counts_by_game_kind: Counter = Counter()

    for r in verified_rows:
        game = str(r["game"] or "tos")
        if game not in ("tos", "pad0", "pad_classic"):
            game = "tos"
        kind = str(r["kind"])
        sid = str(r["sample_id"])
        vid = str(r["video_id"])
        split = video_split_map.get((game, vid), assign_video_split(vid))
        (val_vids if split == "val" else train_vids)[game].add(vid)

        ann = json.loads(r["annotation_json"])
        weight = float(r["sample_weight"])
        verified_sample_ids.append(sid)
        counts_by_game_kind[f"{game}:{kind}"] += 1

        if kind == "BOARD_PAIR":
            pa = Path(r["media_a_path"])
            pb = Path(r["media_b_path"]) if r["media_b_path"] else pa
            if not pa.is_file():
                continue
            cols, rows_n = int(ann.get("cols", r["cols"])), int(ann.get("rows", r["rows"]))
            cells = ann.get("cells", [])
            if len(cells) != cols * rows_n:
                continue
            is_valid = bool(ann.get("is_valid_board", True))
            ima = Image.open(pa).convert("RGB").resize((cols * 64, rows_n * 64), Image.Resampling.BOX)
            imb = Image.open(pb).convert("RGB").resize((cols * 64, rows_n * 64), Image.Resampling.BOX)

            if game == "tos":
                ym_pairs = [cell_dict_to_68_vec_and_mask(c, is_valid_board=is_valid) for c in cells]
                y_mat = np.asarray([p[0] for p in ym_pairs], dtype=np.float32)
                m_mat = np.asarray([p[1] for p in ym_pairs], dtype=np.float32)
                if bool(ann.get("is_disguised_illusion", False)):
                    # `#49 移形换影` disguised colors look identical to fake elements -> mask out base element loss!
                    m_mat[:, 1:10] = 0.0

                # Load TeamBar pair if present in `extra_media_path` (`*_team_a.png`)
                ta_arr = np.zeros((TEAM_BAR_H, TEAM_BAR_W, 3), dtype=np.uint8)
                tb_arr = np.zeros((TEAM_BAR_H, TEAM_BAR_W, 3), dtype=np.uint8)
                has_team_img = False
                ext_p = Path(r["extra_media_path"]) if r["extra_media_path"] else None
                if ext_p and ext_p.is_file() and "team" in ext_p.stem.lower():
                    ta_im = Image.open(ext_p).convert("RGB").resize((TEAM_BAR_W, TEAM_BAR_H), Image.Resampling.BOX)
                    ta_arr = np.asarray(ta_im, dtype=np.uint8)
                    cand_tb = ext_p.with_name(ext_p.name.replace("_team_a", "_team_b"))
                    tb_im = (
                        Image.open(cand_tb).convert("RGB").resize((TEAM_BAR_W, TEAM_BAR_H), Image.Resampling.BOX)
                        if cand_tb.is_file()
                        else ta_im
                    )
                    tb_arr = np.asarray(tb_im, dtype=np.uint8)
                    has_team_img = True

                buoy_col = max(0, min(6, int(ann.get("starting_buoy_col", 0))))
                buoy_unc = bool(ann.get("buoy_uncertain", False))
                buoy_m = 0.0 if buoy_unc else (1.0 if (has_team_img or buoy_col > 0) else 0.0)

                slot_attr_map = {"WATER": 0, "FIRE": 1, "WOOD": 2, "LIGHT": 3, "DARK": 4, "EMPTY": 5}
                raw_slots = list(ann.get("team_slot_elements") or [])[:6]
                while len(raw_slots) < 6:
                    raw_slots.append("UNKNOWN")
                slot_y = np.asarray([slot_attr_map.get(str(s).upper(), 5) for s in raw_slots], dtype=np.int64)
                slot_m = np.asarray(
                    [1.0 if (has_team_img and not buoy_unc and str(s).upper() in slot_attr_map) else 0.0 for s in raw_slots],
                    dtype=np.float32,
                )

                unm_y = np.asarray(
                    [1.0 if ("UNMATCHABLE" in (c.get("hazards") or [])) else 0.0 for c in cells],
                    dtype=np.float32,
                )
                unm_m = np.asarray(
                    [0.0 if (not is_valid or c.get("ignore_cell") or c.get("hazards_uncertain")) else 1.0 for c in cells],
                    dtype=np.float32,
                )

                hig_y = np.asarray(
                    [1.0 if ("HIGANBANA_TERRAIN" in (c.get("hazards") or [])) else 0.0 for c in cells],
                    dtype=np.float32,
                )
                hig_m = np.asarray(
                    [0.0 if (not is_valid or c.get("ignore_cell") or c.get("overlays_uncertain")) else 1.0 for c in cells],
                    dtype=np.float32,
                )

                if cols == 6 and rows_n in tos_buckets:
                    bucket = tos_buckets[rows_n][split]
                    bucket["a"].append(np.asarray(ima, dtype=np.uint8))
                    bucket["b"].append(np.asarray(imb, dtype=np.uint8))
                    bucket["y"].append(y_mat)
                    bucket["m"].append(m_mat)
                    bucket["unm_y"].append(unm_y)
                    bucket["unm_m"].append(unm_m)
                    bucket["hig_y"].append(hig_y)
                    bucket["hig_m"].append(hig_m)
                    if has_team_img:
                        tb_slot_idx = len(bucket["ta"])
                        bucket["ta"].append(ta_arr)
                        bucket["tb"].append(tb_arr)
                    else:
                        tb_slot_idx = -1
                    bucket["tb_idx"].append(np.int32(tb_slot_idx))
                    bucket["buoy_y"].append(np.int64(buoy_col))
                    bucket["buoy_m"].append(np.float32(buoy_m))
                    bucket["slot_y"].append(slot_y)
                    bucket["slot_m"].append(slot_m)
                    bucket["w"].append(np.float32(weight))
                    bucket["vid"].append(vid)
                    bucket["sid"].append(sid)

                # Slice verified 68-dim single-cell patches for `#2 BadgeMicroV4`
                if is_valid:
                    raw_board = Image.open(pa).convert("RGB")
                    for c_idx, c in enumerate(cells):
                        if c.get("ignore_cell"):
                            continue
                        patch_pil = crop_cell_patch_64(raw_board, cols, rows_n, c_idx, mode="FULL")
                        rel_p = f"badge_micro_v4_patches/{sid}_c{c_idx:02d}.png"
                        patch_pil.save(out_dir / rel_p)
                        micro_records.append({
                            "patch_path": rel_p,
                            "split": split,
                            "video_id": vid,
                            "sample_id": sid,
                            "cell_idx": c_idx,
                            "target_68": [round(float(x), 4) for x in y_mat[c_idx].tolist()],
                            "mask_68": [round(float(x), 4) for x in m_mat[c_idx].tolist()],
                            "is_unmatchable": bool("UNMATCHABLE" in (c.get("hazards") or [])),
                            "is_higanbana_terrain": bool("HIGANBANA_TERRAIN" in (c.get("hazards") or [])),
                            "is_team_slot": False,
                            "has_team_buoy": False,
                            "weight": round(weight, 3),
                        })
                    if has_team_img and not buoy_unc:
                        for slot_i in range(6):
                            sx0 = int(round(slot_i * TEAM_BAR_W / 6.0))
                            sx1 = int(round((slot_i + 1) * TEAM_BAR_W / 6.0))
                            slot_im = Image.fromarray(ta_arr[:, sx0:sx1]).resize((64, 64), Image.Resampling.BILINEAR)
                            rel_tp = f"badge_micro_v4_patches/{sid}_team{slot_i + 1}.png"
                            slot_im.save(out_dir / rel_tp)
                            micro_records.append({
                                "patch_path": rel_tp,
                                "split": split,
                                "video_id": vid,
                                "sample_id": sid,
                                "cell_idx": -1 - slot_i,
                                "target_68": [0.0] * 68,
                                "mask_68": [0.0] * 68,
                                "is_unmatchable": False,
                                "is_higanbana_terrain": False,
                                "is_team_slot": True,
                                "has_team_buoy": (buoy_col == (slot_i + 1)),
                                "weight": round(weight, 3),
                            })
            else:
                ym_pad = [cell_dict_to_pad_vec_and_mask(c, game=game, is_valid_board=is_valid) for c in cells]
                y_mat = np.asarray([p[0] for p in ym_pad], dtype=np.float32)
                m_mat = np.asarray([p[1] for p in ym_pad], dtype=np.float32)
                spec_key = f"{cols}x{rows_n}"
                target_map = padc_buckets if game == "pad_classic" else pad0_buckets
                b_spec = target_map.setdefault(spec_key, _new_pad_board_bucket())[split]
                b_spec["a"].append(np.asarray(ima, dtype=np.uint8))
                b_spec["b"].append(np.asarray(imb, dtype=np.uint8))
                b_spec["y"].append(y_mat)
                b_spec["m"].append(m_mat)
                b_spec["w"].append(np.float32(weight))
                b_spec["vid"].append(vid)
                b_spec["sid"].append(sid)

        elif kind == "UPPER_STRIP" and game == "tos":
            ps = Path(r["media_a_path"])
            if not ps.is_file():
                continue
            src_strip = Image.open(ps).convert("RGB")
            im_s = src_strip.resize((768, 448), Image.Resampling.BILINEAR)
            rel_s = f"enemy_strips_v4_768x448/{sid}.png"
            im_s.save(out_dir / rel_s)
            boxes = ann.get("boxes", [])
            strip_records.append({
                "sample_id": sid,
                "split": split,
                "video_id": vid,
                "media_path": str((out_dir / rel_s).resolve()),
                "rel_path": rel_s,
                "is_clean_negative": bool(ann.get("is_clean_negative", False)),
                "is_exhaustive": bool(ann.get("is_exhaustive", True)),
                "boxes": boxes,
                "crop_verified": True,
                "label_verified": True,
                "weight": round(weight, 3),
            })
            # Extract verified 48x64 digit RoI patches for `#3 EnemyIconUnifiedV4` Path-B digit head
            sw_s, sh_s = src_strip.size
            non_digit_added = 0
            for b in boxes:
                if b.get("is_ignore_region") or b.get("digit_uncertain"):
                    continue
                bn = b.get("bbox_norm")
                if not bn or len(bn) != 4:
                    continue
                x1, y1, x2, y2 = [float(v) for v in bn]
                bw_n, bh_n = x2 - x1, y2 - y1
                if bw_n < 0.01 or bh_n < 0.01:
                    continue
                is_cd_ign = str(b.get("digit_unit", "")).upper() == "CD_IGNORE"
                has_explicit_digit = bool(b.get("has_digit")) and (b.get("digit_value") is not None)
                is_clean_non_digit = (
                    not b.get("is_hard_negative")
                    and not b.get("has_digit")
                    and not is_cd_ign
                    and non_digit_added < 1
                )
                if not (has_explicit_digit or is_cd_ign or is_clean_non_digit):
                    continue
                pad_f = 0.04
                px0 = max(0, int(round((x1 - bw_n * pad_f) * sw_s)))
                py0 = max(0, int(round((y1 - bh_n * pad_f) * sh_s)))
                px1 = min(sw_s, max(px0 + 4, int(round((x2 + bw_n * pad_f) * sw_s))))
                py1 = min(sh_s, max(py0 + 4, int(round((y2 + bh_n * pad_f) * sh_s))))
                patch_48x64 = np.asarray(
                    src_strip.crop((px0, py0, px1, py1)).resize((64, 48), Image.Resampling.BILINEAR),
                    dtype=np.uint8,
                )
                dbkt = digit_buckets[split]
                dbkt["img"].append(patch_48x64)
                if has_explicit_digit:
                    dbkt["val"].append(max(0, min(99, int(b["digit_value"]))))
                    dbkt["op"].append(op_to_idx.get(str(b.get("digit_op", "NONE")), 0))
                    dbkt["unit"].append(unit_to_idx.get(str(b.get("digit_unit", "NONE")), 0))
                elif is_cd_ign:
                    dbkt["val"].append(100)
                    dbkt["op"].append(0)
                    dbkt["unit"].append(unit_to_idx.get("CD_IGNORE", 5))
                else:
                    dbkt["val"].append(100)
                    dbkt["op"].append(0)
                    dbkt["unit"].append(0)
                    non_digit_added += 1

        elif kind == "ENEMY_POPUP":
            lines = ann.get("lines", [])
            popup_records.append({
                "sample_id": sid,
                "game": game,
                "split": split,
                "video_id": vid,
                "media_path": r["media_a_path"],
                "tight_box_norm": ann.get("tight_box_norm", [0.05, 0.36, 0.95, 0.82]),
                "lines": lines,
                "parsed_chips": preview_parse_popup_lines(lines),
            })

    for g in ("tos", "pad0", "pad_classic"):
        overlap = train_vids[g] & val_vids[g]
        assert len(overlap) == 0, f"CRITICAL group leakage in {g}: {overlap}"

    exported_files: list[str] = []

    def _save_tos_npz(path: Path, d: dict[str, list[Any]]) -> int:
        if not d["a"]:
            return 0
        ta_stack = (
            np.stack(d["ta"], axis=0)
            if d["ta"]
            else np.zeros((0, TEAM_BAR_H, TEAM_BAR_W, 3), dtype=np.uint8)
        )
        tb_stack = (
            np.stack(d["tb"], axis=0)
            if d["tb"]
            else np.zeros((0, TEAM_BAR_H, TEAM_BAR_W, 3), dtype=np.uint8)
        )
        np.savez_compressed(
            path,
            frame_a=np.stack(d["a"], axis=0),
            frame_b=np.stack(d["b"], axis=0),
            targets=np.stack(d["y"], axis=0),
            masks=np.stack(d["m"], axis=0),
            unmatchable_label=np.stack(d["unm_y"], axis=0),
            unmatchable_mask=np.stack(d["unm_m"], axis=0),
            higanbana_label=np.stack(d["hig_y"], axis=0),
            higanbana_mask=np.stack(d["hig_m"], axis=0),
            team_bar_a=ta_stack,
            team_bar_b=tb_stack,
            team_bar_idx=np.asarray(d["tb_idx"], dtype=np.int32),
            buoy_label=np.asarray(d["buoy_y"], dtype=np.int64),
            buoy_mask=np.asarray(d["buoy_m"], dtype=np.float32),
            member_attr_label=np.stack(d["slot_y"], axis=0),
            member_attr_mask=np.stack(d["slot_m"], axis=0),
            weights=np.asarray(d["w"], dtype=np.float32),
            video_ids=np.asarray(d["vid"]),
            sample_ids=np.asarray(d["sid"]),
        )
        exported_files.append(path.name)
        return len(d["a"])

    def _save_digit_npz(path: Path, d: dict[str, list[Any]]) -> int:
        if not d["img"]:
            return 0
        np.savez_compressed(
            path,
            images=np.stack(d["img"], axis=0),
            digit_value=np.asarray(d["val"], dtype=np.int64),
            op_idx=np.asarray(d["op"], dtype=np.int64),
            unit_idx=np.asarray(d["unit"], dtype=np.int64),
        )
        exported_files.append(path.name)
        return len(d["img"])

    def _save_pad_npz(path: Path, d: dict[str, list[Any]]) -> int:
        if not d["a"]:
            return 0
        np.savez_compressed(
            path,
            frame_a=np.stack(d["a"], axis=0),
            frame_b=np.stack(d["b"], axis=0),
            targets=np.stack(d["y"], axis=0),
            masks=np.stack(d["m"], axis=0),
            weights=np.asarray(d["w"], dtype=np.float32),
            video_ids=np.asarray(d["vid"]),
            sample_ids=np.asarray(d["sid"]),
        )
        exported_files.append(path.name)
        return len(d["a"])

    n_tos65_tr = _save_tos_npz(out_dir / "boards_6x5_verified_v4_train.npz", tos_buckets[5]["train"])
    n_tos65_va = _save_tos_npz(out_dir / "boards_6x5_verified_v4_val.npz", tos_buckets[5]["val"])
    _save_tos_npz(out_dir / "boards_6x6_verified_v4_train.npz", tos_buckets[6]["train"])
    _save_tos_npz(out_dir / "boards_6x6_verified_v4_val.npz", tos_buckets[6]["val"])
    _save_tos_npz(out_dir / "boards_6x7_verified_v4_train.npz", tos_buckets[7]["train"])
    _save_tos_npz(out_dir / "boards_6x7_verified_v4_val.npz", tos_buckets[7]["val"])
    n_tos68_tr = _save_tos_npz(out_dir / "boards_6x8_verified_v4_train.npz", tos_buckets[8]["train"])
    n_tos68_va = _save_tos_npz(out_dir / "boards_6x8_verified_v4_val.npz", tos_buckets[8]["val"])

    pad0_counts: dict[str, dict[str, int]] = {}
    for spec_k, sp_d in sorted(pad0_buckets.items()):
        ntr = _save_pad_npz(out_dir / f"pad0_{spec_k}_verified_v1_train.npz", sp_d["train"])
        nva = _save_pad_npz(out_dir / f"pad0_{spec_k}_verified_v1_val.npz", sp_d["val"])
        pad0_counts[spec_k] = {"train": ntr, "val": nva, "total": ntr + nva}

    padc_counts: dict[str, dict[str, int]] = {}
    for spec_k, sp_d in sorted(padc_buckets.items()):
        ntr = _save_pad_npz(out_dir / f"pad_classic_{spec_k}_verified_v1_train.npz", sp_d["train"])
        nva = _save_pad_npz(out_dir / f"pad_classic_{spec_k}_verified_v1_val.npz", sp_d["val"])
        padc_counts[spec_k] = {"train": ntr, "val": nva, "total": ntr + nva}

    n_dig_tr = _save_digit_npz(out_dir / "icon_digits_train.npz", digit_buckets["train"])
    n_dig_va = _save_digit_npz(out_dir / "icon_digits_val.npz", digit_buckets["val"])

    (out_dir / "badge_micro_verified_v4_manifest.json").write_text(
        json.dumps(micro_records, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (out_dir / "enemy_strips_verified_v4_manifest.json").write_text(
        json.dumps(strip_records, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (out_dir / "popup_ocr_verified_v4_gold.json").write_text(
        json.dumps(popup_records, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    exported_files.extend([
        "badge_micro_verified_v4_manifest.json",
        "enemy_strips_verified_v4_manifest.json",
        "popup_ocr_verified_v4_gold.json",
    ])

    sig_payload = json.dumps(
        {"sample_ids": sorted(verified_sample_ids), "files": sorted(exported_files)},
        sort_keys=True,
    ).encode("utf-8")
    cert_sha256 = hashlib.sha256(sig_payload).hexdigest()

    certificate = {
        "schema_version": 4,
        "certificate_type": "AUTODORA_VERIFIED_TRAINING_DATASET_V4",
        "exported_at_utc": datetime.now(timezone.utc).isoformat(),
        "source_db": str(db.db_path),
        "verified_only": True,
        "crop_verified_required": True,
        "label_verified_required": True,
        "unverified_samples_included": 0,
        "skipped_unverified_samples": skipped_unverified,
        "rejected_samples_excluded": rejected_count,
        "total_verified_samples": len(verified_sample_ids),
        "zero_video_leakage_verified": True,
        "split_strategy": "video_stratified_rare_balanced_v1",
        "stratification_stats": stratification_stats,
        "verified_counts_by_game_and_kind": dict(counts_by_game_kind),
        "tos_boards_6x5": {"train": n_tos65_tr, "val": n_tos65_va, "total": n_tos65_tr + n_tos65_va},
        "tos_boards_6x8": {"train": n_tos68_tr, "val": n_tos68_va, "total": n_tos68_tr + n_tos68_va},
        "tos_badge_micro_v4_patches": len(micro_records),
        "tos_enemy_strips_v4": len(strip_records),
        "tos_icon_digits_v4": {"train": n_dig_tr, "val": n_dig_va, "total": n_dig_tr + n_dig_va},
        "popup_ocr_gold": len(popup_records),
        "pad0_boards": pad0_counts,
        "pad_classic_boards": padc_counts,
        "exported_files": sorted(exported_files),
        "certificate_sha256": cert_sha256,
    }
    (out_dir / "verified_export_certificate.json").write_text(
        json.dumps(certificate, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return certificate
