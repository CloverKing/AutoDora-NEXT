package com.autodora.next.data

import com.autodora.next.capture.BoardCalibration
import com.autodora.next.model.GameProfile
import com.autodora.next.model.Pad0BoardSpec
import com.autodora.next.model.PadClassicDamageStyle
import org.junit.Assert.*
import org.junit.Test

class PadClassicSettingsTest {

    @Test
    fun threeGameSettingsStateIsStrictlyIsolated() {
        val base = AppSettings(
            maxSteps = 120,
            pad0MaxSteps = 52,
            padClassicMaxSteps = 60,
            pad0AllowDiagonal = false,
            padClassicAllowDiagonal = true
        )
        assertEquals(120, base.maxStepsFor(GameProfile.TOS))
        assertEquals(52, base.maxStepsFor(GameProfile.PAD0))
        assertEquals(60, base.maxStepsFor(GameProfile.PAD_CLASSIC))

        val updatedClassic = base.withMaxStepsFor(GameProfile.PAD_CLASSIC, 80)
        assertEquals(120, updatedClassic.maxSteps)
        assertEquals(52, updatedClassic.pad0MaxSteps)
        assertEquals(80, updatedClassic.padClassicMaxSteps)

        assertTrue(base.padClassicAllowDiagonal)
        assertFalse(base.pad0AllowDiagonal)
        assertTrue(base.allowDiagonalMove)

        val customCalib = BoardCalibration(leftRatio = 0.02f, rightRatio = 0.98f, bottomRatio = 0.96f)
        val calibChanged = base.withCalibrationFor(GameProfile.PAD_CLASSIC, isLandscape = false, nextCalib = customCalib)
        assertEquals(0.02f, calibChanged.calibrationFor(GameProfile.PAD_CLASSIC, false).leftRatio, 1e-4f)
        assertNotEquals(0.02f, calibChanged.calibrationFor(GameProfile.PAD0, false).leftRatio)
        assertNotEquals(0.02f, calibChanged.calibrationFor(GameProfile.TOS, false).leftRatio)

        val presetChanged = base.withActivePresetIdFor(GameProfile.PAD_CLASSIC, TeamPresetRepository.ID_PAD_CLASSIC_ROW6)
        assertEquals(TeamPresetRepository.ID_PAD_CLASSIC_ROW6, presetChanged.activePresetIdFor(GameProfile.PAD_CLASSIC))
        assertEquals(TeamPresetRepository.ID_PAD0_GENERAL, presetChanged.activePresetIdFor(GameProfile.PAD0))
        assertEquals(TeamPresetRepository.ID_GENERAL, presetChanged.activePresetIdFor(GameProfile.TOS))

        assertEquals(Pad0BoardSpec.AUTO, base.padClassicBoardSpec)
    }

    @Test
    fun padClassicSwipeConfigUsesNativeNonUnityTouchWithoutZeroPark() {
        val settings = AppSettings(stepDurationMs = 36L, humanMode = true, pad0AutoParkBottomLeft = true)

        val classicCfg = settings.toSwipeConfigFor(GameProfile.PAD_CLASSIC, screenWidthPx = 1200, screenHeightPx = 2670)
        assertEquals(36L, classicCfg.stepDurationMs)
        assertFalse("Classic P&D is native OpenGL, NOT Unity — must not primeStartTap", classicCfg.primeStartTapBeforeSwipe)
        assertFalse("Classic P&D must not parkPointerBottomLeftAfterSwipe", classicCfg.parkPointerBottomLeftAfterSwipe)
        assertFalse(classicCfg.singleAtomicStroke)
        assertFalse("Classic P&D enforces deterministic 0px jitter for exact diagonal crossings", classicCfg.humanMode)
        assertEquals(0.48f, classicCfg.diagonalSpeedFactor, 1e-4f)
        assertEquals(55L, classicCfg.startHoldMs)
        assertEquals(45L, classicCfg.endHoldMs)

        // P&D 0 retains its Unity touch protections untouched
        val pad0Cfg = settings.toSwipeConfigFor(GameProfile.PAD0, screenWidthPx = 1200, screenHeightPx = 2670)
        assertTrue(pad0Cfg.primeStartTapBeforeSwipe)
        assertTrue(pad0Cfg.parkPointerBottomLeftAfterSwipe)
    }

    @Test
    fun builtInClassicPadPresetsAreIsolatedAndComplete() {
        val presets = TeamPresetRepository.defaultBuiltInPresetsForGame(GameProfile.PAD_CLASSIC)
        assertEquals(6, presets.size)
        for (p in presets) {
            assertEquals(GameProfile.PAD_CLASSIC, p.gameProfile)
            assertTrue("Preset ${p.id} must enable padClassicMode", p.baseConfig.padClassicMode)
            assertFalse("Preset ${p.id} must not set pad0Mode", p.baseConfig.pad0Mode)
            assertTrue("Preset ${p.id} should default to 8-way diagonals", p.baseConfig.allowDiagonalMove)
        }
        assertTrue(presets.any { it.baseConfig.padClassicDamageStyle == PadClassicDamageStyle.CONNECT_12_COMBO })
        assertTrue(presets.any { it.baseConfig.padClassicDamageStyle == PadClassicDamageStyle.ROW_6_COMBO })
        assertTrue(presets.any { it.baseConfig.padClassicDamageStyle == PadClassicDamageStyle.VDP_3X3_COMBO && it.baseConfig.padClassicRequireHeartL })
    }
}
