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

EXTRA_UI_HAZARD_IDS = list(EXTRA_STATE_NAMES_V4)
ALL_UI_HAZARD_NAMES = list(dict.fromkeys([*HAZARD_NAMES, *EXTRA_UI_HAZARD_IDS]))
VALID_UI_HAZARDS = set(ALL_UI_HAZARD_NAMES)

HAZARD_LABELS_ZH = {
    "BLESSED_SHIELD": "加护白盾",
    "ELECTRIFIED": "电击",
    "WEATHERED": "风化",
    "FROZEN": "冻结(待冻)",
    "ICE_SEALED": "冰封(紫晶)",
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
    "PUZZLE": "普通拼图",
    "STORM": "暴风(禁入)",
    "SHATTERED": "碎裂(禁消)",
    "BURNING_TILE": "燃烧(碰伤)",
    "SCORCHING_TILE": "灼热(消伤)",
    "END_FORBIDDEN_BLOODBATH": "血浴(禁停)",
    "BLACK_HOLE": "黑洞(禁停)",
    "TRAFFIC_LIGHT_MARKER": "起结漩涡",
}

TOS_UNIFIED_TERRAIN_CARDS: list[dict[str, Any]] = [
    # 4 Direct Puzzle Submode Cards (zero `<select>` dropdowns!)
    {"id": "PUZZLE_NORMAL", "zh": "普通拼图", "key": "P", "kind": "PUZZLE_SUB", "submode": "NORMAL"},
    {"id": "PUZZLE_STRICT", "zh": "严格拼图(限)", "key": "", "kind": "PUZZLE_SUB", "submode": "STRICT"},
    {"id": "PUZZLE_DUAL_1", "zh": "双拼图①", "key": "", "kind": "PUZZLE_SUB", "submode": "DUAL_1"},
    {"id": "PUZZLE_DUAL_2", "zh": "双拼图②", "key": "", "kind": "PUZZLE_SUB", "submode": "DUAL_2"},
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
    {"id": "ICON_THREE_ELEMENTS", "zh": "二/三/四属盾", "py": "ssd esd threeelem", "elem": False, "digit": True},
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
    {"id": "ICON_ELEM_BURST", "zh": "元素暴劫计", "py": "ysbj burst", "elem": True, "digit": True},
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

        norm_boxes.append({
            "class_id": cls_id,
            "is_hard_negative": is_neg,
            "is_ignore_region": is_ignore,
            "bbox_norm": [round(x1, 5), round(y1, 5), round(x2, 5), round(y2, 5)],
            "elem_mask": elem_mask,
            "elem_uncertain": bool(b.get("elem_uncertain", False)),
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
        "BLESSED_SHIELD", "ELECTRIFIED", "WEATHERED", "FROZEN", "ICE_SEALED",
        "PETRIFIED", "COAGULATED", "BLOOD_DRAIN_LOCKED", "BOMB", "MUSIC_ORB",
        "LUMINOUS", "EVIL_ENERGY", "FOAM", "MAGIC_ORB", "BLOOD_THORN",
        "THORN", "PURGATORY_FIRE", "BLACK_WHITE", "QUESTION",
    ]
    rare_haz_order = list(V4_ORB_RARE_EXTRA_IDS)
    haz_order = [*orb_haz_order, *V4_TERRAIN_EXTRA_IDS, *rare_haz_order]
    haz_keys = {"BLESSED_SHIELD": "K"}

    game_workflows = {
        "tos": {
            "id": "tos",
            "name": "神魔之塔",
            "badge": "68维盘面 + 6槽浮标 + 43类敌技",
            "grid_specs": ["6x5", "6x6", "6x7", "6x8"],
            "main_steps": [
                {
                    "step_no": "⓪",
                    "mode": "RAW",
                    "title": "⓪ 原始抽帧与四区质检",
                    "prereq": None,
                    "desc": "前置总闸：检查双帧(A/B)清晰稳定无遮挡，标定敌人顶栏框、6槽队伍头像栏框、棋盘框(6×5~6×8)及可选弹窗框；放行后方可进入后续步骤。",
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
                    "title": "② 敌技顶栏框标 (43类)",
                    "prereq": "strip_unlocked",
                    "prereq_msg": "请先在「⓪ 原始抽帧与四区质检」中放行至少 1 张含『敌人与敌技区』的纯净帧（未过 ⓪ 的脏数据严禁流入 ②）！",
                    "desc": "训练 #3 EnemyIconUnifiedV4：在已过 ⓪ 的 768×448 纯净顶栏上框定 43 类敌技图标、6 属性掩码、严格/强化位、0..99 数字及硬负样本。",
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
                    "step_no": "⓪",
                    "mode": "RAW",
                    "title": "⓪ 原始抽帧与版面质检",
                    "prereq": None,
                    "desc": "前置总闸：检查 P&D 0 横屏/竖屏双帧(A/B)清晰无拖影，对齐 5×4 / 6×5 / 7×6 棋盘网格框并放行 (crop_verified=1)。",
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
                    "step_no": "⓪",
                    "mode": "RAW",
                    "title": "⓪ 原始抽帧与版面质检",
                    "prereq": None,
                    "desc": "前置总闸：检查经典 P&D 双帧(A/B)清晰无攻击特效遮挡，对齐 5×4 / 6×5 / 7×6 棋盘网格框并放行 (crop_verified=1)。",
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
        "tos_orb_hazards": [{"id": k, "zh": HAZARD_LABELS_ZH[k], "key": haz_keys.get(k, "")} for k in orb_haz_order],
        "tos_rare_hazards": [{"id": k, "zh": HAZARD_LABELS_ZH[k], "key": ""} for k in rare_haz_order],
        "tos_terrains": TOS_UNIFIED_TERRAIN_CARDS,
        "hazards": [{"id": k, "zh": HAZARD_LABELS_ZH[k], "key": haz_keys.get(k, "")} for k in haz_order],
        "overlays": [{"id": k, "zh": OVERLAY_LABELS_ZH[k], "key": ovl_keys.get(k, "")} for k in TILE_OVERLAY_NAMES],
        "puzzle_submodes": PUZZLE_SUBMODES,
        "traffic_submodes": TRAFFIC_SUBMODES,
        "corner_marks": [{"id": k, "zh": CORNER_MARK_LABELS_ZH[k], "key": ""} for k in CORNER_MARK_NAMES],
        "enemy_icons_v3": ENEMY_ICON_V4_CATALOG,
        "enemy_icons_v4": ENEMY_ICON_V4_CATALOG,
        "digit_ops": DIGIT_OPS,
        "digit_units": DIGIT_UNITS,
        "visual_tips": get_visual_tips_bundle(),
    }
