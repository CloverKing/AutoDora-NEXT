package com.autodora.next.touch

import android.util.Log
import com.autodora.next.model.BoardGeometry
import com.autodora.next.model.CellCoord
import com.autodora.next.model.SolutionPath
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.StateFlow

class AccessibilityTouchExecutor : TouchExecutor {
    override val engineName: String = "AccessibilityService (No-Root)"
    override val isAvailable: StateFlow<Boolean> = AccessibilityServiceBridge.isConnected

    override suspend fun executePath(
        solution: SolutionPath,
        geometry: BoardGeometry,
        config: SwipeConfig
    ): TouchExecutionResult {
        val segments = PathInterpolator.buildSegments(solution, geometry, config)
        return executeSegments(segments, geometry, config)
    }

    override suspend fun executeSegments(
        segments: List<StrokeSegment>,
        geometry: BoardGeometry,
        config: SwipeConfig
    ): TouchExecutionResult {
        val service = AccessibilityServiceBridge.current()
            ?: return TouchExecutionResult.Failed("无障碍服务未连接，请在系统设置中启用 AutoDora-NEXT 无障碍服务")
        if (segments.isEmpty()) {
            return TouchExecutionResult.Failed("Empty stroke segments")
        }
        if (config.primeStartTapBeforeSwipe) {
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
        val result = service.dispatchChainedSegments(segments)
        if (result is TouchExecutionResult.Success && config.parkPointerBottomLeftAfterSwipe) {
            val parkPt = PathInterpolator.computeBottomLeftParkPoint(
                geometry = geometry,
                screenWidthPx = config.screenWidthPx,
                screenHeightPx = config.screenHeightPx,
                safeEdgeMarginPx = config.safeEdgeMarginPx,
                safeBottomInsetPx = config.safeBottomInsetPx
            )
            if (parkPt != null) {
                delay(PathInterpolator.BOTTOM_LEFT_PARK_SETTLE_DELAY_MS)
                val parked = service.dispatchTap(
                    x = parkPt.x,
                    y = parkPt.y,
                    holdMs = PathInterpolator.BOTTOM_LEFT_PARK_HOLD_MS,
                    driftPx = PathInterpolator.BOTTOM_LEFT_PARK_DRIFT_PX
                )
                Log.i(TAG, "ZeroPark bottom-left tap (${parkPt.x.toInt()},${parkPt.y.toInt()}) ok=$parked")
            }
        }
        return result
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

    override suspend fun executeSweepHoldAndReplan(
        sweepPath: SolutionPath,
        geometry: BoardGeometry,
        revealDelayMs: Long,
        maxHoldWaitMs: Long,
        sweepConfig: SwipeConfig,
        continuationConfig: SwipeConfig,
        onBoardRevealed: suspend (heldCell: CellCoord) -> SolutionPath?
    ): TouchExecutionResult {
        val service = AccessibilityServiceBridge.current()
            ?: return TouchExecutionResult.Failed("无障碍服务未连接，请在系统设置中启用 AutoDora-NEXT 无障碍服务")
        if (sweepConfig.primeStartTapBeforeSwipe && sweepPath.waypoints.isNotEmpty()) {
            val first = sweepPath.waypoints.first()
            service.dispatchTap(
                x = geometry.cellCenterX(first.col),
                y = geometry.cellCenterY(first.row),
                holdMs = PathInterpolator.PRIME_TAP_HOLD_MS,
                driftPx = PathInterpolator.PRIME_TAP_DRIFT_PX
            )
            delay(PathInterpolator.PRIME_TAP_SETTLE_MS)
        }
        val result = service.dispatchSweepHoldAndReplan(
            sweepPath = sweepPath,
            geometry = geometry,
            revealDelayMs = revealDelayMs,
            maxHoldWaitMs = maxHoldWaitMs,
            sweepConfig = sweepConfig,
            continuationConfig = continuationConfig,
            onBoardRevealed = onBoardRevealed
        )
        if (result is TouchExecutionResult.Success && continuationConfig.parkPointerBottomLeftAfterSwipe) {
            val parkPt = PathInterpolator.computeBottomLeftParkPoint(
                geometry = geometry,
                screenWidthPx = continuationConfig.screenWidthPx,
                screenHeightPx = continuationConfig.screenHeightPx,
                safeEdgeMarginPx = continuationConfig.safeEdgeMarginPx,
                safeBottomInsetPx = continuationConfig.safeBottomInsetPx
            )
            if (parkPt != null) {
                delay(PathInterpolator.BOTTOM_LEFT_PARK_SETTLE_DELAY_MS)
                val parked = service.dispatchTap(
                    x = parkPt.x,
                    y = parkPt.y,
                    holdMs = PathInterpolator.BOTTOM_LEFT_PARK_HOLD_MS,
                    driftPx = PathInterpolator.BOTTOM_LEFT_PARK_DRIFT_PX
                )
                Log.i(TAG, "ZeroPark after SweepHoldReplan (${parkPt.x.toInt()},${parkPt.y.toInt()}) ok=$parked")
            }
        }
        return result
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

    companion object {
        private const val TAG = "AutoDoraA11yExec"
    }
}
