package com.autodora.next.touch

import com.autodora.next.model.BoardGeometry
import com.autodora.next.model.CellCoord
import com.autodora.next.model.SolutionPath
import kotlinx.coroutines.flow.StateFlow

enum class HoldReplanTrigger {
    HOLD_IN_PLACE,        // 按住不动触发 (部分风化‧转 / 烟雾)
    NUDGE_ONE_CELL_HOLD   // 按住微移1格触发并继续按住不松手 (问号‧转等需起手移动才翻转显形的关卡)
}

/**
 * Single source of truth for swipe speed presets shared 1-to-1 between DashboardScreen and OverlayTuningDrawer.
 * 6 tiers corresponding to 2s / 3s / 4s / 5s / 6s / 7s target turn-time budgets (fastest Crimson -> steadiest Emerald).
 */
enum class SwipeSpeedPreset(val label: String, val compactLabel: String, val stepDurationMs: Long) {
    TURBO_2S("极速 2s", "极速2s", 24L),
    FAST_3S("快转 3s", "快转3s", 38L),
    BRISK_4S("敏捷 4s", "敏捷4s", 52L),
    STANDARD("标准 5s", "标准5s", 68L),
    SMOOTH_6S("舒缓 6s", "舒缓6s", 82L),
    STEADY("稳健 7s", "稳健7s", 95L);

    fun next(): SwipeSpeedPreset = entries[(ordinal + 1) % entries.size]

    companion object {
        fun fromStepDurationMs(ms: Long): SwipeSpeedPreset =
            entries.minByOrNull { kotlin.math.abs(it.stepDurationMs - ms) } ?: STANDARD
    }
}

/**
 * Selectable No-Root touch dispatch strategy for Puzzle & Dragons 0 (`jp.gungho.hangerss` Unity InputSystem):
 *  - [CHAINED_SMOOTH]: Default recommended. Smooth monotonic lead-in (`8px` strictly along move 0, zero 180° zig-zags) +
 *    chunked `<=18`-step `continueStroke` segments + pre-swipe in-cell focus prime tap (`6px / 85ms`, `<< touchSlop`).
 *    Prevents 4s–7s monolithic Binder strokes that trigger Android 17 / HyperOS `InputDispatcher: dropping inconsistent event`.
 *  - [SINGLE_ATOMIC_SMOOTH]: Single `willContinue=false` continuous stroke with zero `continueStroke()` IPC gaps and
 *    smooth monotonic entry/exit (zero zig-zag reversals). Ideal for compact <=52-step routes.
 *  - [DIRECT_NO_PRIME]: Smooth chunked segments without the pre-swipe focus tap (fastest start when zero-occlusion
 *    overlay hiding alone transfers focus cleanly).
 */
enum class Pad0TouchMode {
    CHAINED_SMOOTH,
    SINGLE_ATOMIC_SMOOTH,
    DIRECT_NO_PRIME;

    companion object {
        fun fromOrdinalSafe(ord: Int?): Pad0TouchMode =
            entries.getOrNull(ord ?: 0) ?: CHAINED_SMOOTH
    }
}

/**
 * Dual-engine touch execution policy:
 *  - [AUTO_PREFER_SHIZUKU]: Default recommended. Automatically uses Shizuku hardware-source (`deviceId`)
 *    120 Hz injection whenever Shizuku is running & authorized, and seamlessly falls back to Android
 *    AccessibilityService otherwise.
 *  - [ACCESSIBILITY]: Force pure Android AccessibilityService (`dispatchGesture`).
 *  - [SHIZUKU]: Force Shizuku hardware-source injection (`InputManagerGlobal` / `InputManager`).
 */
enum class TouchEngineMode {
    AUTO_PREFER_SHIZUKU,
    ACCESSIBILITY,
    SHIZUKU;

    companion object {
        fun fromOrdinalSafe(ord: Int?): TouchEngineMode =
            entries.getOrNull(ord ?: 0) ?: AUTO_PREFER_SHIZUKU
    }
}

enum class ActiveTouchBackend {
    SHIZUKU,
    ACCESSIBILITY,
    NONE
}

data class SwipeConfig(
    val stepDurationMs: Long = SwipeSpeedPreset.STANDARD.stepDurationMs,
    val diagonalSpeedFactor: Float = 0.68f, // Brisk 45° corner crossing prevents orthogonal neighbor bounce
    val startHoldMs: Long = 55L,           // Grab hold at starting orb before moving
    val endHoldMs: Long = 45L,             // Settle hold at destination orb before lifting finger
    val humanMode: Boolean = false,        // Subtle humanized micro-jitter & speed variance
    val maxStepsPerSegment: Int = 14,      // Safe StrokeDescription chaining chunk size
    val invertX: Boolean = false,          // 颠倒操控: 左右镜像划屏
    val invertY: Boolean = false,          // 颠倒操控: 上下镜像划屏
    val singleAtomicStroke: Boolean = false,       // P&D 0 Unity InputSystem: 1 atomic willContinue=false stroke
    val primeStartTapBeforeSwipe: Boolean = false, // P&D 0 Unity focus+cursor alignment tap at start orb (<=6px, zero orb swap)
    val startHoldLeadPx: Float = 0.5f,             // Monotonic grab lead-in strictly along move[0] (TOS=0.5px; P&D 0=8px)
    val safeEdgeMarginPx: Float = 0f,              // HyperOS GestureStubLeft/Right horizontal guard (px); 0 = disabled
    val safeBottomInsetPx: Float = 0f,             // HyperOS bottom Delay-Region vertical guard (px); 0 = disabled
    val screenWidthPx: Int = 0,                    // Physical screen width for safe-edge clamping
    val screenHeightPx: Int = 0,                   // Physical screen height for safe-bottom clamping
    val parkPointerBottomLeftAfterSwipe: Boolean = false // P&D 0 Accessibility: park virtual deviceId=-1 at bottom-left margin after swipe
) {
    companion object {
        val TURBO_2S_STEP_MS = SwipeSpeedPreset.TURBO_2S.stepDurationMs
        val FAST_3S_STEP_MS = SwipeSpeedPreset.FAST_3S.stepDurationMs
        val NORMAL_STEP_MS = SwipeSpeedPreset.STANDARD.stepDurationMs
        val SAFE_STEP_MS = SwipeSpeedPreset.STEADY.stepDurationMs
    }
}

sealed class TouchExecutionResult {
    data class Success(val segmentsDispatched: Int, val elapsedMs: Long) : TouchExecutionResult()
    data object Cancelled : TouchExecutionResult()
    data class Failed(val reason: String) : TouchExecutionResult()
}

/**
 * Abstract no-root dual-engine touch execution contract:
 *  - [AccessibilityTouchExecutor]: Android AccessibilityService `dispatchGesture` + `willContinue`
 *  - [com.autodora.next.touch.shizuku.ShizukuTouchExecutor]: Shizuku hardware-source (`deviceId`) 120 Hz injection
 *  - [DualEngineTouchExecutor]: Unified router dynamically selecting the best active backend
 */
interface TouchExecutor {
    val engineName: String
    val isAvailable: StateFlow<Boolean>

    suspend fun executePath(
        solution: SolutionPath,
        geometry: BoardGeometry,
        config: SwipeConfig = SwipeConfig()
    ): TouchExecutionResult

    /**
     * Executes pre-built [StrokeSegment] sequences (used by P&D 0 Roulette Extraction + Solve chains).
     */
    suspend fun executeSegments(
        segments: List<StrokeSegment>,
        geometry: BoardGeometry,
        config: SwipeConfig = SwipeConfig()
    ): TouchExecutionResult

    /**
     * No-Root Hold-and-Replan (问号‧转 / 风化‧转 / 烟雾):
     * Presses and holds [startCell] (optionally nudging to [nudgeTarget]) via continuous willContinue=true
     * micro-heartbeat strokes without lifting the finger, invokes [onBoardRevealed] after [revealDelayMs],
     * and seamlessly continues swiping the freshly solved path from the held finger!
     */
    suspend fun executeHoldAndReplan(
        startCell: CellCoord,
        geometry: BoardGeometry,
        trigger: HoldReplanTrigger = HoldReplanTrigger.HOLD_IN_PLACE,
        nudgeTarget: CellCoord? = null,
        revealDelayMs: Long = 360L,
        maxHoldWaitMs: Long = 2400L,
        config: SwipeConfig = SwipeConfig(),
        onBoardRevealed: suspend (heldCell: CellCoord) -> SolutionPath?
    ): TouchExecutionResult

    /**
     * P&D 0 Blind-Board Sweep-Hold-and-Replan (全黑版 / 暗闇一笔破黑按住续解):
     * Sweeps along [sweepPath] WITHOUT lifting the finger to reveal all blind orbs, holds smoothly at the
     * sweep endpoint while [onBoardRevealed] captures & solves the newly revealed board from that exact cell,
     * and seamlessly continues dragging along the returned [SolutionPath] in the SAME turn!
     */
    suspend fun executeSweepHoldAndReplan(
        sweepPath: SolutionPath,
        geometry: BoardGeometry,
        revealDelayMs: Long = 95L,
        maxHoldWaitMs: Long = 1600L,
        sweepConfig: SwipeConfig = SwipeConfig(),
        continuationConfig: SwipeConfig = SwipeConfig(),
        onBoardRevealed: suspend (heldCell: CellCoord) -> SolutionPath?
    ): TouchExecutionResult = executePath(sweepPath, geometry, sweepConfig)

    /**
     * Single screen tap (used by automatic Gear -> Stage Info -> Expand skill triangles -> Close pipeline).
     */
    suspend fun performTap(x: Float, y: Float, holdMs: Long = 36L): Boolean

    /**
     * Straight screen swipe (used to scroll long enemy skill cards inside Stage Info).
     */
    suspend fun performSwipe(x1: Float, y1: Float, x2: Float, y2: Float, durationMs: Long = 260L): Boolean

    fun emergencyStop()
}
