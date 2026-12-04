package com.autodora.next.vision

import com.autodora.next.model.*
import org.junit.Assert.*
import org.junit.Test

class PaddleOcrPostprocessTest {

    private class ArrayVisionFrame(
        override val width: Int,
        override val height: Int,
        private val pixels: IntArray
    ) : VisionFrame {
        override fun getArgb(x: Int, y: Int): Int =
            pixels[y.coerceIn(0, height - 1) * width + x.coerceIn(0, width - 1)]
    }

    @Test
    fun `extractBoxesFromProbMap finds connected boxes, unclips, and sorts in reading order`() {
        val w = 80
        val h = 40
        val prob = FloatArray(w * h)
        // Box 1 (row 0, right side): x=[40..60], y=[4..10]
        for (y in 4..10) for (x in 40..60) prob[y * w + x] = 0.85f
        // Box 2 (row 0, left side): x=[6..26], y=[5..11]
        for (y in 5..11) for (x in 6..26) prob[y * w + x] = 0.88f
        // Box 3 (row 1): x=[8..50], y=[24..31]
        for (y in 24..31) for (x in 8..50) prob[y * w + x] = 0.82f
        // Low-score box below boxThresh: x=[62..74], y=[24..31] -> should be filtered out
        for (y in 24..31) for (x in 62..74) prob[y * w + x] = 0.35f

        val boxes = PaddleOcrPostprocess.extractBoxesFromProbMap(
            prob = prob,
            mapW = w,
            mapH = h,
            origW = 320,
            origH = 160,
            thresh = 0.30f,
            boxThresh = 0.50f,
            unclipRatio = 1.6f
        )

        assertEquals(3, boxes.size)
        // Row 0 sorted left-to-right: Box 2 before Box 1, then Box 3 on row 1
        assertTrue(boxes[0].left < boxes[1].left)
        assertTrue(boxes[2].top > boxes[0].bottom)
    }

    @Test
    fun `ctcGreedyDecode removes blanks and repeated adjacent indices cleanly`() {
        val vocab = listOf("blank", "首", "消", "6", "C", " ")
        // Sequence length 7: [blank, 首, 首, 消, blank, 6, C]
        val seqLen = 7
        val vocabSize = vocab.size
        val probs = FloatArray(seqLen * vocabSize) { 0.01f }
        val chosen = intArrayOf(0, 1, 1, 2, 0, 3, 4)
        for (t in 0 until seqLen) {
            probs[t * vocabSize + chosen[t]] = 0.94f
        }

        val (decoded, conf) = PaddleOcrPostprocess.ctcGreedyDecode(
            output = probs,
            seqLen = seqLen,
            vocabSize = vocabSize,
            vocab = vocab,
            blankIndex = 0
        )

        assertEquals("首消6C", decoded)
        assertTrue("Expected high average confidence, got $conf", conf > 0.90f)
    }

    @Test
    fun `sampleForegroundColorStats separates muted grey bypassed text from bright white or gold active text`() {
        val w = 120
        val h = 40
        // Dark popup background RGB(18, 22, 28) with muted grey text RGB(126, 128, 132) across 30% of pixels
        val greyPixels = IntArray(w * h) { 0xFF12161C.toInt() }
        for (y in 10 until 30) {
            for (x in 15 until 105 step 2) {
                greyPixels[y * w + x] = 0xFF7E8084.toInt()
            }
        }
        val greyStats = PaddleOcrPostprocess.sampleForegroundColorStats(ArrayVisionFrame(w, h, greyPixels), 0, 0, w, h)
        assertTrue("Grey muted text must be detected as bypassed: $greyStats", greyStats.isGreyBypassed)

        // Crisp bright white active text RGB(242, 245, 248)
        val whitePixels = IntArray(w * h) { 0xFF12161C.toInt() }
        for (y in 10 until 30) {
            for (x in 15 until 105 step 2) {
                whitePixels[y * w + x] = 0xFFF2F5F8.toInt()
            }
        }
        val whiteStats = PaddleOcrPostprocess.sampleForegroundColorStats(ArrayVisionFrame(w, h, whitePixels), 0, 0, w, h)
        assertFalse("Bright white active text must NOT be filtered as grey: $whiteStats", whiteStats.isGreyBypassed)

        // Vivid golden highlight text RGB(255, 200, 45)
        val goldPixels = IntArray(w * h) { 0xFF12161C.toInt() }
        for (y in 10 until 30) {
            for (x in 15 until 105 step 2) {
                goldPixels[y * w + x] = 0xFFFFC82D.toInt()
            }
        }
        val goldStats = PaddleOcrPostprocess.sampleForegroundColorStats(ArrayVisionFrame(w, h, goldPixels), 0, 0, w, h)
        assertFalse("Vivid golden text must NOT be filtered as grey: $goldStats", goldStats.isGreyBypassed)

        // A2 live calibration: dark-grey bypassed popup text RGB(102, 102, 102) -> p92=102, chroma=0
        val a2GreyPixels = IntArray(w * h) { 0xFF16181E.toInt() }
        for (y in 10 until 30) {
            for (x in 15 until 105 step 2) {
                a2GreyPixels[y * w + x] = 0xFF666666.toInt()
            }
        }
        val a2GreyStats = PaddleOcrPostprocess.sampleForegroundColorStats(ArrayVisionFrame(w, h, a2GreyPixels), 0, 0, w, h)
        assertTrue("A2 RGB(102,102,102) grey bypassed line must be detected: $a2GreyStats", a2GreyStats.isGreyBypassed)
        assertTrue(a2GreyStats.fgChromaMean <= 38f)

        // A2 mid-grey upper band RGB(155, 155, 155) -> still below A2 178 threshold
        val midGreyPixels = IntArray(w * h) { 0xFF16181E.toInt() }
        for (y in 10 until 30) {
            for (x in 15 until 105 step 2) {
                midGreyPixels[y * w + x] = 0xFF9B9B9B.toInt()
            }
        }
        val midGreyStats = PaddleOcrPostprocess.sampleForegroundColorStats(ArrayVisionFrame(w, h, midGreyPixels), 0, 0, w, h)
        assertTrue("RGB(155,155,155) below A2 178 threshold must detect as bypassed: $midGreyStats", midGreyStats.isGreyBypassed)

        // A2 red phase header RGB(255, 0, 0) has low luma (~76) but extreme chroma (~255) -> MUST NOT be bypassed!
        val redPhasePixels = IntArray(w * h) { 0xFF141010.toInt() }
        for (y in 10 until 30) {
            for (x in 15 until 105 step 2) {
                redPhasePixels[y * w + x] = 0xFFFF0000.toInt()
            }
        }
        val redStats = PaddleOcrPostprocess.sampleForegroundColorStats(ArrayVisionFrame(w, h, redPhasePixels), 0, 0, w, h)
        assertFalse("Red phase header must NOT be misclassified as grey bypassed: $redStats", redStats.isGreyBypassed)
        assertTrue(redStats.fgChromaMean > 38f)
    }

    @Test
    fun `BoardAutoPolicySummary summarizes active board hazards and terrains`() {
        val cells = MutableList(30) { CellState(element = Element.WATER, variant = Variant.NORMAL) }
        val flags = MutableList(30) { TileFlagBits.NONE }
        cells[0] = cells[0].copy(hazards = HazardBits.BOMB)
        cells[1] = cells[1].copy(hazards = HazardBits.BOMB or HazardBits.EVIL_ENERGY)
        cells[2] = cells[2].copy(hazards = HazardBits.PETRIFIED)
        flags[5] = TileFlagBits.BURNING_TILE
        flags[6] = TileFlagBits.BURNING_TILE
        flags[29] = TileFlagBits.BLACK_HOLE

        val board = BoardState(cols = 6, rows = 5, cells = cells, tileFlags = flags)
        val summary = BoardAutoPolicySummary.analyze(board).associate { it.code to it.count }

        assertEquals(2, summary["bomb"])
        assertEquals(1, summary["evil"])
        assertEquals(1, summary["petrified"])
        assertEquals(2, summary["burn"])
        assertEquals(1, summary["black_hole"])
        assertNull(summary["sticky"])
    }

    @Test
    fun `findTightDarkCardBounds crops short dark popup card tightly while preserving grey bypassed lines`() {
        val w = 540
        val h = 1200
        // Bright/colorful battle background RGB(120, 85, 45) outside popup card
        val pixels = IntArray(w * h) { 0xFF78552D.toInt() }

        // Dark popup card sits only in x=[40..500], y=[520..740] (220px tall inside coarse [430..990] = 560px search window!)
        for (y in 520 until 740) {
            for (x in 40 until 500) {
                pixels[y * w + x] = 0xFF161A22.toInt()
            }
        }
        // Row 1 inside card (y=[555..580]): bright white active skill text
        for (y in 555 until 580) {
            for (x in 70 until 380 step 3) {
                pixels[y * w + x] = 0xFFF2F5F8.toInt()
            }
        }
        // Row 2 inside card (y=[675..700]): muted RGB(102,102,102) bypassed grey skill text — MUST NOT be clipped!
        for (y in 675 until 700) {
            for (x in 70 until 420 step 3) {
                pixels[y * w + x] = 0xFF666666.toInt()
            }
        }

        val frame = ArrayVisionFrame(w, h, pixels)
        val bounds = PaddleOcrPostprocess.findTightDarkCardBounds(frame, 25, 430, 515, 990)

        // Cropped height should shrink dramatically (< 260px vs 560px coarse search height) while containing [555..700]
        val croppedH = bounds[3] - bounds[1]
        assertTrue("Expected tight height < 260px, got $croppedH (${bounds.toList()})", croppedH < 260)
        assertTrue("Top bound ${bounds[1]} must preserve white line at y=555", bounds[1] <= 550)
        assertTrue("Bottom bound ${bounds[3]} must preserve grey bypassed line at y=700", bounds[3] >= 705)
        assertTrue(bounds[0] <= 70 && bounds[2] >= 420)
    }

    @Test
    fun `mergeHorizontalBoxesBeforeRec merges same-row matching-state fragments but separates grey vs white`() {
        val w = 400
        val h = 100
        val pixels = IntArray(w * h) { 0xFF141820.toInt() }
        // Row 0: two white boxes [20..110, 12..36] and [122..290, 12..36] -> should merge into 1 box!
        for (y in 15 until 33) {
            for (x in 25 until 105 step 2) pixels[y * w + x] = 0xFFF5F5F5.toInt()
            for (x in 126 until 285 step 2) pixels[y * w + x] = 0xFFF5F5F5.toInt()
        }
        // Row 1: left white box [20..110, 56..80] and right grey box [122..260, 56..80] -> must stay separate!
        for (y in 59 until 77) {
            for (x in 25 until 105 step 2) pixels[y * w + x] = 0xFFF5F5F5.toInt()
            for (x in 126 until 255 step 2) pixels[y * w + x] = 0xFF666666.toInt()
        }

        val boxes = listOf(
            OcrBox(20, 12, 110, 36, 0.90f),
            OcrBox(122, 12, 290, 36, 0.88f),
            OcrBox(20, 56, 110, 80, 0.91f),
            OcrBox(122, 56, 260, 80, 0.86f)
        )
        val merged = PaddleOcrPostprocess.mergeHorizontalBoxesBeforeRec(boxes, ArrayVisionFrame(w, h, pixels))
        assertEquals(3, merged.size)
        assertEquals(20, merged[0].left)
        assertEquals(290, merged[0].right)
        assertEquals(20, merged[1].left)
        assertEquals(110, merged[1].right)
        assertEquals(122, merged[2].left)
        assertEquals(260, merged[2].right)
    }

    @Test
    fun `ctcGreedyDecode domain prior rescues alien Shinjitai glyphs without blocking confident novel chars`() {
        // index 0=blank, 1=連(domain), 2=擊(domain), 3=撃(Japanese non-domain), 4=龖(novel non-domain)
        val vocab = listOf("blank", "連", "擊", "撃", "龖", " ")
        val mask = PaddleOcrPostprocess.buildDomainPriorMask(vocab, setOf('連', '擊'))
        val vocabSize = vocab.size
        // 3 timesteps:
        // t=0: '連' (0.94)
        // t=1: close tie between Japanese '撃' (0.49) and authentic '擊' (0.45) -> prior MUST rescue '擊'!
        // t=2: strongly confident novel char '龖' (0.92 vs 0.02) -> MUST NOT be blocked!
        val probs = FloatArray(3 * vocabSize) { 0.01f }
        probs[0 * vocabSize + 1] = 0.94f
        probs[1 * vocabSize + 3] = 0.49f
        probs[1 * vocabSize + 2] = 0.45f
        probs[2 * vocabSize + 4] = 0.92f
        probs[2 * vocabSize + 1] = 0.02f

        val (withoutPrior, _) = PaddleOcrPostprocess.ctcGreedyDecode(probs, 3, vocabSize, vocab, blankIndex = 0)
        assertEquals("連撃龖", withoutPrior)

        val (withPrior, conf) = PaddleOcrPostprocess.ctcGreedyDecode(
            output = probs,
            seqLen = 3,
            vocabSize = vocabSize,
            vocab = vocab,
            blankIndex = 0,
            domainPriorMask = mask,
            nonDomainPenalty = 0.80f
        )
        assertEquals("連擊龖", withPrior)
        assertTrue("Unpenalized avg confidence should remain ~0.77, got $conf", conf in 0.70f..0.85f)
    }
}
