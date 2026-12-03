package com.autodora.next.touch

import com.autodora.next.model.*
import kotlinx.coroutines.delay

/**
 * Dual-mode (Rule-Condition + Sequential Macro) Active Skill Automator for Puzzle & Dragons 0.
 *
 * Evaluates 1..6 monster slots against the live board scan & skill-ready glow state,
 * taps triggered slots in priority `castOrder`, optionally confirms the in-game skill dialog,
 * and returns the count of skills cast so the caller can wait for board animation settle.
 */
object Pad0SkillAutomator {

    fun evaluateTriggeredSlots(
        config: Pad0ActiveSkillConfig,
        board: BoardState,
        readySlots: BooleanArray,
        currentWave: Int = 1,
        ignoreReadyCheck: Boolean = false
    ): List<Pad0SkillSlotRule> {
        if (!config.autoCastEnabled && !ignoreReadyCheck) return emptyList()

        val elemCounts = IntArray(6)
        var hasBomb = false
        var hasPoison = false
        var hasJammer = false
        var hasLocked = false
        var hasBlind = false
        var hasTape = false

        for (i in board.cells.indices) {
            val c = board.cells[i]
            if (c.element.isBasicElement) elemCounts[c.element.code]++
            if (c.element == Element.BOMB) hasBomb = true
            if (c.element == Element.POISON || c.element == Element.MORTAL_POISON) hasPoison = true
            if (c.element == Element.JAMMER) hasJammer = true
            if ((c.hazards and HazardBits.PAD_LOCKED) != 0) hasLocked = true
            if ((c.hazards and HazardBits.PAD_BLIND) != 0) hasBlind = true
            if ((board.tileFlags.getOrElse(i) { 0 } and TileFlagBits.PAD_TAPE) != 0) hasTape = true
        }
        val hasAnyHazard = hasBomb || hasPoison || hasJammer || hasLocked || hasBlind || hasTape

        return config.slots
            .filter { slot ->
                if (!slot.enabled) return@filter false
                val idx0 = slot.slotIndex - 1
                if (idx0 !in 0..4) return@filter false
                if (!ignoreReadyCheck && idx0 < readySlots.size && !readySlots[idx0]) return@filter false

                when (slot.triggerType) {
                    Pad0SkillTriggerType.NONE -> false
                    Pad0SkillTriggerType.EVERY_TURN_LOOP -> true
                    Pad0SkillTriggerType.MISSING_ELEMENT -> {
                        val el = slot.targetElement.coerceIn(0, 5)
                        elemCounts[el] < slot.minOrbThreshold.coerceAtLeast(1)
                    }
                    Pad0SkillTriggerType.MISSING_HEART -> {
                        elemCounts[Element.HEART.code] < slot.minOrbThreshold.coerceAtLeast(1)
                    }
                    Pad0SkillTriggerType.HAZARD_PRESENT -> when (slot.hazardKind) {
                        Pad0HazardTriggerKind.ANY_HAZARD -> hasAnyHazard
                        Pad0HazardTriggerKind.BOMB -> hasBomb
                        Pad0HazardTriggerKind.POISON -> hasPoison
                        Pad0HazardTriggerKind.JAMMER -> hasJammer
                        Pad0HazardTriggerKind.LOCKED -> hasLocked
                        Pad0HazardTriggerKind.BLIND -> hasBlind
                        Pad0HazardTriggerKind.TAPE -> hasTape
                    }
                    Pad0SkillTriggerType.SPECIFIC_WAVE -> slot.targetWave == currentWave
                }
            }
            .sortedWith(compareBy<Pad0SkillSlotRule> { it.castOrder }.thenBy { it.slotIndex })
    }

    fun computeSlotTapCenter(
        slotIndex: Int,
        geometry: BoardGeometry,
        isLandscape: Boolean
    ): ScreenPoint {
        // Real P&D 0 uses 5 monster cards centered above the HP bar & timer strip
        val clampedSlot = slotIndex.coerceIn(1, 5) - 1
        val barLeft = geometry.leftPx
        val barWidth = (geometry.rightPx - geometry.leftPx).coerceAtLeast(60f)
        val slotW = barWidth / 5f
        val x = barLeft + (clampedSlot + 0.5f) * slotW
        val offsetY = geometry.cellHeight * if (isLandscape) 0.85f else 1.15f
        val y = (geometry.topPx - offsetY).coerceAtLeast(24f)
        return ScreenPoint(x, y)
    }

    suspend fun executeTriggeredSkills(
        touchExecutor: TouchExecutor,
        config: Pad0ActiveSkillConfig,
        slotsToCast: List<Pad0SkillSlotRule>,
        geometry: BoardGeometry,
        screenWidthPx: Int,
        screenHeightPx: Int,
        isLandscape: Boolean
    ): Int {
        if (slotsToCast.isEmpty()) return 0
        var castCount = 0
        for (slot in slotsToCast) {
            val pt = computeSlotTapCenter(slot.slotIndex, geometry, isLandscape)
            val tapped = touchExecutor.performTap(pt.x, pt.y, holdMs = 45L)
            if (!tapped) continue
            castCount++
            if (config.autoTapConfirmDialog) {
                delay(240L)
                val cx = (screenWidthPx * config.confirmTapXRatio.coerceIn(0.1f, 0.9f))
                val cy = (screenHeightPx * config.confirmTapYRatio.coerceIn(0.1f, 0.9f))
                touchExecutor.performTap(cx, cy, holdMs = 45L)
            }
            delay(320L)
        }
        if (castCount > 0) {
            delay(config.postCastSettleDelayMs.coerceIn(300L, 2500L))
        }
        return castCount
    }
}
