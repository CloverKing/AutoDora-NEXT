#!/usr/bin/env python3
"""
AutoDora-NEXT `#1 BoardMasterV4` 68-Dim + `#87` TeamBar Rapid Gap Annotator (`http://127.0.0.1:8769`)
====================================================================================================
Ultra-fast local web annotation workbench tailored to rapidly fill the remaining real-domain gaps
inside `ml/datasets/phase4_v4/boards_6x5_pure_real_v4_{train,val}.npz`:

  - Serves exact `frame_a` / `frame_b` (`384x320`) + `team_bar_a` / `team_bar_b` (`384x72`)
    directly from the pure-real V4 NPZ packs (plus dimmed-frame rescue from SQLite Corpus Lake
    for `miasma_terrain` / `member_starting_buoy` / `member_buoy_r2`, plus optional phone
    screenshot upload!).
  - Organized into 12 curated gap topic tabs with auto-selected brush, drag-to-paint cells,
    `Space` Frame A/B flicker toggle, `0-6` Member Starting Buoy shortcuts, and atomic JSON
    persistence (`ml/datasets/phase4_v4/v4_manual_gap_annotations.json`).
  - One-click `[⚡ 合入纯真实 V4 数据集]` patches `boards_6x5_pure_real_v4_{train,val}.npz` in-place
    (preserving strict video-level zero-leakage) and refreshes `pure_real_v4_dataset_audit.json`.
"""

from __future__ import annotations

import argparse
import base64
from collections import Counter, defaultdict
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
from pathlib import Path
import sqlite3
import sys
import threading
import time
from typing import Any
from urllib.parse import parse_qs, urlparse

import numpy as np
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from ml.schema import (  # noqa: E402
    CORNER_MARK_NAMES_V4,
    CORNER_MARK_TO_IDX_V4,
    ELEMENT_NAMES,
    EXTRA_STATE_NAMES_V4,
    EXTRA_STATE_TO_IDX_V4,
    HAZARD_NAMES,
    HAZARD_TO_IDX,
    NUM_CORNER_MARKS_V4,
    NUM_EXTRA_STATES_V4,
    NUM_HAZARDS,
    NUM_TILE_OVERLAYS,
    OUTPUT_DIM_V4,
    RACE_NAMES,
    SLICE_CORNER_MARKS_V4,
    SLICE_ELEMENT,
    SLICE_EXTRA_STATES_V4,
    SLICE_HAZARDS,
    SLICE_IS_RUNE,
    SLICE_RACE,
    SLICE_TILE_OVERLAY,
    SLICE_VARIANT,
    TEAM_BAR_BOTTOM_CELL_RATIO,
    TEAM_BAR_BUOY_NAMES,
    TEAM_BAR_H,
    TEAM_BAR_TOP_CELL_RATIO,
    TEAM_BAR_W,
    TILE_OVERLAY_NAMES,
    TILE_OVERLAY_TO_IDX,
    VARIANT_NAMES,
)
from ml.tools.build_tos_board_v4_pure_real_dataset import (  # noqa: E402
    _load_query_tag_map,
    _resolve_asset_path,
    crop_clean_team_bar,
)
from ml.tools.extract_tos_dataset import detect_tos_board  # noqa: E402
from ml.tools.v3_annotator.ref_atlas import ReferenceIconAtlas, VISUAL_TIPS_BY_KEY  # noqa: E402

OUT_V4_DIR = REPO_ROOT / "ml" / "datasets" / "phase4_v4"
ANNOT_PATH = OUT_V4_DIR / "v4_manual_gap_annotations.json"
AUDIT_PATH = OUT_V4_DIR / "pure_real_v4_dataset_audit.json"
SQLITE_PATH = REPO_ROOT / "backups" / "corpus_lake" / "tos" / "corpus_registry.sqlite"
UPLOAD_CACHE_DIR = OUT_V4_DIR / "manual_phone_uploads"
ENC_DIR = REPO_ROOT / "backups" / "tos_encyclopedia"
ENC_SKILLS_DIR = ENC_DIR / "enemy_skills"
ENC_STATUS_DIR = ENC_DIR / "runestone_statuses_clean"

# Visual reference source mapping for ALL 31 brushes:
#   - `atlas`: `(group, key)` in `v3_annotator.ref_atlas` (real 112x112 complete orb/tile!)
#   - `skill`: `skill_XXX` in `backups/tos_encyclopedia/enemy_skills/` (88x88 official icon + real board slide_1!)
#   - `status`: `status_XX` in `backups/tos_encyclopedia/runestone_statuses_clean/` (140x140 orb_0 + card_0!)
#   - `tip`: concise visual identification cue for the annotator
BRUSH_REF_MAP: dict[str, dict[str, Any]] = {
    "EXTRA:BLESSED_SHIELD":      {"atlas": ("HAZARD", "BLESSED_SHIELD"), "status": "status_06", "tip": VISUAL_TIPS_BY_KEY["HAZARD:BLESSED_SHIELD"]},
    "EXTRA:MUSIC_ORB":           {"atlas": ("HAZARD", "MUSIC_ORB"), "status": "status_10", "tip": VISUAL_TIPS_BY_KEY["HAZARD:MUSIC_ORB"]},
    "EXTRA:STICKY_CORROSION":    {"skill": "skill_026", "tip": "黏腐/轨迹腐蚀(#26)：珠体表面覆盖黏稠紫黑/暗绿腐蚀液块，手指触碰该格立即停止移动！"},
    "EXTRA:MIASMA":              {"skill": "skill_027", "tip": "瘴气地形(#27)：珠体表面漂浮翠绿/毒绿孢子烟雾颗粒（见右侧官方白框示例），经过累积瘴气%！"},
    "EXTRA:CHAR_ORB_TERRAIN":    {"skill": "skill_054", "skill_alt": "skill_078", "tip": "角色符石地形(#54/#78)：格位带有亮金色/青色人物地形边框（停放/通行地形），须用角色珠进入或停留！"},
    "EXTRA:LIGHT_PRISON":        {"skill": "skill_041", "tip": "连环光牢(#41)：整行或整列射出耀眼青白/洋红直线激光束贯穿符石，触碰即停（按 Space 闪烁看光束）！"},
    "EXTRA:BARRIER_TERRAIN":     {"skill": "skill_044", "tip": "结界地形(#44)：多格棋盘笼罩半透明蓝紫/暗色结界光膜边框，结界内仅限首批消除！"},
    "EXTRA:TIME_REDUCE_TERRAIN": {"skill": "skill_053", "tip": "缩时地形(#53)：格位底层或珠面呈现暗紫/橙色沙漏时钟波纹，经过会扣减转珠时间！"},
    "EXTRA:MUD_SWAMP":           {"skill": "skill_080", "tip": "泥沼地形(#80)：格位被深棕暗褐黏稠泥浆/气泡沼泽覆盖，触碰缩时并令成员无法攻击！"},
    "EXTRA:BOARD_STARTING_BUOY": {"skill": "skill_087", "buoy_demo": True, "tip": "盘面起动浮标(#87)：单颗符石正上方悬浮发光青白/金黄菱形浮标（按 Space 见上下浮动光效）！"},
    "EXTRA:CORRODED":            {"skill": "skill_043", "tip": "腐化符石(#43)：暗黑紫红裂痕腐化珠态（区别于普通暗珠与黏腐地形）！"},
    "EXTRA:WITHERED_VINE":       {"skill": "skill_091", "tip": "枯藤符石：珠体缠绕干枯棕褐藤蔓（区别于带铁刺的荆棘珠）！"},
    "EXTRA:SLEEP":               {"skill": "skill_048", "tip": "睡眠符石：珠面带半透明催眠气泡 / Zzz 沉睡徽记！"},
    "EXTRA:FLAME_TERRAIN":       {"skill": "skill_029", "tip": "火焰地形(#29)：指定停手终点格燃烧金色火焰圆环（须停在该格结束转珠）！"},
    "MARK:POWER_MARK":           {"atlas": ("MARK", "POWER_MARK"), "skill": "skill_019", "tip": VISUAL_TIPS_BY_KEY["MARK:POWER_MARK"]},
    "MARK:VOID_MARK":            {"atlas": ("MARK", "VOID_MARK"), "status": "status_16", "tip": VISUAL_TIPS_BY_KEY["MARK:VOID_MARK"]},
    "MARK:CHASE":                {"atlas": ("MARK", "CHASE"), "skill": "skill_069", "status": "status_14", "tip": VISUAL_TIPS_BY_KEY["MARK:CHASE"]},
    "MARK:GAZE":                 {"atlas": ("MARK", "GAZE"), "skill": "skill_068", "status": "status_15", "tip": VISUAL_TIPS_BY_KEY["MARK:GAZE"]},
    "MARK:SCORCH_MARK":          {"atlas": ("MARK", "SCORCH_MARK"), "status": "status_18", "tip": VISUAL_TIPS_BY_KEY["MARK:SCORCH_MARK"]},
    "MARK:WEATHER_OMEN":         {"atlas": ("MARK", "WEATHER_OMEN"), "skill": "skill_072", "status": "status_19", "tip": VISUAL_TIPS_BY_KEY["MARK:WEATHER_OMEN"]},
    "HAZ:FOAM":                  {"atlas": ("HAZARD", "FOAM"), "status": "status_13", "tip": VISUAL_TIPS_BY_KEY["HAZARD:FOAM"]},
    "HAZ:THORN":                 {"atlas": ("HAZARD", "THORN"), "tip": VISUAL_TIPS_BY_KEY["HAZARD:THORN"]},
    "HAZ:PETRIFIED":             {"atlas": ("HAZARD", "PETRIFIED"), "status": "status_04", "tip": VISUAL_TIPS_BY_KEY["HAZARD:PETRIFIED"]},
    "HAZ:COAGULATED":            {"atlas": ("HAZARD", "COAGULATED"), "status": "status_05", "tip": VISUAL_TIPS_BY_KEY["HAZARD:COAGULATED"]},
    "HAZ:LUMINOUS":              {"atlas": ("HAZARD", "LUMINOUS"), "status": "status_11", "tip": VISUAL_TIPS_BY_KEY["HAZARD:LUMINOUS"]},
    "HAZ:WEATHERED":             {"atlas": ("HAZARD", "WEATHERED"), "status": "status_02", "tip": VISUAL_TIPS_BY_KEY["HAZARD:WEATHERED"]},
    "OVL:STORM":                 {"atlas": ("OVERLAY", "STORM"), "skill": "skill_036", "tip": VISUAL_TIPS_BY_KEY["OVERLAY:STORM"]},
    "OVL:PUZZLE":                {"atlas": ("OVERLAY", "PUZZLE"), "skill": "skill_001", "tip": VISUAL_TIPS_BY_KEY["OVERLAY:PUZZLE"]},
    "OVL:SHATTERED":             {"atlas": ("OVERLAY", "SHATTERED"), "skill": "skill_035", "tip": VISUAL_TIPS_BY_KEY["OVERLAY:SHATTERED"]},
    "OVL:BURNING_TILE":          {"atlas": ("OVERLAY", "BURNING_TILE"), "skill": "skill_025", "tip": VISUAL_TIPS_BY_KEY["OVERLAY:BURNING_TILE"]},
    "OVL:END_FORBIDDEN_BLOODBATH": {"atlas": ("OVERLAY", "END_FORBIDDEN_BLOODBATH"), "skill": "skill_031", "tip": VISUAL_TIPS_BY_KEY["OVERLAY:END_FORBIDDEN_BLOODBATH"]},
}

# Brush taxonomy covering ALL 14 V4 Extra States + 6 Corner Marks + scarce Hazards/Overlays
BRUSHES: list[dict[str, str]] = [
    # 14 V4 Extra States
    {"id": "EXTRA:BLESSED_SHIELD",      "group": "extra", "zh": "加护盾珠",   "short": "加护", "color": "#38bdf8"},
    {"id": "EXTRA:MUSIC_ORB",           "group": "extra", "zh": "音乐符石",   "short": "音乐", "color": "#e879f9"},
    {"id": "EXTRA:STICKY_CORROSION",    "group": "extra", "zh": "黏腐/轨腐",  "short": "黏腐", "color": "#a3e635"},
    {"id": "EXTRA:MIASMA",              "group": "extra", "zh": "瘴气地形",   "short": "瘴气", "color": "#c084fc"},
    {"id": "EXTRA:CHAR_ORB_TERRAIN",    "group": "extra", "zh": "角色地形",   "short": "角地", "color": "#fbbf24"},
    {"id": "EXTRA:LIGHT_PRISON",        "group": "extra", "zh": "连环光牢",   "short": "光牢", "color": "#67e8f9"},
    {"id": "EXTRA:BARRIER_TERRAIN",     "group": "extra", "zh": "结界地形",   "short": "结界", "color": "#818cf8"},
    {"id": "EXTRA:TIME_REDUCE_TERRAIN", "group": "extra", "zh": "缩时地形",   "short": "缩时", "color": "#fb923c"},
    {"id": "EXTRA:MUD_SWAMP",           "group": "extra", "zh": "泥沼地形",   "short": "泥沼", "color": "#a16207"},
    {"id": "EXTRA:BOARD_STARTING_BUOY", "group": "extra", "zh": "盘面浮标",   "short": "浮标", "color": "#2dd4bf"},
    {"id": "EXTRA:CORRODED",            "group": "extra", "zh": "腐化符石",   "short": "腐化", "color": "#be123c"},
    {"id": "EXTRA:WITHERED_VINE",       "group": "extra", "zh": "枯藤符石",   "short": "枯藤", "color": "#84cc16"},
    {"id": "EXTRA:SLEEP",               "group": "extra", "zh": "睡眠符石",   "short": "睡眠", "color": "#60a5fa"},
    {"id": "EXTRA:FLAME_TERRAIN",       "group": "extra", "zh": "灼炎地形",   "short": "灼炎", "color": "#f97316"},
    # 6 Enemy Corner Marks (mutually exclusive per cell!)
    {"id": "MARK:POWER_MARK",   "group": "mark", "zh": "力的印记/气", "short": "力印", "color": "#facc15"},
    {"id": "MARK:VOID_MARK",    "group": "mark", "zh": "虚之印记",    "short": "虚印", "color": "#d946ef"},
    {"id": "MARK:CHASE",        "group": "mark", "zh": "追击印记",    "short": "追击", "color": "#f43f5e"},
    {"id": "MARK:GAZE",         "group": "mark", "zh": "凝视印记",    "short": "凝视", "color": "#22d3ee"},
    {"id": "MARK:SCORCH_MARK",  "group": "mark", "zh": "炎印",        "short": "炎印", "color": "#ef4444"},
    {"id": "MARK:WEATHER_OMEN", "group": "mark", "zh": "风化预兆",    "short": "风兆", "color": "#94a3b8"},
    # Scarce Legacy Hazards & Overlays
    {"id": "HAZ:FOAM",          "group": "haz", "zh": "泡沫符石",   "short": "泡沫", "color": "#7dd3fc"},
    {"id": "HAZ:THORN",         "group": "haz", "zh": "荆棘符石",   "short": "荆棘", "color": "#4ade80"},
    {"id": "HAZ:PETRIFIED",     "group": "haz", "zh": "石化符石",   "short": "石化", "color": "#9ca3af"},
    {"id": "HAZ:COAGULATED",    "group": "haz", "zh": "凝结符石",   "short": "凝结", "color": "#fde047"},
    {"id": "HAZ:LUMINOUS",      "group": "haz", "zh": "流光符石",   "short": "流光", "color": "#f0abfc"},
    {"id": "HAZ:WEATHERED",     "group": "haz", "zh": "风化符石",   "short": "风化", "color": "#cbd5e1"},
    {"id": "OVL:STORM",         "group": "ovl", "zh": "暴风龙卷",   "short": "暴风", "color": "#64748b"},
    {"id": "OVL:PUZZLE",        "group": "ovl", "zh": "拼图框",     "short": "拼图", "color": "#eab308"},
    {"id": "OVL:SHATTERED",     "group": "ovl", "zh": "碎裂地形",   "short": "碎裂", "color": "#71717a"},
    {"id": "OVL:BURNING_TILE",  "group": "ovl", "zh": "燃烧地形",   "short": "燃烧", "color": "#ea580c"},
    {"id": "OVL:END_FORBIDDEN_BLOODBATH", "group": "ovl", "zh": "血浴地形", "short": "血浴", "color": "#dc2626"},
]

TOPICS: list[dict[str, Any]] = [
    {
        "id": "member_buoy",
        "title": "#87 成员起动浮标",
        "default_brush": "EXTRA:BOARD_STARTING_BUOY",
        "target_hint": "看上方 6 格队伍头像栏：哪个头像上有发光浮标就按 1~6（无浮标按 0）；盘面若也有起动浮标可顺手点一下",
        "tags": {"member_starting_buoy", "member_buoy_r2", "starting_buoy_r2", "tos_xiaomi15_clean_vp_v1"},
        "vid_substrs": [],
        "rescue_qtags": {"member_starting_buoy", "member_buoy_r2", "starting_buoy_r2"},
    },
    {
        "id": "sticky_corrosion",
        "title": "黏腐 / 轨迹腐蚀",
        "default_brush": "EXTRA:STICKY_CORROSION",
        "target_hint": "勾选沾有黏腐/轨迹腐蚀特效的格子（或点选碎裂/燃烧）",
        "tags": {"trail_corrosion", "sticky_orb"},
        "vid_substrs": ["yt_official_sticky_shatter"],
        "rescue_qtags": {"trail_corrosion", "sticky_orb"},
    },
    {
        "id": "miasma",
        "title": "瘴气地形",
        "default_brush": "EXTRA:MIASMA",
        "target_hint": "勾选覆盖紫/黑瘴气烟雾的格子",
        "tags": {"miasma_terrain"},
        "vid_substrs": ["yt_jiashuo_buoy"],
        "rescue_qtags": {"miasma_terrain"},
    },
    {
        "id": "char_orb_terrain",
        "title": "角色符石地形",
        "default_brush": "EXTRA:CHAR_ORB_TERRAIN",
        "target_hint": "勾选带有角色符石地形框/角色头像珠的格子",
        "tags": {"char_orb_terrain_r2"},
        "vid_substrs": ["yt_char_terrain"],
        "rescue_qtags": {"char_orb_terrain_r2"},
    },
    {
        "id": "light_prison",
        "title": "连环光牢",
        "default_brush": "EXTRA:LIGHT_PRISON",
        "target_hint": "勾选被连环光牢光束贯穿/锁住的格子（按 Space 闪烁看光束）",
        "tags": {"light_prison_laser"},
        "vid_substrs": [],
        "rescue_qtags": {"light_prison_laser"},
    },
    {
        "id": "barrier_terrain",
        "title": "结界地形",
        "default_brush": "EXTRA:BARRIER_TERRAIN",
        "target_hint": "勾选结界地形框内的格子",
        "tags": set(),
        "vid_substrs": ["barrier_char", "utm_barrier"],
        "rescue_qtags": set(),
    },
    {
        "id": "time_reduce",
        "title": "缩时地形",
        "default_brush": "EXTRA:TIME_REDUCE_TERRAIN",
        "target_hint": "勾选带沙漏/缩时地形特效的格子",
        "tags": {"time_reduce_terrain"},
        "vid_substrs": [],
        "rescue_qtags": {"time_reduce_terrain"},
    },
    {
        "id": "mud_swamp",
        "title": "泥沼地形",
        "default_brush": "EXTRA:MUD_SWAMP",
        "target_hint": "勾选带泥沼/沼泽淤泥特效的格子",
        "tags": {"mud_swamp"},
        "vid_substrs": [],
        "rescue_qtags": {"mud_swamp"},
    },
    {
        "id": "corner_marks",
        "title": "6类角标印记",
        "default_brush": "MARK:POWER_MARK",
        "target_hint": "右上角有敌技印记的珠子：右侧选择对应印记画笔（力印/虚印/追击/凝视/炎印/风兆）",
        "tags": {"power_mark_qi", "void_power_marks"},
        "vid_substrs": ["enemy_marks", "utm_vb_marks", "utm_u2_mark"],
        "rescue_qtags": {"power_mark_qi", "void_power_marks"},
    },
    {
        "id": "music_orb",
        "title": "音乐符石(实战)",
        "default_brush": "EXTRA:MUSIC_ORB",
        "target_hint": "勾选真实战斗中的音乐音符珠（顺手也可点加护盾珠）",
        "tags": {"music_orb"},
        "vid_substrs": [],
        "rescue_qtags": set(),
    },
    {
        "id": "scarce_legacy",
        "title": "泡沫/荆棘/暴风/燃烧/石化",
        "default_brush": "HAZ:FOAM",
        "target_hint": "按画面实际特殊珠切换右侧画笔（泡沫/荆棘/暴风/燃烧/血浴/石化/凝结/拼图）",
        "tags": {"foam_orb_r2", "frozen_coag_foam", "thorn_orb_r2", "burning_bloodbath_r2", "storm_terrain"},
        "vid_substrs": ["yt_odin_coag_puzzle", "yt_p1_petrified", "yt_p1_storm_lum"],
        "rescue_qtags": set(),
    },
    {
        "id": "phone_uploads",
        "title": "📱 手机上传截图",
        "default_brush": "EXTRA:BOARD_STARTING_BUOY",
        "target_hint": "可点击右上角「上传手机截图」导入小米15真机截屏（支持成员起动浮标/枯藤/睡眠/腐化等任意缺口）",
        "tags": set(),
        "vid_substrs": [],
        "rescue_qtags": set(),
    },
]


class GapAnnotatorState:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.npz_data: dict[str, dict[str, np.ndarray]] = {}
        self.items_by_id: dict[str, dict[str, Any]] = {}
        self.topic_item_ids: dict[str, list[str]] = {t["id"]: [] for t in TOPICS}
        self.annotations: dict[str, dict[str, Any]] = {}
        self.uploaded_frames: dict[str, dict[str, Any]] = {}  # item_id -> arrays + meta
        self._ref_cache: dict[tuple[str, str], bytes] = {}
        self._v3_atlas = ReferenceIconAtlas(REPO_ROOT, OUT_V4_DIR / "ref_atlas_cache")
        self._load_all()

    def _crop_skill_slide_board(self, skill_dir: Path) -> Image.Image | None:
        """Crops the crisp in-game 6x5 board demo out of an official encyclopedia `slide_1.png`."""
        best_im = None
        best_std = 0.0
        for sp in sorted(skill_dir.glob("slide_*.png")):
            try:
                im = Image.open(sp).convert("RGB")
                std = float(np.asarray(im, dtype=np.float32).std())
                if std > best_std:
                    best_std = std
                    best_im = im
            except Exception:
                continue
        if best_im is None or best_std < 26.0:
            return None
        w, h = best_im.size
        # Official encyclopedia battle slides place the 6x5 board across y=[0.37..0.97], x=[0.02..0.98]
        crop = best_im.crop((int(w * 0.02), int(h * 0.37), int(w * 0.98), int(h * 0.97)))
        return crop.resize((320, 266), Image.Resampling.LANCZOS)

    def _get_real_board_buoy_demo(self) -> Image.Image | None:
        """Extracts a crisp real 97px Board Starting Buoy example from `yt_HhJN5FtepXM` if present."""
        d = self.npz_data.get("train")
        if d is not None:
            vids = d["video_ids"]
            hits = [i for i, v in enumerate(vids) if "HhJN5FtepXM" in str(v)]
            if len(hits) >= 5:
                return Image.fromarray(d["frame_a"][hits[4]]).resize((320, 266), Image.Resampling.LANCZOS)
            if hits:
                return Image.fromarray(d["frame_a"][hits[0]]).resize((320, 266), Image.Resampling.LANCZOS)
        return None

    def get_ref_icon_bytes(self, brush_id: str, kind: str = "thumb") -> bytes | None:
        """
        Serves crisp real official artwork for every brush without committing copyrighted images to Git:
          - `thumb`: `52x52` button icon (official on-board orb from `v3_annotator.ref_atlas` / `status_XX/orb_0.png`
                     or crisp official `skill_XXX/icon.png` for board terrains!)
          - `orb`:   `128x128` enlarged single-orb / emblem view for the pinned Standard Reference Card
          - `demo`:  `320x266` real official in-game board screenshot (`skill_XXX/slide_1.png` or `status_XX/card_0.png`)
        """
        ckey = (brush_id, kind)
        if ckey in self._ref_cache:
            return self._ref_cache[ckey]

        spec = BRUSH_REF_MAP.get(brush_id)
        if not spec:
            return None

        im_out: Image.Image | None = None
        if kind in ("thumb", "orb"):
            sz = 52 if kind == "thumb" else 128
            # 1) Prefer official studio on-board orb (`status_XX/orb_0.png`) or v3_atlas complete orb!
            if "atlas" in spec:
                grp, key = spec["atlas"]
                raw_img = self._v3_atlas.get_icon_webp(grp, key)
                if raw_img:
                    im_out = Image.open(io.BytesIO(raw_img)).convert("RGBA").resize((sz, sz), Image.Resampling.LANCZOS)
            if im_out is None and "status" in spec:
                p = ENC_STATUS_DIR / spec["status"] / "orb_0.png"
                if p.is_file():
                    im_out = Image.open(p).convert("RGBA").resize((sz, sz), Image.Resampling.LANCZOS)
            if im_out is None and "skill" in spec:
                # For terrains, show crisp official skill icon (and for `orb` size, blend clean dark frame)
                p = ENC_SKILLS_DIR / spec["skill"] / "icon.png"
                if p.is_file():
                    im_out = Image.open(p).convert("RGBA").resize((sz, sz), Image.Resampling.LANCZOS)
        elif kind == "demo":
            if spec.get("buoy_demo"):
                im_out = self._get_real_board_buoy_demo()
            if im_out is None and "skill" in spec:
                im_out = self._crop_skill_slide_board(ENC_SKILLS_DIR / spec["skill"])
            if im_out is None and "skill_alt" in spec:
                im_out = self._crop_skill_slide_board(ENC_SKILLS_DIR / spec["skill_alt"])
            if im_out is None and "status" in spec:
                cp = ENC_STATUS_DIR / spec["status"] / "card_0.png"
                if cp.is_file():
                    im_out = Image.open(cp).convert("RGB").resize((320, 252), Image.Resampling.LANCZOS)
            if im_out is None and "atlas" in spec:
                # Fallback to paired enlarged emblem or 112x112 orb
                grp, key = spec["atlas"]
                raw_img = self._v3_atlas.get_icon_webp(grp, key)
                if raw_img:
                    im_out = Image.open(io.BytesIO(raw_img)).convert("RGB").resize((240, 240), Image.Resampling.LANCZOS)

        if im_out is None:
            return None
        buf = io.BytesIO()
        im_out.save(buf, format="PNG")
        data = buf.getvalue()
        self._ref_cache[ckey] = data
        return data

    def _load_all(self) -> None:
        UPLOAD_CACHE_DIR.mkdir(parents=True, exist_ok=True)
        for split in ("train", "val"):
            p = OUT_V4_DIR / f"boards_6x5_pure_real_v4_{split}.npz"
            with np.load(p, allow_pickle=False) as d:
                self.npz_data[split] = {k: d[k] for k in d.files}

        # Load persisted manual annotations
        if ANNOT_PATH.is_file():
            raw = json.loads(ANNOT_PATH.read_text(encoding="utf-8"))
            self.annotations = raw.get("annotations", {})
            # Restore uploaded phone frames if cached on disk
            for uid, meta in (raw.get("uploads") or {}).items():
                fp = UPLOAD_CACHE_DIR / f"{uid}.npz"
                if fp.is_file():
                    with np.load(fp, allow_pickle=False) as ud:
                        self.uploaded_frames[uid] = {
                            "frame_a": ud["frame_a"],
                            "frame_b": ud["frame_b"],
                            "team_bar_a": ud["team_bar_a"] if "team_bar_a" in ud and len(ud["team_bar_a"]) else None,
                            "team_bar_b": ud["team_bar_b"] if "team_bar_b" in ud and len(ud["team_bar_b"]) else None,
                            **meta,
                        }

        # Index matching NPZ frames into each topic tab
        existing_asset_keys: set[str] = set()
        for split in ("train", "val"):
            d = self.npz_data[split]
            vids = d["video_ids"]
            stags = d["source_tags"]
            tb_idx = d["team_bar_idx"]
            n = len(vids)
            for idx in range(n):
                vid = str(vids[idx])
                stag = str(stags[idx])
                has_tb = int(tb_idx[idx]) >= 0
                item_id = f"npz:{split}:{idx}"
                matched_topics: list[str] = []
                for t in TOPICS:
                    if t["id"] == "phone_uploads":
                        continue
                    if stag in t["tags"] or any(sub in vid.lower() for sub in t["vid_substrs"]):
                        if t["id"] == "member_buoy" and not has_tb:
                            continue
                        matched_topics.append(t["id"])
                if not matched_topics:
                    continue
                self.items_by_id[item_id] = {
                    "id": item_id,
                    "kind": "npz",
                    "split": split,
                    "npz_idx": idx,
                    "video_id": vid,
                    "source_tag": stag,
                    "has_team_bar": has_tb,
                    "topics": matched_topics,
                }
                existing_asset_keys.add(f"{vid}:{stag}")
                for tid in matched_topics:
                    self.topic_item_ids[tid].append(item_id)

        # Rescue extra dimmed/obscured frames from SQLite Corpus Lake (e.g., miasma_terrain 40 frames,
        # member_starting_buoy / member_buoy_r2 dimmed frames that didn't pass bright consensus!)
        if SQLITE_PATH.is_file():
            qtag_map = _load_query_tag_map()
            conn = sqlite3.connect(str(SQLITE_PATH))
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                """
                SELECT a.*, COALESCE(s.split, '') AS locked_split
                FROM assets a LEFT JOIN split_locks s ON a.group_id = s.group_id
                WHERE a.game='tos' AND a.rows=5 AND a.cols=6 AND a.review_status!='reject'
                  AND a.batch_id LIKE 'tos_yt_board_gap%'
                ORDER BY a.source_id, a.asset_id
                """
            ).fetchall()
            conn.close()
            # Keep deterministic split consistent with builder
            per_vid_rescued: Counter[str] = Counter()
            for r in rows:
                sid = str(r["source_id"])
                qtag = qtag_map.get(sid, "")
                if not qtag:
                    continue
                rescue_topics = [t["id"] for t in TOPICS if qtag in t["rescue_qtags"]]
                if not rescue_topics:
                    continue
                # Rescue up to 12 frames per video for miasma/buoy/sticky/time_reduce/mud_swamp/power_mark
                if per_vid_rescued[sid] >= 12:
                    continue
                # Avoid rescuing if that video already has >= 15 frames in NPZ for the same topic
                primary_t = rescue_topics[0]
                already_cnt = sum(1 for iid in self.topic_item_ids[primary_t] if self.items_by_id[iid]["video_id"] == sid)
                if already_cnt >= 16 and primary_t != "miasma":
                    continue
                pa = _resolve_asset_path(r["board_a_path"])
                if pa is None:
                    continue
                aid = str(r["asset_id"])
                item_id = f"lake:{aid}"
                if item_id in self.items_by_id:
                    continue
                # Determine split cleanly (match any existing split of this video_id in NPZ!)
                vid_split = None
                for sp in ("val", "train"):
                    if any(str(v) == sid for v in self.npz_data[sp]["video_ids"]):
                        vid_split = sp
                        break
                if vid_split is None:
                    h = int(hashlib.sha1(sid.encode()).hexdigest()[:8], 16)
                    vid_split = "val" if (h % 5 == 0) else "train"
                meta = json.loads(r["meta_json"] or "{}")
                vpa = _resolve_asset_path(r["viewport_a_path"])
                vpb = _resolve_asset_path(r["viewport_b_path"])
                self.items_by_id[item_id] = {
                    "id": item_id,
                    "kind": "lake",
                    "split": vid_split,
                    "video_id": sid,
                    "source_tag": f"{qtag} (语料湖补帧)",
                    "board_a_path": str(pa),
                    "board_b_path": str(_resolve_asset_path(r["board_b_path"]) or pa),
                    "viewport_a_path": str(vpa) if vpa else "",
                    "viewport_b_path": str(vpb) if vpb else "",
                    "meta": meta,
                    "has_team_bar": vpa is not None,
                    "topics": rescue_topics,
                }
                per_vid_rescued[sid] += 1
                for tid in rescue_topics:
                    self.topic_item_ids[tid].append(item_id)

        # Register uploaded phone frames
        for uid, urec in self.uploaded_frames.items():
            self._register_upload_item(uid, urec)

        # Interleave train/val & videos inside each topic so user sees diverse videos immediately!
        for tid in self.topic_item_ids:
            if tid == "phone_uploads":
                continue
            by_vid: dict[str, list[str]] = defaultdict(list)
            for iid in self.topic_item_ids[tid]:
                by_vid[self.items_by_id[iid]["video_id"]].append(iid)
            interleaved: list[str] = []
            max_len = max((len(v) for v in by_vid.values()), default=0)
            vkeys = sorted(by_vid.keys())
            for k in range(max_len):
                for vk in vkeys:
                    if k < len(by_vid[vk]):
                        interleaved.append(by_vid[vk][k])
            self.topic_item_ids[tid] = interleaved

    def _register_upload_item(self, uid: str, urec: dict[str, Any]) -> None:
        item_id = f"upload:{uid}"
        self.items_by_id[item_id] = {
            "id": item_id,
            "kind": "upload",
            "upload_id": uid,
            "split": urec.get("split", "train"),
            "video_id": urec.get("video_id", f"phone_upload_{uid}"),
            "source_tag": urec.get("source_tag", "phone_upload"),
            "has_team_bar": urec.get("team_bar_a") is not None,
            "topics": ["phone_uploads", "member_buoy"] if urec.get("team_bar_a") is not None else ["phone_uploads"],
        }
        if item_id not in self.topic_item_ids["phone_uploads"]:
            self.topic_item_ids["phone_uploads"].insert(0, item_id)
        if urec.get("team_bar_a") is not None and item_id not in self.topic_item_ids["member_buoy"]:
            self.topic_item_ids["member_buoy"].insert(0, item_id)

    def _get_item_images(self, item_id: str) -> tuple[np.ndarray, np.ndarray, np.ndarray | None, np.ndarray | None]:
        it = self.items_by_id[item_id]
        if it["kind"] == "npz":
            d = self.npz_data[it["split"]]
            idx = it["npz_idx"]
            fa = d["frame_a"][idx]
            fb = d["frame_b"][idx]
            tbi = int(d["team_bar_idx"][idx])
            if tbi >= 0:
                return fa, fb, d["team_bar_a"][tbi], d["team_bar_b"][tbi]
            return fa, fb, None, None
        if it["kind"] == "upload":
            u = self.uploaded_frames[it["upload_id"]]
            return u["frame_a"], u["frame_b"], u.get("team_bar_a"), u.get("team_bar_b")
        # lake
        fa = np.asarray(Image.open(it["board_a_path"]).convert("RGB").resize((384, 320), Image.Resampling.BILINEAR), dtype=np.uint8)
        fb = np.asarray(Image.open(it["board_b_path"]).convert("RGB").resize((384, 320), Image.Resampling.BILINEAR), dtype=np.uint8)
        vpa = Path(it["viewport_a_path"]) if it["viewport_a_path"] else None
        vpb = Path(it["viewport_b_path"]) if it["viewport_b_path"] else None
        tb = crop_clean_team_bar(vpa, vpb, it["meta"], rows=5, cols=6)
        return fa, fb, (tb[0] if tb else None), (tb[1] if tb else None)

    def _encode_png(self, arr: np.ndarray | None) -> bytes | None:
        if arr is None:
            return None
        buf = io.BytesIO()
        Image.fromarray(arr).save(buf, format="PNG")
        return buf.getvalue()

    def get_image_bytes(self, item_id: str, which: str) -> bytes | None:
        fa, fb, tba, tbb = self._get_item_images(item_id)
        if which == "board_a":
            return self._encode_png(fa)
        if which == "board_b":
            return self._encode_png(fb)
        if which == "tb_a":
            return self._encode_png(tba)
        if which == "tb_b":
            return self._encode_png(tbb)
        return None

    def _persist(self) -> None:
        uploads_meta = {
            uid: {
                "split": u.get("split", "train"),
                "video_id": u.get("video_id", f"phone_upload_{uid}"),
                "source_tag": u.get("source_tag", "phone_upload"),
            }
            for uid, u in self.uploaded_frames.items()
        }
        payload = {
            "schema_version": 4,
            "updated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "annotations": self.annotations,
            "uploads": uploads_meta,
        }
        tmp = ANNOT_PATH.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(ANNOT_PATH)

    def save_annotation(self, item_id: str, rec: dict[str, Any]) -> dict[str, Any]:
        with self.lock:
            it = self.items_by_id[item_id]
            self.annotations[item_id] = {
                "item_id": item_id,
                "split": it["split"],
                "video_id": it["video_id"],
                "source_tag": it["source_tag"],
                "status": rec.get("status", "verified"),  # verified | negative | skip
                "verified_brushes": list(rec.get("verified_brushes") or []),
                "cells": rec.get("cells") or {},          # str(cell_idx) -> list[brush_id]
                "buoy_col": rec.get("buoy_col", None),    # None=skip, -1=NONE, 0..5=COL_0..5
                "saved_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            }
            self._persist()
            return self.annotations[item_id]

    def add_phone_upload(self, filename: str, raw_bytes: bytes, split: str = "train") -> dict[str, Any]:
        im = Image.open(io.BytesIO(raw_bytes)).convert("RGB")
        arr = np.asarray(im)
        det = detect_tos_board(arr)
        if det is None:
            # Fallback: assume centered 6x5 crop if user uploaded a pre-cropped board
            if abs(im.width / max(1, im.height) - 1.2) < 0.15:
                board = np.asarray(im.resize((384, 320), Image.Resampling.BOX), dtype=np.uint8)
                tb = None
            else:
                raise ValueError("未能自动定位神魔之塔 6x5 盘面，请上传完整竖屏战斗截图！")
        else:
            board = np.asarray(
                im.crop((det.left, det.top, det.right, det.bottom)).resize((384, 320), Image.Resampling.BOX),
                dtype=np.uint8,
            )
            ch = (det.bottom - det.top) / 5.0
            ty0 = int(round(det.top - TEAM_BAR_TOP_CELL_RATIO * ch))
            ty1 = int(round(det.top - TEAM_BAR_BOTTOM_CELL_RATIO * ch))
            tb = None
            if ty0 >= 0 and ty1 <= im.height and ty1 - ty0 >= 20:
                tb = np.asarray(
                    im.crop((det.left, ty0, det.right, ty1)).resize((TEAM_BAR_W, TEAM_BAR_H), Image.Resampling.BOX),
                    dtype=np.uint8,
                )

        uid = hashlib.sha1(raw_bytes[:4096] + filename.encode()).hexdigest()[:12]
        with self.lock:
            np.savez(
                UPLOAD_CACHE_DIR / f"{uid}.npz",
                frame_a=board,
                frame_b=board.copy(),
                team_bar_a=tb if tb is not None else np.zeros((0, TEAM_BAR_H, TEAM_BAR_W, 3), dtype=np.uint8),
                team_bar_b=tb.copy() if tb is not None else np.zeros((0, TEAM_BAR_H, TEAM_BAR_W, 3), dtype=np.uint8),
            )
            urec = {
                "frame_a": board,
                "frame_b": board.copy(),
                "team_bar_a": tb,
                "team_bar_b": tb.copy() if tb is not None else None,
                "split": split if split in ("train", "val") else "train",
                "video_id": f"phone_upload_{Path(filename).stem}_{uid[:6]}",
                "source_tag": "phone_upload",
            }
            self.uploaded_frames[uid] = urec
            self._register_upload_item(uid, urec)
            self._persist()
            return self.items_by_id[f"upload:{uid}"]

    def get_topics_summary(self) -> list[dict[str, Any]]:
        out = []
        for t in TOPICS:
            iids = self.topic_item_ids[t["id"]]
            done = sum(1 for i in iids if i in self.annotations and self.annotations[i]["status"] != "skip")
            skipped = sum(1 for i in iids if i in self.annotations and self.annotations[i]["status"] == "skip")
            out.append({
                "id": t["id"],
                "title": t["title"],
                "default_brush": t["default_brush"],
                "target_hint": t["target_hint"],
                "total": len(iids),
                "done": done,
                "skipped": skipped,
            })
        return out

    def merge_into_v4_npzs(self) -> dict[str, Any]:
        """
        Atomically applies ALL human-verified manual annotations from `self.annotations` directly into
        `boards_6x5_pure_real_v4_{train,val}.npz` and recomputes `pure_real_v4_dataset_audit.json`!
        """
        with self.lock:
            patched_counts = Counter()
            appended_counts = Counter()
            brush_cells_added = Counter()
            buoy_added = Counter()

            def _apply_annot_to_arrays(
                tgt: np.ndarray,
                msk: np.ndarray,
                ann: dict[str, Any],
            ) -> None:
                status = ann["status"]
                if status == "skip":
                    return
                verified_brushes = set(ann.get("verified_brushes") or [])
                cells_map: dict[str, list[str]] = ann.get("cells") or {}
                # Collect every brush painted anywhere on this board too
                for blist in cells_map.values():
                    verified_brushes.update(blist)

                has_mark_verified = any(b.startswith("MARK:") for b in verified_brushes)

                # First stamp verified brushes as 0 (clean negative) across all 30 cells,
                # then set painted cells to 1 (strictly verified positive!)
                for b in verified_brushes:
                    kind, name = b.split(":", 1)
                    if kind == "EXTRA" and name in EXTRA_STATE_TO_IDX_V4:
                        bit = SLICE_EXTRA_STATES_V4[0] + EXTRA_STATE_TO_IDX_V4[name]
                        tgt[:, bit] = 0.0
                        msk[:, bit] = 1.0
                    elif kind == "HAZ" and name in HAZARD_TO_IDX:
                        bit = SLICE_HAZARDS[0] + HAZARD_TO_IDX[name]
                        tgt[:, bit] = 0.0
                        msk[:, bit] = 1.0
                    elif kind == "OVL" and name in TILE_OVERLAY_TO_IDX:
                        bit = SLICE_TILE_OVERLAY[0] + TILE_OVERLAY_TO_IDX[name]
                        tgt[:, bit] = 0.0
                        msk[:, bit] = 1.0

                if has_mark_verified:
                    tgt[:, SLICE_CORNER_MARKS_V4[0] : SLICE_CORNER_MARKS_V4[1]] = 0.0
                    tgt[:, SLICE_CORNER_MARKS_V4[0] + CORNER_MARK_TO_IDX_V4["NONE"]] = 1.0
                    msk[:, SLICE_CORNER_MARKS_V4[0] : SLICE_CORNER_MARKS_V4[1]] = 1.0

                if status == "verified":
                    for ci_s, blist in cells_map.items():
                        ci = int(ci_s)
                        if not (0 <= ci < 30):
                            continue
                        for b in blist:
                            kind, name = b.split(":", 1)
                            if kind == "EXTRA" and name in EXTRA_STATE_TO_IDX_V4:
                                bit = SLICE_EXTRA_STATES_V4[0] + EXTRA_STATE_TO_IDX_V4[name]
                                tgt[ci, bit] = 1.0
                                msk[ci, bit] = 1.0
                                brush_cells_added[b] += 1
                            elif kind == "HAZ" and name in HAZARD_TO_IDX:
                                bit = SLICE_HAZARDS[0] + HAZARD_TO_IDX[name]
                                tgt[ci, bit] = 1.0
                                msk[ci, bit] = 1.0
                                brush_cells_added[b] += 1
                            elif kind == "OVL" and name in TILE_OVERLAY_TO_IDX:
                                bit = SLICE_TILE_OVERLAY[0] + TILE_OVERLAY_TO_IDX[name]
                                tgt[ci, bit] = 1.0
                                msk[ci, bit] = 1.0
                                brush_cells_added[b] += 1
                            elif kind == "MARK" and name in CORNER_MARK_TO_IDX_V4:
                                tgt[ci, SLICE_CORNER_MARKS_V4[0] : SLICE_CORNER_MARKS_V4[1]] = 0.0
                                tgt[ci, SLICE_CORNER_MARKS_V4[0] + CORNER_MARK_TO_IDX_V4[name]] = 1.0
                                msk[ci, SLICE_CORNER_MARKS_V4[0] : SLICE_CORNER_MARKS_V4[1]] = 1.0
                                brush_cells_added[b] += 1

            # Mutable copies per split
            out_splits: dict[str, dict[str, Any]] = {}
            for split in ("train", "val"):
                d = self.npz_data[split]
                out_splits[split] = {k: d[k].copy() for k in d.keys()}

            extra_append: dict[str, list[dict[str, Any]]] = {"train": [], "val": []}

            for item_id, ann in self.annotations.items():
                if ann.get("status") == "skip" or item_id not in self.items_by_id:
                    continue
                it = self.items_by_id[item_id]
                split = it["split"]
                if it["kind"] == "npz":
                    idx = it["npz_idx"]
                    sd = out_splits[split]
                    _apply_annot_to_arrays(sd["targets"][idx], sd["masks"][idx], ann)
                    # Boost sample weight for human-verified rare/buoy frames so model learns them sharply!
                    if ann["status"] == "verified" and (ann.get("cells") or (ann.get("buoy_col") is not None and int(ann["buoy_col"]) >= 0)):
                        sd["weights"][idx] = max(float(sd["weights"][idx]), 3.8)
                    bc = ann.get("buoy_col")
                    if bc is not None and int(sd["team_bar_idx"][idx]) >= 0:
                        bc_i = int(bc)
                        if bc_i == -1:
                            sd["buoy_label"][idx] = 0
                            sd["buoy_mask"][idx] = 1.0
                            buoy_added[f"{split}:NONE"] += 1
                        elif 0 <= bc_i <= 5:
                            sd["buoy_label"][idx] = bc_i + 1
                            sd["buoy_mask"][idx] = 1.0
                            buoy_added[f"{split}:COL_{bc_i}"] += 1
                    patched_counts[split] += 1
                else:
                    # Rescued lake frame or uploaded phone screenshot -> append cleanly!
                    vid_tag = f"manual_{item_id.replace(':', '_')}"
                    sd = out_splits[split]
                    # Check if already appended in a previous merge!
                    existing_idx = None
                    for j, existing_v in enumerate(sd["video_ids"]):
                        if str(existing_v) == vid_tag:
                            existing_idx = j
                            break
                    if existing_idx is not None:
                        _apply_annot_to_arrays(sd["targets"][existing_idx], sd["masks"][existing_idx], ann)
                        bc = ann.get("buoy_col")
                        if bc is not None and int(sd["team_bar_idx"][existing_idx]) >= 0:
                            bc_i = int(bc)
                            sd["buoy_label"][existing_idx] = 0 if bc_i == -1 else (bc_i + 1)
                            sd["buoy_mask"][existing_idx] = 1.0
                            buoy_added[f"{split}:{'NONE' if bc_i == -1 else f'COL_{bc_i}'}"] += 1
                        patched_counts[split] += 1
                    else:
                        fa, fb, tba, tbb = self._get_item_images(item_id)
                        tgt = np.zeros((30, OUTPUT_DIM_V4), dtype=np.float32)
                        msk = np.zeros((30, OUTPUT_DIM_V4), dtype=np.float32)
                        tgt[:, 0] = 1.0
                        msk[:, 0] = 1.0
                        tgt[:, SLICE_CORNER_MARKS_V4[0]] = 1.0
                        _apply_annot_to_arrays(tgt, msk, ann)
                        bc = ann.get("buoy_col")
                        b_lbl, b_msk = 0, 0.0
                        if bc is not None and tba is not None:
                            bc_i = int(bc)
                            if bc_i == -1:
                                b_lbl, b_msk = 0, 1.0
                                buoy_added[f"{split}:NONE"] += 1
                            elif 0 <= bc_i <= 5:
                                b_lbl, b_msk = bc_i + 1, 1.0
                                buoy_added[f"{split}:COL_{bc_i}"] += 1
                        extra_append[split].append({
                            "fa": fa, "fb": fb, "tba": tba, "tbb": tbb,
                            "tgt": tgt, "msk": msk, "w": 3.8,
                            "vid": vid_tag, "stag": f"manual_{it['source_tag'][:24]}",
                            "b_lbl": b_lbl, "b_msk": b_msk,
                        })
                        appended_counts[split] += 1

            # Append any new frames & save NPZs atomically
            for split in ("train", "val"):
                sd = out_splits[split]
                if extra_append[split]:
                    ex = extra_append[split]
                    n_add = len(ex)
                    sd["frame_a"] = np.concatenate([sd["frame_a"], np.stack([x["fa"] for x in ex])], axis=0)
                    sd["frame_b"] = np.concatenate([sd["frame_b"], np.stack([x["fb"] for x in ex])], axis=0)
                    sd["targets"] = np.concatenate([sd["targets"], np.stack([x["tgt"] for x in ex])], axis=0)
                    sd["masks"] = np.concatenate([sd["masks"], np.stack([x["msk"] for x in ex])], axis=0)
                    sd["weights"] = np.concatenate([sd["weights"], np.array([x["w"] for x in ex], dtype=np.float32)], axis=0)
                    sd["video_ids"] = np.concatenate([sd["video_ids"], np.array([x["vid"] for x in ex])], axis=0)
                    sd["source_tags"] = np.concatenate([sd["source_tags"], np.array([x["stag"] for x in ex])], axis=0)

                    new_tb_idx = np.full((n_add,), -1, dtype=np.int32)
                    add_tba, add_tbb = [], []
                    base_tb_len = len(sd["team_bar_a"])
                    for k, x in enumerate(ex):
                        if x["tba"] is not None:
                            new_tb_idx[k] = base_tb_len + len(add_tba)
                            add_tba.append(x["tba"])
                            add_tbb.append(x["tbb"] if x["tbb"] is not None else x["tba"])
                    if add_tba:
                        sd["team_bar_a"] = np.concatenate([sd["team_bar_a"], np.stack(add_tba)], axis=0)
                        sd["team_bar_b"] = np.concatenate([sd["team_bar_b"], np.stack(add_tbb)], axis=0)
                    sd["team_bar_idx"] = np.concatenate([sd["team_bar_idx"], new_tb_idx], axis=0)
                    sd["buoy_label"] = np.concatenate([sd["buoy_label"], np.array([x["b_lbl"] for x in ex], dtype=np.int8)], axis=0)
                    sd["buoy_mask"] = np.concatenate([sd["buoy_mask"], np.array([x["b_msk"] for x in ex], dtype=np.float32)], axis=0)
                    sd["member_attr_label"] = np.concatenate([sd["member_attr_label"], np.full((n_add, 6), 5, dtype=np.int8)], axis=0)
                    sd["member_attr_mask"] = np.concatenate([sd["member_attr_mask"], np.zeros((n_add, 6), dtype=np.float32)], axis=0)

                out_p = OUT_V4_DIR / f"boards_6x5_pure_real_v4_{split}.npz"
                tmp_p = out_p.with_suffix(".tmp.npz")
                np.savez(tmp_p, **sd)
                tmp_p.replace(out_p)
                self.npz_data[split] = sd

            # Recompute and persist `pure_real_v4_dataset_audit.json`
            audit = json.loads(AUDIT_PATH.read_text(encoding="utf-8")) if AUDIT_PATH.is_file() else {"splits": {}}
            live_table = {}
            for split in ("train", "val"):
                sd = self.npz_data[split]
                ys = sd["targets"].reshape(-1, OUTPUT_DIM_V4)
                ms = sd["masks"].reshape(-1, OUTPUT_DIM_V4)
                tb_idx = sd["team_bar_idx"]
                b_lbl = sd["buoy_label"]
                b_msk = sd["buoy_mask"]
                mk_m = ms[:, SLICE_CORNER_MARKS_V4[0]] > 0.5
                mk_c = ys[mk_m, SLICE_CORNER_MARKS_V4[0] : SLICE_CORNER_MARKS_V4[1]].argmax(-1) if mk_m.any() else np.array([], dtype=int)
                sp_key = f"6x5_{split}"
                sp_d = audit.setdefault("splits", {}).setdefault(sp_key, {})
                sp_d["boards"] = int(len(sd["frame_a"]))
                sp_d["total_cells"] = int(len(ys))
                sp_d["with_team_bar"] = int((tb_idx >= 0).sum())
                sp_d["buoy_supervised_counts"] = dict(Counter(
                    TEAM_BAR_BUOY_NAMES[int(b_lbl[i])]
                    for i in range(len(sd["frame_a"]))
                    if int(tb_idx[i]) >= 0 and float(b_msk[i]) > 0.5
                ))
                sp_d["hazards_pos"] = {
                    HAZARD_NAMES[i]: int(((ys[:, SLICE_HAZARDS[0] + i] > 0.5) & (ms[:, SLICE_HAZARDS[0] + i] > 0.5)).sum())
                    for i in range(NUM_HAZARDS)
                }
                sp_d["tile_overlays_pos"] = {
                    TILE_OVERLAY_NAMES[i]: int(((ys[:, SLICE_TILE_OVERLAY[0] + i] > 0.5) & (ms[:, SLICE_TILE_OVERLAY[0] + i] > 0.5)).sum())
                    for i in range(NUM_TILE_OVERLAYS)
                }
                sp_d["extra_states_pos"] = {
                    EXTRA_STATE_NAMES_V4[i]: int(((ys[:, SLICE_EXTRA_STATES_V4[0] + i] > 0.5) & (ms[:, SLICE_EXTRA_STATES_V4[0] + i] > 0.5)).sum())
                    for i in range(NUM_EXTRA_STATES_V4)
                }
                sp_d["corner_marks"] = {CORNER_MARK_NAMES_V4[i]: int((mk_c == i).sum()) for i in range(NUM_CORNER_MARKS_V4)}
                live_table[sp_key] = {
                    "boards": sp_d["boards"],
                    "buoy": sp_d["buoy_supervised_counts"],
                    "extra_states_pos": sp_d["extra_states_pos"],
                    "corner_marks": sp_d["corner_marks"],
                    "scarce_haz_ovl": {
                        k: sp_d["hazards_pos"].get(k, sp_d["tile_overlays_pos"].get(k, 0))
                        for k in ("FOAM", "THORN", "PETRIFIED", "COAGULATED", "LUMINOUS", "STORM", "PUZZLE", "SHATTERED", "BURNING_TILE", "END_FORBIDDEN_BLOODBATH")
                    },
                }

            audit["manual_gap_merge_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
            AUDIT_PATH.write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")
            return {
                "ok": True,
                "patched": dict(patched_counts),
                "appended": dict(appended_counts),
                "brush_cells_added": dict(brush_cells_added),
                "buoy_added": dict(buoy_added),
                "live_table": live_table,
            }


HTML_PAGE = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<title>AutoDora-NEXT BoardMasterV4 68维 + 成员浮标快速补标台</title>
<style>
  :root { --bg:#0d1117; --card:#161b22; --bd:#30363d; --txt:#e6edf3; --muted:#8b949e; --acc:#38bdf8; --ok:#22c55e; --warn:#f59e0b; --err:#ef4444; }
  * { box-sizing:border-box; user-select:none; }
  body { margin:0; font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","Microsoft YaHei",sans-serif; background:var(--bg); color:var(--txt); }
  header { display:flex; align-items:center; justify-content:space-between; padding:10px 18px; background:#11161f; border-bottom:1px solid var(--bd); gap:12px; flex-wrap:wrap; }
  .title { font-size:16px; font-weight:700; color:#fff; }
  .subtitle { font-size:12px; color:var(--muted); }
  .top-btns { display:flex; gap:8px; align-items:center; flex-wrap:wrap; }
  button { background:#21262d; color:var(--txt); border:1px solid var(--bd); border-radius:6px; padding:6px 12px; cursor:pointer; font-size:13px; transition:.12s; }
  button:hover { border-color:var(--acc); background:#28313c; }
  button.primary { background:#1d4ed8; border-color:#3b82f6; color:#fff; font-weight:600; }
  button.primary:hover { background:#2563eb; }
  button.success { background:#15803d; border-color:#22c55e; color:#fff; font-weight:600; }
  button.success:hover { background:#16a34a; }
  button.warn { background:#92400e; border-color:#f59e0b; color:#fff; }
  button.active { outline:2px solid #fff; background:#0369a1; border-color:#38bdf8; color:#fff; }
  .tabs { display:flex; gap:6px; padding:8px 14px; background:#10141c; border-bottom:1px solid var(--bd); overflow-x:auto; flex-wrap:wrap; }
  .tab { padding:5px 10px; border-radius:6px; font-size:12px; background:#161b22; border:1px solid var(--bd); cursor:pointer; display:flex; align-items:center; gap:6px; }
  .tab.active { background:#1e3a5f; border-color:var(--acc); color:#fff; font-weight:700; }
  .tab .cnt { font-size:11px; padding:1px 6px; border-radius:10px; background:#0d1117; color:#93c5fd; }
  .tab.done .cnt { background:#14532d; color:#86efac; }
  .main { display:grid; grid-template-columns: 1fr 460px; gap:14px; padding:12px 16px; max-width:1540px; margin:0 auto; }
  .stage { background:var(--card); border:1px solid var(--bd); border-radius:10px; padding:12px; display:flex; flex-direction:column; align-items:center; gap:10px; }
  .hint-bar { width:100%; background:#172554; border:1px solid #1d4ed8; color:#dbeafe; padding:7px 12px; border-radius:6px; font-size:13px; display:flex; justify-content:space-between; align-items:center; gap:8px; flex-wrap:wrap; }
  .meta-row { width:100%; display:flex; justify-content:space-between; align-items:center; font-size:12px; color:var(--muted); gap:8px; flex-wrap:wrap; }
  .badge { padding:2px 7px; border-radius:4px; font-size:11px; font-weight:700; }
  .badge.train { background:#1e3a8a; color:#93c5fd; }
  .badge.val { background:#581c87; color:#e9d5ff; }
  .badge.verified { background:#14532d; color:#86efac; }
  .badge.negative { background:#374151; color:#d1d5db; }
  .badge.skip { background:#7f1d1d; color:#fca5a5; }
  .teambar-box { width:576px; max-width:100%; border:1px solid var(--bd); border-radius:8px; padding:8px; background:#0b0f14; }
  .teambar-wrap { position:relative; width:558px; height:105px; margin:0 auto; overflow:hidden; border-radius:4px; }
  .teambar-wrap img { width:100%; height:100%; display:block; image-rendering:auto; }
  .tb-cols { position:absolute; inset:0; display:grid; grid-template-columns:repeat(6,1fr); }
  .tb-col { border-right:1px dashed rgba(255,255,255,.28); cursor:pointer; position:relative; }
  .tb-col:last-child { border-right:none; }
  .tb-col:hover { background:rgba(56,189,248,.18); }
  .tb-col.sel { border:3px solid #22c55e; background:rgba(34,197,94,.22); box-shadow:inset 0 0 12px #22c55e; }
  .tb-col .lbl { position:absolute; bottom:2px; left:4px; font-size:11px; font-weight:700; background:rgba(0,0,0,.72); padding:1px 4px; border-radius:3px; color:#fff; }
  .buoy-btns { display:flex; gap:5px; justify-content:center; margin-top:6px; flex-wrap:wrap; }
  .buoy-btns button { padding:4px 9px; font-size:12px; }
  .board-wrap { position:relative; width:576px; height:480px; border:2px solid #475569; border-radius:6px; overflow:hidden; background:#000; }
  .board-wrap img { width:100%; height:100%; display:block; pointer-events:none; }
  .grid-overlay { position:absolute; inset:0; display:grid; grid-template-columns:repeat(6,1fr); grid-template-rows:repeat(5,1fr); }
  .cell { border:1px solid rgba(255,255,255,.22); position:relative; cursor:crosshair; display:flex; flex-wrap:wrap; align-content:flex-start; gap:2px; padding:2px; }
  .cell:hover { background:rgba(255,255,255,.14); }
  .cell.has-active { box-shadow:inset 0 0 0 3px #facc15; background:rgba(250,204,21,.16); }
  .pill { font-size:10px; font-weight:700; padding:1px 4px; border-radius:3px; color:#000; line-height:1.15; box-shadow:0 1px 2px rgba(0,0,0,.7); }
  .actions { width:100%; display:flex; gap:8px; justify-content:center; flex-wrap:wrap; margin-top:4px; }
  .panel { background:var(--card); border:1px solid var(--bd); border-radius:10px; padding:12px; display:flex; flex-direction:column; gap:8px; max-height:calc(100vh - 120px); overflow-y:auto; }
  .ref-card { background:#0b111b; border:1px solid #1e3a5f; border-radius:8px; padding:9px; display:flex; flex-direction:column; gap:6px; position:sticky; top:0; z-index:5; box-shadow:0 4px 12px rgba(0,0,0,.55); }
  .ref-head { display:flex; justify-content:space-between; align-items:center; gap:6px; }
  .ref-title { font-size:14px; font-weight:700; color:#fde047; }
  .ref-sub { font-size:11px; color:#93c5fd; }
  .ref-imgs { display:flex; gap:8px; align-items:center; justify-content:center; }
  .ref-box { display:flex; flex-direction:column; align-items:center; gap:3px; }
  .ref-box span { font-size:10px; color:var(--muted); }
  .ref-orb { width:104px; height:104px; object-fit:contain; border-radius:8px; border:1px solid #334155; background:#05080f; cursor:zoom-in; }
  .ref-demo { width:268px; height:186px; object-fit:contain; border-radius:8px; border:1px solid #334155; background:#05080f; cursor:zoom-in; }
  .ref-tip { font-size:12px; color:#e2e8f0; line-height:1.45; background:#111827; padding:6px 8px; border-radius:6px; border-left:3px solid var(--acc); }
  .sec-title { font-size:12px; font-weight:700; color:var(--acc); text-transform:uppercase; letter-spacing:.5px; margin-top:4px; }
  .brush-grid { display:grid; grid-template-columns:repeat(2,1fr); gap:6px; }
  .brush-btn { display:flex; align-items:center; gap:8px; padding:4px 7px; font-size:12px; text-align:left; border-radius:7px; min-height:48px; }
  .brush-btn img.b-ico { width:38px; height:38px; border-radius:6px; object-fit:contain; background:#05080f; border:1px solid #334155; flex-shrink:0; }
  .brush-btn .b-txt { display:flex; flex-direction:column; gap:1px; overflow:hidden; }
  .brush-btn .b-name { font-weight:600; color:#f1f5f9; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
  .brush-btn .b-tag { font-size:10px; color:#94a3b8; display:flex; align-items:center; gap:4px; }
  .dot { width:8px; height:8px; border-radius:50%; flex-shrink:0; display:inline-block; }
  .kbd { background:#0d1117; border:1px solid #484f58; border-radius:4px; padding:1px 5px; font-size:11px; color:#c9d1d9; }
  .toast { position:fixed; bottom:18px; right:18px; background:#14532d; color:#dcfce7; border:1px solid #22c55e; padding:10px 16px; border-radius:8px; font-size:13px; font-weight:600; display:none; z-index:99; max-width:460px; }
  .modal-bg { position:fixed; inset:0; background:rgba(0,0,0,.72); display:none; align-items:center; justify-content:center; z-index:100; }
  .modal { background:#161b22; border:1px solid var(--bd); border-radius:10px; padding:18px; max-width:860px; width:92%; max-height:85vh; overflow:auto; }
  table { width:100%; border-collapse:collapse; font-size:12px; margin-top:8px; }
  th, td { border:1px solid var(--bd); padding:4px 8px; text-align:left; }
  th { background:#0d1117; color:var(--acc); }
</style>
</head>
<body>
<header>
  <div>
    <div class="title">🎯 AutoDora-NEXT · BoardMasterV4 68维 + #87成员浮标 快速补标台</div>
    <div class="subtitle">100% 纯真实素材 · 拖动涂抹格子 · 仅标缺口状态（基础属性/种族自动保留）· 不会启动训练</div>
  </div>
  <div class="top-btns">
    <label style="cursor:pointer;">
      <input type="file" id="uploadInput" accept="image/*" style="display:none" multiple />
      <button type="button" onclick="document.getElementById('uploadInput').click()">📱 上传手机截图</button>
    </label>
    <button type="button" id="btnFlicker" onclick="toggleFrame()">🔄 切换 A/B 帧 (<span class="kbd">Space</span>)</button>
    <button type="button" class="success" id="btnMerge" onclick="mergeToDataset()">⚡ 一键合入 V4 纯真实数据集并看验收表</button>
  </div>
</header>

<div class="tabs" id="topicTabs"></div>

<div class="main">
  <div class="stage">
    <div class="hint-bar">
      <span id="topicHint">加载中...</span>
      <span id="frameIndicator" style="font-weight:700;color:#fde047;">Frame A</span>
    </div>
    <div class="meta-row">
      <div id="itemMeta">-</div>
      <div style="display:flex;gap:6px;align-items:center;">
        <button onclick="prevItem()">⬅ 上一张</button>
        <span id="idxLabel">0 / 0</span>
        <button onclick="nextItem()">下一张 ➡</button>
        <button onclick="jumpNextTodo()" title="跳到本专题下一张未标帧">⏭ 下一未标</button>
      </div>
    </div>

    <div class="teambar-box" id="teamBarBox" style="display:none;">
      <div style="font-size:12px;color:#93c5fd;margin-bottom:4px;display:flex;justify-content:space-between;">
        <span><b>#87 队伍头像栏成员起动浮标</b>（点击头像列或按数字键 <span class="kbd">0</span>=无, <span class="kbd">1~6</span>=列1~6）</span>
        <span id="buoyStatusLbl" style="font-weight:700;color:#fde047;">未标</span>
      </div>
      <div class="teambar-wrap">
        <img id="tbImg" src="" alt="team bar" />
        <div class="tb-cols" id="tbCols"></div>
      </div>
      <div class="buoy-btns" id="buoyBtns"></div>
    </div>

    <div class="board-wrap" id="boardWrap">
      <img id="boardImg" src="" alt="board" />
      <div class="grid-overlay" id="gridOverlay"></div>
    </div>

    <div class="actions">
      <button onclick="selectAllActiveBrush()">🖌 全盘涂当前画笔</button>
      <button onclick="clearActiveBrush()">🧹 清除当前画笔</button>
      <button onclick="clearAllCells()">🗑 清空本帧格子</button>
      <button class="primary" onclick="saveAndNext('verified')">✅ 确认保存并下一张 (<span class="kbd">Enter</span>)</button>
      <button onclick="saveAndNext('negative')">⭕ 本帧无此状态(纯负样本) (<span class="kbd">N</span>)</button>
      <button class="warn" onclick="saveAndNext('skip')">⏭ 废帧/过渡帧跳过 (<span class="kbd">S</span>)</button>
    </div>
  </div>

  <div class="panel">
    <div class="ref-card" id="refCard">
      <div class="ref-head">
        <span class="ref-title" id="refTitle">标准参考图</span>
        <span class="ref-sub">悬停任意画笔即切换 · 点击图片可放大</span>
      </div>
      <div class="ref-imgs">
        <div class="ref-box">
          <img id="refOrbImg" class="ref-orb" src="" alt="标准单珠/图标" onclick="zoomImage(this.src, document.getElementById('refTitle').textContent + ' · 标准单珠/图标')" />
          <span>单珠 / 官方图标</span>
        </div>
        <div class="ref-box">
          <img id="refDemoImg" class="ref-demo" src="" alt="官方实机盘面图" onclick="zoomImage(this.src, document.getElementById('refTitle').textContent + ' · 官方百科实机图')" />
          <span>官方《神魔百科》实机盘面图</span>
        </div>
      </div>
      <div class="ref-tip" id="refTip">点击或悬停下方任意特殊珠画笔，立即显示真实游戏标准图案与识别特征。</div>
    </div>

    <div class="sec-title">🆕 V4 新增 14 类特殊状态 / 地形</div>
    <div class="brush-grid" id="brushesExtra"></div>

    <div class="sec-title">🔖 6 类敌技右上角标印记（单格互斥）</div>
    <div class="brush-grid" id="brushesMark"></div>

    <div class="sec-title">⚡ 稀有老特殊珠 / 地形补强</div>
    <div class="brush-grid" id="brushesOld"></div>

    <div style="font-size:11px;color:var(--muted);line-height:1.45;border-top:1px solid var(--bd);padding-top:6px;">
      <b>快捷键：</b><span class="kbd">拖动</span>涂抹 · <span class="kbd">Space</span>切A/B帧 · <span class="kbd">0~6</span>标头像浮标 · <span class="kbd">Enter</span>保存下一张 · <span class="kbd">N</span>无此状态 · <span class="kbd">S</span>跳废帧
    </div>
  </div>
</div>

<div class="toast" id="toast"></div>
<div class="modal-bg" id="zoomModal" onclick="this.style.display='none'">
  <div class="modal" style="max-width:680px;text-align:center;" onclick="event.stopPropagation()">
    <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px;">
      <b id="zoomTitle" style="color:#fde047;">参考图放大</b>
      <button onclick="document.getElementById('zoomModal').style.display='none'">关闭</button>
    </div>
    <img id="zoomImg" src="" style="max-width:100%;max-height:70vh;border-radius:8px;border:1px solid #475569;" />
  </div>
</div>
<div class="modal-bg" id="mergeModal" onclick="if(event.target===this)this.style.display='none'">
  <div class="modal">
    <div style="display:flex;justify-content:space-between;align-items:center;">
      <h3 style="margin:0;color:#86efac;">✅ 已成功合入 100% 纯真实 V4 数据集！</h3>
      <button onclick="document.getElementById('mergeModal').style.display='none'">关闭</button>
    </div>
    <div id="mergeReportBody" style="margin-top:10px;font-size:13px;"></div>
  </div>
</div>

<script>
let BRUSHES = [];
let BRUSH_MAP = {};
let TOPICS = [];
let curTopic = null;
let curItems = [];
let curIdx = 0;
let curFrame = 'a';
let activeBrush = 'EXTRA:MIASMA';
let cellState = {};     // idx -> Set(brush_id)
let curBuoyCol = null;  // null=skip, -1=NONE, 0..5=COL_0..5
let isDragging = false;
let dragPaintMode = true; // true=add, false=remove

function showToast(msg, ok=true) {
  const t = document.getElementById('toast');
  t.textContent = msg;
  t.style.background = ok ? '#14532d' : '#7f1d1d';
  t.style.borderColor = ok ? '#22c55e' : '#ef4444';
  t.style.display = 'block';
  clearTimeout(window._tt);
  window._tt = setTimeout(() => t.style.display = 'none', 2600);
}

async function init() {
  const res = await fetch('/api/bootstrap').then(r => r.json());
  BRUSHES = res.brushes;
  BRUSHES.forEach(b => BRUSH_MAP[b.id] = b);
  TOPICS = res.topics;
  renderBrushes();
  renderTabs();
  buildBoardGrid();
  buildTeamBarControls();
  if (TOPICS.length) selectTopic(TOPICS[0].id);
}

function showRefPreview(bid) {
  const b = BRUSH_MAP[bid];
  if (!b) return;
  document.getElementById('refTitle').textContent = `${b.zh} (${b.short})`;
  document.getElementById('refOrbImg').src = `/api/ref_icon?id=${encodeURIComponent(bid)}&kind=orb`;
  document.getElementById('refDemoImg').src = `/api/ref_icon?id=${encodeURIComponent(bid)}&kind=demo`;
  document.getElementById('refTip').textContent = b.tip || '请对照上方官方标准图与盘面实拍标注。';
}

function zoomImage(src, title) {
  if (!src) return;
  document.getElementById('zoomTitle').textContent = title || '参考图放大';
  document.getElementById('zoomImg').src = src;
  document.getElementById('zoomModal').style.display = 'flex';
}

function renderBrushes() {
  const gEx = document.getElementById('brushesExtra');
  const gMk = document.getElementById('brushesMark');
  const gOl = document.getElementById('brushesOld');
  gEx.innerHTML = gMk.innerHTML = gOl.innerHTML = '';
  for (const b of BRUSHES) {
    const btn = document.createElement('button');
    btn.className = 'brush-btn' + (b.id === activeBrush ? ' active' : '');
    btn.dataset.bid = b.id;
    const icoUrl = `/api/ref_icon?id=${encodeURIComponent(b.id)}&kind=thumb`;
    btn.innerHTML = `<img class="b-ico" src="${icoUrl}" alt="${b.zh}" loading="lazy" /><span class="b-txt"><span class="b-name">${b.zh}</span><span class="b-tag"><span class="dot" style="background:${b.color}"></span>涂抹角标「${b.short}」</span></span>`;
    btn.onclick = () => setActiveBrush(b.id);
    btn.onmouseenter = () => showRefPreview(b.id);
    btn.onmouseleave = () => showRefPreview(activeBrush);
    if (b.group === 'extra') gEx.appendChild(btn);
    else if (b.group === 'mark') gMk.appendChild(btn);
    else gOl.appendChild(btn);
  }
  showRefPreview(activeBrush);
}

function setActiveBrush(bid) {
  activeBrush = bid;
  document.querySelectorAll('.brush-btn').forEach(el => {
    el.classList.toggle('active', el.dataset.bid === bid);
  });
  showRefPreview(bid);
  renderCells();
}

function renderTabs() {
  const wrap = document.getElementById('topicTabs');
  wrap.innerHTML = '';
  for (const t of TOPICS) {
    const el = document.createElement('div');
    el.className = 'tab' + (curTopic && curTopic.id === t.id ? ' active' : '') + (t.done >= 8 ? ' done' : '');
    el.innerHTML = `<span>${t.title}</span><span class="cnt">${t.done}/${t.total}</span>`;
    el.onclick = () => selectTopic(t.id);
    wrap.appendChild(el);
  }
}

async function selectTopic(tid) {
  const data = await fetch(`/api/topic?id=${encodeURIComponent(tid)}`).then(r => r.json());
  curTopic = data.topic;
  curItems = data.items;
  setActiveBrush(curTopic.default_brush);
  document.getElementById('topicHint').textContent = curTopic.target_hint;
  renderTabs();
  // Jump to first unannotated item if available
  const firstTodo = curItems.findIndex(x => !x.annotation);
  curIdx = firstTodo >= 0 ? firstTodo : 0;
  loadCurrentItem();
}

function buildBoardGrid() {
  const grid = document.getElementById('gridOverlay');
  grid.innerHTML = '';
  for (let i = 0; i < 30; i++) {
    const c = document.createElement('div');
    c.className = 'cell';
    c.dataset.ci = i;
    c.onmousedown = (e) => {
      e.preventDefault();
      isDragging = true;
      const curSet = cellState[i] || new Set();
      dragPaintMode = !curSet.has(activeBrush);
      applyBrushToCell(i, dragPaintMode);
    };
    c.onmouseenter = () => {
      if (isDragging) applyBrushToCell(i, dragPaintMode);
    };
    grid.appendChild(c);
  }
  window.addEventListener('mouseup', () => isDragging = false);
}

function buildTeamBarControls() {
  const cols = document.getElementById('tbCols');
  const btns = document.getElementById('buoyBtns');
  cols.innerHTML = '';
  btns.innerHTML = '';
  for (let c = 0; c < 6; c++) {
    const d = document.createElement('div');
    d.className = 'tb-col';
    d.dataset.col = c;
    d.innerHTML = `<span class="lbl">列${c+1}</span>`;
    d.onclick = () => setBuoyCol(c);
    cols.appendChild(d);
  }
  const opts = [
    {v: -1, lbl: '无浮标 (0)'},
    {v: 0, lbl: '列1 (1)'},
    {v: 1, lbl: '列2 (2)'},
    {v: 2, lbl: '列3 (3)'},
    {v: 3, lbl: '列4 (4)'},
    {v: 4, lbl: '列5 (5)'},
    {v: 5, lbl: '列6 (6)'},
    {v: null, lbl: '不标浮标'},
  ];
  for (const o of opts) {
    const b = document.createElement('button');
    b.dataset.bval = String(o.v);
    b.textContent = o.lbl;
    b.onclick = () => setBuoyCol(o.v);
    btns.appendChild(b);
  }
}

function setBuoyCol(v) {
  curBuoyCol = v;
  document.querySelectorAll('.tb-col').forEach(el => {
    el.classList.toggle('sel', v !== null && Number(el.dataset.col) === v);
  });
  document.querySelectorAll('#buoyBtns button').forEach(el => {
    el.classList.toggle('active', el.dataset.bval === String(v));
  });
  const lbl = document.getElementById('buoyStatusLbl');
  lbl.textContent = v === null ? '不标浮标(跳过)' : (v === -1 ? '⭕ 无浮标 (NONE)' : `✅ 成员浮标在 第 ${v+1} 列 (COL_${v})`);
}

function applyBrushToCell(ci, add) {
  if (!cellState[ci]) cellState[ci] = new Set();
  if (add) {
    // Corner marks are mutually exclusive per cell!
    if (activeBrush.startsWith('MARK:')) {
      for (const ex of Array.from(cellState[ci])) {
        if (ex.startsWith('MARK:')) cellState[ci].delete(ex);
      }
    }
    cellState[ci].add(activeBrush);
  } else {
    cellState[ci].delete(activeBrush);
  }
  renderCells();
}

function renderCells() {
  document.querySelectorAll('.cell').forEach(el => {
    const ci = Number(el.dataset.ci);
    const s = cellState[ci] || new Set();
    el.classList.toggle('has-active', s.has(activeBrush));
    el.innerHTML = '';
    for (const bid of s) {
      const bm = BRUSH_MAP[bid];
      if (!bm) continue;
      const p = document.createElement('span');
      p.className = 'pill';
      p.style.background = bm.color;
      p.textContent = bm.short;
      el.appendChild(p);
    }
  });
}

function selectAllActiveBrush() {
  for (let i = 0; i < 30; i++) applyBrushToCell(i, true);
}
function clearActiveBrush() {
  for (let i = 0; i < 30; i++) applyBrushToCell(i, false);
}
function clearAllCells() {
  cellState = {};
  renderCells();
}

function loadCurrentItem() {
  const idxLbl = document.getElementById('idxLabel');
  const metaEl = document.getElementById('itemMeta');
  if (!curItems.length) {
    idxLbl.textContent = '0 / 0';
    metaEl.innerHTML = '本专题暂无图片，可点击右上角「上传手机截图」添加！';
    document.getElementById('boardImg').src = '';
    document.getElementById('teamBarBox').style.display = 'none';
    cellState = {};
    renderCells();
    return;
  }
  curIdx = Math.max(0, Math.min(curItems.length - 1, curIdx));
  const it = curItems[curIdx];
  idxLbl.textContent = `${curIdx + 1} / ${curItems.length}`;
  const stBadge = it.annotation
    ? `<span class="badge ${it.annotation.status}">${it.annotation.status === 'verified' ? '已标' : (it.annotation.status === 'negative' ? '纯负样本' : '已跳过')}</span>`
    : `<span class="badge" style="background:#334155;color:#cbd5e1;">待标</span>`;
  metaEl.innerHTML = `<span class="badge ${it.split}">${it.split.toUpperCase()}</span> ${stBadge} <b>${it.video_id}</b> · ${it.source_tag}`;

  curFrame = 'a';
  updateImages(it);

  // Restore saved state or clean default
  cellState = {};
  if (it.annotation && it.annotation.cells) {
    for (const [k, arr] of Object.entries(it.annotation.cells)) {
      cellState[Number(k)] = new Set(arr);
    }
  }
  renderCells();

  const tbBox = document.getElementById('teamBarBox');
  if (it.has_team_bar) {
    tbBox.style.display = 'block';
    const savedBuoy = (it.annotation && it.annotation.buoy_col !== undefined) ? it.annotation.buoy_col : null;
    setBuoyCol(savedBuoy);
  } else {
    tbBox.style.display = 'none';
    curBuoyCol = null;
  }
}

function updateImages(it) {
  if (!it) return;
  const q = `id=${encodeURIComponent(it.id)}&which=board_${curFrame}`;
  document.getElementById('boardImg').src = `/api/img?${q}`;
  if (it.has_team_bar) {
    document.getElementById('tbImg').src = `/api/img?id=${encodeURIComponent(it.id)}&which=tb_${curFrame}`;
  }
  document.getElementById('frameIndicator').textContent = curFrame === 'a' ? 'Frame A (Space 切 B)' : 'Frame B (Space 切 A)';
}

function toggleFrame() {
  if (!curItems.length) return;
  curFrame = (curFrame === 'a') ? 'b' : 'a';
  updateImages(curItems[curIdx]);
}

function prevItem() { if (curIdx > 0) { curIdx--; loadCurrentItem(); } }
function nextItem() { if (curIdx < curItems.length - 1) { curIdx++; loadCurrentItem(); } }
function jumpNextTodo() {
  for (let i = curIdx + 1; i < curItems.length; i++) {
    if (!curItems[i].annotation) { curIdx = i; loadCurrentItem(); return; }
  }
  const first = curItems.findIndex(x => !x.annotation);
  if (first >= 0) { curIdx = first; loadCurrentItem(); }
  else showToast('本专题已全部处理完毕！');
}

async function saveAndNext(status) {
  if (!curItems.length) return;
  const it = curItems[curIdx];
  const cellsObj = {};
  const verifiedBrushes = new Set([activeBrush]);
  if (status === 'verified') {
    for (const [k, s] of Object.entries(cellState)) {
      if (s.size > 0) {
        cellsObj[k] = Array.from(s);
        for (const b of s) verifiedBrushes.add(b);
      }
    }
  }
  const payload = {
    item_id: it.id,
    status,
    verified_brushes: Array.from(verifiedBrushes),
    cells: cellsObj,
    buoy_col: it.has_team_bar ? curBuoyCol : null,
  };
  const saved = await fetch('/api/save', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(payload),
  }).then(r => r.json());
  it.annotation = saved.annotation;
  TOPICS = saved.topics;
  renderTabs();
  showToast(status === 'verified' ? `已保存 (${Object.keys(cellsObj).length} 格)` : (status === 'negative' ? '已标为纯净负样本' : '已跳过废帧'));
  if (curIdx < curItems.length - 1) { curIdx++; loadCurrentItem(); }
  else loadCurrentItem();
}

async function mergeToDataset() {
  const btn = document.getElementById('btnMerge');
  btn.disabled = true;
  btn.textContent = '⏳ 正在写入纯真实 NPZ 并刷新验收表...';
  try {
    const res = await fetch('/api/merge', {method: 'POST'}).then(r => r.json());
    const lt = res.live_table;
    let html = `<p><b>已更新原帧：</b>${JSON.stringify(res.patched)} ｜ <b>新增补帧：</b>${JSON.stringify(res.appended)}</p>`;
    html += `<p><b>本次人工新增真格：</b>${JSON.stringify(res.brush_cells_added)}</p>`;
    html += `<p><b>#87 成员浮标统计：</b>train=${JSON.stringify(lt['6x5_train'].buoy)} ｜ val=${JSON.stringify(lt['6x5_val'].buoy)}</p>`;
    html += `<table><tr><th>维度类别</th><th>6x5 Train 真格</th><th>6x5 Val 真格</th></tr>`;
    for (const [k, v] of Object.entries(lt['6x5_train'].extra_states_pos)) {
      html += `<tr><td>[V4新状态] ${k}</td><td><b>${v}</b></td><td><b>${lt['6x5_val'].extra_states_pos[k]}</b></td></tr>`;
    }
    for (const [k, v] of Object.entries(lt['6x5_train'].corner_marks)) {
      if (k === 'NONE') continue;
      html += `<tr><td>[角标印记] ${k}</td><td><b>${v}</b></td><td><b>${lt['6x5_val'].corner_marks[k]}</b></td></tr>`;
    }
    for (const [k, v] of Object.entries(lt['6x5_train'].scarce_haz_ovl)) {
      html += `<tr><td>[稀有补强] ${k}</td><td><b>${v}</b></td><td><b>${lt['6x5_val'].scarce_haz_ovl[k]}</b></td></tr>`;
    }
    html += `</table>`;
    document.getElementById('mergeReportBody').innerHTML = html;
    document.getElementById('mergeModal').style.display = 'flex';
    showToast('✅ 已合入 boards_6x5_pure_real_v4_{train,val}.npz！');
  } catch (e) {
    showToast('合入失败: ' + e, false);
  } finally {
    btn.disabled = false;
    btn.textContent = '⚡ 一键合入 V4 纯真实数据集并看验收表';
  }
}

document.getElementById('uploadInput').addEventListener('change', async (e) => {
  const files = Array.from(e.target.files || []);
  if (!files.length) return;
  let okCnt = 0;
  for (const f of files) {
    const b64 = await new Promise((resolve) => {
      const fr = new FileReader();
      fr.onload = () => resolve(String(fr.result).split(',')[1]);
      fr.readAsDataURL(f);
    });
    const res = await fetch('/api/upload_phone_frame', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({filename: f.name, image_b64: b64, split: 'train'}),
    }).then(r => r.json());
    if (res.ok) okCnt++;
    else showToast(res.error || '上传失败', false);
  }
  e.target.value = '';
  if (okCnt > 0) {
    showToast(`已成功导入 ${okCnt} 张真机截图！`);
    await init();
    selectTopic('phone_uploads');
  }
});

window.addEventListener('keydown', (e) => {
  if (e.target && ['INPUT', 'TEXTAREA'].includes(e.target.tagName)) return;
  if (e.code === 'Space') { e.preventDefault(); toggleFrame(); }
  else if (e.key === 'Enter') { e.preventDefault(); saveAndNext('verified'); }
  else if (e.key === 'n' || e.key === 'N') { e.preventDefault(); saveAndNext('negative'); }
  else if (e.key === 's' || e.key === 'S') { e.preventDefault(); saveAndNext('skip'); }
  else if (e.key === 'ArrowLeft') { e.preventDefault(); prevItem(); }
  else if (e.key === 'ArrowRight') { e.preventDefault(); nextItem(); }
  else if (e.key >= '0' && e.key <= '6' && curItems.length && curItems[curIdx].has_team_bar) {
    e.preventDefault();
    const num = Number(e.key);
    setBuoyCol(num === 0 ? -1 : num - 1);
  }
});

init();
</script>
</body>
</html>
"""


def make_handler(state: GapAnnotatorState):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            return

        def _send_json(self, obj: Any, code: int = 200) -> None:
            body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            u = urlparse(self.path)
            if u.path == "/":
                body = HTML_PAGE.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if u.path == "/api/bootstrap":
                enriched = [{**b, "tip": (BRUSH_REF_MAP.get(b["id"]) or {}).get("tip", "")} for b in BRUSHES]
                self._send_json({"brushes": enriched, "topics": state.get_topics_summary()})
                return
            if u.path == "/api/ref_icon":
                qs = parse_qs(u.query)
                bid = (qs.get("id") or [""])[0]
                kind = (qs.get("kind") or ["thumb"])[0]
                png = state.get_ref_icon_bytes(bid, kind)
                if png is None:
                    self.send_error(404)
                    return
                self.send_response(200)
                self.send_header("Content-Type", "image/png")
                self.send_header("Cache-Control", "public, max-age=3600")
                self.send_header("Content-Length", str(len(png)))
                self.end_headers()
                self.wfile.write(png)
                return
            if u.path == "/api/topic":
                qs = parse_qs(u.query)
                tid = (qs.get("id") or [TOPICS[0]["id"]])[0]
                t_meta = next((t for t in TOPICS if t["id"] == tid), TOPICS[0])
                items = []
                for iid in state.topic_item_ids.get(t_meta["id"], []):
                    it = state.items_by_id[iid]
                    items.append({
                        "id": it["id"],
                        "split": it["split"],
                        "video_id": it["video_id"],
                        "source_tag": it["source_tag"],
                        "has_team_bar": it["has_team_bar"],
                        "annotation": state.annotations.get(iid),
                    })
                self._send_json({
                    "topic": {
                        "id": t_meta["id"],
                        "title": t_meta["title"],
                        "default_brush": t_meta["default_brush"],
                        "target_hint": t_meta["target_hint"],
                    },
                    "items": items,
                })
                return
            if u.path == "/api/img":
                qs = parse_qs(u.query)
                iid = (qs.get("id") or [""])[0]
                which = (qs.get("which") or ["board_a"])[0]
                if iid not in state.items_by_id:
                    self.send_error(404)
                    return
                png = state.get_image_bytes(iid, which)
                if png is None:
                    self.send_error(404)
                    return
                self.send_response(200)
                self.send_header("Content-Type", "image/png")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(png)))
                self.end_headers()
                self.wfile.write(png)
                return
            self.send_error(404)

        def do_POST(self) -> None:
            u = urlparse(self.path)
            clen = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(clen) if clen > 0 else b"{}"
            body = json.loads(raw.decode("utf-8")) if raw else {}
            if u.path == "/api/save":
                iid = body.get("item_id", "")
                if iid not in state.items_by_id:
                    self._send_json({"ok": False, "error": "unknown item_id"}, code=404)
                    return
                ann = state.save_annotation(iid, body)
                self._send_json({"ok": True, "annotation": ann, "topics": state.get_topics_summary()})
                return
            if u.path == "/api/merge":
                rep = state.merge_into_v4_npzs()
                self._send_json(rep)
                return
            if u.path == "/api/upload_phone_frame":
                try:
                    raw_img = base64.b64decode(body["image_b64"])
                    it = state.add_phone_upload(body.get("filename", "phone.png"), raw_img, split=body.get("split", "train"))
                    self._send_json({"ok": True, "item": it})
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, code=400)
                return
            self.send_error(404)

    return Handler


def main() -> None:
    ap = argparse.ArgumentParser(description="BoardMasterV4 68-dim + TeamBar Rapid Gap Annotator")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8769)
    args = ap.parse_args()

    t0 = time.time()
    state = GapAnnotatorState()
    summary = state.get_topics_summary()
    total_q = sum(x["total"] for x in summary)
    print(f"[V4GapAnnotator] Loaded {len(state.items_by_id)} unique real frames across {len(summary)} topics ({total_q} slots) in {time.time() - t0:.1f}s", flush=True)
    for t in summary:
        print(f"  - {t['title']:22s}: total={t['total']:3d} done={t['done']:2d}", flush=True)
    server = ThreadingHTTPServer((args.host, args.port), make_handler(state))
    print(f"[V4GapAnnotator] Listening on http://{args.host}:{args.port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
