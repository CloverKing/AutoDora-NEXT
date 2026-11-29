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
    ELEMENT_NAMES,
    ELEMENT_TO_IDX,
    HAZARD_NAMES,
    HAZARD_TO_IDX,
    NUM_ELEMENTS,
    NUM_HAZARDS,
    NUM_IS_RUNE,
    NUM_RACES,
    NUM_TILE_OVERLAYS,
    NUM_VARIANTS,
    OUTPUT_DIM,
    RACE_NAMES,
    RACE_TO_IDX,
    SLICE_ELEMENT,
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

REPO_ROOT = Path(__file__).resolve().parents[3]

ELEMENT_LABELS_ZH = {
    "WATER": "水",
    "FIRE": "火",
    "WOOD": "木",
    "LIGHT": "光",
    "DARK": "暗",
    "HEART": "心",
    "HIDDEN": "隐藏",
    "EMPTY": "空洞",
    "UNKNOWN": "⊘底色看不清(免算)",
}

# UI decouples Variant (`NORMAL / ENCHANTED / WEAKENED / UNCERTAIN`) from Race so
# "Enchanted God Orb" and "Uncertain-Variant God Orb" can both be represented cleanly!
UI_VARIANT_OPTIONS = [
    {"id": "NORMAL", "zh": "普通"},
    {"id": "ENCHANTED", "zh": "强化(+)"},
    {"id": "WEAKENED", "zh": "弱化(-)"},
    {"id": "UNCERTAIN", "zh": "⊘变体看不清(免算)"},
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
    "UNCERTAIN": "⊘种族看不清(免算)",
}

EXTRA_UI_HAZARD_IDS = ["BLESSED_SHIELD", "MUSIC_ORB"]
ALL_UI_HAZARD_NAMES = [*HAZARD_NAMES, *EXTRA_UI_HAZARD_IDS]
VALID_UI_HAZARDS = set(ALL_UI_HAZARD_NAMES)

HAZARD_LABELS_ZH = {
    "BLESSED_SHIELD": "加护盾珠",
    "WEATHERED": "风化",
    "ELECTRIFIED": "电击",
    "FROZEN": "冻结",
    "ICE_SEALED": "冰封",
    "BLOOD_DRAIN_LOCKED": "化血/锁定",
    "PETRIFIED": "石化",
    "BOMB": "爆破炸弹",
    "QUESTION": "问号(?)",
    "BLACK_WHITE": "黑白灰度",
    "PURGATORY_FIRE": "炼狱之火",
    "EVIL_ENERGY": "邪恶能量",
    "THORN": "荆棘/钢线",
    "COAGULATED": "凝结",
    "FOAM": "泡沫",
    "LUMINOUS": "流光",
    "MAGIC_ORB": "魔力",
    "BLOOD_THORN": "刺血",
    "MUSIC_ORB": "音乐音符",
}

OVERLAY_LABELS_ZH = {
    "PUZZLE": "拼图框",
    "STORM": "暴风",
    "SHATTERED": "碎裂",
    "BURNING_TILE": "燃烧地形",
    "SCORCHING_TILE": "灼热地形",
    "END_FORBIDDEN_BLOODBATH": "血浴地形",
    "BLACK_HOLE": "黑洞地形",
    "TRAFFIC_LIGHT_MARKER": "起结漩涡",
}

PUZZLE_SUBMODES = ["NONE", "NORMAL", "STRICT", "DUAL_1", "DUAL_2"]
TRAFFIC_SUBMODES = ["NONE", "START_GO", "END_STOP", "BOTH"]
CORNER_MARK_NAMES = ["NONE", "VOID_MARK", "POWER_MARK", "CHASE", "GAZE", "SCORCH_MARK", "WEATHER_OMEN", "UNCERTAIN"]
CORNER_MARK_LABELS_ZH = {
    "NONE": "无印记",
    "VOID_MARK": "虚之印记",
    "POWER_MARK": "力的印记",
    "CHASE": "淡化/追击印",
    "GAZE": "净化/凝视印",
    "SCORCH_MARK": "消炎/灼热印",
    "WEATHER_OMEN": "除雷/风化印",
    "UNCERTAIN": "⊘印记看不清(免算)",
}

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
        "schema_version": 3,
        "is_valid_board": bool(is_valid_board),
        "cols": int(cols),
        "rows": int(rows),
        "grid_box_norm": [0.0, 0.0, 1.0, 1.0],
        "is_dimmed_board": False,
        "is_monochrome_space": False,
        "starting_buoy_col": 0,
        "starting_buoy_element": "NONE",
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


def lint_and_normalize_board(ann: dict[str, Any]) -> tuple[dict[str, Any], list[str], list[str]]:
    """
    Normalizes cell dictionaries (preserving `ignore_cell` and per-head `UNCERTAIN` masks, plus
    allowing `ENCHANTED / WEAKENED / UNCERTAIN` to coexist with `race != NONE`!) and validates rules.
    """
    out = copy.deepcopy(ann)
    errors: list[str] = []
    warnings: list[str] = []

    cols = int(out.get("cols", 6))
    rows = int(out.get("rows", 5))
    is_valid = bool(out.get("is_valid_board", True))
    cells = out.get("cells", [])
    if len(cells) != cols * rows:
        errors.append(f"单元格数量 ({len(cells)}) 与网格尺寸 {cols}x{rows} ({cols * rows}) 不一致")
        return out, errors, warnings

    if not is_valid:
        return out, errors, warnings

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
    out.setdefault("schema_version", 3)
    out.setdefault("is_clean_negative", False)
    boxes = out.get("boxes", [])
    if out["is_clean_negative"] and any(
        not b.get("is_hard_negative") and not b.get("is_ignore_region") for b in boxes
    ):
        warnings.append("已取消『无图标纯净顶栏』勾选，因为当前存在正样本图标框")
        out["is_clean_negative"] = False

    valid_cls = set(ENEMY_ICON_V3_CLASSES) | {"HARD_NEG_MONSTER_PART", "IGNORE_UNCERTAIN_ICON"}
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

    out["boxes"] = norm_boxes[:8]
    if len(boxes) > 8:
        warnings.append("单屏最多保留前 8 个独立图标框 (Top-8 契约)")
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
    haz_order = ["BLESSED_SHIELD", *HAZARD_NAMES, "MUSIC_ORB"]
    haz_keys = {"BLESSED_SHIELD": "K"}
    return {
        "elements": [{"id": k, "zh": ELEMENT_LABELS_ZH[k], "key": elem_keys.get(k, "")} for k in elem_order],
        "variants": [{**opt, "key": var_keys.get(opt["id"], "")} for opt in UI_VARIANT_OPTIONS],
        "races": [{"id": k, "zh": RACE_LABELS_ZH[k], "key": race_keys.get(k, "")} for k in race_order],
        "hazards": [{"id": k, "zh": HAZARD_LABELS_ZH[k], "key": haz_keys.get(k, "")} for k in haz_order],
        "overlays": [{"id": k, "zh": OVERLAY_LABELS_ZH[k], "key": ovl_keys.get(k, "")} for k in TILE_OVERLAY_NAMES],
        "puzzle_submodes": PUZZLE_SUBMODES,
        "traffic_submodes": TRAFFIC_SUBMODES,
        "corner_marks": [{"id": k, "zh": CORNER_MARK_LABELS_ZH[k], "key": ""} for k in CORNER_MARK_NAMES],
        "enemy_icons_v3": ENEMY_ICON_V3_CATALOG,
        "digit_ops": DIGIT_OPS,
        "digit_units": DIGIT_UNITS,
        "visual_tips": get_visual_tips_bundle(),
    }
