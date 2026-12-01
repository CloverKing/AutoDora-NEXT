package com.autodora.next.touch

import com.autodora.next.model.BoardGeometry
import com.autodora.next.model.CellCoord
import com.autodora.next.model.SolutionPath
import com.autodora.next.touch.shizuku.ShizukuInputProtocol
import com.autodora.next.touch.shizuku.ShizukuTouchExecutor
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.flow.stateIn

/**
 * Unified Dual-Engine Touch Executor routing seamlessly between:
 *  1. [ShizukuTouchExecutor] (Hardware `deviceId` 120 Hz injection — zero virtual touchscreen conflicts), and
 *  2. [AccessibilityTouchExecutor] (Universal No-Root AccessibilityService + P&D 0 bottom-left zero-park tap).
 *
 * In [TouchEngineMode.AUTO_PREFER_SHIZUKU], automatically upgrades to Shizuku whenever ready and
 * transparently falls back to AccessibilityService if Shizuku is offline or denied `INJECT_EVENTS`
 * on `ACTION_DOWN` (e.g. Xiaomi HyperOS "USB debugging (Security settings)" disabled).
 */
class DualEngineTouchExecutor(
    private val accessibilityExecutor: TouchExecutor = AccessibilityTouchExecutor(),
    private val shizukuExecutor: TouchExecutor = ShizukuTouchExecutor(),
    scope: CoroutineScope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
) : TouchExecutor {

    private val _mode = MutableStateFlow(TouchEngineMode.AUTO_PREFER_SHIZUKU)
    val mode: StateFlow<TouchEngineMode> = _mode.asStateFlow()

    @Volatile
    var onShizukuFallbackToAccessibility: ((reason: String) -> Unit)? = null

    val activeBackend: StateFlow<ActiveTouchBackend> = combine(
        _mode,
        shizukuExecutor.isAvailable,
        accessibilityExecutor.isAvailable
    ) { mode, shizukuOk, a11yOk ->
        resolveBackend(mode, shizukuOk, a11yOk)
    }.stateIn(
        scope = scope,
        started = SharingStarted.Eagerly,
        initialValue = resolveBackend(
            _mode.value,
            shizukuExecutor.isAvailable.value,
            accessibilityExecutor.isAvailable.value
        )
    )

    override val isAvailable: StateFlow<Boolean> = combine(
        _mode,
        shizukuExecutor.isAvailable,
        accessibilityExecutor.isAvailable
    ) { mode, shizukuOk, a11yOk ->
        resolveBackend(mode, shizukuOk, a11yOk) != ActiveTouchBackend.NONE
    }.stateIn(
        scope = scope,
        started = SharingStarted.Eagerly,
        initialValue = resolveBackend(
            _mode.value,
            shizukuExecutor.isAvailable.value,
            accessibilityExecutor.isAvailable.value
        ) != ActiveTouchBackend.NONE
    )

    override val engineName: String
        get() = when (currentActiveBackend()) {
            ActiveTouchBackend.SHIZUKU -> shizukuExecutor.engineName
            ActiveTouchBackend.ACCESSIBILITY -> accessibilityExecutor.engineName
            ActiveTouchBackend.NONE -> when (_mode.value) {
                TouchEngineMode.SHIZUKU -> "Shizuku (Unavailable)"
                TouchEngineMode.ACCESSIBILITY -> "AccessibilityService (Unavailable)"
                TouchEngineMode.AUTO_PREFER_SHIZUKU -> "Dual-Engine (Unavailable)"
            }
        }

    fun setMode(newMode: TouchEngineMode) {
        _mode.value = newMode
    }

    fun currentActiveBackend(): ActiveTouchBackend = resolveBackend(
        _mode.value,
        shizukuExecutor.isAvailable.value,
        accessibilityExecutor.isAvailable.value
    )

    override suspend fun executePath(
        solution: SolutionPath,
        geometry: BoardGeometry,
        config: SwipeConfig
    ): TouchExecutionResult {
        val backend = currentActiveBackend()
        if (backend == ActiveTouchBackend.NONE) return unavailableFailure()
        if (backend == ActiveTouchBackend.SHIZUKU) {
            val res = shizukuExecutor.executePath(solution, geometry, config)
            if (shouldFallbackToAccessibility(res)) {
                val reason = (res as TouchExecutionResult.Failed).reason
                    .removePrefix(ShizukuInputProtocol.SECURITY_DENIED_PREFIX)
                onShizukuFallbackToAccessibility?.invoke(reason)
                return accessibilityExecutor.executePath(solution, geometry, config)
            }
            return stripSentinel(res)
        }
        return accessibilityExecutor.executePath(solution, geometry, config)
    }

    override suspend fun executeSegments(
        segments: List<StrokeSegment>,
        geometry: BoardGeometry,
        config: SwipeConfig
    ): TouchExecutionResult {
        val backend = currentActiveBackend()
        if (backend == ActiveTouchBackend.NONE) return unavailableFailure()
        if (backend == ActiveTouchBackend.SHIZUKU) {
            val res = shizukuExecutor.executeSegments(segments, geometry, config)
            if (shouldFallbackToAccessibility(res)) {
                val reason = (res as TouchExecutionResult.Failed).reason
                    .removePrefix(ShizukuInputProtocol.SECURITY_DENIED_PREFIX)
                onShizukuFallbackToAccessibility?.invoke(reason)
                return accessibilityExecutor.executeSegments(segments, geometry, config)
            }
            return stripSentinel(res)
        }
        return accessibilityExecutor.executeSegments(segments, geometry, config)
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
        val backend = currentActiveBackend()
        if (backend == ActiveTouchBackend.NONE) return unavailableFailure()
        if (backend == ActiveTouchBackend.SHIZUKU) {
            val res = shizukuExecutor.executeHoldAndReplan(
                startCell, geometry, trigger, nudgeTarget, revealDelayMs, maxHoldWaitMs, config, onBoardRevealed
            )
            if (shouldFallbackToAccessibility(res)) {
                val reason = (res as TouchExecutionResult.Failed).reason
                    .removePrefix(ShizukuInputProtocol.SECURITY_DENIED_PREFIX)
                onShizukuFallbackToAccessibility?.invoke(reason)
                return accessibilityExecutor.executeHoldAndReplan(
                    startCell, geometry, trigger, nudgeTarget, revealDelayMs, maxHoldWaitMs, config, onBoardRevealed
                )
            }
            return stripSentinel(res)
        }
        return accessibilityExecutor.executeHoldAndReplan(
            startCell, geometry, trigger, nudgeTarget, revealDelayMs, maxHoldWaitMs, config, onBoardRevealed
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
        val backend = currentActiveBackend()
        if (backend == ActiveTouchBackend.NONE) return unavailableFailure()
        if (backend == ActiveTouchBackend.SHIZUKU) {
            val res = shizukuExecutor.executeSweepHoldAndReplan(
                sweepPath, geometry, revealDelayMs, maxHoldWaitMs, sweepConfig, continuationConfig, onBoardRevealed
            )
            if (shouldFallbackToAccessibility(res)) {
                val reason = (res as TouchExecutionResult.Failed).reason
                    .removePrefix(ShizukuInputProtocol.SECURITY_DENIED_PREFIX)
                onShizukuFallbackToAccessibility?.invoke(reason)
                return accessibilityExecutor.executeSweepHoldAndReplan(
                    sweepPath, geometry, revealDelayMs, maxHoldWaitMs, sweepConfig, continuationConfig, onBoardRevealed
                )
            }
            return stripSentinel(res)
        }
        return accessibilityExecutor.executeSweepHoldAndReplan(
            sweepPath, geometry, revealDelayMs, maxHoldWaitMs, sweepConfig, continuationConfig, onBoardRevealed
        )
    }

    override suspend fun performTap(x: Float, y: Float, holdMs: Long): Boolean {
        return when (currentActiveBackend()) {
            ActiveTouchBackend.SHIZUKU -> {
                val ok = shizukuExecutor.performTap(x, y, holdMs)
                if (!ok && _mode.value == TouchEngineMode.AUTO_PREFER_SHIZUKU && accessibilityExecutor.isAvailable.value) {
                    accessibilityExecutor.performTap(x, y, holdMs)
                } else {
                    ok
                }
            }
            ActiveTouchBackend.ACCESSIBILITY -> accessibilityExecutor.performTap(x, y, holdMs)
            ActiveTouchBackend.NONE -> false
        }
    }

    override suspend fun performSwipe(
        x1: Float,
        y1: Float,
        x2: Float,
        y2: Float,
        durationMs: Long
    ): Boolean {
        return when (currentActiveBackend()) {
            ActiveTouchBackend.SHIZUKU -> {
                val ok = shizukuExecutor.performSwipe(x1, y1, x2, y2, durationMs)
                if (!ok && _mode.value == TouchEngineMode.AUTO_PREFER_SHIZUKU && accessibilityExecutor.isAvailable.value) {
                    accessibilityExecutor.performSwipe(x1, y1, x2, y2, durationMs)
                } else {
                    ok
                }
            }
            ActiveTouchBackend.ACCESSIBILITY -> accessibilityExecutor.performSwipe(x1, y1, x2, y2, durationMs)
            ActiveTouchBackend.NONE -> false
        }
    }

    override fun emergencyStop() {
        shizukuExecutor.emergencyStop()
        accessibilityExecutor.emergencyStop()
    }

    private fun shouldFallbackToAccessibility(result: TouchExecutionResult): Boolean {
        return _mode.value == TouchEngineMode.AUTO_PREFER_SHIZUKU &&
            accessibilityExecutor.isAvailable.value &&
            result is TouchExecutionResult.Failed &&
            result.reason.startsWith(ShizukuInputProtocol.SECURITY_DENIED_PREFIX)
    }

    private fun stripSentinel(result: TouchExecutionResult): TouchExecutionResult {
        if (result is TouchExecutionResult.Failed && result.reason.startsWith(ShizukuInputProtocol.SECURITY_DENIED_PREFIX)) {
            return TouchExecutionResult.Failed(result.reason.removePrefix(ShizukuInputProtocol.SECURITY_DENIED_PREFIX))
        }
        return result
    }

    private fun unavailableFailure(): TouchExecutionResult.Failed = when (_mode.value) {
        TouchEngineMode.SHIZUKU -> TouchExecutionResult.Failed("Shizuku 触控服务未就绪，请先启动并授权 Shizuku，或在设置中切换为「自动优选」/「无障碍」")
        TouchEngineMode.ACCESSIBILITY -> TouchExecutionResult.Failed("无障碍服务未连接，请在系统设置中启用 AutoDora-NEXT 无障碍服务")
        TouchEngineMode.AUTO_PREFER_SHIZUKU -> TouchExecutionResult.Failed("触控引擎未就绪：请授权 Shizuku 或启用 AutoDora-NEXT 无障碍服务")
    }

    companion object {
        fun resolveBackend(
            mode: TouchEngineMode,
            shizukuAvailable: Boolean,
            accessibilityAvailable: Boolean
        ): ActiveTouchBackend = when (mode) {
            TouchEngineMode.SHIZUKU -> if (shizukuAvailable) ActiveTouchBackend.SHIZUKU else ActiveTouchBackend.NONE
            TouchEngineMode.ACCESSIBILITY -> if (accessibilityAvailable) ActiveTouchBackend.ACCESSIBILITY else ActiveTouchBackend.NONE
            TouchEngineMode.AUTO_PREFER_SHIZUKU -> when {
                shizukuAvailable -> ActiveTouchBackend.SHIZUKU
                accessibilityAvailable -> ActiveTouchBackend.ACCESSIBILITY
                else -> ActiveTouchBackend.NONE
            }
        }
    }
}
