package com.autodora.next.data

import com.autodora.next.capture.BoardCalibration
import com.autodora.next.model.GameProfile
import com.autodora.next.model.Pad0BoardSpec
import com.autodora.next.model.PadClassicDamageStyle
import com.autodora.next.touch.TouchEngineMode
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
        val settings = AppSettings(
            stepDurationMs = 95L, // TOS speed must not affect Classic P&D
            pad0StepDurationMs = 82L,
            padClassicStepDurationMs = 36L,
            humanMode = true,
            pad0AutoParkBottomLeft = true
        )

        val classicCfg = settings.toSwipeConfigFor(GameProfile.PAD_CLASSIC, screenWidthPx = 1200, screenHeightPx = 2670)
        assertEquals(36L, classicCfg.stepDurationMs)
        assertFalse("Classic P&D is native OpenGL, NOT Unity — must not primeStartTap", classicCfg.primeStartTapBeforeSwipe)
        assertFalse("Classic P&D must not parkPointerBottomLeftAfterSwipe", classicCfg.parkPointerBottomLeftAfterSwipe)
        assertFalse(classicCfg.singleAtomicStroke)
        assertFalse("Classic P&D enforces deterministic 0px jitter for exact diagonal crossings", classicCfg.humanMode)
        assertEquals(0.48f, classicCfg.diagonalSpeedFactor, 1e-4f)
        assertEquals(55L, classicCfg.startHoldMs)
        assertEquals(45L, classicCfg.endHoldMs)

        // P&D 0 retains its Unity touch protections and its own isolated speed untouched
        val pad0Cfg = settings.toSwipeConfigFor(GameProfile.PAD0, screenWidthPx = 1200, screenHeightPx = 2670)
        assertEquals(82L, pad0Cfg.stepDurationMs)
        assertTrue(pad0Cfg.primeStartTapBeforeSwipe)
        assertTrue(pad0Cfg.parkPointerBottomLeftAfterSwipe)

        // TOS retains its own isolated speed untouched
        val tosCfg = settings.toSwipeConfigFor(GameProfile.TOS, screenWidthPx = 1200, screenHeightPx = 2670)
        assertEquals(95L, tosCfg.stepDurationMs)
        assertTrue(tosCfg.humanMode)
    }

    @Test
    fun allPerGameOptionsSwitchesAndPresetsAreStrictlyIsolatedAcrossThreeGames() {
        var s = AppSettings()

        // Mutate every isolated field independently for each game
        s = s.withStepDurationMsFor(GameProfile.TOS, 24L)
            .withStepDurationMsFor(GameProfile.PAD0, 82L)
            .withStepDurationMsFor(GameProfile.PAD_CLASSIC, 38L)
            .withBeamWidthFor(GameProfile.TOS, 320)
            .withBeamWidthFor(GameProfile.PAD0, 140)
            .withBeamWidthFor(GameProfile.PAD_CLASSIC, 260)
            .withAllowDiagonalFor(GameProfile.TOS, true)
            .withAllowDiagonalFor(GameProfile.PAD0, false)
            .withAllowDiagonalFor(GameProfile.PAD_CLASSIC, true)
            .withTestModeOnlyDrawFor(GameProfile.TOS, false)
            .withTestModeOnlyDrawFor(GameProfile.PAD0, true)
            .withTestModeOnlyDrawFor(GameProfile.PAD_CLASSIC, false)
            .withCountdownSecondsFor(GameProfile.TOS, 3)
            .withCountdownSecondsFor(GameProfile.PAD0, 1)
            .withCountdownSecondsFor(GameProfile.PAD_CLASSIC, 2)
            .withShowEmergencyStopFor(GameProfile.TOS, false)
            .withShowEmergencyStopFor(GameProfile.PAD0, true)
            .withShowEmergencyStopFor(GameProfile.PAD_CLASSIC, false)
            .withShowFloatingRecordButtonFor(GameProfile.TOS, false)
            .withShowFloatingRecordButtonFor(GameProfile.PAD0, true)
            .withShowFloatingRecordButtonFor(GameProfile.PAD_CLASSIC, false)
            .withUseAiRecognizerFor(GameProfile.TOS, true)
            .withUseAiRecognizerFor(GameProfile.PAD0, false)
            .withUseAiRecognizerFor(GameProfile.PAD_CLASSIC, true)
            .withShowPathOverlayFor(GameProfile.TOS, false)
            .withShowPathOverlayFor(GameProfile.PAD0, true)
            .withShowPathOverlayFor(GameProfile.PAD_CLASSIC, false)
            .withShowOrbBadgesOnPathFor(GameProfile.TOS, false)
            .withShowOrbBadgesOnPathFor(GameProfile.PAD0, true)
            .withShowOrbBadgesOnPathFor(GameProfile.PAD_CLASSIC, false)
            .withTrainingDataCollectionFor(GameProfile.TOS, false)
            .withTrainingDataCollectionFor(GameProfile.PAD0, true)
            .withTrainingDataCollectionFor(GameProfile.PAD_CLASSIC, false)
            .withLockCustomBoardOpsFor(GameProfile.TOS, true)
            .withLockCustomBoardOpsFor(GameProfile.PAD0, false)
            .withLockCustomBoardOpsFor(GameProfile.PAD_CLASSIC, true)
            .withCaptureModeFor(GameProfile.TOS, CaptureMode.MEDIA_PROJECTION)
            .withCaptureModeFor(GameProfile.PAD0, CaptureMode.ACCESSIBILITY)
            .withCaptureModeFor(GameProfile.PAD_CLASSIC, CaptureMode.MEDIA_PROJECTION)
            .withTouchEngineModeFor(GameProfile.TOS, TouchEngineMode.ACCESSIBILITY)
            .withTouchEngineModeFor(GameProfile.PAD0, TouchEngineMode.SHIZUKU)
            .withTouchEngineModeFor(GameProfile.PAD_CLASSIC, TouchEngineMode.AUTO_PREFER_SHIZUKU)
            .withInvertDragFor(GameProfile.TOS, invertX = true, invertY = false)
            .withInvertDragFor(GameProfile.PAD0, invertX = false, invertY = true)
            .withInvertDragFor(GameProfile.PAD_CLASSIC, invertX = true, invertY = true)
            .withFloatingBarVerticalFor(GameProfile.TOS, true)
            .withFloatingBarVerticalFor(GameProfile.PAD0, false)
            .withFloatingBarVerticalFor(GameProfile.PAD_CLASSIC, true)
            .withFloatingBarPositionFor(GameProfile.TOS, dockRight = true, posXRatio = -1f, posYRatio = 0.25f)
            .withFloatingBarPositionFor(GameProfile.PAD0, dockRight = false, posXRatio = -1f, posYRatio = 0.50f)
            .withFloatingBarPositionFor(GameProfile.PAD_CLASSIC, dockRight = true, posXRatio = -1f, posYRatio = 0.75f)
            .withFloatingPanelHeightDpFor(GameProfile.TOS, 260)
            .withFloatingPanelHeightDpFor(GameProfile.PAD0, 320)
            .withFloatingPanelHeightDpFor(GameProfile.PAD_CLASSIC, 410)
            .withCurrentWaveFor(GameProfile.PAD0, 4)
            .withCurrentWaveFor(GameProfile.PAD_CLASSIC, 7)

        assertEquals(24L, s.stepDurationMsFor(GameProfile.TOS))
        assertEquals(82L, s.stepDurationMsFor(GameProfile.PAD0))
        assertEquals(38L, s.stepDurationMsFor(GameProfile.PAD_CLASSIC))

        assertEquals(320, s.beamWidthFor(GameProfile.TOS))
        assertEquals(140, s.beamWidthFor(GameProfile.PAD0))
        assertEquals(260, s.beamWidthFor(GameProfile.PAD_CLASSIC))

        assertFalse(s.testModeOnlyDrawFor(GameProfile.TOS))
        assertTrue(s.testModeOnlyDrawFor(GameProfile.PAD0))
        assertFalse(s.testModeOnlyDrawFor(GameProfile.PAD_CLASSIC))

        assertEquals(3, s.countdownSecondsFor(GameProfile.TOS))
        assertEquals(1, s.countdownSecondsFor(GameProfile.PAD0))
        assertEquals(2, s.countdownSecondsFor(GameProfile.PAD_CLASSIC))

        assertFalse(s.showEmergencyStopFor(GameProfile.TOS))
        assertTrue(s.showEmergencyStopFor(GameProfile.PAD0))
        assertFalse(s.showEmergencyStopFor(GameProfile.PAD_CLASSIC))

        assertTrue(s.useAiRecognizerFor(GameProfile.TOS))
        assertFalse(s.useAiRecognizerFor(GameProfile.PAD0))
        assertTrue(s.useAiRecognizerFor(GameProfile.PAD_CLASSIC))

        assertFalse(s.showPathOverlayFor(GameProfile.TOS))
        assertTrue(s.showPathOverlayFor(GameProfile.PAD0))
        assertFalse(s.showPathOverlayFor(GameProfile.PAD_CLASSIC))

        assertEquals(CaptureMode.MEDIA_PROJECTION, s.captureModeFor(GameProfile.TOS))
        assertEquals(CaptureMode.ACCESSIBILITY, s.captureModeFor(GameProfile.PAD0))
        assertEquals(CaptureMode.MEDIA_PROJECTION, s.captureModeFor(GameProfile.PAD_CLASSIC))

        assertEquals(TouchEngineMode.ACCESSIBILITY, s.touchEngineModeFor(GameProfile.TOS))
        assertEquals(TouchEngineMode.SHIZUKU, s.touchEngineModeFor(GameProfile.PAD0))
        assertEquals(TouchEngineMode.AUTO_PREFER_SHIZUKU, s.touchEngineModeFor(GameProfile.PAD_CLASSIC))

        assertTrue(s.invertDragXFor(GameProfile.TOS) && !s.invertDragYFor(GameProfile.TOS))
        assertTrue(!s.invertDragXFor(GameProfile.PAD0) && s.invertDragYFor(GameProfile.PAD0))
        assertTrue(s.invertDragXFor(GameProfile.PAD_CLASSIC) && s.invertDragYFor(GameProfile.PAD_CLASSIC))

        assertTrue(s.floatingBarVerticalFor(GameProfile.TOS))
        assertFalse(s.floatingBarVerticalFor(GameProfile.PAD0))
        assertTrue(s.floatingBarVerticalFor(GameProfile.PAD_CLASSIC))

        assertEquals(0.25f, s.floatingBarPosYRatioFor(GameProfile.TOS), 1e-4f)
        assertEquals(0.50f, s.floatingBarPosYRatioFor(GameProfile.PAD0), 1e-4f)
        assertEquals(0.75f, s.floatingBarPosYRatioFor(GameProfile.PAD_CLASSIC), 1e-4f)

        assertEquals(260, s.floatingPanelHeightDpFor(GameProfile.TOS))
        assertEquals(320, s.floatingPanelHeightDpFor(GameProfile.PAD0))
        assertEquals(410, s.floatingPanelHeightDpFor(GameProfile.PAD_CLASSIC))

        assertEquals(4, s.currentWaveFor(GameProfile.PAD0))
        assertEquals(7, s.currentWaveFor(GameProfile.PAD_CLASSIC))

        // Verify TeamPresetRepository.defaultBaseConfigFor preserves game mode & safety flags
        val pad0Default = TeamPresetRepository.defaultBaseConfigFor(TeamPresetRepository.ID_PAD0_VDP_3X3, GameProfile.PAD0)
        assertTrue(pad0Default.pad0Mode)
        assertFalse(pad0Default.padClassicMode)
        assertEquals(1, pad0Default.shapeShield.requireSquare3x3Count)
        assertTrue(pad0Default.pad0MustClearBombs)

        val classicCustomDefault = TeamPresetRepository.defaultBaseConfigFor("custom_xyz", GameProfile.PAD_CLASSIC)
        assertTrue(classicCustomDefault.padClassicMode)
        assertFalse(classicCustomDefault.pad0Mode)
        assertTrue(classicCustomDefault.padClassicCrossClearSuperBlind)
        assertTrue(classicCustomDefault.pad0MustClearBombs)

        val tosDefault = TeamPresetRepository.defaultBaseConfigFor(TeamPresetRepository.ID_GENERAL, GameProfile.TOS)
        assertFalse(tosDefault.pad0Mode)
        assertFalse(tosDefault.padClassicMode)
        assertTrue(tosDefault.allowDiagonalMove)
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

    @Test
    fun showPathOverlayDefaultsTrueAndPersistsPerGameIndependently() {
        val defaults = AppSettings()
        assertTrue(defaults.showPathOverlayFor(GameProfile.TOS))
        assertTrue(defaults.showPathOverlayFor(GameProfile.PAD0))
        assertTrue(defaults.showPathOverlayFor(GameProfile.PAD_CLASSIC))

        val tosHidden = defaults.withShowPathOverlayFor(GameProfile.TOS, false)
        assertFalse(tosHidden.showPathOverlayFor(GameProfile.TOS))
        assertTrue(tosHidden.showPathOverlayFor(GameProfile.PAD0))
        assertTrue(tosHidden.showPathOverlayFor(GameProfile.PAD_CLASSIC))
    }
}
