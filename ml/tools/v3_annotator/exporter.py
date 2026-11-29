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
from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw

from ml.tools.v3_annotator.db import AnnotatorDB
from ml.tools.v3_annotator.schema_v3 import cell_dict_to_47_vec_and_mask, preview_parse_popup_lines


def assign_video_split(video_id: str, val_ratio: float = 0.20) -> str:
    """Deterministic `video_id`-level hash split guaranteeing ZERO cross-split video leakage!"""
    h = int(hashlib.md5(video_id.encode("utf-8")).hexdigest()[:8], 16)
    return "val" if (h % 1000) < int(val_ratio * 1000) else "train"


def crop_cell_patch_64(board_img: Image.Image, cols: int, rows: int, cell_idx: int, mode: str = "FULL") -> Image.Image:
    """
    Slices a high-res `64x64` patch from native (or `384x320`) board image:
      - `TOP_RIGHT`: zooms into the top-right `[x: 0.35..1.0, y: 0.0..0.65]` quadrant when native res >= 600px!
      - `FULL`: full single cell resized cleanly to `64x64`.
    """
    w, h = board_img.size
    cw, ch = w / cols, h / rows
    r_i, c_i = divmod(cell_idx, cols)
    x0, y0 = c_i * cw, r_i * ch
    if mode == "TOP_RIGHT" and cw >= 96:
        sub = board_img.crop((int(x0 + cw * 0.32), int(max(0, y0 - ch * 0.04)), int(min(w, x0 + cw * 1.02)), int(y0 + ch * 0.66)))
        return sub.resize((64, 64), Image.Resampling.LANCZOS)
    cell = board_img.crop((int(x0), int(y0), int(x0 + cw), int(y0 + ch)))
    return cell.resize((64, 64), Image.Resampling.BILINEAR)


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
                        has_full_status = (
                            "BLESSED_SHIELD" in hazs
                            or "MUSIC_ORB" in hazs
                            or "TRAFFIC_LIGHT_MARKER" in ovls
                            or "BLACK_WHITE" in hazs
                            or "QUESTION" in hazs
                        )
                        mode = "FULL" if has_full_status else "TOP_RIGHT"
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
