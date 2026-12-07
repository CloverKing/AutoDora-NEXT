"""
Unit Tests for Three-Game Pure-Viewport Cleaning & Cumulative Corpus Lake
=========================================================================
Verifies:
  1. Strict 3-game isolation (`tos` / `pad0` / `pad_classic`) & cross-game title firewall.
  2. Permanent video-level `split_locks` & `lock_group_as_golden` zero-leakage guarantees.
  3. Cross-batch `video_id` & perceptual `dHash` deduplication.
  4. Cleanliness gates (low-res, blurry, dark transition, bright banner occlusion rejection).
  5. Pure-game viewport cropping & QA grid generation + human review event persistence.
"""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

import numpy as np

from ml.tools.clean_game_viewport import (
    ViewportGeometry,
    build_viewport_qa_grid,
    check_viewport_cleanliness,
    compute_laplacian_sharpness,
    dhash64_hex,
    is_authentic_title,
)
from ml.tools.corpus_registry import CorpusRegistry, hamming_hex64


class TestThreeGameCorpusLake(unittest.TestCase):
    def test_cross_game_title_firewall(self) -> None:
        self.assertTrue(is_authentic_title("tos", "神魔之塔 災厄級 通關 6x8"))
        self.assertFalse(is_authentic_title("tos", "パズドラゼロ EX10 周回"))

        self.assertTrue(is_authentic_title("pad0", "パズドラゼロ EX7 攻略"))
        self.assertFalse(is_authentic_title("pad0", "パズドラ 新凶兆 攻略"))  # classic P&D blocked from pad0
        self.assertFalse(is_authentic_title("pad0", "神魔之塔 地獄級"))

        self.assertTrue(is_authentic_title("pad_classic", "パズドラ 新凶兆 7x6 攻略"))
        self.assertFalse(is_authentic_title("pad_classic", "パズドラゼロ EX10"))
        self.assertFalse(is_authentic_title("pad_classic", "神魔之塔 十封王"))

    def test_cleanliness_gates_reject_blur_dark_lowres_and_white_banners(self) -> None:
        rng = np.random.default_rng(7)
        sharp_board = rng.integers(30, 225, size=(320, 384, 3), dtype=np.uint8)
        ok, reason, sharp = check_viewport_cleanliness(sharp_board, sharp_board, cell_px=64.0)
        self.assertTrue(ok, f"Expected clean textured board to pass, got {reason}")
        self.assertGreater(sharp, 100.0)

        # Low-res cell_px < 42 rejected
        ok_lr, r_lr, _ = check_viewport_cleanliness(sharp_board, sharp_board, cell_px=34.0)
        self.assertFalse(ok_lr)
        self.assertIn("low_res", r_lr)

        # Dark transition frame rejected
        dark = np.full((320, 384, 3), 8, dtype=np.uint8)
        ok_dk, r_dk, _ = check_viewport_cleanliness(dark, dark, cell_px=64.0)
        self.assertFalse(ok_dk)
        self.assertEqual(r_dk, "dark_or_flat_transition")

        # Bright white banner occlusion rejected
        banner = sharp_board.copy()
        banner[:180, :, :] = 250
        ok_bn, r_bn, _ = check_viewport_cleanliness(banner, banner, cell_px=64.0)
        self.assertFalse(ok_bn)
        self.assertEqual(r_bn, "white_banner_occlusion")

        # Uniform blurry gradient rejected
        grad = np.tile(np.linspace(60, 180, 384, dtype=np.uint8)[None, :, None], (320, 1, 3))
        ok_bl, r_bl, _ = check_viewport_cleanliness(grad, grad, cell_px=64.0)
        self.assertFalse(ok_bl)
        self.assertIn("blurry", r_bl)

    def test_registry_isolation_split_locks_dedup_and_review_events(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with CorpusRegistry("pad0", lake_root=root) as reg:
                reg.register_batch("b1", "youtube", "unit test batch")
                reg.register_source("src1", "b1", "youtube", video_id="YT_ABC12345", title="PAD0 EX7", layout="landscape")
                self.assertTrue(reg.has_video_id("YT_ABC12345"))
                self.assertFalse(reg.has_video_id("YT_UNKNOWN"))

                rng = np.random.default_rng(11)
                img = rng.integers(0, 255, size=(128, 128, 3), dtype=np.uint8)
                dh = dhash64_hex(img)

                sp1 = reg.register_asset(
                    asset_id="pad0__b1__000",
                    batch_id="b1",
                    group_id="youtube:YT_ABC12345",
                    source_id="src1",
                    layout="landscape",
                    cols=7,
                    rows=6,
                    dhash_board=dh,
                    sharpness=compute_laplacian_sharpness(img),
                    cell_px=68.0,
                )
                # Repeated lookup of same group MUST keep identical locked split
                sp2 = reg.assign_or_get_split("youtube:YT_ABC12345", preferred_split="val" if sp1 == "train" else "train")
                self.assertEqual(sp1, sp2)

                # Near-duplicate lookup finds exact same board hash
                dup_id = reg.find_near_duplicate(dh, field="dhash_board", max_hamming=3, group_id="youtube:YT_ABC12345")
                self.assertEqual(dup_id, "pad0__b1__000")
                self.assertEqual(hamming_hex64(dh, dh), 0)

                # Recording human review + pinning to golden permanently locks group_id to golden_holdout!
                ev = reg.record_review(
                    asset_id="pad0__b1__000",
                    verdict="fix",
                    model_version="pad0_board_v1",
                    notes="Fixed 1 cloud cell",
                    correction={"cell_0": {"cloud": True}},
                    pin_golden=True,
                )
                self.assertTrue(ev["pinned_golden"])
                self.assertEqual(reg.assign_or_get_split("youtube:YT_ABC12345"), "golden_holdout")

                audit = reg.audit_summary()
                self.assertTrue(audit["zero_video_leakage_verified"])
                self.assertEqual(audit["total_assets"], 1)
                self.assertEqual(audit["pinned_golden"], 1)
                self.assertEqual(audit["by_layout"]["landscape"], 1)
                self.assertEqual(audit["by_grid"]["7x6"], 1)
                self.assertEqual(audit["by_review"]["fix"], 1)

            # Verify QA grid renders cleanly to WebP
            raw = np.zeros((720, 1280, 3), dtype=np.uint8)
            geom = ViewportGeometry(
                game="pad0",
                layout="landscape",
                cols=6,
                rows=5,
                viewport_box=(0, 0, 1280, 720),
                board_box=(640, 80, 1240, 580),
                hud_box=(0, 0, 636, 720),
                cell_px=100.0,
                confidence=0.95,
            )
            qa_p = build_viewport_qa_grid([(raw, geom, "test_landscape")], root / "qa.webp")
            self.assertIsNotNone(qa_p)
            assert qa_p is not None
            self.assertTrue(qa_p.is_file())


if __name__ == "__main__":
    unittest.main()
