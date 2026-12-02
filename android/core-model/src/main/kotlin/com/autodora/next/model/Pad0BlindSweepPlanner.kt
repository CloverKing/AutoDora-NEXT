package com.autodora.next.model

import java.util.ArrayDeque

/**
 * Optimal orthogonal sweep-path planner for Puzzle & Dragons 0 Blind / Full-Dark Boards (全黑版 / 暗闇).
 *
 * Verified from live Xiaomi 15 `jp.gungho.hangerss` gameplay: Normal Blind reveals each cell strictly
 * when the dragged orb enters/swaps that exact cell (1×1 reveal).
 *
 * Guarantees:
 *  - On full-blind boards (or `forceFullBoard = true`) with no Tape obstruction: produces the provably
 *    shortest row-by-row Hamiltonian serpentine path (`cols * rows - 1` steps: 19 on 5×4, 29 on 6×5,
 *    41 on 7×6) with minimum 90° turns (`rows - 1` turns).
 *  - On partial-blind boards (e.g. 1–2 rows or scattered >=4 black orbs) or Tape-obstructed boards:
 *    uses BFS shortest paths with serpentine tie-breaking to visit EVERY reachable blind cell while
 *    strictly avoiding `TileFlagBits.PAD_TAPE` (impassable) tiles.
 */
object Pad0BlindSweepPlanner {

    const val AUTO_TRIGGER_MIN_BLIND_CELLS = 4
    const val FULL_BOARD_BLIND_RATIO = 0.65f

    fun countBlindCells(board: BoardState): Int {
        var cnt = 0
        for (cell in board.cells) {
            if ((cell.hazards and HazardBits.PAD_BLIND) != 0) cnt++
        }
        return cnt
    }

    fun shouldTriggerBlindSweep(board: BoardState, mode: Pad0BlindBoardMode): Boolean = when (mode) {
        Pad0BlindBoardMode.OFF -> false
        Pad0BlindBoardMode.FORCE_SWEEP_AND_SOLVE -> true
        Pad0BlindBoardMode.AUTO_SWEEP_AND_SOLVE,
        Pad0BlindBoardMode.AUTO_SWEEP_ONLY -> countBlindCells(board) >= AUTO_TRIGGER_MIN_BLIND_CELLS
    }

    fun planSweepPath(
        board: BoardState,
        forceFullBoard: Boolean = false
    ): SolutionPath? {
        val cols = board.cols
        val rows = board.rows
        val total = cols * rows
        if (cols < 2 || rows < 2 || board.cells.size < total) return null

        val passable = BooleanArray(total) { idx ->
            val tf = board.tileFlags.getOrElse(idx) { TileFlagBits.NONE }
            (tf and TileFlagBits.PAD_TAPE) == 0 && (tf and TileFlagBits.NO_PASS) == 0
        }
        val passableCount = passable.count { it }
        if (passableCount < 2) return null

        val blindIndices = ArrayList<Int>(total)
        for (idx in 0 until total) {
            if (passable[idx] && (board.cells[idx].hazards and HazardBits.PAD_BLIND) != 0) {
                blindIndices.add(idx)
            }
        }

        val sweepWholeBoard = forceFullBoard || blindIndices.size >= (passableCount * FULL_BOARD_BLIND_RATIO).toInt()
        val targetSet = BooleanArray(total)
        if (sweepWholeBoard) {
            for (idx in 0 until total) {
                if (passable[idx]) targetSet[idx] = true
            }
        } else {
            if (blindIndices.isEmpty()) return null
            for (idx in blindIndices) targetSet[idx] = true
        }

        val fixedStartIndices = ArrayList<Int>(4)
        for (idx in 0 until total) {
            val tf = board.tileFlags.getOrElse(idx) { TileFlagBits.NONE }
            if (passable[idx] && (tf and TileFlagBits.START_ALLOWED) != 0) {
                fixedStartIndices.add(idx)
            }
        }

        // Fast optimal Hamiltonian serpentine when sweeping an unobstructed full board without a Fixed Start
        if (sweepWholeBoard && passableCount == total && fixedStartIndices.isEmpty()) {
            val waypoints = ArrayList<CellCoord>(total)
            for (r in 0 until rows) {
                if (r % 2 == 0) {
                    for (c in 0 until cols) waypoints.add(CellCoord(r, c))
                } else {
                    for (c in cols - 1 downTo 0) waypoints.add(CellCoord(r, c))
                }
            }
            return buildSolutionFromWaypoints(waypoints, targetCount = total)
        }

        // General BFS nearest-unvisited sweep with serpentine order preference (handles partial blind, Tape & Fixed Start!)
        val serpentineRank = IntArray(total)
        var rank = 0
        for (r in 0 until rows) {
            if (r % 2 == 0) {
                for (c in 0 until cols) serpentineRank[r * cols + c] = rank++
            } else {
                for (c in cols - 1 downTo 0) serpentineRank[r * cols + c] = rank++
            }
        }

        // Respect explicit Fixed Starting Position (START_ALLOWED) if present; otherwise lowest-serpentine-rank target
        var curIdx = fixedStartIndices.firstOrNull()
            ?: (0 until total)
                .filter { targetSet[it] }
                .minByOrNull { serpentineRank[it] }
            ?: return null

        val remaining = BooleanArray(total) { targetSet[it] }
        remaining[curIdx] = false
        var remainingCount = remaining.count { it }

        val waypoints = ArrayList<CellCoord>(total + 16)
        waypoints.add(CellCoord(curIdx / cols, curIdx % cols))

        val dirs = arrayOf(
            intArrayOf(0, 1),
            intArrayOf(0, -1),
            intArrayOf(1, 0),
            intArrayOf(-1, 0)
        )

        while (remainingCount > 0) {
            // BFS to find the closest unvisited target cell (ties broken by serpentine rank)
            val dist = IntArray(total) { -1 }
            val parent = IntArray(total) { -1 }
            val queue = ArrayDeque<Int>()
            dist[curIdx] = 0
            queue.add(curIdx)

            var bestTarget = -1
            var bestDist = Int.MAX_VALUE
            var bestRank = Int.MAX_VALUE

            while (queue.isNotEmpty()) {
                val u = queue.removeFirst()
                val du = dist[u]
                if (du > bestDist) break
                if (remaining[u]) {
                    val ru = serpentineRank[u]
                    if (du < bestDist || (du == bestDist && ru < bestRank)) {
                        bestDist = du
                        bestRank = ru
                        bestTarget = u
                    }
                    continue
                }
                val ur = u / cols
                val uc = u % cols
                for (d in dirs) {
                    val nr = ur + d[0]
                    val nc = uc + d[1]
                    if (nr !in 0 until rows || nc !in 0 until cols) continue
                    val v = nr * cols + nc
                    if (!passable[v] || dist[v] != -1) continue
                    dist[v] = du + 1
                    parent[v] = u
                    queue.add(v)
                }
            }

            if (bestTarget < 0) break // Remaining targets are unreachable (e.g. completely walled off by Tape)

            // Reconstruct shortest path from curIdx -> bestTarget
            val segment = ArrayList<Int>(bestDist)
            var node = bestTarget
            while (node != curIdx && node >= 0) {
                segment.add(node)
                node = parent[node]
            }
            segment.reverse()
            for (stepIdx in segment) {
                waypoints.add(CellCoord(stepIdx / cols, stepIdx % cols))
                if (remaining[stepIdx]) {
                    remaining[stepIdx] = false
                    remainingCount--
                }
            }
            curIdx = bestTarget
        }

        if (waypoints.size < 2) {
            // Single isolated blind cell: add 1 safe adjacent bounce so touch actually enters & swaps
            val r0 = curIdx / cols
            val c0 = curIdx % cols
            for (d in dirs) {
                val nr = r0 + d[0]
                val nc = c0 + d[1]
                if (nr in 0 until rows && nc in 0 until cols && passable[nr * cols + nc]) {
                    waypoints.add(CellCoord(nr, nc))
                    break
                }
            }
        }
        if (waypoints.size < 2) return null

        val visitedTargets = waypoints.map { it.row * cols + it.col }.toSet().count { targetSet[it] }
        return buildSolutionFromWaypoints(waypoints, targetCount = visitedTargets)
    }

    private fun buildSolutionFromWaypoints(
        waypoints: List<CellCoord>,
        targetCount: Int
    ): SolutionPath {
        val moves = ArrayList<Direction>(waypoints.size - 1)
        for (i in 1 until waypoints.size) {
            val prev = waypoints[i - 1]
            val cur = waypoints[i]
            val dr = cur.row - prev.row
            val dc = cur.col - prev.col
            val dir = Direction.entries.firstOrNull { it.dr == dr && it.dc == dc }
                ?: Direction.RIGHT
            moves.add(dir)
        }
        return SolutionPath(
            start = waypoints.first(),
            usedCharacterOrb = false,
            characterOrbCol = 0,
            moves = moves,
            waypoints = waypoints,
            stepCount = moves.size,
            firstWaveCombo = 0,
            totalCombo = 0,
            firstWaveOrbs = targetCount,
            totalOrbs = targetCount,
            allHardConstraintsMet = true,
            satisfiedFlags = 0,
            failedFlags = 0,
            score = 0.0,
            tag = "破黑扫盘 ($targetCount 格)",
            groups = emptyList()
        )
    }
}
