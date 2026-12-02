package com.autodora.next.touch.shizuku

import android.util.Log
import com.autodora.next.model.BoardGeometry
import com.autodora.next.model.CellCoord
import com.autodora.next.model.SolutionPath
import com.autodora.next.touch.HoldReplanTrigger
import com.autodora.next.touch.PathInterpolator
import com.autodora.next.touch.ScreenPoint
import com.autodora.next.touch.StrokeSegment
import com.autodora.next.touch.SwipeConfig
import com.autodora.next.touch.TouchExecutionResult
import com.autodora.next.touch.TouchExecutor
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.async
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.withContext
import java.util.concurrent.atomic.AtomicBoolean

/**
 * Shizuku 120 Hz Touch Executor (No-Root, UID 2000 shell / UID 0 root).
 *
 * Injects continuous zero-IPC-gap `ACTION_DOWN -> 120 Hz ACTION_MOVE -> ACTION_UP` streams via
 * `InputManagerGlobal` / `InputManager` (achieving +-2ms timing precision and zero Accessibility
 * `continueStroke()` stutter).
 *
 * Note on Android 14–17 AOSP `InputDispatcher::injectInputEvent`:
 * Even when a real touchscreen `deviceId` is passed on `MotionEvent`, unrooted `InputManager`
 * injection is normalized to `VIRTUAL_KEYBOARD_ID (-1)` by `system_server`. Therefore, when
 * [SwipeConfig.parkPointerBottomLeftAfterSwipe] is enabled (P&D 0), we also dispatch a tiny 18ms
 * bottom-left margin park tap after swipe lift so virtual `deviceId=-1` never hijacks subsequent
 * physical finger touches!
 */
class ShizukuTouchExecutor : TouchExecutor {

    private val cancelRequested = AtomicBoolean(false)

    override val engineName: String
        get() {
            val st = ShizukuBridge.status.value
            return if (st.isReadyForTouch && st.touchDeviceId > 0) {
                "Shizuku (deviceId=${st.touchDeviceId})"
            } else {
                "Shizuku (Hardware Input)"
            }
        }

    override val isAvailable: StateFlow<Boolean> = ShizukuBridge.isReady

    override suspend fun executePath(
        solution: SolutionPath,
        geometry: BoardGeometry,
        config: SwipeConfig
    ): TouchExecutionResult {
        // Use exact per-segment timing (grab hold, crisp 45° diagonals, settle hold), then sample
        // into ONE seamless zero-gap 120 Hz stream. Keep parkPointerBottomLeftAfterSwipe intact so
        // AOSP-normalized deviceId=-1 is parked cleanly after every P&D 0 swipe!
        val shizukuConfig = config.copy(
            singleAtomicStroke = false,
            primeStartTapBeforeSwipe = false
        )
        val segments = PathInterpolator.buildSegments(solution, geometry, shizukuConfig)
        return executeSegments(segments, geometry, shizukuConfig)
    }

    override suspend fun executeSegments(
        segments: List<StrokeSegment>,
        geometry: BoardGeometry,
        config: SwipeConfig
    ): TouchExecutionResult {
        val svc = ShizukuBridge.currentService()
            ?: return TouchExecutionResult.Failed("Shizuku 触控服务未连接，请先启动并授权 Shizuku")
        if (segments.isEmpty()) {
            return TouchExecutionResult.Failed("Empty stroke segments")
        }
        val sampled = ShizukuTrajectorySampler.sampleSegments(segments)
        if (sampled.pointCount == 0) {
            return TouchExecutionResult.Failed("Empty sampled trajectory")
        }

        cancelRequested.set(false)
        val tStart = System.currentTimeMillis()
        val devId = runCatching { svc.touchDeviceId }.getOrDefault(-1)
        Log.i(
            TAG,
            "Shizuku executeSegments: deviceId=$devId segs=${segments.size} samples=${sampled.pointCount} " +
                "plan=${sampled.totalDurationMs}ms (${sampled.xs.first().toInt()},${sampled.ys.first().toInt()})->" +
                "(${sampled.xs.last().toInt()},${sampled.ys.last().toInt()})"
        )

        val code = withContext(Dispatchers.IO) {
            runCatching {
                svc.executeTrajectory(sampled.xs, sampled.ys, sampled.timestampsMs)
            }.getOrElse { t ->
                Log.w(TAG, "Shizuku executeTrajectory remote exception", t)
                ShizukuInputProtocol.RESULT_INJECT_FAILED
            }
        }
        val elapsed = System.currentTimeMillis() - tStart
        Log.i(TAG, "Shizuku executeSegments done: code=$code elapsed=${elapsed}ms")
        if (code == ShizukuInputProtocol.RESULT_OK && config.parkPointerBottomLeftAfterSwipe) {
            performZeroPark(svc, geometry, config)
        }
        return mapProtocolResult(code, segments.size, elapsed)
    }

    private suspend fun performZeroPark(
        svc: IShizukuInputService,
        geometry: BoardGeometry,
        config: SwipeConfig
    ) {
        val parkPt = PathInterpolator.computeBottomLeftParkPoint(
            geometry = geometry,
            screenWidthPx = config.screenWidthPx,
            screenHeightPx = config.screenHeightPx,
            safeEdgeMarginPx = config.safeEdgeMarginPx,
            safeBottomInsetPx = config.safeBottomInsetPx
        ) ?: return
        delay(PathInterpolator.BOTTOM_LEFT_PARK_SETTLE_DELAY_MS)
        val parkSampled = ShizukuTrajectorySampler.sampleTap(
            x = parkPt.x,
            y = parkPt.y,
            holdMs = PathInterpolator.BOTTOM_LEFT_PARK_HOLD_MS,
            driftPx = PathInterpolator.BOTTOM_LEFT_PARK_DRIFT_PX
        )
        val parkCode = withContext(Dispatchers.IO) {
            runCatching {
                svc.executeTrajectory(parkSampled.xs, parkSampled.ys, parkSampled.timestampsMs)
            }.getOrDefault(ShizukuInputProtocol.RESULT_INJECT_FAILED)
        }
        Log.i(TAG, "Shizuku ZeroPark bottom-left tap (${parkPt.x.toInt()},${parkPt.y.toInt()}) code=$parkCode")
    }

    override suspend fun executeSweepHoldAndReplan(
        sweepPath: SolutionPath,
        geometry: BoardGeometry,
        revealDelayMs: Long,
        maxHoldWaitMs: Long,
        sweepConfig: SwipeConfig,
        continuationConfig: SwipeConfig,
        onBoardRevealed: suspend (heldCell: CellCoord) -> SolutionPath?
    ): TouchExecutionResult = coroutineScope {
        val svc = ShizukuBridge.currentService()
            ?: return@coroutineScope TouchExecutionResult.Failed("Shizuku 触控服务未连接，请先启动并授权 Shizuku")
        if (sweepPath.waypoints.isEmpty()) {
            return@coroutineScope TouchExecutionResult.Failed("Empty sweep path")
        }

        val sweepSegments = PathInterpolator.buildSweepSegmentsForHold(sweepPath, geometry, sweepConfig)
        val sweepSampled = ShizukuTrajectorySampler.sampleSegments(sweepSegments)
        if (sweepSampled.pointCount < 2) {
            return@coroutineScope TouchExecutionResult.Failed("Empty sampled sweep trajectory")
        }

        cancelRequested.set(false)
        val tStart = System.currentTimeMillis()
        val endCell = sweepPath.waypoints.last()
        val startPt = ScreenPoint(sweepSampled.xs.first(), sweepSampled.ys.first())
        val heldPt = ScreenPoint(sweepSampled.xs.last(), sweepSampled.ys.last())
        var curPt = startPt
        var pointerDown = false

        Log.i(
            TAG,
            "Shizuku SweepHoldReplan start: steps=${sweepPath.stepCount} endCell=$endCell " +
                "sweepPlan=${sweepSampled.totalDurationMs}ms samples=${sweepSampled.pointCount}"
        )

        try {
            val downCode = withContext(Dispatchers.IO) {
                runCatching { svc.pointerDown(startPt.x, startPt.y) }
                    .getOrDefault(ShizukuInputProtocol.RESULT_INJECT_FAILED)
            }
            if (downCode != ShizukuInputProtocol.RESULT_OK) {
                return@coroutineScope mapProtocolResult(downCode, 0, System.currentTimeMillis() - tStart)
            }
            pointerDown = true

            // 1. Continuous 120Hz blind sweep WITHOUT lifting finger (`liftAtEnd = false`)
            val sweepCode = withContext(Dispatchers.IO) {
                runCatching {
                    svc.continueTrajectory(sweepSampled.xs, sweepSampled.ys, sweepSampled.timestampsMs, false)
                }.getOrDefault(ShizukuInputProtocol.RESULT_INJECT_FAILED)
            }
            if (sweepCode != ShizukuInputProtocol.RESULT_OK) {
                pointerDown = false
                return@coroutineScope mapProtocolResult(sweepCode, 1, System.currentTimeMillis() - tStart)
            }
            curPt = heldPt

            // 2. Capture & solve the newly revealed full-color board while holding finger smoothly at endCell
            val replanDeferred = async(Dispatchers.Default) {
                if (revealDelayMs > 0L) {
                    delay(revealDelayMs.coerceIn(30L, 600L))
                }
                onBoardRevealed(endCell)
            }

            val effectiveWaitCapMs = maxHoldWaitMs.coerceIn(600L, 4000L)
            val deadline = System.currentTimeMillis() + revealDelayMs.coerceAtLeast(0L) + effectiveWaitCapMs
            var toggle = false
            var lastBeatMs = System.currentTimeMillis()
            while (!replanDeferred.isCompleted && !cancelRequested.get() && System.currentTimeMillis() < deadline) {
                val now = System.currentTimeMillis()
                if (now - lastBeatMs >= 100L) {
                    val nextPt = if (toggle) ScreenPoint(heldPt.x + 1.5f, heldPt.y) else ScreenPoint(heldPt.x - 1.5f, heldPt.y)
                    toggle = !toggle
                    val mvCode = withContext(Dispatchers.IO) {
                        runCatching { svc.pointerMove(nextPt.x, nextPt.y) }
                            .getOrDefault(ShizukuInputProtocol.RESULT_INJECT_FAILED)
                    }
                    if (mvCode != ShizukuInputProtocol.RESULT_OK) {
                        replanDeferred.cancel()
                        return@coroutineScope mapProtocolResult(mvCode, 1, System.currentTimeMillis() - tStart)
                    }
                    curPt = nextPt
                    lastBeatMs = now
                }
                delay(15L)
            }

            val solution = if (replanDeferred.isCompleted && !cancelRequested.get()) {
                runCatching { replanDeferred.await() }.getOrNull()
            } else {
                replanDeferred.cancel()
                null
            }

            if (cancelRequested.get()) {
                return@coroutineScope TouchExecutionResult.Cancelled
            }

            // If board didn't reveal (e.g. Super Blind) or solver found no further moves, cleanly lift after sweep!
            if (solution == null || solution.moves.isEmpty()) {
                withContext(Dispatchers.IO) {
                    runCatching { svc.pointerUp(curPt.x, curPt.y) }
                }
                pointerDown = false
                if (continuationConfig.parkPointerBottomLeftAfterSwipe) {
                    performZeroPark(svc, geometry, continuationConfig)
                }
                return@coroutineScope TouchExecutionResult.Success(sweepSegments.size, System.currentTimeMillis() - tStart)
            }

            // 3. Seamlessly continue dragging along the freshly solved high-combo path & lift cleanly!
            val contCfg = continuationConfig.copy(
                singleAtomicStroke = false,
                primeStartTapBeforeSwipe = false,
                parkPointerBottomLeftAfterSwipe = false
            )
            val contSegs = PathInterpolator.buildContinuationSegments(solution, geometry, contCfg, curPt)
            if (contSegs.isEmpty()) {
                withContext(Dispatchers.IO) {
                    runCatching { svc.pointerUp(curPt.x, curPt.y) }
                }
                pointerDown = false
                if (continuationConfig.parkPointerBottomLeftAfterSwipe) {
                    performZeroPark(svc, geometry, continuationConfig)
                }
                return@coroutineScope TouchExecutionResult.Success(sweepSegments.size, System.currentTimeMillis() - tStart)
            }

            val contSampled = ShizukuTrajectorySampler.sampleSegments(contSegs)
            Log.i(
                TAG,
                "Shizuku SweepHoldReplan continue: steps=${solution.stepCount} combo=${solution.totalCombo}C " +
                    "contPlan=${contSampled.totalDurationMs}ms totalElapsedSoFar=${System.currentTimeMillis() - tStart}ms"
            )
            val contCode = withContext(Dispatchers.IO) {
                runCatching {
                    svc.continueTrajectory(contSampled.xs, contSampled.ys, contSampled.timestampsMs, true)
                }.getOrDefault(ShizukuInputProtocol.RESULT_INJECT_FAILED)
            }
            pointerDown = false
            val elapsed = System.currentTimeMillis() - tStart
            if (contCode == ShizukuInputProtocol.RESULT_OK && continuationConfig.parkPointerBottomLeftAfterSwipe) {
                performZeroPark(svc, geometry, continuationConfig)
            }
            mapProtocolResult(contCode, sweepSegments.size + contSegs.size, elapsed)
        } finally {
            if (pointerDown) {
                withContext(Dispatchers.IO) {
                    runCatching { svc.pointerUp(curPt.x, curPt.y) }
                }
            }
        }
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
    ): TouchExecutionResult = coroutineScope {
        val svc = ShizukuBridge.currentService()
            ?: return@coroutineScope TouchExecutionResult.Failed("Shizuku 触控服务未连接，请先启动并授权 Shizuku")

        cancelRequested.set(false)
        val tStart = System.currentTimeMillis()
        val startPt = ScreenPoint(geometry.cellCenterX(startCell.col), geometry.cellCenterY(startCell.row))
        val effectiveNudgeCell = if (trigger == HoldReplanTrigger.NUDGE_ONE_CELL_HOLD && nudgeTarget != null) {
            nudgeTarget
        } else {
            startCell
        }
        val heldPt = ScreenPoint(
            geometry.cellCenterX(effectiveNudgeCell.col),
            geometry.cellCenterY(effectiveNudgeCell.row)
        )

        var curPt = startPt
        var pointerDown = false
        try {
            val downCode = withContext(Dispatchers.IO) {
                runCatching { svc.pointerDown(startPt.x, startPt.y) }
                    .getOrDefault(ShizukuInputProtocol.RESULT_INJECT_FAILED)
            }
            if (downCode != ShizukuInputProtocol.RESULT_OK) {
                return@coroutineScope mapProtocolResult(downCode, 0, System.currentTimeMillis() - tStart)
            }
            pointerDown = true

            if (effectiveNudgeCell != startCell) {
                val nudgeSeg = StrokeSegment(
                    points = listOf(startPt, heldPt),
                    durationMs = config.stepDurationMs.coerceIn(32L, 52L),
                    willContinue = true
                )
                val nudgeSampled = ShizukuTrajectorySampler.sampleSegments(listOf(nudgeSeg))
                val nudgeCode = withContext(Dispatchers.IO) {
                    runCatching {
                        svc.continueTrajectory(nudgeSampled.xs, nudgeSampled.ys, nudgeSampled.timestampsMs, false)
                    }.getOrDefault(ShizukuInputProtocol.RESULT_INJECT_FAILED)
                }
                if (nudgeCode != ShizukuInputProtocol.RESULT_OK) {
                    pointerDown = false
                    return@coroutineScope mapProtocolResult(nudgeCode, 1, System.currentTimeMillis() - tStart)
                }
                curPt = heldPt
            }

            val replanDeferred = async(Dispatchers.Default) {
                if (revealDelayMs > 0L) {
                    delay(revealDelayMs.coerceIn(20L, 1200L))
                }
                onBoardRevealed(effectiveNudgeCell)
            }

            // Calm micro-heartbeat while waiting for reveal + C++20 replan
            val effectiveWaitCapMs = maxHoldWaitMs.coerceIn(1800L, 6500L)
            val deadline = System.currentTimeMillis() + revealDelayMs.coerceAtLeast(0L) + effectiveWaitCapMs
            var toggle = false
            var lastBeatMs = System.currentTimeMillis()
            while (!replanDeferred.isCompleted && !cancelRequested.get() && System.currentTimeMillis() < deadline) {
                val now = System.currentTimeMillis()
                if (now - lastBeatMs >= 110L) {
                    val nextPt = if (toggle) ScreenPoint(heldPt.x + 1.5f, heldPt.y) else ScreenPoint(heldPt.x - 1.5f, heldPt.y)
                    toggle = !toggle
                    val mvCode = withContext(Dispatchers.IO) {
                        runCatching { svc.pointerMove(nextPt.x, nextPt.y) }
                            .getOrDefault(ShizukuInputProtocol.RESULT_INJECT_FAILED)
                    }
                    if (mvCode != ShizukuInputProtocol.RESULT_OK) {
                        replanDeferred.cancel()
                        return@coroutineScope mapProtocolResult(mvCode, 1, System.currentTimeMillis() - tStart)
                    }
                    curPt = nextPt
                    lastBeatMs = now
                }
                delay(20L)
            }

            val solution = if (replanDeferred.isCompleted && !cancelRequested.get()) {
                runCatching { replanDeferred.await() }.getOrNull()
            } else {
                replanDeferred.cancel()
                null
            }

            if (solution == null || cancelRequested.get()) {
                return@coroutineScope if (cancelRequested.get()) {
                    TouchExecutionResult.Cancelled
                } else {
                    TouchExecutionResult.Failed("重算未返回有效路线，已安全抬手")
                }
            }

            val contConfig = config.copy(
                singleAtomicStroke = false,
                primeStartTapBeforeSwipe = false,
                parkPointerBottomLeftAfterSwipe = false
            )
            val contSegs = PathInterpolator.buildContinuationSegments(solution, geometry, contConfig, curPt)
            if (contSegs.isEmpty()) {
                return@coroutineScope TouchExecutionResult.Success(1, System.currentTimeMillis() - tStart)
            }
            val sampled = ShizukuTrajectorySampler.sampleSegments(contSegs)
            val contCode = withContext(Dispatchers.IO) {
                runCatching {
                    svc.continueTrajectory(sampled.xs, sampled.ys, sampled.timestampsMs, true)
                }.getOrDefault(ShizukuInputProtocol.RESULT_INJECT_FAILED)
            }
            pointerDown = false
            mapProtocolResult(contCode, contSegs.size + 1, System.currentTimeMillis() - tStart)
        } finally {
            if (pointerDown) {
                withContext(Dispatchers.IO) {
                    runCatching { svc.pointerUp(curPt.x, curPt.y) }
                }
            }
        }
    }

    override suspend fun performTap(x: Float, y: Float, holdMs: Long): Boolean {
        val svc = ShizukuBridge.currentService() ?: return false
        val sampled = ShizukuTrajectorySampler.sampleTap(x, y, holdMs)
        val code = withContext(Dispatchers.IO) {
            runCatching {
                svc.executeTrajectory(sampled.xs, sampled.ys, sampled.timestampsMs)
            }.getOrDefault(ShizukuInputProtocol.RESULT_INJECT_FAILED)
        }
        if (code == ShizukuInputProtocol.RESULT_SECURITY_DENIED) {
            ShizukuBridge.markInjectPermissionDenied("INJECT_EVENTS denied")
        }
        return code == ShizukuInputProtocol.RESULT_OK
    }

    override suspend fun performSwipe(
        x1: Float,
        y1: Float,
        x2: Float,
        y2: Float,
        durationMs: Long
    ): Boolean {
        val svc = ShizukuBridge.currentService() ?: return false
        val sampled = ShizukuTrajectorySampler.sampleSwipe(x1, y1, x2, y2, durationMs)
        val code = withContext(Dispatchers.IO) {
            runCatching {
                svc.executeTrajectory(sampled.xs, sampled.ys, sampled.timestampsMs)
            }.getOrDefault(ShizukuInputProtocol.RESULT_INJECT_FAILED)
        }
        if (code == ShizukuInputProtocol.RESULT_SECURITY_DENIED) {
            ShizukuBridge.markInjectPermissionDenied("INJECT_EVENTS denied")
        }
        return code == ShizukuInputProtocol.RESULT_OK
    }

    override fun emergencyStop() {
        cancelRequested.set(true)
        ShizukuBridge.cancelActiveTouch()
    }

    private fun mapProtocolResult(code: Int, segments: Int, elapsedMs: Long): TouchExecutionResult = when (code) {
        ShizukuInputProtocol.RESULT_OK -> TouchExecutionResult.Success(segments, elapsedMs)
        ShizukuInputProtocol.RESULT_CANCELLED -> TouchExecutionResult.Cancelled
        ShizukuInputProtocol.RESULT_SECURITY_DENIED -> {
            ShizukuBridge.markInjectPermissionDenied("INJECT_EVENTS SecurityException")
            TouchExecutionResult.Failed(
                "${ShizukuInputProtocol.SECURITY_DENIED_PREFIX}Shizuku 缺少触控注入权限（小米/HyperOS 请在开发者选项开启「USB调试（安全设置）」）"
            )
        }
        else -> TouchExecutionResult.Failed("Shizuku 触控注入失败 (code=$code)")
    }

    companion object {
        private const val TAG = "AutoDoraShizukuExec"
    }
}
