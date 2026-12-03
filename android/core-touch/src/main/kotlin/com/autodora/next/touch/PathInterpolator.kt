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
    const val PRIME_TAP_HOLD_MS = 85L
    const val PRIME_TAP_SETTLE_MS = 180L
    const val PRIME_TAP_DRIFT_PX = 6f
    const val BOTTOM_LEFT_PARK_HOLD_MS = 70L
    const val BOTTOM_LEFT_PARK_SETTLE_DELAY_MS = 160L
    const val BOTTOM_LEFT_PARK_DRIFT_PX = 4f

    /**
     * Computes a safe bottom-left park coordinate strictly OUTSIDE OS edge-gesture stubs
     * (`GestureStubLeft` ~6.2% width) and bottom delay regions (~3.85% height) while keeping Unity
     * bottom-up screen magnitude strictly smaller than EVERY orb center on 6×5 & 7×6 boards
     * (e.g., on Xiaomi 15 1200×2670: `(78, 2563)` -> Unity `(78, 107)`, `|pos| = 132.5` vs
     * closest 6×5 orb `(4,0)` `162.0` and 7×6 orb `(5,0)` `135.5`).
     *
     * Fired 160ms after `ACTION_UP` (during the board-locked combo-clearing animation) with a 70ms /
     * 4px tap so it spans >4 Unity 60Hz frames with real integer-pixel `ACTION_MOVE` ticks and is
     * never swallowed by HyperOS edge/delay filters!
     */
    fun computeBottomLeftParkPoint(
        geometry: BoardGeometry,
        screenWidthPx: Int,
        screenHeightPx: Int,
        safeEdgeMarginPx: Float = 0f,
        safeBottomInsetPx: Float = 0f
    ): ScreenPoint? {
        if (screenHeightPx <= 0) return null
        val parkX = if (safeEdgeMarginPx > 0f) {
            val cleared = safeEdgeMarginPx + 4f
            val maxBeforeCenter = (geometry.cellCenterX(0) * 0.85f).coerceAtLeast(cleared)
            cleared.coerceAtMost(maxBeforeCenter)
        } else {
            minOf(12f, (geometry.leftPx * 0.5f).coerceAtLeast(4f))
        }.let { if (screenWidthPx > 0) it.coerceIn(4f, (screenWidthPx - 4).toFloat()) else it.coerceAtLeast(4f) }

        val maxSafeY = (screenHeightPx - 4).toFloat().coerceAtLeast(4f)
        val parkY = if (safeBottomInsetPx > 0f) {
            (screenHeightPx - safeBottomInsetPx - 4f).coerceIn(4f, maxSafeY)
        } else {
            val idealY = (screenHeightPx - 12).toFloat().coerceAtLeast(4f)
            maxOf(idealY, geometry.bottomPx).coerceIn(4f, maxSafeY)
        }
        return ScreenPoint(parkX, parkY)
    }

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

    /**
     * Builds sweep segments ending with `willContinue = true` (no lift & no settle hold at the end)
     * so P&D 0 Blind-Board Sweep-Hold-Replan keeps the finger continuously pressed at the sweep end
     * while capturing & re-solving the freshly revealed full-color board!
     */
    fun buildSweepSegmentsForHold(
        sweepPath: SolutionPath,
        geometry: BoardGeometry,
        config: SwipeConfig,
        rng: Random = Random.Default
    ): List<StrokeSegment> {
        val raw = buildSegmentsInternal(
            solution = sweepPath,
            geometry = geometry,
            config = config.copy(
                singleAtomicStroke = false,
                endHoldMs = 0L,
                humanMode = false
            ),
            continuationOrigin = null,
            rng = rng
        )
        if (raw.isEmpty()) return emptyList()
        return raw.map { it.copy(willContinue = true) }
    }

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

        // HyperOS GestureStubLeft/Right & Bottom 150ms Delay Region safe-zone clamp:
        // Keeps waypoints outside OS edge-intercept bands while capping any adjustment to <=14% of cell span
        // so the finger ALWAYS remains dead-inside the target orb's center hitbox!
        fun clampSafeZone(pt: ScreenPoint): ScreenPoint {
            var x = pt.x
            var y = pt.y
            val maxShiftX = (geometry.cellWidth * 0.14f).coerceAtLeast(1f)
            val maxShiftY = (geometry.cellHeight * 0.14f).coerceAtLeast(1f)
            if (config.safeEdgeMarginPx > 0f && config.screenWidthPx > 0) {
                val minX = config.safeEdgeMarginPx
                val maxX = (config.screenWidthPx - config.safeEdgeMarginPx).coerceAtLeast(minX)
                if (x < minX) x += (minX - x).coerceAtMost(maxShiftX)
                else if (x > maxX) x -= (x - maxX).coerceAtMost(maxShiftX)
            }
            if (config.safeBottomInsetPx > 0f && config.screenHeightPx > 0) {
                val maxY = (config.screenHeightPx - config.safeBottomInsetPx).coerceAtLeast(4f)
                if (y > maxY) y -= (y - maxY).coerceAtMost(maxShiftY)
            }
            return ScreenPoint(x.coerceAtLeast(1f), y.coerceAtLeast(1f))
        }

        val firstCell = solution.waypoints.first()
        val firstCellPt = clampSafeZone(
            ScreenPoint(
                geometry.cellCenterX(firstCell.col),
                geometry.cellCenterY(firstCell.row)
            )
        )
        val anchorPt = continuationOrigin ?: firstCellPt

        // Map logical target pixel to physical finger pixel (supports Inverted Drag Controls 颠倒操控!)
        fun mapInverted(pt: ScreenPoint): ScreenPoint {
            val mapped = if (!config.invertX && !config.invertY) {
                pt
            } else {
                val fx = if (config.invertX) (anchorPt.x - (pt.x - firstCellPt.x)).coerceAtLeast(4f) else pt.x
                val fy = if (config.invertY) (anchorPt.y - (pt.y - firstCellPt.y)).coerceAtLeast(4f) else pt.y
                ScreenPoint(fx, fy)
            }
            return clampSafeZone(mapped)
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
                // Shift strictly along the first move's direction (monotonic, zero 180° reversals!).
                // TOS uses 0.5px; P&D 0 uses startHoldLeadPx (~8px > 1px integer delta, << 26px touchSlop)
                // so Android MotionEventInjector emits real integer-pixel ACTION_MOVE ticks during startHoldMs!
                val firstMove = solution.moves.firstOrNull()
                val maxLead = (minOf(geometry.cellWidth, geometry.cellHeight) * 0.12f).coerceAtLeast(0.5f)
                val lead = config.startHoldLeadPx.coerceIn(0.5f, maxLead)
                val invertMulX = if (config.invertX) -1f else 1f
                val invertMulY = if (config.invertY) -1f else 1f
                val (dirDx, dirDy) = if (lead <= 1f) {
                    val dx = when {
                        firstMove == null -> 0.5f
                        firstMove.dc > 0 -> 0.5f
                        firstMove.dc < 0 -> -0.5f
                        else -> 0.5f
                    }
                    val dy = when {
                        firstMove == null -> 0.5f
                        firstMove.dr > 0 -> 0.5f
                        firstMove.dr < 0 -> -0.5f
                        else -> 0f
                    }
                    dx to dy
                } else {
                    if (firstMove == null) {
                        lead to 0f
                    } else {
                        val vx = firstMove.dc.toFloat() * invertMulX
                        val vy = firstMove.dr.toFloat() * invertMulY
                        val norm = kotlin.math.hypot(vx.toDouble(), vy.toDouble()).toFloat().coerceAtLeast(1f)
                        (vx / norm * lead) to (vy / norm * lead)
                    }
                }
                val grabEnd = clampSafeZone(ScreenPoint(firstCellPt.x + dirDx, firstCellPt.y + dirDy))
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
        // When diagonalSpeedFactor <= 0.55f (e.g. Classic P&D crisp corner-jumping 45° snap),
        // ALWAYS isolate diagonals into dedicated dead-center 20..34ms segments so 120Hz sampling
        // steps cleanly over the 4-cell intersection without clipping orthogonal neighbors!
        val crispCornerSnap = config.diagonalSpeedFactor <= 0.55f
        val packDiagonalsInline = config.stepDurationMs <= 46L && !crispCornerSnap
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
            val nextMove = solution.moves.getOrNull(i + 1)
            val targetCell = solution.waypoints[i + 1]
            val isLastMove = (i == solution.moves.lastIndex)

            // Guarantee strictly ZERO jitter on BOTH start and end vertices of every 45° diagonal move!
            val touchesDiagonal = move.isDiagonal || (nextMove?.isDiagonal == true)
            val jx = if (!isLastMove && !touchesDiagonal && maxJitter > 0f) (rng.nextFloat() * 2f - 1f) * maxJitter else 0f
            val jy = if (!isLastMove && !touchesDiagonal && maxJitter > 0f) (rng.nextFloat() * 2f - 1f) * maxJitter else 0f
            val logicalPt = ScreenPoint(
                geometry.cellCenterX(targetCell.col) + jx,
                geometry.cellCenterY(targetCell.row) + jy
            )
            val targetPt = mapInverted(logicalPt)

            val speedVar = if (config.humanMode && !touchesDiagonal) (0.92f + rng.nextFloat() * 0.16f) else 1.0f

            if (move.isDiagonal && !packDiagonalsInline) {
                flushOrtho()
                if (crispCornerSnap) {
                    // Classic P&D 120Hz corner-jumping 45° snap (22..32ms direct center-to-center):
                    // At 8.33ms/sample, t=0.33 stays strictly inside start cell and t=0.67 lands strictly
                    // inside the diagonal target cell — ZERO samples touch the 0.50 4-cell corner!
                    val diagMs = (config.stepDurationMs * config.diagonalSpeedFactor)
                        .roundToLong()
                        .coerceIn(22L, 32L)
                    draftSegments.add(listOf(prevPt, targetPt) to diagMs)
                } else {
                    // Brisk 45° diagonal crossing (22..52ms) minimizes samples lingering at the 4-cell corner boundary
                    // so ToS cleanly performs the diagonal swap without orthogonal neighbor bounce!
                    val diagMs = (config.stepDurationMs * config.diagonalSpeedFactor * speedVar)
                        .roundToLong()
                        .coerceIn(22L, 52L)
                    val midPt = ScreenPoint((prevPt.x + targetPt.x) * 0.5f, (prevPt.y + targetPt.y) * 0.5f)
                    draftSegments.add(listOf(prevPt, midPt, targetPt) to diagMs)
                }
            } else {
                val arcScale = if (move.isDiagonal) 1.414f else 1.0f
                val stepMs = (config.stepDurationMs * arcScale * speedVar).roundToLong().coerceAtLeast(16L)
                // Guard Step 1 against Unity turn-timer wake-up frame drops:
                // When Step 1 -> Step 2 makes an immediate 90-degree orthogonal turn on a full-path start,
                // isolating Step 1 into a crisp lead-in segment ensures the game registers Swap #1 dead-center
                // before turning (prevents diagonal corner slip that scrambles all remaining swaps!).
                val isolateFirstCornerStep = continuationOrigin == null &&
                    !solution.usedCharacterOrb &&
                    config.startHoldLeadPx <= 1f &&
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
        val settleLead = if (config.startHoldLeadPx > 1f) 3f else 0.5f
        val lastMove = solution.moves.lastOrNull()
        val (sDx, sDy) = if (settleLead <= 1f || lastMove == null) {
            settleLead to 0f
        } else {
            val vx = lastMove.dc.toFloat() * (if (config.invertX) -1f else 1f)
            val vy = lastMove.dr.toFloat() * (if (config.invertY) -1f else 1f)
            val norm = kotlin.math.hypot(vx.toDouble(), vy.toDouble()).toFloat().coerceAtLeast(1f)
            (vx / norm * settleLead) to (vy / norm * settleLead)
        }
        val settleEnd = clampSafeZone(ScreenPoint(prevPt.x + sDx, prevPt.y + sDy))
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
     * Builds ONE single atomic `willContinue = false` continuous [StrokeSegment] with strictly
     * monotonic collinear waypoints and ZERO 180° zig-zag reversals (eliminating 120 Hz sampling
     * aliasing on Android 16–17 / HyperOS `MotionEventInjector`), while applying safe-zone clamping
     * against HyperOS side gesture stubs and bottom delay regions.
     */
    private fun buildSingleAtomicStroke(
        solution: SolutionPath,
        geometry: BoardGeometry,
        config: SwipeConfig
    ): List<StrokeSegment> {
        fun clampSafeZone(pt: ScreenPoint): ScreenPoint {
            var x = pt.x
            var y = pt.y
            val maxShiftX = (geometry.cellWidth * 0.14f).coerceAtLeast(1f)
            val maxShiftY = (geometry.cellHeight * 0.14f).coerceAtLeast(1f)
            if (config.safeEdgeMarginPx > 0f && config.screenWidthPx > 0) {
                val minX = config.safeEdgeMarginPx
                val maxX = (config.screenWidthPx - config.safeEdgeMarginPx).coerceAtLeast(minX)
                if (x < minX) x += (minX - x).coerceAtMost(maxShiftX)
                else if (x > maxX) x -= (x - maxX).coerceAtMost(maxShiftX)
            }
            if (config.safeBottomInsetPx > 0f && config.screenHeightPx > 0) {
                val maxY = (config.screenHeightPx - config.safeBottomInsetPx).coerceAtLeast(4f)
                if (y > maxY) y -= (y - maxY).coerceAtMost(maxShiftY)
            }
            return ScreenPoint(x.coerceAtLeast(1f), y.coerceAtLeast(1f))
        }

        val firstCell = solution.waypoints.first()
        val firstCellPt = clampSafeZone(
            ScreenPoint(
                geometry.cellCenterX(firstCell.col),
                geometry.cellCenterY(firstCell.row)
            )
        )

        fun mapInverted(pt: ScreenPoint): ScreenPoint {
            val mapped = if (!config.invertX && !config.invertY) {
                pt
            } else {
                val fx = if (config.invertX) (firstCellPt.x - (pt.x - firstCellPt.x)).coerceAtLeast(4f) else pt.x
                val fy = if (config.invertY) (firstCellPt.y - (pt.y - firstCellPt.y)).coerceAtLeast(4f) else pt.y
                ScreenPoint(fx, fy)
            }
            return clampSafeZone(mapped)
        }

        val cellSpan = ((geometry.cellWidth + geometry.cellHeight) * 0.5f).coerceAtLeast(48f)
        val stepMs = config.stepDurationMs.coerceIn(40L, 160L)
        val velocityPxPerMs = cellSpan / stepMs.toFloat()

        val pts = ArrayList<ScreenPoint>(solution.moves.size + 6)
        pts.add(firstCellPt)

        // 1. Clean monotonic 6px entry lead-in strictly collinear with move[0] (zero 180° reversals!)
        val firstMove = solution.moves.firstOrNull()
        if (firstMove != null) {
            val vx = firstMove.dc.toFloat() * (if (config.invertX) -1f else 1f)
            val vy = firstMove.dr.toFloat() * (if (config.invertY) -1f else 1f)
            val norm = kotlin.math.hypot(vx.toDouble(), vy.toDouble()).toFloat().coerceAtLeast(1f)
            val lead = (cellSpan * 0.04f).coerceIn(4f, 8f)
            pts.add(clampSafeZone(ScreenPoint(firstCellPt.x + vx / norm * lead, firstCellPt.y + vy / norm * lead)))
        } else {
            pts.add(clampSafeZone(ScreenPoint(firstCellPt.x + 4f, firstCellPt.y)))
        }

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

        // Compute exact total path arc length -> constant-velocity durationMs (+ gentle grab/settle cushion)
        var totalArcPx = 0.0
        for (i in 1 until pts.size) {
            val dx = (pts[i].x - pts[i - 1].x).toDouble()
            val dy = (pts[i].y - pts[i - 1].y).toDouble()
            totalArcPx += kotlin.math.hypot(dx, dy)
        }
        val extraCushionMs = ((config.startHoldMs + config.endHoldMs) / 3L).coerceIn(20L, 60L)
        val totalDurationMs = ((totalArcPx / velocityPxPerMs).roundToLong() + extraCushionMs).coerceIn(120L, 58_000L)

        return listOf(
            StrokeSegment(
                points = pts,
                durationMs = totalDurationMs,
                willContinue = false
            )
        )
    }
}
