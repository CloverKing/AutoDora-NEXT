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
}
