package com.autodora.next.touch

import com.autodora.next.model.*
import kotlinx.coroutines.delay
import kotlin.math.abs
import kotlin.math.sign

/**
 * High-order P&D 0 Roulette Extraction Gesture Builder & Executor.
 *
 * Builds continuous `willContinue = true` [StrokeSegment] sequences that:
 *  1. Press & hold on the Roulette cell (chunked into <=420ms micro-heartbeat holds so Android
 *     AccessibilityService never times out or drops the stroke),
 *  2. Pull the desired target color out to the planned stash cell at the exact cycle window,
 *  3. Seamlessly bridge into the main C++20 [SolutionPath] without lifting the finger!
 */
object Pad0RouletteExecutor {

    private const val MAX_HOLD_CHUNK_MS = 420L

    fun buildExtractionAndSolveSegments(
        plan: RouletteExtractionPlan,
        mainSolution: SolutionPath,
        geometry: BoardGeometry,
        config: SwipeConfig
    ): List<StrokeSegment> {
        if (plan.steps.isEmpty()) {
            return PathInterpolator.buildSegments(mainSolution, geometry, config)
        }

        val out = ArrayList<StrokeSegment>()
        var currentCell = plan.steps.first().rouletteCell
        val startPt = cellPoint(currentCell, geometry)

        // 1. Initial grab hold on the roulette cell
        out.add(
            StrokeSegment(
                points = listOf(startPt, ScreenPoint(startPt.x + 0.5f, startPt.y)),
                durationMs = config.startHoldMs.coerceAtLeast(45L),
                willContinue = true
            )
        )

        // 2. Execute each roulette extraction step (hold -> pull out to stash)
        for (step in plan.steps) {
            if (currentCell != step.rouletteCell) {
                appendBridgeSegments(out, currentCell, step.rouletteCell, geometry, config)
                currentCell = step.rouletteCell
            }
            // Hold inside roulette cell until target color appears
            if (step.waitMs > 0L) {
                val rPt = cellPoint(step.rouletteCell, geometry)
                var remaining = step.waitMs.coerceAtMost(6000L)
                var toggle = 1f
                while (remaining > 0L) {
                    val chunk = remaining.coerceAtMost(MAX_HOLD_CHUNK_MS)
                    out.add(
                        StrokeSegment(
                            points = listOf(rPt, ScreenPoint(rPt.x + toggle * 0.8f, rPt.y)),
                            durationMs = chunk.coerceAtLeast(40L),
                            willContinue = true
                        )
                    )
                    toggle = -toggle
                    remaining -= chunk
                }
            }
            // Pull orb out to stash cell
            appendBridgeSegments(out, step.rouletteCell, step.stashCell, geometry, config)
            currentCell = step.stashCell
        }

        // 3. Bridge from final stash cell to mainSolution.start and append main path segments
        val mainSegs = PathInterpolator.buildSegments(
            mainSolution,
            geometry,
            config.copy(singleAtomicStroke = false, primeStartTapBeforeSwipe = false)
        )
        if (mainSegs.isNotEmpty()) {
            if (currentCell != mainSolution.start) {
                appendBridgeSegments(out, currentCell, mainSolution.start, geometry, config)
            }
            // Skip duplicate initial grab segment (index 0) since finger is already down
            if (mainSegs.size > 1) {
                out.addAll(mainSegs.drop(1))
            } else {
                out.add(mainSegs.first())
            }
        } else if (out.isNotEmpty()) {
            // Release finger cleanly on final segment
            val last = out.removeAt(out.lastIndex)
            out.add(last.copy(willContinue = false))
        }

        return out
    }

    suspend fun executePlanAndSolution(
        plan: RouletteExtractionPlan,
        mainSolution: SolutionPath,
        geometry: BoardGeometry,
        config: SwipeConfig = SwipeConfig()
    ): TouchExecutionResult {
        val service = AccessibilityServiceBridge.current()
            ?: return TouchExecutionResult.Failed("无障碍服务未连接")
        val segments = buildExtractionAndSolveSegments(plan, mainSolution, geometry, config)
        if (config.primeStartTapBeforeSwipe && segments.isNotEmpty()) {
            val startPt = segments.first().points.first()
            service.dispatchTap(
                x = startPt.x,
                y = startPt.y,
                holdMs = PathInterpolator.PRIME_TAP_HOLD_MS,
                driftPx = PathInterpolator.PRIME_TAP_DRIFT_PX
            )
            delay(PathInterpolator.PRIME_TAP_SETTLE_MS)
        }
        return service.dispatchChainedSegments(segments)
    }

    private fun appendBridgeSegments(
        out: MutableList<StrokeSegment>,
        from: CellCoord,
        to: CellCoord,
        geometry: BoardGeometry,
        config: SwipeConfig
    ) {
        var r = from.row
        var c = from.col
        val pts = ArrayList<ScreenPoint>()
        pts.add(cellPoint(from, geometry))
        var steps = 0
        while (r != to.row || c != to.col) {
            val dr = (to.row - r).sign
            val dc = (to.col - c).sign
            if (dr != 0) r += dr else c += dc
            pts.add(cellPoint(CellCoord(r, c), geometry))
            steps++
            if (steps > 24) break
        }
        if (pts.size >= 2) {
            out.add(
                StrokeSegment(
                    points = pts,
                    durationMs = (steps * config.stepDurationMs).coerceAtLeast(50L),
                    willContinue = true
                )
            )
        }
    }

    private fun cellPoint(coord: CellCoord, geometry: BoardGeometry): ScreenPoint =
        ScreenPoint(geometry.cellCenterX(coord.col), geometry.cellCenterY(coord.row))
}
