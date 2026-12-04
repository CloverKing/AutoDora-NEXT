"""
Three-Game Isolated Cumulative Corpus Lake & SQLite Asset Registry (`ml/tools/corpus_registry.py`)
==================================================================================================
Provides a single, immutable-batch, zero-leakage asset ledger for ALL 3 games:
  - `tos`         -> `backups/corpus_lake/tos/corpus_registry.sqlite`
  - `pad0`        -> `backups/corpus_lake/pad0/corpus_registry.sqlite`
  - `pad_classic` -> `backups/corpus_lake/pad_classic/corpus_registry.sqlite`

Core Governance Invariants:
  1. Strict physical isolation between games (never mixes TOS / P&D 0 / Classic P&D).
  2. Immutable batches (`<batch_id>`) — cumulative, append-only; old assets are never overwritten.
  3. Cross-batch deduplication by `video_id` AND 64-bit perceptual `dHash` (board & viewport).
  4. Permanent video/session-level split locks (`split_locks`: `train | val | golden_holdout`)
     guaranteeing `zero_video_leakage == True` across all future training & LoRA runs.
  5. Built-in Human-in-the-Loop review state (`review_status`, `pinned_golden`, `review_events`)
     powering the unified 3-game Active Review Workbench (`ml/tools/review_workbench/`).
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_LAKE_ROOT = REPO_ROOT / "backups" / "corpus_lake"
VALID_GAMES = ("tos", "pad0", "pad_classic")
VALID_SPLITS = ("train", "val", "golden_holdout")
VALID_REVIEW_STATUSES = ("unreviewed", "pass", "fix", "reject")


def hamming_hex64(h1: str, h2: str) -> int:
    if not h1 or not h2:
        return 64
    return (int(h1, 16) ^ int(h2, 16)).bit_count()


def deterministic_split_for_group(group_id: str, val_ratio: float = 0.20) -> str:
    digest = hashlib.sha256(group_id.encode("utf-8")).digest()
    bucket = int.from_bytes(digest[:4], "big") / float(0xFFFFFFFF)
    return "val" if bucket < val_ratio else "train"


class CorpusRegistry:
    """SQLite WAL-backed cumulative corpus registry for a single isolated game."""

    def __init__(self, game: str, lake_root: Path | None = None) -> None:
        if game not in VALID_GAMES:
            raise ValueError(f"Unsupported game '{game}'. Valid games: {VALID_GAMES}")
        self.game = game
        self.lake_root = Path(lake_root) if lake_root else DEFAULT_LAKE_ROOT
        self.game_root = self.lake_root / game
        self.db_path = self.game_root / "corpus_registry.sqlite"
        self._ensure_layout()
        self.conn = sqlite3.connect(str(self.db_path))
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL;")
        self.conn.execute("PRAGMA synchronous=NORMAL;")
        self.conn.execute("PRAGMA foreign_keys=ON;")
        self._init_schema()

    def _ensure_layout(self) -> None:
        for sub in (
            "clean_viewports",
            "derived",
            "raw_recordings",
            "qa_grids",
            "rejected",
        ):
            (self.game_root / sub).mkdir(parents=True, exist_ok=True)

    def batch_dirs(self, batch_id: str) -> dict[str, Path]:
        base_d = self.game_root / "derived" / batch_id
        dirs = {
            "clean_viewports": self.game_root / "clean_viewports" / batch_id,
            "battle_hud": base_d / "battle_hud",
            "boards_native": base_d / "boards_native",
            "non_boards": base_d / "non_boards",
            "qa_grids": self.game_root / "qa_grids",
            "rejected": self.game_root / "rejected" / batch_id,
        }
        if self.game == "tos":
            dirs["boards_6x5"] = base_d / "boards_6x5"
            dirs["boards_6x8"] = base_d / "boards_6x8"
            dirs["modals"] = base_d / "modals"
        else:
            dirs["boards_6x5"] = base_d / "boards_6x5"
            dirs["boards_7x6"] = base_d / "boards_7x6"
            dirs["boards_5x4"] = base_d / "boards_5x4"
        for p in dirs.values():
            p.mkdir(parents=True, exist_ok=True)
        return dirs

    def _init_schema(self) -> None:
        self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS batches (
                batch_id TEXT PRIMARY KEY,
                source_type TEXT NOT NULL,
                description TEXT DEFAULT '',
                video_count INTEGER DEFAULT 0,
                asset_count INTEGER DEFAULT 0,
                rejected_count INTEGER DEFAULT 0,
                metadata_json TEXT DEFAULT '{}',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS sources (
                source_id TEXT PRIMARY KEY,
                batch_id TEXT NOT NULL,
                source_type TEXT NOT NULL,
                video_id TEXT DEFAULT '',
                title TEXT DEFAULT '',
                origin_path TEXT DEFAULT '',
                layout TEXT DEFAULT 'portrait',
                metadata_json TEXT DEFAULT '{}',
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_sources_video_id ON sources(video_id);

            CREATE TABLE IF NOT EXISTS split_locks (
                group_id TEXT PRIMARY KEY,
                split TEXT NOT NULL CHECK (split IN ('train', 'val', 'golden_holdout')),
                reason TEXT DEFAULT '',
                locked_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS assets (
                asset_id TEXT PRIMARY KEY,
                batch_id TEXT NOT NULL,
                group_id TEXT NOT NULL,
                source_id TEXT NOT NULL,
                game TEXT NOT NULL,
                asset_kind TEXT NOT NULL DEFAULT 'battle',
                layout TEXT NOT NULL DEFAULT 'portrait',
                cols INTEGER NOT NULL DEFAULT 6,
                rows INTEGER NOT NULL DEFAULT 5,
                is_real INTEGER NOT NULL DEFAULT 1,
                viewport_a_path TEXT DEFAULT '',
                viewport_b_path TEXT DEFAULT '',
                board_a_path TEXT DEFAULT '',
                board_b_path TEXT DEFAULT '',
                board_native_path TEXT DEFAULT '',
                hud_path TEXT DEFAULT '',
                modal_path TEXT DEFAULT '',
                dhash_viewport TEXT DEFAULT '',
                dhash_board TEXT DEFAULT '',
                sharpness REAL DEFAULT 0.0,
                cell_px REAL DEFAULT 0.0,
                review_status TEXT NOT NULL DEFAULT 'unreviewed'
                    CHECK (review_status IN ('unreviewed', 'pass', 'fix', 'reject')),
                pinned_golden INTEGER NOT NULL DEFAULT 0,
                meta_json TEXT DEFAULT '{}',
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_assets_group ON assets(group_id);
            CREATE INDEX IF NOT EXISTS idx_assets_batch ON assets(batch_id);
            CREATE INDEX IF NOT EXISTS idx_assets_review ON assets(review_status);
            CREATE INDEX IF NOT EXISTS idx_assets_grid ON assets(cols, rows);
            CREATE INDEX IF NOT EXISTS idx_assets_dhash_board ON assets(dhash_board);

            CREATE TABLE IF NOT EXISTS review_events (
                event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                asset_id TEXT NOT NULL,
                reviewer TEXT NOT NULL DEFAULT 'human',
                model_version TEXT DEFAULT '',
                verdict TEXT NOT NULL CHECK (verdict IN ('pass', 'fix', 'reject', 'pin_golden')),
                notes TEXT DEFAULT '',
                correction_json TEXT DEFAULT '{}',
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_review_asset ON review_events(asset_id);
            """
        )
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    def __enter__(self) -> CorpusRegistry:
        return self

    def __exit__(self, *args: Any) -> None:
        self.close()

    def register_batch(
        self,
        batch_id: str,
        source_type: str,
        description: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> None:
        now = datetime.now(timezone.utc).isoformat()
        self.conn.execute(
            """
            INSERT INTO batches(batch_id, source_type, description, metadata_json, created_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(batch_id) DO UPDATE SET
                description = COALESCE(NULLIF(excluded.description, ''), batches.description),
                metadata_json = excluded.metadata_json
            """,
            (batch_id, source_type, description, json.dumps(metadata or {}, ensure_ascii=False), now),
        )
        self.conn.commit()

    def update_batch_counts(self, batch_id: str, video_delta: int = 0, asset_delta: int = 0, rejected_delta: int = 0) -> None:
        self.conn.execute(
            """
            UPDATE batches
            SET video_count = video_count + ?,
                asset_count = asset_count + ?,
                rejected_count = rejected_count + ?
            WHERE batch_id = ?
            """,
            (video_delta, asset_delta, rejected_delta, batch_id),
        )
        self.conn.commit()

    def has_video_id(self, video_id: str) -> bool:
        if not video_id:
            return False
        row = self.conn.execute("SELECT 1 FROM sources WHERE video_id = ? LIMIT 1", (video_id,)).fetchone()
        return row is not None

    def register_source(
        self,
        source_id: str,
        batch_id: str,
        source_type: str,
        video_id: str = "",
        title: str = "",
        origin_path: str = "",
        layout: str = "portrait",
        metadata: dict[str, Any] | None = None,
    ) -> None:
        now = datetime.now(timezone.utc).isoformat()
        self.conn.execute(
            """
            INSERT OR IGNORE INTO sources(
                source_id, batch_id, source_type, video_id, title, origin_path, layout, metadata_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                source_id,
                batch_id,
                source_type,
                video_id,
                title,
                origin_path,
                layout,
                json.dumps(metadata or {}, ensure_ascii=False),
                now,
            ),
        )
        self.conn.commit()

    def assign_or_get_split(
        self,
        group_id: str,
        preferred_split: str | None = None,
        val_ratio: float = 0.20,
        reason: str = "auto_hash",
    ) -> str:
        row = self.conn.execute("SELECT split FROM split_locks WHERE group_id = ?", (group_id,)).fetchone()
        if row is not None:
            return str(row["split"])
        split = preferred_split if preferred_split in VALID_SPLITS else deterministic_split_for_group(group_id, val_ratio)
        now = datetime.now(timezone.utc).isoformat()
        self.conn.execute(
            "INSERT INTO split_locks(group_id, split, reason, locked_at) VALUES (?, ?, ?, ?)",
            (group_id, split, reason, now),
        )
        self.conn.commit()
        return split

    def lock_group_as_golden(self, group_id: str, reason: str = "golden_regression_lock") -> str:
        """
        Permanently locks `group_id` to `golden_holdout` so ZERO frames from that video/recording
        can ever enter `train` or LoRA supplement training sets.
        """
        now = datetime.now(timezone.utc).isoformat()
        self.conn.execute(
            """
            INSERT INTO split_locks(group_id, split, reason, locked_at)
            VALUES (?, 'golden_holdout', ?, ?)
            ON CONFLICT(group_id) DO UPDATE SET
                split = 'golden_holdout',
                reason = excluded.reason,
                locked_at = excluded.locked_at
            """,
            (group_id, reason, now),
        )
        self.conn.commit()
        return "golden_holdout"

    def find_near_duplicate(
        self,
        dhash_hex: str,
        field: str = "dhash_board",
        max_hamming: int = 3,
        group_id: str | None = None,
    ) -> str | None:
        if not dhash_hex or field not in ("dhash_board", "dhash_viewport"):
            return None
        if group_id:
            rows = self.conn.execute(
                f"SELECT asset_id, {field} AS h FROM assets WHERE group_id = ? AND {field} != ''",
                (group_id,),
            ).fetchall()
        else:
            rows = self.conn.execute(
                f"SELECT asset_id, {field} AS h FROM assets WHERE {field} != ''",
            ).fetchall()
        for r in rows:
            if hamming_hex64(dhash_hex, str(r["h"])) <= max_hamming:
                return str(r["asset_id"])
        return None

    def register_asset(
        self,
        asset_id: str,
        batch_id: str,
        group_id: str,
        source_id: str,
        asset_kind: str = "battle",
        layout: str = "portrait",
        cols: int = 6,
        rows: int = 5,
        is_real: bool = True,
        viewport_a_path: str = "",
        viewport_b_path: str = "",
        board_a_path: str = "",
        board_b_path: str = "",
        board_native_path: str = "",
        hud_path: str = "",
        modal_path: str = "",
        dhash_viewport: str = "",
        dhash_board: str = "",
        sharpness: float = 0.0,
        cell_px: float = 0.0,
        meta: dict[str, Any] | None = None,
        preferred_split: str | None = None,
    ) -> str:
        split = self.assign_or_get_split(group_id, preferred_split=preferred_split)
        now = datetime.now(timezone.utc).isoformat()
        self.conn.execute(
            """
            INSERT OR IGNORE INTO assets(
                asset_id, batch_id, group_id, source_id, game, asset_kind, layout,
                cols, rows, is_real,
                viewport_a_path, viewport_b_path, board_a_path, board_b_path,
                board_native_path, hud_path, modal_path,
                dhash_viewport, dhash_board, sharpness, cell_px,
                meta_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                asset_id,
                batch_id,
                group_id,
                source_id,
                self.game,
                asset_kind,
                layout,
                int(cols),
                int(rows),
                1 if is_real else 0,
                viewport_a_path,
                viewport_b_path,
                board_a_path,
                board_b_path,
                board_native_path,
                hud_path,
                modal_path,
                dhash_viewport,
                dhash_board,
                float(sharpness),
                float(cell_px),
                json.dumps(meta or {}, ensure_ascii=False),
                now,
            ),
        )
        self.conn.commit()
        return split

    def record_review(
        self,
        asset_id: str,
        verdict: str,
        model_version: str = "",
        notes: str = "",
        correction: dict[str, Any] | None = None,
        pin_golden: bool = False,
        reviewer: str = "human",
    ) -> dict[str, Any]:
        if verdict not in ("pass", "fix", "reject"):
            raise ValueError(f"Invalid review verdict: {verdict}")
        row = self.conn.execute("SELECT group_id FROM assets WHERE asset_id = ?", (asset_id,)).fetchone()
        if row is None:
            raise KeyError(f"Asset not found in registry: {asset_id}")
        group_id = str(row["group_id"])
        now = datetime.now(timezone.utc).isoformat()
        self.conn.execute(
            """
            UPDATE assets
            SET review_status = ?,
                pinned_golden = CASE WHEN ? = 1 THEN 1 ELSE pinned_golden END
            WHERE asset_id = ?
            """,
            (verdict, 1 if pin_golden else 0, asset_id),
        )
        self.conn.execute(
            """
            INSERT INTO review_events(asset_id, reviewer, model_version, verdict, notes, correction_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                asset_id,
                reviewer,
                model_version,
                verdict,
                notes,
                json.dumps(correction or {}, ensure_ascii=False),
                now,
            ),
        )
        if pin_golden:
            self.lock_group_as_golden(group_id, reason=f"human_pinned:{asset_id}")
            self.conn.execute(
                """
                INSERT INTO review_events(asset_id, reviewer, model_version, verdict, notes, correction_json, created_at)
                VALUES (?, ?, ?, 'pin_golden', ?, '{}', ?)
                """,
                (asset_id, reviewer, model_version, notes, now),
            )
        self.conn.commit()
        return {"asset_id": asset_id, "group_id": group_id, "verdict": verdict, "pinned_golden": pin_golden}

    def query_assets(
        self,
        split: str | None = None,
        review_status: str | None = None,
        asset_kind: str | None = None,
        batch_id: str | None = None,
        limit: int = 500,
    ) -> list[dict[str, Any]]:
        clauses = ["a.game = ?"]
        params: list[Any] = [self.game]
        if split:
            clauses.append("s.split = ?")
            params.append(split)
        if review_status:
            clauses.append("a.review_status = ?")
            params.append(review_status)
        if asset_kind:
            clauses.append("a.asset_kind = ?")
            params.append(asset_kind)
        if batch_id:
            clauses.append("a.batch_id = ?")
            params.append(batch_id)
        sql = f"""
            SELECT a.*, COALESCE(s.split, 'train') AS split
            FROM assets a
            LEFT JOIN split_locks s ON a.group_id = s.group_id
            WHERE {' AND '.join(clauses)}
            ORDER BY a.created_at DESC
            LIMIT ?
        """
        params.append(int(limit))
        return [dict(r) for r in self.conn.execute(sql, params).fetchall()]

    def audit_summary(self) -> dict[str, Any]:
        total = int(self.conn.execute("SELECT COUNT(*) FROM assets").fetchone()[0])
        by_split = {
            str(r["split"]): int(r["cnt"])
            for r in self.conn.execute(
                """
                SELECT COALESCE(s.split, 'unlocked') AS split, COUNT(*) AS cnt
                FROM assets a LEFT JOIN split_locks s ON a.group_id = s.group_id
                GROUP BY split
                """
            ).fetchall()
        }
        by_grid = {
            f"{r['cols']}x{r['rows']}": int(r["cnt"])
            for r in self.conn.execute(
                "SELECT cols, rows, COUNT(*) AS cnt FROM assets GROUP BY cols, rows"
            ).fetchall()
        }
        by_layout = {
            str(r["layout"]): int(r["cnt"])
            for r in self.conn.execute(
                "SELECT layout, COUNT(*) AS cnt FROM assets GROUP BY layout"
            ).fetchall()
        }
        by_review = {
            str(r["review_status"]): int(r["cnt"])
            for r in self.conn.execute(
                "SELECT review_status, COUNT(*) AS cnt FROM assets GROUP BY review_status"
            ).fetchall()
        }
        by_kind = {
            str(r["asset_kind"]): int(r["cnt"])
            for r in self.conn.execute(
                "SELECT asset_kind, COUNT(*) AS cnt FROM assets GROUP BY asset_kind"
            ).fetchall()
        }
        has_clean_vp = int(
            self.conn.execute("SELECT COUNT(*) FROM assets WHERE viewport_a_path != ''").fetchone()[0]
        )
        has_hud = int(self.conn.execute("SELECT COUNT(*) FROM assets WHERE hud_path != ''").fetchone()[0])
        pinned_golden = int(self.conn.execute("SELECT COUNT(*) FROM assets WHERE pinned_golden = 1").fetchone()[0])
        distinct_groups = int(self.conn.execute("SELECT COUNT(DISTINCT group_id) FROM assets").fetchone()[0])
        distinct_sources = int(self.conn.execute("SELECT COUNT(*) FROM sources").fetchone()[0])
        batches = [
            dict(r)
            for r in self.conn.execute(
                "SELECT batch_id, source_type, video_count, asset_count, rejected_count, created_at FROM batches ORDER BY created_at"
            ).fetchall()
        ]
        # Leakage check: every group_id has exactly 1 split in split_locks (guaranteed by PK)
        unlocked = by_split.get("unlocked", 0)
        return {
            "game": self.game,
            "db_path": str(self.db_path),
            "total_assets": total,
            "clean_viewport_assets": has_clean_vp,
            "battle_hud_assets": has_hud,
            "distinct_groups": distinct_groups,
            "distinct_sources": distinct_sources,
            "pinned_golden": pinned_golden,
            "zero_video_leakage_verified": unlocked == 0,
            "by_split": by_split,
            "by_grid": by_grid,
            "by_layout": by_layout,
            "by_kind": by_kind,
            "by_review": by_review,
            "batches": batches,
        }
