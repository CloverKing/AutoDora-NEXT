package com.autodora.next.vision

import com.autodora.next.model.BoardState
import com.autodora.next.model.BoardVisualHints
import com.autodora.next.model.CellState
import com.autodora.next.model.Element
import com.autodora.next.model.HazardBits
import com.autodora.next.model.RaceType
import com.autodora.next.model.TileFlagBits
import com.autodora.next.model.Variant
import kotlin.math.max

/**
 * Shared tensor schema constants aligned 1:1 with `ml/schema.py` & `AutoDoraOrbNetV1`.
 * Single output vector length = 47 per cell:
 *   [0]      is_rune (1)
 *   [1..9]   element softmax (9) -> Element.code 0..8
 *   [10..13] variant softmax (4) -> Variant.code 0..3
 *   [14..21] race softmax (8)    -> RaceType.code 0..7
 *   [22..38] hazards sigmoid (17)
 *   [39..46] tile_overlay sigmoid (8)
 */
object OrbNetSchema {
    const val SCHEMA_VERSION = 1
    const val INPUT_SIZE = 64
    const val OUTPUT_DIM = 47

    const val OFFSET_IS_RUNE = 0
    const val OFFSET_ELEMENT = 1
    const val NUM_ELEMENTS = 9
    const val OFFSET_VARIANT = 10
    const val NUM_VARIANTS = 4
    const val OFFSET_RACE = 14
    const val NUM_RACES = 8
    const val OFFSET_HAZARDS = 22
    const val NUM_HAZARDS = 17
    const val OFFSET_TILE_OVERLAY = 39
    const val NUM_TILE_OVERLAYS = 8

    val HAZARD_NAMES = arrayOf(
        "WEATHERED",
        "ELECTRIFIED",
        "FROZEN",
        "ICE_SEALED",
        "BLOOD_DRAIN_LOCKED",
        "PETRIFIED",
        "BOMB",
        "QUESTION",
        "BLACK_WHITE",
        "PURGATORY_FIRE",
        "EVIL_ENERGY",
        "THORN",
        "COAGULATED",
        "FOAM",
        "LUMINOUS",
        "MAGIC_ORB",
        "BLOOD_THORN"
    )

    val HAZARD_BITS_MAP = intArrayOf(
        HazardBits.WEATHERED,
        HazardBits.ELECTRIFIED,
        HazardBits.FROZEN,
        HazardBits.ICE_SEALED,
        HazardBits.BLOOD_DRAIN,
        HazardBits.PETRIFIED,
        HazardBits.BOMB,
        HazardBits.QUESTION,
        HazardBits.BLACK_WHITE,
        HazardBits.PURGATORY_FIRE,
        HazardBits.EVIL_ENERGY,
        HazardBits.THORN,
        HazardBits.COAGULATED,
        HazardBits.FOAM,
        HazardBits.LUMINOUS,
        HazardBits.MAGIC_ORB,
        HazardBits.BLOOD_THORN
    )

    val TILE_OVERLAY_NAMES = arrayOf(
        "PUZZLE",
        "STORM",
        "SHATTERED",
        "BURNING_TILE",
        "SCORCHING_TILE",
        "END_FORBIDDEN_BLOODBATH",
        "BLACK_HOLE",
        "TRAFFIC_LIGHT_MARKER"
    )

    // Mapped tile overlay flags safely fused per cell (PUZZLE & TRAFFIC_LIGHT remain CV geometric authority)
    val TILE_OVERLAY_BITS_MAP = intArrayOf(
        TileFlagBits.NONE,         // PUZZLE handled cleanly by Jordan-curve perimeter solver
        TileFlagBits.STORM,
        TileFlagBits.SHATTERED,
        TileFlagBits.BURNING_TILE,
        TileFlagBits.SCORCHING_TILE,
        TileFlagBits.END_FORBIDDEN,
        TileFlagBits.BLACK_HOLE,
        TileFlagBits.NONE          // TRAFFIC_LIGHT_MARKER handled by board-wide unique Start/End detector
    )

    const val IDX_HAZ_FROZEN = 2
    const val IDX_HAZ_ICE_SEALED = 3
    const val IDX_HAZ_QUESTION = 7
    const val IDX_HAZ_BLACK_WHITE = 8
    const val IDX_HAZ_THORN = 11
    const val IDX_OV_STORM = 1
    const val IDX_OV_SHATTERED = 2
    const val IDX_OV_BURNING = 3
    const val IDX_OV_SCORCHING = 4
    const val IDX_OV_BLOODBATH = 5
    const val IDX_OV_BLACK_HOLE = 6

    // Phase 4 V4 Full-Spectrum Pure-Real Extension (`OUTPUT_DIM_V4 = 68`)
    const val SCHEMA_VERSION_V4 = 4
    const val OUTPUT_DIM_V4 = 68
    const val OFFSET_EXTRA_STATES = 47
    const val NUM_EXTRA_STATES = 14
    const val OFFSET_CORNER_MARKS = 61
    const val NUM_CORNER_MARKS = 7

    val EXTRA_STATE_NAMES = arrayOf(
        "BLESSED_SHIELD",
        "MUSIC_ORB",
        "STICKY_CORROSION",
        "MIASMA",
        "CHAR_ORB_TERRAIN",
        "LIGHT_PRISON",
        "BARRIER_TERRAIN",
        "TIME_REDUCE_TERRAIN",
        "MUD_SWAMP",
        "BOARD_STARTING_BUOY",
        "CORRODED",
        "WITHERED_VINE",
        "SLEEP",
        "FLAME_TERRAIN"
    )

    val EXTRA_STATE_TILE_FLAG_MAP = intArrayOf(
        TileFlagBits.BLESSED_SHIELD,           // 0  BLESSED_SHIELD
        TileFlagBits.NONE,                     // 1  MUSIC_ORB
        TileFlagBits.TRAIL_CORROSION,          // 2  STICKY_CORROSION
        TileFlagBits.MIASMA,                   // 3  MIASMA
        TileFlagBits.CHAR_ORB_PASS,            // 4  CHAR_ORB_TERRAIN
        TileFlagBits.NONE,                     // 5  LIGHT_PRISON (HazardBits)
        TileFlagBits.BARRIER_FIRST_WAVE_ONLY,  // 6  BARRIER_TERRAIN
        TileFlagBits.NONE,                     // 7  TIME_REDUCE_TERRAIN
        TileFlagBits.NONE,                     // 8  MUD_SWAMP
        TileFlagBits.NONE,                     // 9  BOARD_STARTING_BUOY
        TileFlagBits.NONE,                     // 10 CORRODED (HazardBits)
        TileFlagBits.NONE,                     // 11 WITHERED_VINE (HazardBits)
        TileFlagBits.NONE,                     // 12 SLEEP (HazardBits)
        TileFlagBits.BURNING_TILE              // 13 FLAME_TERRAIN
    )

    val EXTRA_STATE_HAZARD_BIT_MAP = intArrayOf(
        HazardBits.NONE,                       // 0  BLESSED_SHIELD
        HazardBits.NONE,                       // 1  MUSIC_ORB
        HazardBits.STICKY_ORB,                 // 2  STICKY_CORROSION
        HazardBits.NONE,                       // 3  MIASMA
        HazardBits.NONE,                       // 4  CHAR_ORB_TERRAIN
        HazardBits.LIGHT_PRISON,               // 5  LIGHT_PRISON
        HazardBits.NONE,                       // 6  BARRIER_TERRAIN
        HazardBits.NONE,                       // 7  TIME_REDUCE_TERRAIN
        HazardBits.NONE,                       // 8  MUD_SWAMP
        HazardBits.NONE,                       // 9  BOARD_STARTING_BUOY
        HazardBits.CORRODED,                   // 10 CORRODED
        HazardBits.WITHERED_VINE,              // 11 WITHERED_VINE
        HazardBits.SLEEP,                      // 12 SLEEP
        HazardBits.NONE                        // 13 FLAME_TERRAIN
    )

    val CORNER_MARK_NAMES = arrayOf(
        "NONE",
        "CHASE",
        "GAZE",
        "SCORCH_MARK",
        "WEATHER_OMEN",
        "VOID_MARK",
        "POWER_MARK"
    )

    const val IDX_EXTRA_BLESSED_SHIELD = 0
    const val IDX_EXTRA_MUSIC_ORB = 1
    const val IDX_EXTRA_STICKY_CORROSION = 2
    const val IDX_EXTRA_MIASMA = 3
    const val IDX_EXTRA_CHAR_ORB_TERRAIN = 4
    const val IDX_EXTRA_LIGHT_PRISON = 5
    const val IDX_EXTRA_BARRIER_TERRAIN = 6
    const val IDX_EXTRA_BOARD_STARTING_BUOY = 9
    const val IDX_CORNER_VOID_MARK = 5
    const val IDX_CORNER_POWER_MARK = 6

    // Team Portrait Bar (`#87` Member Starting Buoy) specification
    const val TEAM_BAR_HEIGHT = 72
    const val TEAM_BAR_WIDTH = 384
    const val TEAM_BAR_TOP_CELL_RATIO = 1.50f
    const val TEAM_BAR_BOTTOM_CELL_RATIO = 0.38f
    const val TEAM_BAR_BUOY_CLASSES = 7
    const val TEAM_BAR_ATTR_CLASSES = 6
}

data class CellModelPrediction(
    val isRune: Float,
    val elementProbs: FloatArray,
    val variantProbs: FloatArray,
    val raceProbs: FloatArray,
    val hazardProbs: FloatArray,
    val tileOverlayProbs: FloatArray,
    val extraStateProbs: FloatArray = FloatArray(OrbNetSchema.NUM_EXTRA_STATES),
    val cornerMarkProbs: FloatArray = FloatArray(OrbNetSchema.NUM_CORNER_MARKS) { if (it == 0) 1f else 0f }
) {
    fun bestElement(): Pair<Element, Float> {
        var bestIdx = Element.UNKNOWN.code
        var bestP = -1f
        for (i in 0 until OrbNetSchema.NUM_ELEMENTS) {
            if (elementProbs[i] > bestP) {
                bestP = elementProbs[i]
                bestIdx = i
            }
        }
        return Element.fromCode(bestIdx) to bestP
    }

    fun bestMatchableElement(): Pair<Element, Float> {
        var bestIdx = 0
        var bestP = -1f
        for (i in 0 until 6) {
            if (elementProbs[i] > bestP) {
                bestP = elementProbs[i]
                bestIdx = i
            }
        }
        return Element.fromCode(bestIdx) to bestP
    }

    fun bestVariant(): Pair<Variant, Float> {
        var bestIdx = 0
        var bestP = -1f
        for (i in 0 until OrbNetSchema.NUM_VARIANTS) {
            if (variantProbs[i] > bestP) {
                bestP = variantProbs[i]
                bestIdx = i
            }
        }
        return Variant.fromCode(bestIdx) to bestP
    }

    fun bestRace(): Pair<RaceType, Float> {
        var bestIdx = 0
        var bestP = -1f
        for (i in 0 until OrbNetSchema.NUM_RACES) {
            if (raceProbs[i] > bestP) {
                bestP = raceProbs[i]
                bestIdx = i
            }
        }
        return RaceType.fromCode(bestIdx) to bestP
    }

    fun bestCornerMark(): Pair<Int, Float> {
        var bestIdx = 0
        var bestP = -1f
        for (i in 0 until minOf(OrbNetSchema.NUM_CORNER_MARKS, cornerMarkProbs.size)) {
            if (cornerMarkProbs[i] > bestP) {
                bestP = cornerMarkProbs[i]
                bestIdx = i
            }
        }
        return bestIdx to bestP
    }

    companion object {
        fun fromOutputRow(row: FloatArray, offset: Int = 0): CellModelPrediction {
            require(row.size >= offset + OrbNetSchema.OUTPUT_DIM) {
                "Expected >= ${offset + OrbNetSchema.OUTPUT_DIM} floats, got ${row.size}"
            }
            val el = FloatArray(OrbNetSchema.NUM_ELEMENTS) { i -> row[offset + OrbNetSchema.OFFSET_ELEMENT + i] }
            val va = FloatArray(OrbNetSchema.NUM_VARIANTS) { i -> row[offset + OrbNetSchema.OFFSET_VARIANT + i] }
            val rc = FloatArray(OrbNetSchema.NUM_RACES) { i -> row[offset + OrbNetSchema.OFFSET_RACE + i] }
            val hz = FloatArray(OrbNetSchema.NUM_HAZARDS) { i -> row[offset + OrbNetSchema.OFFSET_HAZARDS + i] }
            val ov = FloatArray(OrbNetSchema.NUM_TILE_OVERLAYS) { i -> row[offset + OrbNetSchema.OFFSET_TILE_OVERLAY + i] }
            val ex = if (row.size >= offset + OrbNetSchema.OFFSET_EXTRA_STATES + OrbNetSchema.NUM_EXTRA_STATES) {
                FloatArray(OrbNetSchema.NUM_EXTRA_STATES) { i -> row[offset + OrbNetSchema.OFFSET_EXTRA_STATES + i] }
            } else {
                FloatArray(OrbNetSchema.NUM_EXTRA_STATES)
            }
            val mk = if (row.size >= offset + OrbNetSchema.OUTPUT_DIM_V4) {
                FloatArray(OrbNetSchema.NUM_CORNER_MARKS) { i -> row[offset + OrbNetSchema.OFFSET_CORNER_MARKS + i] }
            } else {
                FloatArray(OrbNetSchema.NUM_CORNER_MARKS) { if (it == 0) 1f else 0f }
            }
            return CellModelPrediction(
                isRune = row[offset + OrbNetSchema.OFFSET_IS_RUNE],
                elementProbs = el,
                variantProbs = va,
                raceProbs = rc,
                hazardProbs = hz,
                tileOverlayProbs = ov,
                extraStateProbs = ex,
                cornerMarkProbs = mk
            )
        }
    }
}

data class HybridFusionConfig(
    val minIsRuneProb: Float = 0.35f,
    val overrideLowConfElementProb: Float = 0.62f,
    val overrideNormalElementProb: Float = 0.88f,
    val recoverMonochromeElementProb: Float = 0.56f,
    val acceptHiddenQuestionProb: Float = 0.82f,
    val acceptRaceProb: Float = 0.82f,
    val acceptWeakenedProb: Float = 0.75f,
    val acceptEnchantedProb: Float = 0.80f,
    val acceptMemberBuoyProb: Float = 0.75f,
    val acceptVoidMarkProb: Float = 0.85f,
    val requireCvRaceGateOnCleanBrightOrbs: Boolean = false,
    val hazardThresholds: FloatArray = FloatArray(OrbNetSchema.NUM_HAZARDS) { 0.78f },
    val overlayThresholds: FloatArray = FloatArray(OrbNetSchema.NUM_TILE_OVERLAYS) { 0.80f },
    val extraStateThresholds: FloatArray = FloatArray(OrbNetSchema.NUM_EXTRA_STATES) { 1.01f }
)

/**
 * Confidence-gated fusion between CvBoardRecognizer and ONNX Multi-Head Grid Transformer:
 *  - Preserves CV board-level geometric detectors (Starting Buoy, Jordan-curve Puzzle polygons,
 *    Traffic Light Start/End, and Storm full-column tornado tips).
 *  - Uses ONNX AI to recover elements under Monochrome/Weakened/darkened states, identify all 7 Races,
 *    detect C-class mechanics (Coagulated, Blood-Thorn, Magic Orb, Foam, Luminous, Weathered, Scorching,
 *    Black Hole), and boost A-class hazard accuracy across all 6 element hues.
 */
object HybridFusionPolicy {

    private val REAL_DOMAIN_SHARED_HAZ_INDICES = setOf(0, 1, 2, 3, 4, 5, 6, 8)

    private fun blendPredictions(
        v3: CellModelPrediction,
        v2: CellModelPrediction?
    ): CellModelPrediction {
        if (v2 == null) return v3
        val el = FloatArray(OrbNetSchema.NUM_ELEMENTS) { i -> 0.58f * v3.elementProbs[i] + 0.42f * v2.elementProbs[i] }
        val va = FloatArray(OrbNetSchema.NUM_VARIANTS) { i -> 0.58f * v3.variantProbs[i] + 0.42f * v2.variantProbs[i] }
        val rc = FloatArray(OrbNetSchema.NUM_RACES) { i -> 0.68f * v3.raceProbs[i] + 0.32f * v2.raceProbs[i] }
        val hz = FloatArray(OrbNetSchema.NUM_HAZARDS) { i ->
            if (i in REAL_DOMAIN_SHARED_HAZ_INDICES) {
                0.68f * v3.hazardProbs[i] + 0.32f * v2.hazardProbs[i]
            } else {
                v3.hazardProbs[i]
            }
        }
        val ov = v3.tileOverlayProbs.copyOf()
        return CellModelPrediction(
            isRune = 0.60f * v3.isRune + 0.40f * v2.isRune,
            elementProbs = el,
            variantProbs = va,
            raceProbs = rc,
            hazardProbs = hz,
            tileOverlayProbs = ov,
            extraStateProbs = v3.extraStateProbs.copyOf(),
            cornerMarkProbs = v3.cornerMarkProbs.copyOf()
        )
    }

    fun fuse(
        cvResult: RecognitionResult,
        predictions: List<CellModelPrediction>,
        totalElapsedMs: Double = cvResult.elapsedMs,
        config: HybridFusionConfig = HybridFusionConfig(),
        visualHints: BoardVisualHints = BoardVisualHints(),
        v2RealPredictions: List<CellModelPrediction>? = null,
        memberBuoyProbs: FloatArray? = null,
        memberAttrProbs: Array<FloatArray>? = null
    ): RecognitionResult {
        val board = cvResult.board
        val total = board.cols * board.rows
        if (predictions.size != total) return cvResult

        val outCells = ArrayList<CellState>(total)
        val outFlags = board.tileFlags.toMutableList()
        val lowConf = ArrayList<Int>()
        var confSum = 0f
        var questionCount = 0
        var raceCount = 0

        for (idx in 0 until total) {
            val cvCell = board.cells[idx]
            val cvFlag = outFlags[idx]
            val v3Pred = predictions[idx]
            val v2Pred = v2RealPredictions?.getOrNull(idx)
            val pred = blendPredictions(v3Pred, v2Pred)

            val isStormCv = (cvFlag and TileFlagBits.STORM) != 0
            val isShatteredCv = (cvFlag and TileFlagBits.SHATTERED) != 0
            val isLaserStickyCv = (cvFlag and TileFlagBits.STICKY_TILE) != 0

            // Skip CNN fusion when CV already locked Storm/Shattered or CNN says non-board pixel
            if (isStormCv || isShatteredCv || pred.isRune < config.minIsRuneProb) {
                val safeCell = when {
                    isStormCv -> CellState(
                        element = Element.UNKNOWN,
                        variant = Variant.NORMAL,
                        hazards = HazardBits.NONE,
                        confidence = max(cvCell.confidence, 0.88f),
                        race = RaceType.NONE
                    )
                    isShatteredCv -> CellState(
                        element = Element.EMPTY,
                        variant = Variant.NORMAL,
                        hazards = HazardBits.NONE,
                        confidence = max(cvCell.confidence, 0.86f),
                        race = RaceType.NONE
                    )
                    else -> cvCell
                }
                outCells.add(safeCell)
                confSum += safeCell.confidence
                if (!isStormCv && !isShatteredCv && (safeCell.element == Element.HIDDEN || (safeCell.hazards and HazardBits.QUESTION) != 0)) {
                    questionCount++
                }
                if (safeCell.variant == Variant.RACE || safeCell.race != RaceType.NONE) raceCount++
                if (!isStormCv && !isShatteredCv && safeCell.confidence < CvBoardRecognizer.LOW_CONFIDENCE_THRESHOLD) {
                    lowConf.add(idx)
                }
                continue
            }

            // 1) Fuse per-cell tile overlays (Scorching, Black Hole, Bloodbath, Burning, Shattered, Storm)
            //    modulated by 18-dim BoardVisualHints (SkillPriorVisionFilter)
            var fusedFlags = cvFlag
            for (oi in 0 until OrbNetSchema.NUM_TILE_OVERLAYS) {
                val bit = OrbNetSchema.TILE_OVERLAY_BITS_MAP[oi]
                if (bit == TileFlagBits.NONE) continue
                if (isLaserStickyCv && (bit == TileFlagBits.BURNING_TILE || bit == TileFlagBits.SCORCHING_TILE || bit == TileFlagBits.STORM)) continue
                val baseTh = config.overlayThresholds[oi].coerceIn(0.74f, 1.05f)
                val priorDelta = when (oi) {
                    OrbNetSchema.IDX_OV_BURNING -> if (visualHints.hasBurning) -0.08f else 0f
                    OrbNetSchema.IDX_OV_SCORCHING -> if (visualHints.hasScorching) -0.08f else 0f
                    OrbNetSchema.IDX_OV_BLOODBATH -> if (visualHints.hasBloodbath) -0.08f else 0f
                    OrbNetSchema.IDX_OV_BLACK_HOLE -> if (visualHints.hasBlackHole) -0.08f else 0f
                    OrbNetSchema.IDX_OV_SHATTERED -> if (visualHints.hasShattered) -0.08f else 0f
                    else -> 0f
                }
                val th = if (baseTh > 1.0f) baseTh else (baseTh + priorDelta).coerceIn(0.70f, 0.99f)
                if (pred.tileOverlayProbs[oi] >= th) {
                    fusedFlags = fusedFlags or bit
                }
            }
            val nowStorm = (fusedFlags and TileFlagBits.STORM) != 0
            val nowShattered = (fusedFlags and TileFlagBits.SHATTERED) != 0
            if (nowShattered || nowStorm) {
                outFlags[idx] = if (nowShattered) (fusedFlags and TileFlagBits.STORM.inv()) else fusedFlags
                val sCell = CellState(
                    element = if (nowShattered) Element.EMPTY else Element.UNKNOWN,
                    variant = Variant.NORMAL,
                    hazards = HazardBits.NONE,
                    confidence = max(
                        cvCell.confidence,
                        pred.tileOverlayProbs[if (nowShattered) OrbNetSchema.IDX_OV_SHATTERED else OrbNetSchema.IDX_OV_STORM]
                    ),
                    race = RaceType.NONE
                )
                outCells.add(sCell)
                confSum += sCell.confidence
                continue
            }
            outFlags[idx] = fusedFlags

            // 2) Fuse hazards (preserving CV detections + adding high-confidence CNN hazards + SkillPriorVisionFilter)
            var fusedHazards = cvCell.hazards
            for (hi in 0 until OrbNetSchema.NUM_HAZARDS) {
                val bit = OrbNetSchema.HAZARD_BITS_MAP[hi]
                if (bit == HazardBits.NONE) continue
                if (isLaserStickyCv && (bit == HazardBits.PURGATORY_FIRE ||
                        (bit == HazardBits.ELECTRIFIED && !visualHints.hasElectrified) ||
                        ((bit == HazardBits.FROZEN || bit == HazardBits.ICE_SEALED) && !visualHints.hasFrozenOrPetrified))
                ) {
                    continue
                }
                val baseTh = config.hazardThresholds[hi].coerceIn(0.74f, 1.05f)
                val priorDelta = when (bit) {
                    HazardBits.ELECTRIFIED -> if (visualHints.hasElectrified) -0.10f else 0f
                    HazardBits.PURGATORY_FIRE -> if (visualHints.hasPurgatoryFire) -0.10f else 0f
                    HazardBits.FROZEN, HazardBits.ICE_SEALED, HazardBits.PETRIFIED ->
                        if (visualHints.hasFrozenOrPetrified) -0.08f else 0f
                    HazardBits.WEATHERED, HazardBits.BOMB ->
                        if (visualHints.hasWeatheredOrBomb) -0.08f else 0f
                    else -> 0f
                }
                val th = if (baseTh > 1.0f) baseTh else (baseTh + priorDelta).coerceIn(0.68f, 0.99f)
                if (pred.hazardProbs[hi] >= th) {
                    fusedHazards = fusedHazards or bit
                }
            }
            fusedHazards = SkillPriorVisionFilter.filterCellHazards(fusedHazards, pred, visualHints)

            // 2b) Fuse V4 14-dim extra states (Blessed Shield, Sticky Corrosion, Miasma, Char Orb Terrain,
            //     Light Prison, Barrier Terrain, Corroded, Withered Vine, Sleep, Flame Terrain)
            if (pred.extraStateProbs.size >= OrbNetSchema.NUM_EXTRA_STATES) {
                for (ei in 0 until OrbNetSchema.NUM_EXTRA_STATES) {
                    val th = config.extraStateThresholds.getOrElse(ei) { 1.01f }
                    if (th > 1.0f) continue
                    if (pred.extraStateProbs[ei] >= th) {
                        val tf = OrbNetSchema.EXTRA_STATE_TILE_FLAG_MAP[ei]
                        if (tf != TileFlagBits.NONE) {
                            fusedFlags = fusedFlags or tf
                            outFlags[idx] = fusedFlags
                        }
                        val hb = OrbNetSchema.EXTRA_STATE_HAZARD_BIT_MAP[ei]
                        if (hb != HazardBits.NONE) {
                            fusedHazards = fusedHazards or hb
                        }
                    }
                }
            }

            // 2c) Fuse V4 corner marks: Void Mark (`#16 虛之印記`, 10 stacks = summoner death) -> HazardBits.RESERVE
            //     so C++20 solver avoids breaking marked orbs and keeps surviving Void Mark orbs skyfall-safe.
            val (cornerIdx, cornerProb) = pred.bestCornerMark()
            if (cornerIdx == OrbNetSchema.IDX_CORNER_VOID_MARK && config.acceptVoidMarkProb <= 1.0f) {
                val voidMarkTh = if (visualHints.hasVoidMark) {
                    (config.acceptVoidMarkProb - 0.13f).coerceIn(0.68f, 0.99f)
                } else {
                    maxOf(config.acceptVoidMarkProb, 0.88f).coerceIn(0.75f, 0.99f)
                }
                if (cornerProb >= voidMarkTh) {
                    fusedHazards = fusedHazards or HazardBits.RESERVE
                }
            }

            // 2d) Physical mutual exclusion & neural veto for known CV false positives:
            //  - ToS Blessed Shield orbs (`加護符石`) cannot simultaneously be Ice-Sealed or Thorn
            //    (white shield frame on Dark/Light orbs otherwise fools rule-based HSV edges).
            //  - When the neural THORN head is active (`BoardMasterV4` scores 0.999+ on real Thorn
            //    orbs and 0/27k FPs), veto CV-only THORN when neural THORN confidence is near zero.
            if ((fusedFlags and TileFlagBits.BLESSED_SHIELD) != 0) {
                fusedHazards = fusedHazards and (HazardBits.ICE_SEALED or HazardBits.THORN).inv()
            }
            val thornTh = config.hazardThresholds.getOrElse(OrbNetSchema.IDX_HAZ_THORN) { 1.01f }
            if ((fusedHazards and HazardBits.THORN) != 0 &&
                thornTh <= 1.0f &&
                pred.isRune >= 0.50f &&
                pred.hazardProbs.getOrElse(OrbNetSchema.IDX_HAZ_THORN) { 0f } < 0.25f
            ) {
                fusedHazards = fusedHazards and HazardBits.THORN.inv()
            }

            // 3) Fuse element
            val (cnnEl, cnnElProb) = pred.bestElement()
            val (cnnMatchEl, cnnMatchProb) = pred.bestMatchableElement()
            val isMono = (fusedHazards and HazardBits.BLACK_WHITE) != 0 || visualHints.hasMonochrome
            val isCvQuestionOrUnknown = !cvCell.element.isMatchable ||
                (cvCell.hazards and (HazardBits.QUESTION or HazardBits.BLACK_WHITE)) != 0

            val cvMonoProbs = cvResult.monochromeCellProbs?.getOrNull(idx)
            val hasCvMonoProbs = cvMonoProbs != null && cvMonoProbs.size >= 6 && cvMonoProbs.any { it > 0f }

            var fusedElement = cvCell.element
            var fusedConf = cvCell.confidence

            when {
                isMono && hasCvMonoProbs && cnnMatchProb >= 0.35f -> {
                    val cnnBwProb = pred.hazardProbs.getOrElse(OrbNetSchema.IDX_HAZ_BLACK_WHITE) { 0f }.coerceIn(0f, 1f)
                    val cnnWeight = if (cnnMatchProb >= 0.78f) {
                        0.65f + 0.20f * cnnBwProb
                    } else {
                        0.12f + 0.38f * cnnBwProb
                    }
                    val monoWeight = 1.0f - cnnWeight
                    var bestE = 0
                    var bestJoint = -1f
                    for (e in 0 until 6) {
                        val jp = cnnWeight * pred.elementProbs[e] + monoWeight * cvMonoProbs!![e]
                        if (jp > bestJoint) {
                            bestJoint = jp
                            bestE = e
                        }
                    }
                    fusedElement = Element.fromCode(bestE)
                    fusedConf = max(cvCell.confidence, max(cnnMatchProb, bestJoint))
                    fusedHazards = (fusedHazards and HazardBits.QUESTION.inv()) or HazardBits.BLACK_WHITE
                }
                isMono && cnnMatchProb >= config.recoverMonochromeElementProb -> {
                    fusedElement = cnnMatchEl
                    fusedConf = max(cvCell.confidence, cnnMatchProb)
                    fusedHazards = fusedHazards and HazardBits.QUESTION.inv()
                }
                isCvQuestionOrUnknown && cnnEl.isMatchable && cnnElProb >= config.overrideLowConfElementProb -> {
                    fusedElement = cnnEl
                    fusedConf = cnnElProb
                    fusedHazards = fusedHazards and HazardBits.QUESTION.inv()
                }
                cvCell.confidence < 0.70f && cnnEl.isMatchable && cnnElProb >= config.overrideLowConfElementProb -> {
                    fusedElement = cnnEl
                    fusedConf = cnnElProb
                }
                cvCell.element.isMatchable &&
                    cnnEl == Element.HIDDEN &&
                    cnnElProb >= config.acceptHiddenQuestionProb &&
                    (fusedHazards and (HazardBits.ELECTRIFIED or HazardBits.FROZEN or HazardBits.ICE_SEALED or HazardBits.BOMB or HazardBits.PURGATORY_FIRE or HazardBits.EVIL_ENERGY)) == 0 -> {
                    fusedElement = Element.HIDDEN
                    fusedHazards = fusedHazards or HazardBits.QUESTION
                    fusedConf = 0.30f
                }
                cvCell.element.isMatchable &&
                    cnnEl.isMatchable &&
                    cnnEl != cvCell.element &&
                    (v2Pred == null || v3Pred.bestElement().first == v2Pred.bestElement().first) &&
                    ((!isLaserStickyCv && cvCell.confidence < 0.90f && cnnElProb >= config.overrideNormalElementProb) ||
                        (isLaserStickyCv && cnnElProb >= 0.95f)) -> {
                    fusedElement = cnnEl
                    fusedConf = cnnElProb
                }
                cnnEl == cvCell.element && cnnEl.isMatchable -> {
                    fusedConf = max(cvCell.confidence, cnnElProb)
                }
            }

            // Ensure matchable hazard orbs (Electrified, Purgatory Fire, Blood-Drain, Bomb, Frozen, etc.)
            // ALWAYS resolve to a concrete 0..5 matchable element even if a bright flash momentarily washed out CV!
            val unmatchableBlockerMask = HazardBits.PETRIFIED or HazardBits.ICE_SEALED or
                HazardBits.FOAM or HazardBits.COAGULATED or HazardBits.QUESTION
            val matchableHazardMask = HazardBits.ELECTRIFIED or HazardBits.PURGATORY_FIRE or
                HazardBits.BLOOD_DRAIN or HazardBits.BOMB or HazardBits.FROZEN or
                HazardBits.LOCKED_HURT or HazardBits.BURNING_ORB or HazardBits.LUMINOUS or
                HazardBits.THORN or HazardBits.WEATHERED
            if (!fusedElement.isMatchable &&
                (fusedHazards and matchableHazardMask) != 0 &&
                (fusedHazards and (HazardBits.PETRIFIED or HazardBits.ICE_SEALED or HazardBits.FOAM or HazardBits.COAGULATED)) == 0 &&
                cnnMatchProb >= 0.24f
            ) {
                fusedElement = cnnMatchEl
                fusedHazards = fusedHazards and HazardBits.QUESTION.inv()
                fusedConf = max(fusedConf, cnnMatchProb)
            }

            // If cell was confirmed dark Bloodbath/Question cleanly, sync confidence
            val isDarkTerrain = (fusedFlags and (TileFlagBits.END_FORBIDDEN or TileFlagBits.BLACK_HOLE)) != 0
            if (isDarkTerrain && fusedElement == Element.HIDDEN) {
                fusedHazards = fusedHazards and HazardBits.QUESTION.inv()
                fusedConf = max(fusedConf, 0.80f)
            }

            // 4) Fuse exact 7-class Race & Variant (Weakened / Enchanted / Race)
            val (cnnRace, cnnRaceProb) = pred.bestRace()
            val pVarRace = pred.variantProbs[Variant.RACE.code]
            val flashHazardMask = HazardBits.ELECTRIFIED or HazardBits.PURGATORY_FIRE or
                HazardBits.FROZEN or HazardBits.ICE_SEALED or HazardBits.PETRIFIED
            val isBloodDrainCell = (fusedHazards and (HazardBits.BLOOD_DRAIN or HazardBits.LOCKED_HURT)) != 0
            val isBlessedShieldCell = (fusedFlags and TileFlagBits.BLESSED_SHIELD) != 0
            val cleanBrightOrb = !cvResult.isDimmedBoard &&
                !isMono &&
                (fusedHazards and (flashHazardMask or unmatchableBlockerMask or HazardBits.EVIL_ENERGY)) == 0
            val strictNoRacePrior = (config.requireCvRaceGateOnCleanBrightOrbs && cleanBrightOrb) ||
                isBloodDrainCell || isBlessedShieldCell
            val effectiveRaceTh = when {
                cvCell.variant == Variant.RACE -> minOf(config.acceptRaceProb, 0.62f)
                strictNoRacePrior -> 0.96f
                else -> config.acceptRaceProb
            }
            val raceVariantGateOk = !strictNoRacePrior ||
                cvCell.variant == Variant.RACE ||
                pVarRace >= 0.92f
            val fusedRace = if (cnnRace != RaceType.NONE && cnnRaceProb >= effectiveRaceTh && raceVariantGateOk) {
                cnnRace
            } else {
                cvCell.race
            }

            val pWeakened = pred.variantProbs[Variant.WEAKENED.code]
            val pEnchanted = pred.variantProbs[Variant.ENCHANTED.code]
            val fusedVariant = when {
                cvCell.variant == Variant.WEAKENED || pWeakened >= config.acceptWeakenedProb -> Variant.WEAKENED
                cvCell.variant == Variant.ENCHANTED -> Variant.ENCHANTED
                !isLaserStickyCv && pEnchanted >= config.acceptEnchantedProb && (fusedHazards and flashHazardMask) == 0 -> Variant.ENCHANTED
                fusedRace != RaceType.NONE || cvCell.variant == Variant.RACE -> Variant.RACE
                else -> Variant.NORMAL
            }

            val fusedCell = CellState(
                element = fusedElement,
                variant = fusedVariant,
                hazards = fusedHazards,
                confidence = fusedConf.coerceIn(0f, 1f),
                race = fusedRace
            )
            outCells.add(fusedCell)

            confSum += fusedCell.confidence
            if (!isDarkTerrain && (fusedCell.element == Element.HIDDEN || (fusedCell.hazards and HazardBits.QUESTION) != 0)) {
                questionCount++
            }
            if (fusedCell.variant == Variant.RACE || fusedCell.race != RaceType.NONE) {
                raceCount++
            }
            if (!isDarkTerrain && fusedCell.confidence < CvBoardRecognizer.LOW_CONFIDENCE_THRESHOLD) {
                lowConf.add(idx)
            }
        }

        // 5) Fuse `#87` Team Portrait Bar Member Starting Buoy (CV authority + AI fallback & attr enrichment)
        var fusedBuoyCol = cvResult.startingBuoyCol
        var fusedBuoyElement = cvResult.startingBuoyElement
        if (memberBuoyProbs != null && memberBuoyProbs.size >= OrbNetSchema.TEAM_BAR_BUOY_CLASSES && board.cols == 6) {
            if (fusedBuoyCol !in 0..5) {
                var bestCol = -1
                var bestProb = -1f
                for (c in 0 until 6) {
                    val p = memberBuoyProbs[c + 1]
                    if (p > bestProb) {
                        bestProb = p
                        bestCol = c
                    }
                }
                val effectiveBuoyTh = if (cvResult.isDimmedBoard) {
                    (config.acceptMemberBuoyProb - 0.08f).coerceAtLeast(0.62f)
                } else {
                    config.acceptMemberBuoyProb
                }
                if (bestCol in 0..5 && bestProb >= effectiveBuoyTh) {
                    fusedBuoyCol = bestCol
                }
            }
            if (fusedBuoyCol in 0..5 && fusedBuoyElement == Element.UNKNOWN && memberAttrProbs != null) {
                val colAttrs = memberAttrProbs.getOrNull(fusedBuoyCol)
                if (colAttrs != null && colAttrs.size >= 5) {
                    var bestAttr = -1
                    var bestAttrP = -1f
                    for (a in 0 until 5) {
                        if (colAttrs[a] > bestAttrP) {
                            bestAttrP = colAttrs[a]
                            bestAttr = a
                        }
                    }
                    if (bestAttr in 0..4 && bestAttrP >= 0.55f) {
                        fusedBuoyElement = Element.fromCode(bestAttr)
                    }
                }
            }
        }

        val stormCount = outFlags.count { (it and TileFlagBits.STORM) != 0 }
        val fusedBoard = board.copy(
            cells = outCells,
            tileFlags = outFlags,
            startingBuoyCol = fusedBuoyCol,
            startingBuoyElement = fusedBuoyElement
        )
        return cvResult.copy(
            board = fusedBoard,
            averageConfidence = if (total > 0) confSum / total else 0f,
            lowConfidenceIndices = lowConf,
            engineName = "Hybrid-BoardMaster+CV",
            elapsedMs = totalElapsedMs,
            questionOrbsDetected = questionCount,
            raceBadgesDetected = raceCount,
            stormCellsDetected = stormCount,
            petrifiedOrbsDetected = fusedBoard.cells.count { (it.hazards and HazardBits.PETRIFIED) != 0 },
            bloodDrainOrbsDetected = fusedBoard.cells.count {
                (it.hazards and (HazardBits.BLOOD_DRAIN or HazardBits.LOCKED_HURT)) != 0
            },
            thornOrbsDetected = fusedBoard.cells.count { (it.hazards and HazardBits.THORN) != 0 },
            electrifiedOrbsDetected = fusedBoard.cells.count { (it.hazards and HazardBits.ELECTRIFIED) != 0 },
            frozenOrbsDetected = fusedBoard.cells.count {
                (it.hazards and (HazardBits.FROZEN or HazardBits.ICE_SEALED)) != 0
            },
            bombOrbsDetected = fusedBoard.cells.count { (it.hazards and HazardBits.BOMB) != 0 },
            evilEnergyOrbsDetected = fusedBoard.cells.count { (it.hazards and HazardBits.EVIL_ENERGY) != 0 },
            purgatoryFireOrbsDetected = fusedBoard.cells.count { (it.hazards and HazardBits.PURGATORY_FIRE) != 0 },
            burningTilesDetected = outFlags.count {
                (it and (TileFlagBits.BURNING_TILE or TileFlagBits.SCORCHING_TILE)) != 0
            },
            bloodbathTilesDetected = outFlags.count { (it and TileFlagBits.END_FORBIDDEN) != 0 },
            shatteredTilesDetected = outFlags.count { (it and TileFlagBits.SHATTERED) != 0 },
            blackWhiteOrbsDetected = fusedBoard.cells.count { (it.hazards and HazardBits.BLACK_WHITE) != 0 },
            blessedShieldOrbsDetected = outFlags.count { (it and TileFlagBits.BLESSED_SHIELD) != 0 },
            blessedShieldElementsMask = fusedBoard.blessedShieldElementMask(),
            startingBuoyCol = fusedBuoyCol,
            startingBuoyElement = fusedBuoyElement
        )
    }
}

/**
 * Enemy-skill prior filter resolving visually ambiguous runestone effects (e.g. Electrified vs
 * Purgatory Fire / Frozen / Ice-Sealed across Dark, Heart, and Water orbs) using the current
 * wave's [BoardVisualHints] and enforcing ToS physical mutual-exclusion groups.
 */
object SkillPriorVisionFilter {

    private const val IDX_HAZ_ELECTRIFIED = 1
    private const val IDX_HAZ_PURGATORY = 9

    fun filterCellHazards(
        rawHazards: Int,
        pred: CellModelPrediction,
        hints: BoardVisualHints
    ): Int {
        var h = rawHazards

        // 1. Physical mutual exclusion: Frozen vs Ice-Sealed
        if ((h and HazardBits.FROZEN) != 0 && (h and HazardBits.ICE_SEALED) != 0) {
            if (pred.hazardProbs[OrbNetSchema.IDX_HAZ_ICE_SEALED] > pred.hazardProbs[OrbNetSchema.IDX_HAZ_FROZEN]) {
                h = h and HazardBits.FROZEN.inv()
            } else {
                h = h and HazardBits.ICE_SEALED.inv()
            }
        }

        // 2. Physical mutual exclusion: Electrified vs Purgatory Fire
        if ((h and HazardBits.ELECTRIFIED) != 0 && (h and HazardBits.PURGATORY_FIRE) != 0) {
            val preferPurg = hints.hasPurgatoryFire && !hints.hasElectrified ||
                (!hints.hasElectrified && pred.hazardProbs[IDX_HAZ_PURGATORY] > pred.hazardProbs[IDX_HAZ_ELECTRIFIED])
            h = if (preferPurg) {
                h and HazardBits.ELECTRIFIED.inv()
            } else {
                h and HazardBits.PURGATORY_FIRE.inv()
            }
        }

        // 3. Cross-talk suppression when explicit enemy-skill visual hints are active:
        if (hints.hasElectrified) {
            if (!hints.hasPurgatoryFire && (h and HazardBits.PURGATORY_FIRE) != 0 &&
                pred.hazardProbs[IDX_HAZ_PURGATORY] < 0.95f
            ) {
                h = (h and HazardBits.PURGATORY_FIRE.inv()) or HazardBits.ELECTRIFIED
            }
            if (!hints.hasFrozenOrPetrified) {
                if ((h and HazardBits.FROZEN) != 0 && pred.hazardProbs[OrbNetSchema.IDX_HAZ_FROZEN] < 0.95f) {
                    h = h and HazardBits.FROZEN.inv()
                }
                if ((h and HazardBits.ICE_SEALED) != 0 && pred.hazardProbs[OrbNetSchema.IDX_HAZ_ICE_SEALED] < 0.95f) {
                    h = h and HazardBits.ICE_SEALED.inv()
                }
            }
        } else if (hints.hasPurgatoryFire && !hints.hasElectrified) {
            if ((h and HazardBits.ELECTRIFIED) != 0 && pred.hazardProbs[IDX_HAZ_ELECTRIFIED] < 0.95f) {
                h = (h and HazardBits.ELECTRIFIED.inv()) or HazardBits.PURGATORY_FIRE
            }
        }

        return h
    }
}
