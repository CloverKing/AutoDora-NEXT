package com.autodora.next.vision

import com.autodora.next.model.*
import org.junit.Assert.*
import org.junit.Test

class PadClassicBoardRecognizerTest {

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
    fun routerStrictlyIsolatesTosPad0AndPadClassic() {
        val tos = CvBoardRecognizer()
        val pad0 = Pad0BoardRecognizer()
        val padClassic = PadClassicBoardRecognizer()
        val router = GameRecognizerRouter(
            tosRecognizer = tos,
            pad0Recognizer = pad0,
            padClassicRecognizer = padClassic
        )
        assertSame(tos, router.forGame(GameProfile.TOS))
        assertSame(pad0, router.forGame(GameProfile.PAD0))
        assertSame(padClassic, router.forGame(GameProfile.PAD_CLASSIC))
    }

    @Test
    fun onnx25DimDecodingThresholdsAndAutoUnmatchableInferenceWork() {
        assertEquals(25, PadClassicOrbNetSchema.OUTPUT_DIM)
        assertEquals(12, PadClassicOrbNetSchema.NUM_FLAGS)

        // Nail + Locked Fire orb
        val nailRow = FloatArray(PadClassicOrbNetSchema.OUTPUT_DIM) { 0.02f }
        nailRow[PadClassicOrbNetSchema.OFFSET_IS_BOARD] = 0.99f
        nailRow[PadClassicOrbNetSchema.OFFSET_ELEMENT + 1] = 0.95f // FIRE
        nailRow[PadClassicOrbNetSchema.OFFSET_FLAGS + PadClassicOrbNetSchema.FLAG_IDX_NAIL] = 0.89f
        nailRow[PadClassicOrbNetSchema.OFFSET_FLAGS + PadClassicOrbNetSchema.FLAG_IDX_LOCKED] = 0.84f
        nailRow[PadClassicOrbNetSchema.OFFSET_FLAGS + PadClassicOrbNetSchema.FLAG_IDX_UNMATCHABLE] = 0.91f

        // ComboDrop + SuperBlind + Roulette Water orb
        val edamameRow = FloatArray(PadClassicOrbNetSchema.OUTPUT_DIM) { 0.02f }
        edamameRow[PadClassicOrbNetSchema.OFFSET_IS_BOARD] = 0.98f
        edamameRow[PadClassicOrbNetSchema.OFFSET_ELEMENT + 0] = 0.92f // WATER
        edamameRow[PadClassicOrbNetSchema.OFFSET_FLAGS + PadClassicOrbNetSchema.FLAG_IDX_COMBO_DROP] = 0.88f
        edamameRow[PadClassicOrbNetSchema.OFFSET_FLAGS + PadClassicOrbNetSchema.FLAG_IDX_SUPER_BLIND] = 0.86f
        edamameRow[PadClassicOrbNetSchema.OFFSET_FLAGS + PadClassicOrbNetSchema.FLAG_IDX_ROULETTE] = 0.83f

        val metaJson = """
            {
              "is_board_threshold": 0.52,
              "flag_thresholds": {
                "ENHANCED": 0.70,
                "MINUS": 0.72,
                "LOCKED": 0.74,
                "BLIND": 0.70,
                "SUPER_BLIND": 0.70,
                "THORN": 0.75,
                "NAIL": 0.75,
                "COMBO_DROP": 0.75,
                "UNMATCHABLE": 0.75,
                "CLOUD": 0.70,
                "TAPE": 0.70,
                "ROULETTE": 0.70
              }
            }
        """.trimIndent()
        val th = PadClassicBoardOnnxClassifier.parseThresholdsJson(metaJson)
        assertEquals(0.52f, th.isBoardMinProb, 1e-4f)

        val pNail = PadClassicBoardOnnxClassifier.decodeCellVector(nailRow)
        assertEquals(Element.FIRE, pNail.element)
        assertEquals(Variant.NAIL, pNail.toVariant(th))
        assertTrue((pNail.toHazardBits(th) and HazardBits.PAD_LOCKED) != 0)
        assertTrue(pNail.isUnmatchableFlag(th))

        val pEdamame = PadClassicBoardOnnxClassifier.decodeCellVector(edamameRow)
        assertEquals(Element.WATER, pEdamame.element)
        assertEquals(Variant.COMBO_DROP, pEdamame.toVariant(th))
        assertTrue((pEdamame.toHazardBits(th) and HazardBits.PAD_SUPER_BLIND) != 0)
        assertEquals(0, pEdamame.toHazardBits(th) and HazardBits.PAD_BLIND)
        assertTrue((pEdamame.toTileFlags(th) and TileFlagBits.PAD_ROULETTE) != 0)

        // 3 Fire cells (2 marked Unmatchable >= 50% & >= 2) + 2 Water cells (0 marked) -> only Fire bit set!
        val normalFireRow = FloatArray(PadClassicOrbNetSchema.OUTPUT_DIM) { 0.01f }.apply {
            this[PadClassicOrbNetSchema.OFFSET_IS_BOARD] = 0.99f
            this[PadClassicOrbNetSchema.OFFSET_ELEMENT + 1] = 0.96f
        }
        val preds = listOf(pNail, pNail, PadClassicBoardOnnxClassifier.decodeCellVector(normalFireRow), pEdamame, pEdamame)
        val mask = PadClassicBoardOnnxClassifier.inferUnmatchableElementsMask(preds, th)
        assertEquals(1 shl Element.FIRE.code, mask)
    }

    @Test
    fun detectsColorsRouletteAndSixSlotSkillReadyGlow() {
        val colorMap = intArrayOf(
            0xFFE53935.toInt(), // Fire
            0xFF1E88E5.toInt(), // Water
            0xFF43A047.toInt(), // Wood
            0xFFFDD835.toInt(), // Light
            0xFF8E24AA.toInt(), // Dark
            0xFFEC407A.toInt(), // Heart
            0xFF787878.toInt()  // Jammer
        )
        val grid1 = IntArray(30) { idx -> colorMap[idx % colorMap.size] }
        val grid2 = grid1.clone().also { it[7] = 0xFF1E88E5.toInt() } // Cell (1,1) changes
        val geom = BoardGeometry(0f, 300f, 600f, 800f, cols = 6, rows = 5)
        val rec = PadClassicBoardRecognizer()

        val res = rec.recognizeFromFrames(
            frames = listOf(
                SolidGridFrame(600, 500, grid1),
                SolidGridFrame(600, 500, grid2)
            ),
            geometry = BoardGeometry(0f, 0f, 600f, 500f, cols = 6, rows = 5),
            frameTimestampsMs = listOf(1000L, 1900L)
        )
        assertEquals(Element.FIRE, res.board.cellAt(0, 0).element)
        assertEquals(Element.WATER, res.board.cellAt(0, 1).element)
        assertEquals(Element.WOOD, res.board.cellAt(0, 2).element)
        assertEquals(Element.LIGHT, res.board.cellAt(0, 3).element)
        assertEquals(Element.DARK, res.board.cellAt(0, 4).element)
        assertEquals(Element.HEART, res.board.cellAt(0, 5).element)
        assertTrue((res.board.tileFlags[7] and TileFlagBits.PAD_ROULETTE) != 0)
        assertEquals(1, res.board.rouletteSpecs.size)

        // 6-slot team bar above topPx=300: Leader (slot 0) and Helper (slot 5) glowing bright gold!
        val teamFrame = object : VisionFrame {
            override val width: Int = 600
            override val height: Int = 900
            override fun getArgb(x: Int, y: Int): Int {
                val slot = (x / 100).coerceIn(0, 5)
                if (y in 150..260 && (slot == 0 || slot == 5)) {
                    return 0xFFFFEE58.toInt() // Bright ready glow
                }
                return 0xFF1E222A.toInt() // Dim unready portrait
            }
        }
        val ready = rec.detectReadySkillSlots(teamFrame, geom)
        assertEquals(6, ready.size)
        assertTrue("Leader slot 0 should be ready", ready[0])
        assertFalse(ready[1])
        assertFalse(ready[2])
        assertFalse(ready[3])
        assertFalse(ready[4])
        assertTrue("Helper slot 5 should be ready", ready[5])
    }
}
