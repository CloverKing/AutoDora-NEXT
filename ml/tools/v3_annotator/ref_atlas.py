"""
Dynamic Reference Icon & Standard On-Board Runestone Artwork Atlas for `ml.tools.v3_annotator`.

Design & Copyright Safety (`AGENTS.md`):
  - NEVER stores copyrighted game images in `static/` or Git.
  - Dynamically extracts / composites crisp `112x112` standard reference images at runtime from
    local gitignored assets (`backups/tos_encyclopedia/`, `backups/user_training_media/`,
    `backups/enemy_skill_ocr_backup/`, `ml/datasets/phase4_v1/`, `ml/datasets/phase4_v2/`) into
    gitignored workspace cache (`ml/datasets/v3_annotator_workspace/ref_icons/`).
  - For Special Runestones (`HAZARD`) and Cross-Cell Terrains (`OVERLAY`), provides **BOTH**:
      1) `group=HAZARD / OVERLAY`: Razor-sharp **on-board runestone / terrain appearance** (`版面上清晰的符石图像`)
      2) `group=SKILL_SUB`: Exact 1-to-1 **paired official enemy skill icon** (`对应敌技图标`)
  - For tiny corner features (`7 Official Races` and `4 Corner Marks`), renders the clean
    on-board orb together with a `2.3x` magnified gold-ring callout of the top-right medallion.
  - Gracefully falls back to clean programmatic vector icons when `backups/` is absent (e.g. CI
    or isolated unit tests), ensuring `/api/ref_icon` always returns `200 OK` (`image/webp`).
"""

from __future__ import annotations

from collections import deque
import io
import threading
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFont

from ml.schema import (
    ELEMENT_TO_IDX,
    HAZARD_TO_IDX,
    RACE_TO_IDX,
    SLICE_ELEMENT,
    SLICE_HAZARDS,
    SLICE_RACE,
    SLICE_TILE_OVERLAY,
    TILE_OVERLAY_TO_IDX,
    VARIANT_TO_IDX,
)
from ml.tools.v3_annotator.schema_v3 import ENEMY_ICON_V3_CLASSES

ICON_PX = 112

VISUAL_TIPS_BY_KEY: dict[str, str] = {
    # Special uncertain / tool brushes
    "SPECIAL:IGNORE_CELL": "整颗珠子被浮动提示或特效完全挡死时使用：跳过该格全部训练误差，保留同盘其余好珠子！",
    "SPECIAL:HAZ_UNCERTAIN": "仅跳过该格 17 类符石状态的训练误差，底色/种族等看得清的属性照常参与训练。",
    "SPECIAL:OVL_UNCERTAIN": "仅跳过该格 8 类跨格地形的训练误差，其余看得清的属性照常参与训练。",
    "SPECIAL:ERASE_STATES": "一键清除单元格上的叠加状态、地形、印记、种族与强弱化，恢复普通底色珠。",
    # Elements
    "ELEMENT:WATER": "水符石：蓝色水滴造型，内部为双勾水波纹（快捷键 1）",
    "ELEMENT:FIRE": "火符石：红色圆石造型，内部为三苗火焰纹（快捷键 2）",
    "ELEMENT:WOOD": "木符石：翠绿方圆造型，内部为十字叶片脉络（快捷键 3）",
    "ELEMENT:LIGHT": "光符石：金黄八角星造型，内部为十字星芒纹（快捷键 4）",
    "ELEMENT:DARK": "暗符石：紫色多棱石造型，内部为弯月纹（快捷键 5）",
    "ELEMENT:HEART": "心符石：粉红方石造型，内部为饱满爱心纹（快捷键 6）",
    "ELEMENT:HIDDEN": "隐藏符石：暗灰金属黑影球遮蔽珠面，按住转珠时才显露真色（快捷键 Q）",
    "ELEMENT:EMPTY": "空洞无珠格：棋盘格内无符石，露出深黑底板",
    "ELEMENT:UNKNOWN": "底色看不清(免算)：底色被强光或弹窗完全遮住时点涂，仅免算底色误差",
    # Variants
    "VARIANT:NORMAL": "普通符石：标准珠面，无强化十字高光星芒，也无弱化灰暗减号纹",
    "VARIANT:ENCHANTED": "强化符石(+)：珠面带有明亮十字星芒与高光闪点（快捷键 E）",
    "VARIANT:WEAKENED": "弱化符石(-)：珠体褪色雾化，表面带暗色减号或枯萎纹（快捷键 W）",
    "VARIANT:UNCERTAIN": "变体看不清(免算)：分辨不出是否强化/弱化时使用，保留底色与种族训练（快捷键 U）",
    # 7 Official Races
    "RACE:NONE": "无种族符石：珠体右上角干净，无圆形金属种族徽章",
    "RACE:GOD": "神族圆章(键G)：右上金边圆章内为【展开双翼羽翅】图案（右上已 2.3× 放大！）",
    "RACE:DEMON": "魔族圆章(键M)：右上圆章内为【恶魔双弯角/蝠翼】图案（右上已 2.3× 放大！）",
    "RACE:HUMAN": "人类圆章(键H)：右上圆章内为【交叉圣剑与盾徽】图案（右上已 2.3× 放大！）",
    "RACE:BEAST": "兽族圆章(键B)：右上圆章内为【三趾野兽爪印】图案（右上已 2.3× 放大！）",
    "RACE:DRAGON": "龙族圆章(键L)：右上圆章内为【盘龙侧首与龙角】图案（右上已 2.3× 放大！）",
    "RACE:ELF": "妖精圆章(键F)：右上圆章内为【蝴蝶双翅/花瓣】图案（右上已 2.3× 放大！）",
    "RACE:MACHINA": "机械圆章(键J)：右上圆章内为【精密咬合齿轮】图案（右上已 2.3× 放大！）",
    "RACE:UNCERTAIN": "种族看不清(免算)：右上角被遮挡或模糊不清时使用，仅免算种族误差",
    # 17 Hazards
    "HAZARD:WEATHERED": "风化符石：版面珠体覆盖X形银灰风沙裂痕，不可移动、触碰即停",
    "HAZARD:ELECTRIFIED": "电击符石：版面珠体缠绕青白闪电弧（按 Space 切换 A/B 帧可见明显电光跳动！）",
    "HAZARD:FROZEN": "冻结(待冻态)：版面珠体罩着亮白冰晶格，内部底色可见且本回合仍可移动消除",
    "HAZARD:ICE_SEALED": "冰封(封死态)：版面珠体被深紫晶脉厚冰彻底封死，3 回合内不可移动或消除",
    "HAZARD:BLOOD_DRAIN_LOCKED": "化血/锁定符石：版面珠体四周包覆银灰金属石壳藤锁，中央仍露出底色珠心",
    "HAZARD:PETRIFIED": "石化符石：版面上整颗变为暗黑熔岩裂纹巨石，需四邻消除解层",
    "HAZARD:BOMB": "爆破炸弹：版面珠体嵌有灰黑六角机械地雷环与中央红核，触碰即扣血",
    "HAZARD:QUESTION": "问号珠(?)：版面上呈深青黑球体、中央印有醒目亮白色「?」问号",
    "HAZARD:BLACK_WHITE": "黑白灰度：幽闭空间下版面全褪为黑白灰阶，请结合珠内暗纹标出真实水火木光暗心底色！",
    "HAZARD:PURGATORY_FIRE": "炼狱之火：版面符石笼罩耀眼紫白/洋红色烈焰光柱，触碰即死",
    "HAZARD:EVIL_ENERGY": "邪恶能量：版面暗黑珠体外溢青蓝色幽魂鬼火光点，消除会减攻",
    "HAZARD:THORN": "荆棘/钢线：版面珠体横向缠绕带刺铁丝荆棘藤，每次触碰扣血",
    "HAZARD:COAGULATED": "凝结符石：版面整颗被不规则亮青蓝冰川硬壳包裹，需四邻消除解层",
    "HAZARD:FOAM": "泡沫符石：版面珠体被透明圆水泡包裹悬浮，可拖动换位、需四邻消除戳破",
    "HAZARD:LUMINOUS": "流光符石：版面珠体左上附着蓝金四角星晷徽记",
    "HAZARD:MAGIC_ORB": "魔力符石：版面珠体环绕亮青色/彩色魔法阵光环，每消除 1 粒额外 +3 Combo",
    "HAZARD:BLOOD_THORN": "刺血符石：版面珠体四周刺出猩红尖锐血晶刺，消除会扣血",
    # 8 Tile Overlays
    "OVERLAY:PUZZLE": "拼图框(键P)：版面上多格连通的亮金色凹凸拼图外框，支持鼠标左键拉框涂抹！",
    "OVERLAY:STORM": "暴风地形：版面格位上方笼罩灰白色旋转狂风气旋迷雾，触碰即停",
    "OVERLAY:SHATTERED": "碎裂地形：版面棋盘底板崩裂成漆黑放射状蛛网裂坑，内部符石无法消除",
    "OVERLAY:BURNING_TILE": "燃烧地形：版面格位四周燃起金橙色烈焰边框，经过即扣血",
    "OVERLAY:SCORCHING_TILE": "灼热地形：版面格位底板呈现碎裂熔岩火炭框，在格内消除会扣血",
    "OVERLAY:END_FORBIDDEN_BLOODBATH": "血浴地形：版面格位浸泡在暗红血池边框中，在此结束转珠则攻击无效",
    "OVERLAY:BLACK_HOLE": "黑洞地形：版面符石背后呈现紫黑色扭曲引力漩涡",
    "OVERLAY:TRAFFIC_LIGHT_MARKER": "起结漩涡(红绿灯)：版面格位带绿色起点漩涡(GO)与粉红终点漩涡(STOP)",
    # 4 Corner Marks
    "MARK:NONE": "无敌技角标印记",
    "MARK:CHASE": "追击/淡化印记：版面珠体右上角悬浮红底圣剑/阳气圆印（右上已放大！）",
    "MARK:GAZE": "凝视/净化印记：版面珠体右上角悬浮金黄圆月/阴气圆印（右上已放大！）",
    "MARK:SCORCH_MARK": "灼热/消炎印记：版面珠体右上角悬浮赤红火焰小圆印（右上已放大！）",
    "MARK:WEATHER_OMEN": "风化先兆/除雷印记：版面珠体右上角悬浮雷电/风沙小圆印（右上已放大！）",
    "MARK:UNCERTAIN": "印记看不清(免算)：右上角印记模糊难辨时使用，跳过显微印记切片导出",
}

# Studio `140x140` on-board runestone statuses (`backups/tos_encyclopedia/runestone_statuses_clean/`)
# Cropped directly WITHOUT flood-fill so dark orbs (Evil Energy, Petrified) stay 100% intact!
_DIRECT_STATUS_BOARD_ORB: dict[tuple[str, str], tuple[str, str]] = {
    ("HAZARD", "ELECTRIFIED"): ("status_01", "orb_0.png"),
    ("HAZARD", "WEATHERED"): ("status_02", "orb_0.png"),
    ("HAZARD", "FROZEN"): ("status_03", "orb_0.png"),
    ("HAZARD", "ICE_SEALED"): ("status_03", "orb_1.png"),
    ("HAZARD", "PETRIFIED"): ("status_04", "orb_0.png"),
    ("HAZARD", "COAGULATED"): ("status_05", "orb_0.png"),
    ("HAZARD", "BLOOD_DRAIN_LOCKED"): ("status_08", "orb_0.png"),
    ("HAZARD", "BOMB"): ("status_09", "orb_0.png"),
    ("HAZARD", "LUMINOUS"): ("status_11", "orb_0.png"),
    ("HAZARD", "EVIL_ENERGY"): ("status_12", "orb_0.png"),
    ("HAZARD", "FOAM"): ("status_13", "orb_0.png"),
    ("MARK", "CHASE"): ("status_14", "orb_0.png"),
    ("MARK", "GAZE"): ("status_15", "orb_0.png"),
}

# Exact 1-to-1 paired enemy skill icons (`group=SKILL_SUB`) for Special Runestones & Terrains
_PAIRED_SKILL_SUB_SOURCES: dict[str, list[str]] = {
    "ENCHANTED": ["ENC:003", "ICON151"],
    "WEAKENED": ["ICON407", "ICON776"],
    "WEATHERED": ["ICON196"],
    "ELECTRIFIED": ["ICON276", "ICON845"],
    "FROZEN": ["ICON002"],
    "ICE_SEALED": ["ICON002", "ICON198"],
    "BLOOD_DRAIN_LOCKED": ["ICON209", "ICON407"],
    "PETRIFIED": ["ICON001"],
    "BOMB": ["ICON197"],
    "QUESTION": ["ENC:044"],
    "BLACK_WHITE": ["ICON099", "ENC:048"],
    "PURGATORY_FIRE": ["ENC:059"],
    "EVIL_ENERGY": ["ICON407"],
    "THORN": ["ICON209"],
    "COAGULATED": ["ICON198", "ICON002"],
    "LUMINOUS": ["ICON758"],
    "PUZZLE": ["ENC:001", "ICON051"],
    "STORM": ["ENC:036"],
    "SHATTERED": ["ENC:035"],
    "BURNING_TILE": ["ENC:025", "ICON016"],
    "SCORCHING_TILE": ["ENC:028", "ICON722"],
    "END_FORBIDDEN_BLOODBATH": ["ENC:031", "ICON693"],
    "BLACK_HOLE": ["ENC:032"],
    "TRAFFIC_LIGHT_MARKER": ["ICON153", "ENC:030"],
}

# Mode 3 42-class official enemy skill icon sources
_PREFERRED_ENEMY_ICON_SOURCES: dict[str, list[str]] = {
    "ICON_PUZZLE": ["ENC:001", "ICON051"],
    "ICON_EXACT_COMBO": ["ICON1472", "ENC:021", "ICON064"],
    "ICON_MIN_COMBO": ["ICON103", "ENC:018", "ICON104"],
    "ICON_MAX_COMBO": ["ICON147", "ICON148"],
    "ICON_EQUAL_COMBO": ["ENC:009", "ICON225"],
    "ICON_NO_CASCADE": ["ENC:081", "ENC:066", "ICON1378"],
    "ICON_ANTI_FIRST_WAVE": ["ENC:010", "ENC:046", "ICON402"],
    "ICON_FORBID_ALL": ["ENC:062", "ICON021", "ICON107"],
    "ICON_FIVE_ELEMENTS": ["ENC:007", "ICON086"],
    "ICON_THREE_ELEMENTS": ["ENC:005", "ENC:006", "ICON092"],
    "ICON_ENCHANTED_BREAKTHROUGH": ["ENC:003", "ICON151"],
    "ICON_CROSS_SHIELD": ["ENC:014", "ICON868"],
    "ICON_FORBID_CROSS": ["SYNTH_FORBID_CROSS"],
    "ICON_L_SHAPE": ["ENC:016", "ICON1301"],
    "ICON_T_SHAPE": ["ENC:015", "ICON1307"],
    "ICON_SQUARE_2X2": ["ICON1376"],
    "ICON_SQUARE_3X3": ["SYNTH_SQUARE_3X3"],
    "ICON_DIGITAL_COUNT": ["ENC:013", "ICON1427"],
    "ICON_MAX_ELEM_ORBS": ["SYNTH_MAX_ELEM_ORBS"],
    "ICON_FULL_BOARD_CLEAR": ["ENC:012", "ICON615"],
    "ICON_CLEAR_ALL_ELEMENT": ["ENC:011", "ICON381"],
    "ICON_ORB_PROTECTION": ["ICON464", "STATUS:status_06"],
    "ICON_RACE_SHIELD": ["ICON410", "ICON411"],
    "ICON_UNMATCHABLE": ["ENC:023", "ICON597"],
    "ICON_STEP_LIMIT": ["ICON432", "ENC:060", "ICON1339"],
    "ICON_TRAFFIC_LIGHT": ["ICON153", "ENC:030", "ENC:029"],
    "ICON_CHAR_ORB_TERRAIN": ["ICON1511", "ENC:054", "ENC:078"],
    "ICON_STARTING_BUOY": ["ICON811", "ENC:087", "ICON750"],
    "ICON_BURNING_TRAIL": ["ENC:025", "ICON016"],
    "ICON_CORROSION_TRAIL": ["ENC:026", "ICON195"],
    "ICON_MONOCHROME_DISGUISE": ["ICON099", "ENC:048", "ICON202"],
    "ICON_COLUMN_CLEAR": ["ICON646", "ICON647"],
    "ICON_LUMINOUS": ["ICON758", "STATUS:status_11"],
    "ICON_WEAKENED_FORBID": ["ICON407", "ICON776"],
    "ICON_ORB_GROUP_SIZE": ["ICON207", "ICON208"],
    "ICON_WAVE1_KIND": ["ENC:058", "ENC:057", "ICON797"],
    "ICON_ELEM_BURST": ["ENC:067", "ICON1255"],
    "ICON_ODD_EVEN_COMBO": ["SYNTH_ODD_EVEN_COMBO"],
    "ICON_ELECTRIFIED_HINT": ["ICON276", "ICON845"],
    "ICON_FROZEN_PETRIFIED_HINT": ["ICON001", "ICON002"],
    "ICON_WEATHERED_BOMB_HINT": ["ICON196", "ICON197"],
    "ICON_TERRAIN_HAZARD_HINT": ["ENC:031", "ENC:032", "ICON693"],
}


def _load_font(size: int) -> Any:
    for cand in (
        "C:/Windows/Fonts/msyhbd.ttc",
        "C:/Windows/Fonts/msyh.ttc",
        "C:/Windows/Fonts/arialbd.ttf",
        "C:/Windows/Fonts/segoeui.ttf",
    ):
        if Path(cand).is_file():
            try:
                return ImageFont.truetype(cand, size=size)
            except Exception:
                pass
    return ImageFont.load_default()


def _clean_enc_skill_icon_rgba(im: Image.Image, crop_frac: float = 0.10) -> Image.Image:
    """Flood-fills uniform outer olive-grey card background on `enemy_skills/skill_*/icon.png`."""
    rgba = im.convert("RGBA")
    w, h = rgba.size
    dx, dy = int(round(w * crop_frac)), int(round(h * crop_frac))
    rgba = rgba.crop((dx, dy, w - dx, h - dy))
    arr = np.asarray(rgba, dtype=np.uint8).copy()
    ah, aw, _ = arr.shape
    if int(arr[..., 3].min()) < 180:
        return Image.fromarray(arr, mode="RGBA")

    corners = np.stack(
        [arr[0, 0, :3], arr[0, aw - 1, :3], arr[ah - 1, 0, :3], arr[ah - 1, aw - 1, :3]],
        axis=0,
    ).astype(np.float32)
    bg = corners.mean(axis=0)
    visited = np.zeros((ah, aw), dtype=bool)
    q: deque[tuple[int, int]] = deque()
    for x in range(aw):
        for y in (0, ah - 1):
            q.append((y, x))
            visited[y, x] = True
    for y in range(ah):
        for x in (0, aw - 1):
            if not visited[y, x]:
                q.append((y, x))
                visited[y, x] = True

    while q:
        cy, cx = q.popleft()
        if float(np.abs(arr[cy, cx, :3].astype(np.float32) - bg).mean()) <= 26.0:
            arr[cy, cx, 3] = 0
            for dy, dx in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                ny, nx = cy + dy, cx + dx
                if 0 <= ny < ah and 0 <= nx < aw and not visited[ny, nx]:
                    visited[ny, nx] = True
                    q.append((ny, nx))
    return Image.fromarray(arr, mode="RGBA")


def _make_dark_slate_canvas(size: int = ICON_PX) -> Image.Image:
    bg = Image.new("RGBA", (size, size), (20, 26, 36, 255))
    d = ImageDraw.Draw(bg)
    d.rounded_rectangle((1, 1, size - 2, size - 2), radius=12, fill=(24, 31, 44, 255), outline=(52, 68, 92, 255), width=2)
    return bg


def _composite_with_corner_zoom(
    tile_rgb: np.ndarray,
    zoom_box_frac: tuple[float, float, float, float] = (0.52, 0.0, 1.0, 0.48),
) -> Image.Image:
    """
    Renders the full on-board orb in the bottom-left (`68x68`) AND a `2.3x` circular gold-rimmed
    magnifier of the top-right medallion/mark in the upper-right (`64x64`).
    """
    canvas = _make_dark_slate_canvas(ICON_PX)
    h, w, _ = tile_rgb.shape
    orb_im = Image.fromarray(tile_rgb, mode="RGB").resize((68, 68), Image.Resampling.LANCZOS).convert("RGBA")
    orb_im = ImageEnhance.Sharpness(orb_im).enhance(1.3)
    canvas.alpha_composite(orb_im, (5, ICON_PX - 73))

    x0 = max(0, int(round(w * zoom_box_frac[0])))
    y0 = max(0, int(round(h * zoom_box_frac[1])))
    x1 = min(w, int(round(w * zoom_box_frac[2])))
    y1 = min(h, int(round(h * zoom_box_frac[3])))
    crop = Image.fromarray(tile_rgb[y0:y1, x0:x1], mode="RGB").resize((64, 64), Image.Resampling.LANCZOS)
    crop = ImageEnhance.Contrast(crop).enhance(1.15)
    crop = ImageEnhance.Sharpness(crop).enhance(1.5)

    mask = Image.new("L", (64, 64), 0)
    ImageDraw.Draw(mask).ellipse((2, 2, 61, 61), fill=255)
    callout = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    callout.paste(crop.convert("RGBA"), (0, 0), mask)
    ImageDraw.Draw(callout).ellipse((1, 1, 62, 62), outline=(250, 204, 21, 255), width=3)
    canvas.alpha_composite(callout, (ICON_PX - 68, 4))
    return canvas


class ReferenceIconAtlas:
    """Thread-safe lazy builder & disk/RAM cache for all annotator reference images."""

    def __init__(self, repo_root: Path, cache_dir: Path) -> None:
        self.repo_root = Path(repo_root)
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._mem_cache: dict[tuple[str, str], bytes] = {}
        self._enc_board_cache: dict[int, Image.Image | None] = {}
        self._datasets_loaded = False
        self._v1: dict[str, np.ndarray] | None = None
        self._v2_clean_races: dict[str, np.ndarray] = {}

    def get_icon_webp(self, group: str, item_id: str) -> bytes:
        key = (group.upper().strip(), item_id.strip())
        if key in self._mem_cache:
            return self._mem_cache[key]

        safe_name = f"{key[0]}__{key[1]}_v5.webp".replace("/", "_")
        disk_path = self.cache_dir / safe_name
        if disk_path.is_file():
            data = disk_path.read_bytes()
            self._mem_cache[key] = data
            return data

        with self._lock:
            if key in self._mem_cache:
                return self._mem_cache[key]
            img = self._build_icon_image(key[0], key[1])
            buf = io.BytesIO()
            img.convert("RGBA").save(buf, format="WEBP", quality=92)
            data = buf.getvalue()
            try:
                disk_path.write_bytes(data)
            except Exception:
                pass
            self._mem_cache[key] = data
            return data

    def _get_enc_board(self, skill_num: int) -> Image.Image | None:
        """Extracts native ~864x720 (`144x144` per cell!) studio demonstration board from `skill_XXX/slide_1.png`."""
        if skill_num in self._enc_board_cache:
            return self._enc_board_cache[skill_num]
        p = self.repo_root / "backups" / "tos_encyclopedia" / "enemy_skills" / f"skill_{skill_num:03d}" / "slide_1.png"
        if not p.is_file():
            self._enc_board_cache[skill_num] = None
            return None
        try:
            from ml.tools.build_phase4_v2_board_dataset import has_6x5_grid_periodicity

            im = Image.open(p).convert("RGB")
            w, h = im.size
            left, right = int(round(w * 0.0305)), int(round(w * 0.9695))
            bw = right - left
            bh = int(round(bw * 5.0 / 6.0))
            best_y, best_sc = 0, -1e9
            for y0 in range(20, max(26, h - bh - 4), 6):
                cand = np.asarray(im.crop((left, y0, right, y0 + bh)).resize((384, 320), Image.Resampling.BILINEAR))
                _, sc = has_6x5_grid_periodicity(cand)
                if sc > best_sc:
                    best_sc, best_y = sc, y0
            board_crop = im.crop((left, best_y, right, best_y + bh))
            self._enc_board_cache[skill_num] = board_crop
            return board_crop
        except Exception:
            self._enc_board_cache[skill_num] = None
            return None

    def _crop_enc_cells(
        self,
        skill_num: int,
        r0: int,
        c0: int,
        r1: int | None = None,
        c1: int | None = None,
        pad_frac: float = 0.06,
    ) -> np.ndarray | None:
        bd = self._get_enc_board(skill_num)
        if bd is None:
            return None
        bw, bh = bd.size
        cw, ch = bw / 6.0, bh / 5.0
        r_end = (r0 + 1) if r1 is None else r1
        c_end = (c0 + 1) if c1 is None else c1
        px = cw * pad_frac
        py = ch * pad_frac
        x0 = max(0, int(round(c0 * cw - px)))
        y0 = max(0, int(round(r0 * ch - py)))
        x1 = min(bw, int(round(c_end * cw + px)))
        y1 = min(bh, int(round(r_end * ch + py)))
        return np.asarray(bd.crop((x0, y0, x1, y1)), dtype=np.uint8)

    def _crop_curated_frame_cell(self, rel_path: str, row: int, col: int) -> np.ndarray | None:
        p = self.repo_root / rel_path
        if not p.is_file():
            return None
        try:
            from ml.tools.extract_tos_dataset import detect_tos_board

            im = Image.open(p).convert("RGB")
            bx = detect_tos_board(np.asarray(im))
            if bx is None:
                return None
            bd = im.crop((bx.left, bx.top, bx.right, bx.bottom))
            bw, bh = bd.size
            cw, ch = bw / 6.0, bh / 5.0
            x0 = max(0, int(round(col * cw)))
            y0 = max(0, int(round(row * ch)))
            x1 = min(bw, int(round((col + 1) * cw)))
            y1 = min(bh, int(round((row + 1) * ch)))
            return np.asarray(bd.crop((x0, y0, x1, y1)), dtype=np.uint8)
        except Exception:
            return None

    def _ensure_datasets_loaded(self) -> None:
        if self._datasets_loaded:
            return
        self._datasets_loaded = True
        v1_path = self.repo_root / "ml" / "datasets" / "phase4_v1" / "train.npz"
        if v1_path.is_file():
            try:
                with np.load(v1_path) as d:
                    self._v1 = {
                        k: d[k]
                        for k in ("images", "is_rune", "element", "variant", "race", "hazards", "hazard_mask")
                    }
            except Exception:
                self._v1 = None

        v2_path = self.repo_root / "ml" / "datasets" / "phase4_v2" / "train_boards.npz"
        if v2_path.is_file():
            try:
                from ml.tools.build_phase4_v2_board_dataset import (
                    detect_race_medallion_cell64,
                    has_6x5_grid_periodicity,
                )
                from ml.tools.build_phase4_dataset import hsv_base_classify_cell

                with np.load(v2_path) as d:
                    boards = d["boards_a"]
                    targets = d["targets"]
                    rmask = d["race_mask"]

                for rname, ridx in RACE_TO_IDX.items():
                    if ridx == 0:
                        continue
                    best_sc = -1e9
                    best_tile: np.ndarray | None = None
                    for b_i in range(len(boards)):
                        if float(targets[b_i, :, 0].sum()) < 28.0:
                            continue
                        if float((rmask[b_i] * targets[b_i, :, SLICE_RACE[0] + ridx]).sum()) < 0.5:
                            continue
                        ok, p_sc = has_6x5_grid_periodicity(boards[b_i])
                        if not ok:
                            continue
                        for c_i in range(30):
                            if rmask[b_i, c_i] < 0.5 or targets[b_i, c_i, SLICE_RACE[0] + ridx] < 0.5:
                                continue
                            if float(targets[b_i, c_i, SLICE_HAZARDS[0]:SLICE_HAZARDS[1]].sum()) > 0.0:
                                continue
                            r, c = divmod(c_i, 6)
                            tile = boards[b_i, r * 64:(r + 1) * 64, c * 64:(c + 1) * 64]
                            has_med, _ = detect_race_medallion_cell64(tile)
                            if not has_med:
                                continue
                            el_name, el_conf, _, _ = hsv_base_classify_cell(
                                boards[b_i], (c + 0.5) * 64.0, (r + 0.5) * 64.0, 64.0, 64.0
                            )
                            if el_conf < 0.72:
                                continue
                            # Prefer deep-colored WATER/DARK/WOOD/FIRE base orbs so ivory-gold medallion pops!
                            dark_bonus = 12.0 if el_name in ("DARK", "WATER", "WOOD", "FIRE") else 0.0
                            sc = float(el_conf) * 20.0 + p_sc * 5.0 + dark_bonus
                            if sc > best_sc:
                                best_sc = sc
                                best_tile = tile.copy()
                        if best_sc > 30.0 and best_tile is not None:
                            break
                    if best_tile is not None:
                        self._v2_clean_races[rname] = best_tile
            except Exception:
                pass

    def _pick_v1_clean_rune(self, mask_1d: np.ndarray) -> np.ndarray | None:
        if self._v1 is None:
            return None
        valid = (self._v1["is_rune"] > 0.5) & mask_1d
        idxs = np.flatnonzero(valid)
        if len(idxs) == 0:
            return None
        imgs = self._v1["images"][idxs]
        # Prefer centered orb brightness over dark corners (rejects text/border artifacts!)
        best_i, best_sc = 0, -1e9
        for i, im in enumerate(imgs[:120]):
            f = im.astype(np.float32)
            center_v = float(f[16:48, 16:48].mean())
            corner_v = float(
                (f[:8, :8].mean() + f[:8, -8:].mean() + f[-8:, :8].mean() + f[-8:, -8:].mean()) * 0.25
            )
            sc = (center_v - corner_v)
            if sc > best_sc:
                best_sc, best_i = sc, i
        return imgs[best_i]

    def _render_board_crop_on_canvas(self, rgb_arr: np.ndarray) -> Image.Image:
        canvas = _make_dark_slate_canvas(ICON_PX)
        im = Image.fromarray(rgb_arr, mode="RGB").resize((ICON_PX - 8, ICON_PX - 8), Image.Resampling.LANCZOS)
        im = ImageEnhance.Sharpness(im).enhance(1.25)
        canvas.alpha_composite(im.convert("RGBA"), (4, 4))
        return canvas

    def _build_special_badge(self, sub_txt: str, color_rgb: tuple[int, int, int], is_eraser: bool = False) -> Image.Image:
        """Draws a crisp vector anti-aliased `⊘` (or eraser diamond) badge without relying on missing font glyphs."""
        canvas = _make_dark_slate_canvas(ICON_PX)
        d = ImageDraw.Draw(canvas)
        r, g, b = color_rgb
        d.rounded_rectangle(
            (8, 8, ICON_PX - 8, ICON_PX - 8),
            radius=14,
            fill=(r // 6, g // 6, b // 6, 235),
            outline=(r, g, b, 255),
            width=3,
        )
        cx, cy = ICON_PX // 2, 42
        if is_eraser:
            d.polygon([(cx, cy - 20), (cx + 22, cy), (cx, cy + 20), (cx - 22, cy)], outline=(r, g, b, 255), width=4)
            d.line((cx - 12, cy + 22, cx + 16, cy + 22), fill=(r, g, b, 255), width=4)
        else:
            rad = 20
            d.ellipse((cx - rad, cy - rad, cx + rad, cy + rad), outline=(r, g, b, 255), width=4)
            d.line((cx - 14, cy + 14, cx + 14, cy - 14), fill=(r, g, b, 255), width=4)
        font = _load_font(16)
        bbox = d.textbbox((0, 0), sub_txt, font=font)
        tw = bbox[2] - bbox[0]
        d.text(((ICON_PX - tw) // 2, ICON_PX - 34), sub_txt, font=font, fill=(241, 245, 249, 255))
        return canvas

    def _build_none_badge(self, sub_txt: str) -> Image.Image:
        canvas = _make_dark_slate_canvas(ICON_PX)
        d = ImageDraw.Draw(canvas)
        d.rounded_rectangle((10, 10, ICON_PX - 10, ICON_PX - 10), radius=14, fill=(30, 41, 59, 220), outline=(100, 116, 139, 255), width=2)
        cx, cy = ICON_PX // 2, 42
        d.ellipse((cx - 16, cy - 16, cx + 16, cy + 16), outline=(148, 163, 184, 220), width=3)
        font = _load_font(16)
        bbox = d.textbbox((0, 0), sub_txt, font=font)
        d.text(((ICON_PX - (bbox[2] - bbox[0])) // 2, ICON_PX - 34), sub_txt, font=font, fill=(203, 213, 225, 255))
        return canvas

    def _build_icon_image(self, group: str, item_id: str) -> Image.Image:
        # 1) Special uncertain / eraser / NONE badges (pure vector, zero missing font glyphs!)
        if group == "SPECIAL":
            if item_id == "IGNORE_CELL":
                return self._build_special_badge("整格跳过", (245, 158, 11))
            if item_id == "HAZ_UNCERTAIN":
                return self._build_special_badge("状态免算", (245, 158, 11))
            if item_id == "OVL_UNCERTAIN":
                return self._build_special_badge("地形免算", (245, 158, 11))
            if item_id == "ERASE_STATES":
                return self._build_special_badge("橡皮擦", (56, 189, 248), is_eraser=True)

        if item_id in ("UNCERTAIN", "UNKNOWN") and group in ("ELEMENT", "VARIANT", "RACE", "MARK"):
            lbl_map = {"ELEMENT": "底色免算", "VARIANT": "变体免算", "RACE": "种族免算", "MARK": "印记免算"}
            return self._build_special_badge(lbl_map[group], (245, 158, 11))

        # 2) Paired 1-to-1 Enemy Skill Icons (`group=SKILL_SUB`) & Mode-3 42 Enemy Icons (`group=ICON`)
        if group == "SKILL_SUB":
            for spec in _PAIRED_SKILL_SUB_SOURCES.get(item_id, []):
                im = self._render_enemy_source_spec(spec)
                if im is not None:
                    return im
            return self._build_fallback_vector_icon(group, item_id)

        if group == "ICON":
            for spec in _PREFERRED_ENEMY_ICON_SOURCES.get(item_id, []):
                im = self._render_enemy_source_spec(spec)
                if im is not None:
                    return im
            return self._build_fallback_vector_icon(group, item_id)

        # 3) Direct Studio `140x140` On-Board Runestone Statuses (`status_01..15`, no flood-fill!)
        if (group, item_id) in _DIRECT_STATUS_BOARD_ORB:
            folder, fname = _DIRECT_STATUS_BOARD_ORB[(group, item_id)]
            p = self.repo_root / "backups" / "tos_encyclopedia" / "runestone_statuses_clean" / folder / fname
            if p.is_file():
                im = Image.open(p).convert("RGB")
                w, h = im.size
                crop = np.asarray(im.crop((int(w * 0.06), int(h * 0.06), int(w * 0.94), int(h * 0.94))), dtype=np.uint8)
                if group == "MARK":
                    return _composite_with_corner_zoom(crop, zoom_box_frac=(0.48, 0.0, 1.0, 0.52))
                return self._render_board_crop_on_canvas(crop)

        # 4) Studio Encyclopedia On-Board Elements (`WATER..HEART`, `HIDDEN`, `EMPTY`)
        if group == "ELEMENT":
            enc_elem_coords: dict[str, tuple[int, int, int]] = {
                "HEART": (30, 2, 0),
                "DARK": (30, 2, 1),
                "WATER": (30, 2, 3),
                "LIGHT": (30, 2, 4),
                "WOOD": (30, 3, 2),
                "FIRE": (25, 3, 2),
            }
            if item_id in enc_elem_coords:
                sk, r, c = enc_elem_coords[item_id]
                crop = self._crop_enc_cells(sk, r, c, pad_frac=0.02)
                if crop is not None:
                    return self._render_board_crop_on_canvas(crop)
            if item_id == "HIDDEN":
                self._ensure_datasets_loaded()
                tile = self._pick_v1_clean_rune(self._v1["element"] == ELEMENT_TO_IDX["HIDDEN"]) if self._v1 else None
                if tile is not None:
                    return self._render_board_crop_on_canvas(tile)
            if item_id == "EMPTY":
                # Clean empty dark board slot (chessboard square with no orb)
                canvas = _make_dark_slate_canvas(ICON_PX)
                d = ImageDraw.Draw(canvas)
                d.rectangle((10, 10, ICON_PX - 10, ICON_PX - 10), fill=(26, 20, 18, 255), outline=(68, 54, 44, 255), width=3)
                d.rectangle((22, 22, ICON_PX - 22, ICON_PX - 22), outline=(45, 35, 30, 255), width=2)
                font = _load_font(15)
                d.text((28, ICON_PX // 2 - 10), "空洞无珠", font=font, fill=(148, 163, 184, 255))
                return canvas

        # 5) Variants (`NORMAL`, `ENCHANTED`, `WEAKENED`) — Clean On-Board Orbs
        if group == "VARIANT":
            if item_id == "NORMAL":
                crop = self._crop_enc_cells(25, 3, 2, pad_frac=0.02)
                if crop is not None:
                    return self._render_board_crop_on_canvas(crop)
            if item_id == "ENCHANTED":
                # `skill_003` (`強化符石盾`) studio enchanted `+` Water orb at (r=1, c=3)!
                crop = self._crop_enc_cells(3, 1, 3, pad_frac=0.02)
                if crop is not None:
                    return self._render_board_crop_on_canvas(crop)
            if item_id == "WEAKENED":
                p_wk = self.repo_root / "backups" / "tos_encyclopedia" / "runestone_statuses_clean" / "status_07" / "orb_0.png"
                if p_wk.is_file():
                    im = Image.open(p_wk).convert("RGB")
                    w, h = im.size
                    return self._render_board_crop_on_canvas(
                        np.asarray(im.crop((int(w * 0.06), int(h * 0.06), int(w * 0.94), int(h * 0.94))), dtype=np.uint8)
                    )

        # 6) 7 Official Races (`NONE`, `GOD..MACHINA`) — Verified Clean On-Board Orb + 2.3x Medallion Zoom!
        if group == "RACE":
            if item_id == "NONE":
                crop = self._crop_enc_cells(30, 2, 3, pad_frac=0.02)
                if crop is not None:
                    return self._render_board_crop_on_canvas(crop)
                return self._build_none_badge("无种族章")
            self._ensure_datasets_loaded()
            if item_id in self._v2_clean_races:
                return _composite_with_corner_zoom(self._v2_clean_races[item_id], zoom_box_frac=(0.46, 0.0, 0.99, 0.50))

        # 7) Remaining Special Runestone Hazards (`BLACK_WHITE`, `PURGATORY_FIRE`, `QUESTION`, `THORN`, `MAGIC_ORB`, `BLOOD_THORN`)
        if group == "HAZARD":
            if item_id == "BLACK_WHITE":
                # `skill_048` (`幽閉空間`) 2x2 monochrome orbs on board (`Water + Fire + Wood + Light`)!
                crop = self._crop_enc_cells(48, 2, 0, 4, 2, pad_frac=0.02)
                if crop is not None:
                    return self._render_board_crop_on_canvas(crop)
            if item_id == "PURGATORY_FIRE":
                crop = self._crop_enc_cells(59, 3, 1, pad_frac=0.08)
                if crop is not None:
                    return self._render_board_crop_on_canvas(crop)
            if item_id == "MAGIC_ORB":
                crop = self._crop_curated_frame_cell(
                    "backups/user_training_media/20261125_yt_verified_batch/C08_magic_orb/02_wanwu_magic_water_wood_bright.png",
                    4,
                    5,
                )
                if crop is not None:
                    return self._render_board_crop_on_canvas(crop)
            if item_id == "BLOOD_THORN":
                crop = self._crop_curated_frame_cell(
                    "backups/user_training_media/20261125_yt_user_batch2/C9_blood_spine_runestones/baolie_f026_t0177s_bloodspine_dark.png",
                    2,
                    3,
                )
                if crop is not None:
                    return self._render_board_crop_on_canvas(crop)
            if item_id == "THORN":
                crop = self._crop_curated_frame_cell(
                    "backups/user_training_media/20261124_thorn_6colors_complete/01_thorn_all_6colors_light_fire_complete.jpg",
                    2,
                    4,
                )
                if crop is not None:
                    return self._render_board_crop_on_canvas(crop)
            if item_id == "QUESTION":
                self._ensure_datasets_loaded()
                if self._v1 is not None:
                    hidx = HAZARD_TO_IDX[item_id]
                    tile = self._pick_v1_clean_rune(
                        (self._v1["hazard_mask"][:, hidx] > 0.5) & (self._v1["hazards"][:, hidx] > 0.5)
                    )
                    if tile is not None:
                        return self._render_board_crop_on_canvas(tile)

        # 8) 8 Cross-Cell Terrains (`OVERLAY`) — 100% Studio Clean Encyclopedia On-Board Crops!
        if group == "OVERLAY":
            ovl_enc_specs: dict[str, tuple[int, int, int, int | None, int | None, float]] = {
                "PUZZLE": (1, 1, 1, 3, 3, 0.08),                   # 2x2 golden jigsaw block on bright orbs!
                "BURNING_TILE": (25, 3, 0, None, None, 0.12),      # Burning flame border around orb!
                "SCORCHING_TILE": (28, 3, 0, None, None, 0.12),    # Scorching magma border around orb!
                "END_FORBIDDEN_BLOODBATH": (31, 4, 5, None, None, 0.12),  # Dark-red bloodbath pool cell!
                "BLACK_HOLE": (32, 4, 1, None, None, 0.12),        # Purple black-hole vortex behind Water orb!
                "SHATTERED": (35, 3, 0, None, None, 0.10),         # Spiderweb shattered pit on board!
                "STORM": (36, 2, 4, 4, 6, 0.04),                   # 2x2 storm tornado next to board orbs!
            }
            if item_id in ovl_enc_specs:
                sk, r0, c0, r1, c1, pad = ovl_enc_specs[item_id]
                crop = self._crop_enc_cells(sk, r0, c0, r1, c1, pad_frac=pad)
                if crop is not None:
                    return self._render_board_crop_on_canvas(crop)
            if item_id == "TRAFFIC_LIGHT_MARKER":
                # Side-by-side split showing BOTH Green Start Vortex (`skill_030`) & Pink/Red Stop Vortex (`skill_029`)!
                c_go = self._crop_enc_cells(30, 4, 5, pad_frac=0.06)
                c_stop = self._crop_enc_cells(29, 4, 0, pad_frac=0.06)
                if c_go is not None and c_stop is not None:
                    canvas = _make_dark_slate_canvas(ICON_PX)
                    im_l = Image.fromarray(c_go).resize((50, 96), Image.Resampling.LANCZOS)
                    im_r = Image.fromarray(c_stop).resize((50, 96), Image.Resampling.LANCZOS)
                    canvas.alpha_composite(im_l.convert("RGBA"), (5, 8))
                    canvas.alpha_composite(im_r.convert("RGBA"), (57, 8))
                    return canvas

        # 9) Remaining Corner Marks (`NONE`, `SCORCH_MARK`, `WEATHER_OMEN`)
        if group == "MARK":
            if item_id == "NONE":
                return self._build_none_badge("无角标印")
            if item_id == "SCORCH_MARK":
                crop = self._crop_curated_frame_cell(
                    "backups/user_training_media/20261125_yt_user_batch2/C10_extinguish_flame_mark/rongyao_f004_t0103s_extinguish_flame_dark_heart.png",
                    2,
                    0,
                )
                if crop is not None:
                    return _composite_with_corner_zoom(crop, zoom_box_frac=(0.48, 0.0, 1.0, 0.52))
            if item_id == "WEATHER_OMEN":
                crop = self._crop_curated_frame_cell(
                    "backups/user_training_media/20261125_yt_user_batch2/C10_remove_thunder_mark/wanwu_f052_t0660s_remove_thunder_fire_6orbs.png",
                    0,
                    3,
                )
                if crop is not None:
                    return _composite_with_corner_zoom(crop, zoom_box_frac=(0.46, 0.0, 0.99, 0.50))

        return self._build_fallback_vector_icon(group, item_id)

    def _load_single_enemy_source(self, spec: str) -> Image.Image | None:
        if spec.startswith("ENC:"):
            sk = int(spec.split(":")[1])
            p = self.repo_root / "backups" / "tos_encyclopedia" / "enemy_skills" / f"skill_{sk:03d}" / "icon.png"
            if p.is_file():
                return _clean_enc_skill_icon_rgba(Image.open(p), crop_frac=0.10)
            return None
        if spec.startswith("STATUS:"):
            st = spec.split(":")[1]
            p = self.repo_root / "backups" / "tos_encyclopedia" / "runestone_statuses_clean" / st / "orb_0.png"
            if p.is_file():
                im = Image.open(p).convert("RGB")
                w, h = im.size
                return im.crop((int(w * 0.06), int(h * 0.06), int(w * 0.94), int(h * 0.94))).convert("RGBA")
            return None
        if spec.startswith("ICON"):
            p = self.repo_root / "backups" / "enemy_skill_ocr_backup" / "icons" / "icons_png_all" / f"{spec}.png"
            if p.is_file():
                return Image.open(p).convert("RGBA")
            return None
        if spec.startswith("SYNTH_"):
            return self._synth_composite_enemy_icon(spec)
        return None

    def _synth_composite_enemy_icon(self, kind: str) -> Image.Image | None:
        canvas = _make_dark_slate_canvas(ICON_PX)
        d = ImageDraw.Draw(canvas)
        if kind == "SYNTH_FORBID_CROSS":
            base = self._load_single_enemy_source("ENC:014") or self._load_single_enemy_source("ICON868")
            if base is not None:
                sp = base.resize((ICON_PX - 16, ICON_PX - 16), Image.Resampling.LANCZOS)
                canvas.alpha_composite(sp, (8, 8))
            d.ellipse((14, 14, ICON_PX - 14, ICON_PX - 14), outline=(244, 63, 94, 255), width=6)
            d.line((24, ICON_PX - 24, ICON_PX - 24, 24), fill=(244, 63, 94, 255), width=7)
            return canvas
        if kind == "SYNTH_SQUARE_3X3":
            d.rounded_rectangle((16, 16, ICON_PX - 16, ICON_PX - 16), radius=10, fill=(55, 38, 15, 255), outline=(250, 204, 21, 255), width=4)
            step = (ICON_PX - 36) // 3
            for r in range(3):
                for c in range(3):
                    x0 = 19 + c * step
                    y0 = 19 + r * step
                    d.rectangle((x0, y0, x0 + step - 3, y0 + step - 3), fill=(234, 179, 8, 235), outline=(113, 63, 18, 255), width=2)
            return canvas
        if kind == "SYNTH_MAX_ELEM_ORBS":
            base = self._load_single_enemy_source("ENC:013") or self._load_single_enemy_source("ICON1427")
            if base is not None:
                sp = base.resize((74, 74), Image.Resampling.LANCZOS)
                canvas.alpha_composite(sp, (6, 18))
            d.rounded_rectangle((46, 58, ICON_PX - 6, ICON_PX - 8), radius=8, fill=(15, 23, 42, 235), outline=(248, 113, 113, 255), width=2)
            d.text((50, 64), "≤N粒", font=_load_font(19), fill=(254, 202, 202, 255))
            return canvas
        if kind == "SYNTH_ODD_EVEN_COMBO":
            base = self._load_single_enemy_source("ENC:021") or self._load_single_enemy_source("ICON064")
            if base is not None:
                sp = base.resize((72, 72), Image.Resampling.LANCZOS)
                canvas.alpha_composite(sp, (6, 18))
            d.rounded_rectangle((44, 58, ICON_PX - 6, ICON_PX - 8), radius=8, fill=(15, 23, 42, 235), outline=(56, 189, 248, 255), width=2)
            d.text((49, 64), "奇/偶", font=_load_font(19), fill=(186, 230, 253, 255))
            return canvas
        return None

    def _render_enemy_source_spec(self, spec: str) -> Image.Image | None:
        sp = self._load_single_enemy_source(spec)
        if sp is None:
            return None
        if sp.size == (ICON_PX, ICON_PX) and spec.startswith("SYNTH_"):
            return sp
        canvas = _make_dark_slate_canvas(ICON_PX)
        w, h = sp.size
        scale = min((ICON_PX - 14) / max(1, w), (ICON_PX - 14) / max(1, h))
        nw = max(16, int(round(w * scale)))
        nh = max(16, int(round(h * scale)))
        resized = sp.resize((nw, nh), Image.Resampling.LANCZOS)
        resized = ImageEnhance.Sharpness(resized).enhance(1.3)
        canvas.alpha_composite(resized, ((ICON_PX - nw) // 2, (ICON_PX - nh) // 2))
        return canvas

    def _build_fallback_vector_icon(self, group: str, item_id: str) -> Image.Image:
        palette = {
            "WATER": (56, 189, 248),
            "FIRE": (244, 63, 94),
            "WOOD": (34, 197, 94),
            "LIGHT": (250, 204, 21),
            "DARK": (168, 85, 247),
            "HEART": (244, 114, 182),
            "HIDDEN": (100, 116, 139),
            "EMPTY": (51, 65, 85),
        }
        col = palette.get(item_id, (56, 189, 248) if group != "HAZARD" else (244, 63, 94))
        canvas = _make_dark_slate_canvas(ICON_PX)
        d = ImageDraw.Draw(canvas)
        d.ellipse((14, 14, ICON_PX - 14, ICON_PX - 14), fill=(col[0] // 3, col[1] // 3, col[2] // 3, 240), outline=(*col, 255), width=4)
        short = item_id.replace("ICON_", "")[:5]
        d.text((22, ICON_PX // 2 - 11), short, font=_load_font(18), fill=(248, 250, 252, 255))
        return canvas


def get_visual_tips_bundle() -> dict[str, str]:
    tips = dict(VISUAL_TIPS_BY_KEY)
    for cls_id in ENEMY_ICON_V3_CLASSES:
        key = f"ICON:{cls_id}"
        if key not in tips:
            tips[key] = f"官方敌技状态栏图标：{cls_id}（选中框后点击即可切换图标类别）"
    return tips
