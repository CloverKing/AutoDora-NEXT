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
from ml.tools.v3_annotator.exporter import export_v3_golden_dataset, export_verified_v4_dataset
from ml.tools.v3_annotator.ref_atlas import ReferenceIconAtlas
from ml.tools.v3_annotator.schema_v3 import (
    ENEMY_ICON_V3_CLASSES,
    ENEMY_ICON_V4_CLASSES,
    cell_dict_to_47_vec,
    cell_dict_to_47_vec_and_mask,
    cell_dict_to_68_vec_and_mask,
    cell_dict_to_pad_vec_and_mask,
    lint_and_normalize_board,
    lint_and_normalize_raw_scene,
    lint_and_normalize_strip,
    make_default_board_annotation,
    make_default_raw_scene_annotation,
    preview_parse_popup_lines,
    vec_47_to_cell_dict,
    vec_68_to_cell_dict,
)
from ml.tools.v3_annotator.server import create_workbench_server
from ml.verified_gate import VerifiedDatasetGateError, require_verified_dataset_gate


class TestV3AnnotatorSuite(unittest.TestCase):
    def test_v3_schema_and_lint_rules(self) -> None:
        self.assertEqual(len(ENEMY_ICON_V3_CLASSES), 42)
        self.assertEqual(len(ENEMY_ICON_V4_CLASSES), 43)
        self.assertIn("ICON_VOID_MARK", ENEMY_ICON_V4_CLASSES)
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
                        ("ICON", "ICON_VOID_MARK"),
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

    def test_v4_two_stage_raw_crop_approval_68dim_pad_export_and_verified_gate(self) -> None:
        with tempfile.TemporaryDirectory(prefix="v4_wb_gate_") as tmp:
            root = Path(tmp)
            db = AnnotatorDB(root / "v4_wb.sqlite")
            try:
                # 1) Verify V4 68-dim & P&D 21/25-dim schema vectors + new V4 extra states
                c68 = make_default_board_annotation(6, 5)["cells"][0]
                c68["element"] = "FIRE"
                c68["hazards"] = ["STICKY_CORROSION", "FLAME_TERRAIN", "BLESSED_SHIELD"]
                c68["corner_mark"] = "VOID_MARK"
                v68, m68 = cell_dict_to_68_vec_and_mask(c68)
                self.assertEqual(len(v68), 68)
                self.assertEqual(len(m68), 68)
                rt68 = vec_68_to_cell_dict(v68)
                self.assertEqual(rt68["element"], "FIRE")
                self.assertIn("STICKY_CORROSION", rt68["hazards"])
                self.assertIn("FLAME_TERRAIN", rt68["hazards"])
                self.assertEqual(rt68["corner_mark"], "VOID_MARK")

                v_pad0, _ = cell_dict_to_pad_vec_and_mask({"element": "POISON", "hazards": ["LOCKED", "ROULETTE"]}, game="pad0")
                v_padc, _ = cell_dict_to_pad_vec_and_mask({"element": "JAMMER", "hazards": ["SUPER_BLIND", "NAIL"]}, game="pad_classic")
                self.assertEqual(len(v_pad0), 21)
                self.assertEqual(len(v_padc), 25)

                # 2) Enqueue a Stage-1 RAW_SCENE + an unverified AUTO_GREEN board (must be blocked by export_v4!)
                raw_a = root / "raw_xm15_a.png"
                raw_b = root / "raw_xm15_b.png"
                Image.fromarray(np.full((1200, 540, 3), 90, dtype=np.uint8)).save(raw_a)
                Image.fromarray(np.full((1200, 540, 3), 92, dtype=np.uint8)).save(raw_b)
                raw_ann = make_default_raw_scene_annotation(
                    game="tos",
                    cols=6,
                    rows=5,
                    board_box_norm=[0.0, 0.54, 1.0, 0.935],
                    team_bar_box_norm=[0.0, 0.43, 1.0, 0.51],
                    enemy_hud_box_norm=[0.04, 0.08, 0.96, 0.42],
                )
                norm_raw, r_errs, _ = lint_and_normalize_raw_scene(raw_ann)
                self.assertEqual(r_errs, [])
                db.upsert_prelabeled_sample(
                    sample_id="raw_tos_01",
                    kind="RAW_SCENE",
                    video_id="vid_tos_01",
                    source_dataset="phone_pull",
                    dimension="t=1.2s",
                    title="Raw ToS Frame",
                    cols=6,
                    rows=5,
                    media_a_path=str(raw_a),
                    media_b_path=str(raw_b),
                    annotation=norm_raw,
                    game="tos",
                )

                # Unverified AUTO_GREEN board (must NEVER leak into V4 verified export!)
                unver_ann = make_default_board_annotation(6, 5)
                for c in unver_ann["cells"]:
                    c["element"] = "WOOD"
                db.upsert_prelabeled_sample(
                    sample_id="unverified_auto_green_01",
                    kind="BOARD_PAIR",
                    video_id="vid_unver_99",
                    source_dataset="legacy_pseudo",
                    dimension="pseudo",
                    title="Unverified Pseudo Board",
                    cols=6,
                    rows=5,
                    media_a_path=str(raw_a),
                    media_b_path=str(raw_b),
                    triage_tier="GREEN",
                    uncertainty_score=0.02,
                    annotation=unver_ann,
                    game="tos",
                )

                # 3) Approve Stage-1 RAW_SCENE -> spawns Stage-2 PENDING children (crop_verified=1, label_verified=0)
                v4_out = root / "verified_v4_out"
                srv = create_workbench_server(db, host="127.0.0.1", port=0, v4_export_dir=v4_out, extra_media_roots=[root])
                port = srv.server_address[1]
                th = threading.Thread(target=srv.serve_forever, daemon=True)
                th.start()
                try:
                    # Also check V4 reference artwork endpoint for newly added V4 extra states
                    for extra_id in ("STICKY_CORROSION", "FLAME_TERRAIN", "BARRIER_TERRAIN"):
                        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/ref_icon?group=HAZARD&id={extra_id}") as r_ic:
                            self.assertEqual(r_ic.status, 200)
                            self.assertGreater(len(r_ic.read()), 200)

                    req_app = urllib.request.Request(
                        f"http://127.0.0.1:{port}/api/raw_scene/raw_tos_01/approve",
                        data=json.dumps({"annotation": norm_raw, "run_prelabel": False}).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    with urllib.request.urlopen(req_app) as resp:
                        app_res = json.loads(resp.read().decode("utf-8"))
                        self.assertTrue(app_res["ok"])
                        self.assertEqual(len(app_res["spawned_children"]), 2)

                    child_board = db.get_sample("raw_tos_01__board")
                    child_hud = db.get_sample("raw_tos_01__hud")
                    assert child_board is not None and child_hud is not None
                    self.assertTrue(child_board["crop_verified"])
                    self.assertFalse(child_board["label_verified"])
                    self.assertEqual(child_board["status"], "PENDING")

                    # Before Stage-2 human review, export_verified_v4_dataset MUST export 0 samples & gate MUST block!
                    cert_empty = export_verified_v4_dataset(db, v4_out)
                    self.assertEqual(cert_empty["total_verified_samples"], 0)
                    self.assertEqual(cert_empty["unverified_samples_included"], 0)
                    self.assertGreaterEqual(cert_empty["skipped_unverified_samples"], 3)
                    with self.assertRaises(VerifiedDatasetGateError):
                        require_verified_dataset_gate(v4_out, game="tos", required_kind="BOARD_PAIR")

                    # 4) Complete Stage-2 human label review on ToS board (+ TeamBar buoy #3) & HUD strip + a P&D 0 board
                    b_ann = child_board["annotation"]
                    b_ann["starting_buoy_col"] = 3
                    for c in b_ann["cells"]:
                        c["element"] = "WATER"
                    b_ann["cells"][0]["hazards"] = ["FLAME_TERRAIN"]
                    b_ann["cells"][0]["corner_mark"] = "VOID_MARK"
                    db.save_sample_annotation("raw_tos_01__board", b_ann, status="REVIEWED")

                    h_ann = child_hud["annotation"]
                    h_ann["is_exhaustive"] = True
                    h_ann["boxes"] = [
                        {
                            "class_id": "ICON_L_SHAPE",
                            "bbox_norm": [0.15, 0.20, 0.25, 0.38],
                            "elem_mask": [1, 0, 0, 0, 0, 0],
                            "has_digit": False,
                        },
                        {
                            "class_id": "ICON_EXACT_COMBO",
                            "bbox_norm": [0.30, 0.20, 0.42, 0.38],
                            "elem_mask": [0, 0, 0, 0, 0, 0],
                            "has_digit": True,
                            "digit_op": "=",
                            "digit_value": 7,
                            "digit_unit": "COM",
                        },
                    ]
                    db.save_sample_annotation("raw_tos_01__hud", h_ann, status="REVIEWED")

                    pad_ann = make_default_board_annotation(6, 5)
                    pad_ann["game"] = "pad0"
                    for c in pad_ann["cells"]:
                        c["element"] = "DARK"
                    pad_ann["cells"][1]["hazards"] = ["LOCKED", "ROULETTE"]
                    db.upsert_prelabeled_sample(
                        sample_id="pad0_b_01",
                        kind="BOARD_PAIR",
                        video_id="vid_pad0_01",
                        source_dataset="phone_pull",
                        dimension="pad0",
                        title="PAD0 Board",
                        cols=6,
                        rows=5,
                        media_a_path=child_board["media_a_path"],
                        media_b_path=child_board["media_b_path"],
                        annotation=pad_ann,
                        game="pad0",
                        crop_verified=1,
                        force_pending=True,
                    )
                    db.save_sample_annotation("pad0_b_01", pad_ann, status="REVIEWED")

                    # 5) Export via `/api/export_v4` and verify certificate + training gate PASS!
                    req_exp4 = urllib.request.Request(
                        f"http://127.0.0.1:{port}/api/export_v4",
                        data=b"{}",
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    with urllib.request.urlopen(req_exp4) as resp:
                        exp4_res = json.loads(resp.read().decode("utf-8"))
                        self.assertTrue(exp4_res["ok"])
                        cert = exp4_res["certificate"]
                        # Strictly 3 human-reviewed samples; unverified AUTO_GREEN board MUST remain excluded!
                        self.assertEqual(cert["total_verified_samples"], 3)
                        self.assertEqual(cert["unverified_samples_included"], 0)
                        self.assertEqual(cert["skipped_unverified_samples"], 1)
                        self.assertEqual(cert["tos_boards_6x5"]["total"], 1)
                        self.assertEqual(cert["tos_enemy_strips_v4"], 1)
                        self.assertEqual(cert["tos_icon_digits_v4"]["total"], 2)
                        self.assertEqual(cert["pad0_boards"]["6x5"]["total"], 1)

                    # Verify Fix #1: compact team_bar_idx & icon_digits_{train,val}.npz load cleanly in V4 trainers!
                    from ml.train_badge_micro_v4 import _BoardSplitPool
                    from ml.train_board_master_v4 import V4PureRealBoardDataset

                    b_npz = next(v4_out.glob("boards_6x5_verified_v4_*.npz"))
                    with np.load(b_npz, allow_pickle=False) as d_b:
                        self.assertIn("team_bar_idx", d_b.files)
                        self.assertEqual(int(d_b["team_bar_idx"][0]), 0)
                    ds_bm = V4PureRealBoardDataset(b_npz, rows=5, augment=False)
                    self.assertEqual(len(ds_bm), 1)
                    self.assertEqual(int(ds_bm.tb_idx[0]), 0)
                    pool_micro = _BoardSplitPool(b_npz, rows=5)
                    self.assertEqual(int(pool_micro.tbi[0]), 0)

                    d_npz = next(v4_out.glob("icon_digits_*.npz"))
                    with np.load(d_npz, allow_pickle=False) as d_dig:
                        self.assertEqual(tuple(d_dig["images"].shape[1:]), (48, 64, 3))
                        self.assertIn(7, d_dig["digit_value"].tolist())

                    gate_tos = require_verified_dataset_gate(v4_out, game="tos", required_kind="BOARD_PAIR")
                    gate_hud = require_verified_dataset_gate(v4_out, game="tos", required_kind="UPPER_STRIP")
                    gate_pad0 = require_verified_dataset_gate(v4_out, game="pad0", required_kind="BOARD_PAIR")
                    self.assertTrue(gate_tos["verified_only"])
                    self.assertTrue(gate_hud["verified_only"])
                    self.assertTrue(gate_pad0["verified_only"])
                    # pad_classic has 0 verified boards -> gate must block pad_classic until annotated!
                    with self.assertRaises(VerifiedDatasetGateError):
                        require_verified_dataset_gate(v4_out, game="pad_classic", required_kind="BOARD_PAIR")
                finally:
                    srv.shutdown()
                    srv.server_close()
            finally:
                db.close()

    def test_three_game_sequential_gates_special_zones_and_v15_icons(self) -> None:
        with tempfile.TemporaryDirectory(prefix="v4_seq_gate_") as tmp:
            root = Path(tmp)
            db = AnnotatorDB(root / "seq.sqlite")
            try:
                raw_img = root / "raw_scene.png"
                Image.fromarray(np.full((1200, 540, 3), 85, dtype=np.uint8)).save(raw_img)

                # 1) Insert unverified dirty `crop_verified=0` boards/strips/popups + patches (must be 100% blocked!)
                dirty_ann = make_default_board_annotation(6, 5)
                dirty_ann["cells"][0]["race"] = "GOD"
                db.upsert_prelabeled_sample(
                    sample_id="dirty_unapproved_board",
                    kind="BOARD_PAIR",
                    video_id="v_dirty",
                    source_dataset="legacy",
                    dimension="legacy",
                    title="Dirty Legacy Board",
                    cols=6,
                    rows=5,
                    media_a_path=str(raw_img),
                    annotation=dirty_ann,
                    game="tos",
                    crop_verified=0,
                )
                db.replace_patch_items([{
                    "patch_id": "dirty_patch_01",
                    "sample_id": "dirty_unapproved_board",
                    "cell_idx": 0,
                    "cluster_id": 0,
                    "target_group": "RACE",
                    "pred_label": "GOD",
                    "confidence": 0.9,
                }])

                # 2) Verify `overlays_uncertain` masks V4 terrain extra dims while preserving per-orb hazards
                c_test = make_default_board_annotation(6, 5)["cells"][0]
                c_test["element"] = "WATER"
                c_test["hazards"] = ["ELECTRIFIED", "MIASMA"]
                c_test["overlays_uncertain"] = True
                v68, m68 = cell_dict_to_68_vec_and_mask(c_test)
                self.assertEqual(m68[47], 1.0)  # BLESSED_SHIELD (per-orb) stays supervised
                self.assertEqual(m68[50], 0.0)  # MIASMA (V4 terrain) masked out!

                v4_out = root / "v4_exp"
                srv = create_workbench_server(db, host="127.0.0.1", port=0, v4_export_dir=v4_out, extra_media_roots=[root])
                port = srv.server_address[1]
                th = threading.Thread(target=srv.serve_forever, daemon=True)
                th.start()
                try:
                    # 3) Check `/api/schema` 3-game workflows & deduplicated palettes
                    with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/schema") as r_sc:
                        sc = json.loads(r_sc.read().decode("utf-8"))
                        self.assertEqual([g["id"] for g in sc["games"]], ["tos", "pad0", "pad_classic"])
                        self.assertEqual(len(sc["variants"]), 4)
                        self.assertEqual(len(sc["tos_orb_hazards"]), 19)
                        self.assertIn("UNMATCHABLE", [h["id"] for h in sc["tos_orb_hazards"]])
                        self.assertEqual(len(sc["tos_terrains"]), 20)
                        self.assertIn("HIGANBANA_TERRAIN", [t["id"] for t in sc["tos_terrains"]])
                        self.assertEqual([t["id"] for t in sc["tos_terrains"] if "PUZZLE" in t["id"]], ["PUZZLE"])
                        burst_spec = next(x for x in sc["enemy_icons_ui"] if x["ui_id"] == "ICON_ELEM_BURST")
                        self.assertTrue(burst_spec["hot"])
                        for g_id in ("tos", "pad0", "pad_classic"):
                            wf = sc["game_workflows"][g_id]
                            self.assertEqual(wf["main_steps"][0]["mode"], "CROP")
                            self.assertEqual(wf["main_steps"][1]["mode"], "RAW")
                            for sp in wf["special_tabs"]:
                                self.assertTrue(sp["prereq"])
                                self.assertIn("what", sp["spec"])
                                self.assertIn("gate", sp["spec"])

                    # 3b) Pre-Stage-0 SOURCE_CROP end-to-end: uncropped 16:9 image -> human crop -> exact Stage-0 RAW_SCENE -> cascade reject
                    full_16x9 = root / "yt_sidebar_16x9.png"
                    canvas = np.full((540, 960, 3), 210, dtype=np.uint8)  # bright pink-ish sidebars
                    canvas[:, 288:672] = np.array([34, 48, 72], dtype=np.uint8)  # centered 384x540 game viewport
                    Image.fromarray(canvas).save(full_16x9)
                    req_ing = urllib.request.Request(
                        f"http://127.0.0.1:{port}/api/ingest_raw",
                        data=json.dumps({
                            "paths": [str(full_16x9)],
                            "game": "tos",
                            "origin": "youtube_download",
                            "stage": "source_crop",
                        }).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    with urllib.request.urlopen(req_ing) as r_ing:
                        ing_res = json.loads(r_ing.read().decode("utf-8"))
                        self.assertTrue(ing_res["ok"])
                        self.assertEqual(ing_res["enqueued_source_crops"], 1)
                    with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/samples?kind=SOURCE_CROP&game=tos&crop_verified_only=0") as r_sc_q:
                        sc_items = json.loads(r_sc_q.read().decode("utf-8"))["items"]
                        self.assertEqual(len(sc_items), 1)
                        crop_sid = sc_items[0]["sample_id"]
                    # Approve exact human viewport_box_norm=[0.30, 0.0, 0.70, 1.0] -> exact 384x540 Stage-0 RAW_SCENE
                    crop_s = db.get_sample(crop_sid)
                    assert crop_s is not None
                    crop_ann = crop_s["annotation"]
                    crop_ann["viewport_box_norm"] = [0.30, 0.0, 0.70, 1.0]
                    req_ca = urllib.request.Request(
                        f"http://127.0.0.1:{port}/api/source_crop/{urllib.parse.quote(crop_sid)}/approve",
                        data=json.dumps({"annotation": crop_ann}).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    with urllib.request.urlopen(req_ca) as r_ca:
                        ca_res = json.loads(r_ca.read().decode("utf-8"))
                        self.assertTrue(ca_res["ok"])
                        self.assertEqual(ca_res["cropped_size"], [384, 540])
                        self.assertEqual(len(ca_res["spawned_raw_scenes"]), 1)
                        spawned_raw_sid = ca_res["spawned_raw_scenes"][0]
                    raw_child = db.get_sample(spawned_raw_sid)
                    assert raw_child is not None
                    self.assertEqual(raw_child["parent_raw_id"], crop_sid)
                    with Image.open(raw_child["media_a_path"]) as im_chk:
                        self.assertEqual(im_chk.size, (384, 540))
                    # Rejecting SOURCE_CROP cascades rejection to spawned RAW_SCENE child
                    db.save_sample_annotation(crop_sid, crop_ann, status="REJECTED")
                    self.assertEqual(db.get_sample(spawned_raw_sid)["status"], "REJECTED")
                    # SOURCE_CROP must never leak into verified_v4 training export
                    cert_sc = export_verified_v4_dataset(db, root / "v4_sc_check")
                    self.assertEqual(cert_sc["total_verified_samples"], 0)

                    # 4) Dirty `crop_verified=0` board & patch MUST NOT appear in `/api/samples` or `/api/clusters`!
                    with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/samples?kind=BOARD_PAIR&game=tos") as r_bs:
                        bs = json.loads(r_bs.read().decode("utf-8"))
                        self.assertEqual(bs["total"], 0)
                    with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/clusters?game=tos&group=RACE") as r_cl:
                        cl = json.loads(r_cl.read().decode("utf-8"))
                        self.assertEqual(cl["total"], 0)

                    # 5) Enqueue & approve a Stage-0 RAW_SCENE -> unlocks Stage-1 BOARD & Special Cluster, then reject RAW_SCENE -> cascades revocation!
                    raw_ann = make_default_raw_scene_annotation(game="tos", cols=6, rows=5, has_popup=True)
                    db.upsert_prelabeled_sample(
                        sample_id="raw_seq_01",
                        kind="RAW_SCENE",
                        video_id="v_seq_01",
                        source_dataset="phone_pull",
                        dimension="t=1s",
                        title="Seq Test",
                        cols=6,
                        rows=5,
                        media_a_path=str(raw_img),
                        media_b_path=str(raw_img),
                        annotation=raw_ann,
                        game="tos",
                    )
                    req_app = urllib.request.Request(
                        f"http://127.0.0.1:{port}/api/raw_scene/raw_seq_01/approve",
                        data=json.dumps({"annotation": raw_ann, "run_prelabel": False}).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    with urllib.request.urlopen(req_app) as r_ap:
                        self.assertTrue(json.loads(r_ap.read().decode("utf-8"))["ok"])

                    with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/samples?kind=BOARD_PAIR&game=tos") as r_bs2:
                        self.assertEqual(json.loads(r_bs2.read().decode("utf-8"))["total"], 1)
                    with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/team_bar_crop?sample_id=raw_seq_01__board") as r_tb:
                        self.assertEqual(r_tb.status, 200)
                        self.assertGreater(len(r_tb.read()), 100)

                    # Cascade rejection when Stage-0 raw scene is later rejected (and hidden from default status=ALL queue)
                    db.save_sample_annotation("raw_seq_01", raw_ann, status="REJECTED")
                    with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/samples?kind=BOARD_PAIR&game=tos") as r_bs3:
                        self.assertEqual(json.loads(r_bs3.read().decode("utf-8"))["total"], 0)
                    with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/samples?kind=RAW_SCENE&game=tos&status=ALL") as r_rs_hide:
                        rs_ids = [it["sample_id"] for it in json.loads(r_rs_hide.read().decode("utf-8"))["items"]]
                        self.assertNotIn("raw_seq_01", rs_ids)

                    # Default status=ALL queue must prioritize PENDING (even AMBER/GREEN) ahead of REVIEWED (even RED)
                    for sid_q, tier_q, st_q in (("raw_rev_red", "RED", "REVIEWED"), ("raw_pend_amber", "AMBER", "PENDING")):
                        db.upsert_prelabeled_sample(
                            sample_id=sid_q,
                            kind="RAW_SCENE",
                            video_id="vid_queue_order",
                            source_dataset="unit_test",
                            dimension="raw_scene",
                            title=sid_q,
                            cols=6,
                            rows=5,
                            media_a_path=str(raw_img),
                            media_b_path=str(raw_img),
                            triage_tier=tier_q,
                            uncertainty_score=0.9 if tier_q == "RED" else 0.5,
                            annotation=make_default_raw_scene_annotation("tos", 6, 5),
                            game="tos",
                        )
                        if st_q == "REVIEWED":
                            db.save_sample_annotation(sid_q, make_default_raw_scene_annotation("tos", 6, 5), status="REVIEWED")
                    with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/samples?kind=RAW_SCENE&game=tos&status=ALL") as r_rs_ord:
                        ord_ids = [it["sample_id"] for it in json.loads(r_rs_ord.read().decode("utf-8"))["items"]]
                        self.assertLess(ord_ids.index("raw_pend_amber"), ord_ids.index("raw_rev_red"))

                    # 6) Verify fixed ToS marks, unified submodes, and P&D 0 / Classic P&D icons
                    for grp, iid in (
                        ("MARK", "SCORCH_MARK"),
                        ("MARK", "WEATHER_OMEN"),
                        ("RACE", "NONE"),
                        ("SPECIAL", "TEAM_BUOY"),
                        ("OVERLAY", "PUZZLE_STRICT"),
                        ("OVERLAY", "PUZZLE_DUAL_2"),
                        ("OVERLAY", "TRAFFIC_START_GO"),
                        ("OVERLAY", "TRAFFIC_END_STOP"),
                        ("OVERLAY", "MIASMA"),
                        ("OVERLAY", "MUD_SWAMP"),
                        ("OVERLAY", "HIGANBANA_TERRAIN"),
                        ("PAD_ELEMENT", "POISON"),
                        ("PAD_ELEMENT", "BOMB"),
                        ("PAD_FLAG", "SUPER_BLIND"),
                        ("PAD_FLAG", "NAIL"),
                        ("PAD_FLAG", "COMBO_DROP"),
                        ("HAZARD", "UNMATCHABLE"),
                        ("SKILL_SUB", "UNMATCHABLE"),
                        ("PAD_FLAG", "UNMATCHABLE"),
                    ):
                        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/ref_icon?group={grp}&id={iid}") as ric:
                            self.assertEqual(ric.status, 200)
                            self.assertGreater(len(ric.read()), 180)

                    # 7) Verify complete 128-item audited enemy skill catalog (102 board + 26 non-board; 99 board previews)
                    with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/schema") as r_sc2:
                        sc2 = json.loads(r_sc2.read().decode("utf-8"))
                        self.assertEqual(len(sc2["enemy_icon_categories"]), 8)
                        self.assertEqual(len(sc2["enemy_icons_ui"]), 128)
                        ui_by_id = {it["ui_id"]: it for it in sc2["enemy_icons_ui"]}
                        ui_ids = set(ui_by_id.keys())
                        # Must include all 7 newly audited official items + core retained items
                        for must_id in (
                            "UI_MIN_FIRST_COMBO",
                            "UI_WAVE1_THREE_Q_ORBS",
                            "UI_FORBID_RACE_ORB",
                            "UI_ELEM_START_ORB",
                            "UI_FOG_TERRAIN",
                            "UI_SEALED_CHAIN_ORB",
                            "ENC_086_BLESSING_LAW",
                            "ICON_ANTI_FIRST_WAVE",
                            "UI_ANTI_FIRST_COUNTER",
                            "UI_ANTI_FW_BROKEN_SHIELD",
                            "UI_QUESTION_ORB_HINT",
                            "UI_CLEAR_ALL_FRAME",
                            "UI_LOCKED_ORB_SHIELD",
                            "UI_WAVE1_SAME_DOUBLE_Q",
                            "ENC_084_STS_WEAK",
                            "ENC_020_PCT_DEFENSE",
                            "ENC_075_IMMUNE",
                            "ENC_062_RECOVERY_REVERSAL",
                            "RACE_SHIELD_GOD",
                            "RACE_SHIELD_MACHINA",
                            "ENC_019_POWER_MARK",
                            "ENC_068_YIN_QI",
                            "ENC_072_THUNDER_QI",
                            "UI_MARK_SCORCH",
                            "UI_MARK_CHASE",
                            "UI_MARK_GAZE",
                            "UI_MARK_WEATHER",
                            "UI_BLOOD_LOCK_HINT",
                            "ENC_044_BARRIER",
                            "ENC_080_MUD_SWAMP",
                        ):
                            self.assertIn(must_id, ui_ids)
                        # Must exclude all 20 deleted/merged legacy UI items
                        for banned_id in (
                            "UI_PUZZLE_STRICT",
                            "UI_RACE_PUZZLE",
                            "ICON_FORBID_CROSS",
                            "ICON_SQUARE_2X2",
                            "ICON_SQUARE_3X3",
                            "ICON_COLUMN_CLEAR",
                            "UI_EXACT_COMBO_STAR",
                            "ICON_ODD_EVEN_COMBO",
                            "UI_SIX_ELEMENTS",
                            "UI_CLEAR_ALL_VORTEX",
                            "ICON_MAX_ELEM_ORBS",
                            "ICON_ORB_GROUP_SIZE",
                            "UI_ENCHANTED_ORB_SHIELD",
                            "UI_ORB_PROT_SILVER",
                            "ICON_FORBID_ALL",
                            "ICON_RACE_SHIELD",
                            "UI_BURNING_TRAIL_LAVA",
                            "ICON_TERRAIN_HAZARD_HINT",
                            "ICON_LUMINOUS",
                            "UI_MAGIC_ORB_HINT",
                        ):
                            self.assertNotIn(banned_id, ui_ids)
                        # Verify key schema modifier upgrades
                        self.assertTrue(ui_by_id["ICON_THREE_ELEMENTS"]["elem"])
                        self.assertTrue(ui_by_id["ICON_PUZZLE"]["race"])
                        self.assertTrue(ui_by_id["UI_FORBID_RACE_ORB"]["race"])
                        self.assertEqual(ui_by_id["UI_FROZEN_HINT"]["subtype_kind"], "FREEZE_4")
                        self.assertEqual(ui_by_id["ICON_FROZEN_PETRIFIED_HINT"]["subtype_kind"], "PETRIFY_3")
                        self.assertEqual(ui_by_id["UI_COAGULATED_HINT"]["subtype_kind"], "COAG_3")
                        # Exact preview counts: 99 with board preview, 29 without (26 non-board + 3 pure HUD)
                        self.assertEqual(sum(1 for it in sc2["enemy_icons_ui"] if it.get("has_board_preview")), 99)
                        self.assertEqual(sum(1 for it in sc2["enemy_icons_ui"] if it.get("is_non_board_neg")), 26)
                        tips_map = sc2["visual_tips"]
                        for it in sc2["enemy_icons_ui"]:
                            uid = it["ui_id"]
                            # 100% of all 128 cards must have detailed non-placeholder Chinese skill descriptions!
                            tip_txt = tips_map.get(f"ICON:{uid}", "")
                            self.assertGreater(len(tip_txt), 25, f"Missing detailed tip for {uid}")
                            self.assertNotIn("官方敌技状态栏图标：", tip_txt)
                            with urllib.request.urlopen(
                                f"http://127.0.0.1:{port}/api/ref_icon?group=ICON&id={uid}"
                            ) as ric_e:
                                self.assertEqual(ric_e.status, 200)
                                self.assertGreater(len(ric_e.read()), 180)
                            # 100% of all 99 has_board_preview cards must render a crisp ICON_BOARD right-hand preview!
                            if it.get("has_board_preview", False):
                                with urllib.request.urlopen(
                                    f"http://127.0.0.1:{port}/api/ref_icon?group=ICON_BOARD&id={uid}"
                                ) as ric_b:
                                    self.assertEqual(ric_b.status, 200)
                                    self.assertGreater(len(ric_b.read()), 180)

                    # Verify `/dossier` interactive encyclopedia page & JSON endpoint return HTTP 200
                    with urllib.request.urlopen(f"http://127.0.0.1:{port}/dossier") as r_dos:
                        self.assertEqual(r_dos.status, 200)
                        dos_html = r_dos.read().decode("utf-8")
                        self.assertIn("128 项正式生效", dos_html)
                    with urllib.request.urlopen(f"http://127.0.0.1:{port}/dossier/json") as r_djson:
                        self.assertEqual(r_djson.status, 200)
                        djson = json.loads(r_djson.read().decode("utf-8"))
                        self.assertEqual(djson["total_active"], 128)
                        self.assertEqual(djson["total_retired_or_merged"], 20)

                    norm_s, s_err, _ = lint_and_normalize_strip({
                        "is_exhaustive": True,
                        "boxes": [
                            {
                                "class_id": "ICON_RACE_SHIELD",
                                "ui_id": "RACE_SHIELD_GOD",
                                "race_shield": "GOD",
                                "bbox_norm": [0.10, 0.15, 0.18, 0.28],
                            },
                            {
                                "class_id": "HARD_NEG_MONSTER_PART",
                                "ui_id": "ENC_020_PCT_DEFENSE",
                                "is_hard_negative": True,
                                "bbox_norm": [0.22, 0.15, 0.30, 0.28],
                            },
                            {
                                "class_id": "ICON_FORBID_ALL",
                                "ui_id": "UI_FORBID_RACE_ORB",
                                "race_shield": "DRAGON",
                                "bbox_norm": [0.34, 0.15, 0.42, 0.28],
                            },
                            {
                                "class_id": "ICON_PUZZLE",
                                "ui_id": "UI_RACE_PUZZLE",
                                "race_shield": "ELF",
                                "bbox_norm": [0.46, 0.15, 0.54, 0.28],
                            },
                            {
                                "class_id": "ICON_FROZEN_PETRIFIED_HINT",
                                "ui_id": "UI_FROZEN_HINT",
                                "hazard_subtype": "ICE_SEALED_2",
                                "bbox_norm": [0.58, 0.15, 0.66, 0.28],
                            },
                        ],
                    })
                    self.assertEqual(s_err, [])
                    self.assertEqual(norm_s["boxes"][0]["race_shield"], "GOD")
                    self.assertEqual(norm_s["boxes"][0]["race_idx"], 1)
                    self.assertEqual(norm_s["boxes"][0]["fine_skill_id"], "RACE_SHIELD_GOD")
                    self.assertTrue(norm_s["boxes"][1]["is_hard_negative"])
                    self.assertEqual(norm_s["boxes"][1]["fine_skill_id"], "ENC_020_PCT_DEFENSE")
                    self.assertEqual(norm_s["boxes"][2]["race_shield"], "DRAGON")
                    self.assertEqual(norm_s["boxes"][2]["race_idx"], 5)
                    # Deprecated UI_RACE_PUZZLE alias maps cleanly to ICON_PUZZLE while preserving race_shield!
                    self.assertEqual(norm_s["boxes"][3]["ui_id"], "ICON_PUZZLE")
                    self.assertEqual(norm_s["boxes"][3]["race_shield"], "ELF")
                    self.assertEqual(norm_s["boxes"][3]["race_idx"], 6)
                    self.assertEqual(norm_s["boxes"][4]["hazard_subtype"], "ICE_SEALED_2")

                    # Verify Stage 1 4-state freeze & 1..3-tier petrify/coagulated metadata roundtrip
                    sub_ann = make_default_board_annotation(6, 5)
                    sub_ann["cells"][0]["hazards"] = ["ICE_SEALED"]
                    sub_ann["cells"][0]["freeze_turns_left"] = 2
                    sub_ann["cells"][1]["hazards"] = ["PETRIFIED"]
                    sub_ann["cells"][1]["petrify_layers"] = 3
                    sub_ann["cells"][2]["hazards"] = ["COAGULATED"]
                    sub_ann["cells"][2]["coag_layers"] = 2
                    sub_norm, sub_err, _ = lint_and_normalize_board(sub_ann, game="tos")
                    self.assertEqual(sub_err, [])
                    self.assertEqual(sub_norm["cells"][0]["freeze_turns_left"], 2)
                    self.assertEqual(sub_norm["cells"][1]["petrify_layers"], 3)
                    self.assertEqual(sub_norm["cells"][2]["coag_layers"], 2)

                    # 8) Verify zero duplicate action controls, CSS Grid zoom containment, full terrain visual pills & disagreement auto-clear
                    repo_static = Path(__file__).resolve().parents[1] / "tools" / "v3_annotator" / "static"
                    html_txt = (repo_static / "index.html").read_text(encoding="utf-8")
                    css_txt = (repo_static / "styles.css").read_text(encoding="utf-8")
                    js_txt = (repo_static / "app.js").read_text(encoding="utf-8")
                    for banned_dup in ("btnRawApprove", "btnRawReject", "chkRawClear", "chkValidBoard", "btnMarkCleanNeg", "inpQuickDigit", "selDigitOp", "selDigitUnit"):
                        self.assertNotIn(banned_dup, html_txt)
                    self.assertIn("minmax(0, 1fr)", css_txt)
                    for req_js in ("OVL_SHORT", "MARK_SHORT", "dismissCellDisagreement", 'ovs.includes("SHATTERED")', 'ovs.includes("STORM")', 'ovs.includes("BLACK_HOLE")', 'ovs.includes("END_FORBIDDEN_BLOODBATH")'):
                        self.assertIn(req_js, js_txt)

                    self.assertIn("btnFlagDoubt", html_txt)
                    self.assertIn('value="FLAGGED"', html_txt)

                    # Verify FLAGGED (`❓ 存疑待查`) saves draft safely, filters by status=FLAGGED, and NEVER leaks into export_verified_v4_dataset!
                    db.upsert_prelabeled_sample(
                        sample_id="b_flagged_doubt",
                        kind="BOARD_PAIR",
                        video_id="vid_flagged_01",
                        source_dataset="unit_test",
                        dimension="board",
                        title="Flagged Doubt Test",
                        cols=6,
                        rows=5,
                        media_a_path=str(raw_img),
                        media_b_path=str(raw_img),
                        annotation=make_default_board_annotation(6, 5),
                        game="tos",
                        crop_verified=1,
                    )
                    fl_res = db.save_sample_annotation("b_flagged_doubt", make_default_board_annotation(6, 5), status="FLAGGED")
                    self.assertTrue(fl_res["ok"])
                    self.assertEqual(fl_res["sample"]["status"], "FLAGGED")
                    self.assertTrue(fl_res["sample"]["crop_verified"])
                    self.assertFalse(fl_res["sample"]["label_verified"])
                    with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/samples?kind=BOARD_PAIR&game=tos&status=FLAGGED") as r_fl:
                        fl_items = json.loads(r_fl.read().decode("utf-8"))["items"]
                        self.assertEqual([x["sample_id"] for x in fl_items], ["b_flagged_doubt"])

                    # Saving a board as REVIEWED must clear AI prelabel `disagreement_indices`
                    db.upsert_prelabeled_sample(
                        sample_id="b_dis_clear",
                        kind="BOARD_PAIR",
                        video_id="vid_dis_clear",
                        source_dataset="unit_test",
                        dimension="board",
                        title="Disagreement Clear Test",
                        cols=6,
                        rows=5,
                        media_a_path=str(raw_img),
                        media_b_path=str(raw_img),
                        disagreement_indices=[7, 22],
                        annotation=make_default_board_annotation(6, 5),
                        game="tos",
                        crop_verified=1,
                    )
                    self.assertEqual(db.get_sample("b_dis_clear")["disagreement_indices"], [7, 22])
                    unm_ann = make_default_board_annotation(6, 5)
                    unm_ann["cells"][9]["element"] = "HEART"
                    unm_ann["cells"][9]["hazards"] = ["UNMATCHABLE"]
                    unm_ann["cells"][10]["element"] = "WATER"
                    unm_ann["cells"][10]["hazards"] = ["HIGANBANA_TERRAIN"]
                    unm_norm, unm_err, _ = lint_and_normalize_board(unm_ann, game="tos")
                    self.assertEqual(unm_err, [])
                    self.assertIn("UNMATCHABLE", unm_norm["cells"][9]["hazards"])
                    self.assertIn("HIGANBANA_TERRAIN", unm_norm["cells"][10]["hazards"])
                    db.save_sample_annotation("b_dis_clear", unm_norm, status="REVIEWED")
                    self.assertEqual(db.get_sample("b_dis_clear")["disagreement_indices"], [])
                    exp_res = export_verified_v4_dataset(db, root / "v4_unm_exp")
                    self.assertEqual(exp_res["total_verified_samples"], 1)
                    npz_files = list((root / "v4_unm_exp").glob("boards_6x5_verified_v4_*.npz"))
                    self.assertGreaterEqual(len(npz_files), 1)
                    exported_sids = []
                    for nf in npz_files:
                        with np.load(nf) as d_s:
                            exported_sids.extend(str(x) for x in d_s["sample_ids"].tolist())
                    self.assertIn("b_dis_clear", exported_sids)
                    self.assertNotIn("b_flagged_doubt", exported_sids)
                    with np.load(npz_files[0]) as d_unm:
                        self.assertIn("unmatchable_label", d_unm.files)
                        self.assertIn("higanbana_label", d_unm.files)
                        self.assertEqual(float(d_unm["unmatchable_label"][0, 9]), 1.0)
                        self.assertEqual(float(d_unm["higanbana_label"][0, 10]), 1.0)
                finally:
                    srv.shutdown()
                    srv.server_close()
            finally:
                db.close()

    def test_dossier_integrity_and_141_audit_migration_idempotency(self) -> None:
        from collections import Counter
        from ml.tools.v3_annotator.enemy_skill_dossier_data import build_dossier_records, validate_dossier_integrity
        from ml.tools.v3_annotator.migrate_enemy_icon_141_audit import migrate_strip_annotation

        errs = validate_dossier_integrity(verify_code_symbols=False)
        self.assertEqual(errs, [], f"Dossier integrity errors: {errs}")
        bundle = build_dossier_records()
        self.assertEqual(bundle["total_active"], 128)
        self.assertEqual(bundle["total_board_relevant"], 102)
        self.assertEqual(bundle["total_non_board"], 26)
        self.assertEqual(bundle["total_with_board_preview"], 99)
        self.assertEqual(bundle["total_retired_or_merged"], 20)

        # Verify key migration rescues + idempotency on synthetic DB records
        c1: Counter[str] = Counter()
        ann_in = {
            "schema_version": 4,
            "boxes": [
                {
                    "class_id": "HARD_NEG_MONSTER_PART",
                    "ui_id": "ENC_020_PCT_DEFENSE",
                    "is_hard_negative": True,
                    "bbox_norm": [0.1, 0.1, 0.2, 0.2],
                },
            ],
        }
        out1, ch1 = migrate_strip_annotation("raw__tos__AutoDora_20261203_111402_be46c646__s000__hud", "REVIEWED", ann_in, c1)
        self.assertTrue(ch1)
        self.assertEqual(out1["boxes"][0]["class_id"], "ICON_ORB_PROTECTION")
        self.assertEqual(out1["boxes"][0]["ui_id"], "ICON_ORB_PROTECTION")
        self.assertFalse(out1["boxes"][0]["is_hard_negative"])

        c2: Counter[str] = Counter()
        out2, ch2 = migrate_strip_annotation("raw__tos__AutoDora_20261203_111402_be46c646__s000__hud", "REVIEWED", out1, c2)
        self.assertFalse(ch2)
        self.assertEqual(sum(c2.values()), 0)


if __name__ == "__main__":
    unittest.main()
