#pragma once

#include <array>
#include <cstdint>
#include <string_view>

namespace autodora {

constexpr uint8_t kMinBoardDim = 3;
constexpr uint8_t kMaxBoardDim = 8;
constexpr uint8_t kMaxCells = kMaxBoardDim * kMaxBoardDim; // 64 cells -> fits in uint64_t bitmask
constexpr uint8_t kNumElements = 6;

enum class Element : uint8_t {
    Water = 0,
    Fire = 1,
    Wood = 2,
    Light = 3,
    Dark = 4,
    Heart = 5,
    Hidden = 6,
    Unknown = 7,
    Empty = 8,
    Jammer = 9,        // P&D 0: 邪魔珠
    Poison = 10,       // P&D 0: 毒珠
    MortalPoison = 11, // P&D 0: 猛毒珠
    Bomb = 12          // P&D 0: 爆弹珠 (未消爆炸)
};

constexpr bool isBasicElement(Element e) noexcept {
    return static_cast<uint8_t>(e) < kNumElements;
}

constexpr bool isPadSpecialOrb(Element e) noexcept {
    const uint8_t code = static_cast<uint8_t>(e);
    return code >= static_cast<uint8_t>(Element::Jammer) &&
           code <= static_cast<uint8_t>(Element::Bomb);
}

constexpr bool isMatchableElement(Element e) noexcept {
    return isBasicElement(e) || isPadSpecialOrb(e);
}

constexpr uint8_t elementBit(Element e) noexcept {
    return isBasicElement(e) ? static_cast<uint8_t>(1u << static_cast<uint8_t>(e)) : 0u;
}

constexpr char elementToChar(Element e) noexcept {
    switch (e) {
        case Element::Water: return 'W';
        case Element::Fire:  return 'F';
        case Element::Wood:  return 'G';
        case Element::Light: return 'L';
        case Element::Dark:  return 'D';
        case Element::Heart: return 'H';
        case Element::Hidden: return '?';
        case Element::Unknown: return 'U';
        case Element::Empty: return '.';
        case Element::Jammer: return 'J';
        case Element::Poison: return 'P';
        case Element::MortalPoison: return 'M';
        case Element::Bomb: return 'B';
    }
    return 'U';
}

constexpr Element charToElement(char ch) noexcept {
    switch (ch) {
        case 'W': case 'w': case 'b': return Element::Water;
        case 'F': case 'f': case 'r': case 'R': return Element::Fire;
        case 'G': case 'g': case 'E': case 'e': return Element::Wood;
        case 'L': case 'l': case 'y': case 'Y': return Element::Light;
        case 'D': case 'd': case 'p': return Element::Dark;
        case 'H': case 'h': case 'c': case 'C': return Element::Heart;
        case 'J': case 'j': return Element::Jammer;
        case 'P': return Element::Poison;
        case 'M': case 'm': return Element::MortalPoison;
        case 'B': return Element::Bomb;
        case '?': return Element::Hidden;
        case '.': case '_': return Element::Empty;
        default:  return Element::Unknown;
    }
}

enum class Variant : uint8_t {
    Normal = 0,
    Enchanted = 1, // 强化符石 (+)
    Race = 2,      // 种族符石 (ToS)
    Weakened = 3,  // 弱化符石
    Nail = 4,      // 经典 P&D: 钉珠 (釘ドロップ, 每消1颗扣敌1%最大HP)
    ComboDrop = 5  // 经典 P&D: 枝豆/连击珠 (コンボドロップ, 消除+1C)
};

// Official 7 Tower of Saviors Races (神魔之塔 7 大种族符石)
enum class RaceType : uint8_t {
    None = 0,
    God = 1,     // 神族
    Demon = 2,   // 魔族
    Human = 3,   // 人类
    Beast = 4,   // 兽类
    Dragon = 5,  // 龙类
    Elf = 6,     // 妖精
    Machina = 7  // 机械族
};

constexpr uint8_t raceBit(RaceType r) noexcept {
    const uint8_t code = static_cast<uint8_t>(r);
    return (code >= 1 && code <= 7) ? static_cast<uint8_t>(1u << (code - 1)) : 0u;
}

// Hazards attached to the orb itself (move when the orb is swapped)
namespace HazardBits {
constexpr uint32_t None          = 0;
constexpr uint32_t Weathered     = 1u << 0;  // 风化珠 (触碰断珠/扣血; 可选撞掉解除)
constexpr uint32_t Electrified   = 1u << 1;  // 电击珠 (禁碰 + 未消必败/高优首消)
constexpr uint32_t BurningOrb    = 1u << 2;  // 附着燃烧
constexpr uint32_t StickyOrb     = 1u << 3;  // 附着黏腐
constexpr uint32_t Frozen        = 1u << 4;  // 冻结 (未消下回合变冰封, 高优消除)
constexpr uint32_t IceSealed     = 1u << 5;  // 冰封 (可移动! 不可消除/转化/引爆, 3回合后自然溶解)
constexpr uint32_t Locked        = 1u << 6;  // 锁定/凝结 (不可移动)
constexpr uint32_t Petrified     = 1u << 7;  // 石化 (不可移动 + 不可直消, 消四邻解层)
constexpr uint32_t BloodDrain    = 1u << 8;  // 化血 (未消帮敌回血, 高优首消)
constexpr uint32_t Bomb          = 1u << 9;  // 爆破炸弹 (神魔: 触碰扣指定血量, 不强制停手/默认非必消)
constexpr uint32_t BlackWhite    = 1u << 10; // 黑白珠
constexpr uint32_t Question      = 1u << 11; // 问号珠
constexpr uint32_t Priority      = 1u << 12; // 单格优先必消 (继承旧版 OrbSetting)
constexpr uint32_t Reserve       = 1u << 13; // 单格保留不消 (继承旧版 OrbSetting)
constexpr uint32_t Foam          = 1u << 14; // 泡沫符石 (不可直消/移动, 消四邻破裂)
constexpr uint32_t PurgatoryFire = 1u << 15; // 炼狱之火 (触碰即死, 绝对禁入硬障碍)
constexpr uint32_t LightPrison   = 1u << 16; // 光牢符石 (未消封技/反伤, 高优消除)
constexpr uint32_t Corroded      = 1u << 17; // 腐蚀符石 (触碰即停手并扣血, 默认硬避碰)
constexpr uint32_t LockedHurt    = 1u << 18; // 受伤锁定 (可移动, 未首消反伤)
constexpr uint32_t LockedAtkDown = 1u << 19; // 减攻锁定 (可移动, 未消减攻)
constexpr uint32_t WitheredVine  = 1u << 20; // 枯萎藤蔓 (经过额外扣转珠秒数)
constexpr uint32_t Sleep         = 1u << 21; // 沉睡符石 (未经路径触碰唤醒前不可消除)
constexpr uint32_t Luminous      = 1u << 22; // 流光符石 (#11 時光牌「時晷」, 优先消除/流光盾)
constexpr uint32_t Coagulated    = 1u << 23; // 凝结符石 (#5 不可移动/直消, 四邻每波解1层, 愈多敌减伤愈多)
constexpr uint32_t EvilEnergy    = 1u << 24; // 邪恶能量符石 (#12 不可还原/强化, 每消1粒全队减攻)
constexpr uint32_t MagicOrb      = 1u << 25; // 魔力符石 (#17 每消1粒+3 Combo、2倍攻/回满血)
constexpr uint32_t BloodThorn    = 1u << 26; // 刺血符石 (#20 每消除扣除召唤师生命力)
constexpr uint32_t Thorn         = 1u << 27; // 荆棘符石/钢线符石 (可移动可消除, 不能转化, 移动时每触碰1次依敌攻扣血 -> 默认0触碰严避)
constexpr uint32_t PadLocked     = 1u << 28; // P&D 0: 锁定珠 (可移动可消除, L字可解锁)
constexpr uint32_t PadBlind      = 1u << 29; // P&D 0: 普通暗闇珠 (可移动可消除, 划过即显色)
constexpr uint32_t PadMinus      = 1u << 30; // P&D 0: 减珠 '-' (可移动可消除, 降低伤害)
constexpr uint32_t PadSuperBlind = 1u << 31; // P&D 0: 超暗闇珠 (带墨镜与红倒数, 划过不显色, 自由穿行不视作荆棘)
} // namespace HazardBits

// Fixed terrain / shield markers attached to grid coordinate (r, c) (do NOT move with orbs)
namespace TileFlagBits {
constexpr uint32_t None                 = 0;
constexpr uint32_t Puzzle1              = 1u << 0;  // 拼图盾区域 1
constexpr uint32_t Puzzle2              = 1u << 1;  // 拼图盾区域 2 (双拼图支持)
constexpr uint32_t StartAllowed         = 1u << 2;  // 红绿灯: 允许起手格 (绿灯)
constexpr uint32_t EndRequired          = 1u << 3;  // 红绿灯: 要求停手格 (红灯)
constexpr uint32_t Checkpoint           = 1u << 4;  // 途经地形格
constexpr uint32_t Storm                = 1u << 5;  // 暴风区域 (禁碰 + 不可消除)
constexpr uint32_t Shattered            = 1u << 6;  // 碎裂格 (允许经过, 但该格不可消除!)
constexpr uint32_t BurningTile          = 1u << 7;  // 燃烧地形 (#25: 经过触碰扣血)
constexpr uint32_t StickyTile           = 1u << 8;  // 黏腐地形 (#26/#41: 触碰即停手)
constexpr uint32_t BlackHole            = 1u << 9;  // 黑洞 (#32: 可经过, 禁止在此格结束转珠!)
constexpr uint32_t NoPass               = 1u << 10; // 绝对禁行
constexpr uint32_t VoidTile             = 1u << 11; // 缩盘/无效格
constexpr uint32_t BarrierFirstWaveOnly = 1u << 12; // 结界地型 (#44: 格内仅首批消除有效, 天降不消)
constexpr uint32_t SealedStone          = 1u << 13; // 封界石阵 (格内符石不可被消除, 允许移出)
constexpr uint32_t Metamorphosis        = 1u << 14; // 幻变空间 (经过地形变化区)
constexpr uint32_t TrailCorrosion       = 1u << 15; // 轨迹腐蚀区 (走过不可回头)
constexpr uint32_t Miasma               = 1u << 16; // 瘴气/毒雾地形 (#27: 经过累积瘴气%)
constexpr uint32_t CharOrbPass          = 1u << 17; // 角色符石通行地型 (#78: 仅角色符石可通过且格内不可消除)
constexpr uint32_t CharOrbEnd           = 1u << 18; // 角色符石停放地型 (#54: 结束时角色符石须停放于此)
constexpr uint32_t ScorchingTile        = 1u << 19; // 灼热地型 (#28/#96: 可安全经过, 格内消除符石扣血)
constexpr uint32_t EndForbidden         = 1u << 20; // 血浴地型 (#31: 可经过, 禁止在此格结束转珠)
constexpr uint32_t PadTape              = 1u << 21; // P&D 0: 操作不可胶带 (不可起手/移入/拉出, 格内珠仍可消除)
constexpr uint32_t PadCloud             = 1u << 22; // P&D 0: 云遮挡地形 (可移动可消除)
constexpr uint32_t PadRoulette          = 1u << 23; // P&D 0: 转盘格 (固定坐标按周期换色)
constexpr uint32_t BlessedShield        = 1u << 24; // 珠#06 符石加护 (不可转/爆, 结算后盘面至少保留1粒)
constexpr uint32_t TimeReduce           = 1u << 25; // #53 缩时地形 (固定坐标, 经过扣除转珠时间)
constexpr uint32_t MudSwamp             = 1u << 26; // #80 泥沼地形 (固定坐标, 触碰全队泥沼禁攻+缩时, 默认0碰严避)
constexpr uint32_t MusicOrb             = 1u << 27; // 珠#10 音乐符石 (不可转化, 结算后盘面至少保留1粒)
} // namespace TileFlagBits

// Compact orb-attached extra flags (fits in Cell padding byte — zero sizeof(Cell) overhead!)
namespace CellExtraBits {
constexpr uint8_t None          = 0;
constexpr uint8_t BlessedShield = 1u << 0; // 珠#06 符石加护 (随珠移动/重力掉落)
constexpr uint8_t MusicOrb      = 1u << 1; // 珠#10 音乐符石 (随珠移动/重力掉落)
} // namespace CellExtraBits

enum class Direction : uint8_t {
    Up = 0,
    Down = 1,
    Left = 2,
    Right = 3,
    UpLeft = 4,
    UpRight = 5,
    DownLeft = 6,
    DownRight = 7,
    None = 255
};

constexpr std::array<int8_t, 8> kDirDr = {-1, 1, 0, 0, -1, -1, 1, 1};
constexpr std::array<int8_t, 8> kDirDc = {0, 0, -1, 1, -1, 1, -1, 1};

constexpr bool isDiagonal(Direction d) noexcept {
    return static_cast<uint8_t>(d) >= 4 && static_cast<uint8_t>(d) < 8;
}

constexpr Direction oppositeDirection(Direction d) noexcept {
    switch (d) {
        case Direction::Up:        return Direction::Down;
        case Direction::Down:      return Direction::Up;
        case Direction::Left:      return Direction::Right;
        case Direction::Right:     return Direction::Left;
        case Direction::UpLeft:    return Direction::DownRight;
        case Direction::DownRight: return Direction::UpLeft;
        case Direction::UpRight:   return Direction::DownLeft;
        case Direction::DownLeft:  return Direction::UpRight;
        default:                   return Direction::None;
    }
}

struct CellCoord {
    uint8_t row = 0;
    uint8_t col = 0;

    constexpr bool operator==(const CellCoord& other) const noexcept {
        return row == other.row && col == other.col;
    }
};

constexpr uint8_t cellIndex(uint8_t row, uint8_t col, uint8_t cols) noexcept {
    return static_cast<uint8_t>(row * cols + col);
}

constexpr uint64_t bitOf(uint8_t idx) noexcept {
    return uint64_t{1} << idx;
}

} // namespace autodora
