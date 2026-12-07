package com.autodora.next.vision

import com.autodora.next.model.BoardGeometry
import com.autodora.next.model.Pad0BoardSpec
import kotlin.math.max
import kotlin.math.min
import kotlin.math.sqrt

/**
 * Lightweight, sub-millisecond board grid dimension detector for Puzzle & Dragons 0 and
 * Classic Puzzle & Dragons (`6x5` / `7x6` / `5x4`).
 *
 * Exploits the strong periodic contrast between circular orb centers (high luminance + chroma)
 * and the 4-way corner seams & edge midpoints between adjacent orbs (consistently dark grid
 * background with low variance). Safely defaults to `(6, 5)` on blank/blind/ambiguous frames.
 */
object PadGridSpecDetector {

    private val CANDIDATES: List<Pair<Int, Int>> = listOf(
        6 to 5,
        7 to 6,
        5 to 4
    )

    fun resolveDimensions(
        spec: Pad0BoardSpec,
        frame: VisionFrame?,
        geometryForDims: (cols: Int, rows: Int) -> BoardGeometry?
    ): Pair<Int, Int> = when (spec) {
        Pad0BoardSpec.GRID_6X5 -> 6 to 5
        Pad0BoardSpec.GRID_7X6 -> 7 to 6
        Pad0BoardSpec.GRID_5X4 -> 5 to 4
        Pad0BoardSpec.AUTO -> {
            if (frame == null || frame.width < 120 || frame.height < 120) {
                6 to 5
            } else {
                detectAutoDimensions(frame, geometryForDims)
            }
        }
    }

    fun detectAutoDimensions(
        frame: VisionFrame,
        geometryForDims: (cols: Int, rows: Int) -> BoardGeometry?
    ): Pair<Int, Int> {
        var bestDims = 6 to 5
        var bestScore = Float.NEGATIVE_INFINITY
        var score6x5 = Float.NEGATIVE_INFINITY

        for ((cols, rows) in CANDIDATES) {
            val geom = geometryForDims(cols, rows) ?: continue
            if (geom.cellWidth < 12f || geom.cellHeight < 12f) continue
            val rawScore = scoreGridAlignment(frame, geom)
            if (cols == 6 && rows == 5) {
                score6x5 = rawScore
            }
            // Small conservative prior toward standard 6x5 so ambiguous/blind screens never mis-fire.
            val biasedScore = if (cols == 6 && rows == 5) rawScore + 0.025f else rawScore
            if (biasedScore > bestScore) {
                bestScore = biasedScore
                bestDims = cols to rows
            }
        }

        // If best candidate has negligible orb-vs-seam contrast (e.g. menu or full-black screen), stay on 6x5.
        val rawBest = if (bestDims == (6 to 5)) score6x5 else bestScore
        if (rawBest < 0.035f) return 6 to 5
        return bestDims
    }

    fun scoreGridAlignment(frame: VisionFrame, geom: BoardGeometry): Float {
        val w = frame.width
        val h = frame.height
        val cols = geom.cols
        val rows = geom.rows
        if (cols < 3 || rows < 3 || w <= 0 || h <= 0) return Float.NEGATIVE_INFINITY

        fun pixelEnergy(fx: Float, fy: Float): Float {
            val x = fx.toInt().coerceIn(0, w - 1)
            val y = fy.toInt().coerceIn(0, h - 1)
            val px = frame.getArgb(x, y)
            val r = ((px ushr 16) and 0xFF) / 255f
            val g = ((px ushr 8) and 0xFF) / 255f
            val b = (px and 0xFF) / 255f
            val mx = max(r, max(g, b))
            val mn = min(r, min(g, b))
            val luma = (r + g + b) / 3f
            val chroma = mx - mn
            return 0.55f * luma + 0.45f * chroma
        }

        // 1. Orb center energy (5-point inner cross at ±10% cell radius)
        val dx = geom.cellWidth * 0.10f
        val dy = geom.cellHeight * 0.10f
        var centerSum = 0f
        var centerCnt = 0
        for (r in 0 until rows) {
            val cy = geom.topPx + (r + 0.5f) * geom.cellHeight
            for (c in 0 until cols) {
                val cx = geom.leftPx + (c + 0.5f) * geom.cellWidth
                val e = (
                    pixelEnergy(cx, cy) +
                        pixelEnergy(cx - dx, cy) +
                        pixelEnergy(cx + dx, cy) +
                        pixelEnergy(cx, cy - dy) +
                        pixelEnergy(cx, cy + dy)
                    ) * 0.2f
                centerSum += e
                centerCnt++
            }
        }
        val meanCenter = if (centerCnt > 0) centerSum / centerCnt else 0f

        // 2. Internal 4-way corner intersection energy & variance (true corners sit cleanly in dark gaps!)
        var cornerSum = 0f
        var cornerSqSum = 0f
        var cornerCnt = 0
        for (r in 1 until rows) {
            val y = geom.topPx + r * geom.cellHeight
            for (c in 1 until cols) {
                val x = geom.leftPx + c * geom.cellWidth
                val e = pixelEnergy(x, y)
                cornerSum += e
                cornerSqSum += e * e
                cornerCnt++
            }
        }
        val meanCorner = if (cornerCnt > 0) cornerSum / cornerCnt else 0f
        val cornerVar = if (cornerCnt > 1) {
            (cornerSqSum / cornerCnt - meanCorner * meanCorner).coerceAtLeast(0f)
        } else {
            0f
        }
        val cornerStd = sqrt(cornerVar)

        // 3. Edge seam midpoints (vertical & horizontal seams between orbs)
        var seamSum = 0f
        var seamCnt = 0
        for (r in 0 until rows) {
            val cy = geom.topPx + (r + 0.5f) * geom.cellHeight
            for (c in 1 until cols) {
                val sx = geom.leftPx + c * geom.cellWidth
                seamSum += pixelEnergy(sx, cy)
                seamCnt++
            }
        }
        for (r in 1 until rows) {
            val sy = geom.topPx + r * geom.cellHeight
            for (c in 0 until cols) {
                val cx = geom.leftPx + (c + 0.5f) * geom.cellWidth
                seamSum += pixelEnergy(cx, sy)
                seamCnt++
            }
        }
        val meanSeam = if (seamCnt > 0) seamSum / seamCnt else 0f

        return (meanCenter - meanCorner) + 0.35f * (meanCenter - meanSeam) - 0.30f * cornerStd
    }
}
