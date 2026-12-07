"""
Dynamic Reference Icon & Complete On-Board Runestone Artwork Atlas (`v6`) for `ml.tools.v3_annotator`.

Design & Copyright Safety (`AGENTS.md`):
  - NEVER stores copyrighted game images in `static/` or Git.
  - Dynamically builds crisp `112x112` complete, unclipped standard reference images at runtime
    from local gitignored assets (`backups/tos_encyclopedia/`, `backups/enemy_skill_ocr_backup/`,
    `backups/user_training_media/`, `ml/datasets/`) into gitignored workspace cache.
  - Every `RACE` (`GOD..MACHINA`) and `MARK` (`CHASE..VOID_MARK`) button shows a **100% complete,
    centered studio orb + official lossless circular medallion** (zero cut-offs, zero overlapping
    rings slicing the orb!), while `group=SKILL_SUB` serves the **full-size enlarged standalone
    emblem / enemy skill icon** for side-by-side hover inspection.
  - Includes `BLESSED_SHIELD` (`#6 加護符石` glowing white shield orb), `MUSIC_ORB` (`#10 音樂符石`),
    and `VOID_MARK` (`#16 虛之印記`).
"""

from __future__ import annotations

from collections import deque
import io
import threading
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFont

from ml.schema import ELEMENT_TO_IDX, HAZARD_TO_IDX
from ml.tools.v3_annotator.schema_v3 import ENEMY_ICON_V4_CLASSES

ICON_PX = 112

VISUAL_TIPS_BY_KEY: dict[str, str] = {
    # Special uncertain / tool brushes
    "SPECIAL:IGNORE_CELL": "整颗珠子被浮动提示或特效完全挡死时使用：跳过该格全部训练误差，保留同盘其余好珠子！",
    "SPECIAL:HAZ_UNCERTAIN": "仅跳过该格特殊符石状态的训练误差，底色/种族等看得清的属性照常参与训练。",
    "SPECIAL:OVL_UNCERTAIN": "仅跳过该格 8 类跨格地形的训练误差，其余看得清的属性照常参与训练。",
    "SPECIAL:ERASE_STATES": "一键清除单元格上的叠加状态、地形、印记、种族与强弱化，恢复普通底色珠。",
    # Elements
    "ELEMENT:WATER": "水符石：蓝色水滴造型，内部为双勾水波纹（快捷键 1）",
    "ELEMENT:FIRE": "火符石：红色圆石造型，内部为三苗火焰纹（快捷键 2）",
    "ELEMENT:WOOD": "木符石：翠绿方圆造型，内部为十字叶片脉络（快捷键 3）",
    "ELEMENT:LIGHT": "光符石：金黄八角星造型，内部为十字星芒纹（快捷键 4）",
    "ELEMENT:DARK": "暗符石：紫色多棱石造型，内部为弯月纹（快捷键 5）",
    "ELEMENT:HEART": "心符石：粉红方石造型，内部为饱满爱心纹（快捷键 6）",
    "ELEMENT:HIDDEN": "隐藏符石：暗青黑球体印有亮白「?」（与问号珠同形），按住转珠时才显露真色（快捷键 Q）",
    "ELEMENT:EMPTY": "空洞无珠格：棋盘格内无符石，露出深黑底板",
    "ELEMENT:UNKNOWN": "底色看不清(免算)：底色被强光或弹窗完全遮住时点涂，仅免算底色误差",
    # Variants
    "VARIANT:NORMAL": "普通符石：标准珠面，无强化高光星芒，也无弱化灰暗纹",
    "VARIANT:ENCHANTED": "强化符石(+)：珠面更加明亮通透并带强化高光闪点（快捷键 E）",
    "VARIANT:WEAKENED": "弱化符石(-)：珠体表面带暗淡闪烁光斑/减号枯萎纹，消除会减攻（快捷键 W）",
    "VARIANT:UNCERTAIN": "变体看不清(免算)：分辨不出是否强化/弱化时使用，保留底色与种族训练（快捷键 U）",
    # 7 Official Races (exact official emblems!)
    "RACE:NONE": "无种族符石：珠体右上角干净，无圆形种族徽章",
    "RACE:GOD": "神族圆章(键G)：右上圆章内为【圣光圆球+四射星芒法轮】图案（右侧放大图可看清细节！）",
    "RACE:DEMON": "魔族圆章(键M)：右上圆章内为【三叉魔戟】图案（右侧放大图可看清细节！）",
    "RACE:HUMAN": "人类圆章(键H)：右上圆章内为【人类侧脸头像剪影】图案（右侧放大图可看清细节！）",
    "RACE:BEAST": "兽族圆章(键B)：右上圆章内为【四趾野兽爪印】图案（右侧放大图可看清细节！）",
    "RACE:DRAGON": "龙族圆章(键L)：右上圆章内为【巨龙侧首与龙角】图案（右侧放大图可看清细节！）",
    "RACE:ELF": "妖精圆章(键F)：右上圆章内为【蝴蝶双翅】图案（右侧放大图可看清细节！）",
    "RACE:MACHINA": "机械圆章(键J)：右上圆章内为【六角螺丝/螺栓】图案（右侧放大图可看清细节！）",
    "RACE:UNCERTAIN": "种族看不清(免算)：右上角被遮挡或模糊不清时使用，仅免算种族误差",
    # 19 Special Runestones (17 core + BLESSED_SHIELD + MUSIC_ORB)
    "HAZARD:BLESSED_SHIELD": "加护盾珠(键K)：符石外围包裹【发光银白大盾牌】（不可引爆；可与强化/种族章同时叠加！）",
    "HAZARD:WEATHERED": "风化符石：版面珠体覆盖X形银灰风沙裂痕，不可移动、触碰即停",
    "HAZARD:ELECTRIFIED": "电击符石：版面珠体缠绕青白闪电弧（按 Space 切换 A/B 帧可见明显电光跳动！）",
    "HAZARD:FROZEN": "冻结(待冻态)：版面珠体罩着亮白冰晶格，内部底色可见且本回合仍可移动消除",
    "HAZARD:ICE_SEALED": "冰封(封死态)：版面珠体被深紫晶脉厚冰彻底封死，3 回合内不可移动或消除",
    "HAZARD:BLOOD_DRAIN_LOCKED": "化血/锁定符石：版面珠体四周包覆银灰石壳藤锁，中央仍露出底色珠心",
    "HAZARD:PETRIFIED": "石化符石：版面上整颗变为暗黑熔岩裂纹巨石，需四邻消除解层",
    "HAZARD:BOMB": "爆破炸弹：版面珠体嵌有灰黑六角机械地雷环与中央红核，触碰即扣血",
    "HAZARD:QUESTION": "问号珠(?)：版面上呈深青黑球体、中央印有醒目亮白色「?」问号",
    "HAZARD:BLACK_WHITE": "黑白灰度：幽闭空间下版面全褪为黑白灰阶，请结合珠内暗纹标出真实水火木光暗心底色！",
    "HAZARD:PURGATORY_FIRE": "炼狱之火：版面符石笼罩耀眼紫白/洋红色烈焰，触碰即死",
    "HAZARD:EVIL_ENERGY": "邪恶能量：版面暗黑珠体外溢青紫幽魂鬼火光点，消除会减攻",
    "HAZARD:THORN": "荆棘/钢线：版面珠体横向缠绕带刺铁丝荆棘藤，每次触碰扣血",
    "HAZARD:COAGULATED": "凝结符石：版面整颗被不规则亮青蓝冰川硬壳包裹，需四邻消除解层",
    "HAZARD:FOAM": "泡沫符石：版面珠体被透明圆水泡包裹悬浮，可拖动换位、需四邻消除戳破",
    "HAZARD:LUMINOUS": "流光符石：版面珠体左上附着蓝金四角星晷徽记",
    "HAZARD:MAGIC_ORB": "魔力符石：版面珠体环绕五芒星魔法阵光环，每消除 1 粒额外 +3 Combo",
    "HAZARD:BLOOD_THORN": "刺血符石：版面珠体四周刺出猩红尖牙血刺框，消除会扣血",
    "HAZARD:MUSIC_ORB": "音乐音符珠：版面珠体罩着半透明蓝紫音符光球（不可被转化；配合音乐敌技）",
    "HAZARD:STICKY_CORROSION": "黏腐/轨迹腐蚀(#26)：珠体覆盖紫黑/暗绿黏液，手指触碰立即停止移动",
    "HAZARD:MIASMA": "瘴气地形(#27)：珠面漂浮毒绿孢子烟雾颗粒，经过会累积瘴气%",
    "HAZARD:CHAR_ORB_TERRAIN": "角色符石地形(#54/#78)：格位带亮金/青色人物地形边框，须角色珠通行或停放",
    "HAZARD:LIGHT_PRISON": "连环光牢(#41)：整行或整列贯穿耀眼青白/洋红直线激光束，触碰即停",
    "HAZARD:BARRIER_TERRAIN": "结界地形(#44)：多格笼罩半透明蓝紫结界光膜框，结界内仅限首批消除",
    "HAZARD:TIME_REDUCE_TERRAIN": "缩时地形(#53)：格位呈现沙漏时钟波纹，经过会扣减转珠时间",
    "HAZARD:MUD_SWAMP": "泥沼地形(#80)：深棕泥浆气泡沼泽覆盖格位，触碰缩时并封印成员攻击",
    "HAZARD:BOARD_STARTING_BUOY": "盘面起动浮标(#87)：单颗符石正上方悬浮发光青白/金黄菱形起手浮标",
    "HAZARD:CORRODED": "腐化符石(#43)：暗黑紫红裂痕腐化珠态",
    "HAZARD:WITHERED_VINE": "枯藤符石(#91)：珠体缠绕干枯棕褐藤蔓（无铁刺）",
    "HAZARD:SLEEP": "睡眠符石(#48)：珠面带催眠气泡 / Zzz 沉睡徽记",
    "HAZARD:FLAME_TERRAIN": "火焰停手地形(#29)：指定停手格燃烧金色火焰圆环",
    # 8 Tile Overlays
    "OVERLAY:PUZZLE": "拼图框(键P)：版面上多格连通的亮金色凹凸拼图外框，支持鼠标左键拉框涂抹！",
    "OVERLAY:STORM": "暴风地形：版面格位上方笼罩灰白色旋转狂风气旋迷雾，触碰即停",
    "OVERLAY:SHATTERED": "碎裂地形：版面棋盘底板崩裂成漆黑放射状蛛网裂坑，内部符石无法消除",
    "OVERLAY:BURNING_TILE": "燃烧地形：版面格位燃起金橙色烈焰底框，经过即扣血",
    "OVERLAY:SCORCHING_TILE": "灼热地形：版面格位底板呈现碎裂熔岩火炭框，在格内消除会扣血",
    "OVERLAY:END_FORBIDDEN_BLOODBATH": "血浴地形：版面格位浸泡在暗红血池漩涡中，在此结束转珠则攻击无效",
    "OVERLAY:BLACK_HOLE": "黑洞地形：版面符石背后呈现紫黑色扭曲引力漩涡",
    "OVERLAY:TRAFFIC_LIGHT_MARKER": "起结漩涡(红绿灯)：左侧为绿色起点漩涡(GO)，右侧为粉红终点漩涡(STOP)",
    # 6 Corner Marks
    "MARK:NONE": "无敌技角标印记",
    "MARK:VOID_MARK": "虚之印记：珠体右上角悬浮【紫粉圆环+粉紫彼岸花/树爪纹】圆印（每消叠层，满 10 重即死！）",
    "MARK:POWER_MARK": "力的印记：珠体右上角悬浮【蓝铁齿轮+橙光握拳】圆印（消除提升我方或敌方印记层数）",
    "MARK:CHASE": "淡化/追击印记：珠体右上角悬浮【红底白剑】圆章（消除减少敌人阳之气）",
    "MARK:GAZE": "净化/凝视印记：珠体右上角悬浮【金黄满月】圆章（消除减少敌人阴之气）",
    "MARK:SCORCH_MARK": "消炎/灼热印记：珠体右上角悬浮【红圈绿叶/消炎】圆章（消除减少炎之气）",
    "MARK:WEATHER_OMEN": "除雷/风化印记：珠体右上角悬浮【金圈避雷针】圆章（消除减少雷之气）",
    "MARK:UNCERTAIN": "印记看不清(免算)：右上角印记模糊难辨时使用，跳过显微印记切片导出",
    "ICON:ICON_VOID_MARK": "【虛之印記】敌技状态栏图标：紫粉圆环漩涡印记（可带属性角标如『虛之印記-火』）；每消除1粒叠1层，满10层回合结束即死！",
}

# Official lossless `64x64` circular Race Medallions in `backups/enemy_skill_ocr_backup/icons/icons_png_all/`
RACE_MEDALLION_ICON_MAP: dict[str, tuple[str, str]] = {
    "GOD": ("ICON413", "WOOD"),
    "DEMON": ("ICON410", "WATER"),
    "HUMAN": ("ICON414", "LIGHT"),
    "BEAST": ("ICON416", "WATER"),
    "DRAGON": ("ICON411", "DARK"),
    "ELF": ("ICON412", "FIRE"),
    "MACHINA": ("ICON415", "HEART"),
}

# Direct Studio `140x140` On-Board Runestone Statuses (`backups/tos_encyclopedia/runestone_statuses_clean/`)
_DIRECT_STATUS_BOARD_ORB: dict[tuple[str, str], tuple[str, str]] = {
    ("HAZARD", "BLESSED_SHIELD"): ("status_06", "orb_0.png"),
    ("HAZARD", "MUSIC_ORB"): ("status_10", "orb_0.png"),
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

# Paired `group=SKILL_SUB` standalone enlarged emblems / skill icons for dual-image hover magnifier!
_PAIRED_SKILL_SUB_SOURCES: dict[str, list[str]] = {
    # 7 Races -> Standalone enlarged official circular Race Emblem!
    "GOD": ["ICON413"],
    "DEMON": ["ICON410"],
    "HUMAN": ["ICON414"],
    "BEAST": ["ICON416"],
    "DRAGON": ["ICON411"],
    "ELF": ["ICON412"],
    "MACHINA": ["ICON415"],
    # 6 Corner Marks -> Standalone enlarged official circular Mark!
    "VOID_MARK": ["CARD_EMBLEM:status_16"],
    "POWER_MARK": ["ENC:019"],
    "CHASE": ["CARD_EMBLEM:status_14", "MARK_CROP:status_14"],
    "GAZE": ["CARD_EMBLEM:status_15", "MARK_CROP:status_15"],
    "SCORCH_MARK": ["CARD_EMBLEM:status_18", "ICON1554"],
    "WEATHER_OMEN": ["CARD_EMBLEM:status_19", "ICON1552"],
    # Variants, 19 Hazards, & 8 Overlays -> Paired official enemy skill icons!
    "ENCHANTED": ["ENC:003", "ICON151"],
    "WEAKENED": ["ICON407", "ICON776"],
    "BLESSED_SHIELD": ["ICON464"],
    "MUSIC_ORB": ["ICON1053", "ICON1104"],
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
    "EVIL_ENERGY": ["ICON817", "ICON1099"],
    "THORN": ["ICON209"],
    "COAGULATED": ["ICON198", "ICON002"],
    "FOAM": ["ICON1210", "ICON621"],
    "LUMINOUS": ["ICON758"],
    "MAGIC_ORB": ["ICON1617"],
    "BLOOD_THORN": ["ICON1504", "ICON985"],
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
    "ICON_RACE_SHIELD": ["ICON413", "ICON410"],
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
    "ICON_VOID_MARK": ["CARD_EMBLEM:status_16", "SYNTH_VOID_MARK"],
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
            for dy2, dx2 in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                ny, nx = cy + dy2, cx + dx2
                if 0 <= ny < ah and 0 <= nx < aw and not visited[ny, nx]:
                    visited[ny, nx] = True
                    q.append((ny, nx))
    return Image.fromarray(arr, mode="RGBA")


def _make_dark_slate_canvas(size: int = ICON_PX) -> Image.Image:
    bg = Image.new("RGBA", (size, size), (20, 26, 36, 255))
    d = ImageDraw.Draw(bg)
    d.rounded_rectangle((1, 1, size - 2, size - 2), radius=12, fill=(24, 31, 44, 255), outline=(52, 68, 92, 255), width=2)
    return bg


def _composite_orb_with_clean_medallion(orb_rgb: np.ndarray, medallion_rgba: Image.Image) -> Image.Image:
    """
    Renders a **100% complete, centered `98x98` studio orb** (`(5, 9)`) + a crisp **`44x44` official
    circular medallion** in the top-right corner (`(62, 5)`) — identical to Madhead's `ICON564.png`,
    with ZERO cut-offs and ZERO overlapping rings obscuring the orb!
    """
    canvas = _make_dark_slate_canvas(ICON_PX)
    orb_im = Image.fromarray(orb_rgb, mode="RGB").resize((98, 98), Image.Resampling.LANCZOS).convert("RGBA")
    orb_im = ImageEnhance.Sharpness(orb_im).enhance(1.22)
    canvas.alpha_composite(orb_im, (5, 9))

    med = medallion_rgba.convert("RGBA").resize((44, 44), Image.Resampling.LANCZOS)
    med = ImageEnhance.Sharpness(med).enhance(1.3)
    canvas.alpha_composite(med, (ICON_PX - 49, 5))
    return canvas


class ReferenceIconAtlas:
    """Thread-safe lazy builder & disk/RAM cache for all annotator reference images (`v6`)."""

    def __init__(self, repo_root: Path, cache_dir: Path) -> None:
        self.repo_root = Path(repo_root)
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._mem_cache: dict[tuple[str, str], bytes] = {}
        self._enc_board_cache: dict[int, Image.Image | None] = {}
        self._datasets_loaded = False
        self._v1: dict[str, np.ndarray] | None = None

    def get_icon_webp(self, group: str, item_id: str) -> bytes:
        key = (group.upper().strip(), item_id.strip())
        if key in self._mem_cache:
            return self._mem_cache[key]

        safe_name = f"{key[0]}__{key[1]}_v11.webp".replace("/", "_")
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
            img.convert("RGBA").save(buf, format="WEBP", quality=93)
            data = buf.getvalue()
            try:
                disk_path.write_bytes(data)
            except Exception:
                pass
            self._mem_cache[key] = data
            return data

    def _get_enc_board(self, skill_num: int) -> Image.Image | None:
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
        pad_frac: float = 0.0,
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
        if x1 <= x0 + 8 or y1 <= y0 + 8:
            return None
        return np.asarray(bd.crop((x0, y0, x1, y1)), dtype=np.uint8)

    def _get_studio_base_orb(self, elem_name: str) -> np.ndarray | None:
        coords = {
            "HEART": (30, 2, 0),
            "DARK": (30, 2, 1),
            "WATER": (30, 2, 3),
            "LIGHT": (30, 2, 4),
            "WOOD": (30, 3, 2),
            "FIRE": (25, 3, 2),
        }
        if elem_name not in coords:
            return None
        sk, r, c = coords[elem_name]
        return self._crop_enc_cells(sk, r, c, pad_frac=0.0)

    def _crop_refined_curated_cell(self, rel_path: str, row: int, col: int) -> np.ndarray | None:
        """Uses periodicity-refined `(x0, y0, x1, y1)` so 16:9 YouTube sidebars cause ZERO horizontal shift!"""
        p = self.repo_root / rel_path
        if not p.is_file():
            return None
        try:
            from ml.tools.download_broad_youtube_corpus import detect_refined_board_coords
            from ml.tools.extract_tos_dataset import detect_tos_board

            im = Image.open(p).convert("RGB")
            refined = detect_refined_board_coords(im)
            if refined is not None:
                x0, y0, x1, y1, _, _ = refined
                bd = im.crop((x0, y0, x1, y1))
            else:
                bx = detect_tos_board(np.asarray(im))
                if bx is None:
                    return None
                bd = im.crop((bx.left, bx.top, bx.right, bx.bottom))
            bw, bh = bd.size
            cw, ch = bw / 6.0, bh / 5.0
            return np.asarray(
                bd.crop((int(round(col * cw)), int(round(row * ch)), int(round((col + 1) * cw)), int(round((row + 1) * ch)))),
                dtype=np.uint8,
            )
        except Exception:
            return None

    def _ensure_v1_loaded(self) -> None:
        if self._datasets_loaded:
            return
        self._datasets_loaded = True
        v1_path = self.repo_root / "ml" / "datasets" / "phase4_v1" / "train.npz"
        if v1_path.is_file():
            try:
                with np.load(v1_path) as d:
                    self._v1 = {k: d[k] for k in ("images", "is_rune", "element", "hazards", "hazard_mask")}
            except Exception:
                self._v1 = None

    def _pick_v1_clean_rune(self, mask_1d: np.ndarray) -> np.ndarray | None:
        self._ensure_v1_loaded()
        if self._v1 is None:
            return None
        idxs = np.flatnonzero((self._v1["is_rune"] > 0.5) & mask_1d)
        if len(idxs) == 0:
            return None
        imgs = self._v1["images"][idxs]
        best_i, best_sc = 0, -1e9
        for i, im in enumerate(imgs[:120]):
            f = im.astype(np.float32)
            center_v = float(f[16:48, 16:48].mean())
            corner_v = float((f[:8, :8].mean() + f[:8, -8:].mean() + f[-8:, :8].mean() + f[-8:, -8:].mean()) * 0.25)
            if (center_v - corner_v) > best_sc:
                best_sc, best_i = (center_v - corner_v), i
        return imgs[best_i]

    def _render_board_crop_on_canvas(self, rgb_arr: np.ndarray) -> Image.Image:
        canvas = _make_dark_slate_canvas(ICON_PX)
        im = Image.fromarray(rgb_arr, mode="RGB").resize((ICON_PX - 8, ICON_PX - 8), Image.Resampling.LANCZOS)
        im = ImageEnhance.Sharpness(im).enhance(1.22)
        canvas.alpha_composite(im.convert("RGBA"), (4, 4))
        return canvas

    def _build_special_badge(self, sub_txt: str, color_rgb: tuple[int, int, int], is_eraser: bool = False) -> Image.Image:
        canvas = _make_dark_slate_canvas(ICON_PX)
        d = ImageDraw.Draw(canvas)
        r, g, b = color_rgb
        d.rounded_rectangle((8, 8, ICON_PX - 8, ICON_PX - 8), radius=14, fill=(r // 6, g // 6, b // 6, 235), outline=(r, g, b, 255), width=3)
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
        d.text(((ICON_PX - (bbox[2] - bbox[0])) // 2, ICON_PX - 34), sub_txt, font=font, fill=(241, 245, 249, 255))
        return canvas

    def _build_none_badge(self, sub_txt: str) -> Image.Image:
        canvas = _make_dark_slate_canvas(ICON_PX)
        d = ImageDraw.Draw(canvas)
        d.rounded_rectangle((10, 10, ICON_PX - 10, ICON_PX - 10), radius=14, fill=(30, 41, 59, 220), outline=(100, 116, 139, 255), width=2)
        d.ellipse((ICON_PX // 2 - 16, 26, ICON_PX // 2 + 16, 58), outline=(148, 163, 184, 220), width=3)
        font = _load_font(16)
        bbox = d.textbbox((0, 0), sub_txt, font=font)
        d.text(((ICON_PX - (bbox[2] - bbox[0])) // 2, ICON_PX - 34), sub_txt, font=font, fill=(203, 213, 225, 255))
        return canvas

    def _build_void_mark_rgba(self) -> Image.Image:
        """Crisp circular Void Mark (`虛之印記`: purple-violet glowing ring with dark void starburst)."""
        im = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.ellipse((3, 3, 60, 60), fill=(36, 14, 58, 250), outline=(216, 180, 254, 255), width=4)
        d.ellipse((9, 9, 54, 54), outline=(168, 85, 247, 255), width=3)
        cx, cy = 32, 32
        for ang_deg in range(0, 360, 45):
            rad = np.deg2rad(ang_deg)
            x2 = int(round(cx + 17 * np.cos(rad)))
            y2 = int(round(cy + 17 * np.sin(rad)))
            d.line((cx, cy, x2, y2), fill=(233, 213, 255, 245), width=2)
        d.ellipse((23, 23, 41, 41), fill=(18, 8, 30, 255), outline=(192, 132, 252, 255), width=2)
        return im

    def _build_icon_image(self, group: str, item_id: str) -> Image.Image:
        # 1) Special uncertain / eraser / NONE badges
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

        # 2) Paired `group=SKILL_SUB` (standalone enlarged emblems & official skill icons) + Mode-3 `group=ICON`
        if group == "SKILL_SUB":
            for spec in _PAIRED_SKILL_SUB_SOURCES.get(item_id, []):
                im = self._render_enemy_source_spec(spec)
                if im is not None:
                    return im
            if item_id == "VOID_MARK":
                canvas = _make_dark_slate_canvas(ICON_PX)
                vm = self._build_void_mark_rgba().resize((96, 96), Image.Resampling.LANCZOS)
                canvas.alpha_composite(vm, (8, 8))
                return canvas
            return self._build_fallback_vector_icon(group, item_id)

        if group == "ICON":
            for spec in _PREFERRED_ENEMY_ICON_SOURCES.get(item_id, []):
                im = self._render_enemy_source_spec(spec)
                if im is not None:
                    return im
            return self._build_fallback_vector_icon(group, item_id)

        # 3) Direct Studio `140x140` On-Board Runestone Statuses (`status_01..15`, COMPLETE without cut-off rings!)
        if (group, item_id) in _DIRECT_STATUS_BOARD_ORB:
            folder, fname = _DIRECT_STATUS_BOARD_ORB[(group, item_id)]
            p = self.repo_root / "backups" / "tos_encyclopedia" / "runestone_statuses_clean" / folder / fname
            if p.is_file():
                im = Image.open(p).convert("RGB")
                w, h = im.size
                crop = np.asarray(im.crop((int(w * 0.05), int(h * 0.05), int(w * 0.95), int(h * 0.95))), dtype=np.uint8)
                return self._render_board_crop_on_canvas(crop)

        # 4) Studio Encyclopedia On-Board Elements (`WATER..HEART`, `HIDDEN`, `EMPTY`)
        if group == "ELEMENT":
            orb = self._get_studio_base_orb(item_id)
            if orb is not None:
                return self._render_board_crop_on_canvas(orb)
            if item_id == "HIDDEN":
                tile = self._pick_v1_clean_rune(self._v1["element"] == ELEMENT_TO_IDX["HIDDEN"]) if (self._ensure_v1_loaded() or self._v1) else None
                if tile is not None:
                    return self._render_board_crop_on_canvas(tile)
            v4_extra_enc_map = {
                "STICKY_CORROSION": "ENC:026",
                "MIASMA": "ENC:027",
                "CHAR_ORB_TERRAIN": "ENC:054",
                "LIGHT_PRISON": "ENC:041",
                "BARRIER_TERRAIN": "ENC:044",
                "TIME_REDUCE_TERRAIN": "ENC:053",
                "MUD_SWAMP": "ENC:080",
                "BOARD_STARTING_BUOY": "ENC:087",
                "CORRODED": "ENC:043",
                "WITHERED_VINE": "ENC:091",
                "SLEEP": "ENC:048",
                "FLAME_TERRAIN": "ENC:029",
            }
            if item_id in v4_extra_enc_map:
                im = self._render_enemy_source_spec(v4_extra_enc_map[item_id])
                if im is not None:
                    return im
            if item_id == "EMPTY":
                canvas = _make_dark_slate_canvas(ICON_PX)
                d = ImageDraw.Draw(canvas)
                d.rectangle((10, 10, ICON_PX - 10, ICON_PX - 10), fill=(26, 20, 18, 255), outline=(68, 54, 44, 255), width=3)
                d.rectangle((22, 22, ICON_PX - 22, ICON_PX - 22), outline=(45, 35, 30, 255), width=2)
                d.text((24, ICON_PX // 2 - 10), "空洞无珠", font=_load_font(15), fill=(148, 163, 184, 255))
                return canvas

        # 5) Variants (`NORMAL`, `ENCHANTED`, `WEAKENED`) — Complete Studio Orbs (zero tutorial border lines!)
        if group == "VARIANT":
            if item_id == "NORMAL":
                orb = self._get_studio_base_orb("FIRE")
                if orb is not None:
                    return self._render_board_crop_on_canvas(orb)
            if item_id == "ENCHANTED":
                # Trim 9% inside `skill_003` (1, 3) so the green tutorial rectangle is 100% gone!
                crop = self._crop_enc_cells(3, 1, 3, pad_frac=-0.09)
                if crop is not None:
                    return self._render_board_crop_on_canvas(crop)
            if item_id == "WEAKENED":
                p_wk = self.repo_root / "backups" / "tos_encyclopedia" / "runestone_statuses_clean" / "status_07" / "orb_0.png"
                if p_wk.is_file():
                    im = Image.open(p_wk).convert("RGB")
                    w, h = im.size
                    return self._render_board_crop_on_canvas(
                        np.asarray(im.crop((int(w * 0.05), int(h * 0.05), int(w * 0.95), int(h * 0.95))), dtype=np.uint8)
                    )

        # 6) 7 Official Races (`NONE`, `GOD..MACHINA`) — 100% Complete Studio Orb + Official Lossless `ICON410..416` Medallion!
        if group == "RACE":
            if item_id == "NONE":
                orb = self._get_studio_base_orb("WATER")
                if orb is not None:
                    return self._render_board_crop_on_canvas(orb)
                return self._build_none_badge("无种族章")
            if item_id in RACE_MEDALLION_ICON_MAP:
                icon_id, base_el = RACE_MEDALLION_ICON_MAP[item_id]
                orb = self._get_studio_base_orb(base_el)
                med = self._load_single_enemy_source(icon_id)
                if orb is not None and med is not None:
                    return _composite_orb_with_clean_medallion(orb, med)

        # 7) Remaining Special Runestone Hazards (`BLACK_WHITE`, `PURGATORY_FIRE`, `MAGIC_ORB`, `BLOOD_THORN`, `THORN`, `QUESTION`)
        if group == "HAZARD":
            if item_id == "BLACK_WHITE":
                crop = self._crop_enc_cells(48, 2, 0, 4, 2, pad_frac=0.0)
                if crop is not None:
                    return self._render_board_crop_on_canvas(crop)
            if item_id == "PURGATORY_FIRE":
                crop = self._crop_enc_cells(59, 3, 1, pad_frac=-0.04)
                if crop is not None:
                    return self._render_board_crop_on_canvas(crop)
            if item_id == "MAGIC_ORB":
                orb = self._get_studio_base_orb("HEART")
                ring = self._load_single_enemy_source("ICON1617")
                if orb is not None and ring is not None:
                    canvas = self._render_board_crop_on_canvas(orb)
                    ring_im = ring.resize((ICON_PX - 10, ICON_PX - 10), Image.Resampling.LANCZOS)
                    # Keep only the bright glowing magic circle lines so the pink Heart orb shines cleanly inside!
                    r_arr = np.asarray(ring_im, dtype=np.float32).copy()
                    lum = r_arr[..., :3].mean(axis=-1)
                    yy, xx = np.mgrid[0:r_arr.shape[0], 0:r_arr.shape[1]]
                    cy, cx = r_arr.shape[0] * 0.5, r_arr.shape[1] * 0.5
                    rad_norm = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2) / (r_arr.shape[0] * 0.47)
                    circ_mask = np.clip((1.02 - rad_norm) * 8.0, 0.0, 1.0)
                    r_arr[..., 3] = np.clip((lum - 132.0) * 2.35, 0.0, 235.0) * circ_mask
                    canvas.alpha_composite(Image.fromarray(r_arr.astype(np.uint8), mode="RGBA"), (5, 5))
                    return canvas
            if item_id == "BLOOD_THORN":
                crop = self._crop_refined_curated_cell(
                    "backups/user_training_media/20261125_yt_user_batch2/C9_blood_spine_runestones/baolie_f026_t0177s_bloodspine_dark.png",
                    2,
                    3,
                )
                if crop is not None:
                    return self._render_board_crop_on_canvas(crop)
            if item_id == "THORN":
                crop = self._crop_refined_curated_cell(
                    "backups/user_training_media/20261124_thorn_6colors_complete/01_thorn_all_6colors_light_fire_complete.jpg",
                    2,
                    4,
                )
                if crop is not None:
                    return self._render_board_crop_on_canvas(crop)
            if item_id == "QUESTION":
                self._ensure_v1_loaded()
                if self._v1 is not None:
                    hidx = HAZARD_TO_IDX["QUESTION"]
                    tile = self._pick_v1_clean_rune(
                        (self._v1["hazard_mask"][:, hidx] > 0.5) & (self._v1["hazards"][:, hidx] > 0.5)
                    )
                    if tile is not None:
                        return self._render_board_crop_on_canvas(tile)

        # 8) 8 Cross-Cell Terrains (`OVERLAY`) — Trimmed cleanly inside tutorial lines!
        if group == "OVERLAY":
            ovl_enc_specs: dict[str, tuple[int, int, int, int | None, int | None, float]] = {
                "PUZZLE": (1, 1, 1, 3, 3, 0.06),                    # 2x2 golden jigsaw block
                "BURNING_TILE": (25, 3, 0, None, None, -0.09),      # Pure burning cell (trimmed inside tutorial box)
                "SCORCHING_TILE": (28, 3, 0, None, None, -0.07),    # Pure scorching magma cell
                "END_FORBIDDEN_BLOODBATH": (31, 3, 4, None, None, -0.09),  # Pure bloodbath cell (trimmed inside tutorial box)
                "BLACK_HOLE": (32, 4, 1, None, None, -0.06),        # Pure black-hole vortex + Water orb
                "SHATTERED": (35, 3, 0, None, None, -0.09),         # Pure spiderweb shattered pit (trimmed inside white line)
                "STORM": (36, 3, 5, None, None, -0.04),             # Complete single-cell storm tornado
            }
            if item_id in ovl_enc_specs:
                sk, r0, c0, r1, c1, pad = ovl_enc_specs[item_id]
                crop = self._crop_enc_cells(sk, r0, c0, r1, c1, pad_frac=pad)
                if crop is not None:
                    return self._render_board_crop_on_canvas(crop)
            if item_id == "TRAFFIC_LIGHT_MARKER":
                c_go = self._crop_enc_cells(30, 4, 5, pad_frac=-0.10)
                c_stop = self._crop_enc_cells(29, 4, 0, pad_frac=-0.10)
                if c_go is not None and c_stop is not None:
                    canvas = _make_dark_slate_canvas(ICON_PX)
                    im_l = Image.fromarray(c_go).resize((49, 96), Image.Resampling.LANCZOS)
                    im_r = Image.fromarray(c_stop).resize((49, 96), Image.Resampling.LANCZOS)
                    canvas.alpha_composite(im_l.convert("RGBA"), (5, 8))
                    canvas.alpha_composite(im_r.convert("RGBA"), (58, 8))
                    return canvas

        # 9) Remaining Corner Marks (`NONE`, `VOID_MARK`, `POWER_MARK`, `SCORCH_MARK`, `WEATHER_OMEN`) — 100% Complete Studio Composites!
        if group == "MARK":
            if item_id == "NONE":
                return self._build_none_badge("无角标印")
            if item_id == "VOID_MARK":
                orb = self._get_studio_base_orb("FIRE")
                med = self._load_single_enemy_source("CARD_EMBLEM:status_16") or self._build_void_mark_rgba()
                if orb is not None:
                    return _composite_orb_with_clean_medallion(orb, med)
            if item_id == "POWER_MARK":
                orb = self._get_studio_base_orb("WATER")
                med = self._load_single_enemy_source("ENC:019")
                if orb is not None and med is not None:
                    return _composite_orb_with_clean_medallion(orb, med)
            if item_id == "SCORCH_MARK":
                orb = self._get_studio_base_orb("DARK")
                med = self._load_single_enemy_source("ICON1554")
                if orb is not None and med is not None:
                    return _composite_orb_with_clean_medallion(orb, med)
            if item_id == "WEATHER_OMEN":
                orb = self._get_studio_base_orb("LIGHT")
                med = self._load_single_enemy_source("ICON1552")
                if orb is not None and med is not None:
                    return _composite_orb_with_clean_medallion(orb, med)

        return self._build_fallback_vector_icon(group, item_id)

    def _load_single_enemy_source(self, spec: str) -> Image.Image | None:
        if spec.startswith("CARD_EMBLEM:"):
            st = spec.split(":")[1]
            p = self.repo_root / "backups" / "tos_encyclopedia" / "runestone_statuses_clean" / st / "card_0.png"
            if p.is_file():
                im = Image.open(p).convert("RGB")
                # Exact `(26, 36, 114, 124)` circular header emblem on `status_XX/card_0.png` (`88x88`)
                sub = im.crop((26, 36, 114, 124)).resize((64, 64), Image.Resampling.LANCZOS)
                arr = np.asarray(sub, dtype=np.uint8)
                yy, xx = np.mgrid[0:64, 0:64]
                alpha = np.clip((30.8 - np.sqrt((xx - 31.5) ** 2 + (yy - 31.5) ** 2)) * 85.0, 0.0, 255.0).astype(np.uint8)
                return Image.fromarray(np.dstack([arr, alpha]), mode="RGBA")
            return None
        if spec.startswith("MARK_CROP:"):
            st = spec.split(":")[1]
            p = self.repo_root / "backups" / "tos_encyclopedia" / "runestone_statuses_clean" / st / "orb_0.png"
            if p.is_file():
                im = Image.open(p).convert("RGB")
                full = np.asarray(im, dtype=np.uint8)
                fh, fw, _ = full.shape
                # Auto-locate circular mark in upper-right quadrant (excluding blue Water orb pixels where B - R > 45)
                roi = full[: int(fh * 0.52), int(fw * 0.36) :].astype(np.float32)
                warm_bright = (roi[..., 0] > 115.0) & ((roi[..., 2] - roi[..., 0]) < 30.0)
                ys, xs = np.nonzero(warm_bright)
                if len(xs) >= 20:
                    cx = int(fw * 0.36) + float(xs.min() + xs.max()) * 0.5
                    cy = float(ys.min() + ys.max()) * 0.5
                    rad = max(float(xs.max() - xs.min()), float(ys.max() - ys.min())) * 0.54 + 2.0
                else:
                    cx, cy, rad = fw * 0.62, fh * 0.24, fh * 0.20
                sub = im.crop((max(0, int(round(cx - rad))), max(0, int(round(cy - rad))), min(fw, int(round(cx + rad))), min(fh, int(round(cy + rad))))).resize(
                    (64, 64), Image.Resampling.LANCZOS
                )
                arr = np.asarray(sub, dtype=np.uint8)
                yy, xx = np.mgrid[0:64, 0:64]
                alpha = np.clip((30.5 - np.sqrt((xx - 31.5) ** 2 + (yy - 31.5) ** 2)) * 85.0, 0.0, 255.0).astype(np.uint8)
                return Image.fromarray(np.dstack([arr, alpha]), mode="RGBA")
            return None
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
                return im.crop((int(w * 0.05), int(h * 0.05), int(w * 0.95), int(h * 0.95))).convert("RGBA")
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
                    x0, y0 = 19 + c * step, 19 + r * step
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
        if kind == "SYNTH_VOID_MARK":
            vm = self._build_void_mark_rgba().resize((ICON_PX - 18, ICON_PX - 18), Image.Resampling.LANCZOS)
            canvas.alpha_composite(vm, (9, 9))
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
    for cls_id in ENEMY_ICON_V4_CLASSES:
        key = f"ICON:{cls_id}"
        if key not in tips:
            tips[key] = f"官方敌技状态栏图标：{cls_id}（选中框后点击即可切换图标类别）"
    return tips
