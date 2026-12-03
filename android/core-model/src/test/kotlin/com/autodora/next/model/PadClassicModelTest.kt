package com.autodora.next.model

import org.junit.Assert.*
import org.junit.Test

class PadClassicModelTest {

    @Test
    fun gamePackageRegistryDetectsAllFourClassicPadRegionalPackages() {
        assertEquals(GameProfile.PAD_CLASSIC, GamePackageRegistry.detectProfile("jp.gungho.pad"))
        assertEquals(GameProfile.PAD_CLASSIC, GamePackageRegistry.detectProfile("jp.gungho.padEN"))
        assertEquals(GameProfile.PAD_CLASSIC, GamePackageRegistry.detectProfile("jp.gungho.padHT"))
        assertEquals(GameProfile.PAD_CLASSIC, GamePackageRegistry.detectProfile("jp.gungho.padKO"))

        // Strict separation from P&D 0 and Tower of Saviors
        assertEquals(GameProfile.PAD0, GamePackageRegistry.detectProfile("jp.gungho.hangerss"))
        assertEquals(GameProfile.TOS, GamePackageRegistry.detectProfile("com.madhead.tos.zh"))
        assertNull(GamePackageRegistry.detectProfile("com.example.other"))

        assertTrue(GameProfile.PAD_CLASSIC.isPadFamily)
        assertTrue(GameProfile.PAD0.isPadFamily)
        assertFalse(GameProfile.TOS.isPadFamily)
        assertEquals(GameProfile.PAD_CLASSIC, GameProfile.fromCode(GameProfile.PAD_CLASSIC.code))
    }

    @Test
    fun nailAndComboDropVariantsAndDamageStylesRoundTrip() {
        assertEquals(4, Variant.NAIL.code)
        assertEquals(5, Variant.COMBO_DROP.code)
        assertEquals(Variant.NAIL, Variant.fromCode(4))
        assertEquals(Variant.COMBO_DROP, Variant.fromCode(5))

        assertEquals(PadClassicDamageStyle.COMBO_FIRST, RuleConfig().padClassicDamageStyle)
        assertEquals(7, PadClassicDamageStyle.entries.size)
        for (style in PadClassicDamageStyle.entries) {
            assertEquals(style, PadClassicDamageStyle.fromCode(style.code))
        }
        assertEquals(PadClassicDamageStyle.COMBO_FIRST, PadClassicDamageStyle.fromCode(99))

        val skillCfg = PadClassicActiveSkillConfig()
        assertEquals(6, skillCfg.slots.size)
        assertEquals(listOf(1, 2, 3, 4, 5, 6), skillCfg.slots.map { it.slotIndex })
    }

    @Test
    fun roulettePlannerExtractsFifthHeartForClassicPadHeartLShield() {
        val cells = MutableList(30) { idx ->
            val el = when (idx) {
                0, 1, 2, 3 -> Element.HEART
                13 -> Element.JAMMER // Adjacent to roulette (2,2)=idx 14
                else -> Element.FIRE
            }
            CellState(element = el)
        }
        val flags = MutableList(30) { idx -> if (idx == 14) TileFlagBits.PAD_ROULETTE else TileFlagBits.NONE }
        val roulette = RouletteCellSpec(
            row = 2,
            col = 2,
            periodMs = 1000L,
            phaseTimestampMs = 20_000L,
            currentIndex = 0
        )
        val board = BoardState(cols = 6, rows = 5, cells = cells, tileFlags = flags, rouletteSpecs = listOf(roulette))
        val rules = RuleConfig(
            padClassicMode = true,
            padClassicRequireHeartL = true,
            pad0RouletteExtractEnabled = true,
            pad0MaxRouletteExtracts = 2
        )

        val plan = Pad0RoulettePlanner.planExtraction(board, rules, nowMs = 20_000L)
        assertEquals(1, plan.steps.size)
        assertEquals(Element.HEART, plan.steps[0].targetElement)
        assertEquals(5, plan.projectedBoard.cells.count { it.element == Element.HEART })
    }

    @Test
    fun blindSweepPlannerRespectsFixedStartAllowedTile() {
        val cells = List(30) { CellState(element = Element.HIDDEN, hazards = HazardBits.PAD_BLIND) }
        val fixedIdx = 2 * 6 + 2 // (2,2)
        val flags = List(30) { idx -> if (idx == fixedIdx) TileFlagBits.START_ALLOWED else TileFlagBits.NONE }
        val board = BoardState(cols = 6, rows = 5, cells = cells, tileFlags = flags)

        val sweep = Pad0BlindSweepPlanner.planSweepPath(board)
        assertNotNull("Sweep path should be non-null", sweep)
        assertEquals("Sweep path must start from Fixed Start (2,2)", CellCoord(2, 2), sweep!!.start)
        assertEquals("First waypoint must be Fixed Start (2,2)", CellCoord(2, 2), sweep.waypoints.first())
        assertEquals("Sweep path must visit all 30 blinded cells", 30, sweep.waypoints.toSet().size)
    }
}
