"""Unit tests for the unified 3-game training logger (`ml/train_logger.py`) and trainer wiring."""

from __future__ import annotations

import csv
import json
from pathlib import Path
import re
import tempfile
import unittest

from ml.enemy_icon_v4_arch import IconRoIVerifierXL
from ml.train_enemy_icon_v4 import _split_verifier_param_groups
from ml.train_logger import UnifiedTrainLogger

REPO_ROOT = Path(__file__).resolve().parents[2]
ACTIVE_TRAINERS = [
    REPO_ROOT / "ml" / "train_enemy_icon_v4.py",
    REPO_ROOT / "ml" / "train_board_master_v4.py",
    REPO_ROOT / "ml" / "train_badge_micro_v4.py",
    REPO_ROOT / "ml" / "train_badge_micro_v3.py",
    REPO_ROOT / "ml" / "train_pad0_board.py",
    REPO_ROOT / "ml" / "train_pad_classic_board.py",
]

LINE_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2} \| (INFO |WARN |ERROR) \| [^|]+ \| [A-Z_]+\s*\| .+$"
)


class UnifiedTrainLoggerTests(unittest.TestCase):
    def test_all_9_tags_and_synchronized_artifacts(self) -> None:
        with tempfile.TemporaryDirectory(prefix="tlog_test_") as td:
            run_dir = Path(td)
            tlog = UnifiedTrainLogger(
                game="tos",
                model_key="tos_enemy_icon_v4",
                run_dir=run_dir,
                run_id="20261205_000001",
            )

            lines = [
                tlog.run_start(device="cuda", amp="bfloat16", param_count=9_788_261, mode="full", extra={"topk": 12}),
                tlog.data(train_real=3182, val_strips=1213, supp_share="6.42%"),
                tlog.phase_start("phaseA_roi", epochs=2, samples_per_ep=1000),
                tlog.step(phase="phaseA_roi", epoch=1, total_epochs=2, step=10, total_steps=20, elapsed_sec=5.5, lr=1.2e-3, metrics={"loss": 1.2345}),
                tlog.epoch(phase="phaseA_roi", epoch=1, total_epochs=2, lr=1.2e-3, ep_sec=11.0, metrics={"loss": 1.1, "cls43_acc": 0.91}),
                tlog.phase_start("phaseB_joint", epochs=2, strips_per_ep=500),
                # Phase B adds new columns (`macro_f1`, `multi3_rec`) -> metrics.csv must auto-expand!
                tlog.epoch(
                    phase="phaseB_joint",
                    epoch=1,
                    total_epochs=2,
                    lr=1.0e-3,
                    score=0.921,
                    is_best=True,
                    ep_sec=22.5,
                    metrics={"l1": 0.25, "l2": 0.85, "macro_f1": 0.912, "multi3_rec": 0.905},
                ),
                tlog.best_saved(phase="phaseB_joint", epoch=1, score=0.921, path=run_dir / "best.pt"),
                tlog.export(onnx_mb=37.57, parity=1.21e-4, active_zero_fp="42/42", path=run_dir / "cand.onnx"),
                tlog.gate(verdict="PASS_PROMOTED", golden="72/72", regressions=0),
                tlog.gate(verdict="BLOCKED", golden="70/72", regressions=2),
                tlog.run_end(status="OK", best_epoch=1, extra={"onnx_mb": 37.57}),
            ]

            for ln in lines:
                self.assertRegex(ln, LINE_RE)

            # Check PASS vs BLOCKED gate severity levels
            self.assertIn("| INFO  |", lines[9])
            self.assertIn("| WARN  |", lines[10])

            # Check train.log & archived logs/<run_id>.log match line-for-line
            latest_lines = (run_dir / "train.log").read_text(encoding="utf-8").splitlines()
            archive_lines = (run_dir / "logs" / "20261205_000001.log").read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(latest_lines), len(lines))
            self.assertEqual(latest_lines, archive_lines)

            # Check events.jsonl validity & tag sequence
            events = [json.loads(x) for x in (run_dir / "events.jsonl").read_text(encoding="utf-8").splitlines()]
            self.assertEqual(len(events), len(lines))
            tags = [e["tag"] for e in events]
            self.assertEqual(
                tags,
                [
                    "RUN_START",
                    "DATA",
                    "PHASE_START",
                    "STEP",
                    "EPOCH",
                    "PHASE_START",
                    "EPOCH",
                    "BEST_SAVED",
                    "EXPORT",
                    "GATE",
                    "GATE",
                    "RUN_END",
                ],
            )
            self.assertEqual(events[0]["game"], "tos")
            self.assertEqual(events[0]["model_key"], "tos_enemy_icon_v4")

            # Check metrics.csv dynamic column expansion across Phase A -> Phase B
            with (run_dir / "metrics.csv").open("r", encoding="utf-8", newline="") as fh:
                rows = list(csv.DictReader(fh))
            self.assertEqual(len(rows), 2)
            self.assertEqual(rows[0]["phase"], "phaseA_roi")
            self.assertEqual(rows[0]["cls43_acc"], "0.91")
            self.assertEqual(rows[1]["phase"], "phaseB_joint")
            self.assertEqual(rows[1]["macro_f1"], "0.912")
            self.assertEqual(rows[1]["multi3_rec"], "0.905")
            self.assertEqual(rows[1]["is_best"], "1")

    def test_all_five_active_trainers_wired_without_raw_prints(self) -> None:
        for trainer in ACTIVE_TRAINERS:
            src = trainer.read_text(encoding="utf-8")
            self.assertIn("UnifiedTrainLogger", src, f"{trainer.name} must use UnifiedTrainLogger")
            self.assertIn("tlog.run_start(", src, f"{trainer.name} missing tlog.run_start")
            self.assertIn("tlog.data(", src, f"{trainer.name} missing tlog.data")
            self.assertIn("tlog.phase_start(", src, f"{trainer.name} missing tlog.phase_start")
            self.assertIn("tlog.step(", src, f"{trainer.name} missing tlog.step")
            self.assertIn("tlog.epoch(", src, f"{trainer.name} missing tlog.epoch")
            self.assertIn("tlog.export(", src, f"{trainer.name} missing tlog.export")
            self.assertIn("tlog.run_end(", src, f"{trainer.name} missing tlog.run_end")
            self.assertNotIn("print(", src, f"{trainer.name} should not contain stray raw print() calls")

    def test_enemy_v4_dual_path_param_group_partition_complete(self) -> None:
        verifier = IconRoIVerifierXL()
        path_a, shared, path_b = _split_verifier_param_groups(verifier)
        all_ids = {id(p) for p in verifier.parameters()}
        part_ids = {id(p) for p in path_a} | {id(p) for p in shared} | {id(p) for p in path_b}
        self.assertGreater(len(path_a), 0)
        self.assertGreater(len(shared), 0)
        self.assertGreater(len(path_b), 0)
        self.assertEqual(len(path_a) + len(shared) + len(path_b), len(all_ids))
        self.assertEqual(part_ids, all_ids)


if __name__ == "__main__":
    unittest.main()
