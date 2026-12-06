package com.autodora.next.vision

import android.graphics.Bitmap
import com.autodora.next.model.*
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlin.math.*

/**
 * Pure ARGB image abstraction enabling 100% deterministic JVM unit testing of CV recognition.
 */
interface VisionFrame {
    val width: Int
    val height: Int
    val minAccessibleY: Int get() = 0
    fun getArgb(x: Int, y: Int): Int
}

class BitmapVisionFrame(bitmap: Bitmap) : VisionFrame {
    override val width: Int = bitmap.width
    override val height: Int = bitmap.height
    private val pixels = IntArray(width * height).also {
        bitmap.getPixels(it, 0, width, 0, 0, width, height)
    }

    override fun getArgb(x: Int, y: Int): Int {
        val cx = x.coerceIn(0, width - 1)
        val cy = y.coerceIn(0, height - 1)
        return pixels[cy * width + cx]
    }
}

/**
 * Zero-allocation VisionFrame reading sparse sample coordinates directly from an ARGB_8888 Bitmap
 * (or horizontal band slice starting at [yOffset]), eliminating 10MB+ full-screen IntArray copies!
 */
class DirectBitmapVisionFrame(
    private val bitmap: Bitmap,
    override val width: Int = bitmap.width,
    override val height: Int = bitmap.height,
    private val yOffset: Int = 0
) : VisionFrame {
    override val minAccessibleY: Int = yOffset
    private val maxBmpX = (minOf(width, bitmap.width) - 1).coerceAtLeast(0)
    private val maxBmpY = (bitmap.height - 1).coerceAtLeast(0)

    override fun getArgb(x: Int, y: Int): Int {
        val bx = x.coerceIn(0, maxBmpX)
        val by = (y - yOffset).coerceIn(0, maxBmpY)
        return bitmap.getPixel(bx, by)
    }
}

/**
 * Zero-allocation linear luminance gain wrapper used to invert Tower of Saviors' uniform dark scrim
 * (e.g., ~50% board dimming while 【起動浮標】 awaits a portrait pull), preserving exact Hue & Saturation!
 */
private class BrightnessNormalizedVisionFrame(
    private val inner: VisionFrame,
    private val gain: Float
) : VisionFrame {
    override val width: Int get() = inner.width
    override val height: Int get() = inner.height
    override val minAccessibleY: Int get() = inner.minAccessibleY

    override fun getArgb(x: Int, y: Int): Int {
        val argb = inner.getArgb(x, y)
        val a = argb and 0xFF000000.toInt()
        val r = (((argb ushr 16) and 0xFF) * gain).roundToInt().coerceIn(0, 255)
        val g = (((argb ushr 8) and 0xFF) * gain).roundToInt().coerceIn(0, 255)
        val b = ((argb and 0xFF) * gain).roundToInt().coerceIn(0, 255)
        return a or (r shl 16) or (g shl 8) or b
    }
}

/**
 * Phase 2.5 Real-Game-Calibrated CV Recognizer with Multi-Frame Temporal Fusion:
 *  1) Classifies 6 base elements using real ToS HSV boundaries (Dark 248..316°, Heart 316..346°),
 *     strictly excluding the top-right Race Badge quadrant from color & star-gleam sampling!
 *  2) Detects modern ToS top-right Race Badges (种族符石徽章) separately via B&W contrast signature
 *  3) Distinguishes dark-slate Question Orbs ('?') from vivid bright Water orbs (prevents false Water!)
 *  4) Detects Enchanted orbs (强化珠) via multi-frame peak specular star-gleam ratio
 *  5) Auto-detects Puzzle Shield golden glowing borders (拼图盾亮边) across multi-frame peak brightness
 */
class CvBoardRecognizer : BoardRecognizer {

    override val name: String = "CV-Rule-v2.7 (RealGame+Hazards+Terrains)"

    override suspend fun recognize(frames: List<Bitmap>, geometry: BoardGeometry): RecognitionResult =
        withContext(Dispatchers.Default) {
            val visionFrames = frames.map { DirectBitmapVisionFrame(it) }
            recognizeFrames(visionFrames, geometry)
        }

    override suspend fun recognizeBand(
        bandBitmap: Bitmap,
        fullWidth: Int,
        fullHeight: Int,
        yOffset: Int,
        geometry: BoardGeometry
    ): RecognitionResult = withContext(Dispatchers.Default) {
        val vf = DirectBitmapVisionFrame(bandBitmap, fullWidth, fullHeight, yOffset)
        recognizeFrames(listOf(vf), geometry)
    }

    fun recognizeFrames(
        frames: List<VisionFrame>,
        geometry: BoardGeometry,
        visualHints: BoardVisualHints = BoardVisualHints()
    ): RecognitionResult {
        val t0 = System.nanoTime()
        require(frames.isNotEmpty()) { "At least one frame is required for recognition" }

        val cols = geometry.cols
        val rows = geometry.rows
        val total = cols * rows
        val cellW = geometry.cellWidth
        val cellH = geometry.cellHeight
        val radius = min(cellW, cellH) * 0.5f

        // Detect uniform dimmed battle scrim (e.g. 【起動浮標】 No. 5893 / 7403 darkens the 6x5 board ~50% while
        // keeping high orb saturation & lighting up the single buoyed team portrait above the HP bar!).
        val (boardP75V, isDimmedBoard) = measureBoardDimness(frames.first(), geometry)
        val (buoyCol, buoyElement) = if (isDimmedBoard) {
            detectPortraitStartingBuoy(frames, geometry)
        } else {
            -1 to Element.UNKNOWN
        }
        val evalFrames: List<VisionFrame> = if (isDimmedBoard && boardP75V > 0.15f) {
            val gain = (0.90f / boardP75V).coerceIn(1.22f, 2.05f)
            frames.map { BrightnessNormalizedVisionFrame(it, gain) }
        } else {
            frames
        }

        val cells = ArrayList<CellState>(total)
        val tileFlags = MutableList(total) { TileFlagBits.NONE }
        val lowConfIndices = ArrayList<Int>()
        var confSum = 0f
        var questionCount = 0
        var raceBadgeCount = 0

        // Pre-scan per-cell abnormal status statistics (13x13 HSV grid) BEFORE Traffic Light detection so
        // square Frozen / Ice-Sealed crystal blocks on Wood/Fire orbs never falsely trigger corner-ray
        // Green GO Start or Red Burst End markers!
        val abnormalStats = arrayOfNulls<CellAbnormalStats>(total)
        for (r in 0 until rows) {
            for (c in 0 until cols) {
                val idx = r * cols + c
                abnormalStats[idx] = analyzeCellAbnormalMultiFrame(
                    evalFrames, geometry.cellCenterX(c), geometry.cellCenterY(r), cellW, cellH, visualHints
                )
            }
        }

        // Pre-scan continuous axial Laser / Light-Prison (`【連環光牢】` / `雷射`) columns & rows BEFORE Traffic Light
        // detection so neon-green/red laser beams never trigger false `起`/`终`, `狱`, or `+`, while recovering exact
        // underlying orb colors via self-calibrating seam-halo subtraction!
        val laserScan = detectLaserBeamLines(evalFrames.first(), geometry)

        // Pre-scan Traffic Light markers (GO green start + red 8-ray burst end) so white 'GO' lettering
        // is known before orb classification and never triggers false '?' or Enchanted flags.
        detectTrafficLightMarkers(evalFrames, geometry, tileFlags, abnormalStats, laserScan)

        val stormWeakFlags = BooleanArray(total)
        val stormStrongFlags = BooleanArray(total)

        for (r in 0 until rows) {
            for (c in 0 until cols) {
                val idx = r * cols + c
                val cx = geometry.cellCenterX(c)
                val cy = geometry.cellCenterY(r)

                val isLaser = laserScan.isLaserCell(r, c)
                val isTlStart = !isLaser && (tileFlags[idx] and TileFlagBits.START_ALLOWED) != 0
                val stats = abnormalStats[idx]
                val rawCellState = classifyCellMultiFrame(
                    frames = evalFrames,
                    cx = cx,
                    cy = cy,
                    radius = radius,
                    isTrafficLightStart = isTlStart,
                    abnormal = stats,
                    visualHints = visualHints
                )
                val cellState = if (isLaser) {
                    recoverLaserCellState(evalFrames.first(), geometry, r, c, rawCellState, laserScan, visualHints)
                } else {
                    rawCellState
                }
                val (isStormStrong, isStormWeak) = detectStormMultiFrame(evalFrames, cx, cy, cellW, cellH)
                stormStrongFlags[idx] = isStormStrong
                stormWeakFlags[idx] = isStormWeak

                // Note: Allow Blessed Shield detection even if CV provisionally flagged ICE_SEALED or THORN
                // (white shield frame over a purple Dark orb mimics ice crystal edges, and Light shield cross
                // bars mimic horizontal brown vines); genuine Blessed Shield orbs cannot be Ice-Sealed or Thorn.
                val isBlessed = !isStormStrong && !isLaser && !isTlStart &&
                    cellState.element.isBasicElement &&
                    (cellState.hazards and (
                        HazardBits.BLOOD_DRAIN or HazardBits.LOCKED_HURT or
                            HazardBits.FROZEN or
                            HazardBits.ELECTRIFIED or HazardBits.PURGATORY_FIRE or
                            HazardBits.PETRIFIED or HazardBits.BLACK_WHITE or
                            HazardBits.QUESTION or HazardBits.BOMB or HazardBits.EVIL_ENERGY
                        )) == 0 &&
                    detectBlessedShieldMultiFrame(evalFrames, cx, cy, radius)
                val finalCellState = if (isBlessed) {
                    val cleanedHaz = cellState.hazards and (HazardBits.ICE_SEALED or HazardBits.THORN).inv()
                    if (cellState.variant == Variant.RACE || cleanedHaz != cellState.hazards) {
                        cellState.copy(
                            variant = if (cellState.variant == Variant.RACE) Variant.NORMAL else cellState.variant,
                            race = if (cellState.variant == Variant.RACE) RaceType.NONE else cellState.race,
                            hazards = cleanedHaz
                        )
                    } else {
                        cellState
                    }
                } else {
                    cellState
                }

                cells.add(finalCellState)
                if (isStormStrong) {
                    tileFlags[idx] = (tileFlags[idx] and (TileFlagBits.START_ALLOWED or TileFlagBits.END_REQUIRED).inv()) or TileFlagBits.STORM
                } else if (isLaser) {
                    tileFlags[idx] = (tileFlags[idx] and (TileFlagBits.START_ALLOWED or TileFlagBits.END_REQUIRED).inv()) or TileFlagBits.STICKY_TILE
                } else if (isBlessed) {
                    tileFlags[idx] = tileFlags[idx] or TileFlagBits.BLESSED_SHIELD
                }
            }
        }

        // Full-column tornado tip refinement: if >= (rows - 1) cells in a column are Storm and the last tip cell
        // shows partial grey mist (weak storm), promote that tip cell to Storm as well!
        for (c in 0 until cols) {
            var strongInCol = 0
            for (r in 0 until rows) {
                if (stormStrongFlags[r * cols + c]) strongInCol++
            }
            if (strongInCol >= (rows - 1).coerceAtLeast(3)) {
                for (r in 0 until rows) {
                    val idx = r * cols + c
                    if (!stormStrongFlags[idx] && stormWeakFlags[idx]) {
                        tileFlags[idx] = tileFlags[idx] or TileFlagBits.STORM
                    }
                }
            }
        }

        // Detect Puzzle Shield shapes BEFORE terrain post-pass so golden puzzle borders are never confused with Burning tiles!
        val puzzleCount = detectPuzzleRegions(evalFrames, geometry, tileFlags)

        // Board-level terrain post-pass (Shattered, Bloodbath, Burning Tile):
        // Gate dark-terrain detectors (Shattered / Bloodbath) on genuine active battle boards (>= 8 bright matchable orbs)
        // so dimmed transition overlays or dark menus NEVER trigger false terrain badges!
        val brightMatchableCount = cells.count {
            it.element.isMatchable &&
                (it.hazards and HazardBits.QUESTION) == 0 &&
                it.confidence >= 0.50f
        }
        val bloodbathCandidateCount = abnormalStats.count { st ->
            st != null &&
                st.minAvgBodyV <= 0.38f &&
                st.minHighVBody <= 0.08f &&
                st.maxBbRed >= 0.48f &&
                st.maxBbCorner >= 0.16f
        }
        val allowBloodbathTerrain = brightMatchableCount >= 8 || bloodbathCandidateCount >= 18
        for (idx in 0 until total) {
            val flags = tileFlags[idx]
            val isStorm = (flags and TileFlagBits.STORM) != 0
            val isLaser = laserScan.isLaserCell(idx / cols, idx % cols)
            val cell = cells[idx]
            val isPetrified = (cell.hazards and HazardBits.PETRIFIED) != 0
            val isBloodDrain = (cell.hazards and (HazardBits.BLOOD_DRAIN or HazardBits.LOCKED_HURT)) != 0
            val stats = abnormalStats[idx]

            if (stats != null && !isPetrified && !isLaser) {
                var markedDarkTerrain = false
                // 1. Shattered Tile (#35 碎裂): pitch-black glass-cracked void with zero saturated color.
                //    Evaluated even if radial grey cracks touched Storm's diagonal samples (real Storm veils
                //    have avgV >= 0.32 and darkBody < 0.20, NEVER a pitch-black void with darkBody >= 0.72!).
                if (!isBloodDrain &&
                    brightMatchableCount >= 8 &&
                    stats.minAvgBodyV <= 0.18f &&
                    stats.maxDarkBody >= 0.72f &&
                    stats.minSatBody <= 0.03f &&
                    stats.maxCrackSilver >= 0.12f
                ) {
                    tileFlags[idx] = (flags and TileFlagBits.STORM.inv()) or TileFlagBits.SHATTERED
                    cells[idx] = cell.copy(
                        element = Element.EMPTY,
                        variant = Variant.NORMAL,
                        hazards = cell.hazards and HazardBits.QUESTION.inv(),
                        confidence = 0.90f
                    )
                    markedDarkTerrain = true
                } else if (!isStorm &&
                    !isBloodDrain &&
                    allowBloodbathTerrain &&
                    stats.minAvgBodyV <= 0.38f &&
                    stats.minHighVBody <= 0.08f &&
                    stats.maxBbRed >= 0.48f &&
                    stats.maxBbCorner >= 0.16f
                ) {
                    // 2. Bloodbath Tile (#31 血浴地型): deep dark crimson pool drowning the cell
                    tileFlags[idx] = flags or TileFlagBits.END_FORBIDDEN
                    if (cell.element == Element.HIDDEN || cell.element == Element.UNKNOWN) {
                        cells[idx] = cell.copy(
                            hazards = cell.hazards and HazardBits.QUESTION.inv(),
                            confidence = max(cell.confidence, 0.82f)
                        )
                    }
                    markedDarkTerrain = true
                } else if (!isStorm &&
                    (cell.hazards and (HazardBits.ELECTRIFIED or HazardBits.PURGATORY_FIRE)) == 0 &&
                    (flags and (TileFlagBits.PUZZLE_1 or TileFlagBits.PUZZLE_2 or TileFlagBits.START_ALLOWED or TileFlagBits.END_REQUIRED)) == 0 &&
                    stats.maxAvgBodyV >= 0.40f &&
                    ((stats.maxFireBorder >= 0.20f && stats.maxFireCorner >= 0.06f) ||
                        (stats.maxFireBorder >= 0.18f && stats.maxFireCorner >= 0.12f))
                ) {
                    // 3. Color-Invariant Burning Tile (#25 燃燒地型): fiery orange-gold flame spilling brightly into
                    //    outer border/corners on ANY of the 6 orb colors (no Light-orb brightness bias; avgV >= 0.40
                    //    only excludes pitch-black non-battle modals, verified 0/329 FP on real battle screens!)
                    tileFlags[idx] = flags or TileFlagBits.BURNING_TILE
                }

                // 4. All-6-Color Evil Energy (#12 邪惡能量) promotion:
                //    Covers orange-red Fire, green Wood, yellow-gold Light, purple Dark, and pink-white Heart wisps
                //    over a deeply darkened orb body, safely gated on brightMatchableCount >= 6 so full dark '?'
                //    boards & dark modal popups remain 0 FP.
                if (!markedDarkTerrain &&
                    !isStorm &&
                    !isBloodDrain &&
                    stats.isColorEvilCandidate &&
                    brightMatchableCount >= 6 &&
                    (cell.hazards and (HazardBits.EVIL_ENERGY or HazardBits.FROZEN or HazardBits.ICE_SEALED or HazardBits.ELECTRIFIED or HazardBits.PURGATORY_FIRE or HazardBits.BOMB)) == 0
                ) {
                    val cur = cells[idx]
                    val recoveredEl = if (cur.element.isMatchable) cur.element else Element.DARK
                    cells[idx] = cur.copy(
                        element = recoveredEl,
                        hazards = (cur.hazards and HazardBits.QUESTION.inv()) or HazardBits.EVIL_ENERGY,
                        confidence = max(cur.confidence, 0.84f)
                    )
                }
            }
        }

        // Board-wide Monochrome (`幽閉空間` / `黑白符石`) 24x24 canonical silhouette & core-luminance recovery:
        val bwCandidateCount = cells.count { (it.hazards and HazardBits.BLACK_WHITE) != 0 }
        val isBoardMono = bwCandidateCount >= (total * 0.50f).toInt().coerceAtLeast(10) ||
            (visualHints.hasMonochrome && bwCandidateCount >= 6) ||
            MonochromeOrbMatcher.isBoardMonochrome(evalFrames.first(), geometry)
        val monoProbsPerCell: ArrayList<FloatArray>? = if (isBoardMono) ArrayList(total) else null
        if (isBoardMono) {
            val primaryFrame = evalFrames.first()
            for (idx in 0 until total) {
                val r = idx / cols
                val c = idx % cols
                val flags = tileFlags[idx]
                val cur = cells[idx]
                val isSkip = (flags and (TileFlagBits.STORM or TileFlagBits.SHATTERED)) != 0 ||
                    (cur.hazards and HazardBits.PETRIFIED) != 0
                if (isSkip) {
                    monoProbsPerCell?.add(FloatArray(6))
                    continue
                }
                val probs6 = MonochromeOrbMatcher.classifyMonochromeCellProbs(primaryFrame, geometry, r, c)
                monoProbsPerCell?.add(probs6)
                val (monoEl, monoConf) = MonochromeOrbMatcher.bestElementFromProbs(probs6)
                cells[idx] = cur.copy(
                    element = monoEl,
                    hazards = (cur.hazards and HazardBits.QUESTION.inv()) or HazardBits.BLACK_WHITE,
                    confidence = max(cur.confidence, monoConf)
                )
            }
        }

        // Normalize Storm / Shattered cells and compute summary metrics after full-column Storm & terrain refinement:
        for (idx in 0 until total) {
            val isStorm = (tileFlags[idx] and TileFlagBits.STORM) != 0
            val isShattered = (tileFlags[idx] and TileFlagBits.SHATTERED) != 0
            val isKnownDarkTerrain = isShattered || (tileFlags[idx] and TileFlagBits.END_FORBIDDEN) != 0
            val cell = when {
                isStorm -> {
                    val orig = cells[idx]
                    val sanitized = CellState(
                        element = Element.UNKNOWN,
                        variant = Variant.NORMAL,
                        hazards = HazardBits.NONE,
                        confidence = max(orig.confidence, 0.88f),
                        race = RaceType.NONE
                    )
                    cells[idx] = sanitized
                    sanitized
                }
                isShattered -> {
                    val orig = cells[idx]
                    val sanitized = CellState(
                        element = Element.EMPTY,
                        variant = Variant.NORMAL,
                        hazards = HazardBits.NONE,
                        confidence = max(orig.confidence, 0.86f),
                        race = RaceType.NONE
                    )
                    cells[idx] = sanitized
                    sanitized
                }
                else -> cells[idx]
            }
            confSum += cell.confidence
            if (!isStorm && !isKnownDarkTerrain && (cell.element == Element.HIDDEN || (cell.hazards and HazardBits.QUESTION) != 0)) {
                questionCount++
            }
            if (cell.variant == Variant.RACE) {
                raceBadgeCount++
            }
            if (!isStorm && !isKnownDarkTerrain && cell.confidence < LOW_CONFIDENCE_THRESHOLD) {
                lowConfIndices.add(idx)
            }
        }
        val stormCount = tileFlags.count { (it and TileFlagBits.STORM) != 0 }
        val tlStartCount = tileFlags.count { (it and TileFlagBits.START_ALLOWED) != 0 }
        val tlEndCount = tileFlags.count { (it and TileFlagBits.END_REQUIRED) != 0 }

        val elapsedMs = (System.nanoTime() - t0) / 1_000_000.0
        val recognizedBoard = BoardState(
            cols = cols,
            rows = rows,
            cells = cells,
            tileFlags = tileFlags,
            startingBuoyCol = buoyCol,
            startingBuoyElement = buoyElement
        )
        return RecognitionResult(
            board = recognizedBoard,
            averageConfidence = if (total > 0) confSum / total else 0f,
            lowConfidenceIndices = lowConfIndices,
            puzzleCellsDetected = puzzleCount,
            engineName = name,
            elapsedMs = elapsedMs,
            questionOrbsDetected = questionCount,
            raceBadgesDetected = raceBadgeCount,
            stormCellsDetected = stormCount,
            trafficLightStartCount = tlStartCount,
            trafficLightEndCount = tlEndCount,
            startingBuoyCol = buoyCol,
            startingBuoyElement = buoyElement,
            isDimmedBoard = isDimmedBoard,
            monochromeCellProbs = monoProbsPerCell
        )
    }

    /**
     * Measures whether a full colored battle board is covered by a uniform translucent dark scrim
     * (e.g., Tower of Saviors 【起動浮標】 dims the entire 6x5 board by ~45-55% while preserving vivid
     * orb saturation S >= 0.42, cleanly separating it from Monochrome/Question/Stone-Locked boards!).
     *
     * Uses each cell's MEDIAN outer-ring luminance paired with board-wide p50 & p75 percentiles so:
     *  - An Android Toast covering bottom cells (~20% of board) cannot mask dimness;
     *  - Thin bright path-overlay lines drawn on top of cells (hitting <= 2 of 8 ring samples) cannot inflate dimness;
     *  - Bright normal battle boards (including dark Barrier grids, where p75 >= 0.73) remain cleanly separated!
     * Returns Pair(p75CellMedV, isUniformlyDimmedColoredBoard).
     */
    private fun measureBoardDimness(frame: VisionFrame, geometry: BoardGeometry): Pair<Float, Boolean> {
        val cols = geometry.cols
        val rows = geometry.rows
        val total = cols * rows
        if (total < 9) return 1f to false
        val radius = min(geometry.cellWidth, geometry.cellHeight) * 0.5f
        val ringR = radius * 0.50f
        val cellMedVs = FloatArray(total)
        val ringVs = FloatArray(8)
        var colorfulCells = 0
        var darkCrimsonCells = 0

        for (r in 0 until rows) {
            for (c in 0 until cols) {
                val cx = geometry.cellCenterX(c)
                val cy = geometry.cellCenterY(r)
                var maxV = 0f
                var satSum = 0f
                var crimsonHits = 0
                var cnt = 0
                for (a in 0 until 8) {
                    val theta = (2.0 * PI * a / 8).toFloat()
                    val dx = cos(theta) * ringR
                    val dy = sin(theta) * ringR
                    if (dx > radius * 0.08f && dy < -radius * 0.08f) continue
                    val (h, s, v) = rgbToHsv(frame.getArgb((cx + dx).roundToInt(), (cy + dy).roundToInt()))
                    ringVs[cnt++] = v
                    if (v > maxV) maxV = v
                    satSum += s
                    if ((h <= 22f || h >= 332f) && s >= 0.28f && v in 0.12f..0.42f) crimsonHits++
                }
                if (cnt > 1) ringVs.sort(0, cnt)
                val medV = if (cnt > 0) ringVs[cnt / 2] else 0f
                cellMedVs[r * cols + c] = medV
                val meanS = satSum / max(1, cnt)
                if (meanS >= 0.42f && maxV >= 0.24f) colorfulCells++
                if (cnt > 0 && crimsonHits * 2 >= cnt) darkCrimsonCells++
            }
        }
        cellMedVs.sort()
        val p50V = cellMedVs[total / 2]
        val p75V = cellMedVs[(total * 0.75f).toInt().coerceIn(0, total - 1)]
        // Lower floor 0.32f excludes pitch-dark 30/30 dark-teal '?' Question boards (p50V ~0.18..0.24)
        // from falsely receiving 2.05x Starting Buoy brightness normalization while keeping all genuine
        // dimmed Starting Buoy boards (~0.45..0.60) well inside bounds!
        // Also exclude uniform full-board crimson Bloodbath stages (darkCrimsonCells >= half the board).
        val isDimmed = p50V in 0.32f..0.61f &&
            p75V <= 0.66f &&
            colorfulCells >= (total * 0.50f).toInt() &&
            darkCrimsonCells < (total * 0.50f).toInt()
        return p75V to isDimmed
    }

    internal fun computeDimmedBrightnessGain(frame: VisionFrame, geometry: BoardGeometry): Float {
        val (p75, dimmed) = measureBoardDimness(frame, geometry)
        return if (dimmed && p75 > 0.15f) (0.90f / p75).coerceIn(1.22f, 2.05f) else 1.0f
    }

    /**
     * Detects Tower of Saviors 【起動浮標】 (No. 5893 / 7403) glowing golden-white diamond beacon
     * bobbing vertically above/across one of the 6 team character portraits while the 6x5 board is dimmed.
     *
     * Real-device calibrated across 27 full-bob frames (including bright non-dimmed Slots 1..5,
     * bob peaks hovering above the portrait top frame up to `topPx - 1.48*ch`, and active path-overlay
     * occlusion) + 37 negative real screenshots (including multi-slot golden VICTORY banners & Barrier grids):
     *  - Slides 3 overlapping vertical bands spanning `[topPx - 1.48*ch .. topPx - 0.52*ch]`;
     *  - Requires genuine vivid gold/yellow-green diamond rim/fill (`goldFrac >= 0.06f`) to unlock white-core
     *    credit (rejecting pale white character faces/hair on non-buoyed Light slots);
     *  - Enforces strict single-slot uniqueness ratio (`best >= 2.2 * max(second, 0.08)`) so wide multi-slot
     *    golden VICTORY banners are cleanly rejected.
     * Returns Pair(col 0..5, auto-detected portrait Element), or Pair(-1, Element.UNKNOWN) when absent.
     */
    private fun detectPortraitStartingBuoy(
        frames: List<VisionFrame>,
        geometry: BoardGeometry
    ): Pair<Int, Element> {
        if (geometry.cols != 6) return -1 to Element.UNKNOWN
        val f0 = frames.first()
        val cw = geometry.cellWidth
        val ch = geometry.cellHeight
        val portraitTopY = geometry.topPx - 1.24f * ch
        if (portraitTopY < f0.minAccessibleY.toFloat() || portraitTopY < 4f) return -1 to Element.UNKNOWN

        val verticalBands = arrayOf(
            1.48f to 1.02f, // Floating diamond bob-peak hovering across/above portrait top edge
            1.22f to 0.76f, // Upper-mid portrait diamond position
            0.98f to 0.52f  // Portrait center diamond position
        )
        val bestScores = FloatArray(6)
        val bestGolds = FloatArray(6)

        for (c in 0 until 6) {
            val cx = geometry.leftPx + (c + 0.50f) * cw
            // Strictly centered horizontal window [0.28..0.72]*cw avoids clipping the top-left yellow Light '+' attribute badge!
            val x0 = (cx - cw * 0.22f).coerceAtLeast(0f)
            val x1 = (cx + cw * 0.22f).coerceAtMost((f0.width - 1).toFloat())
            if (x1 <= x0) continue

            var colBestScore = 0f
            var colBestGold = 0f

            for (f in frames) {
                for ((yf0, yf1) in verticalBands) {
                    val y0 = (geometry.topPx - yf0 * ch).coerceAtLeast(f.minAccessibleY.toFloat().coerceAtLeast(0f))
                    val y1 = (geometry.topPx - yf1 * ch).coerceAtMost((f.height - 1).toFloat())
                    if (y1 - y0 < 4f) continue

                    var goldHits = 0
                    var whiteHits = 0
                    var tot = 0
                    for (iy in 0 until 8) {
                        val py = (y0 + (y1 - y0) * iy / 7f).roundToInt().coerceIn(0, f.height - 1)
                        for (ix in 0 until 8) {
                            val px = (x0 + (x1 - x0) * ix / 7f).roundToInt().coerceIn(0, f.width - 1)
                            val (h, s, v) = rgbToHsv(f.getArgb(px, py))
                            tot++
                            if (v >= 0.90f && s <= 0.36f) {
                                whiteHits++
                            } else if (v >= 0.76f && s >= 0.38f && h in 34f..105f) {
                                goldHits++
                            }
                        }
                    }
                    val gf = goldHits.toFloat() / max(1, tot)
                    val wf = whiteHits.toFloat() / max(1, tot)
                    val whiteCredit = if (gf >= 0.05f) {
                        min(wf, gf * 2.5f + 0.04f) * 1.6f
                    } else {
                        wf * 0.25f
                    }
                    val score = gf * 2.4f + whiteCredit
                    if (score > colBestScore) {
                        colBestScore = score
                        colBestGold = gf
                    }
                }
            }
            bestScores[c] = colBestScore
            bestGolds[c] = colBestGold
        }

        var bestCol = 0
        var secondScore = 0f
        for (c in 0 until 6) {
            if (bestScores[c] > bestScores[bestCol]) {
                secondScore = bestScores[bestCol]
                bestCol = c
            } else if (c != bestCol && bestScores[c] > secondScore) {
                secondScore = bestScores[c]
            }
        }

        val bestScore = bestScores[bestCol]
        val bestGold = bestGolds[bestCol]
        val strongBeacon = bestScore >= 0.24f && bestGold >= 0.06f
        val uniqueWinner = (bestScore - secondScore) >= 0.16f && bestScore >= 2.2f * max(secondScore, 0.08f)
        if (!strongBeacon || !uniqueWinner) {
            return -1 to Element.UNKNOWN
        }
        val attr = detectPortraitAttribute(f0, geometry, bestCol)
        return bestCol to attr
    }

    /**
     * Real-screenshot calibrated Storm / Tornado (暴风 / 龙卷风区域) detector:
     * A real ToS tornado veil covers BOTH the normally pitch-dark tile corners/edges AND the orb interior
     * with mid-grey desaturated mist (V in 0.28..0.78, S <= 0.24), separating cleanly by ~5x from normal orbs,
     * white-rimmed Shield orbs, Race orbs, Question orbs, and Black-and-White orbs.
     *
     * Returns Pair(isStrongStorm, isWeakStormTip).
     */
    private fun detectStormMultiFrame(
        frames: List<VisionFrame>,
        cx: Float,
        cy: Float,
        cellW: Float,
        cellH: Float
    ): Pair<Boolean, Boolean> {
        val offX = cellW * 0.44f
        val offY = cellH * 0.44f
        val innerR = min(cellW, cellH) * 0.26f
        val cornerOffsets = arrayOf(
            -offX to -offY, 0f to -offY, offX to -offY,
            -offX to offY, 0f to offY, offX to offY
        )

        var strong = false
        var weak = false

        for (f in frames) {
            var greyCorner = 0
            for ((dx, dy) in cornerOffsets) {
                val px = (cx + dx).roundToInt()
                val py = (cy + dy).roundToInt()
                val (_, s, v) = rgbToHsv(f.getArgb(px, py))
                if (v in 0.28f..0.78f && s <= 0.24f) {
                    greyCorner++
                }
            }

            var greyInner = 0
            var innerSatSum = 0f
            for (a in 0 until 8) {
                val theta = (2.0 * PI * a / 8).toFloat()
                val px = (cx + cos(theta) * innerR).roundToInt()
                val py = (cy + sin(theta) * innerR).roundToInt()
                val (_, s, v) = rgbToHsv(f.getArgb(px, py))
                innerSatSum += s
                if (v in 0.28f..0.78f && s <= 0.24f) {
                    greyInner++
                }
            }
            val avgInnerSat = innerSatSum / 8f

            if (greyCorner >= 3 && greyInner >= 3 && avgInnerSat <= 0.34f) {
                strong = true
            }
            if (greyCorner >= 2 && greyInner >= 2 && avgInnerSat <= 0.42f) {
                weak = true
            }
        }
        return strong to weak
    }

    /**
     * Real-screenshot calibrated Blessed Shield (加護符石 / 符石加護) orb detector:
     * Tower of Saviors wraps Blessed Shield orbs in an unmistakable bright white-cyan metallic
     * shield frame around a vivid colored rune core (verified 4/4 = 100% Recall on 111402
     * Fire Blessed Shield orbs and 0/1,076 = 0.00% FP across all normal, Enchanted, Race,
     * Blood-Drain, and hazard orbs):
     *  - Vivid inner core (r = 0.20..0.36): inAvgS >= 0.38, inAvgV >= 0.55 (excludes Blood-Drain Hearts!)
     *  - Continuous bright white-cyan metallic shield ring (r = 0.72): >= 17/24 hits across all 4 quadrants
     *    (minQuad >= 4), r72AvgS <= 0.24, r72AvgV >= 0.80
     *  - Outer shield edge bevel (r = 0.82): >= 10/24 bright white-cyan hits
     */
    private fun detectBlessedShieldMultiFrame(
        frames: List<VisionFrame>,
        cx: Float,
        cy: Float,
        radius: Float
    ): Boolean {
        val innerRadii = floatArrayOf(radius * 0.20f, radius * 0.36f)
        val r72 = radius * 0.72f
        val r82 = radius * 0.82f
        for (f in frames) {
            val fw = f.width
            val fh = f.height
            var inSSum = 0f
            var inVSum = 0f
            var inCnt = 0
            for (ir in innerRadii) {
                for (a in 0 until 12) {
                    val th = (2.0 * PI * a / 12).toFloat()
                    val px = (cx + cos(th) * ir).roundToInt().coerceIn(0, fw - 1)
                    val py = (cy + sin(th) * ir).roundToInt().coerceIn(0, fh - 1)
                    val (_, s, v) = rgbToHsv(f.getArgb(px, py))
                    inSSum += s
                    inVSum += v
                    inCnt++
                }
            }
            val inAvgS = inSSum / max(1, inCnt)
            val inAvgV = inVSum / max(1, inCnt)
            if (inAvgS < 0.38f || inAvgV < 0.55f) continue

            var r72Wc = 0
            var r72SSum = 0f
            var r72VSum = 0f
            var r82Wc = 0
            val qWc = IntArray(4)
            for (a in 0 until 24) {
                val th = (2.0 * PI * a / 24).toFloat()
                val cosT = cos(th)
                val sinT = sin(th)
                val px72 = (cx + cosT * r72).roundToInt().coerceIn(0, fw - 1)
                val py72 = (cy + sinT * r72).roundToInt().coerceIn(0, fh - 1)
                val (h72, s72, v72) = rgbToHsv(f.getArgb(px72, py72))
                r72SSum += s72
                r72VSum += v72
                if (v72 >= 0.72f && (s72 <= 0.32f || (h72 in 160f..220f && s72 <= 0.60f))) {
                    r72Wc++
                    val qIdx = (if (cosT < 0f) 0 else 1) * 2 + (if (sinT < 0f) 0 else 1)
                    qWc[qIdx]++
                }

                val px82 = (cx + cosT * r82).roundToInt().coerceIn(0, fw - 1)
                val py82 = (cy + sinT * r82).roundToInt().coerceIn(0, fh - 1)
                val (h82, s82, v82) = rgbToHsv(f.getArgb(px82, py82))
                if (v82 >= 0.62f && (s82 <= 0.38f || (h82 in 160f..220f && s82 <= 0.65f))) {
                    r82Wc++
                }
            }
            val r72AvgS = r72SSum / 24f
            val r72AvgV = r72VSum / 24f
            val minQuad = minOf(qWc[0], qWc[1], qWc[2], qWc[3])
            if (r72Wc >= 17 && r72AvgS <= 0.24f && r72AvgV >= 0.80f && minQuad >= 4 && r82Wc >= 10) {
                return true
            }
        }
        return false
    }

    /**
     * Real-screenshot calibrated Traffic Light (红绿灯 / 固定起终点) detector (V3):
     * Samples the diagonal extreme-corner pocket ring (hypot ∈ [0.56, 0.72] * cell) strictly OUTSIDE circular Fire/Wood
     * orb bodies (0/17 false positives across all non-TL real battle screenshots):
     *  - Green 'GO' Start (TileFlagBits.START_ALLOWED): neon-green rays (H∈[84°,158°], S≥0.50, V≥0.44) in ≥2 corner
     *    quadrants (≥3 hits) AND bold pure-white 'GO' center band (V≥0.88, S≤0.20, density ≥ 25%);
     *    corner cells with clipped outer quadrants also qualify with strong 'GO' (≥42%) + ≥1 visible green corner (≥2 hits).
     *  - Red 8-Ray Burst End (TileFlagBits.END_REQUIRED): vivid crimson rays (H≤15° or ≥348°, S≥0.68, V≥0.45)
     *    shooting into ≥3 corner quadrants (≥4 hits); when a 'GO' start is confirmed on the same board, screen-edge
     *    red bursts clipped on 1–2 outer quadrants are rescued at ≥2 visible quadrants (≥3 hits).
     *  - Adjacent non-maximum suppression prevents intense rays from bleeding a false duplicate onto neighboring cells.
     */
    private fun detectTrafficLightMarkers(
        frames: List<VisionFrame>,
        geometry: BoardGeometry,
        tileFlags: MutableList<Int>,
        abnormalStats: Array<CellAbnormalStats?>,
        laserScan: LaserBeamScan? = null
    ) {
        val cols = geometry.cols
        val rows = geometry.rows
        val total = cols * rows
        val cw = geometry.cellWidth
        val ch = geometry.cellHeight
        val extOffsets = arrayOf(
            0.41f to 0.41f, 0.45f to 0.38f, 0.38f to 0.45f, 0.46f to 0.46f,
            0.50f to 0.34f, 0.34f to 0.50f, 0.50f to 0.44f, 0.44f to 0.50f,
            0.53f to 0.28f, 0.28f to 0.53f, 0.54f to 0.42f, 0.42f to 0.54f
        )

        val startScores = ArrayList<Pair<Int, Float>>()
        val redQuadsArr = IntArray(total)
        val redHitsArr = IntArray(total)
        val redVividArr = IntArray(total)
        val redUnionMaskArr = IntArray(total)
        val redTotalHitsArr = IntArray(total)
        val ringRedQuadsArr = IntArray(total)
        val ringRedHitsArr = IntArray(total)
        val isFireOrbArr = BooleanArray(total)
        val isHeartOrbArr = BooleanArray(total)

        // Precompute 24-angle perimeter ring offsets for detecting rotating green GO rays (even when a Race Badge
        // covers top-right) and non-Fire/non-Heart red vortex rays under ±8% vertical calibration drift.
        val ringAngles = 24
        val cos24 = FloatArray(ringAngles) { a -> cos(2.0 * PI * a / ringAngles).toFloat() }
        val sin24 = FloatArray(ringAngles) { a -> sin(2.0 * PI * a / ringAngles).toFloat() }
        val quadBit24 = IntArray(ringAngles) { a ->
            val qx = if (cos24[a] < 0f) 0 else 1
            val qy = if (sin24[a] < 0f) 0 else 1
            1 shl (qx * 2 + qy)
        }
        val greenRingRadii = floatArrayOf(0.42f, 0.48f, 0.54f)
        val redRingRadii = floatArrayOf(0.45f, 0.51f)
        val coreProbeOffs = arrayOf(0f to 0f, -0.18f to 0f, 0.18f to 0f, 0f to 0.18f, 0f to -0.18f)

        for (r in 0 until rows) {
            for (c in 0 until cols) {
                if (laserScan?.isLaserCell(r, c) == true) continue
                val idx = r * cols + c
                // Square Frozen / Ice-Sealed ice cubes fill all 4 corners with green/red facets, and
                // Electrified / Purgatory Fire orbs have blinding white cores that could otherwise pair with
                // adjacent Wood/Fire orbs to mimic Traffic Light Green GO or Red Burst corner rays!
                val ab = abnormalStats[idx]
                if (ab != null && (ab.isFrozen || ab.isIceSealed || ab.isElectrified || ab.isPurgatoryFire)) continue
                val cx = geometry.cellCenterX(c)
                val cy = geometry.cellCenterY(r)
                val isCorner = (r == 0 || r == rows - 1) && (c == 0 || c == cols - 1)

                // Quick 5-point core probe to identify Fire / Wood / Heart bodies so orb rims never mimic outer rays
                var coreFire = 0
                var coreWood = 0
                var coreHeart = 0
                val f0 = frames.first()
                for ((dx, dy) in coreProbeOffs) {
                    val px = (cx + dx * cw).roundToInt().coerceIn(0, f0.width - 1)
                    val py = (cy + dy * ch).roundToInt().coerceIn(0, f0.height - 1)
                    val (chue, csat, cval) = rgbToHsv(f0.getArgb(px, py))
                    if (csat >= 0.42f && cval >= 0.42f) {
                        if (chue < 22f || chue >= 346f) coreFire++
                        else if (chue in 74f..162f) coreWood++
                        else if (chue in 310f..346f) coreHeart++
                    }
                }
                val isFireOrb = coreFire >= 3
                val isWoodOrb = coreWood >= 3
                val isHeartOrb = coreHeart >= 3
                isFireOrbArr[idx] = isFireOrb
                isHeartOrbArr[idx] = isHeartOrb

                var maxGreenQuads = 0
                var maxGreenHits = 0
                var maxRingGreenHits = 0
                var unionRingGreenMask = 0
                var maxWhiteGoRatio = 0f
                var maxRedQuads = 0
                var maxRedHits = 0
                var maxRedVivid = 0
                var unionRedQuadMask = 0
                var totalRedHits = 0
                var maxRingRedHits = 0
                var unionRingRedMask = 0

                for (f in frames) {
                    val fw = f.width
                    val fh = f.height
                    var gHits = 0
                    var gQuadMask = 0
                    var rHits = 0
                    var rQuadMask = 0
                    var rVivid = 0

                    for (qx in 0..1) {
                        val sx = if (qx == 0) -1f else 1f
                        for (qy in 0..1) {
                            val sy = if (qy == 0) -1f else 1f
                            val qBit = 1 shl (qx * 2 + qy)
                            for ((ox, oy) in extOffsets) {
                                val x = (cx + sx * ox * cw).roundToInt()
                                val y = (cy + sy * oy * ch).roundToInt()
                                if (x < 0 || x >= fw || y < 0 || y >= fh) continue
                                val (h, s, v) = rgbToHsv(f.getArgb(x, y))
                                if (h in 84f..158f && s >= 0.50f && v >= 0.44f) {
                                    gHits++
                                    gQuadMask = gQuadMask or qBit
                                }
                                if ((h <= 15f || h >= 348f) && s >= 0.68f && v >= 0.45f) {
                                    rHits++
                                    rQuadMask = rQuadMask or qBit
                                    if ((h <= 10f || h >= 353f) && s >= 0.80f && v >= 0.56f) {
                                        rVivid++
                                    }
                                }
                            }
                        }
                    }

                    // 24-angle outer-rim green ray ring (rescues GO under top-right Race Badges & ±8% drift)
                    var ringGHits = 0
                    var ringGMask = 0
                    for (rr in greenRingRadii) {
                        if (isWoodOrb && rr < 0.47f) continue
                        for (a in 0 until ringAngles) {
                            val x = (cx + cos24[a] * rr * cw).roundToInt()
                            val y = (cy + sin24[a] * rr * ch).roundToInt()
                            if (x < 0 || x >= fw || y < 0 || y >= fh) continue
                            val (h, s, v) = rgbToHsv(f.getArgb(x, y))
                            if (h in 82f..160f && s >= 0.46f && v >= 0.40f) {
                                ringGHits++
                                ringGMask = ringGMask or quadBit24[a]
                            }
                        }
                    }
                    if (ringGHits > maxRingGreenHits) maxRingGreenHits = ringGHits
                    unionRingGreenMask = unionRingGreenMask or ringGMask

                    // 24-angle outer-rim crimson ray ring for non-Fire/non-Heart interior cells (r > 0 avoids pink HP bar!)
                    if (!isFireOrb && !isHeartOrb && r > 0) {
                        var ringRHits = 0
                        var ringRMask = 0
                        for (rr in redRingRadii) {
                            for (a in 0 until ringAngles) {
                                val x = (cx + cos24[a] * rr * cw).roundToInt()
                                val y = (cy + sin24[a] * rr * ch).roundToInt()
                                if (x < 0 || x >= fw || y < 0 || y >= fh) continue
                                val (h, s, v) = rgbToHsv(f.getArgb(x, y))
                                if ((h <= 14f || h >= 349f) && s >= 0.72f && v >= 0.45f) {
                                    ringRHits++
                                    ringRMask = ringRMask or quadBit24[a]
                                }
                            }
                        }
                        if (ringRHits > maxRingRedHits) maxRingRedHits = ringRHits
                        unionRingRedMask = unionRingRedMask or ringRMask
                    }

                    val gQuads = Integer.bitCount(gQuadMask)
                    val rQuads = Integer.bitCount(rQuadMask)
                    if (gQuads > maxGreenQuads || (gQuads == maxGreenQuads && gHits > maxGreenHits)) {
                        maxGreenQuads = gQuads
                        maxGreenHits = gHits
                    }
                    if (rQuads > maxRedQuads ||
                        (rQuads == maxRedQuads && rHits > maxRedHits) ||
                        (rQuads == maxRedQuads && rHits == maxRedHits && rVivid > maxRedVivid)
                    ) {
                        maxRedQuads = rQuads
                        maxRedHits = rHits
                        maxRedVivid = rVivid
                    }
                    unionRedQuadMask = unionRedQuadMask or rQuadMask
                    totalRedHits += rHits

                    // Sample center 'GO' white text band whenever green outer corner OR ring rays are present
                    if (gHits >= 2 || ringGHits >= 4) {
                        var wHits = 0
                        var wTot = 0
                        for (ix in 0 until 9) {
                            val dx = -0.30f + 0.60f * (ix / 8f)
                            val x = (cx + dx * cw).roundToInt().coerceIn(0, fw - 1)
                            for (iy in 0 until 5) {
                                val dy = -0.14f + 0.28f * (iy / 4f)
                                val y = (cy + dy * ch).roundToInt().coerceIn(0, fh - 1)
                                val (_, s, v) = rgbToHsv(f.getArgb(x, y))
                                wTot++
                                if (v >= 0.88f && s <= 0.20f) wHits++
                            }
                        }
                        val wRatio = wHits.toFloat() / max(1, wTot)
                        if (wRatio > maxWhiteGoRatio) maxWhiteGoRatio = wRatio
                    }
                }

                val ringGQuads = Integer.bitCount(unionRingGreenMask)
                // Guard against Blessed Shield orbs whose white metallic shield rim near neighboring Wood orbs
                // can otherwise mimic a white GO core + 2 green corner quadrants:
                val isBlessedCandidate = detectBlessedShieldMultiFrame(frames, cx, cy, min(cw, ch) * 0.5f)
                val woodBodyFalseStart = isWoodOrb && maxGreenQuads < 3 && maxWhiteGoRatio < 0.35f
                val isStart = !isBlessedCandidate && !woodBodyFalseStart && (
                    (maxWhiteGoRatio >= 0.25f && maxGreenQuads >= 2 && maxGreenHits >= 3) ||
                        (isCorner && maxWhiteGoRatio >= 0.42f && maxGreenQuads >= 1 && maxGreenHits >= 2) ||
                        (maxWhiteGoRatio >= 0.34f && ringGQuads >= 3 && maxRingGreenHits >= 6)
                    )
                if (isStart) {
                    startScores.add(idx to (maxGreenQuads * 10f + maxGreenHits + maxWhiteGoRatio * 20f + maxRingGreenHits * 0.6f))
                } else {
                    redQuadsArr[idx] = maxRedQuads
                    redHitsArr[idx] = maxRedHits
                    redVividArr[idx] = maxRedVivid
                    redUnionMaskArr[idx] = unionRedQuadMask
                    redTotalHitsArr[idx] = totalRedHits
                    ringRedQuadsArr[idx] = Integer.bitCount(unionRingRedMask)
                    ringRedHitsArr[idx] = maxRingRedHits
                }
            }
        }

        // Official ToS 「起結有序」 spawns at most 1 Green GO Start Vortex — pick the single highest-scoring cell!
        val chosenStart = startScores.maxByOrNull { it.second }?.first
        if (chosenStart != null) {
            tileFlags[chosenStart] = tileFlags[chosenStart] or TileFlagBits.START_ALLOWED
        }

        // Score & select the single highest-scoring Red-Burst End Vortex:
        //  - Multi-frame quadrant union merges rotating red burst rays across burst frames.
        //  - Edge rescue requires orthogonal span along the unclipped interior edge.
        //  - Penalizes Fire orbs whose adjacent Fire neighbors bleed red into corner pockets so true Red Vortexes win!
        val hasConfirmedStart = chosenStart != null
        val endScores = ArrayList<Pair<Int, Float>>()
        for (idx in 0 until total) {
            if ((tileFlags[idx] and TileFlagBits.START_ALLOWED) != 0) continue
            val r = idx / cols
            val c = idx % cols
            val isTopBot = r == 0 || r == rows - 1
            val isLeftRight = c == 0 || c == cols - 1
            val isEdge = isTopBot || isLeftRight
            val rq = redQuadsArr[idx]
            val rh = redHitsArr[idx]
            val rvh = redVividArr[idx]
            val uMask = redUnionMaskArr[idx]
            val uq = Integer.bitCount(uMask)
            val trh = redTotalHitsArr[idx]
            val rrQ = ringRedQuadsArr[idx]
            val rrH = ringRedHitsArr[idx]
            val hasLeft = (uMask and 0b0011) != 0
            val hasRight = (uMask and 0b1100) != 0
            val hasTop = (uMask and 0b0101) != 0
            val hasBot = (uMask and 0b1010) != 0
            val edgeSpanValid = when {
                isTopBot && isLeftRight -> true
                isLeftRight -> hasTop && hasBot
                isTopBot -> hasLeft && hasRight
                else -> false
            }
            val isRingRescue = hasConfirmedStart && !isFireOrbArr[idx] && !isHeartOrbArr[idx] && r > 0 && rrQ >= 3 && rrH >= 6
            // Without a confirmed Green GO Start Vortex, require crisp vivid crimson burst spikes (and strictly
            // reject ordinary Fire orbs surrounded by Fire neighbors) so non-TL boards NEVER get orphan Red Ends!
            val standaloneEndValid = if (isFireOrbArr[idx]) {
                rq == 4 && rh >= 12 && rvh >= 6
            } else {
                rq >= 3 && rh >= 6 && rvh >= 3
            }
            val isEnd = (hasConfirmedStart && rq >= 3 && rh >= 4) ||
                (!hasConfirmedStart && standaloneEndValid) ||
                (hasConfirmedStart && uq >= 3 && trh >= 5) ||
                (hasConfirmedStart && isEdge && uq >= 2 && trh >= 3 && edgeSpanValid) ||
                isRingRescue
            if (isEnd) {
                val effQ = if (uq >= 3 && trh >= 4) uq else rq
                val effH = if (uq >= 3 && trh >= 4) trh else rh
                val firePenalty = if (isFireOrbArr[idx]) 25f else 0f
                val ringBonus = if (isRingRescue) rrQ * 8f + rrH * 1.5f else 0f
                endScores.add(idx to (effQ * 14f + effH * 2f + rvh + ringBonus - firePenalty))
            }
        }

        val chosenEnd = endScores.maxByOrNull { it.second }?.first
        if (chosenEnd != null) {
            tileFlags[chosenEnd] = tileFlags[chosenEnd] or TileFlagBits.END_REQUIRED
        }
    }

    private fun classifyCellMultiFrame(
        frames: List<VisionFrame>,
        cx: Float,
        cy: Float,
        radius: Float,
        isTrafficLightStart: Boolean = false,
        abnormal: CellAbnormalStats? = null,
        visualHints: BoardVisualHints = BoardVisualHints()
    ): CellState {
        // Votes per element across all frames and circular ring sample points
        val votes = FloatArray(6)
        var totalSatWeight = 0f
        var sampleCount = 0
        var lowSatCount = 0
        var low35Count = 0
        var vineCount = 0
        var slateDarkCount = 0
        var lavaRedCount = 0
        var maxBrightStarCount = 0
        var allSatSum = 0f
        var allValSum = 0f
        var innerRingValSum = 0f
        var innerRingSatSum = 0f
        var innerRingCount = 0
        var outerRingValSum = 0f
        var outerRingSatSum = 0f
        var outerRingCount = 0
        var hueSinSum = 0.0
        var hueCosSum = 0.0
        var maxSampleVal = 0f

        // Sample 3 concentric rings inside the rune orb (0.18*r, 0.36*r, and 0.62*r)
        //  - 0.18*r inner ring captures vivid Heart/Light core even inside white-rimmed Shield/Enchanted orbs!
        //  - Strictly exclude top-right quadrant (dx > 0 && dy < 0) where modern ToS renders B&W Race Badges!
        val ringRadii = floatArrayOf(radius * 0.18f, radius * 0.36f, radius * 0.62f)
        val ringAngles = intArrayOf(8, 16, 16)

        for (f in frames) {
            var frameStarPixels = 0
            for ((ringIdx, ringR) in ringRadii.withIndex()) {
                val angles = ringAngles[ringIdx]
                for (a in 0 until angles) {
                    val theta = (2.0 * PI * a / angles).toFloat()
                    val dx = cos(theta) * ringR
                    val dy = sin(theta) * ringR
                    // Exclude top-right quadrant (screen +X right, -Y up)
                    if (dx > radius * 0.08f && dy < -radius * 0.08f) continue

                    val px = (cx + dx).roundToInt()
                    val py = (cy + dy).roundToInt()
                    val argb = f.getArgb(px, py)
                    val (h, s, v) = rgbToHsv(argb)
                    sampleCount++
                    allSatSum += s
                    allValSum += v
                    if (v > maxSampleVal) maxSampleVal = v

                    if (ringIdx == 0) {
                        innerRingValSum += v
                        innerRingSatSum += s
                        innerRingCount++
                    } else if (ringIdx == 2) {
                        outerRingValSum += v
                        outerRingSatSum += s
                        outerRingCount++
                    }

                    if (s < 0.35f) low35Count++
                    if (s < 0.38f && v in 0.16f..0.48f) vineCount++
                    // Petrified (#04 石化) signature: dark charcoal/navy stone + glowing crimson-orange lava cracks
                    if (v <= 0.36f || (h in 195f..265f && v <= 0.48f && s <= 0.68f)) slateDarkCount++
                    if ((h <= 28f || h >= 342f) && s >= 0.55f && v >= 0.40f) lavaRedCount++
                    if (s >= 0.08f && v >= 0.18f) {
                        val hRad = h.toDouble() * PI / 180.0
                        val hw = (s * v).toDouble()
                        hueCosSum += hw * cos(hRad)
                        hueSinSum += hw * sin(hRad)
                    }

                    // Detect bright white specular star sparkle (only on middle ring outside race badge)
                    if (ringIdx == 1 && v >= 0.93f && s <= 0.18f) {
                        frameStarPixels++
                    }

                    if (s < 0.20f || v < 0.16f) {
                        lowSatCount++
                        continue
                    }

                    val weight = s * (0.4f + 0.6f * v) * (if (ringIdx == 0) 1.25f else 1.0f)
                    totalSatWeight += weight
                    val elIdx = classifyHueToElement(h, s, v)
                    if (elIdx >= 0) {
                        votes[elIdx] += weight
                    }
                }
            }
            // Inner star-gleam scan (center + inner ring at 0.20*r, 8 angles, excluding TR) for ToS Enchanted orb sparkles
            val (_, cs, cv) = rgbToHsv(f.getArgb(cx.roundToInt(), cy.roundToInt()))
            if (cv >= 0.94f && cs <= 0.18f) frameStarPixels += 2
            val innerStarR = radius * 0.20f
            for (a in 0 until 8) {
                val theta = (2.0 * PI * a / 8).toFloat()
                val dx = cos(theta) * innerStarR
                val dy = sin(theta) * innerStarR
                if (dx > 0f && dy < 0f) continue
                val sx = (cx + dx).roundToInt()
                val sy = (cy + dy).roundToInt()
                val (_, ss, sv) = rgbToHsv(f.getArgb(sx, sy))
                if (sv >= 0.93f && ss <= 0.18f) frameStarPixels++
            }
            if (frameStarPixels > maxBrightStarCount) {
                maxBrightStarCount = frameStarPixels
            }
        }

        // Detect modern ToS top-right B&W Race Badge
        val hasRaceBadge = detectTopRightRaceBadge(frames.first(), cx, cy, radius)

        // Pick winning element
        var bestIdx = -1
        var bestVote = 0f
        var secondVote = 0f
        for (i in 0 until 6) {
            if (votes[i] > bestVote) {
                secondVote = bestVote
                bestVote = votes[i]
                bestIdx = i
            } else if (votes[i] > secondVote) {
                secondVote = votes[i]
            }
        }

        val lowSatRatio = lowSatCount.toFloat() / max(1, sampleCount)
        val low35Ratio = low35Count.toFloat() / max(1, sampleCount)
        val vineRatio = vineCount.toFloat() / max(1, sampleCount)
        val slateDarkRatio = slateDarkCount.toFloat() / max(1, sampleCount)
        val lavaRedRatio = lavaRedCount.toFloat() / max(1, sampleCount)
        val allAvgS = allSatSum / max(1, sampleCount)
        val allAvgV = allValSum / max(1, sampleCount)
        val innerAvgV = innerRingValSum / max(1, innerRingCount)
        val innerAvgS = innerRingSatSum / max(1, innerRingCount)
        val outerAvgV = outerRingValSum / max(1, outerRingCount)
        val outerAvgS = outerRingSatSum / max(1, outerRingCount)
        var meanHueDeg = (atan2(hueSinSum, hueCosSum) * 180.0 / PI).toFloat()
        if (meanHueDeg < 0f) meanHueDeg += 360f

        // Multi-Score Non-Waterfall Hazard & Coexistence Resolution (v0.9.0):
        //  - Evaluates physical mutual-exclusion groups by confidence score + wave enemy-skill visualHints
        //    instead of a rigid hardcoded if/else-if waterfall (fixing Electrified Dark/Heart/Water cross-talk!).
        //  - Preserves legitimate coexisting states (e.g., Race Badge + Hazard, Enchanted + Thorn/BloodDrain, Thorn + Hazard).
        val isThornOrb = !isTrafficLightStart && detectThornOverlay(frames, cx, cy, radius)
        val thornBit = if (isThornOrb) HazardBits.THORN else HazardBits.NONE

        val petrifiedRawScore = if (!isTrafficLightStart &&
            slateDarkRatio >= 0.22f &&
            lavaRedRatio >= 0.18f &&
            allAvgV <= 0.64f
        ) {
            (0.82f + (slateDarkRatio - 0.22f) * 0.25f + (lavaRedRatio - 0.18f) * 0.25f).coerceIn(0.82f, 0.96f)
        } else 0f

        val petrifiedPrior = when {
            visualHints.hasFrozenOrPetrified -> 0.08f
            visualHints.hasElectrified && !visualHints.hasFrozenOrPetrified -> -0.10f
            else -> 0f
        }
        val petrifiedScore = if (petrifiedRawScore > 0f) (petrifiedRawScore + petrifiedPrior).coerceIn(0f, 0.98f) else 0f

        if (petrifiedScore >= 0.78f && (abnormal == null || petrifiedScore >= abnormal.primaryAbnormalScore)) {
            return CellState(
                element = Element.UNKNOWN,
                variant = Variant.NORMAL,
                hazards = HazardBits.PETRIFIED,
                confidence = petrifiedScore
            )
        }

        if (!isTrafficLightStart && abnormal != null && abnormal.primaryAbnormalBit != HazardBits.NONE) {
            val baseVariant = if (hasRaceBadge) Variant.RACE else Variant.NORMAL
            val raceVal = if (hasRaceBadge) RaceType.NONE else RaceType.NONE
            return when (abnormal.primaryAbnormalBit) {
                HazardBits.ICE_SEALED -> CellState(
                    element = if (bestIdx >= 0) Element.fromCode(bestIdx) else Element.DARK,
                    variant = baseVariant,
                    hazards = HazardBits.ICE_SEALED,
                    confidence = abnormal.primaryAbnormalScore.coerceIn(0.82f, 0.96f),
                    race = raceVal
                )
                HazardBits.FROZEN -> CellState(
                    element = if (bestIdx >= 0) Element.fromCode(bestIdx) else Element.WATER,
                    variant = baseVariant,
                    hazards = HazardBits.FROZEN or thornBit,
                    confidence = abnormal.primaryAbnormalScore.coerceIn(0.82f, 0.96f),
                    race = raceVal
                )
                HazardBits.PURGATORY_FIRE -> CellState(
                    element = abnormal.recoverElement(excludeElectricCyan = false, fallbackBestIdx = bestIdx),
                    variant = baseVariant,
                    hazards = HazardBits.PURGATORY_FIRE,
                    confidence = abnormal.primaryAbnormalScore.coerceIn(0.84f, 0.97f),
                    race = raceVal
                )
                HazardBits.ELECTRIFIED -> CellState(
                    element = abnormal.recoverElement(excludeElectricCyan = true, fallbackBestIdx = bestIdx),
                    variant = baseVariant,
                    hazards = HazardBits.ELECTRIFIED or thornBit,
                    confidence = abnormal.primaryAbnormalScore.coerceIn(0.84f, 0.97f),
                    race = raceVal
                )
                HazardBits.BOMB -> CellState(
                    element = abnormal.recoverBombRimElement(fallbackBestIdx = bestIdx),
                    variant = baseVariant,
                    hazards = HazardBits.BOMB,
                    confidence = abnormal.primaryAbnormalScore.coerceIn(0.84f, 0.96f),
                    race = raceVal
                )
                else -> CellState(
                    element = if (bestIdx >= 0) Element.fromCode(bestIdx) else Element.DARK,
                    variant = baseVariant,
                    hazards = HazardBits.EVIL_ENERGY,
                    confidence = abnormal.primaryAbnormalScore.coerceIn(0.80f, 0.94f),
                    race = raceVal
                )
            }
        }

        if (bestIdx < 0 || totalSatWeight < 0.5f || lowSatRatio > 0.82f) {
            // Flat pitch-dark modal/menu backdrop (e.g. long-press enemy info popup) has NO bright '?' glyph or orb rim!
            if (outerAvgV < 0.24f && maxSampleVal < 0.42f) {
                return CellState(
                    element = Element.UNKNOWN,
                    variant = Variant.NORMAL,
                    hazards = HazardBits.NONE,
                    confidence = 0.08f
                )
            }
            // Genuine Question / BlackWhite / Petrified orb has bright orb rim or '?' glyph highlights
            val haz = if (lowSatRatio > 0.82f && outerAvgV >= 0.28f) HazardBits.BLACK_WHITE else HazardBits.QUESTION
            return CellState(
                element = Element.HIDDEN,
                variant = Variant.NORMAL,
                hazards = haz,
                confidence = 0.22f
            )
        }

        // Dedicated Blood-Drain & Classic Stone-Locked Runestone (化血符石 #8 / 鎖定符石) Detector:
        // Both mechanics share ToS's grey stone-vine desaturated shell across all 6 attributes:
        //  1) Heart: bleached lilac-white outer shell (outS<=0.25, outV 0.52..0.92 > inV) + dusty mauve core (H 296°..346°)
        //  2) Water/Fire/Wood/Dark: muted stone-greyish body wrapped in dark vines (allAvgS 0.14..0.35, allAvgV 0.28..0.62)
        //  3) Light: muted dark olive-khaki body (H 22°..74°, allAvgS 0.32..0.66, allAvgV 0.24..0.52, inV<=0.48, outV<=0.54)
        // Verified 30/30 on real full-board Locked stage & 8/8 on real Blood-Drain stage with 0 false positives!
        val isBloodDrainHeart = !isTrafficLightStart &&
            meanHueDeg in 296f..346f &&
            allAvgS <= 0.30f &&
            allAvgV in 0.44f..0.76f &&
            innerAvgS >= 0.14f &&
            innerAvgV <= 0.64f &&
            outerAvgS <= 0.25f &&
            outerAvgV >= innerAvgV + 0.04f &&
            outerAvgV in 0.52f..0.92f &&
            low35Ratio >= 0.75f &&
            lowSatRatio <= 0.68f

        val minVineRatio = if (allAvgS <= 0.30f && low35Ratio >= 0.72f) 0.16f else 0.22f
        val isBloodDrainColored = !isTrafficLightStart &&
            !isBloodDrainHeart &&
            bestIdx >= 0 &&
            allAvgS in 0.14f..0.35f &&
            allAvgV in 0.28f..0.62f &&
            innerAvgV <= 0.68f &&
            low35Ratio >= 0.62f &&
            lowSatRatio <= 0.58f &&
            vineRatio >= minVineRatio

        val isBloodDrainLight = !isTrafficLightStart &&
            !isBloodDrainHeart &&
            !isBloodDrainColored &&
            bestIdx == Element.LIGHT.code &&
            allAvgS in 0.32f..0.66f &&
            allAvgV in 0.24f..0.52f &&
            innerAvgV <= 0.48f &&
            outerAvgV <= 0.54f

        if (isBloodDrainHeart || isBloodDrainColored || isBloodDrainLight) {
            val bdStarThreshold = if (bestIdx == Element.LIGHT.code) 8 else 7
            // Stone-wrapped Blood-Drain rims & dark vines in the top-right corner mimic ordinary race badge
            // thresholds (wi~12..14%, md~3), so require strict high-contrast medallion confirmation on Blood-Drain orbs!
            val strictBdRaceBadge = hasRaceBadge && detectTopRightRaceBadge(frames.first(), cx, cy, radius, strict = true)
            val bdVariant = when {
                maxBrightStarCount >= bdStarThreshold -> Variant.ENCHANTED
                strictBdRaceBadge -> Variant.RACE
                else -> Variant.NORMAL
            }
            return CellState(
                element = if (isBloodDrainHeart) Element.HEART else Element.fromCode(bestIdx),
                variant = bdVariant,
                hazards = HazardBits.BLOOD_DRAIN or thornBit,
                confidence = if (isBloodDrainHeart) 0.91f else 0.88f
            )
        }

        // Dedicated Question ('?') / Hidden Orb Detector:
        // Real ToS matchable orbs are vivid (either high saturation outerAvgS >= 0.45, OR bright white-rimmed
        // Shield/Enchanted orbs with outerAvgV >= 0.78).
        // Modern ToS '?' Question Orbs cover BOTH:
        //  1) Slate-blue / steel-grey / dark-indigo / muted-bronze '?' orbs (low saturation + dim outer ring);
        //  2) Deep dark-teal '?' orbs (H in 135..215°, outerAvgV <= 0.42, allAvgV <= 0.36, darkBody >= 0.58)
        //     whose hue lands near Wood/Water while their center is pitch-dark teal with a bright white '?' glyph!
        val isDarkTealQuestionOrb = !isTrafficLightStart &&
            (bestIdx == Element.WOOD.code || bestIdx == Element.WATER.code) &&
            meanHueDeg in 135f..215f &&
            outerAvgV <= 0.42f &&
            allAvgV <= 0.36f &&
            lowSatRatio in 0.08f..0.82f &&
            (abnormal == null || (abnormal.maxDarkBody >= 0.58f && abnormal.minHighVBody <= 0.14f))

        val isSlateQuestionOrb = !isTrafficLightStart && (
            isDarkTealQuestionOrb ||
                (bestIdx == Element.WATER.code &&
                    ((outerAvgV < 0.66f && outerAvgS < 0.46f && lowSatRatio >= 0.06f) ||
                        (outerAvgV < 0.56f && outerAvgS < 0.48f) ||
                        (outerAvgV < 0.70f && lowSatRatio > 0.36f))) ||
                (outerAvgV < 0.64f && outerAvgS < 0.36f && lowSatRatio >= 0.42f) ||
                (outerAvgV < 0.70f && outerAvgS < 0.30f && lowSatRatio >= 0.52f)
            )
        if (isSlateQuestionOrb) {
            return CellState(
                element = Element.HIDDEN,
                variant = Variant.NORMAL,
                hazards = HazardBits.QUESTION,
                confidence = 0.30f
            )
        }

        val dominance = bestVote / max(1e-4f, totalSatWeight)
        val margin = (bestVote - secondVote) / max(1e-4f, bestVote)
        val confidence = (dominance * 0.65f + margin * 0.35f).coerceIn(0f, 1f)

        // Enchanted orb heuristic: strong pure-white star gleam beyond ordinary ToS center rune emblem
        // (ordinary Fire/Dark/Water orbs have small white center glyphs; genuine Enchanted orbs sparkle intensely).
        val baseStarThreshold = if (bestIdx == Element.LIGHT.code) 8 else 7
        val starThreshold = if (isTrafficLightStart) baseStarThreshold + 4 else baseStarThreshold
        val isEnchanted = maxBrightStarCount >= starThreshold && confidence >= 0.58f
        val variant = when {
            isEnchanted -> Variant.ENCHANTED
            hasRaceBadge -> Variant.RACE
            else -> Variant.NORMAL
        }

        return CellState(
            element = Element.fromCode(bestIdx),
            variant = variant,
            hazards = thornBit,
            confidence = confidence
        )
    }

    private data class CellAbnormalStats(
        val primaryAbnormalBit: Int,
        val primaryAbnormalScore: Float,
        val isIceSealed: Boolean,
        val isFrozen: Boolean,
        val isPurgatoryFire: Boolean,
        val isElectrified: Boolean,
        val isBomb: Boolean,
        val isEvilEnergy: Boolean,
        val isColorEvilCandidate: Boolean,
        val minAvgBodyV: Float,
        val maxAvgBodyV: Float,
        val maxDarkBody: Float,
        val minHighVBody: Float,
        val minSatBody: Float,
        val maxCrackSilver: Float,
        val maxBbRed: Float,
        val maxBbCorner: Float,
        val maxFireBorder: Float,
        val maxFireCorner: Float,
        val rimVotes: FloatArray,
        val bombOuterVotes: FloatArray
    ) {
        fun recoverElement(excludeElectricCyan: Boolean, fallbackBestIdx: Int): Element {
            var total = 0f
            var nonWaterTotal = 0f
            var bestNonWater = -1
            var bestNonWaterVote = 0f
            var bestAll = -1
            var bestAllVote = 0f
            for (i in 0 until 6) {
                val w = rimVotes[i]
                total += w
                if (w > bestAllVote) {
                    bestAllVote = w
                    bestAll = i
                }
                if (i != Element.WATER.code) {
                    nonWaterTotal += w
                    if (w > bestNonWaterVote) {
                        bestNonWaterVote = w
                        bestNonWater = i
                    }
                }
            }
            if (excludeElectricCyan && total > 0.1f && nonWaterTotal >= total * 0.30f && bestNonWater >= 0) {
                return Element.fromCode(bestNonWater)
            }
            if (bestAll >= 0 && bestAllVote > 0.1f) {
                return Element.fromCode(bestAll)
            }
            return if (fallbackBestIdx >= 0) Element.fromCode(fallbackBestIdx) else Element.WATER
        }

        fun recoverBombRimElement(fallbackBestIdx: Int): Element {
            var best = -1
            var bestW = 0f
            for (i in 0 until 6) {
                if (bombOuterVotes[i] > bestW) {
                    bestW = bombOuterVotes[i]
                    best = i
                }
            }
            if (best >= 0 && bestW > 0.15f) return Element.fromCode(best)
            return if (fallbackBestIdx >= 0) Element.fromCode(fallbackBestIdx) else Element.WATER
        }
    }

    /**
     * Single-pass 13x13 per-cell color-invariant HSV + lattice analyzer detecting visually unmistakable ToS
     * runestone statuses (Electrified, Frozen, Ice-Sealed, Purgatory Fire, Bomb, Evil Energy) and tile terrains
     * (Burning Tile, Bloodbath Tile, Shattered Tile) across ALL 6 orb colors (Water/Fire/Wood/Light/Dark/Heart)
     * with multi-frame peak fusion and 0/330 false positives on real battle boards.
     */
    private fun analyzeCellAbnormalMultiFrame(
        frames: List<VisionFrame>,
        cx: Float,
        cy: Float,
        cellW: Float,
        cellH: Float,
        visualHints: BoardVisualHints = BoardVisualHints()
    ): CellAbnormalStats {
        var peakIceSealedScore = 0f
        var peakFrozenScore = 0f
        var peakPurgatoryScore = 0f
        var peakElectrifiedScore = 0f
        var peakBombScore = 0f
        var peakEvilEnergyScore = 0f
        var anyColorEvilCandidate = false

        var minAvgBodyV = 1f
        var maxAvgBodyV = 0f
        var maxDarkBody = 0f
        var minHighVBody = 1f
        var minSatBody = 1f
        var maxCrackSilver = 0f
        var maxBbRed = 0f
        var maxBbCorner = 0f
        var maxFireBorder = 0f
        var maxFireCorner = 0f

        val rimVotes = FloatArray(6)
        val bombOuterVotes = FloatArray(6)

        val gridN = 13 // -6..+6 normalized dx/dy in [-0.465..+0.465]
        val stepNorm = 0.465f / 6f
        val gridH = FloatArray(gridN * gridN)
        val gridS = FloatArray(gridN * gridN)
        val gridV = FloatArray(gridN * gridN)

        for (f in frames) {
            // Pass 1: sample 13x13 HSV grid once for both region statistics & adjacent crystal-lattice transitions
            for (iy in -6..6) {
                val dy = iy * stepNorm
                val py = (cy + dy * cellH).roundToInt()
                val rowOff = (iy + 6) * gridN
                for (ix in -6..6) {
                    val dx = ix * stepNorm
                    val px = (cx + dx * cellW).roundToInt()
                    val (h, s, v) = rgbToHsv(f.getArgb(px, py))
                    val gIdx = rowOff + (ix + 6)
                    gridH[gIdx] = h
                    gridS[gIdx] = s
                    gridV[gIdx] = v
                }
            }

            var coreTot = 0; var bombRedHits = 0
            var innerTot = 0; var whCoreHits = 0; var satColorCoreHits = 0
            var midTot = 0; var bombGreyHits = 0
            var bodyTot = 0; var bodyVSum = 0f; var whBodyHits = 0; var darkBodyHits = 0
            var highVBodyHits = 0; var satBodyHits = 0; var crackSilverHits = 0
            var iceWhiteBodyHits = 0; var icePurpBodyHits = 0; var tealWispHits = 0; var anyWispHits = 0; var bbRedHits = 0
            var questionGlyphHits = 0; var silverRimTot = 0; var silverRimHits = 0
            var latticePairs = 0; var latticeEdges = 0
            var purgRingTot = 0; var purgMagHits = 0
            var cornerTot = 0; var bbCornerHits = 0; var fireCornerHits = 0
            var borderTot = 0; var elecBorderHits = 0; var elecCyanBorderHits = 0; var fireBorderHits = 0
            val cTot = IntArray(4)
            val cElec = IntArray(4)
            val cBright = IntArray(4)
            val cIceDark = IntArray(4)

            for (iy in -6..6) {
                val dy = iy * stepNorm
                val ay = abs(dy)
                val rowOff = (iy + 6) * gridN
                for (ix in -6..6) {
                    val dx = ix * stepNorm
                    val ax = abs(dx)
                    val rr = hypot(dx.toDouble(), dy.toDouble()).toFloat()
                    val linf = max(ax, ay)
                    val gIdx = rowOff + (ix + 6)
                    val h = gridH[gIdx]
                    val s = gridS[gIdx]
                    val v = gridV[gIdx]

                    if (rr <= 0.145f) {
                        coreTot++
                        if ((h <= 18f || h >= 342f) && s >= 0.58f && v >= 0.52f) bombRedHits++
                    }
                    if (rr <= 0.285f) {
                        innerTot++
                        if (v >= 0.90f && s <= 0.26f) whCoreHits++
                        // Color-invariant underlying orb facet color (ANY of the 6 elements with S>=0.32 & V>=0.38)
                        if (v >= 0.38f && s >= 0.32f) satColorCoreHits++
                    }
                    if (rr in 0.18f..0.355f) {
                        midTot++
                        if (s <= 0.24f && v in 0.22f..0.68f) bombGreyHits++
                    }
                    if (rr <= 0.385f) {
                        bodyTot++
                        bodyVSum += v
                        if (v >= 0.88f && s <= 0.28f) whBodyHits++
                        if (v < 0.28f) darkBodyHits++
                        if (v >= 0.60f) highVBodyHits++
                        if (s >= 0.35f && v >= 0.28f) satBodyHits++
                        if (s <= 0.22f && v in 0.22f..0.85f) crackSilverHits++
                        if (v >= 0.74f && s <= 0.30f) iceWhiteBodyHits++
                        if (v >= 0.35f && h in 250f..310f && s >= 0.35f) icePurpBodyHits++
                        // Tight turquoise wisp hue (162..198°) separates Evil Energy wisps from regular blue Water (202..230°)
                        if (h in 162f..198f && s >= 0.22f && v >= 0.32f) tealWispHits++
                        // Element-colored glowing wisps (Fire orange, Wood green, Light gold, Dark purple, Heart pink)
                        if (s >= 0.24f && v >= 0.28f) anyWispHits++
                        if (v >= 0.62f && s <= 0.25f) questionGlyphHits++
                        if ((h <= 22f || h >= 332f) && s >= 0.28f && v in 0.12f..0.42f) bbRedHits++

                        // Color-invariant ice crystal lattice texture: sharp white-vs-saturated jumps between neighbors
                        if (ix < 6 && hypot((dx + stepNorm).toDouble(), dy.toDouble()) <= 0.385) {
                            latticePairs++
                            val nIdx = gIdx + 1
                            if (abs(s - gridS[nIdx]) >= 0.22f && min(v, gridV[nIdx]) >= 0.45f) latticeEdges++
                        }
                        if (iy < 6 && hypot(dx.toDouble(), (dy + stepNorm).toDouble()) <= 0.385) {
                            latticePairs++
                            val nIdx = gIdx + gridN
                            if (abs(s - gridS[nIdx]) >= 0.22f && min(v, gridV[nIdx]) >= 0.45f) latticeEdges++
                        }
                    }
                    if (rr in 0.22f..0.385f && s >= 0.30f && v >= 0.46f) {
                        // Rim votes for underlying element recovery across all 6 colors (excludes dark brown tile V < 0.46;
                        // Light orb amber-gold outer compass tips sit at H∈[15°,74°] while pure Fire sits at H<15°/≥346°)
                        val elIdx = when {
                            h < 15f || h >= 346f -> Element.FIRE.code
                            h in 15f..74f -> Element.LIGHT.code
                            else -> classifyHueToElement(h, s, v)
                        }
                        if (elIdx >= 0) rimVotes[elIdx] += s * v
                    }
                    if (rr in 0.33f..0.44f && s >= 0.35f && v >= 0.36f) {
                        val elIdx = classifyHueToElement(h, s, v)
                        if (elIdx >= 0) bombOuterVotes[elIdx] += s * v
                    }
                    if (rr in 0.36f..0.45f) {
                        silverRimTot++
                        if (v >= 0.48f && s <= 0.42f) silverRimHits++
                    }
                    if (rr in 0.34f..0.48f) {
                        purgRingTot++
                        if (v >= 0.55f && h in 268f..328f && s >= 0.28f) purgMagHits++
                    }
                    if (ax >= 0.31f && ay >= 0.31f) {
                        val ci = (if (dx > 0f) 1 else 0) + (if (dy > 0f) 2 else 0)
                        cTot[ci]++
                        if (v >= 0.48f && ((h in 182f..268f && s >= 0.22f) || (v >= 0.78f && s <= 0.28f))) cElec[ci]++
                        // Color-invariant bright square corner (any bright crystal/frosted facet covering normally dark corners)
                        if (v >= 0.48f && (s <= 0.36f || (v >= 0.54f && s >= 0.28f))) cBright[ci]++
                        // Purple-tinted or frosted square corner for 3-turn Ice-Sealed cubes
                        if (v >= 0.34f && ((h in 240f..315f) || s <= 0.30f)) cIceDark[ci]++
                        if (ax >= 0.33f && ay >= 0.33f) {
                            cornerTot++
                            if ((h <= 22f || h >= 332f) && s >= 0.28f && v in 0.12f..0.38f) bbCornerHits++
                            if (h in 10f..48f && s >= 0.52f && v >= 0.44f) fireCornerHits++
                        }
                    }
                    if (linf >= 0.385f) {
                        borderTot++
                        if (v >= 0.52f && ((h in 182f..270f) || s <= 0.26f)) elecBorderHits++
                        if (v >= 0.50f && h in 182f..262f && s >= 0.24f) elecCyanBorderHits++
                        if (h in 10f..48f && s >= 0.52f && v >= 0.46f) fireBorderHits++
                    }
                }
            }

            val bTot = max(1, bodyTot).toFloat()
            val avgV = bodyVSum / bTot
            val whCore = whCoreHits.toFloat() / max(1, innerTot)
            val whBody = whBodyHits.toFloat() / bTot
            val satColorCore = satColorCoreHits.toFloat() / max(1, innerTot)
            val darkBody = darkBodyHits.toFloat() / bTot
            val highVBody = highVBodyHits.toFloat() / bTot
            val satBody = satBodyHits.toFloat() / bTot
            val crackSilver = crackSilverHits.toFloat() / bTot
            val iceWhiteBody = iceWhiteBodyHits.toFloat() / bTot
            val icePurpBody = icePurpBodyHits.toFloat() / bTot
            val latticeRatio = latticeEdges.toFloat() / max(1, latticePairs)
            val tealWisp = tealWispHits.toFloat() / bTot
            val anyWisp = anyWispHits.toFloat() / bTot
            val bbRed = bbRedHits.toFloat() / bTot
            val bbCorner = bbCornerHits.toFloat() / max(1, cornerTot)
            val purgMag = purgMagHits.toFloat() / max(1, purgRingTot)
            val bombRed = bombRedHits.toFloat() / max(1, coreTot)
            val bombGrey = bombGreyHits.toFloat() / max(1, midTot)
            val elecBorder = elecBorderHits.toFloat() / max(1, borderTot)
            val elecCyanBorder = elecCyanBorderHits.toFloat() / max(1, borderTot)
            val fireBorder = fireBorderHits.toFloat() / max(1, borderTot)
            val fireCorner = fireCornerHits.toFloat() / max(1, cornerTot)

            var elecCornerHits = 0
            var brightCornerHits = 0
            var iceDarkCornerHits = 0
            for (ci in 0 until 4) {
                val ct = max(1, cTot[ci]).toFloat()
                if (cElec[ci] / ct >= 0.16f) elecCornerHits++
                if (cBright[ci] / ct >= 0.20f) brightCornerHits++
                if (cIceDark[ci] / ct >= 0.16f) iceDarkCornerHits++
            }

            // Independent Multi-Score Evaluation (replaces legacy hardcoded if/else-if waterfall!):
            // 1. Ice-Sealed (#03 冰封): matte purple crystal cube
            val isCrystalIceSealedCube = icePurpBody >= 0.45f &&
                iceWhiteBody in 0.20f..0.44f &&
                latticeRatio >= 0.30f &&
                iceDarkCornerHits >= 2 &&
                whCore < 0.52f
            if (isCrystalIceSealedCube) {
                val s = (0.88f + (icePurpBody - 0.45f) * 0.25f + (latticeRatio - 0.30f) * 0.20f)
                    .coerceIn(0.85f, 0.96f)
                if (s > peakIceSealedScore) peakIceSealedScore = s
            }

            // 2. Frozen (#03 凍結): frosted white crystal cube filling all 4 corners across all 6 orb colors (including Water & Dark!)
            val isCrystalFrozenCube = !isCrystalIceSealedCube &&
                brightCornerHits >= 4 &&
                iceWhiteBody >= 0.38f &&
                satColorCore >= 0.20f &&
                latticeRatio >= 0.30f &&
                whCore < 0.60f
            if (isCrystalFrozenCube) {
                val s = (0.88f + (iceWhiteBody - 0.38f) * 0.25f + (latticeRatio - 0.30f) * 0.20f)
                    .coerceIn(0.84f, 0.96f)
                if (s > peakFrozenScore) peakFrozenScore = s
            }

            // 3. Purgatory Fire (#59 煉獄之火): blinding white-hot body + thick neon-magenta fire halo
            //    Requires stronger magenta ring when cyan lightning border is present so Electrified Dark/Heart orbs never misclassify!
            val purgEnoughMag = (purgMag >= 0.22f && purgMag >= elecCyanBorder * 1.8f) ||
                (purgMag >= 0.14f && elecCyanBorder < 0.09f && elecCornerHits <= 1)
            if (whCore >= 0.65f && whBody >= 0.52f && purgEnoughMag) {
                val s = (0.82f + (purgMag - elecCyanBorder) * 0.35f).coerceIn(0.76f, 0.96f)
                if (s > peakPurgatoryScore) peakPurgatoryScore = s
            }

            // 4. Electrified (#01 電擊): peak white-core flash phase OR crackling cyan lightning border/corners
            //    (Crystal-lattice Frozen/Ice-Sealed cubes without a blazing >=0.60 white core are excluded unless Wave Prior says Electrified!)
            val allowElecOnCrystal = visualHints.hasElectrified && !visualHints.hasFrozenOrPetrified
            val notPureCrystalCube = allowElecOnCrystal || (!isCrystalFrozenCube && !isCrystalIceSealedCube)
            val elecCond1 = notPureCrystalCube && whCore >= 0.30f && whBody >= 0.25f && elecBorder >= 0.24f && elecCyanBorder >= 0.14f
            val elecCond2 = notPureCrystalCube && avgV >= 0.62f && whBody >= 0.14f && elecCyanBorder >= 0.34f && elecCornerHits >= 2
            val elecCond3 = notPureCrystalCube && avgV >= 0.58f && whBody >= 0.08f && elecCyanBorder >= 0.42f && elecCornerHits >= 3
            if (elecCond1 || elecCond2 || elecCond3) {
                val baseS = if (elecCond1) 0.85f else 0.83f
                val s = (baseS + elecCyanBorder * 0.18f + elecCornerHits * 0.015f).coerceIn(0.80f, 0.97f)
                if (s > peakElectrifiedScore) peakElectrifiedScore = s
            }

            // 5. Bomb (#09 爆破炸彈): fixed bright red core + matte grey metallic hex ring
            if (bombRed >= 0.22f && bombGrey >= 0.45f) {
                val s = (0.85f + (bombRed - 0.22f) * 0.25f).coerceIn(0.82f, 0.96f)
                if (s > peakBombScore) peakBombScore = s
            }

            // 6. Evil Energy (#12 邪惡能量): dark shadowed orb + glowing turquoise wisps
            val questionGlyphRatio = questionGlyphHits.toFloat() / bTot
            val silverRimRatio = silverRimHits.toFloat() / max(1, silverRimTot)
            val looksLikeQuestionGlyphAndRim = questionGlyphRatio >= 0.036f && silverRimRatio >= 0.25f
            if (!looksLikeQuestionGlyphAndRim && avgV <= 0.34f && darkBody >= 0.54f && highVBody <= 0.08f && tealWisp >= 0.06f) {
                val s = (0.83f + tealWisp * 0.30f).coerceIn(0.80f, 0.94f)
                if (s > peakEvilEnergyScore) peakEvilEnergyScore = s
            }
            if (!looksLikeQuestionGlyphAndRim &&
                peakEvilEnergyScore <= 0f &&
                crackSilver < 0.12f &&
                bbRed < 0.45f &&
                avgV <= 0.26f &&
                darkBody >= 0.62f &&
                highVBody <= 0.12f &&
                anyWisp >= 0.02f
            ) {
                anyColorEvilCandidate = true
            }

            if (avgV < minAvgBodyV) minAvgBodyV = avgV
            if (avgV > maxAvgBodyV) maxAvgBodyV = avgV
            if (darkBody > maxDarkBody) maxDarkBody = darkBody
            if (highVBody < minHighVBody) minHighVBody = highVBody
            if (satBody < minSatBody) minSatBody = satBody
            if (crackSilver > maxCrackSilver) maxCrackSilver = crackSilver
            if (bbRed > maxBbRed) maxBbRed = bbRed
            if (bbCorner > maxBbCorner) maxBbCorner = bbCorner
            if (fireBorder > maxFireBorder) maxFireBorder = fireBorder
            if (fireCorner > maxFireCorner) maxFireCorner = fireCorner
        }

        // Apply Wave Enemy-Skill Visual Priors (SkillPriorVisionFilter at CV cell level):
        val hasExplicitHazardHint = visualHints.hasElectrified ||
            visualHints.hasPurgatoryFire ||
            visualHints.hasFrozenOrPetrified ||
            visualHints.hasWeatheredOrBomb
        var adjIce = peakIceSealedScore
        var adjFrz = peakFrozenScore
        var adjPurg = peakPurgatoryScore
        var adjElec = peakElectrifiedScore
        var adjBomb = peakBombScore
        val adjEvil = peakEvilEnergyScore

        if (hasExplicitHazardHint) {
            if (visualHints.hasElectrified) {
                if (adjElec > 0f) adjElec += 0.12f
                // If enemy explicitly spawns Electrified orbs and NOT Purgatory/Frozen/IceSealed,
                // rescue Dark/Heart/Water Electrified orbs that spilled into adjacent HSV buckets!
                if (!visualHints.hasPurgatoryFire && adjPurg > 0f) {
                    if (adjElec > 0f || adjPurg < 0.93f) {
                        adjElec = max(adjElec, adjPurg)
                        adjPurg = 0f
                    }
                }
                if (!visualHints.hasFrozenOrPetrified) {
                    if (adjIce > 0f && (adjElec > 0f || adjIce < 0.93f)) {
                        if (adjElec > 0f) adjIce = 0f else adjIce -= 0.18f
                    }
                    if (adjFrz > 0f && (adjElec > 0f || adjFrz < 0.93f)) {
                        if (adjElec > 0f) adjFrz = 0f else adjFrz -= 0.18f
                    }
                }
            }
            if (visualHints.hasPurgatoryFire) {
                if (adjPurg > 0f) adjPurg += 0.12f
                if (!visualHints.hasElectrified && adjElec > 0f && adjPurg > 0f) {
                    adjElec -= 0.14f
                }
            }
            if (visualHints.hasFrozenOrPetrified) {
                if (adjIce > 0f) adjIce += 0.10f
                if (adjFrz > 0f) adjFrz += 0.10f
            }
            if (visualHints.hasWeatheredOrBomb && adjBomb > 0f) {
                adjBomb += 0.10f
            }
        }

        // Arbitrate winning primary abnormal state by highest post-prior score (>= 0.78f):
        val candidates = arrayOf(
            HazardBits.ELECTRIFIED to adjElec,
            HazardBits.PURGATORY_FIRE to adjPurg,
            HazardBits.ICE_SEALED to adjIce,
            HazardBits.FROZEN to adjFrz,
            HazardBits.BOMB to adjBomb,
            HazardBits.EVIL_ENERGY to adjEvil
        )
        var winBit = HazardBits.NONE
        var winScore = 0.78f
        for ((bit, sc) in candidates) {
            if (sc > winScore || (winBit == HazardBits.NONE && sc >= winScore)) {
                winScore = sc
                winBit = bit
            }
        }

        return CellAbnormalStats(
            primaryAbnormalBit = winBit,
            primaryAbnormalScore = if (winBit != HazardBits.NONE) winScore.coerceIn(0.78f, 0.98f) else 0f,
            isIceSealed = winBit == HazardBits.ICE_SEALED,
            isFrozen = winBit == HazardBits.FROZEN,
            isPurgatoryFire = winBit == HazardBits.PURGATORY_FIRE,
            isElectrified = winBit == HazardBits.ELECTRIFIED,
            isBomb = winBit == HazardBits.BOMB,
            isEvilEnergy = winBit == HazardBits.EVIL_ENERGY,
            isColorEvilCandidate = anyColorEvilCandidate && winBit == HazardBits.NONE,
            minAvgBodyV = minAvgBodyV,
            maxAvgBodyV = maxAvgBodyV,
            maxDarkBody = maxDarkBody,
            minHighVBody = minHighVBody,
            minSatBody = minSatBody,
            maxCrackSilver = maxCrackSilver,
            maxBbRed = maxBbRed,
            maxBbCorner = maxBbCorner,
            maxFireBorder = maxFireBorder,
            maxFireCorner = maxFireCorner,
            rimVotes = rimVotes,
            bombOuterVotes = bombOuterVotes
        )
    }

    /**
     * Real-screenshot calibrated Thorn Runestone (荊棘符石) detector:
     * Checks the horizontal mid-band strictly inside the orb (|dx| ∈ [0.15..0.78]*r, dy ∈ [-0.15..+0.15]*r)
     * for dark woody-brown thorny vines (H ∈ [14°,44°], S ∈ [0.30,0.88], V ∈ [0.12,0.48]) appearing on
     * BOTH left and right halves (>=10% each, combined >=23%), while confirming top & bottom orb interior
     * remains bright non-brown (tbBrownRatio <= 0.16) across a majority of frames.
     * Tightened upper brightness (V <= 0.48) cleanly rejects golden-yellow Light & Blessed Shield cross arms.
     */
    private fun detectThornOverlay(
        frames: List<VisionFrame>,
        cx: Float,
        cy: Float,
        radius: Float
    ): Boolean {
        if (frames.isEmpty()) return false
        var matchedFrames = 0
        val neededFrames = (frames.size + 1) / 2
        for (f in frames) {
            var leftHits = 0
            var leftTot = 0
            var rightHits = 0
            var rightTot = 0
            for (ix in -8..8) {
                val dx = ix / 10f
                if (abs(dx) < 0.15f || abs(dx) > 0.78f) continue
                for (iy in -2..2) {
                    val dy = iy * 0.075f
                    val px = (cx + dx * radius).roundToInt()
                    val py = (cy + dy * radius).roundToInt()
                    val (h, s, v) = rgbToHsv(f.getArgb(px, py))
                    if (dx < 0f) leftTot++ else rightTot++
                    if (h in 14f..44f && s in 0.30f..0.88f && v in 0.12f..0.48f) {
                        if (dx < 0f) leftHits++ else rightHits++
                    }
                }
            }
            val leftRatio = leftHits.toFloat() / max(1, leftTot)
            val rightRatio = rightHits.toFloat() / max(1, rightTot)
            if (leftRatio < 0.10f || rightRatio < 0.10f || (leftRatio + rightRatio) < 0.23f) continue

            var tbBrown = 0
            var tbTot = 0
            val tbDys = floatArrayOf(-0.48f, -0.36f, 0.36f, 0.48f)
            for (ix in -3..3) {
                val dx = ix * 0.10f
                for (dy in tbDys) {
                    val px = (cx + dx * radius).roundToInt()
                    val py = (cy + dy * radius).roundToInt()
                    val (h, s, v) = rgbToHsv(f.getArgb(px, py))
                    tbTot++
                    if (h in 14f..48f && s in 0.30f..0.88f && v in 0.12f..0.56f) tbBrown++
                }
            }
            if (tbBrown.toFloat() / max(1, tbTot) <= 0.16f) {
                matchedFrames++
                if (matchedFrames >= neededFrames) return true
            }
        }
        return false
    }

    /**
     * Detects ToS top-right circular Race Badge medallion (种族符石徽章, covering ALL 7 races: 神/魔/人/兽/龙/妖/机械).
     * Calibrated across real Demon-race boards (v2_00s/v2_86s: 29/30), Human-race boards (mi15_now: 25/30),
     * AND non-race glossy Heart/Thorn/Normal boards (0/30 false positives!):
     *  - Samples a 7x7 grid strictly inside the medallion area [0.28r..0.78r]
     *  - Requires crisp white/warm-ivory icon & outer circular ring pixels (v >= 0.72, s <= 0.28, >= 11%)
     *    WITH >= 2 white/ivory ring hits in the outer half (ix >= 4 || iy >= 4) — cleanly rejecting normal
     *    glossy Heart orbs whose outer top-right corner is pitch-black checkerboard with 0 outer white hits!
     *  - Requires dark circular medallion background (>= 14% overall AND >= 3 hits inside medallion core ix,iy in 1..4)
     *  - Rejects bright colorful orb bodies (vivid saturation s >= 0.50 && v >= 0.45 must be <= 26%)
     */
    private fun detectTopRightRaceBadge(
        frame: VisionFrame,
        cx: Float,
        cy: Float,
        radius: Float,
        strict: Boolean = false
    ): Boolean {
        val minOff = radius * 0.28f
        val maxOff = radius * 0.78f
        val steps = 7
        var whiteIvoryHits = 0
        var outerWhiteHits = 0
        var darkHits = 0
        var medallionDarkHits = 0
        var vividOrbHits = 0
        var total = 0
        for (iy in 0 until steps) {
            val dy = -(minOff + (maxOff - minOff) * iy / (steps - 1))
            for (ix in 0 until steps) {
                val dx = minOff + (maxOff - minOff) * ix / (steps - 1)
                val (_, s, v) = rgbToHsv(frame.getArgb((cx + dx).roundToInt(), (cy + dy).roundToInt()))
                total++
                if (v >= 0.72f && s <= 0.28f) {
                    whiteIvoryHits++
                    if (ix >= 4 || iy >= 4) outerWhiteHits++
                }
                if (v <= 0.28f) {
                    darkHits++
                    if (ix in 1..4 && iy in 1..4) medallionDarkHits++
                }
                if (s >= 0.50f && v >= 0.45f) {
                    vividOrbHits++
                }
            }
        }
        if (total <= 0) return false
        val whiteRatio = whiteIvoryHits.toFloat() / total
        val darkRatio = darkHits.toFloat() / total
        val vividRatio = vividOrbHits.toFloat() / total
        return if (strict) {
            whiteRatio >= 0.22f &&
                outerWhiteHits >= 5 &&
                darkRatio >= 0.22f &&
                medallionDarkHits >= 7 &&
                vividRatio <= 0.18f
        } else {
            whiteRatio >= 0.11f &&
                outerWhiteHits >= 2 &&
                darkRatio >= 0.14f &&
                medallionDarkHits >= 3 &&
                vividRatio <= 0.26f
        }
    }

    /**
     * Multi-screenshot calibrated Hue-Saturation-Value classifier for Tower of Saviors 6 rune elements:
     * Verified across Xiaomi 15 real battle, 2026 App Store official HD, and 2026 @towerofsaviors YouTube gameplay:
     *  - Fire (红):  H < 22° or >= 346°
     *  - Light (黄): H ∈ [22°, 74°]
     *  - Wood (绿):  H ∈ [74°, 162°]
     *  - Water (蓝): H ∈ [162°, 248°]
     *  - Dark (紫):  H ∈ [248°, 310°] (real 2026 Dark peaks at 285°..303°)
     *  - Heart (粉): H ∈ [310°, 346°] (real 2026 Heart spans 310°..331°, peak ~326°)
     */
    private fun classifyHueToElement(h: Float, s: Float, v: Float): Int {
        return when {
            h < 22f || h >= 346f -> Element.FIRE.code
            h in 22f..74f -> Element.LIGHT.code
            h in 74f..162f -> Element.WOOD.code
            h in 162f..248f -> Element.WATER.code
            h in 248f..310f -> Element.DARK.code
            h in 310f..346f -> Element.HEART.code
            else -> -1
        }
    }

    /**
     * Two-path real-game-calibrated Tower of Saviors Puzzle Shield detector:
     *  - Path 1 (Per-cell 4-sided golden box): Detects classic/synthetic per-cell golden framed puzzles
     *    where EVERY individual puzzle cell has all 4 inner edges glowing gold (mutually exclusive with
     *    perimeter-only polygons since any >=2-cell perimeter-only polyomino has interior unframed seams).
     *  - Path 2 (Real ToS perimeter-polygon filigree & gold seam detector):
     *    Modern Tower of Saviors draws an ornate metallic silver-ivory (or golden) filigree border strictly
     *    along the EXTERIOR PERIMETER of the puzzle polygon, leaving interior cells (e.g. center of a Cross
     *    or 3x3 square) completely open. By scoring all (rows+1)*cols horizontal and rows*(cols+1) vertical
     *    grid seams and solving exact Jordan-curve 0-1 BFS + boundary-energy maximization, this reconstructs
     *    ANY connected puzzle shape (Cross, T, L, Z, 2x2, 3x3 solid, hollow O-ring, dual puzzles) including
     *    all interior cells, with 0 false positives across non-puzzle battle boards and UI screens.
     */
    private fun detectPuzzleRegions(
        frames: List<VisionFrame>,
        geometry: BoardGeometry,
        tileFlags: MutableList<Int>
    ): Int {
        val perCellMarked = detectPerCellGoldBoxPuzzles(frames, geometry, tileFlags)
        if (perCellMarked > 0) return perCellMarked
        return detectPerimeterPolygonPuzzles(frames, geometry, tileFlags)
    }

    private fun detectPerCellGoldBoxPuzzles(
        frames: List<VisionFrame>,
        geometry: BoardGeometry,
        tileFlags: MutableList<Int>
    ): Int {
        val cols = geometry.cols
        val rows = geometry.rows
        val total = cols * rows
        val cellW = geometry.cellWidth
        val cellH = geometry.cellHeight
        val halfW = cellW * 0.465f
        val halfH = cellH * 0.465f
        val samplesPerEdge = 6

        fun isGoldPixel(x: Int, y: Int): Boolean {
            for (f in frames) {
                val (h, s, v) = rgbToHsv(f.getArgb(x, y))
                // Pure warm yellow-gold (36°..64°) cleanly excludes fiery orange Burning Tile borders (10°..33°),
                // preventing contiguous 1x6 Burning Rows / Burning Rings from ever misclassifying as PUZZLE_1!
                if (h in 36f..64f && s >= 0.48f && v >= 0.80f) return true
            }
            return false
        }

        val candidates = BooleanArray(total)
        for (r in 0 until rows) {
            for (c in 0 until cols) {
                val idx = r * cols + c
                if ((tileFlags[idx] and TileFlagBits.STORM) != 0) continue
                val cx = geometry.cellCenterX(c)
                val cy = geometry.cellCenterY(r)
                var topHits = 0
                var botHits = 0
                var leftHits = 0
                var rightHits = 0
                for (i in 0 until samplesPerEdge) {
                    val t = -0.72f + 1.44f * (i.toFloat() / (samplesPerEdge - 1))
                    if (isGoldPixel((cx + t * halfW).roundToInt(), (cy - halfH).roundToInt())) topHits++
                    if (isGoldPixel((cx + t * halfW).roundToInt(), (cy + halfH).roundToInt())) botHits++
                    if (isGoldPixel((cx - halfW).roundToInt(), (cy + t * halfH).roundToInt())) leftHits++
                    if (isGoldPixel((cx + halfW).roundToInt(), (cy + t * halfH).roundToInt())) rightHits++
                }
                if (topHits >= 3 && botHits >= 3 && leftHits >= 3 && rightHits >= 3) {
                    candidates[idx] = true
                }
            }
        }
        return markValidPuzzleCluster(candidates, tileFlags, cols, rows)
    }

    private fun isPuzzleSeamBarPixel(h: Float, s: Float, v: Float): Boolean {
        // 1) Modern ToS silver / pale-ivory / champagne metallic filigree bar (Normal Puzzle Shield)
        if (v >= 0.44f && s <= 0.32f) return true
        // 2) Modern & Classic ToS antique-gold / warm brass filigree bar (Strict Puzzle Shield)
        //    H in [34°, 62°] cleanly separates golden filigree from dark-brown seams (H~24..31, V~0.21)
        //    and red/orange Fire orb rim spill (H < 28).
        if (h in 34f..62f && s >= 0.24f && v >= 0.46f) return true
        // 3) Legacy / Classic bright neon yellow-gold glowing puzzle perimeter (35°..66° excludes fiery orange 10°..33°)
        if (h in 35f..66f && s >= 0.45f && v >= 0.72f) return true
        return false
    }

    private fun detectPerimeterPolygonPuzzles(
        frames: List<VisionFrame>,
        geometry: BoardGeometry,
        tileFlags: MutableList<Int>
    ): Int {
        val cols = geometry.cols
        val rows = geometry.rows
        val total = cols * rows
        if (total < 9) return 0

        val left = geometry.leftPx
        val top = geometry.topPx
        val cw = geometry.cellWidth
        val ch = geometry.cellHeight

        val seamSamples = 11
        val hScores = FloatArray((rows + 1) * cols)
        val vScores = FloatArray(rows * (cols + 1))

        fun isStorm(r: Int, c: Int): Boolean =
            r in 0 until rows && c in 0 until cols && (tileFlags[r * cols + c] and TileFlagBits.STORM) != 0

        fun sampleSeamPixel(x: Int, y: Int): Boolean {
            for (f in frames) {
                val (h, s, v) = rgbToHsv(f.getArgb(x, y))
                if (isPuzzleSeamBarPixel(h, s, v)) return true
            }
            return false
        }

        val interiorOffs = floatArrayOf(-0.045f, -0.0225f, 0f, 0.0225f, 0.045f)

        var strongIntSeams = 0
        var darkIntSeams = 0
        var totalIntSeams = 0

        // Sample ONLY internal grid seams — outer board edges (r=0, r=rows, c=0, c=cols) are polluted by
        // bright white HP text (e.g. "66732/70694") and metallic bottom UI rims!
        for (r in 1 until rows) {
            for (c in 0 until cols) {
                totalIntSeams++
                if (isStorm(r - 1, c) || isStorm(r, c)) {
                    darkIntSeams++
                    continue
                }
                var hits = 0
                for (si in 0 until seamSamples) {
                    val t = 0.20f + 0.60f * (si.toFloat() / (seamSamples - 1))
                    val x = (left + (c + t) * cw).roundToInt()
                    var hit = false
                    for (off in interiorOffs) {
                        val y = (top + (r + off) * ch).roundToInt()
                        if (sampleSeamPixel(x, y)) {
                            hit = true
                            break
                        }
                    }
                    if (hit) hits++
                }
                val score = hits.toFloat() / seamSamples
                hScores[r * cols + c] = score
                if (score >= 0.62f) strongIntSeams++
                if (score <= 0.30f) darkIntSeams++
            }
        }

        // Internal vertical grid seams V[r][c] (c in 1 until cols)
        for (r in 0 until rows) {
            for (c in 1 until cols) {
                totalIntSeams++
                if (isStorm(r, c - 1) || isStorm(r, c)) {
                    darkIntSeams++
                    continue
                }
                var hits = 0
                for (si in 0 until seamSamples) {
                    val t = 0.20f + 0.60f * (si.toFloat() / (seamSamples - 1))
                    val y = (top + (r + t) * ch).roundToInt()
                    var hit = false
                    for (off in interiorOffs) {
                        val x = (left + (c + off) * cw).roundToInt()
                        if (sampleSeamPixel(x, y)) {
                            hit = true
                            break
                        }
                    }
                    if (hit) hits++
                }
                val score = hits.toFloat() / seamSamples
                vScores[r * (cols + 1) + c] = score
                if (score >= 0.62f) strongIntSeams++
                if (score <= 0.30f) darkIntSeams++
            }
        }

        // Global internal-seam sanity gate (preserves monochrome/dimmed puzzle boards like t_6200ms.png!):
        // Even a 2x2 corner or 3-cell edge bar has >= 4 internal perimeter walls, while non-puzzle
        // internal seams stay dark (>= 32% dark, <= 48% bright — rejects white UI screens & bright maps!).
        if (strongIntSeams < 4 || totalIntSeams <= 0) return 0
        if (strongIntSeams.toFloat() / totalIntSeams > 0.48f) return 0
        if (darkIntSeams.toFloat() / totalIntSeams < 0.32f) return 0

        fun hScore(r: Int, c: Int): Float = hScores[r * cols + c]
        fun vScore(r: Int, c: Int): Float = vScores[r * (cols + 1) + c]

        val tau = 0.54f
        data class BoundaryStats(
            val energy: Float,
            val intMeanWall: Float,
            val intStrongRatio: Float,
            val intCount: Int,
            val outerCount: Int
        )

        fun evalBoundary(mask: BooleanArray): BoundaryStats {
            var energy = 0f
            var intWallSum = 0f
            var intStrongWalls = 0
            var intCnt = 0
            var outerCnt = 0
            for (r in 0..rows) {
                val isOuter = (r == 0 || r == rows)
                for (c in 0 until cols) {
                    val a = if (r > 0) mask[(r - 1) * cols + c] else false
                    val b = if (r < rows) mask[r * cols + c] else false
                    if (a != b) {
                        if (isOuter) {
                            // Never reward outer screen edges (HP text / metallic bottom rim); apply a small fixed cost
                            energy -= 0.12f
                            outerCnt++
                        } else {
                            val s = hScore(r, c)
                            energy += (s - tau)
                            intWallSum += s
                            intCnt++
                            if (s >= 0.62f) intStrongWalls++
                        }
                    }
                }
            }
            for (r in 0 until rows) {
                for (c in 0..cols) {
                    val isOuter = (c == 0 || c == cols)
                    val a = if (c > 0) mask[r * cols + (c - 1)] else false
                    val b = if (c < cols) mask[r * cols + c] else false
                    if (a != b) {
                        if (isOuter) {
                            energy -= 0.12f
                            outerCnt++
                        } else {
                            val s = vScore(r, c)
                            energy += (s - tau)
                            intWallSum += s
                            intCnt++
                            if (s >= 0.62f) intStrongWalls++
                        }
                    }
                }
            }
            val denom = max(1, intCnt).toFloat()
            return BoundaryStats(energy, intWallSum / denom, intStrongWalls.toFloat() / denom, intCnt, outerCnt)
        }

        fun refineMask(seed: BooleanArray): BooleanArray {
            val cur = seed.copyOf()
            var curEnergy = evalBoundary(cur).energy
            var improved = true
            while (improved) {
                improved = false
                for (idx in 0 until total) {
                    cur[idx] = !cur[idx]
                    val nextE = evalBoundary(cur).energy
                    if (nextE > curEnergy + 1e-5f) {
                        curEnergy = nextE
                        improved = true
                    } else {
                        cur[idx] = !cur[idx]
                    }
                }
            }
            return cur
        }

        fun areComponentsAdjacent(cA: List<Int>, cB: List<Int>): Boolean {
            val setB = BooleanArray(total)
            for (u in cB) setB[u] = true
            for (u in cA) {
                val r = u / cols
                val c = u % cols
                if (r > 0 && setB[u - cols]) return true
                if (r + 1 < rows && setB[u + cols]) return true
                if (c > 0 && setB[u - 1]) return true
                if (c + 1 < cols && setB[u + 1]) return true
            }
            return false
        }

        val maxPuzzleCells = min(14, total - 8).coerceAtLeast(3)
        val candidateMasks = ArrayList<BooleanArray>(16)

        // Candidate Group 1: Independent Internal Cut-Set Connected Components
        // NEVER glue two adjacent cut components (e.g., 1x5 col 3 + cols 4..5) into one mask!
        for (thresh in floatArrayOf(0.68f, 0.58f, 0.50f, 0.42f)) {
            val visited = BooleanArray(total)
            val comps = ArrayList<List<Int>>()
            for (s in 0 until total) {
                if (visited[s]) continue
                val comp = ArrayList<Int>()
                val q = ArrayDeque<Int>()
                q.addLast(s)
                visited[s] = true
                while (q.isNotEmpty()) {
                    val u = q.removeFirst()
                    comp.add(u)
                    val r = u / cols
                    val c = u % cols
                    if (r > 0 && hScore(r, c) < thresh) {
                        val v = (r - 1) * cols + c
                        if (!visited[v]) { visited[v] = true; q.addLast(v) }
                    }
                    if (r + 1 < rows && hScore(r + 1, c) < thresh) {
                        val v = (r + 1) * cols + c
                        if (!visited[v]) { visited[v] = true; q.addLast(v) }
                    }
                    if (c > 0 && vScore(r, c) < thresh) {
                        val v = r * cols + (c - 1)
                        if (!visited[v]) { visited[v] = true; q.addLast(v) }
                    }
                    if (c + 1 < cols && vScore(r, c + 1) < thresh) {
                        val v = r * cols + (c + 1)
                        if (!visited[v]) { visited[v] = true; q.addLast(v) }
                    }
                }
                comps.add(comp)
            }
            if (comps.size >= 2) {
                val maxSz = comps.maxOf { it.size }
                val smallComps = comps.filter { it.size in 3..maxPuzzleCells && it.size < maxSz }
                for (comp in smallComps) {
                    val rawMask = BooleanArray(total)
                    for (u in comp) rawMask[u] = true
                    candidateMasks.add(rawMask)
                    candidateMasks.add(refineMask(rawMask))
                }
                // Support genuine Dual Puzzles: combine two non-max components ONLY if they are strictly non-adjacent
                if (smallComps.size >= 2) {
                    for (i in 0 until smallComps.size) {
                        for (j in i + 1 until smallComps.size) {
                            if (!areComponentsAdjacent(smallComps[i], smallComps[j])) {
                                val dualMask = BooleanArray(total)
                                for (u in smallComps[i]) dualMask[u] = true
                                for (u in smallComps[j]) dualMask[u] = true
                                candidateMasks.add(dualMask)
                            }
                        }
                    }
                }
            }
        }

        // Candidate Group 2: Corner/2-internal-wall local seed (recovers cleanly if 1 internal wall dips briefly)
        val seed2 = BooleanArray(total)
        var anySeed2 = false
        for (r in 0 until rows) {
            for (c in 0 until cols) {
                var walls = 0
                if (r > 0 && hScore(r, c) >= 0.62f) walls++
                if (r + 1 < rows && hScore(r + 1, c) >= 0.62f) walls++
                if (c > 0 && vScore(r, c) >= 0.62f) walls++
                if (c + 1 < cols && vScore(r, c + 1) >= 0.62f) walls++
                if (walls >= 2) {
                    seed2[r * cols + c] = true
                    anySeed2 = true
                }
            }
        }
        if (anySeed2) {
            candidateMasks.add(refineMask(seed2))
        }

        // Pick highest-energy mask after independently validating every connected component
        var bestComponents: List<List<Int>> = emptyList()
        var bestEnergy = 0f

        for (cand in candidateMasks) {
            val visited = BooleanArray(total)
            val validComps = ArrayList<List<Int>>()
            val cleanMask = BooleanArray(total)
            for (s in 0 until total) {
                if (!cand[s] || visited[s]) continue
                val comp = ArrayList<Int>()
                val q = ArrayDeque<Int>()
                q.addLast(s)
                visited[s] = true
                while (q.isNotEmpty()) {
                    val u = q.removeFirst()
                    comp.add(u)
                    val r = u / cols
                    val c = u % cols
                    val neighbors = intArrayOf(
                        if (r > 0) u - cols else -1,
                        if (r + 1 < rows) u + cols else -1,
                        if (c > 0) u - 1 else -1,
                        if (c + 1 < cols) u + 1 else -1
                    )
                    for (v in neighbors) {
                        if (v >= 0 && cand[v] && !visited[v]) {
                            visited[v] = true
                            q.addLast(v)
                        }
                    }
                }
                if (comp.size in 3..maxPuzzleCells) {
                    val compMask = BooleanArray(total)
                    for (u in comp) compMask[u] = true
                    val st = evalBoundary(compMask)
                    var intSum = 0f
                    var intCnt = 0
                    for (u in comp) {
                        val r = u / cols
                        val c = u % cols
                        if (r + 1 < rows && compMask[(r + 1) * cols + c]) {
                            intSum += hScore(r + 1, c)
                            intCnt++
                        }
                        if (c + 1 < cols && compMask[r * cols + c + 1]) {
                            intSum += vScore(r, c + 1)
                            intCnt++
                        }
                    }
                    val meanInt = if (intCnt > 0) intSum / intCnt else 0f
                    if (st.energy > 1.15f &&
                        st.intCount >= 4 &&
                        st.outerCount <= st.intCount + 2 &&
                        st.intMeanWall >= 0.72f &&
                        st.intStrongRatio >= 0.75f &&
                        meanInt <= 0.44f
                    ) {
                        validComps.add(comp)
                        for (u in comp) cleanMask[u] = true
                    }
                }
            }
            if (validComps.isNotEmpty()) {
                val e = evalBoundary(cleanMask).energy
                if (e > bestEnergy) {
                    bestEnergy = e
                    bestComponents = validComps
                }
            }
        }

        var totalMarked = 0
        bestComponents.forEachIndexed { compIdx, comp ->
            val bit = if (compIdx == 0) TileFlagBits.PUZZLE_1 else TileFlagBits.PUZZLE_2
            for (idx in comp) {
                tileFlags[idx] = tileFlags[idx] or bit
            }
            totalMarked += comp.size
        }
        return totalMarked
    }

    private fun markValidPuzzleCluster(
        candidates: BooleanArray,
        tileFlags: MutableList<Int>,
        cols: Int,
        rows: Int
    ): Int {
        val total = cols * rows
        val visited = BooleanArray(total)
        var totalMarked = 0
        var compIdx = 0

        for (start in 0 until total) {
            if (!candidates[start] || visited[start]) continue
            val component = ArrayList<Int>()
            val queue = ArrayDeque<Int>()
            queue.add(start)
            visited[start] = true
            while (queue.isNotEmpty()) {
                val u = queue.removeFirst()
                component.add(u)
                val r = u / cols
                val c = u % cols
                val neighbors = intArrayOf(
                    if (r > 0) u - cols else -1,
                    if (r + 1 < rows) u + cols else -1,
                    if (c > 0) u - 1 else -1,
                    if (c + 1 < cols) u + 1 else -1
                )
                for (v in neighbors) {
                    if (v >= 0 && candidates[v] && !visited[v]) {
                        visited[v] = true
                        queue.add(v)
                    }
                }
            }
            // Genuine ToS puzzle shields always have >= 3 connected cells
            if (component.size >= 3) {
                val bit = if (compIdx == 0) TileFlagBits.PUZZLE_1 else TileFlagBits.PUZZLE_2
                for (idx in component) {
                    tileFlags[idx] = tileFlags[idx] or bit
                }
                totalMarked += component.size
                compIdx++
            }
        }
        return totalMarked
    }

    private class LaserBeamScan(
        val cols: Int,
        val rows: Int,
        val colIsLaser: BooleanArray,
        val rowIsLaser: BooleanArray,
        val colHaloRgb: Array<FloatArray?>,
        val rowHaloRgb: Array<FloatArray?>
    ) {
        fun isLaserCell(r: Int, c: Int): Boolean =
            (c in 0 until cols && colIsLaser[c]) || (r in 0 until rows && rowIsLaser[r])
    }

    /**
     * Detects continuous full-column or full-row Laser / Light-Prison beams (`【連環光牢】` / `雷射`):
     *  - Requires a razor-straight blinding white core (`V >= 0.86, S <= 0.36`) along `|d_perp| <= 0.09`
     *    covering `>= 75%` of the entire column/row AND piercing all internal cell-to-cell seams
     *    (where normal orbs always have dark borders).
     *  - Enforces bilateral seam contrast (`coreV - leftFlankV >= 0.25` AND `coreV - rightFlankV >= 0.25`)
     *    plus vivid colored laser halo (`flankSeamSat >= 0.22`), achieving `0 / 600` false positives on
     *    normal, Storm, Electrified, Frozen, and UI-occluded real boards!
     */
    private fun detectLaserBeamLines(frame: VisionFrame, geometry: BoardGeometry): LaserBeamScan {
        val cols = geometry.cols
        val rows = geometry.rows
        val colIsLaser = BooleanArray(cols)
        val rowIsLaser = BooleanArray(rows)
        val colHaloRgb = arrayOfNulls<FloatArray>(cols)
        val rowHaloRgb = arrayOfNulls<FloatArray>(rows)
        if (cols < 4 || rows < 4 || frame.width < 64 || frame.height < 64) {
            return LaserBeamScan(cols, rows, colIsLaser, rowIsLaser, colHaloRgb, rowHaloRgb)
        }

        val cw = geometry.cellWidth
        val ch = geometry.cellHeight
        val topY = geometry.topPx.roundToInt().coerceIn(frame.minAccessibleY.coerceAtLeast(0), frame.height - 1)
        val botY = geometry.bottomPx.roundToInt().coerceIn(topY + 1, frame.height)
        val leftX = geometry.leftPx.roundToInt().coerceIn(0, frame.width - 1)
        val rightX = geometry.rightPx.roundToInt().coerceIn(leftX + 1, frame.width)

        // 1. Vertical Column Lasers
        val stepY = max(1, (botY - topY) / 120)
        for (c in 0 until cols) {
            val cx = geometry.cellCenterX(c)
            val x0 = (cx - 0.09f * cw).roundToInt().coerceIn(leftX, rightX - 1)
            val x1 = (cx + 0.09f * cw).roundToInt().coerceIn(x0, rightX - 1)
            var totalScanRows = 0
            var whiteScanRows = 0
            var y = topY
            while (y < botY) {
                totalScanRows++
                var rowHasWhite = false
                var x = x0
                while (x <= x1) {
                    val (_, s, v) = rgbToHsv(frame.getArgb(x, y))
                    if (v >= 0.86f && s <= 0.36f) {
                        rowHasWhite = true
                        break
                    }
                    x++
                }
                if (rowHasWhite) whiteScanRows++
                y += stepY
            }
            if (totalScanRows < 16 || whiteScanRows.toFloat() / totalScanRows < 0.75f) continue

            var seamsOk = 0
            var coreVSum = 0f
            var coreCnt = 0
            var leftVSum = 0f
            var leftCnt = 0
            var rightVSum = 0f
            var rightCnt = 0
            var flankSatSum = 0f
            var flankSatCnt = 0
            val seamFlankRgbs = ArrayList<FloatArray>((rows - 1) * 2)
            val seamHalfY = max(1, (0.05f * ch).roundToInt())

            for (r in 1 until rows) {
                val sy = (geometry.topPx + r * ch).roundToInt()
                val sy0 = (sy - seamHalfY).coerceIn(topY, botY - 1)
                val sy1 = (sy + seamHalfY).coerceIn(sy0, botY - 1)
                var sWhite = 0
                var sTot = 0
                for (yy in sy0..sy1) {
                    for (xx in x0..x1) {
                        val (_, s, v) = rgbToHsv(frame.getArgb(xx, yy))
                        coreVSum += v
                        coreCnt++
                        sTot++
                        if (v >= 0.85f && s <= 0.38f) sWhite++
                    }
                }
                if (sTot > 0 && sWhite.toFloat() / sTot >= 0.45f) seamsOk++

                val lx = (cx - 0.33f * cw).roundToInt()
                if (lx in (leftX + 2) until (rightX - 2)) {
                    var rSum = 0f; var gSum = 0f; var bSum = 0f; var n = 0
                    for (yy in sy0..sy1) {
                        for (xx in (lx - 1)..(lx + 1)) {
                            val argb = frame.getArgb(xx, yy)
                            val (_, s, v) = rgbToHsv(argb)
                            leftVSum += v; leftCnt++
                            flankSatSum += s; flankSatCnt++
                            rSum += ((argb ushr 16) and 0xFF) / 255f
                            gSum += ((argb ushr 8) and 0xFF) / 255f
                            bSum += (argb and 0xFF) / 255f
                            n++
                        }
                    }
                    if (n > 0) seamFlankRgbs.add(floatArrayOf(rSum / n, gSum / n, bSum / n))
                }
                val rx = (cx + 0.33f * cw).roundToInt()
                if (rx in (leftX + 2) until (rightX - 2)) {
                    var rSum = 0f; var gSum = 0f; var bSum = 0f; var n = 0
                    for (yy in sy0..sy1) {
                        for (xx in (rx - 1)..(rx + 1)) {
                            val argb = frame.getArgb(xx, yy)
                            val (_, s, v) = rgbToHsv(argb)
                            rightVSum += v; rightCnt++
                            flankSatSum += s; flankSatCnt++
                            rSum += ((argb ushr 16) and 0xFF) / 255f
                            gSum += ((argb ushr 8) and 0xFF) / 255f
                            bSum += (argb and 0xFF) / 255f
                            n++
                        }
                    }
                    if (n > 0) seamFlankRgbs.add(floatArrayOf(rSum / n, gSum / n, bSum / n))
                }
            }
            val coreMeanV = if (coreCnt > 0) coreVSum / coreCnt else 0f
            val okLeft = if (leftCnt > 0) (coreMeanV - leftVSum / leftCnt) >= 0.25f else true
            val okRight = if (rightCnt > 0) (coreMeanV - rightVSum / rightCnt) >= 0.25f else true
            val okHalo = flankSatCnt > 0 && (flankSatSum / flankSatCnt) >= 0.22f
            val minSeams = (rows - 1).coerceAtLeast(3)
            if (seamsOk >= minSeams && okLeft && okRight && okHalo) {
                colIsLaser[c] = true
                colHaloRgb[c] = medianRgbTriplet(seamFlankRgbs)
            }
        }

        // 2. Horizontal Row Lasers
        val stepX = max(1, (rightX - leftX) / 140)
        for (r in 0 until rows) {
            val cy = geometry.cellCenterY(r)
            val y0 = (cy - 0.09f * ch).roundToInt().coerceIn(topY, botY - 1)
            val y1 = (cy + 0.09f * ch).roundToInt().coerceIn(y0, botY - 1)
            var totalScanCols = 0
            var whiteScanCols = 0
            var x = leftX
            while (x < rightX) {
                totalScanCols++
                var colHasWhite = false
                var yy = y0
                while (yy <= y1) {
                    val (_, s, v) = rgbToHsv(frame.getArgb(x, yy))
                    if (v >= 0.86f && s <= 0.36f) {
                        colHasWhite = true
                        break
                    }
                    yy++
                }
                if (colHasWhite) whiteScanCols++
                x += stepX
            }
            if (totalScanCols < 16 || whiteScanCols.toFloat() / totalScanCols < 0.75f) continue

            var seamsOk = 0
            var coreVSum = 0f
            var coreCnt = 0
            var upVSum = 0f
            var upCnt = 0
            var dnVSum = 0f
            var dnCnt = 0
            var flankSatSum = 0f
            var flankSatCnt = 0
            val seamFlankRgbs = ArrayList<FloatArray>((cols - 1) * 2)
            val seamHalfX = max(1, (0.05f * cw).roundToInt())

            for (c in 1 until cols) {
                val sx = (geometry.leftPx + c * cw).roundToInt()
                val sx0 = (sx - seamHalfX).coerceIn(leftX, rightX - 1)
                val sx1 = (sx + seamHalfX).coerceIn(sx0, rightX - 1)
                var sWhite = 0
                var sTot = 0
                for (yy in y0..y1) {
                    for (xx in sx0..sx1) {
                        val (_, s, v) = rgbToHsv(frame.getArgb(xx, yy))
                        coreVSum += v; coreCnt++
                        sTot++
                        if (v >= 0.85f && s <= 0.38f) sWhite++
                    }
                }
                if (sTot > 0 && sWhite.toFloat() / sTot >= 0.45f) seamsOk++

                val uy = (cy - 0.33f * ch).roundToInt()
                if (uy in (topY + 2) until (botY - 2)) {
                    var rSum = 0f; var gSum = 0f; var bSum = 0f; var n = 0
                    for (yy in (uy - 1)..(uy + 1)) {
                        for (xx in sx0..sx1) {
                            val argb = frame.getArgb(xx, yy)
                            val (_, s, v) = rgbToHsv(argb)
                            upVSum += v; upCnt++
                            flankSatSum += s; flankSatCnt++
                            rSum += ((argb ushr 16) and 0xFF) / 255f
                            gSum += ((argb ushr 8) and 0xFF) / 255f
                            bSum += (argb and 0xFF) / 255f
                            n++
                        }
                    }
                    if (n > 0) seamFlankRgbs.add(floatArrayOf(rSum / n, gSum / n, bSum / n))
                }
                val dy = (cy + 0.33f * ch).roundToInt()
                if (dy in (topY + 2) until (botY - 2)) {
                    var rSum = 0f; var gSum = 0f; var bSum = 0f; var n = 0
                    for (yy in (dy - 1)..(dy + 1)) {
                        for (xx in sx0..sx1) {
                            val argb = frame.getArgb(xx, yy)
                            val (_, s, v) = rgbToHsv(argb)
                            dnVSum += v; dnCnt++
                            flankSatSum += s; flankSatCnt++
                            rSum += ((argb ushr 16) and 0xFF) / 255f
                            gSum += ((argb ushr 8) and 0xFF) / 255f
                            bSum += (argb and 0xFF) / 255f
                            n++
                        }
                    }
                    if (n > 0) seamFlankRgbs.add(floatArrayOf(rSum / n, gSum / n, bSum / n))
                }
            }
            val coreMeanV = if (coreCnt > 0) coreVSum / coreCnt else 0f
            val okUp = if (upCnt > 0) (coreMeanV - upVSum / upCnt) >= 0.25f else true
            val okDn = if (dnCnt > 0) (coreMeanV - dnVSum / dnCnt) >= 0.25f else true
            val okHalo = flankSatCnt > 0 && (flankSatSum / flankSatCnt) >= 0.22f
            if (seamsOk >= cols - 1 && okUp && okDn && okHalo) {
                rowIsLaser[r] = true
                rowHaloRgb[r] = medianRgbTriplet(seamFlankRgbs)
            }
        }

        return LaserBeamScan(cols, rows, colIsLaser, rowIsLaser, colHaloRgb, rowHaloRgb)
    }

    private fun medianRgbTriplet(samples: List<FloatArray>): FloatArray? {
        if (samples.isEmpty()) return null
        val rs = FloatArray(samples.size) { samples[it][0] }.also { it.sort() }
        val gs = FloatArray(samples.size) { samples[it][1] }.also { it.sort() }
        val bs = FloatArray(samples.size) { samples[it][2] }.also { it.sort() }
        val mid = samples.size / 2
        return floatArrayOf(rs[mid], gs[mid], bs[mid])
    }

    /**
     * Recovers the true underlying orb element on a laser-pierced cell by sampling ONLY the un-lasered
     * outer flanks (`|dx| ∈ [0.30..0.38]` for vertical lasers, `|dy| ∈ [0.30..0.38]` for horizontal lasers,
     * or 4 outer diagonal corners if crossed by both) and subtracting the empirically measured additive
     * laser halo at the cell-to-cell dark seams!
     */
    private fun recoverLaserCellState(
        frame: VisionFrame,
        geometry: BoardGeometry,
        r: Int,
        c: Int,
        rawCell: CellState,
        laserScan: LaserBeamScan,
        visualHints: BoardVisualHints
    ): CellState {
        val cw = geometry.cellWidth
        val ch = geometry.cellHeight
        val cx = geometry.cellCenterX(c)
        val cy = geometry.cellCenterY(r)
        val onCol = c in 0 until laserScan.cols && laserScan.colIsLaser[c]
        val onRow = r in 0 until laserScan.rows && laserScan.rowIsLaser[r]

        val flankRgbs = ArrayList<FloatArray>(30)
        val outerOffs = floatArrayOf(-0.38f, -0.34f, -0.30f, 0.30f, 0.34f, 0.38f)
        val innerOffs = floatArrayOf(-0.20f, -0.10f, 0f, 0.10f, 0.20f)

        if (onCol && !onRow) {
            for (dx in outerOffs) {
                for (dy in innerOffs) {
                    val px = (cx + dx * cw).roundToInt()
                    val py = (cy + dy * ch).roundToInt()
                    if (px in 4 until (frame.width - 4) && py in frame.minAccessibleY.coerceAtLeast(0) until frame.height) {
                        val argb = frame.getArgb(px, py)
                        flankRgbs.add(floatArrayOf(
                            ((argb ushr 16) and 0xFF) / 255f,
                            ((argb ushr 8) and 0xFF) / 255f,
                            (argb and 0xFF) / 255f
                        ))
                    }
                }
            }
        } else if (onRow && !onCol) {
            for (dy in outerOffs) {
                for (dx in innerOffs) {
                    val px = (cx + dx * cw).roundToInt()
                    val py = (cy + dy * ch).roundToInt()
                    if (px in 0 until frame.width && py in (frame.minAccessibleY.coerceAtLeast(0) + 4) until (frame.height - 4)) {
                        val argb = frame.getArgb(px, py)
                        flankRgbs.add(floatArrayOf(
                            ((argb ushr 16) and 0xFF) / 255f,
                            ((argb ushr 8) and 0xFF) / 255f,
                            (argb and 0xFF) / 255f
                        ))
                    }
                }
            }
        } else {
            for (dx in outerOffs) {
                for (dy in outerOffs) {
                    val px = (cx + dx * cw).roundToInt()
                    val py = (cy + dy * ch).roundToInt()
                    if (px in 4 until (frame.width - 4) && py in (frame.minAccessibleY.coerceAtLeast(0) + 4) until (frame.height - 4)) {
                        val argb = frame.getArgb(px, py)
                        flankRgbs.add(floatArrayOf(
                            ((argb ushr 16) and 0xFF) / 255f,
                            ((argb ushr 8) and 0xFF) / 255f,
                            (argb and 0xFF) / 255f
                        ))
                    }
                }
            }
        }

        val rawFlank = medianRgbTriplet(flankRgbs)
        val halo = when {
            onCol && onRow -> {
                val ch0 = laserScan.colHaloRgb[c]
                val rh0 = laserScan.rowHaloRgb[r]
                if (ch0 != null && rh0 != null) floatArrayOf(max(ch0[0], rh0[0]), max(ch0[1], rh0[1]), max(ch0[2], rh0[2]))
                else ch0 ?: rh0
            }
            onCol -> laserScan.colHaloRgb[c]
            else -> laserScan.rowHaloRgb[r]
        }

        val recoveredElement = if (rawFlank != null) {
            val exR = if (halo != null) max(0f, halo[0] - 0.14f) else 0f
            val exG = if (halo != null) max(0f, halo[1] - 0.11f) else 0f
            val exB = if (halo != null) max(0f, halo[2] - 0.07f) else 0f
            val cr = (rawFlank[0] - 0.85f * exR).coerceIn(0f, 1f)
            val cg = (rawFlank[1] - 0.85f * exG).coerceIn(0f, 1f)
            val cb = (rawFlank[2] - 0.85f * exB).coerceIn(0f, 1f)
            val mx = max(cr, max(cg, cb))
            val mn = min(cr, min(cg, cb))
            val d = mx - mn
            val sat = if (mx < 1e-5f) 0f else d / mx
            val hue = when {
                d < 1e-5f -> 0f
                mx == cr -> 60f * (((cg - cb) / d) % 6f)
                mx == cg -> 60f * (((cb - cr) / d) + 2f)
                else -> 60f * (((cr - cg) / d) + 4f)
            }.let { if (it < 0f) it + 360f else it }

            if (mx >= 0.18f && sat >= 0.25f) {
                when {
                    hue < 27f || hue >= 344f -> Element.FIRE
                    hue < 79f -> Element.LIGHT
                    hue < 168f -> Element.WOOD
                    hue < 252f -> Element.WATER
                    hue < 296f -> Element.DARK
                    hue < 322f && mx < 0.72f -> Element.DARK
                    else -> Element.HEART
                }
            } else {
                rawCell.element
            }
        } else {
            rawCell.element
        }

        // Strip laser-glare false hazards (`狱` PURGATORY_FIRE, `电` ELECTRIFIED, `冰` ICE_SEALED/FROZEN, `?` QUESTION)
        // and center-glare false `+` ENCHANTED unless explicitly backed by wave skill visualHints!
        var falseHazMask = HazardBits.QUESTION or HazardBits.PURGATORY_FIRE
        if (!visualHints.hasElectrified) falseHazMask = falseHazMask or HazardBits.ELECTRIFIED
        if (!visualHints.hasFrozenOrPetrified) falseHazMask = falseHazMask or HazardBits.ICE_SEALED or HazardBits.FROZEN
        val cleanedHazards = rawCell.hazards and falseHazMask.inv()

        return rawCell.copy(
            element = recoveredElement,
            variant = if (rawCell.variant == Variant.ENCHANTED) Variant.NORMAL else rawCell.variant,
            hazards = cleanedHazards,
            confidence = if (recoveredElement.isMatchable) max(rawCell.confidence, 0.90f) else rawCell.confidence
        )
    }

    private fun rgbToHsv(argb: Int): Triple<Float, Float, Float> {
        val r = ((argb ushr 16) and 0xFF) / 255f
        val g = ((argb ushr 8) and 0xFF) / 255f
        val b = (argb and 0xFF) / 255f
        val mx = max(r, max(g, b))
        val mn = min(r, min(g, b))
        val d = mx - mn
        val h = when {
            d < 1e-5f -> 0f
            mx == r -> 60f * (((g - b) / d) % 6f)
            mx == g -> 60f * (((b - r) / d) + 2f)
            else -> 60f * (((r - g) / d) + 4f)
        }.let { if (it < 0f) it + 360f else it }
        val s = if (mx < 1e-5f) 0f else d / mx
        return Triple(h, s, mx)
    }

    companion object {
        const val LOW_CONFIDENCE_THRESHOLD = 0.55f
        const val PUZZLE_BORDER_THRESHOLD = 0.42f

        /**
         * Reads the attribute element (Water/Fire/Wood/Light/Dark) of team portrait slot [col] (0..5)
         * from its top-left corner attribute emblem (`x ∈ [0.03..0.30]*cw`, `y ∈ [topPx-1.24*ch..topPx-0.96*ch]`).
         * Verified 23/23 (100%) across real ToS battle screenshots; returns [Element.UNKNOWN] if empty/out-of-bounds.
         */
        fun detectPortraitAttribute(frame: VisionFrame, geometry: BoardGeometry, col: Int): Element {
            if (geometry.cols != 6 || col !in 0 until 6) return Element.UNKNOWN
            val cw = geometry.cellWidth
            val ch = geometry.cellHeight
            val y0 = (geometry.topPx - 1.24f * ch).roundToInt()
            val y1 = (geometry.topPx - 0.96f * ch).roundToInt()
            if (y0 < frame.minAccessibleY || y0 < 0 || y1 >= frame.height || y1 <= y0 + 2) return Element.UNKNOWN
            val x0 = (geometry.leftPx + (col + 0.03f) * cw).roundToInt().coerceIn(0, frame.width - 1)
            val x1 = (geometry.leftPx + (col + 0.30f) * cw).roundToInt().coerceIn(x0, frame.width - 1)
            if (x1 <= x0 + 2) return Element.UNKNOWN

            val stepX = max(1, (x1 - x0) / 10)
            val stepY = max(1, (y1 - y0) / 10)
            val votes = FloatArray(5) // 0=Water, 1=Fire, 2=Wood, 3=Light, 4=Dark
            var y = y0
            while (y <= y1) {
                var x = x0
                while (x <= x1) {
                    val argb = frame.getArgb(x, y)
                    val r = ((argb ushr 16) and 0xFF) / 255f
                    val g = ((argb ushr 8) and 0xFF) / 255f
                    val b = (argb and 0xFF) / 255f
                    val mx = max(r, max(g, b))
                    val mn = min(r, min(g, b))
                    val d = mx - mn
                    val s = if (mx < 1e-5f) 0f else d / mx
                    if (s >= 0.36f && mx >= 0.28f && d >= 1e-5f) {
                        var h = when (mx) {
                            r -> 60f * (((g - b) / d) % 6f)
                            g -> 60f * (((b - r) / d) + 2f)
                            else -> 60f * (((r - g) / d) + 4f)
                        }
                        if (h < 0f) h += 360f
                        val el = when {
                            h < 22f || h >= 346f -> Element.FIRE.code
                            h in 22f..74f -> Element.LIGHT.code
                            h in 74f..162f -> Element.WOOD.code
                            h in 162f..248f -> Element.WATER.code
                            h in 248f..318f -> Element.DARK.code
                            else -> -1
                        }
                        if (el in 0..4) votes[el] += s * mx
                    }
                    x += stepX
                }
                y += stepY
            }
            var bestIdx = -1
            var bestVote = 0f
            for (i in 0 until 5) {
                if (votes[i] > bestVote) {
                    bestVote = votes[i]
                    bestIdx = i
                }
            }
            return if (bestIdx >= 0 && bestVote >= 1.5f) Element.fromCode(bestIdx) else Element.UNKNOWN
        }

        fun detectAllPortraitAttributes(frame: VisionFrame, geometry: BoardGeometry): List<Element> =
            if (geometry.cols == 6) List(6) { c -> detectPortraitAttribute(frame, geometry, c) } else emptyList()
    }
}
