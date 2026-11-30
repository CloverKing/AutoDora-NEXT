package com.autodora.next.vision

import android.graphics.Bitmap
import com.autodora.next.model.*
import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min

/**
 * Dedicated Computer-Vision Board Recognizer for Puzzle & Dragons 0 (智龙迷城 0).
 *
 * Strictly isolated from Tower of Saviors ONNX models (BoardMasterGridNet / BadgeMicroNet / EnemyIconNet)
 * so TOS artwork priors can NEVER corrupt P&D 0 boards.
 *
 * Capabilities:
 *  - Dynamic 6x5 / 7x6 / 5x4 portrait & landscape cell sampling
 *  - 10-orb classification: Water, Fire, Wood, Light, Dark, Heart, Jammer, Poison, Mortal Poison, Bomb
 *  - P&D 0 hazard & terrain detectors: PadLocked, PadBlind, PadCloud, PadTape (full row/col), Enhanced (+), Minus (-)
 *  - Multi-frame Roulette (转盘) cell detector & cycle period estimator
 *  - 6-slot Monster Active Skill readiness glow detector for Pad0SkillAutomator
 */
class Pad0BoardRecognizer : BoardRecognizer {

    override val name: String = "P&D 0 Dedicated CV-v1.0"

    override suspend fun recognize(frames: List<Bitmap>, geometry: BoardGeometry): RecognitionResult {
        val visionFrames = frames.map { DirectBitmapVisionFrame(it) }
        val now = System.currentTimeMillis()
        val timestamps = List(visionFrames.size) { i -> now - (visionFrames.size - 1 - i) * 260L }
        return recognizeFromFrames(visionFrames, geometry, timestamps)
    }

    fun recognizeFromFrames(
        frames: List<VisionFrame>,
        geometry: BoardGeometry,
        frameTimestampsMs: List<Long> = emptyList()
    ): RecognitionResult {
        val startNs = System.nanoTime()
        val cols = geometry.cols
        val rows = geometry.rows
        val total = cols * rows
        if (frames.isEmpty()) {
            val emptyBoard = BoardState(
                cols = cols,
                rows = rows,
                cells = List(total) { CellState(Element.UNKNOWN) }
            )
            return RecognitionResult(emptyBoard, 0f, (0 until total).toList(), 0, name, 0.0)
        }

        val primary = frames.last()
        val cellStates = ArrayList<CellState>(total)
        val tileFlags = IntArray(total) { TileFlagBits.NONE }
        val lowConf = ArrayList<Int>()
        var confSum = 0f

        // Per-frame hue & element history for multi-frame Roulette detection
        val perFrameElements = Array(frames.size) { Array(total) { Element.UNKNOWN } }
        val perFrameHues = Array(frames.size) { FloatArray(total) }
        val cellBrightWhiteRatio = FloatArray(total)
        val cellTapeYellowRatio = FloatArray(total)

        for (fi in frames.indices) {
            val f = frames[fi]
            for (r in 0 until rows) {
                for (c in 0 until cols) {
                    val idx = r * cols + c
                    val sample = sampleCellStats(f, geometry, r, c)
                    val (el, conf) = classifyPad0Orb(sample)
                    perFrameElements[fi][idx] = el
                    perFrameHues[fi][idx] = sample.meanHue
                    if (fi == frames.lastIndex) {
                        var hazards = HazardBits.NONE
                        var variant = Variant.NORMAL
                        if (sample.isBlind) hazards = hazards or HazardBits.PAD_BLIND
                        if (sample.hasGoldenLock) hazards = hazards or HazardBits.PAD_LOCKED
                        if (sample.hasPlusSparkle) variant = Variant.ENCHANTED
                        if (sample.hasMinusBadge) hazards = hazards or HazardBits.PAD_MINUS
                        if (sample.isCloud) tileFlags[idx] = tileFlags[idx] or TileFlagBits.PAD_CLOUD

                        cellBrightWhiteRatio[idx] = sample.brightWhiteRatio
                        cellTapeYellowRatio[idx] = sample.tapeBandRatio
                        cellStates.add(
                            CellState(
                                element = el,
                                variant = variant,
                                hazards = hazards,
                                confidence = conf
                            )
                        )
                        confSum += conf
                        if (conf < 0.62f) lowConf.add(idx)
                    }
                }
            }
        }

        // Full-row / full-column Tape (操作不可胶带) consensus check
        detectTapeRowsAndCols(rows, cols, cellTapeYellowRatio, tileFlags)

        // Multi-frame Roulette (转盘) detection & period estimation
        val rouletteSpecs = detectRouletteCells(
            framesCount = frames.size,
            rows = rows,
            cols = cols,
            perFrameElements = perFrameElements,
            perFrameHues = perFrameHues,
            timestampsMs = frameTimestampsMs,
            tileFlags = tileFlags
        )

        val board = BoardState(
            cols = cols,
            rows = rows,
            cells = cellStates,
            tileFlags = tileFlags.toList(),
            rouletteSpecs = rouletteSpecs
        )
        val elapsedMs = (System.nanoTime() - startNs) / 1_000_000.0
        return RecognitionResult(
            board = board,
            averageConfidence = if (total > 0) confSum / total else 0f,
            lowConfidenceIndices = lowConf,
            puzzleCellsDetected = 0,
            engineName = name,
            elapsedMs = elapsedMs
        )
    }

    /**
     * Detects which of the 6 monster slots (index 0..5) have an active-skill ready glow
     * in the monster bar directly above the board (portrait) or alongside/above the board (landscape).
     */
    fun detectReadySkillSlots(
        frame: VisionFrame,
        geometry: BoardGeometry,
        isLandscape: Boolean
    ): BooleanArray {
        val ready = BooleanArray(6) { false }
        val barLeft = geometry.leftPx
        val barWidth = (geometry.rightPx - geometry.leftPx).coerceAtLeast(60f)
        val slotW = barWidth / 6f
        val slotH = (geometry.cellHeight * if (isLandscape) 0.72f else 0.88f).coerceAtLeast(24f)
        val barBottom = (geometry.topPx - geometry.cellHeight * 0.16f).coerceAtLeast(slotH + 4f)
        val barTop = (barBottom - slotH).coerceAtLeast(0f)

        val hsv = FloatArray(3)
        for (slot in 0 until 6) {
            val sx = (barLeft + slot * slotW + slotW * 0.12f).toInt().coerceIn(0, frame.width - 1)
            val ex = (barLeft + (slot + 1) * slotW - slotW * 0.12f).toInt().coerceIn(sx + 1, frame.width)
            val sy = barTop.toInt().coerceIn(0, frame.height - 1)
            val ey = (barTop + slotH * 0.30f).toInt().coerceIn(sy + 1, frame.height)

            var glowCount = 0
            var totalSamples = 0
            val stepX = max(1, (ex - sx) / 8)
            val stepY = max(1, (ey - sy) / 5)
            var y = sy
            while (y < ey) {
                var x = sx
                while (x < ex) {
                    val px = frame.getArgb(x, y)
                    rgbToHsv((px ushr 16) and 0xFF, (px ushr 8) and 0xFF, px and 0xFF, hsv)
                    // Ready skill avatars pulse with bright cyan/gold/white top rim glow
                    if (hsv[2] > 0.76f && (hsv[1] > 0.40f || hsv[2] > 0.90f)) {
                        glowCount++
                    }
                    totalSamples++
                    x += stepX
                }
                y += stepY
            }
            ready[slot] = totalSamples > 0 && (glowCount.toFloat() / totalSamples) >= 0.24f
        }
        return ready
    }

    private data class Pad0CellStats(
        val meanHue: Float,
        val meanSat: Float,
        val meanVal: Float,
        val coreVal: Float,
        val brightWhiteRatio: Float,
        val redSparkRatio: Float,
        val darkShellRatio: Float,
        val hasGoldenLock: Boolean,
        val hasPlusSparkle: Boolean,
        val hasMinusBadge: Boolean,
        val isBlind: Boolean,
        val isCloud: Boolean,
        val tapeBandRatio: Float
    )

    private fun sampleCellStats(frame: VisionFrame, geometry: BoardGeometry, row: Int, col: Int): Pad0CellStats {
        val cx = geometry.cellCenterX(col)
        val cy = geometry.cellCenterY(row)
        val halfW = geometry.cellWidth * 0.36f
        val halfH = geometry.cellHeight * 0.36f

        val hsv = FloatArray(3)
        var sinH = 0.0
        var cosH = 0.0
        var satSum = 0f
        var valSum = 0f
        var coreValSum = 0f
        var coreN = 0
        var brightWhite = 0
        var redSpark = 0
        var darkShell = 0
        var n = 0

        val gridN = 7
        for (gy in 0 until gridN) {
            val ny = -1f + 2f * gy / (gridN - 1)
            val py = (cy + ny * halfH).toInt().coerceIn(0, frame.height - 1)
            for (gx in 0 until gridN) {
                val nx = -1f + 2f * gx / (gridN - 1)
                val px = (cx + nx * halfW).toInt().coerceIn(0, frame.width - 1)
                val argb = frame.getArgb(px, py)
                rgbToHsv((argb ushr 16) and 0xFF, (argb ushr 8) and 0xFF, argb and 0xFF, hsv)
                val h = hsv[0]
                val s = hsv[1]
                val v = hsv[2]
                val rad = Math.toRadians(h.toDouble())
                val w = (0.2 + s).toDouble()
                sinH += kotlin.math.sin(rad) * w
                cosH += kotlin.math.cos(rad) * w
                satSum += s
                valSum += v
                if (abs(nx) <= 0.35f && abs(ny) <= 0.35f) {
                    coreValSum += v
                    coreN++
                }
                if (v > 0.85f && s < 0.16f) brightWhite++
                if ((h <= 25f || h >= 342f) && s > 0.60f && v > 0.55f) redSpark++
                if (v < 0.34f && s < 0.28f) darkShell++
                n++
            }
        }

        val meanHue = ((Math.toDegrees(kotlin.math.atan2(sinH, cosH)) + 360.0) % 360.0).toFloat()
        val meanSat = if (n > 0) satSum / n else 0f
        val meanVal = if (n > 0) valSum / n else 0f
        val coreVal = if (coreN > 0) coreValSum / coreN else meanVal
        val brightWhiteRatio = if (n > 0) brightWhite.toFloat() / n else 0f
        val redSparkRatio = if (n > 0) redSpark.toFloat() / n else 0f
        val darkShellRatio = if (n > 0) darkShell.toFloat() / n else 0f

        // Bottom-right badge region for Lock / + / -
        var goldPixels = 0
        var whitePlusPixels = 0
        var blueMinusPixels = 0
        var badgeN = 0
        val brLeft = (cx + geometry.cellWidth * 0.14f).toInt().coerceIn(0, frame.width - 1)
        val brRight = (cx + geometry.cellWidth * 0.44f).toInt().coerceIn(brLeft + 1, frame.width)
        val brTop = (cy + geometry.cellHeight * 0.14f).toInt().coerceIn(0, frame.height - 1)
        val brBot = (cy + geometry.cellHeight * 0.44f).toInt().coerceIn(brTop + 1, frame.height)
        val stepX = max(1, (brRight - brLeft) / 4)
        val stepY = max(1, (brBot - brTop) / 4)
        var y = brTop
        while (y < brBot) {
            var x = brLeft
            while (x < brRight) {
                val argb = frame.getArgb(x, y)
                rgbToHsv((argb ushr 16) and 0xFF, (argb ushr 8) and 0xFF, argb and 0xFF, hsv)
                if (hsv[0] in 34f..58f && hsv[1] > 0.55f && hsv[2] > 0.68f) goldPixels++
                if (hsv[2] > 0.90f && hsv[1] < 0.25f) whitePlusPixels++
                if (hsv[0] in 195f..235f && hsv[1] > 0.55f && hsv[2] > 0.65f) blueMinusPixels++
                badgeN++
                x += stepX
            }
            y += stepY
        }

        // Perimeter tape warning strip check (black+yellow caution tape around cell edge)
        var tapeHit = 0
        var tapeN = 0
        val edgeY = (cy - geometry.cellHeight * 0.44f).toInt().coerceIn(0, frame.height - 1)
        for (k in 0..5) {
            val ex = (cx - halfW + (2f * halfW * k / 5f)).toInt().coerceIn(0, frame.width - 1)
            val argb = frame.getArgb(ex, edgeY)
            rgbToHsv((argb ushr 16) and 0xFF, (argb ushr 8) and 0xFF, argb and 0xFF, hsv)
            if ((hsv[0] in 40f..62f && hsv[1] > 0.65f && hsv[2] > 0.65f) || hsv[2] < 0.14f) {
                tapeHit++
            }
            tapeN++
        }

        val isCloud = brightWhiteRatio >= 0.72f && meanVal > 0.84f && meanSat < 0.14f
        val isBlind = !isCloud && meanVal < 0.16f && meanSat < 0.22f
        val hasGoldenLock = badgeN > 0 && (goldPixels.toFloat() / badgeN) >= 0.34f && !(meanHue in 34f..66f)
        val hasPlusSparkle = badgeN > 0 && (whitePlusPixels.toFloat() / badgeN) >= 0.32f && !isCloud
        val hasMinusBadge = badgeN > 0 && (blueMinusPixels.toFloat() / badgeN) >= 0.36f && !(meanHue in 188f..232f)

        return Pad0CellStats(
            meanHue = meanHue,
            meanSat = meanSat,
            meanVal = meanVal,
            coreVal = coreVal,
            brightWhiteRatio = brightWhiteRatio,
            redSparkRatio = redSparkRatio,
            darkShellRatio = darkShellRatio,
            hasGoldenLock = hasGoldenLock,
            hasPlusSparkle = hasPlusSparkle,
            hasMinusBadge = hasMinusBadge,
            isBlind = isBlind,
            isCloud = isCloud,
            tapeBandRatio = if (tapeN > 0) tapeHit.toFloat() / tapeN else 0f
        )
    }

    private fun classifyPad0Orb(s: Pad0CellStats): Pair<Element, Float> {
        if (s.isBlind || s.isCloud) return Element.HIDDEN to 0.35f

        // 1. Bomb orb: dark charcoal shell + bright orange/red spark/fuse
        if (s.darkShellRatio >= 0.45f && s.redSparkRatio >= 0.08f && s.meanSat < 0.48f) {
            return Element.BOMB to 0.88f
        }
        // 2. Jammer orb: low-saturation cool grey/silver orb
        if (s.meanSat < 0.24f && s.meanVal in 0.24f..0.74f) {
            return Element.JAMMER to 0.84f
        }
        // 3. Mortal Poison: very dark crimson-violet with bright white skull highlights
        if (s.meanHue in 292f..348f && s.meanVal < 0.38f && s.brightWhiteRatio >= 0.08f) {
            return Element.MORTAL_POISON to 0.85f
        }
        // 4. Poison: dark sickly violet-magenta droplet (darker than Heart, distinct from Dark)
        if (s.meanHue in 285f..325f && s.meanVal in 0.22f..0.48f && s.meanSat in 0.30f..0.72f) {
            return Element.POISON to 0.80f
        }

        // 5. Standard 6 P&D basic elements
        val h = s.meanHue
        return when {
            h >= 346f || h < 22f -> Element.FIRE to 0.93f
            h in 22f..68f -> Element.LIGHT to 0.93f
            h in 72f..166f -> Element.WOOD to 0.93f
            h in 176f..240f -> Element.WATER to 0.93f
            h in 244f..304f -> Element.DARK to 0.91f
            h in 304f..346f -> Element.HEART to 0.91f
            else -> Element.UNKNOWN to 0.40f
        }
    }

    private fun detectTapeRowsAndCols(
        rows: Int,
        cols: Int,
        tapeRatio: FloatArray,
        tileFlags: IntArray
    ) {
        // In P&D, Tape always spans a full row or full column!
        for (r in 0 until rows) {
            var hits = 0
            for (c in 0 until cols) {
                if (tapeRatio[r * cols + c] >= 0.75f) hits++
            }
            if (hits >= cols) {
                for (c in 0 until cols) {
                    tileFlags[r * cols + c] = tileFlags[r * cols + c] or TileFlagBits.PAD_TAPE
                }
            }
        }
        for (c in 0 until cols) {
            var hits = 0
            for (r in 0 until rows) {
                if (tapeRatio[r * cols + c] >= 0.75f) hits++
            }
            if (hits >= rows) {
                for (r in 0 until rows) {
                    tileFlags[r * cols + c] = tileFlags[r * cols + c] or TileFlagBits.PAD_TAPE
                }
            }
        }
    }

    private fun detectRouletteCells(
        framesCount: Int,
        rows: Int,
        cols: Int,
        perFrameElements: Array<Array<Element>>,
        perFrameHues: Array<FloatArray>,
        timestampsMs: List<Long>,
        tileFlags: IntArray
    ): List<RouletteCellSpec> {
        if (framesCount < 2) return emptyList()
        val total = rows * cols
        val changedCells = ArrayList<Int>()
        for (idx in 0 until total) {
            val firstEl = perFrameElements[0][idx]
            val lastEl = perFrameElements[framesCount - 1][idx]
            var distinctEls = HashSet<Element>()
            var maxHueDiff = 0f
            for (fi in 0 until framesCount) {
                val el = perFrameElements[fi][idx]
                if (el.isBasicElement) distinctEls.add(el)
                val diff = hueDistance(perFrameHues[0][idx], perFrameHues[fi][idx])
                if (diff > maxHueDiff) maxHueDiff = diff
            }
            if (distinctEls.size >= 2 && (firstEl != lastEl || maxHueDiff >= 38f)) {
                changedCells.add(idx)
            }
        }
        // If almost the entire board changed, it's a board transition/animation, NOT a roulette cell!
        if (changedCells.isEmpty() || changedCells.size > (total / 3).coerceAtLeast(4)) {
            return emptyList()
        }

        val lastTs = timestampsMs.lastOrNull() ?: System.currentTimeMillis()
        val spanMs = if (timestampsMs.size >= 2) {
            (timestampsMs.last() - timestampsMs.first()).coerceAtLeast(250L)
        } else {
            (framesCount - 1) * 260L
        }

        val standardCycle = listOf(
            Element.FIRE, Element.WATER, Element.WOOD,
            Element.LIGHT, Element.DARK, Element.HEART
        )

        return changedCells.map { idx ->
            tileFlags[idx] = tileFlags[idx] or TileFlagBits.PAD_ROULETTE
            val r = idx / cols
            val c = idx % cols
            val curEl = perFrameElements[framesCount - 1][idx]
            val curIdx = standardCycle.indexOf(curEl).coerceAtLeast(0)
            // Estimate period from transitions observed (default P&D 0 standard 1000ms)
            var transitions = 0
            for (fi in 1 until framesCount) {
                if (perFrameElements[fi][idx] != perFrameElements[fi - 1][idx]) transitions++
            }
            val estPeriod = if (transitions >= 2) {
                (spanMs / transitions).coerceIn(500L, 2000L)
            } else {
                1000L
            }
            RouletteCellSpec(
                row = r,
                col = c,
                periodMs = estPeriod,
                phaseTimestampMs = lastTs,
                cycleElements = standardCycle,
                currentIndex = curIdx
            )
        }
    }

    private fun hueDistance(a: Float, b: Float): Float {
        val d = abs(a - b) % 360f
        return min(d, 360f - d)
    }

    private fun rgbToHsv(r: Int, g: Int, b: Int, out: FloatArray) {
        val rf = r / 255f
        val gf = g / 255f
        val bf = b / 255f
        val maxC = max(rf, max(gf, bf))
        val minC = min(rf, min(gf, bf))
        val delta = maxC - minC
        val h = when {
            delta < 1e-5f -> 0f
            maxC == rf -> 60f * (((gf - bf) / delta) % 6f)
            maxC == gf -> 60f * (((bf - rf) / delta) + 2f)
            else -> 60f * (((rf - gf) / delta) + 4f)
        }
        out[0] = if (h < 0f) h + 360f else h
        out[1] = if (maxC < 1e-5f) 0f else delta / maxC
        out[2] = maxC
    }
}
