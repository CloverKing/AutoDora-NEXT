package com.autodora.next.model

import org.junit.Assert.*
import org.junit.Test

class HoldReplanPlannerTest {

    private fun makeQuestionBoard(
        rows: Int = 5,
        cols: Int = 6,
        flagsByIdx: Map<Int, Int> = emptyMap(),
        hazardsByIdx: Map<Int, Int> = emptyMap()
    ): BoardState {
        val total = rows * cols
        val cells = List(total) { i ->
            CellState(
                element = Element.HIDDEN,
                hazards = HazardBits.QUESTION or (hazardsByIdx[i] ?: 0)
            )
        }
        val flags = List(total) { i -> flagsByIdx[i] ?: TileFlagBits.NONE }
        return BoardState(cols = cols, rows = rows, cells = cells, tileFlags = flags)
    }

    @Test
    fun `full-screen question board with Traffic Light strictly starts on START_ALLOWED and overrides startPreset`() {
        val startIdx = 1 * 6 + 5 // (1, 5)
        val endIdx = 3 * 6 + 2   // (3, 2)
        val board = makeQuestionBoard(
            flagsByIdx = mapOf(
                startIdx to TileFlagBits.START_ALLOWED,
                endIdx to TileFlagBits.END_REQUIRED
            )
        )

        val plan = HoldReplanPlanner.planHoldStartAndNudge(
            preBoard = board,
            rows = 5,
            cols = 6,
            startPreset = StartPointPreset.BOTTOM_LEFT, // Conflicting preset must be overridden!
            shouldNudge = true
        )

        assertTrue(plan.anchoredByStartAllowed)
        assertEquals(CellCoord(1, 5), plan.startCell)
        assertEquals(listOf(endIdx), plan.preservedEndIndices)
        assertNotNull("Must pick a legal in-bounds nudge neighbor", plan.nudgeTarget)
        val nt = plan.nudgeTarget!!
        val manh = kotlin.math.abs(nt.row - 1) + kotlin.math.abs(nt.col - 5)
        assertEquals("Nudge must be strictly 1 orthogonal step", 1, manh)
        assertTrue(nt.row in 0 until 5 && nt.col in 0 until 6)
        assertEquals("Prefer nudging inward toward board center (1,4)", CellCoord(1, 4), nt)
    }

    @Test
    fun `corner START_ALLOWED avoids hazards and END_REQUIRED when picking safe nudge cell`() {
        // Corner (0, 0) has only two orthogonal neighbors: (0, 1) and (1, 0)
        // Case A: (0, 1) is Electrified -> must nudge to (1, 0)
        val bHaz = makeQuestionBoard(
            flagsByIdx = mapOf(0 to TileFlagBits.START_ALLOWED),
            hazardsByIdx = mapOf(1 to HazardBits.ELECTRIFIED)
        )
        val pHaz = HoldReplanPlanner.planHoldStartAndNudge(bHaz, 5, 6, StartPointPreset.ANY, shouldNudge = true)
        assertEquals(CellCoord(0, 0), pHaz.startCell)
        assertEquals(CellCoord(1, 0), pHaz.nudgeTarget)

        // Case B: (1, 0) is END_REQUIRED -> prefer clean neighbor (0, 1) so follow-up path has room
        val bEnd = makeQuestionBoard(
            flagsByIdx = mapOf(
                0 to TileFlagBits.START_ALLOWED,
                6 to TileFlagBits.END_REQUIRED
            )
        )
        val pEnd = HoldReplanPlanner.planHoldStartAndNudge(bEnd, 5, 6, StartPointPreset.ANY, shouldNudge = true)
        assertEquals(CellCoord(0, 0), pEnd.startCell)
        assertEquals(CellCoord(0, 1), pEnd.nudgeTarget)
    }

    @Test
    fun `prepareRevealedBoardForSolve preserves END_REQUIRED and PUZZLE_1 when fast reveal frame misses pulse`() {
        val preBoard = makeQuestionBoard(
            flagsByIdx = mapOf(
                1 * 6 + 5 to TileFlagBits.START_ALLOWED,
                3 * 6 + 2 to TileFlagBits.END_REQUIRED,
                0 to TileFlagBits.PUZZLE_1,
                1 to TileFlagBits.PUZZLE_1
            )
        )
        // Fast 1-frame revealed board recovered real orb colors, but red END swirl was at dim pulse phase (missing!)
        val revealed = BoardState(
            cols = 6,
            rows = 5,
            cells = List(30) { CellState(element = Element.WATER) },
            tileFlags = List(30) { TileFlagBits.NONE }
        )

        val merged = HoldReplanPlanner.prepareRevealedBoardForSolve(
            revealedBoard = revealed,
            preBoard = preBoard,
            savedEditedBoard = null
        )

        assertTrue((merged.tileFlags[1 * 6 + 5] and TileFlagBits.START_ALLOWED) != 0)
        assertTrue((merged.tileFlags[3 * 6 + 2] and TileFlagBits.END_REQUIRED) != 0)
        assertTrue((merged.tileFlags[0] and TileFlagBits.PUZZLE_1) != 0)
        assertTrue((merged.tileFlags[1] and TileFlagBits.PUZZLE_1) != 0)
    }

    @Test
    fun `resolvePreTouchBoard honors user-edited START_ALLOWED and END_REQUIRED over live scan`() {
        val livePre = makeQuestionBoard(
            flagsByIdx = mapOf(
                2 to TileFlagBits.START_ALLOWED,
                20 to TileFlagBits.END_REQUIRED
            )
        )
        val userEdited = makeQuestionBoard(
            flagsByIdx = mapOf(
                11 to TileFlagBits.START_ALLOWED,
                28 to TileFlagBits.END_REQUIRED
            )
        )
        val resolved = HoldReplanPlanner.resolvePreTouchBoard(
            livePreBoard = livePre,
            savedEditedBoard = userEdited,
            lockedCustomOps = null,
            lockCustomOps = false
        )!!
        assertTrue((resolved.tileFlags[11] and TileFlagBits.START_ALLOWED) != 0)
        assertEquals(0, resolved.tileFlags[2] and TileFlagBits.START_ALLOWED)
        assertTrue((resolved.tileFlags[28] and TileFlagBits.END_REQUIRED) != 0)
        assertEquals(0, resolved.tileFlags[20] and TileFlagBits.END_REQUIRED)
    }

    @Test
    fun `adjustRuleConfigAfterNudge decrements step-count shields by 1 when nudged`() {
        val base = RuleConfig(exactSteps = 12, minSteps = 8, maxSteps = 20)
        val nudged = HoldReplanPlanner.adjustRuleConfigAfterNudge(base, didNudge = true)
        assertEquals(11, nudged.exactSteps)
        assertEquals(7, nudged.minSteps)
        assertEquals(19, nudged.maxSteps)

        val noNudge = HoldReplanPlanner.adjustRuleConfigAfterNudge(base, didNudge = false)
        assertEquals(base, noNudge)
    }
}
