package com.autodora.next.touch.shizuku

import com.autodora.next.touch.ScreenPoint
import com.autodora.next.touch.StrokeSegment
import kotlin.math.hypot
import kotlin.math.roundToLong

data class SampledTrajectory(
    val xs: FloatArray,
    val ys: FloatArray,
    val timestampsMs: LongArray
) {
    val pointCount: Int get() = xs.size
    val totalDurationMs: Long get() = if (timestampsMs.isEmpty()) 0L else timestampsMs.last()
}

/**
 * Pure-math 120 Hz (`8ms` tick) arc-length trajectory sampler converting [StrokeSegment] lists
 * into dense continuous `(x, y, tMs)` streams for single-call Shizuku hardware-deviceId injection.
 *
 * Preserves exact per-segment timing (start grab holds, Character Orb pulls, brisk 45° diagonal
 * crossings, orthogonal runs, roulette holds, and final settle holds) with ZERO inter-segment IPC gaps.
 */
object ShizukuTrajectorySampler {

    const val DEFAULT_SAMPLE_INTERVAL_MS = 8L

    fun sampleSegments(
        segments: List<StrokeSegment>,
        sampleIntervalMs: Long = DEFAULT_SAMPLE_INTERVAL_MS
    ): SampledTrajectory {
        if (segments.isEmpty()) {
            return SampledTrajectory(FloatArray(0), FloatArray(0), LongArray(0))
        }
        val interval = sampleIntervalMs.coerceIn(4L, 24L)
        val estSamples = (segments.sumOf { (it.durationMs / interval).toInt() + 2 }).coerceAtLeast(8)
        val xs = ArrayList<Float>(estSamples)
        val ys = ArrayList<Float>(estSamples)
        val ts = ArrayList<Long>(estSamples)

        val firstNonEmpty = segments.firstOrNull { it.points.isNotEmpty() }
            ?: return SampledTrajectory(FloatArray(0), FloatArray(0), LongArray(0))
        val p0 = firstNonEmpty.points.first()
        xs.add(p0.x)
        ys.add(p0.y)
        ts.add(0L)

        var elapsedMs = 0L
        for (seg in segments) {
            val pts = seg.points
            if (pts.isEmpty()) continue
            val durMs = seg.durationMs.coerceAtLeast(1L)
            val steps = ((durMs + interval - 1L) / interval).coerceAtLeast(1L).toInt()

            if (pts.size == 1) {
                val pt = pts[0]
                for (k in 1..steps) {
                    val t = elapsedMs + ((durMs * k.toDouble()) / steps.toDouble()).roundToLong()
                    xs.add(pt.x)
                    ys.add(pt.y)
                    ts.add(t)
                }
                elapsedMs += durMs
                continue
            }

            // Compute cumulative arc length along segment polyline
            val cumDist = DoubleArray(pts.size)
            for (i in 1 until pts.size) {
                val dx = (pts[i].x - pts[i - 1].x).toDouble()
                val dy = (pts[i].y - pts[i - 1].y).toDouble()
                cumDist[i] = cumDist[i - 1] + hypot(dx, dy)
            }
            val totalLen = cumDist.last()

            var edgeIdx = 0
            for (k in 1..steps) {
                val frac = (k.toDouble() / steps.toDouble()).coerceIn(0.0, 1.0)
                val t = elapsedMs + (durMs * frac).roundToLong()
                if (totalLen < 1e-4) {
                    val endPt = pts.last()
                    val startPt = pts.first()
                    xs.add((startPt.x + (endPt.x - startPt.x) * frac).toFloat())
                    ys.add((startPt.y + (endPt.y - startPt.y) * frac).toFloat())
                    ts.add(t)
                } else {
                    val targetDist = totalLen * frac
                    while (edgeIdx < pts.lastIndex - 1 && cumDist[edgeIdx + 1] < targetDist) {
                        edgeIdx++
                    }
                    val d0 = cumDist[edgeIdx]
                    val d1 = cumDist[edgeIdx + 1]
                    val edgeLen = (d1 - d0)
                    val localFrac = if (edgeLen > 1e-6) ((targetDist - d0) / edgeLen).coerceIn(0.0, 1.0) else 1.0
                    val a = pts[edgeIdx]
                    val b = pts[edgeIdx + 1]
                    xs.add((a.x + (b.x - a.x) * localFrac).toFloat())
                    ys.add((a.y + (b.y - a.y) * localFrac).toFloat())
                    ts.add(t)
                }
            }
            elapsedMs += durMs
        }

        return SampledTrajectory(
            xs = xs.toFloatArray(),
            ys = ys.toFloatArray(),
            timestampsMs = ts.toLongArray()
        )
    }

    fun sampleTap(
        x: Float,
        y: Float,
        holdMs: Long = 36L,
        sampleIntervalMs: Long = DEFAULT_SAMPLE_INTERVAL_MS,
        driftPx: Float = 0.5f
    ): SampledTrajectory {
        val sx = x.coerceAtLeast(1f)
        val sy = y.coerceAtLeast(1f)
        val drift = driftPx.coerceIn(0.5f, 10f)
        val seg = StrokeSegment(
            points = listOf(ScreenPoint(sx, sy), ScreenPoint(sx + drift, sy)),
            durationMs = holdMs.coerceIn(16L, 2000L),
            willContinue = false
        )
        return sampleSegments(listOf(seg), sampleIntervalMs)
    }

    fun sampleSwipe(
        x1: Float,
        y1: Float,
        x2: Float,
        y2: Float,
        durationMs: Long = 260L,
        sampleIntervalMs: Long = DEFAULT_SAMPLE_INTERVAL_MS
    ): SampledTrajectory {
        val seg = StrokeSegment(
            points = listOf(
                ScreenPoint(x1.coerceAtLeast(1f), y1.coerceAtLeast(1f)),
                ScreenPoint(x2.coerceAtLeast(1f), y2.coerceAtLeast(1f))
            ),
            durationMs = durationMs.coerceIn(32L, 2000L),
            willContinue = false
        )
        return sampleSegments(listOf(seg), sampleIntervalMs)
    }
}
