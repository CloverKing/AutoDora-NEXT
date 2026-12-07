package com.autodora.next.overlay

import android.animation.ValueAnimator
import android.annotation.SuppressLint
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.content.res.Configuration
import android.graphics.Color
import android.graphics.Outline
import android.graphics.PixelFormat
import android.graphics.PorterDuff
import android.graphics.PorterDuffColorFilter
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.os.Build
import android.os.IBinder
import android.text.TextUtils
import android.util.DisplayMetrics
import android.util.Log
import android.view.Gravity
import android.view.MotionEvent
import android.view.View
import android.view.ViewOutlineProvider
import android.view.WindowManager
import android.view.animation.DecelerateInterpolator
import android.widget.FrameLayout
import android.widget.HorizontalScrollView
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.TextView
import android.widget.Toast
import androidx.core.app.NotificationCompat
import com.autodora.next.R
import com.autodora.next.capture.AutoGridDetector
import com.autodora.next.capture.BoardCalibration
import com.autodora.next.capture.CaptureRouter
import com.autodora.next.capture.RecordingSaveOutcome
import com.autodora.next.capture.ScreenCaptureSession
import com.autodora.next.capture.ScreenCapturer
import com.autodora.next.capture.ScreenRecordingSession
import com.autodora.next.capture.ScreenRecordingState
import com.autodora.next.data.*
import com.autodora.next.jni.NativeCancelToken
import com.autodora.next.jni.NativeSolver
import com.autodora.next.model.*
import com.autodora.next.touch.AccessibilityServiceBridge
import com.autodora.next.touch.ActiveTouchBackend
import com.autodora.next.touch.DualEngineTouchExecutor
import com.autodora.next.touch.HoldReplanTrigger
import com.autodora.next.touch.Pad0RouletteExecutor
import com.autodora.next.touch.Pad0SkillAutomator
import com.autodora.next.touch.PadClassicSkillAutomator
import com.autodora.next.touch.PathInterpolator
import com.autodora.next.touch.SwipeSpeedPreset
import com.autodora.next.touch.TouchEngineMode
import com.autodora.next.touch.TouchExecutionResult
import com.autodora.next.touch.TouchExecutor
import com.autodora.next.touch.shizuku.ShizukuBridge
import com.autodora.next.ui.LocaleHelper
import com.autodora.next.ui.OverlayPalette
import com.autodora.next.ui.OverlayThemeResolver
import com.autodora.next.data.*
import com.autodora.next.vision.BoardAutoPolicySummary
import com.autodora.next.vision.BoardCaptureQualityGate
import com.autodora.next.vision.BoardRecognizer
import com.autodora.next.vision.BoardTurnStabilityTracker
import com.autodora.next.vision.DarkModalKind
import com.autodora.next.vision.DirectBitmapVisionFrame
import com.autodora.next.vision.EnemySkillKnowledgeMatcher
import com.autodora.next.vision.FlashRevealMemoryTracker
import com.autodora.next.vision.HotReloadEnemySkillParser
import com.autodora.next.vision.HybridBoardRecognizer
import com.autodora.next.vision.LocalCapturedSkillRecord
import com.autodora.next.vision.Pad0BoardRecognizer
import com.autodora.next.vision.PadClassicBoardRecognizer
import com.autodora.next.vision.PaddleOcrOnnxEngine
import com.autodora.next.vision.RecognitionResult
import com.autodora.next.vision.StabilityDecision
import com.autodora.next.vision.StageWaveScriptParser
import com.autodora.next.vision.TosEnemySkillParserV2
import com.autodora.next.vision.WaveTransitionDetector
import dagger.hilt.android.AndroidEntryPoint
import kotlinx.coroutines.*
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.collectLatest
import javax.inject.Inject
import kotlin.math.abs

object OverlayServiceState {
    private val _isRunning = MutableStateFlow(false)
    val isRunning: StateFlow<Boolean> = _isRunning.asStateFlow()
    internal fun setRunning(running: Boolean) {
        _isRunning.value = running
    }
}

private enum class OverlayPhase { IDLE, CALCULATING, MOVING }

@AndroidEntryPoint
class OverlayControllerService : Service() {

    @Inject lateinit var settingsRepository: SettingsRepository
    @Inject lateinit var teamPresetRepository: TeamPresetRepository
    @Inject lateinit var boardRecognizer: BoardRecognizer
    @Inject lateinit var touchExecutor: TouchExecutor
    @Inject lateinit var trainingDataRepository: TrainingDataRepository
    @Inject lateinit var paddleOcrOnnxEngine: PaddleOcrOnnxEngine
    @Inject lateinit var enemyIconOnnxClassifier: com.autodora.next.vision.EnemyIconOnnxClassifier
    @Inject lateinit var enemySkillParserHolder: HotReloadEnemySkillParser
    @Inject lateinit var knowledgeMatcher: EnemySkillKnowledgeMatcher
    @Inject lateinit var stageWaveScriptRepository: StageWaveScriptRepository
    @Inject lateinit var pad0Recognizer: Pad0BoardRecognizer
    @Inject lateinit var padClassicRecognizer: PadClassicBoardRecognizer

    private lateinit var windowManager: WindowManager
    private val serviceScope = CoroutineScope(SupervisorJob() + Dispatchers.Main)

    private var screenW = 1080
    private var screenH = 2400
    private var settings = AppSettings()
    private var lctx: Context = this
    private var presetRecords: List<TeamPresetRecord> = emptyList()
    private var activeWaveChips: List<WaveShieldChip> = emptyList()
    private var bypassedGreySkills: List<BypassedEnemySkill> = emptyList()
    private var activeVisualHints: BoardVisualHints = BoardVisualHints()
    private var activeStageScript: StageWaveScript? = null
    private var activeStageWaveIndex: Int = 1
    private var savedStageScripts: List<StageWaveScript> = emptyList()
    private var totalCollectedTrainingSamples: Int = 0
    private var lastRoulettePlan: RouletteExtractionPlan? = null
    private var pendingPad0BlindMode: Pad0BlindBoardMode? = null
    private var pendingPad0BlindRules: RuleConfig? = null
    private lateinit var palette: OverlayPalette

    private fun isLandscapeScreen(): Boolean {
        resolvePhysicalScreenSize()
        return screenW > screenH
    }

    private fun pad0GridDims(): Pair<Int, Int> = when (settings.pad0BoardSpec) {
        Pad0BoardSpec.GRID_7X6 -> 7 to 6
        Pad0BoardSpec.GRID_5X4 -> 5 to 4
        Pad0BoardSpec.GRID_6X5, Pad0BoardSpec.AUTO -> 6 to 5
    }

    private fun padClassicGridDims(): Pair<Int, Int> = when (settings.padClassicBoardSpec) {
        Pad0BoardSpec.GRID_7X6 -> 7 to 6
        Pad0BoardSpec.GRID_5X4 -> 5 to 4
        Pad0BoardSpec.GRID_6X5, Pad0BoardSpec.AUTO -> 6 to 5
    }

    private fun padGridDimsFor(profile: GameProfile): Pair<Int, Int> = when (profile) {
        GameProfile.PAD0 -> pad0GridDims()
        GameProfile.PAD_CLASSIC -> padClassicGridDims()
        GameProfile.TOS -> 6 to 5
    }

    private fun computePad0Geometry(cols: Int? = null, rows: Int? = null): BoardGeometry {
        val land = isLandscapeScreen()
        val cal = settings.calibrationFor(GameProfile.PAD0, land)
        val (c, r) = if (cols != null && rows != null) cols to rows else pad0GridDims()
        val base = cal.toBase6x5Geometry(screenW, screenH)
        val bw = base.rightPx - base.leftPx
        val aspectH = bw * (r.toFloat() / c.toFloat()) * cal.heightScale
        val topPx = (base.bottomPx - aspectH).coerceAtLeast(0f)
        return BoardGeometry(
            leftPx = base.leftPx,
            topPx = topPx,
            rightPx = base.rightPx,
            bottomPx = base.bottomPx,
            cols = c,
            rows = r,
            isWeijianExpanded = false
        )
    }

    private fun computePadClassicGeometry(cols: Int? = null, rows: Int? = null): BoardGeometry {
        resolvePhysicalScreenSize()
        val cal = settings.calibrationFor(GameProfile.PAD_CLASSIC, isLandscape = false)
        val (c, r) = if (cols != null && rows != null) cols to rows else padClassicGridDims()
        val base = cal.toBase6x5Geometry(screenW, screenH)
        val bw = base.rightPx - base.leftPx
        val aspectH = bw * (r.toFloat() / c.toFloat()) * cal.heightScale
        val topPx = (base.bottomPx - aspectH).coerceAtLeast(0f)
        return BoardGeometry(
            leftPx = base.leftPx,
            topPx = topPx,
            rightPx = base.rightPx,
            bottomPx = base.bottomPx,
            cols = c,
            rows = r,
            isWeijianExpanded = false
        )
    }

    private fun resolvePadGeometryForFrame(profile: GameProfile, vFrame: com.autodora.next.vision.VisionFrame): BoardGeometry {
        val isClassic = profile == GameProfile.PAD_CLASSIC
        val spec = if (isClassic) settings.padClassicBoardSpec else settings.pad0BoardSpec
        fun geomFor(c: Int, r: Int): BoardGeometry {
            val auto = if (isClassic) {
                padClassicRecognizer.autoDetectBoardBounds(vFrame, c, r)
            } else {
                pad0Recognizer.autoDetectBoardBounds(vFrame, c, r)
            }
            return auto ?: if (isClassic) computePadClassicGeometry(c, r) else computePad0Geometry(c, r)
        }
        val (cols, rows) = com.autodora.next.vision.PadGridSpecDetector.resolveDimensions(spec, vFrame) { c, r ->
            geomFor(c, r)
        }
        return geomFor(cols, rows)
    }

    private fun computeGeometryFor(profile: GameProfile): BoardGeometry = when (profile) {
        GameProfile.PAD0 -> computePad0Geometry()
        GameProfile.PAD_CLASSIC -> computePadClassicGeometry()
        GameProfile.TOS -> settings.calibration.toBase6x5Geometry(screenW, screenH)
    }

    // Overlay views
    private lateinit var pathOverlayView: PathOverlayView
    private lateinit var pathParams: WindowManager.LayoutParams
    private lateinit var controlRoot: LinearLayout
    private lateinit var controlParams: WindowManager.LayoutParams
    private lateinit var barRow: LinearLayout
    private lateinit var panelsColumn: LinearLayout
    private lateinit var statusOrbView: FrameLayout
    private lateinit var statusOrbBadge: TextView
    private lateinit var toolbarContainer: LinearLayout
    private val toolbarButtons = ArrayList<ImageView>()
    private var hasRestoredPosition = false
    private var snapAnimator: ValueAnimator? = null

    // Compact All-Icon Main Bar Controls
    private lateinit var solveIconBtn: ImageView
    private lateinit var executeIconBtn: ImageView
    private lateinit var stopIconBtn: ImageView
    private lateinit var pathIconBtn: ImageView
    private lateinit var resultIconBtn: ImageView
    private lateinit var calibIconBtn: ImageView
    private lateinit var tuneIconBtn: ImageView
    private lateinit var recordIconBtn: ImageView
    private lateinit var closeIconBtn: ImageView
    private var currentRecordingState: ScreenRecordingState = ScreenRecordingState.Idle

    // Independent Zero-Shift Floating HUD Status Capsule (own click-through WindowManager window — NEVER shifts panelsColumn!)
    private lateinit var hudBannerPill: TextView
    private lateinit var hudWindowParams: WindowManager.LayoutParams
    private var hudBannerHideJob: Job? = null
    @Volatile private var hudPersistentActive: Boolean = false
    @Volatile private var lastAnnouncedAutoStrategySig: String = ""

    // Active wave shields strip
    private lateinit var activeShieldScroll: HorizontalScrollView
    private lateinit var activeShieldRow: LinearLayout

    // Compact Solution Result Card (with inline ‹ 1/5 › alternative switcher)
    private lateinit var summaryStrip: LinearLayout
    private lateinit var summaryTitle: TextView
    private lateinit var solutionSwitcherBox: LinearLayout
    private lateinit var prevBtn: TextView
    private lateinit var pagerText: TextView
    private lateinit var nextBtn: TextView
    private lateinit var shieldStatusScroll: HorizontalScrollView
    private lateinit var shieldStatusRow: LinearLayout
    private lateinit var groupsScroll: HorizontalScrollView
    private lateinit var groupsRow: LinearLayout

    // Calibration bar
    private lateinit var calibrationBar: LinearLayout
    private val calibNudgeBtns = ArrayList<TextView>()
    private lateinit var calibAutoBtn: TextView
    private lateinit var calibResetBtn: TextView

    // In-game 4-Tab Drawer & Board Editor
    private lateinit var tuningDrawer: OverlayTuningDrawerController
    private lateinit var boardEditor: OverlayBoardEditorController

    // Interactive state
    private var currentPhase = OverlayPhase.IDLE
    private var toolbarExpanded = true
    private var tuningDrawerOpen = false
    private var boardEditorMode = false
    private var showResultCard = true
    private var summaryPillsExpanded = true
    private var hasActivePathPreview = false
    private val isEffectivePathVisible: Boolean
        get() = settings.showPathOverlayFor(settings.activeGameProfile) && hasActivePathPreview
    private var calibrationMode = false
    private var enemyPopupCoveringBoard = false
    private var lastPresetConfigHash: Int = 0
    private var currentGeometry: BoardGeometry? = null
    private var lastRecognition: RecognitionResult? = null
    private var watchedAutoPolicyBoard: BoardState? = null
    private var lastPortraitElements: List<Element> = emptyList()
    private var editedBoard: BoardState? = null
    private val savedEditedBoardByGame = java.util.EnumMap<GameProfile, BoardState>(GameProfile::class.java)
    private val lockedCustomOpsByGame = java.util.EnumMap<GameProfile, BoardState>(GameProfile::class.java)
    private var savedEditedBoard: BoardState?
        get() = savedEditedBoardByGame[settings.activeGameProfile]
        set(value) {
            if (value == null) savedEditedBoardByGame.remove(settings.activeGameProfile)
            else savedEditedBoardByGame[settings.activeGameProfile] = value
        }
    private var lockedCustomOpsTemplate: BoardState?
        get() = lockedCustomOpsByGame[settings.activeGameProfile]
        set(value) {
            if (value == null) lockedCustomOpsByGame.remove(settings.activeGameProfile)
            else lockedCustomOpsByGame[settings.activeGameProfile] = value
        }
    private var prePanelParkedY: Int? = null
    private var helpOverlayRoot: View? = null
    private var lastSolveOutput: SolveOutput? = null
    private var lastPuzzleMaskMissing = false
    private var lastTrafficLightMissing = false
    private var usedMemorizedSnapshot = false
    private var selectedSolutionIdx = 0
    private var activeJob: Job? = null
    private var editorScanJob: Job? = null
    private var backgroundWatchJob: Job? = null
    private var activeCancelToken: NativeCancelToken? = null
    private val flashMemoryTracker = FlashRevealMemoryTracker()

    // Cached clean copies of the latest live board capture so P0 editor corrections preserve matching pixels
    private var lastRawBoardFrameA: android.graphics.Bitmap? = null
    private var lastRawBoardFrameB: android.graphics.Bitmap? = null
    private var lastRawBoardGeom: BoardGeometry? = null
    private var lastRawBoardAiBoard: BoardState? = null
    private var lastRawBoardAvgConf: Float = 0f
    private var lastRawBoardLowConf: List<Int> = emptyList()
    private var lastRawBoardCalibSource: String = "auto"
    private var consecutiveEnemyModalTicks = 0
    private var lastWatchModalHash: Long = 0L
    private var consecutiveStableModalTicks = 0
    private var unauthenticModalRetries = 0
    private var lastOcrModalHash: Long = 0L
    private var lastOcrModalTimeMs: Long = 0L
    @Volatile private var isEnemyOcrRunning = false
    private var waveAutoClearedForTransition = false
    private val waveTransitionDetector = WaveTransitionDetector()
    private var pendingStaticBoardFrame: android.graphics.Bitmap? = null
    private val boardTurnStabilityTracker = BoardTurnStabilityTracker()
    private var lastIconScanTimeMs: Long = 0L
    private var pendingIconClassKey: String = ""
    private var consecutiveIconMatchTicks: Int = 0
    private var lastAppliedIconWaveKey: String = ""
    private var prevSettledPlayableHash: Long = 0L
    private var settledPlayableBoardTicks: Int = 0
    private var prevPuzzleMaskSignature: Long = 0L
    private var confirmedStaticPuzzleTicks: Int = 0

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onCreate() {
        super.onCreate()
        windowManager = getSystemService(Context.WINDOW_SERVICE) as WindowManager
        palette = OverlayThemeResolver.resolve(this, settings.themeMode)
        resolvePhysicalScreenSize()
        createNotificationChannel()
        startForegroundCompat()
        setupOverlayViews()
        applyOverlayTheme()
        OverlayServiceState.setRunning(true)

        // Pre-warm pure-offline PP-OCRv5 server sessions on background IO so the first enemy popup recognizes with 0ms cold start!
        serviceScope.launch(Dispatchers.IO) {
            runCatching { paddleOcrOnnxEngine.warmup() }
        }

        // Dual-engine touch bridge: keep Shizuku status live and notify cleanly if AUTO mode falls back on HyperOS Security Debugging
        ShizukuBridge.refreshStatus(this)
        (touchExecutor as? DualEngineTouchExecutor)?.onShizukuFallbackToAccessibility = { reason ->
            serviceScope.launch(Dispatchers.Main) {
                toast(lctx.getString(R.string.ov_toast_shizuku_fallback_fmt, reason))
                syncDrawerData()
            }
        }
        serviceScope.launch {
            ShizukuBridge.status.collectLatest {
                syncDrawerData()
                if (lastSolveOutput != null) {
                    updateSummaryStrip()
                }
            }
        }

        serviceScope.launch {
            settingsRepository.settingsFlow.collectLatest { latest ->
                val isFirstEmission = !hasRestoredPosition
                val prevProfile = settings.activeGameProfile
                val nextProfile = latest.activeGameProfile
                val gameProfileSwitched = !isFirstEmission && prevProfile != nextProfile
                val presetSwitched = settings.activePresetIdFor(prevProfile) != latest.activePresetIdFor(nextProfile)
                val previewModeChanged = settings.testModeOnlyDrawFor(prevProfile) != latest.testModeOnlyDrawFor(nextProfile)
                val emergencyBtnChanged = settings.showEmergencyStopFor(prevProfile) != latest.showEmergencyStopFor(nextProfile)
                val recordBtnChanged = settings.showFloatingRecordButtonFor(prevProfile) != latest.showFloatingRecordButtonFor(nextProfile)
                val solverSettingChanged = gameProfileSwitched ||
                    settings.allowDiagonalFor(nextProfile) != latest.allowDiagonalFor(nextProfile) ||
                    settings.maxStepsFor(nextProfile) != latest.maxStepsFor(nextProfile) ||
                    settings.beamWidthFor(nextProfile) != latest.beamWidthFor(nextProfile) ||
                    settings.pad0BoardSpec != latest.pad0BoardSpec ||
                    settings.padClassicBoardSpec != latest.padClassicBoardSpec
                val verticalChanged = settings.floatingBarVerticalFor(prevProfile) != latest.floatingBarVerticalFor(nextProfile)
                val dockChanged = settings.floatingBarDockRightFor(prevProfile) != latest.floatingBarDockRightFor(nextProfile)
                val captureModeChanged = settings.captureModeFor(prevProfile) != latest.captureModeFor(nextProfile)
                val swipeTimingChanged = settings.stepDurationMsFor(nextProfile) != latest.stepDurationMsFor(nextProfile) ||
                    settings.pad0TouchMode != latest.pad0TouchMode ||
                    settings.touchEngineModeFor(nextProfile) != latest.touchEngineModeFor(nextProfile) ||
                    settings.pad0AutoParkBottomLeft != latest.pad0AutoParkBottomLeft ||
                    settings.humanMode != latest.humanMode ||
                    settings.invertDragXFor(nextProfile) != latest.invertDragXFor(nextProfile) ||
                    settings.invertDragYFor(nextProfile) != latest.invertDragYFor(nextProfile)
                settings = latest

                val activeLockCustomOps = latest.lockCustomBoardOpsFor(nextProfile)
                val activeCaptureMode = latest.captureModeFor(nextProfile)
                val activeDockRight = latest.floatingBarDockRightFor(nextProfile)
                (touchExecutor as? DualEngineTouchExecutor)?.setMode(latest.touchEngineModeFor(nextProfile))
                if (::boardEditor.isInitialized) {
                    boardEditor.setLockCustomOpsState(activeLockCustomOps)
                }
                if (!activeLockCustomOps) {
                    lockedCustomOpsTemplate = null
                }
                (boardRecognizer as? com.autodora.next.vision.HybridBoardRecognizer)?.useAiModel = latest.useAiRecognizer
                pad0Recognizer.useAiModel = latest.pad0UseAiRecognizer
                padClassicRecognizer.useAiModel = latest.padClassicUseAiRecognizer
                if (CaptureRouter.effectiveMode(activeCaptureMode) == CaptureMode.ACCESSIBILITY &&
                    ScreenCaptureSession.capturer.value != null
                ) {
                    CaptureRouter.releaseMediaProjectionIfRunning(this@OverlayControllerService)
                    if (captureModeChanged && !isFirstEmission) {
                        toast(lctx.getString(R.string.ov_toast_media_released))
                    }
                }
                if (gameProfileSwitched) {
                    // Strictly isolate runtime caches across all 3 games (never leak TOS boards/masks/solutions into P&D!)
                    lastRecognition = null
                    watchedAutoPolicyBoard = null
                    editedBoard = null
                    currentGeometry = null
                    lastRoulettePlan = null
                    pendingPad0BlindMode = null
                    pendingPad0BlindRules = null
                    enemyPopupCoveringBoard = false
                    flashMemoryTracker.clearLock()
                    clearLastBoardSnapshot()
                    resetIdleBoardStabilityCache()
                    if (::boardEditor.isInitialized) {
                        boardEditor.setSavedState(savedEditedBoard != null)
                    }
                    invalidateLastSolution()
                } else if (presetSwitched || previewModeChanged || solverSettingChanged) {
                    invalidateLastSolution()
                } else if (swipeTimingChanged && lastSolveOutput != null) {
                    updateSummaryStrip()
                }
                stopIconBtn.visibility = if (latest.showEmergencyStopFor(nextProfile)) View.VISIBLE else View.GONE
                applyOverlayTheme()
                refreshPathCanvas()
                when {
                    isFirstEmission -> {
                        hasRestoredPosition = true
                        restoreRememberedPosition(latest)
                    }
                    gameProfileSwitched -> {
                        restoreRememberedPosition(latest)
                    }
                    dockChanged -> {
                        snapToDockEdge(activeDockRight, animate = true)
                    }
                    verticalChanged || (activeDockRight && (previewModeChanged || emergencyBtnChanged || captureModeChanged || recordBtnChanged)) -> {
                        snapToDockEdge(activeDockRight, animate = false)
                    }
                }
                ensureAlwaysOnBackgroundWatcher()
                boardEditor.setGameProfile(nextProfile)
                if (calibrationMode) {
                    currentGeometry = computeGeometryFor(nextProfile)
                    refreshPathCanvas()
                }
            }
        }
        serviceScope.launch {
            AccessibilityServiceBridge.foregroundPackage.collectLatest { pkg ->
                if (!settings.autoSwitchGameByForeground || pkg.isBlank()) return@collectLatest
                val detected = GamePackageRegistry.detectProfile(pkg) ?: return@collectLatest
                if (detected != settings.activeGameProfile) {
                    settingsRepository.update { it.copy(activeGameProfile = detected) }
                    toast(lctx.getString(R.string.pad0_toast_switched_fmt, LocaleHelper.gameProfileLabel(lctx, detected)))
                }
            }
        }
        serviceScope.launch {
            ScreenRecordingSession.state.collectLatest { st ->
                currentRecordingState = st
                refreshMainToggleChips()
            }
        }
        serviceScope.launch {
            teamPresetRepository.observePresets().collectLatest { list ->
                presetRecords = list
                val cfgHash = activeTeamPreset().baseConfig.hashCode()
                if (lastPresetConfigHash != 0 && cfgHash != lastPresetConfigHash) {
                    invalidateLastSolution()
                }
                lastPresetConfigHash = cfgHash
                syncDrawerData()
            }
        }
        serviceScope.launch {
            ActiveStrategyStore.activeChips.collectLatest { chips ->
                val changed = chips != activeWaveChips
                activeWaveChips = chips
                if (chips.none { it.autoDetected }) {
                    lastAnnouncedAutoStrategySig = ""
                }
                if (changed && lastSolveOutput != null) {
                    invalidateLastSolution()
                }
                refreshActiveShieldStrip()
                syncDrawerData()
            }
        }
        serviceScope.launch {
            ActiveStrategyStore.bypassedGreySkills.collectLatest { bypassed ->
                bypassedGreySkills = bypassed
                refreshActiveShieldStrip()
                syncDrawerData()
            }
        }
        serviceScope.launch {
            ActiveStrategyStore.activeVisualHints.collectLatest { hints ->
                activeVisualHints = hints
                (boardRecognizer as? HybridBoardRecognizer)?.activeVisualHints = hints
                refreshActiveShieldStrip()
                syncDrawerData()
            }
        }
        serviceScope.launch {
            ActiveStrategyStore.dismissedAutoPolicyCodes.collectLatest {
                refreshActiveShieldStrip()
                updateSummaryStrip()
                refreshPathCanvas()
            }
        }
        serviceScope.launch {
            ActiveStageScriptStore.activeScript.collectLatest { script ->
                activeStageScript = script
                refreshActiveShieldStrip()
                syncDrawerData()
            }
        }
        serviceScope.launch {
            ActiveStageScriptStore.currentWaveIndex.collectLatest { waveIdx ->
                activeStageWaveIndex = waveIdx
                refreshActiveShieldStrip()
                syncDrawerData()
            }
        }
        serviceScope.launch {
            stageWaveScriptRepository.observeScripts().collectLatest { list ->
                savedStageScripts = list
                syncDrawerData()
            }
        }
        serviceScope.launch {
            trainingDataRepository.observeStats().collectLatest { st ->
                totalCollectedTrainingSamples = st.totalSamples
                syncDrawerData()
            }
        }
        serviceScope.launch {
            trainingDataRepository.observeCapturedEnemySkills().collectLatest { list ->
                knowledgeMatcher.updateLocalRecords(
                    list.map { sk ->
                        LocalCapturedSkillRecord(
                            skillHash = sk.skillHash,
                            titleZhTw = sk.titleZhTw,
                            rawBodyZhTw = sk.rawBodyZhTw,
                            sourceType = sk.sourceType,
                            parseStatus = sk.parseStatus,
                            hitCount = sk.hitCount,
                            mappedChips = TrainingDataRepository.decodeMappedChips(sk.mappedChipsJson)
                        )
                    }
                )
            }
        }
        serviceScope.launch {
            ActiveStrategyStore.dismissedAutoPolicyCodes.collectLatest {
                if (lastSolveOutput != null) {
                    invalidateLastSolution()
                } else if (::summaryStrip.isInitialized) {
                    updateSummaryStrip()
                }
            }
        }
    }

    override fun onConfigurationChanged(newConfig: Configuration) {
        super.onConfigurationChanged(newConfig)
        resolvePhysicalScreenSize()
        applyOverlayTheme()
        snapToDockEdge(settings.floatingBarDockRightFor(settings.activeGameProfile), animate = false)
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == ACTION_STOP) {
            stopSelf()
            return START_NOT_STICKY
        }
        return START_STICKY
    }

    private fun cacheLastBoardSnapshot(
        frameA: android.graphics.Bitmap,
        frameB: android.graphics.Bitmap?,
        geom: BoardGeometry,
        aiBoard: BoardState,
        avgConf: Float,
        lowConf: List<Int>,
        calibSource: String
    ) {
        if (frameA.isRecycled) return
        val copyA = runCatching { frameA.copy(android.graphics.Bitmap.Config.ARGB_8888, false) }.getOrNull() ?: return
        val copyB = frameB?.takeIf { !it.isRecycled }?.let {
            runCatching { it.copy(android.graphics.Bitmap.Config.ARGB_8888, false) }.getOrNull()
        }
        clearLastBoardSnapshot()
        lastRawBoardFrameA = copyA
        lastRawBoardFrameB = copyB
        lastRawBoardGeom = geom
        lastRawBoardAiBoard = aiBoard
        lastRawBoardAvgConf = avgConf
        lastRawBoardLowConf = lowConf
        lastRawBoardCalibSource = calibSource
    }

    private fun clearLastBoardSnapshot() {
        lastRawBoardFrameA?.let { if (!it.isRecycled) it.recycle() }
        lastRawBoardFrameB?.let { if (!it.isRecycled) it.recycle() }
        lastRawBoardFrameA = null
        lastRawBoardFrameB = null
        lastRawBoardGeom = null
        lastRawBoardAiBoard = null
        lastRawBoardAvgConf = 0f
        lastRawBoardLowConf = emptyList()
    }

    private fun resetIdleBoardStabilityCache() {
        pendingStaticBoardFrame?.let { if (!it.isRecycled) it.recycle() }
        pendingStaticBoardFrame = null
        boardTurnStabilityTracker.reset()
        prevSettledPlayableHash = 0L
        settledPlayableBoardTicks = 0
        prevPuzzleMaskSignature = 0L
        confirmedStaticPuzzleTicks = 0
    }

    private fun computeControlRootScreenRect(): IntArray? {
        if (!::controlRoot.isInitialized || controlRoot.visibility != View.VISIBLE) return null
        val w = controlRoot.width
        val h = controlRoot.height
        if (w <= 0 || h <= 0) return null
        val loc = IntArray(2)
        runCatching { controlRoot.getLocationOnScreen(loc) }.onFailure { return null }
        return intArrayOf(loc[0] - dp(2), loc[1] - dp(2), loc[0] + w + dp(2), loc[1] + h + dp(2))
    }

    private fun computePuzzleMaskSignature(board: BoardState): Long {
        var sig = 0L
        for (i in board.tileFlags.indices) {
            if ((board.tileFlags[i] and TileFlagBits.PUZZLE_1) != 0 && i < 62) {
                sig = sig or (1L shl i)
            }
        }
        return sig
    }

    override fun onDestroy() {
        snapAnimator?.cancel()
        snapAnimator = null
        hudBannerHideJob?.cancel()
        hudBannerHideJob = null
        backgroundWatchJob?.cancel()
        (touchExecutor as? DualEngineTouchExecutor)?.onShizukuFallbackToAccessibility = null
        triggerEmergencyStop()
        clearLastBoardSnapshot()
        resetIdleBoardStabilityCache()
        runCatching { (boardRecognizer as? com.autodora.next.vision.HybridBoardRecognizer)?.close() }
        runCatching { pad0Recognizer.close() }
        runCatching { padClassicRecognizer.close() }
        runCatching { enemyIconOnnxClassifier.close() }
        runCatching { paddleOcrOnnxEngine.release() }
        dismissOverlayHelpPopup()
        serviceScope.cancel()
        removeOverlayViews()
        // Always release MediaProjection when stopping the floating assistant so system Screen Recorder
        // (e.g., HyperOS / Xiaomi 15) is immediately unlocked even if the user chose Fast Screen Cast mode!
        CaptureRouter.releaseMediaProjectionIfRunning(this)
        OverlayServiceState.setRunning(false)
        super.onDestroy()
    }

    private fun activeCapturer(): ScreenCapturer? =
        CaptureRouter.resolveActiveCapturer(this, settings.captureModeFor(settings.activeGameProfile))

    private fun captureNotReadyMessage(): String = lctx.getString(
        if (CaptureRouter.effectiveMode(settings.captureModeFor(settings.activeGameProfile)) == CaptureMode.ACCESSIBILITY) {
            R.string.ov_toast_capture_need_a11y
        } else {
            R.string.toast_capture_denied
        }
    )

    private fun resolvePhysicalScreenSize() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            val bounds = windowManager.maximumWindowMetrics.bounds
            screenW = bounds.width()
            screenH = bounds.height()
        } else {
            val dm = DisplayMetrics()
            @Suppress("DEPRECATION")
            windowManager.defaultDisplay.getRealMetrics(dm)
            screenW = dm.widthPixels
            screenH = dm.heightPixels
        }
    }

    private fun startForegroundCompat() {
        val notification = NotificationCompat.Builder(this, CHANNEL_ID)
            .setSmallIcon(R.drawable.ic_stat_autodora)
            .setContentTitle("AutoDora-NEXT 悬浮助手运行中")
            .setContentText("点击悬浮胶囊即可识盘解盾或自动转珠")
            .setOngoing(true)
            .setPriority(NotificationCompat.PRIORITY_LOW)
            .build()

        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
            startForeground(NOTIFICATION_ID, notification, ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE)
        } else {
            startForeground(NOTIFICATION_ID, notification)
        }
    }

    private fun activeTeamPreset(): TeamBasePreset {
        val profile = settings.activeGameProfile
        val targetId = settings.activePresetIdFor(profile)
        return presetRecords.firstOrNull { it.preset.id == targetId && it.preset.gameProfile == profile }?.preset
            ?: presetRecords.firstOrNull { it.preset.gameProfile == profile }?.preset
            ?: TeamPresetRepository.defaultBuiltInPresetsForGame(profile).firstOrNull()
            ?: TeamPresetRepository.defaultBuiltInPresets().first()
    }

    private fun applyPuzzleShapeTemplateIfNeeded(board: BoardState): BoardState {
        val pChip = activeWaveChips.firstOrNull { it.id == "puzzle_shield" } ?: return board
        val shapeId = (pChip.paramInt ushr 8) and 0x0F
        if (shapeId <= 0) return board
        if (board.tileFlags.any { (it and TileFlagBits.PUZZLE_1) != 0 }) return board
        val templateCells = WaveShieldCatalog.puzzleShapeTemplateCells(shapeId, board.cols, board.rows)
        if (templateCells.isEmpty()) return board
        val updatedFlags = board.tileFlags.toMutableList()
        for (idx in templateCells) {
            if (idx in updatedFlags.indices) {
                updatedFlags[idx] = updatedFlags[idx] or TileFlagBits.PUZZLE_1
            }
        }
        return board.copy(tileFlags = updatedFlags)
    }

    private fun applyDismissedAutoPoliciesToBoard(board: BoardState): BoardState {
        val dismissed = ActiveStrategyStore.dismissedAutoPolicyCodes.value
        if (dismissed.isEmpty()) return board
        var hazStrip = 0
        if ("purgatory" in dismissed) hazStrip = hazStrip or HazardBits.PURGATORY_FIRE
        if ("electrified" in dismissed) hazStrip = hazStrip or HazardBits.ELECTRIFIED
        if ("weathered" in dismissed) hazStrip = hazStrip or HazardBits.WEATHERED
        if ("thorn" in dismissed) hazStrip = hazStrip or HazardBits.THORN
        if ("evil" in dismissed) hazStrip = hazStrip or HazardBits.EVIL_ENERGY
        if ("ice" in dismissed) hazStrip = hazStrip or HazardBits.ICE_SEALED
        if ("frozen" in dismissed) hazStrip = hazStrip or HazardBits.FROZEN
        if ("petrified" in dismissed) hazStrip = hazStrip or HazardBits.PETRIFIED
        if ("bomb" in dismissed) hazStrip = hazStrip or HazardBits.BOMB
        if ("blood_drain" in dismissed) hazStrip = hazStrip or HazardBits.BLOOD_DRAIN or HazardBits.LOCKED_HURT
        if ("luminous" in dismissed) hazStrip = hazStrip or HazardBits.LUMINOUS

        var flagStrip = 0
        if ("sticky" in dismissed) flagStrip = flagStrip or TileFlagBits.STICKY_TILE or TileFlagBits.TRAIL_CORROSION
        if ("burn" in dismissed) flagStrip = flagStrip or TileFlagBits.BURNING_TILE
        if ("scorch" in dismissed) flagStrip = flagStrip or TileFlagBits.SCORCHING_TILE
        if ("black_hole" in dismissed) flagStrip = flagStrip or TileFlagBits.BLACK_HOLE
        if ("bloodbath" in dismissed) flagStrip = flagStrip or TileFlagBits.END_FORBIDDEN
        if ("miasma" in dismissed) flagStrip = flagStrip or TileFlagBits.MIASMA
        if ("barrier" in dismissed) flagStrip = flagStrip or TileFlagBits.BARRIER_FIRST_WAVE_ONLY
        if ("shattered" in dismissed) flagStrip = flagStrip or TileFlagBits.SHATTERED

        if (hazStrip == 0 && flagStrip == 0) return board
        return board.copy(
            cells = if (hazStrip != 0) board.cells.map { it.copy(hazards = it.hazards and hazStrip.inv()) } else board.cells,
            tileFlags = if (flagStrip != 0) board.tileFlags.map { it and flagStrip.inv() } else board.tileFlags
        )
    }

    private fun activeBoardAutoPolicies(): List<com.autodora.next.vision.BoardAutoPolicyItem> {
        if (settings.activeGameProfile.isPadFamily) return emptyList()
        val activeBoard = savedEditedBoard ?: editedBoard ?: lastRecognition?.board ?: watchedAutoPolicyBoard
            ?: return emptyList()
        val dismissed = ActiveStrategyStore.dismissedAutoPolicyCodes.value
        return BoardAutoPolicySummary.analyze(activeBoard).filterNot { it.code in dismissed }
    }

    private fun composeEffectiveRuleConfig(
        board: BoardState,
        fixedStartCell: Int = -1,
        fastMode: Boolean = false,
        fastMaxStepsCap: Int = 36,
        fastMaxTimeMs: Int = 400
    ): RuleConfig {
        val preset = activeTeamPreset()
        val global = settings.toRuleConfig()
        // Strict 3-tier precedence: System Defaults < Strategy Overrides < Wave Shield Overrides
        val effectiveSteps = if (preset.baseConfig.useSystemSteps) {
            settings.maxSteps
        } else {
            preset.baseConfig.maxSteps
        }.coerceIn(8, 300)
        val effectiveBeam = if (preset.baseConfig.useSystemBeam) {
            settings.beamWidth
        } else {
            preset.baseConfig.beamWidth
        }.coerceIn(40, 600)
        val resolvedManualCharEl = if (preset.baseConfig.useCharacterOrb &&
            preset.baseConfig.characterOrbAutoElement &&
            preset.baseConfig.characterOrbCol in lastPortraitElements.indices &&
            lastPortraitElements[preset.baseConfig.characterOrbCol].isMatchable
        ) {
            lastPortraitElements[preset.baseConfig.characterOrbCol]
        } else {
            preset.baseConfig.characterOrbElement
        }
        val effectiveDiag = if (preset.baseConfig.useSystemDiagonal) {
            settings.allowDiagonalMove
        } else {
            preset.baseConfig.allowDiagonalMove
        }
        val mergedBase = preset.baseConfig.copy(
            allowDiagonalMove = effectiveDiag,
            maxSteps = effectiveSteps,
            beamWidth = effectiveBeam,
            maxTimeMs = maxOf(global.maxTimeMs, preset.baseConfig.maxTimeMs),
            topK = 5,
            fixedStartCell = fixedStartCell,
            characterOrbElement = resolvedManualCharEl
        )
        val canonicalChips = activeWaveChips.map { WaveShieldCatalog.canonicalizeForComposer(it) }
        val rawComposed = RuleComposer.compose(
            base = preset.copy(baseConfig = mergedBase),
            activeChips = canonicalChips,
            board = board
        )
        val dismissedPolicies = ActiveStrategyStore.dismissedAutoPolicyCodes.value
        val composed = if (dismissedPolicies.isEmpty()) {
            rawComposed
        } else {
            rawComposed.copy(
                mustClearElectrified = rawComposed.mustClearElectrified && "electrified" !in dismissedPolicies,
                mustClearBloodDrain = rawComposed.mustClearBloodDrain && "blood_drain" !in dismissedPolicies,
                mustClearBurning = rawComposed.mustClearBurning && "burn" !in dismissedPolicies && "purgatory" !in dismissedPolicies,
                mustClearBomb = rawComposed.mustClearBomb && "bomb" !in dismissedPolicies,
                prioritizeFrozen = rawComposed.prioritizeFrozen && "frozen" !in dismissedPolicies && "ice" !in dismissedPolicies,
                prioritizePetrifiedClear = rawComposed.prioritizePetrifiedClear && "petrified" !in dismissedPolicies
            )
        }
        if (!fastMode) return composed

        // Hold-and-Replan real-time budget driven by user-configurable holdReplanSolveTimeMs (150..3500ms):
        //  - Short budgets (<= 350ms, e.g. classic 5s stages): tight beam/steps keep total turn safe under 2s.
        //  - Medium budgets (351..1000ms): unlocks deeper 52-step / 360-beam search.
        //  - Deep budgets (> 1000ms up to 3500ms, e.g. 10s-25s modern teams): unlocks full configured beam (up to 600)
        //    and up to 80 steps so Hold-and-Replan matches full-power high-combo & complex-shield solving!
        val hasHardShield = activeWaveChips.isNotEmpty() ||
            composed.puzzle1.enabled || composed.puzzle2.enabled ||
            composed.crossShield.requiredCount > 0 ||
            composed.exactTotalCombo >= 0 || composed.exactFirstWaveCombo >= 0
        val budgetMs = fastMaxTimeMs.coerceIn(150, 3500)
        val effectiveTimeMs = if (hasHardShield) maxOf(budgetMs, 220) else budgetMs
        val beamCap = when {
            effectiveTimeMs <= 350 -> if (hasHardShield) 240 else 200
            effectiveTimeMs <= 1000 -> 360
            else -> 600
        }
        val cappedSteps = if (composed.exactSteps > 0) {
            composed.maxSteps
        } else {
            minOf(composed.maxSteps, fastMaxStepsCap.coerceIn(20, 80))
        }
        return composed.copy(
            maxSteps = cappedSteps,
            beamWidth = minOf(composed.beamWidth, beamCap),
            maxTimeMs = effectiveTimeMs,
            topK = 1,
            fixedStartCell = fixedStartCell
        )
    }

    @SuppressLint("ClickableViewAccessibility")
    private fun setupOverlayViews() {
        // 1. Full-screen PathOverlayView (click-through normally; touchable in Calibration or Board Editor Mode!)
        pathOverlayView = PathOverlayView(this)
        pathOverlayView.onCalibrationBoundsChanged = { l, t, r, b, finished ->
            val land = isLandscapeScreen()
            val bw = (r - l).coerceAtLeast(120f)
            val bh = (b - t).coerceAtLeast(100f)
            val (cols, rows) = padGridDimsFor(settings.activeGameProfile)
            val cellW = bw / cols.toFloat()
            val cellH = bh / rows.toFloat()
            currentGeometry = BoardGeometry(l, t, r, b, cols, rows, false)
            if (finished) {
                serviceScope.launch {
                    settingsRepository.update { s ->
                        val curCal = s.calibrationFor(s.activeGameProfile, land)
                        val updated = curCal.copy(
                            leftRatio = (l / screenW).coerceIn(0f, if (land) 0.65f else 0.45f),
                            rightRatio = (r / screenW).coerceIn(if (land) 0.35f else 0.55f, 1f),
                            bottomRatio = (b / screenH).coerceIn(0.45f, 1f),
                            heightScale = (cellH / cellW).coerceIn(0.65f, 1.35f)
                        )
                        s.withCalibrationFor(s.activeGameProfile, land, updated)
                    }
                }
            }
        }
        pathOverlayView.onBoardEditorCellTouched = { row, col ->
            val current = editedBoard
            if (current != null) {
                editedBoard = boardEditor.applyActiveBrush(current, row, col, lastPortraitElements)
                boardEditor.markDirty()
                refreshPathCanvas()
            }
        }
        pathParams = WindowManager.LayoutParams(
            WindowManager.LayoutParams.MATCH_PARENT,
            WindowManager.LayoutParams.MATCH_PARENT,
            WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
            WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE or
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or
                WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN or
                WindowManager.LayoutParams.FLAG_LAYOUT_NO_LIMITS,
            PixelFormat.TRANSLUCENT
        ).apply {
            gravity = Gravity.TOP or Gravity.START
            alpha = 0.72f // Safely below Android 12-17 0.80f MaximumObscuringOpacityForTouch threshold
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
                layoutInDisplayCutoutMode = WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES
            }
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
                fitInsetsTypes = 0
            }
        }
        windowManager.addView(pathOverlayView, pathParams)

        // 2. System-Themed Floating Control Stack (supports Horizontal & Vertical Bar Layouts)
        controlRoot = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(4), dp(4), dp(4), dp(4))
        }

        barRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT,
                LinearLayout.LayoutParams.WRAP_CONTENT
            )
        }

        panelsColumn = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT,
                LinearLayout.LayoutParams.WRAP_CONTENT
            )
        }

        val orbSize = dp(32)
        val orbRingPad = dp(2)
        val circleOutline = object : ViewOutlineProvider() {
            override fun getOutline(view: View, outline: Outline) {
                outline.setOval(0, 0, view.width, view.height)
            }
        }
        statusOrbView = FrameLayout(this).apply {
            elevation = dp(3).toFloat()
            setPadding(orbRingPad, orbRingPad, orbRingPad, orbRingPad)
            layoutParams = LinearLayout.LayoutParams(orbSize, orbSize).apply {
                marginEnd = dp(4)
            }
        }
        val appIconView = ImageView(this).apply {
            setImageResource(R.drawable.ic_overlay_app_orb)
            scaleType = ImageView.ScaleType.CENTER_CROP
            outlineProvider = circleOutline
            clipToOutline = true
            layoutParams = FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.MATCH_PARENT,
                FrameLayout.LayoutParams.MATCH_PARENT
            )
        }
        statusOrbView.addView(appIconView)

        statusOrbBadge = TextView(this).apply {
            textSize = 11f
            typeface = Typeface.DEFAULT_BOLD
            gravity = Gravity.CENTER
            visibility = View.GONE
            outlineProvider = circleOutline
            clipToOutline = true
            layoutParams = FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.MATCH_PARENT,
                FrameLayout.LayoutParams.MATCH_PARENT
            )
        }
        statusOrbView.addView(statusOrbBadge)
        barRow.addView(statusOrbView)

        toolbarContainer = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            elevation = dp(3).toFloat()
            setPadding(dp(4), dp(3), dp(4), dp(3))
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT,
                LinearLayout.LayoutParams.WRAP_CONTENT
            )
        }

        toolbarButtons.clear()
        // Permanent High-Frequency Vector Icon Bar (compact & touch-friendly, zero cluttered text pills!)
        solveIconBtn = makeIconBtn(R.drawable.ic_ov_solve) { startCaptureAndSolve(autoExecuteAfterSolve = false) }
        toolbarButtons.add(solveIconBtn)
        toolbarContainer.addView(solveIconBtn)

        executeIconBtn = makeIconBtn(R.drawable.ic_ov_play) { handleUnifiedExecute() }
        toolbarButtons.add(executeIconBtn)
        toolbarContainer.addView(executeIconBtn)

        stopIconBtn = makeIconBtn(R.drawable.ic_ov_stop) {
            triggerEmergencyStop()
            toast(lctx.getString(R.string.ov_toast_stopped))
        }
        toolbarButtons.add(stopIconBtn)
        toolbarContainer.addView(stopIconBtn)

        // Trajectory path overlay toggle ('线') — persistent per-game preference; never auto-restored by solve!
        pathIconBtn = makeIconBtn(R.drawable.ic_ov_path) {
            val prof = settings.activeGameProfile
            val next = !settings.showPathOverlayFor(prof)
            settings = settings.withShowPathOverlayFor(prof, next)
            serviceScope.launch {
                settingsRepository.update { it.withShowPathOverlayFor(prof, next) }
            }
            if (next && (lastSolveOutput != null || savedEditedBoard != null)) {
                hasActivePathPreview = true
            }
            refreshMainToggleChips()
            refreshPathCanvas()
        }
        toolbarButtons.add(pathIconBtn)
        toolbarContainer.addView(pathIconBtn)

        // Solution result card visibility toggle ('结')
        resultIconBtn = makeIconBtn(R.drawable.ic_ov_result) {
            showResultCard = !showResultCard
            refreshMainToggleChips()
            updateSummaryStrip()
        }
        toolbarButtons.add(resultIconBtn)
        toolbarContainer.addView(resultIconBtn)

        // Board alignment calibration grid toggle ('校')
        calibIconBtn = makeIconBtn(R.drawable.ic_ov_grid) { toggleCalibrationMode() }
        toolbarButtons.add(calibIconBtn)
        toolbarContainer.addView(calibIconBtn)

        // 4-Tab Full-Feature Floating Drawer toggle (快捷 | 策略 | 解盾 | 设置)
        tuneIconBtn = makeIconBtn(R.drawable.ic_ov_tune) { toggleTuningDrawer() }
        toolbarButtons.add(tuneIconBtn)
        toolbarContainer.addView(tuneIconBtn)

        // Built-in MP4 Screen Recorder toggle (visible ONLY in Fast Screen Cast / MediaProjection mode!)
        recordIconBtn = makeIconBtn(R.drawable.ic_ov_record) { toggleBuiltInRecording() }
        toolbarButtons.add(recordIconBtn)
        toolbarContainer.addView(recordIconBtn)

        closeIconBtn = makeIconBtn(R.drawable.ic_ov_close, marginEndDp = 0) { stopSelf() }
        toolbarButtons.add(closeIconBtn)
        toolbarContainer.addView(closeIconBtn)

        barRow.addView(toolbarContainer)
        controlRoot.addView(barRow)
        controlRoot.addView(panelsColumn)

        // Independent Zero-Shift Floating HUD Capsule (added to WindowManager directly, NEVER inside panelsColumn!)
        hudBannerPill = TextView(this).apply {
            textSize = 10.5f
            maxLines = 2
            ellipsize = TextUtils.TruncateAt.END
            typeface = Typeface.DEFAULT_BOLD
            gravity = Gravity.CENTER
            elevation = dp(6).toFloat()
            visibility = View.GONE
            alpha = 0f
            setPadding(dp(11), dp(5), dp(11), dp(5))
            maxWidth = (screenW * 0.86f).toInt()
        }
        hudWindowParams = WindowManager.LayoutParams(
            WindowManager.LayoutParams.WRAP_CONTENT,
            WindowManager.LayoutParams.WRAP_CONTENT,
            WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or
                WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE or
                WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN,
            PixelFormat.TRANSLUCENT
        ).apply {
            gravity = Gravity.TOP or Gravity.CENTER_HORIZONTAL
            alpha = 0.72f // Stay safely below Android 12-17 0.80f untrusted touch-occlusion ceiling
            x = 0
            y = computeHudFloatingY()
        }

        // Active Wave Shield Pills Strip (auto-visible when >=1 shield is active)
        activeShieldScroll = HorizontalScrollView(this).apply {
            isHorizontalScrollBarEnabled = false
            visibility = View.GONE
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT,
                LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply {
                topMargin = dp(2)
                marginStart = dp(34)
            }
        }
        activeShieldRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }
        activeShieldScroll.addView(activeShieldRow)
        panelsColumn.addView(activeShieldScroll)

        // Compact Solution Result Card (controlled by '结' icon; inline ‹ 1/5 › alternative switcher!)
        summaryStrip = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            elevation = dp(2).toFloat()
            visibility = View.GONE
            setPadding(dp(7), dp(4), dp(7), dp(4))
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT,
                LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply {
                topMargin = dp(3)
                marginStart = dp(4)
            }
        }

        val summaryHeaderRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT,
                LinearLayout.LayoutParams.WRAP_CONTENT
            )
        }
        summaryTitle = TextView(this).apply {
            textSize = 9.5f
            setSingleLine(false)
            maxLines = 2
            typeface = Typeface.DEFAULT_BOLD
            maxWidth = (screenW * 0.79f).toInt()
            setOnClickListener {
                summaryPillsExpanded = !summaryPillsExpanded
                shieldStatusScroll.visibility = if (summaryPillsExpanded && shieldStatusRow.childCount > 0) View.VISIBLE else View.GONE
                groupsScroll.visibility = if (summaryPillsExpanded && groupsRow.childCount > 0) View.VISIBLE else View.GONE
            }
        }
        summaryHeaderRow.addView(summaryTitle)

        // Compact Inline Solution Switcher (‹ 1/5 ›) nested neatly inside the result card
        solutionSwitcherBox = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(dp(2), dp(1), dp(2), dp(1))
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT,
                LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply { marginStart = dp(6) }
        }
        prevBtn = makeChipBtn("‹", minW = 18, padH = 4, marginEndDp = 1) { switchSolution(-1) }.apply {
            layoutParams = LinearLayout.LayoutParams(dp(20), dp(20)).apply { marginEnd = dp(1) }
            setPadding(0, 0, 0, 0)
            textSize = 12f
        }
        pagerText = TextView(this).apply {
            text = "1/1"
            textSize = 9.5f
            setSingleLine(true)
            typeface = Typeface.DEFAULT_BOLD
            gravity = Gravity.CENTER
            setPadding(dp(3), 0, dp(3), 0)
        }
        nextBtn = makeChipBtn("›", minW = 18, padH = 4, marginEndDp = 0) { switchSolution(+1) }.apply {
            layoutParams = LinearLayout.LayoutParams(dp(20), dp(20)).apply { marginStart = dp(1) }
            setPadding(0, 0, 0, 0)
            textSize = 12f
        }
        solutionSwitcherBox.addView(prevBtn)
        solutionSwitcherBox.addView(pagerText)
        solutionSwitcherBox.addView(nextBtn)
        summaryHeaderRow.addView(solutionSwitcherBox)
        summaryStrip.addView(summaryHeaderRow)

        shieldStatusScroll = HorizontalScrollView(this).apply {
            isHorizontalScrollBarEnabled = false
            visibility = View.GONE
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT,
                LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply { topMargin = dp(3) }
        }
        shieldStatusRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }
        shieldStatusScroll.addView(shieldStatusRow)
        summaryStrip.addView(shieldStatusScroll)

        groupsScroll = HorizontalScrollView(this).apply {
            isHorizontalScrollBarEnabled = false
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT,
                LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply { topMargin = dp(3) }
        }
        groupsRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
        }
        groupsScroll.addView(groupsRow)
        summaryStrip.addView(groupsScroll)
        panelsColumn.addView(summaryStrip)

        // Slim Calibration Bar (visible only when '校' is ON)
        calibrationBar = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            elevation = dp(2).toFloat()
            visibility = View.GONE
            setPadding(dp(5), dp(3), dp(5), dp(3))
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT,
                LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply {
                topMargin = dp(3)
                marginStart = dp(4)
            }
        }
        calibNudgeBtns.clear()
        val nudgeSpecs = listOf(
            Triple("上", 22, { nudgeCalib(bottomDelta = -0.005f) }),
            Triple("下", 22, { nudgeCalib(bottomDelta = +0.005f) }),
            Triple("窄", 22, { nudgeCalib(sideInsetDelta = +0.004f) }),
            Triple("宽", 22, { nudgeCalib(sideInsetDelta = -0.004f) }),
            Triple("高-", 24, { nudgeCalib(heightScaleDelta = -0.01f) }),
            Triple("高+", 24, { nudgeCalib(heightScaleDelta = +0.01f) })
        )
        for ((lbl, mw, action) in nudgeSpecs) {
            val btn = makeChipBtn(lbl, minW = mw, padH = 4, onClick = action)
            calibNudgeBtns.add(btn)
            calibrationBar.addView(btn)
        }
        calibAutoBtn = makeChipBtn("自动", padH = 5) { runAutoCalibration() }
        calibrationBar.addView(calibAutoBtn)
        calibResetBtn = makeChipBtn("重置", padH = 5, marginEndDp = 0) { resetCalibration() }
        calibrationBar.addView(calibResetBtn)
        panelsColumn.addView(calibrationBar)

        // Interactive Board Editor Brush Bar (Grouped & Wrapped; Save Board -> Solve via Main Floating Bar)
        boardEditor = OverlayBoardEditorController(
            context = this,
            onSaveEditedBoard = {
                val cur = editedBoard ?: return@OverlayBoardEditorController
                val prof = settings.activeGameProfile
                savedEditedBoard = cur
                if (!prof.isPadFamily) {
                    ActiveStrategyStore.reconcileWithEditedBoard(cur)
                }
                if (OverlayBoardEditorController.hasCustomOps(cur)) {
                    lockedCustomOpsTemplate = cur
                } else if (!settings.lockCustomBoardOpsFor(prof)) {
                    lockedCustomOpsTemplate = null
                }
                val cachedA = lastRawBoardFrameA
                val cachedGeom = lastRawBoardGeom
                if (settings.trainingDataCollectionFor(prof) &&
                    cachedA != null && !cachedA.isRecycled &&
                    cachedGeom != null
                ) {
                    trainingDataRepository.recordBoardSample(
                        rawFrameA = cachedA,
                        rawFrameB = lastRawBoardFrameB?.takeIf { !it.isRecycled },
                        geometry = cachedGeom,
                        aiBoard = lastRawBoardAiBoard ?: cur,
                        avgConfidence = lastRawBoardAvgConf,
                        lowConfidenceIndices = lastRawBoardLowConf,
                        activeWaveChips = if (prof.isPadFamily) emptyList() else activeWaveChips,
                        captureMode = settings.captureModeFor(prof).name,
                        domain = when (prof) {
                            GameProfile.PAD0 -> TrainingSampleDomains.PAD0_BOARD_EDITOR_CORRECTION
                            GameProfile.PAD_CLASSIC -> TrainingSampleDomains.PAD_CLASSIC_BOARD_EDITOR_CORRECTION
                            GameProfile.TOS -> TrainingSampleDomains.BOARD_EDITOR_CORRECTION
                        },
                        userCorrectedBoard = cur,
                        calibrationSource = lastRawBoardCalibSource
                    )
                }
                boardEditor.setSavedState(true)
                setBoardEditorMode(false)
                invalidateLastSolution()
                hasActivePathPreview = true
                refreshMainToggleChips()
                refreshActiveShieldStrip()
                syncDrawerData()
                refreshPathCanvas()
                toast(lctx.getString(R.string.ov_toast_board_saved))
            },
            onClearAllMarkers = {
                val cur = editedBoard
                if (cur != null) {
                    val cleared = cur.copy(
                        cells = cur.cells.map { it.copy(variant = Variant.NORMAL, race = RaceType.NONE, hazards = HazardBits.NONE) },
                        tileFlags = List(cur.cols * cur.rows) { TileFlagBits.NONE },
                        orderedCheckpoints = emptyList(),
                        startingBuoyCol = -1,
                        startingBuoyElement = Element.UNKNOWN
                    )
                    editedBoard = cleared
                    if (!settings.activeGameProfile.isPadFamily) {
                        ActiveStrategyStore.reconcileWithEditedBoard(cleared)
                    }
                }
                savedEditedBoard = null
                lockedCustomOpsTemplate = null
                boardEditor.setSavedState(false)
                invalidateLastSolution()
                refreshActiveShieldStrip()
                syncDrawerData()
                refreshPathCanvas()
                toast(lctx.getString(R.string.ov_toast_board_cleared))
            },
            onClearCustomOpsOnly = {
                editedBoard = editedBoard?.let { OverlayBoardEditorController.clearCustomOpsFromBoard(it) }
                savedEditedBoard = savedEditedBoard?.let { OverlayBoardEditorController.clearCustomOpsFromBoard(it) }
                lockedCustomOpsTemplate = null
                boardEditor.markDirty()
                invalidateLastSolution()
                refreshActiveShieldStrip()
                syncDrawerData()
                refreshPathCanvas()
                toast(lctx.getString(R.string.ov_toast_custom_ops_cleared))
            },
            onToggleLockCustomOps = {
                val prof = settings.activeGameProfile
                val nextLock = !settings.lockCustomBoardOpsFor(prof)
                if (nextLock) {
                    val src = editedBoard ?: savedEditedBoard
                    if (src != null && OverlayBoardEditorController.hasCustomOps(src)) {
                        lockedCustomOpsTemplate = src
                    }
                } else {
                    lockedCustomOpsTemplate = null
                }
                serviceScope.launch {
                    settingsRepository.update { it.withLockCustomBoardOpsFor(prof, nextLock) }
                }
            },
            onRescanLiveBoard = { scanLiveBoardForEditor(clearSavedFirst = true, explicitTrigger = true) },
            onCloseEditor = { setBoardEditorMode(false) },
            onShowDrawerHelp = { hTitle, hBody -> showOverlayHelpPopup(hTitle, hBody) },
            onPanelHeightChanged = { clampControlWindowToScreen(currentRightAnchorIfPinned()) },
            onManualHeightDrag = { totalPx, finished -> handleManualPanelHeightDrag(totalPx, finished) }
        )
        boardEditor.setLockCustomOpsState(settings.lockCustomBoardOpsFor(settings.activeGameProfile))
        panelsColumn.addView(boardEditor.rootView)

        // Full-Feature 3-Tab Unified Floating Drawer (快捷 | 策略 | 设置)
        tuningDrawer = OverlayTuningDrawerController(
            context = this,
            onToggleBoardEditor = { toggleBoardEditorMode() },
            onToggleWaveChip = { chip -> ActiveStrategyStore.toggleChip(chip) },
            onUpsertWaveChip = { chip -> ActiveStrategyStore.upsertChip(chip) },
            onClearWaveChips = {
                ActiveStrategyStore.clearAll()
                toast(lctx.getString(R.string.btn_clear))
            },
            onResetStrategy = {
                serviceScope.launch {
                    val profile = settings.activeGameProfile
                    val cur = activeTeamPreset()
                    val rec = presetRecords.firstOrNull { it.preset.id == cur.id && it.preset.gameProfile == profile }
                    val factoryCfg = TeamPresetRepository.defaultBaseConfigFor(cur.id, profile)
                    teamPresetRepository.savePreset(
                        cur.copy(baseConfig = factoryCfg),
                        isBuiltIn = rec?.isBuiltIn ?: false
                    )
                    toast(lctx.getString(R.string.toast_strategy_reset))
                }
            },
            onUpdateActivePresetConfig = { transform ->
                serviceScope.launch {
                    val cur = activeTeamPreset()
                    val rec = presetRecords.firstOrNull { it.preset.id == cur.id }
                    teamPresetRepository.savePreset(
                        cur.copy(baseConfig = transform(cur.baseConfig)),
                        isBuiltIn = rec?.isBuiltIn ?: false
                    )
                }
            },
            onUpdateSettings = { transform ->
                serviceScope.launch { settingsRepository.update(transform) }
            },
            onManualScanEnemyNow = { triggerManualEnemyScan() },
            onActivateStageScript = { script ->
                val firstW = script.waves.firstOrNull()?.waveIndex ?: 1
                ActiveStageScriptStore.activateScript(script, firstW)
                waveTransitionDetector.reset()
                toast(lctx.getString(R.string.knowledge_stage_activated_fmt, script.stageName, script.waves.size))
            },
            onStepStageWave = { delta ->
                val e = ActiveStageScriptStore.stepWave(delta)
                if (e != null) toast(lctx.getString(R.string.ov_toast_stage_wave_next_fmt, e.waveIndex))
            },
            onDeactivateStageScript = { ActiveStageScriptStore.clearActiveScript() },
            onRestoreBypassedSkill = { sk ->
                val restored = ActiveStrategyStore.restoreBypassedSkill(sk)
                toast(lctx.getString(R.string.ov_toast_bypassed_restored_fmt, restored))
            },
            onSwitchGameProfile = { targetProfile ->
                serviceScope.launch {
                    settingsRepository.update { it.copy(activeGameProfile = targetProfile) }
                    invalidateLastSolution()
                    toast(lctx.getString(R.string.pad0_toast_switched_fmt, LocaleHelper.gameProfileLabel(lctx, targetProfile)))
                }
            },
            onCastPad0SkillsNow = { triggerPad0ManualSkillCast() },
            onShowDrawerHelp = { hTitle, hBody -> showOverlayHelpPopup(hTitle, hBody) },
            onPanelHeightChanged = { clampControlWindowToScreen(currentRightAnchorIfPinned()) },
            onManualHeightDrag = { totalPx, finished -> handleManualPanelHeightDrag(totalPx, finished) },
            onClose = { setTuningDrawerOpen(false) }
        )
        panelsColumn.addView(tuningDrawer.rootView)

        controlParams = WindowManager.LayoutParams(
            WindowManager.LayoutParams.WRAP_CONTENT,
            WindowManager.LayoutParams.WRAP_CONTENT,
            WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN,
            PixelFormat.TRANSLUCENT
        ).apply {
            gravity = Gravity.TOP or Gravity.START
            x = dp(6)
            y = dp(38)
        }

        // Drag & Tap handler on 3-state status orb
        var initX = 0
        var initY = 0
        var touchX = 0f
        var touchY = 0f
        var moved = false
        statusOrbView.setOnTouchListener { _, ev ->
            when (ev.action) {
                MotionEvent.ACTION_DOWN -> {
                    snapAnimator?.cancel()
                    initX = controlParams.x
                    initY = controlParams.y
                    touchX = ev.rawX
                    touchY = ev.rawY
                    moved = false
                    true
                }
                MotionEvent.ACTION_MOVE -> {
                    val dx = (ev.rawX - touchX).toInt()
                    val dy = (ev.rawY - touchY).toInt()
                    if (abs(dx) > 8 || abs(dy) > 8) {
                        moved = true
                        if (hasAnyExpandedSubPanel()) {
                            prePanelParkedY = null
                        }
                        val maxX = (screenW - controlRoot.width.coerceAtLeast(dp(40))).coerceAtLeast(0)
                        val maxY = if (hasAnyExpandedSubPanel() && settings.floatingPanelHeightDpFor(settings.activeGameProfile) <= 0) {
                            val ceilingY = computeTeamAvatarSafeCeilingPx()
                            val panelsBottomH = currentPanelsBottomInRoot()
                            minOf((screenH - controlRoot.height.coerceAtLeast(dp(48))).coerceAtLeast(0), (ceilingY - panelsBottomH).coerceAtLeast(getTopSafeInsetPx()))
                        } else {
                            (screenH - controlRoot.height.coerceAtLeast(dp(48))).coerceAtLeast(0)
                        }
                        controlParams.x = (initX + dx).coerceIn(0, maxX)
                        controlParams.y = (initY + dy).coerceIn(0, maxY)
                        windowManager.updateViewLayout(controlRoot, controlParams)
                    }
                    true
                }
                MotionEvent.ACTION_UP -> {
                    if (!moved) {
                        val anchorRight = currentRightAnchorIfPinned()
                        toolbarExpanded = !toolbarExpanded
                        toolbarContainer.visibility = if (toolbarExpanded) View.VISIBLE else View.GONE
                        tuningDrawer.setVisible(toolbarExpanded && tuningDrawerOpen)
                        boardEditor.rootView.visibility = if (toolbarExpanded && boardEditorMode) View.VISIBLE else View.GONE
                        if (!toolbarExpanded) {
                            calibrationBar.visibility = View.GONE
                            summaryStrip.visibility = View.GONE
                            activeShieldScroll.visibility = View.GONE
                        } else {
                            if (calibrationMode) calibrationBar.visibility = View.VISIBLE
                            updateSummaryStrip()
                            refreshActiveShieldStrip()
                        }
                        clampControlWindowToScreen(anchorRight)
                    } else {
                        // Magnetic left/right edge snap + persistent memory for both Horizontal & Vertical modes!
                        val orbCenterX = controlParams.x + barRow.left + statusOrbView.left +
                            (statusOrbView.width.coerceAtLeast(dp(32)) / 2)
                        val nextDockRight = orbCenterX > screenW / 2
                        val yRatio = if (screenH > 0) {
                            (controlParams.y.toFloat() / screenH.toFloat()).coerceIn(0f, 0.96f)
                        } else {
                            -1f
                        }
                        val activeProfile = settings.activeGameProfile
                        val dockChanged = nextDockRight != settings.floatingBarDockRightFor(activeProfile)
                        settings = settings.withFloatingBarPositionFor(
                            profile = activeProfile,
                            dockRight = nextDockRight,
                            posXRatio = -1f,
                            posYRatio = yRatio
                        )
                        if (dockChanged) {
                            applyFloatingBarLayout()
                        }
                        snapToDockEdge(nextDockRight, animate = true)
                        serviceScope.launch {
                            settingsRepository.update {
                                it.withFloatingBarPositionFor(
                                    profile = activeProfile,
                                    dockRight = nextDockRight,
                                    posXRatio = -1f,
                                    posYRatio = yRatio
                                )
                            }
                        }
                    }
                    true
                }
                else -> false
            }
        }
        windowManager.addView(controlRoot, controlParams)
        runCatching { windowManager.addView(hudBannerPill, hudWindowParams) }
    }

    // ==================== Unified Execution ('行') ====================
    private fun handleUnifiedExecute() {
        val activeProfile = settings.activeGameProfile
        if (!activeProfile.isPadFamily && settings.holdReplanEnabled) {
            startHoldAndReplanExecution()
            return
        }
        if (!settings.testModeOnlyDrawFor(activeProfile)) {
            // Preview-Confirm OFF: 1-tap Play directly captures, solves, and auto-swipes!
            startCaptureAndSolve(autoExecuteAfterSolve = true)
            return
        }
        // Preview-Confirm ON: strictly require a freshly calculated solution first!
        if (currentSolution() == null) {
            toast(lctx.getString(R.string.ov_toast_need_solve))
            return
        }
        executeSelectedSolution()
    }

    // ==================== Capture & Solve ('算') ====================
    private fun startCaptureAndSolve(autoExecuteAfterSolve: Boolean = false) {
        if (currentPhase != OverlayPhase.IDLE) {
            toast(lctx.getString(R.string.ov_toast_stopped))
            return
        }

        if (calibrationMode) setCalibrationMode(false)
        // Auto-save dirty Board Editor changes when user directly clicks main toolbar 算 / 行!
        if (boardEditorMode) {
            val dirty = editedBoard
            if (dirty != null && !boardEditor.isSavedState) {
                savedEditedBoard = dirty
                ActiveStrategyStore.reconcileWithEditedBoard(dirty)
                if (OverlayBoardEditorController.hasCustomOps(dirty)) {
                    lockedCustomOpsTemplate = dirty
                }
                boardEditor.setSavedState(true)
                refreshActiveShieldStrip()
            }
            setBoardEditorMode(false)
        }
        if (settings.activeGameProfile.isPadFamily) {
            solvePad0Board(autoExecuteAfterSolve)
            return
        }
        if (tuningDrawerOpen) setTuningDrawerOpen(false)
        resetIdleBoardStabilityCache()

        // When the user saved a manually edited board via 「保存版面」, route the main floating toolbar's
        // Calculate / Play buttons directly to solve (and optionally execute) that saved board!
        val customBoard = savedEditedBoard
        if (customBoard != null) {
            solveSavedEditedBoard(customBoard, autoExecuteAfterSolve)
            return
        }

        val capturer = activeCapturer()
        if (capturer == null || !capturer.isReady.value) {
            toast(captureNotReadyMessage())
            return
        }

        activeJob = serviceScope.launch {
            // ALWAYS flush any stale MediaProjection cached frame BEFORE capture so a frozen/stalled
            // VirtualDisplay (e.g., HyperOS screen recorder takeover or wave transition) can NEVER silently
            // return a previous wave's board and swipe the wrong solution on the live screen!
            val hadVisibleOverlay = pathOverlayView.visibility == View.VISIBLE && pathOverlayView.hasVisibleDrawing()
            if (!hudPersistentActive) hideHudBannerImmediate()
            capturer.clearCachedFrame()
            setPhase(OverlayPhase.CALCULATING)
            pathOverlayView.updateState(null, null, emptyList(), null, false, false, false)
            pathOverlayView.visibility = View.INVISIBLE
            controlRoot.postInvalidate()
            if (hadVisibleOverlay) {
                delay(60)
                capturer.clearCachedFrame()
                controlRoot.postInvalidate()
                delay(55)
            } else {
                delay(55)
            }

            val trafficLightChipActive = activeWaveChips.any { it.id == "traffic_light" }
            val puzzleChipActive = activeWaveChips.any { it.id in WaveShieldCatalog.PUZZLE_EXCLUSIVE_IDS }
            val elecOrHiddenHint = activeVisualHints.hasElectrified || activeVisualHints.hasHiddenOrbs
            val burstCount = if (trafficLightChipActive || puzzleChipActive || elecOrHiddenHint) maxOf(settings.multiFrameCount, 4) else settings.multiFrameCount
            val burstInterval = when {
                trafficLightChipActive -> 85L
                elecOrHiddenHint -> 70L
                else -> 50L
            }
            // Do NOT proactively call tryRecoverSurface() on static screens (lastFrameAgeMs > 2s is normal on LTPO
            // HyperOS displays whenever screen pixels are still!). Only wake SurfaceFlinger or recover if capture fails.
            var frames = capturer.captureMultiFrames(count = burstCount, intervalMs = burstInterval).toMutableList()
            if (frames.isEmpty() && !capturer.lastPermissionError) {
                // First gently nudge SurfaceFlinger compositor without touching VirtualDisplay surface
                controlRoot.postInvalidate()
                delay(120)
                frames = capturer.captureMultiFrames(count = burstCount, intervalMs = burstInterval).toMutableList()
            }
            if (frames.isEmpty() && !capturer.isAccessibilityBased) {
                if (capturer.tryRecoverSurface()) {
                    frames = capturer.captureMultiFrames(count = burstCount, intervalMs = burstInterval).toMutableList()
                }
            }
            if (frames.isEmpty()) {
                val msgRes = if (capturer.isAccessibilityBased) {
                    if (capturer.lastPermissionError) {
                        R.string.ov_toast_a11y_shot_need_regrant
                    } else {
                        R.string.ov_toast_capture_need_a11y
                    }
                } else {
                    // OS silently stalled/revoked this VirtualDisplay without firing onStop(): clear the dead session
                    // immediately so Dashboard truthfully shows "授权" instead of falsely stuck at "3/3 已就绪"!
                    val stillClaimedReady = capturer.isReady.value
                    ScreenCaptureSession.clearIfCurrent(capturer)
                    com.autodora.next.capture.MediaProjectionForegroundService.stop(this@OverlayControllerService)
                    if (stillClaimedReady) R.string.ov_toast_capture_stalled else R.string.toast_capture_denied
                }
                pathOverlayView.visibility = View.VISIBLE
                setPhase(OverlayPhase.IDLE)
                refreshPathCanvas()
                toast(lctx.getString(msgRes))
                return@launch
            }

            try {
                // Detect blank/black MediaProjection buffer (e.g. HyperOS long-session suspension or screen-recorder takeover)
                // and attempt one automatic ImageReader surface recovery before evaluating battle presence!
                var firstBlank = withContext(Dispatchers.Default) {
                    com.autodora.next.capture.MediaProjectionCapturer.isBlankOrBlackFrame(frames.first())
                }
                if (firstBlank && !capturer.isAccessibilityBased && capturer.tryRecoverSurface()) {
                    frames.forEach { if (!it.isRecycled) it.recycle() }
                    frames = capturer.captureMultiFrames(count = burstCount, intervalMs = burstInterval).toMutableList()
                    firstBlank = frames.isEmpty() || withContext(Dispatchers.Default) {
                        com.autodora.next.capture.MediaProjectionCapturer.isBlankOrBlackFrame(frames.first())
                    }
                }
                if (firstBlank) {
                    if (!capturer.isAccessibilityBased) {
                        // Persistent black frame even after recovery means HyperOS/OS suspended or another recorder
                        // took over the projection slot — clear the dead session so Dashboard truthfully asks to re-grant!
                        ScreenCaptureSession.clearIfCurrent(capturer)
                        com.autodora.next.capture.MediaProjectionForegroundService.stop(this@OverlayControllerService)
                    }
                    flashMemoryTracker.clearLock()
                    usedMemorizedSnapshot = false
                    lastRecognition = null
                    invalidateLastSolution()
                    pathOverlayView.visibility = View.VISIBLE
                    setPhase(OverlayPhase.IDLE)
                    toast(lctx.getString(R.string.ov_toast_capture_blank))
                    return@launch
                }

                suspend fun evaluateBattleFrame(bmp: android.graphics.Bitmap): Pair<BoardGeometry, Boolean> = withContext(Dispatchers.Default) {
                    val vFrame = DirectBitmapVisionFrame(bmp)
                    if (FlashRevealMemoryTracker.isDarkModalCoveringBoard(vFrame)) {
                        return@withContext AutoGridDetector.detect(bmp, settings.calibration) to false
                    }
                    val g = AutoGridDetector.detect(bmp, settings.calibration)
                    if (AutoGridDetector.isBattleBoardPresent(bmp, g)) {
                        return@withContext g to true
                    }
                    // Fallback: if calibration drifted slightly (e.g. cutout/inset shift after long session),
                    // auto-snap from HP bar directly before rejecting!
                    val pFrame = com.autodora.next.capture.BitmapPixelFrame(bmp)
                    val autoG = AutoGridDetector.autoCalibrateFromRealScreen(pFrame)
                    if (autoG != null && AutoGridDetector.isBattleBoardPresent(pFrame, autoG)) {
                        return@withContext autoG to true
                    }
                    g to false
                }

                var (geom, isBattleBoard) = evaluateBattleFrame(frames.first())
                // If battle detection failed on a non-blank frame (e.g., cached frame slightly pre-transition),
                // gently nudge SurfaceFlinger and re-read ONE fresh frame WITHOUT touching VirtualDisplay.setSurface()!
                if (!isBattleBoard) {
                    controlRoot.postInvalidate()
                    delay(100)
                    val freshBmp = capturer.captureSingleFrame()
                    if (freshBmp != null) {
                        val freshBlank = withContext(Dispatchers.Default) {
                            com.autodora.next.capture.MediaProjectionCapturer.isBlankOrBlackFrame(freshBmp)
                        }
                        if (!freshBlank) {
                            val retried = evaluateBattleFrame(freshBmp)
                            if (retried.second) {
                                frames.forEach { if (!it.isRecycled) it.recycle() }
                                frames = mutableListOf(freshBmp)
                                geom = retried.first
                                isBattleBoard = true
                            } else {
                                if (!freshBmp.isRecycled) freshBmp.recycle()
                            }
                        } else {
                            if (!freshBmp.isRecycled) freshBmp.recycle()
                        }
                    }
                }
                if (!isBattleBoard) {
                    pathOverlayView.visibility = View.VISIBLE
                    flashMemoryTracker.clearLock()
                    usedMemorizedSnapshot = false
                    lastRecognition = null
                    invalidateLastSolution()
                    setPhase(OverlayPhase.IDLE)
                    toast(lctx.getString(R.string.ov_toast_no_board))
                    return@launch
                }

                // Same-frame collaborative Stage 2B EnemyIconNetV3 + Keypoint Badge OCR (~4-6ms) BEFORE board
                // recognition & solving so parameterized shields (e.g. >=5 COM, NUM 17) & monochrome priors guide this solve!
                // For high-impact structural chips (traffic_light / char_orb_terrain / starting_buoy_shield / puzzle_shield),
                // require 2-frame agreement whenever >= 2 frames were captured so single-frame animation sparks never FP!
                if (settings.autoEnemyIconDetectEnabled) {
                    val uiExclude = computeControlRootScreenRect()
                    val (iconRes, badgeChips, secondFrameClasses) = withContext(Dispatchers.Default) {
                        val ir = enemyIconOnnxClassifier.classifyBitmap(frames.first(), uiExclude)
                        val bc = if (ir != null && !ir.usedDedicatedDigitModel) {
                            paddleOcrOnnxEngine.recognizeEnemyNumericBadges(frames, ir)
                        } else emptyList()
                        val f2Cls = if (ir != null && frames.size >= 2 && ir.detectedClasses.isNotEmpty()) {
                            enemyIconOnnxClassifier.classifyBitmap(frames[1], uiExclude)?.detectedClasses?.toSet()
                        } else null
                        Triple(ir, bc, f2Cls)
                    }
                    if (iconRes != null) {
                        val structuralChipToIcon = mapOf(
                            "traffic_light" to "ICON_TRAFFIC_LIGHT",
                            "char_orb_terrain" to "ICON_CHAR_ORB_TERRAIN",
                            "starting_buoy_shield" to "ICON_STARTING_BUOY",
                            "puzzle_shield" to "ICON_PUZZLE"
                        )
                        val combinedIconChips = (badgeChips + iconRes.chips)
                            .distinctBy { it.id }
                            .filter { chip ->
                                val reqIcon = structuralChipToIcon[chip.id]
                                reqIcon == null || secondFrameClasses == null || reqIcon in secondFrameClasses
                            }
                        if (combinedIconChips.isNotEmpty() || iconRes.hints.hasAny()) {
                            ActiveStrategyStore.mergeCollaborativeIconDetections(combinedIconChips, iconRes.hints)
                            activeWaveChips = ActiveStrategyStore.activeChips.value
                            activeVisualHints = ActiveStrategyStore.activeVisualHints.value
                            (boardRecognizer as? HybridBoardRecognizer)?.activeVisualHints = activeVisualHints
                            refreshActiveShieldStrip()
                        }
                    }
                }

                var liveRec = boardRecognizer.recognize(frames, geom)
                lastPortraitElements = withContext(Dispatchers.Default) {
                    com.autodora.next.vision.CvBoardRecognizer.detectAllPortraitAttributes(
                        DirectBitmapVisionFrame(frames.first()),
                        geom
                    )
                }

                // Pulsing Red-Burst / Corner GO Rescue:
                // The ToS red 8-ray starburst pulses on a ~0.6s cycle. If only Start (or neither/partial while
                // traffic_light chip is active) was caught in the initial burst, grab 2 extra frames +105ms apart
                // and fuse across the wider ~450ms window to guarantee catching a bright pulse peak!
                val needTlBonusFrames = (liveRec.trafficLightStartCount > 0 && liveRec.trafficLightEndCount == 0) ||
                    (trafficLightChipActive && (liveRec.trafficLightStartCount == 0 || liveRec.trafficLightEndCount == 0))
                if (needTlBonusFrames) {
                    for (bonus in 0 until 2) {
                        delay(105L)
                        capturer.captureSingleFrame()?.let { frames.add(it) }
                    }
                    liveRec = boardRecognizer.recognize(frames, geom)
                }

                // Always-On Full-Screen Question Orb Memory + Legacy AutoDora 'FullscreenQuestion' Auto-Fallback!
                var resolvedFromMemory = false
                val boardToSolve = when (val res = flashMemoryTracker.resolveForSolve(liveRec)) {
                    is FlashRevealMemoryTracker.MemoryResolution.UseMemorizedSnapshot -> {
                        resolvedFromMemory = true
                        res.rememberedBoard
                    }
                    is FlashRevealMemoryTracker.MemoryResolution.NeedHoldAndNudgeReveal -> {
                        setPhase(OverlayPhase.IDLE)
                        startHoldAndReplanExecution(
                            forceNudge = true,
                            preScannedBoard = liveRec.board,
                            preScannedGeometry = geom,
                            preScannedQuestionCount = liveRec.questionOrbsDetected
                        )
                        return@launch
                    }
                    is FlashRevealMemoryTracker.MemoryResolution.UseLiveBoard -> liveRec.board
                }

                val totalCells = (boardToSolve.cols * boardToSolve.rows).coerceAtLeast(1)
                val unknownCells = boardToSolve.cells.indices.count { i ->
                    val el = boardToSolve.cells[i].element
                    val flags = boardToSolve.tileFlags[i]
                    val haz = boardToSolve.cells[i].hazards
                    val isKnownSpecial = (flags and (TileFlagBits.STORM or TileFlagBits.SHATTERED or TileFlagBits.END_FORBIDDEN)) != 0 ||
                        (haz and (HazardBits.PETRIFIED or HazardBits.EVIL_ENERGY)) != 0
                    !isKnownSpecial && (el == Element.UNKNOWN || el == Element.EMPTY)
                }
                val isGenuineQuestionBoard = resolvedFromMemory || liveRec.questionOrbsDetected >= 6
                val notInBattleBoard = !isGenuineQuestionBoard && (
                    unknownCells >= (totalCells * 0.40f).toInt() ||
                        liveRec.lowConfidenceIndices.size >= (totalCells * 0.65f).toInt() ||
                        liveRec.averageConfidence < 0.38f
                    )
                if (notInBattleBoard) {
                    invalidateLastSolution()
                    setPhase(OverlayPhase.IDLE)
                    toast(lctx.getString(R.string.ov_toast_no_board))
                    return@launch
                }

                val customLocked = lockedCustomOpsTemplate
                val boardWithLockedOps = if (settings.lockCustomBoardOpsAcrossTurns && customLocked != null) {
                    OverlayBoardEditorController.mergeLockedCustomOpsOntoBoard(customLocked, boardToSolve)
                } else {
                    boardToSolve
                }
                val effectiveBoard = applyPuzzleShapeTemplateIfNeeded(boardWithLockedOps)
                // S2 -> S1 closed-loop feedback: board-detected monochrome, starting buoy, traffic light, or verified puzzle
                val solveBoardClean = withContext(Dispatchers.Default) {
                    BoardCaptureQualityGate.evaluateBoardCaptureQuality(
                        frame = DirectBitmapVisionFrame(frames.first()),
                        geometry = geom,
                        recognition = liveRec,
                        hasHpBar = AutoGridDetector.hasHpBarBarrier(frames.first(), geom) || geom.isWeijianExpanded
                    ).isCleanStaticPlayable
                }
                ActiveStrategyStore.mergeBoardDerivedSignals(
                    board = effectiveBoard,
                    allowPuzzleFallback = solveBoardClean && liveRec.puzzleCellsDetected >= 3
                )
                activeWaveChips = ActiveStrategyStore.activeChips.value
                activeVisualHints = ActiveStrategyStore.activeVisualHints.value
                (boardRecognizer as? HybridBoardRecognizer)?.activeVisualHints = activeVisualHints
                refreshActiveShieldStrip()

                currentGeometry = geom
                lastRecognition = liveRec.copy(board = effectiveBoard)
                watchedAutoPolicyBoard = effectiveBoard
                editedBoard = effectiveBoard
                usedMemorizedSnapshot = resolvedFromMemory
                refreshActiveShieldStrip()
                val calibLabel = if (settings.calibration.bottomRatio > 0f) "manual" else "auto"
                cacheLastBoardSnapshot(
                    frameA = frames.first(),
                    frameB = frames.getOrNull(1),
                    geom = geom,
                    aiBoard = liveRec.board,
                    avgConf = liveRec.averageConfidence,
                    lowConf = liveRec.lowConfidenceIndices,
                    calibSource = calibLabel
                )
                if (settings.trainingDataCollectionEnabled && !resolvedFromMemory) {
                    trainingDataRepository.recordBoardSample(
                        rawFrameA = frames.first(),
                        rawFrameB = frames.getOrNull(1),
                        geometry = geom,
                        aiBoard = liveRec.board,
                        avgConfidence = liveRec.averageConfidence,
                        lowConfidenceIndices = liveRec.lowConfidenceIndices,
                        activeWaveChips = activeWaveChips,
                        captureMode = settings.captureMode.name,
                        domain = TrainingSampleDomains.BOARD_SOLVE,
                        calibrationSource = calibLabel
                    )
                }

                val ruleConfig = composeEffectiveRuleConfig(effectiveBoard)
                if (activeWaveChips.any { it.id == "starting_buoy_shield" } &&
                    !ruleConfig.useCharacterOrb &&
                    effectiveBoard.startingBuoyCol < 0
                ) {
                    toast(lctx.getString(R.string.ov_toast_starting_buoy_not_detected))
                }
                val puzzleMaskMissing = ruleConfig.puzzle1.enabled &&
                    effectiveBoard.tileFlags.none { (it and TileFlagBits.PUZZLE_1) != 0 }
                lastPuzzleMaskMissing = puzzleMaskMissing
                if (puzzleMaskMissing) {
                    toast(lctx.getString(R.string.ov_toast_puzzle_not_detected))
                }
                val hasTlStart = effectiveBoard.tileFlags.any { (it and TileFlagBits.START_ALLOWED) != 0 }
                val hasTlEnd = effectiveBoard.tileFlags.any { (it and TileFlagBits.END_REQUIRED) != 0 }
                val trafficLightMissing = activeWaveChips.any { it.id == "traffic_light" } && (!hasTlStart || !hasTlEnd)
                lastTrafficLightMissing = trafficLightMissing
                if (trafficLightMissing && !puzzleMaskMissing) {
                    if (!hasTlStart && !hasTlEnd) {
                        toast(lctx.getString(R.string.ov_toast_traffic_light_not_detected))
                    } else {
                        val partLabel = lctx.getString(if (hasTlStart) R.string.ov_tl_badge_start_only else R.string.ov_tl_badge_end_only)
                        toast(lctx.getString(R.string.ov_toast_traffic_light_partial, partLabel))
                    }
                }
                val solverBoard = applyDismissedAutoPoliciesToBoard(effectiveBoard)
                val token = NativeSolver.createCancelToken()
                activeCancelToken = token
                val solveOut = try {
                    NativeSolver.solve(solverBoard, ruleConfig, token)
                } finally {
                    activeCancelToken = null
                    token.close()
                }

                val bestSol = solveOut.solutions.firstOrNull()
                if (bestSol == null || (bestSol.totalCombo == 0 && bestSol.stepCount == 0)) {
                    invalidateLastSolution()
                    setPhase(OverlayPhase.IDLE)
                    return@launch
                }

                lastSolveOutput = solveOut
                selectedSolutionIdx = 0
                hasActivePathPreview = true
                pathOverlayView.visibility = View.VISIBLE
                refreshMainToggleChips()
                updateSummaryStrip()
                refreshPathCanvas()
                setPhase(OverlayPhase.IDLE)

                if (autoExecuteAfterSolve || !settings.testModeOnlyDraw) {
                    executeSelectedSolution()
                }
            } catch (e: CancellationException) {
                setPhase(OverlayPhase.IDLE)
            } catch (e: Exception) {
                Log.e(TAG, "Capture/Solve failed", e)
                setPhase(OverlayPhase.IDLE)
            } finally {
                pathOverlayView.visibility = View.VISIBLE
                frames.forEach { if (!it.isRecycled) it.recycle() }
            }
        }
    }

    // ==================== Solve Saved Edited Board via Main Toolbar ('算' / '行') ====================
    private fun solveSavedEditedBoard(board: BoardState, autoExecuteAfterSolve: Boolean) {
        val geom = currentGeometry ?: settings.calibration.toBase6x5Geometry(screenW, screenH)
        activeJob = serviceScope.launch {
            setPhase(OverlayPhase.CALCULATING)
            var solvedReady = false
            try {
                val effectiveBoard = applyPuzzleShapeTemplateIfNeeded(board)
                savedEditedBoard = effectiveBoard
                editedBoard = effectiveBoard
                ActiveStrategyStore.reconcileWithEditedBoard(effectiveBoard)
                val ruleConfig = composeEffectiveRuleConfig(effectiveBoard)
                val puzzleMaskMissing = ruleConfig.puzzle1.enabled &&
                    effectiveBoard.tileFlags.none { (it and TileFlagBits.PUZZLE_1) != 0 }
                lastPuzzleMaskMissing = puzzleMaskMissing
                if (puzzleMaskMissing) {
                    toast(lctx.getString(R.string.ov_toast_puzzle_not_detected))
                }
                val hasTlStart = effectiveBoard.tileFlags.any { (it and TileFlagBits.START_ALLOWED) != 0 }
                val hasTlEnd = effectiveBoard.tileFlags.any { (it and TileFlagBits.END_REQUIRED) != 0 }
                val trafficLightMissing = activeWaveChips.any { it.id == "traffic_light" } && (!hasTlStart || !hasTlEnd)
                lastTrafficLightMissing = trafficLightMissing
                if (trafficLightMissing && !puzzleMaskMissing) {
                    if (!hasTlStart && !hasTlEnd) {
                        toast(lctx.getString(R.string.ov_toast_traffic_light_not_detected))
                    } else {
                        val partLabel = lctx.getString(if (hasTlStart) R.string.ov_tl_badge_start_only else R.string.ov_tl_badge_end_only)
                        toast(lctx.getString(R.string.ov_toast_traffic_light_partial, partLabel))
                    }
                }
                val solverBoard = applyDismissedAutoPoliciesToBoard(effectiveBoard)
                val token = NativeSolver.createCancelToken()
                activeCancelToken = token
                val solveOut = try {
                    NativeSolver.solve(solverBoard, ruleConfig, token)
                } finally {
                    activeCancelToken = null
                    token.close()
                }
                val bestSol = solveOut.solutions.firstOrNull()
                if (bestSol == null || (bestSol.totalCombo == 0 && bestSol.stepCount == 0)) {
                    invalidateLastSolution()
                    hasActivePathPreview = true
                    refreshPathCanvas()
                    toast(lctx.getString(R.string.ov_toast_edited_no_solution))
                } else {
                    currentGeometry = geom
                    lastSolveOutput = solveOut
                    selectedSolutionIdx = 0
                    hasActivePathPreview = true
                    pathOverlayView.visibility = View.VISIBLE
                    refreshMainToggleChips()
                    updateSummaryStrip()
                    refreshPathCanvas()
                    solvedReady = true
                }
            } catch (e: CancellationException) {
                // Handled by finally
            } catch (e: Exception) {
                Log.e(TAG, "Solve saved board failed", e)
            } finally {
                setPhase(OverlayPhase.IDLE)
            }
            if (solvedReady && (autoExecuteAfterSolve || !settings.testModeOnlyDraw)) {
                executeSelectedSolution()
            }
        }
    }

    // ==================== Ultra-Fast No-Root Hold-and-Replan Execution (按住重算 / 全屏问号珠) ====================
    private fun startHoldAndReplanExecution(
        forceNudge: Boolean = false,
        preScannedBoard: BoardState? = null,
        preScannedGeometry: BoardGeometry? = null,
        preScannedQuestionCount: Int = -1
    ) {
        if (currentPhase != OverlayPhase.IDLE) return
        val capturer = activeCapturer()
        if (capturer == null || !capturer.isReady.value) {
            toast(captureNotReadyMessage())
            return
        }
        if (!touchExecutor.isAvailable.value) {
            toast(touchNotReadyMessage())
            return
        }
        if (calibrationMode) setCalibrationMode(false)
        // Auto-save dirty Board Editor changes when user directly clicks main toolbar 算 / 行!
        if (boardEditorMode) {
            val dirty = editedBoard
            if (dirty != null && !boardEditor.isSavedState) {
                savedEditedBoard = dirty
                ActiveStrategyStore.reconcileWithEditedBoard(dirty)
                if (OverlayBoardEditorController.hasCustomOps(dirty)) {
                    lockedCustomOpsTemplate = dirty
                }
                boardEditor.setSavedState(true)
                refreshActiveShieldStrip()
            }
            setBoardEditorMode(false)
        }
        if (settings.activeGameProfile.isPadFamily) {
            solvePad0Board(autoExecuteAfterSolve = true)
            return
        }
        if (tuningDrawerOpen) setTuningDrawerOpen(false)
        resetIdleBoardStabilityCache()

        activeJob = serviceScope.launch {
            // ALWAYS flush stale cached frame BEFORE capturing preBmp so Hold-and-Replan never acts on an old wave!
            val hadVisibleOverlay = pathOverlayView.visibility == View.VISIBLE && pathOverlayView.hasVisibleDrawing()
            if (!hudPersistentActive) hideHudBannerImmediate()
            capturer.clearCachedFrame()
            setPhase(OverlayPhase.MOVING)
            flashMemoryTracker.clearLock()
            usedMemorizedSnapshot = false
            pathOverlayView.visibility = View.INVISIBLE
            pathOverlayView.updateState(null, null, emptyList(), null, false, false, false, null, null, false)
            controlRoot.postInvalidate()
            if (hadVisibleOverlay) {
                delay(60)
                capturer.clearCachedFrame()
                controlRoot.postInvalidate()
                delay(50)
            } else {
                delay(50)
            }

            // Pre-touch geometry & baseline multi-frame board scan (costs 0ms on the game's turn timer!)
            // Captures 2 frames (+2 bonus frames when Traffic Light is active or partial) so pulsing
            // Green GO (`START_ALLOWED`) & Red Stop (`END_REQUIRED`) swirls on full-board '?' stages
            // are reliably anchored BEFORE pressing down!
            val initialSavedEdited = savedEditedBoard
            val initialLockedOps = lockedCustomOpsTemplate
            var preQuestionCount = if (preScannedQuestionCount >= 0) preScannedQuestionCount else 0
            var preElements: List<Element> = preScannedBoard?.cells?.map { it.element } ?: emptyList()
            var livePreBoard: BoardState? = preScannedBoard
            var preInBattle = true
            val geom = if (preScannedBoard != null && preScannedGeometry != null) {
                preScannedGeometry
            } else {
                val preFrames = ArrayList<android.graphics.Bitmap>(4)
                try {
                    capturer.captureSingleFrame()?.let { preFrames.add(it) }
                    if (preFrames.isNotEmpty()) {
                        delay(70L)
                        capturer.captureSingleFrame()?.let { preFrames.add(it) }
                    }
                    if (preFrames.isNotEmpty()) {
                        val firstBmp = preFrames.first()
                        val g = withContext(Dispatchers.Default) {
                            val detected = AutoGridDetector.detect(firstBmp, settings.calibration)
                            preInBattle = !FlashRevealMemoryTracker.isDarkModalCoveringBoard(DirectBitmapVisionFrame(firstBmp)) &&
                                AutoGridDetector.isBattleBoardPresent(firstBmp, detected)
                            detected
                        }
                        if (preInBattle) {
                            var preRec = withContext(Dispatchers.Default) {
                                boardRecognizer.recognize(preFrames, g)
                            }
                            val trafficLightChipActive = activeWaveChips.any { it.id == "traffic_light" }
                            val needTlBonusFrames = (preRec.trafficLightStartCount > 0 && preRec.trafficLightEndCount == 0) ||
                                (preRec.trafficLightStartCount == 0 && preRec.trafficLightEndCount > 0) ||
                                (trafficLightChipActive && (preRec.trafficLightStartCount == 0 || preRec.trafficLightEndCount == 0))
                            if (needTlBonusFrames) {
                                for (bonus in 0 until 2) {
                                    delay(105L)
                                    capturer.captureSingleFrame()?.let { preFrames.add(it) }
                                }
                                preRec = withContext(Dispatchers.Default) {
                                    boardRecognizer.recognize(preFrames, g)
                                }
                            }
                            preQuestionCount = preRec.questionOrbsDetected
                            preElements = preRec.board.cells.map { it.element }
                            livePreBoard = preRec.board
                        }
                        g
                    } else {
                        settings.calibration.toBase6x5Geometry(screenW, screenH)
                    }
                } finally {
                    preFrames.forEach { if (!it.isRecycled) it.recycle() }
                }
            }
            if (!preInBattle) {
                pathOverlayView.visibility = View.VISIBLE
                setPhase(OverlayPhase.IDLE)
                invalidateLastSolution()
                toast(lctx.getString(R.string.ov_toast_no_board))
                return@launch
            }
            currentGeometry = geom

            val resolvedPreBoard = HoldReplanPlanner.resolvePreTouchBoard(
                livePreBoard = livePreBoard,
                savedEditedBoard = initialSavedEdited,
                lockedCustomOps = initialLockedOps,
                lockCustomOps = settings.lockCustomBoardOpsAcrossTurns
            )

            // Empirically verified on real ToS full-board '?' stages: holding in place without crossing a cell
            // boundary does NOT flip '?' orbs open, so auto-enable 1-cell nudge whenever >= 6 '?' orbs are detected!
            val shouldNudge = forceNudge || settings.holdReplanNudge || preQuestionCount >= 6
            val startPreset = activeTeamPreset().baseConfig.startPreset
            val holdPlan = HoldReplanPlanner.planHoldStartAndNudge(
                preBoard = resolvedPreBoard,
                rows = geom.rows,
                cols = geom.cols,
                startPreset = startPreset,
                shouldNudge = shouldNudge
            )
            val startCell = holdPlan.startCell
            val nudgeCell = holdPlan.nudgeTarget
            val trigger = if (nudgeCell != null) {
                HoldReplanTrigger.NUDGE_ONE_CELL_HOLD
            } else {
                HoldReplanTrigger.HOLD_IN_PLACE
            }
            if (activeWaveChips.any { it.id == "traffic_light" } && !holdPlan.anchoredByStartAllowed) {
                Log.w(TAG, "Hold-Replan: traffic_light active but START_ALLOWED not detected on pre-touch board; falling back to start=(${startCell.row},${startCell.col})")
            } else if (holdPlan.anchoredByStartAllowed) {
                Log.i(TAG, "Hold-Replan: anchored strictly on Traffic Light START_ALLOWED=(${startCell.row},${startCell.col}), nudge=$nudgeCell, ends=${holdPlan.preservedEndIndices}")
            }

            // Turn-time-safe continuation speed & step cap:
            // Clamp Hold-and-Replan stepDurationMs <= 38ms (Fast 3s tier, where PathInterpolator packs orthogonal +
            // diagonal moves into just 2..3 continuous segments, saving ~1.2-1.5s of Android Binder IPC pauses!).
            val baseSwipe = settings.toSwipeConfig()
            val holdSwipeConfig = baseSwipe.copy(
                stepDurationMs = minOf(baseSwipe.stepDurationMs, 38L),
                endHoldMs = 28L,
                maxStepsPerSegment = 18
            )
            val holdSolveTimeMs = settings.holdReplanSolveTimeMs.coerceIn(150L, 3500L)
            val maxSwipeStepsForBudget = when {
                holdSolveTimeMs <= 350L -> (1800L / holdSwipeConfig.stepDurationMs.coerceAtLeast(24L)).toInt().coerceIn(26, 36)
                holdSolveTimeMs <= 1000L -> 52
                else -> 80
            }
            val baseRevealWaitMs = settings.holdReplanDelayMs.coerceIn(240L, 900L)
            val maxRevealWaitMs = if (capturer.isAccessibilityBased) {
                maxOf(baseRevealWaitMs, 760L)
            } else {
                baseRevealWaitMs
            }
            val maxHoldWaitMs = maxRevealWaitMs + holdSolveTimeMs + 1200L
            val bandTop = (geom.topPx - geom.cellHeight * 0.15f).toInt().coerceAtLeast(0)
            val bandBot = (geom.bottomPx + geom.cellHeight * 0.15f).toInt().coerceAtMost(screenH)
            val startIdx = startCell.row * geom.cols + startCell.col

            setControlBarTouchable(!overlapsBoard(geom))
            try {
                val result = touchExecutor.executeHoldAndReplan(
                    startCell = startCell,
                    geometry = geom,
                    trigger = trigger,
                    nudgeTarget = nudgeCell,
                    revealDelayMs = 0L, // Smart early-ready poller below replaces blind sleep!
                    maxHoldWaitMs = maxHoldWaitMs,
                    config = holdSwipeConfig
                ) { heldCell ->
                    val tReplanStart = System.currentTimeMillis()
                    val heldIdx = heldCell.row * geom.cols + heldCell.col

                    // Phase 1: Ultra-fast board-band smart early-ready polling (exits the instant '?' flips open!)
                    delay(45L)
                    var bestRec: RecognitionResult? = null
                    var settledCleanPolls = 0
                    var sawQuestionOrbs = preQuestionCount >= 4

                    while (true) {
                        val band = capturer.captureBandBitmap(bandTop, bandBot)
                        if (band != null) {
                            val rec = try {
                                boardRecognizer.recognizeBand(
                                    bandBitmap = band.bitmap,
                                    fullWidth = band.fullWidth,
                                    fullHeight = band.fullHeight,
                                    yOffset = band.yOffset,
                                    geometry = geom
                                )
                            } finally {
                                if (!band.bitmap.isRecycled) band.bitmap.recycle()
                            }

                            if (rec.questionOrbsDetected >= 4) {
                                sawQuestionOrbs = true
                            }

                            val prevBest = bestRec
                            if (prevBest == null ||
                                rec.questionOrbsDetected < prevBest.questionOrbsDetected ||
                                (rec.questionOrbsDetected == prevBest.questionOrbsDetected &&
                                    rec.averageConfidence > prevBest.averageConfidence)
                            ) {
                                bestRec = rec
                            }

                            val elapsed = System.currentTimeMillis() - tReplanStart
                            Log.d(TAG, "Hold-Replan poll t=${elapsed}ms q=${rec.questionOrbsDetected} conf=${"%.2f".format(rec.averageConfidence)}")
                            if (sawQuestionOrbs) {
                                // Instant exit on crystal-clear full reveal; 1 extra 22ms settle poll if 1-2 cells dim under finger
                                if (rec.questionOrbsDetected == 0 && rec.averageConfidence >= 0.70f) {
                                    bestRec = rec
                                    break
                                }
                                if (rec.questionOrbsDetected <= 2 && rec.averageConfidence >= 0.62f) {
                                    settledCleanPolls++
                                    if (settledCleanPolls >= 2 || elapsed >= 220L) {
                                        bestRec = rec
                                        break
                                    }
                                } else {
                                    settledCleanPolls = 0
                                }
                            } else {
                                // Non-question hold-replan (e.g., weathered/smoke transform): exit as soon as non-swap cells change
                                var changedNonSwap = 0
                                if (preElements.size == rec.board.cells.size) {
                                    for (i in preElements.indices) {
                                        if (i != startIdx && i != heldIdx && rec.board.cells[i].element != preElements[i]) {
                                            changedNonSwap++
                                        }
                                    }
                                }
                                if (changedNonSwap >= 2 && rec.averageConfidence >= 0.65f) {
                                    bestRec = rec
                                    break
                                }
                            }
                        }

                        val effectiveCeilingMs = if (sawQuestionOrbs) maxOf(maxRevealWaitMs, 560L) else minOf(maxRevealWaitMs, 220L)
                        if (System.currentTimeMillis() - tReplanStart >= effectiveCeilingMs) break
                        delay(22L)
                    }

                    val finalRec = bestRec ?: return@executeHoldAndReplan null
                    val revealMs = System.currentTimeMillis() - tReplanStart
                    val preservedRevealed = HoldReplanPlanner.prepareRevealedBoardForSolve(
                        revealedBoard = finalRec.board,
                        preBoard = resolvedPreBoard,
                        savedEditedBoard = initialSavedEdited
                    )
                    val withLockedOps = if (settings.lockCustomBoardOpsAcrossTurns && initialLockedOps != null) {
                        OverlayBoardEditorController.mergeLockedCustomOpsOntoBoard(initialLockedOps, preservedRevealed)
                    } else {
                        preservedRevealed
                    }
                    val effectiveBoard = applyPuzzleShapeTemplateIfNeeded(withLockedOps)
                    val solverBoard = applyDismissedAutoPoliciesToBoard(effectiveBoard)
                    lastRecognition = finalRec.copy(board = effectiveBoard)
                    watchedAutoPolicyBoard = effectiveBoard
                    editedBoard = effectiveBoard
                    usedMemorizedSnapshot = false

                    // Phase 2: Real-time C++20 single-start solve using user's holdReplanSolveTimeMs (150..3500ms)
                    val tSolveStart = System.currentTimeMillis()
                    val rawComposed = composeEffectiveRuleConfig(
                        board = solverBoard,
                        fixedStartCell = heldIdx,
                        fastMode = true,
                        fastMaxStepsCap = maxSwipeStepsForBudget,
                        fastMaxTimeMs = holdSolveTimeMs.toInt()
                    )
                    val composed = HoldReplanPlanner.adjustRuleConfigAfterNudge(
                        composed = rawComposed,
                        didNudge = (heldIdx != startIdx)
                    )
                    val token = NativeSolver.createCancelToken()
                    activeCancelToken = token
                    val solveOut = try {
                        NativeSolver.solve(solverBoard, composed, token)
                    } finally {
                        activeCancelToken = null
                        token.close()
                    }
                    val solveMs = System.currentTimeMillis() - tSolveStart
                    lastSolveOutput = solveOut
                    selectedSolutionIdx = 0

                    val bestSol = solveOut.solutions.firstOrNull()
                    val endCells = solverBoard.tileFlags.indices.filter { (solverBoard.tileFlags[it] and TileFlagBits.END_REQUIRED) != 0 }
                    Log.i(
                        TAG,
                        "Hold-Replan ready: reveal=${revealMs}ms (q:${preQuestionCount}->${finalRec.questionOrbsDetected}), " +
                            "tlAnchored=${holdPlan.anchoredByStartAllowed} start=(${startCell.row},${startCell.col}) held=(${heldCell.row},${heldCell.col}) ends=$endCells, " +
                            "solve=${solveMs}ms (native=${solveOut.elapsedMs.toInt()}ms, steps=${bestSol?.stepCount ?: 0}, " +
                            "combo=${bestSol?.totalCombo ?: 0}, stepDur=${holdSwipeConfig.stepDurationMs}ms)"
                    )

                    // Update path preview & result card asynchronously so continuation swipe begins with 0ms UI wait!
                    serviceScope.launch(Dispatchers.Main) {
                        pathOverlayView.visibility = View.VISIBLE
                        if (currentPhase == OverlayPhase.MOVING) {
                            hasActivePathPreview = true
                            refreshMainToggleChips()
                            updateSummaryStrip()
                            refreshPathCanvas()
                        }
                    }
                    bestSol
                }
                when (result) {
                    is TouchExecutionResult.Success -> {
                        flashMemoryTracker.clearLock()
                        usedMemorizedSnapshot = false
                        savedEditedBoard = null
                        boardEditor.setSavedState(false)
                        refreshActiveShieldStrip()
                        syncDrawerData()
                        invalidateLastSolution()
                        Log.i(TAG, "Hold-and-Replan completed in ${result.elapsedMs}ms (${result.segmentsDispatched} segs)")
                    }
                    is TouchExecutionResult.Cancelled -> {
                        hidePathOverlay()
                        toast(lctx.getString(R.string.ov_toast_stopped))
                    }
                    is TouchExecutionResult.Failed -> Log.w(TAG, "Hold-and-Replan failed: ${result.reason}")
                }
            } finally {
                pathOverlayView.visibility = View.VISIBLE
                setControlBarTouchable(true)
                setPhase(OverlayPhase.IDLE)
                refreshMainToggleChips()
                refreshPathCanvas()
            }
        }
    }

    // ==================== P&D 0 & Classic P&D Dedicated Solve, Roulette Extraction & Auto-Skill Pipeline ====================
    private fun triggerPad0ManualSkillCast() {
        if (currentPhase != OverlayPhase.IDLE) return
        val capturer = activeCapturer() ?: return
        val activeProfile = settings.activeGameProfile
        val isClassic = activeProfile == GameProfile.PAD_CLASSIC
        val padWave = settings.currentWaveFor(activeProfile)
        activeJob = serviceScope.launch {
            setPhase(OverlayPhase.MOVING)
            var frame: android.graphics.Bitmap? = null
            try {
                frame = capturer.captureSingleFrame() ?: return@launch
                val vFrame = DirectBitmapVisionFrame(frame)
                val geom = withContext(Dispatchers.Default) { resolvePadGeometryForFrame(activeProfile, vFrame) }
                val land = isLandscapeScreen()
                val cast = if (isClassic) {
                    val rec = padClassicRecognizer.recognize(listOf(frame), geom)
                    val ready = padClassicRecognizer.detectReadySkillSlots(vFrame, geom)
                    val slots = PadClassicSkillAutomator.evaluateTriggeredSlots(
                        config = settings.padClassicSkillConfig,
                        board = rec.board,
                        readySlots = ready,
                        currentWave = padWave,
                        ignoreReadyCheck = true
                    )
                    if (slots.isEmpty()) 0 else PadClassicSkillAutomator.executeTriggeredSkills(
                        touchExecutor = touchExecutor,
                        config = settings.padClassicSkillConfig,
                        slotsToCast = slots,
                        geometry = geom,
                        screenWidthPx = screenW,
                        screenHeightPx = screenH
                    )
                } else {
                    val rec = pad0Recognizer.recognize(listOf(frame), geom)
                    val ready = pad0Recognizer.detectReadySkillSlots(vFrame, geom, land)
                    val slots = Pad0SkillAutomator.evaluateTriggeredSlots(
                        config = settings.pad0SkillConfig,
                        board = rec.board,
                        readySlots = ready,
                        currentWave = padWave,
                        ignoreReadyCheck = true
                    )
                    if (slots.isEmpty()) 0 else Pad0SkillAutomator.executeTriggeredSkills(
                        touchExecutor = touchExecutor,
                        config = settings.pad0SkillConfig,
                        slotsToCast = slots,
                        geometry = geom,
                        screenWidthPx = screenW,
                        screenHeightPx = screenH,
                        isLandscape = land
                    )
                }
                if (cast == 0) {
                    toast(lctx.getString(R.string.pad0_toast_no_skills_triggered))
                } else {
                    toast(lctx.getString(R.string.pad0_toast_skills_cast_fmt, cast))
                }
            } finally {
                frame?.let { if (!it.isRecycled) it.recycle() }
                setPhase(OverlayPhase.IDLE)
                refreshMainToggleChips()
            }
        }
    }

    private fun solvePad0Board(autoExecuteAfterSolve: Boolean) {
        val capturer = activeCapturer()
        if (capturer == null || !capturer.isReady.value) {
            toast(captureNotReadyMessage())
            return
        }
        val activeProfile = settings.activeGameProfile
        val isClassic = activeProfile == GameProfile.PAD_CLASSIC
        val editedToSolve = savedEditedBoard
        val customLocked = lockedCustomOpsTemplate
        val padWave = settings.currentWaveFor(activeProfile)
        activeJob = serviceScope.launch {
            setPhase(OverlayPhase.CALCULATING)
            lastRoulettePlan = null
            pendingPad0BlindMode = null
            pendingPad0BlindRules = null
            val frames = ArrayList<android.graphics.Bitmap>(3)
            var preFrame: android.graphics.Bitmap? = null
            try {
                val land = isLandscapeScreen()
                var geom = computeGeometryFor(activeProfile)
                currentGeometry = geom

                // Hide our own path/grid overlay cleanly BEFORE capturing frames so old strokes never pollute CV!
                val hadVisibleOverlay = pathOverlayView.visibility == View.VISIBLE && pathOverlayView.hasVisibleDrawing()
                pathOverlayView.visibility = View.INVISIBLE
                if (hadVisibleOverlay) {
                    capturer.clearCachedFrame()
                    delay(85L)
                }

                var autoUnmatchableMask = 0
                val effectiveBoard: BoardState
                if (editedToSolve != null) {
                    geom = if (isClassic) {
                        computePadClassicGeometry(editedToSolve.cols, editedToSolve.rows)
                    } else {
                        computePad0Geometry(editedToSolve.cols, editedToSolve.rows)
                    }
                    currentGeometry = geom
                    effectiveBoard = editedToSolve
                } else {
                    // 1. Optional pre-solve Active Skill Automation (1-5 slots for P&D 0, 1-6 slots for Classic P&D!)
                    val skillAutoOn = if (isClassic) settings.padClassicSkillConfig.autoCastEnabled else settings.pad0SkillConfig.autoCastEnabled
                    if (skillAutoOn && touchExecutor.isAvailable.value) {
                        preFrame = capturer.captureSingleFrame()
                        val pf = preFrame
                        if (pf != null) {
                            val preVFrame = DirectBitmapVisionFrame(pf)
                            val preGeom = withContext(Dispatchers.Default) { resolvePadGeometryForFrame(activeProfile, preVFrame) }
                            geom = preGeom
                            currentGeometry = geom
                            val castCnt = if (isClassic) {
                                val preRec = padClassicRecognizer.recognize(listOf(pf), preGeom)
                                val ready = padClassicRecognizer.detectReadySkillSlots(preVFrame, preGeom)
                                val triggered = PadClassicSkillAutomator.evaluateTriggeredSlots(
                                    config = settings.padClassicSkillConfig,
                                    board = preRec.board,
                                    readySlots = ready,
                                    currentWave = padWave
                                )
                                if (triggered.isNotEmpty()) {
                                    PadClassicSkillAutomator.executeTriggeredSkills(
                                        touchExecutor = touchExecutor,
                                        config = settings.padClassicSkillConfig,
                                        slotsToCast = triggered,
                                        geometry = preGeom,
                                        screenWidthPx = screenW,
                                        screenHeightPx = screenH
                                    )
                                } else 0
                            } else {
                                val preRec = pad0Recognizer.recognize(listOf(pf), preGeom)
                                val ready = pad0Recognizer.detectReadySkillSlots(preVFrame, preGeom, land)
                                val triggered = Pad0SkillAutomator.evaluateTriggeredSlots(
                                    config = settings.pad0SkillConfig,
                                    board = preRec.board,
                                    readySlots = ready,
                                    currentWave = padWave
                                )
                                if (triggered.isNotEmpty()) {
                                    Pad0SkillAutomator.executeTriggeredSkills(
                                        touchExecutor = touchExecutor,
                                        config = settings.pad0SkillConfig,
                                        slotsToCast = triggered,
                                        geometry = preGeom,
                                        screenWidthPx = screenW,
                                        screenHeightPx = screenH,
                                        isLandscape = land
                                    )
                                } else 0
                            }
                            if (castCnt > 0) {
                                toast(lctx.getString(R.string.pad0_toast_skills_cast_fmt, castCnt))
                            }
                        }
                    }

                    // 2. Multi-frame strictly isolated ONNX + CV recognition (3 frames for Roulette period measurement)
                    val presetCfg = activeTeamPreset().baseConfig
                    val burstCnt = if (presetCfg.pad0RouletteExtractEnabled) 3 else settings.multiFrameCountFor(activeProfile).coerceIn(1, 3)
                    val timestamps = ArrayList<Long>(burstCnt)
                    for (i in 0 until burstCnt) {
                        if (i > 0) delay(240L)
                        capturer.captureSingleFrame()?.let {
                            frames.add(it)
                            timestamps.add(System.currentTimeMillis())
                        }
                    }
                    if (frames.isEmpty()) {
                        toast(lctx.getString(R.string.ov_toast_no_board))
                        setPhase(OverlayPhase.IDLE)
                        return@launch
                    }
                    val vFrames = frames.map { DirectBitmapVisionFrame(it) }
                    geom = withContext(Dispatchers.Default) {
                        resolvePadGeometryForFrame(activeProfile, vFrames.first())
                    }
                    currentGeometry = geom
                    val rec = withContext(Dispatchers.Default) {
                        if (isClassic) {
                            padClassicRecognizer.autoDetectFixedStart = presetCfg.padClassicAutoFixedStart
                            padClassicRecognizer.recognizeFromFrames(vFrames, geom, timestamps)
                        } else {
                            pad0Recognizer.recognizeFromFrames(vFrames, geom, timestamps)
                        }
                    }
                    if (isClassic) {
                        autoUnmatchableMask = padClassicRecognizer.lastDetectedUnmatchableMask
                        val fsIdx = padClassicRecognizer.lastDetectedFixedStartIdx
                        if (fsIdx >= 0) {
                            val fr = fsIdx / geom.cols + 1
                            val fc = fsIdx % geom.cols + 1
                            toast(lctx.getString(R.string.pad_classic_toast_fixed_start_fmt, fr, fc))
                        }
                    }
                    val calibSrc = when {
                        isClassic -> "PAD_CLASSIC_PORTRAIT"
                        land -> "PAD0_LANDSCAPE"
                        else -> "PAD0_PORTRAIT"
                    }
                    cacheLastBoardSnapshot(
                        frameA = frames.first(),
                        frameB = frames.getOrNull(1),
                        geom = geom,
                        aiBoard = rec.board,
                        avgConf = rec.averageConfidence,
                        lowConf = rec.lowConfidenceIndices,
                        calibSource = calibSrc
                    )
                    effectiveBoard = if (settings.lockCustomBoardOpsFor(activeProfile) && customLocked != null) {
                        OverlayBoardEditorController.mergeLockedCustomOpsOntoBoard(customLocked, rec.board)
                    } else {
                        rec.board
                    }

                    if (settings.trainingDataCollectionFor(activeProfile)) {
                        trainingDataRepository.recordBoardSample(
                            rawFrameA = frames.first(),
                            rawFrameB = frames.getOrNull(1),
                            geometry = geom,
                            aiBoard = rec.board,
                            userCorrectedBoard = null,
                            avgConfidence = rec.averageConfidence,
                            lowConfidenceIndices = rec.lowConfidenceIndices,
                            activeWaveChips = emptyList(),
                            captureMode = settings.captureModeFor(activeProfile).name,
                            domain = if (isClassic) TrainingSampleDomains.PAD_CLASSIC_BOARD_SOLVE else TrainingSampleDomains.PAD0_BOARD_SOLVE,
                            calibrationSource = calibSrc
                        )
                    }
                }

                // 3. Compose P&D 0 or Classic P&D rules (strictly isolated per-game budget & time scaling!)
                val preset = activeTeamPreset()
                val baseCfg = preset.baseConfig
                val globalRule = settings.toRuleConfigFor(activeProfile)
                val effMaxSteps = if (baseCfg.useSystemSteps) settings.maxStepsFor(activeProfile) else baseCfg.maxSteps
                val effBeam = if (baseCfg.useSystemBeam) settings.beamWidthFor(activeProfile) else baseCfg.beamWidth
                val effDiag = if (baseCfg.useSystemDiagonal) settings.allowDiagonalFor(activeProfile) else baseCfg.allowDiagonalMove
                val composedBase = RuleComposer.compose(preset, emptyList(), effectiveBoard)
                val effectiveRules = composedBase.copy(
                    pad0Mode = !isClassic,
                    padClassicMode = isClassic,
                    unmatchableElementsMask = composedBase.unmatchableElementsMask or autoUnmatchableMask,
                    maxSteps = effMaxSteps.coerceIn(8, 200),
                    beamWidth = effBeam.coerceIn(32, 800),
                    maxTimeMs = maxOf(globalRule.maxTimeMs, composedBase.maxTimeMs),
                    allowDiagonalMove = effDiag
                )

                val activeRecognizerName = if (isClassic) padClassicRecognizer.name else pad0Recognizer.name

                // 3B. P&D Blind / Full-Dark Board Sweep Planning (Normal Blind reveals on touch in both P&D 0 & Classic P&D!)
                val blindMode = effectiveRules.pad0BlindBoardMode
                val editedHasExplicitStartEnd = (editedToSolve != null) && effectiveBoard.tileFlags.any {
                    (it and (TileFlagBits.START_ALLOWED or TileFlagBits.END_REQUIRED)) != 0
                }
                val allowBlindSweep = !editedHasExplicitStartEnd || blindMode == Pad0BlindBoardMode.FORCE_SWEEP_AND_SOLVE
                if (allowBlindSweep && Pad0BlindSweepPlanner.shouldTriggerBlindSweep(effectiveBoard, blindMode)) {
                    val blindCnt = Pad0BlindSweepPlanner.countBlindCells(effectiveBoard)
                    val sweepSol = Pad0BlindSweepPlanner.planSweepPath(
                        board = effectiveBoard,
                        forceFullBoard = (blindMode == Pad0BlindBoardMode.FORCE_SWEEP_AND_SOLVE)
                    )
                    if (sweepSol != null) {
                        pendingPad0BlindMode = blindMode
                        pendingPad0BlindRules = effectiveRules
                        val sweepOut = SolveOutput(
                            solutions = listOf(sweepSol),
                            statesExpanded = 0,
                            statesEvaluated = 0,
                            elapsedMs = 0.0,
                            interrupted = false,
                            timedOut = false
                        )
                        lastRecognition = RecognitionResult(
                            board = effectiveBoard,
                            averageConfidence = 0.90f,
                            lowConfidenceIndices = emptyList(),
                            puzzleCellsDetected = 0,
                            engineName = activeRecognizerName,
                            elapsedMs = 0.0
                        )
                        lastSolveOutput = sweepOut
                        selectedSolutionIdx = 0
                        hasActivePathPreview = true
                        updateSummaryStrip()
                        refreshPathCanvas()
                        setPhase(OverlayPhase.IDLE)
                        if (autoExecuteAfterSolve || !settings.testModeOnlyDrawFor(activeProfile)) {
                            executeSelectedSolution()
                        } else {
                            toast(
                                lctx.getString(
                                    R.string.pad0_toast_blind_preview_fmt,
                                    blindCnt.coerceAtLeast(sweepSol.totalOrbs),
                                    LocaleHelper.pad0BlindBoardModeLabel(lctx, blindMode)
                                )
                            )
                        }
                        return@launch
                    }
                }

                val rPlan = Pad0RoulettePlanner.planExtraction(effectiveBoard, effectiveRules)
                lastRoulettePlan = rPlan
                val boardForSolver = rPlan.projectedBoard

                activeCancelToken?.close()
                val token = NativeSolver.createCancelToken()
                activeCancelToken = token
                val solveOut = NativeSolver.solve(boardForSolver, effectiveRules, token)

                lastRecognition = RecognitionResult(
                    board = effectiveBoard,
                    averageConfidence = 0.92f,
                    lowConfidenceIndices = emptyList(),
                    puzzleCellsDetected = 0,
                    engineName = activeRecognizerName,
                    elapsedMs = solveOut.elapsedMs
                )
                lastSolveOutput = solveOut
                selectedSolutionIdx = 0
                hasActivePathPreview = true
                updateSummaryStrip()
                refreshPathCanvas()
                setPhase(OverlayPhase.IDLE)

                if ((autoExecuteAfterSolve || !settings.testModeOnlyDrawFor(activeProfile)) && solveOut.solutions.isNotEmpty()) {
                    executeSelectedSolution()
                }
            } catch (e: CancellationException) {
                setPhase(OverlayPhase.IDLE)
            } catch (e: Exception) {
                Log.e(TAG, "P&D solve failed (${activeProfile.code})", e)
                toast("${LocaleHelper.gameProfileLabel(lctx, activeProfile)} 求解失败: ${e.message}")
                setPhase(OverlayPhase.IDLE)
            } finally {
                preFrame?.let { if (!it.isRecycled) it.recycle() }
                for (bmp in frames) {
                    if (!bmp.isRecycled) bmp.recycle()
                }
                pathOverlayView.visibility = View.VISIBLE
                refreshPathCanvas()
                refreshMainToggleChips()
            }
        }
    }

    // ==================== Standard Path Execution ====================
    private fun executeSelectedSolution() {
        if (currentPhase != OverlayPhase.IDLE) return
        val geom = currentGeometry ?: return
        val sol = currentSolution() ?: run {
            toast(lctx.getString(R.string.ov_toast_need_solve))
            return
        }
        if (!touchExecutor.isAvailable.value) {
            toast(touchNotReadyMessage())
            return
        }

        activeJob = serviceScope.launch {
            setPhase(OverlayPhase.MOVING)

            val execProfile = settings.activeGameProfile
            val countdownSec = settings.countdownSecondsFor(execProfile)
            if (countdownSec > 0) {
                for (sec in countdownSec downTo 1) {
                    refreshPathCanvas(countdown = "$sec")
                    delay(1000)
                }
                refreshPathCanvas(countdown = null)
            }

            val isPad0Exec = execProfile == GameProfile.PAD0
            val isPadClassicExec = execProfile == GameProfile.PAD_CLASSIC
            val isPadFamilyExec = execProfile.isPadFamily
            if (isPad0Exec) {
                // CRITICAL Android 12-17 / HyperOS BLOCK_UNTRUSTED fix:
                // `jp.gungho.hangerss` sets `touchOcclusionMode=BLOCK_UNTRUSTED`. Completely removing
                // full-screen untrusted overlay surfaces (View.GONE -> InputDispatcher NOT_VISIBLE) and
                // hiding the HUD pill BEFORE dispatching gestures guarantees zero untrusted occlusion
                // and lets MiInputDispatcher finish tearing down the user's physical finger tap on ▶!
                hideHudBannerImmediate()
                pathOverlayView.visibility = View.GONE
            }
            setControlBarTouchable(!overlapsBoard(geom))
            try {
                delay(if (isPad0Exec) 150L else 35L)
                val swipeCfg = settings.toSwipeConfigFor(execProfile, screenW, screenH)
                Log.i(
                    TAG,
                    "Executing ${execProfile.code} path: engine=${touchExecutor.engineName} " +
                        "engineMode=${settings.touchEngineModeFor(execProfile).name} start=${sol.start} steps=${sol.stepCount} " +
                        "stepMs=${swipeCfg.stepDurationMs} mode=${settings.pad0TouchMode.name} " +
                        "atomic=${swipeCfg.singleAtomicStroke} prime=${swipeCfg.primeStartTapBeforeSwipe} " +
                        "parkBL=${swipeCfg.parkPointerBottomLeftAfterSwipe} " +
                        "leadPx=${swipeCfg.startHoldLeadPx} edgeGuard=${swipeCfg.safeEdgeMarginPx.toInt()}/${swipeCfg.safeBottomInsetPx.toInt()}"
                )
                val rPlan = lastRoulettePlan
                val blindMode = pendingPad0BlindMode
                val blindRules = pendingPad0BlindRules
                pendingPad0BlindMode = null
                pendingPad0BlindRules = null

                var blindPostSolution: SolutionPath? = null
                val result = when {
                    isPadFamilyExec && blindMode != null && blindRules != null -> {
                        val sweepCfg = swipeCfg.copy(
                            stepDurationMs = swipeCfg.stepDurationMs.coerceIn(48L, 56L),
                            startHoldMs = 65L,
                            endHoldMs = if (blindMode == Pad0BlindBoardMode.AUTO_SWEEP_ONLY) 45L else 0L,
                            humanMode = false
                        )
                        if (blindMode == Pad0BlindBoardMode.AUTO_SWEEP_ONLY) {
                            touchExecutor.executePath(sol, geom, sweepCfg)
                        } else {
                            val capturer = activeCapturer()
                            val contCfg = swipeCfg.copy(
                                stepDurationMs = swipeCfg.stepDurationMs.coerceIn(48L, 68L),
                                startHoldMs = 0L,
                                primeStartTapBeforeSwipe = false,
                                singleAtomicStroke = false
                            )
                            touchExecutor.executeSweepHoldAndReplan(
                                sweepPath = sol,
                                geometry = geom,
                                revealDelayMs = 95L,
                                maxHoldWaitMs = 1800L,
                                sweepConfig = sweepCfg,
                                continuationConfig = contCfg
                            ) { heldCell ->
                                capturer?.clearCachedFrame()
                                val bmp = capturer?.captureSingleFrame() ?: return@executeSweepHoldAndReplan null
                                val revRec = withContext(Dispatchers.Default) {
                                    if (isPadClassicExec) padClassicRecognizer.recognizeFromFrames(listOf(DirectBitmapVisionFrame(bmp)), geom)
                                    else pad0Recognizer.recognizeFromFrames(listOf(DirectBitmapVisionFrame(bmp)), geom)
                                }
                                val postBlind = Pad0BlindSweepPlanner.countBlindCells(revRec.board)
                                if (postBlind >= (geom.cols * geom.rows * 0.65f).toInt()) {
                                    Log.i(TAG, "P&D post-sweep board still blind ($postBlind cells); lifting safely")
                                    return@executeSweepHoldAndReplan null
                                }
                                val postMaxSteps = (blindRules.maxSteps - sol.stepCount / 2).coerceIn(22, 34)
                                val fixedIdx = heldCell.row * geom.cols + heldCell.col
                                val postRules = blindRules.copy(
                                    pad0Mode = !isPadClassicExec,
                                    padClassicMode = isPadClassicExec,
                                    unmatchableElementsMask = blindRules.unmatchableElementsMask or
                                        if (isPadClassicExec) padClassicRecognizer.lastDetectedUnmatchableMask else 0,
                                    fixedStartCell = fixedIdx,
                                    maxSteps = postMaxSteps,
                                    beamWidth = blindRules.beamWidth.coerceIn(96, 220),
                                    maxTimeMs = 220,
                                    earlyStopOnGoal = false
                                )
                                activeCancelToken?.close()
                                val postToken = NativeSolver.createCancelToken()
                                activeCancelToken = postToken
                                val postOut = NativeSolver.solve(revRec.board, postRules, postToken)
                                val best = postOut.solutions.firstOrNull()
                                blindPostSolution = best
                                Log.i(
                                    TAG,
                                    "P&D Blind Replan (${settings.activeGameProfile.code}) from $heldCell: blindAfter=$postBlind " +
                                        "combo=${best?.totalCombo ?: 0}C steps=${best?.stepCount ?: 0} " +
                                        "solveMs=${postOut.elapsedMs.toInt()}"
                                )
                                best
                            }
                        }
                    }
                    isPadFamilyExec && rPlan != null && rPlan.steps.isNotEmpty() -> {
                        Pad0RouletteExecutor.executePlanAndSolution(touchExecutor, rPlan, sol, geom, swipeCfg)
                    }
                    else -> {
                        touchExecutor.executePath(sol, geom, swipeCfg)
                    }
                }
                lastRoulettePlan = null
                when (result) {
                    is TouchExecutionResult.Success -> {
                        flashMemoryTracker.clearLock()
                        usedMemorizedSnapshot = false
                        savedEditedBoard = null
                        boardEditor.setSavedState(false)
                        refreshActiveShieldStrip()
                        syncDrawerData()
                        invalidateLastSolution()
                        if (blindMode != null) {
                            val solved = blindPostSolution
                            if (solved != null) {
                                toast(lctx.getString(R.string.pad0_toast_blind_solved_fmt, solved.totalCombo, solved.stepCount))
                            } else {
                                toast(lctx.getString(R.string.pad0_toast_blind_sweep_done))
                            }
                        }
                        Log.i(TAG, "Auto-swipe completed in ${result.elapsedMs}ms (${result.segmentsDispatched} segs)")
                    }
                    is TouchExecutionResult.Cancelled -> {
                        hidePathOverlay()
                        toast(lctx.getString(R.string.ov_toast_stopped))
                    }
                    is TouchExecutionResult.Failed -> {
                        Log.w(TAG, "Auto-swipe failed: ${result.reason}")
                        toast("自动转珠中断：${result.reason}")
                    }
                }
            } finally {
                if (isPad0Exec && pathOverlayView.visibility != View.VISIBLE) {
                    pathOverlayView.visibility = View.VISIBLE
                }
                setControlBarTouchable(true)
                setPhase(OverlayPhase.IDLE)
                refreshMainToggleChips()
                refreshPathCanvas()
            }
        }
    }

    private fun invalidateLastSolution() {
        lastSolveOutput = null
        lastPuzzleMaskMissing = false
        lastTrafficLightMissing = false
        selectedSolutionIdx = 0
        hasActivePathPreview = false
        if (::summaryStrip.isInitialized) {
            updateSummaryStrip()
            refreshMainToggleChips()
            refreshPathCanvas(countdown = null)
        }
    }

    private fun triggerEmergencyStop() {
        activeCancelToken?.cancel()
        touchExecutor.emergencyStop()
        activeJob?.cancel()
        activeJob = null
        editorScanJob?.cancel()
        editorScanJob = null
        if (::pathOverlayView.isInitialized && pathOverlayView.visibility != View.VISIBLE) {
            pathOverlayView.visibility = View.VISIBLE
        }
        setControlBarTouchable(true)
        setPhase(OverlayPhase.IDLE)
        hidePathOverlay()
    }

    private fun hidePathOverlay() {
        hasActivePathPreview = false
        refreshMainToggleChips()
        refreshPathCanvas(countdown = null)
    }

    private fun switchSolution(delta: Int) {
        val list = lastSolveOutput?.solutions ?: return
        if (list.isEmpty()) return
        selectedSolutionIdx = (selectedSolutionIdx + delta + list.size) % list.size
        updateSummaryStrip()
        refreshPathCanvas()
    }

    // ==================== Modes: Calibration / Board Editor / 4-Tab Tuning Drawer ====================
    private fun toggleCalibrationMode() {
        setCalibrationMode(!calibrationMode)
    }

    private fun setCalibrationMode(enabled: Boolean) {
        val anchorRight = currentRightAnchorIfPinned()
        if (enabled && boardEditorMode) setBoardEditorMode(false)
        if (enabled && tuningDrawerOpen) setTuningDrawerOpen(false)
        calibrationMode = enabled
        calibrationBar.visibility = if (calibrationMode) View.VISIBLE else View.GONE
        updatePathOverlayTouchability()
        if (calibrationMode) {
            currentGeometry = computeGeometryFor(settings.activeGameProfile)
        }
        refreshMainToggleChips()
        refreshPathCanvas()
        clampControlWindowToScreen(anchorRight)
    }

    private fun toggleBoardEditorMode() {
        setBoardEditorMode(!boardEditorMode)
    }

    private fun setBoardEditorMode(enabled: Boolean) {
        val anchorRight = currentRightAnchorIfPinned()
        if (enabled && calibrationMode) setCalibrationMode(false)
        if (enabled && tuningDrawerOpen) setTuningDrawerOpen(false)
        boardEditorMode = enabled
        boardEditor.rootView.visibility = if (boardEditorMode && toolbarExpanded) View.VISIBLE else View.GONE
        if (!boardEditorMode) {
            editorScanJob?.cancel()
            editorScanJob = null
            boardEditor.setScanningState(false)
        } else {
            val geom = currentGeometry ?: computeGeometryFor(settings.activeGameProfile)
            currentGeometry = geom
            val saved = savedEditedBoard
            if (saved != null && saved.cols == geom.cols && saved.rows == geom.rows) {
                editedBoard = saved
                boardEditor.setSavedState(true)
            } else {
                // Immediately populate placeholder so the grid renders with 0ms lag, then auto-scan the live screen!
                if (editedBoard == null || editedBoard!!.cols != geom.cols || editedBoard!!.rows != geom.rows) {
                    editedBoard = lastRecognition?.board
                        ?: flashMemoryTracker.currentLockedSnapshot()
                        ?: BoardState(
                            cols = geom.cols,
                            rows = geom.rows,
                            cells = List(geom.cols * geom.rows) { i -> CellState(Element.MATCHABLE[i % 6]) }
                        )
                }
                boardEditor.setSavedState(false)
                scanLiveBoardForEditor(clearSavedFirst = false, explicitTrigger = false)
            }
        }
        updatePathOverlayTouchability()
        refreshMainToggleChips()
        updateSummaryStrip()
        refreshActiveShieldStrip()
        syncDrawerData()
        refreshPathCanvas()
        clampControlWindowToScreen(anchorRight)
    }

    /**
     * Automatically captures fresh live frames from the game screen, detects board geometry,
     * and recognizes all 6 elements + Enchanted/Race + Puzzle/TrafficLight + abnormal statuses & terrains
     * directly into [editedBoard] so the user starts Board Editor from the real live board instead of empty/stale orbs!
     */
    private fun scanLiveBoardForEditor(clearSavedFirst: Boolean, explicitTrigger: Boolean) {
        if (currentPhase != OverlayPhase.IDLE) return
        val capturer = activeCapturer()
        if (capturer == null || !capturer.isReady.value) {
            if (explicitTrigger) {
                toast(captureNotReadyMessage())
            }
            return
        }
        editorScanJob?.cancel()
        editorScanJob = serviceScope.launch {
            val frames = ArrayList<android.graphics.Bitmap>()
            boardEditor.setScanningState(true)
            // Temporarily hide both Board Editor panel & PathOverlayView so live screen capture is 100% unobstructed
            val wasEditorVisible = boardEditor.rootView.visibility == View.VISIBLE
            pathOverlayView.visibility = View.INVISIBLE
            boardEditor.rootView.visibility = View.INVISIBLE
            capturer.clearCachedFrame()
            controlRoot.postInvalidate()
            try {
                delay(95L)
                val scanCount = if (capturer.isAccessibilityBased) 1 else minOf(settings.multiFrameCountFor(settings.activeGameProfile), 3).coerceAtLeast(2)
                var captured = capturer.captureMultiFrames(count = scanCount, intervalMs = 45L)
                if (captured.isEmpty() && !capturer.lastPermissionError) {
                    controlRoot.postInvalidate()
                    delay(120L)
                    captured = capturer.captureMultiFrames(count = scanCount, intervalMs = 45L)
                }
                if (captured.isEmpty() && !capturer.isAccessibilityBased && capturer.tryRecoverSurface()) {
                    captured = capturer.captureMultiFrames(count = scanCount, intervalMs = 45L)
                }
                frames.addAll(captured)
                if (frames.isEmpty()) {
                    if (explicitTrigger) {
                        val msgRes = if (capturer.isAccessibilityBased && capturer.lastPermissionError) {
                            R.string.ov_toast_a11y_shot_need_regrant
                        } else if (capturer.isAccessibilityBased) {
                            R.string.ov_toast_capture_need_a11y
                        } else {
                            R.string.ov_toast_capture_stalled
                        }
                        toast(lctx.getString(msgRes))
                    }
                    return@launch
                }

                val firstBlank = withContext(Dispatchers.Default) {
                    com.autodora.next.capture.MediaProjectionCapturer.isBlankOrBlackFrame(frames.first())
                }
                if (firstBlank) {
                    if (explicitTrigger) {
                        toast(lctx.getString(R.string.ov_toast_capture_blank))
                    }
                    return@launch
                }

                if (settings.activeGameProfile.isPadFamily) {
                    val activeProf = settings.activeGameProfile
                    val isClassic = activeProf == GameProfile.PAD_CLASSIC
                    val vFrames = frames.map { DirectBitmapVisionFrame(it) }
                    val padGeom = withContext(Dispatchers.Default) {
                        resolvePadGeometryForFrame(activeProf, vFrames.first())
                    }
                    val padRec = withContext(Dispatchers.Default) {
                        if (isClassic) {
                            padClassicRecognizer.autoDetectFixedStart = activeTeamPreset().baseConfig.padClassicAutoFixedStart
                            padClassicRecognizer.recognizeFromFrames(vFrames, padGeom)
                        } else {
                            pad0Recognizer.recognizeFromFrames(vFrames, padGeom)
                        }
                    }
                    if (!boardEditorMode) return@launch
                    currentGeometry = padGeom
                    lastRecognition = padRec
                    editedBoard = padRec.board
                    cacheLastBoardSnapshot(
                        frameA = frames.first(),
                        frameB = frames.getOrNull(1),
                        geom = padGeom,
                        aiBoard = padRec.board,
                        avgConf = padRec.averageConfidence,
                        lowConf = padRec.lowConfidenceIndices,
                        calibSource = when {
                            isClassic -> "PAD_CLASSIC_PORTRAIT"
                            isLandscapeScreen() -> "PAD0_LANDSCAPE"
                            else -> "PAD0_PORTRAIT"
                        }
                    )
                    if (clearSavedFirst) {
                        savedEditedBoard = null
                        boardEditor.setSavedState(false)
                        refreshActiveShieldStrip()
                    }
                    refreshPathCanvas()
                    return@launch
                }

                val (geom, isBattleBoard) = withContext(Dispatchers.Default) {
                    val bmp = frames.first()
                    val vFrame = DirectBitmapVisionFrame(bmp)
                    if (FlashRevealMemoryTracker.isDarkModalCoveringBoard(vFrame)) {
                        return@withContext AutoGridDetector.detect(bmp, settings.calibration) to false
                    }
                    val g = AutoGridDetector.detect(bmp, settings.calibration)
                    if (AutoGridDetector.isBattleBoardPresent(bmp, g)) {
                        return@withContext g to true
                    }
                    val pFrame = com.autodora.next.capture.BitmapPixelFrame(bmp)
                    val autoG = AutoGridDetector.autoCalibrateFromRealScreen(pFrame)
                    if (autoG != null && AutoGridDetector.isBattleBoardPresent(pFrame, autoG)) {
                        return@withContext autoG to true
                    }
                    g to false
                }

                if (!isBattleBoard) {
                    if (explicitTrigger) {
                        toast(lctx.getString(R.string.ov_toast_no_board))
                    }
                    return@launch
                }

                val liveRec = boardRecognizer.recognize(frames, geom)
                lastPortraitElements = withContext(Dispatchers.Default) {
                    com.autodora.next.vision.CvBoardRecognizer.detectAllPortraitAttributes(
                        DirectBitmapVisionFrame(frames.first()),
                        geom
                    )
                }
                val resolvedBoard = when (val res = flashMemoryTracker.resolveForSolve(liveRec)) {
                    is FlashRevealMemoryTracker.MemoryResolution.UseMemorizedSnapshot -> res.rememberedBoard
                    else -> liveRec.board
                }
                if (!boardEditorMode) return@launch

                currentGeometry = geom
                lastRecognition = liveRec.copy(board = resolvedBoard)
                editedBoard = resolvedBoard
                // Do NOT mutate ActiveStrategyStore with raw board derivations while user is opening Board Editor;
                // ActiveStrategyStore.reconcileWithEditedBoard() will apply strictly what the user saves!
                cacheLastBoardSnapshot(
                    frameA = frames.first(),
                    frameB = frames.getOrNull(1),
                    geom = geom,
                    aiBoard = liveRec.board,
                    avgConf = liveRec.averageConfidence,
                    lowConf = liveRec.lowConfidenceIndices,
                    calibSource = if (settings.calibration.bottomRatio > 0f) "manual" else "auto"
                )
                if (clearSavedFirst) {
                    savedEditedBoard = null
                    boardEditor.setSavedState(false)
                    refreshActiveShieldStrip()
                    syncDrawerData()
                }
                refreshPathCanvas()
                if (explicitTrigger) {
                    toast(lctx.getString(R.string.ov_toast_editor_rescanned))
                }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                Log.w(TAG, "Board editor live auto-scan failed", e)
            } finally {
                frames.forEach { if (!it.isRecycled) it.recycle() }
                boardEditor.setScanningState(false)
                pathOverlayView.visibility = View.VISIBLE
                boardEditor.rootView.visibility = if (boardEditorMode && toolbarExpanded) {
                    View.VISIBLE
                } else if (wasEditorVisible && boardEditorMode) {
                    View.VISIBLE
                } else {
                    View.GONE
                }
                refreshPathCanvas()
            }
        }
    }

    private fun toggleTuningDrawer() {
        setTuningDrawerOpen(!tuningDrawerOpen)
    }

    private fun setTuningDrawerOpen(open: Boolean) {
        val anchorRight = currentRightAnchorIfPinned()
        if (open && calibrationMode) setCalibrationMode(false)
        if (open && boardEditorMode) setBoardEditorMode(false)
        tuningDrawerOpen = open
        tuningDrawer.setVisible(tuningDrawerOpen && toolbarExpanded)
        refreshMainToggleChips()
        updateSummaryStrip()
        refreshActiveShieldStrip()
        syncDrawerData()
        clampControlWindowToScreen(anchorRight)
    }

    private fun updatePathOverlayTouchability() {
        val wantTouchable = calibrationMode || boardEditorMode
        val nextFlags = if (wantTouchable) {
            pathParams.flags and WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE.inv()
        } else {
            pathParams.flags or WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE
        }
        if (nextFlags != pathParams.flags) {
            pathParams.flags = nextFlags
            try {
                windowManager.updateViewLayout(pathOverlayView, pathParams)
            } catch (_: Exception) {
            }
        }
    }

    private fun nudgeCalib(
        bottomDelta: Float = 0f,
        sideInsetDelta: Float = 0f,
        heightScaleDelta: Float = 0f
    ) {
        val land = isLandscapeScreen()
        serviceScope.launch {
            settingsRepository.update { s ->
                val c = s.calibrationFor(s.activeGameProfile, land)
                val curBottom = c.effectiveBottomRatio(screenW, screenH)
                val updated = c.copy(
                    leftRatio = (c.leftRatio + sideInsetDelta).coerceIn(0f, if (land) 0.65f else 0.35f),
                    rightRatio = (c.rightRatio - sideInsetDelta).coerceIn(if (land) 0.35f else 0.65f, 1f),
                    bottomRatio = (curBottom + bottomDelta).coerceIn(0.45f, 1f),
                    heightScale = (c.heightScale + heightScaleDelta).coerceIn(0.65f, 1.35f)
                )
                s.withCalibrationFor(s.activeGameProfile, land, updated)
            }
        }
    }

    private fun runAutoCalibration() {
        val capturer = activeCapturer()
        if (capturer == null || !capturer.isReady.value) {
            toast(captureNotReadyMessage())
            return
        }
        serviceScope.launch {
            val hadVisibleOverlay = pathOverlayView.visibility == View.VISIBLE && pathOverlayView.hasVisibleDrawing()
            pathOverlayView.updateState(null, null, emptyList(), null, false, false, false)
            pathOverlayView.visibility = View.INVISIBLE
            if (hadVisibleOverlay) {
                capturer.clearCachedFrame()
                delay(95)
            } else {
                delay(30)
            }
            val bmp = capturer.captureSingleFrame() ?: run {
                pathOverlayView.visibility = View.VISIBLE
                refreshPathCanvas()
                if (capturer.isAccessibilityBased && capturer.lastPermissionError) {
                    toast(lctx.getString(R.string.ov_toast_a11y_shot_need_regrant))
                }
                return@launch
            }
            try {
                val land = isLandscapeScreen()
                val activeProf = settings.activeGameProfile
                val detected = withContext(Dispatchers.Default) {
                    when (activeProf) {
                        GameProfile.PAD0, GameProfile.PAD_CLASSIC -> {
                            val vFrame = DirectBitmapVisionFrame(bmp)
                            val spec = if (activeProf == GameProfile.PAD_CLASSIC) settings.padClassicBoardSpec else settings.pad0BoardSpec
                            val (cols, rows) = com.autodora.next.vision.PadGridSpecDetector.resolveDimensions(spec, vFrame) { c, r ->
                                if (activeProf == GameProfile.PAD_CLASSIC) {
                                    padClassicRecognizer.autoDetectBoardBounds(vFrame, c, r) ?: computePadClassicGeometry(c, r)
                                } else {
                                    pad0Recognizer.autoDetectBoardBounds(vFrame, c, r) ?: computePad0Geometry(c, r)
                                }
                            }
                            if (activeProf == GameProfile.PAD_CLASSIC) {
                                padClassicRecognizer.autoDetectBoardBounds(vFrame, cols, rows)
                            } else {
                                pad0Recognizer.autoDetectBoardBounds(vFrame, cols, rows)
                            }
                        }
                        GameProfile.TOS -> {
                            val frame = com.autodora.next.capture.BitmapPixelFrame(bmp)
                            AutoGridDetector.autoCalibrateFromRealScreen(frame)
                                ?: AutoGridDetector.detectArbitraryGrid(frame)
                        }
                    }
                }
                if (detected != null) {
                    currentGeometry = detected
                    settingsRepository.update { s ->
                        val cur = s.calibrationFor(s.activeGameProfile, land)
                        val updated = cur.copy(
                            leftRatio = detected.leftPx / bmp.width,
                            rightRatio = detected.rightPx / bmp.width,
                            bottomRatio = detected.bottomPx / bmp.height,
                            heightScale = detected.cellHeight / detected.cellWidth
                        )
                        s.withCalibrationFor(s.activeGameProfile, land, updated)
                    }
                    pathOverlayView.visibility = View.VISIBLE
                    refreshPathCanvas()
                    toast(
                        when (activeProf) {
                            GameProfile.PAD0 -> "P&D 0 自动框定成功：${detected.cols}×${detected.rows} 棋盘"
                            GameProfile.PAD_CLASSIC -> "经典 P&D 自动框定成功：${detected.cols}×${detected.rows} 棋盘"
                            GameProfile.TOS -> "血条锚定成功：${detected.cols}×${detected.rows} 棋盘"
                        }
                    )
                } else {
                    pathOverlayView.visibility = View.VISIBLE
                    refreshPathCanvas()
                    toast("未识别到战斗盘面，请进入战斗后重试或直接拖拽四角校准")
                }
            } finally {
                pathOverlayView.visibility = View.VISIBLE
                if (!bmp.isRecycled) bmp.recycle()
            }
        }
    }

    private fun resetCalibration() {
        val land = isLandscapeScreen()
        serviceScope.launch {
            settingsRepository.update { s ->
                val defaultCal = AppSettings().calibrationFor(s.activeGameProfile, land)
                s.withCalibrationFor(s.activeGameProfile, land, defaultCal)
            }
            toast(
                when (settings.activeGameProfile) {
                    GameProfile.PAD0 -> "已恢复 P&D 0 默认精准校准"
                    GameProfile.PAD_CLASSIC -> "已恢复经典 P&D 默认精准校准"
                    GameProfile.TOS -> "已恢复自动 9:16 比例校准"
                }
            )
        }
    }

    private data class WatchFrameEval(
        val geom: BoardGeometry?,
        val rec: RecognitionResult?,
        val watchStatus: Int,
        val hasHpBar: Boolean
    )

    // ==================== Always-On ~3Hz Background Watcher (Full-Board Question Orb Memory & Surface Health) ====================
    private fun ensureAlwaysOnBackgroundWatcher() {
        if (backgroundWatchJob?.isActive == true) return
        backgroundWatchJob = serviceScope.launch {
            var consecutiveNonBattleTicks = 0
            var consecutiveMassQuestionTicks = 0
            var consecutiveBlankTicks = 0
            while (isActive) {
                val loopDelayMs = when {
                    CaptureRouter.effectiveMode(settings.captureModeFor(settings.activeGameProfile)) == CaptureMode.ACCESSIBILITY ->
                        if (consecutiveEnemyModalTicks >= 1) 420L else 560L
                    consecutiveEnemyModalTicks >= 1 -> 130L
                    else -> 290L
                }
                delay(loopDelayMs)
                if (settings.activeGameProfile.isPadFamily) {
                    consecutiveNonBattleTicks = 0
                    resetIdleBoardStabilityCache()
                    continue
                }
                if (currentPhase != OverlayPhase.IDLE || calibrationMode || boardEditorMode || tuningDrawerOpen) {
                    consecutiveNonBattleTicks = 0
                    resetIdleBoardStabilityCache()
                    continue
                }
                // Yield 100% of CPU cores while in-battle enemy popup OCR is actively running!
                if (isEnemyOcrRunning) {
                    if (System.currentTimeMillis() - lastOcrModalTimeMs < 10_000L) {
                        continue
                    } else {
                        isEnemyOcrRunning = false
                    }
                }
                val capturer = activeCapturer() ?: continue
                if (!capturer.isReady.value) continue

                // Ignore stale frames (> 4s old) in background watcher so a stalled/frozen VirtualDisplay
                // never feeds an old previous-wave board into FlashRevealMemoryTracker!
                if (capturer.lastFrameAgeMs > 4_000L) continue
                val bmp = capturer.captureBackgroundFrame() ?: continue
                try {
                    val isBlank = withContext(Dispatchers.Default) {
                        com.autodora.next.capture.MediaProjectionCapturer.isBlankOrBlackFrame(bmp)
                    }
                    if (isBlank) {
                        consecutiveBlankTicks++
                        if (consecutiveBlankTicks == 4 && !capturer.isAccessibilityBased) {
                            capturer.tryRecoverSurface()
                        }
                        continue
                    } else {
                        consecutiveBlankTicks = 0
                    }

                    val hasLockedMemoryOverlay = flashMemoryTracker.currentLockedSnapshot() != null || usedMemorizedSnapshot
                    val eval = withContext(Dispatchers.Default) {
                        val frame = DirectBitmapVisionFrame(bmp)
                        if (FlashRevealMemoryTracker.isDarkModalCoveringBoard(frame)) {
                            WatchFrameEval(null, null, 1, false) // 1 = dark modal covering battle board
                        } else {
                            var g = AutoGridDetector.detect(bmp, settings.calibration)
                            // When a translucent full-board memorized '?' overlay is painted on top of the grid,
                            // enforce the HP bar ABOVE the board to prevent our own 30 colored memory circles
                            // from fooling isBattleBoardPresent's orb-grid fallback on Event Banner screens.
                            // On live battles without memory circles, match startCaptureAndSolve()'s exact
                            // isBattleBoardPresent() check so a valid calculated path is NEVER wiped by unusual HP bars!
                            var hasHp = AutoGridDetector.hasHpBarBarrier(bmp, g)
                            if (!hasHp && !g.isWeijianExpanded) {
                                val pFrame = com.autodora.next.capture.BitmapPixelFrame(bmp)
                                val autoG = AutoGridDetector.autoCalibrateFromRealScreen(pFrame)
                                if (autoG != null && AutoGridDetector.isBattleBoardPresent(pFrame, autoG)) {
                                    g = autoG
                                    hasHp = AutoGridDetector.hasHpBarBarrier(bmp, autoG)
                                }
                            }
                            if (hasLockedMemoryOverlay && !hasHp && !g.isWeijianExpanded) {
                                WatchFrameEval(null, null, 2, false) // 2 = non-battle screen or left battle (breaks memory-circle self-feedback!)
                            } else if (!AutoGridDetector.isBattleBoardPresent(bmp, g)) {
                                WatchFrameEval(null, null, 2, hasHp) // 2 = non-battle screen (Home Map, Event Banners, Menus)
                            } else {
                                val r = boardRecognizer.recognize(listOf(bmp), g)
                                val specialDarkCount = r.bloodDrainOrbsDetected +
                                    r.petrifiedOrbsDetected +
                                    r.shatteredTilesDetected +
                                    r.bloodbathTilesDetected +
                                    r.evilEnergyOrbsDetected +
                                    r.blackWhiteOrbsDetected
                                val prevSpecialDarkCount = lastRecognition?.let { prev ->
                                    prev.bloodDrainOrbsDetected +
                                        prev.petrifiedOrbsDetected +
                                        prev.shatteredTilesDetected +
                                        prev.bloodbathTilesDetected +
                                        prev.evilEnergyOrbsDetected +
                                        prev.blackWhiteOrbsDetected
                                } ?: 0
                                val hasActiveBuoyPreview = lastSolveOutput != null &&
                                    isEffectivePathVisible &&
                                    ((lastRecognition?.startingBuoyCol ?: -1) >= 0 || currentSolution()?.usedCharacterOrb == true)
                                val hasActiveDarkBoardPreview = lastSolveOutput != null &&
                                    isEffectivePathVisible &&
                                    prevSpecialDarkCount >= 10
                                if (r.startingBuoyCol < 0 &&
                                    !hasActiveBuoyPreview &&
                                    !hasActiveDarkBoardPreview &&
                                    AutoGridDetector.isDimmedTransitionBoard(bmp, g, r.questionOrbsDetected, specialDarkCount)
                                ) {
                                    WatchFrameEval(null, null, 3, hasHp) // 3 = dimmed VICTORY / wave-walk transition veil
                                } else {
                                    WatchFrameEval(g, r, 0, hasHp) // 0 = genuine active battle board (including dimmed 【起動浮標】 & 30/30 化血!)
                                }
                            }
                        }
                    }
                    val geom = eval.geom
                    val rec = eval.rec

                    when (eval.watchStatus) {
                        1 -> {
                            consecutiveNonBattleTicks = 0
                            consecutiveMassQuestionTicks = 0
                            resetIdleBoardStabilityCache()
                            consecutiveEnemyModalTicks++
                            val justHidPathOverlay = !enemyPopupCoveringBoard && isEffectivePathVisible
                            if (!enemyPopupCoveringBoard) {
                                enemyPopupCoveringBoard = true
                                refreshPathCanvas()
                            }
                            val modalHash = withContext(Dispatchers.Default) { computePopupInteriorDHash(bmp) }
                            if (lastWatchModalHash == 0L || modalHash != lastWatchModalHash) {
                                lastWatchModalHash = modalHash
                                consecutiveStableModalTicks = 1
                                unauthenticModalRetries = 0
                            } else {
                                consecutiveStableModalTicks++
                            }

                            val sameAlreadyRecognized = lastOcrModalHash != 0L && modalHash == lastOcrModalHash
                            val allowPreBattleStageOcr = settings.autoCapturePreBattleStageInfo
                            val allowInBattleEnemyOcr = settings.autoCaptureInBattleEnemyInfo
                            val anyModalOcrEnabled = allowPreBattleStageOcr || allowInBattleEnemyOcr

                            if (anyModalOcrEnabled && !isEnemyOcrRunning && !sameAlreadyRecognized) {
                                val modalKind = withContext(Dispatchers.Default) {
                                    FlashRevealMemoryTracker.classifyDarkModalForCapture(DirectBitmapVisionFrame(bmp))
                                }
                                // Strictly independent switch gate: Pre-Battle Stage Info vs In-Battle Enemy Skills!
                                val allowThisModalOcr = FlashRevealMemoryTracker.isModalOcrAllowed(
                                    modalKind = modalKind,
                                    allowPreBattleStageInfo = allowPreBattleStageOcr,
                                    allowInBattleEnemyInfo = allowInBattleEnemyOcr
                                )
                                if (allowThisModalOcr) {
                                    val startingHudRes = if (modalKind == DarkModalKind.STAGE_INFO_MODAL) {
                                        R.string.ov_ocr_pre_battle_starting
                                    } else {
                                        R.string.ov_ocr_in_battle_starting
                                    }
                                    val runningHudRes = if (modalKind == DarkModalKind.STAGE_INFO_MODAL) {
                                        R.string.ov_ocr_pre_battle_running
                                    } else {
                                        R.string.ov_ocr_in_battle_running
                                    }
                                    val noSkillRes = if (modalKind == DarkModalKind.STAGE_INFO_MODAL) {
                                        R.string.ov_ocr_pre_battle_no_skill
                                    } else {
                                        R.string.ov_ocr_in_battle_no_skill
                                    }

                                    // If we JUST hid our own PathOverlayView over the popup on this tick, show the
                                    // distinct starting HUD immediately and wait 1 short tick (~130ms) so PaddleOCR
                                    // captures a 100% unobstructed enemy skill card! Otherwise launch right away on Tick 1!
                                    val readyForOcr = !justHidPathOverlay && (
                                        capturer.isAccessibilityBased ||
                                            consecutiveEnemyModalTicks >= 1
                                        )
                                    if (!readyForOcr) {
                                        showPersistentHud(lctx.getString(startingHudRes))
                                    } else {
                                        val bmpCopy = runCatching {
                                            bmp.copy(android.graphics.Bitmap.Config.ARGB_8888, false)
                                        }.getOrNull()
                                        if (bmpCopy != null) {
                                            isEnemyOcrRunning = true
                                            lastOcrModalHash = modalHash
                                            lastOcrModalTimeMs = System.currentTimeMillis()
                                            showPersistentHud(lctx.getString(startingHudRes))
                                            val captureSamplesNow = settings.trainingDataCollectionEnabled
                                            val captureModeName = settings.captureMode.name
                                            val snapshotWaveChips = activeWaveChips
                                            serviceScope.launch(Dispatchers.Default) {
                                                try {
                                                    val parser = enemySkillParserHolder.current()
                                                    val ocrRes = paddleOcrOnnxEngine.recognize(
                                                        screenBitmap = bmpCopy,
                                                        modalKind = modalKind,
                                                        onStageRecognizing = {
                                                            showPersistentHud(lctx.getString(runningHudRes))
                                                        }
                                                    )
                                                    val rawParseRes = parser.parseLines(ocrRes.lines)
                                                    val parseRes = knowledgeMatcher.enrichParseResult(rawParseRes, parser)
                                                    val authentic = TosEnemySkillParserV2.isAuthenticEnemySkillScreen(
                                                        ocrLines = ocrRes.lines,
                                                        modalKind = modalKind,
                                                        parseRes = parseRes
                                                    )
                                                    if (!authentic) {
                                                        unauthenticModalRetries++
                                                        if (unauthenticModalRetries <= 1) {
                                                            // Mid-fade partial frame: unlock hash once so the next settled tick retries cleanly!
                                                            lastOcrModalHash = 0L
                                                            lastOcrModalTimeMs = 0L
                                                            withContext(Dispatchers.Main) {
                                                                hidePersistentHudIfActive()
                                                            }
                                                        } else {
                                                            withContext(Dispatchers.Main) {
                                                                if (parseRes.hasNoSkillBanner) {
                                                                    toast(lctx.getString(noSkillRes), durationMs = 1700L)
                                                                } else {
                                                                    hidePersistentHudIfActive()
                                                                }
                                                            }
                                                        }
                                                        return@launch
                                                    }
                                                    unauthenticModalRetries = 0
                                                    if (captureSamplesNow) {
                                                        trainingDataRepository.recordEnemyModalSample(
                                                            rawFrame = bmpCopy,
                                                            domain = modalKind.name,
                                                            activeWaveChips = snapshotWaveChips,
                                                            captureMode = captureModeName
                                                        )
                                                    }
                                                    if (parseRes.allBlocks.isNotEmpty()) {
                                                        // Archive every genuine skill block (including greyed-out bypassed skills)
                                                        trainingDataRepository.recordCapturedEnemySkills(
                                                            parseRes.allBlocks.map { blk ->
                                                                CapturedEnemySkillInput(
                                                                    skillHash = blk.skillHash,
                                                                    titleZhTw = blk.titleZhTw,
                                                                    rawBodyZhTw = blk.rawBodyZhTw,
                                                                    sourceType = modalKind.name,
                                                                    parseStatus = blk.parseStatus,
                                                                    mappedChips = blk.chips
                                                                )
                                                            }
                                                        )
                                                    }

                                                    if (modalKind == DarkModalKind.STAGE_INFO_MODAL) {
                                                        // Strictly Pre-Battle Stage Info route (never bleeds into In-Battle route)
                                                        val stageParsed = StageWaveScriptParser.parseStageInfoLines(ocrRes.lines, parser)
                                                        if (stageParsed != null) {
                                                            val stitchedScript = StageWaveScriptParser.mergeScrolledStageScripts(
                                                                existing = ActiveStageScriptStore.activeScript.value,
                                                                incoming = stageParsed.script
                                                            )
                                                            stageWaveScriptRepository.saveScript(stitchedScript)
                                                            val entry = ActiveStageScriptStore.activateScript(
                                                                stitchedScript,
                                                                stageParsed.detectedCurrentWave ?: 1
                                                            )
                                                            waveTransitionDetector.reset()
                                                            lastAnnouncedAutoStrategySig = currentAutoStrategySignature()
                                                            withContext(Dispatchers.Main) {
                                                                toast(
                                                                    lctx.getString(
                                                                        R.string.ov_toast_stage_script_loaded_fmt,
                                                                        stitchedScript.waves.size,
                                                                        entry?.waveIndex ?: 1
                                                                    ),
                                                                    durationMs = 2600L
                                                                )
                                                            }
                                                        } else if (parseRes.allBlocks.isNotEmpty()) {
                                                            val summaryTitles = parseRes.allBlocks
                                                                .mapNotNull { it.titleZhTw.takeIf { t -> t.isNotBlank() } }
                                                                .distinct()
                                                                .take(3)
                                                                .joinToString(" / ")
                                                            withContext(Dispatchers.Main) {
                                                                if (summaryTitles.isNotBlank()) {
                                                                    toast(lctx.getString(R.string.ov_ocr_pre_battle_done_fmt, summaryTitles), durationMs = 2400L)
                                                                } else {
                                                                    toast(lctx.getString(R.string.ov_toast_ocr_stage_archived_fmt, parseRes.allBlocks.size), durationMs = 2400L)
                                                                }
                                                            }
                                                        } else if (parseRes.hasNoSkillBanner) {
                                                            withContext(Dispatchers.Main) {
                                                                toast(lctx.getString(R.string.ov_ocr_pre_battle_no_skill), durationMs = 1700L)
                                                            }
                                                        } else {
                                                            withContext(Dispatchers.Main) {
                                                                hidePersistentHudIfActive()
                                                            }
                                                        }
                                                    } else {
                                                        // Strictly In-Battle Enemy Skill route (ENEMY_LONG_PRESS_POPUP)
                                                        val bypassedInputs = parseRes.bypassedBlocks
                                                            .filter { it.chips.isNotEmpty() }
                                                            .map { BypassedEnemySkill(it.titleZhTw, it.chips) }
                                                        val applied = ActiveStrategyStore.applyAutoDetectedChips(
                                                            incoming = parseRes.activeChips,
                                                            bypassed = bypassedInputs
                                                        )
                                                        ActiveStrategyStore.setActiveVisualHints(parseRes.combinedHints)
                                                        waveTransitionDetector.reset()
                                                        val nextSig = currentAutoStrategySignature()
                                                        val sigChanged = nextSig != lastAnnouncedAutoStrategySig
                                                        lastAnnouncedAutoStrategySig = nextSig
                                                        withContext(Dispatchers.Main) {
                                                            val summaryTitles = parseRes.allBlocks
                                                                .mapNotNull { it.titleZhTw.takeIf { t -> t.isNotBlank() } }
                                                                .distinct()
                                                                .take(3)
                                                                .joinToString(" / ")
                                                            if (currentPhase != OverlayPhase.IDLE) {
                                                                hidePersistentHudIfActive()
                                                            } else if ((applied > 0 || bypassedInputs.isNotEmpty() || parseRes.combinedHints.hasMonochrome || parseRes.combinedHints.hasSticky || parseRes.combinedHints.hasOrbProtection) && sigChanged) {
                                                                val detail = buildString {
                                                                    if (applied > 0) {
                                                                        append(lctx.getString(R.string.ov_toast_ocr_applied_fmt, applied))
                                                                    }
                                                                    if (bypassedInputs.isNotEmpty()) {
                                                                        append(lctx.getString(R.string.ov_toast_ocr_bypassed_fmt, bypassedInputs.size))
                                                                    }
                                                                    if (parseRes.combinedHints.hasMonochrome) {
                                                                        if (isNotEmpty()) append(' ')
                                                                        append(lctx.getString(R.string.ov_toast_monochrome_ai_boost))
                                                                    }
                                                                    if (applied == 0 && parseRes.combinedHints.hasSticky) {
                                                                        if (isNotEmpty()) append(' ')
                                                                        append(summaryTitles.ifBlank { lctx.getString(R.string.ov_hint_sticky_pill) })
                                                                    }
                                                                    if (isEmpty() && summaryTitles.isNotBlank()) {
                                                                        append(summaryTitles)
                                                                    }
                                                                }.trim()
                                                                toast(lctx.getString(R.string.ov_ocr_in_battle_done_fmt, detail), durationMs = 2600L)
                                                            } else if (!sigChanged && (parseRes.activeChips.isNotEmpty() || parseRes.combinedHints.hasSticky || parseRes.combinedHints.hasMonochrome || parseRes.combinedHints.hasOrbProtection)) {
                                                                toast(lctx.getString(R.string.ov_ocr_in_battle_unchanged), durationMs = 1700L)
                                                            } else if (summaryTitles.isNotBlank()) {
                                                                toast(lctx.getString(R.string.ov_ocr_in_battle_done_fmt, summaryTitles), durationMs = 2400L)
                                                            } else if (parseRes.hasNoSkillBanner) {
                                                                toast(lctx.getString(R.string.ov_ocr_in_battle_no_skill), durationMs = 1700L)
                                                            } else {
                                                                hidePersistentHudIfActive()
                                                            }
                                                        }
                                                    }
                                                } catch (_: Throwable) {
                                                    withContext(Dispatchers.Main) {
                                                        hidePersistentHudIfActive()
                                                    }
                                                } finally {
                                                    if (!bmpCopy.isRecycled) bmpCopy.recycle()
                                                    isEnemyOcrRunning = false
                                                }
                                            }
                                        }
                                    }
                                } else {
                                    hidePersistentHudIfActive()
                                }
                            }
                        }
                        2, 3 -> {
                            consecutiveMassQuestionTicks = 0
                            consecutiveEnemyModalTicks = 0
                            lastWatchModalHash = 0L
                            lastOcrModalHash = 0L
                            lastOcrModalTimeMs = 0L
                            consecutiveStableModalTicks = 0
                            if (!isEnemyOcrRunning) hidePersistentHudIfActive()
                            consecutiveNonBattleTicks++
                            // On a dimmed VICTORY / wave transition frame, immediately hide any memorized '?' overlay
                            // on tick 1 so the translucent orb badges never linger over VICTORY or stage transitions!
                            if (eval.watchStatus == 3 && flashMemoryTracker.currentLockedSnapshot() != null) {
                                flashMemoryTracker.clearLock()
                                usedMemorizedSnapshot = false
                                refreshPathCanvas()
                            }
                            // After 2 consecutive non-battle/transition ticks (~330ms), wipe memory & sweep overlays clean!
                            // Preserve an explicitly saved edited board outside battle unless a battle VICTORY/wave transition occurs.
                            if (consecutiveNonBattleTicks >= 2) {
                                resetIdleBoardStabilityCache()
                                if (eval.watchStatus == 3 && !waveAutoClearedForTransition) {
                                    waveAutoClearedForTransition = true
                                    handleWaveAdvanced()
                                }
                                if (eval.watchStatus == 3 && savedEditedBoard != null) {
                                    savedEditedBoard = null
                                    boardEditor.setSavedState(false)
                                    refreshActiveShieldStrip()
                                    syncDrawerData()
                                }
                                val hadOverlay = flashMemoryTracker.currentLockedSnapshot() != null ||
                                    usedMemorizedSnapshot ||
                                    (savedEditedBoard == null && (lastSolveOutput != null || hasActivePathPreview || lastRecognition != null))
                                flashMemoryTracker.resetAll()
                                usedMemorizedSnapshot = false
                                enemyPopupCoveringBoard = false
                                if (hadOverlay) {
                                    if (savedEditedBoard == null) {
                                        lastRecognition = null
                                        watchedAutoPolicyBoard = null
                                        editedBoard = null
                                        invalidateLastSolution()
                                        refreshActiveShieldStrip()
                                    } else {
                                        refreshPathCanvas()
                                    }
                                }
                            }
                        }
                        else -> {
                            consecutiveNonBattleTicks = 0
                            consecutiveEnemyModalTicks = 0
                            lastWatchModalHash = 0L
                            lastOcrModalHash = 0L
                            lastOcrModalTimeMs = 0L
                            consecutiveStableModalTicks = 0
                            waveAutoClearedForTransition = false
                            if (!isEnemyOcrRunning) hidePersistentHudIfActive()
                            if (geom != null && rec != null) {
                                if (enemyPopupCoveringBoard) {
                                    enemyPopupCoveringBoard = false
                                    refreshPathCanvas()
                                }
                                if (activeStageScript != null || activeWaveChips.any { it.autoDetected }) {
                                    val upperHash = withContext(Dispatchers.Default) {
                                        computeUpperEnemyDHash(bmp, geom.topPx.toInt())
                                    }
                                    if (upperHash != 0L &&
                                        waveTransitionDetector.onBattleUpperZoneHash(upperHash, TrainingSampleHasher::hammingDistance)
                                    ) {
                                        handleWaveAdvanced()
                                    }
                                }
                                // Evaluate static playable board quality FIRST so EnemyIconNet, S2->S1 board feedback,
                                // and idle sample capture NEVER run during combo explosions, VICTORY/Battle banners, or Toasts!
                                val (qEval, curHash, madVsPrev) = if (!boardEditorMode && !calibrationMode) {
                                    withContext(Dispatchers.Default) {
                                        val vf = DirectBitmapVisionFrame(bmp)
                                        val q = BoardCaptureQualityGate.evaluateBoardCaptureQuality(
                                            frame = vf,
                                            geometry = geom,
                                            recognition = rec,
                                            hasHpBar = eval.hasHpBar
                                        )
                                        val dHash = if (q.isCleanStaticPlayable) {
                                            BoardCaptureQualityGate.computeBoardDHash(vf, geom)
                                        } else {
                                            0L
                                        }
                                        val prev = pendingStaticBoardFrame?.takeIf { !it.isRecycled }
                                        val mad = if (q.isCleanStaticPlayable && prev != null) {
                                            BoardCaptureQualityGate.computeBoardGridMad(DirectBitmapVisionFrame(prev), vf, geom)
                                        } else {
                                            null
                                        }
                                        Triple(q, dHash, mad)
                                    }
                                } else {
                                    Triple(com.autodora.next.vision.BoardQualityEvaluation(false, "EDITOR_OR_CALIB", 0, 0f, 0f), 0L, null)
                                }

                                if (!qEval.isCleanStaticPlayable) {
                                    settledPlayableBoardTicks = 0
                                    prevSettledPlayableHash = 0L
                                    confirmedStaticPuzzleTicks = 0
                                    prevPuzzleMaskSignature = 0L
                                    pendingIconClassKey = ""
                                    consecutiveIconMatchTicks = 0
                                    if (qEval.rejectReason == "MID_CLEAR_EMPTY_HOLES" ||
                                        qEval.rejectReason == "COMBO_EXPLOSION_GLOW" ||
                                        qEval.rejectReason == "NO_HP_BAR"
                                    ) {
                                        resetIdleBoardStabilityCache()
                                    }
                                } else {
                                    val hashDist = if (prevSettledPlayableHash != 0L) {
                                        java.lang.Long.bitCount(curHash xor prevSettledPlayableHash)
                                    } else 0
                                    if (prevSettledPlayableHash == 0L || (hashDist <= 3 && (madVsPrev == null || madVsPrev <= 8.5f))) {
                                        settledPlayableBoardTicks++
                                    } else {
                                        settledPlayableBoardTicks = 1
                                        confirmedStaticPuzzleTicks = 0
                                    }
                                    prevSettledPlayableHash = curHash

                                    val pSig = computePuzzleMaskSignature(rec.board)
                                    if (pSig != 0L && java.lang.Long.bitCount(pSig) >= 3) {
                                        if (pSig == prevPuzzleMaskSignature) {
                                            confirmedStaticPuzzleTicks++
                                        } else {
                                            prevPuzzleMaskSignature = pSig
                                            confirmedStaticPuzzleTicks = 1
                                        }
                                    } else {
                                        prevPuzzleMaskSignature = 0L
                                        confirmedStaticPuzzleTicks = 0
                                    }
                                }

                                // Collaborative Stage 2B EnemyIconNet + Keypoint Badge OCR runs ONLY on settled clean static battle boards
                                // when no user-saved edited board (`savedEditedBoard == null`) is overriding the current turn!
                                if (settings.autoEnemyIconDetectEnabled &&
                                    savedEditedBoard == null &&
                                    !boardEditorMode &&
                                    !calibrationMode &&
                                    qEval.isCleanStaticPlayable &&
                                    settledPlayableBoardTicks >= 2
                                ) {
                                    val nowIconMs = System.currentTimeMillis()
                                    val iconIntervalMs = if (lastAppliedIconWaveKey.isEmpty()) 420L else 1800L
                                    if ((nowIconMs - lastIconScanTimeMs) >= iconIntervalMs) {
                                        lastIconScanTimeMs = nowIconMs
                                        val uiExclude = computeControlRootScreenRect()
                                        val (iconRes, badgeChips) = withContext(Dispatchers.Default) {
                                            val ir = enemyIconOnnxClassifier.classifyBitmap(bmp, uiExclude)
                                            val bc = if (ir != null && !ir.usedDedicatedDigitModel) {
                                                paddleOcrOnnxEngine.recognizeEnemyNumericBadges(listOf(bmp), ir)
                                            } else emptyList()
                                            ir to bc
                                        }
                                        val combinedIconChips = if (iconRes != null) {
                                            (badgeChips + iconRes.chips).distinctBy { it.id }
                                        } else emptyList()
                                        if (iconRes != null && (combinedIconChips.isNotEmpty() || iconRes.hints.hasAny())) {
                                            val chipSig = combinedIconChips.sortedBy { it.id }.joinToString(",") { "${it.id}:${it.paramInt}:${it.paramElementMask}" }
                                            val key = iconRes.detectedClasses.sorted().joinToString(",") + "|" + chipSig
                                            if (key == pendingIconClassKey) {
                                                consecutiveIconMatchTicks++
                                            } else {
                                                pendingIconClassKey = key
                                                consecutiveIconMatchTicks = 1
                                            }
                                            if (consecutiveIconMatchTicks >= 2 && key != lastAppliedIconWaveKey) {
                                                lastAppliedIconWaveKey = key
                                                ActiveStrategyStore.mergeCollaborativeIconDetections(combinedIconChips, iconRes.hints)
                                            }
                                        } else {
                                            pendingIconClassKey = ""
                                            consecutiveIconMatchTicks = 0
                                        }
                                    }
                                }
                                // S2 -> S1 continuous board-to-strategy feedback ONLY when no user-saved edited board is active!
                                if (savedEditedBoard == null && !boardEditorMode && !calibrationMode && qEval.isCleanStaticPlayable && settledPlayableBoardTicks >= 2) {
                                    ActiveStrategyStore.mergeBoardDerivedSignals(
                                        board = rec.board,
                                        allowPuzzleFallback = confirmedStaticPuzzleTicks >= 2
                                    )
                                    val prevPolicies = activeBoardAutoPolicies()
                                    watchedAutoPolicyBoard = rec.board
                                    if (activeBoardAutoPolicies() != prevPolicies) {
                                        refreshActiveShieldStrip()
                                    }
                                }
                                if (!isEffectivePathVisible &&
                                    !boardEditorMode &&
                                    !calibrationMode &&
                                    !usedMemorizedSnapshot &&
                                    lastSolveOutput == null &&
                                    settings.trainingDataCollectionEnabled
                                ) {
                                    if (qEval.isCleanStaticPlayable) {
                                        when (boardTurnStabilityTracker.onStableFrameCheck(curHash, madVsPrev)) {
                                            StabilityDecision.WAIT_FIRST_FRAME,
                                            StabilityDecision.BOARD_CHANGED_RESET -> {
                                                pendingStaticBoardFrame?.let { if (!it.isRecycled) it.recycle() }
                                                pendingStaticBoardFrame = runCatching {
                                                    bmp.copy(android.graphics.Bitmap.Config.ARGB_8888, false)
                                                }.getOrNull()
                                            }
                                            StabilityDecision.CAPTURE_DUAL_PAIR -> {
                                                val prevStable = pendingStaticBoardFrame?.takeIf { !it.isRecycled } ?: bmp
                                                trainingDataRepository.recordBoardSample(
                                                    rawFrameA = prevStable,
                                                    rawFrameB = if (prevStable !== bmp) bmp else null,
                                                    geometry = geom,
                                                    aiBoard = rec.board,
                                                    avgConfidence = rec.averageConfidence,
                                                    lowConfidenceIndices = rec.lowConfidenceIndices,
                                                    activeWaveChips = activeWaveChips,
                                                    captureMode = settings.captureMode.name,
                                                    domain = TrainingSampleDomains.BOARD_AUTO_IDLE,
                                                    calibrationSource = if (settings.calibration.bottomRatio > 0f) "manual" else "auto"
                                                )
                                                pendingStaticBoardFrame?.let { if (!it.isRecycled) it.recycle() }
                                                pendingStaticBoardFrame = null
                                            }
                                            StabilityDecision.SETTLING,
                                            StabilityDecision.ALREADY_CAPTURED_THIS_TURN -> Unit
                                        }
                                    }
                                } else if (isEffectivePathVisible || boardEditorMode || calibrationMode || usedMemorizedSnapshot || lastSolveOutput != null) {
                                    pendingStaticBoardFrame?.let { if (!it.isRecycled) it.recycle() }
                                    pendingStaticBoardFrame = null
                                    boardTurnStabilityTracker.reset()
                                }

                                // Always-On Full-Screen Question Orb Memory:
                                // Require >= 2 consecutive sustained mass-'?' ticks (~330ms) before popping the
                                // translucent orb overlay, eliminating 1-frame wave-change / attack-flash false triggers!
                                val totalCells = rec.board.cols * rec.board.rows
                                val hiddenCount = FlashRevealMemoryTracker.countHiddenOrQuestion(rec.board)
                                val massThreshold = maxOf(18, (totalCells * 0.60f).toInt())
                                if (hiddenCount >= massThreshold) {
                                    consecutiveMassQuestionTicks++
                                    if (consecutiveMassQuestionTicks >= 2) {
                                        val lockedNow = flashMemoryTracker.onWatchFrame(rec)
                                        if (lockedNow) {
                                            currentGeometry = geom
                                            refreshPathCanvas()
                                        }
                                    }
                                } else {
                                    consecutiveMassQuestionTicks = 0
                                    val hadLocked = flashMemoryTracker.currentLockedSnapshot() != null
                                    flashMemoryTracker.onWatchFrame(rec)
                                    if (hadLocked && flashMemoryTracker.currentLockedSnapshot() == null) {
                                        refreshPathCanvas()
                                    }
                                }
                            }
                        }
                    }
                } catch (_: Exception) {
                } finally {
                    if (!bmp.isRecycled) bmp.recycle()
                }
            }
        }
    }

    private fun currentAutoStrategySignature(): String {
        val chipPart = ActiveStrategyStore.activeChips.value
            .filter { it.autoDetected }
            .sortedBy { it.id }
            .joinToString("|") { "${it.id}:${it.paramInt}:${it.paramElementMask}" }
        return "$chipPart#${ActiveStrategyStore.activeVisualHints.value}"
    }

    private fun handleWaveAdvanced() {
        lastOcrModalHash = 0L
        lastOcrModalTimeMs = 0L
        lastWatchModalHash = 0L
        lastAnnouncedAutoStrategySig = ""
        consecutiveStableModalTicks = 0
        lastIconScanTimeMs = 0L
        pendingIconClassKey = ""
        consecutiveIconMatchTicks = 0
        lastAppliedIconWaveKey = ""
        watchedAutoPolicyBoard = null
        lockedCustomOpsTemplate = null
        waveTransitionDetector.reset()
        resetIdleBoardStabilityCache()
        if (ActiveStageScriptStore.activeScript.value != null) {
            val nextEntry = ActiveStageScriptStore.advanceWaveIfActive()
            if (nextEntry != null) {
                toast(lctx.getString(R.string.ov_toast_stage_wave_next_fmt, nextEntry.waveIndex))
            } else {
                toast(lctx.getString(R.string.ov_toast_stage_script_done))
            }
        } else {
            val clearedAuto = ActiveStrategyStore.clearAutoDetectedChips()
            if (clearedAuto > 0) {
                toast(lctx.getString(R.string.ov_toast_wave_auto_cleared))
            }
        }
    }

    private fun computeUpperEnemyDHash(bmp: android.graphics.Bitmap, boardTopPx: Int): Long {
        if (boardTopPx < 120 || bmp.width < 64) return 0L
        val y0 = (bmp.height * 0.05f).toInt().coerceIn(0, boardTopPx - 48)
        val y1 = (boardTopPx - 36).coerceIn(y0 + 32, bmp.height - 2)
        val x0 = (bmp.width * 0.08f).toInt()
        val x1 = (bmp.width * 0.92f).toInt()
        val rw = (x1 - x0).coerceAtLeast(9)
        val rh = (y1 - y0).coerceAtLeast(8)
        val luma = IntArray(9 * 8)
        for (gy in 0 until 8) {
            val py = (y0 + ((gy + 0.5f) / 8f * rh)).toInt().coerceIn(0, bmp.height - 1)
            for (gx in 0 until 9) {
                val px = (x0 + ((gx + 0.5f) / 9f * rw)).toInt().coerceIn(0, bmp.width - 1)
                val argb = bmp.getPixel(px, py)
                val r = (argb ushr 16) and 0xFF
                val g = (argb ushr 8) and 0xFF
                val b = argb and 0xFF
                luma[gy * 9 + gx] = (r * 30 + g * 59 + b * 11) / 100
            }
        }
        return TrainingSampleHasher.computeDHashFromLumaGrid(luma)
    }

    /**
     * High-sensitivity 64-bit FNV-1a text-contrast signature over the popup's title + skill body
     * (`[0.12..0.88] × [0.36..0.76]`, `18 × 14` sub-patches). Two visually similar enemy cards
     * (`密林蜥蜴騎士` vs `岩焰蜥蜴騎士`) produce completely distinct 64-bit signatures even though
     * 85% of their card background is black!
     */
    private fun computePopupInteriorDHash(bmp: android.graphics.Bitmap): Long {
        val w = bmp.width
        val h = bmp.height
        val x0 = (w * 0.12f).toInt().coerceIn(0, w - 2)
        val y0 = (h * 0.36f).toInt().coerceIn(0, h - 2)
        val x1 = (w * 0.88f).toInt().coerceIn(x0 + 1, w - 1)
        val y1 = (h * 0.76f).toInt().coerceIn(y0 + 1, h - 1)
        val rw = (x1 - x0).coerceAtLeast(18)
        val rh = (y1 - y0).coerceAtLeast(14)
        var hash = -3750763034362895579L // FNV-1a 64-bit offset basis
        for (gy in 0 until 14) {
            for (gx in 0 until 18) {
                var maxC = 0
                for (sy in 0..1) {
                    val py = (y0 + ((gy + (sy + 0.5f) * 0.5f) / 14f * rh)).toInt().coerceIn(0, h - 1)
                    for (sx in 0..1) {
                        val px = (x0 + ((gx + (sx + 0.5f) * 0.5f) / 18f * rw)).toInt().coerceIn(0, w - 1)
                        val argb = bmp.getPixel(px, py)
                        val r = (argb ushr 16) and 0xFF
                        val g = (argb ushr 8) and 0xFF
                        val b = argb and 0xFF
                        val c = maxOf(r, maxOf(g, b))
                        if (c > maxC) maxC = c
                    }
                }
                val bucket = if (maxC >= 96) (maxC ushr 4) else 0
                hash = (hash xor bucket.toLong()) * 1099511628211L
            }
        }
        return if (hash == 0L) 1L else hash
    }

    // ==================== System Material 3 Theme & Unified Icon Styling ====================
    private fun applyOverlayTheme() {
        if (!::toolbarContainer.isInitialized) return
        lctx = LocaleHelper.localizedContext(this, settings.language)
        palette = OverlayThemeResolver.resolve(this, settings.themeMode)
        val p = palette

        toolbarContainer.background = roundedBg(p.containerBg, dp(16).toFloat(), p.containerStroke)
        summaryStrip.background = roundedBg(p.containerBg, dp(11).toFloat(), p.containerStroke)
        solutionSwitcherBox.background = roundedBg(p.chipOffBg, dp(8).toFloat(), p.chipOffStroke)
        calibrationBar.background = roundedBg(p.containerBg, dp(11).toFloat(), p.tertiary)

        pagerText.setTextColor(p.onSurface)
        summaryTitle.setTextColor(p.onSurface)
        styleChip(prevBtn, Color.TRANSPARENT, p.onSurface, null)
        styleChip(nextBtn, Color.TRANSPARENT, p.onSurface, null)

        // Localized Accessibility Labels for every permanent icon
        solveIconBtn.contentDescription = lctx.getString(R.string.ov_solve)
        executeIconBtn.contentDescription = lctx.getString(R.string.ov_exec)
        stopIconBtn.contentDescription = lctx.getString(R.string.ov_stop)
        pathIconBtn.contentDescription = lctx.getString(R.string.ov_line)
        resultIconBtn.contentDescription = lctx.getString(R.string.ov_result_btn)
        calibIconBtn.contentDescription = lctx.getString(R.string.ov_calib)
        tuneIconBtn.contentDescription = lctx.getString(R.string.ov_tuning)
        closeIconBtn.contentDescription = lctx.getString(R.string.btn_close)

        val calibLabels = listOf(
            R.string.ov_calib_up, R.string.ov_calib_down, R.string.ov_calib_narrow,
            R.string.ov_calib_wide, R.string.ov_calib_hminus, R.string.ov_calib_hplus
        )
        calibNudgeBtns.forEachIndexed { idx, btn ->
            if (idx in calibLabels.indices) btn.text = lctx.getString(calibLabels[idx])
            styleChip(btn, p.secondaryContainer, p.onSecondaryContainer, null)
        }
        calibAutoBtn.text = lctx.getString(R.string.ov_calib_auto)
        calibResetBtn.text = lctx.getString(R.string.ov_calib_reset)
        styleChip(calibAutoBtn, p.primary, p.onPrimary, null)
        styleChip(calibResetBtn, p.errorContainer, p.onErrorContainer, null)

        boardEditor.applyTheme(p, lctx)
        applyFloatingBarLayout()
        setPhase(currentPhase)
        refreshMainToggleChips()
        refreshActiveShieldStrip()
        updateSummaryStrip()
        syncDrawerData()
    }

    private fun applyFloatingBarLayout() {
        if (!::controlRoot.isInitialized || !::barRow.isInitialized || !::panelsColumn.isInitialized) return
        val activeProf = settings.activeGameProfile
        val vertical = settings.floatingBarVerticalFor(activeProf)
        val dockRight = settings.floatingBarDockRightFor(activeProf)
        val vertRight = vertical && dockRight
        val horizRight = !vertical && dockRight

        // 1. Order [barRow, panelsColumn] vs [panelsColumn, barRow]
        val wantFirst: View = if (vertRight) panelsColumn else barRow
        val wantSecond: View = if (vertRight) barRow else panelsColumn
        if (controlRoot.childCount != 2 || controlRoot.getChildAt(0) !== wantFirst || controlRoot.getChildAt(1) !== wantSecond) {
            controlRoot.removeAllViews()
            controlRoot.addView(wantFirst)
            controlRoot.addView(wantSecond)
        }

        // 2. Order [statusOrbView, toolbarContainer] vs [toolbarContainer, statusOrbView]
        // Horizontal + Dock Right puts the circular App Orb on the RIGHT edge and unfolds the toolbar LEFTWARD!
        val wantBarFirst: View = if (horizRight) toolbarContainer else statusOrbView
        val wantBarSecond: View = if (horizRight) statusOrbView else toolbarContainer
        if (barRow.childCount != 2 || barRow.getChildAt(0) !== wantBarFirst || barRow.getChildAt(1) !== wantBarSecond) {
            barRow.removeAllViews()
            barRow.addView(wantBarFirst)
            barRow.addView(wantBarSecond)
        }

        controlRoot.orientation = if (vertical) LinearLayout.HORIZONTAL else LinearLayout.VERTICAL
        controlRoot.gravity = when {
            vertical -> Gravity.TOP
            dockRight -> Gravity.TOP or Gravity.END
            else -> Gravity.TOP or Gravity.START
        }

        barRow.orientation = if (vertical) LinearLayout.VERTICAL else LinearLayout.HORIZONTAL
        barRow.gravity = if (vertical) Gravity.CENTER_HORIZONTAL else Gravity.CENTER_VERTICAL

        (statusOrbView.layoutParams as? LinearLayout.LayoutParams)?.let { lp ->
            lp.marginStart = if (horizRight) dp(4) else 0
            lp.marginEnd = if (!vertical && !dockRight) dp(4) else 0
            lp.bottomMargin = if (vertical) dp(4) else 0
            statusOrbView.layoutParams = lp
        }

        toolbarContainer.orientation = if (vertical) LinearLayout.VERTICAL else LinearLayout.HORIZONTAL
        toolbarContainer.gravity = if (vertical) Gravity.CENTER_HORIZONTAL else Gravity.CENTER_VERTICAL
        if (vertical) {
            toolbarContainer.setPadding(dp(3), dp(4), dp(3), dp(4))
        } else {
            toolbarContainer.setPadding(dp(4), dp(3), dp(4), dp(3))
        }

        toolbarButtons.forEachIndexed { idx, btn ->
            val isLast = idx == toolbarButtons.lastIndex
            (btn.layoutParams as? LinearLayout.LayoutParams)?.let { lp ->
                lp.marginEnd = if (vertical || isLast) 0 else dp(3)
                lp.bottomMargin = if (!vertical || isLast) 0 else dp(3)
                btn.layoutParams = lp
            }
        }

        (panelsColumn.layoutParams as? LinearLayout.LayoutParams)?.let { lp ->
            lp.marginStart = if (vertical && !dockRight) dp(4) else 0
            lp.marginEnd = if (vertRight) dp(4) else 0
            lp.topMargin = 0
            panelsColumn.layoutParams = lp
        }
        panelsColumn.gravity = if (dockRight) Gravity.END else Gravity.START

        if (::hudBannerPill.isInitialized) {
            hudBannerPill.maxWidth = (screenW * 0.86f).toInt().coerceAtLeast(dp(190))
            styleHudPill()
            updateHudFloatingPosition()
        }

        (activeShieldScroll.layoutParams as? LinearLayout.LayoutParams)?.let { lp ->
            lp.topMargin = if (vertical) 0 else dp(2)
            lp.marginStart = if (!vertical && !dockRight) dp(34) else 0
            lp.marginEnd = if (horizRight) dp(34) else 0
            activeShieldScroll.layoutParams = lp
        }

        val sideMaxW = (screenW - dp(58)).coerceAtLeast(dp(240))
        summaryTitle.maxWidth = if (vertical) {
            (sideMaxW - dp(92)).coerceAtLeast(dp(136))
        } else {
            (screenW * 0.76f).toInt()
        }
        (summaryStrip.layoutParams as? LinearLayout.LayoutParams)?.let { lp ->
            lp.topMargin = if (vertical) dp(2) else dp(3)
            lp.marginStart = if (!vertical && !dockRight) dp(4) else 0
            lp.marginEnd = if (horizRight) dp(4) else 0
            summaryStrip.layoutParams = lp
        }
        (calibrationBar.layoutParams as? LinearLayout.LayoutParams)?.let { lp ->
            lp.topMargin = if (vertical) dp(2) else dp(3)
            lp.marginStart = if (!vertical && !dockRight) dp(4) else 0
            lp.marginEnd = if (horizRight) dp(4) else 0
            calibrationBar.layoutParams = lp
        }

        val editorW = if (vertical) minOf(sideMaxW, dp(356)) else minOf(screenW - dp(16), dp(356))
        boardEditor.setMaxPanelWidth(
            widthPx = editorW,
            topMarginPx = if (vertical) 0 else dp(4),
            marginStartPx = if (!vertical && !dockRight) dp(4) else 0,
            marginEndPx = if (horizRight) dp(4) else 0
        )

        val drawerW = if (vertical) {
            minOf(sideMaxW, dp(370))
        } else {
            minOf((screenW * 0.92f).toInt(), dp(390))
        }
        tuningDrawer.setMaxPanelWidth(
            widthPx = drawerW,
            topMarginPx = if (vertical) 0 else dp(4)
        )
    }

    private fun refreshMainToggleChips() {
        if (!::solveIconBtn.isInitialized || !::palette.isInitialized) return
        val p = palette
        val activeProf = settings.activeGameProfile
        val previewOn = settings.testModeOnlyDrawFor(activeProf)
        val holdReplanActive = !activeProf.isPadFamily && settings.holdReplanEnabled

        // Preview-Confirm State Machine:
        //  - Preview OFF: hide '算' icon; clicking '行' calculates & auto-swipes in 1 tap!
        //  - Preview ON:  show '算' icon; '行' stays disabled until '算' produces a solution (or TOS Hold-Replan is ON)!
        solveIconBtn.visibility = if (previewOn) View.VISIBLE else View.GONE
        styleIconBtn(solveIconBtn, bgColor = p.primary, iconTint = p.onPrimary, strokeColor = null, enabled = true)

        val hasSol = currentSolution() != null
        val canExecute = !previewOn || holdReplanActive || hasSol
        executeIconBtn.setImageResource(
            if (holdReplanActive) R.drawable.ic_ov_hold else R.drawable.ic_ov_play
        )
        executeIconBtn.isEnabled = canExecute
        executeIconBtn.isClickable = canExecute
        if (!canExecute) {
            styleIconBtn(executeIconBtn, bgColor = p.chipOffBg, iconTint = p.onSurfaceVariant, strokeColor = p.chipOffStroke, enabled = false)
        } else if (holdReplanActive) {
            styleIconBtn(executeIconBtn, bgColor = p.tertiaryContainer, iconTint = p.onTertiaryContainer, strokeColor = p.tertiary, enabled = true)
        } else {
            styleIconBtn(executeIconBtn, bgColor = p.primaryContainer, iconTint = p.onPrimaryContainer, strokeColor = p.primary, enabled = true)
        }

        // Trajectory line toggle ('线') — reflects persistent per-game user switch (never auto-turns ON after solve!)
        val pathToggleOn = settings.showPathOverlayFor(activeProf)
        if (pathToggleOn) {
            styleIconBtn(
                pathIconBtn,
                bgColor = if (hasActivePathPreview && hasSol) p.primary else p.primaryContainer,
                iconTint = if (hasActivePathPreview && hasSol) p.onPrimary else p.onPrimaryContainer,
                strokeColor = if (hasActivePathPreview && hasSol) null else p.primary
            )
        } else {
            styleIconBtn(pathIconBtn, bgColor = p.chipOffBg, iconTint = p.chipOffText, strokeColor = p.chipOffStroke)
        }

        // Result card toggle ('结')
        if (showResultCard) {
            styleIconBtn(
                resultIconBtn,
                bgColor = if (hasSol) p.primaryContainer else p.secondaryContainer,
                iconTint = if (hasSol) p.onPrimaryContainer else p.onSecondaryContainer,
                strokeColor = if (hasSol) p.primary else null
            )
        } else {
            styleIconBtn(resultIconBtn, bgColor = p.chipOffBg, iconTint = p.chipOffText, strokeColor = p.chipOffStroke)
        }

        // Alignment Grid Calibration toggle ('校')
        if (calibrationMode) {
            styleIconBtn(calibIconBtn, bgColor = p.tertiary, iconTint = p.onTertiary, strokeColor = null)
        } else {
            styleIconBtn(calibIconBtn, bgColor = p.chipOffBg, iconTint = p.chipOffText, strokeColor = p.chipOffStroke)
        }

        // 4-Tab Drawer toggle
        if (tuningDrawerOpen) {
            styleIconBtn(tuneIconBtn, bgColor = p.primary, iconTint = p.onPrimary, strokeColor = null)
        } else {
            styleIconBtn(tuneIconBtn, bgColor = p.chipOffBg, iconTint = p.chipOffText, strokeColor = p.chipOffStroke)
        }

        // Built-in MP4 Screen Recorder toggle (ONLY visible in Fast Screen Cast mode when enabled in Settings!)
        if (::recordIconBtn.isInitialized) {
            val showRec = CaptureRouter.effectiveMode(settings.captureModeFor(activeProf)) == CaptureMode.MEDIA_PROJECTION &&
                settings.showFloatingRecordButtonFor(activeProf)
            recordIconBtn.visibility = if (showRec) View.VISIBLE else View.GONE
            if (showRec) {
                when (currentRecordingState) {
                    is ScreenRecordingState.Recording -> {
                        recordIconBtn.setImageResource(R.drawable.ic_ov_stop)
                        recordIconBtn.isEnabled = true
                        recordIconBtn.isClickable = true
                        styleIconBtn(
                            recordIconBtn,
                            bgColor = Color.rgb(211, 47, 47),
                            iconTint = Color.WHITE,
                            strokeColor = Color.WHITE,
                            enabled = true
                        )
                    }
                    is ScreenRecordingState.Saving -> {
                        recordIconBtn.setImageResource(R.drawable.ic_ov_record)
                        recordIconBtn.isEnabled = false
                        recordIconBtn.isClickable = false
                        styleIconBtn(
                            recordIconBtn,
                            bgColor = p.chipOffBg,
                            iconTint = p.onSurfaceVariant,
                            strokeColor = p.chipOffStroke,
                            enabled = false
                        )
                    }
                    is ScreenRecordingState.Idle -> {
                        recordIconBtn.setImageResource(R.drawable.ic_ov_record)
                        recordIconBtn.isEnabled = true
                        recordIconBtn.isClickable = true
                        val recBg = if (p.isDark) Color.rgb(66, 28, 34) else Color.rgb(255, 235, 238)
                        val recFg = if (p.isDark) Color.rgb(255, 118, 124) else Color.rgb(211, 47, 47)
                        val recStroke = if (p.isDark) Color.rgb(156, 56, 66) else Color.rgb(229, 115, 115)
                        styleIconBtn(
                            recordIconBtn,
                            bgColor = recBg,
                            iconTint = recFg,
                            strokeColor = recStroke,
                            enabled = true
                        )
                    }
                }
            }
        }

        styleIconBtn(closeIconBtn, bgColor = p.chipOffBg, iconTint = p.onSurfaceVariant, strokeColor = p.chipOffStroke)
    }

    private fun toggleBuiltInRecording() {
        when (ScreenRecordingSession.state.value) {
            is ScreenRecordingState.Saving -> return
            is ScreenRecordingState.Recording -> {
                serviceScope.launch {
                    when (val outcome = ScreenRecordingSession.stopAndSave()) {
                        is RecordingSaveOutcome.Saved -> {
                            toast(lctx.getString(R.string.toast_record_saved_fmt, outcome.displayName))
                        }
                        is RecordingSaveOutcome.Failed -> {
                            toast(lctx.getString(R.string.toast_record_failed_fmt, outcome.reason))
                        }
                        null -> Unit
                    }
                }
            }
            is ScreenRecordingState.Idle -> {
                val cap = ScreenCaptureSession.capturer.value
                if (cap == null || !cap.isReady.value) {
                    toast(lctx.getString(R.string.toast_record_need_perm))
                    return
                }
                if (ScreenRecordingSession.start(this, cap)) {
                    toast(lctx.getString(R.string.toast_record_started))
                } else {
                    val reason = (ScreenRecordingSession.lastOutcome.value as? RecordingSaveOutcome.Failed)?.reason ?: "unknown"
                    toast(lctx.getString(R.string.toast_record_failed_fmt, reason))
                }
            }
        }
    }

    private fun refreshActiveShieldStrip() {
        if (!::activeShieldRow.isInitialized || !::palette.isInitialized) return
        val anchorRight = currentRightAnchorIfPinned()
        activeShieldRow.removeAllViews()
        val activeProf = settings.activeGameProfile
        val isPadFamily = activeProf.isPadFamily
        val hasSaved = savedEditedBoard != null || (settings.lockCustomBoardOpsFor(activeProf) && lockedCustomOpsTemplate != null)
        val tosChips = if (isPadFamily) emptyList() else activeWaveChips
        val tosBypassed = if (isPadFamily) emptyList() else bypassedGreySkills
        val activeScriptNow = if (isPadFamily) null else activeStageScript
        val hasBypassed = tosBypassed.isNotEmpty()
        val hasScript = activeScriptNow != null
        val hasVisualBadges = !isPadFamily && (activeVisualHints.hasMonochrome || activeVisualHints.hasDisguise || activeVisualHints.hasSticky)
        val autoPolicies = activeBoardAutoPolicies()
        if ((tosChips.isEmpty() && autoPolicies.isEmpty() && !hasSaved && !hasBypassed && !hasScript && !hasVisualBadges) || !toolbarExpanded || tuningDrawerOpen || boardEditorMode) {
            activeShieldScroll.visibility = View.GONE
            clampControlWindowToScreen(anchorRight)
            return
        }
        val p = palette
        if (activeScriptNow != null && activeScriptNow.waves.isNotEmpty()) {
            val stepperBg = if (p.isDark) Color.rgb(28, 48, 72) else Color.rgb(227, 242, 253)
            val stepperFg = if (p.isDark) Color.rgb(144, 202, 249) else Color.rgb(13, 71, 161)
            val stepperStroke = Color.rgb(33, 150, 243)
            val totalW = activeScriptNow.waves.lastOrNull()?.waveIndex ?: activeScriptNow.waves.size
            val stepperRow = LinearLayout(this).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
                setPadding(dp(4), dp(1), dp(4), dp(1))
                background = roundedBg(stepperBg, dp(6).toFloat(), stepperStroke)
                layoutParams = LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.WRAP_CONTENT,
                    LinearLayout.LayoutParams.WRAP_CONTENT
                ).apply { marginEnd = dp(3) }
            }
            fun mkStepBtn(txt: String, onClick: () -> Unit) = TextView(this).apply {
                text = txt
                textSize = 9f
                typeface = Typeface.DEFAULT_BOLD
                setSingleLine(true)
                setTextColor(stepperFg)
                setPadding(dp(3), dp(1), dp(3), dp(1))
                setOnClickListener { onClick() }
            }
            stepperRow.addView(mkStepBtn("‹") {
                val e = ActiveStageScriptStore.stepWave(-1)
                if (e != null) toast(lctx.getString(R.string.ov_toast_stage_wave_next_fmt, e.waveIndex))
            })
            stepperRow.addView(TextView(this).apply {
                text = "W$activeStageWaveIndex/$totalW"
                textSize = 9f
                typeface = Typeface.DEFAULT_BOLD
                setSingleLine(true)
                setTextColor(stepperFg)
                setPadding(dp(2), dp(1), dp(2), dp(1))
            })
            stepperRow.addView(mkStepBtn("›") {
                val e = ActiveStageScriptStore.stepWave(+1)
                if (e != null) toast(lctx.getString(R.string.ov_toast_stage_wave_next_fmt, e.waveIndex))
            })
            stepperRow.addView(mkStepBtn("×") { ActiveStageScriptStore.clearActiveScript() })
            activeShieldRow.addView(stepperRow)
        }
        fun addDismissibleHintPill(textStr: String, bgCol: Int, fgCol: Int, strokeCol: Int, hintKey: String) {
            val pill = TextView(this).apply {
                text = "$textStr ×"
                textSize = 9f
                typeface = Typeface.DEFAULT_BOLD
                setSingleLine(true)
                setTextColor(fgCol)
                setPadding(dp(5), dp(2), dp(5), dp(2))
                background = roundedBg(bgCol, dp(6).toFloat(), strokeCol)
                layoutParams = LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.WRAP_CONTENT,
                    LinearLayout.LayoutParams.WRAP_CONTENT
                ).apply { marginEnd = dp(3) }
                setOnClickListener { ActiveStrategyStore.dismissVisualHint(hintKey) }
            }
            activeShieldRow.addView(pill)
        }
        if (!isPadFamily && activeVisualHints.hasMonochrome) {
            addDismissibleHintPill(
                lctx.getString(R.string.ov_hint_monochrome_pill),
                if (p.isDark) Color.rgb(48, 28, 62) else Color.rgb(243, 229, 245),
                if (p.isDark) Color.rgb(206, 147, 216) else Color.rgb(74, 20, 140),
                Color.rgb(156, 39, 176),
                "monochrome"
            )
        }
        if (!isPadFamily && activeVisualHints.hasSticky) {
            addDismissibleHintPill(
                lctx.getString(R.string.ov_hint_sticky_pill),
                if (p.isDark) Color.rgb(18, 56, 46) else Color.rgb(224, 242, 241),
                if (p.isDark) Color.rgb(128, 222, 234) else Color.rgb(0, 105, 92),
                Color.rgb(0, 150, 136),
                "sticky"
            )
        }
        if (!isPadFamily && activeVisualHints.hasDisguise) {
            val dWrap = LinearLayout(this).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
                background = roundedBg(
                    if (p.isDark) Color.rgb(70, 44, 12) else Color.rgb(255, 248, 225),
                    dp(6).toFloat(),
                    Color.rgb(255, 152, 0)
                )
                layoutParams = LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.WRAP_CONTENT,
                    LinearLayout.LayoutParams.WRAP_CONTENT
                ).apply { marginEnd = dp(3) }
            }
            val fg = if (p.isDark) Color.rgb(255, 224, 130) else Color.rgb(230, 81, 0)
            dWrap.addView(TextView(this).apply {
                text = lctx.getString(R.string.ov_hint_disguise_edit_pill)
                textSize = 9f; typeface = Typeface.DEFAULT_BOLD; setSingleLine(true); setTextColor(fg)
                setPadding(dp(5), dp(2), dp(3), dp(2))
                setOnClickListener { setBoardEditorMode(true) }
            })
            dWrap.addView(TextView(this).apply {
                text = "×"
                textSize = 9.5f; typeface = Typeface.DEFAULT_BOLD; setSingleLine(true); setTextColor(fg)
                setPadding(dp(3), dp(2), dp(5), dp(2))
                setOnClickListener { ActiveStrategyStore.dismissVisualHint("disguise") }
            })
            activeShieldRow.addView(dWrap)
        }
        if (hasSaved) {
            val savedBg = if (p.isDark) Color.rgb(72, 46, 12) else Color.rgb(255, 243, 224)
            val savedFg = if (p.isDark) Color.rgb(255, 213, 79) else Color.rgb(191, 54, 12)
            val savedStroke = Color.rgb(230, 118, 0)
            val savedPill = TextView(this).apply {
                text = "✎ ${lctx.getString(R.string.ov_saved_board_pill)} ×"
                textSize = 9f
                typeface = Typeface.DEFAULT_BOLD
                setSingleLine(true)
                setTextColor(savedFg)
                setPadding(dp(6), dp(2), dp(6), dp(2))
                background = roundedBg(savedBg, dp(6).toFloat(), savedStroke)
                layoutParams = LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.WRAP_CONTENT,
                    LinearLayout.LayoutParams.WRAP_CONTENT
                ).apply { marginEnd = dp(3) }
                setOnClickListener {
                    savedEditedBoard = null
                    lockedCustomOpsTemplate = null
                    boardEditor.setSavedState(false)
                    invalidateLastSolution()
                    refreshActiveShieldStrip()
                    syncDrawerData()
                    refreshPathCanvas()
                    toast(lctx.getString(R.string.ov_toast_board_cleared))
                }
            }
            activeShieldRow.addView(savedPill)
        }
        for (chip in tosChips) {
            val isAuto = chip.autoDetected
            val prefix = when {
                chip.fromKnowledgeFallback -> lctx.getString(R.string.ov_kb_chip_prefix)
                isAuto -> lctx.getString(R.string.ov_ai_chip_prefix)
                else -> ""
            }
            val bg = if (isAuto) p.tertiaryContainer else p.primaryContainer
            val fg = if (isAuto) p.onTertiaryContainer else p.onPrimaryContainer
            val stroke = if (isAuto) p.tertiary else p.primary
            val pill = TextView(this).apply {
                text = "$prefix${LocaleHelper.formatWaveChipLabel(lctx, chip)} ×"
                textSize = 9f
                typeface = Typeface.DEFAULT_BOLD
                setSingleLine(true)
                setTextColor(fg)
                setPadding(dp(6), dp(2), dp(6), dp(2))
                background = roundedBg(bg, dp(6).toFloat(), stroke)
                layoutParams = LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.WRAP_CONTENT,
                    LinearLayout.LayoutParams.WRAP_CONTENT
                ).apply { marginEnd = dp(3) }
                setOnClickListener { ActiveStrategyStore.removeChip(chip.id) }
            }
            activeShieldRow.addView(pill)
        }
        for (policy in autoPolicies.take(5)) {
            val policyBg = if (p.isDark) Color.rgb(20, 44, 72) else Color.rgb(227, 242, 253)
            val policyFg = if (p.isDark) Color.rgb(165, 214, 255) else Color.rgb(13, 71, 161)
            val policyPill = TextView(this).apply {
                text = "🛡 ${LocaleHelper.formatBoardPolicyItem(lctx, policy)} ×"
                textSize = 9f
                typeface = Typeface.DEFAULT_BOLD
                setSingleLine(true)
                setTextColor(policyFg)
                setPadding(dp(6), dp(2), dp(6), dp(2))
                background = roundedBg(policyBg, dp(6).toFloat(), Color.rgb(33, 150, 243))
                layoutParams = LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.WRAP_CONTENT,
                    LinearLayout.LayoutParams.WRAP_CONTENT
                ).apply { marginEnd = dp(3) }
                setOnClickListener {
                    ActiveStrategyStore.dismissAutoPolicyCode(policy.code)
                }
            }
            activeShieldRow.addView(policyPill)
        }
        if (hasBypassed) {
            val greyBg = if (p.isDark) Color.rgb(42, 44, 50) else Color.rgb(236, 239, 241)
            val greyFg = if (p.isDark) Color.rgb(176, 184, 196) else Color.rgb(84, 96, 110)
            val greyStroke = if (p.isDark) Color.rgb(96, 104, 118) else Color.rgb(176, 190, 197)
            val bypassedPill = TextView(this).apply {
                text = lctx.getString(R.string.ov_bypassed_grey_pill_fmt, bypassedGreySkills.size)
                textSize = 9f
                typeface = Typeface.DEFAULT
                setSingleLine(true)
                setTextColor(greyFg)
                setPadding(dp(6), dp(2), dp(6), dp(2))
                background = roundedBg(greyBg, dp(6).toFloat(), greyStroke)
                layoutParams = LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.WRAP_CONTENT,
                    LinearLayout.LayoutParams.WRAP_CONTENT
                ).apply { marginEnd = dp(3) }
                setOnClickListener {
                    var restoredCount = 0
                    for (skill in bypassedGreySkills.toList()) {
                        if (ActiveStrategyStore.restoreBypassedSkill(skill) > 0) {
                            restoredCount++
                        }
                    }
                    if (restoredCount > 0) {
                        toast(lctx.getString(R.string.ov_toast_bypassed_restored_fmt, restoredCount))
                    }
                }
            }
            activeShieldRow.addView(bypassedPill)
        }
        if (tosChips.isNotEmpty() || autoPolicies.isNotEmpty()) {
            val clearAll = TextView(this).apply {
                text = lctx.getString(R.string.btn_clear)
                textSize = 9f
                typeface = Typeface.DEFAULT_BOLD
                setSingleLine(true)
                setTextColor(p.onErrorContainer)
                setPadding(dp(5), dp(2), dp(5), dp(2))
                background = roundedBg(p.errorContainer, dp(6).toFloat(), null)
                setOnClickListener {
                    ActiveStrategyStore.clearAll()
                    for (policy in autoPolicies) {
                        ActiveStrategyStore.dismissAutoPolicyCode(policy.code)
                    }
                }
            }
            activeShieldRow.addView(clearAll)
        }
        activeShieldScroll.visibility = View.VISIBLE
        clampControlWindowToScreen(anchorRight)
    }

    private fun syncDrawerData() {
        if (!::tuningDrawer.isInitialized || !::palette.isInitialized) return
        val engineStatus = when (settings.activeGameProfile) {
            GameProfile.PAD0 -> pad0Recognizer.modelDisplayStatus()
            GameProfile.PAD_CLASSIC -> padClassicRecognizer.modelDisplayStatus()
            GameProfile.TOS -> (boardRecognizer as? HybridBoardRecognizer)?.modelDisplayStatus() ?: boardRecognizer.name
        }
        tuningDrawer.updateData(
            palette = palette,
            settings = settings,
            activePreset = activeTeamPreset(),
            activeChips = activeWaveChips,
            boardEditorOpen = boardEditorMode,
            hasSavedBoard = savedEditedBoard != null,
            savedStageScripts = savedStageScripts,
            activeStageScript = activeStageScript,
            activeStageWaveIndex = activeStageWaveIndex,
            bypassedGreySkills = bypassedGreySkills,
            activeVisualHints = activeVisualHints,
            aiEngineStatusLabel = engineStatus,
            collectedTrainingSamples = totalCollectedTrainingSamples,
            shizukuStatus = ShizukuBridge.status.value,
            activeTouchBackend = (touchExecutor as? DualEngineTouchExecutor)?.currentActiveBackend()
                ?: if (touchExecutor.isAvailable.value) ActiveTouchBackend.ACCESSIBILITY else ActiveTouchBackend.NONE
        )
    }

    private fun touchNotReadyMessage(): String =
        if (settings.touchEngineModeFor(settings.activeGameProfile) == TouchEngineMode.SHIZUKU) {
            lctx.getString(R.string.ov_toast_need_shizuku)
        } else {
            lctx.getString(R.string.ov_toast_need_a11y)
        }

    private fun triggerManualEnemyScan() {
        val cap = activeCapturer()
        if (cap == null || !cap.isReady.value) {
            toast(lctx.getString(R.string.ov_toast_manual_scan_need_cap))
            return
        }
        setTuningDrawerOpen(false)
        serviceScope.launch {
            delay(140L)
            val bmp = cap.captureBackgroundFrame() ?: run {
                toast(lctx.getString(R.string.ov_toast_manual_scan_none))
                return@launch
            }
            val isDarkModal = withContext(Dispatchers.Default) {
                FlashRevealMemoryTracker.isDarkModalCoveringBoard(DirectBitmapVisionFrame(bmp))
            }
            if (isDarkModal) {
                val modalKind = withContext(Dispatchers.Default) {
                    val k = FlashRevealMemoryTracker.classifyDarkModalForCapture(DirectBitmapVisionFrame(bmp))
                    if (k == DarkModalKind.NONE) DarkModalKind.ENEMY_LONG_PRESS_POPUP else k
                }
                val startRes = if (modalKind == DarkModalKind.STAGE_INFO_MODAL) R.string.ov_ocr_pre_battle_starting else R.string.ov_ocr_in_battle_starting
                val runRes = if (modalKind == DarkModalKind.STAGE_INFO_MODAL) R.string.ov_ocr_pre_battle_running else R.string.ov_ocr_in_battle_running
                val doneFmtRes = if (modalKind == DarkModalKind.STAGE_INFO_MODAL) R.string.ov_ocr_pre_battle_done_fmt else R.string.ov_ocr_in_battle_done_fmt
                showPersistentHud(lctx.getString(startRes))
                val parser = enemySkillParserHolder.current()
                val ocrRes = withContext(Dispatchers.Default) {
                    paddleOcrOnnxEngine.recognize(
                        screenBitmap = bmp,
                        modalKind = modalKind,
                        onStageRecognizing = {
                            showPersistentHud(lctx.getString(runRes))
                        }
                    )
                }
                val parseRes = withContext(Dispatchers.Default) {
                    knowledgeMatcher.enrichParseResult(parser.parseLines(ocrRes.lines), parser)
                }
                if (parseRes.allBlocks.isNotEmpty()) {
                    trainingDataRepository.recordCapturedEnemySkills(
                        parseRes.allBlocks.map { blk ->
                            CapturedEnemySkillInput(
                                skillHash = blk.skillHash,
                                titleZhTw = blk.titleZhTw,
                                rawBodyZhTw = blk.rawBodyZhTw,
                                sourceType = modalKind.name,
                                parseStatus = blk.parseStatus,
                                mappedChips = blk.chips
                            )
                        }
                    )
                }
                if (modalKind == DarkModalKind.STAGE_INFO_MODAL) {
                    val stageParsed = withContext(Dispatchers.Default) {
                        StageWaveScriptParser.parseStageInfoLines(ocrRes.lines, parser)
                    }
                    if (stageParsed != null) {
                        val stitchedScript = StageWaveScriptParser.mergeScrolledStageScripts(
                            existing = ActiveStageScriptStore.activeScript.value,
                            incoming = stageParsed.script
                        )
                        stageWaveScriptRepository.saveScript(stitchedScript)
                        val entry = ActiveStageScriptStore.activateScript(
                            stitchedScript,
                            stageParsed.detectedCurrentWave ?: 1
                        )
                        waveTransitionDetector.reset()
                        lastAnnouncedAutoStrategySig = currentAutoStrategySignature()
                        toast(
                            lctx.getString(
                                R.string.ov_toast_stage_script_loaded_fmt,
                                stitchedScript.waves.size,
                                entry?.waveIndex ?: 1
                            ),
                            durationMs = 2600L
                        )
                        return@launch
                    }
                }
                val bypassedInputs = parseRes.bypassedBlocks
                    .filter { it.chips.isNotEmpty() }
                    .map { BypassedEnemySkill(it.titleZhTw, it.chips) }
                val applied = ActiveStrategyStore.applyAutoDetectedChips(parseRes.activeChips, bypassedInputs)
                ActiveStrategyStore.setActiveVisualHints(parseRes.combinedHints)
                waveTransitionDetector.reset()
                lastAnnouncedAutoStrategySig = currentAutoStrategySignature()
                when {
                    applied > 0 || bypassedInputs.isNotEmpty() -> {
                        val msg = buildString {
                            if (applied > 0) append(lctx.getString(R.string.ov_toast_ocr_applied_fmt, applied))
                            if (bypassedInputs.isNotEmpty()) append(lctx.getString(R.string.ov_toast_ocr_bypassed_fmt, bypassedInputs.size))
                        }.trim()
                        if (msg.isNotEmpty()) toast(lctx.getString(doneFmtRes, msg), durationMs = 2600L)
                        else toast(lctx.getString(R.string.ov_ocr_in_battle_unchanged), durationMs = 1800L)
                    }
                    parseRes.activeChips.isNotEmpty() -> {
                        toast(lctx.getString(R.string.ov_ocr_in_battle_unchanged), durationMs = 1800L)
                    }
                    parseRes.allBlocks.isNotEmpty() -> {
                        val titles = parseRes.allBlocks.mapNotNull { it.titleZhTw.takeIf(String::isNotBlank) }.distinct().take(3).joinToString(" / ")
                        if (titles.isNotBlank()) toast(lctx.getString(doneFmtRes, titles), durationMs = 2400L)
                        else hidePersistentHudIfActive()
                    }
                    else -> toast(lctx.getString(R.string.ov_toast_manual_scan_none))
                }
            } else {
                val uiExclude = computeControlRootScreenRect()
                val (iconRes, badgeChips) = withContext(Dispatchers.Default) {
                    val ir = enemyIconOnnxClassifier.classifyBitmap(bmp, uiExclude)
                    val bc = if (ir != null && !ir.usedDedicatedDigitModel) {
                        paddleOcrOnnxEngine.recognizeEnemyNumericBadges(listOf(bmp), ir)
                    } else emptyList()
                    ir to bc
                }
                val combinedIconChips = if (iconRes != null) {
                    (badgeChips + iconRes.chips).distinctBy { it.id }
                } else emptyList()
                if (iconRes != null && (combinedIconChips.isNotEmpty() || iconRes.hints.hasAny())) {
                    val applied = ActiveStrategyStore.mergeCollaborativeIconDetections(combinedIconChips, iconRes.hints)
                    waveTransitionDetector.reset()
                    val lblSummary = combinedIconChips.joinToString("·") { it.label }.ifBlank { "视觉提示" }
                    toast(lctx.getString(R.string.ov_toast_manual_scan_icon_fmt, applied, lblSummary))
                } else {
                    toast(lctx.getString(R.string.ov_toast_manual_scan_none))
                }
            }
        }
    }

    private fun currentSolution(): SolutionPath? {
        val list = lastSolveOutput?.solutions ?: return null
        return list.getOrNull(selectedSolutionIdx)
    }

    private fun updateSummaryStrip() {
        val anchorRight = currentRightAnchorIfPinned()
        val out = lastSolveOutput
        val sol = currentSolution()
        val geom = currentGeometry
        if (out == null || sol == null || geom == null || !showResultCard || !toolbarExpanded || tuningDrawerOpen || boardEditorMode) {
            summaryStrip.visibility = View.GONE
            clampControlWindowToScreen(anchorRight)
            return
        }

        pagerText.text = "${selectedSolutionIdx + 1}/${out.solutions.size}"
        solutionSwitcherBox.visibility = if (out.solutions.size > 1) View.VISIBLE else View.GONE

        val activeBoard = savedEditedBoard ?: editedBoard ?: lastRecognition?.board
        val isPadFamily = settings.activeGameProfile.isPadFamily
        val verdicts = if (!isPadFamily && activeBoard != null) {
            ShieldVerdictEvaluator.evaluate(activeWaveChips, activeBoard, sol)
        } else {
            emptyList()
        }
        val passedCnt = verdicts.count { it.status == ShieldVerdictStatus.PASSED }
        val allVerdictsPassed = verdicts.all { it.status == ShieldVerdictStatus.PASSED }
        val shieldBadge = when {
            verdicts.isNotEmpty() && sol.allHardConstraintsMet && allVerdictsPassed -> "✓${verdicts.size}/${verdicts.size}"
            verdicts.isNotEmpty() -> "⚠$passedCnt/${verdicts.size}"
            sol.allHardConstraintsMet && !lastPuzzleMaskMissing && !lastTrafficLightMissing -> "✓"
            else -> "!"
        }
        val solveSecText = String.format(java.util.Locale.US, "%.2f", out.elapsedMs / 1000.0)
        val rawSwipeCfg = settings.toSwipeConfigFor(settings.activeGameProfile, screenW, screenH)
        val activeBackend = (touchExecutor as? DualEngineTouchExecutor)?.currentActiveBackend()
        val estSwipeCfg = if (activeBackend == ActiveTouchBackend.SHIZUKU) {
            rawSwipeCfg.copy(primeStartTapBeforeSwipe = false, singleAtomicStroke = false)
        } else {
            rawSwipeCfg
        }
        val estSwipeMs = PathInterpolator.estimateSwipeDurationMs(sol, geom, estSwipeCfg)
        val swipeSecText = String.format(java.util.Locale.US, "%.2f", estSwipeMs / 1000.0)
        val coreSummary = lctx.getString(
            R.string.ov_summary_fmt,
            geom.cols,
            geom.rows,
            sol.firstWaveCombo,
            sol.totalCombo,
            sol.stepCount,
            solveSecText,
            swipeSecText
        )
        val extra = buildString {
            append(" ").append(shieldBadge)
            if (usedMemorizedSnapshot) append(" · ★")
            val puzzleCnt = activeBoard?.tileFlags?.count {
                (it and (TileFlagBits.PUZZLE_1 or TileFlagBits.PUZZLE_2)) != 0
            } ?: 0
            if (puzzleCnt > 0) append(" · 🧩").append(puzzleCnt)
            val hasTlStart = activeBoard?.tileFlags?.any { (it and TileFlagBits.START_ALLOWED) != 0 } == true
            val hasTlEnd = activeBoard?.tileFlags?.any { (it and TileFlagBits.END_REQUIRED) != 0 } == true
            if (hasTlStart || hasTlEnd) {
                val tlTag = when {
                    hasTlStart && hasTlEnd -> lctx.getString(R.string.ov_tl_badge_both)
                    hasTlStart -> lctx.getString(R.string.ov_tl_badge_start_only)
                    else -> lctx.getString(R.string.ov_tl_badge_end_only)
                }
                append(" · 🚦").append(tlTag)
            }
            val stormCnt = activeBoard?.tileFlags?.count { (it and TileFlagBits.STORM) != 0 }
                ?: (lastRecognition?.stormCellsDetected ?: 0)
            if (stormCnt > 0) append(" · 🌀").append(stormCnt)
            if (sol.usedCharacterOrb) {
                val buoyEl = activeBoard?.startingBuoyElement?.takeIf {
                    activeBoard.startingBuoyCol == sol.characterOrbCol && it.isMatchable && it != Element.HEART
                } ?: lastPortraitElements.getOrNull(sol.characterOrbCol)?.takeIf { it.isMatchable && it != Element.HEART }
                val elTxt = if (buoyEl != null) LocaleHelper.elementLabel(lctx, buoyEl.code) else ""
                append(" · ⚓\u2060").append(sol.characterOrbCol + 1).append('\u2060').append(elTxt)
            }
        }
        summaryTitle.text = coreSummary + extra

        // Per-Shield Satisfaction Verdict Pills (✓ passed / ✗ failed / ? marker undetected)
        shieldStatusRow.removeAllViews()
        val isDark = ::palette.isInitialized && palette.isDark
        for (v in verdicts) {
            val (bgCol, fgCol, strokeCol) = when (v.status) {
                ShieldVerdictStatus.PASSED -> Triple(
                    if (isDark) Color.rgb(22, 56, 38) else Color.rgb(232, 245, 233),
                    if (isDark) Color.rgb(129, 236, 172) else Color.rgb(27, 94, 32),
                    Color.rgb(46, 125, 50)
                )
                ShieldVerdictStatus.FAILED -> Triple(
                    if (isDark) Color.rgb(72, 24, 28) else Color.rgb(255, 235, 238),
                    if (isDark) Color.rgb(255, 138, 128) else Color.rgb(183, 28, 28),
                    Color.rgb(211, 47, 47)
                )
                ShieldVerdictStatus.UNDETECTED -> Triple(
                    if (isDark) Color.rgb(66, 48, 16) else Color.rgb(255, 248, 225),
                    if (isDark) Color.rgb(255, 213, 79) else Color.rgb(230, 81, 0),
                    Color.rgb(245, 124, 0)
                )
            }
            val pill = TextView(this).apply {
                text = LocaleHelper.formatShieldVerdictLabel(lctx, v)
                textSize = 9f
                setSingleLine(true)
                typeface = Typeface.DEFAULT_BOLD
                setTextColor(fgCol)
                setPadding(dp(5), dp(1), dp(5), dp(1))
                background = roundedBg(bgCol, dp(5).toFloat(), strokeCol)
                layoutParams = LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.WRAP_CONTENT,
                    LinearLayout.LayoutParams.WRAP_CONTENT
                ).apply { marginEnd = dp(3) }
            }
            shieldStatusRow.addView(pill)
        }
        val dismissedPolicyCodes = ActiveStrategyStore.dismissedAutoPolicyCodes.value
        val autoPolicies = if (!isPadFamily) {
            activeBoard?.let { BoardAutoPolicySummary.analyze(it) }
                .orEmpty()
                .filterNot { it.code in dismissedPolicyCodes }
        } else {
            emptyList()
        }
        for (policy in autoPolicies.take(5)) {
            val policyPill = TextView(this).apply {
                text = "🛡 ${LocaleHelper.formatBoardPolicyItem(lctx, policy)} ×"
                textSize = 9f
                setSingleLine(true)
                typeface = Typeface.DEFAULT_BOLD
                setTextColor(if (isDark) Color.rgb(165, 214, 255) else Color.rgb(13, 71, 161))
                setPadding(dp(5), dp(1), dp(5), dp(1))
                background = roundedBg(
                    if (isDark) Color.rgb(20, 44, 72) else Color.rgb(227, 242, 253),
                    dp(5).toFloat(),
                    Color.rgb(33, 150, 243)
                )
                layoutParams = LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.WRAP_CONTENT,
                    LinearLayout.LayoutParams.WRAP_CONTENT
                ).apply { marginEnd = dp(3) }
                setOnClickListener {
                    ActiveStrategyStore.dismissAutoPolicyCode(policy.code)
                    updateSummaryStrip()
                }
            }
            shieldStatusRow.addView(policyPill)
        }
        shieldStatusScroll.visibility = if (summaryPillsExpanded && (verdicts.isNotEmpty() || autoPolicies.isNotEmpty())) View.VISIBLE else View.GONE

        groupsRow.removeAllViews()
        for (grp in sol.groups) {
            val pill = TextView(this).apply {
                val ench = if (grp.hasEnchanted) "+" else ""
                val waveMark = if (grp.wave > 1) "↓" else ""
                text = "${LocaleHelper.elementLabel(lctx, grp.element.code)}${grp.orbCount}$ench$waveMark"
                textSize = 9f
                setSingleLine(true)
                setTextColor(Color.WHITE)
                typeface = Typeface.DEFAULT_BOLD
                setPadding(dp(4), dp(1), dp(4), dp(1))
                background = roundedBg(PathOverlayView.elementColor(grp.element), dp(4).toFloat(), Color.argb(95, 255, 255, 255))
                layoutParams = LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.WRAP_CONTENT,
                    LinearLayout.LayoutParams.WRAP_CONTENT
                ).apply { marginEnd = dp(2) }
            }
            groupsRow.addView(pill)
        }
        groupsScroll.visibility = if (summaryPillsExpanded && sol.groups.isNotEmpty()) View.VISIBLE else View.GONE
        summaryStrip.visibility = View.VISIBLE
        summaryTitle.requestLayout()
        summaryStrip.requestLayout()
        clampControlWindowToScreen(anchorRight)
    }

    private fun refreshPathCanvas(countdown: String? = null) {
        if (enemyPopupCoveringBoard && !calibrationMode && !boardEditorMode) {
            // Never paint memorized colored orb circles or swipe arrows on top of Enemy Long-Press / Stage Info modals!
            pathOverlayView.updateState(null, null, emptyList(), null, false, false, false, null, null, false)
            return
        }
        val memBoard = if (currentPhase == OverlayPhase.MOVING) null else flashMemoryTracker.currentLockedSnapshot()
        val rawDisplayBoard = when {
            boardEditorMode -> editedBoard ?: savedEditedBoard ?: lastRecognition?.board
            savedEditedBoard != null -> savedEditedBoard
            usedMemorizedSnapshot && memBoard != null -> memBoard
            else -> lastRecognition?.board
        }
        val displayBoard = if (!boardEditorMode && rawDisplayBoard != null) {
            applyDismissedAutoPoliciesToBoard(rawDisplayBoard)
        } else {
            rawDisplayBoard
        }
        val effectiveShowPath = isEffectivePathVisible
        pathOverlayView.updateState(
            geometry = currentGeometry,
            board = displayBoard,
            lowConfidence = if (usedMemorizedSnapshot || boardEditorMode || savedEditedBoard != null) emptyList() else (lastRecognition?.lowConfidenceIndices ?: emptyList()),
            solution = currentSolution(),
            showPath = effectiveShowPath,
            showOrbBadges = effectiveShowPath && settings.showOrbBadgesOnPathFor(settings.activeGameProfile),
            calibrationMode = calibrationMode,
            countdownText = countdown,
            memorizedOverlayBoard = memBoard,
            boardEditorMode = boardEditorMode
        )
    }

    private fun setPhase(phase: OverlayPhase) {
        currentPhase = phase
        if (!::palette.isInitialized || !::statusOrbView.isInitialized) return
        val p = palette
        when (phase) {
            OverlayPhase.IDLE -> {
                statusOrbBadge.visibility = View.GONE
                statusOrbView.background = circleBg(Color.TRANSPARENT, p.orbStroke)
                if (::stopIconBtn.isInitialized) {
                    styleIconBtn(stopIconBtn, p.errorContainer, p.onErrorContainer, null)
                }
            }
            OverlayPhase.CALCULATING -> {
                statusOrbBadge.visibility = View.VISIBLE
                statusOrbBadge.text = "…"
                statusOrbBadge.setTextColor(p.onTertiary)
                statusOrbBadge.setBackgroundColor(
                    Color.argb(195, Color.red(p.tertiary), Color.green(p.tertiary), Color.blue(p.tertiary))
                )
                statusOrbView.background = circleBg(p.tertiary, p.orbStroke)
                if (::stopIconBtn.isInitialized) {
                    styleIconBtn(stopIconBtn, p.error, p.onError, p.onError)
                }
            }
            OverlayPhase.MOVING -> {
                statusOrbBadge.visibility = View.VISIBLE
                statusOrbBadge.text = "▶"
                statusOrbBadge.setTextColor(p.onPrimary)
                statusOrbBadge.setBackgroundColor(
                    Color.argb(195, Color.red(p.primary), Color.green(p.primary), Color.blue(p.primary))
                )
                statusOrbView.background = circleBg(p.primary, p.orbStroke)
                if (::stopIconBtn.isInitialized) {
                    styleIconBtn(stopIconBtn, p.error, p.onError, p.onError)
                }
            }
        }
    }

    private fun makeIconBtn(
        drawableRes: Int,
        marginEndDp: Int = 3,
        onClick: () -> Unit
    ): ImageView {
        return ImageView(this).apply {
            setImageResource(drawableRes)
            scaleType = ImageView.ScaleType.FIT_CENTER
            val size = dp(28)
            val pad = dp(5)
            setPadding(pad, pad, pad, pad)
            layoutParams = LinearLayout.LayoutParams(size, size).apply {
                marginEnd = dp(marginEndDp)
            }
            setOnClickListener { onClick() }
        }
    }

    private fun styleIconBtn(
        view: ImageView,
        bgColor: Int,
        iconTint: Int,
        strokeColor: Int?,
        enabled: Boolean = true
    ) {
        view.background = roundedBg(bgColor, dp(9).toFloat(), strokeColor)
        view.colorFilter = PorterDuffColorFilter(iconTint, PorterDuff.Mode.SRC_IN)
        view.alpha = if (enabled) 1.0f else 0.30f
    }

    private fun styleChip(view: TextView, bgColor: Int, textColor: Int, strokeColor: Int?) {
        view.setTextColor(textColor)
        view.background = roundedBg(bgColor, dp(8).toFloat(), strokeColor)
        view.alpha = 1.0f
    }

    private fun currentRightAnchorIfPinned(): Int? {
        if (!settings.floatingBarDockRightFor(settings.activeGameProfile)) return null
        val w = controlRoot.width
        return if (w > 0) (controlParams.x + w).coerceIn(dp(44), screenW) else null
    }

    private fun restoreRememberedPosition(s: AppSettings) {
        val prof = s.activeGameProfile
        val dockRight = s.floatingBarDockRightFor(prof)
        val posYRatio = s.floatingBarPosYRatioFor(prof)
        controlRoot.post {
            val w = controlRoot.width.coerceAtLeast(dp(44))
            val h = controlRoot.height.coerceAtLeast(dp(44))
            val maxX = (screenW - w).coerceAtLeast(0)
            val maxY = (screenH - h).coerceAtLeast(0)
            val edgePad = dp(4)
            val targetX = if (dockRight) {
                (screenW - w - edgePad).coerceIn(0, maxX)
            } else {
                edgePad.coerceIn(0, maxX)
            }
            val targetY = if (posYRatio >= 0f) {
                (posYRatio * screenH).toInt().coerceIn(0, maxY)
            } else {
                dp(38).coerceIn(0, maxY)
            }
            if (targetX != controlParams.x || targetY != controlParams.y) {
                controlParams.x = targetX
                controlParams.y = targetY
                try {
                    windowManager.updateViewLayout(controlRoot, controlParams)
                } catch (_: Exception) {
                }
            }
        }
    }

    private fun snapToDockEdge(dockRight: Boolean, animate: Boolean) {
        snapAnimator?.cancel()
        controlRoot.post {
            val w = controlRoot.width
            val h = controlRoot.height
            if (w <= 0 || h <= 0) return@post
            val maxX = (screenW - w).coerceAtLeast(0)
            val maxY = (screenH - h).coerceAtLeast(0)
            val edgePad = dp(4)
            val targetX = if (dockRight) {
                (screenW - w - edgePad).coerceIn(0, maxX)
            } else {
                edgePad.coerceIn(0, maxX)
            }
            val clampedY = controlParams.y.coerceIn(0, maxY)
            controlParams.y = clampedY
            val startX = controlParams.x.coerceIn(0, maxX)
            if (animate && abs(targetX - startX) > dp(2)) {
                snapAnimator = ValueAnimator.ofInt(startX, targetX).apply {
                    duration = 180L
                    interpolator = DecelerateInterpolator()
                    addUpdateListener { anim ->
                        controlParams.x = anim.animatedValue as Int
                        try {
                            windowManager.updateViewLayout(controlRoot, controlParams)
                        } catch (_: Exception) {
                            anim.cancel()
                        }
                    }
                    start()
                }
            } else if (targetX != controlParams.x || clampedY != controlParams.y) {
                controlParams.x = targetX
                try {
                    windowManager.updateViewLayout(controlRoot, controlParams)
                } catch (_: Exception) {
                }
            }
        }
    }

    private fun getTopSafeInsetPx(): Int {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.R) return dp(30)
        return runCatching {
            val insets = windowManager.currentWindowMetrics.windowInsets
                .getInsetsIgnoringVisibility(
                    android.view.WindowInsets.Type.statusBars() or android.view.WindowInsets.Type.displayCutout()
                )
            insets.top.coerceIn(dp(24), dp(58))
        }.getOrDefault(dp(30))
    }

    /**
     * Resolution-adaptive ceiling strictly ABOVE the 6-slot Team Character Avatar Bar (`队伍头像栏`)
     * so no expanded floating panel ever occludes the team avatars, HP bar, or runestone board!
     */
    private fun computeTeamAvatarSafeCeilingPx(): Int {
        val topSafe = getTopSafeInsetPx()
        val liveGeom = currentGeometry ?: lastRawBoardGeom
        val avatarTop = settings.calibration.computeTeamAvatarTopPx(screenW, screenH, liveGeom)
        return (avatarTop - dp(4)).toInt().coerceAtLeast(topSafe + dp(132))
    }

    private fun hasAnyExpandedSubPanel(): Boolean {
        if (!toolbarExpanded) return false
        return tuningDrawerOpen ||
            boardEditorMode ||
            calibrationMode ||
            (::summaryStrip.isInitialized && summaryStrip.visibility == View.VISIBLE) ||
            (::activeShieldScroll.isInitialized && activeShieldScroll.visibility == View.VISIBLE)
    }

    private fun currentPanelsBottomInRoot(): Int {
        if (!::controlRoot.isInitialized) return dp(48)
        if (!settings.floatingBarVerticalFor(settings.activeGameProfile)) return controlRoot.height.coerceAtLeast(dp(48))
        if (!::panelsColumn.isInitialized) return dp(48)
        val pcH = panelsColumn.height
        return if (pcH > 0) panelsColumn.top + pcH else dp(48)
    }

    private fun handleManualPanelHeightDrag(totalHeightPx: Int, finished: Boolean) {
        val activeProf = settings.activeGameProfile
        val barOverhead = if (settings.floatingBarVerticalFor(activeProf)) 0 else (barRow.height.takeIf { it > 0 } ?: dp(36))
        val screenCapPx = (screenH - controlParams.y.coerceAtLeast(getTopSafeInsetPx()) - barOverhead - dp(10))
            .coerceAtLeast(dp(145))
        if (totalHeightPx <= 0 && finished) {
            settings = settings.withFloatingPanelHeightDpFor(activeProf, 0)
            if (::tuningDrawer.isInitialized) tuningDrawer.setMaxPanelHeight(dp(240), manualPinned = false)
            if (::boardEditor.isInitialized) boardEditor.setMaxPanelHeight(dp(240), manualPinned = false)
            clampControlWindowToScreen(currentRightAnchorIfPinned())
            serviceScope.launch {
                settingsRepository.update { it.withFloatingPanelHeightDpFor(activeProf, 0) }
            }
            return
        }
        val clampedPx = totalHeightPx.coerceIn(dp(145), screenCapPx)
        val density = resources.displayMetrics.density.coerceAtLeast(1f)
        val nextDp = ((clampedPx / density) + 0.5f).toInt().coerceIn(140, 760)
        settings = settings.withFloatingPanelHeightDpFor(activeProf, nextDp)
        if (::tuningDrawer.isInitialized) tuningDrawer.setMaxPanelHeight(clampedPx, manualPinned = true)
        if (::boardEditor.isInitialized) boardEditor.setMaxPanelHeight(clampedPx, manualPinned = true)
        if (finished) {
            clampControlWindowToScreen(currentRightAnchorIfPinned())
            serviceScope.launch {
                settingsRepository.update { it.withFloatingPanelHeightDpFor(activeProf, nextDp) }
            }
        }
    }

    private fun clampControlWindowToScreen(anchorRightEdgePx: Int? = null) {
        val activeProf = settings.activeGameProfile
        val topSafe = getTopSafeInsetPx()
        val ceilingY = computeTeamAvatarSafeCeilingPx()
        val majorPanelOpen = toolbarExpanded && (tuningDrawerOpen || boardEditorMode)
        val anySubPanelOpen = hasAnyExpandedSubPanel()
        val manualHeightDp = settings.floatingPanelHeightDpFor(activeProf)
        val hasManualHeight = manualHeightDp > 0

        if (majorPanelOpen) {
            if (prePanelParkedY == null) {
                prePanelParkedY = controlParams.y
            }
            val barOverhead = if (settings.floatingBarVerticalFor(activeProf)) {
                0
            } else {
                barRow.height.takeIf { it > 0 } ?: dp(36)
            }
            if (hasManualHeight) {
                val desiredPx = dp(manualHeightDp)
                val maxFitFromTop = (screenH - topSafe - barOverhead - dp(12)).coerceAtLeast(dp(145))
                val appliedPx = desiredPx.coerceIn(dp(145), maxFitFromTop)
                val maxStartTopY = (screenH - barOverhead - appliedPx - dp(12)).coerceAtLeast(topSafe)
                val targetTopY = controlParams.y.coerceIn(topSafe, maxStartTopY)
                if (controlParams.y != targetTopY) {
                    controlParams.y = targetTopY
                }
                if (::tuningDrawer.isInitialized) tuningDrawer.setMaxPanelHeight(appliedPx, manualPinned = true)
                if (::boardEditor.isInitialized) boardEditor.setMaxPanelHeight(appliedPx, manualPinned = true)
            } else {
                val preferredMinPanelH = dp(248).coerceAtMost((ceilingY - topSafe - barOverhead - dp(4)).coerceAtLeast(dp(104)))
                val maxStartTopY = (ceilingY - barOverhead - preferredMinPanelH - dp(4)).coerceAtLeast(topSafe)
                val targetTopY = controlParams.y.coerceIn(topSafe, maxStartTopY)
                if (controlParams.y != targetTopY) {
                    controlParams.y = targetTopY
                }
                val maxPanelTotalH = (ceilingY - targetTopY - barOverhead - dp(4)).coerceAtLeast(dp(104))
                if (::tuningDrawer.isInitialized) tuningDrawer.setMaxPanelHeight(maxPanelTotalH, manualPinned = false)
                if (::boardEditor.isInitialized) boardEditor.setMaxPanelHeight(maxPanelTotalH, manualPinned = false)
            }
        } else if (!anySubPanelOpen && prePanelParkedY != null) {
            val restoredY = prePanelParkedY!!
            prePanelParkedY = null
            controlParams.y = restoredY
        }

        controlRoot.post {
            val w = controlRoot.width
            val h = controlRoot.height
            if (w <= 0 || h <= 0) return@post
            val postCeilingY = computeTeamAvatarSafeCeilingPx()
            val postSubOpen = hasAnyExpandedSubPanel()
            val panelsBottomInRoot = currentPanelsBottomInRoot()
            val manualActive = settings.floatingPanelHeightDpFor(settings.activeGameProfile) > 0 && (tuningDrawerOpen || boardEditorMode)

            // Closed-loop guarantee when using automatic height (before manual drag override):
            if (!manualActive && toolbarExpanded && (tuningDrawerOpen || boardEditorMode)) {
                val minPossibleBottom = topSafe + panelsBottomInRoot
                if (minPossibleBottom > postCeilingY) {
                    val overshoot = minPossibleBottom - postCeilingY + dp(2)
                    val curDrawerH = if (tuningDrawerOpen) tuningDrawer.rootView.height else boardEditor.rootView.height
                    val shrunkH = (curDrawerH - overshoot).coerceAtLeast(dp(96))
                    if (tuningDrawerOpen) tuningDrawer.setMaxPanelHeight(shrunkH, manualPinned = false)
                    if (boardEditorMode) boardEditor.setMaxPanelHeight(shrunkH, manualPinned = false)
                }
            }

            val maxX = (screenW - w).coerceAtLeast(0)
            val screenMaxY = (screenH - h).coerceAtLeast(0)
            val maxY = if (postSubOpen && !manualActive) {
                minOf(screenMaxY, (postCeilingY - panelsBottomInRoot).coerceAtLeast(topSafe))
            } else {
                screenMaxY
            }
            val desiredX = if (anchorRightEdgePx != null && settings.floatingBarDockRightFor(settings.activeGameProfile)) {
                anchorRightEdgePx - w
            } else {
                controlParams.x
            }
            val clampedX = desiredX.coerceIn(0, maxX)
            val clampedY = controlParams.y.coerceIn(if (postSubOpen) topSafe else 0, maxY)
            if (clampedX != controlParams.x || clampedY != controlParams.y) {
                controlParams.x = clampedX
                controlParams.y = clampedY
                try {
                    windowManager.updateViewLayout(controlRoot, controlParams)
                } catch (_: Exception) {
                }
            }
        }
    }

    private fun overlapsBoard(geom: BoardGeometry): Boolean {
        val barBottom = controlParams.y + controlRoot.height.coerceAtLeast(dp(56))
        return barBottom > (geom.topPx - dp(16))
    }

    private fun setControlBarTouchable(touchable: Boolean) {
        val nextFlags = if (touchable) {
            controlParams.flags and WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE.inv()
        } else {
            controlParams.flags or WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE
        }
        if (nextFlags != controlParams.flags) {
            controlParams.flags = nextFlags
            try {
                windowManager.updateViewLayout(controlRoot, controlParams)
            } catch (_: Exception) {
            }
        }
    }

    private fun showOverlayHelpPopup(title: String, body: String) {
        dismissOverlayHelpPopup()
        val p = palette
        val scrim = FrameLayout(this).apply {
            setBackgroundColor(Color.argb(145, 0, 0, 0))
            setOnClickListener { dismissOverlayHelpPopup() }
        }
        val cardW = (screenW * 0.88f).toInt().coerceAtMost(dp(380))
        val topSafe = getTopSafeInsetPx()
        val ceilingY = computeTeamAvatarSafeCeilingPx()
        val availAboveAvatar = (ceilingY - topSafe - dp(16)).coerceAtLeast(dp(140))
        val maxBodyH = (availAboveAvatar - dp(86)).coerceAtLeast(dp(80))
        val cardBg = Color.argb(252, Color.red(p.containerBg), Color.green(p.containerBg), Color.blue(p.containerBg))
        val card = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            background = roundedBg(cardBg, dp(14).toFloat(), p.primary)
            setPadding(dp(12), dp(10), dp(12), dp(10))
            isClickable = true
            layoutParams = FrameLayout.LayoutParams(cardW, FrameLayout.LayoutParams.WRAP_CONTENT).apply {
                gravity = Gravity.TOP or Gravity.CENTER_HORIZONTAL
                topMargin = topSafe + dp(8)
            }
        }
        val hdr = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            layoutParams = LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT).apply {
                bottomMargin = dp(8)
            }
        }
        hdr.addView(TextView(this).apply {
            text = title
            textSize = 13f
            typeface = Typeface.DEFAULT_BOLD
            setTextColor(p.primary)
            layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f).apply {
                marginEnd = dp(8)
            }
        })
        hdr.addView(makeChipBtn("✕", minW = 24, padH = 6, marginEndDp = 0) { dismissOverlayHelpPopup() }.also {
            styleChip(it, p.chipOffBg, p.onSurfaceVariant, p.chipOffStroke)
        })
        card.addView(hdr)

        val bodyScroll = android.widget.ScrollView(this).apply {
            isVerticalScrollBarEnabled = true
            layoutParams = LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT)
        }
        bodyScroll.addView(TextView(this).apply {
            text = body
            textSize = 11f
            setLineSpacing(0f, 1.22f)
            setTextColor(p.onSurface)
            maxHeight = maxBodyH
        })
        card.addView(bodyScroll)

        val footer = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.END
            layoutParams = LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT).apply {
                topMargin = dp(10)
            }
        }
        footer.addView(makeChipBtn(lctx.getString(R.string.btn_got_it), minW = 54, padH = 10, marginEndDp = 0) {
            dismissOverlayHelpPopup()
        }.also {
            styleChip(it, p.primary, p.onPrimary, null)
        })
        card.addView(footer)
        scrim.addView(card)

        val lp = WindowManager.LayoutParams(
            WindowManager.LayoutParams.MATCH_PARENT,
            WindowManager.LayoutParams.MATCH_PARENT,
            WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN,
            PixelFormat.TRANSLUCENT
        ).apply {
            gravity = Gravity.CENTER
        }
        runCatching {
            windowManager.addView(scrim, lp)
            helpOverlayRoot = scrim
        }
    }

    private fun dismissOverlayHelpPopup() {
        val existing = helpOverlayRoot ?: return
        helpOverlayRoot = null
        runCatching { windowManager.removeView(existing) }
    }

    private fun removeOverlayViews() {
        dismissOverlayHelpPopup()
        val views = buildList {
            add(pathOverlayView)
            add(controlRoot)
            if (::hudBannerPill.isInitialized) add(hudBannerPill)
        }
        views.forEach { v ->
            try {
                windowManager.removeView(v)
            } catch (_: Exception) {
            }
        }
    }

    private fun makeChipBtn(
        label: String,
        minW: Int = 24,
        padH: Int = 5,
        marginEndDp: Int = 2,
        onClick: () -> Unit
    ): TextView {
        return TextView(this).apply {
            text = label
            textSize = 10f
            setSingleLine(true)
            gravity = Gravity.CENTER
            minWidth = dp(minW)
            typeface = Typeface.DEFAULT_BOLD
            setPadding(dp(padH), dp(3), dp(padH), dp(3))
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT,
                dp(24)
            ).apply {
                marginEnd = dp(marginEndDp)
            }
            setOnClickListener { onClick() }
        }
    }

    private fun circleBg(color: Int, strokeColor: Int) = GradientDrawable().apply {
        shape = GradientDrawable.OVAL
        setColor(color)
        setStroke(dp(1) + 1, strokeColor)
    }

    private fun roundedBg(color: Int, radius: Float, strokeColor: Int?) = GradientDrawable().apply {
        shape = GradientDrawable.RECTANGLE
        cornerRadius = radius
        setColor(color)
        if (strokeColor != null) setStroke(dp(1), strokeColor)
    }

    private fun dp(v: Int): Int = (v * resources.displayMetrics.density).toInt()

    private fun computeHudFloatingY(): Int {
        // Sit calmly in the neutral open strip right above the Team Avatar / Enemy Skill Popup top rim (~37% screenH):
        //  - 100% decoupled from controlRoot / panelsColumn (activeShieldScroll & summaryStrip NEVER move 1px!)
        //  - Above the Enemy Skill Popup card (never covers skill text) & above the 6x5 board
        //  - Below Enemy CD/Status icons & top floating bar
        val ceiling = computeTeamAvatarSafeCeilingPx()
        val minBelowTopUi = getTopSafeInsetPx() + dp(96)
        return (ceiling - dp(34)).coerceAtLeast(minBelowTopUi)
    }

    private fun updateHudFloatingPosition() {
        if (!::hudBannerPill.isInitialized || !::hudWindowParams.isInitialized || !hudBannerPill.isAttachedToWindow) return
        val nextY = computeHudFloatingY()
        if (hudWindowParams.y != nextY) {
            hudWindowParams.y = nextY
            runCatching { windowManager.updateViewLayout(hudBannerPill, hudWindowParams) }
        }
    }

    private fun styleHudPill(accentOverride: Int? = null) {
        if (!::hudBannerPill.isInitialized || !::palette.isInitialized) return
        val p = palette
        val bg = Color.argb(244, Color.red(p.containerBg), Color.green(p.containerBg), Color.blue(p.containerBg))
        hudBannerPill.setTextColor(p.onSurface)
        hudBannerPill.background = roundedBg(bg, dp(12).toFloat(), accentOverride ?: p.primary)
    }

    private fun hideHudBannerImmediate() {
        hudBannerHideJob?.cancel()
        hudBannerHideJob = null
        hudPersistentActive = false
        val hideOnMain: () -> Unit = {
            if (::hudBannerPill.isInitialized) {
                hudBannerPill.animate().cancel()
                hudBannerPill.alpha = 0f
                hudBannerPill.visibility = View.GONE
            }
        }
        if (android.os.Looper.myLooper() == android.os.Looper.getMainLooper()) {
            hideOnMain()
        } else {
            serviceScope.launch(Dispatchers.Main) { hideOnMain() }
        }
    }

    private fun showPersistentHud(msg: String) {
        if (msg.isBlank()) return
        val render: () -> Unit = {
            if (::hudBannerPill.isInitialized && hudBannerPill.isAttachedToWindow) {
                hudBannerHideJob?.cancel()
                hudBannerHideJob = null
                hudPersistentActive = true
                styleHudPill(if (::palette.isInitialized) palette.tertiary else null)
                updateHudFloatingPosition()
                hudBannerPill.animate().cancel()
                hudBannerPill.text = msg
                if (hudBannerPill.visibility != View.VISIBLE) {
                    hudBannerPill.alpha = 0f
                    hudBannerPill.visibility = View.VISIBLE
                    hudBannerPill.animate().alpha(1f).setDuration(100L).start()
                } else {
                    hudBannerPill.alpha = 1f
                }
            }
        }
        if (android.os.Looper.myLooper() == android.os.Looper.getMainLooper()) {
            render()
        } else {
            serviceScope.launch(Dispatchers.Main) { render() }
        }
    }

    private fun hidePersistentHudIfActive() {
        if (!hudPersistentActive) return
        hudPersistentActive = false
        val fadeOut: () -> Unit = {
            if (::hudBannerPill.isInitialized && hudBannerPill.visibility == View.VISIBLE) {
                hudBannerPill.animate().cancel()
                hudBannerPill.animate()
                    .alpha(0f)
                    .setDuration(150L)
                    .withEndAction {
                        if (!hudPersistentActive && ::hudBannerPill.isInitialized) {
                            hudBannerPill.visibility = View.GONE
                        }
                    }
                    .start()
            }
        }
        if (android.os.Looper.myLooper() == android.os.Looper.getMainLooper()) {
            fadeOut()
        } else {
            serviceScope.launch(Dispatchers.Main) { fadeOut() }
        }
    }

    private fun toast(msg: String, durationMs: Long = 2200L) {
        if (msg.isBlank()) return
        val showInHud: () -> Unit = {
            if (::hudBannerPill.isInitialized && hudBannerPill.isAttachedToWindow) {
                hudBannerHideJob?.cancel()
                hudPersistentActive = false
                styleHudPill()
                updateHudFloatingPosition()
                hudBannerPill.animate().cancel()
                hudBannerPill.text = msg
                if (hudBannerPill.visibility != View.VISIBLE) {
                    hudBannerPill.alpha = 0f
                    hudBannerPill.visibility = View.VISIBLE
                    hudBannerPill.animate().alpha(1f).setDuration(110L).start()
                } else {
                    hudBannerPill.alpha = 1f
                }
                hudBannerHideJob = serviceScope.launch {
                    delay(durationMs)
                    if (!hudPersistentActive && ::hudBannerPill.isInitialized) {
                        hudBannerPill.animate().cancel()
                        hudBannerPill.animate()
                            .alpha(0f)
                            .setDuration(180L)
                            .withEndAction {
                                if (!hudPersistentActive && ::hudBannerPill.isInitialized) {
                                    hudBannerPill.visibility = View.GONE
                                }
                            }
                            .start()
                    }
                }
            } else {
                Toast.makeText(applicationContext, msg, Toast.LENGTH_SHORT).show()
            }
        }
        if (android.os.Looper.myLooper() == android.os.Looper.getMainLooper()) {
            showInHud()
        } else {
            serviceScope.launch(Dispatchers.Main) { showInHud() }
        }
    }

    private fun createNotificationChannel() {
        val nm = getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        val channel = NotificationChannel(
            CHANNEL_ID,
            "AutoDora-NEXT 悬浮助手服务",
            NotificationManager.IMPORTANCE_LOW
        ).apply { setShowBadge(false) }
        nm.createNotificationChannel(channel)
    }

    companion object {
        private const val TAG = "OverlayService"
        private const val CHANNEL_ID = "autodora_overlay_service"
        private const val NOTIFICATION_ID = 20262
        const val ACTION_START = "com.autodora.next.overlay.START"
        const val ACTION_STOP = "com.autodora.next.overlay.STOP"

        fun start(context: Context) {
            val intent = Intent(context, OverlayControllerService::class.java).apply { action = ACTION_START }
            context.startForegroundService(intent)
        }

        fun stop(context: Context) {
            val intent = Intent(context, OverlayControllerService::class.java).apply { action = ACTION_STOP }
            context.startService(intent)
        }
    }
}
