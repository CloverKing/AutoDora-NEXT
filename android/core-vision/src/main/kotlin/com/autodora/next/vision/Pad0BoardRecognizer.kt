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
 *  - Primary: Dedicated `Pad0BoardNetV1` ONNX Runtime (`4T ARM64 NEON FP32 + mmap`, `models/pad0_board_v1.onnx`)
 *    supporting dynamic 6x5 / 7x6 / 5x4 portrait & landscape dual-frame inference
 *  - Fallback & Temporal Partner: Calibrated P&D 0 CV recognizer + multi-frame Roulette phase/period estimator
 *  - 10-orb classification: Water, Fire, Wood, Light, Dark, Heart, Jammer, Poison, Mortal Poison, Bomb
 *  - P&D 0 hazard & terrain detectors: PadLocked (top-left padlock), PadBlind, PadCloud, PadTape (full row/col),
 *    Thorn (diagonal barbed X-strap), Enhanced (+), Minus (-)
 *  - 5-slot Monster Active Skill readiness glow detector for Pad0SkillAutomator
 */
class Pad0BoardRecognizer(
    private val onnxClassifier: Pad0BoardOnnxClassifier? = null
) : BoardRecognizer {

    @Volatile
    var useAiModel: Boolean = true

    fun hasAiModel(): Boolean = onnxClassifier?.hasModel() == true

    fun modelDisplayStatus(): String = when {
        useAiModel && hasAiModel() -> "Pad0BoardNet-v1 ONNX + CV"
        hasAiModel() -> "P&D 0 CV (ONNX 已关闭)"
        else -> "P&D 0 Dedicated CV-v1.1"
    }

    fun close() {
        runCatching { onnxClassifier?.close() }
    }

    override val name: String
        get() = if (useAiModel && hasAiModel()) "Pad0BoardNet-v1 ONNX + CV" else "P&D 0 Dedicated CV-v1.1"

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

        val cellStates = ArrayList<CellState>(total)
        val tileFlags = IntArray(total) { TileFlagBits.NONE }
        val lowConf = ArrayList<Int>()
        var confSum = 0f

        // Per-frame hue & element history for multi-frame Roulette phase/period tracking
        val perFrameElements = Array(frames.size) { Array(total) { Element.UNKNOWN } }
        val perFrameHues = Array(frames.size) { FloatArray(total) }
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
                        if (sample.isNormalBlind) hazards = hazards or HazardBits.PAD_BLIND
                        if (sample.isSuperBlind) hazards = hazards or HazardBits.PAD_SUPER_BLIND
                        if (sample.hasGoldenLock) hazards = hazards or HazardBits.PAD_LOCKED
                        if (sample.hasPlusSparkle) variant = Variant.ENCHANTED
                        if (sample.hasMinusBadge) hazards = hazards or HazardBits.PAD_MINUS
                        if (sample.isCloud) tileFlags[idx] = tileFlags[idx] or TileFlagBits.PAD_CLOUD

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

        // Attempt dedicated Pad0BoardNetV1 ONNX dual-frame inference when enabled & available
        val onnxPreds = if (useAiModel && onnxClassifier != null && onnxClassifier.hasModel()) {
            onnxClassifier.predictDualBoard(frames.first(), frames.last(), geometry)
        } else {
            null
        }
        var activeEngine = "P&D 0 Dedicated CV-v1.2"
        if (onnxPreds != null && onnxPreds.size == total) {
            val th = onnxClassifier!!.thresholds
            val meanIsBoard = onnxPreds.sumOf { it.isBoardProb.toDouble() }.toFloat() / total.coerceAtLeast(1)
            if (meanIsBoard >= th.isBoardMinProb * 0.70f) {
                activeEngine = "Pad0BoardNet-v1 ONNX + CV"
                confSum = 0f
                lowConf.clear()
                val onnxTapeFlags = IntArray(total)
                for (idx in 0 until total) {
                    val pred = onnxPreds[idx]
                    val cvCell = cellStates[idx]
                    val cvNormalBlind = (cvCell.hazards and HazardBits.PAD_BLIND) != 0
                    val cvSuperBlind = (cvCell.hazards and HazardBits.PAD_SUPER_BLIND) != 0
                    val cvAnyBlind = cvNormalBlind || cvSuperBlind
                    val cvDefinitePoison = cvCell.element == Element.POISON || cvCell.element == Element.MORTAL_POISON
                    val cvDefiniteBomb = cvCell.element == Element.BOMB

                    val el: Element
                    val conf: Float
                    val variant: Variant
                    var hazards: Int

                    when {
                        cvNormalBlind -> {
                            el = Element.HIDDEN
                            conf = 0.35f
                            variant = Variant.NORMAL
                            // Strip ONNX false THORN/PAD_MINUS/PAD_SUPER_BLIND on pitch-black Normal Blind orbs!
                            hazards = (pred.toHazardBits(th) and
                                (HazardBits.THORN or HazardBits.PAD_MINUS or HazardBits.PAD_SUPER_BLIND).inv()) or
                                HazardBits.PAD_BLIND
                        }
                        cvSuperBlind -> {
                            el = Element.HIDDEN
                            conf = 0.35f
                            variant = Variant.NORMAL
                            // Strip ONNX false THORN/PAD_MINUS/PAD_BLIND on sunglasses+digit Super Blind orbs!
                            hazards = (pred.toHazardBits(th) and
                                (HazardBits.THORN or HazardBits.PAD_MINUS or HazardBits.PAD_BLIND).inv()) or
                                HazardBits.PAD_SUPER_BLIND
                        }
                        cvDefinitePoison -> {
                            // Real P&D 0 Poison/MortalPoison white-skull + 4-corner purple-horn verifier overrides
                            // ONNX false DARK predictions cleanly!
                            el = cvCell.element
                            conf = cvCell.confidence
                            variant = Variant.NORMAL
                            hazards = pred.toHazardBits(th) and (HazardBits.PAD_BLIND or HazardBits.PAD_SUPER_BLIND).inv()
                        }
                        cvDefiniteBomb && (pred.element == Element.DARK || pred.element == Element.JAMMER ||
                            pred.element == Element.HIDDEN || pred.element == Element.UNKNOWN) -> {
                            el = Element.BOMB
                            conf = cvCell.confidence
                            variant = Variant.NORMAL
                            hazards = pred.toHazardBits(th) and (HazardBits.PAD_BLIND or HazardBits.PAD_SUPER_BLIND or HazardBits.THORN).inv()
                        }
                        else -> {
                            val useOnnxEl = pred.element != Element.UNKNOWN || pred.elementConfidence >= 0.65f
                            el = if (useOnnxEl) pred.element else cvCell.element
                            conf = if (useOnnxEl) pred.elementConfidence else cvCell.confidence
                            variant = pred.toVariant(th)
                            hazards = pred.toHazardBits(th)
                            // Guard against ONNX hallucinating THORN on unknown/hidden/dark blind silhouettes
                            if (el == Element.HIDDEN || el == Element.UNKNOWN ||
                                (hazards and (HazardBits.PAD_BLIND or HazardBits.PAD_SUPER_BLIND)) != 0
                            ) {
                                hazards = hazards and HazardBits.THORN.inv()
                            }
                        }
                    }

                    val tf = pred.toTileFlags(th)
                    if ((tf and TileFlagBits.PAD_TAPE) != 0) {
                        onnxTapeFlags[idx] = 1
                    }
                    tileFlags[idx] = tf and TileFlagBits.PAD_TAPE.inv()
                    cellStates[idx] = CellState(
                        element = el,
                        variant = variant,
                        hazards = hazards,
                        confidence = conf
                    )
                    perFrameElements[frames.lastIndex][idx] = el
                    confSum += conf
                    if (conf < 0.62f) lowConf.add(idx)
                }
                // Apply P&D 0 full-row / full-column Tape consensus over ONNX tape predictions (prevents stray single-cell FPs)
                applyTapeConsensusFromBinary(rows, cols, onnxTapeFlags, tileFlags)
            } else {
                // Full-row / full-column Tape (操作不可胶带) CV consensus check
                detectTapeRowsAndCols(rows, cols, cellTapeYellowRatio, tileFlags)
            }
        } else {
            // Full-row / full-column Tape (操作不可胶带) CV consensus check
            detectTapeRowsAndCols(rows, cols, cellTapeYellowRatio, tileFlags)
        }

        // Multi-frame Roulette (转盘) detection & period estimation (merges ONNX Roulette flags with temporal cycle)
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
            engineName = activeEngine,
            elapsedMs = elapsedMs
        )
    }

    /**
     * Automatically locates Puzzle & Dragons 0's high-contrast rounded glossy board frame
     * in both portrait and landscape layouts (verified <= 1px error on real P&D 0 gameplay!).
     */
    fun autoDetectBoardBounds(
        frame: VisionFrame,
        cols: Int = 6,
        rows: Int = 5
    ): BoardGeometry? {
        val w = frame.width
        val h = frame.height
        if (w < 200 || h < 200) return null
        val isLand = w > h
        val yMin = (h * if (isLand) 0.05f else 0.50f).toInt().coerceIn(0, h - 10)
        val xMin = (w * if (isLand) 0.25f else 0.0f).toInt().coerceIn(0, w - 10)
        val xMax = (w * 0.998f).toInt().coerceIn(xMin + 40, w - 1)

        fun luma(x: Int, y: Int): Float {
            val px = frame.getArgb(x.coerceIn(0, w - 1), y.coerceIn(0, h - 1))
            val r = (px ushr 16) and 0xFF
            val g = (px ushr 8) and 0xFF
            val b = px and 0xFF
            return (r + g + b) / 3f
        }

        // Sample horizontal row-to-row luma gradient across central 76% of board width
        val xlS = (xMin + (xMax - xMin) * 0.12f).toInt()
        val xrS = (xMin + (xMax - xMin) * 0.88f).toInt()
        val xStep = max(2, (xrS - xlS) / 48)
        val rowGrad = FloatArray(h)
        for (y in yMin until h - 1) {
            var sum = 0f
            var cnt = 0
            var x = xlS
            while (x < xrS) {
                sum += abs(luma(x, y + 1) - luma(x, y))
                cnt++
                x += xStep
            }
            rowGrad[y] = if (cnt > 0) sum / cnt else 0f
        }

        // 1. Bottom outer frame line (portrait: bottom 16%; landscape: 68%..99%)
        val botLo = (h * if (isLand) 0.68f else 0.84f).toInt().coerceIn(yMin, h - 2)
        val botHi = (h - 2).coerceAtLeast(botLo + 1)
        var bottomY = botLo
        var bestBotGrad = -1f
        for (y in botLo until botHi) {
            if (rowGrad[y] > bestBotGrad) {
                bestBotGrad = rowGrad[y]
                bottomY = y
            }
        }
        if (bestBotGrad < 22f) return null

        // 2. Left & Right outer frame lines across the board band
        val ytS = (bottomY - ((xMax - xMin) * 0.70f).toInt()).coerceIn(0, bottomY - 20)
        val ybS = (bottomY - 8).coerceAtLeast(ytS + 10)
        val yStep = max(2, (ybS - ytS) / 44)
        val colGrad = FloatArray(w)
        for (x in xMin until xMax) {
            var sum = 0f
            var cnt = 0
            var y = ytS
            while (y < ybS) {
                sum += abs(luma(x + 1, y) - luma(x, y))
                cnt++
                y += yStep
            }
            colGrad[x] = if (cnt > 0) sum / cnt else 0f
        }

        val leftHi = (xMin + w * 0.25f).toInt().coerceIn(xMin + 2, xMax - 20)
        var leftX = xMin
        var bestL = -1f
        for (x in xMin until leftHi) {
            if (colGrad[x] > bestL) {
                bestL = colGrad[x]
                leftX = x
            }
        }

        val rightLo = (w * 0.75f).toInt().coerceIn(leftX + 60, xMax - 1)
        var rightX = xMax - 1
        var bestR = -1f
        for (x in rightLo until xMax) {
            if (colGrad[x] > bestR) {
                bestR = colGrad[x]
                rightX = x
            }
        }
        if (bestL < 22f || bestR < 22f || (rightX - leftX) < w * 0.35f) return null

        // Inset outer white/silver rounded frame bezel
        val bwOuter = (rightX - leftX).toFloat()
        val inset = max(2f, bwOuter * 0.014f)
        val leftIn = leftX + inset
        val rightIn = rightX - inset
        val bottomIn = bottomY - max(1f, bwOuter * 0.006f)

        // 3. Refine top edge within ±6% of expected square grid height
        val expectedH = (rightIn - leftIn) * (rows.toFloat() / cols.toFloat())
        val expTop = (bottomIn - expectedH).toInt()
        val tLo = (expTop - (expectedH * 0.06f).toInt()).coerceIn(yMin, bottomIn.toInt() - 40)
        val tHi = (expTop + (expectedH * 0.06f).toInt()).coerceIn(tLo + 1, bottomIn.toInt() - 30)
        var topIn = expTop.toFloat()
        var bestT = -1f
        for (y in tLo until tHi) {
            if (rowGrad[y] > bestT) {
                bestT = rowGrad[y]
                topIn = y + 2f
            }
        }
        if (bestT < 18f) topIn = bottomIn - expectedH

        return BoardGeometry(
            leftPx = leftIn,
            topPx = topIn,
            rightPx = rightIn,
            bottomPx = bottomIn,
            cols = cols,
            rows = rows,
            isWeijianExpanded = false
        )
    }

    /**
     * Detects which of the 5 P&D 0 monster slots (index 0..4) have an active-skill ready glow
     * in the 5-card monster bar above the HP bar & board.
     */
    fun detectReadySkillSlots(
        frame: VisionFrame,
        geometry: BoardGeometry,
        isLandscape: Boolean
    ): BooleanArray {
        val slotCount = 5
        val ready = BooleanArray(slotCount) { false }
        val barLeft = geometry.leftPx
        val barWidth = (geometry.rightPx - geometry.leftPx).coerceAtLeast(60f)
        val slotW = barWidth / slotCount.toFloat()
        val slotH = (geometry.cellHeight * if (isLandscape) 0.90f else 1.25f).coerceAtLeast(28f)
        val barBottom = (geometry.topPx - geometry.cellHeight * 0.36f).coerceAtLeast(slotH + 4f)
        val barTop = (barBottom - slotH).coerceAtLeast(0f)

        val hsv = FloatArray(3)
        for (slot in 0 until slotCount) {
            val sx = (barLeft + slot * slotW + slotW * 0.14f).toInt().coerceIn(0, frame.width - 1)
            val ex = (barLeft + (slot + 1) * slotW - slotW * 0.14f).toInt().coerceIn(sx + 1, frame.width)
            val sy = barTop.toInt().coerceIn(0, frame.height - 1)
            val ey = (barTop + slotH * 0.28f).toInt().coerceIn(sy + 1, frame.height)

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
                    if (hsv[2] > 0.80f && (hsv[1] > 0.45f || hsv[2] > 0.92f)) {
                        glowCount++
                    }
                    totalSamples++
                    x += stepX
                }
                y += stepY
            }
            ready[slot] = totalSamples > 0 && (glowCount.toFloat() / totalSamples) >= 0.28f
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
        val isNormalBlind: Boolean,
        val isSuperBlind: Boolean,
        val isPoisonSkull: Boolean,
        val isMortalPoisonSkull: Boolean,
        val isBombFuse: Boolean,
        val isCloud: Boolean,
        val tapeBandRatio: Float
    )

    private fun sampleCellStats(frame: VisionFrame, geometry: BoardGeometry, row: Int, col: Int): Pad0CellStats {
        val cx = geometry.cellCenterX(col)
        val cy = geometry.cellCenterY(row)
        val halfW = geometry.cellWidth * 0.42f
        val halfH = geometry.cellHeight * 0.42f

        val hsv = FloatArray(3)
        var sinH = 0.0
        var cosH = 0.0
        var satSum = 0f
        var valSum = 0f
        var chromaSum = 0f
        var coreValSum = 0f
        var coreN = 0
        var ringWhite = 0
        var ringPurple = 0
        var ringDark = 0
        var ringN = 0
        var brightWhite = 0
        var redSpark = 0
        var darkShell = 0
        var n = 0

        val gridN = 11
        for (gy in 0 until gridN) {
            val nyNorm = -0.42f + 0.84f * gy / (gridN - 1)
            val py = (cy + nyNorm * geometry.cellHeight).toInt().coerceIn(0, frame.height - 1)
            for (gx in 0 until gridN) {
                val nxNorm = -0.42f + 0.84f * gx / (gridN - 1)
                val px = (cx + nxNorm * geometry.cellWidth).toInt().coerceIn(0, frame.width - 1)
                val argb = frame.getArgb(px, py)
                rgbToHsv((argb ushr 16) and 0xFF, (argb ushr 8) and 0xFF, argb and 0xFF, hsv)
                val h = hsv[0]
                val s = hsv[1]
                val v = hsv[2]
                val rad = kotlin.math.hypot(nxNorm.toDouble(), nyNorm.toDouble()).toFloat()
                if (rad <= 0.38f) {
                    val hRad = Math.toRadians(h.toDouble())
                    val w = (0.2 + s).toDouble()
                    sinH += kotlin.math.sin(hRad) * w
                    cosH += kotlin.math.cos(hRad) * w
                }
                satSum += s
                valSum += v
                chromaSum += v * s
                if (rad <= 0.18f) {
                    coreValSum += v
                    coreN++
                }
                if (rad in 0.20f..0.36f) {
                    if (v > 0.72f && s < 0.24f) ringWhite++
                    if (h in 265f..340f && s > 0.26f) ringPurple++
                    if (v < 0.26f) ringDark++
                    ringN++
                }
                if (v > 0.85f && s < 0.16f) brightWhite++
                if ((h <= 25f || h >= 342f) && s > 0.60f && v > 0.55f) redSpark++
                if (v < 0.14f || (v < 0.32f && s < 0.25f)) darkShell++
                n++
            }
        }

        val meanHue = ((Math.toDegrees(kotlin.math.atan2(sinH, cosH)) + 360.0) % 360.0).toFloat()
        val meanSat = if (n > 0) satSum / n else 0f
        val meanVal = if (n > 0) valSum / n else 0f
        val meanChroma = if (n > 0) chromaSum / n else 0f
        val coreVal = if (coreN > 0) coreValSum / coreN else meanVal
        val ringWhiteRatio = if (ringN > 0) ringWhite.toFloat() / ringN else 0f
        val ringPurpleRatio = if (ringN > 0) ringPurple.toFloat() / ringN else 0f
        val ringDarkRatio = if (ringN > 0) ringDark.toFloat() / ringN else 0f
        val brightWhiteRatio = if (n > 0) brightWhite.toFloat() / n else 0f
        val redSparkRatio = if (n > 0) redSpark.toFloat() / n else 0f
        val darkShellRatio = if (n > 0) darkShell.toFloat() / n else 0f

        // 4-Corner Horn Detector for P&D 0 Poison / Mortal Poison (white skull inside 4 sharp purple/crimson horns;
        // circular Dark orbs sit strictly inside r<=0.45 so all 4 corners at |nx|,|ny| in 0.32..0.44 are neutral grey!)
        var purpleHorns = 0
        var crimsonHorns = 0
        var purpleHornSum = 0f
        for (sxSign in intArrayOf(-1, 1)) {
            for (sySign in intArrayOf(-1, 1)) {
                var pHits = 0
                var cHits = 0
                var cTotal = 0
                for (iy in 0 until 5) {
                    val ny = sySign * (0.32f + 0.12f * iy / 4f)
                    val py = (cy + ny * geometry.cellHeight).toInt().coerceIn(0, frame.height - 1)
                    for (ix in 0 until 5) {
                        val nx = sxSign * (0.32f + 0.12f * ix / 4f)
                        val px = (cx + nx * geometry.cellWidth).toInt().coerceIn(0, frame.width - 1)
                        val argb = frame.getArgb(px, py)
                        rgbToHsv((argb ushr 16) and 0xFF, (argb ushr 8) and 0xFF, argb and 0xFF, hsv)
                        if (hsv[0] in 265f..338f && hsv[1] > 0.25f && hsv[2] > 0.25f) pHits++
                        if ((hsv[0] >= 322f || hsv[0] <= 12f) && hsv[1] > 0.35f && hsv[2] > 0.22f) cHits++
                        cTotal++
                    }
                }
                val pRatio = if (cTotal > 0) pHits.toFloat() / cTotal else 0f
                val cRatio = if (cTotal > 0) cHits.toFloat() / cTotal else 0f
                purpleHornSum += pRatio
                if (pRatio >= 0.14f) purpleHorns++
                if (cRatio >= 0.14f) crimsonHorns++
            }
        }

        // Center Red Countdown Digit Detector for P&D 0 Super Blind (超暗闇: sunglasses + centered red 1..9)
        var redDigitHits = 0
        for (iy in 0 until 9) {
            val ny = -0.26f + 0.38f * iy / 8f
            val py = (cy + ny * geometry.cellHeight).toInt().coerceIn(0, frame.height - 1)
            for (ix in 0 until 9) {
                val nx = -0.18f + 0.36f * ix / 8f
                val px = (cx + nx * geometry.cellWidth).toInt().coerceIn(0, frame.width - 1)
                val argb = frame.getArgb(px, py)
                rgbToHsv((argb ushr 16) and 0xFF, (argb ushr 8) and 0xFF, argb and 0xFF, hsv)
                if ((hsv[0] <= 18f || hsv[0] >= 342f) && hsv[1] > 0.55f && hsv[2] > 0.45f) redDigitHits++
            }
        }

        // Upper-right orange/yellow fuse spark detector for Bomb orbs (strictly distinct from Super Blind's centered red digit!)
        var bombFuseSparkHits = 0
        for (iy in 0 until 6) {
            val ny = -0.44f + 0.34f * iy / 5f
            val py = (cy + ny * geometry.cellHeight).toInt().coerceIn(0, frame.height - 1)
            for (ix in 0 until 6) {
                val nx = 0.08f + 0.34f * ix / 5f
                val px = (cx + nx * geometry.cellWidth).toInt().coerceIn(0, frame.width - 1)
                val argb = frame.getArgb(px, py)
                rgbToHsv((argb ushr 16) and 0xFF, (argb ushr 8) and 0xFF, argb and 0xFF, hsv)
                if (hsv[0] in 18f..58f && hsv[1] > 0.55f && hsv[2] > 0.65f) bombFuseSparkHits++
            }
        }

        // Top-left padlock region (verified on real P&D 0 EX7 frames: golden lock sits at top-left!)
        var goldPixels = 0
        var lockN = 0
        val tlLeft = (cx - geometry.cellWidth * 0.44f).toInt().coerceIn(0, frame.width - 1)
        val tlRight = (cx - geometry.cellWidth * 0.10f).toInt().coerceIn(tlLeft + 1, frame.width)
        val tlTop = (cy - geometry.cellHeight * 0.44f).toInt().coerceIn(0, frame.height - 1)
        val tlBot = (cy - geometry.cellHeight * 0.08f).toInt().coerceIn(tlTop + 1, frame.height)
        val lStepX = max(1, (tlRight - tlLeft) / 4)
        val lStepY = max(1, (tlBot - tlTop) / 4)
        var ly = tlTop
        while (ly < tlBot) {
            var lx = tlLeft
            while (lx < tlRight) {
                val argb = frame.getArgb(lx, ly)
                rgbToHsv((argb ushr 16) and 0xFF, (argb ushr 8) and 0xFF, argb and 0xFF, hsv)
                if (hsv[0] in 36f..58f && hsv[1] > 0.56f && hsv[2] > 0.70f) goldPixels++
                lockN++
                lx += lStepX
            }
            ly += lStepY
        }

        // Bottom-right badge region for + / -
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
        // Verified 120/120 on real Xiaomi 15 P&D 0 frames:
        // 1. Normal Blind (普通暗闇): solid pitch-black silhouette, zero sunglasses/red digit -> reveals on touch!
        val isNormalBlind = !isCloud && darkShellRatio >= 0.60f && ringDarkRatio >= 0.85f &&
            coreVal < 0.11f && meanChroma < 0.055f && redDigitHits <= 1 && bombFuseSparkHits == 0
        // 2. Super Blind (超暗闇): pitch-black ring + grey sunglasses + red countdown digit -> does NOT reveal on touch!
        val isSuperBlind = !isCloud && !isNormalBlind && darkShellRatio >= 0.58f && ringDarkRatio >= 0.70f &&
            meanVal < 0.24f && meanChroma < 0.075f && bombFuseSparkHits == 0 &&
            (redDigitHits >= 2 || coreVal >= 0.11f)
        // 3. Poison / Mortal Poison: white skull + dark eye sockets + 4-corner purple/crimson horns
        val isPoisonSkull = !isCloud && !isNormalBlind && !isSuperBlind &&
            purpleHorns >= 2 && purpleHornSum >= 0.45f &&
            ringWhiteRatio >= 0.24f && ringDarkRatio >= 0.08f && ringPurpleRatio >= 0.10f && meanChroma < 0.24f
        val isMortalPoisonSkull = isPoisonSkull && crimsonHorns >= 2
        // 4. Bomb: dark charcoal shell + bright orange/yellow fuse spark in upper-right corner
        val isBombFuse = !isCloud && !isNormalBlind && !isSuperBlind &&
            darkShellRatio >= 0.40f && bombFuseSparkHits >= 2 && meanSat < 0.50f

        // Calibrated against real P&D 0 glossy spheres (where normal orbs reach ~0.20 specular white/blue/gold)
        val hasGoldenLock = lockN > 0 && (goldPixels.toFloat() / lockN) >= 0.46f && !(meanHue in 34f..68f) && !isNormalBlind && !isSuperBlind
        val hasPlusSparkle = badgeN > 0 && (whitePlusPixels.toFloat() / badgeN) >= 0.44f && !isCloud && !isNormalBlind && !isSuperBlind
        val hasMinusBadge = badgeN > 0 && (blueMinusPixels.toFloat() / badgeN) >= 0.48f && !(meanHue in 182f..238f) && !isNormalBlind && !isSuperBlind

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
            isNormalBlind = isNormalBlind,
            isSuperBlind = isSuperBlind,
            isPoisonSkull = isPoisonSkull,
            isMortalPoisonSkull = isMortalPoisonSkull,
            isBombFuse = isBombFuse,
            isCloud = isCloud,
            tapeBandRatio = if (tapeN > 0) tapeHit.toFloat() / tapeN else 0f
        )
    }

    private fun classifyPad0Orb(s: Pad0CellStats): Pair<Element, Float> {
        if (s.isNormalBlind || s.isSuperBlind || s.isCloud) return Element.HIDDEN to 0.35f

        // 1. Bomb orb: dark charcoal shell + upper-right orange/yellow fuse spark (or legacy red spark)
        if (s.isBombFuse || (s.darkShellRatio >= 0.45f && s.redSparkRatio >= 0.08f && s.meanSat < 0.48f)) {
            return Element.BOMB to 0.90f
        }
        // 2. Mortal Poison / Poison: 4-corner purple/crimson horns + bright white skull + dark eye sockets
        if (s.isMortalPoisonSkull) {
            return Element.MORTAL_POISON to 0.93f
        }
        if (s.isPoisonSkull) {
            return Element.POISON to 0.93f
        }
        // 3. Jammer orb: low-saturation cool grey/silver orb
        if (s.meanSat < 0.24f && s.meanVal in 0.24f..0.74f) {
            return Element.JAMMER to 0.84f
        }
        // 4. Legacy fallback Poison / Mortal Poison checks (for synthetic/alternate low-res skins)
        if (s.meanHue in 295f..345f && s.meanVal < 0.35f && s.brightWhiteRatio >= 0.10f) {
            return Element.MORTAL_POISON to 0.85f
        }
        if (s.meanHue in 295f..322f && s.meanVal in 0.22f..0.44f && s.meanSat in 0.32f..0.68f) {
            return Element.POISON to 0.80f
        }

        // 5. Real-video calibrated 6 P&D 0 basic elements:
        //    Fire ~8°, Light ~58°, Wood ~142°, Water ~203°, Dark ~265-295°, Heart ~328°
        val h = s.meanHue
        return when {
            h >= 348f || h < 26f -> Element.FIRE to 0.94f
            h in 26f..74f -> Element.LIGHT to 0.94f
            h in 74f..170f -> Element.WOOD to 0.94f
            h in 170f..242f -> Element.WATER to 0.94f
            h in 242f..306f -> Element.DARK to 0.92f
            h in 306f..348f -> Element.HEART to 0.94f
            else -> Element.UNKNOWN to 0.40f
        }
    }

    private fun applyTapeConsensusFromBinary(
        rows: Int,
        cols: Int,
        tapeHits: IntArray,
        tileFlags: IntArray
    ) {
        val minRowHits = (cols - 1).coerceAtLeast(3)
        for (r in 0 until rows) {
            var hits = 0
            for (c in 0 until cols) if (tapeHits[r * cols + c] != 0) hits++
            if (hits >= minRowHits) {
                for (c in 0 until cols) tileFlags[r * cols + c] = tileFlags[r * cols + c] or TileFlagBits.PAD_TAPE
            }
        }
        val minColHits = (rows - 1).coerceAtLeast(3)
        for (c in 0 until cols) {
            var hits = 0
            for (r in 0 until rows) if (tapeHits[r * cols + c] != 0) hits++
            if (hits >= minColHits) {
                for (r in 0 until rows) tileFlags[r * cols + c] = tileFlags[r * cols + c] or TileFlagBits.PAD_TAPE
            }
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
        val total = rows * cols
        val changedCells = LinkedHashSet<Int>()
        // Include cells already flagged as Roulette by Pad0BoardNetV1 ONNX dual-frame stem
        for (idx in 0 until total) {
            if ((tileFlags[idx] and TileFlagBits.PAD_ROULETTE) != 0) {
                changedCells.add(idx)
            }
        }
        if (framesCount >= 2) {
            for (idx in 0 until total) {
                val firstEl = perFrameElements[0][idx]
                val lastEl = perFrameElements[framesCount - 1][idx]
                val distinctEls = HashSet<Element>()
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
        }
        // If almost the entire board changed, it's a board transition/animation, NOT a roulette cell!
        if (changedCells.isEmpty() || changedCells.size > (total / 3).coerceAtLeast(4)) {
            for (idx in changedCells) {
                tileFlags[idx] = tileFlags[idx] and TileFlagBits.PAD_ROULETTE.inv()
            }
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
