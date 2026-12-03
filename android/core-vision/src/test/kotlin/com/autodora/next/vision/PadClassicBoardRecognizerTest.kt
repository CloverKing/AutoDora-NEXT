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

    @Test
    fun autoDetectsFixedStartAndDedimsRemaining29Cells() {
        val baseColors = intArrayOf(
            0xFFE53935.toInt(), // Fire
            0xFF2294EE.toInt(), // Water
            0xFF3FA84A.toInt(), // Wood
            0xFFFAD835.toInt(), // Light
            0xFF8E24AA.toInt(), // Dark
            0xFFEC407A.toInt()  // Heart
        )
        fun dimColor(argb: Int, scale: Float): Int {
            val r = (((argb shr 16) and 0xFF) * scale).toInt().coerceIn(0, 255)
            val g = (((argb shr 8) and 0xFF) * scale).toInt().coerceIn(0, 255)
            val b = ((argb and 0xFF) * scale).toInt().coerceIn(0, 255)
            return (0xFF shl 24) or (r shl 16) or (g shl 8) or b
        }
        val fixedIdx = 2 * 6 + 2 // (2,2)
        val frame = object : VisionFrame {
            override val width: Int = 600
            override val height: Int = 500
            override fun getArgb(x: Int, y: Int): Int {
                val c = (x / 100).coerceIn(0, 5)
                val r = (y / 100).coerceIn(0, 4)
                val idx = r * 6 + c
                val lx = (x % 100) / 100f
                val ly = (y % 100) / 100f
                val base = baseColors[idx % baseColors.size]
                if (idx == fixedIdx) {
                    // Bright cell + white cartoon pointing hand at bottom-center
                    return if (lx in 0.28f..0.72f && ly in 0.56f..0.94f) 0xFFFAFAFA.toInt() else base
                }
                return dimColor(base, 0.32f)
            }
        }
        val rec = PadClassicBoardRecognizer().apply {
            useAiModel = false
            autoDetectFixedStart = true
        }
        val res = rec.recognizeFromFrames(
            frames = listOf(frame),
            geometry = BoardGeometry(0f, 0f, 600f, 500f, cols = 6, rows = 5)
        )
        assertEquals(fixedIdx, rec.lastDetectedFixedStartIdx)
        assertTrue((res.board.tileFlags[fixedIdx] and TileFlagBits.START_ALLOWED) != 0)
        assertEquals(0, res.board.tileFlags[0] and TileFlagBits.START_ALLOWED)
        // Verify dimmed 29 cells were restored to true elements without false blind/jammer
        assertEquals(Element.FIRE, res.board.cellAt(0, 0).element)
        assertEquals(Element.WATER, res.board.cellAt(0, 1).element)
        assertEquals(Element.WOOD, res.board.cellAt(0, 2).element)
        assertEquals(Element.LIGHT, res.board.cellAt(0, 3).element)
        assertEquals(Element.DARK, res.board.cellAt(0, 4).element)
        assertEquals(Element.HEART, res.board.cellAt(0, 5).element)
        assertEquals(0, res.board.cells.count { (it.hazards and HazardBits.PAD_BLIND) != 0 })
    }

    @Test
    fun separatesClassicPadPoisonJammerWaterAndBlindedEnhancedHeart() {
        val frame = object : VisionFrame {
            override val width: Int = 600
            override val height: Int = 500
            override fun getArgb(x: Int, y: Int): Int {
                val c = (x / 100).coerceIn(0, 5)
                val r = (y / 100).coerceIn(0, 4)
                val lx = (x % 100) / 100f
                val ly = (y % 100) / 100f
                return when (r * 6 + c) {
                    0 -> {
                        // Classic P&D Poison: white skull center + dark eyes + 4 purple spikes in corners
                        val dx = lx - 0.5f
                        val dy = ly - 0.5f
                        val d2 = dx * dx + dy * dy
                        when {
                            (lx < 0.25f || lx > 0.75f) && (ly < 0.25f || ly > 0.75f) -> 0xFF9C27B0.toInt()
                            d2 <= 0.05f && ly > 0.48f -> 0xFF1A141E.toInt()
                            d2 <= 0.14f -> 0xFFF2F2F5.toInt()
                            else -> 0xFF7B1FA2.toInt()
                        }
                    }
                    1 -> {
                        // Classic P&D Jammer: dark slate-blue spiky cloud + dark outline/mouth + angry yellow eyes
                        val dx = lx - 0.5f
                        val dy = ly - 0.5f
                        val d2 = dx * dx + dy * dy
                        when {
                            d2 > 0.095f -> 0xFF1D242E.toInt()
                            ly in 0.58f..0.68f && lx in 0.36f..0.64f -> 0xFF181E26.toInt()
                            ly in 0.44f..0.54f && (lx in 0.34f..0.44f || lx in 0.56f..0.66f) -> 0xFFE6C235.toInt()
                            else -> 0xFF3E5063.toInt()
                        }
                    }
                    2 -> 0xFF2896F0.toInt() // Bright Water orb
                    3 -> {
                        // Blinded Enhanced Heart: dark charcoal silhouette + bright yellow '+' at bottom-right
                        if (lx in 0.72f..0.90f && ly in 0.72f..0.90f) 0xFFFFEB3B.toInt() else 0xFF242428.toInt()
                    }
                    else -> 0xFFE53935.toInt()
                }
            }
        }
        val rec = PadClassicBoardRecognizer().apply {
            useAiModel = false
            autoDetectFixedStart = false
        }
        val res = rec.recognizeFromFrames(
            frames = listOf(frame),
            geometry = BoardGeometry(0f, 0f, 600f, 500f, cols = 6, rows = 5)
        )
        assertEquals(Element.POISON, res.board.cellAt(0, 0).element)
        assertEquals(Element.JAMMER, res.board.cellAt(0, 1).element)
        assertEquals(Element.WATER, res.board.cellAt(0, 2).element)
        assertTrue(
            "Blinded Enhanced Heart should carry PAD_BLIND",
            (res.board.cellAt(0, 3).hazards and HazardBits.PAD_BLIND) != 0
        )
    }

    @Test
    fun autoDetectBoardBoundsUses2dOrbGridWithoutUpwardShiftAndRejectsBlankFrame() {
        // Synthetic 720x1600 Classic P&D frame matching real Xiaomi 15 geometry:
        // board x=0..720, y=925..1525 (120px cells), dark HP separator above y=925, dark margin below y=1525
        val orbColors = intArrayOf(
            0xFFE53935.toInt(), 0xFF2196F3.toInt(), 0xFF43A047.toInt(),
            0xFFFDD835.toInt(), 0xFF9C27B0.toInt(), 0xFFEC407A.toInt()
        )
        val boardFrame = object : VisionFrame {
            override val width: Int = 720
            override val height: Int = 1600
            override fun getArgb(x: Int, y: Int): Int {
                if (y < 908) return 0xFF2A3B4C.toInt() // Battle arena / team bar
                if (y < 922) return 0xFF52D17A.toInt() // Classic P&D bright HP bar right above board
                if (y < 925) return 0xFF0A0A0C.toInt() // Thin 3px black separator line right above Row 0
                if (y >= 1525) return 0xFF08080A.toInt() // Bottom black gesture bar margin
                val c = (x / 120).coerceIn(0, 5)
                val r = ((y - 925) / 120).coerceIn(0, 4)
                val cx = c * 120 + 60f
                val cy = 925f + r * 120 + 60f
                val dx = x - cx
                val dy = y - cy
                val dist2 = dx * dx + dy * dy
                // Circular glossy orb (radius 48px -> bottom edge of Row 4 sits at y=1513, NOT 1525!)
                return if (dist2 <= 48f * 48f) {
                    orbColors[(r * 6 + c) % orbColors.size]
                } else {
                    if ((r + c) % 2 == 0) 0xFF2A2118.toInt() else 0xFF1A1410.toInt()
                }
            }
        }
        val rec = PadClassicBoardRecognizer()
        val detected = rec.autoDetectBoardBounds(boardFrame, cols = 6, rows = 5)
        assertNotNull("Valid Classic P&D orb grid must be detected", detected)
        assertEquals("Top Y must lock near true y=925 (not shifted)", 925f, detected!!.topPx, 3.0f)
        assertEquals("Bottom Y must lock near true y=1525 (not bright Row-4 edge y=1513)", 1525f, detected.bottomPx, 3.0f)
        assertEquals(6, detected.cols)
        assertEquals(5, detected.rows)

        // Full-black / non-board frame must cleanly return null so calibrated fallback is used
        val darkFrame = object : VisionFrame {
            override val width: Int = 720
            override val height: Int = 1600
            override fun getArgb(x: Int, y: Int): Int = 0xFF050506.toInt()
        }
        assertNull("Full-black frame must return null", rec.autoDetectBoardBounds(darkFrame, cols = 6, rows = 5))
    }
}
