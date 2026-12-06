package com.autodora.next.vision

import com.autodora.next.model.BoardGeometry
import com.autodora.next.model.Pad0BoardSpec
import org.junit.Assert.assertEquals
import org.junit.Test
import kotlin.math.hypot

class PadGridSpecDetectorTest {

    private class SyntheticOrbBoardFrame(
        override val width: Int,
        override val height: Int,
        private val boardLeft: Float,
        private val boardTop: Float,
        private val boardRight: Float,
        private val boardBottom: Float,
        private val trueCols: Int,
        private val trueRows: Int,
        private val blank: Boolean = false
    ) : VisionFrame {
        private val palette = intArrayOf(
            0xFF1E88E5.toInt(), // Water
            0xFFE53935.toInt(), // Fire
            0xFF43A047.toInt(), // Wood
            0xFFFDD835.toInt(), // Light
            0xFF8E24AA.toInt(), // Dark
            0xFFEC407A.toInt()  // Heart
        )

        override fun getArgb(x: Int, y: Int): Int {
            if (blank) return 0xFF121212.toInt()
            if (x < boardLeft || x >= boardRight || y < boardTop || y >= boardBottom) {
                return 0xFF101216.toInt()
            }
            val cellW = (boardRight - boardLeft) / trueCols.toFloat()
            val cellH = (boardBottom - boardTop) / trueRows.toFloat()
            val c = ((x - boardLeft) / cellW).toInt().coerceIn(0, trueCols - 1)
            val r = ((y - boardTop) / cellH).toInt().coerceIn(0, trueRows - 1)
            val cx = boardLeft + (c + 0.5f) * cellW
            val cy = boardTop + (r + 0.5f) * cellH
            val dist = hypot((x - cx) / (cellW * 0.5f), (y - cy) / (cellH * 0.5f))
            // Circular glossy orb (radius <= 0.78) sitting on a dark checkerboard tile background
            return if (dist <= 0.78f) {
                palette[(r * trueCols + c) % palette.size]
            } else {
                if ((r + c) % 2 == 0) 0xFF1C1612.toInt() else 0xFF261E18.toInt()
            }
        }
    }

    private fun buildCandidateGeom(
        left: Float,
        right: Float,
        bottom: Float,
        cols: Int,
        rows: Int
    ): BoardGeometry {
        val bw = right - left
        val bh = bw * (rows.toFloat() / cols.toFloat())
        return BoardGeometry(
            leftPx = left,
            topPx = bottom - bh,
            rightPx = right,
            bottomPx = bottom,
            cols = cols,
            rows = rows
        )
    }

    @Test
    fun autoDetects6x5And7x6And5x4BoardsAccurately() {
        val w = 1080
        val h = 2340
        val left = 12f
        val right = 1068f
        val bottom = 2230f

        for ((trueCols, trueRows) in listOf(6 to 5, 7 to 6, 5 to 4)) {
            val trueGeom = buildCandidateGeom(left, right, bottom, trueCols, trueRows)
            val frame = SyntheticOrbBoardFrame(
                width = w,
                height = h,
                boardLeft = trueGeom.leftPx,
                boardTop = trueGeom.topPx,
                boardRight = trueGeom.rightPx,
                boardBottom = trueGeom.bottomPx,
                trueCols = trueCols,
                trueRows = trueRows
            )
            val detected = PadGridSpecDetector.resolveDimensions(Pad0BoardSpec.AUTO, frame) { c, r ->
                buildCandidateGeom(left, right, bottom, c, r)
            }
            assertEquals("Expected ${trueCols}x${trueRows}", trueCols to trueRows, detected)
        }
    }

    @Test
    fun blankOrExplicitBoardSpecBehavesSafely() {
        val blankFrame = SyntheticOrbBoardFrame(1080, 2340, 12f, 1350f, 1068f, 2230f, 7, 6, blank = true)
        val fallback = PadGridSpecDetector.resolveDimensions(Pad0BoardSpec.AUTO, blankFrame) { c, r ->
            buildCandidateGeom(12f, 1068f, 2230f, c, r)
        }
        assertEquals(6 to 5, fallback)

        val locked76 = PadGridSpecDetector.resolveDimensions(Pad0BoardSpec.GRID_7X6, blankFrame) { c, r ->
            buildCandidateGeom(12f, 1068f, 2230f, c, r)
        }
        assertEquals(7 to 6, locked76)
    }
}
