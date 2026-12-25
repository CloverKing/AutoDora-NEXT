"""
Unified V3 annotation schemas, 42-class enemy icon taxonomy, regex chip previewer,
per-cell / per-head partial-label loss masks (`UNCERTAIN` / `ignore_cell`),
and real-time logical lint validators for `ml.tools.v3_annotator`.
"""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from typing import Any

from ml.schema import (
    CORNER_MARK_NAMES_V4,
    CORNER_MARK_TO_IDX_V4,
    ELEMENT_NAMES,
    ELEMENT_TO_IDX,
    EXTRA_STATE_NAMES_V4,
    EXTRA_STATE_TO_IDX_V4,
    HAZARD_NAMES,
    HAZARD_TO_IDX,
    NUM_CORNER_MARKS_V4,
    NUM_ELEMENTS,
    NUM_EXTRA_STATES_V4,
    NUM_HAZARDS,
    NUM_IS_RUNE,
    NUM_RACES,
    NUM_TILE_OVERLAYS,
    NUM_VARIANTS,
    OUTPUT_DIM,
    OUTPUT_DIM_V4,
    RACE_NAMES,
    RACE_TO_IDX,
    SLICE_CORNER_MARKS_V4,
    SLICE_ELEMENT,
    SLICE_EXTRA_STATES_V4,
    SLICE_HAZARDS,
    SLICE_IS_RUNE,
    SLICE_RACE,
    SLICE_TILE_OVERLAY,
    SLICE_VARIANT,
    TILE_OVERLAY_NAMES,
    TILE_OVERLAY_TO_IDX,
    VARIANT_NAMES,
    VARIANT_TO_IDX,
)
from ml.pad0_schema import (
    PAD0_ELEMENT_NAMES,
    PAD0_ELEMENT_TO_IDX,
    PAD0_FLAG_NAMES,
    PAD0_FLAG_TO_IDX,
    PAD0_OUTPUT_DIM,
    PAD0_SLICE_ELEMENT,
    PAD0_SLICE_FLAGS,
)
from ml.pad_classic_schema import (
    PAD_CLASSIC_ELEMENT_NAMES,
    PAD_CLASSIC_ELEMENT_TO_IDX,
    PAD_CLASSIC_FLAG_NAMES,
    PAD_CLASSIC_FLAG_TO_IDX,
    PAD_CLASSIC_OUTPUT_DIM,
    PAD_CLASSIC_SLICE_ELEMENT,
    PAD_CLASSIC_SLICE_FLAGS,
)

REPO_ROOT = Path(__file__).resolve().parents[3]

ELEMENT_LABELS_ZH = {
    "WATER": "水",
    "FIRE": "火",
    "WOOD": "木",
    "LIGHT": "光",
    "DARK": "暗",
    "HEART": "心",
    "HIDDEN": "全遮问号(?)",
    "EMPTY": "空洞/封界缺格",
    "UNKNOWN": "⊘底色免算",
}

# UI decouples Variant (`NORMAL / ENCHANTED / WEAKENED / UNCERTAIN`) from Race & Blessed Shield so
# "Enchanted + God + Blessed Shield" can all coexist cleanly without duplication!
UI_VARIANT_OPTIONS = [
    {"id": "NORMAL", "zh": "普通"},
    {"id": "ENCHANTED", "zh": "强化(+)"},
    {"id": "WEAKENED", "zh": "弱化(-)"},
    {"id": "UNCERTAIN", "zh": "⊘变体免算"},
]

RACE_LABELS_ZH = {
    "NONE": "无种族",
    "GOD": "神族",
    "DEMON": "魔族",
    "HUMAN": "人类",
    "BEAST": "兽族",
    "DRAGON": "龙族",
    "ELF": "妖精",
    "MACHINA": "机械",
    "UNCERTAIN": "⊘种族免算",
}

V4_TERRAIN_EXTRA_IDS = (
    "STICKY_CORROSION",
    "MIASMA",
    "CHAR_ORB_TERRAIN",
    "LIGHT_PRISON",
    "BARRIER_TERRAIN",
    "TIME_REDUCE_TERRAIN",
    "MUD_SWAMP",
    "BOARD_STARTING_BUOY",
    "FLAME_TERRAIN",
)
V4_ORB_PRIMARY_EXTRA_IDS = ("BLESSED_SHIELD", "MUSIC_ORB")
V4_ORB_RARE_EXTRA_IDS = ("CORRODED", "WITHERED_VINE", "SLEEP")

EXTRA_UI_HAZARD_IDS = [*EXTRA_STATE_NAMES_V4, "UNMATCHABLE", "HIGANBANA_TERRAIN"]
ALL_UI_HAZARD_NAMES = list(dict.fromkeys([*HAZARD_NAMES, *EXTRA_UI_HAZARD_IDS]))
VALID_UI_HAZARDS = set(ALL_UI_HAZARD_NAMES)

HAZARD_LABELS_ZH = {
    "BLESSED_SHIELD": "加护白盾",
    "UNMATCHABLE": "禁咒/禁消(⊘)",
    "HIGANBANA_TERRAIN": "彼岸葬花(+2C)",
    "ELECTRIFIED": "电击",
    "WEATHERED": "风化",
    "FROZEN": "冻结/冰封珠",
    "ICE_SEALED": "冰封(3/2/1回)",
    "PETRIFIED": "石化",
    "COAGULATED": "凝结",
    "BLOOD_DRAIN_LOCKED": "化血/锁定",
    "BOMB": "爆破炸弹",
    "MUSIC_ORB": "音乐音符",
    "LUMINOUS": "流光",
    "EVIL_ENERGY": "邪恶能量",
    "FOAM": "泡沫",
    "MAGIC_ORB": "魔力(+3C)",
    "BLOOD_THORN": "刺血",
    "THORN": "荆棘/钢线",
    "PURGATORY_FIRE": "炼狱之火",
    "BLACK_WHITE": "幽闭黑白",
    "QUESTION": "半透问号(?)",
    "STICKY_CORROSION": "黏腐/轨腐",
    "MIASMA": "瘴气地形",
    "CHAR_ORB_TERRAIN": "角色地形",
    "LIGHT_PRISON": "连环光牢",
    "BARRIER_TERRAIN": "结界地形",
    "TIME_REDUCE_TERRAIN": "缩时地形",
    "MUD_SWAMP": "泥沼地形",
    "BOARD_STARTING_BUOY": "盘面浮标",
    "CORRODED": "腐化(预留)",
    "WITHERED_VINE": "枯藤(预留)",
    "SLEEP": "睡眠(预留)",
    "FLAME_TERRAIN": "火焰终点(#29)",
}

PAD_ELEMENT_LABELS_ZH = {
    "WATER": "水", "FIRE": "火", "WOOD": "木", "LIGHT": "光", "DARK": "暗", "HEART": "回复(心)",
    "JAMMER": "邪魔", "POISON": "毒", "MORTAL_POISON": "猛毒", "BOMB": "爆弹",
    "HIDDEN": "暗闇黑球", "UNKNOWN": "⊘底色免算",
}

PAD_FLAG_LABELS_ZH = {
    "ENHANCED": "强化(+)", "MINUS": "弱化(-)", "LOCKED": "锁定(🔒)", "BLIND": "普通暗闇",
    "SUPER_BLIND": "超暗闇(墨镜)", "THORN": "荆棘", "CLOUD": "云遮挡(☁)", "TAPE": "胶带封条",
    "ROULETTE": "转盘轮盘", "NAIL": "钉珠(Nail)", "COMBO_DROP": "枝豆(+C)", "UNMATCHABLE": "禁消红×",
}

OVERLAY_LABELS_ZH = {
    "PUZZLE": "拼图框",
    "STORM": "暴风(禁入)",
    "SHATTERED": "碎裂(禁消)",
    "BURNING_TILE": "燃烧(碰伤)",
    "SCORCHING_TILE": "灼热(消伤)",
    "END_FORBIDDEN_BLOODBATH": "血浴(禁停)",
    "BLACK_HOLE": "黑洞(禁停)",
    "TRAFFIC_LIGHT_MARKER": "起结漩涡",
}

TOS_UNIFIED_TERRAIN_CARDS: list[dict[str, Any]] = [
    # 1 Unified Jigsaw Puzzle Card (single puzzle = paint 1 region; dual puzzle = paint both regions directly on board!)
    {"id": "PUZZLE", "zh": "拼图框", "key": "P", "kind": "OVERLAY"},
    # 5 Direct Start / Stop / Buoy Cards (zero `<select>` dropdowns!)
    {"id": "TRAFFIC_START_GO", "zh": "绿起漩涡(GO)", "key": "", "kind": "TRAFFIC_SUB", "submode": "START_GO"},
    {"id": "TRAFFIC_END_STOP", "zh": "红终漩涡(终)", "key": "", "kind": "TRAFFIC_SUB", "submode": "END_STOP"},
    {"id": "TRAFFIC_BOTH", "zh": "起终同格", "key": "", "kind": "TRAFFIC_SUB", "submode": "BOTH"},
    {"id": "FLAME_TERRAIN", "zh": "火焰终点(#29)", "key": "", "kind": "V4_TERRAIN"},
    {"id": "BOARD_STARTING_BUOY", "zh": "盘面浮标(#87)", "key": "", "kind": "V4_TERRAIN"},
    # 13 Direct Board Terrains & Lasers
    {"id": "BURNING_TILE", "zh": "燃烧(碰伤)", "key": "", "kind": "OVERLAY"},
    {"id": "SCORCHING_TILE", "zh": "灼热(消伤)", "key": "", "kind": "OVERLAY"},
    {"id": "STICKY_CORROSION", "zh": "黏腐/轨腐", "key": "", "kind": "V4_TERRAIN"},
    {"id": "LIGHT_PRISON", "zh": "连环光牢", "key": "", "kind": "V4_TERRAIN"},
    {"id": "BARRIER_TERRAIN", "zh": "结界地形", "key": "", "kind": "V4_TERRAIN"},
    {"id": "CHAR_ORB_TERRAIN", "zh": "角色地形", "key": "", "kind": "V4_TERRAIN"},
    {"id": "STORM", "zh": "暴风(禁入)", "key": "", "kind": "OVERLAY"},
    {"id": "SHATTERED", "zh": "碎裂(禁消)", "key": "", "kind": "OVERLAY"},
    {"id": "BLACK_HOLE", "zh": "黑洞(禁停)", "key": "", "kind": "OVERLAY"},
    {"id": "END_FORBIDDEN_BLOODBATH", "zh": "血浴(禁停)", "key": "", "kind": "OVERLAY"},
    {"id": "MIASMA", "zh": "瘴气地形", "key": "", "kind": "V4_TERRAIN"},
    {"id": "TIME_REDUCE_TERRAIN", "zh": "缩时地形", "key": "", "kind": "V4_TERRAIN"},
    {"id": "MUD_SWAMP", "zh": "泥沼地形", "key": "", "kind": "V4_TERRAIN"},
    {"id": "HIGANBANA_TERRAIN", "zh": "彼岸葬花(+2C)", "key": "", "kind": "V4_TERRAIN"},
]

PUZZLE_SUBMODES = ["NONE", "NORMAL", "STRICT", "DUAL_1", "DUAL_2"]
TRAFFIC_SUBMODES = ["NONE", "START_GO", "END_STOP", "BOTH"]
CORNER_MARK_NAMES = ["NONE", "CHASE", "GAZE", "SCORCH_MARK", "WEATHER_OMEN", "VOID_MARK", "POWER_MARK", "UNCERTAIN"]
CORNER_MARK_LABELS_ZH = {
    "NONE": "无印记",
    "CHASE": "淡化印(#14剑)",
    "GAZE": "净化印(#15月)",
    "SCORCH_MARK": "消炎印(#18叶)",
    "WEATHER_OMEN": "除雷印(#19雷)",
    "VOID_MARK": "虚之印(#16花)",
    "POWER_MARK": "力的印(敌#19)",
    "UNCERTAIN": "⊘印记免算",
}
TEAM_SLOT_ATTR_NAMES = ["UNKNOWN", "WATER", "FIRE", "WOOD", "LIGHT", "DARK", "EMPTY"]

# Expanded 42-class V3 Enemy Icon taxonomy
ENEMY_ICON_V3_CATALOG: list[dict[str, Any]] = [
    {"id": "ICON_PUZZLE", "zh": "拼图盾", "py": "ptd pingtu", "elem": True, "digit": False},
    {"id": "ICON_EXACT_COMBO", "zh": "固定连击盾 (=N COM)", "py": "gdlj exact combo", "elem": False, "digit": True},
    {"id": "ICON_MIN_COMBO", "zh": "最低连击盾 (≥N COM)", "py": "zdlj min combo", "elem": False, "digit": True},
    {"id": "ICON_MAX_COMBO", "zh": "连击上限盾 (≤N COM)", "py": "ljsx max combo", "elem": False, "digit": True},
    {"id": "ICON_EQUAL_COMBO", "zh": "同属/多属连击相等盾", "py": "ljxd equal combo", "elem": True, "digit": False},
    {"id": "ICON_NO_CASCADE", "zh": "禁天降 / 首批消除盾", "py": "jtj spxc nocascade", "elem": False, "digit": False},
    {"id": "ICON_ANTI_FIRST_WAVE", "zh": "反首消属性盾", "py": "fsx antifirst", "elem": True, "digit": False},
    {"id": "ICON_FORBID_ALL", "zh": "绝对禁消属性盾", "py": "jx forbid", "elem": True, "digit": False},
    {"id": "ICON_FIVE_ELEMENTS", "zh": "五属/六色同消盾", "py": "wsd ls fiveelem", "elem": False, "digit": False},
    {"id": "ICON_THREE_ELEMENTS", "zh": "二/三/四属盾", "py": "ssd esd threeelem", "elem": True, "digit": True},
    {"id": "ICON_ENCHANTED_BREAKTHROUGH", "zh": "强化突破盾 (+)", "py": "qhtp enchanted", "elem": True, "digit": False},
    {"id": "ICON_CROSS_SHIELD", "zh": "十字限盾", "py": "szd cross", "elem": True, "digit": True},
    {"id": "ICON_FORBID_CROSS", "zh": "十之诅咒 (禁消十字)", "py": "szzz jsz forbidcross", "elem": True, "digit": False},
    {"id": "ICON_L_SHAPE", "zh": "L字限盾", "py": "lzx lshape", "elem": True, "digit": False},
    {"id": "ICON_T_SHAPE", "zh": "T字限盾", "py": "tzx tshape", "elem": True, "digit": False},
    {"id": "ICON_SQUARE_2X2", "zh": "田字 2×2 盾", "py": "tz square 2x2", "elem": True, "digit": False},
    {"id": "ICON_SQUARE_3X3", "zh": "正方 3×3 盾 (9珠)", "py": "zf square 3x3", "elem": True, "digit": False},
    {"id": "ICON_DIGITAL_COUNT", "zh": "首消数字/累积珠数盾 (NUM)", "py": "sxsz num digital", "elem": True, "digit": True},
    {"id": "ICON_MAX_ELEM_ORBS", "zh": "单属消珠上限盾 (≤N粒)", "py": "dsxz maxorbs", "elem": True, "digit": True},
    {"id": "ICON_FULL_BOARD_CLEAR", "zh": "全版消除盾 (30珠全清)", "py": "qbxc fullboard", "elem": False, "digit": False},
    {"id": "ICON_CLEAR_ALL_ELEMENT", "zh": "首消全某属盾 (ALL单属)", "py": "sxq qx clearall", "elem": True, "digit": False},
    {"id": "ICON_ORB_PROTECTION", "zh": "符石加护 (结算留底≥1)", "py": "fsjh ld protection", "elem": True, "digit": False},
    {"id": "ICON_RACE_SHIELD", "zh": "种族符石盾", "py": "zzd race", "elem": False, "digit": False},
    {"id": "ICON_UNMATCHABLE", "zh": "符石禁咒/无法消除", "py": "fsjz unmatchable", "elem": True, "digit": False},
    {"id": "ICON_STEP_LIMIT", "zh": "步数限制盾 (≤N / =N步)", "py": "bsxz step", "elem": False, "digit": True},
    {"id": "ICON_TRAFFIC_LIGHT", "zh": "起结有序 (红绿灯盾)", "py": "qjyx hld traffic", "elem": False, "digit": False},
    {"id": "ICON_CHAR_ORB_TERRAIN", "zh": "角色珠/通行地形盾", "py": "jsz dx terrain", "elem": False, "digit": False},
    {"id": "ICON_STARTING_BUOY", "zh": "起动浮标盾", "py": "qdfb buoy", "elem": True, "digit": False},
    {"id": "ICON_BURNING_TRAIL", "zh": "轨迹燃烧", "py": "gjrs burningtrail", "elem": False, "digit": False},
    {"id": "ICON_CORROSION_TRAIL", "zh": "轨迹腐蚀", "py": "gjfs corrosion", "elem": False, "digit": False},
    {"id": "ICON_MONOCHROME_DISGUISE", "zh": "幽闭黑白 / 移形换影", "py": "ybhb yxhy monochrome", "elem": False, "digit": False},
    {"id": "ICON_COLUMN_CLEAR", "zh": "直排/横排消除盾", "py": "zpxc hpxc column", "elem": True, "digit": True},
    {"id": "ICON_LUMINOUS", "zh": "流光符石盾", "py": "lg luminous", "elem": False, "digit": False},
    {"id": "ICON_WEAKENED_FORBID", "zh": "弱化/化血锁定追击", "py": "rh hx weakened", "elem": False, "digit": False},
    {"id": "ICON_ORB_GROUP_SIZE", "zh": "连珠粒数盾 (仅限N消)", "py": "lzls groupsize", "elem": True, "digit": True},
    {"id": "ICON_WAVE1_KIND", "zh": "首消种类相等/不同盾", "py": "sxzl wave1kind", "elem": False, "digit": True},
    {"id": "ICON_ELEM_BURST", "zh": "累积符石盾 (星芒N粒)", "py": "ljfs xingmang ysbj burst duoxiao", "elem": True, "digit": True},
    {"id": "ICON_ODD_EVEN_COMBO", "zh": "奇数/偶数连击盾", "py": "js os oddeven", "elem": False, "digit": False},
    {"id": "ICON_ELECTRIFIED_HINT", "zh": "电击先兆图标", "py": "dj elec", "elem": False, "digit": False},
    {"id": "ICON_FROZEN_PETRIFIED_HINT", "zh": "冻结/冰封/石化先兆", "py": "dj bf sh frozen", "elem": False, "digit": False},
    {"id": "ICON_WEATHERED_BOMB_HINT", "zh": "风化/炸弹/荆棘先兆", "py": "fh zd jj weather", "elem": False, "digit": False},
    {"id": "ICON_TERRAIN_HAZARD_HINT", "zh": "燃烧/血浴/黑洞/暴风先兆", "py": "rs xy hd terrainhint", "elem": False, "digit": False},
]

ENEMY_ICON_V3_CLASSES = [item["id"] for item in ENEMY_ICON_V3_CATALOG]
assert len(ENEMY_ICON_V3_CLASSES) == 42

# Expanded 43-class V4 Enemy Icon taxonomy (adds `#16 虛之印記` `ICON_VOID_MARK`)
ENEMY_ICON_V4_CATALOG: list[dict[str, Any]] = [
    *ENEMY_ICON_V3_CATALOG,
    {"id": "ICON_VOID_MARK", "zh": "虚之印记 (叠满10层即死·避消)", "py": "xzyj voidmark yinji", "elem": True, "digit": True},
]
ENEMY_ICON_V4_CLASSES = [item["id"] for item in ENEMY_ICON_V4_CATALOG]
assert len(ENEMY_ICON_V4_CLASSES) == 43

ENEMY_ICON_UI_CATEGORIES: list[dict[str, str]] = [
    {"id": "HOT", "zh": "★高频常用"},
    {"id": "ALL", "zh": "全部(128)"},
    {"id": "COMBO_ELEM", "zh": "连击·粒数·多属"},
    {"id": "SHAPE_PUZZLE", "zh": "拼图·形状"},
    {"id": "PROT_RACE_FORBID", "zh": "强化·加护·7族·禁消"},
    {"id": "TERRAIN_STEP", "zh": "地形·起结·步数·浮标"},
    {"id": "ORB_MARK", "zh": "特殊珠·视觉·6印记"},
    {"id": "NON_BOARD", "zh": "非转珠敌技(负样本)"},
]

FREEZE_SUBTYPES = ["NONE", "FROZEN", "ICE_SEALED_3", "ICE_SEALED_2", "ICE_SEALED_1"]
HAZARD_SUBTYPES_STRIP = [
    "NONE",
    "FROZEN",
    "ICE_SEALED_3",
    "ICE_SEALED_2",
    "ICE_SEALED_1",
    "PETRIFY_1",
    "PETRIFY_2",
    "PETRIFY_3",
    "COAG_1",
    "COAG_2",
    "COAG_3",
]

# Backward-compatible read-only aliases for the 20 UI items removed/merged during the 141-item audit
DEPRECATED_UI_ID_ALIASES: dict[str, str] = {
    "UI_PUZZLE_STRICT": "ICON_PUZZLE",
    "UI_RACE_PUZZLE": "ICON_PUZZLE",
    "ICON_COLUMN_CLEAR": "ENC_088_WAVE2_COMBO",
    "UI_EXACT_COMBO_STAR": "ICON_EXACT_COMBO",
    "UI_SIX_ELEMENTS": "ICON_FIVE_ELEMENTS",
    "UI_ENCHANTED_ORB_SHIELD": "ICON_WEATHERED_BOMB_HINT",
    "UI_ORB_PROT_SILVER": "ICON_ORB_PROTECTION",
    "UI_BURNING_TRAIL_LAVA": "ICON_FROZEN_PETRIFIED_HINT",
}


def _ic(
    ui_id: str,
    class_id: str,
    cat: str,
    zh: str,
    py: str,
    *,
    enc: str = "",
    hot: bool = False,
    elem: bool = False,
    digit: bool = False,
    race: bool = False,
    has_board_preview: bool | None = None,
    subtype_kind: str = "",
    preset_elem: list[int] | None = None,
    preset_race: str = "NONE",
    preset_strict: bool = False,
    preset_ench: bool = False,
    preset_op: str = "NONE",
    preset_unit: str = "NONE",
    preset_val: int | None = None,
    is_non_board_neg: bool = False,
) -> dict[str, Any]:
    eff_preview = (not is_non_board_neg) if has_board_preview is None else bool(has_board_preview)
    return {
        "ui_id": ui_id,
        "id": ui_id,
        "class_id": class_id,
        "cat": cat,
        "zh": zh,
        "enc": enc,
        "py": py,
        "hot": hot,
        "elem": elem,
        "digit": digit,
        "race": race,
        "has_board_preview": eff_preview,
        "subtype_kind": subtype_kind,
        "preset_elem": preset_elem or [0, 0, 0, 0, 0, 0],
        "preset_race": preset_race,
        "preset_strict": preset_strict,
        "preset_ench": preset_ench,
        "preset_op": preset_op,
        "preset_unit": preset_unit,
        "preset_val": preset_val,
        "is_non_board_neg": is_non_board_neg,
    }


# Audited 128-Item Official ToS Enemy Skill Visual Catalog (102 board-relevant + 26 non-board hard negatives;
# 100% lossless APK ICONxxx primary sources + 99 board-preview items; 100% compatible with 43-class V4 ONNX!)
ENEMY_ICON_UI_CATALOG: list[dict[str, Any]] = [
    # --- Category 1: SHAPE_PUZZLE (拼图 · 形状 · 4 项) ---
    _ic("ICON_PUZZLE", "ICON_PUZZLE", "SHAPE_PUZZLE", "指定形状拼图盾", "ptd pingtu xingzhuang ygpt zzpt race strict 01 444", enc="#01", hot=True, elem=True, race=True),
    _ic("ICON_CROSS_SHIELD", "ICON_CROSS_SHIELD", "SHAPE_PUZZLE", "十字限盾(限5珠)", "szd shizi cross 14 868", enc="#14", hot=True, elem=True, digit=True, preset_strict=True),
    _ic("ICON_T_SHAPE", "ICON_T_SHAPE", "SHAPE_PUZZLE", "T字限盾(限5珠)", "tzx tzi tshape 15 1307", enc="#15", hot=True, elem=True, digit=True, preset_strict=True),
    _ic("ICON_L_SHAPE", "ICON_L_SHAPE", "SHAPE_PUZZLE", "L字限盾(限5珠)", "lzx lzi lshape 16 1301", enc="#16", hot=True, elem=True, digit=True, preset_strict=True),

    # --- Category 2: COMBO_ELEM (连击 · 粒数 · 多属 · 30 项) ---
    _ic("ICON_MIN_COMBO", "ICON_MIN_COMBO", "COMBO_ELEM", "最低连击盾(总计≥N COM)", "zdlj combo min 103", hot=True, digit=True, preset_op=">=", preset_unit="COM"),
    _ic("UI_MIN_FIRST_COMBO", "ICON_MIN_COMBO", "COMBO_ELEM", "首消最低连击盾(银环五芒星 ≥N)", "sxzdlj first min combo wumangxing 737 739", enc="首≥N", hot=True, digit=True, preset_op=">=", preset_unit="COM", preset_strict=True),
    _ic("ICON_EXACT_COMBO", "ICON_EXACT_COMBO", "COMBO_ELEM", "固定连击盾(银环星芒=N)", "gdlj gdsxlj exact combo star xingmang 08 069 1084", enc="#08", hot=True, digit=True, preset_op="=", preset_unit="COM"),
    _ic("ICON_MAX_COMBO", "ICON_MAX_COMBO", "COMBO_ELEM", "连击上限盾(总计≤N COM)", "ljsx max combo 147", hot=True, digit=True, preset_op="<=", preset_unit="COM"),
    _ic("ENC_021_COMBO_SEAL", "ICON_EXACT_COMBO", "COMBO_ELEM", "指定连击法印(环绕银章)", "zdljfy fayin seal 21 1472", enc="#21", digit=True, preset_op="=", preset_unit="COM"),
    _ic("ENC_018_FIRST_ELEM_COMBO", "ICON_MIN_COMBO", "COMBO_ELEM", "首消属性组数盾(不含心)", "sxsz shuxingzushu 18 715", enc="#18", digit=True, preset_op=">=", preset_unit="COM"),
    _ic("ICON_EQUAL_COMBO", "ICON_EQUAL_COMBO", "COMBO_ELEM", "连击相等盾(首消同组数)", "ljxd equal combo 09 371", enc="#09", elem=True),
    _ic("ICON_WAVE1_KIND", "ICON_WAVE1_KIND", "COMBO_ELEM", "首消相同种类盾(多色法印×)", "sxxtzl samekind 57 626", enc="#57", digit=True, preset_op="=", preset_unit="COM"),
    _ic("ENC_058_DISTINCT_KIND", "ICON_WAVE1_KIND", "COMBO_ELEM", "首消不同种类盾(同色法印×)", "sxbtzl distinctkind 58 625 774", enc="#58", digit=True, preset_op="=", preset_unit="COM"),
    _ic("UI_WAVE1_SAME_DOUBLE_Q", "ICON_DIGITAL_COUNT", "COMBO_ELEM", "首消指定符石盾(2种各N粒·双?)", "sxzdfs shuangwenhao 2zhong 1685", enc="双?", elem=True, digit=True, preset_op="=", preset_unit="NUM", has_board_preview=False),
    _ic("UI_WAVE1_THREE_Q_ORBS", "ICON_DIGITAL_COUNT", "COMBO_ELEM", "首消指定符石盾(3种各N粒·三?)", "sxzdfs sanwenhao 3zhong 1686", enc="三?", elem=True, digit=True, preset_op="=", preset_unit="NUM", has_board_preview=False),
    _ic("ENC_088_WAVE2_COMBO", "ICON_MIN_COMBO", "COMBO_ELEM", "次批消除盾(第2批=N/≥N)", "cpxc tianjiang wave2 skyfall 88 1365 646", enc="#88", digit=True, preset_op=">=", preset_unit="COM"),
    _ic("ICON_NO_CASCADE", "ICON_NO_CASCADE", "COMBO_ELEM", "只能消除首批(禁天降)", "znxcsp jtj nocascade 66 1378", enc="#66", hot=True),
    _ic("ENC_081_COLD_QI", "ICON_NO_CASCADE", "COMBO_ELEM", "寒之气(禁天降)", "hzq hanzhiqi coldqi 81 1549", enc="#81", digit=True),
    _ic("ENC_004_TWO_ELEM", "ICON_THREE_ELEMENTS", "COMBO_ELEM", "二属同消盾", "esd ershu 04 093 847", enc="#04", elem=True, digit=True, preset_val=2),
    _ic("ICON_THREE_ELEMENTS", "ICON_THREE_ELEMENTS", "COMBO_ELEM", "三属同消盾", "ssd sanshu threeelem 05 092 848", enc="#05", elem=True, digit=True, preset_val=3),
    _ic("ENC_006_FOUR_ELEM", "ICON_THREE_ELEMENTS", "COMBO_ELEM", "四属同消盾", "ssd sishu fourelem 06 187 192", enc="#06", elem=True, digit=True, preset_val=4),
    _ic("ICON_FIVE_ELEMENTS", "ICON_FIVE_ELEMENTS", "COMBO_ELEM", "五属同消盾(5色盾/环)", "wsd wushu fiveelem 07 094 190 199 569", enc="#07", hot=True, preset_elem=[1, 1, 1, 1, 1, 0]),
    _ic("ICON_FULL_BOARD_CLEAR", "ICON_FULL_BOARD_CLEAR", "COMBO_ELEM", "全版消除盾(30珠全清ALL)", "qbxc all fullboard 11 615", enc="#11", hot=True),
    _ic("ICON_CLEAR_ALL_ELEMENT", "ICON_CLEAR_ALL_ELEMENT", "COMBO_ELEM", "全消盾(首消全某属?ALL)", "qxd sxq clearall 12 797", enc="#12", hot=True, elem=True),
    _ic("UI_CLEAR_ALL_FRAME", "ICON_CLEAR_ALL_ELEMENT", "COMBO_ELEM", "全消盾(灰框纹章/心珠)", "qxd sxq quanxiaoxin clearall huikuang wenzhang 12 072 116", enc="#12框", hot=True, elem=True),
    _ic("ICON_DIGITAL_COUNT", "ICON_DIGITAL_COUNT", "COMBO_ELEM", "首消粒数盾(NUM)", "sxls num digital 13 1427", enc="#13", hot=True, elem=False, digit=True, preset_op="=", preset_unit="NUM"),
    _ic("ICON_ELEM_BURST", "ICON_ELEM_BURST", "COMBO_ELEM", "累积符石盾(星芒N粒)", "ljfs xingmang duoxiao ysbj burst 67 1259 1502", enc="#67", hot=True, elem=True, digit=True, preset_unit="NUM"),
    _ic("ENC_064_COND_DRAIN", "ICON_ELEM_BURST", "COMBO_ELEM", "凝护(条件自残扣血)", "nh ninghu 64 1326", enc="#64", elem=True, digit=True, preset_unit="PCT", has_board_preview=False),
    _ic("ENC_079_TEMP_CRITICAL", "ICON_DIGITAL_COUNT", "COMBO_ELEM", "温律临界(温差盾)", "wllj wenlv 79 1083", enc="#79", elem=False, digit=True),
    _ic("ENC_089_ICE_BURST", "ICON_ELEM_BURST", "COMBO_ELEM", "冰魄暴劫(消木避水)", "bpbj bingpo 89 1619", enc="#89", elem=False, digit=True, preset_unit="PCT"),
    _ic("ENC_090_FLAME_BURST", "ICON_ELEM_BURST", "COMBO_ELEM", "熔焰焚爆(消水避火)", "ryfb rongyan 90 1620", enc="#90", elem=False, digit=True, preset_unit="PCT"),
    _ic("ENC_091_WIND_BURST", "ICON_ELEM_BURST", "COMBO_ELEM", "风刃蔓藤(消火避木)", "frmt fengren 91 1621", enc="#91", elem=False, digit=True, preset_unit="PCT"),
    _ic("ENC_092_HOLY_BURST", "ICON_ELEM_BURST", "COMBO_ELEM", "圣剑裁决(消暗避光)", "sjcj shengjian 92 1622", enc="#92", elem=False, digit=True, preset_unit="PCT"),
    _ic("ENC_093_ABYSS_BURST", "ICON_ELEM_BURST", "COMBO_ELEM", "深渊灭袭(消光避暗)", "symx shenyuan 93 1623", enc="#93", elem=False, digit=True, preset_unit="PCT"),

    # --- Category 3: PROT_RACE_FORBID (强化 · 加护 · 7大种族 · 禁消 · 17 项) ---
    _ic("ICON_ENCHANTED_BREAKTHROUGH", "ICON_ENCHANTED_BREAKTHROUGH", "PROT_RACE_FORBID", "强化突破盾(五芒星盾)", "qhtp qianghua enchanted 03 087", enc="#03", hot=True, elem=False, preset_ench=True),
    _ic("ICON_ORB_PROTECTION", "ICON_ORB_PROTECTION", "PROT_RACE_FORBID", "符石加护(青白十字盾)", "fsjh jiahu protection 06 721", enc="珠#06", hot=True, elem=True),
    _ic("ICON_ANTI_FIRST_WAVE", "ICON_ANTI_FIRST_WAVE", "PROT_RACE_FORBID", "反首消盾(无箭头·纯减伤)", "fsx fanshouxiao antifirst wujiantou 10 1465", enc="#10", hot=True, elem=True),
    _ic("UI_ANTI_FIRST_COUNTER", "ICON_ANTI_FIRST_WAVE", "PROT_RACE_FORBID", "反首消反击盾(带反弹箭头)", "fsxfj fanshouxiaofanji fanji xishou counter arrow 10 418 1654", enc="#10反", hot=True, elem=True),
    _ic("UI_ANTI_FW_BROKEN_SHIELD", "ICON_ANTI_FIRST_WAVE", "PROT_RACE_FORBID", "反首消·化血盾(金旋涡无箭头)", "fsx huaxue xishou jinxuanwo antifirst 10 1648 402", enc="#10化", elem=True),
    _ic("ENC_046_COMBO_NULLIFY", "ICON_ANTI_FIRST_WAVE", "PROT_RACE_FORBID", "符石连击零化", "fsljlh linghua 46 827 832", enc="#46", elem=True),
    _ic("ENC_062_RECOVERY_REVERSAL", "ICON_FORBID_ALL", "PROT_RACE_FORBID", "回复颠倒(消心反伤)", "hfdd huifudiandao heart 62 533", enc="#62", hot=True, elem=True, preset_elem=[0, 0, 0, 0, 0, 1]),
    _ic("ICON_UNMATCHABLE", "ICON_UNMATCHABLE", "PROT_RACE_FORBID", "符石禁咒(无法消除)", "fsjz jinzhou jinxiao forbid unmatchable 23 111 021 107", enc="#23", hot=True, elem=True),
    _ic("ICON_WEAKENED_FORBID", "ICON_WEAKENED_FORBID", "PROT_RACE_FORBID", "弱化符石/弱化锁定", "rhfs rhzj ruohua weakened 07 263 268", enc="珠#07", elem=True),
    _ic("RACE_SHIELD_GOD", "ICON_RACE_SHIELD", "PROT_RACE_FORBID", "神族符石盾", "szfsd shenzu god race 413", hot=True, race=True, preset_race="GOD"),
    _ic("RACE_SHIELD_DEMON", "ICON_RACE_SHIELD", "PROT_RACE_FORBID", "魔族符石盾", "mzfsd mozu demon race 410", race=True, preset_race="DEMON"),
    _ic("RACE_SHIELD_HUMAN", "ICON_RACE_SHIELD", "PROT_RACE_FORBID", "人类符石盾", "rlfsd renlei human race 414", race=True, preset_race="HUMAN"),
    _ic("RACE_SHIELD_BEAST", "ICON_RACE_SHIELD", "PROT_RACE_FORBID", "兽族符石盾", "szfsd shouzu beast race 416", race=True, preset_race="BEAST"),
    _ic("RACE_SHIELD_DRAGON", "ICON_RACE_SHIELD", "PROT_RACE_FORBID", "龙族符石盾", "lzfsd longzu dragon race 411", race=True, preset_race="DRAGON"),
    _ic("RACE_SHIELD_ELF", "ICON_RACE_SHIELD", "PROT_RACE_FORBID", "妖精符石盾", "yjfsd yaojing elf race 412", race=True, preset_race="ELF"),
    _ic("RACE_SHIELD_MACHINA", "ICON_RACE_SHIELD", "PROT_RACE_FORBID", "机械族符石盾", "jxfsd jixie machina race 415", race=True, preset_race="MACHINA"),
    _ic("UI_FORBID_RACE_ORB", "ICON_FORBID_ALL", "PROT_RACE_FORBID", "消种族符石弱攻(避消·彩虹盾)", "xzzrg bixiao forbid race caihong 1488 1489 1490 1491 1492 1493 1494", enc="避族", hot=True, race=True),

    # --- Category 4: TERRAIN_STEP (地形 · 起结 · 步数 · 浮标 · 23 项) ---
    _ic("ICON_TRAFFIC_LIGHT", "ICON_TRAFFIC_LIGHT", "TERRAIN_STEP", "起结有序(红绿灯)", "qjyx hld traffic 30 153", enc="#30", hot=True),
    _ic("ENC_029_FLAME_END", "ICON_TRAFFIC_LIGHT", "TERRAIN_STEP", "火焰地形(指定终点)", "hydx huoyan flame 29 465", enc="#29"),
    _ic("ICON_STARTING_BUOY", "ICON_STARTING_BUOY", "TERRAIN_STEP", "起动浮标盾", "qdfb fubiao buoy 87 811", enc="#87", hot=True, elem=False),
    _ic("UI_ELEM_START_ORB", "ICON_STARTING_BUOY", "TERRAIN_STEP", "指定属性符石起手盾(手指标)", "zdsxqs shouzhi start elem 750 751 752 753 754 755", enc="手起", elem=True),
    _ic("ICON_CHAR_ORB_TERRAIN", "ICON_CHAR_ORB_TERRAIN", "TERRAIN_STEP", "角色符石地形盾(停入)", "jszdx charorb 54 667", enc="#54"),
    _ic("ENC_078_CHAR_ORB_PASS", "ICON_CHAR_ORB_TERRAIN", "TERRAIN_STEP", "角色符石通行地形", "jsztx pass 78 1511", enc="#78"),
    _ic("ICON_STEP_LIMIT", "ICON_STEP_LIMIT", "TERRAIN_STEP", "步数限制(≤N步)", "bsxz bushu step 61 1339 432", enc="#61", hot=True, digit=True, preset_op="<=", preset_unit="STEP"),
    _ic("ENC_060_STEP_RANGE", "ICON_STEP_LIMIT", "TERRAIN_STEP", "步数盾(指定/区间步)", "bsd qujian step 60 432", enc="#60", digit=True, preset_op="=", preset_unit="STEP"),
    _ic("ENC_052_STEP_HURT", "ICON_STEP_LIMIT", "TERRAIN_STEP", "一步一伤(每步扣血)", "ybys yibuyishang 52 009 1609", enc="#52"),
    _ic("ICON_BURNING_TRAIL", "ICON_BURNING_TRAIL", "TERRAIN_STEP", "燃烧轨迹/地形(橙焰碰伤)", "rsgj ranshao burning 25 016", enc="#25"),
    _ic("ICON_CORROSION_TRAIL", "ICON_CORROSION_TRAIL", "TERRAIN_STEP", "黏腐/轨迹腐蚀(碰停)", "nfgj fushi corrosion 26 195 1187", enc="#26"),
    _ic("ENC_027_MIASMA", "ICON_TERRAIN_HAZARD_HINT", "TERRAIN_STEP", "瘴气地形", "zqdx zhangqi miasma 27 589 1123", enc="#27"),
    _ic("ENC_028_SCORCHING", "ICON_TERRAIN_HAZARD_HINT", "TERRAIN_STEP", "灼热地形(格内消伤)", "zrdx zhuore scorching 28 96 722", enc="#28"),
    _ic("ENC_031_BLOODBATH", "ICON_TERRAIN_HAZARD_HINT", "TERRAIN_STEP", "血浴地形(禁停手)", "xydx xueyu bloodbath 31 693", enc="#31"),
    _ic("ENC_032_BLACK_HOLE", "ICON_TERRAIN_HAZARD_HINT", "TERRAIN_STEP", "黑洞地形(禁停手)", "hddx heidong blackhole 32 1064 629 1430", enc="#32"),
    _ic("ENC_035_SHATTERED", "ICON_TERRAIN_HAZARD_HINT", "TERRAIN_STEP", "碎裂地形(格内禁消)", "sldx suilie shattered 35 864", enc="#35"),
    _ic("ENC_036_STORM", "ICON_TERRAIN_HAZARD_HINT", "TERRAIN_STEP", "暴风地形(硬墙禁入)", "bfdx baofeng storm 36 211 1122 1012", enc="#36"),
    _ic("ENC_041_LIGHT_PRISON", "ICON_CORROSION_TRAIL", "TERRAIN_STEP", "连环光牢(触碰即停)", "lhgl guanglao prison 41 209 1199 1126", enc="#41"),
    _ic("ENC_044_BARRIER", "ICON_TERRAIN_HAZARD_HINT", "TERRAIN_STEP", "结界地形(仅首消)", "jjdx jiejie barrier 44 723", enc="#44"),
    _ic("ENC_053_TIME_REDUCE", "ICON_TERRAIN_HAZARD_HINT", "TERRAIN_STEP", "缩时地形(碰减时间)", "ssdx suoshi timereduce 53 1102", enc="#53"),
    _ic("ENC_059_PURGATORY", "ICON_TERRAIN_HAZARD_HINT", "TERRAIN_STEP", "炼狱之火(即死硬墙)", "lyzh lianyu purgatory 59 1329", enc="#59"),
    _ic("ENC_080_MUD_SWAMP", "ICON_TERRAIN_HAZARD_HINT", "TERRAIN_STEP", "泥沼地形(封攻减时)", "nzdx nizhao mud 80 1618", enc="#80"),
    _ic("UI_FOG_TERRAIN", "ICON_TERRAIN_HAZARD_HINT", "TERRAIN_STEP", "雾化地形(白雾遮珠)", "whdx wuhua fog baiwu 810", enc="雾化"),

    # --- Category 5: ORB_MARK (特殊珠 · 视觉遮蔽 · 6大印记/四气 · 28 项) ---
    _ic("ICON_VOID_MARK", "ICON_VOID_MARK", "ORB_MARK", "虚之印记(10重即死)", "xzyj voidmark yinji 468 480", hot=True, elem=True, digit=True),
    _ic("ENC_019_POWER_MARK", "ICON_VOID_MARK", "ORB_MARK", "力的印记", "ldyj lideyinji powermark 19 517 521", enc="#19", elem=True, digit=True),
    _ic("ENC_068_YIN_QI", "ICON_VOID_MARK", "ORB_MARK", "阴之气(层数光环)", "yzq yinzhiqi 68 1331", enc="#68", digit=True),
    _ic("UI_MARK_GAZE", "ICON_VOID_MARK", "ORB_MARK", "净化印记(金圈满月·减阴气)", "jhyj jinghuayinji manyue 15 68 617", enc="印#15", elem=True),
    _ic("ENC_069_YANG_QI", "ICON_VOID_MARK", "ORB_MARK", "阳之气(层数光环)", "yzq yangzhiqi 69 1332", enc="#69", digit=True),
    _ic("UI_MARK_CHASE", "ICON_VOID_MARK", "ORB_MARK", "淡化印记(红圈白剑·减阳气)", "dhyj danhuayinji baijian 14 69 1330", enc="印#14", elem=True),
    _ic("ENC_072_THUNDER_QI", "ICON_VOID_MARK", "ORB_MARK", "雷之气(层数光环)", "lzq leizhiqi 72 1551", enc="#72", digit=True),
    _ic("UI_MARK_WEATHER", "ICON_VOID_MARK", "ORB_MARK", "除雷印记(铜圈雷针·减雷气)", "clyj chuleiyinji leizhen 19 72 1552", enc="印#19", elem=True),
    _ic("ENC_073_FLAME_QI", "ICON_VOID_MARK", "ORB_MARK", "炎之气(红翼层数光环)", "yzq yanzhiqi 73 1553", enc="#73", digit=True),
    _ic("UI_MARK_SCORCH", "ICON_VOID_MARK", "ORB_MARK", "消炎印记(红圈绿叶·减炎气)", "xyyj xiaoyanyinji lvye shanzi 18 73 1554", enc="印#18", elem=True),
    _ic("ICON_MONOCHROME_DISGUISE", "ICON_MONOCHROME_DISGUISE", "ORB_MARK", "幽闭空间(黑白灰度)", "ybkj heibai monochrome 48 099 1200", enc="#48"),
    _ic("ENC_049_DISGUISE", "ICON_MONOCHROME_DISGUISE", "ORB_MARK", "移形换影(伪装骗色)", "yxhy yixing disguise 49 202", enc="#49"),
    _ic("UI_QUESTION_ORB_HINT", "ICON_TERRAIN_HAZARD_HINT", "ORB_MARK", "问号/隐藏符石先兆(?)", "whz whfs ycfs wenhao yincang question hidden 090", enc="问号?"),
    _ic("ENC_038_SPOTLIGHT", "ICON_TERRAIN_HAZARD_HINT", "ORB_MARK", "漆黑照明/结聚(黑日食暗屏)", "qhzm qhjj darkness eclipse 38 42 629", enc="#38"),
    _ic("ICON_ELECTRIFIED_HINT", "ICON_ELECTRIFIED_HINT", "ORB_MARK", "电击符石先兆", "dj dianji elec 01 276", enc="珠#01"),
    _ic("UI_FROZEN_HINT", "ICON_FROZEN_PETRIFIED_HINT", "ORB_MARK", "冻结/冰封符石先兆(冰晶灰岩)", "dj bf dongjie bingfeng frozen 03 198 205", enc="珠#03", subtype_kind="FREEZE_4"),
    _ic("ICON_FROZEN_PETRIFIED_HINT", "ICON_FROZEN_PETRIFIED_HINT", "ORB_MARK", "石化符石先兆(红纹黑岩)", "sh shihua petrified 04 298", enc="珠#04", subtype_kind="PETRIFY_3"),
    _ic("UI_COAGULATED_HINT", "ICON_FROZEN_PETRIFIED_HINT", "ORB_MARK", "凝结符石先兆(红晶冰壳)", "nj ningjie coagulated 05 676 623", enc="珠#05", subtype_kind="COAG_3"),
    _ic("ICON_WEATHERED_BOMB_HINT", "ICON_WEATHERED_BOMB_HINT", "ORB_MARK", "风化符石先兆(金裂石)", "fh fenghua weathered 02 151", enc="珠#02"),
    _ic("UI_BOMB_HINT", "ICON_WEATHERED_BOMB_HINT", "ORB_MARK", "爆破炸弹符石先兆", "zd zhadan bomb 09 833", enc="珠#09"),
    _ic("UI_BLOOD_LOCK_HINT", "ICON_WEATHERED_BOMB_HINT", "ORB_MARK", "锁定/化血符石先兆(无色藤石)", "sdfs hxfs suoding huaxue tengshi lock 222 08", enc="珠#08", elem=True),
    _ic("UI_LOCKED_ORB_SHIELD", "ICON_WEATHERED_BOMB_HINT", "ORB_MARK", "心符石锁定/化血(SI218)", "xfssd xinteng huaxue suoding lock heart 196 218", enc="心藤", elem=True, preset_elem=[0, 0, 0, 0, 0, 1]),
    _ic("UI_SEALED_CHAIN_ORB", "ICON_WEATHERED_BOMB_HINT", "ORB_MARK", "封印符石/禁石锁定(铁链灰岩)", "fyfs jssd tielian chain sealed 197 223", enc="铁链"),
    _ic("UI_THORN_HINT", "ICON_WEATHERED_BOMB_HINT", "ORB_MARK", "钢线/荆棘符石先兆", "gx jj gangxian jingji thorn 815 468", enc="钢线"),
    _ic("UI_MUSIC_ORB_HINT", "ICON_LUMINOUS", "ORB_MARK", "音乐符石先兆", "yyfs yinyue music 10 1053", enc="珠#10"),
    _ic("UI_FOAM_ORB_HINT", "ICON_WEAKENED_FORBID", "ORB_MARK", "泡沫符石先兆", "pmfs paomo foam 13 1210", enc="珠#13"),
    _ic("UI_EVIL_ORB_HINT", "ICON_WEAKENED_FORBID", "ORB_MARK", "邪恶能量符石先兆", "xenl xiee evil 12 427", enc="珠#12"),
    _ic("UI_BLOOD_THORN_HINT", "ICON_WEATHERED_BOMB_HINT", "ORB_MARK", "刺血符石先兆", "cxfs cixue bloodthorn 20 1504 1505 1510", enc="珠#20", elem=True),

    # --- Category 6: NON_BOARD (非盘面转珠敌技 · 26 项 · 自动标为负样本框防误报!) ---
    _ic("ENC_020_PCT_DEFENSE", "HARD_NEG_MONSTER_PART", "NON_BOARD", "% 防御盾(蓝盾·非转珠)", "fyd fangyu lansedun 20 143", enc="#20", hot=True, is_non_board_neg=True),
    _ic("ENC_075_IMMUNE", "HARD_NEG_MONSTER_PART", "NON_BOARD", "无法控制(免疫·非转珠)", "wfkz mianyi stat 75 031", enc="#75", hot=True, is_non_board_neg=True),
    _ic("ENC_002_PRE_ATTACK", "HARD_NEG_MONSTER_PART", "NON_BOARD", "攻前盾(铜盾·非转珠)", "gqd gongqian 02 028", enc="#02", is_non_board_neg=True),
    _ic("ENC_045_DMG_REDUCE", "HARD_NEG_MONSTER_PART", "NON_BOARD", "减伤状态(绿箭盾·非转珠)", "jszt jianshang 45 003", enc="#45", is_non_board_neg=True),
    _ic("ENC_022_RESIST_GAUGE", "HARD_NEG_MONSTER_PART", "NON_BOARD", "指定减伤抗性(50%盾)", "zdjskx kangxing 22 536 966", enc="#22", is_non_board_neg=True),
    _ic("ENC_037_HIT_SHIELD", "HARD_NEG_MONSTER_PART", "NON_BOARD", "连击护盾(HIT!·非转珠)", "ljhd hit 37 1349 1475", enc="#37", is_non_board_neg=True),
    _ic("ENC_034_COUNTER", "HARD_NEG_MONSTER_PART", "NON_BOARD", "敌人反击伤害(反伤盾)", "drfj fanji counter 34 023", enc="#34", is_non_board_neg=True),
    _ic("ENC_047_RECOIL", "HARD_NEG_MONSTER_PART", "NON_BOARD", "反馈伤害(非转珠)", "fk fankui recoil 47 101", enc="#47", is_non_board_neg=True),
    _ic("ENC_033_POISON", "HARD_NEG_MONSTER_PART", "NON_BOARD", "中毒(绿毒泡·非转珠)", "zd zhongdu poison 33 005 156 006 672", enc="#33", is_non_board_neg=True),
    _ic("ENC_056_STEALTH", "HARD_NEG_MONSTER_PART", "NON_BOARD", "隐身(绿草丛·非转珠)", "ys yinshen stealth 56 377", enc="#56", is_non_board_neg=True),
    _ic("ENC_063_COUNTDOWN", "HARD_NEG_MONSTER_PART", "NON_BOARD", "终结倒数(骷髅·非转珠)", "zjds kulou countdown 63 015 813 1198", enc="#63", is_non_board_neg=True),
    _ic("ENC_085_IMMORTAL", "HARD_NEG_MONSTER_PART", "NON_BOARD", "即效永生(金十字·非转珠)", "jxys yongsheng 85 082", enc="#85", is_non_board_neg=True),
    _ic("ENC_095_DISPEL", "HARD_NEG_MONSTER_PART", "NON_BOARD", "附加消除/重置状态", "fjxc xiaochu dispel stat 95 186", enc="#95", is_non_board_neg=True),
    _ic("ENC_017_KILL_ORDER", "HARD_NEG_MONSTER_PART", "NON_BOARD", "首杀盾(红盾1·非转珠)", "ssd shousha 17 1161 1162 1163", enc="#17", is_non_board_neg=True),
    _ic("ENC_051_SKILL_RESET", "HARD_NEG_MONSTER_PART", "NON_BOARD", "技能重置/加CD/扣EP", "jncz act ep cd 51 76 77 029 1355 030", enc="#51/#76/#77", is_non_board_neg=True),
    _ic("ENC_074_EP_COST", "HARD_NEG_MONSTER_PART", "NON_BOARD", "EP 代价(×2 EP·非转珠)", "epdj daijia 74 1435", enc="#74", is_non_board_neg=True),
    _ic("ENC_024_HP_COST", "HARD_NEG_MONSTER_PART", "NON_BOARD", "开技扣血/能力代价", "kjkx daijia 24 50 94 808 018 1645", enc="#24/#50/#94", is_non_board_neg=True),
    _ic("ENC_039_CHAOS_GAUGE", "HARD_NEG_MONSTER_PART", "NON_BOARD", "混沌/崩坏/锈化值", "hdz bhz xhz chaos 39 40 70 834 1131 1274", enc="#39/#40/#70", is_non_board_neg=True),
    _ic("ENC_043_CORRUPTION", "HARD_NEG_MONSTER_PART", "NON_BOARD", "腐化外框(紫烟修饰·非转珠)", "fh fuhua waikuang corruption 43 670", enc="#43", is_non_board_neg=True),
    _ic("ENC_055_DEATH_BLAST", "HARD_NEG_MONSTER_PART", "NON_BOARD", "亡命爆击(炸药桶)", "wmbj zhayao 55 095 160", enc="#55", is_non_board_neg=True),
    _ic("ENC_065_HP_CAP", "HARD_NEG_MONSTER_PART", "NON_BOARD", "囚锢生命上限(红心框)", "qgsm hpcap 65 912 903", enc="#65", is_non_board_neg=True),
    _ic("ENC_071_STONE_JAIL", "HARD_NEG_MONSTER_PART", "NON_BOARD", "石牢(封角色珠)", "sl shilao 71 1544", enc="#71", is_non_board_neg=True),
    _ic("ENC_082_SPIRIT_SHIELD", "HARD_NEG_MONSTER_PART", "NON_BOARD", "灵罩(发光方框盾·非转珠)", "lz lingzhao spirit 82 1514 1615", enc="#82", is_non_board_neg=True),
    _ic("ENC_086_BLESSING_LAW", "HARD_NEG_MONSTER_PART", "NON_BOARD", "佑律(三垂珠·非转珠)", "yl youlv blessing 86 1600 1606", enc="#86", is_non_board_neg=True),
    _ic("ENC_083_PULSE_FLOW", "HARD_NEG_MONSTER_PART", "NON_BOARD", "脉流(彩虹频谱·非转珠)", "ml mailiu pulse 83 1598 1557", enc="#83", is_non_board_neg=True),
    _ic("ENC_084_STS_WEAK", "HARD_NEG_MONSTER_PART", "NON_BOARD", "状态弱攻(金盾STS·非转珠)", "ztrg sts weak 84 1625", enc="#84", hot=True, is_non_board_neg=True),
]
assert len(ENEMY_ICON_UI_CATALOG) == 128, f"Expected 128 items, got {len(ENEMY_ICON_UI_CATALOG)}"
ENEMY_ICON_UI_BY_ID: dict[str, dict[str, Any]] = {it["ui_id"]: it for it in ENEMY_ICON_UI_CATALOG}


DIGIT_OPS = ["NONE", ">=", "=", "<="]
DIGIT_UNITS = ["NONE", "COM", "NUM", "STEP", "PCT", "CD_IGNORE"]


def make_default_cell(element: str = "WATER") -> dict[str, Any]:
    return {
        "ignore_cell": False,
        "element": element if (element in ELEMENT_TO_IDX or element == "UNCERTAIN") else "UNKNOWN",
        "variant": "NORMAL",
        "race": "NONE",
        "hazards": [],
        "hazards_uncertain": False,
        "overlays": [],
        "overlays_uncertain": False,
        "puzzle_submode": "NONE",
        "traffic_submode": "NONE",
        "corner_mark": "NONE",
        "freeze_turns_left": 0,
        "petrify_layers": 0,
        "coag_layers": 0,
    }


def make_default_board_annotation(cols: int = 6, rows: int = 5, is_valid_board: bool = True) -> dict[str, Any]:
    return {
        "schema_version": 4,
        "is_valid_board": bool(is_valid_board),
        "cols": int(cols),
        "rows": int(rows),
        "grid_box_norm": [0.0, 0.0, 1.0, 1.0],
        "is_dimmed_board": False,
        "is_monochrome_space": False,
        "is_disguised_illusion": False,
        "starting_buoy_col": 0,
        "starting_buoy_element": "NONE",
        "buoy_uncertain": False,
        "team_slot_elements": ["UNKNOWN"] * 6,
        "collab_skin_tag": "",
        "cells": [make_default_cell("UNKNOWN") for _ in range(cols * rows)],
    }


def cell_dict_to_47_vec_and_mask(
    cell: dict[str, Any], is_valid_board: bool = True
) -> tuple[list[float], list[float]]:
    """
    Converts a cell dictionary into `(target_47, loss_mask_47)`:
      - `ignore_cell == True` -> `loss_mask_47 = [0.0] * 47` (skips the entire cell in loss while keeping image context!)
      - Any individual uncertain head (`element == UNKNOWN/UNCERTAIN`, `variant == UNCERTAIN`,
        `race == UNCERTAIN`, `hazards_uncertain == True`, `overlays_uncertain == True`) zeroes ONLY
        that head's slice in `loss_mask_47` while training 100% on all other known heads of the cell!
    """
    vec = [0.0] * OUTPUT_DIM
    mask = [1.0] * OUTPUT_DIM

    if not is_valid_board:
        vec[0] = 0.0
        vec[SLICE_ELEMENT[0] + ELEMENT_TO_IDX["UNKNOWN"]] = 1.0
        vec[SLICE_VARIANT[0] + VARIANT_TO_IDX["NORMAL"]] = 1.0
        vec[SLICE_RACE[0] + RACE_TO_IDX["NONE"]] = 1.0
        # Non-battle frame supervises `is_rune = 0` only; orb sub-heads masked out
        for i in range(1, OUTPUT_DIM):
            mask[i] = 0.0
        return vec, mask

    if bool(cell.get("ignore_cell", False)):
        return vec, [0.0] * OUTPUT_DIM

    # 1) Element & is_rune
    elem = cell.get("element", "UNKNOWN")
    if elem in ("UNCERTAIN", "UNKNOWN") or elem not in ELEMENT_TO_IDX:
        vec[0] = 1.0
        vec[SLICE_ELEMENT[0] + ELEMENT_TO_IDX["UNKNOWN"]] = 1.0
        mask[0] = 0.0
        for i in range(*SLICE_ELEMENT):
            mask[i] = 0.0
    else:
        vec[0] = 0.0 if elem == "EMPTY" else 1.0
        vec[SLICE_ELEMENT[0] + ELEMENT_TO_IDX[elem]] = 1.0

    # 2) Race (independent of Variant, with UNCERTAIN mask support)
    race = cell.get("race", "NONE")
    if race == "UNCERTAIN" or race not in RACE_TO_IDX:
        vec[SLICE_RACE[0] + RACE_TO_IDX["NONE"]] = 1.0
        for i in range(*SLICE_RACE):
            mask[i] = 0.0
    else:
        vec[SLICE_RACE[0] + RACE_TO_IDX[race]] = 1.0

    # 3) Variant (supports decoupled ENCHANTED/WEAKENED + UNCERTAIN mask, and 47-dim compatibility)
    variant = cell.get("variant", "NORMAL")
    if variant == "UNCERTAIN":
        vec[SLICE_VARIANT[0] + VARIANT_TO_IDX["NORMAL"]] = 1.0
        for i in range(*SLICE_VARIANT):
            mask[i] = 0.0
    else:
        if variant in ("ENCHANTED", "WEAKENED"):
            mapped_var = variant
        elif race in RACE_TO_IDX and race != "NONE":
            mapped_var = "RACE"
        elif variant in VARIANT_TO_IDX:
            mapped_var = variant
        else:
            mapped_var = "NORMAL"
        vec[SLICE_VARIANT[0] + VARIANT_TO_IDX[mapped_var]] = 1.0

    # 4) Hazards (17-bit multi-label + UNCERTAIN mask)
    if bool(cell.get("hazards_uncertain", False)):
        for i in range(*SLICE_HAZARDS):
            mask[i] = 0.0
    else:
        for h in cell.get("hazards", []):
            if h in HAZARD_TO_IDX:
                vec[SLICE_HAZARDS[0] + HAZARD_TO_IDX[h]] = 1.0

    # 5) Tile Overlays (8-bit multi-label + UNCERTAIN mask)
    if bool(cell.get("overlays_uncertain", False)):
        for i in range(*SLICE_TILE_OVERLAY):
            mask[i] = 0.0
    else:
        for ov in cell.get("overlays", []):
            if ov in TILE_OVERLAY_TO_IDX:
                vec[SLICE_TILE_OVERLAY[0] + TILE_OVERLAY_TO_IDX[ov]] = 1.0

    return vec, mask


def cell_dict_to_47_vec(cell: dict[str, Any], is_valid_board: bool = True) -> list[float]:
    vec, _ = cell_dict_to_47_vec_and_mask(cell, is_valid_board=is_valid_board)
    return vec


def cell_dict_to_68_vec_and_mask(
    cell: dict[str, Any], is_valid_board: bool = True
) -> tuple[list[float], list[float]]:
    """
    Full V4 68-dim target & partial-supervision loss mask for `#1 BoardMasterV4` & `#2 BadgeMicroV4`:
      - `[0:47]`  : identical semantics to `cell_dict_to_47_vec_and_mask`
      - `[47:61]` : 14 V4 Extra States (`BLESSED_SHIELD..FLAME_TERRAIN`), masked out when `extra_uncertain` or `hazards_uncertain`
      - `[61:68]` : 7-class Corner Marks (`NONE`, `CHASE`, `GAZE`, `SCORCH_MARK`, `WEATHER_OMEN`, `VOID_MARK`, `POWER_MARK`), masked when `corner_mark == 'UNCERTAIN'`
    """
    v47, m47 = cell_dict_to_47_vec_and_mask(cell, is_valid_board=is_valid_board)
    vec = [*v47, *([0.0] * (OUTPUT_DIM_V4 - OUTPUT_DIM))]
    mask = [*m47, *([1.0] * (OUTPUT_DIM_V4 - OUTPUT_DIM))]

    if not is_valid_board or bool(cell.get("ignore_cell", False)):
        for i in range(OUTPUT_DIM, OUTPUT_DIM_V4):
            mask[i] = 0.0
        return vec, mask

    # V4 Extra States [47:61] (stored in `hazards` or `extra_states` in UI dict)
    combined_ext = set(cell.get("hazards", [])) | set(cell.get("extra_states", []))
    for st in combined_ext:
        if st in EXTRA_STATE_TO_IDX_V4:
            vec[SLICE_EXTRA_STATES_V4[0] + EXTRA_STATE_TO_IDX_V4[st]] = 1.0

    if bool(cell.get("extra_uncertain", False)):
        for i in range(*SLICE_EXTRA_STATES_V4):
            mask[i] = 0.0
    else:
        if bool(cell.get("hazards_uncertain", False)):
            for st in (*V4_ORB_PRIMARY_EXTRA_IDS, *V4_ORB_RARE_EXTRA_IDS):
                idx_v4 = SLICE_EXTRA_STATES_V4[0] + EXTRA_STATE_TO_IDX_V4[st]
                vec[idx_v4] = 0.0
                mask[idx_v4] = 0.0
        if bool(cell.get("overlays_uncertain", False)):
            for st in V4_TERRAIN_EXTRA_IDS:
                if st in EXTRA_STATE_TO_IDX_V4:
                    idx_v4 = SLICE_EXTRA_STATES_V4[0] + EXTRA_STATE_TO_IDX_V4[st]
                    vec[idx_v4] = 0.0
                    mask[idx_v4] = 0.0

    # V4 7-class Corner Marks [61:68]
    cm = cell.get("corner_mark", "NONE")
    if cm == "UNCERTAIN" or cm not in CORNER_MARK_TO_IDX_V4:
        vec[SLICE_CORNER_MARKS_V4[0] + CORNER_MARK_TO_IDX_V4["NONE"]] = 1.0
        for i in range(*SLICE_CORNER_MARKS_V4):
            mask[i] = 0.0
    else:
        vec[SLICE_CORNER_MARKS_V4[0] + CORNER_MARK_TO_IDX_V4[cm]] = 1.0

    return vec, mask


def vec_68_to_cell_dict(vec: list[float] | Any) -> dict[str, Any]:
    """Converts a 68-dim `BoardMasterV4` probability vector into a clean V4 UI cell dict."""
    arr = [float(x) for x in vec]
    cell = vec_47_to_cell_dict(arr[:OUTPUT_DIM])
    if len(arr) >= OUTPUT_DIM_V4:
        meta_path = REPO_ROOT / "android" / "app" / "src" / "main" / "assets" / "models" / "board_master_meta.json"
        ext_ths = {}
        if meta_path.is_file():
            ext_ths = json.loads(meta_path.read_text(encoding="utf-8")).get("extra_state_thresholds", {})
        ext_slice = arr[SLICE_EXTRA_STATES_V4[0] : SLICE_EXTRA_STATES_V4[1]]
        for i, name in enumerate(EXTRA_STATE_NAMES_V4):
            th = float(ext_ths.get(name, 0.85))
            if ext_slice[i] >= 0.9999 or ext_slice[i] >= th:
                if name not in cell["hazards"]:
                    cell["hazards"].append(name)
        mk_slice = arr[SLICE_CORNER_MARKS_V4[0] : SLICE_CORNER_MARKS_V4[1]]
        mk_idx = max(range(NUM_CORNER_MARKS_V4), key=lambda i: mk_slice[i])
        cell["corner_mark"] = CORNER_MARK_NAMES_V4[mk_idx] if (mk_idx > 0 and mk_slice[mk_idx] >= 0.65) else "NONE"
    return cell


def cell_dict_to_pad_vec_and_mask(
    cell: dict[str, Any], game: str = "pad0", is_valid_board: bool = True
) -> tuple[list[float], list[float]]:
    """Converts a P&D 0 (21-dim) or Classic P&D (25-dim) cell dict into `(target, mask)`."""
    is_c = game == "pad_classic"
    dim = PAD_CLASSIC_OUTPUT_DIM if is_c else PAD0_OUTPUT_DIM
    el_to_i = PAD_CLASSIC_ELEMENT_TO_IDX if is_c else PAD0_ELEMENT_TO_IDX
    fl_to_i = PAD_CLASSIC_FLAG_TO_IDX if is_c else PAD0_FLAG_TO_IDX
    sl_el = PAD_CLASSIC_SLICE_ELEMENT if is_c else PAD0_SLICE_ELEMENT
    sl_fl = PAD_CLASSIC_SLICE_FLAGS if is_c else PAD0_SLICE_FLAGS

    vec = [0.0] * dim
    mask = [1.0] * dim
    if not is_valid_board:
        vec[0] = 0.0
        vec[sl_el[0] + el_to_i["UNKNOWN"]] = 1.0
        for i in range(1, dim):
            mask[i] = 0.0
        return vec, mask
    if bool(cell.get("ignore_cell", False)):
        return vec, [0.0] * dim

    elem = cell.get("element", "UNKNOWN")
    if elem in ("UNCERTAIN", "UNKNOWN") or elem not in el_to_i:
        vec[0] = 1.0
        vec[sl_el[0] + el_to_i["UNKNOWN"]] = 1.0
        mask[0] = 0.0
        for i in range(*sl_el):
            mask[i] = 0.0
    else:
        vec[0] = 1.0
        vec[sl_el[0] + el_to_i[elem]] = 1.0

    if bool(cell.get("hazards_uncertain", False)):
        for i in range(*sl_fl):
            mask[i] = 0.0
    else:
        flags = set(cell.get("pad_flags", [])) | set(cell.get("hazards", []))
        if cell.get("variant") == "ENCHANTED":
            flags.add("ENHANCED")
        elif cell.get("variant") == "WEAKENED":
            flags.add("MINUS")
        for fl in flags:
            if fl in fl_to_i:
                vec[sl_fl[0] + fl_to_i[fl]] = 1.0
    return vec, mask


def vec_pad_to_cell_dict(vec: list[float] | Any, game: str = "pad0") -> dict[str, Any]:
    """Converts a P&D 0 (21-dim) or Classic P&D (25-dim) probability vector into a UI cell dict."""
    is_c = game == "pad_classic"
    arr = [float(x) for x in vec]
    enames = PAD_CLASSIC_ELEMENT_NAMES if is_c else PAD0_ELEMENT_NAMES
    fnames = PAD_CLASSIC_FLAG_NAMES if is_c else PAD0_FLAG_NAMES
    sl_el = PAD_CLASSIC_SLICE_ELEMENT if is_c else PAD0_SLICE_ELEMENT
    sl_fl = PAD_CLASSIC_SLICE_FLAGS if is_c else PAD0_SLICE_FLAGS
    meta_p = REPO_ROOT / "android" / "app" / "src" / "main" / "assets" / "models" / (
        "pad_classic_board_meta.json" if is_c else "pad0_board_meta.json"
    )
    fl_ths = {}
    if meta_p.is_file():
        fl_ths = json.loads(meta_p.read_text(encoding="utf-8")).get("flag_thresholds", {})

    el_slice = arr[sl_el[0] : sl_el[1]]
    el_idx = max(range(len(enames)), key=lambda i: el_slice[i])
    elem = enames[el_idx]
    if arr[0] < 0.35:
        elem = "UNKNOWN"

    fl_slice = arr[sl_fl[0] : sl_fl[1]]
    flags = [
        fnames[i]
        for i in range(len(fnames))
        if fl_slice[i] >= 0.9999 or fl_slice[i] >= float(fl_ths.get(fnames[i], 0.72))
    ]
    cell = make_default_cell("UNKNOWN")
    cell["element"] = elem
    cell["hazards"] = list(flags)
    cell["pad_flags"] = list(flags)
    if "ENHANCED" in flags:
        cell["variant"] = "ENCHANTED"
    elif "MINUS" in flags:
        cell["variant"] = "WEAKENED"
    return cell


def make_default_source_crop_annotation(
    game: str = "tos",
    media_type: str = "video",
    source_media_path: str = "",
    origin: str = "phone_pull",
    viewport_box_norm: list[float] | None = None,
    cols: int = 6,
    rows: int = 5,
    canvas_width: int = 0,
    canvas_height: int = 0,
    duration_s: float = 0.0,
    target_pairs: int = 0,
) -> dict[str, Any]:
    return {
        "schema_version": 4,
        "game": game,
        "media_type": media_type if media_type in ("video", "image") else "image",
        "source_media_path": str(source_media_path or ""),
        "origin": str(origin or "phone_pull"),
        "is_valid_source": True,
        "viewport_box_norm": viewport_box_norm or [0.0, 0.0, 1.0, 1.0],
        "cols": int(cols),
        "rows": int(rows),
        "canvas_width": int(canvas_width),
        "canvas_height": int(canvas_height),
        "duration_s": round(float(duration_s), 2),
        "target_pairs": max(0, int(target_pairs)),
        "notes": "",
    }


def lint_and_normalize_source_crop(ann: dict[str, Any]) -> tuple[dict[str, Any], list[str], list[str]]:
    out = copy.deepcopy(ann)
    errors: list[str] = []
    warnings: list[str] = []
    out.setdefault("schema_version", 4)
    game = str(out.get("game", "tos"))
    if game not in ("tos", "pad0", "pad_classic"):
        errors.append(f"非法游戏标识 '{game}'")
        game = "tos"
    out["game"] = game
    mt = str(out.get("media_type", "image"))
    out["media_type"] = mt if mt in ("video", "image") else "image"
    out["source_media_path"] = str(out.get("source_media_path", "") or "")
    out["origin"] = str(out.get("origin", "phone_pull") or "phone_pull")
    out["is_valid_source"] = bool(out.get("is_valid_source", True))
    out["cols"] = max(3, min(8, int(out.get("cols", 6))))
    out["rows"] = max(3, min(8, int(out.get("rows", 5))))
    out["canvas_width"] = max(0, int(out.get("canvas_width", 0)))
    out["canvas_height"] = max(0, int(out.get("canvas_height", 0)))
    out["duration_s"] = round(max(0.0, float(out.get("duration_s", 0.0))), 2)
    out["target_pairs"] = max(0, int(out.get("target_pairs", 0)))

    raw_b = out.get("viewport_box_norm", [0.0, 0.0, 1.0, 1.0])
    if not isinstance(raw_b, list) or len(raw_b) != 4:
        if out["is_valid_source"]:
            errors.append("viewport_box_norm 坐标格式错误")
        out["viewport_box_norm"] = [0.0, 0.0, 1.0, 1.0]
    else:
        x1, y1, x2, y2 = [max(0.0, min(1.0, float(v))) for v in raw_b]
        if x2 < x1:
            x1, x2 = x2, x1
        if y2 < y1:
            y1, y2 = y2, y1
        if out["is_valid_source"] and ((x2 - x1) < 0.12 or (y2 - y1) < 0.18):
            errors.append(f"素材截取范围框过小 ({x2 - x1:.2f}x{y2 - y1:.2f})，请框选完整游戏画面")
        out["viewport_box_norm"] = [round(x1, 5), round(y1, 5), round(x2, 5), round(y2, 5)]
    return out, errors, warnings


def make_default_raw_scene_annotation(
    game: str = "tos",
    cols: int = 6,
    rows: int = 5,
    board_box_norm: list[float] | None = None,
    team_bar_box_norm: list[float] | None = None,
    enemy_hud_box_norm: list[float] | None = None,
    popup_box_norm: list[float] | None = None,
    has_popup: bool = False,
    sharpness: float = 0.0,
    frame_diff: float = 0.0,
) -> dict[str, Any]:
    return {
        "schema_version": 4,
        "game": game,
        "is_clear_and_stable": True,
        "has_board": True,
        "has_enemy_hud": True,
        "has_popup": bool(has_popup),
        "cols": int(cols),
        "rows": int(rows),
        "board_box_norm": board_box_norm or [0.0, 0.54, 1.0, 0.935],
        "team_bar_box_norm": team_bar_box_norm or ([0.0, 0.43, 1.0, 0.51] if game == "tos" else [0.0, 0.0, 0.0, 0.0]),
        "enemy_hud_box_norm": enemy_hud_box_norm or [0.03, 0.06, 0.97, 0.42],
        "popup_box_norm": popup_box_norm or [0.05, 0.14, 0.95, 0.78],
        "sharpness": round(float(sharpness), 2),
        "frame_diff": round(float(frame_diff), 4),
        "notes": "",
    }


def lint_and_normalize_raw_scene(ann: dict[str, Any]) -> tuple[dict[str, Any], list[str], list[str]]:
    out = copy.deepcopy(ann)
    errors: list[str] = []
    warnings: list[str] = []
    out.setdefault("schema_version", 4)
    game = str(out.get("game", "tos"))
    if game not in ("tos", "pad0", "pad_classic"):
        errors.append(f"非法游戏标识 '{game}'")
        game = "tos"
    out["game"] = game
    out["is_clear_and_stable"] = bool(out.get("is_clear_and_stable", True))
    out["has_board"] = bool(out.get("has_board", True))
    out["has_enemy_hud"] = bool(out.get("has_enemy_hud", True))
    out["has_popup"] = bool(out.get("has_popup", False))
    out["cols"] = max(3, min(8, int(out.get("cols", 6))))
    out["rows"] = max(3, min(8, int(out.get("rows", 5))))

    def _norm_box(key: str, required: bool) -> None:
        raw_b = out.get(key, [0.0, 0.0, 1.0, 1.0])
        if not isinstance(raw_b, list) or len(raw_b) != 4:
            if required:
                errors.append(f"{key} 坐标格式错误")
            out[key] = [0.0, 0.0, 1.0, 1.0]
            return
        x1, y1, x2, y2 = [max(0.0, min(1.0, float(v))) for v in raw_b]
        if x2 < x1:
            x1, x2 = x2, x1
        if y2 < y1:
            y1, y2 = y2, y1
        if required and ((x2 - x1) < 0.15 or (y2 - y1) < 0.06):
            errors.append(f"{key} 裁切框过小 ({x2 - x1:.2f}x{y2 - y1:.2f})，请调整至完整区域")
        out[key] = [round(x1, 5), round(y1, 5), round(x2, 5), round(y2, 5)]

    if out["is_clear_and_stable"]:
        if not out["has_board"] and not out["has_enemy_hud"] and not out["has_popup"]:
            errors.append("清晰有效样本至少须保留『版面区』、『敌人/敌技区』或『弹窗区』之一；若整帧无效请点『废帧剔除』")
        if out["has_board"]:
            _norm_box("board_box_norm", required=True)
        if out["has_enemy_hud"]:
            _norm_box("enemy_hud_box_norm", required=True)
        if out["has_popup"]:
            _norm_box("popup_box_norm", required=True)
        if game == "tos" and out["has_board"]:
            tb = out.get("team_bar_box_norm")
            bx1, by1, bx2, by2 = out["board_box_norm"]
            ch = (by2 - by1) / float(max(1, out["rows"]))
            if not tb or len(tb) != 4 or (float(tb[2]) - float(tb[0])) < 0.15:
                out["team_bar_box_norm"] = [
                    round(bx1, 5),
                    round(max(0.0, by1 - 1.50 * ch), 5),
                    round(bx2, 5),
                    round(max(0.02, by1 - 0.38 * ch), 5),
                ]
            else:
                _norm_box("team_bar_box_norm", required=False)
    return out, errors, warnings


_CACHED_BM_THRESHOLDS: tuple[list[float], list[float]] | None = None


def _get_calibrated_bm_thresholds() -> tuple[list[float], list[float]]:
    global _CACHED_BM_THRESHOLDS
    if _CACHED_BM_THRESHOLDS is not None:
        return _CACHED_BM_THRESHOLDS
    meta_path = REPO_ROOT / "android" / "app" / "src" / "main" / "assets" / "models" / "board_master_meta.json"
    haz_th = [0.95] * NUM_HAZARDS
    ovl_th = [0.95] * NUM_TILE_OVERLAYS
    if meta_path.is_file():
        d = json.loads(meta_path.read_text(encoding="utf-8"))
        hm = d.get("hazard_thresholds", {})
        om = d.get("tile_overlay_thresholds", {})
        haz_th = [float(hm.get(name, 1.01)) for name in HAZARD_NAMES]
        ovl_th = [float(om.get(name, 1.01)) for name in TILE_OVERLAY_NAMES]
    _CACHED_BM_THRESHOLDS = (haz_th, ovl_th)
    return _CACHED_BM_THRESHOLDS


def vec_47_to_cell_dict(vec: list[float] | Any) -> dict[str, Any]:
    arr = [float(x) for x in vec]
    elem_slice = arr[SLICE_ELEMENT[0]:SLICE_ELEMENT[1]]
    var_slice = arr[SLICE_VARIANT[0]:SLICE_VARIANT[1]]
    race_slice = arr[SLICE_RACE[0]:SLICE_RACE[1]]
    haz_slice = arr[SLICE_HAZARDS[0]:SLICE_HAZARDS[1]]
    ovl_slice = arr[SLICE_TILE_OVERLAY[0]:SLICE_TILE_OVERLAY[1]]

    elem_idx = max(range(NUM_ELEMENTS), key=lambda i: elem_slice[i])
    var_idx = max(range(NUM_VARIANTS), key=lambda i: var_slice[i])
    race_idx = max(range(NUM_RACES), key=lambda i: race_slice[i])

    elem = ELEMENT_NAMES[elem_idx]
    if arr[0] < 0.35 and elem not in ("EMPTY", "UNKNOWN"):
        elem = "EMPTY"
    race = RACE_NAMES[race_idx] if race_slice[race_idx] >= 0.48 else "NONE"
    raw_var = VARIANT_NAMES[var_idx]
    variant = raw_var if raw_var in ("ENCHANTED", "WEAKENED") else "NORMAL"

    haz_th, ovl_th = _get_calibrated_bm_thresholds()
    hazards = [
        HAZARD_NAMES[i]
        for i in range(NUM_HAZARDS)
        if haz_slice[i] >= 0.9999 or haz_slice[i] >= haz_th[i]
    ]
    overlays = [
        TILE_OVERLAY_NAMES[i]
        for i in range(NUM_TILE_OVERLAYS)
        if ovl_slice[i] >= 0.9999 or ovl_slice[i] >= ovl_th[i]
    ]
    cell = make_default_cell(elem)
    cell["variant"] = variant
    cell["race"] = race
    cell["hazards"] = hazards
    cell["overlays"] = overlays
    if "PUZZLE" in overlays:
        cell["puzzle_submode"] = "NORMAL"
    if "TRAFFIC_LIGHT_MARKER" in overlays:
        cell["traffic_submode"] = "START_GO"
    return cell


def lint_and_normalize_board(ann: dict[str, Any], game: str = "tos") -> tuple[dict[str, Any], list[str], list[str]]:
    """
    Normalizes cell dictionaries (preserving `ignore_cell` and per-head `UNCERTAIN` masks, plus
    allowing `ENCHANTED / WEAKENED / UNCERTAIN` to coexist with `race != NONE`!) and validates rules
    for all 3 isolated games (`tos`, `pad0`, `pad_classic`).
    """
    out = copy.deepcopy(ann)
    errors: list[str] = []
    warnings: list[str] = []

    eff_game = str(out.get("game") or game or "tos")
    if eff_game not in ("tos", "pad0", "pad_classic"):
        eff_game = "tos"
    out["game"] = eff_game

    cols = int(out.get("cols", 6))
    rows = int(out.get("rows", 5))
    is_valid = bool(out.get("is_valid_board", True))
    cells = out.get("cells", [])
    if len(cells) != cols * rows:
        errors.append(f"单元格数量 ({len(cells)}) 与网格尺寸 {cols}x{rows} ({cols * rows}) 不一致")
        return out, errors, warnings

    if not is_valid:
        return out, errors, warnings

    if eff_game in ("pad0", "pad_classic"):
        valid_el = PAD_CLASSIC_ELEMENT_TO_IDX if eff_game == "pad_classic" else PAD0_ELEMENT_TO_IDX
        valid_fl = PAD_CLASSIC_FLAG_TO_IDX if eff_game == "pad_classic" else PAD0_FLAG_TO_IDX
        for idx, c in enumerate(cells):
            r_i, c_i = divmod(idx, cols)
            coord = f"(R{r_i + 1},C{c_i + 1})"
            c["ignore_cell"] = bool(c.get("ignore_cell", False))
            c["hazards_uncertain"] = bool(c.get("hazards_uncertain", False))
            if c["ignore_cell"]:
                continue
            elem = c.get("element", "UNKNOWN")
            if elem == "UNCERTAIN":
                elem = "UNKNOWN"
                c["element"] = "UNKNOWN"
            if elem not in valid_el:
                errors.append(f"{coord}: 非法珠色 '{elem}'")
                c["element"] = "UNKNOWN"
            raw_flags = list(c.get("hazards", [])) + list(c.get("pad_flags", []))
            norm_flags = list(dict.fromkeys(f for f in raw_flags if f in valid_fl))
            c["hazards"] = norm_flags
            c["pad_flags"] = norm_flags
        return out, errors, warnings

    out["starting_buoy_col"] = max(0, min(6, int(out.get("starting_buoy_col", 0) or 0)))
    out["buoy_uncertain"] = bool(out.get("buoy_uncertain", False))
    out["is_disguised_illusion"] = bool(out.get("is_disguised_illusion", False))
    raw_slots = list(out.get("team_slot_elements") or [])[:6]
    while len(raw_slots) < 6:
        raw_slots.append("UNKNOWN")
    out["team_slot_elements"] = [
        str(el).upper() if str(el).upper() in TEAM_SLOT_ATTR_NAMES else "UNKNOWN"
        for el in raw_slots
    ]

    puzzle_count = 0
    has_uncertain_puzzle = False
    for idx, c in enumerate(cells):
        r_i, c_i = divmod(idx, cols)
        coord = f"(R{r_i + 1},C{c_i + 1})"
        c["ignore_cell"] = bool(c.get("ignore_cell", False))
        c["hazards_uncertain"] = bool(c.get("hazards_uncertain", False))
        c["overlays_uncertain"] = bool(c.get("overlays_uncertain", False))

        if c["ignore_cell"]:
            has_uncertain_puzzle = True
            continue
        if c["overlays_uncertain"]:
            has_uncertain_puzzle = True

        elem = c.get("element", "UNKNOWN")
        if elem == "UNCERTAIN":
            elem = "UNKNOWN"
            c["element"] = "UNKNOWN"
        if elem not in ELEMENT_TO_IDX:
            errors.append(f"{coord}: 非法珠色 '{elem}'")
            c["element"] = "UNKNOWN"

        race = c.get("race", "NONE")
        if race not in RACE_TO_IDX and race != "UNCERTAIN":
            c["race"] = "NONE"
            race = "NONE"

        variant = c.get("variant", "NORMAL")
        if variant == "RACE":
            # Legacy compatibility: keep `NORMAL` in UI variant slot if a specific race is set
            variant = "NORMAL" if race != "NONE" else "NORMAL"
            c["variant"] = variant
        if variant not in ("NORMAL", "ENCHANTED", "WEAKENED", "UNCERTAIN"):
            c["variant"] = "NORMAL"
            variant = "NORMAL"

        hazards = list(dict.fromkeys(h for h in c.get("hazards", []) if h in VALID_UI_HAZARDS))
        overlays = list(dict.fromkeys(o for o in c.get("overlays", []) if o in TILE_OVERLAY_TO_IDX))
        c["hazards"] = hazards
        c["overlays"] = overlays

        if elem == "EMPTY" and (variant in ("ENCHANTED", "WEAKENED") or race not in ("NONE", "UNCERTAIN")):
            errors.append(f"{coord}: 碎裂/空洞无珠格不能同时拥有强化/弱化或种族徽章")
        if out.get("is_monochrome_space") and elem in ("WATER", "FIRE", "WOOD", "LIGHT", "DARK", "HEART"):
            if "BLACK_WHITE" not in hazards:
                c["hazards"].append("BLACK_WHITE")

        if "PUZZLE" in overlays:
            puzzle_count += 1
            if c.get("puzzle_submode", "NONE") == "NONE":
                c["puzzle_submode"] = "NORMAL"
        else:
            c["puzzle_submode"] = "NONE"

        if "TRAFFIC_LIGHT_MARKER" in overlays:
            if c.get("traffic_submode", "NONE") == "NONE":
                c["traffic_submode"] = "START_GO"
        else:
            c["traffic_submode"] = "NONE"

        if c.get("corner_mark") not in CORNER_MARK_NAMES:
            c["corner_mark"] = "NONE"

        # Fine-grained sub-state metadata (100% backward-compatible with 47/68-dim training tensors)
        if "ICE_SEALED" in hazards:
            ft = int(c.get("freeze_turns_left") or 3)
            c["freeze_turns_left"] = max(1, min(3, ft))
            if "FROZEN" in hazards:
                hazards = [h for h in hazards if h != "FROZEN"]
                c["hazards"] = hazards
        elif "FROZEN" in hazards:
            c["freeze_turns_left"] = 0
        else:
            c["freeze_turns_left"] = 0

        if "PETRIFIED" in hazards:
            pl = int(c.get("petrify_layers") or 1)
            c["petrify_layers"] = max(1, min(3, pl))
        else:
            c["petrify_layers"] = 0

        if "COAGULATED" in hazards:
            cl = int(c.get("coag_layers") or 1)
            c["coag_layers"] = max(1, min(3, cl))
        else:
            c["coag_layers"] = 0

    if puzzle_count == 1 and not has_uncertain_puzzle:
        warnings.append("整盘仅标了 1 格拼图框（官方拼图盾至少包含 2 格），若有相邻格看不清可将其标为『⊘免算』")
    return out, errors, warnings


def lint_and_normalize_strip(ann: dict[str, Any]) -> tuple[dict[str, Any], list[str], list[str]]:
    out = copy.deepcopy(ann)
    errors: list[str] = []
    warnings: list[str] = []
    out.setdefault("schema_version", 4)
    out.setdefault("is_clean_negative", False)
    out.setdefault("is_exhaustive", True)
    boxes = out.get("boxes", [])
    if out["is_clean_negative"] and any(
        not b.get("is_hard_negative") and not b.get("is_ignore_region") for b in boxes
    ):
        warnings.append("已取消『无图标纯净顶栏』勾选，因为当前存在正样本图标框")
        out["is_clean_negative"] = False

    valid_cls = set(ENEMY_ICON_V4_CLASSES) | {"HARD_NEG_MONSTER_PART", "IGNORE_UNCERTAIN_ICON"}
    norm_boxes: list[dict[str, Any]] = []
    for idx, b in enumerate(boxes):
        cls_id = b.get("class_id", "ICON_MIN_COMBO")
        is_ignore = bool(b.get("is_ignore_region", False)) or cls_id == "IGNORE_UNCERTAIN_ICON"
        is_neg = (not is_ignore) and (bool(b.get("is_hard_negative", False)) or cls_id == "HARD_NEG_MONSTER_PART")
        if is_ignore:
            cls_id = "IGNORE_UNCERTAIN_ICON"
        elif is_neg:
            cls_id = "HARD_NEG_MONSTER_PART"
        elif cls_id not in valid_cls:
            errors.append(f"框 #{idx + 1}: 未知图标类别 '{cls_id}'")
            continue

        coords = b.get("bbox_norm", [0.1, 0.1, 0.2, 0.3])
        if len(coords) != 4:
            errors.append(f"框 #{idx + 1}: 坐标格式错误")
            continue
        x1, y1, x2, y2 = [max(0.0, min(1.0, float(v))) for v in coords]
        if x2 < x1:
            x1, x2 = x2, x1
        if y2 < y1:
            y1, y2 = y2, y1
        if (x2 - x1) < 0.012 or (y2 - y1) < 0.018:
            errors.append(f"框 #{idx + 1}: 边界框过小，请拉大框选范围")

        elem_mask = [int(x) for x in b.get("elem_mask", [0, 0, 0, 0, 0, 0])[:6]]
        while len(elem_mask) < 6:
            elem_mask.append(0)
        elem_mask = [1 if v > 0 else 0 for v in elem_mask]

        has_digit = bool(b.get("has_digit", False))
        digit_uncertain = bool(b.get("digit_uncertain", False))
        digit_val = b.get("digit_value")
        if digit_val is not None and str(digit_val).strip() != "":
            try:
                digit_val = max(0, min(99, int(digit_val)))
                has_digit = True
            except ValueError:
                errors.append(f"框 #{idx + 1}: 数字角标值 '{digit_val}' 必须是 0..99 整数")
                digit_val = None
        else:
            digit_val = None
            if has_digit and not digit_uncertain and not is_ignore:
                # Auto-mark digit_uncertain instead of nagging when user leaves blurred digit blank!
                digit_uncertain = True

        op = b.get("digit_op", "NONE")
        if op not in DIGIT_OPS:
            op = "NONE"
        unit = b.get("digit_unit", "NONE")
        if unit not in DIGIT_UNITS:
            unit = "NONE"

        ui_id_raw = str(b.get("ui_id") or b.get("fine_skill_id") or "").strip()
        if ui_id_raw in DEPRECATED_UI_ID_ALIASES:
            ui_id_raw = DEPRECATED_UI_ID_ALIASES[ui_id_raw]

        race_sh = str(b.get("race_shield", "NONE") or "NONE").upper()
        if race_sh not in RACE_TO_IDX:
            r_i_raw = int(b.get("race_idx", 0) or 0)
            race_sh = RACE_NAMES[r_i_raw] if 0 <= r_i_raw < len(RACE_NAMES) else "NONE"
        allow_race_cls = (
            cls_id in ("ICON_RACE_SHIELD", "ICON_PUZZLE")
            or (cls_id == "ICON_FORBID_ALL" and ui_id_raw in ("UI_FORBID_RACE_ORB", ""))
        )
        race_idx = RACE_TO_IDX.get(race_sh, 0) if allow_race_cls else 0
        if not allow_race_cls:
            race_sh = "NONE"

        ui_id = ui_id_raw
        if ui_id not in ENEMY_ICON_UI_BY_ID:
            if cls_id == "ICON_RACE_SHIELD" and race_sh != "NONE":
                ui_id = f"RACE_SHIELD_{race_sh}"
            elif cls_id == "ICON_FORBID_ALL" and race_sh != "NONE":
                ui_id = "UI_FORBID_RACE_ORB"
            elif cls_id in ENEMY_ICON_UI_BY_ID:
                ui_id = cls_id
            else:
                ui_id = ""

        haz_sub = str(b.get("hazard_subtype", "NONE") or "NONE").upper()
        if haz_sub not in HAZARD_SUBTYPES_STRIP:
            haz_sub = "NONE"

        norm_boxes.append({
            "class_id": cls_id,
            "ui_id": ui_id,
            "fine_skill_id": ui_id or cls_id,
            "is_hard_negative": is_neg,
            "is_ignore_region": is_ignore,
            "bbox_norm": [round(x1, 5), round(y1, 5), round(x2, 5), round(y2, 5)],
            "elem_mask": elem_mask,
            "elem_uncertain": bool(b.get("elem_uncertain", False)),
            "race_shield": race_sh,
            "race_idx": race_idx,
            "hazard_subtype": haz_sub,
            "is_strict": bool(b.get("is_strict", False)),
            "is_enchanted": bool(b.get("is_enchanted", False)),
            "has_digit": has_digit,
            "digit_uncertain": digit_uncertain,
            "digit_op": op,
            "digit_value": digit_val,
            "digit_unit": unit,
        })

    out["boxes"] = norm_boxes[:12]
    if len(boxes) > 12:
        warnings.append("单屏最多保留前 12 个独立图标框 (Top-12 V4 契约)")
    return out, errors, warnings


_CACHED_RULES_V2: list[dict[str, Any]] | None = None


def _load_rules_v2() -> list[dict[str, Any]]:
    global _CACHED_RULES_V2
    if _CACHED_RULES_V2 is not None:
        return _CACHED_RULES_V2
    rules_path = REPO_ROOT / "android" / "app" / "src" / "main" / "assets" / "tos_enemy_skill_rules_v2.json"
    compiled: list[dict[str, Any]] = []
    if rules_path.is_file():
        data = json.loads(rules_path.read_text(encoding="utf-8"))
        for r in data.get("rules", []):
            pat = r.get("pattern", "")
            if not pat:
                continue
            try:
                compiled.append({
                    "id": r.get("id", ""),
                    "chipId": r.get("chipId", ""),
                    "label": r.get("label", r.get("chipId", "")),
                    "regex": re.compile(pat, re.IGNORECASE),
                })
            except re.error:
                continue
    _CACHED_RULES_V2 = compiled
    return compiled


def preview_parse_popup_lines(lines: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Live regex previewer matching active (non-greyed) OCR text lines against `tos_enemy_skill_rules_v2.json`."""
    active_text = "\n".join(
        str(ln.get("text", "")).strip()
        for ln in lines
        if not ln.get("is_greyed", False) and str(ln.get("text", "")).strip()
    )
    if not active_text:
        return []
    hits: list[dict[str, Any]] = []
    seen_chips: set[tuple[str, str]] = set()
    for r in _load_rules_v2():
        for m in r["regex"].finditer(active_text):
            matched_str = m.group(0)[:36]
            key = (r["chipId"], matched_str)
            if key not in seen_chips:
                seen_chips.add(key)
                hits.append({
                    "ruleId": r["id"],
                    "chipId": r["chipId"],
                    "matchedText": matched_str,
                })
    return hits


def get_ui_schema_bundle() -> dict[str, Any]:
    from ml.tools.v3_annotator.ref_atlas import get_visual_tips_bundle

    elem_order = ["WATER", "FIRE", "WOOD", "LIGHT", "DARK", "HEART", "HIDDEN", "EMPTY", "UNKNOWN"]
    elem_keys = {"WATER": "1", "FIRE": "2", "WOOD": "3", "LIGHT": "4", "DARK": "5", "HEART": "6", "HIDDEN": "Q"}
    var_keys = {"ENCHANTED": "E", "WEAKENED": "W", "UNCERTAIN": "U"}
    race_keys = {"GOD": "G", "DEMON": "M", "HUMAN": "H", "BEAST": "B", "DRAGON": "L", "ELF": "F", "MACHINA": "J"}
    ovl_keys = {"PUZZLE": "P"}
    race_order = [*RACE_NAMES, "UNCERTAIN"]
    orb_haz_order = [
        "BLESSED_SHIELD", "ELECTRIFIED", "WEATHERED", "FROZEN",
        "PETRIFIED", "COAGULATED", "BLOOD_DRAIN_LOCKED", "BOMB", "MUSIC_ORB",
        "LUMINOUS", "EVIL_ENERGY", "FOAM", "MAGIC_ORB", "BLOOD_THORN",
        "THORN", "PURGATORY_FIRE", "BLACK_WHITE", "QUESTION", "UNMATCHABLE",
    ]
    rare_haz_order = list(V4_ORB_RARE_EXTRA_IDS)
    haz_order = [*orb_haz_order, "ICE_SEALED", *V4_TERRAIN_EXTRA_IDS, "HIGANBANA_TERRAIN", *rare_haz_order]
    haz_keys = {"BLESSED_SHIELD": "K"}
    haz_subtypes = {"FROZEN": "FREEZE_4", "PETRIFIED": "PETRIFY_3", "COAGULATED": "COAG_3"}

    game_workflows = {
        "tos": {
            "id": "tos",
            "name": "神魔之塔",
            "badge": "68维盘面 + 6槽浮标 + 43类敌技",
            "grid_specs": ["6x5", "6x6", "6x7", "6x8"],
            "main_steps": [
                {
                    "step_no": "✂",
                    "mode": "CROP",
                    "title": "✂ 素材截取范围标定",
                    "prereq": None,
                    "desc": "前置总闸(新)：在未裁切的原画/16:9直播视频上人工锁定精准游戏画面边界（彻底去除左右侧栏并保证6列符石0切边），同一视频只需标定1次即可按此精准屏框批量抽帧送入 ⓪！",
                },
                {
                    "step_no": "⓪",
                    "mode": "RAW",
                    "title": "⓪ 原始抽帧与四区质检",
                    "prereq": None,
                    "desc": "分区总闸：检查双帧(A/B)清晰稳定无遮挡，标定敌人顶栏框、6槽队伍头像栏框、棋盘框(6×5~6×8)及可选弹窗框；放行后方可进入后续步骤。",
                },
                {
                    "step_no": "①",
                    "mode": "BOARD",
                    "title": "① 版面与队伍浮标精标",
                    "prereq": "board_unlocked",
                    "prereq_msg": "请先在「⓪ 原始抽帧与四区质检」中放行至少 1 张含『版面区』的纯净帧（未过 ⓪ 的脏数据严禁流入 ①）！",
                    "desc": "一标双训：标定 6 槽队伍头像与 #87 起动浮标 + 68 维全版面状态，确认后同时产出 #1 BoardMasterV4 与 #2 BadgeMicroV4 纯净训练集。",
                },
                {
                    "step_no": "②",
                    "mode": "STRIP",
                    "title": "② 敌技顶栏框标 (全百科128项)",
                    "prereq": "strip_unlocked",
                    "prereq_msg": "请先在「⓪ 原始抽帧与四区质检」中放行至少 1 张含『敌人与敌技区』的纯净帧（未过 ⓪ 的脏数据严禁流入 ②）！",
                    "desc": "训练 #3 EnemyIconUnifiedV4：完整覆盖百科 98 项敌技 + 7 大种族正/避消盾 + 全部特殊珠/印记及 26 项非转珠负样本图标（100% 无损原图），支持分类秒选与画布原位快选。",
                },
            ],
            "special_tabs": [
                {
                    "mode": "CLUSTER",
                    "title": "专项A：同款珠聚类批量速刷",
                    "prereq": "board_unlocked",
                    "prereq_msg": "前置条件未满足：必须先通过「⓪ 原始抽帧与四区质检」放行纯净盘面！专项区严禁加载未过 ⓪ 的历史未检切片。",
                    "spec": {
                        "what": "从已通过『⓪ 原始抽帧质检 (crop_verified=1)』的纯净神魔盘面中提取单颗 64×64 符石切片，按视觉外观聚成相似簇，支持集中核验『7大种族圆章』『特殊符石状态』『6类右上角印记』。",
                        "purpose": "作为『① 版面与队伍浮标精标』的批量加速器——适合同一视频波次出现几十颗同款种族珠或电击/加护/印记珠时，一次拉框批量回写回原盘格子（注：批刷回写后仍须在 ① 整盘确认放行才会签发 label_verified=1 证书）。",
                        "gate": "硬性前置门禁：100% 仅索引当前游戏下已通过 ⓪ (crop_verified=1 且未剔除) 的盘面格，彻底隔绝未裁切质检的脏数据！",
                        "method": "1) 选择左侧聚类目标（种族圆章 / 特殊状态 / 角标印记）或点击『🔄 从已过⓪盘面刷新聚类』；2) 在中间缩略图墙按住鼠标左键拉框多选同款符石；3) 点击上方对应高清图标按钮一键批量赋标并回写原盘。",
                    },
                },
                {
                    "mode": "POPUP",
                    "title": "专项B：敌技弹窗 AI 识字与解盾核验",
                    "prereq": "popup_unlocked",
                    "prereq_msg": "前置条件未满足：请先在「⓪ 原始抽帧与四区质检」中勾选『☑ 保留长按敌技弹窗』并放行至少 1 张弹窗帧！",
                    "spec": {
                        "what": "核验长按敌人弹出的暗色敌技说明弹窗：由端侧同款 PP-OCRv5 Mobile (det+rec) 自动提取技能标题与正文行、自动识别暗灰被无视词条，并实时联动 TosEnemySkillParserV2 预览生成的解盾胶囊。",
                        "purpose": "绝不需要手工打字重训 OCR 模型！本专项仅用于零手打快速核对『新关卡敌技文案 → 解盾规则引擎』是否 100% 命中、灰字无视过滤是否准确，确认后归入敌技规则黄金回归库 (popup_ocr_gold.json)。",
                        "gate": "硬性前置门禁：仅加载在 ⓪ 中人工确认弹窗框清晰完整并放行 (crop_verified=1) 的纯净弹窗帧。",
                        "method": "1) 打开即由 AI 自动填好全部技能文字与解盾胶囊（也可点『⚡ AI 重新识字』一键刷新）；2) 肉眼核对右侧解盾胶囊是否齐全；3) 点击任意行上的『生效白字 / ⊘已无视灰字』切换状态，或点『✕』删掉无关噪点行；4) 按 Enter 确认归档。",
                    },
                },
            ],
        },
        "pad0": {
            "id": "pad0",
            "name": "智龙迷城 0",
            "badge": "21维专属盘面 (横竖屏 5×4 / 6×5 / 7×6)",
            "grid_specs": ["6x5", "7x6", "5x4"],
            "main_steps": [
                {
                    "step_no": "✂",
                    "mode": "CROP",
                    "title": "✂ 素材截取范围标定",
                    "prereq": None,
                    "desc": "前置总闸(新)：在未裁切的原画/横竖屏视频上人工锁定 P&D 0 完整游戏画面范围（去除黑边或直播侧栏），同一视频标定1次即可精准抽帧送入 ⓪！",
                },
                {
                    "step_no": "⓪",
                    "mode": "RAW",
                    "title": "⓪ 原始抽帧与版面质检",
                    "prereq": None,
                    "desc": "分区总闸：检查 P&D 0 横屏/竖屏双帧(A/B)清晰无拖影，对齐 5×4 / 6×5 / 7×6 棋盘网格框并放行 (crop_verified=1)。",
                },
                {
                    "step_no": "①",
                    "mode": "BOARD",
                    "title": "① P&D 0 版面双帧精标 (21维)",
                    "prereq": "board_unlocked",
                    "prereq_msg": "请先在「⓪ 原始抽帧与版面质检」中放行至少 1 张智龙迷城 0 纯净帧，方可解锁 ① 版面精标！",
                    "desc": "训练 #4 Pad0BoardNetV1：使用 P&D 0 专属 12 类宝珠底色（含邪魔/毒/猛毒/爆弹）+ 8 类状态（强化+/弱化-/锁定/暗闇/云/封条/轮盘）高清图卡精标。",
                },
            ],
            "special_tabs": [
                {
                    "mode": "CLUSTER",
                    "title": "专项A：P&D 0 特殊珠态与轮盘批量速刷",
                    "prereq": "board_unlocked",
                    "prereq_msg": "前置条件未满足：请先在智龙迷城 0 的「⓪ 原始抽帧与版面质检」中放行至少 1 张纯净盘面帧！",
                    "spec": {
                        "what": "从已通过 P&D 0『⓪ 原始抽帧质检 (crop_verified=1)』的纯净盘面中，聚合双帧闪烁格（轮盘 ROULETTE / 强化闪光）与特殊障碍珠（邪魔/毒/猛毒/爆弹/锁定/暗闇/云/封条）单格切片。",
                        "purpose": "快速批量核验并回写 P&D 0 稀有障碍状态，提升 #4 Pad0BoardNetV1 在轮盘位与复合障碍格上的召回率（回写后仍须在 ① 整盘确认签发训练证书）。",
                        "gate": "硬性前置门禁：100% 仅抽取已通过 P&D 0 步骤 ⓪ (crop_verified=1) 的纯净盘面，零脏数据混入。",
                        "method": "1) 点击『🔄 从已过⓪盘面刷新聚类』提取当前已放行盘面的候选特殊格；2) 鼠标左键拉框多选同款宝珠切片；3) 点击顶部 P&D 0 状态图标按钮一键批量回写原盘。",
                    },
                },
            ],
        },
        "pad_classic": {
            "id": "pad_classic",
            "name": "经典智龙迷城",
            "badge": "25维专属盘面 (含超暗闇 / 钉珠 / 枝豆 / 禁消×)",
            "grid_specs": ["6x5", "7x6", "5x4"],
            "main_steps": [
                {
                    "step_no": "✂",
                    "mode": "CROP",
                    "title": "✂ 素材截取范围标定",
                    "prereq": None,
                    "desc": "前置总闸(新)：在未裁切的 16:9 日服/港台实况视频或截图上人工锁定经典 P&D 完整游戏画面边界（彻底消除左右直播侧栏偏切），标定1次即可精准抽帧送入 ⓪！",
                },
                {
                    "step_no": "⓪",
                    "mode": "RAW",
                    "title": "⓪ 原始抽帧与版面质检",
                    "prereq": None,
                    "desc": "分区总闸：检查经典 P&D 双帧(A/B)清晰无攻击特效遮挡，对齐 5×4 / 6×5 / 7×6 棋盘网格框并放行 (crop_verified=1)。",
                },
                {
                    "step_no": "①",
                    "mode": "BOARD",
                    "title": "① 经典 P&D 版面双帧精标 (25维)",
                    "prereq": "board_unlocked",
                    "prereq_msg": "请先在「⓪ 原始抽帧与版面质检」中放行至少 1 张经典智龙迷城纯净帧，方可解锁 ① 版面精标！",
                    "desc": "训练 #5 PadClassicBoardNetV1：使用经典 P&D 专属 12 类宝珠底色 + 12 类完整觉醒/敌技状态（含超暗闇墨镜/钉珠/枝豆/禁消红×）高清图卡精标。",
                },
            ],
            "special_tabs": [
                {
                    "mode": "CLUSTER",
                    "title": "专项A：经典 P&D 超暗闇/钉珠/枝豆/禁消速刷",
                    "prereq": "board_unlocked",
                    "prereq_msg": "前置条件未满足：请先在经典智龙迷城的「⓪ 原始抽帧与版面质检」中放行至少 1 张纯净盘面帧！",
                    "spec": {
                        "what": "从已通过经典 P&D『⓪ 原始抽帧质检 (crop_verified=1)』的纯净盘面中，聚合经典版独有高频难例（超暗闇墨镜、钉珠 Nail、枝豆 Combo珠、禁消红×、锁定、轮盘、云、封条）单格切片。",
                        "purpose": "集中批量核验经典 P&D 细微角标状态并回写原盘，强化 #5 PadClassicBoardNetV1 25 维稀有机制识别精度（回写后仍须在 ① 整盘确认签发训练证书）。",
                        "gate": "硬性前置门禁：100% 仅抽取已通过经典 P&D 步骤 ⓪ (crop_verified=1) 的纯净盘面，零脏数据混入。",
                        "method": "1) 点击『🔄 从已过⓪盘面刷新聚类』提取当前已放行盘面的候选特殊格；2) 鼠标左键拉框多选同款宝珠切片；3) 点击顶部经典 P&D 状态图标按钮一键批量回写原盘。",
                    },
                },
            ],
        },
    }

    return {
        "games": [
            {"id": "tos", "zh": "神魔之塔", "sub": "68维+浮标+43敌技"},
            {"id": "pad0", "zh": "智龙迷城 0", "sub": "21维专属盘面"},
            {"id": "pad_classic", "zh": "经典智龙迷城", "sub": "25维专属盘面"},
        ],
        "game_workflows": game_workflows,
        "team_slot_attrs": TEAM_SLOT_ATTR_NAMES,
        "elements": [{"id": k, "zh": ELEMENT_LABELS_ZH[k], "key": elem_keys.get(k, "")} for k in elem_order],
        "pad_elements": [{"id": k, "zh": PAD_ELEMENT_LABELS_ZH.get(k, k)} for k in PAD0_ELEMENT_NAMES],
        "pad0_flags": [{"id": k, "zh": PAD_FLAG_LABELS_ZH.get(k, k)} for k in PAD0_FLAG_NAMES],
        "pad_classic_flags": [{"id": k, "zh": PAD_FLAG_LABELS_ZH.get(k, k)} for k in PAD_CLASSIC_FLAG_NAMES],
        "variants": [{**opt, "key": var_keys.get(opt["id"], "")} for opt in UI_VARIANT_OPTIONS],
        "races": [{"id": k, "zh": RACE_LABELS_ZH[k], "key": race_keys.get(k, "")} for k in race_order],
        "tos_orb_hazards": [
            {"id": k, "zh": HAZARD_LABELS_ZH[k], "key": haz_keys.get(k, ""), "subtype_kind": haz_subtypes.get(k, "")}
            for k in orb_haz_order
        ],
        "tos_rare_hazards": [{"id": k, "zh": HAZARD_LABELS_ZH[k], "key": ""} for k in rare_haz_order],
        "tos_terrains": TOS_UNIFIED_TERRAIN_CARDS,
        "hazards": [{"id": k, "zh": HAZARD_LABELS_ZH[k], "key": haz_keys.get(k, "")} for k in haz_order],
        "overlays": [{"id": k, "zh": OVERLAY_LABELS_ZH[k], "key": ovl_keys.get(k, "")} for k in TILE_OVERLAY_NAMES],
        "puzzle_submodes": PUZZLE_SUBMODES,
        "traffic_submodes": TRAFFIC_SUBMODES,
        "corner_marks": [{"id": k, "zh": CORNER_MARK_LABELS_ZH[k], "key": ""} for k in CORNER_MARK_NAMES],
        "enemy_icons_v3": ENEMY_ICON_V4_CATALOG,
        "enemy_icons_v4": ENEMY_ICON_V4_CATALOG,
        "enemy_icon_categories": ENEMY_ICON_UI_CATEGORIES,
        "enemy_icons_ui": ENEMY_ICON_UI_CATALOG,
        "digit_ops": DIGIT_OPS,
        "digit_units": DIGIT_UNITS,
        "visual_tips": get_visual_tips_bundle(),
    }
