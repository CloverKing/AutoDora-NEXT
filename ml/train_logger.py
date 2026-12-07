#!/usr/bin/env python3
"""
Unified 3-Game Training Logger (`ml/train_logger.py`)
=====================================================
Enforces ONE consistent, human-readable & machine-parseable log format across ALL 3 games
(`tos`, `pad0`, `pad_classic`) and ALL active trainers (`tos_board_master_v4`, `tos_badge_micro_v3`,
`tos_enemy_icon_v4`, `pad0_board_v1`, `pad_classic_board_v1`, plus legacy V3 trainers):

Unified line template:
    YYYY-MM-DD HH:MM:SS | LEVEL | <game>:<model_key> | <TAG> | key=val key2=val2 ...

Event tags (`TAG`):
  - `RUN_START`   : Exact CLI command, device, AMP dtype, param count, mode (full/stage2/lora), seed
  - `DATA`        : Train/Val dataset sizes, real vs synthetic counts, supplement share audit
  - `PHASE_START` : Multi-phase training boundary (e.g., Phase A RoI Pretrain vs Phase B Joint)
  - `STEP`        : Intra-epoch progress (`ep`, `step`, `lr`, losses, live `vram_gb`, `elapsed`, `eta`)
  - `EPOCH`       : End-of-epoch full validation metrics (`score`, `best=YES/NO`, `ep_sec`, all heads)
  - `BEST_SAVED`  : New best checkpoint or LoRA adapter persisted to disk
  - `EXPORT`      : Pure FP32 ONNX size (`onnx_mb`), `parity`, CPU 4T latency, calibrated active classes
  - `GATE`        : Mandatory Golden Real-Device A/B Gate verdict (`PASS_PROMOTED` / `PASS_DRY_RUN` / `BLOCKED`)
  - `RUN_END`     : Final run status, best epoch, total elapsed time, and artifact file paths

Automatically mirrors every log line and structured record to 4 synchronized outputs in `run_dir`:
  1. Console stdout (`flush=True`)
  2. `<run_dir>/train.log` (latest run plain text) + `<run_dir>/logs/<run_id>.log` (archived history)
  3. `<run_dir>/metrics.csv` (one row per epoch, auto-expanding columns, Excel/pandas ready)
  4. `<run_dir>/events.jsonl` (structured JSONL stream for scripts/dashboards)
"""

from __future__ import annotations

import csv
from datetime import datetime
import json
from pathlib import Path
import sys
import time
from typing import Any

import torch


def _now_ts() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _fmt_val(v: Any, key: str = "") -> str:
    if isinstance(v, bool):
        return "YES" if v else "NO"
    if isinstance(v, float):
        if key == "eta_s":
            return f"{v:.0f}"
        if key.endswith("_s") or key.endswith("_ms"):
            return f"{v:.1f}"
        if key.endswith("_mb") or key.endswith("_gb"):
            return f"{v:.2f}"
        av = abs(v)
        if av != 0.0 and (av < 1e-3 or av >= 1e6):
            return f"{v:.2e}"
        if av >= 100.0:
            return f"{v:.1f}"
        return f"{v:.4f}"
    if isinstance(v, Path):
        return str(v)
    s = str(v)
    if " " in s and not (s.startswith('"') and s.endswith('"')):
        return f'"{s}"'
    return s


def current_cuda_vram_gb() -> float | None:
    if not torch.cuda.is_available():
        return None
    try:
        used_bytes = torch.cuda.memory_allocated()
        reserved_bytes = torch.cuda.memory_reserved()
        return round(max(used_bytes, reserved_bytes) / (1024.0 ** 3), 2)
    except Exception:
        return None


class UnifiedTrainLogger:
    """Synchronized console + `train.log` + archived `logs/<run_id>.log` + `metrics.csv` + `events.jsonl`."""

    def __init__(
        self,
        game: str,
        model_key: str,
        run_dir: Path,
        run_id: str | None = None,
    ) -> None:
        self.game = str(game)
        self.model_key = str(model_key)
        self.scope = f"{self.game}:{self.model_key}"
        self.run_dir = Path(run_dir)
        self.run_dir.mkdir(parents=True, exist_ok=True)
        self.logs_archive_dir = self.run_dir / "logs"
        self.logs_archive_dir.mkdir(parents=True, exist_ok=True)

        self.run_id = run_id or datetime.now().strftime("%Y%m%d_%H%M%S")
        self.log_path = self.run_dir / "train.log"
        self.archive_log_path = self.logs_archive_dir / f"{self.run_id}.log"
        self.csv_path = self.run_dir / "metrics.csv"
        self.jsonl_path = self.run_dir / "events.jsonl"

        self._t0 = time.time()
        self._csv_rows: list[dict[str, Any]] = []
        self._csv_columns: list[str] = []

        # Truncate latest-run files cleanly at start of a new training run
        self.log_path.write_text("", encoding="utf-8")
        self.archive_log_path.write_text("", encoding="utf-8")
        self.jsonl_path.write_text("", encoding="utf-8")

    def _emit(self, level: str, tag: str, fields: dict[str, Any]) -> str:
        ts = _now_ts()
        kv_parts = [f"{k}={_fmt_val(v, k)}" for k, v in fields.items() if v is not None]
        line = f"{ts} | {level:<5s} | {self.scope:<24s} | {tag:<11s} | " + " ".join(kv_parts)

        print(line, flush=True)
        with self.log_path.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")
        with self.archive_log_path.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")

        ev = {
            "ts": ts,
            "level": level,
            "game": self.game,
            "model_key": self.model_key,
            "tag": tag,
            "fields": {k: (str(v) if isinstance(v, Path) else v) for k, v in fields.items() if v is not None},
        }
        with self.jsonl_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(ev, ensure_ascii=False) + "\n")
        return line

    def run_start(
        self,
        *,
        device: str,
        amp: str,
        param_count: int,
        mode: str = "full",
        lora_name: str = "",
        extra: dict[str, Any] | None = None,
    ) -> str:
        cmd_str = " ".join(sys.argv) if sys.argv else ""
        fields: dict[str, Any] = {
            "run_id": self.run_id,
            "device": device,
            "amp": amp,
            "params": f"{param_count / 1e6:.2f}M",
            "mode": mode,
            "lora": lora_name or "OFF",
            "cmd": cmd_str,
        }
        if extra:
            fields.update(extra)
        return self._emit("INFO", "RUN_START", fields)

    def data(self, **fields: Any) -> str:
        return self._emit("INFO", "DATA", fields)

    def phase_start(self, phase: str, **fields: Any) -> str:
        return self._emit("INFO", "PHASE_START", {"phase": phase, **fields})

    def step(
        self,
        *,
        phase: str,
        epoch: int,
        total_epochs: int,
        step: int,
        total_steps: int,
        elapsed_sec: float,
        lr: float | None = None,
        metrics: dict[str, Any] | None = None,
    ) -> str:
        eta_sec = max(0.0, elapsed_sec * (total_steps - step) / max(1, step))
        fields: dict[str, Any] = {
            "phase": phase,
            "ep": f"{epoch:02d}/{total_epochs:02d}",
            "step": f"{step:03d}/{total_steps:03d}",
        }
        if lr is not None:
            fields["lr"] = f"{lr:.2e}"
        if metrics:
            fields.update(metrics)
        vram = current_cuda_vram_gb()
        if vram is not None:
            fields["vram_gb"] = vram
        fields["elapsed_s"] = round(elapsed_sec, 1)
        fields["eta_s"] = round(eta_sec, 0)
        return self._emit("INFO", "STEP", fields)

    def epoch(
        self,
        *,
        phase: str,
        epoch: int,
        total_epochs: int,
        metrics: dict[str, Any],
        score: float | None = None,
        is_best: bool = False,
        ep_sec: float | None = None,
        lr: float | None = None,
    ) -> str:
        fields: dict[str, Any] = {
            "phase": phase,
            "ep": f"{epoch:02d}/{total_epochs:02d}",
        }
        if lr is not None:
            fields["lr"] = f"{lr:.2e}"
        fields.update(metrics)
        if score is not None:
            fields["score"] = round(float(score), 4)
        fields["best"] = is_best
        if ep_sec is not None:
            fields["ep_s"] = round(float(ep_sec), 1)
        line = self._emit("INFO", "EPOCH", fields)

        # Persist flat numeric/string row to `metrics.csv`
        row: dict[str, Any] = {
            "ts": _now_ts(),
            "phase": phase,
            "epoch": epoch,
            "total_epochs": total_epochs,
            "lr": round(float(lr), 7) if lr is not None else "",
            "score": round(float(score), 5) if score is not None else "",
            "is_best": int(bool(is_best)),
            "ep_sec": round(float(ep_sec), 2) if ep_sec is not None else "",
        }
        for k, v in metrics.items():
            if not isinstance(v, (dict, list)):
                row[k] = v
        self._append_csv_row(row)
        return line

    def _append_csv_row(self, row: dict[str, Any]) -> None:
        self._csv_rows.append(row)
        new_cols = [k for k in row.keys() if k not in self._csv_columns]
        if new_cols:
            self._csv_columns.extend(new_cols)
        with self.csv_path.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=self._csv_columns, extrasaction="ignore")
            writer.writeheader()
            for r in self._csv_rows:
                writer.writerow(r)

    def best_saved(self, *, epoch: int, score: float, path: Path | str, phase: str = "main") -> str:
        return self._emit("INFO", "BEST_SAVED", {"phase": phase, "ep": epoch, "score": round(float(score), 4), "path": str(path)})

    def export(self, **fields: Any) -> str:
        return self._emit("INFO", "EXPORT", fields)

    def gate(self, **fields: Any) -> str:
        lvl = "INFO" if str(fields.get("verdict", "")).startswith("PASS") else "WARN"
        return self._emit(lvl, "GATE", fields)

    def warn(self, tag: str, **fields: Any) -> str:
        return self._emit("WARN", tag, fields)

    def run_end(self, *, status: str = "OK", best_epoch: int | None = None, extra: dict[str, Any] | None = None) -> str:
        fields: dict[str, Any] = {
            "status": status,
            "best_ep": best_epoch,
            "total_s": round(time.time() - self._t0, 1),
            "log": str(self.log_path),
            "csv": str(self.csv_path),
            "jsonl": str(self.jsonl_path),
        }
        if extra:
            fields.update(extra)
        return self._emit("INFO" if status == "OK" else "ERROR", "RUN_END", fields)
