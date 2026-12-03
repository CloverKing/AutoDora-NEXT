package com.autodora.next.model

import kotlin.math.abs

/**
 * High-order P&D 0 Roulette Extraction Planner (转盘取珠规划器).
 *
 * When the active P&D 0 strategy requires specific orb counts that the current board lacks
 * (e.g., <9 Fire for 3x3 VDP, <5 Heart for FUA column, or <3 of a required multicolor element)
 * AND the board contains at least one non-taped Roulette cell with a measured cycle,
 * this planner computes a short pre-extraction sequence:
 *   enter Roulette cell -> hold waitMs until target color appears -> pull out to a safe stash cell
 * and produces the projected [BoardState] for the C++20 solver to finish solving seamlessly.
 */
object Pad0RoulettePlanner {

    fun planExtraction(
        board: BoardState,
        rules: RuleConfig,
        nowMs: Long = System.currentTimeMillis()
    ): RouletteExtractionPlan {
        if ((!rules.pad0Mode && !rules.padClassicMode) || !rules.pad0RouletteExtractEnabled || rules.pad0MaxRouletteExtracts <= 0) {
            return RouletteExtractionPlan(emptyList(), board)
        }
        val rouletteSpecs = resolveRouletteSpecs(board)
        if (rouletteSpecs.isEmpty()) {
            return RouletteExtractionPlan(emptyList(), board)
        }

        val counts = IntArray(6)
        for (i in board.cells.indices) {
            val el = board.cells[i].element
            if (el.isBasicElement && (board.tileFlags[i] and TileFlagBits.PAD_TAPE) == 0) {
                counts[el.code]++
            }
        }

        // Compute orb deficits from active strategy requirements
        val deficits = computeElementDeficits(counts, rules, board.rows)
        if (deficits.isEmpty()) {
            return RouletteExtractionPlan(emptyList(), board)
        }

        val maxExtracts = rules.pad0MaxRouletteExtracts.coerceIn(1, 3)
        val steps = ArrayList<RouletteExtractionStep>()
        val workingCells = board.cells.toMutableList()
        var simTimeMs = nowMs

        // Choose primary usable roulette cell (not taped)
        val primaryRoulette = rouletteSpecs.firstOrNull { spec ->
            val idx = board.index(spec.row, spec.col)
            idx in board.tileFlags.indices && (board.tileFlags[idx] and TileFlagBits.PAD_TAPE) == 0
        } ?: return RouletteExtractionPlan(emptyList(), board)

        val usedStashIndices = HashSet<Int>()
        usedStashIndices.add(board.index(primaryRoulette.row, primaryRoulette.col))

        for (targetEl in deficits) {
            if (steps.size >= maxExtracts) break
            val waitMs = primaryRoulette.waitMsForElement(targetEl, simTimeMs) ?: continue
            val stashCoord = pickBestStashCell(
                board = board,
                cells = workingCells,
                roulette = CellCoord(primaryRoulette.row, primaryRoulette.col),
                targetElement = targetEl,
                counts = counts,
                usedIndices = usedStashIndices
            ) ?: break

            val stashIdx = board.index(stashCoord.row, stashCoord.col)
            val replacedEl = workingCells[stashIdx].element
            if (replacedEl.isBasicElement) {
                counts[replacedEl.code] = (counts[replacedEl.code] - 1).coerceAtLeast(0)
            }
            counts[targetEl.code]++
            workingCells[stashIdx] = workingCells[stashIdx].copy(element = targetEl)
            usedStashIndices.add(stashIdx)

            steps.add(
                RouletteExtractionStep(
                    rouletteCell = CellCoord(primaryRoulette.row, primaryRoulette.col),
                    targetElement = targetEl,
                    waitMs = waitMs,
                    stashCell = stashCoord
                )
            )
            // Advance simulated clock by hold + step-out time
            simTimeMs += waitMs + 220L
        }

        return if (steps.isEmpty()) {
            RouletteExtractionPlan(emptyList(), board)
        } else {
            RouletteExtractionPlan(
                steps = steps,
                projectedBoard = board.copy(cells = workingCells)
            )
        }
    }

    private fun resolveRouletteSpecs(board: BoardState): List<RouletteCellSpec> {
        if (board.rouletteSpecs.isNotEmpty()) return board.rouletteSpecs
        // Fallback: if user manually painted PAD_ROULETTE in Board Editor without measured timing,
        // assume standard 1000ms 6-color cycle so extraction planning still works cleanly.
        val out = ArrayList<RouletteCellSpec>()
        for (r in 0 until board.rows) {
            for (c in 0 until board.cols) {
                val idx = board.index(r, c)
                if ((board.tileFlags[idx] and TileFlagBits.PAD_ROULETTE) != 0) {
                    out.add(RouletteCellSpec(row = r, col = c, periodMs = 1000L))
                }
            }
        }
        return out
    }

    private fun computeElementDeficits(counts: IntArray, rules: RuleConfig, rows: Int): List<Element> {
        val needed = ArrayList<Element>()

        // 1. Heart FUA / SFUA / Classic P&D Heart-L deficits
        if (rules.pad0RequireHeart3x3Sfua && counts[Element.HEART.code] < 9) {
            repeat((9 - counts[Element.HEART.code]).coerceAtMost(3)) { needed.add(Element.HEART) }
        } else if (rules.pad0RequireHeartColumnFua && counts[Element.HEART.code] < rows) {
            repeat((rows - counts[Element.HEART.code]).coerceAtMost(3)) { needed.add(Element.HEART) }
        } else if (rules.padClassicRequireHeartL && counts[Element.HEART.code] < 5) {
            repeat((5 - counts[Element.HEART.code]).coerceAtMost(3)) { needed.add(Element.HEART) }
        }

        // 2. 3x3 VDP / Shape Shield specific color deficits
        val sq3Mask = rules.shapeShield.sq3x3ElementsMask
        if (rules.shapeShield.requireSquare3x3Count > 0 && sq3Mask != 0) {
            for (e in 0 until 6) {
                if ((sq3Mask and (1 shl e)) != 0 && counts[e] < 9) {
                    repeat((9 - counts[e]).coerceAtMost(3)) { needed.add(Element.fromCode(e)) }
                }
            }
        }

        // 3. Per-element targetShape deficits (3x3, L, Cross, Row, Connect10/12)
        for (e in 0 until 6) {
            val er = rules.elementRules.getOrElse(e) { ElementRule() }
            val minNeeded = when (er.targetShape) {
                TargetShape.SQUARE_3X3 -> 9
                TargetShape.CONNECT_10 -> 10
                TargetShape.CONNECT_12 -> 12
                TargetShape.L_SHAPE, TargetShape.CROSS, TargetShape.T_SHAPE -> 5
                TargetShape.COUNT_4, TargetShape.SQUARE_2X2 -> 4
                TargetShape.ROW -> 6
                else -> if (er.timing == MatchTiming.MUST_FIRST_WAVE || er.priority == ElementPriority.HIGH) 3 else 0
            }
            if (minNeeded > 0 && counts[e] < minNeeded) {
                repeat((minNeeded - counts[e]).coerceAtMost(3)) { needed.add(Element.fromCode(e)) }
            }
        }

        // 4. Required elements mask (multicolor teams)
        val reqMask = rules.requiredTotalElementsMask or rules.requiredFirstWaveElementsMask
        if (reqMask != 0) {
            for (e in 0 until 6) {
                if ((reqMask and (1 shl e)) != 0 && counts[e] < 3) {
                    repeat((3 - counts[e]).coerceAtMost(3)) { needed.add(Element.fromCode(e)) }
                }
            }
        }

        return needed
    }

    private fun pickBestStashCell(
        board: BoardState,
        cells: List<CellState>,
        roulette: CellCoord,
        targetElement: Element,
        counts: IntArray,
        usedIndices: Set<Int>
    ): CellCoord? {
        // Prefer an adjacent non-taped, non-roulette cell whose orb is surplus (count >= 4) or non-target
        val candidates = ArrayList<Pair<CellCoord, Int>>()
        for (r in 0 until board.rows) {
            for (c in 0 until board.cols) {
                val idx = board.index(r, c)
                if (idx in usedIndices) continue
                if ((board.tileFlags[idx] and (TileFlagBits.PAD_TAPE or TileFlagBits.PAD_ROULETTE)) != 0) continue
                val cell = cells[idx]
                if (cell.element == targetElement) continue
                if (cell.element == Element.BOMB) continue // Don't displace bomb unpredictably
                val dist = abs(r - roulette.row) + abs(c - roulette.col)
                if (dist > 2) continue
                var score = 100 - dist * 25
                if (cell.element == Element.JAMMER || cell.element == Element.POISON || cell.element == Element.MORTAL_POISON) {
                    score += 40 // Replacing a hazard orb is ideal!
                } else if (cell.element.isBasicElement && counts[cell.element.code] >= 4) {
                    score += 20
                }
                candidates.add(CellCoord(r, c) to score)
            }
        }
        return candidates.maxByOrNull { it.second }?.first
    }
}
