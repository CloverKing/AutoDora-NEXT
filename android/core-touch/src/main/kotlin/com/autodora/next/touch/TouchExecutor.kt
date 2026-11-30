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

data class SwipeConfig(
    val stepDurationMs: Long = SwipeSpeedPreset.STANDARD.stepDurationMs,
    val diagonalSpeedFactor: Float = 0.68f, // Brisk 45° corner crossing prevents orthogonal neighbor bounce
    val startHoldMs: Long = 55L,           // Grab hold at starting orb before moving
    val endHoldMs: Long = 45L,             // Settle hold at destination orb before lifting finger
    val humanMode: Boolean = false,        // Subtle humanized micro-jitter & speed variance
    val maxStepsPerSegment: Int = 14,      // Safe StrokeDescription chaining chunk size
    val invertX: Boolean = false,          // 颠倒操控: 左右镜像划屏
    val invertY: Boolean = false,          // 颠倒操控: 上下镜像划屏
    val singleAtomicStroke: Boolean = false,       // P&D 0 Unity InputSystem: 1 atomic willContinue=false stroke (zero continueStroke IPC drops/stuck pointers!)
    val primeStartTapBeforeSwipe: Boolean = false  // P&D 0 Unity focus+cursor alignment tap at start orb (zero orb swap, fixes first-run ignore & stale cursor!)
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
 * Abstract no-root touch execution engine:
 *  - Default: AccessibilityTouchExecutor (Android AccessibilityService dispatchGesture + willContinue)
 *  - Future:  ShizukuTouchExecutor (wireless ADB privileged input injection)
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
     * Single screen tap (used by automatic Gear -> Stage Info -> Expand skill triangles -> Close pipeline).
     */
    suspend fun performTap(x: Float, y: Float, holdMs: Long = 36L): Boolean

    /**
     * Straight screen swipe (used to scroll long enemy skill cards inside Stage Info).
     */
    suspend fun performSwipe(x1: Float, y1: Float, x2: Float, y2: Float, durationMs: Long = 260L): Boolean

    fun emergencyStop()
}
