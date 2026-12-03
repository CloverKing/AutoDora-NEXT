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

    /** Auto-detect Classic P&D Fixed Starting Position (`操作開始位置固定`) and de-dim the other 29 cells. */
    @Volatile
    var autoDetectFixedStart: Boolean = true

    /** Auto-detected Unmatchable attribute bitmask from the most recent recognition frame. */
    @Volatile
    var lastDetectedUnmatchableMask: Int = 0
        private set

    /** Auto-detected Fixed Starting Position cell index (`-1` if not active). */
    @Volatile
    var lastDetectedFixedStartIdx: Int = -1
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
        lastDetectedFixedStartIdx = -1

        if (frames.isEmpty()) {
            val emptyBoard = BoardState(
                cols = cols,
                rows = rows,
                cells = List(total) { CellState(Element.UNKNOWN) }
            )
            return RecognitionResult(emptyBoard, 0f, (0 until total).toList(), 0, name, 0.0)
        }

        // Detect Classic P&D Fixed Starting Position (`操作開始位置固定`): 1 brightly lit orb with white pointing hand
        // while the other N-1 cells sit under a ~60-70% dark dim veil. Restore brightness via a highlight-preserving
        // soft-knee curve BEFORE running CV & ONNX so dimmed orbs never trigger false Blind/Jammer!
        val fixedStartInfo = if (autoDetectFixedStart) {
            detectFixedStartAndDimGain(frames.last(), geometry)
        } else {
            null
        }
        val effectiveFrames = if (fixedStartInfo != null) {
            lastDetectedFixedStartIdx = fixedStartInfo.first
            frames.map { f ->
                SoftKneeDedimVisionFrame(
                    base = f,
                    geometry = geometry,
                    exemptCellIdx = fixedStartInfo.first,
                    gain = fixedStartInfo.second
                )
            }
        } else {
            frames
        }

        val cellStates = ArrayList<CellState>(total)
        val tileFlags = IntArray(total) { TileFlagBits.NONE }
        if (fixedStartInfo != null && fixedStartInfo.first in 0 until total) {
            tileFlags[fixedStartInfo.first] = tileFlags[fixedStartInfo.first] or TileFlagBits.START_ALLOWED
        }
        val lowConf = ArrayList<Int>()
        var confSum = 0f

        val perFrameElements = Array(effectiveFrames.size) { Array(total) { Element.UNKNOWN } }
        val perFrameHues = Array(effectiveFrames.size) { FloatArray(total) }
        val cellTapeYellowRatio = FloatArray(total)
        val cvRouletteHits = BooleanArray(total)

        for (fi in effectiveFrames.indices) {
            val f = effectiveFrames[fi]
            for (r in 0 until rows) {
                for (c in 0 until cols) {
                    val idx = r * cols + c
                    val sample = sampleCellStats(f, geometry, r, c)
                    val (el, conf) = classifyClassicOrb(sample)
                    perFrameElements[fi][idx] = el
                    perFrameHues[fi][idx] = sample.meanHue
                    if (sample.hasRouletteCornerRing) cvRouletteHits[idx] = true
                    if (fi == effectiveFrames.lastIndex) {
                        var hazards = HazardBits.NONE
                        var variant = Variant.NORMAL
                        if (sample.isNormalBlind) hazards = hazards or HazardBits.PAD_BLIND
                        if (sample.isSuperBlind) hazards = hazards or HazardBits.PAD_SUPER_BLIND
                        if (sample.hasTopLeftGoldLock) hazards = hazards or HazardBits.PAD_LOCKED
                        if (sample.hasBottomRightMinus) hazards = hazards or HazardBits.PAD_MINUS
                        if (sample.hasTopRightEdamame) variant = Variant.COMBO_DROP
                        else if (sample.hasBottomRightPlus) variant = Variant.ENCHANTED
                        if (sample.hasThornCross) hazards = hazards or HazardBits.THORN
                        if (sample.isCloud) tileFlags[idx] = tileFlags[idx] or TileFlagBits.PAD_CLOUD
                        if (cvRouletteHits[idx]) tileFlags[idx] = tileFlags[idx] or TileFlagBits.PAD_ROULETTE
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
            val fA = effectiveFrames.first()
            val fB = effectiveFrames.last()
            onnxClassifier?.predictDualBoard(fA, fB, geometry)
        } else {
            null
        }

        var activeEngine = "Classic P&D Dedicated CV-v1.1"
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
                    val cvDefiniteSlateJammer = cvCell.element == Element.JAMMER && cvCell.confidence >= 0.88f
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
                            hazards = (pred.toHazardBits(th) or (cvCell.hazards and HazardBits.PAD_LOCKED)) and
                                (HazardBits.PAD_BLIND or HazardBits.PAD_SUPER_BLIND).inv()
                        }
                        cvDefiniteSlateJammer && (pred.element == Element.WATER || pred.element == Element.JAMMER ||
                            pred.element == Element.DARK || pred.element == Element.UNKNOWN) -> {
                            el = Element.JAMMER
                            conf = cvCell.confidence
                            variant = Variant.NORMAL
                            hazards = (pred.toHazardBits(th) or (cvCell.hazards and HazardBits.PAD_LOCKED)) and
                                (HazardBits.PAD_BLIND or HazardBits.PAD_SUPER_BLIND).inv()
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
                            val onnxVar = pred.toVariant(th)
                            variant = when {
                                onnxVar != Variant.NORMAL -> onnxVar
                                cvCell.variant == Variant.COMBO_DROP -> Variant.COMBO_DROP
                                else -> Variant.NORMAL
                            }
                            hazards = pred.toHazardBits(th) or (cvCell.hazards and HazardBits.PAD_LOCKED)
                            if (el == Element.HIDDEN || el == Element.UNKNOWN ||
                                (hazards and (HazardBits.PAD_BLIND or HazardBits.PAD_SUPER_BLIND)) != 0
                            ) {
                                hazards = hazards and HazardBits.THORN.inv()
                            }
                        }
                    }

                    val tf = pred.toTileFlags(th)
                    if ((tf and TileFlagBits.PAD_TAPE) != 0) onnxTapeFlags[idx] = 1
                    val keepStartAndRoulette = (tileFlags[idx] and TileFlagBits.START_ALLOWED) or
                        (if (cvRouletteHits[idx]) TileFlagBits.PAD_ROULETTE else 0)
                    tileFlags[idx] = (tf and TileFlagBits.PAD_TAPE.inv()) or keepStartAndRoulette
                    cellStates[idx] = CellState(
                        element = el,
                        variant = variant,
                        hazards = hazards,
                        confidence = conf
                    )
                    perFrameElements[effectiveFrames.lastIndex][idx] = el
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
            framesCount = effectiveFrames.size,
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
        if (w < 200 || h < 300 || cols < 3 || rows < 3) return null
        val targetAr = rows.toFloat() / cols.toFloat()

        fun rgbStats(x: Int, y: Int, out: FloatArray) {
            val px = frame.getArgb(x.coerceIn(0, w - 1), y.coerceIn(0, h - 1))
            val r = ((px ushr 16) and 0xFF) / 255f
            val g = ((px ushr 8) and 0xFF) / 255f
            val b = (px and 0xFF) / 255f
            val mx = max(r, max(g, b))
            val mn = min(r, min(g, b))
            out[0] = (r + g + b) / 3f // luma
            out[1] = mx                // val
            out[2] = mx - mn           // chroma
        }

        // 1. Detect symmetric left/right dark outer margins across the portrait board band (62%..90% height)
        val yBandLo = (h * 0.62f).toInt()
        val yBandHi = (h * 0.90f).toInt()
        val yBandStep = max(2, (yBandHi - yBandLo) / 48)
        val scanMaxX = (w * 0.06f).toInt().coerceAtLeast(8)
        val tmp = FloatArray(3)
        fun colMeanLuma(x: Int): Float {
            var sum = 0f
            var cnt = 0
            var y = yBandLo
            while (y < yBandHi) {
                rgbStats(x, y, tmp)
                sum += tmp[0]
                cnt++
                y += yBandStep
            }
            return if (cnt > 0) sum / cnt else 0f
        }
        val borderFloor = min(colMeanLuma(0), colMeanLuma(w - 1))
        var leftPxInt = 0
        var rightPxInt = w
        if (borderFloor < 0.065f) {
            val colThresh = max(0.065f, borderFloor + 0.032f)
            leftPxInt = (w * 0.008f).toInt()
            for (x in 0 until scanMaxX) {
                if (colMeanLuma(x) >= colThresh) {
                    leftPxInt = x
                    break
                }
            }
            rightPxInt = (w * 0.992f).toInt()
            for (x in (w - 1) downTo (w - scanMaxX).coerceAtLeast(1)) {
                if (colMeanLuma(x) >= colThresh) {
                    rightPxInt = x + 1
                    break
                }
            }
            val symMargin = min(leftPxInt, w - rightPxInt)
            if (symMargin <= (w * 0.03f).toInt()) {
                val clampedM = max((w * 0.004f).toInt(), symMargin)
                leftPxInt = clampedM
                rightPxInt = w - clampedM
            }
        }
        val leftPx = leftPxInt.toFloat()
        val rightPx = rightPxInt.toFloat()
        val bw = (rightPx - leftPx).coerceAtLeast(60f)
        val expectedH = bw * targetAr
        val cw = bw / cols.toFloat()
        val ch = expectedH / rows.toFloat()

        // 2. Precompute row luminance across board center (for top HP-bar black separator & bottom border check)
        val xMidLo = (leftPx + bw * 0.08f).toInt().coerceIn(0, w - 1)
        val xMidHi = (rightPx - bw * 0.08f).toInt().coerceIn(xMidLo + 1, w)
        val xMidStep = max(2, (xMidHi - xMidLo) / 40)
        val rowLuma = FloatArray(h)
        val yScanLo = (h * 0.46f).toInt().coerceIn(0, h - 1)
        for (y in yScanLo until h) {
            var sum = 0f
            var cnt = 0
            var x = xMidLo
            while (x < xMidHi) {
                rgbStats(x, y, tmp)
                sum += tmp[0]
                cnt++
                x += xMidStep
            }
            rowLuma[y] = if (cnt > 0) sum / cnt else 0f
        }

        // 3. 2D orb-center vs cell-seam correlation + HP black separator valley snapper (±0.5px accuracy!)
        //    Immune to bright Row-4 orb bottom-edge gradients that previously shifted bounds -12px upward!
        val cxSamples = IntArray(cols * 3)
        val sxSamples = IntArray(cols * 2)
        for (c in 0 until cols) {
            cxSamples[c * 3] = (leftPx + (c + 0.38f) * cw).toInt().coerceIn(0, w - 1)
            cxSamples[c * 3 + 1] = (leftPx + (c + 0.50f) * cw).toInt().coerceIn(0, w - 1)
            cxSamples[c * 3 + 2] = (leftPx + (c + 0.62f) * cw).toInt().coerceIn(0, w - 1)
            sxSamples[c * 2] = (leftPx + (c + 0.04f) * cw).toInt().coerceIn(0, w - 1)
            sxSamples[c * 2 + 1] = (leftPx + (c + 0.96f) * cw).toInt().coerceIn(0, w - 1)
        }
        val cySamples = IntArray(rows * 3)
        val sySamples = IntArray(rows * 2)

        fun scoreTopCandidate(topY: Int): Float {
            val botY = (topY + expectedH).toInt()
            if (topY < (h * 0.48f).toInt() || botY >= h) return -1e6f
            for (r in 0 until rows) {
                cySamples[r * 3] = (topY + (r + 0.38f) * ch).toInt().coerceIn(0, h - 1)
                cySamples[r * 3 + 1] = (topY + (r + 0.50f) * ch).toInt().coerceIn(0, h - 1)
                cySamples[r * 3 + 2] = (topY + (r + 0.62f) * ch).toInt().coerceIn(0, h - 1)
                sySamples[r * 2] = (topY + (r + 0.03f) * ch).toInt().coerceIn(0, h - 1)
                sySamples[r * 2 + 1] = (topY + (r + 0.97f) * ch).toInt().coerceIn(0, h - 1)
            }
            var coreV = 0f
            var coreC = 0f
            for (y in cySamples) {
                for (x in cxSamples) {
                    rgbStats(x, y, tmp)
                    coreV += tmp[1]
                    coreC += tmp[2]
                }
            }
            val coreN = (cySamples.size * cxSamples.size).toFloat()
            coreV /= coreN
            coreC /= coreN

            var seamV = 0f
            var seamC = 0f
            for (y in sySamples) {
                for (x in sxSamples) {
                    rgbStats(x, y, tmp)
                    seamV += tmp[1]
                    seamC += tmp[2]
                }
            }
            val seamN = (sySamples.size * sxSamples.size).toFloat()
            seamV /= seamN
            seamC /= seamN

            var hSeamV = 0f
            for (y in sySamples) {
                for (x in cxSamples) {
                    rgbStats(x, y, tmp)
                    hSeamV += tmp[1]
                }
            }
            hSeamV /= (sySamples.size * cxSamples.size).toFloat()

            // Black separator line immediately above Row 0 (below HP bar)
            val sepY = (topY - 1).coerceIn(yScanLo, h - 1)
            val sepV = rowLuma[sepY]
            var aboveSum = 0f
            var aboveCnt = 0
            val aboveLo = (topY - (ch * 0.18f).toInt()).coerceAtLeast(yScanLo)
            val aboveHi = (topY - 3).coerceAtLeast(aboveLo + 1)
            for (y in aboveLo until aboveHi) {
                aboveSum += rowLuma[y]
                aboveCnt++
            }
            val aboveV = if (aboveCnt > 0) aboveSum / aboveCnt else 0f
            var belowSum = 0f
            var belowCnt = 0
            val belowLo = (topY + 3).coerceAtMost(h - 1)
            val belowHi = (topY + (ch * 0.14f).toInt()).coerceIn(belowLo + 1, h)
            for (y in belowLo until belowHi) {
                belowSum += rowLuma[y]
                belowCnt++
            }
            val belowV = if (belowCnt > 0) belowSum / belowCnt else 0f
            val sepBonus = if (sepV < 0.14f && belowV > sepV + 0.05f && aboveV > sepV + 0.05f) {
                0.30f * (1f - sepV / 0.14f)
            } else 0f

            // Dark letterbox border below Row 4
            var botBelowSum = 0f
            var botBelowCnt = 0
            if (botY + 2 < h) {
                for (y in (botY + 1) until min(h, botY + 8)) {
                    botBelowSum += rowLuma[y]
                    botBelowCnt++
                }
            }
            val botBelow = if (botBelowCnt > 0) botBelowSum / botBelowCnt else 0f
            var botInsideSum = 0f
            var botInsideCnt = 0
            for (y in max(yScanLo, botY - 14) until max(yScanLo + 1, botY - 2)) {
                botInsideSum += rowLuma[y]
                botInsideCnt++
            }
            val botInside = if (botInsideCnt > 0) botInsideSum / botInsideCnt else 0f
            val botBonus = if (botBelow < 0.16f && botInside > botBelow + 0.04f) 0.18f else 0f

            return (coreV - seamV) + (coreC - seamC) * 1.4f + (coreV - hSeamV) * 0.9f + sepBonus + botBonus
        }

        val tMin = (h * 0.52f).toInt()
        val tMax = (h - expectedH - 1f).toInt().coerceAtLeast(tMin)
        var bestT = tMin
        var bestScore = -1e6f
        val coarseStep = max(2, (h / 400).coerceAtLeast(3))
        var t = tMin
        while (t <= tMax) {
            val sc = scoreTopCandidate(t)
            if (sc > bestScore) {
                bestScore = sc
                bestT = t
            }
            t += coarseStep
        }
        var refinedT = bestT
        for (ft in max(tMin, bestT - coarseStep - 1)..min(tMax, bestT + coarseStep + 1)) {
            val sc = scoreTopCandidate(ft)
            if (sc > bestScore) {
                bestScore = sc
                refinedT = ft
            }
        }
        // Reject full-black blind / heavily dimmed / non-battle screens so caller cleanly falls back to calibrated bounds
        if (bestScore < 0.45f) return null

        val topPx = refinedT.toFloat()
        val bottomPx = (topPx + expectedH).coerceAtMost(h.toFloat())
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
        val hasTopRightEdamame: Boolean,
        val hasRouletteCornerRing: Boolean,
        val hasBottomRightPlus: Boolean,
        val hasBottomRightMinus: Boolean,
        val hasThornCross: Boolean,
        val isSlateJammer: Boolean,
        val isPoisonSkull: Boolean,
        val isMortalPoisonSkull: Boolean,
        val isBombSpark: Boolean,
        val tapeYellowRatio: Float
    )

    /**
     * Zero-copy luminance-preserving soft-knee brightness restorer for Classic P&D Fixed Starting Position
     * (`操作開始位置固定`) dimmed boards. Restores all dimmed cells while leaving the exempt bright start cell
     * untouched and preserving bright overlays (Edamame pod, Roulette frame, '+' sparkle) without white clipping!
     */
    private class SoftKneeDedimVisionFrame(
        private val base: VisionFrame,
        private val geometry: BoardGeometry,
        private val exemptCellIdx: Int,
        private val gain: Float
    ) : VisionFrame {
        override val width: Int = base.width
        override val height: Int = base.height
        private val exemptRow: Int = exemptCellIdx / geometry.cols
        private val exemptCol: Int = exemptCellIdx % geometry.cols
        private val knee: Float = 0.34f
        private val kneeOut: Float = (knee * gain).coerceAtMost(0.92f)

        override fun getArgb(x: Int, y: Int): Int {
            val argb = base.getArgb(x, y)
            if (x < geometry.leftPx || x >= geometry.rightPx || y < geometry.topPx || y >= geometry.bottomPx) {
                return argb
            }
            val c = ((x - geometry.leftPx) / geometry.cellWidth).toInt().coerceIn(0, geometry.cols - 1)
            val r = ((y - geometry.topPx) / geometry.cellHeight).toInt().coerceIn(0, geometry.rows - 1)
            if (r == exemptRow && c == exemptCol) return argb

            val cr = ((argb ushr 16) and 0xFF) / 255f
            val cg = ((argb ushr 8) and 0xFF) / 255f
            val cb = (argb and 0xFF) / 255f
            val v = max(cr, max(cg, cb))
            if (v <= 1e-4f) return argb
            val vNew = if (v <= knee) {
                v * gain
            } else {
                kneeOut + (v - knee) * ((1f - kneeOut) / (1f - knee))
            }
            val scale = vNew / v
            val nr = (cr * scale * 255f).toInt().coerceIn(0, 255)
            val ng = (cg * scale * 255f).toInt().coerceIn(0, 255)
            val nb = (cb * scale * 255f).toInt().coerceIn(0, 255)
            return (argb and 0xFF000000.toInt()) or (nr shl 16) or (ng shl 8) or nb
        }
    }

    /**
     * Detects Classic P&D Fixed Starting Position (`操作開始位置固定`):
     * exactly 1 orb is brightly lit (with glowing white halo + white pointing hand at bottom-center)
     * while the remaining `N - 1` orbs are dimmed under a ~60-70% dark veil (`medianV in 0.12..0.44`).
     * Returns `(fixedStartCellIdx, recommendedSoftKneeGain)` or `null` on normal boards.
     */
    internal fun detectFixedStartAndDimGain(
        frame: VisionFrame,
        geometry: BoardGeometry
    ): Pair<Int, Float>? {
        val cols = geometry.cols
        val rows = geometry.rows
        val total = cols * rows
        if (total < 4) return null

        val cellVals = FloatArray(total)
        val cellHandWhite = FloatArray(total)
        val hsv = FloatArray(3)
        for (r in 0 until rows) {
            for (c in 0 until cols) {
                val idx = r * cols + c
                val x0 = geometry.leftPx + c * geometry.cellWidth
                val y0 = geometry.topPx + r * geometry.cellHeight
                val cw = geometry.cellWidth
                val ch = geometry.cellHeight
                var vSum = 0f
                var vCnt = 0
                for (gy in 0..4) {
                    val py = (y0 + (0.22f + gy * 0.14f) * ch).toInt().coerceIn(0, frame.height - 1)
                    for (gx in 0..4) {
                        val px = (x0 + (0.22f + gx * 0.14f) * cw).toInt().coerceIn(0, frame.width - 1)
                        val argb = frame.getArgb(px, py)
                        rgbToHsv((argb ushr 16) and 0xFF, (argb ushr 8) and 0xFF, argb and 0xFF, hsv)
                        vSum += hsv[2]
                        vCnt++
                    }
                }
                cellVals[idx] = if (vCnt > 0) vSum / vCnt else 0f

                var hw = 0
                var hTot = 0
                for (hy in 0..3) {
                    val py = (y0 + (0.60f + hy * 0.10f) * ch).toInt().coerceIn(0, frame.height - 1)
                    for (hx in 0..4) {
                        val px = (x0 + (0.26f + hx * 0.12f) * cw).toInt().coerceIn(0, frame.width - 1)
                        val argb = frame.getArgb(px, py)
                        rgbToHsv((argb ushr 16) and 0xFF, (argb ushr 8) and 0xFF, argb and 0xFF, hsv)
                        if (hsv[1] < 0.18f && hsv[2] > 0.78f) hw++
                        hTot++
                    }
                }
                cellHandWhite[idx] = if (hTot > 0) hw.toFloat() / hTot else 0f
            }
        }

        var bestIdx = -1
        var bestVal = -1f
        var secondVal = -1f
        for (i in 0 until total) {
            val v = cellVals[i]
            if (v > bestVal) {
                secondVal = bestVal
                bestVal = v
                bestIdx = i
            } else if (v > secondVal) {
                secondVal = v
            }
        }
        if (bestIdx < 0) return null

        val sorted = cellVals.copyOf().also { it.sort() }
        val medianVal = sorted[total / 2]

        // Strong, zero-false-positive gate: 1 bright outlier (>=0.56) + uniform dimmed field (median 0.12..0.44)
        // + white hand silhouette at bottom of bright cell (handWhite >= 0.14) OR extreme brightness gap (>=0.32).
        val brightGap = bestVal - medianVal
        val isFixedStart = bestVal >= 0.56f &&
            secondVal <= 0.46f &&
            medianVal in 0.12f..0.44f &&
            brightGap >= 0.26f &&
            (cellHandWhite[bestIdx] >= 0.14f || brightGap >= 0.34f)
        if (!isFixedStart) return null

        val gain = (0.68f / medianVal.coerceAtLeast(0.18f)).coerceIn(1.90f, 2.75f)
        return bestIdx to gain
    }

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
        var slateBluePx = 0
        var brightBluePx = 0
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
                    if (v < 0.24f) darkPx++
                    if (h in 185f..235f && v in 0.12f..0.56f) slateBluePx++
                    if (h in 185f..235f && v >= 0.62f && s >= 0.35f) brightBluePx++
                    coreSamples++
                }
                if (dist2 <= 0.125f) {
                    if (v > 0.72f && s < 0.24f) ringWhite++
                    if (v < 0.24f) ringDark++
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
        val slateBlueRatio = if (coreSamples > 0) slateBluePx.toFloat() / coreSamples else 0f
        val brightBlueRatio = if (coreSamples > 0) brightBluePx.toFloat() / coreSamples else 0f
        val rwRatio = if (ringTotal > 0) ringWhite.toFloat() / ringTotal else 0f
        val rdRatio = if (ringTotal > 0) ringDark.toFloat() / ringTotal else 0f
        val cDigitRatio = if (centerTotal > 0) centerDigitBright.toFloat() / centerTotal else 0f

        val isCloud = bwRatio >= 0.72f && meanVal > 0.82f && meanChroma < 0.14f
        // Chroma-safe Normal Blind (also catches Blinded Enhanced Hearts with grey silhouette + yellow '+')
        val isDarkCell = !isCloud && (
            (meanVal < 0.24f && meanChroma < 0.12f) ||
                (dkRatio >= 0.68f && meanSat < 0.14f && meanVal < 0.28f)
            )
        val isSuperBlind = isDarkCell && cDigitRatio >= 0.10f
        val isNormalBlind = isDarkCell && !isSuperBlind

        // 4-corner check: purple horns (Poison / Mortal Poison) + ornate gold/white Roulette corners
        var purpleHorns = 0
        var rouletteGoldCorners = 0
        var rouletteWhiteCorners = 0
        val cornerBands = floatArrayOf(0.08f, 0.14f, 0.86f, 0.92f)
        var cornerSamples = 0
        for (fy in cornerBands) {
            for (fx in cornerBands) {
                val argb = frame.getArgb(
                    (x0 + fx * cw).toInt().coerceIn(0, frame.width - 1),
                    (y0 + fy * ch).toInt().coerceIn(0, frame.height - 1)
                )
                rgbToHsv((argb ushr 16) and 0xFF, (argb ushr 8) and 0xFF, argb and 0xFF, hsv)
                if ((hsv[0] >= 255f || hsv[0] <= 20f) && hsv[1] >= 0.18f && hsv[2] >= 0.18f) {
                    purpleHorns++
                }
                if (hsv[0] in 22f..62f && hsv[2] >= 0.60f) rouletteGoldCorners++
                if (hsv[1] < 0.28f && hsv[2] >= 0.76f) rouletteWhiteCorners++
                cornerSamples++
            }
        }
        val purpCornerRatio = if (cornerSamples > 0) purpleHorns.toFloat() / cornerSamples else 0f
        val goldCornerRatio = if (cornerSamples > 0) rouletteGoldCorners.toFloat() / cornerSamples else 0f
        val whiteCornerRatio = if (cornerSamples > 0) rouletteWhiteCorners.toFloat() / cornerSamples else 0f

        // Real Classic P&D Poison: large pure-white skull (rw>=0.26) + dark eye sockets (rd>=0.08) + purple corner spikes
        val isAnyPoison = !isCloud && !isDarkCell && purpCornerRatio >= 0.30f && rwRatio >= 0.26f && rdRatio >= 0.08f && meanVal >= 0.42f
        val isMortalPoison = isAnyPoison && (meanVal < 0.46f || meanHue >= 312f || meanHue < 18f)
        val isPoison = isAnyPoison && !isMortalPoison

        // Real Classic P&D Jammer: dark slate-blue spiky cloud with yellow eyes (NEVER Water!)
        val isSlateJammer = !isCloud && !isDarkCell && !isAnyPoison &&
            slateBlueRatio >= 0.40f && brightBlueRatio <= 0.14f && dkRatio >= 0.16f && meanVal <= 0.48f

        // Single-frame Classic P&D ornate white-gold 4-corner Roulette ring
        val hasRouletteCornerRing = !isCloud && !(meanHue in 25f..72f && meanVal >= 0.65f) &&
            goldCornerRatio >= 0.28f && (goldCornerRatio + whiteCornerRatio) >= 0.44f

        // Top-Right Bomb spark & Classic P&D Edamame (Combo Drop) 3-bean pod verifier
        var sparkPx = 0
        var edamamePodPx = 0
        var edamameWhiteRim = 0
        var trTotal = 0
        for (sy in 0..3) {
            for (sx in 0..3) {
                val argb = frame.getArgb(
                    (x0 + (0.60f + sx * 0.10f) * cw).toInt().coerceIn(0, frame.width - 1),
                    (y0 + (0.04f + sy * 0.08f) * ch).toInt().coerceIn(0, frame.height - 1)
                )
                rgbToHsv((argb ushr 16) and 0xFF, (argb ushr 8) and 0xFF, argb and 0xFF, hsv)
                if ((hsv[0] < 55f || hsv[0] > 340f) && hsv[2] > 0.72f && hsv[2] * hsv[1] > 0.35f) sparkPx++
                if (hsv[0] in 34f..115f && hsv[1] >= 0.32f && hsv[2] >= 0.55f) edamamePodPx++
                if (hsv[1] < 0.28f && hsv[2] >= 0.78f) edamameWhiteRim++
                trTotal++
            }
        }
        val isBombSpark = !isCloud && !isDarkCell && !isSlateJammer && meanChroma < 0.16f && meanVal < 0.56f &&
            trTotal > 0 && sparkPx.toFloat() / trTotal >= 0.20f
        val hasTopRightEdamame = !isCloud && !isDarkCell && !isAnyPoison && !isSlateJammer && !isBombSpark &&
            !(meanHue in 25f..168f) && trTotal > 0 &&
            edamamePodPx.toFloat() / trTotal >= 0.18f && edamameWhiteRim.toFloat() / trTotal >= 0.06f

        // Top-Left Golden Padlock (large bright golden padlock in Classic P&D)
        var goldTl = 0
        var tlTotal = 0
        for (sy in 0..3) {
            for (sx in 0..3) {
                val argb = frame.getArgb(
                    (x0 + (0.06f + sx * 0.09f) * cw).toInt().coerceIn(0, frame.width - 1),
                    (y0 + (0.05f + sy * 0.09f) * ch).toInt().coerceIn(0, frame.height - 1)
                )
                rgbToHsv((argb ushr 16) and 0xFF, (argb ushr 8) and 0xFF, argb and 0xFF, hsv)
                if (hsv[0] in 34f..62f && hsv[1] > 0.50f && hsv[2] > 0.62f) goldTl++
                tlTotal++
            }
        }
        val hasLock = !isCloud && !isDarkCell && tlTotal > 0 && goldTl.toFloat() / tlTotal >= 0.38f &&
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
            hasTopRightEdamame = hasTopRightEdamame,
            hasRouletteCornerRing = hasRouletteCornerRing,
            hasBottomRightPlus = hasPlus,
            hasBottomRightMinus = hasMinus,
            hasThornCross = hasThorn,
            isSlateJammer = isSlateJammer,
            isPoisonSkull = isPoison,
            isMortalPoisonSkull = isMortalPoison,
            isBombSpark = isBombSpark,
            tapeYellowRatio = if (borderSamples > 0) yellowBorder.toFloat() / borderSamples else 0f
        )
    }

    private fun classifyClassicOrb(s: CellStats): Pair<Element, Float> {
        if (s.isCloud || s.isNormalBlind || s.isSuperBlind) return Element.HIDDEN to 0.35f
        if (s.isMortalPoisonSkull) return Element.MORTAL_POISON to 0.92f
        if (s.isPoisonSkull) return Element.POISON to 0.92f
        if (s.isSlateJammer) return Element.JAMMER to 0.92f
        if (s.isBombSpark) return Element.BOMB to 0.88f
        if (s.meanChroma < 0.13f && s.meanVal in 0.24f..0.72f) return Element.JAMMER to 0.78f

        val h = s.meanHue
        return when {
            h >= 344f || h < 25f -> Element.FIRE to 0.88f
            h in 25f..72f -> Element.LIGHT to 0.88f
            h in 72f..168f -> Element.WOOD to 0.88f
            h in 168f..245f -> Element.WATER to 0.88f
            h in 245f..304f || (h in 304f..316f && s.meanVal < 0.70f) -> Element.DARK to 0.86f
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
