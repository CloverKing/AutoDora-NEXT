package com.autodora.next.touch

import com.autodora.next.model.BoardGeometry
import com.autodora.next.model.CellCoord
import com.autodora.next.model.Direction
import com.autodora.next.model.SolutionPath
import com.autodora.next.touch.shizuku.ShizukuInputProtocol
import com.autodora.next.touch.shizuku.ShizukuTrajectorySampler
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.runBlocking
import org.junit.Assert.*
import org.junit.Test
import kotlin.math.hypot

class DualEngineTouchTest {

    private class FakeTouchExecutor(
        override val engineName: String,
        available: Boolean
    ) : TouchExecutor {
        val availableFlow = MutableStateFlow(available)
        override val isAvailable: StateFlow<Boolean> = availableFlow

        var executePathCalls = 0
        var executeSegmentsCalls = 0
        var stopCalls = 0
        var nextResult: TouchExecutionResult = TouchExecutionResult.Success(1, 50L)

        override suspend fun executePath(
            solution: SolutionPath,
            geometry: BoardGeometry,
            config: SwipeConfig
        ): TouchExecutionResult {
            executePathCalls++
            return nextResult
        }

        override suspend fun executeSegments(
            segments: List<StrokeSegment>,
            geometry: BoardGeometry,
            config: SwipeConfig
        ): TouchExecutionResult {
            executeSegmentsCalls++
            return nextResult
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
        ): TouchExecutionResult = nextResult

        override suspend fun performTap(x: Float, y: Float, holdMs: Long): Boolean = availableFlow.value
        override suspend fun performSwipe(x1: Float, y1: Float, x2: Float, y2: Float, durationMs: Long): Boolean = availableFlow.value
        override fun emergencyStop() {
            stopCalls++
        }
    }

    private fun sampleSolution(): SolutionPath = SolutionPath(
        start = CellCoord(2, 1),
        usedCharacterOrb = false,
        characterOrbCol = 0,
        moves = listOf(Direction.RIGHT, Direction.DOWN_RIGHT, Direction.LEFT),
        waypoints = listOf(CellCoord(2, 1), CellCoord(2, 2), CellCoord(3, 3), CellCoord(3, 2)),
        stepCount = 3,
        firstWaveCombo = 4,
        totalCombo = 4,
        firstWaveOrbs = 12,
        totalOrbs = 12,
        allHardConstraintsMet = true,
        satisfiedFlags = 0,
        failedFlags = 0,
        score = 1200.0,
        tag = "DualTest",
        groups = emptyList()
    )

    @Test
    fun shizukuTrajectorySamplerProducesMonotonic120HzSamplesMatchingEndpoints() {
        val geom = BoardGeometry(20.4f, 1680f, 1179.6f, 2654f, cols = 6, rows = 5)
        val sol = sampleSolution()
        val cfg = SwipeConfig(stepDurationMs = 70L, startHoldMs = 80L, endHoldMs = 60L, startHoldLeadPx = 8f)
        val segments = PathInterpolator.buildSegments(sol, geom, cfg)

        val sampled = ShizukuTrajectorySampler.sampleSegments(segments, sampleIntervalMs = 8L)
        assertTrue("120Hz trajectory should emit >= 30 samples", sampled.pointCount >= 30)
        assertEquals(0L, sampled.timestampsMs.first())
        assertEquals(segments.sumOf { it.durationMs }, sampled.totalDurationMs)
        assertEquals(segments.first().points.first().x, sampled.xs.first(), 0.01f)
        assertEquals(segments.first().points.first().y, sampled.ys.first(), 0.01f)
        assertEquals(segments.last().points.last().x, sampled.xs.last(), 0.01f)
        assertEquals(segments.last().points.last().y, sampled.ys.last(), 0.01f)

        for (i in 1 until sampled.pointCount) {
            assertTrue("Timestamps must be monotonic non-decreasing", sampled.timestampsMs[i] >= sampled.timestampsMs[i - 1])
            assertTrue("Tick delta must be <= 10ms", sampled.timestampsMs[i] - sampled.timestampsMs[i - 1] <= 10L)
        }

        val tap = ShizukuTrajectorySampler.sampleTap(400f, 900f, holdMs = 36L)
        assertTrue(tap.pointCount >= 5)
        assertEquals(36L, tap.totalDurationMs)

        val swipe = ShizukuTrajectorySampler.sampleSwipe(100f, 200f, 500f, 200f, durationMs = 160L)
        assertEquals(160L, swipe.totalDurationMs)
        assertEquals(100f, swipe.xs.first(), 0.01f)
        assertEquals(500f, swipe.xs.last(), 0.01f)
    }

    @Test
    fun bottomLeftParkPointStaysOutsideOrbsWithTinyUnityMagnitude() {
        // Xiaomi 15 portrait P&D 0 board (1200x2670)
        val portraitGeom = BoardGeometry(20.4f, 1680f, 1179.6f, 2654f, cols = 6, rows = 5)
        val park = PathInterpolator.computeBottomLeftParkPoint(portraitGeom, 1200, 2670)
        assertNotNull(park)
        park!!
        assertTrue("Park X (${park.x}) must be strictly left of board leftPx", park.x < portraitGeom.leftPx)
        assertTrue("Park Y (${park.y}) must be at or below board bottomPx", park.y >= portraitGeom.bottomPx)
        val unityY = 2670f - park.y
        val unityMag = hypot(park.x.toDouble(), unityY.toDouble())
        val orb40CenterUnityMag = hypot(
            portraitGeom.cellCenterX(0).toDouble(),
            (2670f - portraitGeom.cellCenterY(4)).toDouble()
        )
        assertTrue(
            "Park Unity magnitude ($unityMag) must be << bottom-left orb center ($orb40CenterUnityMag)",
            unityMag < 20.0 && unityMag < orb40CenterUnityMag * 0.2
        )

        // Landscape P&D 0 board (2670x1200)
        val landGeom = BoardGeometry(1428f, 340f, 2523f, 1056f, cols = 6, rows = 5)
        val landPark = PathInterpolator.computeBottomLeftParkPoint(landGeom, 2670, 1200)
        assertNotNull(landPark)
        assertTrue(landPark!!.x <= 12f)
        assertTrue(landPark.y >= 1180f)

        // Invalid screen height -> null
        assertNull(PathInterpolator.computeBottomLeftParkPoint(portraitGeom, 1200, 0))
    }

    @Test
    fun dualEngineRoutesModesAndFallsBackCleanlyOnHyperOsSecurityDenied() = runBlocking {
        val a11y = FakeTouchExecutor("Accessibility", available = true)
        val shizuku = FakeTouchExecutor("Shizuku", available = true)
        val dual = DualEngineTouchExecutor(accessibilityExecutor = a11y, shizukuExecutor = shizuku)
        val geom = BoardGeometry(20f, 1680f, 1180f, 2654f, cols = 6, rows = 5)
        val sol = sampleSolution()

        // 1. Default AUTO_PREFER_SHIZUKU picks Shizuku when ready
        assertEquals(ActiveTouchBackend.SHIZUKU, dual.currentActiveBackend())
        val r1 = dual.executePath(sol, geom)
        assertTrue(r1 is TouchExecutionResult.Success)
        assertEquals(1, shizuku.executePathCalls)
        assertEquals(0, a11y.executePathCalls)

        // 2. AUTO_PREFER_SHIZUKU seamlessly falls back to Accessibility when Shizuku hits SECURITY_DENIED
        var fallbackReason: String? = null
        dual.onShizukuFallbackToAccessibility = { fallbackReason = it }
        shizuku.nextResult = TouchExecutionResult.Failed("${ShizukuInputProtocol.SECURITY_DENIED_PREFIX}HyperOS denied")
        val r2 = dual.executePath(sol, geom)
        assertTrue("Fallback should succeed via Accessibility", r2 is TouchExecutionResult.Success)
        assertEquals("HyperOS denied", fallbackReason)
        assertEquals(2, shizuku.executePathCalls)
        assertEquals(1, a11y.executePathCalls)

        // 3. Forced SHIZUKU mode does NOT fall back and strips internal sentinel
        dual.setMode(TouchEngineMode.SHIZUKU)
        val r3 = dual.executePath(sol, geom)
        assertTrue(r3 is TouchExecutionResult.Failed)
        assertEquals("HyperOS denied", (r3 as TouchExecutionResult.Failed).reason)
        assertEquals(1, a11y.executePathCalls)

        // 4. Forced ACCESSIBILITY ignores Shizuku even if ready
        shizuku.nextResult = TouchExecutionResult.Success(1, 30L)
        dual.setMode(TouchEngineMode.ACCESSIBILITY)
        assertEquals(ActiveTouchBackend.ACCESSIBILITY, dual.currentActiveBackend())
        dual.executePath(sol, geom)
        assertEquals(2, a11y.executePathCalls)

        // 5. Shizuku offline under SHIZUKU mode -> NONE & fails clearly
        shizuku.availableFlow.value = false
        dual.setMode(TouchEngineMode.SHIZUKU)
        assertEquals(ActiveTouchBackend.NONE, dual.currentActiveBackend())
        val r4 = dual.executePath(sol, geom)
        assertTrue(r4 is TouchExecutionResult.Failed)

        // 6. Emergency stop propagates to both backends
        dual.emergencyStop()
        assertEquals(1, shizuku.stopCalls)
        assertEquals(1, a11y.stopCalls)
    }
}
