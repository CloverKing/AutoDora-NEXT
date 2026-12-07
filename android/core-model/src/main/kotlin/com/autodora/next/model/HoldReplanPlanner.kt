package com.autodora.next.model

import kotlin.math.abs

/**
 * Pure-Kotlin Hold-and-Replan start/nudge & revealed-board state preservation planner.
 *
 * Ensures that full-board `?` / weathered / smoke stages with Traffic Light (`起结有序`:
 * `TileFlagBits.START_ALLOWED` green start swirl + `TileFlagBits.END_REQUIRED` red stop swirl)
 * or manually edited fixed start/end tiles ALWAYS:
 *  1. Press down strictly on `START_ALLOWED` (overriding `StartPointPreset`).
 *  2. When a 1-cell nudge is required to flip `?` orbs open, nudge into the safest legal
 *     orthogonal neighbor (avoiding out-of-bounds, immovable cells, hazards, and `END_REQUIRED`).
 *  3. Carry over static board markers (`END_REQUIRED`, `START_ALLOWED`, `PUZZLE_1/2`) from the
 *     pre-touch scan / saved edited board onto the revealed band board so single-frame pulse dips
 *     during finger hold never drop the red end swirl or puzzle mask.
 *  4. Adjust exact/min step shields by `-1` when a 1-cell nudge already consumed 1 turn step.
 */
data class HoldStartPlan(
    val startCell: CellCoord,
    val nudgeTarget: CellCoord?,
    val anchoredByStartAllowed: Boolean,
    val preservedEndIndices: List<Int>
)

object HoldReplanPlanner {

    private val IMMOVABLE_TILE_FLAGS =
        TileFlagBits.STORM or
            TileFlagBits.SHATTERED or
            TileFlagBits.NO_PASS or
            TileFlagBits.VOID_TILE or
            TileFlagBits.PAD_TAPE

    private val IMMOVABLE_HAZARDS =
        HazardBits.PETRIFIED or
            HazardBits.ICE_SEALED or
            HazardBits.COAGULATED or
            HazardBits.LOCKED or
            HazardBits.LOCKED_HURT or
            HazardBits.LOCKED_ATK_DOWN

    private val INSTANT_STOP_OR_FATAL_TILE_FLAGS =
        TileFlagBits.STICKY_TILE or
            TileFlagBits.TRAIL_CORROSION

    private val INSTANT_STOP_OR_FATAL_HAZARDS =
        HazardBits.ELECTRIFIED or
            HazardBits.PURGATORY_FIRE or
            HazardBits.STICKY_ORB or
            HazardBits.LIGHT_PRISON

    private val RISKY_TILE_FLAGS =
        TileFlagBits.BURNING_TILE or
            TileFlagBits.SCORCHING_TILE or
            TileFlagBits.MIASMA

    private val RISKY_HAZARDS =
        HazardBits.WEATHERED or
            HazardBits.THORN or
            HazardBits.BOMB or
            HazardBits.CORRODED or
            HazardBits.BURNING_ORB

    private val ORTHO_DIRS = arrayOf(
        -1 to 0, // UP
        1 to 0,  // DOWN
        0 to -1, // LEFT
        0 to 1   // RIGHT
    )

    /**
     * Merges pre-touch live recognition with any user-saved edited board / locked custom ops
     * (strict priority: `savedEditedBoard` > `lockedCustomOps` > `livePreBoard`) so manual
     * `START_ALLOWED` / `END_REQUIRED` / puzzle overrides take precedence before pressing down.
     */
    fun resolvePreTouchBoard(
        livePreBoard: BoardState?,
        savedEditedBoard: BoardState?,
        lockedCustomOps: BoardState?,
        lockCustomOps: Boolean
    ): BoardState? {
        val base = livePreBoard ?: savedEditedBoard ?: return null
        val rows = base.rows
        val cols = base.cols
        val total = rows * cols
        if (base.tileFlags.size != total || base.cells.size != total) return base

        val flags = base.tileFlags.toMutableList()

        // Apply locked custom ops static start/end/puzzle if matching grid & live missed them
        if (lockCustomOps && lockedCustomOps != null && lockedCustomOps.rows == rows && lockedCustomOps.cols == cols) {
            applyMissingStaticFlags(flags, lockedCustomOps.tileFlags, overwriteStartEnd = false)
        }

        // Saved edited board is Tier-0 user authority: override start/end & puzzle cleanly when present
        if (savedEditedBoard != null && savedEditedBoard.rows == rows && savedEditedBoard.cols == cols) {
            applyMissingStaticFlags(flags, savedEditedBoard.tileFlags, overwriteStartEnd = true)
        }

        return base.copy(tileFlags = flags)
    }

    /**
     * Computes the exact initial touch cell and optional safe 1-cell nudge target.
     */
    fun planHoldStartAndNudge(
        preBoard: BoardState?,
        rows: Int,
        cols: Int,
        startPreset: StartPointPreset,
        shouldNudge: Boolean
    ): HoldStartPlan {
        val safeRows = rows.coerceAtLeast(1)
        val safeCols = cols.coerceAtLeast(1)
        val total = safeRows * safeCols
        val hasValidBoard = preBoard != null && preBoard.rows == safeRows && preBoard.cols == safeCols &&
            preBoard.tileFlags.size == total && preBoard.cells.size == total

        val preservedEnds = if (hasValidBoard) {
            preBoard!!.tileFlags.indices.filter { (preBoard.tileFlags[it] and TileFlagBits.END_REQUIRED) != 0 }
        } else {
            emptyList()
        }

        // Priority 1: Explicit Traffic Light Green GO Start (`START_ALLOWED`) strictly overrides startPreset!
        val startAllowedIdx = if (hasValidBoard) {
            val candidates = preBoard!!.tileFlags.indices.filter { (preBoard.tileFlags[it] and TileFlagBits.START_ALLOWED) != 0 }
            candidates.minByOrNull { cellEnterPenalty(preBoard, it) }
        } else {
            null
        }

        val (startRow, startCol, anchoredByTl) = if (startAllowedIdx != null) {
            Triple(startAllowedIdx / safeCols, startAllowedIdx % safeCols, true)
        } else {
            when (startPreset) {
                StartPointPreset.BOTTOM_LEFT -> Triple(safeRows - 1, 0, false)
                StartPointPreset.BOTTOM_RIGHT -> Triple(safeRows - 1, safeCols - 1, false)
                StartPointPreset.ANY -> {
                    val defR = (safeRows / 2).coerceIn(0, safeRows - 1)
                    val defC = (safeCols / 2).coerceIn(0, safeCols - 1)
                    if (hasValidBoard && cellEnterPenalty(preBoard!!, defR * safeCols + defC) >= 1_000) {
                        // Pick the safest cell closest to center when center holds a hazard or void
                        val bestIdx = (0 until total).minByOrNull { idx ->
                            val r = idx / safeCols
                            val c = idx % safeCols
                            val centerDist = abs(r - defR) + abs(c - defC)
                            cellEnterPenalty(preBoard, idx) * 100 + centerDist
                        } ?: (defR * safeCols + defC)
                        Triple(bestIdx / safeCols, bestIdx % safeCols, false)
                    } else {
                        Triple(defR, defC, false)
                    }
                }
            }
        }

        val startCell = CellCoord(startRow, startCol)
        val nudgeTarget = if (shouldNudge) {
            pickSafeNudgeTarget(
                startRow = startRow,
                startCol = startCol,
                rows = safeRows,
                cols = safeCols,
                board = if (hasValidBoard) preBoard else null
            )
        } else {
            null
        }

        return HoldStartPlan(
            startCell = startCell,
            nudgeTarget = nudgeTarget,
            anchoredByStartAllowed = anchoredByTl,
            preservedEndIndices = preservedEnds
        )
    }

    /**
     * Picks the safest legal orthogonal neighbor of `(startRow, startCol)` for the 1-cell reveal nudge.
     */
    fun pickSafeNudgeTarget(
        startRow: Int,
        startCol: Int,
        rows: Int,
        cols: Int,
        board: BoardState?
    ): CellCoord? {
        val centerR = (rows - 1) * 0.5f
        val centerC = (cols - 1) * 0.5f
        var bestCell: CellCoord? = null
        var bestScore = Float.POSITIVE_INFINITY

        for ((dr, dc) in ORTHO_DIRS) {
            val nr = startRow + dr
            val nc = startCol + dc
            if (nr !in 0 until rows || nc !in 0 until cols) continue
            val idx = nr * cols + nc
            var penalty = if (board != null) cellEnterPenalty(board, idx).toFloat() else 0f
            // Prefer NOT landing on the Traffic Light red stop cell during the initial reveal nudge
            // so the solver still has full room to build combos and terminate cleanly on END_REQUIRED.
            if (board != null && (board.tileFlags[idx] and TileFlagBits.END_REQUIRED) != 0) {
                penalty += 500f
            }
            val drCenter = nr - centerR
            val dcCenter = nc - centerC
            // Squared Euclidean distance naturally favors interior cells over board-edge cells on ties
            val centerDistSq = drCenter * drCenter + dcCenter * dcCenter
            val totalScore = penalty * 100f + centerDistSq
            if (totalScore < bestScore) {
                bestScore = totalScore
                bestCell = CellCoord(nr, nc)
            }
        }
        return bestCell
    }

    /**
     * Carries static board-level constraints (`END_REQUIRED`, `START_ALLOWED`, `PUZZLE_1/2`) from
     * the multi-frame pre-touch scan and/or user-saved board onto the single-frame revealed band board
     * so pulse-phase dips during finger hold never lose Traffic Light stop cells or puzzle shapes.
     */
    fun prepareRevealedBoardForSolve(
        revealedBoard: BoardState,
        preBoard: BoardState?,
        savedEditedBoard: BoardState?
    ): BoardState {
        val rows = revealedBoard.rows
        val cols = revealedBoard.cols
        val total = rows * cols
        if (revealedBoard.tileFlags.size != total) return revealedBoard

        val flags = revealedBoard.tileFlags.toMutableList()
        if (preBoard != null && preBoard.rows == rows && preBoard.cols == cols && preBoard.tileFlags.size == total) {
            applyMissingStaticFlags(flags, preBoard.tileFlags, overwriteStartEnd = false)
        }
        if (savedEditedBoard != null && savedEditedBoard.rows == rows && savedEditedBoard.cols == cols && savedEditedBoard.tileFlags.size == total) {
            applyMissingStaticFlags(flags, savedEditedBoard.tileFlags, overwriteStartEnd = true)
        }
        return revealedBoard.copy(tileFlags = flags)
    }

    /**
     * Adjusts step-count constraints after a 1-cell reveal nudge already consumed 1 turn step.
     */
    fun adjustRuleConfigAfterNudge(composed: RuleConfig, didNudge: Boolean): RuleConfig {
        if (!didNudge) return composed
        val nextExact = if (composed.exactSteps > 1) composed.exactSteps - 1 else composed.exactSteps
        val nextMin = if (composed.minSteps > 0) (composed.minSteps - 1).coerceAtLeast(0) else 0
        val nextMax = if (composed.exactSteps > 1 || composed.minSteps > 0) {
            (composed.maxSteps - 1).coerceAtLeast(1)
        } else {
            composed.maxSteps
        }
        return composed.copy(
            exactSteps = nextExact,
            minSteps = nextMin,
            maxSteps = nextMax
        )
    }

    private fun cellEnterPenalty(board: BoardState, idx: Int): Int {
        val cell = board.cells[idx]
        val fl = board.tileFlags[idx]
        if (cell.element == Element.EMPTY) return 100_000
        if ((fl and IMMOVABLE_TILE_FLAGS) != 0) return 100_000
        if ((cell.hazards and IMMOVABLE_HAZARDS) != 0) return 100_000
        var p = 0
        if ((fl and INSTANT_STOP_OR_FATAL_TILE_FLAGS) != 0 || (cell.hazards and INSTANT_STOP_OR_FATAL_HAZARDS) != 0) {
            p += 10_000
        }
        if ((fl and RISKY_TILE_FLAGS) != 0 || (cell.hazards and RISKY_HAZARDS) != 0) {
            p += 1_000
        }
        return p
    }

    private fun applyMissingStaticFlags(
        targetFlags: MutableList<Int>,
        sourceFlags: List<Int>,
        overwriteStartEnd: Boolean
    ) {
        if (sourceFlags.size != targetFlags.size) return

        val srcHasStart = sourceFlags.any { (it and TileFlagBits.START_ALLOWED) != 0 }
        val dstHasStart = targetFlags.any { (it and TileFlagBits.START_ALLOWED) != 0 }
        if (srcHasStart && (overwriteStartEnd || !dstHasStart)) {
            for (i in targetFlags.indices) {
                targetFlags[i] = targetFlags[i] and TileFlagBits.START_ALLOWED.inv()
                if ((sourceFlags[i] and TileFlagBits.START_ALLOWED) != 0) {
                    targetFlags[i] = targetFlags[i] or TileFlagBits.START_ALLOWED
                }
            }
        }

        val srcHasEnd = sourceFlags.any { (it and TileFlagBits.END_REQUIRED) != 0 }
        val dstHasEnd = targetFlags.any { (it and TileFlagBits.END_REQUIRED) != 0 }
        if (srcHasEnd && (overwriteStartEnd || !dstHasEnd)) {
            for (i in targetFlags.indices) {
                targetFlags[i] = targetFlags[i] and TileFlagBits.END_REQUIRED.inv()
                if ((sourceFlags[i] and TileFlagBits.END_REQUIRED) != 0) {
                    targetFlags[i] = targetFlags[i] or TileFlagBits.END_REQUIRED
                }
            }
        }

        val srcHasP1 = sourceFlags.any { (it and TileFlagBits.PUZZLE_1) != 0 }
        val dstHasP1 = targetFlags.any { (it and TileFlagBits.PUZZLE_1) != 0 }
        if (srcHasP1 && (overwriteStartEnd || !dstHasP1)) {
            for (i in targetFlags.indices) {
                if (overwriteStartEnd) targetFlags[i] = targetFlags[i] and TileFlagBits.PUZZLE_1.inv()
                if ((sourceFlags[i] and TileFlagBits.PUZZLE_1) != 0) {
                    targetFlags[i] = targetFlags[i] or TileFlagBits.PUZZLE_1
                }
            }
        }

        val srcHasP2 = sourceFlags.any { (it and TileFlagBits.PUZZLE_2) != 0 }
        val dstHasP2 = targetFlags.any { (it and TileFlagBits.PUZZLE_2) != 0 }
        if (srcHasP2 && (overwriteStartEnd || !dstHasP2)) {
            for (i in targetFlags.indices) {
                if (overwriteStartEnd) targetFlags[i] = targetFlags[i] and TileFlagBits.PUZZLE_2.inv()
                if ((sourceFlags[i] and TileFlagBits.PUZZLE_2) != 0) {
                    targetFlags[i] = targetFlags[i] or TileFlagBits.PUZZLE_2
                }
            }
        }
    }
}
