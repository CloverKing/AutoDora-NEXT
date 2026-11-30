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
                Pad0SkillSlotRule(slotIndex = 5, enabled = false, castOrder = 5, triggerType = Pad0SkillTriggerType.EVERY_TURN_LOOP),
                Pad0SkillSlotRule(slotIndex = 6, enabled = true, castOrder = 6, triggerType = Pad0SkillTriggerType.EVERY_TURN_LOOP) // Not ready!
            )
        )
        val ready = booleanArrayOf(true, true, true, true, true, false)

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
}
