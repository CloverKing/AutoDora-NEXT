package com.autodora.next.touch

import com.autodora.next.model.*
import org.junit.Assert.*
import org.junit.Test

class PadClassicSkillAutomatorTest {

    @Test
    fun evaluatesAllSixSlotsIncludingLeaderAndHelperInCastOrder() {
        val cells = MutableList(30) { CellState(Element.WATER) }
        cells[0] = CellState(Element.BOMB)
        cells[1] = CellState(Element.FIRE) // Only 1 Fire (< 12 threshold)
        val board = BoardState(cols = 6, rows = 5, cells = cells)

        val cfg = PadClassicActiveSkillConfig(
            autoCastEnabled = true,
            slots = listOf(
                Pad0SkillSlotRule(slotIndex = 1, enabled = true, castOrder = 2, triggerType = Pad0SkillTriggerType.SPECIFIC_WAVE, targetWave = 1),
                Pad0SkillSlotRule(slotIndex = 2, enabled = true, castOrder = 1, triggerType = Pad0SkillTriggerType.HAZARD_PRESENT, hazardKind = Pad0HazardTriggerKind.BOMB),
                Pad0SkillSlotRule(slotIndex = 3, enabled = true, castOrder = 4, triggerType = Pad0SkillTriggerType.MISSING_ELEMENT, targetElement = Element.FIRE.code, minOrbThreshold = 12),
                Pad0SkillSlotRule(slotIndex = 4, enabled = false, castOrder = 3, triggerType = Pad0SkillTriggerType.EVERY_TURN_LOOP),
                Pad0SkillSlotRule(slotIndex = 5, enabled = true, castOrder = 5, triggerType = Pad0SkillTriggerType.EVERY_TURN_LOOP), // Not ready
                Pad0SkillSlotRule(slotIndex = 6, enabled = true, castOrder = 3, triggerType = Pad0SkillTriggerType.EVERY_TURN_LOOP) // Helper!
            )
        )
        val ready = booleanArrayOf(true, true, true, true, false, true)

        val triggered = PadClassicSkillAutomator.evaluateTriggeredSlots(cfg, board, ready, currentWave = 1)
        assertEquals(listOf(2, 1, 6, 3), triggered.map { it.slotIndex })
    }

    @Test
    fun computesSixMonotonicHorizontalSlotCentersAboveBoard() {
        val geom = BoardGeometry(leftPx = 12f, topPx = 1400f, rightPx = 1092f, bottomPx = 2300f, cols = 6, rows = 5)
        val centers = (1..6).map { PadClassicSkillAutomator.computeSlotTapCenter(it, geom) }
        for (i in 0 until 5) {
            assertTrue("Slot ${i + 1} X must be strictly left of slot ${i + 2}", centers[i].x < centers[i + 1].x)
            assertEquals("All 6 cards share same Y row", centers[i].y, centers[i + 1].y, 0.01f)
        }
        assertTrue("Slot center Y must sit above board topPx", centers[0].y < geom.topPx)
        assertEquals(12f + 90f, centers[0].x, 0.5f)
        assertEquals(1092f - 90f, centers[5].x, 0.5f)
    }
}
