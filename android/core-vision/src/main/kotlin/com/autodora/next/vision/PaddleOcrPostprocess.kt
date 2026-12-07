package com.autodora.next.vision

import kotlin.math.exp
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt

/**
 * Pure Kotlin post-processing helpers for RapidAI / PaddleOCR PP-OCRv5 ONNX models
 * (zero Android Bitmap dependencies so every detector/CTC/color invariant runs in JVM tests).
 */
data class OcrBox(
    val left: Int,
    val top: Int,
    val right: Int,
    val bottom: Int,
    val score: Float
) {
    val width: Int get() = (right - left).coerceAtLeast(0)
    val height: Int get() = (bottom - top).coerceAtLeast(0)
    val midY: Float get() = (top + bottom) * 0.5f
}

data class ForegroundColorStats(
    val fgPixelCount: Int,
    val p50Lum: Int,
    val p95Lum: Int,
    val vividRatio: Float,
    val isGreyBypassed: Boolean,
    val fgChromaMean: Float = 0f
)

data class OcrTextLine(
    val text: String,
    val left: Int,
    val top: Int,
    val right: Int,
    val bottom: Int,
    val confidence: Float,
    val p50Lum: Int = 220,
    val p95Lum: Int = 250,
    val vividRatio: Float = 0.2f,
    val isGreyBypassed: Boolean = false
)

data class OcrFrameResult(
    val lines: List<OcrTextLine>,
    val elapsedMs: Long,
    val modalKind: DarkModalKind
)

object PaddleOcrPostprocess {

    /**
     * Sub-millisecond (`~0.3 ms`) luminance/chroma projection pre-cropper for `#5 PP-OCRv5_server_det`:
     * Locates the tight dark modal card (`RGB ~ 16..38`) and active/grey/red text span inside
     * `[searchLeft..searchRight, searchTop..searchBottom]`, trimming 50%–65% of surrounding non-card
     * pixels while preserving white (`240+`), yellow, red (`maxCh >= 110`), and grey bypassed (`lum >= 82`)
     * lines with generous padding. Falls back safely to the full search box whenever ambiguous.
     */
    fun findTightDarkCardBounds(
        frame: VisionFrame,
        searchLeft: Int,
        searchTop: Int,
        searchRight: Int,
        searchBottom: Int
    ): IntArray {
        val x0 = searchLeft.coerceIn(0, (frame.width - 1).coerceAtLeast(0))
        val y0 = searchTop.coerceIn(0, (frame.height - 1).coerceAtLeast(0))
        val x1 = searchRight.coerceIn((x0 + 1).coerceAtMost(frame.width), frame.width)
        val y1 = searchBottom.coerceIn((y0 + 1).coerceAtMost(frame.height), frame.height)
        val sw = x1 - x0
        val sh = y1 - y0
        if (sw < 96 || sh < 96) {
            return intArrayOf(x0, y0, x1, y1)
        }

        val stepY = max(2, sh / 140)
        val stepX = max(2, sw / 100)
        val nRows = (sh + stepY - 1) / stepY
        val nCols = (sw + stepX - 1) / stepX
        if (nRows < 12 || nCols < 12) {
            return intArrayOf(x0, y0, x1, y1)
        }

        val rowIsDarkCard = BooleanArray(nRows)
        val rowHasText = BooleanArray(nRows)
        val colDarkHits = IntArray(nCols)
        var darkCardRowCount = 0

        for (ri in 0 until nRows) {
            val py = (y0 + ri * stepY).coerceAtMost(y1 - 1)
            var darkCnt = 0
            var fgStrokeCnt = 0
            for (ci in 0 until nCols) {
                val px = (x0 + ci * stepX).coerceAtMost(x1 - 1)
                val argb = frame.getArgb(px, py)
                val r = (argb ushr 16) and 0xFF
                val g = (argb ushr 8) and 0xFF
                val b = argb and 0xFF
                val maxCh = max(r, max(g, b))
                val minCh = min(r, min(g, b))
                val chroma = maxCh - minCh
                val lum = (r * 30 + g * 59 + b * 11) / 100
                if (lum <= 64 && chroma <= 44) {
                    darkCnt++
                } else if (lum >= 82 || maxCh >= 110) {
                    fgStrokeCnt++
                }
            }
            // A genuine dark popup row has >= 48% dark matte interior (even on dense text rows, inter-character background dominates)
            if (darkCnt >= (nCols * 48) / 100) {
                rowIsDarkCard[ri] = true
                darkCardRowCount++
                if (fgStrokeCnt >= max(2, nCols / 30)) {
                    rowHasText[ri] = true
                }
                for (ci in 0 until nCols) {
                    val px = (x0 + ci * stepX).coerceAtMost(x1 - 1)
                    val argb = frame.getArgb(px, py)
                    val r = (argb ushr 16) and 0xFF
                    val g = (argb ushr 8) and 0xFF
                    val b = argb and 0xFF
                    val lum = (r * 30 + g * 59 + b * 11) / 100
                    val chroma = max(r, max(g, b)) - min(r, min(g, b))
                    if (lum <= 64 && chroma <= 44) {
                        colDarkHits[ci]++
                    }
                }
            }
        }

        if (darkCardRowCount < 6) {
            return intArrayOf(x0, y0, x1, y1)
        }

        // Find the longest contiguous vertical run of dark-card rows (allowing up to 2-row bridge across thin dividers)
        var bestStart = -1
        var bestEnd = -1
        var bestLen = 0
        var r = 0
        while (r < nRows) {
            if (!rowIsDarkCard[r]) {
                r++
                continue
            }
            val start = r
            var end = r
            var gap = 0
            var k = r + 1
            while (k < nRows) {
                if (rowIsDarkCard[k]) {
                    end = k
                    gap = 0
                } else {
                    gap++
                    if (gap > 2) break
                }
                k++
            }
            val len = end - start + 1
            if (len > bestLen) {
                bestLen = len
                bestStart = start
                bestEnd = end
            }
            r = end + 1
        }

        if (bestStart < 0 || bestLen * stepY < 72) {
            return intArrayOf(x0, y0, x1, y1)
        }

        var firstTxt = -1
        var lastTxt = -1
        for (ri in bestStart..bestEnd) {
            if (rowHasText[ri]) {
                if (firstTxt < 0) firstTxt = ri
                lastTxt = ri
            }
        }
        if (firstTxt < 0 || lastTxt < firstTxt) {
            return intArrayOf(x0, y0, x1, y1)
        }

        val padY = max(24, (sh * 45) / 1000)
        val padX = max(16, (sw * 25) / 1000)
        val cardTopPx = (y0 + bestStart * stepY).coerceAtLeast(y0)
        val cardBotPx = (y0 + (bestEnd + 1) * stepY).coerceAtMost(y1)
        val tightTop = max(cardTopPx, y0 + firstTxt * stepY - padY).coerceIn(y0, y1 - 64)
        val tightBot = min(cardBotPx, y0 + (lastTxt + 1) * stepY + padY).coerceIn(tightTop + 64, y1)

        val minColHits = max(3, (darkCardRowCount * 35) / 100)
        var firstCol = 0
        while (firstCol < nCols && colDarkHits[firstCol] < minColHits) firstCol++
        var lastCol = nCols - 1
        while (lastCol > firstCol && colDarkHits[lastCol] < minColHits) lastCol--

        val tightLeft = if (lastCol - firstCol >= nCols / 2) {
            (x0 + firstCol * stepX - padX).coerceIn(x0, x1 - 96)
        } else x0
        val tightRight = if (lastCol - firstCol >= nCols / 2) {
            (x0 + (lastCol + 1) * stepX + padX).coerceIn(tightLeft + 96, x1)
        } else x1

        if (tightRight - tightLeft < 96 || tightBot - tightTop < 72) {
            return intArrayOf(x0, y0, x1, y1)
        }
        return intArrayOf(tightLeft, tightTop, tightRight, tightBot)
    }

    /**
     * Merges horizontally adjacent DBNet boxes on the same visual line BEFORE SVTR recognition
     * when they share identical `isGreyBypassed` foreground status and fit within `recMaxW` at `recImgH`.
     * Reduces `#6 PP-OCRv5_server_rec` forward passes while giving SVTR full phrase context.
     */
    fun mergeHorizontalBoxesBeforeRec(
        boxes: List<OcrBox>,
        frame: VisionFrame,
        recImgH: Int = 48,
        recMaxW: Int = 640
    ): List<OcrBox> {
        if (boxes.size <= 1) return boxes
        val sorted = sortReadingOrder(boxes)
        val out = ArrayList<OcrBox>(sorted.size)
        var prevGrey: Boolean? = null

        for (cur in sorted) {
            val prev = out.lastOrNull()
            val curStats = sampleForegroundColorStats(frame, cur.left, cur.top, cur.right, cur.bottom)
            if (prev != null && prevGrey == curStats.isGreyBypassed) {
                val refH = min(prev.height.coerceAtLeast(8), cur.height.coerceAtLeast(8))
                val horizGap = cur.left - prev.right
                val mergedW = max(prev.right, cur.right) - min(prev.left, cur.left)
                val mergedH = (max(prev.bottom, cur.bottom) - min(prev.top, cur.top)).coerceAtLeast(8)
                val estRecW = (mergedW * (recImgH.toFloat() / mergedH)).roundToInt()
                if (kotlin.math.abs(cur.midY - prev.midY) <= refH * 0.50f &&
                    horizGap >= -refH * 0.35f &&
                    horizGap <= refH * 1.05f &&
                    estRecW <= recMaxW
                ) {
                    out[out.lastIndex] = OcrBox(
                        left = min(prev.left, cur.left),
                        top = min(prev.top, cur.top),
                        right = max(prev.right, cur.right),
                        bottom = max(prev.bottom, cur.bottom),
                        score = (prev.score + cur.score) * 0.5f
                    )
                    continue
                }
            }
            out.add(cur)
            prevGrey = curStats.isGreyBypassed
        }
        return out
    }

    /**
     * Extracts text bounding boxes from DBNet single-channel probability map [prob] ([mapH] x [mapW])
     * and rescales them into the source ROI coordinate space ([origW] x [origH]), sorted in visual reading order.
     */
    fun extractBoxesFromProbMap(
        prob: FloatArray,
        mapW: Int,
        mapH: Int,
        origW: Int,
        origH: Int,
        thresh: Float = 0.30f,
        boxThresh: Float = 0.50f,
        unclipRatio: Float = 1.6f
    ): List<OcrBox> {
        if (mapW <= 0 || mapH <= 0 || origW <= 0 || origH <= 0 || prob.size < mapW * mapH) {
            return emptyList()
        }
        val n = mapW * mapH
        val visited = BooleanArray(n)
        val queue = IntArray(n)
        val rawBoxes = ArrayList<OcrBox>(32)
        val scaleX = origW.toFloat() / mapW.toFloat()
        val scaleY = origH.toFloat() / mapH.toFloat()

        for (y in 0 until mapH) {
            val rowOff = y * mapW
            for (x in 0 until mapW) {
                val startIdx = rowOff + x
                if (visited[startIdx] || prob[startIdx] < thresh) continue

                visited[startIdx] = true
                var head = 0
                var tail = 0
                queue[tail++] = startIdx

                var minX = x
                var maxX = x
                var minY = y
                var maxY = y
                var area = 0

                while (head < tail) {
                    val cur = queue[head++]
                    area++
                    val cx = cur % mapW
                    val cy = cur / mapW
                    if (cx < minX) minX = cx
                    if (cx > maxX) maxX = cx
                    if (cy < minY) minY = cy
                    if (cy > maxY) maxY = cy

                    if (cx > 0) {
                        val nb = cur - 1
                        if (!visited[nb] && prob[nb] >= thresh) {
                            visited[nb] = true
                            queue[tail++] = nb
                        }
                    }
                    if (cx + 1 < mapW) {
                        val nb = cur + 1
                        if (!visited[nb] && prob[nb] >= thresh) {
                            visited[nb] = true
                            queue[tail++] = nb
                        }
                    }
                    if (cy > 0) {
                        val nb = cur - mapW
                        if (!visited[nb] && prob[nb] >= thresh) {
                            visited[nb] = true
                            queue[tail++] = nb
                        }
                    }
                    if (cy + 1 < mapH) {
                        val nb = cur + mapW
                        if (!visited[nb] && prob[nb] >= thresh) {
                            visited[nb] = true
                            queue[tail++] = nb
                        }
                    }
                }

                val bw = maxX - minX + 1
                val bh = maxY - minY + 1
                if (bw < 2 || bh < 2 || area < 4) continue

                var scoreSum = 0f
                var scoreCount = 0
                for (sy in minY..maxY) {
                    val sOff = sy * mapW
                    for (sx in minX..maxX) {
                        scoreSum += prob[sOff + sx]
                        scoreCount++
                    }
                }
                val meanScore = if (scoreCount > 0) scoreSum / scoreCount else 0f
                if (meanScore < boxThresh) continue

                val unclipD = (bw * bh * unclipRatio) / (2f * (bw + bh))
                val padX = max(1.5f, unclipD * 1.1f)
                val padY = max(1.0f, unclipD * 0.9f)

                val ux0 = max(0f, minX - padX)
                val uy0 = max(0f, minY - padY)
                val ux1 = min(mapW.toFloat(), maxX + 1f + padX)
                val uy1 = min(mapH.toFloat(), maxY + 1f + padY)

                val ox0 = (ux0 * scaleX).roundToInt().coerceIn(0, origW - 1)
                val oy0 = (uy0 * scaleY).roundToInt().coerceIn(0, origH - 1)
                val ox1 = (ux1 * scaleX).roundToInt().coerceIn(ox0, origW)
                val oy1 = (uy1 * scaleY).roundToInt().coerceIn(oy0, origH)
                if (ox1 - ox0 >= 8 && oy1 - oy0 >= 8) {
                    rawBoxes.add(OcrBox(ox0, oy0, ox1, oy1, meanScore))
                }
            }
        }
        return sortReadingOrder(rawBoxes)
    }

    /**
     * Groups boxes into horizontal visual lines (mid-Y overlap) and sorts top-to-bottom, left-to-right.
     */
    fun sortReadingOrder(boxes: List<OcrBox>): List<OcrBox> {
        if (boxes.size <= 1) return boxes
        val sortedByY = boxes.sortedWith(compareBy<OcrBox> { it.midY }.thenBy { it.left })
        val rows = ArrayList<MutableList<OcrBox>>()
        for (b in sortedByY) {
            val targetRow = rows.lastOrNull()?.takeIf { row ->
                val refH = min(row[0].height, b.height).coerceAtLeast(8)
                kotlin.math.abs(b.midY - row[0].midY) <= refH * 0.55f
            }
            if (targetRow != null) {
                targetRow.add(b)
            } else {
                rows.add(mutableListOf(b))
            }
        }
        val result = ArrayList<OcrBox>(boxes.size)
        for (row in rows) {
            row.sortBy { it.left }
            result.addAll(row)
        }
        return result
    }

    /**
     * Merges horizontally adjacent recognized text fragments on the same visual line when
     * they share the same greyed-out bypassed status and sit within one character width horizontally.
     */
    fun mergeAdjacentLineSegments(lines: List<OcrTextLine>): List<OcrTextLine> {
        if (lines.size <= 1) return lines
        val sorted = lines.sortedWith(compareBy<OcrTextLine> { (it.top + it.bottom) * 0.5f }.thenBy { it.left })
        val out = ArrayList<OcrTextLine>(sorted.size)
        for (cur in sorted) {
            val prev = out.lastOrNull()
            if (prev != null && prev.isGreyBypassed == cur.isGreyBypassed) {
                val prevH = (prev.bottom - prev.top).coerceAtLeast(8)
                val curH = (cur.bottom - cur.top).coerceAtLeast(8)
                val refH = min(prevH, curH)
                val prevMidY = (prev.top + prev.bottom) * 0.5f
                val curMidY = (cur.top + cur.bottom) * 0.5f
                val horizGap = cur.left - prev.right
                if (kotlin.math.abs(curMidY - prevMidY) <= refH * 0.55f &&
                    horizGap >= -refH * 0.4f &&
                    horizGap <= refH * 1.15f
                ) {
                    val joiner = if (horizGap > refH * 0.35f &&
                        prev.text.lastOrNull()?.isLetterOrDigit() == true &&
                        cur.text.firstOrNull()?.isLetterOrDigit() == true
                    ) " " else ""
                    val prevLen = prev.text.length.coerceAtLeast(1)
                    val curLen = cur.text.length.coerceAtLeast(1)
                    val weightedConf = (prev.confidence * prevLen + cur.confidence * curLen) / (prevLen + curLen)
                    out[out.lastIndex] = OcrTextLine(
                        text = prev.text + joiner + cur.text,
                        left = min(prev.left, cur.left),
                        top = min(prev.top, cur.top),
                        right = max(prev.right, cur.right),
                        bottom = max(prev.bottom, cur.bottom),
                        confidence = weightedConf,
                        p50Lum = max(prev.p50Lum, cur.p50Lum),
                        p95Lum = max(prev.p95Lum, cur.p95Lum),
                        vividRatio = max(prev.vividRatio, cur.vividRatio),
                        isGreyBypassed = prev.isGreyBypassed
                    )
                    continue
                }
            }
            out.add(cur)
        }
        return out
    }

    /**
     * Builds a per-token boolean mask marking authentic ToS domain characters (Traditional/Simplified
     * Chinese skill terms, digits, English, and skill brackets/operators) plus CTC blank & space.
     * Used by [ctcGreedyDecode] to softly suppress Japanese Shinjitai / alien lookalikes (`撃→擊`)
     * without ever blocking genuinely confident novel characters.
     */
    fun buildDomainPriorMask(vocab: List<String>, domainChars: Set<Char>): BooleanArray {
        val mask = BooleanArray(vocab.size)
        if (domainChars.isEmpty()) {
            mask.fill(true)
            return mask
        }
        for (i in vocab.indices) {
            val tok = vocab[i]
            mask[i] = i == 0 || tok == "blank" || tok == " " || (tok.length == 1 && tok[0] in domainChars)
        }
        return mask
    }

    /**
     * CTC greedy decoder supporting BOTH post-softmax probabilities (RapidOCR PP-OCRv5 ONNX default,
     * row sum ~ 1.0) and unnormalized logits cleanly.
     *
     * [vocab] uses RapidOCR layout: index 0 = CTC blank ("blank"), 1..N = dictionary characters,
     * optional trailing " " at N+1.
     * When [domainPriorMask] is provided, out-of-domain alien glyphs receive a gentle scoring penalty
     * ([nonDomainPenalty] multiplier on probabilities / log-penalty on logits) before argmax while
     * preserving original unpenalized confidence values for downstream fallback thresholds.
     */
    /**
     * Expands tight small-font long horizontal DBNet boxes (`height in 21..30`, `width >= 5 * height`)
     * by `4px` on all sides inside `[0..roiW, 0..roiH]` so Chinese strokes never touch top/bottom edges
     * when resized to `48px` (recovers `4/4` Xiaomi 15 `576x1280` `•首批消除場上所有火/光符石` lines
     * without disturbing `1080p` boxes or ultra-low-res `< 21px` lines).
     */
    fun computeAdaptiveRecCropBox(box: OcrBox, roiW: Int, roiH: Int): OcrBox {
        val bh = box.height
        val bw = box.width
        if (bh !in 21..30 || bw < bh * 5) return box
        val m = 4
        val l = (box.left - m).coerceIn(0, (roiW - 1).coerceAtLeast(0))
        val t = (box.top - m).coerceIn(0, (roiH - 1).coerceAtLeast(0))
        val r = (box.right + m).coerceIn((l + 1).coerceAtMost(roiW), roiW)
        val b = (box.bottom + m).coerceIn((t + 1).coerceAtMost(roiH), roiH)
        return OcrBox(left = l, top = t, right = r, bottom = b, score = box.score)
    }

    /**
     * Groups text line indices into width-sorted mini-batches of up to [maxBatch] items where every
     * item in a bucket sits within `minW * maxWidthRatio + maxPadSlack`, cutting ORT CPU invocation
     * overhead on multi-line Stage Info modals while keeping right-zero-padding minimal.
     */
    fun groupBoxesIntoWidthBuckets(
        widths: IntArray,
        maxBatch: Int = 6,
        maxWidthRatio: Float = 1.30f,
        maxPadSlack: Int = 32
    ): List<IntArray> {
        if (widths.isEmpty()) return emptyList()
        val order = widths.indices.sortedBy { widths[it] }
        val buckets = ArrayList<MutableList<Int>>()
        for (idx in order) {
            val w = widths[idx]
            val last = buckets.lastOrNull()
            if (last != null && last.size < maxBatch) {
                val minW = widths[last[0]]
                val limit = (minW * maxWidthRatio).toInt() + maxPadSlack
                if (w <= limit) {
                    last.add(idx)
                    continue
                }
            }
            buckets.add(mutableListOf(idx))
        }
        return buckets.map { it.toIntArray() }
    }

    private val PURE_JP_SHINJITAI_MAP: Map<Char, Char> = mapOf(
        '撃' to '擊',
        '転' to '轉',
        '変' to '變',
        '気' to '氣',
        '戦' to '戰',
        '単' to '單',
        '絵' to '繪',
        '鉄' to '鐵',
        '続' to '續',
        '団' to '團',
        '図' to '圖',
        '応' to '應',
        '広' to '廣',
        '帰' to '歸',
        '読' to '讀',
        '売' to '賣',
        '処' to '處',
        '発' to '發',
        '権' to '權',
        '検' to '檢',
        '経' to '經',
        '軽' to '輕',
        '県' to '縣',
        '剣' to '劍',
        '険' to '險',
        '厳' to '嚴',
        '顕' to '顯',
        '摂' to '攝',
        '焼' to '燒',
        '獣' to '獸',
        '譲' to '讓',
        '専' to '專',
        '繊' to '纖',
        '臓' to '臟',
        '駄' to '馱',
        '払' to '拂',
        '拝' to '拜',
        '仏' to '佛',
        '択' to '擇'
    )

    /**
     * Canonicalizes strictly Japanese-only Shinjitai glyphs (never valid in zh-TW or zh-CN, e.g. `撃→擊`)
     * into authentic Traditional Chinese so archived Room enemy-skill text stays clean.
     */
    fun normalizeAlienShinjitai(text: String): String {
        if (text.isEmpty()) return text
        var changed = false
        for (i in text.indices) {
            if (text[i] in PURE_JP_SHINJITAI_MAP) {
                changed = true
                break
            }
        }
        if (!changed) return text
        val sb = StringBuilder(text.length)
        for (i in text.indices) {
            val ch = text[i]
            sb.append(PURE_JP_SHINJITAI_MAP[ch] ?: ch)
        }
        return sb.toString()
    }

    fun ctcGreedyDecode(
        output: FloatArray,
        seqLen: Int,
        vocabSize: Int,
        vocab: List<String>,
        blankIndex: Int = 0,
        domainPriorMask: BooleanArray? = null,
        nonDomainPenalty: Float = 0.70f,
        offset: Int = 0
    ): Pair<String, Float> {
        val needed = offset + seqLen * vocabSize
        if (seqLen <= 0 || vocabSize <= 0 || offset < 0 || output.size < needed || vocab.isEmpty()) {
            return "" to 0f
        }
        // Detect once on timestep 0 whether the ONNX model already outputs probabilities (sum ~ 1.0).
        var row0Sum = 0f
        for (v in 0 until vocabSize) {
            val valAt = output[offset + v]
            if (valAt < -0.001f || valAt > 1.001f) {
                row0Sum = -1f
                break
            }
            row0Sum += valAt
        }
        val alreadyProbs = row0Sum in 0.95f..1.05f
        val usePrior = domainPriorMask != null && domainPriorMask.size >= vocabSize && nonDomainPenalty in 0.05f..0.999f
        val logitPenalty = if (usePrior && !alreadyProbs) kotlin.math.ln(nonDomainPenalty.toDouble()).toFloat() else 0f

        val sb = StringBuilder()
        var prevIdx = -1
        var confSum = 0f
        var emitted = 0

        for (t in 0 until seqLen) {
            val base = offset + t * vocabSize
            var bestIdx = 0
            var bestScore = output[base]
            var bestRawVal = output[base]
            for (v in 1 until vocabSize) {
                val raw = output[base + v]
                val score = if (!usePrior || domainPriorMask!![v]) {
                    raw
                } else if (alreadyProbs) {
                    raw * nonDomainPenalty
                } else {
                    raw + logitPenalty
                }
                if (score > bestScore) {
                    bestScore = score
                    bestRawVal = raw
                    bestIdx = v
                }
            }
            if (bestIdx != blankIndex && bestIdx != prevIdx && bestIdx in vocab.indices) {
                val token = vocab[bestIdx]
                if (token.isNotEmpty() && token != "blank") {
                    sb.append(token)
                    val prob = if (alreadyProbs) {
                        bestRawVal.coerceIn(0f, 1f)
                    } else {
                        var maxRaw = output[base]
                        for (v in 1 until vocabSize) {
                            val r = output[base + v]
                            if (r > maxRaw) maxRaw = r
                        }
                        var expSum = 0.0
                        for (v in 0 until vocabSize) {
                            expSum += exp((output[base + v] - maxRaw).toDouble())
                        }
                        if (expSum > 0.0) (exp((bestRawVal - maxRaw).toDouble()) / expSum).toFloat() else 0f
                    }
                    confSum += prob
                    emitted++
                }
            }
            prevIdx = bestIdx
        }
        val avgConf = if (emitted > 0) confSum / emitted else 0f
        return sb.toString().trim() to avgConf
    }

    /**
     * Calibrated against A2 live popup dataset (`emu_live_calibration_v1`, 23 screenshots / 158 text lines):
     *  - Greyed-out bypassed skills (enemy long-press popup): `p92 = 102`, `p95 = 102`, `chroma = 0.0`
     *  - Active bright white skills: `p92 = 221..255`, `p95 = 224..255`
     *  - Yellow active titles: `p92 = 202..233`, `fgChromaMean = 128..168`
     *  - Red Phase headers: `p92 = 76`, `fgChromaMean = 250+` (must NOT be flagged grey!)
     * Optimal midpoint luminance threshold between bypassed grey (102) and bright white (255) is `178`,
     * combined with saturation suppression (`vividRatio < 0.05f && fgChromaMean <= 38f`).
     */
    fun sampleForegroundColorStats(
        frame: VisionFrame,
        left: Int,
        top: Int,
        right: Int,
        bottom: Int
    ): ForegroundColorStats {
        val x0 = left.coerceIn(0, frame.width - 1)
        val y0 = top.coerceIn(0, frame.height - 1)
        val x1 = right.coerceIn(x0 + 1, frame.width)
        val y1 = bottom.coerceIn(y0 + 1, frame.height)
        val w = x1 - x0
        val h = y1 - y0
        if (w < 8 || h < 8) {
            return ForegroundColorStats(0, 220, 250, 0.2f, false, 0f)
        }

        val stepX = max(1, w / 32)
        val stepY = max(1, h / 12)
        val allLums = ArrayList<Int>(384)
        val fgLums = ArrayList<Int>(256)
        var vividFg = 0
        var vividAll = 0
        var total = 0
        var fgChromaSum = 0L
        var fgChromaCount = 0

        var y = y0
        while (y < y1) {
            var x = x0
            while (x < x1) {
                val argb = frame.getArgb(x, y)
                val r = (argb ushr 16) and 0xFF
                val g = (argb ushr 8) and 0xFF
                val b = argb and 0xFF
                val maxCh = max(r, max(g, b))
                val minCh = min(r, min(g, b))
                val chroma = maxCh - minCh
                val lum = (r * 30 + g * 59 + b * 11) / 100
                allLums.add(lum)
                val isVivid = maxCh >= 130 && chroma >= 45
                if (isVivid) vividAll++
                if (lum >= 45) {
                    fgLums.add(lum)
                    if (isVivid) vividFg++
                }
                if (lum >= 70 || maxCh >= 85) {
                    fgChromaSum += chroma
                    fgChromaCount++
                }
                total++
                x += stepX
            }
            y += stepY
        }

        if (total < 12 || allLums.isEmpty()) {
            return ForegroundColorStats(0, 220, 250, 0.2f, false, 0f)
        }

        allLums.sort()
        val p50 = allLums[allLums.size / 2]
        val p92 = allLums[(allLums.size * 92) / 100]
        val p95 = allLums[(allLums.size * 95) / 100]
        val fgCount = fgLums.size
        val fgP92: Int
        val fgP95: Int
        if (fgCount >= 8) {
            fgLums.sort()
            fgP92 = fgLums[(fgCount * 92) / 100]
            fgP95 = fgLums[(fgCount * 95) / 100]
        } else {
            fgP92 = p92
            fgP95 = p95
        }
        val effectiveP92 = max(p92, fgP92)
        val effectiveP95 = max(p95, fgP95)
        val vividRatio = vividAll.toFloat() / total.toFloat()
        val fgChromaMean = if (fgChromaCount > 0) fgChromaSum.toFloat() / fgChromaCount.toFloat() else 0f
        val isGrey = fgCount >= 8 &&
            p50 < 120 &&
            effectiveP92 in 75..178 &&
            effectiveP95 <= 182 &&
            vividRatio < 0.05f &&
            fgChromaMean <= 38f
        return ForegroundColorStats(
            fgPixelCount = fgCount,
            p50Lum = p50,
            p95Lum = effectiveP95,
            vividRatio = vividRatio,
            isGreyBypassed = isGrey,
            fgChromaMean = fgChromaMean
        )
    }
}
