#pragma once

#include "autodora/board.hpp"
#include "autodora/rules.hpp"

#include <array>
#include <cstdint>

namespace autodora {

constexpr uint8_t kMaxMatchGroups = 32;

struct MatchGroup {
    uint8_t wave = 1;            // 1 = 首消 (First Wave), 2+ = 叠珠/天降
    Element element = Element::Empty;
    uint8_t groupElementsMask = 0; // 跨属兼珠消除时包含的全部属性位掩码
    uint64_t cellMask = 0;       // 参与消除的格子掩码
    uint8_t orbCount = 0;
    uint8_t enchantedCount = 0;
    uint8_t raceCount = 0;
    uint8_t raceTypesMask = 0;   // 本组消除包含的具体种族掩码 (bit 0..6)

    // Geometry detections
    bool isExactCross5 = false;  // 严格 5 颗十字
    bool containsCross = false;  // 包含 5 颗十字核心
    bool isLShape = false;
    bool isTShape = false;
    bool isSquare2x2 = false;
    bool isSquare3x3 = false;    // 包含 3x3 正方九宫
    uint8_t fullRowMask = 0;     // 哪些横行被该组完整覆盖
    uint8_t fullColMask = 0;     // 哪些直行被该组完整覆盖
    std::array<uint8_t, kMaxBoardDim> colMaxRun{}; // 该组在各直行中的最大连续纵向颗数
};

// Stack-allocated SimulationResult: ZERO heap allocations in beam search hot path!
struct SimulationResult {
    std::array<MatchGroup, kMaxMatchGroups> groups{};
    uint8_t groupCount = 0;

    uint8_t firstWaveCombo = 0;
    uint8_t secondWaveCombo = 0;
    uint8_t totalCombo = 0;
    uint8_t cascadeWaves = 0;

    uint16_t firstWaveOrbsTotal = 0;
    uint16_t totalOrbsEliminated = 0;
    uint16_t matchableCellsAtStart = 0;

    uint8_t firstWaveElementsMask = 0;
    uint8_t secondWaveElementsMask = 0;
    uint8_t totalElementsMask = 0;
    uint8_t firstWaveEnchantedElementsMask = 0;
    uint8_t totalEnchantedElementsMask = 0;
    uint8_t firstWaveRaceElementsMask = 0;
    uint8_t firstWaveRaceTypesMask = 0;
    uint8_t totalRaceTypesMask = 0;        // 全回合消除的种族掩码 (含天降, 供避消种族彩虹盾判定)
    uint8_t forbiddenRaceOrbsCleared = 0;  // 误消的避消种族符石颗数
    uint8_t totalRaceOrbsFirstWave = 0;

    std::array<uint8_t, kNumElements> firstWaveElementCombos{};
    std::array<uint8_t, kNumElements> totalElementCombos{};
    std::array<uint8_t, kNumElements> firstWaveElementOrbs{};
    std::array<uint8_t, kNumElements> totalElementOrbs{};
    std::array<uint8_t, kNumElements> initialElementCounts{};
    std::array<uint8_t, kNumElements> remainingAfterFirstWave{};
    std::array<uint8_t, kNumElements> settledElementCounts{};

    // Hazard clearance tracking
    uint64_t firstWaveClearedMask = 0;
    uint64_t allWavesClearedMask = 0;
    uint8_t electrifiedRemaining = 0;
    uint8_t bloodDrainRemainingFirstWave = 0;
    uint8_t burningRemaining = 0;
    uint8_t bombRemainingFirstWave = 0;
    uint8_t frozenRemaining = 0;
    uint8_t foamRemaining = 0;
    uint16_t foamAdjacentHits = 0;
    uint8_t lockedHurtRemainingFirstWave = 0;
    uint8_t lockedAtkDownRemaining = 0;
    uint8_t lightPrisonRemaining = 0;
    uint8_t luminousCleared = 0;
    uint8_t weakenedEliminated = 0;
    uint8_t evilEnergyEliminated = 0;  // #12 邪恶能量符石消除颗数 (每粒全队减攻)
    uint8_t bloodThornEliminated = 0;  // #20 刺血符石消除颗数 (每粒扣除生命力)
    uint8_t magicOrbsCleared = 0;      // #17 魔力符石消除颗数 (每粒 +3 Combo)
    uint8_t scorchingOrbsCleared = 0;  // #28/#96 灼热地型内被消除的符石数
    uint8_t priorityOrbsRemaining = 0;
    uint8_t reserveOrbsBroken = 0;
    uint8_t blessedOrbsInitial = 0;    // 珠#06 符石加护初始数
    uint8_t blessedOrbsRemaining = 0;  // 结算后残留加护数 (须 >= 1)
    uint8_t musicOrbsInitial = 0;      // 珠#10 音乐符石初始数
    uint8_t musicOrbsRemaining = 0;    // 结算后残留音乐珠数 (须 >= 1, 切忌消光!)
    uint16_t petrifiedAdjacentHits = 0;
    uint16_t coagulatedAdjacentHits = 0; // #5 凝结符石四邻每波解层命中数

    // P&D 0 & Classic P&D dedicated simulation metrics
    uint8_t padJammerCleared = 0;
    uint8_t padJammerRemaining = 0;
    uint8_t padPoisonCleared = 0;
    uint8_t padMortalPoisonCleared = 0;
    uint8_t padBombCleared = 0;
    uint8_t padBombRemaining = 0;
    uint8_t padMinusCleared = 0;
    uint8_t padLockedCountInitial = 0;
    uint8_t padSuperBlindCountInitial = 0;
    bool padLShapeUnlocked = false;
    uint8_t padHeartColumnFuaCount = 0; // 严格心直排追打 (单列纯心不黏连)
    uint8_t padHeart3x3SfuaCount = 0;   // 心 3x3 超追打
    uint8_t padHeartLCount = 0;         // 经典 P&D: 严格5心 L 字盾 (回復L字消し)
    uint8_t padCrossCount = 0;          // 经典 P&D: 严格5珠十字 (十字消し攻撃: 减3回合超暗闇天降)
    uint8_t padNailCleared = 0;         // 经典 P&D: 消除钉珠数 (1%敌HP重力)
    uint8_t padComboDropCleared = 0;    // 经典 P&D: 消除枝豆数 (+1C)
    uint8_t padRouletteMatchCells = 0;  // 首批消珠中落在转盘格的格数

    uint16_t skyfallRiskPairs = 0;
    BoardState settledBoard;
};

SimulationResult simulateBoard(const BoardState& board, const RuleConfig& rules);

} // namespace autodora
