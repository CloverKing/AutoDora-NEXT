#include "autodora/evaluator.hpp"

#include <algorithm>
#include <array>
#include <bit>
#include <cmath>

namespace autodora {

namespace {

constexpr double kHardViolation = 100000.0;

inline int manhattanIdx(uint8_t a, uint8_t b, uint8_t cols) noexcept {
    return std::abs(static_cast<int>(a / cols) - static_cast<int>(b / cols)) +
           std::abs(static_cast<int>(a % cols) - static_cast<int>(b % cols));
}

inline uint64_t orthogonalNeighborsMask(uint64_t mask, uint8_t cols, uint8_t rows) noexcept {
    uint64_t out = 0;
    const uint8_t n = static_cast<uint8_t>(cols * rows);
    for (uint8_t idx = 0; idx < n; ++idx) {
        if ((mask & bitOf(idx)) == 0) continue;
        const int r = idx / cols;
        const int c = idx % cols;
        if (r > 0)        out |= bitOf(static_cast<uint8_t>(idx - cols));
        if (r + 1 < rows) out |= bitOf(static_cast<uint8_t>(idx + cols));
        if (c > 0)        out |= bitOf(static_cast<uint8_t>(idx - 1));
        if (c + 1 < cols) out |= bitOf(static_cast<uint8_t>(idx + 1));
    }
    return out;
}

// Compute sum of distances from target empty slots to nearest available matching orbs outside mask
// + cursor proximity attraction so Beam Search steers the finger directly to fetch missing orbs!
double computePullDistanceShaping(
    const BoardState& board,
    uint64_t targetMask,
    Element el,
    bool requireEnchanted,
    uint8_t cursorIdx,
    double perMissingWeight,
    double enchantedWeight
) noexcept {
    const uint8_t n = board.cellCount();
    const uint8_t cols = board.cols;

    std::array<uint8_t, kMaxCells> avail{};
    uint8_t availCount = 0;
    bool hasEnchInside = false;
    std::array<uint8_t, kMaxCells> availEnch{};
    uint8_t availEnchCount = 0;

    for (uint8_t i = 0; i < n; ++i) {
        const Cell& c = board.cells[i];
        if (c.element != el || c.isUnmatchableHazard()) continue;
        if (targetMask & bitOf(i)) {
            if (c.variant == Variant::Enchanted) hasEnchInside = true;
        } else if (!c.isImmovable()) {
            avail[availCount++] = i;
            if (c.variant == Variant::Enchanted) availEnch[availEnchCount++] = i;
        }
    }

    double penalty = 0.0;
    uint64_t usedAvail = 0;
    int minCursorToWork = 12;

    for (uint8_t i = 0; i < n; ++i) {
        if ((targetMask & bitOf(i)) == 0) continue;
        if (board.cells[i].element == el) continue;
        int bestD = 12;
        uint8_t bestJ = 255;
        for (uint8_t k = 0; k < availCount; ++k) {
            const uint8_t j = avail[k];
            if (usedAvail & bitOf(j)) continue;
            const int d = manhattanIdx(i, j, cols);
            if (d < bestD) {
                bestD = d;
                bestJ = j;
            }
        }
        if (bestJ != 255) {
            usedAvail |= bitOf(bestJ);
            const int cd = std::min(manhattanIdx(cursorIdx, bestJ, cols), manhattanIdx(cursorIdx, i, cols));
            if (cd < minCursorToWork) minCursorToWork = cd;
        }
        penalty -= static_cast<double>(bestD) * perMissingWeight;
    }

    if (requireEnchanted && !hasEnchInside && availEnchCount > 0) {
        int bestEnchD = 12;
        uint8_t bestEnchIdx = availEnch[0];
        for (uint8_t i = 0; i < n; ++i) {
            if ((targetMask & bitOf(i)) == 0) continue;
            for (uint8_t k = 0; k < availEnchCount; ++k) {
                const int d = manhattanIdx(i, availEnch[k], cols);
                if (d < bestEnchD) {
                    bestEnchD = d;
                    bestEnchIdx = availEnch[k];
                }
            }
        }
        penalty -= static_cast<double>(bestEnchD) * enchantedWeight;
        const int cd = manhattanIdx(cursorIdx, bestEnchIdx, cols);
        if (cd < minCursorToWork) minCursorToWork = cd;
    }

    // Guide finger towards the missing orb or empty puzzle slot!
    penalty -= static_cast<double>(minCursorToWork) * 38.0;
    return penalty;
}

bool evaluatePuzzleMask(
    const BoardState& boardAfterMoves,
    const SimulationResult& sim,
    uint64_t puzzleMask,
    const PuzzleShieldRule& pRule,
    uint8_t cursorIdx,
    double& shapingOut
) noexcept {
    if (!pRule.enabled || puzzleMask == 0) return true;

    const uint8_t targetSize = static_cast<uint8_t>(std::popcount(puzzleMask));
    const uint8_t n = boardAfterMoves.cellCount();

    // Check exact satisfaction against Wave 1 match groups FIRST
    for (uint8_t gi = 0; gi < sim.groupCount; ++gi) {
        const MatchGroup& g = sim.groups[gi];
        if (g.wave != 1) continue;
        if (pRule.requiredElement >= 0 && static_cast<int8_t>(g.element) != pRule.requiredElement) {
            continue;
        }
        if (pRule.requireEnchanted && g.enchantedCount == 0) {
            continue;
        }
        if (pRule.requireAnyRace && g.raceCount == 0) {
            continue;
        }
        if (pRule.requiredRaceTypesMask != 0 && (g.raceTypesMask & pRule.requiredRaceTypesMask) == 0) {
            continue;
        }
        if (pRule.strictNoExternalTouch) {
            if (g.cellMask == puzzleMask) {
                const uint64_t extNeighbors =
                    orthogonalNeighborsMask(puzzleMask, boardAfterMoves.cols, boardAfterMoves.rows) & ~puzzleMask;
                bool externalLeak = false;
                for (uint8_t i = 0; i < n; ++i) {
                    if ((extNeighbors & bitOf(i)) != 0 && boardAfterMoves.cells[i].element == g.element) {
                        externalLeak = true;
                        break;
                    }
                }
                if (!externalLeak) {
                    shapingOut += static_cast<double>(targetSize) * 1000.0;
                    return true;
                }
            }
        } else if ((g.cellMask & puzzleMask) == puzzleMask) {
            shapingOut += static_cast<double>(targetSize) * 1000.0;
            return true;
        }
    }

    // Not yet solved: compute laser-guided shaping for the best viable color
    std::array<uint8_t, kNumElements> countsInMask{};
    std::array<uint8_t, kNumElements> enchInMask{};
    std::array<uint8_t, kNumElements> raceInMask{};
    for (uint8_t i = 0; i < n; ++i) {
        if ((puzzleMask & bitOf(i)) == 0) continue;
        const Cell& c = boardAfterMoves.cells[i];
        if (!c.isMatchable()) continue;
        const uint8_t e = static_cast<uint8_t>(c.element);
        countsInMask[e]++;
        if (c.variant == Variant::Enchanted) enchInMask[e]++;
        const bool raceMatch = (pRule.requiredRaceTypesMask != 0)
            ? ((raceBit(c.race) & pRule.requiredRaceTypesMask) != 0)
            : (pRule.requireAnyRace && (c.variant == Variant::Race || c.race != RaceType::None));
        if (raceMatch) raceInMask[e]++;
    }

    double bestCandShaping = -1e9;
    const uint64_t extNeighbors =
        orthogonalNeighborsMask(puzzleMask, boardAfterMoves.cols, boardAfterMoves.rows) & ~puzzleMask;
    const bool needRace = (pRule.requiredRaceTypesMask != 0) || pRule.requireAnyRace;

    for (uint8_t e = 0; e < kNumElements; ++e) {
        if (pRule.requiredElement >= 0 && static_cast<int8_t>(e) != pRule.requiredElement) continue;
        if (sim.initialElementCounts[e] < targetSize) continue;

        double s = static_cast<double>(countsInMask[e]) * 800.0;
        if (pRule.requireEnchanted && enchInMask[e] > 0) s += 550.0;
        if (needRace) {
            if (raceInMask[e] > 0) {
                s += 600.0;
            } else {
                // Pull nearest qualifying race orb of element `e` into puzzleMask
                int bestRaceD = 12;
                for (uint8_t i = 0; i < n; ++i) {
                    const Cell& c = boardAfterMoves.cells[i];
                    if (c.element != static_cast<Element>(e) || c.isImmovable() || c.isUnmatchableHazard()) continue;
                    const bool okR = (pRule.requiredRaceTypesMask != 0)
                        ? ((raceBit(c.race) & pRule.requiredRaceTypesMask) != 0)
                        : (c.variant == Variant::Race || c.race != RaceType::None);
                    if (!okR) continue;
                    for (uint8_t p = 0; p < n; ++p) {
                        if ((puzzleMask & bitOf(p)) == 0) continue;
                        const int d = manhattanIdx(i, p, boardAfterMoves.cols);
                        if (d < bestRaceD) bestRaceD = d;
                    }
                }
                s -= static_cast<double>(bestRaceD) * 240.0;
            }
        }
        s += computePullDistanceShaping(boardAfterMoves, puzzleMask, static_cast<Element>(e),
                                        pRule.requireEnchanted, cursorIdx, 140.0, 260.0);

        if (pRule.strictNoExternalTouch) {
            uint8_t leakCount = 0;
            uint8_t minDistCursorToLeak = 255;
            const uint8_t curR = cursorIdx / boardAfterMoves.cols;
            const uint8_t curC = cursorIdx % boardAfterMoves.cols;
            for (uint8_t i = 0; i < n; ++i) {
                if ((extNeighbors & bitOf(i)) != 0 && boardAfterMoves.cells[i].element == static_cast<Element>(e)) {
                    leakCount++;
                    const uint8_t r = i / boardAfterMoves.cols;
                    const uint8_t c = i % boardAfterMoves.cols;
                    const uint8_t d = static_cast<uint8_t>(std::abs(int(r) - int(curR)) + std::abs(int(c) - int(curC)));
                    if (d < minDistCursorToLeak) minDistCursorToLeak = d;
                }
            }
            if (countsInMask[e] < targetSize) {
                // While still assembling the puzzle interior, keep leak penalty gentle (< pull reward 140)
                // so the beam is never blocked from pulling missing orbs across the boundary into the puzzle!
                s -= static_cast<double>(leakCount) * 35.0;
            } else {
                // All puzzle cells filled! Strongly penalize external leaks and attract cursor to push leaks away!
                s -= static_cast<double>(leakCount) * 520.0;
                if (leakCount > 0 && minDistCursorToLeak < 255) {
                    s += 160.0 / static_cast<double>(minDistCursorToLeak + 1);
                }
            }
        }
        if (s > bestCandShaping) bestCandShaping = s;
    }

    if (bestCandShaping > -1e8) {
        shapingOut += bestCandShaping;
    }
    return false;
}

double computeCrossShaping(
    const BoardState& board,
    const SimulationResult& sim,
    const CrossShieldRule& cRule,
    uint8_t cursorIdx,
    uint64_t excludeCellsMask = 0,
    uint8_t excludeElemMask = 0,
    uint8_t neededCount = 1
) noexcept {
    const uint8_t cols = board.cols;
    const uint8_t rows = board.rows;
    const uint8_t n = board.cellCount();

    auto findBest = [&](uint64_t skipMask, uint8_t skipElems, uint64_t& outMask, uint8_t& outElem) -> double {
        double best = -1e9;
        outMask = 0;
        outElem = 255;
        for (uint8_t r = 1; r + 1 < rows; ++r) {
            for (uint8_t c = 1; c + 1 < cols; ++c) {
                const uint64_t crossMask =
                    bitOf(cellIndex(r, c, cols)) |
                    bitOf(cellIndex(static_cast<uint8_t>(r - 1), c, cols)) |
                    bitOf(cellIndex(static_cast<uint8_t>(r + 1), c, cols)) |
                    bitOf(cellIndex(r, static_cast<uint8_t>(c - 1), cols)) |
                    bitOf(cellIndex(r, static_cast<uint8_t>(c + 1), cols));
                if ((crossMask & board.validMask) != crossMask) continue;
                if ((crossMask & (board.stormMask | board.shatteredMask | skipMask)) != 0) continue;

                const uint64_t extMask = orthogonalNeighborsMask(crossMask, cols, rows) & ~crossMask;

                const uint8_t eStart = (cRule.requiredElement >= 0) ? static_cast<uint8_t>(cRule.requiredElement) : 0;
                const uint8_t eEnd   = (cRule.requiredElement >= 0) ? static_cast<uint8_t>(cRule.requiredElement + 1) : kNumElements;

                for (uint8_t e = eStart; e < eEnd; ++e) {
                    if (cRule.requiredElementsMask != 0 && (cRule.requiredElementsMask & (1u << e)) == 0) continue;
                    if (cRule.requireDistinctColors && (skipElems & (1u << e)) != 0) continue;
                    if (sim.initialElementCounts[e] < 5) continue;
                    const Element el = static_cast<Element>(e);
                    uint8_t filled = 0;
                    for (uint8_t i = 0; i < n; ++i) {
                        if ((crossMask & bitOf(i)) != 0 && board.cells[i].element == el) filled++;
                    }
                    if (filled == 0) continue;

                    double val = static_cast<double>(filled) * 700.0;
                    val += computePullDistanceShaping(board, crossMask, el, false, cursorIdx, 130.0, 0.0);

                    if (cRule.strict5Orbs) {
                        uint8_t leaks = 0;
                        for (uint8_t i = 0; i < n; ++i) {
                            if ((extMask & bitOf(i)) != 0 && board.cells[i].element == el) leaks++;
                        }
                        val -= static_cast<double>(leaks) * 280.0;
                    }

                    if (val > best) {
                        best = val;
                        outMask = crossMask;
                        outElem = e;
                    }
                }
            }
        }
        return best;
    };

    uint64_t best1Mask = 0;
    uint8_t best1Elem = 255;
    const double best1 = findBest(excludeCellsMask, excludeElemMask, best1Mask, best1Elem);
    double total = 0.0;
    if (best1 > -1e8) {
        total += best1;
        if (neededCount >= 2 && best1Mask != 0) {
            uint64_t best2Mask = 0;
            uint8_t best2Elem = 255;
            const uint8_t nextSkipElems = (cRule.requireDistinctColors && best1Elem < kNumElements)
                ? static_cast<uint8_t>(excludeElemMask | (1u << best1Elem))
                : excludeElemMask;
            const double best2 = findBest(excludeCellsMask | best1Mask, nextSkipElems, best2Mask, best2Elem);
            if (best2 > -1e8) total += best2 * 0.72;
        }
    }
    return total;
}

// Laser-guided shaping for exact 5-orb L-shape (#16 L字限盾), T-shape (#15 T字限盾), 2x2 and 3x3 Squares
double computeLTShaping(
    const BoardState& board,
    const SimulationResult& sim,
    bool wantL,
    bool wantT,
    uint8_t lElemMask,
    uint8_t tElemMask,
    bool strict5,
    uint8_t cursorIdx,
    uint64_t excludeLCells = 0,
    uint64_t excludeTCells = 0,
    uint8_t neededL = 1,
    uint8_t neededT = 1
) noexcept {
    const uint8_t cols = board.cols;
    const uint8_t rows = board.rows;
    const uint8_t n = board.cellCount();

    // 4 L-orientations and 4 T-orientations inside a 3x3 bounding box (dr, dc in 0..2)
    static constexpr std::array<std::array<std::pair<uint8_t, uint8_t>, 5>, 4> kLTemplates = {{
        {{{0,0},{1,0},{2,0},{2,1},{2,2}}}, // standard L
        {{{0,0},{0,1},{0,2},{1,0},{2,0}}}, // top-left Γ
        {{{0,0},{0,1},{0,2},{1,2},{2,2}}}, // top-right ┐
        {{{0,2},{1,2},{2,2},{2,0},{2,1}}}  // bottom-right ┘
    }};
    static constexpr std::array<std::array<std::pair<uint8_t, uint8_t>, 5>, 4> kTTemplates = {{
        {{{0,0},{0,1},{0,2},{1,1},{2,1}}}, // T pointing down
        {{{2,0},{2,1},{2,2},{1,1},{0,1}}}, // ┴ pointing up
        {{{0,0},{1,0},{2,0},{1,1},{1,2}}}, // ├ pointing right
        {{{0,2},{1,2},{2,2},{1,1},{1,0}}}  // ┤ pointing left
    }};

    auto bestForTemplates = [&](const auto& templates, uint8_t allowedElemMask, uint64_t excludeCells, uint8_t neededCount) -> double {
        auto findOne = [&](uint64_t skipCells, uint64_t& outMask) -> double {
            double best = -1e9;
            outMask = 0;
            for (uint8_t r0 = 0; r0 + 2 < rows; ++r0) {
                for (uint8_t c0 = 0; c0 + 2 < cols; ++c0) {
                    for (const auto& tpl : templates) {
                        uint64_t mask = 0;
                        for (const auto& [dr, dc] : tpl) {
                            mask |= bitOf(cellIndex(static_cast<uint8_t>(r0 + dr), static_cast<uint8_t>(c0 + dc), cols));
                        }
                        if ((mask & board.validMask) != mask) continue;
                        if ((mask & (board.stormMask | board.shatteredMask | board.sealedStoneMask | skipCells)) != 0) continue;
                        const uint64_t extMask = orthogonalNeighborsMask(mask, cols, rows) & ~mask;

                        for (uint8_t e = 0; e < kNumElements; ++e) {
                            if (allowedElemMask != 0 && (allowedElemMask & (1u << e)) == 0) continue;
                            if (sim.initialElementCounts[e] < 5) continue;
                            const Element el = static_cast<Element>(e);
                            uint8_t filled = 0;
                            for (uint8_t i = 0; i < n; ++i) {
                                if ((mask & bitOf(i)) != 0 && board.cells[i].element == el) filled++;
                            }
                            if (filled < 2) continue;
                            double val = static_cast<double>(filled) * 680.0;
                            val += computePullDistanceShaping(board, mask, el, false, cursorIdx, 125.0, 0.0);
                            if (strict5) {
                                uint8_t leaks = 0;
                                for (uint8_t i = 0; i < n; ++i) {
                                    if ((extMask & bitOf(i)) != 0 && board.cells[i].element == el) leaks++;
                                }
                                val -= static_cast<double>(leaks) * (filled == 5 ? 460.0 : 110.0);
                            }
                            if (val > best) {
                                best = val;
                                outMask = mask;
                            }
                        }
                    }
                }
            }
            return best;
        };

        uint64_t best1Mask = 0;
        const double best1 = findOne(excludeCells, best1Mask);
        double total = 0.0;
        if (best1 > -1e8) {
            total += best1;
            if (neededCount >= 2 && best1Mask != 0) {
                uint64_t best2Mask = 0;
                const double best2 = findOne(excludeCells | best1Mask, best2Mask);
                if (best2 > -1e8) total += best2 * 0.72;
            }
        }
        return total;
    };

    double total = 0.0;
    if (wantL) total += bestForTemplates(kLTemplates, lElemMask, excludeLCells, neededL);
    if (wantT) total += bestForTemplates(kTTemplates, tElemMask, excludeTCells, neededT);
    return total;
}

double computeSquareShaping(
    const BoardState& board,
    const SimulationResult& sim,
    uint8_t sideLen,
    uint8_t allowedElemMask,
    bool strictExact,
    uint8_t cursorIdx,
    uint64_t excludeCells = 0,
    uint8_t neededCount = 1
) noexcept {
    const uint8_t cols = board.cols;
    const uint8_t rows = board.rows;
    const uint8_t n = board.cellCount();
    const uint8_t targetOrbs = static_cast<uint8_t>(sideLen * sideLen);
    if (cols < sideLen || rows < sideLen) return 0.0;

    auto findOne = [&](uint64_t skipCells, uint64_t& outMask) -> double {
        double best = -1e9;
        outMask = 0;
        for (uint8_t r0 = 0; r0 + sideLen <= rows; ++r0) {
            for (uint8_t c0 = 0; c0 + sideLen <= cols; ++c0) {
                uint64_t mask = 0;
                for (uint8_t dr = 0; dr < sideLen; ++dr) {
                    for (uint8_t dc = 0; dc < sideLen; ++dc) {
                        mask |= bitOf(cellIndex(static_cast<uint8_t>(r0 + dr), static_cast<uint8_t>(c0 + dc), cols));
                    }
                }
                if ((mask & board.validMask) != mask) continue;
                if ((mask & (board.stormMask | board.shatteredMask | board.sealedStoneMask | skipCells)) != 0) continue;
                const uint64_t extMask = orthogonalNeighborsMask(mask, cols, rows) & ~mask;

                for (uint8_t e = 0; e < kNumElements; ++e) {
                    if (allowedElemMask != 0 && (allowedElemMask & (1u << e)) == 0) continue;
                    if (sim.initialElementCounts[e] < targetOrbs) continue;
                    const Element el = static_cast<Element>(e);
                    uint8_t filled = 0;
                    for (uint8_t i = 0; i < n; ++i) {
                        if ((mask & bitOf(i)) != 0 && board.cells[i].element == el) filled++;
                    }
                    if (filled < 2) continue;
                    double val = static_cast<double>(filled) * (sideLen >= 3 ? 760.0 : 620.0);
                    val += computePullDistanceShaping(board, mask, el, false, cursorIdx, 135.0, 0.0);
                    if (strictExact) {
                        uint8_t leaks = 0;
                        for (uint8_t i = 0; i < n; ++i) {
                            if ((extMask & bitOf(i)) != 0 && board.cells[i].element == el) leaks++;
                        }
                        val -= static_cast<double>(leaks) * (filled == targetOrbs ? 440.0 : 80.0);
                    }
                    if (val > best) {
                        best = val;
                        outMask = mask;
                    }
                }
            }
        }
        return best;
    };

    uint64_t best1Mask = 0;
    const double best1 = findOne(excludeCells, best1Mask);
    double total = 0.0;
    if (best1 > -1e8) {
        total += best1;
        if (neededCount >= 2 && best1Mask != 0) {
            uint64_t best2Mask = 0;
            const double best2 = findOne(excludeCells | best1Mask, best2Mask);
            if (best2 > -1e8) total += best2 * 0.72;
        }
    }
    return total;
}

double computeAnchorOrbShaping(const BoardState& board, uint8_t anchorIdx, uint8_t cursorIdx, double scale) noexcept {
    const Cell& anchor = board.cells[anchorIdx];
    if (!anchor.isMatchable() || anchor.isUnmatchableHazard()) return 0.0;
    const uint64_t noElimMask = board.stormMask | board.shatteredMask | board.sealedStoneMask | board.charOrbPassMask;
    if ((noElimMask & bitOf(anchorIdx)) != 0) return 0.0;
    const Element el = anchor.element;
    const uint8_t cols = board.cols;
    const uint8_t n = board.cellCount();
    const int ar = anchorIdx / cols;
    const int ac = anchorIdx % cols;

    auto canSlotAccept = [&](uint8_t s) noexcept -> bool {
        const uint64_t sb = bitOf(s);
        if ((board.validMask & sb) == 0 || (noElimMask & sb) != 0) return false;
        const Cell& sc = board.cells[s];
        if (sc.isUnmatchableHazard()) return false;
        if (sc.element == el) return true;
        if (sc.isImmovable()) return false;
        if ((sc.hazards & (HazardBits::Electrified | HazardBits::PurgatoryFire)) != 0) return false;
        if ((board.noPassMask & sb) != 0) return false;
        return true;
    };

    auto canUseOrbForSlot = [&](uint8_t i, uint8_t slot) noexcept -> bool {
        if (i == anchorIdx) return false;
        const Cell& ic = board.cells[i];
        if (ic.element != el || ic.isUnmatchableHazard()) return false;
        if (i == slot) return true;
        const uint64_t ib = bitOf(i);
        if (ic.isImmovable()) return false;
        if ((ic.hazards & (HazardBits::Electrified | HazardBits::PurgatoryFire)) != 0) return false;
        if ((ib & (board.stormMask | board.noPassMask)) != 0) return false;
        return true;
    };

    double bestVal = -1e9;

    auto checkPairSlots = [&](int r1, int c1, int r2, int c2) {
        if (!board.inBounds(r1, c1) || !board.inBounds(r2, c2)) return;
        const uint8_t s1 = cellIndex(static_cast<uint8_t>(r1), static_cast<uint8_t>(c1), cols);
        const uint8_t s2 = cellIndex(static_cast<uint8_t>(r2), static_cast<uint8_t>(c2), cols);
        if (!canSlotAccept(s1) || !canSlotAccept(s2)) return;

        int d1 = 12, d2 = 12;
        uint8_t used1 = 255, used2 = 255;
        for (uint8_t i = 0; i < n; ++i) {
            if (!canUseOrbForSlot(i, s1)) continue;
            const int d = manhattanIdx(s1, i, cols);
            if (d < d1) { d1 = d; used1 = i; }
        }
        for (uint8_t i = 0; i < n; ++i) {
            if (i == used1 || !canUseOrbForSlot(i, s2)) continue;
            const int d = manhattanIdx(s2, i, cols);
            if (d < d2) { d2 = d; used2 = i; }
        }
        if (used1 == 255 || used2 == 255) return;

        int cd = 12;
        if (d1 > 0) cd = std::min(cd, manhattanIdx(cursorIdx, used1, cols));
        if (d2 > 0) cd = std::min(cd, manhattanIdx(cursorIdx, used2, cols));
        if (d1 == 0 && d2 == 0) cd = 0;

        const bool anchorFixed = anchor.isImmovable() ||
                                 (anchor.hazards & (HazardBits::Electrified | HazardBits::PurgatoryFire)) != 0 ||
                                 (board.burningTileMask & bitOf(anchorIdx)) != 0;
        const int alignedCnt = anchorFixed ? ((d1 == 0 ? 1 : 0) + (d2 == 0 ? 1 : 0)) : 0;
        const double val = (14.0 - static_cast<double>(std::min(d1 + d2, 14))) * scale +
                           static_cast<double>(alignedCnt) * (scale * 0.45) -
                           static_cast<double>(cd) * (scale * 0.25);
        if (val > bestVal) bestVal = val;
    };

    checkPairSlots(ar, ac + 1, ar, ac + 2);
    checkPairSlots(ar, ac - 1, ar, ac + 1);
    checkPairSlots(ar, ac - 2, ar, ac - 1);
    checkPairSlots(ar + 1, ac, ar + 2, ac);
    checkPairSlots(ar - 1, ac, ar + 1, ac);
    checkPairSlots(ar - 2, ac, ar - 1, ac);

    return (bestVal > -1e8) ? bestVal : 0.0;
}

// Universal high-combo shaping: adjacent pairs + compactness of remaining 3+-orb color clusters!
double computeClusterShaping(const BoardState& settled, const RuleConfig& rules) noexcept {
    const uint8_t cols = settled.cols;
    const uint8_t rows = settled.rows;
    double score = 0.0;

    std::array<std::array<uint8_t, kMaxCells>, kNumElements> positions{};
    std::array<uint8_t, kNumElements> counts{};

    for (uint8_t r = 0; r < rows; ++r) {
        for (uint8_t c = 0; c < cols; ++c) {
            const uint8_t idx = cellIndex(r, c, cols);
            const Cell& cell = settled.cells[idx];
            if (!cell.isMatchable() || cell.isUnmatchableHazard()) continue;
            if (!isBasicElement(cell.element)) continue;
            const uint8_t e = static_cast<uint8_t>(cell.element);
            const auto& er = rules.elementRules[e];
            if (er.timing == MatchTiming::ForbidAll || er.priority == ElementPriority::Reserve) continue;

            positions[e][counts[e]++] = idx;

            const double w = (er.priority == ElementPriority::High) ? 18.0 : 12.0;
            if (c + 1 < cols && settled.at(r, static_cast<uint8_t>(c + 1)).element == cell.element) {
                score += w;
            }
            if (r + 1 < rows && settled.at(static_cast<uint8_t>(r + 1), c).element == cell.element) {
                score += w;
            }
        }
    }

    // Reward compact remaining triplets (pulls distant 3rd orb toward an existing pair!)
    for (uint8_t e = 0; e < kNumElements; ++e) {
        const uint8_t req = rules.elementRules[e].minMatchCount;
        if (counts[e] < req || req < 2) continue;
        // Find minimum sum of distances from any orb of color e to its nearest (req-1) same-color neighbors
        int bestSpan = 100;
        for (uint8_t i = 0; i < counts[e]; ++i) {
            int d1 = 20, d2 = 20;
            for (uint8_t j = 0; j < counts[e]; ++j) {
                if (i == j) continue;
                const int d = manhattanIdx(positions[e][i], positions[e][j], cols);
                if (d < d1) { d2 = d1; d1 = d; }
                else if (d < d2) { d2 = d; }
            }
            const int span = (req == 2) ? d1 : (d1 + d2);
            if (span < bestSpan) bestSpan = span;
        }
        score += (12.0 - static_cast<double>(std::min(bestSpan, 12))) * 4.5;
    }

    return score;
}

} // namespace

EvalResult evaluateCandidate(
    const BoardState& boardAfterMoves,
    const SimulationResult& sim,
    const PathMetrics& path,
    const RuleConfig& rules
) {
    EvalResult ev;
    uint32_t sat = 0;
    uint32_t fail = 0;
    double penalty = 0.0;
    double shaping = 0.0;
    double soft = 0.0;
    bool unmetFocusShield = false;

    auto markFail = [&](uint32_t bit, double mult = 1.0) {
        fail |= bit;
        penalty += kHardViolation * mult;
    };
    auto markSat = [&](uint32_t bit) {
        sat |= bit;
    };

    const uint8_t totalCells = boardAfterMoves.cellCount();

    // =========================================================================
    // 1. TRAFFIC LIGHT, CHECKPOINTS, STEPS & BURNING LIMITS
    // =========================================================================
    if (boardAfterMoves.endMask != 0) {
        if ((boardAfterMoves.endMask & bitOf(path.endIdx)) != 0) {
            markSat(ShieldStatusBits::TrafficLight);
        } else {
            markFail(ShieldStatusBits::TrafficLight, 1.5);
            int minDist = 100;
            for (uint8_t i = 0; i < totalCells; ++i) {
                if (boardAfterMoves.endMask & bitOf(i)) {
                    const int d = manhattanIdx(path.endIdx, i, boardAfterMoves.cols);
                    if (d < minDist) minDist = d;
                }
            }
            shaping -= static_cast<double>(minDist) * 200.0;
        }
    }

    if (boardAfterMoves.checkpointCount > 0) {
        if (path.checkpointsReached >= boardAfterMoves.checkpointCount) {
            markSat(ShieldStatusBits::TrafficLight);
        } else {
            const uint8_t missing = static_cast<uint8_t>(boardAfterMoves.checkpointCount - path.checkpointsReached);
            markFail(ShieldStatusBits::TrafficLight, static_cast<double>(missing));
            shaping += static_cast<double>(path.checkpointsReached) * 400.0;
            const uint8_t nextCp = boardAfterMoves.orderedCheckpoints[path.checkpointsReached];
            shaping -= static_cast<double>(manhattanIdx(path.endIdx, nextCp, boardAfterMoves.cols)) * 120.0;
        }
    }

    if (boardAfterMoves.endForbiddenMask != 0) {
        if ((boardAfterMoves.endForbiddenMask & bitOf(path.endIdx)) != 0) {
            markFail(ShieldStatusBits::TrafficLight, 1.5);
            shaping -= 600.0;
        } else {
            markSat(ShieldStatusBits::TrafficLight);
        }
    }

    if (rules.exactSteps >= 0) {
        if (path.stepCount == static_cast<uint8_t>(rules.exactSteps)) {
            markSat(ShieldStatusBits::StepLimit);
        } else {
            const int diff = std::abs(static_cast<int>(path.stepCount) - static_cast<int>(rules.exactSteps));
            markFail(ShieldStatusBits::StepLimit, 1.0);
            shaping -= static_cast<double>(diff) * 200.0;
        }
    } else {
        bool stepOk = true;
        if (path.stepCount > rules.maxSteps) {
            stepOk = false;
            markFail(ShieldStatusBits::StepLimit, 2.0);
        }
        if (rules.minSteps > 0 && path.stepCount < rules.minSteps) {
            stepOk = false;
            markFail(ShieldStatusBits::StepLimit, 1.0);
            shaping -= static_cast<double>(rules.minSteps - path.stepCount) * 180.0;
        }
        if (stepOk && rules.minSteps > 0) {
            markSat(ShieldStatusBits::StepLimit);
        }
    }

    if (path.burningTileHits > rules.maxBurningTileHurts) {
        markFail(ShieldStatusBits::BurningLimit, static_cast<double>(path.burningTileHits - rules.maxBurningTileHurts));
    } else if (boardAfterMoves.burningTileMask != 0) {
        markSat(ShieldStatusBits::BurningLimit);
    }
    if (boardAfterMoves.scorchingTileMask != 0) {
        if (sim.scorchingOrbsCleared > rules.maxBurningTileHurts) {
            markFail(ShieldStatusBits::BurningLimit, static_cast<double>(sim.scorchingOrbsCleared - rules.maxBurningTileHurts));
            shaping -= static_cast<double>(sim.scorchingOrbsCleared) * 420.0;
        } else {
            markSat(ShieldStatusBits::BurningLimit);
        }
    }
    if (rules.trailBurningEnabled) {
        if (path.trailBurningHits > rules.maxTrailHurts) {
            markFail(ShieldStatusBits::BurningLimit, static_cast<double>(path.trailBurningHits - rules.maxTrailHurts));
        } else {
            markSat(ShieldStatusBits::BurningLimit);
        }
    }

    if (boardAfterMoves.miasmaMask != 0) {
        if (path.miasmaHits > rules.maxMiasmaHits) {
            markFail(ShieldStatusBits::MiasmaLimit, static_cast<double>(path.miasmaHits - rules.maxMiasmaHits));
        } else {
            markSat(ShieldStatusBits::MiasmaLimit);
        }
    }
    if (boardAfterMoves.mudSwampMask != 0) {
        if (path.mudHits > rules.maxMudHits) {
            markFail(ShieldStatusBits::MiasmaLimit, static_cast<double>(path.mudHits - rules.maxMudHits) * 1.4);
        } else {
            markSat(ShieldStatusBits::MiasmaLimit);
        }
    }

    if (rules.requiredUniqueCellsVisited > 0) {
        if (path.uniqueCellsVisited >= rules.requiredUniqueCellsVisited) {
            markSat(ShieldStatusBits::TrailCellsGoal);
            shaping += 1200.0;
        } else {
            markFail(ShieldStatusBits::TrailCellsGoal, 1.0);
            shaping += static_cast<double>(path.uniqueCellsVisited) * 240.0;
        }
    }

    // Character Orb Pass & End Terrain Constraints (角色符石通行/停放地型)
    // Official #78: CharOrbPass is a one-way entry barrier + no-match inside terrain;
    // ONLY enforce visiting all CharOrbPass cells when `rules.requireCharOrbPass` is explicitly requested!
    if (rules.requireCharOrbPass && boardAfterMoves.charOrbPassMask != 0) {
        const uint64_t missingPass = boardAfterMoves.charOrbPassMask & ~path.charOrbVisitedMask;
        if (missingPass == 0) {
            markSat(ShieldStatusBits::CharOrbTerrain);
            shaping += 1400.0;
        } else {
            const uint8_t missCnt = static_cast<uint8_t>(std::popcount(missingPass));
            const uint8_t hitCnt = static_cast<uint8_t>(std::popcount(boardAfterMoves.charOrbPassMask & path.charOrbVisitedMask));
            markFail(ShieldStatusBits::CharOrbTerrain, static_cast<double>(missCnt));
            shaping += static_cast<double>(hitCnt) * 420.0;
            int minDist = 100;
            for (uint8_t i = 0; i < totalCells; ++i) {
                if (missingPass & bitOf(i)) {
                    const int d = manhattanIdx(path.endIdx, i, boardAfterMoves.cols);
                    if (d < minDist) minDist = d;
                }
            }
            shaping -= static_cast<double>(minDist) * 140.0;
        }
    }
    if ((rules.requireCharOrbEnd || boardAfterMoves.charOrbEndMask != 0) && boardAfterMoves.charOrbEndMask != 0) {
        if (path.charOrbEndIdx < totalCells && (boardAfterMoves.charOrbEndMask & bitOf(path.charOrbEndIdx)) != 0) {
            markSat(ShieldStatusBits::CharOrbTerrain);
            shaping += 1200.0;
        } else {
            markFail(ShieldStatusBits::CharOrbTerrain, 1.5);
            int minDist = 100;
            for (uint8_t i = 0; i < totalCells; ++i) {
                if (boardAfterMoves.charOrbEndMask & bitOf(i)) {
                    const int d = manhattanIdx(path.endIdx, i, boardAfterMoves.cols);
                    if (d < minDist) minDist = d;
                }
            }
            shaping -= static_cast<double>(minDist) * 220.0;
        }
    }

    // =========================================================================
    // 2. HAZARD CLEARANCE
    // =========================================================================
    auto hasEnoughColorToMatch = [&](uint8_t idx) noexcept -> bool {
        const Cell& c = boardAfterMoves.cells[idx];
        if (!c.isMatchable() || c.isUnmatchableHazard()) return false;
        if (!isBasicElement(c.element)) return true;
        const uint8_t e = static_cast<uint8_t>(c.element);
        const uint8_t req = std::clamp<uint8_t>(rules.elementRules[e].minMatchCount, 1, 6);
        return sim.initialElementCounts[e] >= req;
    };

    bool hazardFail = false;
    if (rules.mustClearElectrified && sim.electrifiedRemaining > 0) {
        hazardFail = true;
        markFail(ShieldStatusBits::HazardsClear, static_cast<double>(sim.electrifiedRemaining) * 1.5);
        uint8_t feasibleCnt = 0;
        for (uint8_t i = 0; i < totalCells; ++i) {
            if ((boardAfterMoves.cells[i].hazards & HazardBits::Electrified) != 0 &&
                (sim.allWavesClearedMask & bitOf(i)) == 0) {
                const double s = computeAnchorOrbShaping(boardAfterMoves, i, path.endIdx, 220.0);
                shaping += s;
                if (s > 0.0 && hasEnoughColorToMatch(i)) feasibleCnt++;
            }
        }
        if (feasibleCnt > 0 && feasibleCnt <= 8) unmetFocusShield = true;
    }
    if (rules.mustClearBloodDrain && sim.bloodDrainRemainingFirstWave > 0) {
        hazardFail = true;
        markFail(ShieldStatusBits::HazardsClear, static_cast<double>(sim.bloodDrainRemainingFirstWave));
        uint8_t totalBlood = 0;
        for (uint8_t i = 0; i < totalCells; ++i) {
            if ((boardAfterMoves.cells[i].hazards & HazardBits::BloodDrain) != 0) totalBlood++;
        }
        uint8_t feasibleCnt = 0;
        for (uint8_t i = 0; i < totalCells; ++i) {
            if ((boardAfterMoves.cells[i].hazards & HazardBits::BloodDrain) != 0 &&
                (sim.allWavesClearedMask & bitOf(i)) == 0) {
                const double s = computeAnchorOrbShaping(boardAfterMoves, i, path.endIdx, totalBlood <= 10 ? 200.0 : 90.0);
                shaping += s;
                if (s > 0.0 && hasEnoughColorToMatch(i)) feasibleCnt++;
            }
        }
        if (totalBlood <= 10 && feasibleCnt > 0) unmetFocusShield = true;
    }
    if (rules.mustClearBurning && sim.burningRemaining > 0) {
        hazardFail = true;
        markFail(ShieldStatusBits::HazardsClear, static_cast<double>(sim.burningRemaining) * 1.5);
        uint8_t feasibleCnt = 0;
        for (uint8_t i = 0; i < totalCells; ++i) {
            const uint64_t b = bitOf(i);
            const bool isBurnOrb = (boardAfterMoves.cells[i].hazards & (HazardBits::PurgatoryFire | HazardBits::BurningOrb)) != 0;
            const bool isBurnTile = (boardAfterMoves.burningTileMask & b) != 0;
            if ((isBurnOrb || isBurnTile) && (sim.allWavesClearedMask & b) == 0) {
                const double s = computeAnchorOrbShaping(boardAfterMoves, i, path.endIdx, 220.0);
                shaping += s;
                if (s > 0.0 && hasEnoughColorToMatch(i)) feasibleCnt++;
            }
        }
        if (feasibleCnt > 0 && feasibleCnt <= 10) unmetFocusShield = true;
    }
    if (rules.mustClearBomb && sim.bombRemainingFirstWave > 0) {
        hazardFail = true;
        markFail(ShieldStatusBits::HazardsClear, static_cast<double>(sim.bombRemainingFirstWave) * 1.5);
        uint8_t feasibleCnt = 0;
        for (uint8_t i = 0; i < totalCells; ++i) {
            if ((boardAfterMoves.cells[i].hazards & HazardBits::Bomb) != 0 &&
                (sim.allWavesClearedMask & bitOf(i)) == 0) {
                const double s = computeAnchorOrbShaping(boardAfterMoves, i, path.endIdx, 210.0);
                shaping += s;
                if (s > 0.0 && hasEnoughColorToMatch(i)) feasibleCnt++;
            }
        }
        if (feasibleCnt > 0 && feasibleCnt <= 8) unmetFocusShield = true;
    }
    if (rules.mustClearLockedHurt && sim.lockedHurtRemainingFirstWave > 0) {
        hazardFail = true;
        markFail(ShieldStatusBits::HazardsClear, static_cast<double>(sim.lockedHurtRemainingFirstWave) * 1.2);
        uint8_t feasibleCnt = 0;
        for (uint8_t i = 0; i < totalCells; ++i) {
            if ((boardAfterMoves.cells[i].hazards & HazardBits::LockedHurt) != 0 &&
                (sim.firstWaveClearedMask & bitOf(i)) == 0) {
                const double s = computeAnchorOrbShaping(boardAfterMoves, i, path.endIdx, 190.0);
                shaping += s;
                if (s > 0.0 && hasEnoughColorToMatch(i)) feasibleCnt++;
            }
        }
        if (feasibleCnt > 0 && feasibleCnt <= 8) unmetFocusShield = true;
    }
    if (rules.mustClearFoam && sim.foamRemaining > 0) {
        hazardFail = true;
        unmetFocusShield = true;
        markFail(ShieldStatusBits::HazardsClear, static_cast<double>(sim.foamRemaining) * 1.2);
        shaping += static_cast<double>(sim.foamAdjacentHits) * 360.0;
        // Guide matches adjacent to unpopped foam cells
        for (uint8_t i = 0; i < totalCells; ++i) {
            if ((boardAfterMoves.cells[i].hazards & HazardBits::Foam) == 0) continue;
            const uint64_t adj = orthogonalNeighborsMask(bitOf(i), boardAfterMoves.cols, boardAfterMoves.rows);
            if ((adj & sim.allWavesClearedMask) == 0) {
                for (uint8_t j = 0; j < totalCells; ++j) {
                    if ((adj & bitOf(j)) != 0 && boardAfterMoves.cells[j].isMatchable()) {
                        shaping += computeAnchorOrbShaping(boardAfterMoves, j, path.endIdx, 60.0);
                    }
                }
            }
        }
    }
    if (sim.musicOrbsInitial > 0) {
        // Official 珠#10 音乐符石: NEVER clear all music orbs (0 left = 0 dmg + permanent 10x enemy ATK)!
        if (sim.musicOrbsRemaining == 0) {
            hazardFail = true;
            markFail(ShieldStatusBits::HazardsClear, 1.8);
            shaping -= 900.0;
        } else {
            soft += 28.0;
        }
    }
    if (sim.blessedOrbsInitial > 0) {
        // Official 珠#06 符石加护: must keep >= 1 blessed orb on board to deal damage!
        if (sim.blessedOrbsRemaining == 0) {
            hazardFail = true;
            markFail(ShieldStatusBits::ElementShield, 1.5);
            shaping -= 750.0;
        } else {
            markSat(ShieldStatusBits::ElementShield);
            soft += 24.0;
        }
    }
    if (!hazardFail) {
        markSat(ShieldStatusBits::HazardsClear);
    }
    if (rules.prioritizeFrozen && sim.frozenRemaining > 0) {
        soft -= static_cast<double>(sim.frozenRemaining) * 35.0;
    }
    if (rules.prioritizeLockedAtkDown && sim.lockedAtkDownRemaining > 0) {
        soft -= static_cast<double>(sim.lockedAtkDownRemaining) * 38.0;
    }
    if (sim.lightPrisonRemaining > 0) {
        soft -= static_cast<double>(sim.lightPrisonRemaining) * 45.0;
    }
    if (rules.prioritizeLuminous && sim.luminousCleared > 0) {
        soft += static_cast<double>(sim.luminousCleared) * 28.0;
    }
    if (sim.weakenedEliminated > 0) {
        if (rules.forbidWeakenedOrbs) {
            hazardFail = true;
            markFail(ShieldStatusBits::HazardsClear, static_cast<double>(sim.weakenedEliminated) * 1.5);
            shaping -= static_cast<double>(sim.weakenedEliminated) * 420.0;
        } else {
            soft -= static_cast<double>(sim.weakenedEliminated) * 8.0;
        }
    }
    if (sim.evilEnergyEliminated > 0) {
        if (rules.forbidWeakenedOrbs) {
            hazardFail = true;
            markFail(ShieldStatusBits::HazardsClear, static_cast<double>(sim.evilEnergyEliminated) * 1.5);
            shaping -= static_cast<double>(sim.evilEnergyEliminated) * 420.0;
        } else {
            soft -= static_cast<double>(sim.evilEnergyEliminated) * 12.0;
        }
    }
    if (sim.bloodThornEliminated > 0) {
        if (rules.forbidWeakenedOrbs) {
            hazardFail = true;
            markFail(ShieldStatusBits::HazardsClear, static_cast<double>(sim.bloodThornEliminated) * 1.6);
            shaping -= static_cast<double>(sim.bloodThornEliminated) * 460.0;
        } else {
            // #20 刺血符石: directly deducts Summoner HP on elimination -> strong soft avoidance even by default!
            soft -= static_cast<double>(sim.bloodThornEliminated) * 85.0;
        }
    }
    if (sim.magicOrbsCleared > 0) {
        // #17 魔力符石: +3 Combo (already added to totalCombo) + 2x ATK / full heal!
        soft += static_cast<double>(sim.magicOrbsCleared) * 32.0;
    }
    if (rules.requireLuminousOrbClear) {
        bool boardHasLuminous = false;
        for (uint8_t i = 0; i < totalCells; ++i) {
            if ((boardAfterMoves.cells[i].hazards & HazardBits::Luminous) != 0) {
                boardHasLuminous = true;
                break;
            }
        }
        if (boardHasLuminous) {
            if (sim.luminousCleared > 0) {
                markSat(ShieldStatusBits::HazardsClear);
                shaping += 900.0;
            } else {
                hazardFail = true;
                markFail(ShieldStatusBits::HazardsClear, 1.0);
                for (uint8_t i = 0; i < totalCells; ++i) {
                    if ((boardAfterMoves.cells[i].hazards & HazardBits::Luminous) != 0) {
                        shaping += computeAnchorOrbShaping(boardAfterMoves, i, path.endIdx, 120.0);
                    }
                }
            }
        }
    }
    if (rules.prioritizePetrifiedClear) {
        if (sim.petrifiedAdjacentHits > 0) {
            soft += static_cast<double>(sim.petrifiedAdjacentHits) * 40.0;
        }
        if (sim.coagulatedAdjacentHits > 0) {
            // #5 凝結: scales enemy damage reduction -> peel even higher priority than Petrified!
            soft += static_cast<double>(sim.coagulatedAdjacentHits) * 55.0;
        }
    }
    // Hard Custom Board Operations: Priority (必消此珠) & Reserve (保留不消)
    uint8_t initialPriorityCount = 0;
    uint8_t initialReserveCount = 0;
    for (uint8_t i = 0; i < totalCells; ++i) {
        const uint32_t hz = boardAfterMoves.cells[i].hazards;
        if ((hz & HazardBits::Priority) != 0) initialPriorityCount++;
        if ((hz & HazardBits::Reserve) != 0)  initialReserveCount++;
    }
    if (initialPriorityCount > 0) {
        if (sim.priorityOrbsRemaining == 0) {
            markSat(ShieldStatusBits::CustomPriorityClear);
            shaping += static_cast<double>(initialPriorityCount) * 950.0;
        } else {
            unmetFocusShield = true;
            markFail(ShieldStatusBits::CustomPriorityClear, static_cast<double>(sim.priorityOrbsRemaining) * 1.5);
            for (uint8_t i = 0; i < totalCells; ++i) {
                if ((boardAfterMoves.cells[i].hazards & HazardBits::Priority) != 0 &&
                    (sim.allWavesClearedMask & bitOf(i)) == 0) {
                    shaping += computeAnchorOrbShaping(boardAfterMoves, i, path.endIdx, 165.0);
                }
            }
        }
    }
    if (initialReserveCount > 0) {
        if (sim.reserveOrbsBroken == 0) {
            markSat(ShieldStatusBits::CustomReserveKeep);
            shaping += static_cast<double>(initialReserveCount) * 600.0;
            // Skyfall-safety repulsion: keep surviving Reserve orbs away from adjacent same-color orbs!
            const uint8_t sCols = sim.settledBoard.cols;
            const uint8_t sRows = sim.settledBoard.rows;
            for (uint8_t i = 0; i < totalCells; ++i) {
                const Cell& sc = sim.settledBoard.cells[i];
                if ((sc.hazards & HazardBits::Reserve) == 0 || !sc.isMatchable()) continue;
                const int sr = i / sCols;
                const int scol = i % sCols;
                uint8_t sameAdj = 0;
                if (sr > 0 && sim.settledBoard.cells[i - sCols].element == sc.element) sameAdj++;
                if (sr + 1 < sRows && sim.settledBoard.cells[i + sCols].element == sc.element) sameAdj++;
                if (scol > 0 && sim.settledBoard.cells[i - 1].element == sc.element) sameAdj++;
                if (scol + 1 < sCols && sim.settledBoard.cells[i + 1].element == sc.element) sameAdj++;
                shaping -= static_cast<double>(sameAdj) * 95.0;
            }
        } else {
            markFail(ShieldStatusBits::CustomReserveKeep, static_cast<double>(sim.reserveOrbsBroken) * 1.6);
            shaping -= static_cast<double>(sim.reserveOrbsBroken) * 850.0;
        }
    }
    if (rules.allowHitWeatheredToClear && path.weatheredClearedByHit > 0) {
        soft += static_cast<double>(path.weatheredClearedByHit) * 30.0;
    }

    // =========================================================================
    // 3. COMBO SHIELDS
    // =========================================================================
    bool comboOk = true;
    const uint8_t evalCombo = rules.firstWaveOnlyScoring ? sim.firstWaveCombo : sim.totalCombo;

    if (rules.exactTotalCombo >= 0) {
        const int diff = std::abs(static_cast<int>(sim.totalCombo) - static_cast<int>(rules.exactTotalCombo));
        if (diff != 0) {
            comboOk = false;
            markFail(ShieldStatusBits::ComboShield, 1.0);
            shaping -= static_cast<double>(diff) * 600.0;
        }
    }
    if (rules.exactFirstWaveCombo >= 0) {
        const int diff = std::abs(static_cast<int>(sim.firstWaveCombo) - static_cast<int>(rules.exactFirstWaveCombo));
        if (diff != 0) {
            comboOk = false;
            markFail(ShieldStatusBits::ComboShield, 1.0);
            shaping -= static_cast<double>(diff) * 600.0;
        }
    }
    if (rules.minTotalCombo > 0 && sim.totalCombo < rules.minTotalCombo) {
        comboOk = false;
        markFail(ShieldStatusBits::ComboShield, 1.0);
        shaping -= static_cast<double>(rules.minTotalCombo - sim.totalCombo) * 500.0;
    }
    if (rules.maxTotalCombo >= 0 && sim.totalCombo > static_cast<uint8_t>(rules.maxTotalCombo)) {
        comboOk = false;
        markFail(ShieldStatusBits::ComboShield, 1.0);
        shaping -= static_cast<double>(sim.totalCombo - static_cast<uint8_t>(rules.maxTotalCombo)) * 500.0;
    }
    if (rules.minFirstWaveCombo > 0 && sim.firstWaveCombo < rules.minFirstWaveCombo) {
        comboOk = false;
        markFail(ShieldStatusBits::ComboShield, 1.0);
        shaping -= static_cast<double>(rules.minFirstWaveCombo - sim.firstWaveCombo) * 500.0;
    }
    if (rules.minFirstWaveElementalCombo > 0) {
        // Skill #18 首消組數屬性符石盾: strictly count Water/Fire/Wood/Light/Dark ONLY (exclude Heart!)
        uint8_t elemW1Combos = 0;
        for (uint8_t e = 0; e < 5; ++e) {
            elemW1Combos = static_cast<uint8_t>(elemW1Combos + sim.firstWaveElementCombos[e]);
        }
        if (elemW1Combos < rules.minFirstWaveElementalCombo) {
            comboOk = false;
            markFail(ShieldStatusBits::ComboShield, 1.0);
            shaping -= static_cast<double>(rules.minFirstWaveElementalCombo - elemW1Combos) * 540.0;
            shaping += static_cast<double>(elemW1Combos) * 220.0;
        }
    }
    if (comboOk && (rules.exactTotalCombo >= 0 || rules.exactFirstWaveCombo >= 0 ||
                    rules.minTotalCombo > 0 || rules.minFirstWaveCombo > 0 ||
                    rules.minFirstWaveElementalCombo > 0 || rules.maxTotalCombo >= 0)) {
        markSat(ShieldStatusBits::ComboShield);
    }

    if (rules.comboParity != ComboParity::Any) {
        const uint8_t cCheck = rules.comboParityFirstWaveOnly ? sim.firstWaveCombo : sim.totalCombo;
        const bool isOdd = (cCheck & 1u) != 0;
        const bool parityOk = (cCheck > 0) &&
                              ((rules.comboParity == ComboParity::Odd && isOdd) ||
                               (rules.comboParity == ComboParity::Even && !isOdd));
        if (parityOk) {
            markSat(ShieldStatusBits::ComboParity);
        } else {
            markFail(ShieldStatusBits::ComboParity, 1.0);
        }
    }

    if (rules.sameComboAcrossEliminatedElements) {
        uint8_t refCount = 0;
        bool sameOk = true;
        uint8_t activeEls = 0;
        for (uint8_t e = 0; e < kNumElements; ++e) {
            const uint8_t cnt = sim.firstWaveElementCombos[e];
            if (cnt == 0) continue;
            activeEls++;
            if (refCount == 0) refCount = cnt;
            else if (cnt != refCount) {
                sameOk = false;
                shaping -= static_cast<double>(std::abs(static_cast<int>(cnt) - static_cast<int>(refCount))) * 250.0;
            }
        }
        if (activeEls > 0 && sameOk) {
            markSat(ShieldStatusBits::SameComboElements);
        } else {
            markFail(ShieldStatusBits::SameComboElements, 1.0);
        }
    }

    // Official Skills #57 首消相同種類盾 & #58 首消不同種類盾 (心符石通用 — Heart groups act as universal wildcards!)
    if (rules.wave1KindMode == Wave1KindMode::SameKindHeartWild) {
        uint8_t distinctNonHeart = 0;
        uint8_t maxSingleElem = 0;
        for (uint8_t e = 0; e < 5; ++e) {
            const uint8_t cnt = sim.firstWaveElementCombos[e];
            if (cnt > 0) {
                distinctNonHeart++;
                if (cnt > maxSingleElem) maxSingleElem = cnt;
            }
        }
        const uint8_t heartGroups = sim.firstWaveElementCombos[5];
        if (sim.firstWaveCombo > 0 && distinctNonHeart <= 1) {
            markSat(ShieldStatusBits::Wave1KindShield);
            shaping += 1600.0;
        } else {
            markFail(ShieldStatusBits::Wave1KindShield, std::max(1.0, static_cast<double>(distinctNonHeart > 1 ? (distinctNonHeart - 1) : 1)));
            shaping += static_cast<double>(maxSingleElem + heartGroups) * 520.0;
            if (distinctNonHeart > 1) {
                shaping -= static_cast<double>(distinctNonHeart - 1) * 750.0;
            }
        }
    } else if (rules.wave1KindMode == Wave1KindMode::DistinctKindHeartWild) {
        uint8_t duplicateExcess = 0;
        uint8_t distinctNonHeart = 0;
        for (uint8_t e = 0; e < 5; ++e) {
            const uint8_t cnt = sim.firstWaveElementCombos[e];
            if (cnt > 0) {
                distinctNonHeart++;
                if (cnt > 1) duplicateExcess = static_cast<uint8_t>(duplicateExcess + (cnt - 1));
            }
        }
        const uint8_t heartGroups = sim.firstWaveElementCombos[5];
        if (sim.firstWaveCombo > 0 && duplicateExcess == 0) {
            markSat(ShieldStatusBits::Wave1KindShield);
            shaping += 1600.0;
        } else {
            markFail(ShieldStatusBits::Wave1KindShield, std::max(1.0, static_cast<double>(duplicateExcess)));
            shaping += static_cast<double>(distinctNonHeart + heartGroups) * 480.0;
            shaping -= static_cast<double>(duplicateExcess) * 780.0;
        }
    }

    // Second-Wave (次批消除 #88: supports both >=N and exact =N modes!)
    if (rules.exactSecondWaveCombo >= 0 || rules.minSecondWaveCombo > 0 || rules.requiredSecondWaveElementsMask != 0) {
        const uint8_t missingW2 = static_cast<uint8_t>(rules.requiredSecondWaveElementsMask & ~sim.secondWaveElementsMask);
        const bool w2ComboOk = (rules.exactSecondWaveCombo >= 0)
            ? (sim.secondWaveCombo == static_cast<uint8_t>(rules.exactSecondWaveCombo))
            : (sim.secondWaveCombo >= rules.minSecondWaveCombo);
        if (w2ComboOk && missingW2 == 0) {
            markSat(ShieldStatusBits::SecondWaveShield);
            shaping += 1800.0;
        } else {
            unmetFocusShield = true;
            markFail(ShieldStatusBits::SecondWaveShield, 1.2);
            if (rules.exactSecondWaveCombo >= 0) {
                const int diff = std::abs(static_cast<int>(sim.secondWaveCombo) - static_cast<int>(rules.exactSecondWaveCombo));
                shaping -= static_cast<double>(diff) * 520.0;
            } else {
                shaping += static_cast<double>(sim.secondWaveCombo) * 650.0;
            }
            shaping += static_cast<double>(std::popcount(static_cast<uint8_t>(rules.requiredSecondWaveElementsMask & sim.secondWaveElementsMask))) * 450.0;
            if (sim.firstWaveCombo > 0) shaping += 180.0;
        }
    }

    // N-Element Equal Wave-1 Combos (#9 連擊相等盾: supports ANY 2..6 specified elements, e.g. 水=火=木 or 光=暗!)
    uint8_t eqMask = static_cast<uint8_t>(rules.equalComboElementsMask & 0x3Fu);
    if (eqMask == 0 && rules.requireEqualPairCombos &&
        rules.equalPairElemA < kNumElements && rules.equalPairElemB < kNumElements) {
        eqMask = static_cast<uint8_t>((1u << rules.equalPairElemA) | (1u << rules.equalPairElemB));
    }
    if (std::popcount(eqMask) >= 2) {
        uint8_t minC = 255;
        uint8_t maxC = 0;
        uint8_t zeroCount = 0;
        for (uint8_t e = 0; e < kNumElements; ++e) {
            if ((eqMask & (1u << e)) == 0) continue;
            const uint8_t ce = sim.firstWaveElementCombos[e];
            if (ce < minC) minC = ce;
            if (ce > maxC) maxC = ce;
            if (ce == 0) zeroCount++;
        }
        const bool equalOk = (minC == maxC) && (!rules.equalPairMustBeNonZero || minC > 0);
        if (equalOk) {
            markSat(ShieldStatusBits::EqualPairCombo);
            shaping += 1600.0;
        } else {
            markFail(ShieldStatusBits::EqualPairCombo, 1.0);
            shaping -= static_cast<double>(maxC - minC) * 450.0;
            shaping += static_cast<double>(minC) * 520.0;
            if (rules.equalPairMustBeNonZero && zeroCount > 0) {
                shaping -= static_cast<double>(zeroCount) * 320.0;
            }
        }
    }

    // Same-Element Multi-Combo Shield (同属连击盾，如首消 3 组暗)
    if (rules.requiredSameElementCombos > 0) {
        uint8_t bestSameC = 0;
        if (rules.sameElementComboTarget >= 0 && rules.sameElementComboTarget < kNumElements) {
            bestSameC = sim.firstWaveElementCombos[static_cast<uint8_t>(rules.sameElementComboTarget)];
        } else {
            for (uint8_t e = 0; e < kNumElements; ++e) {
                if (sim.firstWaveElementCombos[e] > bestSameC) bestSameC = sim.firstWaveElementCombos[e];
            }
        }
        if (bestSameC >= rules.requiredSameElementCombos) {
            markSat(ShieldStatusBits::SameElemMultiC);
            shaping += 1700.0;
        } else {
            markFail(ShieldStatusBits::SameElemMultiC, static_cast<double>(rules.requiredSameElementCombos - bestSameC));
            shaping += static_cast<double>(bestSameC) * 650.0;
        }
    }

    // =========================================================================
    // 4. DIGITAL ORB COUNT & FULL CLEAR & ELEMENT / ENCHANTED SHIELDS
    // =========================================================================

    if (rules.exactFirstWaveTotalOrbs >= 0) {
        const int diff = std::abs(static_cast<int>(sim.firstWaveOrbsTotal) - static_cast<int>(rules.exactFirstWaveTotalOrbs));
        if (diff == 0) {
            markSat(ShieldStatusBits::DigitalOrbCount);
            shaping += 2000.0;
        } else {
            unmetFocusShield = true;
            markFail(ShieldStatusBits::DigitalOrbCount, 1.0);
            shaping -= static_cast<double>(diff) * 420.0;
        }
    }

    if (rules.requireFirstWaveFullClear) {
        if (sim.matchableCellsAtStart > 0 && sim.firstWaveOrbsTotal == sim.matchableCellsAtStart) {
            markSat(ShieldStatusBits::FullClear);
            shaping += 2000.0;
        } else {
            unmetFocusShield = true;
            markFail(ShieldStatusBits::FullClear, 1.0);
            shaping += static_cast<double>(sim.firstWaveOrbsTotal) * 260.0;
        }
    }

    if (rules.requiredFirstWaveElementsMask != 0) {
        const uint8_t missing = static_cast<uint8_t>(rules.requiredFirstWaveElementsMask & ~sim.firstWaveElementsMask);
        if (missing == 0) {
            markSat(ShieldStatusBits::ElementShield);
        } else {
            markFail(ShieldStatusBits::ElementShield, static_cast<double>(std::popcount(missing)));
            const uint8_t hit = static_cast<uint8_t>(rules.requiredFirstWaveElementsMask & sim.firstWaveElementsMask);
            shaping += static_cast<double>(std::popcount(hit)) * 500.0;
        }
    }
    // Elements that require enchanted elimination are enforced by EnchantedShield below;
    // exclude them from plain ElementShield penalty so matching normal orbs without the enchanted orb
    // cannot earn a fake +100,000 reward that strands the enchanted orb!
    const uint8_t plainReqTotalMask = static_cast<uint8_t>(
        rules.requiredTotalElementsMask & ~rules.requiredEnchantedElementsMask);
    if (plainReqTotalMask != 0) {
        const uint8_t missing = static_cast<uint8_t>(plainReqTotalMask & ~sim.totalElementsMask);
        if (missing == 0) {
            markSat(ShieldStatusBits::ElementShield);
        } else {
            markFail(ShieldStatusBits::ElementShield, static_cast<double>(std::popcount(missing)));
            const uint8_t hit = static_cast<uint8_t>(plainReqTotalMask & sim.totalElementsMask);
            shaping += static_cast<double>(std::popcount(hit)) * 450.0;
        }
    }
    if (rules.minDistinctElements > 0) {
        const uint8_t distinct = static_cast<uint8_t>(std::popcount(static_cast<uint8_t>(sim.totalElementsMask & 0x3Fu)));
        if (distinct >= rules.minDistinctElements) {
            markSat(ShieldStatusBits::ElementShield);
        } else {
            markFail(ShieldStatusBits::ElementShield, static_cast<double>(rules.minDistinctElements - distinct));
            shaping += static_cast<double>(distinct) * 400.0;
        }
    }
    if (rules.requiredEnchantedElementsMask != 0) {
        const uint8_t missing = static_cast<uint8_t>(rules.requiredEnchantedElementsMask & ~sim.totalEnchantedElementsMask);
        if (missing == 0) {
            markSat(ShieldStatusBits::EnchantedShield);
            if (rules.requiredTotalElementsMask != 0) {
                markSat(ShieldStatusBits::ElementShield);
            }
        } else {
            unmetFocusShield = true;
            markFail(ShieldStatusBits::EnchantedShield, static_cast<double>(std::popcount(missing)));
            const uint8_t hit = static_cast<uint8_t>(rules.requiredEnchantedElementsMask & sim.totalEnchantedElementsMask);
            shaping += static_cast<double>(std::popcount(hit)) * 750.0;

            for (uint8_t i = 0; i < totalCells; ++i) {
                const Cell& c = boardAfterMoves.cells[i];
                if (c.variant == Variant::Enchanted && c.isMatchable()) {
                    const uint8_t eb = elementBit(c.element);
                    if ((missing & eb) != 0) {
                        shaping += computeAnchorOrbShaping(boardAfterMoves, i, path.endIdx, 140.0);
                        // Strongly penalize burning normal orbs of this color without clearing its enchanted orb!
                        if ((sim.totalElementsMask & eb) != 0) {
                            shaping -= 3000.0;
                        }
                    }
                }
            }
        }
    }

    if (rules.requireAnyEnchantedOrb) {
        if (sim.firstWaveEnchantedElementsMask != 0) {
            markSat(ShieldStatusBits::EnchantedShield);
            shaping += 1100.0;
        } else {
            unmetFocusShield = true;
            markFail(ShieldStatusBits::EnchantedShield, 1.0);
            for (uint8_t i = 0; i < totalCells; ++i) {
                const Cell& c = boardAfterMoves.cells[i];
                if (c.variant == Variant::Enchanted && c.isMatchable()) {
                    shaping += computeAnchorOrbShaping(boardAfterMoves, i, path.endIdx, 140.0);
                }
            }
        }
    }

    if (rules.requireCharOrbFirstWave) {
        if (path.charOrbEndIdx < totalCells && (sim.firstWaveClearedMask & bitOf(path.charOrbEndIdx)) != 0) {
            markSat(ShieldStatusBits::CharOrbTerrain);
            shaping += 1100.0;
        } else {
            unmetFocusShield = true;
            markFail(ShieldStatusBits::CharOrbTerrain, 1.0);
            if (path.charOrbEndIdx < totalCells) {
                shaping += computeAnchorOrbShaping(boardAfterMoves, path.charOrbEndIdx, path.endIdx, 130.0);
            }
        }
    }

    if (rules.requiredRaceElementsMask != 0 || rules.requiredRaceTypesMask != 0 || rules.requireAnyRaceOrb) {
        const uint8_t missingRace = static_cast<uint8_t>(rules.requiredRaceElementsMask & ~sim.firstWaveRaceElementsMask);
        const uint8_t missingRaceTypes = static_cast<uint8_t>(rules.requiredRaceTypesMask & ~sim.firstWaveRaceTypesMask);
        const bool anyRaceOk = !rules.requireAnyRaceOrb || sim.totalRaceOrbsFirstWave > 0;
        if (missingRace == 0 && missingRaceTypes == 0 && anyRaceOk) {
            markSat(ShieldStatusBits::RaceOrbShield);
            shaping += 1200.0;
        } else {
            unmetFocusShield = true;
            const int missCnt = std::popcount(missingRace) + std::popcount(missingRaceTypes) + (anyRaceOk ? 0 : 1);
            markFail(ShieldStatusBits::RaceOrbShield, static_cast<double>(missCnt));
            for (uint8_t i = 0; i < totalCells; ++i) {
                const Cell& c = boardAfterMoves.cells[i];
                if ((c.variant == Variant::Race || c.race != RaceType::None) && c.isMatchable()) {
                    const uint8_t eb = elementBit(c.element);
                    const uint8_t rb = raceBit(c.race);
                    if ((missingRace & eb) != 0 || (missingRaceTypes & rb) != 0 || !anyRaceOk) {
                        shaping += computeAnchorOrbShaping(boardAfterMoves, i, path.endIdx, 130.0);
                    }
                }
            }
        }
    }

    if (rules.forbidRaceTypesMask != 0) {
        // Official UI_FORBID_RACE_ORB (消种族符石弱攻 · 避消彩虹盾 ICON1488~1494): strictly avoid matching forbidden race orbs!
        if ((sim.totalRaceTypesMask & rules.forbidRaceTypesMask) != 0 || sim.forbiddenRaceOrbsCleared > 0) {
            const uint8_t hitOrbs = std::max<uint8_t>(1, sim.forbiddenRaceOrbsCleared);
            markFail(ShieldStatusBits::ForbidAll, static_cast<double>(hitOrbs) * 1.5);
            shaping -= static_cast<double>(hitOrbs) * 520.0;
        } else {
            markSat(ShieldStatusBits::ForbidAll);
            // Keep settled forbidden-race orbs separated from same-color neighbors to prevent skyfall matches
            const uint8_t sCols = sim.settledBoard.cols;
            const uint8_t sRows = sim.settledBoard.rows;
            for (uint8_t i = 0; i < totalCells; ++i) {
                const Cell& sc = sim.settledBoard.cells[i];
                if (!sc.isMatchable() || (raceBit(sc.race) & rules.forbidRaceTypesMask) == 0) continue;
                const int sr = i / sCols;
                const int scol = i % sCols;
                uint8_t sameAdj = 0;
                if (sr > 0 && sim.settledBoard.cells[i - sCols].element == sc.element) sameAdj++;
                if (sr + 1 < sRows && sim.settledBoard.cells[i + sCols].element == sc.element) sameAdj++;
                if (scol > 0 && sim.settledBoard.cells[i - 1].element == sc.element) sameAdj++;
                if (scol + 1 < sCols && sim.settledBoard.cells[i + 1].element == sc.element) sameAdj++;
                shaping -= static_cast<double>(sameAdj) * 65.0;
            }
        }
    }

    if (rules.tempBalance.enabled &&
        rules.tempBalance.upElem < kNumElements &&
        rules.tempBalance.downElem < kNumElements) {
        // Official #79 温律临界: W1[upElem] - W1[downElem] == targetDelta
        const int upOrbs = static_cast<int>(sim.firstWaveElementOrbs[rules.tempBalance.upElem]);
        const int downOrbs = static_cast<int>(sim.firstWaveElementOrbs[rules.tempBalance.downElem]);
        const int diff = std::abs((upOrbs - downOrbs) - static_cast<int>(rules.tempBalance.targetDelta));
        if (diff == 0) {
            markSat(ShieldStatusBits::DigitalOrbCount);
            shaping += 1800.0;
        } else {
            unmetFocusShield = true;
            markFail(ShieldStatusBits::DigitalOrbCount, 1.1);
            shaping -= static_cast<double>(diff) * 380.0;
        }
    }

    // =========================================================================
    // 5. PER-ELEMENT TRIPLET RULES
    // =========================================================================
    for (uint8_t e = 0; e < kNumElements; ++e) {
        const ElementRule& er = rules.elementRules[e];
        const uint8_t eBit = static_cast<uint8_t>(1u << e);
        const bool hitFirst = (sim.firstWaveElementsMask & eBit) != 0;
        const bool hitAny = (sim.totalElementsMask & eBit) != 0;

        switch (er.timing) {
            case MatchTiming::MustFirstWave:
                if (!hitFirst) markFail(ShieldStatusBits::ElementShield, 1.0);
                break;
            case MatchTiming::ForbidFirstWaveAllowCascade:
                if (hitFirst) {
                    markFail(ShieldStatusBits::ForbidFirstWave, 1.5);
                } else {
                    markSat(ShieldStatusBits::ForbidFirstWave);
                    if (hitAny) soft += 25.0;
                }
                break;
            case MatchTiming::ForbidAll:
                if (hitAny) {
                    markFail(ShieldStatusBits::ForbidAll, 1.5);
                } else {
                    markSat(ShieldStatusBits::ForbidAll);
                }
                break;
            case MatchTiming::Any:
                break;
        }

        if (er.requireEnchanted) {
            if ((sim.totalEnchantedElementsMask & eBit) == 0) {
                markFail(ShieldStatusBits::EnchantedShield, 1.0);
            } else {
                markSat(ShieldStatusBits::EnchantedShield);
            }
        }
        if (er.requireRace && (sim.firstWaveRaceElementsMask & eBit) == 0) {
            markFail(ShieldStatusBits::ElementShield, 0.8);
        }
        if (er.clearAllFirstWave) {
            if (sim.remainingAfterFirstWave[e] > 0) {
                markFail(ShieldStatusBits::ClearAllElement, 1.0);
                shaping -= static_cast<double>(sim.remainingAfterFirstWave[e]) * 260.0;
            } else if (sim.initialElementCounts[e] > 0) {
                markSat(ShieldStatusBits::ClearAllElement);
            }
        } else if (er.targetShape == TargetShape::ClearAll) {
            // Total Clear All across all waves / cascades (全消: settled remaining == 0)
            if (sim.settledElementCounts[e] > 0) {
                markFail(ShieldStatusBits::ClearAllElement, 1.0);
                shaping -= static_cast<double>(sim.settledElementCounts[e]) * 260.0;
            } else if (sim.initialElementCounts[e] > 0) {
                markSat(ShieldStatusBits::ClearAllElement);
            }
        }
        if (er.exactFirstWaveCombos >= 0) {
            const int diff = std::abs(static_cast<int>(sim.firstWaveElementCombos[e]) - static_cast<int>(er.exactFirstWaveCombos));
            if (diff != 0) {
                markFail(ShieldStatusBits::ComboShield, 1.0);
                shaping -= static_cast<double>(diff) * 280.0;
            }
        }
        if (er.exactFirstWaveOrbs >= 0) {
            const int diff = std::abs(static_cast<int>(sim.firstWaveElementOrbs[e]) - static_cast<int>(er.exactFirstWaveOrbs));
            if (diff != 0) {
                unmetFocusShield = true;
                markFail(ShieldStatusBits::DigitalOrbCount, 1.0);
                shaping -= static_cast<double>(diff) * 360.0;
            } else {
                markSat(ShieldStatusBits::DigitalOrbCount);
                shaping += 800.0;
            }
        }
        if (er.minFirstWaveOrbs > 0 && sim.firstWaveElementOrbs[e] < er.minFirstWaveOrbs) {
            if (sim.initialElementCounts[e] >= er.minFirstWaveOrbs) {
                markFail(ShieldStatusBits::DigitalOrbCount, 1.0);
                shaping += static_cast<double>(sim.firstWaveElementOrbs[e]) * 140.0;
            } else {
                shaping += static_cast<double>(sim.firstWaveElementOrbs[e]) * 180.0;
            }
        }
        if (er.minFirstWaveCombos > 0 && sim.firstWaveElementCombos[e] < er.minFirstWaveCombos) {
            markFail(ShieldStatusBits::ComboShield, 1.0);
            shaping += static_cast<double>(sim.firstWaveElementCombos[e]) * 320.0;
        }
        if (er.minTotalOrbs > 0 && sim.totalElementOrbs[e] < er.minTotalOrbs) {
            if (sim.initialElementCounts[e] >= er.minTotalOrbs) {
                markFail(ShieldStatusBits::DigitalOrbCount, 1.0);
                shaping += static_cast<double>(sim.totalElementOrbs[e]) * 140.0;
            } else {
                shaping += static_cast<double>(sim.totalElementOrbs[e]) * 180.0;
            }
        }
        if (er.maxTotalOrbs >= 0 && sim.totalElementOrbs[e] > static_cast<uint8_t>(er.maxTotalOrbs)) {
            markFail(ShieldStatusBits::DigitalOrbCount, 1.2);
            shaping -= static_cast<double>(sim.totalElementOrbs[e] - static_cast<uint8_t>(er.maxTotalOrbs)) * 340.0;
        }

        if (er.priority == ElementPriority::High) {
            soft += static_cast<double>(sim.totalElementCombos[e]) * 18.0 * er.customWeight;
            soft += static_cast<double>(sim.totalElementOrbs[e]) * 3.5 * er.customWeight;
        } else if (er.priority == ElementPriority::KeepAtLeastOne) {
            if (sim.initialElementCounts[e] > 0) {
                if (sim.settledElementCounts[e] == 0) {
                    markFail(ShieldStatusBits::ElementShield, 1.2);
                    shaping -= 450.0;
                } else {
                    markSat(ShieldStatusBits::ElementShield);
                    soft += 24.0;
                }
            }
        } else if (er.priority == ElementPriority::Reserve) {
            soft -= static_cast<double>(sim.totalElementOrbs[e]) * 45.0;
        } else {
            soft += static_cast<double>(sim.totalElementCombos[e]) * 4.0 * er.customWeight;
        }

        auto requiredCountForTarget = [](TargetShape ts) -> uint8_t {
            switch (ts) {
                case TargetShape::Count2: return 2;
                case TargetShape::Count4: return 4;
                case TargetShape::Count5: return 5;
                case TargetShape::Count6: return 6;
                case TargetShape::Count7: return 7;
                case TargetShape::Count8: return 8;
                case TargetShape::Count9: return 9;
                case TargetShape::Row:    return 6;
                case TargetShape::Column: return 5;
                case TargetShape::Cross:  return 5;
                case TargetShape::LShape: return 5;
                case TargetShape::TShape: return 5;
                case TargetShape::Square2x2: return 4;
                case TargetShape::Square3x3: return 9;
                case TargetShape::Connect10: return 10;
                case TargetShape::Connect12: return 12;
                default: return 0;
            }
        };
        const uint8_t targetOrbs = requiredCountForTarget(er.targetShape);
        if (targetOrbs > 0 && sim.initialElementCounts[e] < targetOrbs) {
            if (rules.notEnoughPolicy == NotEnoughPolicy::Keep && hitAny) {
                soft -= static_cast<double>(sim.totalElementOrbs[e]) * 14.0;
            }
        } else if (er.targetShape != TargetShape::Any) {
            bool pad0FirstMass5Hit = false;
            bool pad0FirstConn6Hit = false;
            bool pad0FirstConn8Hit = false;
            for (uint8_t gi = 0; gi < sim.groupCount; ++gi) {
                const MatchGroup& g = sim.groups[gi];
                if (static_cast<uint8_t>(g.element) != e) continue;
                switch (er.targetShape) {
                    case TargetShape::Split3:
                        if (rules.pad0Mode) {
                            soft += (g.orbCount == 3) ? 26.0 : -22.0 * static_cast<double>(g.orbCount - 3);
                        } else {
                            soft += (g.orbCount == 3) ? 14.0 : -8.0 * static_cast<double>(g.orbCount - 3);
                        }
                        break;
                    case TargetShape::Count2:
                        if (g.orbCount == 2) soft += 28.0;
                        else if (g.orbCount > 2) soft += 10.0;
                        break;
                    case TargetShape::Count4:
                        if (rules.pad0Mode) {
                            // P&D 0 TPA (2体攻撃): strictly 4 orbs -> 3.5x multiplier!
                            if (g.orbCount == 4) soft += 240.0;
                            else if (g.orbCount > 4) soft -= 25.0 * static_cast<double>(g.orbCount - 4);
                        } else if (g.orbCount >= targetOrbs) {
                            soft += 36.0;
                        }
                        break;
                    case TargetShape::Count5:
                        if (rules.pad0Mode) {
                            // P&D 0 5-orb Mass Attack (全体攻撃): 1 crisp 5-orb group + split rest into 3s
                            if (!pad0FirstMass5Hit && g.orbCount >= 5) {
                                pad0FirstMass5Hit = true;
                                soft += (g.orbCount == 5) ? 340.0 : 280.0;
                            } else if (!pad0FirstMass5Hit && g.orbCount == 4) {
                                soft += 155.0;
                            } else if (g.orbCount == 3) {
                                soft += 18.0;
                            }
                        } else if (g.orbCount >= targetOrbs) {
                            soft += 36.0;
                        }
                        break;
                    case TargetShape::Count6:
                        if (rules.pad0Mode) {
                            // P&D 0 つなげ消し (6+ ANY shape, multiplicative 1.3^N, does not stack 2nd set of same color!)
                            if (!pad0FirstConn6Hit && g.orbCount >= 6) {
                                pad0FirstConn6Hit = true;
                                soft += 460.0;
                            } else if (!pad0FirstConn6Hit && g.orbCount == 5) {
                                soft += 260.0;
                            } else if (!pad0FirstConn6Hit && g.orbCount == 4) {
                                soft += 165.0;
                            } else if (g.orbCount == 3) {
                                soft += 18.0;
                            }
                        } else if (g.orbCount >= targetOrbs) {
                            soft += 36.0;
                        }
                        break;
                    case TargetShape::Count8:
                        if (rules.pad0Mode) {
                            // P&D 0 8+ つなげ消し (1.3^N + automatic +1 Combo!)
                            if (!pad0FirstConn8Hit && g.orbCount >= 8) {
                                pad0FirstConn8Hit = true;
                                soft += 580.0;
                            } else if (!pad0FirstConn8Hit && g.orbCount >= 4) {
                                soft += 165.0 + static_cast<double>(g.orbCount - 4) * 95.0;
                            } else if (g.orbCount == 3) {
                                soft += 18.0;
                            }
                        } else if (g.orbCount >= targetOrbs) {
                            soft += 36.0;
                        }
                        break;
                    case TargetShape::Count7:
                    case TargetShape::Count9:
                        if (g.orbCount >= targetOrbs) soft += rules.pad0Mode ? 240.0 : 36.0;
                        break;
                    case TargetShape::Row:
                        if (g.fullRowMask != 0) soft += rules.pad0Mode ? 295.0 : 45.0;
                        break;
                    case TargetShape::Column:
                        if (g.fullColMask != 0) soft += 45.0;
                        break;
                    case TargetShape::Cross:
                        if (rules.pad0Mode) {
                            if (g.isExactCross5) soft += 385.0;
                            else if (g.containsCross) soft += 280.0;
                        } else if (g.containsCross) {
                            soft += 60.0;
                        }
                        break;
                    case TargetShape::LShape:
                        if (rules.pad0Mode) {
                            if (g.isLShape && g.orbCount == 5) soft += 285.0;
                            else if (g.isLShape) soft += 220.0;
                        } else if (g.isLShape) {
                            soft += 50.0;
                        }
                        break;
                    case TargetShape::TShape:
                        if (g.isTShape) soft += 50.0;
                        break;
                    case TargetShape::Square2x2:
                        if (g.isSquare2x2) soft += 45.0;
                        break;
                    case TargetShape::Square3x3:
                        if (g.isSquare3x3) soft += rules.pad0Mode ? 420.0 : 75.0;
                        break;
                    case TargetShape::Connect10:
                        if (g.orbCount >= 10) soft += 460.0;
                        else if (g.orbCount >= 6) soft += static_cast<double>(g.orbCount) * 28.0;
                        break;
                    case TargetShape::Connect12:
                        if (g.orbCount >= 12) soft += 640.0;
                        else if (g.orbCount >= 6) soft += static_cast<double>(g.orbCount) * 32.0;
                        break;
                    case TargetShape::ClearAll:
                        if (sim.remainingAfterFirstWave[e] == 0) soft += 50.0;
                        break;
                    default:
                        break;
                }
            }
        }
    }

    // =========================================================================
    // 6. PUZZLE SHIELDS
    // =========================================================================
    if (rules.puzzle1.enabled && boardAfterMoves.puzzleMask1 != 0) {
        if (evaluatePuzzleMask(boardAfterMoves, sim, boardAfterMoves.puzzleMask1, rules.puzzle1, path.endIdx, shaping)) {
            markSat(ShieldStatusBits::Puzzle1);
        } else {
            unmetFocusShield = true;
            markFail(ShieldStatusBits::Puzzle1, 2.0);
        }
    }
    if (rules.puzzle2.enabled && boardAfterMoves.puzzleMask2 != 0) {
        if (evaluatePuzzleMask(boardAfterMoves, sim, boardAfterMoves.puzzleMask2, rules.puzzle2, path.endIdx, shaping)) {
            markSat(ShieldStatusBits::Puzzle2);
        } else {
            unmetFocusShield = true;
            markFail(ShieldStatusBits::Puzzle2, 2.0);
        }
    }

    // =========================================================================
    // 7. CROSS SHIELD & L / T / 2x2 / 3x3 SHAPE SHIELDS
    // =========================================================================
    if (rules.crossShield.forbidCross) {
        uint8_t forbiddenCrossHits = 0;
        for (uint8_t gi = 0; gi < sim.groupCount; ++gi) {
            const MatchGroup& g = sim.groups[gi];
            if (g.wave == 1 && g.containsCross) {
                forbiddenCrossHits++;
            }
        }
        if (forbiddenCrossHits == 0) {
            markSat(ShieldStatusBits::CrossShield);
        } else {
            markFail(ShieldStatusBits::CrossShield, static_cast<double>(forbiddenCrossHits) * 1.8);
            shaping -= static_cast<double>(forbiddenCrossHits) * 900.0;
        }
    }

    if (rules.crossShield.requiredCount > 0 && !rules.crossShield.forbidCross) {
        uint8_t crossFound = 0;
        uint8_t crossColorsMask = 0;
        uint64_t doneCrossMask = 0;
        for (uint8_t gi = 0; gi < sim.groupCount; ++gi) {
            const MatchGroup& g = sim.groups[gi];
            if (g.wave != 1) continue;
            if (rules.crossShield.requiredElement >= 0 &&
                static_cast<int8_t>(g.element) != rules.crossShield.requiredElement) {
                continue;
            }
            const uint8_t eb = elementBit(g.element);
            if (rules.crossShield.requiredElementsMask != 0 &&
                (rules.crossShield.requiredElementsMask & eb) == 0) {
                continue;
            }
            const bool isCross = rules.crossShield.strict5Orbs ? g.isExactCross5 : g.containsCross;
            if (!isCross) continue;
            if (rules.crossShield.requireDistinctColors && (crossColorsMask & eb) != 0) {
                continue;
            }
            crossColorsMask |= eb;
            doneCrossMask |= g.cellMask;
            crossFound++;
        }
        const uint8_t missingCrossColors = static_cast<uint8_t>(rules.crossShield.requiredElementsMask & ~crossColorsMask);
        const uint8_t matchedReqCrossColors = static_cast<uint8_t>(rules.crossShield.requiredElementsMask & crossColorsMask);
        if (crossFound >= rules.crossShield.requiredCount && missingCrossColors == 0) {
            markSat(ShieldStatusBits::CrossShield);
            shaping += 2200.0 * static_cast<double>(crossFound);
        } else {
            unmetFocusShield = true;
            const int missCount = std::max(
                static_cast<int>(rules.crossShield.requiredCount) - static_cast<int>(crossFound),
                static_cast<int>(std::popcount(missingCrossColors))
            );
            markFail(ShieldStatusBits::CrossShield, static_cast<double>(std::max(1, missCount)) * 1.5);
            shaping += 1600.0 * static_cast<double>(std::min(crossFound, rules.crossShield.requiredCount));
            shaping += 900.0 * static_cast<double>(std::popcount(matchedReqCrossColors));
            shaping += computeCrossShaping(
                boardAfterMoves, sim, rules.crossShield, path.endIdx,
                doneCrossMask, crossColorsMask,
                static_cast<uint8_t>(std::max(1, missCount))
            );
        }
    }

    if (rules.shapeShield.requireLCount > 0 || rules.shapeShield.requireTCount > 0 ||
        rules.shapeShield.requireSquare2x2Count > 0 || rules.shapeShield.requireSquare3x3Count > 0) {
        uint8_t lFound = 0, tFound = 0, sqFound = 0, sq3Found = 0;
        uint8_t lColorsMask = 0, tColorsMask = 0, sq2ColorsMask = 0, sq3ColorsMask = 0;
        uint64_t doneLMask = 0, doneTMask = 0, doneSq2Mask = 0, doneSq3Mask = 0;
        for (uint8_t gi = 0; gi < sim.groupCount; ++gi) {
            const MatchGroup& g = sim.groups[gi];
            if (g.wave != 1) continue;
            const uint8_t eb = elementBit(g.element);
            // Official Skills #15 (T字限盾), #16 (L字限盾), 2x2 & 3x3 Squares (multi-color AND + optional distinct colors!)
            if (g.isLShape && (!rules.shapeShield.strictShape || g.orbCount == 5) &&
                (rules.shapeShield.lElementsMask == 0 || (rules.shapeShield.lElementsMask & eb) != 0) &&
                (!rules.shapeShield.requireDistinctColors || (lColorsMask & eb) == 0)) {
                lFound++;
                lColorsMask |= eb;
                doneLMask |= g.cellMask;
            }
            if (g.isTShape && (!rules.shapeShield.strictShape || g.orbCount == 5) &&
                (rules.shapeShield.tElementsMask == 0 || (rules.shapeShield.tElementsMask & eb) != 0) &&
                (!rules.shapeShield.requireDistinctColors || (tColorsMask & eb) == 0)) {
                tFound++;
                tColorsMask |= eb;
                doneTMask |= g.cellMask;
            }
            if (g.isSquare2x2 && (!rules.shapeShield.strictShape || g.orbCount == 4) &&
                (rules.shapeShield.sq2x2ElementsMask == 0 || (rules.shapeShield.sq2x2ElementsMask & eb) != 0) &&
                (!rules.shapeShield.requireDistinctColors || (sq2ColorsMask & eb) == 0)) {
                sqFound++;
                sq2ColorsMask |= eb;
                doneSq2Mask |= g.cellMask;
            }
            if (g.isSquare3x3 && (!rules.shapeShield.strictShape || g.orbCount == 9) &&
                (rules.shapeShield.sq3x3ElementsMask == 0 || (rules.shapeShield.sq3x3ElementsMask & eb) != 0) &&
                (!rules.shapeShield.requireDistinctColors || (sq3ColorsMask & eb) == 0)) {
                sq3Found++;
                sq3ColorsMask |= eb;
                doneSq3Mask |= g.cellMask;
            }
        }
        const uint8_t missingLColors = static_cast<uint8_t>(rules.shapeShield.lElementsMask & ~lColorsMask);
        const uint8_t missingTColors = static_cast<uint8_t>(rules.shapeShield.tElementsMask & ~tColorsMask);
        const uint8_t missingSq2Colors = static_cast<uint8_t>(rules.shapeShield.sq2x2ElementsMask & ~sq2ColorsMask);
        const uint8_t missingSq3Colors = static_cast<uint8_t>(rules.shapeShield.sq3x3ElementsMask & ~sq3ColorsMask);
        const int missL = std::max(
            static_cast<int>(rules.shapeShield.requireLCount) - static_cast<int>(lFound),
            static_cast<int>(std::popcount(missingLColors))
        );
        const int missT = std::max(
            static_cast<int>(rules.shapeShield.requireTCount) - static_cast<int>(tFound),
            static_cast<int>(std::popcount(missingTColors))
        );
        const int missSq2 = std::max(
            static_cast<int>(rules.shapeShield.requireSquare2x2Count) - static_cast<int>(sqFound),
            static_cast<int>(std::popcount(missingSq2Colors))
        );
        const int missSq3 = std::max(
            static_cast<int>(rules.shapeShield.requireSquare3x3Count) - static_cast<int>(sq3Found),
            static_cast<int>(std::popcount(missingSq3Colors))
        );
        bool shapeOk = true;
        if (missL > 0) {
            shapeOk = false;
            unmetFocusShield = true;
            markFail(ShieldStatusBits::ShapeShield, static_cast<double>(missL) * 1.5);
        }
        if (missT > 0) {
            shapeOk = false;
            unmetFocusShield = true;
            markFail(ShieldStatusBits::ShapeShield, static_cast<double>(missT) * 1.5);
        }
        if (missSq2 > 0) {
            shapeOk = false;
            unmetFocusShield = true;
            markFail(ShieldStatusBits::ShapeShield, static_cast<double>(missSq2) * 1.3);
        }
        if (missSq3 > 0) {
            shapeOk = false;
            unmetFocusShield = true;
            markFail(ShieldStatusBits::ShapeShield, static_cast<double>(missSq3) * 1.8);
        }
        if (shapeOk) {
            markSat(ShieldStatusBits::ShapeShield);
            const uint8_t totalReq = static_cast<uint8_t>(
                rules.shapeShield.requireLCount + rules.shapeShield.requireTCount + rules.shapeShield.requireSquare2x2Count
            );
            shaping += 2200.0 * static_cast<double>(std::max<uint8_t>(1, totalReq))
                     + 3000.0 * static_cast<double>(rules.shapeShield.requireSquare3x3Count);
        } else {
            // Preserve already-completed shapes while guiding beam search specifically toward remaining missing colors!
            shaping += 2100.0 * static_cast<double>(std::min(lFound, rules.shapeShield.requireLCount));
            shaping += 900.0 * static_cast<double>(std::popcount(static_cast<uint8_t>(rules.shapeShield.lElementsMask & lColorsMask)));
            shaping += 2100.0 * static_cast<double>(std::min(tFound, rules.shapeShield.requireTCount));
            shaping += 900.0 * static_cast<double>(std::popcount(static_cast<uint8_t>(rules.shapeShield.tElementsMask & tColorsMask)));
            shaping += 1700.0 * static_cast<double>(std::min(sqFound, rules.shapeShield.requireSquare2x2Count));
            shaping += 2600.0 * static_cast<double>(std::min(sq3Found, rules.shapeShield.requireSquare3x3Count));
            const uint64_t allDoneShapes = doneLMask | doneTMask | doneSq2Mask | doneSq3Mask;
            if (missL > 0 || missT > 0) {
                const uint8_t targetLMask = (missingLColors != 0) ? missingLColors : rules.shapeShield.lElementsMask;
                const uint8_t targetTMask = (missingTColors != 0) ? missingTColors : rules.shapeShield.tElementsMask;
                shaping += computeLTShaping(
                    boardAfterMoves, sim,
                    missL > 0,
                    missT > 0,
                    targetLMask,
                    targetTMask,
                    rules.shapeShield.strictShape,
                    path.endIdx,
                    allDoneShapes,
                    allDoneShapes,
                    static_cast<uint8_t>(std::max(1, missL)),
                    static_cast<uint8_t>(std::max(1, missT))
                );
            }
            if (missSq2 > 0) {
                shaping += computeSquareShaping(
                    boardAfterMoves, sim, 2,
                    (missingSq2Colors != 0) ? missingSq2Colors : rules.shapeShield.sq2x2ElementsMask,
                    rules.shapeShield.strictShape,
                    path.endIdx,
                    allDoneShapes,
                    static_cast<uint8_t>(missSq2)
                );
            }
            if (missSq3 > 0) {
                shaping += computeSquareShaping(
                    boardAfterMoves, sim, 3,
                    (missingSq3Colors != 0) ? missingSq3Colors : rules.shapeShield.sq3x3ElementsMask,
                    rules.shapeShield.strictShape,
                    path.endIdx,
                    allDoneShapes,
                    static_cast<uint8_t>(missSq3)
                );
            }
        }
    }

    // =========================================================================
    // 8. AMELIORATION (直排昇华 & 横排)
    // =========================================================================
    bool anyColEnabled = false;
    bool colHardOk = true;
    for (uint8_t c = 0; c < boardAfterMoves.cols; ++c) {
        const ColumnAmeliorationRule& cr = rules.columnRules[c];
        if (!cr.enabled) continue;
        anyColEnabled = true;
        const uint8_t targetRun = (cr.minOrbs == 255) ? boardAfterMoves.rows : cr.minOrbs;
        uint8_t bestColRun = 0;
        for (uint8_t gi = 0; gi < sim.groupCount; ++gi) {
            const MatchGroup& g = sim.groups[gi];
            if (g.wave != 1) continue;
            if (cr.requiredElement >= 0 && static_cast<int8_t>(g.element) != cr.requiredElement) continue;
            if (g.colMaxRun[c] > bestColRun) bestColRun = g.colMaxRun[c];
        }
        if (bestColRun >= targetRun) {
            soft += 42.0;
        } else if (cr.hardRequired) {
            colHardOk = false;
            markFail(ShieldStatusBits::ColumnAmeliorate, 1.0);
            shaping += static_cast<double>(bestColRun) * 140.0;
        } else {
            soft += static_cast<double>(bestColRun) * 6.0;
        }
    }
    if (anyColEnabled && colHardOk) {
        markSat(ShieldStatusBits::ColumnAmeliorate);
    }

    bool anyRowEnabled = false;
    bool rowHardOk = true;
    for (uint8_t r = 0; r < boardAfterMoves.rows; ++r) {
        const RowBonusRule& rr = rules.rowRules[r];
        if (!rr.enabled) continue;
        anyRowEnabled = true;
        bool hitRow = false;
        for (uint8_t gi = 0; gi < sim.groupCount; ++gi) {
            const MatchGroup& g = sim.groups[gi];
            if (g.wave != 1) continue;
            if (rr.requiredElement >= 0 && static_cast<int8_t>(g.element) != rr.requiredElement) continue;
            if ((g.fullRowMask & (1u << r)) != 0) {
                hitRow = true;
                break;
            }
        }
        if (hitRow) {
            soft += 48.0;
        } else if (rr.hardRequired) {
            rowHardOk = false;
            markFail(ShieldStatusBits::RowBonus, 1.0);
        }
    }
    if (anyRowEnabled && rowHardOk) {
        markSat(ShieldStatusBits::RowBonus);
    }

    // =========================================================================
    // 8B. PUZZLE & DRAGONS 0 & CLASSIC P&D SPECIAL ORBS, AWAKENINGS & ROULETTE
    // =========================================================================
    const bool hasPad0Content =
        rules.pad0Mode || rules.padClassicMode ||
        sim.padBombRemaining > 0 || sim.padBombCleared > 0 ||
        sim.padPoisonCleared > 0 || sim.padMortalPoisonCleared > 0 ||
        sim.padJammerCleared > 0 || sim.padJammerRemaining > 0 ||
        sim.padNailCleared > 0 || sim.padComboDropCleared > 0 ||
        rules.pad0RequireHeartColumnFua || rules.pad0RequireHeart3x3Sfua ||
        rules.padClassicRequireHeartL;
    if (hasPad0Content) {
        bool padHazardOk = true;
        // 1. Bomb orbs (爆弹珠): MUST be cleared or explodes row+col!
        if (rules.pad0MustClearBombs && sim.padBombRemaining > 0) {
            padHazardOk = false;
            unmetFocusShield = true;
            markFail(ShieldStatusBits::Pad0HazardRule, static_cast<double>(sim.padBombRemaining) * 1.8);
            for (uint8_t i = 0; i < totalCells; ++i) {
                if (boardAfterMoves.cells[i].element == Element::Bomb &&
                    (sim.allWavesClearedMask & bitOf(i)) == 0) {
                    shaping += computeAnchorOrbShaping(boardAfterMoves, i, path.endIdx, 260.0);
                }
            }
        }
        // 2. Poison / Mortal Poison (毒 / 猛毒): hard avoid by default
        if (rules.pad0AvoidPoison && sim.padPoisonCleared > 0) {
            padHazardOk = false;
            markFail(ShieldStatusBits::Pad0HazardRule, static_cast<double>(sim.padPoisonCleared) * 0.6);
            shaping -= static_cast<double>(sim.padPoisonCleared) * 260.0;
        }
        if (rules.pad0AvoidMortalPoison && sim.padMortalPoisonCleared > 0) {
            padHazardOk = false;
            markFail(ShieldStatusBits::Pad0HazardRule, static_cast<double>(sim.padMortalPoisonCleared) * 1.2);
            shaping -= static_cast<double>(sim.padMortalPoisonCleared) * 420.0;
        }
        // 3. Jammer (邪魔): 0=ignore, 1=soft clear, 2=hard clear all
        if (rules.pad0JammerPolicy == 1 && sim.padJammerCleared > 0) {
            soft += static_cast<double>(sim.padJammerCleared) * 24.0;
        } else if (rules.pad0JammerPolicy == 2 && sim.padJammerRemaining > 0) {
            padHazardOk = false;
            markFail(ShieldStatusBits::Pad0HazardRule, static_cast<double>(sim.padJammerRemaining) * 1.0);
        }
        if (padHazardOk && (sim.padBombCleared > 0 || rules.pad0Mode || rules.padClassicMode)) {
            markSat(ShieldStatusBits::Pad0HazardRule);
        }

        // 4. Heart Column FUA (心直排追打), Heart 3x3 SFUA (心 3x3 超追打) & Classic P&D Heart-L (回復L字 5%盾)
        bool padShapeOk = true;
        if (rules.pad0RequireHeartColumnFua) {
            if (sim.padHeartColumnFuaCount == 0) {
                padShapeOk = false;
                unmetFocusShield = true;
                markFail(ShieldStatusBits::Pad0AwakeningShape, 1.5);
                // Shaping: reward lining up Heart orbs along a vertical column
                uint8_t bestColHearts = 0;
                for (uint8_t c = 0; c < boardAfterMoves.cols; ++c) {
                    uint8_t cnt = 0;
                    for (uint8_t r = 0; r < boardAfterMoves.rows; ++r) {
                        if (boardAfterMoves.at(r, c).element == Element::Heart) cnt++;
                    }
                    if (cnt > bestColHearts) bestColHearts = cnt;
                }
                shaping += static_cast<double>(bestColHearts) * 165.0;
            } else {
                soft += 120.0;
            }
        }
        if (rules.pad0RequireHeart3x3Sfua) {
            if (sim.padHeart3x3SfuaCount == 0) {
                padShapeOk = false;
                unmetFocusShield = true;
                markFail(ShieldStatusBits::Pad0AwakeningShape, 1.5);
                shaping += computeSquareShaping(
                    boardAfterMoves, sim, 3,
                    elementBit(Element::Heart),
                    false,
                    path.endIdx
                );
            } else {
                soft += 150.0;
            }
        }
        if (rules.padClassicRequireHeartL) {
            if (sim.padHeartLCount == 0) {
                padShapeOk = false;
                unmetFocusShield = true;
                markFail(ShieldStatusBits::Pad0AwakeningShape, 1.5);
                shaping += computeLTShaping(
                    boardAfterMoves, sim,
                    true, false,
                    elementBit(Element::Heart), 0,
                    true, path.endIdx
                );
            } else {
                soft += 240.0;
            }
        }
        if (padShapeOk && (rules.pad0RequireHeartColumnFua || rules.pad0RequireHeart3x3Sfua || rules.padClassicRequireHeartL)) {
            markSat(ShieldStatusBits::Pad0AwakeningShape);
        }

        // 5. L-Shape Unlock Bonus when PadLocked orbs exist
        if (rules.pad0PreferLUnlock && sim.padLockedCountInitial > 0 && sim.padLShapeUnlocked) {
            soft += 220.0;
        }
        // 6. Minus orbs soft penalty
        if (sim.padMinusCleared > 0) {
            soft -= static_cast<double>(sim.padMinusCleared) * 14.0;
        }
        // 7. Roulette safety avoidance (when not synchronized)
        if (rules.pad0AvoidRouletteMatches && sim.padRouletteMatchCells > 0) {
            soft -= static_cast<double>(sim.padRouletteMatchCells) * 95.0;
        }

        // 8. P&D 0 Global Damage Focus Style (applies to attack colors without an explicit per-element TargetShape)
        if (rules.pad0Mode) {
            const uint8_t dStyle = rules.pad0DamageStyle;
            if (dStyle == 0) {
                // ComboFirst (切 3 高连击): split excess orbs cleanly into 3-orb combos to hit 7C/10C/14C
                for (uint8_t gi = 0; gi < sim.groupCount; ++gi) {
                    const MatchGroup& g = sim.groups[gi];
                    const uint8_t elIdx = static_cast<uint8_t>(g.element);
                    if (elIdx >= kNumElements) continue;
                    if (rules.elementRules[elIdx].targetShape != TargetShape::Any) continue;
                    if (g.orbCount == 3) soft += 16.0;
                    else if (g.orbCount > 3) soft -= 14.0 * static_cast<double>(g.orbCount - 3);
                }
            } else if (dStyle == 1) {
                // Tpa4Combo (4 珠 2体攻撃 3.5x + 连击): reward exact 4-orb attack matches strongly
                for (uint8_t gi = 0; gi < sim.groupCount; ++gi) {
                    const MatchGroup& g = sim.groups[gi];
                    const uint8_t elIdx = static_cast<uint8_t>(g.element);
                    if (elIdx >= 5) continue; // Attack colors Water..Dark
                    if (rules.elementRules[elIdx].targetShape != TargetShape::Any) continue;
                    if (g.orbCount == 4) soft += 240.0;
                    else if (g.orbCount > 4) soft -= 24.0 * static_cast<double>(g.orbCount - 4);
                }
            } else if (dStyle == 2) {
                // Mass5Combo (5 珠全体 + 连击): make 1 clean 5-orb attack sweep + split all remaining into 3s
                bool massSweepHit = false;
                for (uint8_t gi = 0; gi < sim.groupCount; ++gi) {
                    const MatchGroup& g = sim.groups[gi];
                    const uint8_t elIdx = static_cast<uint8_t>(g.element);
                    if (elIdx >= kNumElements) continue;
                    if (rules.elementRules[elIdx].targetShape != TargetShape::Any) continue;
                    if (elIdx < 5 && !massSweepHit && g.orbCount >= 5) {
                        massSweepHit = true;
                        soft += (g.orbCount == 5) ? 340.0 : 280.0;
                    } else if (elIdx < 5 && !massSweepHit && g.orbCount == 4) {
                        soft += 155.0;
                    } else if (g.orbCount == 3) {
                        soft += 16.0;
                    }
                }
            } else if (dStyle == 3 || dStyle == 4) {
                // Connect6Combo (6+ つなげ消し 1.3^N) / Connect8Combo (8+ つなげ消し +1C):
                // Pick the highest-priority / most abundant attack color meeting target count, build ONE
                // connected blob (any shape!) to trigger multiplicative 1.3^N, and split remaining into 3s!
                const uint8_t targetConn = (dStyle == 4) ? 8 : 6;
                uint8_t bestEl = 255;
                int bestRank = -1;
                for (uint8_t e = 0; e < 5; ++e) {
                    if (rules.elementRules[e].targetShape != TargetShape::Any) continue;
                    if (rules.elementRules[e].priority == ElementPriority::Reserve) continue;
                    const uint8_t cnt = sim.initialElementCounts[e];
                    if (cnt < 6) continue;
                    int rank = static_cast<int>(cnt) + (rules.elementRules[e].priority == ElementPriority::High ? 20 : 0);
                    if (dStyle == 4 && cnt >= 8) rank += 30;
                    if (rank > bestRank) {
                        bestRank = rank;
                        bestEl = e;
                    }
                }
                bool primaryConnHit = false;
                uint8_t secondaryHitMask = 0;
                for (uint8_t gi = 0; gi < sim.groupCount; ++gi) {
                    const MatchGroup& g = sim.groups[gi];
                    const uint8_t elIdx = static_cast<uint8_t>(g.element);
                    if (elIdx >= kNumElements) continue;
                    if (rules.elementRules[elIdx].targetShape != TargetShape::Any) continue;
                    if (elIdx == bestEl && !primaryConnHit) {
                        const uint8_t effTarget = (sim.initialElementCounts[bestEl] >= targetConn) ? targetConn : 6;
                        if (g.orbCount >= effTarget) {
                            primaryConnHit = true;
                            soft += (effTarget >= 8) ? 580.0 : 460.0;
                        } else if (g.orbCount >= 4) {
                            // Monotonic gradient strictly beats 2x3 splitting (+320) during beam search
                            soft += 165.0 + static_cast<double>(g.orbCount - 4) * 95.0;
                        }
                    } else if (elIdx < 5 && g.orbCount >= 6 && (secondaryHitMask & (1u << elIdx)) == 0) {
                        // Bonus if a secondary color also naturally hits 6+ Connect (once per color)
                        secondaryHitMask |= static_cast<uint8_t>(1u << elIdx);
                        soft += 190.0;
                    } else if (g.orbCount == 3) {
                        soft += 16.0;
                    }
                }
                if (!primaryConnHit && bestEl < 5) {
                    // Cluster gradient: gently pull `bestEl` orbs orthogonally adjacent so Beam Search
                    // converges toward a 6+/8+ connected blob even when orbs start scattered across the board.
                    int adjPairs = 0;
                    const Element targetE = static_cast<Element>(bestEl);
                    for (uint8_t r = 0; r < boardAfterMoves.rows; ++r) {
                        for (uint8_t c = 0; c < boardAfterMoves.cols; ++c) {
                            const Cell& cur = boardAfterMoves.at(r, c);
                            if (cur.element != targetE || !cur.isMatchable()) continue;
                            if (c + 1 < boardAfterMoves.cols) {
                                const Cell& rt = boardAfterMoves.at(r, static_cast<uint8_t>(c + 1));
                                if (rt.element == targetE && rt.isMatchable()) ++adjPairs;
                            }
                            if (r + 1 < boardAfterMoves.rows) {
                                const Cell& dn = boardAfterMoves.at(static_cast<uint8_t>(r + 1), c);
                                if (dn.element == targetE && dn.isMatchable()) ++adjPairs;
                            }
                        }
                    }
                    shaping += static_cast<double>(std::min(adjPairs, 12)) * 16.0;
                }
            }
        }

        // 9. Classic Puzzle & Dragons (パズル＆ドラゴンズ) Dedicated Awakenings, Nail/Edamame & Super-Blind Cross!
        if (rules.padClassicMode) {
            // Classic P&D Nail Orb (釘ドロップ): 1% enemy max HP gravity dmg per matched Nail orb!
            if (rules.padClassicPrioritizeNail && sim.padNailCleared > 0) {
                soft += static_cast<double>(sim.padNailCleared) * 110.0;
            }
            // Classic P&D Combo Drop / Edamame (枝豆): +1C already credited in simulator, extra preference!
            if (sim.padComboDropCleared > 0) {
                soft += static_cast<double>(sim.padComboDropCleared) * 28.0;
            }
            // Classic P&D Cross clears 3 turns of Super Blind Skyfall (超暗闇目覚め)!
            // Monotonic shaping: max incomplete shaping (~420) << completed Cross (+950)!
            if (rules.padClassicCrossClearSuperBlind && sim.padSuperBlindCountInitial > 0) {
                if (sim.padCrossCount > 0) {
                    soft += 950.0;
                } else {
                    CrossShieldRule sbCrossRule{};
                    sbCrossRule.requiredCount = 1;
                    sbCrossRule.strict5Orbs = true;
                    sbCrossRule.requiredElement = -1;
                    shaping += computeCrossShaping(boardAfterMoves, sim, sbCrossRule, path.endIdx) * 0.14;
                }
            }
            // Classic P&D Thorn deals 4% max HP per touch (double P&D 0) -> stronger touch penalty when allowed
            if (path.burningTileHits > 0) {
                soft -= static_cast<double>(path.burningTileHits) * 30.0;
            }

            const uint8_t cStyle = rules.padClassicDamageStyle;
            if (cStyle == 0) {
                // ComboFirst (切 3 高连击 / 7C / 10C)
                for (uint8_t gi = 0; gi < sim.groupCount; ++gi) {
                    const MatchGroup& g = sim.groups[gi];
                    const uint8_t elIdx = static_cast<uint8_t>(g.element);
                    if (elIdx >= kNumElements) continue;
                    if (rules.elementRules[elIdx].targetShape != TargetShape::Any) continue;
                    if (g.orbCount == 3) soft += 16.0;
                    else if (g.orbCount > 3) soft -= 14.0 * static_cast<double>(g.orbCount - 3);
                }
            } else if (cStyle == 1) {
                // Tpa4Combo (2体攻撃 2.2x + 解禁消潜觉)
                for (uint8_t gi = 0; gi < sim.groupCount; ++gi) {
                    const MatchGroup& g = sim.groups[gi];
                    const uint8_t elIdx = static_cast<uint8_t>(g.element);
                    if (elIdx >= 5) continue;
                    if (rules.elementRules[elIdx].targetShape != TargetShape::Any) continue;
                    if (g.orbCount == 4) soft += 235.0;
                    else if (g.orbCount > 4) soft -= 24.0 * static_cast<double>(g.orbCount - 4);
                }
            } else if (cStyle == 2) {
                // Row6Combo (列強化 +20%/个: STRICT full horizontal row of `cols` orbs!)
                uint8_t bestRowEl = 255;
                int bestRank = -1;
                for (uint8_t e = 0; e < 5; ++e) {
                    if (rules.elementRules[e].targetShape != TargetShape::Any) continue;
                    if (rules.elementRules[e].priority == ElementPriority::Reserve) continue;
                    const uint8_t cnt = sim.initialElementCounts[e];
                    if (cnt < boardAfterMoves.cols) continue;
                    int rank = static_cast<int>(cnt) + (rules.elementRules[e].priority == ElementPriority::High ? 25 : 0);
                    if (rank > bestRank) {
                        bestRank = rank;
                        bestRowEl = e;
                    }
                }
                bool anyFullRowHit = false;
                for (uint8_t gi = 0; gi < sim.groupCount; ++gi) {
                    const MatchGroup& g = sim.groups[gi];
                    const uint8_t elIdx = static_cast<uint8_t>(g.element);
                    if (elIdx >= kNumElements) continue;
                    if (rules.elementRules[elIdx].targetShape != TargetShape::Any) continue;
                    if (elIdx < 5 && g.fullRowMask != 0) {
                        const uint8_t rowsCovered = static_cast<uint8_t>(std::popcount(g.fullRowMask));
                        soft += (elIdx == bestRowEl ? 520.0 : 340.0) * static_cast<double>(rowsCovered);
                        anyFullRowHit = true;
                    } else if (g.orbCount == 3) {
                        soft += 14.0;
                    }
                }
                if (!anyFullRowHit && bestRowEl < 5) {
                    // Horizontal-row shaping gradient: reward lining `bestRowEl` orbs along the same row!
                    const Element targetE = static_cast<Element>(bestRowEl);
                    uint8_t maxRowOrbs = 0;
                    for (uint8_t r = 0; r < boardAfterMoves.rows; ++r) {
                        uint8_t cnt = 0;
                        for (uint8_t c = 0; c < boardAfterMoves.cols; ++c) {
                            if (boardAfterMoves.at(r, c).element == targetE && boardAfterMoves.at(r, c).isMatchable()) cnt++;
                        }
                        if (cnt > maxRowOrbs) maxRowOrbs = cnt;
                    }
                    shaping += static_cast<double>(maxRowOrbs) * 85.0;
                }
            } else if (cStyle == 3) {
                // Connect12Combo (超つなげ消し強化 >=12 orbs -> 12x!)
                uint8_t bestEl = 255;
                int bestRank = -1;
                for (uint8_t e = 0; e < 5; ++e) {
                    if (rules.elementRules[e].targetShape != TargetShape::Any) continue;
                    if (rules.elementRules[e].priority == ElementPriority::Reserve) continue;
                    const uint8_t cnt = sim.initialElementCounts[e];
                    if (cnt < 9) continue; // Needs enough orbs to push toward 12
                    int rank = static_cast<int>(cnt) + (rules.elementRules[e].priority == ElementPriority::High ? 30 : 0);
                    if (cnt >= 12) rank += 40;
                    if (rank > bestRank) {
                        bestRank = rank;
                        bestEl = e;
                    }
                }
                bool hit12 = false;
                uint8_t bestElGroups = 0;
                uint8_t maxBestElGroup = 0;
                for (uint8_t gi = 0; gi < sim.groupCount; ++gi) {
                    const MatchGroup& g = sim.groups[gi];
                    const uint8_t elIdx = static_cast<uint8_t>(g.element);
                    if (elIdx >= kNumElements) continue;
                    if (rules.elementRules[elIdx].targetShape != TargetShape::Any) continue;
                    if (elIdx == bestEl) {
                        bestElGroups++;
                        if (g.orbCount > maxBestElGroup) maxBestElGroup = g.orbCount;
                        if (g.orbCount >= 12 && !hit12) {
                            hit12 = true;
                            soft += 1650.0;
                        }
                    } else if (g.orbCount == 3) {
                        soft += 16.0;
                    }
                }
                if (!hit12 && bestEl < 5) {
                    // Strictly monotonic gradient: max incomplete (~920) << completed >=12 (+1650)!
                    if (maxBestElGroup >= 4) {
                        soft += static_cast<double>(std::min<uint8_t>(maxBestElGroup, 11) - 3) * 65.0;
                    }
                    if (bestElGroups > 1) {
                        soft -= static_cast<double>(bestElGroups - 1) * 185.0;
                    }
                    int adjPairs = 0;
                    const Element targetE = static_cast<Element>(bestEl);
                    for (uint8_t r = 0; r < boardAfterMoves.rows; ++r) {
                        for (uint8_t c = 0; c < boardAfterMoves.cols; ++c) {
                            const Cell& cur = boardAfterMoves.at(r, c);
                            if (cur.element != targetE || !cur.isMatchable()) continue;
                            if (c + 1 < boardAfterMoves.cols && boardAfterMoves.at(r, static_cast<uint8_t>(c + 1)).element == targetE) ++adjPairs;
                            if (r + 1 < boardAfterMoves.rows && boardAfterMoves.at(static_cast<uint8_t>(r + 1), c).element == targetE) ++adjPairs;
                        }
                    }
                    shaping += static_cast<double>(std::min(adjPairs, 20)) * 18.0;
                }
            } else if (cStyle == 4) {
                // Vdp3x3Combo (ダメージ無効貫通 3x3 = 3.5x)
                uint8_t vdpMask = 0;
                for (uint8_t e = 0; e < 5; ++e) {
                    if (rules.elementRules[e].targetShape != TargetShape::Any) continue;
                    if (rules.elementRules[e].priority == ElementPriority::Reserve) continue;
                    if (sim.initialElementCounts[e] >= 9) vdpMask |= static_cast<uint8_t>(1u << e);
                }
                bool hitVdp = false;
                for (uint8_t gi = 0; gi < sim.groupCount; ++gi) {
                    const MatchGroup& g = sim.groups[gi];
                    const uint8_t elIdx = static_cast<uint8_t>(g.element);
                    if (elIdx < 5 && g.isSquare3x3) {
                        soft += (g.orbCount == 9) ? 1150.0 : 950.0;
                        hitVdp = true;
                    } else if (elIdx < kNumElements && g.orbCount == 3) {
                        soft += 14.0;
                    }
                }
                if (!hitVdp && vdpMask != 0) {
                    shaping += computeSquareShaping(boardAfterMoves, sim, 3, vdpMask, false, path.endIdx) * 0.14;
                }
            } else if (cStyle == 5) {
                // TShape5Combo (T字消し攻撃 8x!) — monotonic: max incomplete (~420) << completed (+950)
                bool hitT = false;
                for (uint8_t gi = 0; gi < sim.groupCount; ++gi) {
                    const MatchGroup& g = sim.groups[gi];
                    const uint8_t elIdx = static_cast<uint8_t>(g.element);
                    if (elIdx < 5 && g.isTShape && g.orbCount == 5) {
                        soft += 950.0;
                        hitT = true;
                    } else if (elIdx < kNumElements && g.orbCount == 3) {
                        soft += 14.0;
                    }
                }
                if (!hitT) {
                    shaping += computeLTShaping(boardAfterMoves, sim, false, true, 0, 0x1Fu, true, path.endIdx) * 0.14;
                }
            } else if (cStyle == 6) {
                // LShape5Combo (L字消し攻撃 2.2x + 解锁) — monotonic: max incomplete (~420) << completed (+780)
                bool hitL = false;
                for (uint8_t gi = 0; gi < sim.groupCount; ++gi) {
                    const MatchGroup& g = sim.groups[gi];
                    const uint8_t elIdx = static_cast<uint8_t>(g.element);
                    if (elIdx < 5 && g.isLShape && g.orbCount == 5) {
                        soft += 780.0;
                        hitL = true;
                    } else if (elIdx < kNumElements && g.orbCount == 3) {
                        soft += 14.0;
                    }
                }
                if (!hitL) {
                    shaping += computeLTShaping(boardAfterMoves, sim, true, false, 0x1Fu, 0, true, path.endIdx) * 0.14;
                }
            }
        }
    }

    // =========================================================================
    // 9. CORE COMBO, CLUSTER GRADIENT, SHIELD-FIRST FOCUS & PATH COST
    // =========================================================================
    const bool hasExactComboGoal = (rules.exactTotalCombo >= 0 || rules.exactFirstWaveCombo >= 0 ||
                                    rules.maxTotalCombo >= 0 || rules.comboParity != ComboParity::Any);

    const bool needMoreOrbsForGoal =
        (!hasExactComboGoal) ||
        (rules.exactTotalCombo >= 0 && sim.totalCombo < static_cast<uint8_t>(rules.exactTotalCombo)) ||
        (rules.exactFirstWaveCombo >= 0 && sim.firstWaveCombo < static_cast<uint8_t>(rules.exactFirstWaveCombo)) ||
        (rules.exactFirstWaveTotalOrbs >= 0 && sim.firstWaveOrbsTotal < static_cast<uint16_t>(rules.exactFirstWaveTotalOrbs));

    // When a strict geometry / enchanted / digital shield is still UNMET, dampen irrelevant side-combo
    // weight so side combos never hijack Beam Search away from solving the primary shield!
    const double sideComboScale = unmetFocusShield ? 0.15 : 1.0;

    if (!hasExactComboGoal) {
        soft += static_cast<double>(evalCombo) * 140.0 * sideComboScale;
        if (!rules.firstWaveOnlyScoring) {
            soft += static_cast<double>(sim.firstWaveCombo) * 20.0 * sideComboScale;
        }
    } else {
        if (rules.avoidSkyfallRisk && comboOk && rules.exactTotalCombo >= 0) {
            soft -= static_cast<double>(sim.skyfallRiskPairs) * 8.5;
        }
        // For Exact First-Wave Combo (固定首消 N 连击盾), wave 2+ cascade combos are BONUS damage, not a failure!
        if (rules.exactFirstWaveCombo >= 0 && comboOk && sim.totalCombo > sim.firstWaveCombo) {
            soft += static_cast<double>(sim.totalCombo - sim.firstWaveCombo) * 18.0;
        }
    }

    if (needMoreOrbsForGoal && !unmetFocusShield) {
        shaping += computeClusterShaping(sim.settledBoard, rules);
    } else if (rules.exactFirstWaveTotalOrbs >= 0 &&
               sim.firstWaveOrbsTotal < static_cast<uint16_t>(rules.exactFirstWaveTotalOrbs)) {
        shaping += computeClusterShaping(sim.settledBoard, rules) * 1.4;
    }

    if (rules.forceSplitThree) {
        for (uint8_t gi = 0; gi < sim.groupCount; ++gi) {
            const MatchGroup& g = sim.groups[gi];
            if (g.orbCount == 3) soft += 8.0 * sideComboScale;
            else if (g.orbCount > 3) soft -= static_cast<double>(g.orbCount - 3) * 10.0 * sideComboScale;
        }
    } else if (rules.fourPlusPolicy == FourPlusPolicy::MaxOrbs) {
        soft += static_cast<double>(sim.totalOrbsEliminated) * 6.0 * sideComboScale;
    } else if (rules.fourPlusPolicy == FourPlusPolicy::SingleGroup) {
        for (uint8_t gi = 0; gi < sim.groupCount; ++gi) {
            const MatchGroup& g = sim.groups[gi];
            if (g.orbCount >= 4) soft += static_cast<double>(g.orbCount) * 8.0 * sideComboScale;
        }
    } else {
        soft += static_cast<double>(sim.totalOrbsEliminated) * 3.0 * sideComboScale;
    }

    if (rules.preferEnchanted) {
        for (uint8_t gi = 0; gi < sim.groupCount; ++gi) {
            soft += static_cast<double>(sim.groups[gi].enchantedCount) * 6.0 * sideComboScale;
        }
    }
        if (rules.maximizeElementOrbIndex >= 0 && rules.maximizeElementOrbIndex < kNumElements) {
            soft += static_cast<double>(sim.totalElementOrbs[static_cast<uint8_t>(rules.maximizeElementOrbIndex)]) * 95.0;
        }

    if (rules.preferRace) {
        for (uint8_t gi = 0; gi < sim.groupCount; ++gi) {
            soft += static_cast<double>(sim.groups[gi].raceCount) * 6.0 * sideComboScale;
        }
    }

    soft -= static_cast<double>(path.stepCount) * rules.stepPenaltyWeight;
    soft -= static_cast<double>(path.diagonalSteps) * rules.diagonalPenaltyWeight;
    soft -= static_cast<double>(path.burningTileHits) * 35.0;
    soft -= static_cast<double>(path.trailBurningHits) * 35.0;
    soft -= static_cast<double>(path.miasmaHits) * 30.0;
    soft -= static_cast<double>(path.mudHits) * 90.0;
    soft -= static_cast<double>(path.timeReduceHits) * 65.0;
    soft -= static_cast<double>(path.witheredVineHits) * 22.0;

    ev.allHardConstraintsMet = (fail == 0);
    ev.satisfiedFlags = sat;
    ev.failedFlags = fail;
    ev.hardPenalty = penalty;
    ev.shapingBonus = shaping;
    ev.softScore = soft;
    ev.totalScore = (ev.allHardConstraintsMet ? 1000000.0 : 0.0) - penalty + shaping + soft;
    return ev;
}

} // namespace autodora
