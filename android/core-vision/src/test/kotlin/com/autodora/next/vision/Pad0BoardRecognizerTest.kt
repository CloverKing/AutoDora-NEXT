package com.autodora.next.vision

import com.autodora.next.model.*
import org.junit.Assert.*
import org.junit.Test

class Pad0BoardRecognizerTest {

    private class SolidGridFrame(
        override val width: Int,
        override val height: Int,
        private val cellArgb: IntArray,
        private val cols: Int = 6,
        private val rows: Int = 5
    ) : VisionFrame {
        override fun getArgb(x: Int, y: Int): Int {
            val c = (x * cols / width).coerceIn(0, cols - 1)
            val r = (y * rows / height).coerceIn(0, rows - 1)
            return cellArgb[r * cols + c]
        }
    }

    @Test
    fun recognizesBasicColorsJammerAndRouletteCycle() {
        val colorMap = intArrayOf(
            0xFFE53935.toInt(), // Fire
            0xFF1E88E5.toInt(), // Water
            0xFF43A047.toInt(), // Wood
            0xFFFDD835.toInt(), // Light
            0xFF8E24AA.toInt(), // Dark
            0xFFEC407A.toInt(), // Heart
            0xFF787878.toInt()  // Jammer (neutral grey)
        )
        val grid1 = IntArray(30) { idx -> colorMap[idx % colorMap.size] }
        val grid2 = grid1.clone().also { it[14] = 0xFF1E88E5.toInt() } // Cell (2,2) changes Fire -> Water
        val grid3 = grid1.clone().also { it[14] = 0xFF43A047.toInt() } // Cell (2,2) changes Water -> Wood

        val geom = BoardGeometry(0f, 0f, 600f, 500f, cols = 6, rows = 5)
        val recognizer = Pad0BoardRecognizer()
        val res = recognizer.recognizeFromFrames(
            frames = listOf(
                SolidGridFrame(600, 500, grid1),
                SolidGridFrame(600, 500, grid2),
                SolidGridFrame(600, 500, grid3)
            ),
            geometry = geom,
            frameTimestampsMs = listOf(1000L, 1950L, 2900L)
        )

        assertEquals(Element.FIRE, res.board.cellAt(0, 0).element)
        assertEquals(Element.WATER, res.board.cellAt(0, 1).element)
        assertEquals(Element.WOOD, res.board.cellAt(0, 2).element)
        assertEquals(Element.LIGHT, res.board.cellAt(0, 3).element)
        assertEquals(Element.DARK, res.board.cellAt(0, 4).element)
        assertEquals(Element.HEART, res.board.cellAt(0, 5).element)
        assertEquals(Element.JAMMER, res.board.cellAt(1, 0).element)

        // Multi-frame Roulette detection at (2, 2)
        assertTrue((res.board.tileFlags[14] and TileFlagBits.PAD_ROULETTE) != 0)
        assertEquals(1, res.board.rouletteSpecs.size)
        assertEquals(2, res.board.rouletteSpecs[0].row)
        assertEquals(2, res.board.rouletteSpecs[0].col)
        assertTrue(res.board.rouletteSpecs[0].periodMs in 700L..1200L)
    }

    @Test
    fun routerIsolatesTosAndPad0Recognizers() {
        val pad0 = Pad0BoardRecognizer()
        val tos = CvBoardRecognizer()
        val router = GameRecognizerRouter(tosRecognizer = tos, pad0Recognizer = pad0)
        assertSame(tos, router.forGame(GameProfile.TOS))
        assertSame(pad0, router.forGame(GameProfile.PAD0))
    }

    @Test
    fun autoDetectBoardBoundsLocksOntoPad0OuterFrame() {
        // Synthetic 576x1280 frame matching real P&D 0 layout (white border around L=2..573, T=802..1276)
        val frame = object : VisionFrame {
            override val width: Int = 576
            override val height: Int = 1280
            override fun getArgb(x: Int, y: Int): Int {
                val onBorder = (y in 802..804 && x in 2..573) ||
                    (y in 1274..1276 && x in 2..573) ||
                    (x in 1..3 && y in 802..1276) ||
                    (x in 572..574 && y in 802..1276)
                return if (onBorder) 0xFFFFFFFF.toInt() else 0xFF282828.toInt()
            }
        }
        val geom = Pad0BoardRecognizer().autoDetectBoardBounds(frame, cols = 6, rows = 5)
        assertNotNull("Should detect P&D 0 board outer frame", geom)
        assertTrue("leftPx=${geom!!.leftPx}", geom.leftPx in 4f..16f)
        assertTrue("rightPx=${geom.rightPx}", geom.rightPx in 560f..572f)
        assertTrue("topPx=${geom.topPx}", geom.topPx in 796f..812f)
        assertTrue("bottomPx=${geom.bottomPx}", geom.bottomPx in 1266f..1276f)
    }

    @Test
    fun onnxCellVectorDecodingAndThresholdParsing() {
        val raw = FloatArray(Pad0OrbNetSchema.OUTPUT_DIM) { 0.01f }
        raw[Pad0OrbNetSchema.OFFSET_IS_BOARD] = 0.99f
        // Element index 9 = BOMB
        raw[Pad0OrbNetSchema.OFFSET_ELEMENT + 9] = 0.94f
        // Flags: LOCKED (2) + THORN (4) + ROULETTE (7)
        raw[Pad0OrbNetSchema.OFFSET_FLAGS + Pad0OrbNetSchema.FLAG_IDX_LOCKED] = 0.88f
        raw[Pad0OrbNetSchema.OFFSET_FLAGS + Pad0OrbNetSchema.FLAG_IDX_THORN] = 0.85f
        raw[Pad0OrbNetSchema.OFFSET_FLAGS + Pad0OrbNetSchema.FLAG_IDX_ROULETTE] = 0.91f

        val pred = Pad0BoardOnnxClassifier.decodeCellVector(raw)
        assertEquals(Element.BOMB, pred.element)
        assertEquals(0.94f, pred.elementConfidence, 1e-4f)

        val metaJson = """
            {
              "is_board_threshold": 0.55,
              "flag_thresholds": {
                "ENHANCED": 0.70,
                "MINUS": 0.75,
                "LOCKED": 0.72,
                "BLIND": 0.68,
                "THORN": 0.78,
                "CLOUD": 0.70,
                "TAPE": 0.65,
                "ROULETTE": 0.74
              }
            }
        """.trimIndent()
        val th = Pad0BoardOnnxClassifier.parseThresholdsJson(metaJson)
        assertEquals(0.55f, th.isBoardMinProb, 1e-4f)
        assertEquals(Variant.NORMAL, pred.toVariant(th))
        val haz = pred.toHazardBits(th)
        assertTrue((haz and HazardBits.PAD_LOCKED) != 0)
        assertTrue((haz and HazardBits.THORN) != 0)
        assertEquals(0, haz and HazardBits.PAD_MINUS)
        val tf = pred.toTileFlags(th)
        assertTrue((tf and TileFlagBits.PAD_ROULETTE) != 0)
        assertEquals(0, tf and TileFlagBits.PAD_TAPE)
    }

    @Test
    fun detectsFullBlackBlindBoardWithoutConfusingNormalColors() {
        // 30/30 pitch-black Normal Blind board matching real P&D 0 dark silhouette frames
        val blackGrid = IntArray(30) { 0xFF050507.toInt() }
        val geom = BoardGeometry(0f, 0f, 600f, 500f, cols = 6, rows = 5)
        val recognizer = Pad0BoardRecognizer()
        val blindRes = recognizer.recognizeFromFrames(
            frames = listOf(SolidGridFrame(600, 500, blackGrid)),
            geometry = geom
        )
        assertEquals(30, Pad0BlindSweepPlanner.countBlindCells(blindRes.board))
        for (cell in blindRes.board.cells) {
            assertEquals(Element.HIDDEN, cell.element)
            assertTrue((cell.hazards and HazardBits.PAD_BLIND) != 0)
        }

        // Mixed board: row 0 pitch-black blind, rows 1..4 vivid Fire/Water/Wood/Dark/Heart
        val mixedGrid = IntArray(30) { idx ->
            if (idx < 6) 0xFF060608.toInt() else when (idx % 5) {
                0 -> 0xFFE53935.toInt()
                1 -> 0xFF1E88E5.toInt()
                2 -> 0xFF43A047.toInt()
                3 -> 0xFF8E24AA.toInt()
                else -> 0xFFEC407A.toInt()
            }
        }
        val mixedRes = recognizer.recognizeFromFrames(
            frames = listOf(SolidGridFrame(600, 500, mixedGrid)),
            geometry = geom
        )
        assertEquals(6, Pad0BlindSweepPlanner.countBlindCells(mixedRes.board))
        assertTrue(Pad0BlindSweepPlanner.shouldTriggerBlindSweep(mixedRes.board, Pad0BlindBoardMode.AUTO_SWEEP_AND_SOLVE))
    }
}
