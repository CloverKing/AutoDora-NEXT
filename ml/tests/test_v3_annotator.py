"""
End-to-end unit & HTTP integration tests for `ml.tools.v3_annotator` (Phase 4 V3 Step 1).
"""

from __future__ import annotations

import json
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path

import numpy as np
from PIL import Image

from ml.tools.v3_annotator.db import AnnotatorDB
from ml.tools.v3_annotator.exporter import export_v3_golden_dataset
from ml.tools.v3_annotator.ref_atlas import ReferenceIconAtlas
from ml.tools.v3_annotator.schema_v3 import (
    ENEMY_ICON_V3_CLASSES,
    cell_dict_to_47_vec,
    cell_dict_to_47_vec_and_mask,
    lint_and_normalize_board,
    lint_and_normalize_strip,
    make_default_board_annotation,
    preview_parse_popup_lines,
    vec_47_to_cell_dict,
)
from ml.tools.v3_annotator.server import create_workbench_server


class TestV3AnnotatorSuite(unittest.TestCase):
    def test_v3_schema_and_lint_rules(self) -> None:
        self.assertEqual(len(ENEMY_ICON_V3_CLASSES), 42)
        self.assertIn("ICON_FULL_BOARD_CLEAR", ENEMY_ICON_V3_CLASSES)
        self.assertIn("ICON_CLEAR_ALL_ELEMENT", ENEMY_ICON_V3_CLASSES)
        self.assertIn("ICON_FORBID_CROSS", ENEMY_ICON_V3_CLASSES)
        self.assertIn("ICON_SQUARE_3X3", ENEMY_ICON_V3_CLASSES)

        ann = make_default_board_annotation(6, 5)
        ann["cells"][0]["element"] = "LIGHT"
        ann["cells"][0]["race"] = "MACHINA"
        ann["cells"][0]["variant"] = "ENCHANTED"  # Decoupled: Enchanted + Machina + Blessed Shield coexist!
        ann["cells"][0]["hazards"] = ["BLESSED_SHIELD"]
        ann["cells"][0]["corner_mark"] = "VOID_MARK"
        ann["cells"][1]["element"] = "FIRE"
        ann["cells"][1]["overlays"] = ["PUZZLE"]  # Single-cell puzzle -> warning

        norm, errors, warnings = lint_and_normalize_board(ann)
        self.assertEqual(errors, [])
        self.assertEqual(norm["cells"][0]["variant"], "ENCHANTED")
        self.assertEqual(norm["cells"][0]["race"], "MACHINA")
        self.assertEqual(norm["cells"][0]["hazards"], ["BLESSED_SHIELD"])
        self.assertEqual(norm["cells"][0]["corner_mark"], "VOID_MARK")
        self.assertTrue(any("1 格拼图框" in w for w in warnings))

        v47 = cell_dict_to_47_vec(norm["cells"][0])
        self.assertEqual(len(v47), 47)
        rt = vec_47_to_cell_dict(v47)
        self.assertEqual(rt["element"], "LIGHT")
        self.assertEqual(rt["race"], "MACHINA")
        self.assertEqual(rt["variant"], "ENCHANTED")

        # Verify partial-label `UNCERTAIN` mask & whole-cell `ignore_cell` mask
        unc_cell = copy_cell = dict(norm["cells"][0])
        copy_cell["variant"] = "UNCERTAIN"
        copy_cell["hazards_uncertain"] = True
        _, mask_partial = cell_dict_to_47_vec_and_mask(copy_cell)
        self.assertEqual(sum(mask_partial[1:10]), 9.0)    # Element known -> mask 1.0
        self.assertEqual(sum(mask_partial[10:14]), 0.0)   # Variant UNCERTAIN -> mask 0.0
        self.assertEqual(sum(mask_partial[14:22]), 8.0)   # Race GOD known -> mask 1.0
        self.assertEqual(sum(mask_partial[22:39]), 0.0)   # Hazards UNCERTAIN -> mask 0.0

        ign_cell = dict(norm["cells"][0])
        ign_cell["ignore_cell"] = True
        _, mask_ign = cell_dict_to_47_vec_and_mask(ign_cell)
        self.assertEqual(sum(mask_ign), 0.0)              # Entire cell masked out -> 0.0!

        # EMPTY + ENCHANTED must trigger a hard lint error
        bad = make_default_board_annotation(6, 5)
        bad["cells"][3]["element"] = "EMPTY"
        bad["cells"][3]["variant"] = "ENCHANTED"
        _, errs_bad, _ = lint_and_normalize_board(bad)
        self.assertGreaterEqual(len(errs_bad), 1)

        # Strip lint & Top-8 enforcement
        strip_ann = {
            "is_clean_negative": True,
            "boxes": [
                {
                    "class_id": "ICON_MIN_COMBO",
                    "bbox_norm": [0.2, 0.1, 0.3, 0.25],
                    "elem_mask": [1, 0, 0, 0, 0, 0],
                    "has_digit": True,
                    "digit_op": ">=",
                    "digit_value": "8",
                    "digit_unit": "COM",
                }
            ],
        }
        s_norm, s_errs, s_warns = lint_and_normalize_strip(strip_ann)
        self.assertEqual(s_errs, [])
        self.assertFalse(s_norm["is_clean_negative"])
        self.assertEqual(s_norm["boxes"][0]["digit_value"], 8)
        self.assertGreaterEqual(len(s_warns), 1)

        # Popup live regex preview ignores greyed-out bypassed skills
        chips = preview_parse_popup_lines([
            {"text": "【7連擊盾】需要達成 7 連擊或以上才會對敵人造成攻擊傷害", "is_greyed": True},
            {"text": "【首消全水盾】首批消除所有水符石才會造成傷害", "is_greyed": False},
        ])
        chip_ids = [c["chipId"] for c in chips]
        self.assertNotIn("min_combo", chip_ids)
        self.assertTrue(len(chip_ids) >= 1)

    def test_db_undo_propagate_cluster_and_zero_leak_export(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            db = AnnotatorDB(root / "test.sqlite")
            try:
                # Create synthetic media across 6 distinct videos so both train & val get populated
                for v_idx in range(6):
                    vid = f"vid_test_{v_idx:02d}"
                    pa = root / f"{vid}_a.webp"
                    pb = root / f"{vid}_b.webp"
                    Image.fromarray(np.full((320, 384, 3), 40 + v_idx * 20, dtype=np.uint8)).save(pa)
                    Image.fromarray(np.full((320, 384, 3), 45 + v_idx * 20, dtype=np.uint8)).save(pb)

                    for p_i in range(2):
                        sid = f"b_{vid}_{p_i}"
                        ann = make_default_board_annotation(6, 5)
                        for ci in range(30):
                            ann["cells"][ci]["element"] = "WATER"
                        if p_i == 0:
                            ann["cells"][5]["variant"] = "RACE"
                            ann["cells"][5]["race"] = "GOD"
                        db.upsert_prelabeled_sample(
                            sample_id=sid,
                            kind="BOARD_PAIR",
                            video_id=vid,
                            source_dataset="unit_test",
                            dimension="03_race_beast",
                            title=f"Test Video {vid}",
                            cols=6,
                            rows=5,
                            media_a_path=str(pa),
                            media_b_path=str(pb),
                            triage_tier="RED" if p_i == 0 else "GREEN",
                            uncertainty_score=0.85 if p_i == 0 else 0.04,
                            annotation=ann,
                        )
                    db.replace_patch_items([
                        {
                            "patch_id": "p_00",
                            "sample_id": "b_vid_test_00_1",
                            "cell_idx": 2,
                            "cluster_id": 0,
                            "target_group": "RACE",
                            "pred_label": "BEAST",
                            "confidence": 0.8,
                        }
                    ])

                # Add an upper strip with a digit badge box
                ps = root / "strip_00.webp"
                Image.fromarray(np.full((288, 512, 3), 80, dtype=np.uint8)).save(ps)
                db.upsert_prelabeled_sample(
                    sample_id="s_vid_test_00",
                    kind="UPPER_STRIP",
                    video_id="vid_test_00",
                    source_dataset="unit_test",
                    dimension="09_icons",
                    title="Strip Test",
                    cols=1,
                    rows=1,
                    media_a_path=str(ps),
                    triage_tier="RED",
                    uncertainty_score=0.9,
                    annotation={
                        "schema_version": 3,
                        "is_clean_negative": False,
                        "boxes": [
                            {
                                "class_id": "ICON_MIN_COMBO",
                                "is_hard_negative": False,
                                "bbox_norm": [0.25, 0.15, 0.35, 0.32],
                                "elem_mask": [0, 0, 0, 0, 0, 0],
                                "is_strict": False,
                                "is_enchanted": False,
                                "has_digit": True,
                                "digit_op": ">=",
                                "digit_value": 7,
                                "digit_unit": "COM",
                            }
                        ],
                    },
                )
                db.save_sample_annotation(
                    "s_vid_test_00",
                    db.get_sample("s_vid_test_00")["annotation"],
                    status="REVIEWED",
                )

                # Test Save + Undo + Redo
                s0 = db.get_sample("b_vid_test_00_0")
                assert s0 is not None
                mod_ann = s0["annotation"]
                mod_ann["cells"][0]["element"] = "FIRE"
                res_save = db.save_sample_annotation("b_vid_test_00_0", mod_ann, status="REVIEWED")
                self.assertTrue(res_save["ok"])
                self.assertEqual(db.get_sample("b_vid_test_00_0")["annotation"]["cells"][0]["element"], "FIRE")

                res_undo = db.undo_or_redo("b_vid_test_00_0", "UNDO")
                self.assertTrue(res_undo["ok"])
                self.assertEqual(res_undo["sample"]["annotation"]["cells"][0]["element"], "WATER")

                res_redo = db.undo_or_redo("b_vid_test_00_0", "REDO")
                self.assertTrue(res_redo["ok"])
                self.assertEqual(res_redo["sample"]["annotation"]["cells"][0]["element"], "FIRE")

                # Test 1-click Cluster Thumbnail Wall batch assign writeback
                b_res = db.batch_assign_patches(["p_00"], "RACE", "BEAST")
                self.assertEqual(b_res["updated_patches"], 1)
                self.assertEqual(db.get_sample("b_vid_test_00_1")["annotation"]["cells"][2]["race"], "BEAST")

                # Test same-video race propagation
                p_res = db.propagate_video_race("b_vid_test_00_0", "MACHINA")
                self.assertTrue(p_res["ok"])
                self.assertEqual(db.get_sample("b_vid_test_00_1")["annotation"]["cells"][2]["race"], "MACHINA")

                # Test Live HTTP Server & Export API
                exp_dir = root / "exported_v3"
                srv = create_workbench_server(db, host="127.0.0.1", port=0, export_dir=exp_dir, extra_media_roots=[root])
                port = srv.server_address[1]
                th = threading.Thread(target=srv.serve_forever, daemon=True)
                th.start()
                try:
                    with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/stats") as resp:
                        st = json.loads(resp.read().decode("utf-8"))
                        self.assertEqual(st["total_samples"], 13)

                    # Verify `/api/ref_icon` serves valid 112x112 WebP images across on-board orbs, terrains, skill_sub & 42 icons
                    for grp, iid in (
                        ("ELEMENT", "WATER"),
                        ("RACE", "GOD"),
                        ("RACE", "MACHINA"),
                        ("SKILL_SUB", "MACHINA"),
                        ("HAZARD", "BLESSED_SHIELD"),
                        ("HAZARD", "MUSIC_ORB"),
                        ("HAZARD", "PETRIFIED"),
                        ("HAZARD", "BLOOD_THORN"),
                        ("MARK", "VOID_MARK"),
                        ("MARK", "POWER_MARK"),
                        ("SKILL_SUB", "VOID_MARK"),
                        ("SKILL_SUB", "POWER_MARK"),
                        ("OVERLAY", "PUZZLE"),
                        ("SKILL_SUB", "PUZZLE"),
                        ("ICON", "ICON_PUZZLE"),
                        ("SPECIAL", "IGNORE_CELL"),
                    ):
                        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/ref_icon?group={grp}&id={iid}") as resp:
                            self.assertEqual(resp.status, 200)
                            self.assertEqual(resp.headers.get("Content-Type"), "image/webp")
                            raw_webp = resp.read()
                            self.assertGreater(len(raw_webp), 200)

                    # Verify zero-asset fallback mode works cleanly when `backups/` is absent
                    fallback_atlas = ReferenceIconAtlas(repo_root=root / "empty_repo", cache_dir=root / "fb_cache")
                    fb_bytes = fallback_atlas.get_icon_webp("HAZARD", "ELECTRIFIED")
                    self.assertGreater(len(fb_bytes), 200)

                    req = urllib.request.Request(
                        f"http://127.0.0.1:{port}/api/export",
                        data=b'{"include_auto_green": true}',
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    with urllib.request.urlopen(req) as resp:
                        exp_payload = json.loads(resp.read().decode("utf-8"))
                        self.assertTrue(exp_payload["ok"])
                        summ = exp_payload["summary"]
                        self.assertTrue(summ["zero_video_leakage_verified"])
                        # 6 AUTO_GREEN + 1 REVIEWED = 7 verified boards (5 unreviewed RED PENDING excluded!)
                        self.assertEqual(summ["boards_6x5"]["total"], 7)
                        self.assertGreaterEqual(summ["badge_micro_patches_count"], 1)
                        self.assertEqual(summ["icon_digit_patches_count"], 1)
                finally:
                    srv.shutdown()
                    srv.server_close()
            finally:
                db.close()


if __name__ == "__main__":
    unittest.main()
