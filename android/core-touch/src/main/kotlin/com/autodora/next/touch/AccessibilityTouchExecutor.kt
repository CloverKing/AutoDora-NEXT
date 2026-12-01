package com.autodora.next.touch

import com.autodora.next.model.BoardGeometry
import com.autodora.next.model.CellCoord
import com.autodora.next.model.SolutionPath
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow

class AccessibilityTouchExecutor : TouchExecutor {
    override val engineName: String = "AccessibilityService (No-Root)"
    override val isAvailable: StateFlow<Boolean> = AccessibilityServiceBridge.isConnected

    override suspend fun executePath(
        solution: SolutionPath,
        geometry: BoardGeometry,
        config: SwipeConfig
    ): TouchExecutionResult {
        val service = AccessibilityServiceBridge.current()
            ?: return TouchExecutionResult.Failed("无障碍服务未连接，请在系统设置中启用 AutoDora-NEXT 无障碍服务")
        val segments = PathInterpolator.buildSegments(solution, geometry, config)
        if (config.primeStartTapBeforeSwipe && segments.isNotEmpty()) {
            val startPt = segments.first().points.first()
            // Clean atomic tap strictly inside the start orb center (6px drift << 26px touchSlop):
            // transfers focus to UnityPlayerActivity and synchronizes Unity InputSystem's pointer
            // onto `起` with real integer-pixel ACTION_MOVE ticks, zero orb swap, and full drop settle!
            service.dispatchTap(
                x = startPt.x,
                y = startPt.y,
                holdMs = PathInterpolator.PRIME_TAP_HOLD_MS,
                driftPx = PathInterpolator.PRIME_TAP_DRIFT_PX
            )
            delay(PathInterpolator.PRIME_TAP_SETTLE_MS)
        }
        return service.dispatchChainedSegments(segments)
    }

    override suspend fun executeHoldAndReplan(
        startCell: CellCoord,
        geometry: BoardGeometry,
        trigger: HoldReplanTrigger,
        nudgeTarget: CellCoord?,
        revealDelayMs: Long,
        maxHoldWaitMs: Long,
        config: SwipeConfig,
        onBoardRevealed: suspend (heldCell: CellCoord) -> SolutionPath?
    ): TouchExecutionResult {
        val service = AccessibilityServiceBridge.current()
            ?: return TouchExecutionResult.Failed("无障碍服务未连接，请在系统设置中启用 AutoDora-NEXT 无障碍服务")
        return service.dispatchHoldAndReplan(
            startCell = startCell,
            geometry = geometry,
            trigger = trigger,
            nudgeTarget = nudgeTarget,
            revealDelayMs = revealDelayMs,
            maxHoldWaitMs = maxHoldWaitMs,
            config = config,
            onBoardRevealed = onBoardRevealed
        )
    }

    override suspend fun performTap(x: Float, y: Float, holdMs: Long): Boolean {
        val service = AccessibilityServiceBridge.current() ?: return false
        return service.dispatchTap(x, y, holdMs)
    }

    override suspend fun performSwipe(x1: Float, y1: Float, x2: Float, y2: Float, durationMs: Long): Boolean {
        val service = AccessibilityServiceBridge.current() ?: return false
        return service.dispatchSwipe(x1, y1, x2, y2, durationMs)
    }

    override fun emergencyStop() {
        AccessibilityServiceBridge.current()?.requestEmergencyStop()
    }
}

/**
 * Reserved Phase 4 Shizuku touch executor slot (implements identical TouchExecutor contract).
 */
class ShizukuTouchExecutor : TouchExecutor {
    override val engineName: String = "Shizuku (Phase 4 Reserved)"
    override val isAvailable: StateFlow<Boolean> = MutableStateFlow(false)

    override suspend fun executePath(
        solution: SolutionPath,
        geometry: BoardGeometry,
        config: SwipeConfig
    ): TouchExecutionResult {
        return TouchExecutionResult.Failed("Shizuku 触控引擎将在 Phase 4 接入，请先使用无障碍引擎")
    }

    override suspend fun executeHoldAndReplan(
        startCell: CellCoord,
        geometry: BoardGeometry,
        trigger: HoldReplanTrigger,
        nudgeTarget: CellCoord?,
        revealDelayMs: Long,
        maxHoldWaitMs: Long,
        config: SwipeConfig,
        onBoardRevealed: suspend (heldCell: CellCoord) -> SolutionPath?
    ): TouchExecutionResult {
        return TouchExecutionResult.Failed("Shizuku 触控引擎将在 Phase 4 接入，请先使用无障碍引擎")
    }

    override suspend fun performTap(x: Float, y: Float, holdMs: Long): Boolean = false
    override suspend fun performSwipe(x1: Float, y1: Float, x2: Float, y2: Float, durationMs: Long): Boolean = false

    override fun emergencyStop() = Unit
}
