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

    @Test
    fun distinguishesSuperBlindFromNormalBlindAndDetectsSkullPoisonVsDark() {
        // Synthetic 600x500 (6x5, 100x100 cell) frame reproducing exact real Xiaomi 15 P&D 0 geometry:
        //  - Cell (0,0): Normal Blind (pure pitch-black silhouette)
        //  - Cell (0,1): Super Blind (pitch-black ring + grey sunglasses core + centered bright red countdown '1')
        //  - Cell (0,2): Poison Orb (4-corner purple horns + bright white skull ring + dark eye sockets)
        //  - Cell (0,3): Regular circular glossy Dark Orb (neutral corners + saturated purple fill, zero eyes)
        val frame = object : VisionFrame {
            override val width: Int = 600
            override val height: Int = 500
            override fun getArgb(x: Int, y: Int): Int {
                val c = (x / 100).coerceIn(0, 5)
                val r = (y / 100).coerceIn(0, 4)
                val nx = (x - (c * 100 + 50)) / 100f
                val ny = (y - (r * 100 + 50)) / 100f
                val rad = kotlin.math.hypot(nx.toDouble(), ny.toDouble()).toFloat()
                if (r == 0 && c == 0) {
                    // Normal Blind: pitch-black circle
                    return if (rad <= 0.44f) 0xFF040406.toInt() else 0xFF343844.toInt()
                }
                if (r == 0 && c == 1) {
                    // Super Blind: pitch-black circle + grey sunglasses halo + centered bright red '1'
                    if (kotlin.math.abs(nx) <= 0.04f && ny in -0.22f..0.06f) return 0xFFE51010.toInt()
                    if (rad <= 0.18f) return 0xFF38383C.toInt()
                    return if (rad <= 0.44f) 0xFF060608.toInt() else 0xFF343844.toInt()
                }
                if (r == 0 && c == 2) {
                    // Real P&D 0 Poison orb: 4 sharp purple corners + white skull ring + dark eye sockets
                    val inCorner = kotlin.math.abs(nx) >= 0.30f && kotlin.math.abs(ny) >= 0.30f &&
                        kotlin.math.abs(nx) <= 0.45f && kotlin.math.abs(ny) <= 0.45f
                    if (inCorner) return 0xFFA530C8.toInt()
                    // Two dark purple-black eye sockets + dark skull outline matching real P&D 0 Poison sprite
                    val leftEye = kotlin.math.hypot((nx + 0.15).toDouble(), (ny + 0.16).toDouble()) < 0.11
                    val rightEye = kotlin.math.hypot((nx - 0.15).toDouble(), (ny + 0.16).toDouble()) < 0.11
                    if (leftEye || rightEye || rad in 0.29f..0.32f) return 0xFF1A0A22.toInt()
                    if (rad < 0.29f) return 0xFFF2F2F8.toInt()
                    if (rad <= 0.38f) return 0xFFA530C8.toInt()
                    return 0xFF343844.toInt()
                }
                if (r == 0 && c == 3) {
                    // Regular circular glossy Dark orb (radius <= 0.42 -> neutral grey corners!)
                    return if (rad <= 0.42f) 0xFF9E34C8.toInt() else 0xFF343844.toInt()
                }
                return 0xFF1E88E5.toInt() // Water elsewhere
            }
        }
        val geom = BoardGeometry(0f, 0f, 600f, 500f, cols = 6, rows = 5)
        val res = Pad0BoardRecognizer().recognizeFromFrames(listOf(frame), geom)

        // (0,0) = Normal Blind (sweepable PAD_BLIND, NOT PAD_SUPER_BLIND)
        val c00 = res.board.cellAt(0, 0)
        assertEquals(Element.HIDDEN, c00.element)
        assertTrue((c00.hazards and HazardBits.PAD_BLIND) != 0)
        assertEquals(0, c00.hazards and HazardBits.PAD_SUPER_BLIND)

        // (0,1) = Super Blind (PAD_SUPER_BLIND, NOT sweepable PAD_BLIND, NO THORN!)
        val c01 = res.board.cellAt(0, 1)
        assertEquals(Element.HIDDEN, c01.element)
        assertTrue((c01.hazards and HazardBits.PAD_SUPER_BLIND) != 0)
        assertEquals(0, c01.hazards and HazardBits.PAD_BLIND)
        assertEquals(0, c01.hazards and HazardBits.THORN)

        // (0,2) = Poison orb (NOT misclassified as Dark!)
        val c02 = res.board.cellAt(0, 2)
        assertEquals(Element.POISON, c02.element)

        // (0,3) = Regular Dark orb (NOT misclassified as Poison!)
        val c03 = res.board.cellAt(0, 3)
        assertEquals(Element.DARK, c03.element)

        // Sweep trigger only counts Normal Blind (1 cell here), NEVER Super Blind!
        assertEquals(1, Pad0BlindSweepPlanner.countBlindCells(res.board))
        assertFalse(Pad0BlindSweepPlanner.shouldTriggerBlindSweep(res.board, Pad0BlindBoardMode.AUTO_SWEEP_AND_SOLVE))
    }
}
