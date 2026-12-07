"""
Unit & end-to-end tests for the duration-adaptive Two-Pass Smart Video Sampler
(`ml/tools/smart_video_sampler.py`) across micro clips (`<12s`), medium phone runs (`1~4m`),
and long YouTube/web videos (`15~60m+`).
"""

from __future__ import annotations

from pathlib import Path
import subprocess
import tempfile
import unittest

import numpy as np
from PIL import Image, ImageDraw

from ml.tools.clean_game_viewport import resolve_ffmpeg
from ml.tools.smart_video_sampler import (
    SamplingPlan,
    VideoStreamInfo,
    _select_plateau_timestamps,
    select_sampling_plan,
    smart_extract_video_pairs,
)


class TestSmartVideoSampler(unittest.TestCase):
    def test_five_tier_duration_and_origin_plans_cover_full_timeline(self) -> None:
        p_micro = select_sampling_plan(6.5, origin="phone_pull")
        self.assertEqual(p_micro.tier, "T1_micro_clip")
        self.assertGreaterEqual(p_micro.scan_fps, 4.0)
        self.assertEqual(p_micro.max_pairs, 8)

        p_short = select_sampling_plan(35.0, origin="chat_attachment")
        self.assertEqual(p_short.tier, "T2_short_clip")
        self.assertEqual(p_short.max_pairs, 18)

        p_med = select_sampling_plan(180.0, origin="phone_pull")
        self.assertEqual(p_med.tier, "T3_medium_run")
        self.assertEqual(p_med.max_pairs, 32)

        p_long_yt = select_sampling_plan(600.0, origin="youtube_download")
        self.assertEqual(p_long_yt.tier, "T4_long_video")
        self.assertEqual(p_long_yt.scan_fps, 1.0)
        self.assertEqual(p_long_yt.max_pairs, 44)

        # 40-minute (2400s) YouTube stream: scan_fps scales to ~0.50 Hz (~1200 frames) covering 100% of video!
        p_ultra = select_sampling_plan(2400.0, origin="youtube_download")
        self.assertEqual(p_ultra.tier, "T5_ultra_long_video")
        self.assertAlmostEqual(p_ultra.scan_fps * 2400.0, 1200.0, delta=15.0)
        self.assertEqual(p_ultra.max_pairs, 60)

        # Explicit user override is respected
        p_ovr = select_sampling_plan(600.0, origin="web_download", max_pairs_override=25)
        self.assertEqual(p_ovr.max_pairs, 25)

    def test_long_video_diversity_selection_preserves_every_distinct_wave_and_popup(self) -> None:
        rng = np.random.default_rng(123)
        # Simulate a 20-minute (1200s @ 0.5fps = 600 frames) 16:9 YouTube video with static sidebars,
        # 10 distinct enemy waves (each lasting ~100s with many static turns), plus 2 popups!
        n = 240
        th, tw = 144, 256
        thumbs = np.zeros((n, th, tw, 3), dtype=np.uint8)
        # Static sidebars left [0:80] and right [176:256]
        thumbs[:, :, :80, :] = 32
        thumbs[:, :, 176:, :] = 32

        for w_idx in range(8):
            s = w_idx * 30
            e = s + 30
            # Unique enemy HUD pattern per wave
            hud_pat = rng.integers(40, 230, size=(1, int(th * 0.40), 96, 3), dtype=np.uint8)
            thumbs[s:e, 8 : 8 + hud_pat.shape[1], 80:176, :] = hud_pat
            # 2 distinct board turns per wave separated by 3 frames of swipe motion
            b1 = rng.integers(35, 240, size=(1, 64, 96, 3), dtype=np.uint8)
            b2 = rng.integers(35, 240, size=(1, 64, 96, 3), dtype=np.uint8)
            thumbs[s : s + 12, 74:138, 80:176, :] = b1
            for m in range(s + 12, s + 16):
                thumbs[m, 74:138, 80:176, :] = rng.integers(0, 255, size=(64, 96, 3), dtype=np.uint8)
            thumbs[s + 16 : e, 74:138, 80:176, :] = b2

        # Inject a 2-frame ToS dark long-press enemy popup at frames 58..59
        thumbs[58:60, :, 80:176, :] = 35
        thumbs[58:60, int(th * 0.34) : int(th * 0.64), 92:164, :] = 22
        thumbs[58:60, int(th * 0.42) : int(th * 0.44), 100:155, :] = 225  # bright text line

        ts = np.arange(n, dtype=np.float64) * 2.0
        info = VideoStreamInfo(duration_s=480.0, width=1920, height=1080, fps=60.0)
        plan = SamplingPlan(tier="T4_long_video", duration_s=480.0, scan_fps=0.5, trim_start_s=0.0, trim_end_s=0.0, max_pairs=11)

        chosen_ts, rep = _select_plateau_timestamps(ts, thumbs, "tos", info, plan)
        self.assertEqual(len(chosen_ts), 11)
        self.assertGreaterEqual(rep["distinct_waves_est"], 7)
        self.assertGreaterEqual(rep["popup_plateaus"], 1)
        # Popup around t=116s must be preserved!
        self.assertTrue(any(114.0 <= t <= 120.0 for t in chosen_ts), chosen_ts)
        # Chronological ordering preserved
        self.assertEqual(chosen_ts, sorted(chosen_ts))

    def test_end_to_end_mp4_skips_motion_blur_dedups_idle_and_catches_short_popup(self) -> None:
        ffmpeg = resolve_ffmpeg()
        with tempfile.TemporaryDirectory(prefix="smart_vid_e2e_") as tmp:
            root = Path(tmp)
            frames_dir = root / "frames"
            frames_dir.mkdir()
            rng = np.random.default_rng(7)

            # Build a 6.0-second 10fps (60 frames) 270x480 portrait video:
            # - 0.0..2.0s (f 0..19): Static Turn 1 (should pick ~1 pair, NOT 5 duplicates!)
            # - 2.0..3.0s (f 20..29): Fast swipe/combo explosion chaos (should SKIP!)
            # - 3.0..4.0s (f 30..39): Brief 1.0s ToS dark enemy skill popup (should CATCH!)
            # - 4.0..6.0s (f 40..59): Static Turn 2 with new enemy & new board (should CATCH!)
            board1 = rng.integers(40, 235, size=(210, 270, 3), dtype=np.uint8)
            hud1 = rng.integers(50, 220, size=(170, 270, 3), dtype=np.uint8)
            board2 = rng.integers(40, 235, size=(210, 270, 3), dtype=np.uint8)
            hud2 = rng.integers(50, 220, size=(170, 270, 3), dtype=np.uint8)

            for fi in range(60):
                canvas = np.full((480, 270, 3), 28, dtype=np.uint8)
                if fi < 20:
                    canvas[30:200] = hud1
                    canvas[245:455] = board1
                elif fi < 30:
                    canvas[30:200] = rng.integers(0, 255, size=(170, 270, 3), dtype=np.uint8)
                    canvas[245:455] = rng.integers(0, 255, size=(210, 270, 3), dtype=np.uint8)
                elif fi < 40:
                    canvas[:, :] = (32, 30, 36)
                    canvas[145:310, 26:244] = (20, 18, 22)
                    im_p = Image.fromarray(canvas)
                    dr = ImageDraw.Draw(im_p)
                    for ly in (168, 196, 224, 252):
                        dr.rectangle((44, ly, 220, ly + 8), fill=(235, 238, 245))
                    canvas = np.asarray(im_p, dtype=np.uint8)
                else:
                    canvas[30:200] = hud2
                    canvas[245:455] = board2
                Image.fromarray(canvas).save(frames_dir / f"f_{fi:04d}.png")

            mp4_p = root / "test_clip.mp4"
            subprocess.run(
                [
                    ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
                    "-framerate", "10", "-i", str(frames_dir / "f_%04d.png"),
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(mp4_p),
                ],
                check=True,
                timeout=30,
            )

            pairs, rep = smart_extract_video_pairs(mp4_p, ffmpeg, game="tos", origin="phone_pull")
            ts_list = [t for t, _, _ in pairs]
            self.assertEqual(rep["tier"], "T1_micro_clip")
            # Must catch Turn 1 (<2.0s), Popup (3.0..3.9s), and Turn 2 (>=4.0s), and skip chaotic 2.0..2.9s!
            self.assertTrue(any(t < 1.9 for t in ts_list), ts_list)
            self.assertTrue(any(2.9 <= t <= 3.9 for t in ts_list), ts_list)
            self.assertTrue(any(t >= 4.0 for t in ts_list), ts_list)
            self.assertFalse(any(2.05 <= t <= 2.75 for t in ts_list), ts_list)
            # Deduplicated: 3 distinct static plateaus -> 3 pairs (not 8 redundant copies!)
            self.assertLessEqual(len(pairs), 4)


if __name__ == "__main__":
    unittest.main()
