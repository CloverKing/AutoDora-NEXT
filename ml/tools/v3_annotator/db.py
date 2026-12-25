"""
Transactional SQLite WAL state store for `ml.tools.v3_annotator`.

Supports:
  - Millisecond persistence of `BOARD_PAIR`, `UPPER_STRIP`, and `ENEMY_POPUP` annotations
  - Multi-step `Undo / Redo` history stack per sample AND global batch operations
  - Mode 2 `patch_items` cosine/HSV cluster queries & 1-click batch label writeback to parent boards
  - Same-video team race propagation (`propagate_video_race`)
"""

from __future__ import annotations

import copy
import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

from PIL import Image

from ml.tools.v3_annotator.schema_v3 import (
    lint_and_normalize_board,
    lint_and_normalize_raw_scene,
    lint_and_normalize_source_crop,
    lint_and_normalize_strip,
    make_default_board_annotation,
    preview_parse_popup_lines,
)


class AnnotatorDB:
    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL;")
            self._conn.execute("PRAGMA synchronous=NORMAL;")
            self._init_tables()

    def _init_tables(self) -> None:
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS samples (
                sample_id TEXT PRIMARY KEY,
                kind TEXT NOT NULL,
                video_id TEXT NOT NULL,
                source_dataset TEXT NOT NULL,
                dimension TEXT NOT NULL DEFAULT '',
                title TEXT NOT NULL DEFAULT '',
                cols INTEGER NOT NULL DEFAULT 6,
                rows INTEGER NOT NULL DEFAULT 5,
                media_a_path TEXT NOT NULL,
                media_b_path TEXT NOT NULL DEFAULT '',
                extra_media_path TEXT NOT NULL DEFAULT '',
                triage_tier TEXT NOT NULL DEFAULT 'RED',
                uncertainty_score REAL NOT NULL DEFAULT 1.0,
                status TEXT NOT NULL DEFAULT 'PENDING',
                mechanic_tags TEXT NOT NULL DEFAULT '',
                annotation_json TEXT NOT NULL,
                prelabel_json TEXT NOT NULL,
                disagreement_json TEXT NOT NULL DEFAULT '[]',
                lint_warnings_json TEXT NOT NULL DEFAULT '[]',
                sample_weight REAL NOT NULL DEFAULT 1.0,
                updated_at REAL NOT NULL,
                game TEXT NOT NULL DEFAULT 'tos',
                crop_verified INTEGER NOT NULL DEFAULT 0,
                label_verified INTEGER NOT NULL DEFAULT 0,
                parent_raw_id TEXT NOT NULL DEFAULT ''
            );

            CREATE INDEX IF NOT EXISTS idx_samples_kind_triage
                ON samples(kind, triage_tier, status, uncertainty_score DESC);
            CREATE INDEX IF NOT EXISTS idx_samples_video
                ON samples(video_id);

            CREATE TABLE IF NOT EXISTS patch_items (
                patch_id TEXT PRIMARY KEY,
                sample_id TEXT NOT NULL,
                cell_idx INTEGER NOT NULL,
                cluster_id INTEGER NOT NULL DEFAULT 0,
                target_group TEXT NOT NULL,
                pred_label TEXT NOT NULL,
                assigned_label TEXT NOT NULL DEFAULT '',
                confidence REAL NOT NULL DEFAULT 0.5,
                feature_json TEXT NOT NULL DEFAULT '[]',
                updated_at REAL NOT NULL,
                FOREIGN KEY(sample_id) REFERENCES samples(sample_id) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_patches_group_cluster
                ON patch_items(target_group, cluster_id, assigned_label);

            CREATE TABLE IF NOT EXISTS history_stack (
                hist_id INTEGER PRIMARY KEY AUTOINCREMENT,
                scope_key TEXT NOT NULL,
                stack_type TEXT NOT NULL,
                snapshot_json TEXT NOT NULL,
                created_at REAL NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_history_scope
                ON history_stack(scope_key, stack_type, hist_id DESC);
            """
        )
        self._ensure_v4_columns()
        self._conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_samples_v4_gate ON samples(game, kind, status, crop_verified, label_verified);"
        )
        self._conn.commit()

    def _ensure_v4_columns(self) -> None:
        cols_existing = {
            row["name"]
            for row in self._conn.execute("PRAGMA table_info(samples);").fetchall()
        }
        migrations = [
            ("game", "TEXT NOT NULL DEFAULT 'tos'"),
            ("crop_verified", "INTEGER NOT NULL DEFAULT 0"),
            ("label_verified", "INTEGER NOT NULL DEFAULT 0"),
            ("parent_raw_id", "TEXT NOT NULL DEFAULT ''"),
        ]
        for col_name, col_ddl in migrations:
            if col_name not in cols_existing:
                self._conn.execute(f"ALTER TABLE samples ADD COLUMN {col_name} {col_ddl};")
        self._conn.execute(
            """
            UPDATE samples
            SET crop_verified = 1, label_verified = 1
            WHERE status = 'REVIEWED' AND kind NOT IN ('RAW_SCENE', 'SOURCE_CROP') AND label_verified = 0;
            """
        )

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def upsert_prelabeled_sample(
        self,
        *,
        sample_id: str,
        kind: str,
        video_id: str,
        source_dataset: str,
        dimension: str,
        title: str,
        cols: int,
        rows: int,
        media_a_path: str,
        media_b_path: str = "",
        extra_media_path: str = "",
        triage_tier: str = "RED",
        uncertainty_score: float = 0.5,
        mechanic_tags: list[str] | None = None,
        annotation: dict[str, Any],
        disagreement_indices: list[int] | None = None,
        sample_weight: float = 1.0,
        overwrite_reviewed: bool = False,
        insert_only: bool = False,
        game: str = "tos",
        crop_verified: int = 0,
        label_verified: int = 0,
        parent_raw_id: str = "",
        force_pending: bool = False,
    ) -> None:
        now = time.time()
        tags_str = ",".join(sorted(set(mechanic_tags or [])))
        ann_str = json.dumps(annotation, ensure_ascii=False)
        dis_str = json.dumps(disagreement_indices or [])
        if kind in ("RAW_SCENE", "SOURCE_CROP") or force_pending:
            default_status = "PENDING"
        else:
            default_status = "AUTO_GREEN" if triage_tier == "GREEN" else "PENDING"

        with self._lock:
            row = self._conn.execute(
                "SELECT status FROM samples WHERE sample_id = ?", (sample_id,)
            ).fetchone()
            if row is not None:
                if insert_only:
                    return
                if row["status"] in ("REVIEWED", "REJECTED") and not overwrite_reviewed:
                    return
            self._conn.execute(
                """
                INSERT INTO samples (
                    sample_id, kind, video_id, source_dataset, dimension, title,
                    cols, rows, media_a_path, media_b_path, extra_media_path,
                    triage_tier, uncertainty_score, status, mechanic_tags,
                    annotation_json, prelabel_json, disagreement_json,
                    lint_warnings_json, sample_weight, updated_at,
                    game, crop_verified, label_verified, parent_raw_id
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '[]', ?, ?, ?, ?, ?, ?)
                ON CONFLICT(sample_id) DO UPDATE SET
                    cols=excluded.cols,
                    rows=excluded.rows,
                    media_a_path=excluded.media_a_path,
                    media_b_path=excluded.media_b_path,
                    extra_media_path=excluded.extra_media_path,
                    triage_tier=excluded.triage_tier,
                    uncertainty_score=excluded.uncertainty_score,
                    status=excluded.status,
                    mechanic_tags=excluded.mechanic_tags,
                    annotation_json=excluded.annotation_json,
                    prelabel_json=excluded.prelabel_json,
                    disagreement_json=excluded.disagreement_json,
                    sample_weight=excluded.sample_weight,
                    updated_at=excluded.updated_at,
                    game=excluded.game,
                    crop_verified=excluded.crop_verified,
                    label_verified=excluded.label_verified,
                    parent_raw_id=excluded.parent_raw_id
                """,
                (
                    sample_id,
                    kind,
                    video_id,
                    source_dataset,
                    dimension,
                    title,
                    cols,
                    rows,
                    media_a_path,
                    media_b_path,
                    extra_media_path,
                    triage_tier,
                    float(uncertainty_score),
                    default_status,
                    tags_str,
                    ann_str,
                    ann_str,
                    dis_str,
                    float(sample_weight),
                    now,
                    str(game or "tos"),
                    int(bool(crop_verified)),
                    int(bool(label_verified)),
                    str(parent_raw_id or ""),
                ),
            )

    def commit(self) -> None:
        with self._lock:
            self._conn.commit()

    def replace_patch_items(self, items: list[dict[str, Any]]) -> None:
        now = time.time()
        with self._lock:
            self._conn.execute("DELETE FROM patch_items")
            self._conn.executemany(
                """
                INSERT INTO patch_items (
                    patch_id, sample_id, cell_idx, cluster_id, target_group,
                    pred_label, assigned_label, confidence, feature_json, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        it["patch_id"],
                        it["sample_id"],
                        int(it["cell_idx"]),
                        int(it.get("cluster_id", 0)),
                        it["target_group"],
                        it["pred_label"],
                        it.get("assigned_label", ""),
                        float(it.get("confidence", 0.5)),
                        json.dumps(it.get("feature", [])),
                        now,
                    )
                    for it in items
                ],
            )
            self._conn.commit()

    def get_sample(self, sample_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM samples WHERE sample_id = ?", (sample_id,)
            ).fetchone()
            if row is None:
                return None
            return self._row_to_dict(row)

    def _row_to_dict(self, row: sqlite3.Row, include_ann: bool = True) -> dict[str, Any]:
        d = {
            "sample_id": row["sample_id"],
            "kind": row["kind"],
            "video_id": row["video_id"],
            "source_dataset": row["source_dataset"],
            "dimension": row["dimension"],
            "title": row["title"],
            "cols": row["cols"],
            "rows": row["rows"],
            "media_a_path": row["media_a_path"],
            "media_b_path": row["media_b_path"],
            "extra_media_path": row["extra_media_path"],
            "triage_tier": row["triage_tier"],
            "uncertainty_score": round(float(row["uncertainty_score"]), 4),
            "status": row["status"],
            "mechanic_tags": [t for t in str(row["mechanic_tags"]).split(",") if t],
            "disagreement_indices": json.loads(row["disagreement_json"] or "[]"),
            "lint_warnings": json.loads(row["lint_warnings_json"] or "[]"),
            "sample_weight": float(row["sample_weight"]),
            "updated_at": float(row["updated_at"]),
            "game": row["game"] if "game" in row.keys() else "tos",
            "crop_verified": bool(row["crop_verified"]) if "crop_verified" in row.keys() else False,
            "label_verified": bool(row["label_verified"]) if "label_verified" in row.keys() else False,
            "parent_raw_id": row["parent_raw_id"] if "parent_raw_id" in row.keys() else "",
        }
        if include_ann:
            ann = json.loads(row["annotation_json"])
            d["annotation"] = ann
            d["prelabel"] = json.loads(row["prelabel_json"])
            if row["kind"] == "ENEMY_POPUP":
                d["live_parsed_chips"] = preview_parse_popup_lines(ann.get("lines", []))
        return d

    def list_samples(
        self,
        *,
        kind: str = "BOARD_PAIR",
        game: str = "ALL",
        triage_tier: str = "ALL",
        status: str = "ALL",
        mechanic: str = "",
        video_id: str = "",
        search: str = "",
        crop_verified_only: bool = False,
        limit: int = 120,
        offset: int = 0,
    ) -> dict[str, Any]:
        clauses = ["kind = ?"]
        params: list[Any] = [kind]
        if game and game != "ALL":
            clauses.append("game = ?")
            params.append(game)
        if crop_verified_only and kind != "RAW_SCENE":
            clauses.append("crop_verified = 1")
        if not status or status == "ALL":
            clauses.append("status != 'REJECTED'")
        if triage_tier and triage_tier != "ALL":
            clauses.append("triage_tier = ?")
            params.append(triage_tier)
        if status and status != "ALL":
            clauses.append("status = ?")
            params.append(status)
        if mechanic:
            clauses.append("mechanic_tags LIKE ?")
            params.append(f"%{mechanic}%")
        if video_id:
            clauses.append("video_id = ?")
            params.append(video_id)
        if search:
            clauses.append("(sample_id LIKE ? OR title LIKE ? OR dimension LIKE ?)")
            params.extend([f"%{search}%", f"%{search}%", f"%{search}%"])

        where_sql = " AND ".join(clauses)
        order_sql = (
            "CASE status WHEN 'PENDING' THEN 0 WHEN 'AUTO_GREEN' THEN 1 WHEN 'FLAGGED' THEN 2 WHEN 'REVIEWED' THEN 3 ELSE 4 END ASC, "
            "CASE triage_tier WHEN 'RED' THEN 0 WHEN 'AMBER' THEN 1 ELSE 2 END ASC, "
            "uncertainty_score DESC, sample_id ASC"
        )
        with self._lock:
            total = self._conn.execute(
                f"SELECT COUNT(*) FROM samples WHERE {where_sql}", params
            ).fetchone()[0]
            rows = self._conn.execute(
                f"SELECT * FROM samples WHERE {where_sql} ORDER BY {order_sql} LIMIT ? OFFSET ?",
                [*params, int(limit), int(offset)],
            ).fetchall()
        return {
            "total": int(total),
            "items": [self._row_to_dict(r, include_ann=False) for r in rows],
        }

    def save_sample_annotation(
        self,
        sample_id: str,
        annotation: dict[str, Any],
        status: str = "REVIEWED",
        push_undo: bool = True,
    ) -> dict[str, Any]:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM samples WHERE sample_id = ?", (sample_id,)
            ).fetchone()
            if row is None:
                raise KeyError(f"Sample not found: {sample_id}")

            kind = row["kind"]
            row_game = str(row["game"] or "tos")
            errors: list[str] = []
            warnings: list[str] = []
            norm_ann = copy.deepcopy(annotation)

            if status != "REJECTED":
                if kind == "SOURCE_CROP":
                    norm_ann["game"] = str(norm_ann.get("game") or row_game)
                    norm_ann, errors, warnings = lint_and_normalize_source_crop(norm_ann)
                elif kind == "RAW_SCENE":
                    norm_ann["game"] = str(norm_ann.get("game") or row_game)
                    norm_ann, errors, warnings = lint_and_normalize_raw_scene(norm_ann)
                elif kind == "BOARD_PAIR":
                    norm_ann, errors, warnings = lint_and_normalize_board(norm_ann, game=row_game)
                elif kind == "UPPER_STRIP":
                    norm_ann, errors, warnings = lint_and_normalize_strip(norm_ann)
                if status == "FLAGGED":
                    # Never block marking a half-annotated or mysterious sample as `FLAGGED` (`存疑待查`)!
                    errors = []

            if errors:
                return {"ok": False, "errors": errors, "warnings": warnings}

            if push_undo:
                prev_snap = {
                    "sample_id": sample_id,
                    "status": row["status"],
                    "crop_verified": int(row["crop_verified"]),
                    "label_verified": int(row["label_verified"]),
                    "annotation": json.loads(row["annotation_json"]),
                    "lint_warnings": json.loads(row["lint_warnings_json"] or "[]"),
                    "disagreement": json.loads(row["disagreement_json"] or "[]"),
                }
                self._conn.execute(
                    "INSERT INTO history_stack (scope_key, stack_type, snapshot_json, created_at) VALUES (?, 'UNDO', ?, ?)",
                    (sample_id, json.dumps(prev_snap, ensure_ascii=False), time.time()),
                )
                self._conn.execute(
                    "DELETE FROM history_stack WHERE scope_key = ? AND stack_type = 'REDO'",
                    (sample_id,),
                )

            if status == "REJECTED":
                new_crop_v = 0
                new_label_v = 0
            elif status == "FLAGGED":
                new_crop_v = 0 if kind in ("RAW_SCENE", "SOURCE_CROP") else int(row["crop_verified"])
                new_label_v = 0
            elif kind in ("RAW_SCENE", "SOURCE_CROP"):
                new_crop_v = 1 if status == "REVIEWED" else 0
                new_label_v = 0
            else:
                new_crop_v = 1 if status == "REVIEWED" else int(row["crop_verified"])
                new_label_v = 1 if status == "REVIEWED" else 0

            new_cols = int(norm_ann.get("cols", row["cols"])) if kind in ("SOURCE_CROP", "RAW_SCENE", "BOARD_PAIR") else int(row["cols"])
            new_rows = int(norm_ann.get("rows", row["rows"])) if kind in ("SOURCE_CROP", "RAW_SCENE", "BOARD_PAIR") else int(row["rows"])
            new_game = str(norm_ann.get("game", row_game)) if kind in ("SOURCE_CROP", "RAW_SCENE", "BOARD_PAIR") else row_game

            new_disagreement_json = "[]" if status == "REVIEWED" else (row["disagreement_json"] or "[]")
            tags = self._extract_tags_from_annotation(kind, norm_ann)
            self._conn.execute(
                """
                UPDATE samples
                SET annotation_json = ?, status = ?, lint_warnings_json = ?, disagreement_json = ?, mechanic_tags = ?,
                    cols = ?, rows = ?, game = ?, crop_verified = ?, label_verified = ?, updated_at = ?
                WHERE sample_id = ?
                """,
                (
                    json.dumps(norm_ann, ensure_ascii=False),
                    status,
                    json.dumps(warnings, ensure_ascii=False),
                    new_disagreement_json,
                    ",".join(sorted(tags)),
                    new_cols,
                    new_rows,
                    new_game,
                    new_crop_v,
                    new_label_v,
                    time.time(),
                    sample_id,
                ),
            )
            if kind in ("RAW_SCENE", "SOURCE_CROP") and (
                status == "REJECTED"
                or (kind == "RAW_SCENE" and not bool(norm_ann.get("is_clear_and_stable", True)))
                or (kind == "SOURCE_CROP" and not bool(norm_ann.get("is_valid_source", True)))
            ):
                new_crop_v = 0
                new_label_v = 0
                # Cascade rejection to any downstream samples spawned from this parent!
                child_ids = [
                    r["sample_id"]
                    for r in self._conn.execute(
                        "SELECT sample_id FROM samples WHERE parent_raw_id = ?", (sample_id,)
                    ).fetchall()
                ]
                if child_ids:
                    ph = ",".join("?" for _ in child_ids)
                    self._conn.execute(
                        f"UPDATE samples SET status = 'REJECTED', crop_verified = 0, label_verified = 0, updated_at = ? WHERE sample_id IN ({ph})",
                        [time.time(), *child_ids],
                    )
                    self._conn.execute(f"DELETE FROM patch_items WHERE sample_id IN ({ph})", child_ids)

            self._conn.commit()
            updated = self.get_sample(sample_id)
            return {"ok": True, "errors": [], "warnings": warnings, "sample": updated}

    def approve_source_crop(
        self,
        sample_id: str,
        crop_ann: dict[str, Any],
        target_pairs: int = 0,
    ) -> dict[str, Any]:
        """
        Pre-Stage-0 (`SOURCE_CROP`) -> Stage-0 (`RAW_SCENE`) Hand-off:
          1. Validates & saves `SOURCE_CROP` (`REVIEWED, crop_verified=1`, or `REJECTED` if invalid).
          2. Applies the exact human-verified `viewport_box_norm` to either:
               - A raw uncropped image -> crops lossless viewport PNG and spawns 1 Stage-0 `RAW_SCENE`.
               - A raw `.mp4/.mkv/...` video -> extracts clean static turn-gap pairs via Smart Video
                 Sampler, crops EVERY pair by the EXACT human-verified `viewport_box_norm` (zero
                 auto-crop drift!), and enqueues all cropped pairs into Stage-0 `RAW_SCENE`.
        """
        from ml.tools.v3_annotator.prelabel_engine import (
            _resolve_ffmpeg_robust,
            enqueue_raw_frame_pair_into_db,
        )
        from ml.tools.smart_video_sampler import _is_fullres_tos_popup, smart_extract_video_pairs
        from ml.tools.clean_game_viewport import locate_clean_viewport
        import numpy as np

        src_sample = self.get_sample(sample_id)
        if src_sample is None:
            return {"ok": False, "errors": [f"Source crop sample not found: {sample_id}"]}
        if src_sample["kind"] != "SOURCE_CROP":
            return {"ok": False, "errors": [f"Sample {sample_id} is {src_sample['kind']}, expected SOURCE_CROP"]}

        is_valid = bool(crop_ann.get("is_valid_source", True))
        target_status = "REVIEWED" if is_valid else "REJECTED"
        save_res = self.save_sample_annotation(sample_id, crop_ann, status=target_status)
        if not save_res["ok"]:
            return save_res
        if not is_valid:
            return {"ok": True, "sample": save_res["sample"], "spawned_raw_scenes": []}

        norm_ann = save_res["sample"]["annotation"]
        game = str(norm_ann.get("game") or src_sample.get("game") or "tos")
        media_type = str(norm_ann.get("media_type") or "image")
        origin = str(norm_ann.get("origin") or src_sample.get("source_dataset") or "phone_pull")
        vid = str(src_sample["video_id"])
        title = str(src_sample["title"])
        weight = float(src_sample["sample_weight"])
        vx1, vy1, vx2, vy2 = [float(v) for v in norm_ann["viewport_box_norm"]]

        out_dir = self.db_path.parent / "verified_viewports" / game / vid
        out_dir.mkdir(parents=True, exist_ok=True)
        safe_stem = "".join(ch if ch.isalnum() or ch in ("_", "-") else "_" for ch in sample_id)[-64:]

        def _crop_pil_vp(im: Image.Image) -> tuple[Image.Image, list[int]]:
            w, h = im.size
            px1 = max(0, min(w - 4, int(round(vx1 * w))))
            py1 = max(0, min(h - 4, int(round(vy1 * h))))
            px2 = max(px1 + 4, min(w, int(round(vx2 * w))))
            py2 = max(py1 + 4, min(h, int(round(vy2 * h))))
            return im.crop((px1, py1, px2, py2)), [px1, py1, px2, py2]

        spawned_raw: list[str] = []
        last_vp_px = [0, 0, 0, 0]
        last_size = [0, 0]

        src_path_str = str(norm_ann.get("source_media_path") or src_sample.get("extra_media_path") or src_sample.get("media_a_path") or "")
        src_path = Path(src_path_str) if src_path_str else Path(str(src_sample["media_a_path"]))

        if media_type == "video" and src_path.is_file() and src_path.suffix.lower() in {".mp4", ".mkv", ".webm", ".mov", ".avi"}:
            ffmpeg_bin = _resolve_ffmpeg_robust()
            max_ovr = int(target_pairs) if (target_pairs and int(target_pairs) > 0) else (
                int(norm_ann.get("target_pairs", 0)) if int(norm_ann.get("target_pairs", 0)) > 0 else None
            )
            pairs, _ = smart_extract_video_pairs(
                video_path=src_path,
                ffmpeg=ffmpeg_bin,
                game=game,
                origin=origin,
                max_pairs=max_ovr,
                viewport_box_norm=norm_ann["viewport_box_norm"],
            )
            already_cropped = True
            # Drop obvious non-battle YouTube intro/outro/subscribe cards when real battle/popup turns exist
            if len(pairs) > 1 and game == "tos":
                battle_pairs = [
                    p for p in pairs
                    if _is_fullres_tos_popup(p[1]) or (locate_clean_viewport(game, [p[1]]) is not None)
                ]
                if battle_pairs:
                    pairs = battle_pairs
            if not pairs:
                already_cropped = False
                # Fallback to preview frames so ultra-short clips still produce a usable Stage-0 scene
                pa_prev = Path(str(src_sample["media_a_path"]))
                pb_prev = Path(str(src_sample["media_b_path"])) if src_sample.get("media_b_path") else pa_prev
                if pa_prev.is_file():
                    arr_a = np.asarray(Image.open(pa_prev).convert("RGB"), dtype=np.uint8)
                    arr_b = np.asarray(Image.open(pb_prev).convert("RGB"), dtype=np.uint8) if pb_prev.is_file() else arr_a
                    pairs = [(0.0, arr_a, arr_b)]
            for idx, (ts_s, arr_a, arr_b) in enumerate(pairs):
                if already_cropped:
                    crop_a = Image.fromarray(arr_a)
                    crop_b = Image.fromarray(arr_b)
                    cw_c, ch_c = crop_a.size
                    orig_w = int(norm_ann.get("canvas_width") or cw_c)
                    orig_h = int(norm_ann.get("canvas_height") or ch_c)
                    vp_px = [int(round(vx1 * orig_w)), int(round(vy1 * orig_h)), int(round(vx2 * orig_w)), int(round(vy2 * orig_h))]
                else:
                    crop_a, vp_px = _crop_pil_vp(Image.fromarray(arr_a))
                    crop_b, _ = _crop_pil_vp(Image.fromarray(arr_b))
                last_vp_px = vp_px
                last_size = [crop_a.width, crop_a.height]
                pa = out_dir / f"{safe_stem}_f{idx:03d}_t{int(round(ts_s * 10)):05d}_a.png"
                pb = out_dir / f"{safe_stem}_f{idx:03d}_t{int(round(ts_s * 10)):05d}_b.png"
                crop_a.save(pa)
                crop_b.save(pb)
                r_sid = enqueue_raw_frame_pair_into_db(
                    self,
                    raw_a_path=pa,
                    raw_b_path=pb,
                    game=game,
                    video_id=vid,
                    source_dataset=origin,
                    title=title,
                    sample_id=f"raw__{game}__{safe_stem}__f{idx:03d}",
                    ts_s=float(ts_s),
                    sample_weight=weight,
                    skip_autodora_overlays=True,
                    parent_raw_id=sample_id,
                )
                if r_sid:
                    spawned_raw.append(r_sid)
        else:
            pa_src = src_path if src_path.is_file() else Path(str(src_sample["media_a_path"]))
            pb_src = Path(str(src_sample["media_b_path"])) if src_sample.get("media_b_path") else pa_src
            if not pa_src.is_file():
                return {"ok": False, "errors": [f"Missing source media file: {pa_src}"]}
            ima = Image.open(pa_src).convert("RGB")
            imb = Image.open(pb_src).convert("RGB") if pb_src.is_file() else ima.copy()
            crop_a, vp_px = _crop_pil_vp(ima)
            crop_b, _ = _crop_pil_vp(imb)
            last_vp_px = vp_px
            last_size = [crop_a.width, crop_a.height]
            pa = out_dir / f"{safe_stem}_vp_a.png"
            pb = out_dir / f"{safe_stem}_vp_b.png"
            crop_a.save(pa)
            crop_b.save(pb)
            r_sid = enqueue_raw_frame_pair_into_db(
                self,
                raw_a_path=pa,
                raw_b_path=pb,
                game=game,
                video_id=vid,
                source_dataset=origin,
                title=title,
                sample_id=f"raw__{game}__{safe_stem}__vp",
                ts_s=0.0,
                sample_weight=weight,
                skip_autodora_overlays=False,
                parent_raw_id=sample_id,
            )
            if r_sid:
                spawned_raw.append(r_sid)

        self.commit()
        return {
            "ok": True,
            "sample": self.get_sample(sample_id),
            "spawned_raw_scenes": spawned_raw,
            "viewport_px": last_vp_px,
            "cropped_size": last_size,
        }

    def auto_detect_source_crop_box(self, sample_id: str) -> dict[str, Any]:
        """Runs auto-viewport detector on the full uncropped preview frame to propose `viewport_box_norm`."""
        from ml.tools.clean_game_viewport import locate_clean_viewport
        import numpy as np

        s = self.get_sample(sample_id)
        if s is None or s["kind"] != "SOURCE_CROP":
            return {"ok": False, "error": f"Source crop sample not found: {sample_id}"}
        pa = Path(str(s["media_a_path"]))
        if not pa.is_file():
            return {"ok": False, "error": f"Preview frame missing: {pa}"}
        rgb = np.asarray(Image.open(pa).convert("RGB"), dtype=np.uint8)
        h, w, _ = rgb.shape
        game = str(s.get("game") or "tos")
        vp = locate_clean_viewport(game, [rgb])
        if vp is not None:
            vx0, vy0, vx1, vy1 = vp.viewport_box
            box = [round(vx0 / float(w), 5), round(vy0 / float(h), 5), round(vx1 / float(w), 5), round(vy1 / float(h), 5)]
            return {"ok": True, "detected": True, "viewport_box_norm": box, "cols": int(vp.cols), "rows": int(vp.rows)}
        return {"ok": True, "detected": False, "viewport_box_norm": [0.0, 0.0, 1.0, 1.0], "cols": 6, "rows": 5}

    def approve_raw_scene_crops(
        self,
        sample_id: str,
        raw_ann: dict[str, Any],
        crop_out_dir: Path | None = None,
        prelabeler: Any | None = None,
    ) -> dict[str, Any]:
        """
        Stage 1 -> Stage 2 Hand-off:
          1. Validates & saves `RAW_SCENE` as `REVIEWED, crop_verified=1` (or `REJECTED` if `is_clear_and_stable=False`).
          2. Slices verified `board_box_norm` (+ ToS `team_bar_box_norm`), `enemy_hud_box_norm`, and optional
             `popup_box_norm` into pure separated image files under gitignored `crop_out_dir`.
          3. Enqueues child `BOARD_PAIR`, `UPPER_STRIP`, and `ENEMY_POPUP` items with ONNX draft prelabels
             while STRICTLY keeping `crop_verified=1, label_verified=0, status='PENDING'` so Stage 2 human
             label verification is mandatory before any training export!
        """
        raw_sample = self.get_sample(sample_id)
        if raw_sample is None:
            return {"ok": False, "errors": [f"Raw scene not found: {sample_id}"]}
        if raw_sample["kind"] != "RAW_SCENE":
            return {"ok": False, "errors": [f"Sample {sample_id} is {raw_sample['kind']}, expected RAW_SCENE"]}

        is_clear = bool(raw_ann.get("is_clear_and_stable", True))
        target_status = "REVIEWED" if is_clear else "REJECTED"
        save_res = self.save_sample_annotation(sample_id, raw_ann, status=target_status)
        if not save_res["ok"]:
            return save_res
        if not is_clear:
            return {"ok": True, "sample": save_res["sample"], "spawned_children": []}

        norm_ann = save_res["sample"]["annotation"]
        game = str(norm_ann.get("game") or raw_sample.get("game") or "tos")
        vid = str(raw_sample["video_id"])
        src_ds = str(raw_sample["source_dataset"])
        dim = str(raw_sample["dimension"])
        title = str(raw_sample["title"])
        weight = float(raw_sample["sample_weight"])
        cols = int(norm_ann.get("cols", 6))
        rows = int(norm_ann.get("rows", 5))

        pa = Path(raw_sample["media_a_path"])
        pb = Path(raw_sample["media_b_path"]) if raw_sample.get("media_b_path") else pa
        if not pa.is_file():
            return {"ok": False, "errors": [f"Missing raw Frame A file: {pa}"]}
        ima = Image.open(pa).convert("RGB")
        imb = Image.open(pb).convert("RGB") if pb.is_file() else ima.copy()
        w, h = ima.size

        base_out = Path(crop_out_dir) if crop_out_dir else (self.db_path.parent / "verified_crops" / game / vid)
        base_out.mkdir(parents=True, exist_ok=True)
        safe_stem = "".join(ch if ch.isalnum() or ch in ("_", "-") else "_" for ch in sample_id)[-72:]
        spawned: list[dict[str, str]] = []

        def _crop_norm(im: Image.Image, box_n: list[float]) -> Image.Image:
            x1, y1, x2, y2 = box_n
            px1 = max(0, min(w - 2, int(round(x1 * w))))
            py1 = max(0, min(h - 2, int(round(y1 * h))))
            px2 = max(px1 + 2, min(w, int(round(x2 * w))))
            py2 = max(py1 + 2, min(h, int(round(y2 * h))))
            return im.crop((px1, py1, px2, py2))

        # 1) Child BOARD_PAIR (+ ToS TeamBar)
        if norm_ann.get("has_board"):
            ba_crop = _crop_norm(ima, norm_ann["board_box_norm"])
            bb_crop = _crop_norm(imb, norm_ann["board_box_norm"])
            ba_path = base_out / f"{safe_stem}_board_a.png"
            bb_path = base_out / f"{safe_stem}_board_b.png"
            ba_crop.save(ba_path)
            bb_crop.save(bb_path)

            team_a_str = ""
            ta_crop: Image.Image | None = None
            tb_crop: Image.Image | None = None
            tb_box = norm_ann.get("team_bar_box_norm", [0, 0, 0, 0])
            if game == "tos" and len(tb_box) == 4 and (tb_box[2] - tb_box[0]) >= 0.15 and (tb_box[3] - tb_box[1]) >= 0.02:
                ta_crop = _crop_norm(ima, tb_box)
                tb_crop = _crop_norm(imb, tb_box)
                ta_path = base_out / f"{safe_stem}_team_a.png"
                tb_path = base_out / f"{safe_stem}_team_b.png"
                ta_crop.save(ta_path)
                tb_crop.save(tb_path)
                team_a_str = str(ta_path.resolve())

            if prelabeler is not None and hasattr(prelabeler, "prelabel_v4_board"):
                b_ann, tier, u_sc, dis_idx = prelabeler.prelabel_v4_board(
                    ba_crop, bb_crop, cols=cols, rows=rows, game=game, team_a=ta_crop, team_b=tb_crop
                )
            else:
                b_ann = make_default_board_annotation(cols=cols, rows=rows, is_valid_board=True)
                b_ann["game"] = game
                tier, u_sc, dis_idx = "RED", 0.75, []

            b_sid = f"{sample_id}__board"
            b_tags = list(self._extract_tags_from_annotation("BOARD_PAIR", b_ann))
            self.upsert_prelabeled_sample(
                sample_id=b_sid,
                kind="BOARD_PAIR",
                video_id=vid,
                source_dataset=src_ds,
                dimension=dim,
                title=title,
                cols=cols,
                rows=rows,
                media_a_path=str(ba_path.resolve()),
                media_b_path=str(bb_path.resolve()),
                extra_media_path=team_a_str,
                triage_tier=tier,
                uncertainty_score=u_sc,
                mechanic_tags=b_tags,
                annotation=b_ann,
                disagreement_indices=dis_idx,
                sample_weight=weight,
                game=game,
                crop_verified=1,
                label_verified=0,
                parent_raw_id=sample_id,
                force_pending=True,
            )
            self._index_single_verified_board_patches(b_sid, game=game, ann=b_ann)
            spawned.append({"kind": "BOARD_PAIR", "sample_id": b_sid})

        # 2) Child UPPER_STRIP (Enemy & Skill Icons)
        if norm_ann.get("has_enemy_hud"):
            hud_native = _crop_norm(ima, norm_ann["enemy_hud_box_norm"])
            hud_nat_path = base_out / f"{safe_stem}_hud_native.png"
            hud_native.save(hud_nat_path)
            if game == "tos":
                hud_std = hud_native.resize((768, 448), Image.Resampling.BILINEAR)
                hud_path = base_out / f"{safe_stem}_hud_768x448.png"
                hud_std.save(hud_path)
            else:
                hud_std = hud_native
                hud_path = hud_nat_path

            if prelabeler is not None and hasattr(prelabeler, "prelabel_v4_strip") and game == "tos":
                s_ann, s_tier, s_u = prelabeler.prelabel_v4_strip(hud_std)
            else:
                s_ann = {"schema_version": 4, "is_clean_negative": False, "is_exhaustive": True, "boxes": []}
                s_tier, s_u = "RED", 0.70

            s_sid = f"{sample_id}__hud"
            s_tags = list(self._extract_tags_from_annotation("UPPER_STRIP", s_ann))
            self.upsert_prelabeled_sample(
                sample_id=s_sid,
                kind="UPPER_STRIP",
                video_id=vid,
                source_dataset=src_ds,
                dimension=dim,
                title=title,
                cols=1,
                rows=1,
                media_a_path=str(hud_path.resolve()),
                extra_media_path=str(hud_nat_path.resolve()),
                triage_tier=s_tier,
                uncertainty_score=s_u,
                mechanic_tags=s_tags,
                annotation=s_ann,
                sample_weight=weight,
                game=game,
                crop_verified=1,
                label_verified=0,
                parent_raw_id=sample_id,
                force_pending=True,
            )
            spawned.append({"kind": "UPPER_STRIP", "sample_id": s_sid})

        # 3) Child ENEMY_POPUP (Long-Press Skill Dialog — 100% Auto PP-OCRv5 det+rec Pre-Fill!)
        if norm_ann.get("has_popup") and game == "tos":
            pop_path = base_out / f"{safe_stem}_popup.png"
            ima.save(pop_path)
            if prelabeler is not None and hasattr(prelabeler, "prelabel_popup"):
                p_ann, p_tier, p_u = prelabeler.prelabel_popup(ima, box_norm=norm_ann["popup_box_norm"])
                p_ann["tight_box_norm"] = norm_ann["popup_box_norm"]
            else:
                p_ann = {"schema_version": 4, "tight_box_norm": norm_ann["popup_box_norm"], "lines": []}
                p_tier, p_u = "AMBER", 0.60
            p_sid = f"{sample_id}__popup"
            p_tags = list(self._extract_tags_from_annotation("ENEMY_POPUP", p_ann))
            self.upsert_prelabeled_sample(
                sample_id=p_sid,
                kind="ENEMY_POPUP",
                video_id=vid,
                source_dataset=src_ds,
                dimension=dim,
                title=title,
                cols=1,
                rows=1,
                media_a_path=str(pop_path.resolve()),
                triage_tier=p_tier,
                uncertainty_score=p_u,
                mechanic_tags=p_tags,
                annotation=p_ann,
                sample_weight=weight * 1.3,
                game=game,
                crop_verified=1,
                label_verified=0,
                parent_raw_id=sample_id,
                force_pending=True,
            )
            spawned.append({"kind": "ENEMY_POPUP", "sample_id": p_sid})

        self.commit()
        return {"ok": True, "sample": save_res["sample"], "spawned_children": spawned}

    def _extract_tags_from_annotation(self, kind: str, ann: dict[str, Any]) -> set[str]:
        tags: set[str] = set()
        if kind == "BOARD_PAIR":
            if not ann.get("is_valid_board", True):
                tags.add("NON_BATTLE")
                return tags
            if int(ann.get("rows", 5)) > 5:
                tags.add("6x8")
            if ann.get("is_monochrome_space"):
                tags.add("BLACK_WHITE")
            if int(ann.get("starting_buoy_col", 0)) > 0:
                tags.add("STARTING_BUOY")
            for c in ann.get("cells", []):
                if c.get("race", "NONE") != "NONE":
                    tags.add(f"RACE_{c['race']}")
                for h in c.get("hazards", []):
                    tags.add(h)
                for o in c.get("overlays", []):
                    tags.add(o)
                if c.get("corner_mark", "NONE") != "NONE":
                    tags.add(f"MARK_{c['corner_mark']}")
        elif kind == "UPPER_STRIP":
            if ann.get("is_clean_negative"):
                tags.add("CLEAN_NEG")
            for b in ann.get("boxes", []):
                tags.add(b.get("class_id", ""))
                if b.get("has_digit"):
                    tags.add("HAS_DIGIT")
        elif kind == "RAW_SCENE":
            if not ann.get("is_clear_and_stable", True):
                tags.add("BLUR_OR_NON_BATTLE")
            else:
                if ann.get("has_board"):
                    tags.add(f"BOARD_{ann.get('cols', 6)}x{ann.get('rows', 5)}")
                if ann.get("has_enemy_hud"):
                    tags.add("HAS_HUD")
                if ann.get("has_popup"):
                    tags.add("HAS_POPUP")
        elif kind == "ENEMY_POPUP":
            tags.add("POPUP")
            if any(ln.get("is_greyed") for ln in ann.get("lines", [])):
                tags.add("HAS_GREY_TEXT")
        tags.discard("")
        return tags

    def undo_or_redo(self, sample_id: str, action: str = "UNDO") -> dict[str, Any]:
        src_type = "UNDO" if action.upper() == "UNDO" else "REDO"
        dst_type = "REDO" if src_type == "UNDO" else "UNDO"
        with self._lock:
            cur_row = self._conn.execute(
                "SELECT * FROM samples WHERE sample_id = ?", (sample_id,)
            ).fetchone()
            if cur_row is None:
                return {"ok": False, "message": "样本不存在"}
            hist = self._conn.execute(
                "SELECT * FROM history_stack WHERE scope_key = ? AND stack_type = ? ORDER BY hist_id DESC LIMIT 1",
                (sample_id, src_type),
            ).fetchone()
            if hist is None:
                return {"ok": False, "message": f"没有可{('撤销' if src_type == 'UNDO' else '重做')}的历史记录"}

            cur_snap = {
                "sample_id": sample_id,
                "status": cur_row["status"],
                "crop_verified": int(cur_row["crop_verified"]),
                "label_verified": int(cur_row["label_verified"]),
                "annotation": json.loads(cur_row["annotation_json"]),
                "lint_warnings": json.loads(cur_row["lint_warnings_json"] or "[]"),
            }
            self._conn.execute(
                "INSERT INTO history_stack (scope_key, stack_type, snapshot_json, created_at) VALUES (?, ?, ?, ?)",
                (sample_id, dst_type, json.dumps(cur_snap, ensure_ascii=False), time.time()),
            )
            self._conn.execute("DELETE FROM history_stack WHERE hist_id = ?", (hist["hist_id"],))

            snap = json.loads(hist["snapshot_json"])
            tags = self._extract_tags_from_annotation(cur_row["kind"], snap["annotation"])
            restored_crop_v = int(snap.get("crop_verified", 1 if snap["status"] == "REVIEWED" else 0))
            restored_label_v = int(
                snap.get(
                    "label_verified",
                    1 if (snap["status"] == "REVIEWED" and cur_row["kind"] != "RAW_SCENE") else 0,
                )
            )
            self._conn.execute(
                """
                UPDATE samples
                SET annotation_json = ?, status = ?, lint_warnings_json = ?, mechanic_tags = ?,
                    crop_verified = ?, label_verified = ?, updated_at = ?
                WHERE sample_id = ?
                """,
                (
                    json.dumps(snap["annotation"], ensure_ascii=False),
                    snap["status"],
                    json.dumps(snap.get("lint_warnings", []), ensure_ascii=False),
                    ",".join(sorted(tags)),
                    restored_crop_v,
                    restored_label_v,
                    time.time(),
                    sample_id,
                ),
            )
            self._conn.commit()
            return {"ok": True, "sample": self.get_sample(sample_id)}

    def propagate_video_race(self, source_sample_id: str, race_name: str) -> dict[str, Any]:
        """
        Propagates a verified team `race_name` (e.g. `BEAST`, `MACHINA`, `GOD`) across all
        candidate medallion cells (`RACE` variant or patch_items candidate) in the SAME `video_id`!
        """
        with self._lock:
            src = self._conn.execute(
                "SELECT video_id FROM samples WHERE sample_id = ?", (source_sample_id,)
            ).fetchone()
            if src is None or not src["video_id"]:
                return {"ok": False, "updated_boards": 0, "updated_cells": 0}
            vid = src["video_id"]
            rows = self._conn.execute(
                "SELECT * FROM samples WHERE kind = 'BOARD_PAIR' AND video_id = ? AND sample_id != ?",
                (vid, source_sample_id),
            ).fetchall()
            cand_rows = self._conn.execute(
                """
                SELECT sample_id, cell_idx FROM patch_items
                WHERE target_group = 'RACE' AND sample_id IN (
                    SELECT sample_id FROM samples WHERE kind = 'BOARD_PAIR' AND video_id = ?
                )
                """,
                (vid,),
            ).fetchall()
            cand_map: dict[str, set[int]] = {}
            for cr in cand_rows:
                cand_map.setdefault(cr["sample_id"], set()).add(int(cr["cell_idx"]))

            updated_boards = 0
            updated_cells = 0
            for r in rows:
                if r["status"] == "REJECTED":
                    continue
                ann = json.loads(r["annotation_json"])
                cells = ann.get("cells", [])
                cands = cand_map.get(r["sample_id"], set())
                changed = False
                for idx, c in enumerate(cells):
                    if c.get("ignore_cell"):
                        continue
                    if c.get("variant") == "RACE" or c.get("race", "NONE") not in ("NONE", "UNCERTAIN") or idx in cands:
                        if c.get("race") != race_name:
                            c["race"] = race_name
                            updated_cells += 1
                            changed = True
                if changed:
                    self.save_sample_annotation(
                        r["sample_id"], ann, status=r["status"], push_undo=True
                    )
                    updated_boards += 1
            return {
                "ok": True,
                "video_id": vid,
                "race": race_name,
                "updated_boards": updated_boards,
                "updated_cells": updated_cells,
            }

    def _index_single_verified_board_patches(self, sample_id: str, game: str, ann: dict[str, Any]) -> int:
        """Indexes candidate single-cell patches strictly for a `crop_verified=1` board into `patch_items`."""
        if not ann.get("is_valid_board", True):
            return 0
        cells = ann.get("cells", [])
        now = time.time()
        rows_to_insert: list[tuple[Any, ...]] = []
        if game == "tos":
            race_order = ["GOD", "DEMON", "HUMAN", "BEAST", "DRAGON", "ELF", "MACHINA", "UNCERTAIN"]
            for idx, c in enumerate(cells):
                if c.get("ignore_cell"):
                    continue
                rc = c.get("race", "NONE")
                if rc not in ("NONE", ""):
                    cid = race_order.index(rc) if rc in race_order else 0
                    rows_to_insert.append((f"{sample_id}__c{idx:02d}_RACE", sample_id, idx, cid, "RACE", rc, "", 0.75, "[]", now))
                hzs = list(c.get("hazards", []))
                if hzs:
                    h0 = hzs[0]
                    cid = abs(hash(h0)) % 16
                    rows_to_insert.append((f"{sample_id}__c{idx:02d}_HAZARD", sample_id, idx, cid, "HAZARD", h0, "", 0.75, "[]", now))
                mk = c.get("corner_mark", "NONE")
                if mk not in ("NONE", ""):
                    cid = abs(hash(mk)) % 8
                    rows_to_insert.append((f"{sample_id}__c{idx:02d}_MARK", sample_id, idx, cid, "MARK", mk, "", 0.75, "[]", now))
        else:
            for idx, c in enumerate(cells):
                if c.get("ignore_cell"):
                    continue
                fls = list(dict.fromkeys(list(c.get("pad_flags", [])) + list(c.get("hazards", []))))
                el = c.get("element", "UNKNOWN")
                if fls:
                    f0 = fls[0]
                    cid = abs(hash(f0)) % 12
                    rows_to_insert.append((f"{sample_id}__c{idx:02d}_PAD_FLAG", sample_id, idx, cid, "PAD_FLAG", f0, "", 0.75, "[]", now))
                if el in ("JAMMER", "POISON", "MORTAL_POISON", "BOMB", "HIDDEN", "UNKNOWN"):
                    cid = abs(hash(el)) % 8
                    rows_to_insert.append((f"{sample_id}__c{idx:02d}_PAD_ELEMENT", sample_id, idx, cid, "PAD_ELEMENT", el, "", 0.70, "[]", now))
        with self._lock:
            self._conn.execute("DELETE FROM patch_items WHERE sample_id = ?", (sample_id,))
            if rows_to_insert:
                self._conn.executemany(
                    """
                    INSERT OR REPLACE INTO patch_items (
                        patch_id, sample_id, cell_idx, cluster_id, target_group,
                        pred_label, assigned_label, confidence, feature_json, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    rows_to_insert,
                )
        return len(rows_to_insert)

    def rebuild_verified_patch_clusters(self, game: str = "tos") -> dict[str, Any]:
        """
        Rebuilds Special Calibration patch clusters EXCLUSIVELY from `crop_verified = 1` AND non-rejected
        boards of `game`, purging any unverified `crop_verified = 0` legacy patches for that game!
        """
        with self._lock:
            self._conn.execute(
                "DELETE FROM patch_items WHERE sample_id IN (SELECT sample_id FROM samples WHERE game = ?)",
                (game,),
            )
            verified_boards = self._conn.execute(
                """
                SELECT sample_id, annotation_json
                FROM samples
                WHERE kind = 'BOARD_PAIR' AND game = ? AND crop_verified = 1 AND status != 'REJECTED'
                ORDER BY sample_id ASC
                """,
                (game,),
            ).fetchall()
            total_indexed = 0
            for r in verified_boards:
                ann = json.loads(r["annotation_json"])
                total_indexed += self._index_single_verified_board_patches(r["sample_id"], game=game, ann=ann)
            self._conn.commit()
        return {"ok": True, "game": game, "verified_boards": len(verified_boards), "indexed_patches": total_indexed}

    def list_patch_clusters(
        self,
        *,
        target_group: str = "RACE",
        game: str = "ALL",
        crop_verified_only: bool = False,
        cluster_id: int | None = None,
        unassigned_only: bool = False,
        limit: int = 80,
        offset: int = 0,
    ) -> dict[str, Any]:
        base_clauses = ["p.target_group = ?"]
        base_params: list[Any] = [target_group]
        if game and game != "ALL":
            base_clauses.append("s.game = ?")
            base_params.append(game)
        if crop_verified_only:
            base_clauses.append("s.crop_verified = 1")
            base_clauses.append("s.status != 'REJECTED'")

        clauses = list(base_clauses)
        params = list(base_params)
        if cluster_id is not None and cluster_id >= 0:
            clauses.append("p.cluster_id = ?")
            params.append(int(cluster_id))
        if unassigned_only:
            clauses.append("p.assigned_label = ''")
        base_where = " AND ".join(base_clauses)
        where_sql = " AND ".join(clauses)

        with self._lock:
            clusters = self._conn.execute(
                f"""
                SELECT p.cluster_id, MAX(p.pred_label) AS pred_label, COUNT(*) AS cnt,
                       SUM(CASE WHEN p.assigned_label != '' THEN 1 ELSE 0 END) AS done_cnt
                FROM patch_items p
                JOIN samples s ON p.sample_id = s.sample_id
                WHERE {base_where}
                GROUP BY p.cluster_id
                ORDER BY cnt DESC, p.cluster_id ASC
                """,
                base_params,
            ).fetchall()
            total = self._conn.execute(
                f"SELECT COUNT(*) FROM patch_items p JOIN samples s ON p.sample_id = s.sample_id WHERE {where_sql}",
                params,
            ).fetchone()[0]
            rows = self._conn.execute(
                f"""
                SELECT p.*, s.media_a_path, s.cols, s.rows, s.video_id, s.game
                FROM patch_items p
                JOIN samples s ON p.sample_id = s.sample_id
                WHERE {where_sql}
                ORDER BY p.cluster_id ASC, p.confidence DESC, p.patch_id ASC
                LIMIT ? OFFSET ?
                """,
                [*params, int(limit), int(offset)],
            ).fetchall()

        return {
            "total": int(total),
            "clusters": [
                {
                    "cluster_id": int(c["cluster_id"]),
                    "pred_label": c["pred_label"],
                    "count": int(c["cnt"]),
                    "done_count": int(c["done_cnt"]),
                }
                for c in clusters
            ],
            "items": [
                {
                    "patch_id": r["patch_id"],
                    "sample_id": r["sample_id"],
                    "cell_idx": int(r["cell_idx"]),
                    "cluster_id": int(r["cluster_id"]),
                    "target_group": r["target_group"],
                    "pred_label": r["pred_label"],
                    "assigned_label": r["assigned_label"],
                    "confidence": round(float(r["confidence"]), 3),
                    "media_a_path": r["media_a_path"],
                    "cols": int(r["cols"]),
                    "rows": int(r["rows"]),
                    "video_id": r["video_id"],
                    "game": r["game"],
                }
                for r in rows
            ],
        }

    def batch_assign_patches(
        self, patch_ids: list[str], field_kind: str, label_value: str
    ) -> dict[str, Any]:
        """
        1-Click Special Thumbnail Wall batch writeback: assigns `label_value` to `patch_ids` AND
        writes the cell label back into each parent board WITHOUT prematurely stamping an unreviewed
        whole board as `label_verified = 1`!
        """
        if not patch_ids:
            return {"ok": True, "updated_patches": 0, "updated_boards": 0}
        placeholders = ",".join("?" for _ in patch_ids)
        now = time.time()
        with self._lock:
            rows = self._conn.execute(
                f"SELECT patch_id, sample_id, cell_idx FROM patch_items WHERE patch_id IN ({placeholders})",
                patch_ids,
            ).fetchall()
            by_sample: dict[str, list[int]] = {}
            for r in rows:
                by_sample.setdefault(r["sample_id"], []).append(int(r["cell_idx"]))

            updated_boards = 0
            for sid, c_indices in by_sample.items():
                srow = self._conn.execute(
                    "SELECT annotation_json, status FROM samples WHERE sample_id = ?", (sid,)
                ).fetchone()
                if srow is None:
                    continue
                ann = json.loads(srow["annotation_json"])
                cells = ann.get("cells", [])
                for c_idx in c_indices:
                    if 0 <= c_idx < len(cells):
                        cell = cells[c_idx]
                        if field_kind == "RACE":
                            cell["race"] = label_value
                        elif field_kind == "IGNORE_CELL":
                            cell["ignore_cell"] = (label_value == "1")
                        elif field_kind in ("HAZARD_ADD", "PAD_FLAG_ADD"):
                            if label_value != "NONE":
                                if label_value not in cell.setdefault("hazards", []):
                                    cell["hazards"].append(label_value)
                                if field_kind == "PAD_FLAG_ADD" and label_value not in cell.setdefault("pad_flags", []):
                                    cell["pad_flags"].append(label_value)
                        elif field_kind in ("HAZARD_CLEAR", "PAD_FLAG_CLEAR"):
                            if label_value == "ALL":
                                cell["hazards"] = []
                                cell["pad_flags"] = []
                            else:
                                cell["hazards"] = [h for h in cell.get("hazards", []) if h != label_value]
                                cell["pad_flags"] = [h for h in cell.get("pad_flags", []) if h != label_value]
                        elif field_kind in ("CORNER_MARK", "MARK"):
                            cell["corner_mark"] = label_value
                        elif field_kind in ("ELEMENT", "PAD_ELEMENT"):
                            cell["element"] = label_value
                # Preserve existing parent board review status (`PENDING` stays `PENDING` until whole-board check in ①!)
                self.save_sample_annotation(sid, ann, status=srow["status"], push_undo=True)
                updated_boards += 1

            self._conn.execute(
                f"UPDATE patch_items SET assigned_label = ?, updated_at = ? WHERE patch_id IN ({placeholders})",
                [label_value, now, *patch_ids],
            )
            self._conn.commit()
            return {
                "ok": True,
                "updated_patches": len(rows),
                "updated_boards": updated_boards,
            }

    def get_dashboard_stats(self) -> dict[str, Any]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT game, kind, triage_tier, status, crop_verified, label_verified, COUNT(*) AS cnt
                FROM samples
                GROUP BY game, kind, triage_tier, status, crop_verified, label_verified
                """
            ).fetchall()
            patch_cnt = self._conn.execute("SELECT COUNT(*) FROM patch_items").fetchone()[0]
            verified_patch_rows = self._conn.execute(
                """
                SELECT s.game, COUNT(*) AS cnt
                FROM patch_items p
                JOIN samples s ON p.sample_id = s.sample_id
                WHERE s.crop_verified = 1 AND s.status != 'REJECTED'
                GROUP BY s.game
                """
            ).fetchall()
            vid_cnt = self._conn.execute("SELECT COUNT(DISTINCT video_id) FROM samples").fetchone()[0]

        verified_patches_by_game = {str(r["game"] or "tos"): int(r["cnt"]) for r in verified_patch_rows}
        by_kind: dict[str, dict[str, int]] = {}
        by_game: dict[str, dict[str, int]] = {}
        by_game_pipeline: dict[str, dict[str, int]] = {
            g_id: {
                "source_crop_total": 0,
                "source_crop_pending": 0,
                "source_crop_flagged": 0,
                "source_crop_approved": 0,
                "source_crop_rejected": 0,
                "raw_total": 0,
                "raw_pending": 0,
                "raw_flagged": 0,
                "raw_approved": 0,
                "raw_rejected": 0,
                "board_unlocked": 0,
                "board_pending": 0,
                "board_flagged": 0,
                "board_verified": 0,
                "strip_unlocked": 0,
                "strip_pending": 0,
                "strip_flagged": 0,
                "strip_verified": 0,
                "popup_unlocked": 0,
                "popup_pending": 0,
                "popup_flagged": 0,
                "popup_verified": 0,
                "patch_unlocked": int(verified_patches_by_game.get(g_id, 0)),
                "verified_ready": 0,
            }
            for g_id in ("tos", "pad0", "pad_classic")
        }
        total_samples = 0
        total_verified_ready = 0
        for r in rows:
            k = r["kind"]
            g = r["game"] or "tos"
            cnt = int(r["cnt"])
            st = r["status"]
            cv = int(r["crop_verified"])
            lv = int(r["label_verified"])
            is_v4_ready = (st == "REVIEWED" and cv == 1 and lv == 1 and k not in ("RAW_SCENE", "SOURCE_CROP"))
            total_samples += cnt
            if is_v4_ready:
                total_verified_ready += cnt
            d = by_kind.setdefault(
                k,
                {
                    "total": 0, "RED": 0, "AMBER": 0, "GREEN": 0,
                    "REVIEWED": 0, "FLAGGED": 0, "AUTO_GREEN": 0, "PENDING": 0, "REJECTED": 0,
                    "VERIFIED_READY": 0,
                },
            )
            d["total"] += cnt
            d[r["triage_tier"]] = d.get(r["triage_tier"], 0) + cnt
            d[st] = d.get(st, 0) + cnt
            if is_v4_ready:
                d["VERIFIED_READY"] += cnt

            gd = by_game.setdefault(g, {"total": 0, "SOURCE_CROP_PENDING": 0, "RAW_PENDING": 0, "STAGE2_PENDING": 0, "VERIFIED_READY": 0})
            gd["total"] += cnt
            if k == "SOURCE_CROP" and st == "PENDING":
                gd["SOURCE_CROP_PENDING"] += cnt
            elif k == "RAW_SCENE" and st == "PENDING":
                gd["RAW_PENDING"] += cnt
            elif k not in ("RAW_SCENE", "SOURCE_CROP") and cv == 1 and st in ("PENDING", "AUTO_GREEN"):
                gd["STAGE2_PENDING"] += cnt
            if is_v4_ready:
                gd["VERIFIED_READY"] += cnt

            gp = by_game_pipeline.setdefault(
                g,
                {
                    "source_crop_total": 0, "source_crop_pending": 0, "source_crop_flagged": 0, "source_crop_approved": 0, "source_crop_rejected": 0,
                    "raw_total": 0, "raw_pending": 0, "raw_flagged": 0, "raw_approved": 0, "raw_rejected": 0,
                    "board_unlocked": 0, "board_pending": 0, "board_flagged": 0, "board_verified": 0,
                    "strip_unlocked": 0, "strip_pending": 0, "strip_flagged": 0, "strip_verified": 0,
                    "popup_unlocked": 0, "popup_pending": 0, "popup_flagged": 0, "popup_verified": 0,
                    "patch_unlocked": int(verified_patches_by_game.get(g, 0)),
                    "verified_ready": 0,
                },
            )
            if k == "SOURCE_CROP":
                gp["source_crop_total"] += cnt
                if st == "PENDING":
                    gp["source_crop_pending"] += cnt
                elif st == "FLAGGED":
                    gp["source_crop_flagged"] += cnt
                elif st == "REVIEWED" and cv == 1:
                    gp["source_crop_approved"] += cnt
                elif st == "REJECTED":
                    gp["source_crop_rejected"] += cnt
            elif k == "RAW_SCENE":
                gp["raw_total"] += cnt
                if st == "PENDING":
                    gp["raw_pending"] += cnt
                elif st == "FLAGGED":
                    gp["raw_flagged"] += cnt
                elif st == "REVIEWED" and cv == 1:
                    gp["raw_approved"] += cnt
                elif st == "REJECTED":
                    gp["raw_rejected"] += cnt
            elif cv == 1 and st != "REJECTED":
                if k == "BOARD_PAIR":
                    gp["board_unlocked"] += cnt
                    if is_v4_ready:
                        gp["board_verified"] += cnt
                    elif st == "FLAGGED":
                        gp["board_flagged"] += cnt
                    else:
                        gp["board_pending"] += cnt
                elif k == "UPPER_STRIP":
                    gp["strip_unlocked"] += cnt
                    if is_v4_ready:
                        gp["strip_verified"] += cnt
                    elif st == "FLAGGED":
                        gp["strip_flagged"] += cnt
                    else:
                        gp["strip_pending"] += cnt
                elif k == "ENEMY_POPUP":
                    gp["popup_unlocked"] += cnt
                    if is_v4_ready:
                        gp["popup_verified"] += cnt
                    elif st == "FLAGGED":
                        gp["popup_flagged"] += cnt
                    else:
                        gp["popup_pending"] += cnt
                if is_v4_ready:
                    gp["verified_ready"] += cnt

        return {
            "total_samples": total_samples,
            "verified_ready_for_training": total_verified_ready,
            "distinct_videos_and_sessions": int(vid_cnt),
            "total_clustered_patches": int(patch_cnt),
            "by_kind": by_kind,
            "by_game": by_game,
            "by_game_pipeline": by_game_pipeline,
        }
