package com.autodora.next.model

import org.junit.Assert.*
import org.junit.Test

class Pad0ModelAndRouletteTest {

    @Test
    fun gamePackageRegistryDetectsTosAndPad0() {
        assertEquals(GameProfile.TOS, GamePackageRegistry.detectProfile("com.madhead.tos.zh"))
        assertEquals(GameProfile.TOS, GamePackageRegistry.detectProfile("com.madhead.tos.en"))
        assertEquals(GameProfile.PAD0, GamePackageRegistry.detectProfile("jp.gungho.hangerss"))
        assertNull(GamePackageRegistry.detectProfile("com.android.launcher3"))
    }

    @Test
    fun pad0ExtraOrbsAreMatchableButNotBasic() {
        for (el in Element.PAD0_EXTRA) {
            assertTrue("${el.name} should be matchable", el.isMatchable)
            assertTrue("${el.name} should be pad special orb", el.isPadSpecialOrb)
            assertFalse("${el.name} should not be basic 6-color", el.isBasicElement)
            assertEquals(0, el.bitMask)
        }
    }

    @Test
    fun roulettePlannerGeneratesExtractionWhenMissingRequiredColor() {
        // 6x5 board with only 4 Hearts, strategy requires 5-Heart FUA column, roulette at (2, 2)
        val cells = MutableList(30) { idx ->
            val el = when (idx) {
                0, 1, 2, 3 -> Element.HEART
                13 -> Element.JAMMER // Adjacent to roulette (2,2)=idx 14 -> ideal stash cell!
                else -> Element.WATER
            }
            CellState(element = el)
        }
        val flags = MutableList(30) { idx -> if (idx == 14) TileFlagBits.PAD_ROULETTE else TileFlagBits.NONE }
        val roulette = RouletteCellSpec(
            row = 2,
            col = 2,
            periodMs = 1000L,
            phaseTimestampMs = 10_000L,
            currentIndex = 0 // Currently FIRE -> HEART is index 5 (5 steps ahead)
        )
        val board = BoardState(cols = 6, rows = 5, cells = cells, tileFlags = flags, rouletteSpecs = listOf(roulette))
        val rules = RuleConfig(
            pad0Mode = true,
            pad0RequireHeartColumnFua = true,
            pad0RouletteExtractEnabled = true,
            pad0MaxRouletteExtracts = 2
        )

        val plan = Pad0RoulettePlanner.planExtraction(board, rules, nowMs = 10_000L)
        assertEquals(1, plan.steps.size)
        assertEquals(Element.HEART, plan.steps[0].targetElement)
        assertEquals(CellCoord(2, 2), plan.steps[0].rouletteCell)
        assertEquals(CellCoord(2, 1), plan.steps[0].stashCell) // Jammer at idx 13 replaced!
        assertTrue(plan.steps[0].waitMs >= 4500L)
        assertEquals(5, plan.projectedBoard.cells.count { it.element == Element.HEART })
    }

    @Test
    fun pad0DamageStyleCodesAndSingleColorXAutoSelectionWork() {
        assertEquals(Pad0DamageStyle.COMBO_FIRST, RuleConfig().pad0DamageStyle)
        for (style in Pad0DamageStyle.entries) {
            assertEquals(style, Pad0DamageStyle.fromCode(style.code))
        }
        assertEquals(Pad0DamageStyle.COMBO_FIRST, Pad0DamageStyle.fromCode(99))

        // Board where Wood (index 2) is most abundant (9 orbs): SINGLE_COLOR_X_ORBS with goalTargetElement=-1
        // should automatically assign COUNT_6 + HIGH priority to Wood!
        val cells = MutableList(30) { idx ->
            val el = when {
                idx < 9 -> Element.WOOD
                idx < 14 -> Element.FIRE
                idx < 19 -> Element.WATER
                idx < 24 -> Element.LIGHT
                else -> Element.DARK
            }
            CellState(element = el)
        }
        val board = BoardState(cols = 6, rows = 5, cells = cells)
        val preset = TeamBasePreset(
            id = "test_pad0_single_x",
            name = "Test",
            description = "",
            baseConfig = RuleConfig(
                pad0Mode = true,
                goalMode = StrategyGoalMode.SINGLE_COLOR_X_ORBS,
                goalParamX = 6,
                goalTargetElement = -1,
                pad0DamageStyle = Pad0DamageStyle.CONNECT_6_COMBO
            ),
            gameProfile = GameProfile.PAD0
        )
        val composed = RuleComposer.compose(preset, emptyList(), board)
        assertEquals(Pad0DamageStyle.CONNECT_6_COMBO, composed.pad0DamageStyle)
        assertEquals(TargetShape.COUNT_6, composed.elementRules[2].targetShape)
        assertEquals(ElementPriority.HIGH, composed.elementRules[2].priority)
    }

    @Test
    fun blindSweepPlannerBuildsOptimalSerpentineFor6x5And7x6And5x4() {
        for ((cols, rows) in listOf(6 to 5, 7 to 6, 5 to 4)) {
            val total = cols * rows
            val board = BoardState(
                cols = cols,
                rows = rows,
                cells = List(total) { CellState(Element.HIDDEN, hazards = HazardBits.PAD_BLIND) }
            )
            assertEquals(total, Pad0BlindSweepPlanner.countBlindCells(board))
            assertTrue(Pad0BlindSweepPlanner.shouldTriggerBlindSweep(board, Pad0BlindBoardMode.AUTO_SWEEP_AND_SOLVE))
            assertTrue(Pad0BlindSweepPlanner.shouldTriggerBlindSweep(board, Pad0BlindBoardMode.AUTO_SWEEP_ONLY))
            assertFalse(Pad0BlindSweepPlanner.shouldTriggerBlindSweep(board, Pad0BlindBoardMode.OFF))

            val sol = Pad0BlindSweepPlanner.planSweepPath(board)
            assertNotNull("Expected optimal serpentine for ${cols}x$rows", sol)
            sol!!
            assertEquals("Optimal serpentine step count for ${cols}x$rows", total - 1, sol.stepCount)
            assertEquals(total, sol.waypoints.toSet().size)
            for (move in sol.moves) {
                assertFalse("Blind sweep must use strictly orthogonal moves", move.isDiagonal)
            }
        }
    }

    @Test
    fun blindSweepPlannerHandlesPartialBlindAndAvoidsTape() {
        // 1. Single top row (6 blind cells) -> exact 5-step straight sweep
        val rowBlind = BoardState(
            cols = 6,
            rows = 5,
            cells = List(30) { idx ->
                if (idx < 6) CellState(Element.HIDDEN, hazards = HazardBits.PAD_BLIND)
                else CellState(Element.FIRE)
            }
        )
        val rowSol = Pad0BlindSweepPlanner.planSweepPath(rowBlind)!!
        assertEquals(5, rowSol.stepCount)
        assertEquals((0..5).map { CellCoord(0, it) }.toSet(), rowSol.waypoints.toSet())

        // 2. Full blind with Tape on entire row 0 -> never enters row 0, visits all 24 passable cells!
        val tapeBoard = BoardState(
            cols = 6,
            rows = 5,
            cells = List(30) { CellState(Element.HIDDEN, hazards = HazardBits.PAD_BLIND) },
            tileFlags = List(30) { idx -> if (idx < 6) TileFlagBits.PAD_TAPE else TileFlagBits.NONE }
        )
        val tapeSol = Pad0BlindSweepPlanner.planSweepPath(tapeBoard, forceFullBoard = true)!!
        assertTrue("Must never enter Tape row 0", tapeSol.waypoints.none { it.row == 0 })
        assertEquals("Should visit all 24 passable cells", 24, tapeSol.waypoints.toSet().size)

        // 3. Clear board only triggers under FORCE_SWEEP_AND_SOLVE
        val clearBoard = BoardState(cols = 6, rows = 5, cells = List(30) { CellState(Element.WATER) })
        assertFalse(Pad0BlindSweepPlanner.shouldTriggerBlindSweep(clearBoard, Pad0BlindBoardMode.AUTO_SWEEP_AND_SOLVE))
        assertTrue(Pad0BlindSweepPlanner.shouldTriggerBlindSweep(clearBoard, Pad0BlindBoardMode.FORCE_SWEEP_AND_SOLVE))
    }
}
