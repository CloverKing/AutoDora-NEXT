package com.autodora.next.model

import kotlinx.serialization.Serializable

/**
 * Supported match-3 orb-dragging games in AutoDora-NEXT.
 * Each profile maintains strictly isolated vision recognizers, ONNX models, calibration profiles,
 * presets, active-skill layouts, and UI terminology so TOS, P&D 0, and Classic P&D never interfere.
 */
@Serializable
enum class GameProfile(val code: String) {
    TOS("TOS"),
    PAD0("PAD0"),
    PAD_CLASSIC("PAD_CLASSIC");

    val isPadFamily: Boolean get() = this == PAD0 || this == PAD_CLASSIC

    companion object {
        fun fromCode(code: String?): GameProfile =
            entries.firstOrNull { it.code.equals(code, ignoreCase = true) } ?: TOS
    }
}

/**
 * Foreground Android package registry for automatic GameProfile switching via AccessibilityService.
 */
object GamePackageRegistry {
    private val TOS_EXACT = setOf(
        "com.madhead.tos.zh",
        "com.madhead.tos.en"
    )
    private val PAD0_EXACT = setOf(
        "jp.gungho.hangerss" // Official Google Play package ID for PUZZLE & DRAGONS 0
    )
    private val PAD_CLASSIC_EXACT = setOf(
        "jp.gungho.pad",     // Classic P&D Japanese (JP)
        "jp.gungho.paden",   // Classic P&D English / North America (NA/EN)
        "jp.gungho.padht",   // Classic P&D Hong Kong & Taiwan (HK/TW)
        "jp.gungho.padko"    // Classic P&D South Korea (KR)
    )

    fun detectProfile(packageName: String?): GameProfile? {
        if (packageName.isNullOrBlank()) return null
        val pkg = packageName.trim().lowercase()
        if (pkg in PAD0_EXACT || pkg.startsWith("jp.gungho.hangerss")) return GameProfile.PAD0
        if (pkg in PAD_CLASSIC_EXACT || pkg == "jp.gungho.pad" || pkg.startsWith("jp.gungho.pad")) {
            return GameProfile.PAD_CLASSIC
        }
        if (pkg in TOS_EXACT || pkg.startsWith("com.madhead.tos")) return GameProfile.TOS
        return null
    }
}

/**
 * P&D 0 supported board grid dimensions (standard 6x5, expanded 7x6, compact 5x4).
 */
@Serializable
enum class Pad0BoardSpec(val cols: Int, val rows: Int) {
    AUTO(0, 0),
    GRID_6X5(6, 5),
    GRID_7X6(7, 6),
    GRID_5X4(5, 4);

    companion object {
        fun fromOrdinalSafe(ord: Int?): Pad0BoardSpec =
            entries.getOrNull(ord ?: 0) ?: AUTO
    }
}

/**
 * Rule-based + macro trigger conditions for P&D 0 Active Skill Automation (1-6 monster slots).
 */
@Serializable
enum class Pad0SkillTriggerType {
    NONE,
    EVERY_TURN_LOOP,
    MISSING_ELEMENT,
    MISSING_HEART,
    HAZARD_PRESENT,
    SPECIFIC_WAVE
}

@Serializable
enum class Pad0HazardTriggerKind {
    ANY_HAZARD,
    BOMB,
    POISON,
    JAMMER,
    LOCKED,
    BLIND,
    TAPE
}

@Serializable
data class Pad0SkillSlotRule(
    val slotIndex: Int, // 1..5 (P&D 0 uses a 5-monster team!)
    val enabled: Boolean = false,
    val castOrder: Int = slotIndex, // 1..5 execution priority
    val triggerType: Pad0SkillTriggerType = Pad0SkillTriggerType.NONE,
    val targetElement: Int = 1, // 0..5 (Water..Heart) for MISSING_ELEMENT
    val minOrbThreshold: Int = 3, // e.g. <3 or <9 orbs triggers cast
    val hazardKind: Pad0HazardTriggerKind = Pad0HazardTriggerKind.ANY_HAZARD,
    val targetWave: Int = 1,
    val label: String = ""
)

@Serializable
data class Pad0ActiveSkillConfig(
    val autoCastEnabled: Boolean = false,
    val autoTapConfirmDialog: Boolean = true,
    val confirmTapXRatio: Float = 0.34f,
    val confirmTapYRatio: Float = 0.61f,
    val postCastSettleDelayMs: Long = 950L,
    val slots: List<Pad0SkillSlotRule> = (1..5).map { Pad0SkillSlotRule(slotIndex = it) }
)

/**
 * Classic Puzzle & Dragons 6-monster team Active Skill Automation config (slots 1..6: Leader + 4 Subs + Helper).
 */
@Serializable
data class PadClassicActiveSkillConfig(
    val autoCastEnabled: Boolean = false,
    val autoTapConfirmDialog: Boolean = true,
    val confirmTapXRatio: Float = 0.34f,
    val confirmTapYRatio: Float = 0.62f,
    val postCastSettleDelayMs: Long = 1050L,
    val slots: List<Pad0SkillSlotRule> = (1..6).map { Pad0SkillSlotRule(slotIndex = it) }
)

/**
 * Measured timing specification of a P&D 0 Roulette (转盘) cell.
 */
@Serializable
data class RouletteCellSpec(
    val row: Int,
    val col: Int,
    val periodMs: Long = 1000L,
    val phaseTimestampMs: Long = 0L,
    val cycleElements: List<Element> = listOf(
        Element.FIRE, Element.WATER, Element.WOOD,
        Element.LIGHT, Element.DARK, Element.HEART
    ),
    val currentIndex: Int = 0
) {
    /**
     * Computes milliseconds to wait from [nowMs] until [target] appears at the center of its cycle window.
     */
    fun waitMsForElement(target: Element, nowMs: Long): Long? {
        if (cycleElements.isEmpty() || periodMs <= 100L) return null
        val targetIdx = cycleElements.indexOf(target)
        if (targetIdx < 0) return null
        val cycleLen = cycleElements.size
        val elapsed = (nowMs - phaseTimestampMs).coerceAtLeast(0L)
        val stepsElapsed = (elapsed / periodMs).toInt()
        val liveIdx = (currentIndex + stepsElapsed) % cycleLen
        val msIntoStep = elapsed % periodMs
        val deltaSteps = (targetIdx - liveIdx + cycleLen) % cycleLen
        return if (deltaSteps == 0) {
            // If we are still in the first 60% of the current step, pull immediately; otherwise wait 1 full cycle
            if (msIntoStep < (periodMs * 0.60).toLong()) 0L
            else (cycleLen * periodMs - msIntoStep + periodMs / 4)
        } else {
            (deltaSteps * periodMs - msIntoStep + periodMs / 4).coerceAtLeast(0L)
        }
    }
}

@Serializable
data class RouletteExtractionStep(
    val rouletteCell: CellCoord,
    val targetElement: Element,
    val waitMs: Long,
    val stashCell: CellCoord
)

@Serializable
data class RouletteExtractionPlan(
    val steps: List<RouletteExtractionStep> = emptyList(),
    val projectedBoard: BoardState
)
