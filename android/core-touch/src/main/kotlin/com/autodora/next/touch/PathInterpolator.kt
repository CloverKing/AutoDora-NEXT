package com.autodora.next.touch

import com.autodora.next.model.BoardGeometry
import com.autodora.next.model.SolutionPath
import kotlin.math.roundToLong
import kotlin.random.Random

data class ScreenPoint(val x: Float, val y: Float)

data class StrokeSegment(
    val points: List<ScreenPoint>,
    val durationMs: Long,
    val willContinue: Boolean
)

/**
 * Pure-math path interpolator converting discrete grid moves into smooth chained screen-pixel stroke segments.
 * Handles:
 *  - Initial grab hold (prevents missed orb pickup)
 *  - Character Orb strict vertical pull-down from team portrait bar
 *  - Clean 45° diagonal intersection crossing
 *  - Multi-segment continuous chaining (supports 40..120 step Weijian /排珠 paths without lifting finger!)
 *  - Final settle hold (prevents missed last swap)
 */
object PathInterpolator {

    /**
     * Empirical per-segment Binder IPC / VSync handoff overhead (ms) between consecutive
     * Android AccessibilityService `continueStroke()` dispatches.
     */
    const val ESTIMATED_SEGMENT_IPC_HANDOFF_MS = 16L
    const val PRIME_TAP_HOLD_MS = 42L
    const val PRIME_TAP_SETTLE_MS = 95L

    /**
     * Deterministically estimates the real-world finger-swipe execution time (in milliseconds)
     * for [solution] under [config], summing the exact chained stroke segments (initial grab hold,
     * character-orb pull-down, orthogonal & 45° diagonal step timings, first-corner guard, final settle hold)
     * plus AccessibilityService inter-segment handoff overhead.
     */
    fun estimateSwipeDurationMs(
        solution: SolutionPath,
        geometry: BoardGeometry,
        config: SwipeConfig
    ): Long {
        if (solution.waypoints.isEmpty()) return 0L
        val segments = buildSegments(solution, geometry, config.copy(humanMode = false))
        if (segments.isEmpty()) return 0L
        val strokeSumMs = segments.sumOf { it.durationMs }
        val handoffMs = (segments.size - 1).coerceAtLeast(0) * ESTIMATED_SEGMENT_IPC_HANDOFF_MS
        val primeMs = if (config.primeStartTapBeforeSwipe) (PRIME_TAP_HOLD_MS + PRIME_TAP_SETTLE_MS) else 0L
        return strokeSumMs + handoffMs + primeMs
    }

    fun buildSegments(
        solution: SolutionPath,
        geometry: BoardGeometry,
        config: SwipeConfig,
        rng: Random = Random.Default
    ): List<StrokeSegment> = buildSegmentsInternal(
        solution = solution,
        geometry = geometry,
        config = config,
        continuationOrigin = null,
        rng = rng
    )

    /**
     * Builds seamless continuation segments starting from an ALREADY-HELD finger position
     * (used by No-Root Hold-and-Replan mode after the board transforms mid-hold!).
     */
    fun buildContinuationSegments(
        solution: SolutionPath,
        geometry: BoardGeometry,
        config: SwipeConfig,
        currentFingerPoint: ScreenPoint,
        rng: Random = Random.Default
    ): List<StrokeSegment> = buildSegmentsInternal(
        solution = solution,
        geometry = geometry,
        config = config,
        continuationOrigin = currentFingerPoint,
        rng = rng
    )

    private fun buildSegmentsInternal(
        solution: SolutionPath,
        geometry: BoardGeometry,
        config: SwipeConfig,
        continuationOrigin: ScreenPoint?,
        rng: Random
    ): List<StrokeSegment> {
        if (solution.waypoints.isEmpty()) return emptyList()

        // P&D 0 Unity New Input System atomic single-stroke path:
        // Zero `willContinue=true` / `continueStroke()` IPC breaks -> impossible to drop strokes or leave a stuck pointer!
        if (config.singleAtomicStroke && continuationOrigin == null && !solution.usedCharacterOrb) {
            return buildSingleAtomicStroke(solution, geometry, config)
        }

        // Android's GestureDescription.StrokeDescription interpolates a Path at CONSTANT PIXEL VELOCITY
        // along total arc length (PathMeasure). Mixing a 0.5px grab/settle hold OR a 1.414L diagonal step
        // into the same Path as 1.0L orthogonal steps crushes holds to ~0.1ms and slows diagonals by 1.414x,
        // causing missed first/last swaps and diagonal corner slips (which mismatch actual vs solved combos!).
        // Solution: emit dedicated exact-duration segments for startHold, diagonal crossings, orthogonal runs, and endHold!
        val draftSegments = ArrayList<Pair<List<ScreenPoint>, Long>>()

        val firstCell = solution.waypoints.first()
        val firstCellPt = ScreenPoint(
            geometry.cellCenterX(firstCell.col),
            geometry.cellCenterY(firstCell.row)
        )
        val anchorPt = continuationOrigin ?: firstCellPt

        // Map logical target pixel to physical finger pixel (supports Inverted Drag Controls 颠倒操控!)
        fun mapInverted(pt: ScreenPoint): ScreenPoint {
            if (!config.invertX && !config.invertY) return pt
            val fx = if (config.invertX) (anchorPt.x - (pt.x - firstCellPt.x)).coerceAtLeast(4f) else pt.x
            val fy = if (config.invertY) (anchorPt.y - (pt.y - firstCellPt.y)).coerceAtLeast(4f) else pt.y
            return ScreenPoint(fx, fy)
        }

        // 1. Origin setup (continuation from held finger, Character Orb vertical pull, or exact start-grab hold)
        var prevPt: ScreenPoint = when {
            continuationOrigin != null -> continuationOrigin
            solution.usedCharacterOrb -> {
                val avatarPt = ScreenPoint(
                    geometry.cellCenterX(solution.characterOrbCol),
                    geometry.characterAvatarCenterY().coerceAtLeast(16f)
                )
                // Firm portrait grab hold so ToS reliably engages Character Runestone / Starting Buoy (起動浮標)
                val grabEnd = ScreenPoint(avatarPt.x, avatarPt.y + 0.5f)
                draftSegments.add(listOf(avatarPt, grabEnd) to config.startHoldMs.coerceAtLeast(45L))
                // Strict vertical pull across the HP bar straight through row-0 top edge to cell (0, col) center
                // (official ToS rule: Character Runestone pull must be strictly vertical and cannot enter diagonally)
                val boardEntryPt = ScreenPoint(avatarPt.x, geometry.topPx)
                val pullTarget = ScreenPoint(geometry.cellCenterX(solution.characterOrbCol), geometry.cellCenterY(0))
                val pullMs = (config.stepDurationMs * 2.0f).roundToLong().coerceIn(72L, 140L)
                draftSegments.add(listOf(grabEnd, boardEntryPt, pullTarget) to pullMs)
                pullTarget
            }
            else -> {
                // Shift 0.5px strictly along the first move's direction so a diagonal first move
                // stays mathematically centered on the exact 4-cell diagonal intersection!
                val firstMove = solution.moves.firstOrNull()
                val dirDx = when {
                    firstMove == null -> 0.5f
                    firstMove.dc > 0 -> 0.5f
                    firstMove.dc < 0 -> -0.5f
                    else -> 0.5f
                }
                val dirDy = when {
                    firstMove == null -> 0.5f
                    firstMove.dr > 0 -> 0.5f
                    firstMove.dr < 0 -> -0.5f
                    else -> 0f
                }
                val grabEnd = ScreenPoint(firstCellPt.x + dirDx, firstCellPt.y + dirDy)
                draftSegments.add(listOf(firstCellPt, grabEnd) to config.startHoldMs.coerceAtLeast(24L))
                grabEnd
            }
        }

        // 2. Pack consecutive moves into smooth chained segments:
        //    - At brisk speeds (<= 46ms/step: Turbo 2s, Fast 3s, Hold-and-Replan), diagonal arc-length (1.414x)
        //      naturally lands in the crisp 34..64ms sweet spot, so packing orthogonal + diagonal together cuts
        //      Binder IPC segment handoffs from ~35 down to 2..3 (saving ~1.2-1.5s on real turns!).
        //    - At slower speeds (> 46ms/step), isolate 45° diagonals into dedicated brisk 22..52ms segments so
        //      slow steps never linger at 4-cell corners.
        val maxOrthoSteps = config.maxStepsPerSegment.coerceIn(6, 20)
        val packDiagonalsInline = config.stepDurationMs <= 46L
        val maxJitter = if (config.humanMode) (geometry.cellWidth * 0.03f).coerceAtMost(4f) else 0f

        var orthoPts = ArrayList<ScreenPoint>()
        var orthoDurMs = 0L

        fun flushOrtho() {
            if (orthoPts.size >= 2) {
                draftSegments.add(orthoPts to orthoDurMs.coerceAtLeast(16L))
            }
            orthoPts = ArrayList()
            orthoDurMs = 0L
        }

        for (i in solution.moves.indices) {
            val move = solution.moves[i]
            val targetCell = solution.waypoints[i + 1]
            val isLastMove = (i == solution.moves.lastIndex)

            val jx = if (!isLastMove && !move.isDiagonal && maxJitter > 0f) (rng.nextFloat() * 2f - 1f) * maxJitter else 0f
            val jy = if (!isLastMove && !move.isDiagonal && maxJitter > 0f) (rng.nextFloat() * 2f - 1f) * maxJitter else 0f
            val logicalPt = ScreenPoint(
                geometry.cellCenterX(targetCell.col) + jx,
                geometry.cellCenterY(targetCell.row) + jy
            )
            val targetPt = mapInverted(logicalPt)

            val speedVar = if (config.humanMode) (0.92f + rng.nextFloat() * 0.16f) else 1.0f

            if (move.isDiagonal && !packDiagonalsInline) {
                flushOrtho()
                // Brisk 45° diagonal crossing (22..52ms) minimizes samples lingering at the 4-cell corner boundary
                // so ToS cleanly performs the diagonal swap without orthogonal neighbor bounce!
                val diagMs = (config.stepDurationMs * config.diagonalSpeedFactor * speedVar)
                    .roundToLong()
                    .coerceIn(22L, 52L)
                val midPt = ScreenPoint((prevPt.x + targetPt.x) * 0.5f, (prevPt.y + targetPt.y) * 0.5f)
                draftSegments.add(listOf(prevPt, midPt, targetPt) to diagMs)
            } else {
                val arcScale = if (move.isDiagonal) 1.414f else 1.0f
                val stepMs = (config.stepDurationMs * arcScale * speedVar).roundToLong().coerceAtLeast(16L)
                // Guard Step 1 against Unity turn-timer wake-up frame drops:
                // When Step 1 -> Step 2 makes an immediate 90-degree orthogonal turn on a full-path start,
                // isolating Step 1 into a crisp lead-in segment ensures the game registers Swap #1 dead-center
                // before turning (prevents diagonal corner slip that scrambles all remaining swaps!).
                val isolateFirstCornerStep = continuationOrigin == null &&
                    !solution.usedCharacterOrb &&
                    i == 0 &&
                    !move.isDiagonal &&
                    config.stepDurationMs > 30L &&
                    solution.moves.size >= 2 &&
                    !solution.moves[1].isDiagonal &&
                    solution.moves[1] != move
                if (isolateFirstCornerStep) {
                    flushOrtho()
                    draftSegments.add(listOf(prevPt, targetPt) to maxOf(stepMs, 58L))
                } else {
                    if (orthoPts.isEmpty()) {
                        orthoPts.add(prevPt)
                    }
                    orthoPts.add(targetPt)
                    orthoDurMs += stepMs
                    if (orthoPts.size - 1 >= maxOrthoSteps) {
                        flushOrtho()
                    }
                }
            }
            prevPt = targetPt
        }
        flushOrtho()

        // 3. Dedicated final settle hold at destination orb before finger lift
        val settleEnd = ScreenPoint(prevPt.x + 0.5f, prevPt.y)
        draftSegments.add(listOf(prevPt, settleEnd) to config.endHoldMs.coerceAtLeast(24L))

        return draftSegments.mapIndexed { idx, (pts, dur) ->
            StrokeSegment(
                points = pts,
                durationMs = dur.coerceAtLeast(16L),
                willContinue = idx < draftSegments.lastIndex
            )
        }
    }

    /**
     * Builds ONE single atomic `willContinue = false` continuous [StrokeSegment] for Unity-based
     * games (Puzzle & Dragons 0 / `UnityPlayerActivity`), avoiding `continueStroke()` Binder IPC gaps
     * and Android 14–16 HyperOS `MotionEventInjector` stuck-pointer/stale-position glitches!
     *
     * Because Android's `PathMeasure` interpolates a single `Path` at constant pixel velocity,
     * we synthesize exact-duration in-cell micro-dwells (`<= 4.5%` of cell width, strictly inside the
     * orb center, far below the 50% swap boundary) at both Start (`起`) and End (`终`) so Unity
     * reliably grabs the exact start orb and finishes the final swap cleanly before `ACTION_UP`.
     */
    private fun buildSingleAtomicStroke(
        solution: SolutionPath,
        geometry: BoardGeometry,
        config: SwipeConfig
    ): List<StrokeSegment> {
        val firstCell = solution.waypoints.first()
        val firstCellPt = ScreenPoint(
            geometry.cellCenterX(firstCell.col),
            geometry.cellCenterY(firstCell.row)
        )

        fun mapInverted(pt: ScreenPoint): ScreenPoint {
            if (!config.invertX && !config.invertY) return pt
            val fx = if (config.invertX) (firstCellPt.x - (pt.x - firstCellPt.x)).coerceAtLeast(4f) else pt.x
            val fy = if (config.invertY) (firstCellPt.y - (pt.y - firstCellPt.y)).coerceAtLeast(4f) else pt.y
            return ScreenPoint(fx, fy)
        }

        val cellSpan = ((geometry.cellWidth + geometry.cellHeight) * 0.5f).coerceAtLeast(48f)
        val stepMs = config.stepDurationMs.coerceIn(40L, 160L)
        val velocityPxPerMs = cellSpan / stepMs.toFloat()

        val pts = ArrayList<ScreenPoint>(solution.moves.size + 40)
        pts.add(firstCellPt)

        fun appendInCellDwell(center: ScreenPoint, holdMs: Long, radiusPx: Float) {
            if (holdMs <= 0L) return
            val targetArc = (velocityPxPerMs * holdMs.toFloat()).coerceAtLeast(radiusPx * 4f)
            val r = radiusPx.coerceIn(2f, (cellSpan * 0.045f).coerceAtLeast(2.5f))
            val legLen = r * 2f
            val legs = (targetArc / legLen).toInt().coerceIn(2, 20)
            var dir = 1f
            for (k in 0 until legs) {
                pts.add(ScreenPoint(center.x + dir * r, center.y + if (k % 2 == 0) r * 0.35f else -r * 0.35f))
                dir = -dir
            }
            pts.add(center)
        }

        // 1. In-cell grab dwell dead-center inside start orb (exceeds touchSlop while staying <=4.5% of cell width!)
        appendInCellDwell(firstCellPt, config.startHoldMs.coerceIn(55L, 120L), radiusPx = 7f)

        // 2. Exact cell-center waypoints (with exact 4-corner midpoint anchor on any diagonal move)
        var prevPt = firstCellPt
        for (i in solution.moves.indices) {
            val move = solution.moves[i]
            val targetCell = solution.waypoints[i + 1]
            val targetPt = mapInverted(
                ScreenPoint(
                    geometry.cellCenterX(targetCell.col),
                    geometry.cellCenterY(targetCell.row)
                )
            )
            if (move.isDiagonal) {
                pts.add(ScreenPoint((prevPt.x + targetPt.x) * 0.5f, (prevPt.y + targetPt.y) * 0.5f))
            }
            pts.add(targetPt)
            prevPt = targetPt
        }

        // 3. In-cell final settle dwell at destination orb before clean atomic ACTION_UP
        appendInCellDwell(prevPt, config.endHoldMs.coerceIn(45L, 110L), radiusPx = 5.5f)

        // Compute exact total path arc length -> exact constant-velocity durationMs
        var totalArcPx = 0.0
        for (i in 1 until pts.size) {
            val dx = (pts[i].x - pts[i - 1].x).toDouble()
            val dy = (pts[i].y - pts[i - 1].y).toDouble()
            totalArcPx += kotlin.math.hypot(dx, dy)
        }
        val totalDurationMs = (totalArcPx / velocityPxPerMs).roundToLong().coerceIn(120L, 58_000L)

        return listOf(
            StrokeSegment(
                points = pts,
                durationMs = totalDurationMs,
                willContinue = false
            )
        )
    }
}
