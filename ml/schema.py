"""
Shared Phase 4 multi-head CNN tensor schema matching Kotlin BoardModel.kt & HybridFusionPolicy.kt.

Single concatenated output tensor [N, 47] avoids TFLite multi-output tensor reordering issues
and supports dynamic batch sizes N (e.g. 30 for 6x5, 48 for 6x8).
"""

from __future__ import annotations

SCHEMA_VERSION = 1
INPUT_SIZE = 64

ELEMENT_NAMES = [
    "WATER",    # 0
    "FIRE",     # 1
    "WOOD",     # 2
    "LIGHT",    # 3
    "DARK",     # 4
    "HEART",    # 5
    "HIDDEN",   # 6
    "UNKNOWN",  # 7
    "EMPTY",    # 8
]

VARIANT_NAMES = [
    "NORMAL",     # 0
    "ENCHANTED",  # 1
    "RACE",       # 2
    "WEAKENED",   # 3
]

RACE_NAMES = [
    "NONE",     # 0
    "GOD",      # 1
    "DEMON",    # 2
    "HUMAN",    # 3
    "BEAST",    # 4
    "DRAGON",   # 5
    "ELF",      # 6
    "MACHINA",  # 7
]

# 17 hazard bits aligned with HybridFusionPolicy.HAZARD_BITS_MAP
HAZARD_NAMES = [
    "WEATHERED",          # 0
    "ELECTRIFIED",        # 1
    "FROZEN",             # 2
    "ICE_SEALED",         # 3
    "BLOOD_DRAIN_LOCKED", # 4
    "PETRIFIED",          # 5
    "BOMB",               # 6
    "QUESTION",           # 7
    "BLACK_WHITE",        # 8
    "PURGATORY_FIRE",     # 9
    "EVIL_ENERGY",        # 10
    "THORN",              # 11
    "COAGULATED",         # 12
    "FOAM",               # 13
    "LUMINOUS",           # 14
    "MAGIC_ORB",          # 15
    "BLOOD_THORN",        # 16
]

# 8 per-tile overlays aligned with HybridFusionPolicy.TILE_OVERLAY_BITS_MAP
TILE_OVERLAY_NAMES = [
    "PUZZLE",                  # 0
    "STORM",                   # 1
    "SHATTERED",               # 2
    "BURNING_TILE",            # 3
    "SCORCHING_TILE",          # 4
    "END_FORBIDDEN_BLOODBATH", # 5
    "BLACK_HOLE",              # 6
    "TRAFFIC_LIGHT_MARKER",    # 7
]

NUM_IS_RUNE = 1
NUM_ELEMENTS = len(ELEMENT_NAMES)          # 9
NUM_VARIANTS = len(VARIANT_NAMES)          # 4
NUM_RACES = len(RACE_NAMES)                # 8
NUM_HAZARDS = len(HAZARD_NAMES)            # 17
NUM_TILE_OVERLAYS = len(TILE_OVERLAY_NAMES)  # 8

SLICE_IS_RUNE = (0, 1)
SLICE_ELEMENT = (1, 10)
SLICE_VARIANT = (10, 14)
SLICE_RACE = (14, 22)
SLICE_HAZARDS = (22, 39)
SLICE_TILE_OVERLAY = (39, 47)

OUTPUT_DIM = 47

assert OUTPUT_DIM == (
    NUM_IS_RUNE + NUM_ELEMENTS + NUM_VARIANTS + NUM_RACES + NUM_HAZARDS + NUM_TILE_OVERLAYS
)

ELEMENT_TO_IDX = {name: idx for idx, name in enumerate(ELEMENT_NAMES)}
VARIANT_TO_IDX = {name: idx for idx, name in enumerate(VARIANT_NAMES)}
RACE_TO_IDX = {name: idx for idx, name in enumerate(RACE_NAMES)}
HAZARD_TO_IDX = {name: idx for idx, name in enumerate(HAZARD_NAMES)}
TILE_OVERLAY_TO_IDX = {name: idx for idx, name in enumerate(TILE_OVERLAY_NAMES)}

# ---------------------------------------------------------------------------
# Phase 4 V4 Full-Spectrum Pure-Real Extension (`OUTPUT_DIM_V4 = 68`)
# Keeps `[0..46]` 100% identical to V1-V3 for backwards compatibility and appends:
#   - `[47..60]` 14 extra runestone/terrain sigmoid states
#   - `[61..67]` 7 corner-mark softmax classes (`NONE` + 6 official marks)
# Plus 2nd dual-frame input `team_bar` (`72x384`) for `#87` Member Starting Buoy.
# ---------------------------------------------------------------------------
SCHEMA_VERSION_V4 = 4

EXTRA_STATE_NAMES_V4 = [
    "BLESSED_SHIELD",       # 0  (#6  加護符石)
    "MUSIC_ORB",            # 1  (#10 音樂符石)
    "STICKY_CORROSION",     # 2  (#5/#36 黏腐 / 軌跡腐蝕)
    "MIASMA",               # 3  (#37 瘴氣地形)
    "CHAR_ORB_TERRAIN",     # 4  (#38 角色符石地形)
    "LIGHT_PRISON",         # 5  (#24 連環光牢)
    "BARRIER_TERRAIN",      # 6  (#33 結界地形)
    "TIME_REDUCE_TERRAIN",  # 7  (#34 縮時地形)
    "MUD_SWAMP",            # 8  (#35 泥沼地形)
    "BOARD_STARTING_BUOY",  # 9  (#86 盤面起動浮標)
    "CORRODED",             # 10 (#43 腐化符石)
    "WITHERED_VINE",        # 11 (#45 枯藤符石)
    "SLEEP",                # 12 (#46 睡眠符石)
    "FLAME_TERRAIN",        # 13 (#39 灼炎/火焰地形)
]

CORNER_MARK_NAMES_V4 = [
    "NONE",          # 0
    "CHASE",         # 1 (追擊印記)
    "GAZE",          # 2 (凝視印記)
    "SCORCH_MARK",   # 3 (炎印)
    "WEATHER_OMEN",  # 4 (風化預兆)
    "VOID_MARK",     # 5 (虛之印記)
    "POWER_MARK",    # 6 (力的印記 / 氣印)
]

NUM_EXTRA_STATES_V4 = len(EXTRA_STATE_NAMES_V4)  # 14
NUM_CORNER_MARKS_V4 = len(CORNER_MARK_NAMES_V4)  # 7

SLICE_EXTRA_STATES_V4 = (47, 61)
SLICE_CORNER_MARKS_V4 = (61, 68)

OUTPUT_DIM_V4 = 68

assert OUTPUT_DIM_V4 == OUTPUT_DIM + NUM_EXTRA_STATES_V4 + NUM_CORNER_MARKS_V4

EXTRA_STATE_TO_IDX_V4 = {name: idx for idx, name in enumerate(EXTRA_STATE_NAMES_V4)}
CORNER_MARK_TO_IDX_V4 = {name: idx for idx, name in enumerate(CORNER_MARK_NAMES_V4)}

# Team Portrait Bar (`#87` Member Starting Buoy) dual-frame tensor specification:
# Crops `[leftPx .. rightPx]` x `[topPx - 1.50*ch .. topPx - 0.38*ch]` aligned 1:1 with col 0..5.
TEAM_BAR_H = 72
TEAM_BAR_W = 384
TEAM_BAR_TOP_CELL_RATIO = 1.50
TEAM_BAR_BOTTOM_CELL_RATIO = 0.38
TEAM_BAR_BUOY_NAMES = ["NONE", "COL_0", "COL_1", "COL_2", "COL_3", "COL_4", "COL_5"]
TEAM_BAR_ATTR_NAMES = ["WATER", "FIRE", "WOOD", "LIGHT", "DARK", "UNKNOWN"]
NUM_TEAM_BAR_BUOY = len(TEAM_BAR_BUOY_NAMES)  # 7
NUM_TEAM_BAR_ATTR = len(TEAM_BAR_ATTR_NAMES)  # 6

# ---------------------------------------------------------------------------
# Phase 4 V4 `#2 BadgeMicroV4` — Heterogeneous `96x96` Dual-Frame 1.20x Seam-Aware
# Local Full-State + `#87` Out-of-Board Portrait Buoy Microscope Specification
# ---------------------------------------------------------------------------
MICRO_V4_PATCH_SIZE = 96
MICRO_V4_CONTEXT_SCALE = 1.20  # +10% seam margin per side around cell or portrait slot

TRAFFIC_SUBMODE_NAMES_V4 = [
    "NONE",      # 0
    "START_GO",  # 1 (绿灯起点漩涡)
    "END_STOP",  # 2 (红灯终点漩涡)
    "BOTH",      # 3 (单格双态)
]
PORTRAIT_BUOY_SLOT_NAMES_V4 = [
    "NO_BUOY",     # 0 (普通棋盘格或无浮标队员头像)
    "BUOY_WATER",  # 1 (#87 水属起动浮标)
    "BUOY_FIRE",   # 2 (#87 火属起动浮标)
    "BUOY_WOOD",   # 3 (#87 木属起动浮标)
    "BUOY_LIGHT",  # 4 (#87 光属起动浮标)
    "BUOY_DARK",   # 5 (#87 暗属起动浮标)
    "BUOY_HEART",  # 6 (#87 心/通用起动浮标)
]
NUM_MICRO_V4_TRAFFIC = len(TRAFFIC_SUBMODE_NAMES_V4)              # 4
NUM_MICRO_V4_MONO_ELEMS = 6                                       # WATER..HEART
NUM_MICRO_V4_PORTRAIT_BUOY = len(PORTRAIT_BUOY_SLOT_NAMES_V4)     # 7

# Cross-cell topology classes whose authoritative decision stays with `#1 BoardMasterV4`
# global Transformer, while slots remain 1:1 aligned in `#2`'s 68-dim schema for future full retraining.
CROSS_CELL_TOPOLOGY_OVERLAYS = ("PUZZLE", "STORM")
CROSS_CELL_TOPOLOGY_EXTRAS = ("BARRIER_TERRAIN", "LIGHT_PRISON")


