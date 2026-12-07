"""
Unit tests for standardized 3-game user media ingestion & region separation pipeline
(`ml/tools/ingest_user_game_media.py`).
"""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import tempfile
import unittest

import numpy as np
from PIL import Image, ImageDraw

from ml.tools import ingest_user_game_media as ing


class TestIngestUserGameMedia(unittest.TestCase):
    def test_cleanliness_classifier_separates_clean_game_vs_autodora_drawer_and_modals(self) -> None:
        rng = np.random.default_rng(42)
        clean_board = rng.integers(45, 220, size=(320, 384, 3), dtype=np.uint8)
        clean_hud = rng.integers(50, 235, size=(448, 768, 3), dtype=np.uint8)
        b_ok, h_ok, b_rsn, h_rsn = ing._classify_region_cleanliness(clean_board, clean_hud)
        self.assertTrue(b_ok, b_rsn)
        self.assertTrue(h_ok, h_rsn)

        # Simulated AutoDora dark-slate floating drawer covering upper HUD (flat navy chrome)
        drawer_hud = np.full((448, 768, 3), (28, 36, 54), dtype=np.uint8)
        b_ok2, h_ok2, _, h_rsn2 = ing._classify_region_cleanliness(clean_board, drawer_hud)
        self.assertFalse(h_ok2)
        self.assertEqual(h_rsn2, "autodora_drawer_overlay")
        # Dense board-editor panel also marks board_editor_overlay
        self.assertFalse(b_ok2)

        # Simulated active-skill dark modal covering center of board
        modal_board = clean_board.copy()
        modal_board[:240, 40:340] = (24, 26, 32)
        b_ok3, h_ok3, b_rsn3, _ = ing._classify_region_cleanliness(modal_board, clean_hud)
        self.assertFalse(b_ok3)
        self.assertEqual(b_rsn3, "skill_modal_overlay")
        self.assertFalse(h_ok3)

        # Simulated light-theme AutoDora white floating drawer covering upper HUD
        light_drawer_hud = np.full((448, 768, 3), (242, 244, 248), dtype=np.uint8)
        _, h_ok4, _, h_rsn4 = ing._classify_region_cleanliness(clean_board, light_drawer_hud)
        self.assertFalse(h_ok4)
        self.assertEqual(h_rsn4, "autodora_light_drawer_overlay")

        # Simulated Android home-screen smooth wallpaper when board detector fell back (used_fallback_geom=True)
        smooth_wallpaper = np.full((320, 384, 3), (70, 128, 86), dtype=np.uint8)
        b_ok5, h_ok5, b_rsn5, h_rsn5 = ing._classify_region_cleanliness(
            smooth_wallpaper, clean_hud, used_fallback_geom=True
        )
        self.assertFalse(b_ok5)
        self.assertFalse(h_ok5)
        self.assertEqual(b_rsn5, "no_game_board_detected")
        self.assertEqual(h_rsn5, "no_game_board_detected")

    def test_screenshot_ingestion_separates_board_and_enemy_hud_for_all_three_games(self) -> None:
        rng = np.random.default_rng(7)
        tmp_dir = Path(tempfile.mkdtemp(prefix="test_ingest_media_"))
        created_dirs: list[Path] = []
        try:
            for game in ("tos", "pad0", "pad_classic"):
                img_path = tmp_dir / f"sample_{game}.png"
                # Rich synthetic texture simulating a portrait phone screenshot (1080x2340)
                arr = rng.integers(55, 225, size=(1080, 540, 3), dtype=np.uint8)
                Image.fromarray(arr).save(img_path)

                orig_raw = ing.GAME_RAW_DIRS[game]
                ing.GAME_RAW_DIRS[game] = tmp_dir / f"raw_{game}"
                wb_db = tmp_dir / "wb_test.sqlite"
                try:
                    res = ing.ingest_user_game_media(
                        input_path=img_path,
                        game=game,
                        origin="chat_attachment",
                        note="unit_test_synthetic",
                        register_corpus=False,
                        enqueue_workbench=True,
                        workbench_db_path=wb_db,
                    )
                finally:
                    ing.GAME_RAW_DIRS[game] = orig_raw

                staging = Path(res["staging_dir"])
                created_dirs.append(staging)
                self.assertTrue((staging / "manifest.json").is_file())
                manifest = json.loads((staging / "manifest.json").read_text(encoding="utf-8"))
                self.assertEqual(manifest["game"], game)
                self.assertEqual(manifest["clean_boards"], 1)
                self.assertEqual(manifest["clean_enemy_huds"], 1)
                self.assertEqual(manifest["enqueued_workbench_raw_scenes"], 1)
                sc = manifest["scenes"][0]
                self.assertTrue(Path(sc["board_a_path"]).is_file())
                self.assertTrue(Path(sc["board_b_path"]).is_file())
                self.assertTrue(Path(sc["hud_path"]).is_file())
                if game == "tos":
                    self.assertTrue(Path(sc["team_a_path"]).is_file())
                    with Image.open(sc["hud_path"]) as im_h:
                        self.assertEqual(im_h.size, (768, 448))
                self.assertIn("boards", manifest["qa_sheets"])
                self.assertIn("enemy_huds", manifest["qa_sheets"])
                self.assertTrue(Path(manifest["qa_sheets"]["boards"]).is_file())
                self.assertTrue(Path(manifest["qa_sheets"]["enemy_huds"]).is_file())
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)
            for d in created_dirs:
                shutil.rmtree(d, ignore_errors=True)

    def test_youtube_and_web_download_origin_firewall_and_raw_cleanup(self) -> None:
        rng = np.random.default_rng(19)
        tmp_dir = Path(tempfile.mkdtemp(prefix="test_ingest_web_"))
        created_dirs: list[Path] = []
        try:
            img_path = tmp_dir / "yt_tos_clip.png"
            arr = rng.integers(55, 225, size=(1080, 540, 3), dtype=np.uint8)
            Image.fromarray(arr).save(img_path)

            # Cross-game title firewall must reject a P&D title under game='tos'
            with self.assertRaises(ValueError):
                ing.ingest_user_game_media(
                    input_path=img_path,
                    game="tos",
                    origin="youtube_download",
                    title="パズドラゼロ 新降臨攻略",
                    video_id="BAD_PAD0_ID",
                    register_corpus=False,
                )

            # Authentic ToS YouTube download with delete_raw_after_ingest=True deletes raw temp file
            # while keeping clean separated boards/, enemy_huds/, manifest.json, and QA sheets!
            res = ing.ingest_user_game_media(
                input_path=img_path,
                game="tos",
                origin="youtube_download",
                source_url="https://www.youtube.com/watch?v=DemoTosVid11",
                video_id="DemoTosVid11",
                title="神魔之塔 斯庫爾德 水L字限盾 攻略",
                delete_raw_after_ingest=True,
                register_corpus=False,
            )
            staging = Path(res["staging_dir"])
            created_dirs.append(staging)
            self.assertFalse(img_path.exists(), "Temporary downloaded raw media must be removed when delete_raw_after_ingest=True")
            manifest = json.loads((staging / "manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["origin"], "youtube_download")
            self.assertEqual(manifest["video_id"], "DemoTosVid11")
            self.assertEqual(manifest["source_url"], "https://www.youtube.com/watch?v=DemoTosVid11")
            self.assertTrue(manifest["raw_deleted_after_ingest"])
            self.assertEqual(manifest["clean_boards"], 1)
            self.assertEqual(manifest["clean_enemy_huds"], 1)
            self.assertTrue(Path(manifest["scenes"][0]["board_a_path"]).is_file())
            self.assertTrue(Path(manifest["scenes"][0]["hud_path"]).is_file())
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)
            for d in created_dirs:
                shutil.rmtree(d, ignore_errors=True)

    def test_autodora_orb_dot_screenshot_is_filtered_before_workbench_enqueue(self) -> None:
        rng = np.random.default_rng(31)
        tmp_dir = Path(tempfile.mkdtemp(prefix="test_ingest_ad_dots_"))
        created_dirs: list[Path] = []
        try:
            # 540x960 (16:9 portrait): ToS fallback board box is (0, 496, 540, 946) -> cell=90px
            arr = rng.integers(45, 195, size=(960, 540, 3), dtype=np.uint8)
            im = Image.fromarray(arr)
            dr = ImageDraw.Draw(im)
            palette = [(33, 150, 243), (244, 67, 54), (76, 175, 80), (255, 214, 0), (156, 39, 176), (236, 64, 122)]
            for r in range(5):
                for c in range(6):
                    cx = c * 90 + 13
                    cy = 496 + r * 90 + 13
                    dr.ellipse((cx - 11, cy - 11, cx + 11, cy + 11), fill=(6, 6, 8))
                    dr.ellipse((cx - 9, cy - 9, cx + 9, cy + 9), fill=palette[(r * 6 + c) % len(palette)])
            img_path = tmp_dir / "polluted_tos_dots.png"
            im.save(img_path)

            orig_raw = ing.GAME_RAW_DIRS["tos"]
            ing.GAME_RAW_DIRS["tos"] = tmp_dir / "raw_tos"
            wb_db = tmp_dir / "wb_dots.sqlite"
            try:
                res = ing.ingest_user_game_media(
                    input_path=img_path,
                    game="tos",
                    origin="chat_attachment",
                    register_corpus=False,
                    enqueue_workbench=True,
                    workbench_db_path=wb_db,
                )
            finally:
                ing.GAME_RAW_DIRS["tos"] = orig_raw

            staging = Path(res["staging_dir"])
            created_dirs.append(staging)
            manifest = json.loads((staging / "manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["clean_boards"], 0)
            self.assertEqual(manifest["enqueued_workbench_raw_scenes"], 0)
            self.assertTrue(manifest["scenes"][0]["board_reason"].startswith("autodora_"))
            self.assertEqual(manifest["scenes"][0]["board_a_path"], "")
            self.assertTrue(Path(manifest["scenes"][0]["ui_audit_path"]).is_file())
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)
            for d in created_dirs:
                shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
