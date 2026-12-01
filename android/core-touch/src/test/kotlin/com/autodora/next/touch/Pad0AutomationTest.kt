package com.autodora.next.touch

import com.autodora.next.model.*
import org.junit.Assert.*
import org.junit.Test

class Pad0AutomationTest {

    @Test
    fun skillAutomatorEvaluatesConditionsAndOrdersByPriority() {
        val cells = MutableList(30) { CellState(Element.WATER) }
        cells[0] = CellState(Element.BOMB)
        cells[1] = CellState(Element.FIRE) // Only 1 Fire (< 9 threshold)
        val board = BoardState(cols = 6, rows = 5, cells = cells)

        val cfg = Pad0ActiveSkillConfig(
            autoCastEnabled = true,
            slots = listOf(
                Pad0SkillSlotRule(slotIndex = 1, enabled = true, castOrder = 3, triggerType = Pad0SkillTriggerType.EVERY_TURN_LOOP),
                Pad0SkillSlotRule(slotIndex = 2, enabled = true, castOrder = 1, triggerType = Pad0SkillTriggerType.HAZARD_PRESENT, hazardKind = Pad0HazardTriggerKind.BOMB),
                Pad0SkillSlotRule(slotIndex = 3, enabled = true, castOrder = 2, triggerType = Pad0SkillTriggerType.MISSING_ELEMENT, targetElement = Element.FIRE.code, minOrbThreshold = 9),
                Pad0SkillSlotRule(slotIndex = 4, enabled = true, castOrder = 4, triggerType = Pad0SkillTriggerType.MISSING_ELEMENT, targetElement = Element.WATER.code, minOrbThreshold = 3),
                Pad0SkillSlotRule(slotIndex = 5, enabled = true, castOrder = 5, triggerType = Pad0SkillTriggerType.EVERY_TURN_LOOP) // Not ready!
            )
        )
        val ready = booleanArrayOf(true, true, true, true, false)

        val triggered = Pad0SkillAutomator.evaluateTriggeredSlots(cfg, board, ready, currentWave = 1)
        assertEquals(listOf(2, 3, 1), triggered.map { it.slotIndex })
    }

    @Test
    fun rouletteExecutorBuildsContinuousChainedSegments() {
        val geom = BoardGeometry(0f, 1000f, 1080f, 1900f, cols = 6, rows = 5)
        val board = BoardState(cols = 6, rows = 5, cells = List(30) { CellState(Element.WATER) })
        val plan = RouletteExtractionPlan(
            steps = listOf(
                RouletteExtractionStep(
                    rouletteCell = CellCoord(2, 2),
                    targetElement = Element.FIRE,
                    waitMs = 900L,
                    stashCell = CellCoord(2, 1)
                )
            ),
            projectedBoard = board
        )
        val mainSol = SolutionPath(
            start = CellCoord(2, 1),
            usedCharacterOrb = false,
            characterOrbCol = 0,
            moves = listOf(Direction.RIGHT, Direction.DOWN),
            waypoints = listOf(CellCoord(2, 1), CellCoord(2, 2), CellCoord(3, 2)),
            stepCount = 2,
            firstWaveCombo = 3,
            totalCombo = 3,
            firstWaveOrbs = 9,
            totalOrbs = 9,
            allHardConstraintsMet = true,
            satisfiedFlags = 0,
            failedFlags = 0,
            score = 1000.0,
            tag = "Best",
            groups = emptyList()
        )

        val segs = Pad0RouletteExecutor.buildExtractionAndSolveSegments(plan, mainSol, geom, SwipeConfig())
        assertTrue("Should generate >=4 chained segments (grab + chunked hold + pull + main)", segs.size >= 4)
        for (i in 0 until segs.lastIndex) {
            assertTrue("All intermediate segments must have willContinue=true", segs[i].willContinue)
        }
        assertFalse("Final segment must release finger (willContinue=false)", segs.last().willContinue)
    }

    @Test
    fun pad0SingleAtomicStrokeEmitsOneSmoothNonZigZagSegment() {
        val geom = BoardGeometry(20f, 1680f, 1180f, 2654f, cols = 6, rows = 5)
        val sol = SolutionPath(
            start = CellCoord(2, 1),
            usedCharacterOrb = false,
            characterOrbCol = 0,
            moves = listOf(Direction.RIGHT, Direction.RIGHT, Direction.UP, Direction.LEFT),
            waypoints = listOf(
                CellCoord(2, 1),
                CellCoord(2, 2),
                CellCoord(2, 3),
                CellCoord(1, 3),
                CellCoord(1, 2)
            ),
            stepCount = 4,
            firstWaveCombo = 5,
            totalCombo = 5,
            firstWaveOrbs = 15,
            totalOrbs = 15,
            allHardConstraintsMet = true,
            satisfiedFlags = 0,
            failedFlags = 0,
            score = 1500.0,
            tag = "Pad0Atomic",
            groups = emptyList()
        )
        val cfg = SwipeConfig(
            stepDurationMs = 56L,
            startHoldMs = 75L,
            endHoldMs = 60L,
            singleAtomicStroke = true,
            primeStartTapBeforeSwipe = true
        )
        val segs = PathInterpolator.buildSegments(sol, geom, cfg)
        assertEquals("P&D 0 atomic mode must emit exactly 1 stroke segment", 1, segs.size)
        assertFalse("Atomic stroke must NOT use willContinue=true", segs[0].willContinue)
        val pts = segs[0].points
        assertEquals(geom.cellCenterX(1), pts.first().x, 0.5f)
        assertEquals(geom.cellCenterY(2), pts.first().y, 0.5f)
        assertEquals(geom.cellCenterX(2), pts.last().x, 0.5f)
        assertEquals(geom.cellCenterY(1), pts.last().y, 0.5f)
        // Verify strictly ZERO 180-degree reversing zig-zags in lead-in or settle!
        assertEquals("Expected start + lead + 4 waypoints = 6 clean points (zero zig-zags)", 6, pts.size)
        assertTrue("Lead-in must move strictly RIGHT along move[0]", pts[1].x > pts[0].x + 3f && pts[1].x < pts[2].x)
        assertEquals("Lead-in must stay collinear in Y", pts[0].y, pts[1].y, 0.01f)
        assertTrue("durationMs=${segs[0].durationMs}", segs[0].durationMs in 200L..340L)
        val estMs = PathInterpolator.estimateSwipeDurationMs(sol, geom, cfg)
        assertEquals(segs[0].durationMs + PathInterpolator.PRIME_TAP_HOLD_MS + PathInterpolator.PRIME_TAP_SETTLE_MS, estMs)
    }

    @Test
    fun pad0ChainedSmoothUsesMonotonicLeadInAndSafeChunksWithContinuity() {
        val geom = BoardGeometry(20.4f, 1680f, 1179.6f, 2654f, cols = 6, rows = 5)
        // 50-step orthogonal snake path
        val moves = ArrayList<Direction>(50)
        val waypoints = ArrayList<CellCoord>(51)
        var r = 2
        var c = 1
        waypoints.add(CellCoord(r, c))
        val pattern = listOf(Direction.RIGHT, Direction.DOWN, Direction.LEFT, Direction.UP)
        for (i in 0 until 50) {
            val m = pattern[i % pattern.size]
            r += m.dr
            c += m.dc
            moves.add(m)
            waypoints.add(CellCoord(r, c))
        }
        val sol = SolutionPath(
            start = waypoints.first(),
            usedCharacterOrb = false,
            characterOrbCol = 0,
            moves = moves,
            waypoints = waypoints,
            stepCount = 50,
            firstWaveCombo = 8,
            totalCombo = 9,
            firstWaveOrbs = 24,
            totalOrbs = 27,
            allHardConstraintsMet = true,
            satisfiedFlags = 0,
            failedFlags = 0,
            score = 2000.0,
            tag = "Pad0Chained",
            groups = emptyList()
        )
        val cfg = SwipeConfig(
            stepDurationMs = 70L,
            startHoldMs = 85L,
            endHoldMs = 65L,
            maxStepsPerSegment = 18,
            singleAtomicStroke = false,
            primeStartTapBeforeSwipe = true,
            startHoldLeadPx = 8f,
            safeEdgeMarginPx = 74.4f,
            safeBottomInsetPx = 102.8f,
            screenWidthPx = 1200,
            screenHeightPx = 2670
        )
        val segs = PathInterpolator.buildSegments(sol, geom, cfg)
        // Seg 0 (grab 85ms) + 3 motion chunks (18 + 18 + 14 = 50 steps) + Seg Last (settle 65ms) = 5 segments
        assertEquals("Expected 5 smooth segments (grab + 3 chunks + settle)", 5, segs.size)
        assertEquals(85L, segs.first().durationMs)
        assertEquals(65L, segs.last().durationMs)
        // Monotonic 8px lead-in strictly along move[0] (RIGHT)
        val g0 = segs[0].points[0]
        val g1 = segs[0].points[1]
        assertEquals(g0.x + 8f, g1.x, 0.05f)
        assertEquals(g0.y, g1.y, 0.05f)
        // No single segment approaches Android 17 / HyperOS 3.68s monolithic drop zone!
        for (i in segs.indices) {
            assertTrue("Segment $i duration ${segs[i].durationMs}ms must stay <= 1800ms", segs[i].durationMs <= 1800L)
        }
        // Strict endpoint continuity & willContinue chain
        for (i in 0 until segs.lastIndex) {
            assertTrue(segs[i].willContinue)
            assertEquals(segs[i].points.last(), segs[i + 1].points.first())
        }
        assertFalse(segs.last().willContinue)
    }

    @Test
    fun pad0HyperOsSafeEdgeGuardClampsEdgeAndBottomWithoutLeavingOrbHitbox() {
        // 7x6 P&D 0 board on Xiaomi 15 (1200x2670): bottom row center = 2582px (> 2576px HyperOS 150ms delay zone!)
        // and col 0 / col 6 near side GestureStubLeft [0..68] / GestureStubRight [1132..1200]
        val geom = BoardGeometry(leftPx = 10f, topPx = 1660f, rightPx = 1190f, bottomPx = 2664f, cols = 7, rows = 6)
        val sol = SolutionPath(
            start = CellCoord(5, 0),
            usedCharacterOrb = false,
            characterOrbCol = 0,
            moves = listOf(Direction.RIGHT, Direction.RIGHT, Direction.UP),
            waypoints = listOf(CellCoord(5, 0), CellCoord(5, 1), CellCoord(5, 2), CellCoord(4, 2)),
            stepCount = 3,
            firstWaveCombo = 3,
            totalCombo = 3,
            firstWaveOrbs = 9,
            totalOrbs = 9,
            allHardConstraintsMet = true,
            satisfiedFlags = 0,
            failedFlags = 0,
            score = 500.0,
            tag = "EdgeGuard",
            groups = emptyList()
        )
        val cfg = SwipeConfig(
            stepDurationMs = 70L,
            startHoldMs = 85L,
            endHoldMs = 65L,
            startHoldLeadPx = 8f,
            safeEdgeMarginPx = 1200f * 0.062f,   // 74.4px (> 68px GestureStubLeft)
            safeBottomInsetPx = 2670f * 0.0385f, // 102.8px -> maxY = 2567.2px (< 2576px Delay region!)
            screenWidthPx = 1200,
            screenHeightPx = 2670
        )
        val segs = PathInterpolator.buildSegments(sol, geom, cfg)
        val startPt = segs.first().points.first()
        val rawBottomY = geom.cellCenterY(5)
        assertTrue("Raw row-5 center ($rawBottomY) should be in HyperOS delay zone >= 2576", rawBottomY >= 2576f)
        assertTrue("Clamped start Y (${startPt.y}) must stay safely above 2576px delay zone", startPt.y < 2576f)
        assertTrue(
            "Clamped Y shift must stay <= 14% of cellHeight so finger stays dead-inside orb hitbox",
            kotlin.math.abs(rawBottomY - startPt.y) <= geom.cellHeight * 0.14f + 0.1f
        )
    }
}
