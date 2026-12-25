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
    detect_autodora_board_overlay,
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

    def test_detect_and_reject_autodora_dots_and_paths_during_video_sampling(self) -> None:
        rng = np.random.default_rng(99)
        clean_board = rng.integers(38, 195, size=(320, 384, 3), dtype=np.uint8)
        self.assertEqual(detect_autodora_board_overlay(clean_board, 6, 5), (False, "clean"))

        # Monochrome / petrified gray board must NOT false-trigger!
        gray_vals = rng.integers(85, 145, size=(320, 384, 1), dtype=np.uint8)
        petrified_board = np.repeat(gray_vals, 3, axis=2)
        self.assertEqual(detect_autodora_board_overlay(petrified_board, 6, 5), (False, "clean"))

        # Paint AutoDora top-left chromatic orb-color dots (matching PathOverlayView.kt)
        dot_palette = [(33, 150, 243), (244, 67, 54), (76, 175, 80), (255, 214, 0), (156, 39, 176), (236, 64, 122)]
        im_dots = Image.fromarray(clean_board.copy())
        dr_d = ImageDraw.Draw(im_dots)
        for r in range(5):
            for c in range(6):
                cx, cy = c * 64 + 9, r * 64 + 9
                dr_d.ellipse((cx - 8, cy - 8, cx + 8, cy + 8), fill=(8, 8, 10))
                dr_d.ellipse((cx - 6, cy - 6, cx + 6, cy + 6), fill=dot_palette[(r * 6 + c) % len(dot_palette)])
        dots_arr = np.asarray(im_dots, dtype=np.uint8)
        hit_d, rsn_d = detect_autodora_board_overlay(dots_arr, 6, 5)
        self.assertTrue(hit_d)
        self.assertTrue(rsn_d.startswith("autodora_orb_color_dots"), rsn_d)

        # Paint path-only ('起' green + '终' magenta with white rings, zero corner dots: showOrbBadges=False)
        im_path = Image.fromarray(clean_board.copy())
        dr_p = ImageDraw.Draw(im_path)
        dr_p.line([(32, 32), (96, 32), (160, 96), (224, 160)], fill=(180, 40, 250), width=5)
        dr_p.ellipse((32 - 14, 32 - 14, 32 + 14, 32 + 14), fill=(0, 200, 83), outline=(255, 255, 255), width=3)
        dr_p.rectangle((29, 27, 35, 37), fill=(255, 255, 255))
        dr_p.ellipse((224 - 12, 160 - 12, 224 + 12, 160 + 12), fill=(233, 30, 99), outline=(255, 255, 255), width=3)
        dr_p.rectangle((221, 156, 227, 164), fill=(255, 255, 255))
        path_arr = np.asarray(im_path, dtype=np.uint8)
        hit_p, rsn_p = detect_autodora_board_overlay(path_arr, 6, 5)
        self.assertTrue(hit_p)
        self.assertEqual(rsn_p, "autodora_path_overlay")

        # End-to-end MP4 extraction:
        # - 0.0..1.6s: clean pre-calculation Turn 1 (MUST BE KEPT)
        # - 1.6..3.4s: same Turn 1 with AutoDora dots + path lines (MUST BE SKIPPED)
        # - 3.8..5.6s: Turn 2 where EVERY frame has AutoDora dots + path lines (MUST BE REJECTED, NOT EMITTED!)
        ffmpeg = resolve_ffmpeg()
        with tempfile.TemporaryDirectory(prefix="smart_vid_ad_filter_") as tmp:
            root = Path(tmp)
            fdir = root / "frames"
            fdir.mkdir()
            hud1 = rng.integers(50, 210, size=(240, 384, 3), dtype=np.uint8)
            hud2 = rng.integers(50, 210, size=(240, 384, 3), dtype=np.uint8)
            im_both = Image.fromarray(dots_arr.copy())
            dr_b = ImageDraw.Draw(im_both)
            dr_b.line([(32, 32), (160, 32), (288, 160)], fill=(0, 230, 180), width=5)
            dr_b.ellipse((32 - 14, 32 - 14, 32 + 14, 32 + 14), fill=(0, 200, 83), outline=(255, 255, 255), width=3)
            dr_b.rectangle((29, 27, 35, 37), fill=(255, 255, 255))
            dr_b.ellipse((288 - 12, 160 - 12, 288 + 12, 160 + 12), fill=(233, 30, 99), outline=(255, 255, 255), width=3)
            dr_b.rectangle((285, 156, 291, 164), fill=(255, 255, 255))
            polluted_board = np.asarray(im_both, dtype=np.uint8)

            # Use 384x682 (16:9 portrait) where ToS fallback board sits at y=[352..672]
            for fi in range(56):
                canvas = np.full((682, 384, 3), 26, dtype=np.uint8)
                if fi < 16:
                    canvas[40:280] = hud1
                    canvas[352:672] = clean_board
                elif fi < 34:
                    canvas[40:280] = hud1
                    canvas[352:672] = polluted_board
                elif fi < 38:
                    canvas[:, :] = rng.integers(0, 255, size=(682, 384, 3), dtype=np.uint8)
                else:
                    canvas[40:280] = hud2
                    canvas[352:672] = polluted_board
                Image.fromarray(canvas).save(fdir / f"f_{fi:04d}.png")

            mp4_p = root / "ad_polluted.mp4"
            subprocess.run(
                [
                    ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
                    "-framerate", "10", "-i", str(fdir / "f_%04d.png"),
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(mp4_p),
                ],
                check=True,
                timeout=30,
            )
            pairs, _ = smart_extract_video_pairs(mp4_p, ffmpeg, game="tos", origin="phone_pull")
            self.assertGreaterEqual(len(pairs), 1)
            for ts_extracted, fa, fb in pairs:
                self.assertLess(ts_extracted, 1.6, f"Must extract clean pre-calc Turn 1, got t={ts_extracted}")
                self.assertFalse(detect_autodora_board_overlay(fa[352:672], 6, 5)[0])
                self.assertFalse(detect_autodora_board_overlay(fb[352:672], 6, 5)[0])

    def test_pass1_and_pass2_reject_tos_dimmed_non_turn_and_warning_banners(self) -> None:
        rng = np.random.default_rng(20261225)
        n = 60
        th, tw = 160, 72  # 20:9 portrait thumb
        thumbs = np.zeros((n, th, tw, 3), dtype=np.uint8)
        # Frames 0..19: bright playable turn-gap static board + bright team bar
        hud_clean = rng.integers(40, 190, size=(1, 60, tw, 3), dtype=np.uint8)
        team_bright = rng.integers(140, 240, size=(1, 18, tw, 3), dtype=np.uint8)
        board_bright = rng.integers(60, 245, size=(1, 72, tw, 3), dtype=np.uint8)
        thumbs[0:20, 6:66] = hud_clean
        thumbs[0:20, 66:84] = team_bright
        thumbs[0:20, 84:156] = board_bright

        # Frames 20..39: ToS non-turn dimmed corridor/attack (board dimmed 0.42x while team stays bright!)
        thumbs[20:40, 6:66] = rng.integers(40, 160, size=(1, 60, tw, 3), dtype=np.uint8)
        thumbs[20:40, 66:84] = team_bright
        thumbs[20:40, 84:156] = (board_bright.astype(np.float32) * 0.40).astype(np.uint8)

        # Frames 40..59: Red WARNING boss banner across HUD + dimmed board
        thumbs[40:60, 6:66] = (220, 18, 18)
        thumbs[40:60, 66:84] = team_bright
        thumbs[40:60, 84:156] = (board_bright.astype(np.float32) * 0.42).astype(np.uint8)

        ts = np.arange(n, dtype=np.float64) * 0.5
        info = VideoStreamInfo(duration_s=30.0, width=720, height=1600, fps=30.0)
        plan = SamplingPlan(tier="T2_short_clip", duration_s=30.0, scan_fps=2.0, trim_start_s=0.0, trim_end_s=0.0, max_pairs=10)
        chosen_ts, _ = _select_plateau_timestamps(ts, thumbs, "tos", info, plan)
        self.assertGreaterEqual(len(chosen_ts), 1)
        # ONLY the bright playable turn (0..10s) may be picked; dimmed (10..20s) & WARNING (20..30s) must be skipped!
        for t in chosen_ts:
            self.assertLess(t, 10.0, f"Dimmed or WARNING timestamp leaked: {chosen_ts}")

    def test_verify_tos_rejects_asymmetric_sidebars_and_static_skyfall_holes(self) -> None:
        from ml.tools.clean_game_viewport import verify_tos_turn_gap_and_crop

        # Synthesize a crisp 384x768 ToS portrait battle frame (6x5 board + bright team bar + HP bar)
        h, w = 768, 384
        base = np.full((h, w, 3), 26, dtype=np.uint8)
        rng = np.random.default_rng(77)
        base[30:350, 8 : w - 8] = rng.integers(30, 150, size=(320, w - 16, 3), dtype=np.uint8)
        base[355:412, 4 : w - 4] = rng.integers(120, 220, size=(57, w - 8, 3), dtype=np.uint8)
        base[416:430, 10 : w - 10] = np.array([235, 85, 115], dtype=np.uint8)  # Pink HP bar
        palette = [(40, 160, 240), (235, 65, 55), (50, 200, 75), (245, 215, 45), (175, 70, 235), (240, 105, 170)]
        im = Image.fromarray(base)
        dr = ImageDraw.Draw(im)
        for r in range(5):
            for c in range(6):
                x0, y0 = c * 64, 434 + r * 64
                dr.ellipse((x0 + 6, y0 + 6, x0 + 58, y0 + 58), fill=palette[(r * 6 + c) % len(palette)])
        clean_f = np.asarray(im, dtype=np.uint8)

        # 1) Asymmetric left pink sidebar leak (22px pink strip pushing board right & clipping col 6)
        pink_sh = clean_f.copy()
        pink_sh[:, :22] = np.array([235, 165, 175], dtype=np.uint8)
        pink_sh[:, 22:] = clean_f[:, :-22]
        ok_p, _, rsn_p = verify_tos_turn_gap_and_crop(pink_sh, allow_popup=False, require_cropped_portrait=True)
        self.assertFalse(ok_p, f"Asymmetric pink sidebar must be rejected, got ok=True ({rsn_p})")

        # 2) Asymmetric left black sidebar leak (24px black strip)
        blk_sh = clean_f.copy()
        blk_sh[:, :24] = 4
        blk_sh[:, 24:] = clean_f[:, :-24]
        ok_b, _, rsn_b = verify_tos_turn_gap_and_crop(blk_sh, allow_popup=False, require_cropped_portrait=True)
        self.assertFalse(ok_b, f"Asymmetric black sidebar must be rejected, got ok=True ({rsn_b})")

        # 3) Static mid-skyfall pure-black empty holes (>=4 missing orbs on bright board)
        holes = clean_f.copy()
        for r, c in ((0, 1), (0, 2), (1, 1), (1, 2), (2, 2)):
            holes[434 + r * 64 : 434 + (r + 1) * 64, c * 64 : (c + 1) * 64] = 6
        ok_h, _, rsn_h = verify_tos_turn_gap_and_crop(holes, allow_popup=False, require_cropped_portrait=True)
        self.assertFalse(ok_h, f"Static skyfall empty holes must be rejected, got ok=True ({rsn_h})")

    def test_offcenter_viewport_box_norm_crops_both_pass1_and_pass2(self) -> None:
        ffmpeg = resolve_ffmpeg()
        with tempfile.TemporaryDirectory(prefix="smart_vid_offcenter_") as tmp:
            root = Path(tmp)
            fdir = root / "frames"
            fdir.mkdir()
            rng = np.random.default_rng(314)
            # 16:9 640x360 video with anime cover on LEFT [0..350] and game screen on RIGHT [360..616] (256x360)
            left_cover = rng.integers(30, 210, size=(360, 360, 3), dtype=np.uint8)
            hud1 = rng.integers(45, 220, size=(120, 256, 3), dtype=np.uint8)
            board1 = rng.integers(55, 240, size=(200, 256, 3), dtype=np.uint8)
            hud2 = rng.integers(45, 220, size=(120, 256, 3), dtype=np.uint8)
            board2 = rng.integers(55, 240, size=(200, 256, 3), dtype=np.uint8)

            for fi in range(40):
                canvas = np.full((360, 640, 3), 18, dtype=np.uint8)
                canvas[:, :360] = left_cover
                if fi < 16:
                    canvas[20:140, 360:616] = hud1
                    canvas[150:350, 360:616] = board1
                elif fi < 24:
                    canvas[20:350, 360:616] = rng.integers(0, 255, size=(330, 256, 3), dtype=np.uint8)
                else:
                    canvas[20:140, 360:616] = hud2
                    canvas[150:350, 360:616] = board2
                Image.fromarray(canvas).save(fdir / f"f_{fi:04d}.png")

            mp4_p = root / "offcenter_16x9.mp4"
            subprocess.run(
                [
                    ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
                    "-framerate", "10", "-i", str(fdir / "f_%04d.png"),
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(mp4_p),
                ],
                check=True,
                timeout=30,
            )
            vp_box = [360 / 640.0, 0.0, 616 / 640.0, 1.0]
            pairs, rep = smart_extract_video_pairs(
                mp4_p,
                ffmpeg,
                game="tos",
                origin="youtube_download",
                viewport_box_norm=vp_box,
            )
            self.assertGreaterEqual(len(pairs), 2)
            self.assertIn("active_xspan_thumb", rep)
            for _, fa, fb in pairs:
                self.assertEqual(fa.shape, (360, 256, 3))
                self.assertEqual(fb.shape, (360, 256, 3))


if __name__ == "__main__":
    unittest.main()
