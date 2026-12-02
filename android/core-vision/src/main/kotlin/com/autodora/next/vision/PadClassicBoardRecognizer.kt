package com.autodora.next.vision

import android.graphics.Bitmap
import com.autodora.next.model.*
import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min

/**
 * Dedicated Hybrid ONNX + Computer-Vision Board Recognizer for Classic Puzzle & Dragons
 * (パズル＆ドラゴンズ / 智龙迷城).
 *
 * Strictly isolated from Tower of Saviors (`HybridBoardRecognizer`) and P&D 0 (`Pad0BoardRecognizer`)
 * so artwork priors and ONNX weights never cross-contaminate across games.
 *
 * Capabilities:
 *  - Primary: Dedicated `PadClassicBoardNetV1` ONNX Runtime (`models/pad_classic_board_v1.onnx`, 25-dim)
 *    dynamically supporting `6x5`, `7x6`, and `5x4` portrait Classic P&D boards.
 *  - Native 10-orb + 12-flag decoding: Water..Heart, Jammer, Poison, Mortal Poison, Bomb,
 *    Enhanced (+), Minus (-), Lock, Normal Blind vs Super Blind (turn counter), Thorn (4%),
 *    Nail Orb (1% gravity), Combo Drop / Edamame (+1C), Unmatchable (auto-inferred!), Cloud, Tape, Roulette.
 *  - 6-slot Monster Active Skill readiness glow detector (Leader + 4 Subs + Helper!).
 *  - Multi-frame Roulette phase & cycle period estimator.
 */
class PadClassicBoardRecognizer(
    private val onnxClassifier: PadClassicBoardOnnxClassifier? = null
) : BoardRecognizer {

    @Volatile
    var useAiModel: Boolean = true

    /** Auto-detected Unmatchable attribute bitmask from the most recent recognition frame. */
    @Volatile
    var lastDetectedUnmatchableMask: Int = 0
        private set

    fun hasAiModel(): Boolean = onnxClassifier?.hasModel() == true

    fun modelDisplayStatus(): String = when {
        useAiModel && hasAiModel() -> "PadClassicBoardNet-v1 ONNX + CV"
        hasAiModel() -> "Classic P&D CV (ONNX 已关闭)"
        else -> "Classic P&D Dedicated CV-v1.0"
    }

    fun close() {
        runCatching { onnxClassifier?.close() }
    }

    override val name: String
        get() = if (useAiModel && hasAiModel()) "PadClassicBoardNet-v1 ONNX + CV" else "Classic P&D Dedicated CV-v1.0"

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
        lastDetectedUnmatchableMask = 0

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

        val perFrameElements = Array(frames.size) { Array(total) { Element.UNKNOWN } }
        val perFrameHues = Array(frames.size) { FloatArray(total) }
        val cellTapeYellowRatio = FloatArray(total)

        for (fi in frames.indices) {
            val f = frames[fi]
            for (r in 0 until rows) {
                for (c in 0 until cols) {
                    val idx = r * cols + c
                    val sample = sampleCellStats(f, geometry, r, c)
                    val (el, conf) = classifyClassicOrb(sample)
                    perFrameElements[fi][idx] = el
                    perFrameHues[fi][idx] = sample.meanHue
                    if (fi == frames.lastIndex) {
                        var hazards = HazardBits.NONE
                        var variant = Variant.NORMAL
                        if (sample.isNormalBlind) hazards = hazards or HazardBits.PAD_BLIND
                        if (sample.isSuperBlind) hazards = hazards or HazardBits.PAD_SUPER_BLIND
                        if (sample.hasTopLeftGoldLock) hazards = hazards or HazardBits.PAD_LOCKED
                        if (sample.hasBottomRightMinus) hazards = hazards or HazardBits.PAD_MINUS
                        if (sample.hasBottomRightPlus) variant = Variant.ENCHANTED
                        if (sample.hasThornCross) hazards = hazards or HazardBits.THORN
                        if (sample.isCloud) tileFlags[idx] = tileFlags[idx] or TileFlagBits.PAD_CLOUD
                        cellTapeYellowRatio[idx] = sample.tapeYellowRatio

                        val finalEl = if (sample.isCloud || sample.isNormalBlind || sample.isSuperBlind) Element.HIDDEN else el
                        val finalConf = if (finalEl == Element.HIDDEN) 0.35f else conf
                        cellStates.add(
                            CellState(
                                element = finalEl,
                                variant = variant,
                                hazards = hazards,
                                confidence = finalConf
                            )
                        )
                        confSum += finalConf
                        if (finalConf < 0.62f) lowConf.add(idx)
                    }
                }
            }
        }

        // Primary ONNX full-board dual-frame fusion (strictly isolated PadClassicBoardNetV1)
        val onnxPreds = if (useAiModel && hasAiModel()) {
            val fA = frames.first()
            val fB = frames.last()
            onnxClassifier?.predictDualBoard(fA, fB, geometry)
        } else {
            null
        }

        var activeEngine = "Classic P&D Dedicated CV-v1.0"
        if (onnxPreds != null && onnxPreds.size == total) {
            val th = onnxClassifier!!.thresholds
            val meanIsBoard = onnxPreds.sumOf { it.isBoardProb.toDouble() }.toFloat() / total.coerceAtLeast(1)
            if (meanIsBoard >= th.isBoardMinProb * 0.70f) {
                activeEngine = "PadClassicBoardNet-v1 ONNX + CV"
                confSum = 0f
                lowConf.clear()
                val onnxTapeFlags = IntArray(total)
                lastDetectedUnmatchableMask = PadClassicBoardOnnxClassifier.inferUnmatchableElementsMask(onnxPreds, th)

                for (idx in 0 until total) {
                    val pred = onnxPreds[idx]
                    val cvCell = cellStates[idx]
                    val cvNormalBlind = (cvCell.hazards and HazardBits.PAD_BLIND) != 0
                    val cvSuperBlind = (cvCell.hazards and HazardBits.PAD_SUPER_BLIND) != 0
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
                            hazards = (pred.toHazardBits(th) and
                                (HazardBits.THORN or HazardBits.PAD_MINUS or HazardBits.PAD_SUPER_BLIND).inv()) or
                                HazardBits.PAD_BLIND
                        }
                        cvSuperBlind -> {
                            el = Element.HIDDEN
                            conf = 0.35f
                            variant = Variant.NORMAL
                            hazards = (pred.toHazardBits(th) and
                                (HazardBits.THORN or HazardBits.PAD_MINUS or HazardBits.PAD_BLIND).inv()) or
                                HazardBits.PAD_SUPER_BLIND
                        }
                        cvDefinitePoison -> {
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
                            if (el == Element.HIDDEN || el == Element.UNKNOWN ||
                                (hazards and (HazardBits.PAD_BLIND or HazardBits.PAD_SUPER_BLIND)) != 0
                            ) {
                                hazards = hazards and HazardBits.THORN.inv()
                            }
                        }
                    }

                    val tf = pred.toTileFlags(th)
                    if ((tf and TileFlagBits.PAD_TAPE) != 0) onnxTapeFlags[idx] = 1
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
                applyTapeConsensusFromBinary(rows, cols, onnxTapeFlags, tileFlags)
            } else {
                detectTapeRowsAndCols(rows, cols, cellTapeYellowRatio, tileFlags)
            }
        } else {
            detectTapeRowsAndCols(rows, cols, cellTapeYellowRatio, tileFlags)
        }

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
     * Automatically locates Classic P&D's portrait board frame (dark wooden/checkered board
     * occupying the lower ~44% of screen width/height with 6:5 / 7:6 / 5:4 aspect ratio).
     */
    fun autoDetectBoardBounds(
        frame: VisionFrame,
        cols: Int = 6,
        rows: Int = 5
    ): BoardGeometry? {
        val w = frame.width
        val h = frame.height
        if (w < 200 || h < 300) return null
        val targetAr = rows.toFloat() / cols.toFloat()

        // Classic P&D portrait board sits centered horizontally, bottom between 92% and 99.6% of screen height
        // (phones with 20:9 letterbox keep side margins <= 3%, bottom margin <= 6%).
        fun luma(x: Int, y: Int): Float {
            val px = frame.getArgb(x.coerceIn(0, w - 1), y.coerceIn(0, h - 1))
            return (((px ushr 16) and 0xFF) + ((px ushr 8) and 0xFF) + (px and 0xFF)) / 3f
        }

        val xlS = (w * 0.14f).toInt()
        val xrS = (w * 0.86f).toInt()
        val xStep = max(2, (xrS - xlS) / 44)
        val yMin = (h * 0.45f).toInt()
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

        val botLo = (h * 0.88f).toInt().coerceIn(yMin, h - 2)
        var bottomY = (h * 0.992f).toInt().coerceAtMost(h - 2)
        var bestBot = -1f
        for (y in botLo until h - 1) {
            if (rowGrad[y] > bestBot) {
                bestBot = rowGrad[y]
                bottomY = y
            }
        }
        val leftPx = (w * 0.008f)
        val rightPx = (w * 0.992f)
        val bw = rightPx - leftPx
        val expectedH = bw * targetAr
        val bottomPx = if (bestBot >= 14f) bottomY.toFloat() else (h * 0.992f)
        val expTop = (bottomPx - expectedH).toInt()
        val tLo = (expTop - (expectedH * 0.05f).toInt()).coerceIn(yMin, bottomPx.toInt() - 60)
        val tHi = (expTop + (expectedH * 0.05f).toInt()).coerceIn(tLo + 1, bottomPx.toInt() - 40)
        var topPx = bottomPx - expectedH
        var bestT = -1f
        for (y in tLo until tHi) {
            if (rowGrad[y] > bestT) {
                bestT = rowGrad[y]
                topPx = y + 1f
            }
        }
        if (bestT < 14f) topPx = bottomPx - expectedH

        return BoardGeometry(
            leftPx = leftPx,
            topPx = topPx,
            rightPx = rightPx,
            bottomPx = bottomPx,
            cols = cols,
            rows = rows,
            isWeijianExpanded = false
        )
    }

    /**
     * Detects which of the 6 Classic P&D monster slots (index 0..5: Leader + 4 Subs + Helper)
     * have an active-skill ready glow above the HP bar & board.
     */
    fun detectReadySkillSlots(
        frame: VisionFrame,
        geometry: BoardGeometry
    ): BooleanArray {
        val slotCount = 6
        val ready = BooleanArray(slotCount) { false }
        val barLeft = geometry.leftPx
        val barWidth = (geometry.rightPx - geometry.leftPx).coerceAtLeast(60f)
        val slotW = barWidth / slotCount.toFloat()
        val slotH = (geometry.cellHeight * 1.05f).coerceAtLeast(24f)
        // Classic P&D HP bar sits right above row 0 (~0.28 * cellH); 6 monster cards sit right above HP bar
        val barBottom = (geometry.topPx - geometry.cellHeight * 0.34f).coerceAtLeast(slotH + 4f)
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
                    if (hsv[2] > 0.78f && (hsv[1] > 0.42f || hsv[2] > 0.90f)) glowCount++
                    totalSamples++
                    x += stepX
                }
                y += stepY
            }
            ready[slot] = totalSamples > 0 && (glowCount.toFloat() / totalSamples) >= 0.26f
        }
        return ready
    }

    private data class CellStats(
        val meanHue: Float,
        val meanSat: Float,
        val meanVal: Float,
        val meanChroma: Float,
        val brightWhiteRatio: Float,
        val darkRatio: Float,
        val isNormalBlind: Boolean,
        val isSuperBlind: Boolean,
        val isCloud: Boolean,
        val hasTopLeftGoldLock: Boolean,
        val hasBottomRightPlus: Boolean,
        val hasBottomRightMinus: Boolean,
        val hasThornCross: Boolean,
        val isPoisonSkull: Boolean,
        val isMortalPoisonSkull: Boolean,
        val isBombSpark: Boolean,
        val tapeYellowRatio: Float
    )

    private fun sampleCellStats(
        frame: VisionFrame,
        geometry: BoardGeometry,
        row: Int,
        col: Int
    ): CellStats {
        val x0 = geometry.leftPx + col * geometry.cellWidth
        val y0 = geometry.topPx + row * geometry.cellHeight
        val cw = geometry.cellWidth
        val ch = geometry.cellHeight

        val hsv = FloatArray(3)
        var sinSum = 0.0
        var cosSum = 0.0
        var satSum = 0f
        var valSum = 0f
        var chrSum = 0f
        var brightWhite = 0
        var darkPx = 0
        var coreSamples = 0
        var ringWhite = 0
        var ringDark = 0
        var ringTotal = 0
        var centerDigitBright = 0
        var centerTotal = 0
        var yellowBorder = 0
        var borderSamples = 0

        for (gy in 0..8) {
            val fy = 0.14f + gy * 0.09f
            val py = (y0 + fy * ch).toInt().coerceIn(0, frame.height - 1)
            for (gx in 0..8) {
                val fx = 0.14f + gx * 0.09f
                val pxCoord = (x0 + fx * cw).toInt().coerceIn(0, frame.width - 1)
                val argb = frame.getArgb(pxCoord, py)
                val r = (argb ushr 16) and 0xFF
                val g = (argb ushr 8) and 0xFF
                val b = argb and 0xFF
                rgbToHsv(r, g, b, hsv)
                val h = hsv[0]
                val s = hsv[1]
                val v = hsv[2]
                val chroma = v * s

                val dx = fx - 0.5f
                val dy = fy - 0.5f
                val dist2 = dx * dx + dy * dy
                if (dist2 <= 0.11f) {
                    val weight = (0.08f + chroma).toDouble()
                    val rad = Math.toRadians(h.toDouble())
                    sinSum += kotlin.math.sin(rad) * weight
                    cosSum += kotlin.math.cos(rad) * weight
                    satSum += s
                    valSum += v
                    chrSum += chroma
                    if (v > 0.84f && chroma < 0.14f) brightWhite++
                    if (v < 0.28f) darkPx++
                    coreSamples++
                }
                if (dist2 in 0.015f..0.095f) {
                    if (v > 0.72f && chroma < 0.24f) ringWhite++
                    if (v < 0.28f) ringDark++
                    ringTotal++
                }
                if (dist2 <= 0.045f) {
                    if (v > 0.56f) centerDigitBright++
                    centerTotal++
                }
                if (gy == 0 || gy == 8 || gx == 0 || gx == 8) {
                    if (h in 38f..66f && s > 0.55f && v > 0.62f) yellowBorder++
                    borderSamples++
                }
            }
        }

        val meanSat = if (coreSamples > 0) satSum / coreSamples else 0f
        val meanVal = if (coreSamples > 0) valSum / coreSamples else 0f
        val meanChroma = if (coreSamples > 0) chrSum / coreSamples else 0f
        val meanHue = ((Math.toDegrees(kotlin.math.atan2(sinSum, cosSum)).toFloat()) + 360f) % 360f
        val bwRatio = if (coreSamples > 0) brightWhite.toFloat() / coreSamples else 0f
        val dkRatio = if (coreSamples > 0) darkPx.toFloat() / coreSamples else 0f
        val rwRatio = if (ringTotal > 0) ringWhite.toFloat() / ringTotal else 0f
        val rdRatio = if (ringTotal > 0) ringDark.toFloat() / ringTotal else 0f
        val cDigitRatio = if (centerTotal > 0) centerDigitBright.toFloat() / centerTotal else 0f

        val isCloud = bwRatio >= 0.72f && meanVal > 0.82f && meanChroma < 0.14f
        val isDarkCell = !isCloud && meanVal < 0.24f && meanChroma < 0.12f
        val isSuperBlind = isDarkCell && cDigitRatio >= 0.10f
        val isNormalBlind = isDarkCell && !isSuperBlind

        // 4-corner purple horn check for Classic P&D Poison / Mortal Poison skull
        var purpleHorns = 0
        val cornerPts = arrayOf(0.12f to 0.12f, 0.88f to 0.12f, 0.12f to 0.88f, 0.88f to 0.88f)
        for ((fx, fy) in cornerPts) {
            val argb = frame.getArgb(
                (x0 + fx * cw).toInt().coerceIn(0, frame.width - 1),
                (y0 + fy * ch).toInt().coerceIn(0, frame.height - 1)
            )
            rgbToHsv((argb ushr 16) and 0xFF, (argb ushr 8) and 0xFF, argb and 0xFF, hsv)
            if ((hsv[0] >= 260f || hsv[0] <= 20f) && hsv[2] * hsv[1] >= 0.14f && hsv[2] >= 0.24f) {
                purpleHorns++
            }
        }
        val isAnyPoison = !isCloud && !isDarkCell && purpleHorns >= 3 && rwRatio >= 0.14f && rdRatio >= 0.14f
        val isMortalPoison = isAnyPoison && (meanVal < 0.44f || meanHue >= 312f || meanHue < 18f)
        val isPoison = isAnyPoison && !isMortalPoison

        // Top-Right Bomb spark verifier
        var sparkPx = 0
        var trTotal = 0
        for (sy in 0..3) {
            for (sx in 0..3) {
                val argb = frame.getArgb(
                    (x0 + (0.64f + sx * 0.09f) * cw).toInt().coerceIn(0, frame.width - 1),
                    (y0 + (0.06f + sy * 0.08f) * ch).toInt().coerceIn(0, frame.height - 1)
                )
                rgbToHsv((argb ushr 16) and 0xFF, (argb ushr 8) and 0xFF, argb and 0xFF, hsv)
                if ((hsv[0] < 55f || hsv[0] > 340f) && hsv[2] > 0.72f && hsv[2] * hsv[1] > 0.35f) sparkPx++
                trTotal++
            }
        }
        val isBombSpark = !isCloud && !isDarkCell && meanChroma < 0.16f && meanVal < 0.56f &&
            trTotal > 0 && sparkPx.toFloat() / trTotal >= 0.20f

        // Top-Left Golden Padlock
        var goldTl = 0
        var tlTotal = 0
        for (sy in 0..3) {
            for (sx in 0..3) {
                val argb = frame.getArgb(
                    (x0 + (0.08f + sx * 0.08f) * cw).toInt().coerceIn(0, frame.width - 1),
                    (y0 + (0.06f + sy * 0.08f) * ch).toInt().coerceIn(0, frame.height - 1)
                )
                rgbToHsv((argb ushr 16) and 0xFF, (argb ushr 8) and 0xFF, argb and 0xFF, hsv)
                if (hsv[0] in 34f..58f && hsv[1] > 0.55f && hsv[2] > 0.68f) goldTl++
                tlTotal++
            }
        }
        val hasLock = !isCloud && !isDarkCell && tlTotal > 0 && goldTl.toFloat() / tlTotal >= 0.45f &&
            !(meanHue in 26f..72f)

        // Bottom-Right Enhanced (+) / Weakened (-)
        var brBright = 0
        var brBlue = 0
        var brTotal = 0
        for (sy in 0..3) {
            for (sx in 0..3) {
                val argb = frame.getArgb(
                    (x0 + (0.64f + sx * 0.09f) * cw).toInt().coerceIn(0, frame.width - 1),
                    (y0 + (0.64f + sy * 0.09f) * ch).toInt().coerceIn(0, frame.height - 1)
                )
                rgbToHsv((argb ushr 16) and 0xFF, (argb ushr 8) and 0xFF, argb and 0xFF, hsv)
                if (hsv[2] > 0.92f && hsv[1] < 0.24f) brBright++
                if (hsv[0] in 195f..238f && hsv[1] > 0.55f && hsv[2] > 0.55f) brBlue++
                brTotal++
            }
        }
        val hasPlus = !isCloud && !isDarkCell && brTotal > 0 && brBright.toFloat() / brTotal >= 0.40f
        val hasMinus = !isCloud && !isDarkCell && brTotal > 0 && brBlue.toFloat() / brTotal >= 0.40f &&
            !(meanHue in 168f..245f)

        // Interior Diagonal X-Strap Thorn (only on colorful basic orbs)
        var d1Dark = 0
        var d2Dark = 0
        val diagN = 7
        for (k in 0 until diagN) {
            val f = 0.26f + k * (0.48f / (diagN - 1))
            val p1 = frame.getArgb((x0 + f * cw).toInt().coerceIn(0, frame.width - 1), (y0 + f * ch).toInt().coerceIn(0, frame.height - 1))
            rgbToHsv((p1 ushr 16) and 0xFF, (p1 ushr 8) and 0xFF, p1 and 0xFF, hsv)
            if (hsv[1] < 0.28f && hsv[2] < 0.42f) d1Dark++
            val p2 = frame.getArgb((x0 + (1f - f) * cw).toInt().coerceIn(0, frame.width - 1), (y0 + f * ch).toInt().coerceIn(0, frame.height - 1))
            rgbToHsv((p2 ushr 16) and 0xFF, (p2 ushr 8) and 0xFF, p2 and 0xFF, hsv)
            if (hsv[1] < 0.28f && hsv[2] < 0.42f) d2Dark++
        }
        val hasThorn = !isCloud && !isDarkCell && meanChroma >= 0.16f && d1Dark >= 4 && d2Dark >= 4

        return CellStats(
            meanHue = meanHue,
            meanSat = meanSat,
            meanVal = meanVal,
            meanChroma = meanChroma,
            brightWhiteRatio = bwRatio,
            darkRatio = dkRatio,
            isNormalBlind = isNormalBlind,
            isSuperBlind = isSuperBlind,
            isCloud = isCloud,
            hasTopLeftGoldLock = hasLock,
            hasBottomRightPlus = hasPlus,
            hasBottomRightMinus = hasMinus,
            hasThornCross = hasThorn,
            isPoisonSkull = isPoison,
            isMortalPoisonSkull = isMortalPoison,
            isBombSpark = isBombSpark,
            tapeYellowRatio = if (borderSamples > 0) yellowBorder.toFloat() / borderSamples else 0f
        )
    }

    private fun classifyClassicOrb(s: CellStats): Pair<Element, Float> {
        if (s.isCloud || s.isNormalBlind || s.isSuperBlind) return Element.HIDDEN to 0.35f
        if (s.isMortalPoisonSkull) return Element.MORTAL_POISON to 0.90f
        if (s.isPoisonSkull) return Element.POISON to 0.90f
        if (s.isBombSpark) return Element.BOMB to 0.88f
        if (s.meanChroma < 0.13f && s.meanVal in 0.24f..0.72f) return Element.JAMMER to 0.78f

        val h = s.meanHue
        return when {
            h >= 344f || h < 25f -> Element.FIRE to 0.88f
            h in 25f..72f -> Element.LIGHT to 0.88f
            h in 72f..168f -> Element.WOOD to 0.88f
            h in 168f..245f -> Element.WATER to 0.88f
            h in 245f..304f -> Element.DARK to 0.86f
            else -> Element.HEART to 0.86f
        }
    }

    private fun detectTapeRowsAndCols(rows: Int, cols: Int, ratios: FloatArray, tileFlags: IntArray) {
        for (r in 0 until rows) {
            var hits = 0
            for (c in 0 until cols) if (ratios[r * cols + c] >= 0.22f) hits++
            if (hits >= cols - 1) {
                for (c in 0 until cols) tileFlags[r * cols + c] = tileFlags[r * cols + c] or TileFlagBits.PAD_TAPE
            }
        }
        for (c in 0 until cols) {
            var hits = 0
            for (r in 0 until rows) if (ratios[r * cols + c] >= 0.22f) hits++
            if (hits >= rows - 1) {
                for (r in 0 until rows) tileFlags[r * cols + c] = tileFlags[r * cols + c] or TileFlagBits.PAD_TAPE
            }
        }
    }

    private fun applyTapeConsensusFromBinary(rows: Int, cols: Int, bin: IntArray, tileFlags: IntArray) {
        for (r in 0 until rows) {
            var hits = 0
            for (c in 0 until cols) hits += bin[r * cols + c]
            if (hits >= cols - 1) {
                for (c in 0 until cols) tileFlags[r * cols + c] = tileFlags[r * cols + c] or TileFlagBits.PAD_TAPE
            }
        }
        for (c in 0 until cols) {
            var hits = 0
            for (r in 0 until rows) hits += bin[r * cols + c]
            if (hits >= rows - 1) {
                for (r in 0 until rows) tileFlags[r * cols + c] = tileFlags[r * cols + c] or TileFlagBits.PAD_TAPE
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
        val out = ArrayList<RouletteCellSpec>()
        val total = rows * cols
        val lastIdx = framesCount - 1
        val lastTs = timestampsMs.lastOrNull() ?: System.currentTimeMillis()
        val stdCycle = listOf(Element.FIRE, Element.WATER, Element.WOOD, Element.LIGHT, Element.DARK, Element.HEART)

        for (idx in 0 until total) {
            val r = idx / cols
            val c = idx % cols
            val onnxRoulette = (tileFlags[idx] and TileFlagBits.PAD_ROULETTE) != 0
            var transitions = 0
            var periodSum = 0L
            if (framesCount >= 2) {
                for (fi in 1 until framesCount) {
                    val prev = perFrameElements[fi - 1][idx]
                    val curr = perFrameElements[fi][idx]
                    val dh = abs(perFrameHues[fi][idx] - perFrameHues[fi - 1][idx]).let { min(it, 360f - it) }
                    if (prev.isBasicElement && curr.isBasicElement && prev != curr && dh >= 28f) {
                        transitions++
                        if (fi < timestampsMs.size) {
                            periodSum += (timestampsMs[fi] - timestampsMs[fi - 1]).coerceIn(300L, 2500L)
                        }
                    }
                }
            }
            if (onnxRoulette || transitions >= 1) {
                tileFlags[idx] = tileFlags[idx] or TileFlagBits.PAD_ROULETTE
                val estPeriod = if (transitions > 0 && periodSum > 0L) (periodSum / transitions).coerceIn(500L, 2000L) else 1000L
                val liveEl = perFrameElements[lastIdx][idx]
                val curIdx = stdCycle.indexOf(liveEl).coerceAtLeast(0)
                out.add(
                    RouletteCellSpec(
                        row = r,
                        col = c,
                        periodMs = estPeriod,
                        phaseTimestampMs = lastTs,
                        cycleElements = stdCycle,
                        currentIndex = curIdx
                    )
                )
            }
        }
        return out
    }

    private fun rgbToHsv(r: Int, g: Int, b: Int, out: FloatArray) {
        val rf = r / 255f
        val gf = g / 255f
        val bf = b / 255f
        val mx = max(rf, max(gf, bf))
        val mn = min(rf, min(gf, bf))
        val d = mx - mn
        var h = 0f
        if (d > 1e-5f) {
            h = when (mx) {
                rf -> 60f * (((gf - bf) / d) % 6f)
                gf -> 60f * (((bf - rf) / d) + 2f)
                else -> 60f * (((rf - gf) / d) + 4f)
            }
            if (h < 0f) h += 360f
        }
        out[0] = h
        out[1] = if (mx > 1e-5f) d / mx else 0f
        out[2] = mx
    }
}
