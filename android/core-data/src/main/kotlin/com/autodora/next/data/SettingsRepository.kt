package com.autodora.next.data

import android.content.Context
import androidx.datastore.core.DataStore
import androidx.datastore.preferences.core.*
import androidx.datastore.preferences.preferencesDataStore
import com.autodora.next.capture.BoardCalibration
import com.autodora.next.model.GameProfile
import com.autodora.next.model.Pad0ActiveSkillConfig
import com.autodora.next.model.Pad0BoardSpec
import com.autodora.next.model.PadClassicActiveSkillConfig
import com.autodora.next.model.RuleConfig
import com.autodora.next.touch.Pad0TouchMode
import com.autodora.next.touch.SwipeConfig
import com.autodora.next.touch.TouchEngineMode
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.map
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json

private val Context.autoDoraDataStore: DataStore<Preferences> by preferencesDataStore(name = "autodora_prefs")

enum class ThemeMode(val label: String) {
    SYSTEM("随系统"),
    LIGHT("明亮"),
    DARK("黑暗");

    companion object {
        fun fromOrdinalSafe(ord: Int?): ThemeMode =
            entries.getOrNull(ord ?: 0) ?: SYSTEM
    }
}

enum class AppLanguage(val tag: String, val nativeLabel: String) {
    SYSTEM("", "跟随系统"),
    ZH_CN("zh-CN", "简体中文"),
    ZH_TW("zh-TW", "繁體中文"),
    EN("en", "English");

    companion object {
        fun fromOrdinalSafe(ord: Int?): AppLanguage =
            entries.getOrNull(ord ?: 0) ?: SYSTEM
    }
}

enum class CaptureMode {
    /** Android 11+ AccessibilityService.takeScreenshot(): coexists cleanly with Xiaomi/HyperOS system screen recording. */
    ACCESSIBILITY,
    /** Classic MediaProjection VirtualDisplay: faster burst polling, but occupies Android's exclusive screen-recording slot. */
    MEDIA_PROJECTION;

    companion object {
        fun fromOrdinalSafe(ord: Int?): CaptureMode =
            entries.getOrNull(ord ?: 0) ?: ACCESSIBILITY
    }
}

data class AppSettings(
    val themeMode: ThemeMode = ThemeMode.SYSTEM,
    val language: AppLanguage = AppLanguage.SYSTEM,
    val captureMode: CaptureMode = CaptureMode.ACCESSIBILITY,
    val touchEngineMode: TouchEngineMode = TouchEngineMode.AUTO_PREFER_SHIZUKU,
    val floatingBarVertical: Boolean = false,
    val floatingBarDockRight: Boolean = false,
    val floatingBarPosXRatio: Float = -1f,       // <0 = auto edge snap; 0..1 = remembered left (or right if dockRight) ratio
    val floatingBarPosYRatio: Float = -1f,       // <0 = default top margin; 0..1 = remembered top Y ratio
    val floatingPanelHeightDp: Int = 0,          // 0 = auto fit above team avatars; >0 = user manually dragged height in dp
    val calibration: BoardCalibration = BoardCalibration(),
    val maxSteps: Int = 28,
    val beamWidth: Int = 180,
    val allowDiagonalMove: Boolean = true,
    val testModeOnlyDraw: Boolean = true,       // Default safe Test Mode: draw preview first, tap Execute to swipe!
    val countdownSeconds: Int = 0,              // Optional 0..3s countdown before swipe
    val showEmergencyStop: Boolean = true,
    val showFloatingRecordButton: Boolean = true,
    val stepDurationMs: Long = 68L,
    val humanMode: Boolean = false,
    val multiFrameCount: Int = 2,
    val useAiRecognizer: Boolean = true,        // Pure ONNX ORT 4T FP32 BoardMaster + CV fallback
    val autoCapturePreBattleStageInfo: Boolean = true, // Real-time OCR capture of pre-battle Stage Info modal into Stage Scripts
    val autoCaptureInBattleEnemyInfo: Boolean = true,  // Real-time OCR capture of in-battle long-press Enemy Skill popup
    val autoEnemyIconDetectEnabled: Boolean = true, // Stage 2B EnemyIconNetV1 collaborative battle icon verifier
    val trainingDataCollectionEnabled: Boolean = true, // Unlimited dual-track on-device capture (boards + enemy popups)
    val showPathOverlay: Boolean = true,        // Persistent floating-bar '线' toggle (never auto-restored by solve!)
    val showOrbBadgesOnPath: Boolean = true,    // Show compact recognized orb badges so users verify board accuracy at a glance
    val lockCustomBoardOpsAcrossTurns: Boolean = false, // Persist custom board priority/reserve/checkpoint marks across turns
    val holdReplanEnabled: Boolean = false,     // Toggle mode: when ON, '行' executes Hold-and-Replan (按住重算)
    val holdReplanDelayMs: Long = 560L,         // Max wait ceiling for '?' flip reveal animation (exits early once revealed!)
    val holdReplanSolveTimeMs: Long = 400L,     // Post-reveal C++20 solve time budget (150..3500ms, default 400ms / max 3.5s)
    val holdReplanNudge: Boolean = true,
    val invertDragX: Boolean = false,
    val invertDragY: Boolean = false,
    val activePresetId: String = "builtin_general",

    // Dual-game support: Tower of Saviors (TOS) <-> Puzzle & Dragons 0 (PAD0)
    val activeGameProfile: GameProfile = GameProfile.TOS,
    val autoSwitchGameByForeground: Boolean = true,
    val pad0PortraitCalibration: BoardCalibration = BoardCalibration(
        leftRatio = 0.017f,
        rightRatio = 0.983f,
        bottomRatio = 0.994f,
        heightScale = 1.010f,
        autoDetectWeijian = false,
        autoDetectArbitraryGrid = false
    ),
    val pad0LandscapeCalibration: BoardCalibration = BoardCalibration(
        leftRatio = 0.535f,
        rightRatio = 0.945f,
        bottomRatio = 0.880f,
        heightScale = 1.010f,
        autoDetectWeijian = false,
        autoDetectArbitraryGrid = false
    ),
    val pad0BoardSpec: Pad0BoardSpec = Pad0BoardSpec.AUTO,
    val pad0AllowDiagonal: Boolean = false,
    val pad0MaxSteps: Int = 52,                  // Isolated from TOS maxSteps (prevents 80–200 Weijian budgets bloating P&D 0 strokes!)
    val pad0BeamWidth: Int = 180,
    val pad0StepDurationMs: Long = 68L,
    val pad0TestModeOnlyDraw: Boolean = true,
    val pad0CountdownSeconds: Int = 0,
    val pad0ShowEmergencyStop: Boolean = true,
    val pad0ShowFloatingRecordButton: Boolean = true,
    val pad0MultiFrameCount: Int = 2,
    val pad0UseAiRecognizer: Boolean = true,
    val pad0ShowPathOverlay: Boolean = true,
    val pad0ShowOrbBadgesOnPath: Boolean = true,
    val pad0TrainingDataCollectionEnabled: Boolean = true,
    val pad0LockCustomBoardOpsAcrossTurns: Boolean = false,
    val pad0CaptureMode: CaptureMode = CaptureMode.ACCESSIBILITY,
    val pad0TouchEngineMode: TouchEngineMode = TouchEngineMode.AUTO_PREFER_SHIZUKU,
    val pad0InvertDragX: Boolean = false,
    val pad0InvertDragY: Boolean = false,
    val pad0FloatingBarVertical: Boolean = false,
    val pad0FloatingBarDockRight: Boolean = false,
    val pad0FloatingBarPosXRatio: Float = -1f,
    val pad0FloatingBarPosYRatio: Float = -1f,
    val pad0FloatingPanelHeightDp: Int = 0,
    val pad0CurrentWave: Int = 1,
    val pad0TouchMode: Pad0TouchMode = Pad0TouchMode.CHAINED_SMOOTH,
    val pad0AutoParkBottomLeft: Boolean = true,  // P&D 0 Accessibility mode: park virtual deviceId=-1 at bottom-left margin after swipe
    val pad0ActivePresetId: String = TeamPresetRepository.ID_PAD0_GENERAL,
    val pad0SkillConfig: Pad0ActiveSkillConfig = Pad0ActiveSkillConfig(),

    // Classic Puzzle & Dragons (パズル＆ドラゴンズ) strictly isolated settings
    val padClassicCalibration: BoardCalibration = BoardCalibration(
        leftRatio = 0.008f,
        rightRatio = 0.992f,
        bottomRatio = 0.953f,
        heightScale = 1.000f,
        autoDetectWeijian = false,
        autoDetectArbitraryGrid = false
    ),
    val padClassicBoardSpec: Pad0BoardSpec = Pad0BoardSpec.AUTO,
    val padClassicAllowDiagonal: Boolean = true, // Classic P&D native OpenGL supports smooth 8-way diagonals!
    val padClassicMaxSteps: Int = 60,
    val padClassicBeamWidth: Int = 180,
    val padClassicStepDurationMs: Long = 68L,
    val padClassicTestModeOnlyDraw: Boolean = true,
    val padClassicCountdownSeconds: Int = 0,
    val padClassicShowEmergencyStop: Boolean = true,
    val padClassicShowFloatingRecordButton: Boolean = true,
    val padClassicMultiFrameCount: Int = 2,
    val padClassicUseAiRecognizer: Boolean = true,
    val padClassicShowPathOverlay: Boolean = true,
    val padClassicShowOrbBadgesOnPath: Boolean = true,
    val padClassicTrainingDataCollectionEnabled: Boolean = true,
    val padClassicLockCustomBoardOpsAcrossTurns: Boolean = false,
    val padClassicCaptureMode: CaptureMode = CaptureMode.ACCESSIBILITY,
    val padClassicTouchEngineMode: TouchEngineMode = TouchEngineMode.AUTO_PREFER_SHIZUKU,
    val padClassicInvertDragX: Boolean = false,
    val padClassicInvertDragY: Boolean = false,
    val padClassicFloatingBarVertical: Boolean = false,
    val padClassicFloatingBarDockRight: Boolean = false,
    val padClassicFloatingBarPosXRatio: Float = -1f,
    val padClassicFloatingBarPosYRatio: Float = -1f,
    val padClassicFloatingPanelHeightDp: Int = 0,
    val padClassicCurrentWave: Int = 1,
    val padClassicActivePresetId: String = TeamPresetRepository.ID_PAD_CLASSIC_GENERAL,
    val padClassicSkillConfig: PadClassicActiveSkillConfig = PadClassicActiveSkillConfig()
) {
    val autoEnemySkillOcrEnabled: Boolean
        get() = autoCapturePreBattleStageInfo || autoCaptureInBattleEnemyInfo

    fun maxStepsFor(profile: GameProfile): Int = when (profile) {
        GameProfile.TOS -> maxSteps
        GameProfile.PAD0 -> pad0MaxSteps
        GameProfile.PAD_CLASSIC -> padClassicMaxSteps
    }

    fun withMaxStepsFor(profile: GameProfile, steps: Int): AppSettings = when (profile) {
        GameProfile.TOS -> copy(maxSteps = steps.coerceIn(8, 300))
        GameProfile.PAD0 -> copy(pad0MaxSteps = steps.coerceIn(8, 120))
        GameProfile.PAD_CLASSIC -> copy(padClassicMaxSteps = steps.coerceIn(8, 160))
    }

    fun beamWidthFor(profile: GameProfile): Int = when (profile) {
        GameProfile.TOS -> beamWidth
        GameProfile.PAD0 -> pad0BeamWidth
        GameProfile.PAD_CLASSIC -> padClassicBeamWidth
    }

    fun withBeamWidthFor(profile: GameProfile, width: Int): AppSettings = when (profile) {
        GameProfile.TOS -> copy(beamWidth = width.coerceIn(32, 800))
        GameProfile.PAD0 -> copy(pad0BeamWidth = width.coerceIn(32, 800))
        GameProfile.PAD_CLASSIC -> copy(padClassicBeamWidth = width.coerceIn(32, 800))
    }

    fun allowDiagonalFor(profile: GameProfile): Boolean = when (profile) {
        GameProfile.TOS -> allowDiagonalMove
        GameProfile.PAD0 -> pad0AllowDiagonal
        GameProfile.PAD_CLASSIC -> padClassicAllowDiagonal
    }

    fun withAllowDiagonalFor(profile: GameProfile, allow: Boolean): AppSettings = when (profile) {
        GameProfile.TOS -> copy(allowDiagonalMove = allow)
        GameProfile.PAD0 -> copy(pad0AllowDiagonal = allow)
        GameProfile.PAD_CLASSIC -> copy(padClassicAllowDiagonal = allow)
    }

    fun stepDurationMsFor(profile: GameProfile): Long = when (profile) {
        GameProfile.TOS -> stepDurationMs
        GameProfile.PAD0 -> pad0StepDurationMs
        GameProfile.PAD_CLASSIC -> padClassicStepDurationMs
    }

    fun withStepDurationMsFor(profile: GameProfile, ms: Long): AppSettings = when (profile) {
        GameProfile.TOS -> copy(stepDurationMs = ms.coerceIn(20L, 140L))
        GameProfile.PAD0 -> copy(pad0StepDurationMs = ms.coerceIn(20L, 140L))
        GameProfile.PAD_CLASSIC -> copy(padClassicStepDurationMs = ms.coerceIn(20L, 140L))
    }

    fun testModeOnlyDrawFor(profile: GameProfile): Boolean = when (profile) {
        GameProfile.TOS -> testModeOnlyDraw
        GameProfile.PAD0 -> pad0TestModeOnlyDraw
        GameProfile.PAD_CLASSIC -> padClassicTestModeOnlyDraw
    }

    fun withTestModeOnlyDrawFor(profile: GameProfile, enabled: Boolean): AppSettings = when (profile) {
        GameProfile.TOS -> copy(testModeOnlyDraw = enabled)
        GameProfile.PAD0 -> copy(pad0TestModeOnlyDraw = enabled)
        GameProfile.PAD_CLASSIC -> copy(padClassicTestModeOnlyDraw = enabled)
    }

    fun countdownSecondsFor(profile: GameProfile): Int = when (profile) {
        GameProfile.TOS -> countdownSeconds
        GameProfile.PAD0 -> pad0CountdownSeconds
        GameProfile.PAD_CLASSIC -> padClassicCountdownSeconds
    }

    fun withCountdownSecondsFor(profile: GameProfile, seconds: Int): AppSettings = when (profile) {
        GameProfile.TOS -> copy(countdownSeconds = seconds.coerceIn(0, 3))
        GameProfile.PAD0 -> copy(pad0CountdownSeconds = seconds.coerceIn(0, 3))
        GameProfile.PAD_CLASSIC -> copy(padClassicCountdownSeconds = seconds.coerceIn(0, 3))
    }

    fun showEmergencyStopFor(profile: GameProfile): Boolean = when (profile) {
        GameProfile.TOS -> showEmergencyStop
        GameProfile.PAD0 -> pad0ShowEmergencyStop
        GameProfile.PAD_CLASSIC -> padClassicShowEmergencyStop
    }

    fun withShowEmergencyStopFor(profile: GameProfile, enabled: Boolean): AppSettings = when (profile) {
        GameProfile.TOS -> copy(showEmergencyStop = enabled)
        GameProfile.PAD0 -> copy(pad0ShowEmergencyStop = enabled)
        GameProfile.PAD_CLASSIC -> copy(padClassicShowEmergencyStop = enabled)
    }

    fun showFloatingRecordButtonFor(profile: GameProfile): Boolean = when (profile) {
        GameProfile.TOS -> showFloatingRecordButton
        GameProfile.PAD0 -> pad0ShowFloatingRecordButton
        GameProfile.PAD_CLASSIC -> padClassicShowFloatingRecordButton
    }

    fun withShowFloatingRecordButtonFor(profile: GameProfile, enabled: Boolean): AppSettings = when (profile) {
        GameProfile.TOS -> copy(showFloatingRecordButton = enabled)
        GameProfile.PAD0 -> copy(pad0ShowFloatingRecordButton = enabled)
        GameProfile.PAD_CLASSIC -> copy(padClassicShowFloatingRecordButton = enabled)
    }

    fun multiFrameCountFor(profile: GameProfile): Int = when (profile) {
        GameProfile.TOS -> multiFrameCount
        GameProfile.PAD0 -> pad0MultiFrameCount
        GameProfile.PAD_CLASSIC -> padClassicMultiFrameCount
    }

    fun withMultiFrameCountFor(profile: GameProfile, count: Int): AppSettings = when (profile) {
        GameProfile.TOS -> copy(multiFrameCount = count.coerceIn(1, 3))
        GameProfile.PAD0 -> copy(pad0MultiFrameCount = count.coerceIn(1, 3))
        GameProfile.PAD_CLASSIC -> copy(padClassicMultiFrameCount = count.coerceIn(1, 3))
    }

    fun useAiRecognizerFor(profile: GameProfile): Boolean = when (profile) {
        GameProfile.TOS -> useAiRecognizer
        GameProfile.PAD0 -> pad0UseAiRecognizer
        GameProfile.PAD_CLASSIC -> padClassicUseAiRecognizer
    }

    fun withUseAiRecognizerFor(profile: GameProfile, enabled: Boolean): AppSettings = when (profile) {
        GameProfile.TOS -> copy(useAiRecognizer = enabled)
        GameProfile.PAD0 -> copy(pad0UseAiRecognizer = enabled)
        GameProfile.PAD_CLASSIC -> copy(padClassicUseAiRecognizer = enabled)
    }

    fun showPathOverlayFor(profile: GameProfile): Boolean = when (profile) {
        GameProfile.TOS -> showPathOverlay
        GameProfile.PAD0 -> pad0ShowPathOverlay
        GameProfile.PAD_CLASSIC -> padClassicShowPathOverlay
    }

    fun withShowPathOverlayFor(profile: GameProfile, enabled: Boolean): AppSettings = when (profile) {
        GameProfile.TOS -> copy(showPathOverlay = enabled)
        GameProfile.PAD0 -> copy(pad0ShowPathOverlay = enabled)
        GameProfile.PAD_CLASSIC -> copy(padClassicShowPathOverlay = enabled)
    }

    fun showOrbBadgesOnPathFor(profile: GameProfile): Boolean = when (profile) {
        GameProfile.TOS -> showOrbBadgesOnPath
        GameProfile.PAD0 -> pad0ShowOrbBadgesOnPath
        GameProfile.PAD_CLASSIC -> padClassicShowOrbBadgesOnPath
    }

    fun withShowOrbBadgesOnPathFor(profile: GameProfile, enabled: Boolean): AppSettings = when (profile) {
        GameProfile.TOS -> copy(showOrbBadgesOnPath = enabled)
        GameProfile.PAD0 -> copy(pad0ShowOrbBadgesOnPath = enabled)
        GameProfile.PAD_CLASSIC -> copy(padClassicShowOrbBadgesOnPath = enabled)
    }

    fun trainingDataCollectionFor(profile: GameProfile): Boolean = when (profile) {
        GameProfile.TOS -> trainingDataCollectionEnabled
        GameProfile.PAD0 -> pad0TrainingDataCollectionEnabled
        GameProfile.PAD_CLASSIC -> padClassicTrainingDataCollectionEnabled
    }

    fun withTrainingDataCollectionFor(profile: GameProfile, enabled: Boolean): AppSettings = when (profile) {
        GameProfile.TOS -> copy(trainingDataCollectionEnabled = enabled)
        GameProfile.PAD0 -> copy(pad0TrainingDataCollectionEnabled = enabled)
        GameProfile.PAD_CLASSIC -> copy(padClassicTrainingDataCollectionEnabled = enabled)
    }

    fun lockCustomBoardOpsFor(profile: GameProfile): Boolean = when (profile) {
        GameProfile.TOS -> lockCustomBoardOpsAcrossTurns
        GameProfile.PAD0 -> pad0LockCustomBoardOpsAcrossTurns
        GameProfile.PAD_CLASSIC -> padClassicLockCustomBoardOpsAcrossTurns
    }

    fun withLockCustomBoardOpsFor(profile: GameProfile, locked: Boolean): AppSettings = when (profile) {
        GameProfile.TOS -> copy(lockCustomBoardOpsAcrossTurns = locked)
        GameProfile.PAD0 -> copy(pad0LockCustomBoardOpsAcrossTurns = locked)
        GameProfile.PAD_CLASSIC -> copy(padClassicLockCustomBoardOpsAcrossTurns = locked)
    }

    fun captureModeFor(profile: GameProfile): CaptureMode = when (profile) {
        GameProfile.TOS -> captureMode
        GameProfile.PAD0 -> pad0CaptureMode
        GameProfile.PAD_CLASSIC -> padClassicCaptureMode
    }

    fun withCaptureModeFor(profile: GameProfile, mode: CaptureMode): AppSettings = when (profile) {
        GameProfile.TOS -> copy(captureMode = mode)
        GameProfile.PAD0 -> copy(pad0CaptureMode = mode)
        GameProfile.PAD_CLASSIC -> copy(padClassicCaptureMode = mode)
    }

    fun touchEngineModeFor(profile: GameProfile): TouchEngineMode = when (profile) {
        GameProfile.TOS -> touchEngineMode
        GameProfile.PAD0 -> pad0TouchEngineMode
        GameProfile.PAD_CLASSIC -> padClassicTouchEngineMode
    }

    fun withTouchEngineModeFor(profile: GameProfile, mode: TouchEngineMode): AppSettings = when (profile) {
        GameProfile.TOS -> copy(touchEngineMode = mode)
        GameProfile.PAD0 -> copy(pad0TouchEngineMode = mode)
        GameProfile.PAD_CLASSIC -> copy(padClassicTouchEngineMode = mode)
    }

    fun invertDragXFor(profile: GameProfile): Boolean = when (profile) {
        GameProfile.TOS -> invertDragX
        GameProfile.PAD0 -> pad0InvertDragX
        GameProfile.PAD_CLASSIC -> padClassicInvertDragX
    }

    fun invertDragYFor(profile: GameProfile): Boolean = when (profile) {
        GameProfile.TOS -> invertDragY
        GameProfile.PAD0 -> pad0InvertDragY
        GameProfile.PAD_CLASSIC -> padClassicInvertDragY
    }

    fun withInvertDragFor(profile: GameProfile, invertX: Boolean, invertY: Boolean): AppSettings = when (profile) {
        GameProfile.TOS -> copy(invertDragX = invertX, invertDragY = invertY)
        GameProfile.PAD0 -> copy(pad0InvertDragX = invertX, pad0InvertDragY = invertY)
        GameProfile.PAD_CLASSIC -> copy(padClassicInvertDragX = invertX, padClassicInvertDragY = invertY)
    }

    fun floatingBarVerticalFor(profile: GameProfile): Boolean = when (profile) {
        GameProfile.TOS -> floatingBarVertical
        GameProfile.PAD0 -> pad0FloatingBarVertical
        GameProfile.PAD_CLASSIC -> padClassicFloatingBarVertical
    }

    fun withFloatingBarVerticalFor(profile: GameProfile, vertical: Boolean): AppSettings = when (profile) {
        GameProfile.TOS -> copy(floatingBarVertical = vertical)
        GameProfile.PAD0 -> copy(pad0FloatingBarVertical = vertical)
        GameProfile.PAD_CLASSIC -> copy(padClassicFloatingBarVertical = vertical)
    }

    fun floatingBarDockRightFor(profile: GameProfile): Boolean = when (profile) {
        GameProfile.TOS -> floatingBarDockRight
        GameProfile.PAD0 -> pad0FloatingBarDockRight
        GameProfile.PAD_CLASSIC -> padClassicFloatingBarDockRight
    }

    fun withFloatingBarDockRightFor(profile: GameProfile, dockRight: Boolean): AppSettings = when (profile) {
        GameProfile.TOS -> copy(floatingBarDockRight = dockRight)
        GameProfile.PAD0 -> copy(pad0FloatingBarDockRight = dockRight)
        GameProfile.PAD_CLASSIC -> copy(padClassicFloatingBarDockRight = dockRight)
    }

    fun floatingBarPosXRatioFor(profile: GameProfile): Float = when (profile) {
        GameProfile.TOS -> floatingBarPosXRatio
        GameProfile.PAD0 -> pad0FloatingBarPosXRatio
        GameProfile.PAD_CLASSIC -> padClassicFloatingBarPosXRatio
    }

    fun floatingBarPosYRatioFor(profile: GameProfile): Float = when (profile) {
        GameProfile.TOS -> floatingBarPosYRatio
        GameProfile.PAD0 -> pad0FloatingBarPosYRatio
        GameProfile.PAD_CLASSIC -> padClassicFloatingBarPosYRatio
    }

    fun withFloatingBarPositionFor(
        profile: GameProfile,
        dockRight: Boolean,
        posXRatio: Float,
        posYRatio: Float
    ): AppSettings = when (profile) {
        GameProfile.TOS -> copy(
            floatingBarDockRight = dockRight,
            floatingBarPosXRatio = posXRatio,
            floatingBarPosYRatio = posYRatio
        )
        GameProfile.PAD0 -> copy(
            pad0FloatingBarDockRight = dockRight,
            pad0FloatingBarPosXRatio = posXRatio,
            pad0FloatingBarPosYRatio = posYRatio
        )
        GameProfile.PAD_CLASSIC -> copy(
            padClassicFloatingBarDockRight = dockRight,
            padClassicFloatingBarPosXRatio = posXRatio,
            padClassicFloatingBarPosYRatio = posYRatio
        )
    }

    fun floatingPanelHeightDpFor(profile: GameProfile): Int = when (profile) {
        GameProfile.TOS -> floatingPanelHeightDp
        GameProfile.PAD0 -> pad0FloatingPanelHeightDp
        GameProfile.PAD_CLASSIC -> padClassicFloatingPanelHeightDp
    }

    fun withFloatingPanelHeightDpFor(profile: GameProfile, heightDp: Int): AppSettings = when (profile) {
        GameProfile.TOS -> copy(floatingPanelHeightDp = heightDp)
        GameProfile.PAD0 -> copy(pad0FloatingPanelHeightDp = heightDp)
        GameProfile.PAD_CLASSIC -> copy(padClassicFloatingPanelHeightDp = heightDp)
    }

    fun currentWaveFor(profile: GameProfile): Int = when (profile) {
        GameProfile.TOS -> 1
        GameProfile.PAD0 -> pad0CurrentWave.coerceIn(1, 20)
        GameProfile.PAD_CLASSIC -> padClassicCurrentWave.coerceIn(1, 20)
    }

    fun withCurrentWaveFor(profile: GameProfile, wave: Int): AppSettings = when (profile) {
        GameProfile.TOS -> this
        GameProfile.PAD0 -> copy(pad0CurrentWave = wave.coerceIn(1, 20))
        GameProfile.PAD_CLASSIC -> copy(padClassicCurrentWave = wave.coerceIn(1, 20))
    }

    fun calibrationFor(profile: GameProfile, isLandscape: Boolean): BoardCalibration = when (profile) {
        GameProfile.TOS -> calibration
        GameProfile.PAD0 -> if (isLandscape) pad0LandscapeCalibration else pad0PortraitCalibration
        GameProfile.PAD_CLASSIC -> padClassicCalibration
    }

    fun withCalibrationFor(profile: GameProfile, isLandscape: Boolean, nextCalib: BoardCalibration): AppSettings =
        when (profile) {
            GameProfile.TOS -> copy(calibration = nextCalib)
            GameProfile.PAD0 -> if (isLandscape) copy(pad0LandscapeCalibration = nextCalib)
            else copy(pad0PortraitCalibration = nextCalib)
            GameProfile.PAD_CLASSIC -> copy(padClassicCalibration = nextCalib)
        }

    fun activePresetIdFor(profile: GameProfile): String = when (profile) {
        GameProfile.TOS -> activePresetId
        GameProfile.PAD0 -> pad0ActivePresetId
        GameProfile.PAD_CLASSIC -> padClassicActivePresetId
    }

    fun withActivePresetIdFor(profile: GameProfile, presetId: String): AppSettings = when (profile) {
        GameProfile.TOS -> copy(activePresetId = presetId)
        GameProfile.PAD0 -> copy(pad0ActivePresetId = presetId)
        GameProfile.PAD_CLASSIC -> copy(padClassicActivePresetId = presetId)
    }

    fun toRuleConfigFor(profile: GameProfile): RuleConfig {
        val steps = maxStepsFor(profile)
        val scaledTimeMs = (550 + (steps - 40).coerceAtLeast(0) * 8).coerceIn(550, 2200)
        return RuleConfig(
            allowDiagonalMove = allowDiagonalFor(profile),
            maxSteps = steps,
            beamWidth = beamWidthFor(profile),
            maxTimeMs = scaledTimeMs,
            topK = 5
        )
    }

    fun toRuleConfig(): RuleConfig = toRuleConfigFor(GameProfile.TOS)

    fun toSwipeConfig(): SwipeConfig = SwipeConfig(
        stepDurationMs = stepDurationMs,
        humanMode = humanMode,
        invertX = invertDragX,
        invertY = invertDragY
    )

    /**
     * Game-aware swipe configuration:
     *  - TOS: preserves classic chained multi-segment swipe & user speed tier verbatim.
     *  - PAD0 (`jp.gungho.hangerss` Unity InputSystem + HyperOS Android 16–17):
     *      1) Selectable [Pad0TouchMode]:
     *         - [Pad0TouchMode.CHAINED_SMOOTH] (default): 6px/85ms prime focus tap + 180ms settle,
     *           smooth monotonic 8px grab lead-in (zero 180° zig-zags!), chunked <=18-step segments
     *           (avoids 4s–7s monolithic strokes that trigger `InputDispatcher: dropping inconsistent event`).
     *         - [Pad0TouchMode.SINGLE_ATOMIC_SMOOTH]: 1 atomic `willContinue=false` stroke with smooth
     *           collinear waypoints (zero zig-zags) + prime tap.
     *         - [Pad0TouchMode.DIRECT_NO_PRIME]: smooth chunked segments without pre-swipe prime tap.
     *      2) HyperOS edge-zone guard clears `GestureStubLeft/Right` (~6.2% width) and bottom 150ms
     *         `Delay region` (~3.85% height) while staying strictly inside each orb's center hitbox.
     *      3) Unity 60Hz-safe speed curve (`>= 48ms/step`, preserving 68ms/82ms/95ms tiers faithfully).
     */
    fun toSwipeConfigFor(
        profile: GameProfile,
        screenWidthPx: Int = 0,
        screenHeightPx: Int = 0
    ): SwipeConfig {
        val profileStepMs = stepDurationMsFor(profile)
        val profileInvertX = invertDragXFor(profile)
        val profileInvertY = invertDragYFor(profile)
        if (profile == GameProfile.PAD_CLASSIC) {
            // Classic P&D (jp.gungho.pad*) native OpenGL 60Hz board physics:
            //  - Zero waypoint jitter (humanMode = false) so 45° diagonals stay dead-center on exact cell vertices;
            //  - Crisp 22..32ms corner-jumping diagonal snap (diagonalSpeedFactor = 0.48f) skips the 0.50 4-cell boundary;
            //  - Firm 55ms pickup & 45ms final settle hold prevent missed first/last swaps.
            return SwipeConfig(
                stepDurationMs = profileStepMs.coerceIn(24L, 140L),
                startHoldMs = 55L,
                endHoldMs = 45L,
                diagonalSpeedFactor = 0.48f,
                humanMode = false,
                maxStepsPerSegment = 18,
                invertX = profileInvertX,
                invertY = profileInvertY
            )
        }
        if (profile != GameProfile.PAD0) return toSwipeConfig()
        val pad0StepMs = when {
            profileStepMs <= 28L -> 48L
            profileStepMs <= 42L -> 56L
            profileStepMs <= 58L -> 62L
            profileStepMs <= 74L -> 70L
            profileStepMs <= 88L -> 82L
            else -> profileStepMs.coerceIn(48L, 140L)
        }
        val edgeMarginPx = if (screenWidthPx > 0) screenWidthPx * 0.062f else 0f
        val bottomInsetPx = if (screenHeightPx > 0) screenHeightPx * 0.0385f else 0f
        val parkBottomLeft = pad0AutoParkBottomLeft && screenHeightPx > 0
        return when (pad0TouchMode) {
            Pad0TouchMode.CHAINED_SMOOTH -> SwipeConfig(
                stepDurationMs = pad0StepMs,
                startHoldMs = 85L,
                endHoldMs = 65L,
                humanMode = false,
                maxStepsPerSegment = 18,
                invertX = profileInvertX,
                invertY = profileInvertY,
                singleAtomicStroke = false,
                primeStartTapBeforeSwipe = true,
                startHoldLeadPx = 8f,
                safeEdgeMarginPx = edgeMarginPx,
                safeBottomInsetPx = bottomInsetPx,
                screenWidthPx = screenWidthPx,
                screenHeightPx = screenHeightPx,
                parkPointerBottomLeftAfterSwipe = parkBottomLeft
            )
            Pad0TouchMode.SINGLE_ATOMIC_SMOOTH -> SwipeConfig(
                stepDurationMs = pad0StepMs,
                startHoldMs = 75L,
                endHoldMs = 60L,
                humanMode = false,
                invertX = profileInvertX,
                invertY = profileInvertY,
                singleAtomicStroke = true,
                primeStartTapBeforeSwipe = true,
                startHoldLeadPx = 6f,
                safeEdgeMarginPx = edgeMarginPx,
                safeBottomInsetPx = bottomInsetPx,
                screenWidthPx = screenWidthPx,
                screenHeightPx = screenHeightPx,
                parkPointerBottomLeftAfterSwipe = parkBottomLeft
            )
            Pad0TouchMode.DIRECT_NO_PRIME -> SwipeConfig(
                stepDurationMs = pad0StepMs,
                startHoldMs = 85L,
                endHoldMs = 65L,
                humanMode = false,
                maxStepsPerSegment = 18,
                invertX = profileInvertX,
                invertY = profileInvertY,
                singleAtomicStroke = false,
                primeStartTapBeforeSwipe = false,
                startHoldLeadPx = 8f,
                safeEdgeMarginPx = edgeMarginPx,
                safeBottomInsetPx = bottomInsetPx,
                screenWidthPx = screenWidthPx,
                screenHeightPx = screenHeightPx,
                parkPointerBottomLeftAfterSwipe = parkBottomLeft
            )
        }
    }
}

class SettingsRepository(private val context: Context) {

    private object Keys {
        val THEME_MODE = intPreferencesKey("ui_theme_mode")
        val APP_LANGUAGE = intPreferencesKey("ui_app_language")
        val CAPTURE_MODE = intPreferencesKey("capture_mode")
        val TOUCH_ENGINE_MODE = intPreferencesKey("touch_engine_mode")
        val FLOATING_BAR_VERTICAL = booleanPreferencesKey("ux_floating_bar_vertical")
        val FLOATING_BAR_DOCK_RIGHT = booleanPreferencesKey("ux_floating_bar_dock_right")
        val FLOATING_BAR_POS_X_RATIO = floatPreferencesKey("ux_floating_bar_pos_x_ratio")
        val FLOATING_BAR_POS_Y_RATIO = floatPreferencesKey("ux_floating_bar_pos_y_ratio")
        val FLOATING_PANEL_HEIGHT_DP = intPreferencesKey("ux_floating_panel_height_dp")
        val LEFT_RATIO = floatPreferencesKey("calib_left_ratio")
        val RIGHT_RATIO = floatPreferencesKey("calib_right_ratio")
        val BOTTOM_RATIO = floatPreferencesKey("calib_bottom_ratio_v2")
        val HEIGHT_SCALE = floatPreferencesKey("calib_height_scale")
        val AUTO_WEIJIAN = booleanPreferencesKey("calib_auto_weijian")
        val AUTO_ARBITRARY = booleanPreferencesKey("calib_auto_arbitrary")

        val MAX_STEPS = intPreferencesKey("solver_max_steps")
        val BEAM_WIDTH = intPreferencesKey("solver_beam_width")
        val ALLOW_DIAGONAL = booleanPreferencesKey("solver_allow_diagonal")

        val TEST_MODE_ONLY_DRAW = booleanPreferencesKey("ux_test_mode_draw")
        val COUNTDOWN_SECONDS = intPreferencesKey("ux_countdown_sec")
        val SHOW_EMERGENCY_STOP = booleanPreferencesKey("ux_show_emergency")
        val SHOW_FLOATING_RECORD_BUTTON = booleanPreferencesKey("ux_show_floating_record_btn")
        val STEP_DURATION_MS = longPreferencesKey("touch_step_ms")
        val HUMAN_MODE = booleanPreferencesKey("touch_human_mode")
        val MULTI_FRAME_COUNT = intPreferencesKey("vision_multi_frames")
        val USE_AI_RECOGNIZER = booleanPreferencesKey("vision_use_ai_recognizer")
        val AUTO_ENEMY_SKILL_OCR_ENABLED = booleanPreferencesKey("vision_auto_enemy_skill_ocr")
        val AUTO_CAPTURE_PRE_BATTLE_STAGE = booleanPreferencesKey("vision_auto_capture_pre_battle_stage")
        val AUTO_CAPTURE_IN_BATTLE_ENEMY = booleanPreferencesKey("vision_auto_capture_in_battle_enemy")
        val AUTO_ENEMY_ICON_DETECT_ENABLED = booleanPreferencesKey("vision_auto_enemy_icon_detect")
        val TRAINING_DATA_COLLECTION_ENABLED = booleanPreferencesKey("ml_training_data_collection_enabled")
        val SHOW_PATH_OVERLAY = booleanPreferencesKey("ux_show_path_overlay")
        val SHOW_ORB_BADGES = booleanPreferencesKey("ux_show_orb_badges")
        val LOCK_CUSTOM_BOARD_OPS = booleanPreferencesKey("ux_lock_custom_board_ops")

        val HOLD_REPLAN_ENABLED = booleanPreferencesKey("touch_hold_replan_enabled")
        val HOLD_REPLAN_DELAY_MS = longPreferencesKey("touch_hold_replan_delay_ms")
        val HOLD_REPLAN_SOLVE_TIME_MS = longPreferencesKey("touch_hold_replan_solve_ms")
        val HOLD_REPLAN_NUDGE = booleanPreferencesKey("touch_hold_replan_nudge")
        val INVERT_DRAG_X = booleanPreferencesKey("touch_invert_drag_x")
        val INVERT_DRAG_Y = booleanPreferencesKey("touch_invert_drag_y")
        val ACTIVE_PRESET_ID = stringPreferencesKey("strategy_active_preset_id")

        // Dual-game P&D 0 keys
        val ACTIVE_GAME_PROFILE = stringPreferencesKey("game_active_profile")
        val AUTO_SWITCH_GAME_FG = booleanPreferencesKey("game_auto_switch_fg")
        val PAD0_PORT_LEFT = floatPreferencesKey("pad0_port_left_v2")
        val PAD0_PORT_RIGHT = floatPreferencesKey("pad0_port_right_v2")
        val PAD0_PORT_BOTTOM = floatPreferencesKey("pad0_port_bottom_v2")
        val PAD0_PORT_HSCALE = floatPreferencesKey("pad0_port_hscale_v2")
        val PAD0_LAND_LEFT = floatPreferencesKey("pad0_land_left_v2")
        val PAD0_LAND_RIGHT = floatPreferencesKey("pad0_land_right_v2")
        val PAD0_LAND_BOTTOM = floatPreferencesKey("pad0_land_bottom_v2")
        val PAD0_LAND_HSCALE = floatPreferencesKey("pad0_land_hscale_v2")
        val PAD0_BOARD_SPEC = intPreferencesKey("pad0_board_spec")
        val PAD0_ALLOW_DIAGONAL = booleanPreferencesKey("pad0_allow_diagonal")
        val PAD0_MAX_STEPS = intPreferencesKey("pad0_max_steps")
        val PAD0_BEAM_WIDTH = intPreferencesKey("pad0_beam_width")
        val PAD0_STEP_DURATION_MS = longPreferencesKey("pad0_step_duration_ms")
        val PAD0_TEST_MODE_ONLY_DRAW = booleanPreferencesKey("pad0_test_mode_draw")
        val PAD0_COUNTDOWN_SECONDS = intPreferencesKey("pad0_countdown_sec")
        val PAD0_SHOW_EMERGENCY_STOP = booleanPreferencesKey("pad0_show_emergency")
        val PAD0_SHOW_FLOATING_RECORD_BUTTON = booleanPreferencesKey("pad0_show_floating_record_btn")
        val PAD0_MULTI_FRAME_COUNT = intPreferencesKey("pad0_multi_frames")
        val PAD0_USE_AI_RECOGNIZER = booleanPreferencesKey("pad0_use_ai_recognizer")
        val PAD0_SHOW_PATH_OVERLAY = booleanPreferencesKey("pad0_show_path_overlay")
        val PAD0_SHOW_ORB_BADGES = booleanPreferencesKey("pad0_show_orb_badges")
        val PAD0_TRAINING_DATA_COLLECTION_ENABLED = booleanPreferencesKey("pad0_training_data_collection")
        val PAD0_LOCK_CUSTOM_BOARD_OPS = booleanPreferencesKey("pad0_lock_custom_board_ops")
        val PAD0_CAPTURE_MODE = intPreferencesKey("pad0_capture_mode")
        val PAD0_TOUCH_ENGINE_MODE = intPreferencesKey("pad0_touch_engine_mode")
        val PAD0_INVERT_DRAG_X = booleanPreferencesKey("pad0_invert_drag_x")
        val PAD0_INVERT_DRAG_Y = booleanPreferencesKey("pad0_invert_drag_y")
        val PAD0_FLOATING_BAR_VERTICAL = booleanPreferencesKey("pad0_floating_bar_vertical")
        val PAD0_FLOATING_BAR_DOCK_RIGHT = booleanPreferencesKey("pad0_floating_bar_dock_right")
        val PAD0_FLOATING_BAR_POS_X_RATIO = floatPreferencesKey("pad0_floating_bar_pos_x_ratio")
        val PAD0_FLOATING_BAR_POS_Y_RATIO = floatPreferencesKey("pad0_floating_bar_pos_y_ratio")
        val PAD0_FLOATING_PANEL_HEIGHT_DP = intPreferencesKey("pad0_floating_panel_height_dp")
        val PAD0_CURRENT_WAVE = intPreferencesKey("pad0_current_wave")
        val PAD0_TOUCH_MODE = intPreferencesKey("pad0_touch_mode")
        val PAD0_AUTO_PARK_BOTTOM_LEFT = booleanPreferencesKey("pad0_auto_park_bottom_left")
        val PAD0_ACTIVE_PRESET_ID = stringPreferencesKey("pad0_active_preset_id")
        val PAD0_SKILL_CONFIG_JSON = stringPreferencesKey("pad0_skill_config_json")

        // Classic P&D keys (strictly isolated)
        val PAD_CLASSIC_LEFT = floatPreferencesKey("pad_classic_left_v1")
        val PAD_CLASSIC_RIGHT = floatPreferencesKey("pad_classic_right_v1")
        val PAD_CLASSIC_BOTTOM = floatPreferencesKey("pad_classic_bottom_v1")
        val PAD_CLASSIC_HSCALE = floatPreferencesKey("pad_classic_hscale_v1")
        val PAD_CLASSIC_BOARD_SPEC = intPreferencesKey("pad_classic_board_spec")
        val PAD_CLASSIC_ALLOW_DIAGONAL = booleanPreferencesKey("pad_classic_allow_diagonal")
        val PAD_CLASSIC_MAX_STEPS = intPreferencesKey("pad_classic_max_steps")
        val PAD_CLASSIC_BEAM_WIDTH = intPreferencesKey("pad_classic_beam_width")
        val PAD_CLASSIC_STEP_DURATION_MS = longPreferencesKey("pad_classic_step_duration_ms")
        val PAD_CLASSIC_TEST_MODE_ONLY_DRAW = booleanPreferencesKey("pad_classic_test_mode_draw")
        val PAD_CLASSIC_COUNTDOWN_SECONDS = intPreferencesKey("pad_classic_countdown_sec")
        val PAD_CLASSIC_SHOW_EMERGENCY_STOP = booleanPreferencesKey("pad_classic_show_emergency")
        val PAD_CLASSIC_SHOW_FLOATING_RECORD_BUTTON = booleanPreferencesKey("pad_classic_show_floating_record_btn")
        val PAD_CLASSIC_MULTI_FRAME_COUNT = intPreferencesKey("pad_classic_multi_frames")
        val PAD_CLASSIC_USE_AI_RECOGNIZER = booleanPreferencesKey("pad_classic_use_ai_recognizer")
        val PAD_CLASSIC_SHOW_PATH_OVERLAY = booleanPreferencesKey("pad_classic_show_path_overlay")
        val PAD_CLASSIC_SHOW_ORB_BADGES = booleanPreferencesKey("pad_classic_show_orb_badges")
        val PAD_CLASSIC_TRAINING_DATA_COLLECTION_ENABLED = booleanPreferencesKey("pad_classic_training_data_collection")
        val PAD_CLASSIC_LOCK_CUSTOM_BOARD_OPS = booleanPreferencesKey("pad_classic_lock_custom_board_ops")
        val PAD_CLASSIC_CAPTURE_MODE = intPreferencesKey("pad_classic_capture_mode")
        val PAD_CLASSIC_TOUCH_ENGINE_MODE = intPreferencesKey("pad_classic_touch_engine_mode")
        val PAD_CLASSIC_INVERT_DRAG_X = booleanPreferencesKey("pad_classic_invert_drag_x")
        val PAD_CLASSIC_INVERT_DRAG_Y = booleanPreferencesKey("pad_classic_invert_drag_y")
        val PAD_CLASSIC_FLOATING_BAR_VERTICAL = booleanPreferencesKey("pad_classic_floating_bar_vertical")
        val PAD_CLASSIC_FLOATING_BAR_DOCK_RIGHT = booleanPreferencesKey("pad_classic_floating_bar_dock_right")
        val PAD_CLASSIC_FLOATING_BAR_POS_X_RATIO = floatPreferencesKey("pad_classic_floating_bar_pos_x_ratio")
        val PAD_CLASSIC_FLOATING_BAR_POS_Y_RATIO = floatPreferencesKey("pad_classic_floating_bar_pos_y_ratio")
        val PAD_CLASSIC_FLOATING_PANEL_HEIGHT_DP = intPreferencesKey("pad_classic_floating_panel_height_dp")
        val PAD_CLASSIC_CURRENT_WAVE = intPreferencesKey("pad_classic_current_wave")
        val PAD_CLASSIC_ACTIVE_PRESET_ID = stringPreferencesKey("pad_classic_active_preset_id")
        val PAD_CLASSIC_SKILL_CONFIG_JSON = stringPreferencesKey("pad_classic_skill_config_json")
    }

    private val pad0Json = Json { ignoreUnknownKeys = true; encodeDefaults = true }

    private fun readFromPrefs(p: Preferences): AppSettings = AppSettings(
        themeMode = ThemeMode.fromOrdinalSafe(p[Keys.THEME_MODE]),
        language = AppLanguage.fromOrdinalSafe(p[Keys.APP_LANGUAGE]),
        captureMode = CaptureMode.fromOrdinalSafe(p[Keys.CAPTURE_MODE]),
        touchEngineMode = TouchEngineMode.fromOrdinalSafe(p[Keys.TOUCH_ENGINE_MODE]),
        floatingBarVertical = p[Keys.FLOATING_BAR_VERTICAL] ?: false,
        floatingBarDockRight = p[Keys.FLOATING_BAR_DOCK_RIGHT] ?: false,
        floatingBarPosXRatio = p[Keys.FLOATING_BAR_POS_X_RATIO] ?: -1f,
        floatingBarPosYRatio = p[Keys.FLOATING_BAR_POS_Y_RATIO] ?: -1f,
        floatingPanelHeightDp = (p[Keys.FLOATING_PANEL_HEIGHT_DP] ?: 0).let { if (it <= 0) 0 else it.coerceIn(140, 760) },
        calibration = BoardCalibration(
            leftRatio = p[Keys.LEFT_RATIO] ?: 0.0f,
            rightRatio = p[Keys.RIGHT_RATIO] ?: 1.0f,
            bottomRatio = p[Keys.BOTTOM_RATIO] ?: BoardCalibration.AUTO_BOTTOM_RATIO,
            heightScale = p[Keys.HEIGHT_SCALE] ?: 1.0f,
            autoDetectWeijian = p[Keys.AUTO_WEIJIAN] ?: true,
            autoDetectArbitraryGrid = p[Keys.AUTO_ARBITRARY] ?: false
        ),
        maxSteps = (p[Keys.MAX_STEPS] ?: 28).coerceIn(8, 300),
        beamWidth = (p[Keys.BEAM_WIDTH] ?: 180).coerceIn(32, 800),
        allowDiagonalMove = p[Keys.ALLOW_DIAGONAL] ?: true,
        testModeOnlyDraw = p[Keys.TEST_MODE_ONLY_DRAW] ?: true,
        countdownSeconds = (p[Keys.COUNTDOWN_SECONDS] ?: 0).coerceIn(0, 3),
        showEmergencyStop = p[Keys.SHOW_EMERGENCY_STOP] ?: true,
        showFloatingRecordButton = p[Keys.SHOW_FLOATING_RECORD_BUTTON] ?: true,
        stepDurationMs = (p[Keys.STEP_DURATION_MS] ?: 68L).coerceIn(20L, 140L),
        humanMode = p[Keys.HUMAN_MODE] ?: false,
        multiFrameCount = (p[Keys.MULTI_FRAME_COUNT] ?: 2).coerceIn(1, 3),
        useAiRecognizer = p[Keys.USE_AI_RECOGNIZER] ?: true,
        autoCapturePreBattleStageInfo = p[Keys.AUTO_CAPTURE_PRE_BATTLE_STAGE] ?: (p[Keys.AUTO_ENEMY_SKILL_OCR_ENABLED] ?: true),
        autoCaptureInBattleEnemyInfo = p[Keys.AUTO_CAPTURE_IN_BATTLE_ENEMY] ?: (p[Keys.AUTO_ENEMY_SKILL_OCR_ENABLED] ?: true),
        autoEnemyIconDetectEnabled = p[Keys.AUTO_ENEMY_ICON_DETECT_ENABLED] ?: true,
        trainingDataCollectionEnabled = p[Keys.TRAINING_DATA_COLLECTION_ENABLED] ?: true,
        showPathOverlay = p[Keys.SHOW_PATH_OVERLAY] ?: true,
        showOrbBadgesOnPath = p[Keys.SHOW_ORB_BADGES] ?: true,
        lockCustomBoardOpsAcrossTurns = p[Keys.LOCK_CUSTOM_BOARD_OPS] ?: false,
        holdReplanEnabled = p[Keys.HOLD_REPLAN_ENABLED] ?: false,
        holdReplanDelayMs = (p[Keys.HOLD_REPLAN_DELAY_MS] ?: 560L).coerceIn(240L, 900L),
        holdReplanSolveTimeMs = (p[Keys.HOLD_REPLAN_SOLVE_TIME_MS] ?: 400L).coerceIn(150L, 3500L),
        holdReplanNudge = p[Keys.HOLD_REPLAN_NUDGE] ?: true,
        invertDragX = p[Keys.INVERT_DRAG_X] ?: false,
        invertDragY = p[Keys.INVERT_DRAG_Y] ?: false,
        activePresetId = p[Keys.ACTIVE_PRESET_ID] ?: "builtin_general",
        activeGameProfile = GameProfile.fromCode(p[Keys.ACTIVE_GAME_PROFILE]),
        autoSwitchGameByForeground = p[Keys.AUTO_SWITCH_GAME_FG] ?: true,
        pad0PortraitCalibration = BoardCalibration(
            leftRatio = p[Keys.PAD0_PORT_LEFT] ?: 0.017f,
            rightRatio = p[Keys.PAD0_PORT_RIGHT] ?: 0.983f,
            bottomRatio = p[Keys.PAD0_PORT_BOTTOM] ?: 0.994f,
            heightScale = p[Keys.PAD0_PORT_HSCALE] ?: 1.010f,
            autoDetectWeijian = false,
            autoDetectArbitraryGrid = false
        ),
        pad0LandscapeCalibration = BoardCalibration(
            leftRatio = p[Keys.PAD0_LAND_LEFT] ?: 0.535f,
            rightRatio = p[Keys.PAD0_LAND_RIGHT] ?: 0.945f,
            bottomRatio = p[Keys.PAD0_LAND_BOTTOM] ?: 0.880f,
            heightScale = p[Keys.PAD0_LAND_HSCALE] ?: 1.010f,
            autoDetectWeijian = false,
            autoDetectArbitraryGrid = false
        ),
        pad0BoardSpec = Pad0BoardSpec.fromOrdinalSafe(p[Keys.PAD0_BOARD_SPEC]),
        pad0AllowDiagonal = p[Keys.PAD0_ALLOW_DIAGONAL] ?: false,
        pad0MaxSteps = (p[Keys.PAD0_MAX_STEPS] ?: 52).coerceIn(8, 120),
        pad0BeamWidth = (p[Keys.PAD0_BEAM_WIDTH] ?: 180).coerceIn(32, 800),
        pad0StepDurationMs = (p[Keys.PAD0_STEP_DURATION_MS] ?: 68L).coerceIn(20L, 140L),
        pad0TestModeOnlyDraw = p[Keys.PAD0_TEST_MODE_ONLY_DRAW] ?: true,
        pad0CountdownSeconds = (p[Keys.PAD0_COUNTDOWN_SECONDS] ?: 0).coerceIn(0, 3),
        pad0ShowEmergencyStop = p[Keys.PAD0_SHOW_EMERGENCY_STOP] ?: true,
        pad0ShowFloatingRecordButton = p[Keys.PAD0_SHOW_FLOATING_RECORD_BUTTON] ?: true,
        pad0MultiFrameCount = (p[Keys.PAD0_MULTI_FRAME_COUNT] ?: 2).coerceIn(1, 3),
        pad0UseAiRecognizer = p[Keys.PAD0_USE_AI_RECOGNIZER] ?: true,
        pad0ShowPathOverlay = p[Keys.PAD0_SHOW_PATH_OVERLAY] ?: true,
        pad0ShowOrbBadgesOnPath = p[Keys.PAD0_SHOW_ORB_BADGES] ?: true,
        pad0TrainingDataCollectionEnabled = p[Keys.PAD0_TRAINING_DATA_COLLECTION_ENABLED] ?: true,
        pad0LockCustomBoardOpsAcrossTurns = p[Keys.PAD0_LOCK_CUSTOM_BOARD_OPS] ?: false,
        pad0CaptureMode = CaptureMode.fromOrdinalSafe(p[Keys.PAD0_CAPTURE_MODE]),
        pad0TouchEngineMode = TouchEngineMode.fromOrdinalSafe(p[Keys.PAD0_TOUCH_ENGINE_MODE]),
        pad0InvertDragX = p[Keys.PAD0_INVERT_DRAG_X] ?: false,
        pad0InvertDragY = p[Keys.PAD0_INVERT_DRAG_Y] ?: false,
        pad0FloatingBarVertical = p[Keys.PAD0_FLOATING_BAR_VERTICAL] ?: false,
        pad0FloatingBarDockRight = p[Keys.PAD0_FLOATING_BAR_DOCK_RIGHT] ?: false,
        pad0FloatingBarPosXRatio = p[Keys.PAD0_FLOATING_BAR_POS_X_RATIO] ?: -1f,
        pad0FloatingBarPosYRatio = p[Keys.PAD0_FLOATING_BAR_POS_Y_RATIO] ?: -1f,
        pad0FloatingPanelHeightDp = (p[Keys.PAD0_FLOATING_PANEL_HEIGHT_DP] ?: 0).let { if (it <= 0) 0 else it.coerceIn(140, 760) },
        pad0CurrentWave = (p[Keys.PAD0_CURRENT_WAVE] ?: 1).coerceIn(1, 20),
        pad0TouchMode = Pad0TouchMode.fromOrdinalSafe(p[Keys.PAD0_TOUCH_MODE]),
        pad0AutoParkBottomLeft = p[Keys.PAD0_AUTO_PARK_BOTTOM_LEFT] ?: true,
        pad0ActivePresetId = p[Keys.PAD0_ACTIVE_PRESET_ID] ?: TeamPresetRepository.ID_PAD0_GENERAL,
        pad0SkillConfig = p[Keys.PAD0_SKILL_CONFIG_JSON]?.let { raw ->
            runCatching { pad0Json.decodeFromString<Pad0ActiveSkillConfig>(raw) }.getOrNull()
        } ?: Pad0ActiveSkillConfig(),
        padClassicCalibration = BoardCalibration(
            leftRatio = p[Keys.PAD_CLASSIC_LEFT] ?: 0.008f,
            rightRatio = p[Keys.PAD_CLASSIC_RIGHT] ?: 0.992f,
            bottomRatio = p[Keys.PAD_CLASSIC_BOTTOM] ?: 0.953f,
            heightScale = p[Keys.PAD_CLASSIC_HSCALE] ?: 1.000f,
            autoDetectWeijian = false,
            autoDetectArbitraryGrid = false
        ),
        padClassicBoardSpec = Pad0BoardSpec.fromOrdinalSafe(p[Keys.PAD_CLASSIC_BOARD_SPEC]),
        padClassicAllowDiagonal = p[Keys.PAD_CLASSIC_ALLOW_DIAGONAL] ?: true,
        padClassicMaxSteps = (p[Keys.PAD_CLASSIC_MAX_STEPS] ?: 60).coerceIn(8, 160),
        padClassicBeamWidth = (p[Keys.PAD_CLASSIC_BEAM_WIDTH] ?: 180).coerceIn(32, 800),
        padClassicStepDurationMs = (p[Keys.PAD_CLASSIC_STEP_DURATION_MS] ?: 68L).coerceIn(20L, 140L),
        padClassicTestModeOnlyDraw = p[Keys.PAD_CLASSIC_TEST_MODE_ONLY_DRAW] ?: true,
        padClassicCountdownSeconds = (p[Keys.PAD_CLASSIC_COUNTDOWN_SECONDS] ?: 0).coerceIn(0, 3),
        padClassicShowEmergencyStop = p[Keys.PAD_CLASSIC_SHOW_EMERGENCY_STOP] ?: true,
        padClassicShowFloatingRecordButton = p[Keys.PAD_CLASSIC_SHOW_FLOATING_RECORD_BUTTON] ?: true,
        padClassicMultiFrameCount = (p[Keys.PAD_CLASSIC_MULTI_FRAME_COUNT] ?: 2).coerceIn(1, 3),
        padClassicUseAiRecognizer = p[Keys.PAD_CLASSIC_USE_AI_RECOGNIZER] ?: true,
        padClassicShowPathOverlay = p[Keys.PAD_CLASSIC_SHOW_PATH_OVERLAY] ?: true,
        padClassicShowOrbBadgesOnPath = p[Keys.PAD_CLASSIC_SHOW_ORB_BADGES] ?: true,
        padClassicTrainingDataCollectionEnabled = p[Keys.PAD_CLASSIC_TRAINING_DATA_COLLECTION_ENABLED] ?: true,
        padClassicLockCustomBoardOpsAcrossTurns = p[Keys.PAD_CLASSIC_LOCK_CUSTOM_BOARD_OPS] ?: false,
        padClassicCaptureMode = CaptureMode.fromOrdinalSafe(p[Keys.PAD_CLASSIC_CAPTURE_MODE]),
        padClassicTouchEngineMode = TouchEngineMode.fromOrdinalSafe(p[Keys.PAD_CLASSIC_TOUCH_ENGINE_MODE]),
        padClassicInvertDragX = p[Keys.PAD_CLASSIC_INVERT_DRAG_X] ?: false,
        padClassicInvertDragY = p[Keys.PAD_CLASSIC_INVERT_DRAG_Y] ?: false,
        padClassicFloatingBarVertical = p[Keys.PAD_CLASSIC_FLOATING_BAR_VERTICAL] ?: false,
        padClassicFloatingBarDockRight = p[Keys.PAD_CLASSIC_FLOATING_BAR_DOCK_RIGHT] ?: false,
        padClassicFloatingBarPosXRatio = p[Keys.PAD_CLASSIC_FLOATING_BAR_POS_X_RATIO] ?: -1f,
        padClassicFloatingBarPosYRatio = p[Keys.PAD_CLASSIC_FLOATING_BAR_POS_Y_RATIO] ?: -1f,
        padClassicFloatingPanelHeightDp = (p[Keys.PAD_CLASSIC_FLOATING_PANEL_HEIGHT_DP] ?: 0).let { if (it <= 0) 0 else it.coerceIn(140, 760) },
        padClassicCurrentWave = (p[Keys.PAD_CLASSIC_CURRENT_WAVE] ?: 1).coerceIn(1, 20),
        padClassicActivePresetId = p[Keys.PAD_CLASSIC_ACTIVE_PRESET_ID] ?: TeamPresetRepository.ID_PAD_CLASSIC_GENERAL,
        padClassicSkillConfig = p[Keys.PAD_CLASSIC_SKILL_CONFIG_JSON]?.let { raw ->
            runCatching { pad0Json.decodeFromString<PadClassicActiveSkillConfig>(raw) }.getOrNull()
        } ?: PadClassicActiveSkillConfig()
    )

    val settingsFlow: Flow<AppSettings> = context.autoDoraDataStore.data.map { p -> readFromPrefs(p) }

    suspend fun update(transform: (AppSettings) -> AppSettings) {
        context.autoDoraDataStore.edit { p ->
            val current = readFromPrefs(p)
            val next = transform(current)
            p[Keys.THEME_MODE] = next.themeMode.ordinal
            p[Keys.APP_LANGUAGE] = next.language.ordinal
            p[Keys.CAPTURE_MODE] = next.captureMode.ordinal
            p[Keys.TOUCH_ENGINE_MODE] = next.touchEngineMode.ordinal
            p[Keys.FLOATING_BAR_VERTICAL] = next.floatingBarVertical
            p[Keys.FLOATING_BAR_DOCK_RIGHT] = next.floatingBarDockRight
            p[Keys.FLOATING_BAR_POS_X_RATIO] = if (next.floatingBarPosXRatio < 0f) -1f else next.floatingBarPosXRatio.coerceIn(0f, 1f)
            p[Keys.FLOATING_BAR_POS_Y_RATIO] = if (next.floatingBarPosYRatio < 0f) -1f else next.floatingBarPosYRatio.coerceIn(0f, 0.96f)
            p[Keys.FLOATING_PANEL_HEIGHT_DP] = if (next.floatingPanelHeightDp <= 0) 0 else next.floatingPanelHeightDp.coerceIn(140, 760)
            p[Keys.LEFT_RATIO] = next.calibration.leftRatio.coerceIn(0f, 0.35f)
            p[Keys.RIGHT_RATIO] = next.calibration.rightRatio.coerceIn(0.65f, 1f)
            p[Keys.BOTTOM_RATIO] = if (next.calibration.bottomRatio < 0f) {
                BoardCalibration.AUTO_BOTTOM_RATIO
            } else {
                next.calibration.bottomRatio.coerceIn(0.45f, 1f)
            }
            p[Keys.HEIGHT_SCALE] = next.calibration.heightScale.coerceIn(0.75f, 1.25f)
            p[Keys.AUTO_WEIJIAN] = next.calibration.autoDetectWeijian
            p[Keys.AUTO_ARBITRARY] = next.calibration.autoDetectArbitraryGrid
            p[Keys.MAX_STEPS] = next.maxSteps.coerceIn(8, 300)
            p[Keys.BEAM_WIDTH] = next.beamWidth.coerceIn(32, 800)
            p[Keys.ALLOW_DIAGONAL] = next.allowDiagonalMove
            p[Keys.TEST_MODE_ONLY_DRAW] = next.testModeOnlyDraw
            p[Keys.COUNTDOWN_SECONDS] = next.countdownSeconds.coerceIn(0, 3)
            p[Keys.SHOW_EMERGENCY_STOP] = next.showEmergencyStop
            p[Keys.SHOW_FLOATING_RECORD_BUTTON] = next.showFloatingRecordButton
            p[Keys.STEP_DURATION_MS] = next.stepDurationMs.coerceIn(20L, 140L)
            p[Keys.HUMAN_MODE] = next.humanMode
            p[Keys.MULTI_FRAME_COUNT] = next.multiFrameCount.coerceIn(1, 3)
            p[Keys.USE_AI_RECOGNIZER] = next.useAiRecognizer
            p[Keys.AUTO_CAPTURE_PRE_BATTLE_STAGE] = next.autoCapturePreBattleStageInfo
            p[Keys.AUTO_CAPTURE_IN_BATTLE_ENEMY] = next.autoCaptureInBattleEnemyInfo
            p[Keys.AUTO_ENEMY_SKILL_OCR_ENABLED] = next.autoEnemySkillOcrEnabled
            p[Keys.AUTO_ENEMY_ICON_DETECT_ENABLED] = next.autoEnemyIconDetectEnabled
            p[Keys.TRAINING_DATA_COLLECTION_ENABLED] = next.trainingDataCollectionEnabled
            p[Keys.SHOW_PATH_OVERLAY] = next.showPathOverlay
            p[Keys.SHOW_ORB_BADGES] = next.showOrbBadgesOnPath
            p[Keys.LOCK_CUSTOM_BOARD_OPS] = next.lockCustomBoardOpsAcrossTurns
            p[Keys.HOLD_REPLAN_ENABLED] = next.holdReplanEnabled
            p[Keys.HOLD_REPLAN_DELAY_MS] = next.holdReplanDelayMs.coerceIn(240L, 900L)
            p[Keys.HOLD_REPLAN_SOLVE_TIME_MS] = next.holdReplanSolveTimeMs.coerceIn(150L, 3500L)
            p[Keys.HOLD_REPLAN_NUDGE] = next.holdReplanNudge
            p[Keys.INVERT_DRAG_X] = next.invertDragX
            p[Keys.INVERT_DRAG_Y] = next.invertDragY
            p[Keys.ACTIVE_PRESET_ID] = next.activePresetId
            p[Keys.ACTIVE_GAME_PROFILE] = next.activeGameProfile.code
            p[Keys.AUTO_SWITCH_GAME_FG] = next.autoSwitchGameByForeground
            p[Keys.PAD0_PORT_LEFT] = next.pad0PortraitCalibration.leftRatio.coerceIn(0f, 0.45f)
            p[Keys.PAD0_PORT_RIGHT] = next.pad0PortraitCalibration.rightRatio.coerceIn(0.55f, 1f)
            p[Keys.PAD0_PORT_BOTTOM] = next.pad0PortraitCalibration.bottomRatio.coerceIn(0.45f, 1f)
            p[Keys.PAD0_PORT_HSCALE] = next.pad0PortraitCalibration.heightScale.coerceIn(0.65f, 1.35f)
            p[Keys.PAD0_LAND_LEFT] = next.pad0LandscapeCalibration.leftRatio.coerceIn(0f, 0.65f)
            p[Keys.PAD0_LAND_RIGHT] = next.pad0LandscapeCalibration.rightRatio.coerceIn(0.35f, 1f)
            p[Keys.PAD0_LAND_BOTTOM] = next.pad0LandscapeCalibration.bottomRatio.coerceIn(0.45f, 1f)
            p[Keys.PAD0_LAND_HSCALE] = next.pad0LandscapeCalibration.heightScale.coerceIn(0.65f, 1.35f)
            p[Keys.PAD0_BOARD_SPEC] = next.pad0BoardSpec.ordinal
            p[Keys.PAD0_ALLOW_DIAGONAL] = next.pad0AllowDiagonal
            p[Keys.PAD0_MAX_STEPS] = next.pad0MaxSteps.coerceIn(8, 120)
            p[Keys.PAD0_BEAM_WIDTH] = next.pad0BeamWidth.coerceIn(32, 800)
            p[Keys.PAD0_STEP_DURATION_MS] = next.pad0StepDurationMs.coerceIn(20L, 140L)
            p[Keys.PAD0_TEST_MODE_ONLY_DRAW] = next.pad0TestModeOnlyDraw
            p[Keys.PAD0_COUNTDOWN_SECONDS] = next.pad0CountdownSeconds.coerceIn(0, 3)
            p[Keys.PAD0_SHOW_EMERGENCY_STOP] = next.pad0ShowEmergencyStop
            p[Keys.PAD0_SHOW_FLOATING_RECORD_BUTTON] = next.pad0ShowFloatingRecordButton
            p[Keys.PAD0_MULTI_FRAME_COUNT] = next.pad0MultiFrameCount.coerceIn(1, 3)
            p[Keys.PAD0_USE_AI_RECOGNIZER] = next.pad0UseAiRecognizer
            p[Keys.PAD0_SHOW_PATH_OVERLAY] = next.pad0ShowPathOverlay
            p[Keys.PAD0_SHOW_ORB_BADGES] = next.pad0ShowOrbBadgesOnPath
            p[Keys.PAD0_TRAINING_DATA_COLLECTION_ENABLED] = next.pad0TrainingDataCollectionEnabled
            p[Keys.PAD0_LOCK_CUSTOM_BOARD_OPS] = next.pad0LockCustomBoardOpsAcrossTurns
            p[Keys.PAD0_CAPTURE_MODE] = next.pad0CaptureMode.ordinal
            p[Keys.PAD0_TOUCH_ENGINE_MODE] = next.pad0TouchEngineMode.ordinal
            p[Keys.PAD0_INVERT_DRAG_X] = next.pad0InvertDragX
            p[Keys.PAD0_INVERT_DRAG_Y] = next.pad0InvertDragY
            p[Keys.PAD0_FLOATING_BAR_VERTICAL] = next.pad0FloatingBarVertical
            p[Keys.PAD0_FLOATING_BAR_DOCK_RIGHT] = next.pad0FloatingBarDockRight
            p[Keys.PAD0_FLOATING_BAR_POS_X_RATIO] = if (next.pad0FloatingBarPosXRatio < 0f) -1f else next.pad0FloatingBarPosXRatio.coerceIn(0f, 1f)
            p[Keys.PAD0_FLOATING_BAR_POS_Y_RATIO] = if (next.pad0FloatingBarPosYRatio < 0f) -1f else next.pad0FloatingBarPosYRatio.coerceIn(0f, 0.96f)
            p[Keys.PAD0_FLOATING_PANEL_HEIGHT_DP] = if (next.pad0FloatingPanelHeightDp <= 0) 0 else next.pad0FloatingPanelHeightDp.coerceIn(140, 760)
            p[Keys.PAD0_CURRENT_WAVE] = next.pad0CurrentWave.coerceIn(1, 20)
            p[Keys.PAD0_TOUCH_MODE] = next.pad0TouchMode.ordinal
            p[Keys.PAD0_AUTO_PARK_BOTTOM_LEFT] = next.pad0AutoParkBottomLeft
            p[Keys.PAD0_ACTIVE_PRESET_ID] = next.pad0ActivePresetId
            p[Keys.PAD0_SKILL_CONFIG_JSON] = pad0Json.encodeToString(next.pad0SkillConfig)
            p[Keys.PAD_CLASSIC_LEFT] = next.padClassicCalibration.leftRatio.coerceIn(0f, 0.35f)
            p[Keys.PAD_CLASSIC_RIGHT] = next.padClassicCalibration.rightRatio.coerceIn(0.65f, 1f)
            p[Keys.PAD_CLASSIC_BOTTOM] = next.padClassicCalibration.bottomRatio.coerceIn(0.45f, 1f)
            p[Keys.PAD_CLASSIC_HSCALE] = next.padClassicCalibration.heightScale.coerceIn(0.65f, 1.35f)
            p[Keys.PAD_CLASSIC_BOARD_SPEC] = next.padClassicBoardSpec.ordinal
            p[Keys.PAD_CLASSIC_ALLOW_DIAGONAL] = next.padClassicAllowDiagonal
            p[Keys.PAD_CLASSIC_MAX_STEPS] = next.padClassicMaxSteps.coerceIn(8, 160)
            p[Keys.PAD_CLASSIC_BEAM_WIDTH] = next.padClassicBeamWidth.coerceIn(32, 800)
            p[Keys.PAD_CLASSIC_STEP_DURATION_MS] = next.padClassicStepDurationMs.coerceIn(20L, 140L)
            p[Keys.PAD_CLASSIC_TEST_MODE_ONLY_DRAW] = next.padClassicTestModeOnlyDraw
            p[Keys.PAD_CLASSIC_COUNTDOWN_SECONDS] = next.padClassicCountdownSeconds.coerceIn(0, 3)
            p[Keys.PAD_CLASSIC_SHOW_EMERGENCY_STOP] = next.padClassicShowEmergencyStop
            p[Keys.PAD_CLASSIC_SHOW_FLOATING_RECORD_BUTTON] = next.padClassicShowFloatingRecordButton
            p[Keys.PAD_CLASSIC_MULTI_FRAME_COUNT] = next.padClassicMultiFrameCount.coerceIn(1, 3)
            p[Keys.PAD_CLASSIC_USE_AI_RECOGNIZER] = next.padClassicUseAiRecognizer
            p[Keys.PAD_CLASSIC_SHOW_PATH_OVERLAY] = next.padClassicShowPathOverlay
            p[Keys.PAD_CLASSIC_SHOW_ORB_BADGES] = next.padClassicShowOrbBadgesOnPath
            p[Keys.PAD_CLASSIC_TRAINING_DATA_COLLECTION_ENABLED] = next.padClassicTrainingDataCollectionEnabled
            p[Keys.PAD_CLASSIC_LOCK_CUSTOM_BOARD_OPS] = next.padClassicLockCustomBoardOpsAcrossTurns
            p[Keys.PAD_CLASSIC_CAPTURE_MODE] = next.padClassicCaptureMode.ordinal
            p[Keys.PAD_CLASSIC_TOUCH_ENGINE_MODE] = next.padClassicTouchEngineMode.ordinal
            p[Keys.PAD_CLASSIC_INVERT_DRAG_X] = next.padClassicInvertDragX
            p[Keys.PAD_CLASSIC_INVERT_DRAG_Y] = next.padClassicInvertDragY
            p[Keys.PAD_CLASSIC_FLOATING_BAR_VERTICAL] = next.padClassicFloatingBarVertical
            p[Keys.PAD_CLASSIC_FLOATING_BAR_DOCK_RIGHT] = next.padClassicFloatingBarDockRight
            p[Keys.PAD_CLASSIC_FLOATING_BAR_POS_X_RATIO] = if (next.padClassicFloatingBarPosXRatio < 0f) -1f else next.padClassicFloatingBarPosXRatio.coerceIn(0f, 1f)
            p[Keys.PAD_CLASSIC_FLOATING_BAR_POS_Y_RATIO] = if (next.padClassicFloatingBarPosYRatio < 0f) -1f else next.padClassicFloatingBarPosYRatio.coerceIn(0f, 0.96f)
            p[Keys.PAD_CLASSIC_FLOATING_PANEL_HEIGHT_DP] = if (next.padClassicFloatingPanelHeightDp <= 0) 0 else next.padClassicFloatingPanelHeightDp.coerceIn(140, 760)
            p[Keys.PAD_CLASSIC_CURRENT_WAVE] = next.padClassicCurrentWave.coerceIn(1, 20)
            p[Keys.PAD_CLASSIC_ACTIVE_PRESET_ID] = next.padClassicActivePresetId
            p[Keys.PAD_CLASSIC_SKILL_CONFIG_JSON] = pad0Json.encodeToString(next.padClassicSkillConfig)
        }
    }
}
