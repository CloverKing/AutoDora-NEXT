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
}
