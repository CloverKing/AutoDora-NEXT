"""
Unit & integration tests for Phase 4 V3 Step 2 (`build_v3_icon_bank`, `synthesize_v3_high_fidelity`,
and `build_phase4_v3_dataset` read-only SQLite snapshot + zero-leakage verification).
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

from ml.tools.build_phase4_v3_dataset import compile_phase4_v3_dataset
from ml.tools.build_v3_icon_bank import (
    RACE_FORBID_ICON_MAP,
    RACE_POSITIVE_ICON_MAP,
    RACE_PUZZLE_ICON_MAP,
    RETIRED_ABI_SLOTS,
    build_v3_icon_bank,
)
from ml.tools.synthesize_v3_high_fidelity import run_all_v3_synthesis
from ml.tools.v3_annotator.db import AnnotatorDB
from ml.tools.v3_annotator.schema_v3 import ENEMY_ICON_V4_CLASSES, make_default_board_annotation


class TestPhase4V3Step2(unittest.TestCase):
    def test_icon_bank_43_classes_and_readonly_v3_compilation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            # 1) Verify audited 43-class lossless icon bank (36 active + 7 retired ABI slots + 26 official hard-neg families)
            bank_dir = root / "icon_bank"
            bank_res = build_v3_icon_bank(bank_dir)
            self.assertEqual(bank_res["total_classes"], 43)
            self.assertEqual(bank_res["active_classes"], 36)
            self.assertEqual(bank_res["classes_with_sprites"], 36)
            self.assertEqual(set(bank_res["retired_abi_slots"]), set(RETIRED_ABI_SLOTS))
            self.assertGreaterEqual(bank_res["min_sprites_per_active_class"], 4)
            self.assertEqual(bank_res["hard_neg_official_26_families"], 26)
            self.assertGreaterEqual(bank_res["hard_neg_official_26_count"], 26)
            self.assertEqual(bank_res["cross_class_contamination"], 0)
            for cls_id in ENEMY_ICON_V4_CLASSES:
                self.assertTrue((bank_dir / cls_id).is_dir())
            for cls_id in RETIRED_ABI_SLOTS:
                self.assertEqual(bank_res["per_class_counts"][cls_id], 0)
            # Verify 21-token 7-race separation across ICON_RACE_SHIELD / ICON_FORBID_ALL / ICON_PUZZLE
            sp_by_cls: dict[str, dict[str, int]] = {}
            for sp in bank_res["sprites"]:
                sp_by_cls.setdefault(sp["class_id"], {})[sp["icon_id"]] = sp["race_idx"]
            for tok, ridx in RACE_POSITIVE_ICON_MAP.items():
                if tok in sp_by_cls.get("ICON_RACE_SHIELD", {}):
                    self.assertEqual(sp_by_cls["ICON_RACE_SHIELD"][tok], ridx)
                self.assertNotIn(tok, sp_by_cls.get("ICON_FORBID_ALL", {}))
            for tok, ridx in RACE_FORBID_ICON_MAP.items():
                self.assertEqual(sp_by_cls["ICON_FORBID_ALL"][tok], ridx)
                self.assertNotIn(tok, sp_by_cls.get("ICON_RACE_SHIELD", {}))
            for tok, ridx in RACE_PUZZLE_ICON_MAP.items():
                self.assertEqual(sp_by_cls["ICON_PUZZLE"][tok], ridx)
            self.assertTrue((bank_dir / "hard_neg_official_26").is_dir())

            # 2) Verify compact scaled synthesis + read-only SQLite WAL compilation without locking active DB!
            db_path = root / "live_annotations.sqlite"
            db = AnnotatorDB(db_path)
            try:
                pa = root / "live_a.webp"
                pb = root / "live_b.webp"
                Image.fromarray(np.full((320, 384, 3), 64, dtype=np.uint8)).save(pa)
                Image.fromarray(np.full((320, 384, 3), 68, dtype=np.uint8)).save(pb)

                ann = make_default_board_annotation(6, 5)
                for i in range(30):
                    ann["cells"][i]["element"] = "WATER"
                ann["cells"][0]["ignore_cell"] = True
                ann["cells"][1]["variant"] = "UNCERTAIN"
                ann["cells"][2]["race"] = "GOD"

                db.upsert_prelabeled_sample(
                    sample_id="b_live_00",
                    kind="BOARD_PAIR",
                    video_id="live_vid_00",
                    source_dataset="unit_test",
                    dimension="03_race_god",
                    title="Live Concurrent DB Test",
                    cols=6,
                    rows=5,
                    media_a_path=str(pa),
                    media_b_path=str(pb),
                    triage_tier="RED",
                    uncertainty_score=0.9,
                    annotation=ann,
                )
                db.save_sample_annotation("b_live_00", ann, status="REVIEWED")

                # Verify `insert_only=True` never overwrites existing rows
                mod_ann = make_default_board_annotation(6, 5)
                db.upsert_prelabeled_sample(
                    sample_id="b_live_00",
                    kind="BOARD_PAIR",
                    video_id="live_vid_00",
                    source_dataset="unit_test",
                    dimension="03_race_god",
                    title="Should Be Ignored",
                    cols=6,
                    rows=5,
                    media_a_path=str(pa),
                    media_b_path=str(pb),
                    triage_tier="GREEN",
                    uncertainty_score=0.01,
                    annotation=mod_ann,
                    insert_only=True,
                )
                self.assertEqual(db.get_sample("b_live_00")["status"], "REVIEWED")

                # Keep `db` open (simulating active annotator server in another terminal!) while compiling `phase4_v3`!
                synth_dir = root / "mini_synth"
                run_all_v3_synthesis(synth_dir, scale_factor=0.04)

                out_v3 = root / "phase4_v3_out"
                rep = compile_phase4_v3_dataset(
                    out_dir=out_v3,
                    db_path=db_path,
                    synth_dir=synth_dir,
                    longtail_dir=root / "empty_lt",
                    v2_dir=root / "empty_v2",
                    min_val_pos_gate=1,
                )
                self.assertTrue(rep["zero_video_leakage_verified"])
                self.assertGreaterEqual(rep["totals"]["boards_6x5_train"] + rep["totals"]["boards_6x5_val"], 12)
                self.assertTrue((out_v3 / "boards_6x5_train.npz").is_file())
                self.assertTrue((out_v3 / "badge_micro_train.npz").is_file())
                self.assertTrue((out_v3 / "icon_digits_train.npz").is_file())
                self.assertTrue((out_v3 / "enemy_strips_manifest.json").is_file())
            finally:
                db.close()


if __name__ == "__main__":
    unittest.main()
