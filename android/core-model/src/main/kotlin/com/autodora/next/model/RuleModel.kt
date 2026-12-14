package com.autodora.next.model

import kotlinx.serialization.Serializable

@Serializable
enum class ElementPriority(val code: Int) {
    KEEP_AT_LEAST_ONE(-2),
    RESERVE(-1),
    NORMAL(0),
    HIGH(1)
}

@Serializable
enum class MatchTiming(val code: Int) {
    ANY(0),
    MUST_FIRST_WAVE(1),
    FORBID_FIRST_WAVE_ALLOW_CASCADE(2),
    FORBID_ALL(3)
}

@Serializable
enum class TargetShape(val code: Int) {
    ANY(0),
    SPLIT_3(1),
    COUNT_2(2),
    COUNT_4(3),
    COUNT_5(4),
    COUNT_6(5),
    COUNT_7(6),
    COUNT_8(7),
    COUNT_9(8),
    ROW(9),
    COLUMN(10),
    CROSS(11),
    L_SHAPE(12),
    T_SHAPE(13),
    SQUARE_2X2(14),
    CLEAR_ALL(15),
    SQUARE_3X3(16),
    CONNECT_10(17),
    CONNECT_12(18)
}

@Serializable
enum class NotEnoughPolicy(val code: Int) {
    MATCH_ANYWAY(0),
    KEEP(1)
}

@Serializable
enum class FourPlusPolicy(val code: Int) {
    MAX_COMBO(0),
    MAX_ORBS(1),
    SINGLE_GROUP(2)
}

@Serializable
enum class StartPointPreset(val code: Int) {
    ANY(0),
    BOTTOM_LEFT(1),
    BOTTOM_RIGHT(2)
}

@Serializable
enum class ComboParity(val code: Int) {
    ANY(0),
    ODD(1),
    EVEN(2)
}

@Serializable
enum class Wave1KindMode(val code: Int) {
    ANY(0),
    SAME_KIND_HEART_WILD(1),
    DISTINCT_KIND_HEART_WILD(2)
}

/**
 * Legacy AutoDora-inspired high-level global goal modes (全局求解目标模式).
 * Stored inside each Strategy Preset so players can express team goals cleanly.
 */
@Serializable
enum class StrategyGoalMode(val label: String, val shortLabel: String) {
    HIGH_COMBO("高连击", "高连击"),
    // Grouped parameterized goal modes (v2)
    N_COLOR_BALANCE("多色均衡", "多色均衡"),
    N_COLOR_ALL("多色全消", "多色全消"),
    SINGLE_COLOR_X_ORBS("单色多珠", "单色多珠"),
    MULTI_COLOR_X_ORBS("多色多珠", "多色多珠"),
    // Legacy aliases retained for seamless Room JSON migration
    THREE_COLORS("三色均衡", "三色"),
    FOUR_COLORS("四色均衡", "四色"),
    FIVE_COLORS("五色全消", "五色"),
    FIVE_ORBS_SINGLE("单色五珠", "单色5珠"),
    FIVE_ORBS_MULTI("多色五珠", "多色5珠"),
    SIX_ORBS("消六珠", "消6珠"),
    SEVEN_ORBS("消七珠", "消7珠"),
    EIGHT_ORBS("消八珠", "消8珠"),
    NINE_ORBS("消九珠", "消9珠");

    fun normalizedGroup(): StrategyGoalMode = when (this) {
        HIGH_COMBO -> HIGH_COMBO
        N_COLOR_BALANCE, THREE_COLORS, FOUR_COLORS -> N_COLOR_BALANCE
        N_COLOR_ALL, FIVE_COLORS -> N_COLOR_ALL
        SINGLE_COLOR_X_ORBS, FIVE_ORBS_SINGLE -> SINGLE_COLOR_X_ORBS
        MULTI_COLOR_X_ORBS, FIVE_ORBS_MULTI, SIX_ORBS, SEVEN_ORBS, EIGHT_ORBS, NINE_ORBS -> MULTI_COLOR_X_ORBS
    }

    fun defaultParamN(): Int = when (this) {
        THREE_COLORS -> 3
        FOUR_COLORS -> 4
        FIVE_COLORS, FIVE_ORBS_MULTI, SIX_ORBS, SEVEN_ORBS, EIGHT_ORBS, NINE_ORBS -> 5
        N_COLOR_ALL -> 5
        else -> 3
    }

    fun defaultParamX(): Int = when (this) {
        SIX_ORBS -> 6
        SEVEN_ORBS -> 7
        EIGHT_ORBS -> 8
        NINE_ORBS -> 9
        else -> 5
    }
}

@Serializable
data class ElementRule(
    val minMatchCount: Int = 3,
    val targetShape: TargetShape = TargetShape.ANY,
    val priority: ElementPriority = ElementPriority.NORMAL,
    val timing: MatchTiming = MatchTiming.ANY,
    val customWeight: Double = 1.0,
    val requireEnchanted: Boolean = false,
    val requireRace: Boolean = false,
    val clearAllFirstWave: Boolean = false,
    val exactFirstWaveCombos: Int = -1,
    val exactFirstWaveOrbs: Int = -1,
    val minFirstWaveOrbs: Int = 0,
    val minFirstWaveCombos: Int = 0,
    val maxTotalOrbs: Int = -1,
    val minTotalOrbs: Int = 0
)

@Serializable
data class ColumnAmeliorationRule(
    val enabled: Boolean = false,
    val minOrbs: Int = 4,
    val hardRequired: Boolean = false,
    val requiredElement: Int = -1
)

@Serializable
data class RowBonusRule(
    val enabled: Boolean = false,
    val hardRequired: Boolean = false,
    val requiredElement: Int = -1
)

@Serializable
data class PuzzleShieldRule(
    val enabled: Boolean = false,
    val strictNoExternalTouch: Boolean = true,
    val requiredElement: Int = -1,
    val requireEnchanted: Boolean = false,
    val requiredRaceTypesMask: Int = 0,
    val requireAnyRace: Boolean = false
)

@Serializable
data class TempBalanceRule(
    val enabled: Boolean = false,
    val upElem: Int = 1,
    val downElem: Int = 0,
    val targetDelta: Int = 0
)

@Serializable
data class CrossShieldRule(
    val requiredCount: Int = 0,
    val strict5Orbs: Boolean = true,
    val requiredElement: Int = -1,
    val requireDistinctColors: Boolean = false,
    val requiredElementsMask: Int = 0,
    val forbidCross: Boolean = false
)

@Serializable
data class ShapeShieldRule(
    val requireLCount: Int = 0,
    val requireTCount: Int = 0,
    val requireSquare2x2Count: Int = 0,
    val requireSquare3x3Count: Int = 0,
    val lElementsMask: Int = 0,
    val tElementsMask: Int = 0,
    val sq2x2ElementsMask: Int = 0,
    val sq3x3ElementsMask: Int = 0,
    val strictShape: Boolean = false,
    val requireDistinctColors: Boolean = false
)

@Serializable
enum class Pad0DamageStyle(val code: Int) {
    /** Split excess orbs cleanly into 3s for maximum combo count & 7C/10C/14C combo awakenings (best baseline without shape awakenings). */
    COMBO_FIRST(0),
    /** Build exact 4-orb Two-Pronged Attacks (2体攻撃 3.5x) while keeping high combos. */
    TPA_4_COMBO(1),
    /** Make a 5-orb Mass Attack sweep (全体攻撃) for multi-enemy waves + split rest into 3s. */
    MASS_5_COMBO(2),
    /** P&D 0 Connect-6 (つなげ消し: >=6 orbs ANY shape -> multiplicative 1.3^N) + split rest for combos. */
    CONNECT_6_COMBO(3),
    /** P&D 0 Connect-8 (>=8 orbs ANY shape -> multiplicative 1.3^N + automatic +1 Combo!) + split rest. */
    CONNECT_8_COMBO(4);

    companion object {
        fun fromCode(code: Int): Pad0DamageStyle = entries.firstOrNull { it.code == code } ?: COMBO_FIRST
    }
}

/**
 * Classic Puzzle & Dragons (パズル＆ドラゴンズ) Global Awakening / Damage Style.
 */
@Serializable
enum class PadClassicDamageStyle(val code: Int) {
    /** Split cleanly into 3-orb combos for maximum 7C (2x) / 10C (5x) combo multipliers. */
    COMBO_FIRST(0),
    /** Build exact 4-orb Two-Pronged Attacks (2体攻撃 2.2x + Unmatchable Recovery latent). */
    TPA_4_COMBO(1),
    /** Build strict FULL horizontal rows (列強化 +20%/awakening) + split rest into 3s. */
    ROW_6_COMBO(2),
    /** Connect >= 12 orbs of main color (超つなげ消し強化 12x) for super-gravity / farming. */
    CONNECT_12_COMBO(3),
    /** Build exact 3x3 square (ダメージ無効貫通 VDP 3.5x + void pierce). */
    VDP_3X3_COMBO(4),
    /** Build exact 5-orb T-shape (T字消し攻撃 8x + enhances matched orbs). */
    T_SHAPE_5_COMBO(5),
    /** Build exact 5-orb L-shape (L字消し攻撃 2.2x + full-board Lock clear). */
    L_SHAPE_5_COMBO(6);

    companion object {
        fun fromCode(code: Int): PadClassicDamageStyle = entries.firstOrNull { it.code == code } ?: COMBO_FIRST
    }
}

/**
 * Puzzle & Dragons 0 (パズドラゼロ) Blind / Full-Dark Board Handling Policy (全黑版/暗闇解盘策略).
 *
 * In P&D 0, Normal Blind (暗闇) turns orbs pitch-black until the dragged orb passes through each cell
 * (exact 1×1 cell reveal upon entry).
 *  - [OFF]: Standard solver only (no automatic blind sweep).
 *  - [AUTO_SWEEP_AND_SOLVE]: Default recommended. Automatically activates when >= 4 blind cells are
 *    detected: performs a brisk serpentine sweep over every blind cell WITHOUT lifting the finger,
 *    captures & recognizes the newly revealed full-color board while holding at the sweep endpoint,
 *    runs C++20 Fixed-Start fast solve (~150–220ms), and seamlessly continues dragging to finish a
 *    high-combo / awakening kill in the SAME turn!
 *  - [AUTO_SWEEP_ONLY]: Automatically sweeps every blind cell open cleanly and lifts (ideal for
 *    halved move-time debuffs or ultra-tight 7×6 turns where you prefer opening vision first).
 *  - [FORCE_SWEEP_AND_SOLVE]: Forces a full-board serpentine sweep + hold-replan regardless of CV
 *    blind count (manual fallback for custom skins or unusual darkened boards).
 */
@Serializable
enum class Pad0BlindBoardMode(val code: Int) {
    OFF(0),
    AUTO_SWEEP_AND_SOLVE(1),
    AUTO_SWEEP_ONLY(2),
    FORCE_SWEEP_AND_SOLVE(3);

    companion object {
        fun fromCode(code: Int): Pad0BlindBoardMode =
            entries.firstOrNull { it.code == code } ?: AUTO_SWEEP_AND_SOLVE
    }
}

@Serializable
data class RuleConfig(
    val goalMode: StrategyGoalMode = StrategyGoalMode.HIGH_COMBO,
    val goalParamN: Int = 3,                  // N colors (2..6) for N_COLOR_BALANCE / N_COLOR_ALL / MULTI_COLOR_X_ORBS
    val goalParamX: Int = 5,                  // X orbs (4..9) for SINGLE_COLOR_X_ORBS / MULTI_COLOR_X_ORBS
    val goalTargetElement: Int = -1,          // -1 = auto/high-priority, 0..5 = specific color for SINGLE_COLOR_X_ORBS
    val goalElementsMask: Int = 0,            // Optional specific element bitmask for N_COLOR_ALL / MULTI_COLOR_X_ORBS
    val useSystemSteps: Boolean = true,       // true = inherit System Settings maxSteps; false = Strategy overrides System
    val useSystemBeam: Boolean = true,        // true = inherit System Settings beamWidth; false = Strategy overrides System
    val useSystemDiagonal: Boolean = true,    // true = inherit System Settings allowDiagonal; false = Strategy overrides System
    val allowDiagonalMove: Boolean = true,
    val minSteps: Int = 0,
    val maxSteps: Int = 30,
    val exactSteps: Int = -1,
    val stepPenaltyWeight: Double = 0.08,
    val diagonalPenaltyWeight: Double = 0.45,
    val startPreset: StartPointPreset = StartPointPreset.ANY,
    val fixedStartCell: Int = -1,
    val requiredStartElementMask: Int = 0,
    val allowHitWeatheredToClear: Boolean = false,

    val useCharacterOrb: Boolean = false,
    val characterOrbCol: Int = 0,
    val characterOrbElement: Element = Element.FIRE,
    val autoDetectStartingBuoy: Boolean = true,
    val characterOrbAutoElement: Boolean = true,
    val requireCharOrbPass: Boolean = false,
    val requireCharOrbEnd: Boolean = false,

    val allowDiagonalMatch: Boolean = false,
    val compatibleLinkMask: List<Int> = List(6) { 1 shl it },
    val forceSplitThree: Boolean = false,
    val notEnoughPolicy: NotEnoughPolicy = NotEnoughPolicy.MATCH_ANYWAY,
    val fourPlusPolicy: FourPlusPolicy = FourPlusPolicy.MAX_COMBO,
    val preferEnchanted: Boolean = true,
    val preferRace: Boolean = false,

    val elementRules: List<ElementRule> = List(6) { ElementRule() },
    val columnRules: List<ColumnAmeliorationRule> = List(8) { ColumnAmeliorationRule() },
    val rowRules: List<RowBonusRule> = List(8) { RowBonusRule() },

    val minTotalCombo: Int = 0,
    val maxTotalCombo: Int = -1,
    val exactTotalCombo: Int = -1,
    val minFirstWaveCombo: Int = 0,
    val minFirstWaveElementalCombo: Int = 0,
    val exactFirstWaveCombo: Int = -1,
    val firstWaveOnlyScoring: Boolean = false,
    val disableCascades: Boolean = false,
    val comboParity: ComboParity = ComboParity.ANY,
    val comboParityFirstWaveOnly: Boolean = true,
    val sameComboAcrossEliminatedElements: Boolean = false,
    val wave1KindMode: Wave1KindMode = Wave1KindMode.ANY,
    val avoidSkyfallRisk: Boolean = true,
    val minSecondWaveCombo: Int = 0,
    val exactSecondWaveCombo: Int = -1,
    val requiredSecondWaveElementsMask: Int = 0,
    val requireEqualPairCombos: Boolean = false,
    val equalPairElemA: Int = 3,
    val equalPairElemB: Int = 4,
    val equalComboElementsMask: Int = 0,
    val equalPairMustBeNonZero: Boolean = true,
    val requiredSameElementCombos: Int = 0,
    val sameElementComboTarget: Int = -1,
    val unmatchableElementsMask: Int = 0,

    val exactFirstWaveTotalOrbs: Int = -1,
    val requireFirstWaveFullClear: Boolean = false,
    val requiredFirstWaveElementsMask: Int = 0,
    val requiredTotalElementsMask: Int = 0,
    val requiredEnchantedElementsMask: Int = 0,
    val requireAnyEnchantedOrb: Boolean = false,
    val requiredRaceElementsMask: Int = 0,
    val requiredRaceTypesMask: Int = 0,
    val forbidRaceTypesMask: Int = 0,
    val requireAnyRaceOrb: Boolean = false,
    val tempBalance: TempBalanceRule = TempBalanceRule(),
    val requireCharOrbFirstWave: Boolean = false,
    val forbidWeakenedOrbs: Boolean = false,
    val requireLuminousOrbClear: Boolean = false,
    val minDistinctElements: Int = 0,
    val maximizeElementOrbIndex: Int = -1,

    val puzzle1: PuzzleShieldRule = PuzzleShieldRule(),
    val puzzle2: PuzzleShieldRule = PuzzleShieldRule(),
    val crossShield: CrossShieldRule = CrossShieldRule(),
    val shapeShield: ShapeShieldRule = ShapeShieldRule(),

    val trailBurningEnabled: Boolean = false,
    val trailLength: Int = 0,
    val maxTrailHurts: Int = 0,
    val maxBurningTileHurts: Int = 0,
    val trailCorrosionEnabled: Boolean = false,
    val requiredUniqueCellsVisited: Int = 0,
    val maxMiasmaHits: Int = 0,
    val maxMudHits: Int = 0,
    val mustClearElectrified: Boolean = true,
    val mustClearBloodDrain: Boolean = true,
    val mustClearBurning: Boolean = false,
    val mustClearBomb: Boolean = false,
    val mustClearFoam: Boolean = true,
    val mustClearLockedHurt: Boolean = true,
    val prioritizeLockedAtkDown: Boolean = true,
    val avoidCorroded: Boolean = true,
    val prioritizeLuminous: Boolean = true,
    val prioritizeFrozen: Boolean = true,
    val prioritizePetrifiedClear: Boolean = true,

    // Puzzle & Dragons 0 (P&D 0) Dedicated Rules
    val pad0Mode: Boolean = false,
    val pad0MustClearBombs: Boolean = true,
    val pad0AvoidPoison: Boolean = true,
    val pad0AvoidMortalPoison: Boolean = true,
    val pad0JammerPolicy: Int = 0, // 0=Ignore, 1=Soft Clear, 2=Hard Clear All
    val pad0RequireHeartColumnFua: Boolean = false,
    val pad0RequireHeart3x3Sfua: Boolean = false,
    val pad0PreferLUnlock: Boolean = true,
    val pad0AvoidRouletteMatches: Boolean = true,
    val pad0RouletteExtractEnabled: Boolean = true,
    val pad0MaxRouletteExtracts: Int = 2,
    val pad0DamageStyle: Pad0DamageStyle = Pad0DamageStyle.COMBO_FIRST,
    val pad0BlindBoardMode: Pad0BlindBoardMode = Pad0BlindBoardMode.AUTO_SWEEP_AND_SOLVE,

    // Classic Puzzle & Dragons (パズル＆ドラゴンズ) Dedicated Rules
    val padClassicMode: Boolean = false,
    val padClassicDamageStyle: PadClassicDamageStyle = PadClassicDamageStyle.COMBO_FIRST,
    val padClassicRequireHeartL: Boolean = false,
    val padClassicCrossClearSuperBlind: Boolean = true,
    val padClassicPrioritizeNail: Boolean = true,
    val padClassicAutoFixedStart: Boolean = true,

    val beamWidth: Int = 180,
    val maxTimeMs: Int = 500,
    val numThreads: Int = 0,
    val topK: Int = 5,
    val earlyStopOnGoal: Boolean = false
)

@Serializable
data class MatchSummary(
    val element: Element,
    val orbCount: Int,
    val wave: Int,
    val hasEnchanted: Boolean
)

@Serializable
data class SolutionPath(
    val start: CellCoord,
    val usedCharacterOrb: Boolean,
    val characterOrbCol: Int,
    val moves: List<Direction>,
    val waypoints: List<CellCoord>,
    val stepCount: Int,
    val firstWaveCombo: Int,
    val totalCombo: Int,
    val firstWaveOrbs: Int,
    val totalOrbs: Int,
    val allHardConstraintsMet: Boolean,
    val satisfiedFlags: Int,
    val failedFlags: Int,
    val score: Double,
    val tag: String,
    val groups: List<MatchSummary>
)

@Serializable
data class SolveOutput(
    val solutions: List<SolutionPath>,
    val statesExpanded: Long,
    val statesEvaluated: Long,
    val elapsedMs: Double,
    val interrupted: Boolean,
    val timedOut: Boolean
)
