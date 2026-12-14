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
import importlib
import io
import threading
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFont

from ml.schema import ELEMENT_TO_IDX, HAZARD_TO_IDX
from ml.tools.v3_annotator import enemy_skill_tips as _enemy_skill_tips_mod
from ml.tools.v3_annotator.schema_v3 import ENEMY_ICON_UI_CATALOG, ENEMY_ICON_V4_CLASSES

importlib.reload(_enemy_skill_tips_mod)
ENEMY_ICON_TIPS_ZH = _enemy_skill_tips_mod.ENEMY_ICON_TIPS_ZH
ENEMY_ICON_BOARD_PREVIEW_SPEC = _enemy_skill_tips_mod.ENEMY_ICON_BOARD_PREVIEW_SPEC

ICON_PX = 112

VISUAL_TIPS_BY_KEY: dict[str, str] = {
    # Special uncertain / tool brushes
    "SPECIAL:IGNORE_CELL": "整颗珠子被浮动提示或特效完全挡死时使用：跳过该格全部训练误差，保留同盘其余好珠子！",
    "SPECIAL:HAZ_UNCERTAIN": "仅跳过该格特殊符石状态的训练误差，底色/种族等看得清的属性照常参与训练。",
    "SPECIAL:OVL_UNCERTAIN": "仅跳过该格盘面地形/拼图/起结标记的训练误差，其余看得清的属性照常参与训练。",
    "SPECIAL:ERASE_STATES": "一键清除单元格上的叠加状态、地形、印记、种族与强弱化，恢复普通底色珠。",
    "SPECIAL:BUOY_NONE": "当前回合队伍头像栏上无成员起动浮标（常规自由起手回合）。",
    "SPECIAL:BUOY_UNCERTAIN": "队伍头像栏被特效或通知遮挡、无法确认是否有起动浮标时勾选：跳过浮标头训练误差。",
    "SPECIAL:TEAM_BUOY": "队伍头像栏成员起动浮标(#87)：指定成员头像亮起发光菱形浮标且盘面暗化，必须从该成员头像垂直下拉起手！",
    # Elements
    "ELEMENT:WATER": "水符石：蓝色水滴造型，内部为双勾水波纹（快捷键 1）",
    "ELEMENT:FIRE": "火符石：红色圆石造型，内部为三苗火焰纹（快捷键 2）",
    "ELEMENT:WOOD": "木符石：翠绿方圆造型，内部为十字叶片脉络（快捷键 3）",
    "ELEMENT:LIGHT": "光符石：金黄八角星造型，内部为十字星芒纹（快捷键 4）",
    "ELEMENT:DARK": "暗符石：紫色多棱石造型，内部为弯月纹（快捷键 5）",
    "ELEMENT:HEART": "心符石：粉红方石造型，内部为饱满爱心纹（快捷键 6）",
    "ELEMENT:HIDDEN": "全遮问号/隐藏珠(?)：暗青黑球体印有亮白「?」，静态下完全看不出底色（点击自动同步问号状态，快捷键 Q）",
    "ELEMENT:EMPTY": "空洞/封界缺格：缩盘缺角、封界石阵封死格或碎裂空坑，格内无可用符石",
    "ELEMENT:UNKNOWN": "底色看不清(免算)：底色被强光或移形换影骗色干扰时点涂，仅免算底色误差",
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
    "HAZARD:FROZEN": "冻结/冰封珠(4态统一画笔)：①半冰冻(可正常移动/消除，未消下回变冰封)；②冰封1(全冻·剩3回·几乎不见色)；③冰封2(微融·剩2回·约70%冰层)；④冰封3(浅融·剩1回·约30%薄霜)。注意：冰封期间不可消除/转化/引爆，但转珠时仍可正常移动与掉落！",
    "HAZARD:ICE_SEALED": "冰封(3/2/1回·可移不可消)：整颗格子被方形蓝紫冰晶覆盖，历 3→2→1 回合自动溶解；冰封期间不可消除、转化或引爆，但转珠时仍可正常触碰移动与重力掉落！",
    "HAZARD:BLOOD_DRAIN_LOCKED": "化血/锁定符石：版面珠体四周包覆银灰石壳藤锁，中央仍露出底色珠心",
    "HAZARD:PETRIFIED": "石化符石(支持1~3重)：版面上整颗变为暗黑熔岩裂纹巨石，不可移动也不可直接消除，需四邻消除逐层解封",
    "HAZARD:BOMB": "爆破炸弹(珠#09)：版面珠体嵌有灰黑六角机械地雷环与中央红核，触碰即扣指定血量（不强制停手，不碰不自爆）",
    "HAZARD:QUESTION": "半透问号珠(?·底色可见)：珠面覆半透明「?」迷雾但仍能分辨水火木光暗心底色时叠加使用（全黑看不出底色请直接点上方『全遮问号?』）",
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
    "HAZARD:UNMATCHABLE": "符石禁咒/禁消(#23 无法消除)：符石表面覆半透明红色禁行斜杠圆环「⊘」（如【消心禁咒】【消水禁咒】），该属性符石即使连成 3 颗也无法消除；保留珠子底色并点涂叠加（按住 Shift 单击某珠可一键标定/取消全盘同色禁咒珠）！",
    "HAZARD:STICKY_CORROSION": "黏腐/轨迹腐蚀(#26)：珠体覆盖紫黑/暗绿黏液，手指触碰立即停止移动",
    "HAZARD:MIASMA": "瘴气地形(#27)：珠面漂浮毒绿孢子烟雾颗粒，经过会累积瘴气%",
    "HAZARD:CHAR_ORB_TERRAIN": "角色符石地形(#54/#78)：格位带亮金/青色人物地形边框，须角色珠通行或停放",
    "HAZARD:LIGHT_PRISON": "连环光牢(#41)：整行或整列贯穿耀眼青白/洋红直线激光束，触碰即停",
    "HAZARD:BARRIER_TERRAIN": "结界地形(#44)：多格笼罩半透明青绿发光方格结界网，结界内仅限首批消除且不可转化/引爆",
    "HAZARD:TIME_REDUCE_TERRAIN": "缩时地形(#53)：格位呈现沙漏时钟波纹，经过会扣减转珠时间",
    "HAZARD:MUD_SWAMP": "泥沼地形(#80)：深棕泥浆气泡沼泽覆盖格位，触碰缩时并封印成员攻击",
    "HAZARD:BOARD_STARTING_BUOY": "盘面起动浮标(#87)：单颗符石正上方悬浮发光青白/金黄菱形起手浮标",
    "HAZARD:HIGANBANA_TERRAIN": "彼岸葬花地型(我方+2C增益地形)：13周年黑金『萬法根念‧阿賴耶識 / 最勝龍雷‧帝釋天』角色符石制造的专属正面地形，格位右下角绽放【猩红彼岸花+蓝紫冥花簇】；每消除格内 1 粒符石额外 +2 Combo，请保留珠子底色并点涂叠加！",
    "HAZARD:CORRODED": "腐化符石(#43)：暗黑紫红裂痕腐化珠态",
    "HAZARD:WITHERED_VINE": "枯藤符石(#91)：珠体缠绕干枯棕褐藤蔓（无铁刺）",
    "HAZARD:SLEEP": "睡眠符石(#48)：珠面带催眠气泡 / Zzz 沉睡徽记",
    "HAZARD:FLAME_TERRAIN": "火焰终点(#29 必停格)：指定停手格旋转粉红/金红火焰漩涡，必须在该格结束转珠（物理同红灯终点，非触碰扣血）",
    # Terrains, Puzzle Submodes & Start/Stop Markers
    "OVERLAY:PUZZLE": "拼图框(键P)：多格连通的金色/银色凹凸拼图外框，支持左键点涂或拖拽拉框；若同盘出现『双拼图』，直接用此画笔在版面上把两个拼图区域都标出即可！",
    "OVERLAY:PUZZLE_NORMAL": "拼图框(键P)：多格连通的金色/银色凹凸拼图外框，支持左键点涂或拖拽拉框；双拼图直接标出两个区域即可",
    "OVERLAY:STORM": "暴风地形(#36)：版面格位上方笼罩灰白色旋转狂风气旋迷雾，触碰即停且不可消除",
    "OVERLAY:SHATTERED": "碎裂地形(#35)：版面棋盘底板崩裂成漆黑放射状蛛网裂坑，可穿过但内部符石无法消除",
    "OVERLAY:BURNING_TILE": "燃烧地形(#25 碰伤)：版面格位燃起金橙色烈焰底框，手指经过即扣血",
    "OVERLAY:SCORCHING_TILE": "灼热地形(#28 消伤)：版面格位底板呈现碎裂熔岩火炭框，经过不扣血、在该格内消除符石才扣血",
    "OVERLAY:END_FORBIDDEN_BLOODBATH": "血浴地形(#31 禁停)：版面格位浸泡在暗红血池中（敌技栏图标为猩红血晶光斑），可穿过、在此停手则整回攻击无效",
    "OVERLAY:BLACK_HOLE": "黑洞地形(#32 禁停)：版面符石背后呈现紫黑色扭曲引力黑洞，可穿过、在此停手即死",
    "OVERLAY:TRAFFIC_LIGHT_MARKER": "起结有序漩涡(#30)：绿色起点漩涡(GO)与红色终点漩涡(STOP)，共用右侧#30漩涡敌技图标",
    "OVERLAY:TRAFFIC_START_GO": "绿起漩涡(#30 起点GO)：符石带GO与翠绿旋转漩涡，必须从此格起手（敌技栏共用#30起结有序漩涡图标）",
    "OVERLAY:TRAFFIC_END_STOP": "红终漩涡(#30 终点STOP)：符石外围旋转红色漩涡，必须在此格停手（敌技栏共用#30起结有序漩涡图标）",
    "OVERLAY:TRAFFIC_BOTH": "起终同格漩涡(#30)：同一格兼具绿起与红终漩涡要求，须从此格起手并回到此格停手（共用#30起结有序图标）",
    "OVERLAY:STICKY_CORROSION": "黏腐/轨迹腐蚀(#26 碰停)：格位泛起青白/翠绿腐蚀黏液，手指一经触碰立即停止移动",
    "OVERLAY:LIGHT_PRISON": "连环光牢(#41 激光)：整行或整列贯穿青白/翠绿激光束（敌技栏图标为双束交叉绿激光石），一经触碰立即停手",
    "OVERLAY:BARRIER_TERRAIN": "结界地形(#44 仅首消)：多格笼罩半透明青绿方格结界网，结界内仅限首批消除且不可转化/引爆",
    "OVERLAY:CHAR_ORB_TERRAIN": "角色符石地形(#54/#78)：格位带亮金黄框或石框，要求角色珠停入或仅限角色珠通行",
    "OVERLAY:MIASMA": "瘴气地形(#27)：敌技栏图标为紫雾，版面格位上表现为漂浮毒绿孢子瘴气雾，手指经过会累积瘴气%",
    "OVERLAY:TIME_REDUCE_TERRAIN": "缩时地形(#53)：格位笼罩紫粉沙漏框，每次触碰减少移动符石时间",
    "OVERLAY:MUD_SWAMP": "泥沼地形(#80)：格位覆盖深棕泥浆漩涡沼泽，触碰缩时并令成员陷入无法攻击状态",
    "OVERLAY:FLAME_TERRAIN": "火焰终点(#29 必停格)：指定停手格旋转粉红火焰漩涡（敌技栏为#29红圈火焰纹章），必须在该格结束转珠",
    "OVERLAY:BOARD_STARTING_BUOY": "盘面格内起动浮标(#87)：单颗符石正上方悬浮发光青金菱形浮标，必须从该盘面格起手",
    "OVERLAY:HIGANBANA_TERRAIN": "彼岸葬花地型(我方+2C增益地形)：13周年黑金『萬法根念‧阿賴耶識 / 最勝龍雷‧帝釋天』角色符石制造的专属正面地形，格位右下角绽放【猩红彼岸花+蓝紫冥花簇】；每消除格内 1 粒符石额外 +2 Combo，请保留珠子底色并点涂叠加！",
    # 6 Official Corner Marks
    "MARK:NONE": "无敌技角标印记：右上角无印记（若有种族章请在上方『7大种族圆章』标定）",
    "MARK:VOID_MARK": "虚之印记(#16)：珠体右上角悬浮【紫粉圆环+彼岸花】圆印（每消除 1 粒叠 1 层，满 10 重回合末即死！）",
    "MARK:POWER_MARK": "力的印记(敌技#19)：珠体右上角悬浮【铁齿轮+橙光握拳】圆印（消除提升印记层数）",
    "MARK:CHASE": "淡化印记(#14)：珠体右上角悬浮【红圈白剑】圆印（官方百科#14，每消除减少敌人阳之气）",
    "MARK:GAZE": "净化印记(#15)：珠体右上角悬浮【金圈满月星芒】圆印（官方百科#15，每消除减少敌人阴之气）",
    "MARK:SCORCH_MARK": "消炎印记(#18)：珠体右上角悬浮【红圈绿叶】圆印（官方百科#18，每消除减少 1 层炎之气）",
    "MARK:WEATHER_OMEN": "除雷印记(#19)：珠体右上角悬浮【铜金圈避雷针电弧】圆印（官方百科#19，每消除减少 1 层雷之气）",
    "MARK:UNCERTAIN": "印记看不清(免算)：右上角印记模糊难辨时使用，仅免算印记头训练误差",
    "ICON:ICON_VOID_MARK": "【虛之印記】敌技状态栏图标：紫粉圆环彼岸花印记（可带属性角标如『虛之印記-火』）；每消1粒叠1层，满10层即死！",
    "ICON:UI_MARK_SCORCH": "【消炎印記】敌技状态栏附着图标(#18 · 常伴随上方 #73 炎之气 N 层一同出现)：红金圆环内嵌绿叶扇纹，提示每回合给符石添加消炎印记，每消除 1 粒消炎印记符石减少敌人 1 层炎之气！",
    "ICON:UI_MARK_CHASE": "【淡化印記】敌技状态栏附着图标(#14 · 常伴随 #69 阳之气一同出现)：红圈内嵌白色短剑，每消除 1 粒淡化印记符石减少敌人阳之气！",
    "ICON:UI_MARK_GAZE": "【淨化印記】敌技状态栏附着图标(#15 · 常伴随 #68 阴之气一同出现)：金圈内嵌满月星芒，每消除 1 粒净化印记符石减少敌人阴之气！",
    "ICON:UI_MARK_WEATHER": "【除雷印記】敌技状态栏附着图标(#19 · 常伴随 #72 雷之气一同出现)：铜金圆环内嵌避雷针电弧，每消除 1 粒除雷印记符石减少敌人 1 层雷之气！",
    "ICON:UI_BLOOD_LOCK_HINT": "【鎖定符石 / 化血符石】通用状态栏图标(ICON222 褐灰藤石块 / ICON196 单属石藤珠)：敌人每回合或进场将全版/指定符石锁定或化血（未被消除时回血、扣血或减攻）！",
    "ICON:ICON_ANTI_FIRST_WAVE": "【反首消X符石盾】（银铜盾+属性珠·无反弹箭头）：首批消除指定属性符石时，敌人承受伤害变为 1（仅减伤、无反击伤害；解盾策略：首批禁消该色、允许次批天降消除）！",
    "ICON:UI_ANTI_FIRST_COUNTER": "【反首消X符石‧吸收反擊盾】（银铜盾+属性珠+白色「<↘」折线反弹箭头）：首批消除指定属性符石时，敌人不受伤/吸收回复等量生命力，并向召唤师发动自身攻击力 100%/200% 反击（转珠解盾同为首批禁消该色，共用 ICON_ANTI_FIRST_WAVE 训练大类并保留细分标记）！",
    "ICON:UI_QUESTION_ORB_HINT": "【問號符石 / 隱藏問號珠先兆】（ICON090 暗青发光圆球+白色「?」）：敌人进场、每回合或死亡后将版面/掉落/轨迹符石转化为隐藏属性的「?」问号珠（底层对齐 ICON_TERRAIN_HAZARD_HINT 训练大类；注意区分 #38 漆黑照明的「黑日食白光环」图标）！",
    "ICON:ENC_038_SPOTLIGHT": "【漆黑照明 / 漆黑結聚】（#38 / #42 黑日食白光环图标）：将整块版面笼罩在漆黑暗屏中，仅手指触碰或指定照明范围内可见符石（区别于 ICON090 白色「?」问号圆球）！",
    # P&D 0 & Classic P&D Visual Tips
    "PAD_ELEMENT:WATER": "水宝珠 (Water)：蔚蓝色圆形宝珠",
    "PAD_ELEMENT:FIRE": "火宝珠 (Fire)：绯红色圆形宝珠",
    "PAD_ELEMENT:WOOD": "木宝珠 (Wood)：翠绿色圆形宝珠",
    "PAD_ELEMENT:LIGHT": "光宝珠 (Light)：金黄色圆形宝珠",
    "PAD_ELEMENT:DARK": "暗宝珠 (Dark)：深紫色圆形宝珠",
    "PAD_ELEMENT:HEART": "回复宝珠 (Heart)：粉红色爱心方形/圆形回复珠",
    "PAD_ELEMENT:JAMMER": "邪魔宝珠 (Jammer)：灰蓝带刺干扰废珠，消除无伤害",
    "PAD_ELEMENT:POISON": "毒宝珠 (Poison)：紫底黄泡骷髅毒珠，消除扣除生命值",
    "PAD_ELEMENT:MORTAL_POISON": "猛毒宝珠 (Mortal Poison)：深紫红尖刺猛毒珠，消除大幅扣血",
    "PAD_ELEMENT:BOMB": "爆弹宝珠 (Bomb)：带引信火花的深灰金属水雷珠，未消除即引爆扣血",
    "PAD_ELEMENT:HIDDEN": "暗闇遮蔽黑珠 (Blind)：被暗闇完全盖成纯黑、看不出原色的宝珠",
    "PAD_ELEMENT:UNKNOWN": "底色看不清(免算)：被特效完全遮挡时跳过该格底色误差",
    "PAD_FLAG:ENHANCED": "强化宝珠 (+)：右下角带闪亮金色「+」加号",
    "PAD_FLAG:MINUS": "弱化宝珠 (-)：右下角带蓝紫色「-」减号",
    "PAD_FLAG:LOCKED": "锁定宝珠 (🔒)：珠面附带银色挂锁，无法被转色技能变换",
    "PAD_FLAG:BLIND": "普通暗闇：宝珠表面覆暗色黑影（移动经过即可擦亮）",
    "PAD_FLAG:SUPER_BLIND": "超暗闇 (墨镜/?)：持续 N 回合的墨镜深黑遮蔽（须十字消除或按住确认）",
    "PAD_FLAG:THORN": "荆棘宝珠：宝珠外缘环绕白色尖刺，每次触碰移动扣血",
    "PAD_FLAG:CLOUD": "云遮挡 (☁)：格位上方漂浮不透明白云块遮挡视线",
    "PAD_FLAG:TAPE": "封条胶带 (Tape)：整行或整列贴上黄色封印符条，无法移动格内宝珠",
    "PAD_FLAG:ROULETTE": "转盘轮盘 (Roulette)：格位带彩色旋转光圈，定时循环变换宝珠颜色",
    "PAD_FLAG:NAIL": "钉珠 (Nail)：珠面附带银青色铁钉徽标，消除每颗追加 1% 真实追打伤害",
    "PAD_FLAG:COMBO_DROP": "枝豆/连击珠 (Combo Drop)：珠面附带金绿枝豆徽标，消除额外增加 Combo 宝珠",
    "PAD_FLAG:UNMATCHABLE": "禁消状态 (×)：宝珠打上醒目红色「✕」叉号，本回合连成 3 颗也无法消除",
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
    ("HAZARD", "ICE_SEALED"): ("status_03", "orb_1.png"),
    ("HAZARD", "PETRIFIED"): ("status_04", "orb_0.png"),
    ("HAZARD", "COAGULATED"): ("status_05", "orb_0.png"),
    ("HAZARD", "BLOOD_DRAIN_LOCKED"): ("status_08", "orb_0.png"),
    ("HAZARD", "BOMB"): ("status_09", "orb_0.png"),
    ("HAZARD", "LUMINOUS"): ("status_11", "orb_0.png"),
    ("HAZARD", "EVIL_ENERGY"): ("status_12", "orb_0.png"),
    ("HAZARD", "FOAM"): ("status_13", "orb_0.png"),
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
    # 6 Corner Marks -> Standalone enlarged official lossless circular Mark!
    "VOID_MARK": ["ICON468"],
    "POWER_MARK": ["ICON517"],
    "CHASE": ["ICON1330"],
    "GAZE": ["ICON617"],
    "SCORCH_MARK": ["ICON1554"],
    "WEATHER_OMEN": ["ICON1552"],
    "TEAM_BUOY": ["ICON811"],
    # Variants, Special Runestones, & Unified Terrains -> Verified 1:1 Official Lossless APK Icons!
    "ENCHANTED": ["ICON087"],
    "WEAKENED": ["ICON268", "ICON263"],
    "BLESSED_SHIELD": ["ICON721"],
    "MUSIC_ORB": ["ICON1053"],
    "UNMATCHABLE": ["ICON111", "ICON597"],
    "WEATHERED": ["ICON151"],
    "ELECTRIFIED": ["ICON276"],
    "FROZEN": ["ICON198", "ICON205"],
    "ICE_SEALED": ["ICON205", "ICON198"],
    "BLOOD_DRAIN_LOCKED": ["ICON222"],
    "PETRIFIED": ["ICON298"],
    "BOMB": ["ICON833"],
    "QUESTION": ["ICON090"],
    "BLACK_WHITE": ["ICON099"],
    "PURGATORY_FIRE": ["ICON1329"],
    "EVIL_ENERGY": ["ICON427"],
    "THORN": ["ICON815"],
    "COAGULATED": ["ICON676", "ICON623"],
    "FOAM": ["ICON1210"],
    "LUMINOUS": ["STATUS:status_11"],
    "MAGIC_ORB": ["ICON1617"],
    "BLOOD_THORN": ["ICON1504"],
    "PUZZLE": ["ENC:001", "ICON051"],
    "PUZZLE_NORMAL": ["ENC:001", "ICON051"],
    "PUZZLE_STRICT": ["ENC:001", "ICON051"],
    "PUZZLE_DUAL_1": ["ENC:001", "ICON051"],
    "PUZZLE_DUAL_2": ["ENC:001", "ICON051"],
    "STORM": ["ICON211"],
    "SHATTERED": ["ICON864"],
    "BURNING_TILE": ["ICON016"],
    "SCORCHING_TILE": ["ICON722"],
    "END_FORBIDDEN_BLOODBATH": ["ICON693"],
    "BLACK_HOLE": ["ICON1064"],
    "TRAFFIC_LIGHT_MARKER": ["ICON153"],
    "TRAFFIC_START_GO": ["ICON153"],
    "TRAFFIC_END_STOP": ["ICON153"],
    "TRAFFIC_BOTH": ["ICON153"],
    "STICKY_CORROSION": ["ICON195"],
    "MIASMA": ["ICON589"],
    "FLAME_TERRAIN": ["ICON465"],
    "LIGHT_PRISON": ["ICON209"],
    "BARRIER_TERRAIN": ["ICON723"],
    "TIME_REDUCE_TERRAIN": ["ICON1102"],
    "CHAR_ORB_TERRAIN": ["ICON667", "ICON1511"],
    "MUD_SWAMP": ["ICON1618"],
    "BOARD_STARTING_BUOY": ["ICON811"],
    "CORRODED": ["ICON670"],
    "WITHERED_VINE": ["ICON1621"],
    "SLEEP": ["ICON099"],
}

# Mode 3 Audited 128-Item Official Lossless APK Enemy Skill Icon Sources (+ backward-compat 43-class keys)
_PREFERRED_ENEMY_ICON_SOURCES: dict[str, list[str]] = {
    # --- Category 1: SHAPE_PUZZLE (4) ---
    "ICON_PUZZLE": ["ENC:001", "ICON051", "ICON444", "ICON445", "ICON446", "ICON447", "ICON448", "ICON449", "ICON450"],
    "ICON_CROSS_SHIELD": ["ICON868", "ICON986", "ICON987", "ICON988", "ICON989", "ICON990"],
    "ICON_T_SHAPE": ["ICON1307", "ICON1308", "ICON1309", "ICON1310", "ICON1311", "ICON1312"],
    "ICON_L_SHAPE": ["ICON1301", "ICON1302", "ICON1303", "ICON1304", "ICON1305", "ICON1306"],

    # --- Category 2: COMBO_ELEM (30) ---
    "ICON_MIN_COMBO": ["ICON103", "ICON104", "ICON105", "ICON106"],
    "UI_MIN_FIRST_COMBO": ["ICON739", "ICON737", "ICON738", "ICON740", "ICON741", "ICON742", "ICON743", "ICON744", "ICON745", "ICON746"],
    "ICON_EXACT_COMBO": ["ICON069", "ICON064", "ICON065", "ICON066", "ICON067", "ICON068", "ICON1084", "ICON1085", "ICON1086", "ICON1087"],
    "ICON_MAX_COMBO": ["ICON147", "ICON148", "ICON149", "ICON150"],
    "ENC_021_COMBO_SEAL": ["ICON1472"],
    "ENC_018_FIRST_ELEM_COMBO": ["ICON715", "ICON714", "ICON716", "ICON717", "ICON718", "ICON719", "ICON720"],
    "ICON_EQUAL_COMBO": ["ICON371", "ICON370", "ICON225"],
    "ICON_WAVE1_KIND": ["ICON626"],
    "ENC_058_DISTINCT_KIND": ["ICON625", "ICON774", "ICON775"],
    "UI_WAVE1_SAME_DOUBLE_Q": ["ICON1685"],
    "UI_WAVE1_THREE_Q_ORBS": ["ICON1686"],
    "ENC_088_WAVE2_COMBO": ["ICON1365", "ICON646", "ICON647", "ICON648", "ICON649", "ICON650", "ICON651", "ICON652", "ICON653", "ICON654", "ICON655", "ICON656", "ICON657"],
    "ICON_NO_CASCADE": ["ICON1378"],
    "ENC_081_COLD_QI": ["ICON1549"],
    "ENC_004_TWO_ELEM": ["ICON093", "ICON454", "ICON189", "ICON847"],
    "ICON_THREE_ELEMENTS": ["ICON092", "ICON455", "ICON191", "ICON848", "ICON849", "ICON850", "ICON851", "ICON852", "ICON853", "ICON854"],
    "ENC_006_FOUR_ELEM": ["ICON187", "ICON456", "ICON192"],
    "ICON_FIVE_ELEMENTS": ["ICON094", "ICON190", "ICON199", "ICON569", "ICON086"],
    "ICON_FULL_BOARD_CLEAR": ["ICON615"],
    "ICON_CLEAR_ALL_ELEMENT": ["ICON797", "ICON798", "ICON799", "ICON800", "ICON801"],
    "UI_CLEAR_ALL_FRAME": ["ICON072", "ICON071", "ICON073", "ICON070", "ICON074", "ICON116"],
    "ICON_DIGITAL_COUNT": ["ICON1427"],
    "ICON_ELEM_BURST": ["ICON1259", "ICON1255", "ICON1256", "ICON1257", "ICON1258", "ICON1495", "ICON1502", "ICON1503"],
    "ENC_064_COND_DRAIN": ["ICON1326", "ICON1320", "ICON1321", "ICON1322", "ICON1323", "ICON1324", "ICON1325", "ICON1327", "ICON1328"],
    "ENC_079_TEMP_CRITICAL": ["ICON1083"],
    "ENC_089_ICE_BURST": ["ICON1619"],
    "ENC_090_FLAME_BURST": ["ICON1620"],
    "ENC_091_WIND_BURST": ["ICON1621"],
    "ENC_092_HOLY_BURST": ["ICON1622"],
    "ENC_093_ABYSS_BURST": ["ICON1623"],

    # --- Category 3: PROT_RACE_FORBID (17) ---
    "ICON_ENCHANTED_BREAKTHROUGH": ["ICON087"],
    "ICON_ORB_PROTECTION": ["ICON721"],
    "ICON_ANTI_FIRST_WAVE": ["ICON1465", "ICON1466", "ICON1467", "ICON1468", "ICON1469", "ICON1470"],
    "UI_ANTI_FIRST_COUNTER": ["ICON418", "ICON419", "ICON420", "ICON421", "ICON422", "ICON423", "ICON1654", "ICON1655", "ICON1656", "ICON1657", "ICON1658", "ICON1659"],
    "UI_ANTI_FW_BROKEN_SHIELD": ["ICON1648", "ICON1649", "ICON1650", "ICON1651", "ICON1652", "ICON1653", "ICON402"],
    "ENC_046_COMBO_NULLIFY": ["ICON832", "ICON827", "ICON828", "ICON829", "ICON830", "ICON831"],
    "ENC_062_RECOVERY_REVERSAL": ["ICON533", "ICON1130"],
    "ICON_UNMATCHABLE": ["ICON111", "ICON107", "ICON108", "ICON109", "ICON110", "ICON021", "ICON1028", "ICON1029", "ICON1030", "ICON1031", "ICON1032", "ICON1033", "ICON597"],
    "ICON_WEAKENED_FORBID": ["ICON268", "ICON263", "ICON264", "ICON265", "ICON266", "ICON267"],
    "RACE_SHIELD_GOD": ["ICON413"],
    "RACE_SHIELD_DEMON": ["ICON410"],
    "RACE_SHIELD_HUMAN": ["ICON414"],
    "RACE_SHIELD_BEAST": ["ICON416"],
    "RACE_SHIELD_DRAGON": ["ICON411"],
    "RACE_SHIELD_ELF": ["ICON412"],
    "RACE_SHIELD_MACHINA": ["ICON415"],
    "UI_FORBID_RACE_ORB": ["ICON1491", "ICON1488", "ICON1489", "ICON1490", "ICON1492", "ICON1493", "ICON1494"],

    # --- Category 4: TERRAIN_STEP (23) ---
    "ICON_TRAFFIC_LIGHT": ["ICON153"],
    "ENC_029_FLAME_END": ["ICON465"],
    "ICON_STARTING_BUOY": ["ICON811"],
    "UI_ELEM_START_ORB": ["ICON750", "ICON751", "ICON752", "ICON753", "ICON754", "ICON755"],
    "ICON_CHAR_ORB_TERRAIN": ["ICON667"],
    "ENC_078_CHAR_ORB_PASS": ["ICON1511"],
    "ICON_STEP_LIMIT": ["SYNTH_STEP_LE", "ICON1339", "ICON432"],
    "ENC_060_STEP_RANGE": ["SYNTH_STEP_EQ", "ICON432", "ICON1339"],
    "ENC_052_STEP_HURT": ["ICON009", "ICON1609"],
    "ICON_BURNING_TRAIL": ["ICON016"],
    "ICON_CORROSION_TRAIL": ["ICON195", "ICON1187"],
    "ENC_027_MIASMA": ["ICON589", "ICON1123"],
    "ENC_028_SCORCHING": ["ICON722"],
    "ENC_031_BLOODBATH": ["ICON693"],
    "ENC_032_BLACK_HOLE": ["ICON1064", "ICON629", "ICON1430"],
    "ENC_035_SHATTERED": ["ICON864"],
    "ENC_036_STORM": ["ICON211", "ICON1122", "ICON1012"],
    "ENC_041_LIGHT_PRISON": ["ICON209", "ICON1199", "ICON1126"],
    "ENC_044_BARRIER": ["ICON723"],
    "ENC_053_TIME_REDUCE": ["ICON1102"],
    "ENC_059_PURGATORY": ["ICON1329"],
    "ENC_080_MUD_SWAMP": ["ICON1618"],
    "UI_FOG_TERRAIN": ["ICON810"],

    # --- Category 5: ORB_MARK (28) ---
    "ICON_VOID_MARK": ["ICON468", "ICON480", "ICON481", "ICON482", "ICON483", "ICON484", "ICON485", "ICON486", "ICON487", "ICON488", "ICON489"],
    "ENC_019_POWER_MARK": ["ICON517", "ICON521", "ICON522", "ICON523", "ICON524", "ICON525", "ICON526", "ICON527", "ICON528", "ICON529", "ICON530"],
    "ENC_068_YIN_QI": ["ICON1331"],
    "UI_MARK_GAZE": ["ICON617"],
    "ENC_069_YANG_QI": ["ICON1332"],
    "UI_MARK_CHASE": ["ICON1330"],
    "ENC_072_THUNDER_QI": ["ICON1551"],
    "UI_MARK_WEATHER": ["ICON1552"],
    "ENC_073_FLAME_QI": ["ICON1553"],
    "UI_MARK_SCORCH": ["ICON1554"],
    "ICON_MONOCHROME_DISGUISE": ["ICON099", "ICON1200"],
    "ENC_049_DISGUISE": ["ICON202"],
    "UI_QUESTION_ORB_HINT": ["ICON090"],
    "ENC_038_SPOTLIGHT": ["ICON629"],
    "ICON_ELECTRIFIED_HINT": ["ICON276"],
    "UI_FROZEN_HINT": ["ICON198", "ICON205"],
    "ICON_FROZEN_PETRIFIED_HINT": ["ICON298"],
    "UI_COAGULATED_HINT": ["ICON676", "ICON623"],
    "ICON_WEATHERED_BOMB_HINT": ["ICON151"],
    "UI_BOMB_HINT": ["ICON833"],
    "UI_BLOOD_LOCK_HINT": ["ICON222"],
    "UI_LOCKED_ORB_SHIELD": ["ICON196"],
    "UI_SEALED_CHAIN_ORB": ["ICON197"],
    "UI_THORN_HINT": ["ICON815"],
    "UI_MUSIC_ORB_HINT": ["ICON1053"],
    "UI_FOAM_ORB_HINT": ["ICON1210"],
    "UI_EVIL_ORB_HINT": ["ICON427"],
    "UI_BLOOD_THORN_HINT": ["ICON1504", "ICON1505", "ICON1506", "ICON1507", "ICON1508", "ICON1509", "ICON1510"],

    # --- Category 6: NON_BOARD (26 Official Lossless Families, auto hard-negatives!) ---
    "ENC_020_PCT_DEFENSE": ["ICON143"],
    "ENC_075_IMMUNE": ["ICON031"],
    "ENC_002_PRE_ATTACK": ["ICON028"],
    "ENC_045_DMG_REDUCE": ["ICON003"],
    "ENC_022_RESIST_GAUGE": ["ICON536", "ICON966", "ICON916", "ICON959"],
    "ENC_037_HIT_SHIELD": ["ICON1349", "ICON1475", "ICON1476", "ICON1477", "ICON1478", "ICON1479"],
    "ENC_034_COUNTER": ["ICON023"],
    "ENC_047_RECOIL": ["ICON101"],
    "ENC_033_POISON": ["ICON005", "ICON156", "ICON006", "ICON672", "ICON673", "ICON674", "ICON675"],
    "ENC_056_STEALTH": ["ICON377"],
    "ENC_063_COUNTDOWN": ["ICON015", "ICON813", "ICON1198"],
    "ENC_085_IMMORTAL": ["ICON082"],
    "ENC_095_DISPEL": ["ICON186"],
    "ENC_017_KILL_ORDER": ["ICON1161", "ICON1162", "ICON1163"],
    "ENC_051_SKILL_RESET": ["ICON029", "ICON1355", "ICON030", "ICON097"],
    "ENC_074_EP_COST": ["ICON1435", "ICON1436", "ICON1437", "ICON1438", "ICON1434"],
    "ENC_024_HP_COST": ["ICON808", "ICON806", "ICON807", "ICON809", "ICON018", "ICON1645", "ICON1646"],
    "ENC_039_CHAOS_GAUGE": ["ICON834", "ICON1131", "ICON1274"],
    "ENC_043_CORRUPTION": ["ICON670"],
    "ENC_055_DEATH_BLAST": ["ICON095", "ICON160"],
    "ENC_065_HP_CAP": ["ICON912", "ICON907", "ICON903", "ICON904", "ICON905", "ICON906", "ICON908", "ICON909", "ICON910", "ICON911"],
    "ENC_071_STONE_JAIL": ["ICON1544"],
    "ENC_082_SPIRIT_SHIELD": ["ICON1514", "ICON1515", "ICON1516", "ICON1517", "ICON1518", "ICON1519", "ICON1615"],
    "ENC_086_BLESSING_LAW": ["ICON1600", "ICON1601", "ICON1602", "ICON1603", "ICON1604", "ICON1605", "ICON1606"],
    "ENC_083_PULSE_FLOW": ["ICON1598", "ICON1557", "ICON1558", "ICON1559", "ICON1560", "ICON1561", "ICON1562"],
    "ENC_084_STS_WEAK": ["ICON1625"],

    # --- Backward-compat backend V4 class_id fallback lookups (not rendered in Stage ② UI palette) ---
    "ICON_FORBID_ALL": ["ICON533", "ICON1491"],
    "ICON_RACE_SHIELD": ["ICON413", "ICON410", "ICON414", "ICON416", "ICON411", "ICON412", "ICON415"],
    "ICON_TERRAIN_HAZARD_HINT": ["ICON810", "ICON693", "ICON1064"],
    "ICON_LUMINOUS": ["ICON1053"],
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


def _to_square_rgb(rgb_arr: np.ndarray) -> np.ndarray:
    """Guarantees a strict 1:1 square RGB patch without ever stretching or squashing non-square crops."""
    h, w = rgb_arr.shape[:2]
    if h == w:
        return rgb_arr
    if abs(h - w) <= max(4, int(min(h, w) * 0.12)):
        side = min(h, w)
        y0 = (h - side) // 2
        x0 = (w - side) // 2
        return rgb_arr[y0 : y0 + side, x0 : x0 + side]
    side = max(h, w)
    out = np.full((side, side, 3), (24, 31, 44), dtype=np.uint8)
    y0 = (side - h) // 2
    x0 = (side - w) // 2
    out[y0 : y0 + h, x0 : x0 + w] = rgb_arr
    return out


def _composite_orb_with_clean_medallion(orb_rgb: np.ndarray, medallion_rgba: Image.Image) -> Image.Image:
    """
    Renders a **100% complete, undistorted 1:1 studio orb** (`96x96` at `(6, 10)`) + a crisp **`44x44`
    official circular medallion** in the top-right corner (`(63, 5)`), with ZERO cut-offs or stretching!
    """
    canvas = _make_dark_slate_canvas(ICON_PX)
    sq_orb = _to_square_rgb(orb_rgb)
    orb_im = Image.fromarray(sq_orb, mode="RGB").resize((96, 96), Image.Resampling.LANCZOS).convert("RGBA")
    orb_im = ImageEnhance.Sharpness(orb_im).enhance(1.22)
    canvas.alpha_composite(orb_im, (6, 10))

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

        safe_name = f"{key[0]}__{key[1]}_v34.webp".replace("/", "_")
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

    # Pixel-verified exact `6x5` board bounding boxes `(left, top, right, bottom)` on official Encyclopedia `slide_1.png`
    _EXACT_ENC_SLIDE_BOXES: dict[int, tuple[int, int, int, int]] = {
        1: (28, 280, 882, 992),
        3: (28, 241, 882, 953),
        25: (28, 46, 892, 766),
        26: (28, 72, 892, 792),
        27: (34, 512, 886, 1222),
        28: (28, 52, 892, 772),
        29: (28, 72, 892, 792),
        30: (28, 226, 892, 946),
        31: (28, 52, 892, 772),
        32: (28, 220, 892, 940),
        35: (28, 228, 892, 948),
        36: (28, 220, 892, 940),
        41: (28, 222, 892, 942),
        44: (28, 46, 892, 766),
        48: (28, 246, 892, 966),
        53: (28, 220, 892, 940),
        54: (28, 220, 892, 940),
        59: (28, 225, 892, 945),
        80: (28, 232, 892, 952),
    }

    def _get_enc_board(self, skill_num: int) -> Image.Image | None:
        if skill_num in self._enc_board_cache:
            return self._enc_board_cache[skill_num]
        p = self.repo_root / "backups" / "tos_encyclopedia" / "enemy_skills" / f"skill_{skill_num:03d}" / "slide_1.png"
        if not p.is_file():
            self._enc_board_cache[skill_num] = None
            return None
        try:
            im = Image.open(p).convert("RGB")
            if skill_num in self._EXACT_ENC_SLIDE_BOXES:
                board_crop = im.crop(self._EXACT_ENC_SLIDE_BOXES[skill_num])
                self._enc_board_cache[skill_num] = board_crop
                return board_crop

            from ml.tools.build_phase4_v2_board_dataset import has_6x5_grid_periodicity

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
        """Crops 100% clean, interior un-highlighted 144x144 studio orbs from pixel-aligned `skill_030`."""
        coords = {
            "WATER": (30, 2, 3),
            "FIRE": (30, 1, 3),
            "WOOD": (30, 3, 2),
            "LIGHT": (30, 2, 4),
            "DARK": (30, 1, 2),
            "HEART": (80, 2, 2),
        }
        if elem_name not in coords:
            return None
        sk, r, c = coords[elem_name]
        return self._crop_enc_cells(sk, r, c, pad_frac=-0.03)

    def _crop_refined_curated_cell(
        self,
        rel_path: str,
        row: int,
        col: int,
        exact_board_box: tuple[int, int, int, int] | None = None,
        pad_frac: float = 0.0,
    ) -> np.ndarray | None:
        """Crops an exact cell from a curated gameplay image (with optional pixel-verified board box to eliminate pillar shift)."""
        p = self.repo_root / rel_path
        if not p.is_file():
            return None
        try:
            im = Image.open(p).convert("RGB")
            if exact_board_box is not None:
                bd = im.crop(exact_board_box)
            else:
                from ml.tools.download_broad_youtube_corpus import detect_refined_board_coords
                from ml.tools.extract_tos_dataset import detect_tos_board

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
            px, py = cw * pad_frac, ch * pad_frac
            return np.asarray(
                bd.crop(
                    (
                        max(0, int(round(col * cw - px))),
                        max(0, int(round(row * ch - py))),
                        min(bw, int(round((col + 1) * cw + px))),
                        min(bh, int(round((row + 1) * ch + py))),
                    )
                ),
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
        sq = _to_square_rgb(rgb_arr)
        im = Image.fromarray(sq, mode="RGB").resize((ICON_PX - 8, ICON_PX - 8), Image.Resampling.LANCZOS)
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
        # 1) Special uncertain / eraser / buoy / NONE badges
        if group == "SPECIAL":
            if item_id == "IGNORE_CELL":
                return self._build_special_badge("整格跳过", (245, 158, 11))
            if item_id == "HAZ_UNCERTAIN":
                return self._build_special_badge("状态免算", (245, 158, 11))
            if item_id == "OVL_UNCERTAIN":
                return self._build_special_badge("地形免算", (245, 158, 11))
            if item_id == "ERASE_STATES":
                return self._build_special_badge("橡皮擦", (56, 189, 248), is_eraser=True)
            if item_id == "BUOY_NONE":
                return self._build_none_badge("无起动浮标")
            if item_id == "BUOY_UNCERTAIN":
                return self._build_special_badge("浮标免算", (245, 158, 11))
            if item_id == "TEAM_BUOY":
                return self._build_starting_buoy_icon(on_portrait=True)

        if item_id in ("UNCERTAIN", "UNKNOWN") and group in ("ELEMENT", "VARIANT", "RACE", "MARK", "PAD_ELEMENT", "PAD_FLAG"):
            lbl_map = {
                "ELEMENT": "底色免算",
                "VARIANT": "变体免算",
                "RACE": "种族免算",
                "MARK": "印记免算",
                "PAD_ELEMENT": "底色免算",
                "PAD_FLAG": "状态免算",
            }
            return self._build_special_badge(lbl_map[group], (245, 158, 11))

        # 1b) Dedicated High-DPI Glossy P&D 0 & Classic P&D Orb & Status Icons (`PAD_ELEMENT` / `PAD_FLAG`)
        if group == "PAD_ELEMENT":
            return self._build_pad_element_icon(item_id)
        if group == "PAD_FLAG":
            return self._build_pad_flag_icon(item_id)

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

        if group == "ICON_BOARD":
            return self._build_icon_board_preview(item_id)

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
                return self._build_question_orb_icon(semi_transparent=False)
            if item_id == "EMPTY":
                canvas = _make_dark_slate_canvas(ICON_PX)
                d = ImageDraw.Draw(canvas)
                d.rounded_rectangle((8, 8, ICON_PX - 8, ICON_PX - 8), radius=10, fill=(20, 16, 15, 255), outline=(88, 72, 58, 255), width=3)
                d.rectangle((18, 18, ICON_PX - 18, ICON_PX - 18), fill=(11, 10, 12, 255), outline=(52, 42, 36, 255), width=2)
                d.line((18, 18, ICON_PX - 18, ICON_PX - 18), fill=(46, 38, 34, 210), width=2)
                d.line((ICON_PX - 18, 18, 18, ICON_PX - 18), fill=(46, 38, 34, 210), width=2)
                font = _load_font(15)
                txt = "空洞/封格"
                bb = d.textbbox((0, 0), txt, font=font)
                d.text(((ICON_PX - (bb[2] - bb[0])) // 2, ICON_PX // 2 - 10), txt, font=font, fill=(186, 198, 214, 255))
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
                return self._build_none_badge("无种族章")
            if item_id in RACE_MEDALLION_ICON_MAP:
                icon_id, base_el = RACE_MEDALLION_ICON_MAP[item_id]
                orb = self._get_studio_base_orb(base_el)
                med = self._load_single_enemy_source(icon_id)
                if orb is not None and med is not None:
                    return _composite_orb_with_clean_medallion(orb, med)

        # 7) Unified V4 Terrains, Jigsaw Submodes & Start/Stop Markers (served cleanly for BOTH `OVERLAY` and `HAZARD`!)
        if group in ("OVERLAY", "HAZARD"):
            terrain_img = self._build_tos_terrain_or_v4_extra_icon(item_id)
            if terrain_img is not None:
                return terrain_img

        # 8) Remaining Special Runestone Hazards (`FROZEN` authentic half-ice, `BLACK_WHITE`, `PURGATORY_FIRE`, `MAGIC_ORB`, `BLOOD_THORN`, `THORN`, `QUESTION`)
        if group == "HAZARD":
            if item_id == "UNMATCHABLE":
                # Authentic `#23 符石禁咒` (`無法消除指定種類符石`): full runestone overlaid with translucent red prohibition circle-slash (`⊘`)!
                p_s23 = self.repo_root / "backups" / "tos_encyclopedia" / "enemy_skills" / "skill_023" / "slide_1.png"
                if p_s23.is_file():
                    s23 = np.asarray(Image.open(p_s23).convert("RGB"), dtype=np.uint8)
                    if s23.shape[0] >= 520 and s23.shape[1] >= 330:
                        return self._render_board_crop_on_canvas(s23[376:516, 184:324])
                orb = self._get_studio_base_orb("WATER")
                canvas = self._render_board_crop_on_canvas(orb) if orb is not None else _make_dark_slate_canvas(ICON_PX)
                veil = Image.new("RGBA", (ICON_PX, ICON_PX), (0, 0, 0, 0))
                vd = ImageDraw.Draw(veil)
                vd.ellipse((14, 14, ICON_PX - 14, ICON_PX - 14), fill=(24, 10, 18, 86), outline=(225, 29, 72, 225), width=9)
                vd.ellipse((13, 13, ICON_PX - 13, ICON_PX - 13), outline=(251, 207, 232, 180), width=2)
                vd.line((28, ICON_PX - 28, ICON_PX - 28, 28), fill=(225, 29, 72, 225), width=10)
                canvas.alpha_composite(veil, (0, 0))
                return canvas
            if item_id == "FROZEN":
                # Authentic in-game pending Freeze (`未凍結狀態的凍結符石`): lower-half jagged blue-white ice + upper-half exposed orb!
                for cand_rel in (
                    "backups/corpus_lake/tos/user_media_staging/phone_pull_20261207_112310_AutoDora_20261206_092027_1f8c7ffc/boards/scene_011_t88.2s_6x5_a.png",
                    "ml/datasets/v3_annotator_workspace/verified_crops/tos/AutoDora_20261206_092027_1f8c7ffc/raw__tos__AutoDora_20261206_092027_1f8c7ffc__s011_board_a.png",
                ):
                    p_frz = self.repo_root / cand_rel
                    if p_frz.is_file():
                        im_b = Image.open(p_frz).convert("RGB")
                        bw, bh = im_b.size
                        cw, ch = bw / 6.0, bh / 5.0
                        # Cell (row=0, col=0) Wood half-ice orb (vivid green upper orb + crisp blue-white jagged lower ice!)
                        cell = np.asarray(im_b.crop((int(round(0.02 * cw)), int(round(0.02 * ch)), int(round(0.98 * cw)), int(round(0.98 * ch)))), dtype=np.uint8)
                        return self._render_board_crop_on_canvas(cell)
                # Clean deterministic vector fallback if gitignored real media isn't present
                orb = self._get_studio_base_orb("WOOD")
                canvas = self._render_board_crop_on_canvas(orb) if orb is not None else _make_dark_slate_canvas(ICON_PX)
                d = ImageDraw.Draw(canvas)
                d.polygon(
                    [(8, 56), (22, 42), (34, 54), (48, 38), (62, 54), (76, 40), (90, 54), (104, 44), (102, 98), (84, 104), (28, 104), (10, 98)],
                    fill=(191, 219, 254, 242),
                    outline=(59, 130, 246, 255),
                    width=3,
                )
                return canvas
            if item_id == "BLACK_WHITE":
                crop = self._crop_enc_cells(48, 2, 0, 4, 2, pad_frac=0.0)
                if crop is not None:
                    return self._render_board_crop_on_canvas(crop)
            if item_id == "PURGATORY_FIRE":
                # Official borderless heart orb inside blue-violet purgatory flame (`skill_059/slide_1.png`, row 1 col 1, x=[178..316])
                p_59 = self.repo_root / "backups" / "tos_encyclopedia" / "enemy_skills" / "skill_059" / "slide_1.png"
                if p_59.is_file():
                    im59 = Image.open(p_59).convert("RGB")
                    crop = np.asarray(im59.crop((178, 372, 316, 510)), dtype=np.uint8)
                    return self._render_board_crop_on_canvas(crop)
                crop = self._crop_enc_cells(59, 1, 1, pad_frac=-0.08)
                if crop is not None:
                    return self._render_board_crop_on_canvas(crop)
            if item_id == "MAGIC_ORB":
                orb = self._crop_enc_cells(80, 2, 2, pad_frac=-0.06)
                ring = self._load_single_enemy_source("ICON1617")
                if orb is not None and ring is not None:
                    canvas = self._render_board_crop_on_canvas(orb)
                    ring_im = ring.resize((ICON_PX - 10, ICON_PX - 10), Image.Resampling.LANCZOS)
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
                p_bt = self.repo_root / "backups/user_training_media/20261125_yt_user_batch2/C9_blood_spine_runestones/baolie_f026_t0177s_bloodspine_dark.png"
                if p_bt.is_file():
                    crop = np.asarray(Image.open(p_bt).convert("RGB").crop((342, 718, 452, 828)), dtype=np.uint8)
                    return self._render_board_crop_on_canvas(crop)
            if item_id == "THORN":
                crop = self._crop_refined_curated_cell(
                    "backups/user_training_media/20261124_thorn_6colors_complete/01_thorn_all_6colors_light_fire_complete.jpg",
                    2,
                    4,
                    exact_board_box=(3, 544, 458, 922),
                    pad_frac=0.0,
                )
                if crop is not None:
                    return self._render_board_crop_on_canvas(crop)
            if item_id == "QUESTION":
                return self._build_question_orb_icon(semi_transparent=True)

        # 9) 6 Official Corner Marks (`NONE`, `CHASE`, `GAZE`, `SCORCH_MARK`, `WEATHER_OMEN`, `VOID_MARK`, `POWER_MARK`)
        if group == "MARK":
            if item_id == "NONE":
                return self._build_none_badge("无角标印")
            mark_specs = {
                "CHASE": ("WATER", "ICON1330"),
                "GAZE": ("LIGHT", "ICON617"),
                "VOID_MARK": ("FIRE", "ICON468"),
                "SCORCH_MARK": ("FIRE", "ICON1554"),
                "WEATHER_OMEN": ("LIGHT", "ICON1552"),
                "POWER_MARK": ("WATER", "ICON517"),
            }
            if item_id in mark_specs:
                base_el, med_spec = mark_specs[item_id]
                orb = self._get_studio_base_orb(base_el)
                med = self._load_single_enemy_source(med_spec)
                if med is None and item_id == "VOID_MARK":
                    med = self._build_void_mark_rgba()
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
        if spec.startswith("ENC_RAW:"):
            sk = int(spec.split(":")[1])
            p = self.repo_root / "backups" / "tos_encyclopedia" / "enemy_skills" / f"skill_{sk:03d}" / "icon.png"
            if p.is_file():
                im = Image.open(p).convert("RGBA")
                w, h = im.size
                dx, dy = int(round(w * 0.08)), int(round(h * 0.08))
                return im.crop((dx, dy, w - dx, h - dy))
            return None
        if spec.startswith("ENC:"):
            sk = int(spec.split(":")[1])
            p = self.repo_root / "backups" / "tos_encyclopedia" / "enemy_skills" / f"skill_{sk:03d}" / "icon.png"
            if p.is_file():
                im_c = _clean_enc_skill_icon_rgba(Image.open(p), crop_frac=0.10)
                if sk == 80:
                    im_c = ImageEnhance.Brightness(im_c).enhance(1.55)
                return im_c
            return None
        if spec.startswith("STATUS:"):
            st = spec.split(":")[1]
            p = self.repo_root / "backups" / "tos_encyclopedia" / "runestone_statuses_clean" / st / "orb_0.png"
            if p.is_file():
                im = Image.open(p).convert("RGB")
                w, h = im.size
                return im.crop((int(w * 0.05), int(h * 0.05), int(w * 0.95), int(h * 0.95))).convert("RGBA")
            return None
        if spec == "MODERN_ORB_PROT":
            p_mp = (
                self.repo_root
                / "ml"
                / "datasets"
                / "phase4_v3"
                / "supplements"
                / "20261206"
                / "enemy_icon_20261206"
                / "sprites"
                / "modern_orb_prot_icon1055.png"
            )
            if p_mp.is_file():
                im_mp = Image.open(p_mp).convert("RGBA")
                arr = np.asarray(im_mp)
                ys, xs = np.nonzero(arr[..., 3] > 20)
                if len(xs) > 10:
                    im_mp = im_mp.crop((max(0, int(xs.min()) - 2), max(0, int(ys.min()) - 2), min(im_mp.width, int(xs.max()) + 3), min(im_mp.height, int(ys.max()) + 3)))
                return im_mp
            return None
        if spec == "NO_ARROW_ANTI_FW":
            p_mod = (
                self.repo_root
                / "ml"
                / "datasets"
                / "phase4_v3"
                / "supplements"
                / "20261206"
                / "enemy_icon_20261206"
                / "sprites"
                / "modern_anti_fw_bronze_water.png"
            )
            if p_mod.is_file():
                return Image.open(p_mod).convert("RGBA")
            p_s10 = self.repo_root / "backups" / "tos_encyclopedia" / "enemy_skills" / "skill_010" / "slide_1.png"
            if p_s10.is_file():
                im_s10 = Image.open(p_s10)
                if im_s10.size[0] >= 120 and im_s10.size[1] >= 130:
                    return _clean_enc_skill_icon_rgba(im_s10.crop((42, 36, 114, 126)), crop_frac=0.0)
            im_sh = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
            ds = ImageDraw.Draw(im_sh)
            ds.polygon([(32, 5), (54, 15), (49, 43), (32, 59), (15, 43), (10, 15)], fill=(180, 154, 118, 255), outline=(30, 20, 12, 255), width=2)
            ds.ellipse((19, 20, 45, 46), fill=(37, 150, 235, 255), outline=(186, 230, 253, 255), width=2)
            return im_sh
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
        if kind == "SYNTH_PUZZLE_STRICT":
            base = self._load_single_enemy_source("ENC:001") or self._load_single_enemy_source("ICON051")
            if base is not None:
                sp = base.resize((ICON_PX - 16, ICON_PX - 16), Image.Resampling.LANCZOS)
                canvas.alpha_composite(sp, (8, 8))
            return self._overlay_corner_tag(canvas, "限框", (153, 27, 27), (252, 165, 165))
        if kind == "SYNTH_DISPEL":
            d.ellipse((16, 16, ICON_PX - 16, ICON_PX - 16), fill=(30, 41, 59, 250), outline=(56, 189, 248, 255), width=4)
            d.arc((26, 26, ICON_PX - 26, ICON_PX - 26), start=30, end=315, fill=(125, 211, 252, 255), width=5)
            d.line((28, ICON_PX - 28, ICON_PX - 28, 28), fill=(244, 63, 94, 255), width=6)
            return self._overlay_corner_tag(canvas, "消附", (88, 28, 135), (240, 171, 252))
        if kind == "SYNTH_ANTI_FW_COUNTER":
            d.polygon([(50, 14), (88, 30), (80, 74), (50, 98), (20, 74), (12, 30)], fill=(180, 154, 118, 255), outline=(30, 20, 12, 255), width=3)
            d.ellipse((30, 36, 70, 76), fill=(37, 150, 235, 255), outline=(186, 230, 253, 255), width=2)
            d.line([(92, 34), (60, 56), (92, 82)], fill=(255, 255, 255, 255), width=8)
            return canvas
        if kind == "SYNTH_QUESTION_ORB_HINT":
            d.ellipse((14, 14, ICON_PX - 14, ICON_PX - 14), fill=(22, 38, 38, 255), outline=(226, 232, 240, 255), width=4)
            d.ellipse((24, 28, 36, 40), fill=(241, 245, 249, 230))
            d.text((42, 22), "?", font=_load_font(56), fill=(248, 250, 252, 255))
            return canvas
        if kind == "SYNTH_STEP_LE":
            base = self._load_single_enemy_source("ICON1339") or self._load_single_enemy_source("ICON432")
            if base is not None:
                canvas.alpha_composite(base.resize((ICON_PX - 18, ICON_PX - 18), Image.Resampling.LANCZOS), (9, 6))
            return self._overlay_corner_tag(canvas, "≤N步", (15, 118, 110), (94, 234, 212))
        if kind == "SYNTH_STEP_EQ":
            base = self._load_single_enemy_source("ICON432") or self._load_single_enemy_source("ICON1339")
            if base is not None:
                canvas.alpha_composite(base.resize((ICON_PX - 18, ICON_PX - 18), Image.Resampling.LANCZOS), (9, 6))
            return self._overlay_corner_tag(canvas, "=N步", (126, 34, 206), (216, 180, 254))
        if kind == "SYNTH_TERRAIN_HINT":
            q_specs = ("ENC:025", "ENC:031", "ENC:032", "ENC:036")
            coords = ((6, 6), (58, 6), (6, 58), (58, 58))
            for qsp, (qx, qy) in zip(q_specs, coords):
                sp = self._load_single_enemy_source(qsp)
                if sp is not None:
                    canvas.alpha_composite(sp.resize((48, 48), Image.Resampling.LANCZOS), (qx, qy))
                else:
                    d.rounded_rectangle((qx, qy, qx + 46, qy + 46), radius=6, fill=(51, 65, 85, 240))
            d.line((56, 6, 56, ICON_PX - 6), fill=(15, 23, 42, 220), width=2)
            d.line((6, 56, ICON_PX - 6, 56), fill=(15, 23, 42, 220), width=2)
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

    def _overlay_corner_tag(self, canvas: Image.Image, text: str, bg_rgb: tuple[int, int, int], border_rgb: tuple[int, int, int]) -> Image.Image:
        d = ImageDraw.Draw(canvas)
        font = _load_font(16)
        bb = d.textbbox((0, 0), text, font=font)
        tw, th = bb[2] - bb[0], bb[3] - bb[1]
        x2, y2 = ICON_PX - 5, ICON_PX - 5
        x1, y1 = max(4, x2 - tw - 12), max(4, y2 - th - 9)
        d.rounded_rectangle((x1, y1, x2, y2), radius=6, fill=(*bg_rgb, 238), outline=(*border_rgb, 255), width=2)
        d.text((x1 + 6, y1 + 2), text, font=font, fill=(255, 255, 255, 255))
        return canvas

    def _build_starting_buoy_icon(self, on_portrait: bool = False) -> Image.Image:
        canvas = _make_dark_slate_canvas(ICON_PX)
        d = ImageDraw.Draw(canvas)
        if on_portrait:
            # Stylized glowing team member portrait frame + hovering #87 diamond starting buoy
            d.rounded_rectangle((14, 24, ICON_PX - 14, ICON_PX - 10), radius=10, fill=(30, 41, 68, 255), outline=(250, 204, 21, 255), width=3)
            d.ellipse((36, 36, 76, 72), fill=(96, 165, 250, 190), outline=(191, 219, 254, 230), width=2)
            d.rounded_rectangle((26, 74, 86, 98), radius=8, fill=(59, 130, 246, 190))
        else:
            orb = self._get_studio_base_orb("WATER")
            if orb is not None:
                canvas = self._render_board_crop_on_canvas(orb)
                d = ImageDraw.Draw(canvas)
            else:
                d.ellipse((16, 18, ICON_PX - 16, ICON_PX - 14), fill=(14, 116, 144, 240), outline=(56, 189, 248, 255), width=3)

        sp = self._load_single_enemy_source("ICON811") or self._load_single_enemy_source("ENC:087")
        if sp is not None:
            buoy_sz = 58 if on_portrait else 56
            buoy = ImageEnhance.Sharpness(sp.resize((buoy_sz, buoy_sz), Image.Resampling.LANCZOS)).enhance(1.35)
            bx = (ICON_PX - buoy_sz) // 2
            by = 4 if on_portrait else 8
            canvas.alpha_composite(buoy, (bx, by))
        else:
            cx, cy = ICON_PX // 2, (28 if on_portrait else 36)
            d.polygon([(cx, cy - 20), (cx + 16, cy), (cx, cy + 20), (cx - 16, cy)], fill=(56, 189, 248, 235), outline=(254, 240, 138, 255), width=3)
            d.polygon([(cx, cy - 10), (cx + 8, cy), (cx, cy + 10), (cx - 8, cy)], fill=(254, 249, 195, 255))
        return canvas

    def _build_question_orb_icon(self, semi_transparent: bool = False) -> Image.Image:
        if semi_transparent:
            orb = self._get_studio_base_orb("WATER")
            canvas = self._render_board_crop_on_canvas(orb) if orb is not None else _make_dark_slate_canvas(ICON_PX)
            veil = Image.new("RGBA", (ICON_PX, ICON_PX), (0, 0, 0, 0))
            vd = ImageDraw.Draw(veil)
            vd.ellipse((14, 14, ICON_PX - 14, ICON_PX - 14), fill=(15, 23, 42, 145), outline=(148, 163, 184, 220), width=3)
            font = _load_font(48)
            bb = vd.textbbox((0, 0), "?", font=font)
            vd.text(((ICON_PX - (bb[2] - bb[0])) // 2, (ICON_PX - (bb[3] - bb[1])) // 2 - 8), "?", font=font, fill=(248, 250, 252, 245))
            canvas.alpha_composite(veil, (0, 0))
            return canvas
        canvas = _make_dark_slate_canvas(ICON_PX)
        d = ImageDraw.Draw(canvas)
        d.ellipse((12, 12, ICON_PX - 12, ICON_PX - 12), fill=(19, 34, 38, 255), outline=(94, 132, 138, 255), width=3)
        d.ellipse((22, 18, 52, 36), fill=(148, 185, 190, 75))
        font = _load_font(52)
        bb = d.textbbox((0, 0), "?", font=font)
        d.text(((ICON_PX - (bb[2] - bb[0])) // 2, (ICON_PX - (bb[3] - bb[1])) // 2 - 8), "?", font=font, fill=(241, 245, 249, 255))
        return canvas

    def _build_tos_terrain_or_v4_extra_icon(self, item_id: str) -> Image.Image | None:
        # 1) Direct Jigsaw Puzzle Submode Cards (replacing `<select id="selPuzzleSub">`)
        if item_id in ("PUZZLE", "PUZZLE_NORMAL", "PUZZLE_STRICT", "PUZZLE_DUAL_1", "PUZZLE_DUAL_2"):
            crop = self._crop_enc_cells(1, 1, 1, 3, 3, pad_frac=0.06)
            if crop is not None:
                arr = crop.copy()
                if item_id == "PUZZLE_DUAL_2":
                    # Distinct cool platinum-violet jigsaw frame tint for Dual Puzzle Region 2
                    arr = np.stack([arr[..., 2], (arr[..., 1] * 0.85).astype(np.uint8), np.clip(arr[..., 0].astype(np.int32) + 35, 0, 255).astype(np.uint8)], axis=-1)
                canvas = self._render_board_crop_on_canvas(arr)
            else:
                canvas = _make_dark_slate_canvas(ICON_PX)
                d = ImageDraw.Draw(canvas)
                d.rounded_rectangle((12, 12, ICON_PX - 12, ICON_PX - 12), radius=8, fill=(66, 48, 12, 240), outline=(250, 204, 21, 255), width=5)
            if item_id == "PUZZLE_STRICT":
                return self._overlay_corner_tag(canvas, "限", (153, 27, 27), (252, 165, 165))
            if item_id == "PUZZLE_DUAL_1":
                return self._overlay_corner_tag(canvas, "①", (3, 105, 161), (125, 211, 252))
            if item_id == "PUZZLE_DUAL_2":
                return self._overlay_corner_tag(canvas, "②", (126, 34, 206), (233, 213, 255))
            return canvas

        # 2) Direct Start/Stop Vortex Submode Cards (pixel-aligned `#30 起結有序` green GO & red STOP vortexes!)
        if item_id == "TRAFFIC_START_GO":
            c_go = self._crop_enc_cells(30, 0, 0, pad_frac=-0.09)
            if c_go is not None:
                return self._overlay_corner_tag(self._render_board_crop_on_canvas(c_go), "GO", (6, 95, 70), (110, 231, 183))
        if item_id == "TRAFFIC_END_STOP":
            c_stop = self._crop_enc_cells(30, 4, 5, pad_frac=-0.09)
            if c_stop is not None:
                canvas = self._render_board_crop_on_canvas(c_stop)
                veil = Image.new("RGBA", (ICON_PX, ICON_PX), (0, 0, 0, 0))
                vd = ImageDraw.Draw(veil)
                vd.ellipse((10, 10, ICON_PX - 10, ICON_PX - 10), outline=(244, 63, 94, 235), width=6)
                vd.arc((16, 16, ICON_PX - 16, ICON_PX - 16), start=15, end=155, fill=(253, 164, 175, 235), width=4)
                vd.arc((16, 16, ICON_PX - 16, ICON_PX - 16), start=195, end=335, fill=(253, 164, 175, 235), width=4)
                canvas.alpha_composite(veil, (0, 0))
                return self._overlay_corner_tag(canvas, "终", (159, 18, 57), (253, 164, 175))
        if item_id in ("TRAFFIC_BOTH", "TRAFFIC_LIGHT_MARKER"):
            orb = self._get_studio_base_orb("LIGHT")
            if orb is not None:
                canvas = self._render_board_crop_on_canvas(orb)
                veil = Image.new("RGBA", (ICON_PX, ICON_PX), (0, 0, 0, 0))
                vd = ImageDraw.Draw(veil)
                vd.ellipse((9, 9, ICON_PX - 9, ICON_PX - 9), outline=(52, 211, 153, 245), width=6)
                vd.ellipse((19, 19, ICON_PX - 19, ICON_PX - 19), outline=(244, 63, 94, 245), width=5)
                canvas.alpha_composite(veil, (0, 0))
                return self._overlay_corner_tag(canvas, "起+终", (88, 28, 135), (240, 171, 252))

        # 3) All Official Encyclopedia Board Terrains (borderless inner-trimmed `6x5` alignment!)
        if item_id == "MUD_SWAMP":
            p_80 = self.repo_root / "backups" / "tos_encyclopedia" / "enemy_skills" / "skill_080" / "slide_1.png"
            if p_80.is_file():
                im80 = Image.open(p_80).convert("RGB")
                # Exact borderless inner water-orb mud cell (row=4, col=2, y=797..924, zero red border!)
                crop = np.asarray(im80.crop((328, 797, 455, 924)), dtype=np.uint8)
                return self._render_board_crop_on_canvas(crop)
        enc_cell_specs: dict[str, tuple[int, int, int, int | None, int | None, float]] = {
            "BURNING_TILE": (25, 2, 0, None, None, -0.10),
            "STICKY_CORROSION": (26, 1, 0, None, None, -0.12),
            "MIASMA": (27, 1, 1, None, None, -0.22),
            "SCORCHING_TILE": (28, 2, 0, None, None, -0.10),
            "FLAME_TERRAIN": (29, 0, 2, None, None, -0.06),
            "END_FORBIDDEN_BLOODBATH": (31, 0, 1, None, None, -0.14),
            "BLACK_HOLE": (32, 4, 3, None, None, -0.10),
            "SHATTERED": (35, 2, 0, None, None, -0.10),
            "STORM": (36, 3, 5, None, None, -0.08),
            "LIGHT_PRISON": (41, 2, 0, None, None, -0.07),
            "BARRIER_TERRAIN": (44, 0, 0, 2, 2, 0.04),
            "TIME_REDUCE_TERRAIN": (53, 1, 4, None, None, -0.13),
            "CHAR_ORB_TERRAIN": (54, 0, 0, None, None, -0.07),
            "MUD_SWAMP": (80, 4, 2, None, None, -0.12),
        }
        if item_id in enc_cell_specs:
            sk, r0, c0, r1, c1, pad = enc_cell_specs[item_id]
            crop = self._crop_enc_cells(sk, r0, c0, r1, c1, pad_frac=pad)
            if crop is not None:
                canvas = self._render_board_crop_on_canvas(crop)
                if item_id == "FLAME_TERRAIN":
                    return self._overlay_corner_tag(canvas, "火终", (154, 52, 18), (253, 186, 116))
                return canvas

        if item_id == "BOARD_STARTING_BUOY":
            return self._build_starting_buoy_icon(on_portrait=False)

        if item_id == "HIGANBANA_TERRAIN":
            # Authentic `彼岸葬花地型` (Alaya / Sakra +2C positive terrain: bottom-right crimson spider-lily + indigo-violet flower cluster)
            for cand_rel in (
                "backups/corpus_lake/tos/user_media_staging/chat_attachment_20261207_112740_media_1795533937343_422a0523_9abab028/boards/scene_000_t0.0s_6x5_a.png",
                "ml/datasets/v3_annotator_workspace/verified_crops/tos/media_1795533937343_422a0523_9abab028/raw__tos__media_1795533937343_422a0523_9abab028__s000_board_a.png",
            ):
                p_hig = self.repo_root / cand_rel
                if p_hig.is_file():
                    im_b = Image.open(p_hig).convert("RGB")
                    bw, bh = im_b.size
                    cw, ch = bw / 6.0, bh / 5.0
                    cell = np.asarray(
                        im_b.crop((int(round(4.01 * cw)), int(round(1.01 * ch)), int(round(4.99 * cw)), int(round(1.99 * ch)))),
                        dtype=np.uint8,
                    )
                    return self._render_board_crop_on_canvas(cell)
            orb = self._get_studio_base_orb("WATER")
            canvas = self._render_board_crop_on_canvas(orb) if orb is not None else _make_dark_slate_canvas(ICON_PX)
            veil = Image.new("RGBA", (ICON_PX, ICON_PX), (0, 0, 0, 0))
            vd = ImageDraw.Draw(veil)
            vd.ellipse((46, 44, 106, 104), fill=(192, 38, 211, 78))
            for fx, fy in ((64, 88), (82, 92), (92, 76)):
                for ang in range(0, 360, 72):
                    rad = np.deg2rad(ang)
                    px, py = int(round(fx + 9 * np.cos(rad))), int(round(fy + 9 * np.sin(rad)))
                    vd.line((fx, fy, px, py), fill=(129, 140, 248, 245), width=4)
                vd.ellipse((fx - 3, fy - 3, fx + 3, fy + 3), fill=(30, 27, 75, 255))
            cx, cy = 72, 68
            for ang in range(0, 360, 30):
                rad = np.deg2rad(ang)
                px, py = int(round(cx + 15 * np.cos(rad))), int(round(cy + 15 * np.sin(rad)))
                vd.line((cx, cy, px, py), fill=(225, 29, 72, 245), width=3)
            vd.ellipse((cx - 7, cy - 7, cx + 7, cy + 7), fill=(159, 18, 57, 255))
            canvas.alpha_composite(veil, (0, 0))
            return canvas

        # 4) Rare / Legacy Reserved Slot Composites (`CORRODED`, `WITHERED_VINE`, `SLEEP`) — clean visual orbs, zero red circles!
        if item_id == "CORRODED":
            orb = self._get_studio_base_orb("DARK")
            canvas = self._render_board_crop_on_canvas(orb) if orb is not None else _make_dark_slate_canvas(ICON_PX)
            d = ImageDraw.Draw(canvas)
            for pts in ([(24, 26), (48, 52), (38, 84)], [(82, 28), (62, 56), (78, 86)], [(30, 62), (58, 56), (86, 64)]):
                d.line(pts, fill=(88, 12, 54, 240), width=5)
                d.line(pts, fill=(217, 70, 239, 220), width=2)
            return canvas
        if item_id == "WITHERED_VINE":
            orb = self._get_studio_base_orb("WOOD")
            canvas = self._render_board_crop_on_canvas(orb) if orb is not None else _make_dark_slate_canvas(ICON_PX)
            d = ImageDraw.Draw(canvas)
            d.arc((12, 28, 98, 76), start=10, end=190, fill=(120, 72, 32, 245), width=6)
            d.arc((14, 42, 100, 88), start=190, end=355, fill=(146, 94, 46, 245), width=6)
            return canvas
        if item_id == "SLEEP":
            orb = self._get_studio_base_orb("WATER")
            canvas = self._render_board_crop_on_canvas(orb) if orb is not None else _make_dark_slate_canvas(ICON_PX)
            veil = Image.new("RGBA", (ICON_PX, ICON_PX), (0, 0, 0, 0))
            vd = ImageDraw.Draw(veil)
            vd.ellipse((14, 14, ICON_PX - 14, ICON_PX - 14), fill=(30, 27, 75, 110), outline=(165, 180, 252, 210), width=2)
            vd.text((52, 14), "Zzz", font=_load_font(22), fill=(224, 231, 255, 255))
            canvas.alpha_composite(veil, (0, 0))
            return canvas
        return None

    def _draw_glossy_pad_sphere(
        self,
        canvas: Image.Image,
        base_rgb: tuple[int, int, int],
        symbol: str = "",
        is_heart_box: bool = False,
    ) -> Image.Image:
        d = ImageDraw.Draw(canvas)
        r, g, b = base_rgb
        dark = (max(0, int(r * 0.42)), max(0, int(g * 0.42)), max(0, int(b * 0.42)), 255)
        mid = (r, g, b, 255)
        light = (min(255, int(r * 0.55 + 115)), min(255, int(g * 0.55 + 115)), min(255, int(b * 0.55 + 115)), 255)
        if is_heart_box:
            d.rounded_rectangle((14, 14, ICON_PX - 14, ICON_PX - 14), radius=16, fill=dark, outline=light, width=3)
            d.rounded_rectangle((19, 19, ICON_PX - 19, ICON_PX - 19), radius=12, fill=(72, 26, 54, 255))
            cx, cy = ICON_PX // 2, ICON_PX // 2 + 4
            d.ellipse((cx - 24, cy - 22, cx + 2, cy + 4), fill=mid)
            d.ellipse((cx - 2, cy - 22, cx + 24, cy + 4), fill=mid)
            d.polygon([(cx - 24, cy - 5), (cx + 24, cy - 5), (cx, cy + 24)], fill=mid)
            d.ellipse((cx - 17, cy - 16, cx - 7, cy - 8), fill=(255, 228, 242, 210))
            return canvas

        d.ellipse((12, 12, ICON_PX - 12, ICON_PX - 12), fill=dark, outline=light, width=3)
        d.ellipse((17, 16, ICON_PX - 17, ICON_PX - 18), fill=mid)
        d.ellipse((26, 20, 56, 40), fill=(255, 255, 255, 145))
        cx, cy = ICON_PX // 2, ICON_PX // 2 + 3
        emblem_col = (255, 255, 255, 195)
        if symbol == "WATER":
            d.polygon([(cx, cy - 18), (cx + 13, cy + 3), (cx, cy + 16), (cx - 13, cy + 3)], fill=emblem_col)
            d.ellipse((cx - 13, cy - 4, cx + 13, cy + 18), fill=emblem_col)
        elif symbol == "FIRE":
            d.polygon([(cx, cy - 20), (cx + 14, cy + 4), (cx + 7, cy + 17), (cx - 7, cy + 17), (cx - 14, cy + 4)], fill=emblem_col)
            d.polygon([(cx, cy - 5), (cx + 6, cy + 9), (cx - 6, cy + 9)], fill=mid)
        elif symbol == "WOOD":
            d.ellipse((cx - 13, cy - 16, cx + 13, cy + 14), fill=emblem_col)
            d.line((cx, cy - 12, cx, cy + 19), fill=dark, width=3)
        elif symbol == "LIGHT":
            d.polygon([(cx, cy - 20), (cx + 6, cy - 6), (cx + 20, cy), (cx + 6, cy + 6), (cx, cy + 20), (cx - 6, cy + 6), (cx - 20, cy), (cx - 6, cy - 6)], fill=emblem_col)
        elif symbol == "DARK":
            d.ellipse((cx - 16, cy - 16, cx + 16, cy + 16), fill=emblem_col)
            d.ellipse((cx - 7, cy - 18, cx + 21, cy + 10), fill=mid)
        return canvas

    def _build_pad_element_icon(self, item_id: str) -> Image.Image:
        canvas = _make_dark_slate_canvas(ICON_PX)
        d = ImageDraw.Draw(canvas)
        pad_colors: dict[str, tuple[tuple[int, int, int], str]] = {
            "WATER": ((36, 168, 242), "WATER"),
            "FIRE": ((239, 62, 54), "FIRE"),
            "WOOD": ((38, 194, 92), "WOOD"),
            "LIGHT": ((246, 198, 28), "LIGHT"),
            "DARK": ((148, 68, 224), "DARK"),
        }
        if item_id in pad_colors:
            rgb, sym = pad_colors[item_id]
            return self._draw_glossy_pad_sphere(canvas, rgb, symbol=sym)
        if item_id == "HEART":
            return self._draw_glossy_pad_sphere(canvas, (244, 104, 172), is_heart_box=True)
        if item_id == "JAMMER":
            cx, cy = ICON_PX // 2, ICON_PX // 2
            pts = []
            for i in range(16):
                ang = np.deg2rad(i * 22.5)
                rad = 44 if i % 2 == 0 else 31
                pts.append((int(round(cx + rad * np.cos(ang))), int(round(cy + rad * np.sin(ang)))))
            d.polygon(pts, fill=(58, 74, 98, 255), outline=(148, 163, 184, 255), width=3)
            d.ellipse((cx - 18, cy - 16, cx - 4, cy - 6), fill=(203, 213, 225, 160))
            return canvas
        if item_id in ("POISON", "MORTAL_POISON"):
            is_mortal = item_id == "MORTAL_POISON"
            base = (107, 21, 132) if is_mortal else (138, 48, 196)
            canvas = self._draw_glossy_pad_sphere(canvas, base)
            d = ImageDraw.Draw(canvas)
            bub_col = (250, 204, 21, 245) if not is_mortal else (251, 113, 133, 250)
            for bx, by, br in ((40, 46, 9), (66, 42, 8), (54, 66, 11)):
                d.ellipse((bx - br, by - br, bx + br, by + br), fill=bub_col, outline=(30, 10, 45, 255), width=2)
            if is_mortal:
                d.ellipse((10, 10, ICON_PX - 10, ICON_PX - 10), outline=(244, 63, 94, 255), width=4)
            return canvas
        if item_id == "BOMB":
            cx, cy = ICON_PX // 2, ICON_PX // 2 + 2
            for ang_deg in range(0, 360, 45):
                rad = np.deg2rad(ang_deg)
                x2, y2 = int(round(cx + 46 * np.cos(rad))), int(round(cy + 46 * np.sin(rad)))
                d.line((cx, cy, x2, y2), fill=(148, 163, 184, 255), width=6)
            d.ellipse((20, 22, ICON_PX - 20, ICON_PX - 18), fill=(38, 44, 56, 255), outline=(251, 146, 60, 255), width=3)
            d.ellipse((42, 44, 70, 72), fill=(249, 115, 22, 255), outline=(254, 240, 138, 255), width=2)
            return canvas
        if item_id == "HIDDEN":
            d.ellipse((12, 12, ICON_PX - 12, ICON_PX - 12), fill=(12, 14, 20, 255), outline=(71, 85, 105, 255), width=3)
            d.ellipse((24, 24, ICON_PX - 24, ICON_PX - 24), outline=(51, 65, 85, 200), width=2)
            return canvas
        return self._build_fallback_vector_icon("PAD_ELEMENT", item_id)

    def _build_pad_flag_icon(self, item_id: str) -> Image.Image:
        canvas = _make_dark_slate_canvas(ICON_PX)
        if item_id == "ENHANCED":
            canvas = self._draw_glossy_pad_sphere(canvas, (36, 168, 242))
            d = ImageDraw.Draw(canvas)
            d.ellipse((58, 58, 102, 102), fill=(120, 53, 15, 245), outline=(254, 240, 138, 255), width=3)
            d.line((80, 66, 80, 94), fill=(254, 240, 138, 255), width=6)
            d.line((66, 80, 94, 80), fill=(254, 240, 138, 255), width=6)
            return canvas
        if item_id == "MINUS":
            canvas = self._draw_glossy_pad_sphere(canvas, (82, 108, 156))
            d = ImageDraw.Draw(canvas)
            d.ellipse((58, 58, 102, 102), fill=(30, 27, 75, 245), outline=(165, 180, 252, 255), width=3)
            d.line((67, 80, 93, 80), fill=(199, 210, 254, 255), width=6)
            return canvas
        if item_id == "LOCKED":
            canvas = self._draw_glossy_pad_sphere(canvas, (239, 62, 54))
            d = ImageDraw.Draw(canvas)
            d.arc((38, 20, 74, 58), start=180, end=360, fill=(226, 232, 240, 255), width=6)
            d.rounded_rectangle((32, 44, 80, 86), radius=7, fill=(148, 163, 184, 248), outline=(248, 250, 252, 255), width=3)
            d.ellipse((51, 57, 61, 67), fill=(15, 23, 42, 255))
            d.line((56, 65, 56, 77), fill=(15, 23, 42, 255), width=4)
            return canvas
        if item_id == "BLIND":
            canvas = self._draw_glossy_pad_sphere(canvas, (38, 194, 92))
            veil = Image.new("RGBA", (ICON_PX, ICON_PX), (0, 0, 0, 0))
            vd = ImageDraw.Draw(veil)
            vd.ellipse((12, 12, ICON_PX - 12, ICON_PX - 12), fill=(10, 12, 18, 185), outline=(100, 116, 139, 245), width=3)
            canvas.alpha_composite(veil, (0, 0))
            return canvas
        if item_id == "SUPER_BLIND":
            d = ImageDraw.Draw(canvas)
            d.ellipse((12, 12, ICON_PX - 12, ICON_PX - 12), fill=(10, 12, 18, 255), outline=(168, 85, 247, 255), width=3)
            # Iconic P&D dark sunglasses + '?'
            d.rounded_rectangle((22, 38, 52, 58), radius=5, fill=(30, 41, 59, 255), outline=(226, 232, 240, 255), width=2)
            d.rounded_rectangle((60, 38, 90, 58), radius=5, fill=(30, 41, 59, 255), outline=(226, 232, 240, 255), width=2)
            d.line((52, 46, 60, 46), fill=(226, 232, 240, 255), width=3)
            d.text((48, 62), "?", font=_load_font(26), fill=(244, 114, 182, 255))
            return canvas
        if item_id == "THORN":
            canvas = self._draw_glossy_pad_sphere(canvas, (36, 168, 242))
            d = ImageDraw.Draw(canvas)
            cx, cy = ICON_PX // 2, ICON_PX // 2
            for ang_deg in range(0, 360, 30):
                rad = np.deg2rad(ang_deg)
                x1, y1 = int(round(cx + 36 * np.cos(rad))), int(round(cy + 36 * np.sin(rad)))
                x2, y2 = int(round(cx + 49 * np.cos(rad))), int(round(cy + 49 * np.sin(rad)))
                d.line((x1, y1, x2, y2), fill=(241, 245, 249, 255), width=4)
            return canvas
        if item_id == "CLOUD":
            canvas = self._draw_glossy_pad_sphere(canvas, (246, 198, 28))
            d = ImageDraw.Draw(canvas)
            for cx, cy, cr in ((36, 62, 20), (56, 50, 24), (78, 62, 19), (56, 68, 20)):
                d.ellipse((cx - cr, cy - cr, cx + cr, cy + cr), fill=(241, 245, 249, 250), outline=(148, 163, 184, 255), width=2)
            return canvas
        if item_id == "TAPE":
            canvas = self._draw_glossy_pad_sphere(canvas, (148, 68, 224))
            d = ImageDraw.Draw(canvas)
            d.rectangle((6, 36, ICON_PX - 6, 76), fill=(217, 179, 108, 248), outline=(120, 83, 35, 255), width=3)
            d.line((14, 48, ICON_PX - 14, 48), fill=(146, 64, 14, 210), width=2)
            d.line((14, 64, ICON_PX - 14, 64), fill=(146, 64, 14, 210), width=2)
            return canvas
        if item_id == "ROULETTE":
            canvas = self._draw_glossy_pad_sphere(canvas, (239, 62, 54))
            d = ImageDraw.Draw(canvas)
            seg_cols = [(56, 189, 248), (244, 63, 94), (34, 197, 94), (250, 204, 21), (168, 85, 247), (244, 114, 182)]
            for i, sc in enumerate(seg_cols):
                d.arc((8, 8, ICON_PX - 8, ICON_PX - 8), start=i * 60, end=(i + 1) * 60 - 6, fill=(*sc, 255), width=7)
            return canvas
        if item_id == "NAIL":
            canvas = self._draw_glossy_pad_sphere(canvas, (36, 168, 242))
            d = ImageDraw.Draw(canvas)
            d.polygon([(66, 20), (92, 20), (83, 30), (83, 82), (79, 94), (75, 82), (75, 30)], fill=(226, 232, 240, 255), outline=(56, 189, 248, 255), width=2)
            return canvas
        if item_id == "COMBO_DROP":
            canvas = self._draw_glossy_pad_sphere(canvas, (246, 198, 28))
            d = ImageDraw.Draw(canvas)
            d.rounded_rectangle((46, 52, 98, 96), radius=14, fill=(22, 101, 52, 245), outline=(134, 239, 172, 255), width=3)
            for bx, by in ((60, 74), (73, 72), (85, 75)):
                d.ellipse((bx - 6, by - 6, bx + 6, by + 6), fill=(163, 230, 53, 255))
            return canvas
        if item_id == "UNMATCHABLE":
            canvas = self._draw_glossy_pad_sphere(canvas, (148, 68, 224))
            d = ImageDraw.Draw(canvas)
            d.line((20, 20, ICON_PX - 20, ICON_PX - 20), fill=(255, 255, 255, 255), width=13)
            d.line((ICON_PX - 20, 20, 20, ICON_PX - 20), fill=(255, 255, 255, 255), width=13)
            d.line((22, 22, ICON_PX - 22, ICON_PX - 22), fill=(239, 68, 68, 255), width=9)
            d.line((ICON_PX - 22, 22, 22, ICON_PX - 22), fill=(239, 68, 68, 255), width=9)
            return canvas
        return self._build_fallback_vector_icon("PAD_FLAG", item_id)

    def _get_mini_orb_rgba(self, elem_name: str, px: int) -> Image.Image:
        """Returns a crisp `px x px` ToS studio orb RGBA sprite (with deterministic fallback when `backups/` is absent)."""
        orb = self._get_studio_base_orb(elem_name)
        if orb is not None:
            sq = _to_square_rgb(orb)
            im = Image.fromarray(sq, mode="RGB").resize((px, px), Image.Resampling.LANCZOS).convert("RGBA")
            return ImageEnhance.Sharpness(im).enhance(1.15)
        col_map = {
            "WATER": (36, 168, 242),
            "FIRE": (239, 62, 54),
            "WOOD": (38, 194, 92),
            "LIGHT": (246, 198, 28),
            "DARK": (152, 68, 226),
            "HEART": (244, 104, 172),
        }
        r, g, b = col_map.get(elem_name, (148, 163, 184))
        im = Image.new("RGBA", (px, px), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        m = max(1, px // 12)
        d.ellipse((m, m, px - m, px - m), fill=(r, g, b, 255), outline=(min(255, r + 60), min(255, g + 60), min(255, b + 60), 255), width=max(1, px // 14))
        d.ellipse((px // 4, px // 6, px // 2, px // 3), fill=(255, 255, 255, 130))
        return im

    def _draw_studio_grid_3x3(
        self,
        grid: list[list[str]],
        highlight: set[tuple[int, int]] | None = None,
        dim_others: bool = True,
        hl_color: tuple[int, int, int] = (250, 204, 21),
        forbid: set[tuple[int, int]] | None = None,
    ) -> Image.Image:
        canvas = _make_dark_slate_canvas(ICON_PX)
        d = ImageDraw.Draw(canvas)
        pad = 6
        cell = 33  # 3*33 = 99 -> centered in 112
        ox = (ICON_PX - cell * 3) // 2
        oy = (ICON_PX - cell * 3) // 2
        d.rounded_rectangle((ox - 3, oy - 3, ox + cell * 3 + 3, oy + cell * 3 + 3), radius=7, fill=(36, 26, 20, 255), outline=(92, 74, 56, 255), width=2)
        for r in range(3):
            for c in range(3):
                el = grid[r][c]
                x0, y0 = ox + c * cell, oy + r * cell
                orb = self._get_mini_orb_rgba(el, cell - 2)
                is_hl = bool(highlight and (r, c) in highlight)
                is_fb = bool(forbid and (r, c) in forbid)
                if dim_others and highlight and not is_hl and not is_fb:
                    orb = ImageEnhance.Brightness(orb).enhance(0.42)
                canvas.alpha_composite(orb, (x0 + 1, y0 + 1))
                if is_hl:
                    d.rectangle((x0 + 1, y0 + 1, x0 + cell - 2, y0 + cell - 2), outline=(*hl_color, 255), width=2)
                if is_fb:
                    d.ellipse((x0 + 4, y0 + 4, x0 + cell - 5, y0 + cell - 5), outline=(244, 63, 94, 250), width=3)
                    d.line((x0 + 6, y0 + cell - 7, x0 + cell - 7, y0 + 6), fill=(244, 63, 94, 250), width=3)
        return canvas

    def _build_enc_board_preview(self, preset: str) -> Image.Image | None:
        """Renders borderless official encyclopedia or real gameplay crops for Stage ② right-hand previews."""
        enc_dir = self.repo_root / "backups" / "tos_encyclopedia" / "enemy_skills"

        def _crop_slide(sk: int, sl: int, box: tuple[int, int, int, int]) -> Image.Image | None:
            p = enc_dir / f"skill_{sk:03d}" / f"slide_{sl}.png"
            if not p.is_file():
                return None
            im = Image.open(p).convert("RGB")
            w, h = im.size
            x1, y1, x2, y2 = max(0, box[0]), max(0, box[1]), min(w, box[2]), min(h, box[3])
            if x2 <= x1 + 10 or y2 <= y1 + 10:
                return None
            return self._render_board_crop_on_canvas(np.asarray(im.crop((x1, y1, x2, y2)), dtype=np.uint8))

        if preset == "REAL087_TEAM_BUOY":
            for cand_rel in (
                "ml/datasets/v3_annotator_workspace/verified_crops/tos/AutoDora_20261206_213957_2d9096be/raw__tos__AutoDora_20261206_213957_2d9096be__s004_team_a.png",
                "backups/corpus_lake/tos/user_media_staging/phone_pull_20261207_113514_AutoDora_20261206_213957_2d9096be/team_bars/scene_004_t15.5s_team_a.png",
            ):
                p_tb = self.repo_root / cand_rel
                if p_tb.is_file():
                    im = Image.open(p_tb).convert("RGB")
                    w, h = im.size
                    x0, x1 = int(round(4 * w / 6.0)), int(round(5 * w / 6.0))
                    return self._render_board_crop_on_canvas(np.asarray(im.crop((x0, 0, x1, h)), dtype=np.uint8))
            return self._build_starting_buoy_icon(on_portrait=True)

        if preset == "REAL_FOG_TERRAIN":
            for cand_rel in (
                "ml/datasets/v3_annotator_workspace/verified_crops/tos/media_1795580220715_80ab8e68_6c91fb3e/raw__tos__media_1795580220715_80ab8e68_6c91fb3e__s000_board_a.png",
            ):
                p_fg = self.repo_root / cand_rel
                if p_fg.is_file():
                    im = Image.open(p_fg).convert("RGB")
                    bw, bh = im.size
                    cw, ch = bw / 6.0, bh / 5.0
                    c_arr = np.asarray(
                        im.crop((int(round(2.02 * cw)), int(round(2.02 * ch)), int(round(2.98 * cw)), int(round(2.98 * ch)))),
                        dtype=np.uint8,
                    )
                    return self._render_board_crop_on_canvas(c_arr)
            c = self._draw_studio_grid_3x3([["WATER", "FIRE", "WOOD"], ["LIGHT", "DARK", "HEART"], ["WOOD", "WATER", "FIRE"]], set(), dim_others=False)
            veil = Image.new("RGBA", (ICON_PX, ICON_PX), (226, 232, 240, 165))
            c.alpha_composite(veil, (0, 0))
            return self._overlay_corner_tag(c, "雾化遮珠", (71, 85, 105), (226, 232, 240))

        if preset == "STATUS15_GAZE_ORB":
            p_st15 = self.repo_root / "backups" / "tos_encyclopedia" / "runestone_statuses_clean" / "status_15" / "orb_0.png"
            if p_st15.is_file():
                im = Image.open(p_st15).convert("RGB")
                w, h = im.size
                return self._render_board_crop_on_canvas(
                    np.asarray(im.crop((int(w * 0.05), int(h * 0.05), int(w * 0.95), int(h * 0.95))), dtype=np.uint8)
                )
            return self._build_icon_image("MARK", "GAZE")

        if preset == "ENC030_TRAFFIC_LIGHT":
            c_go = self._crop_enc_cells(30, 0, 0, pad_frac=-0.09)
            c_st = self._crop_enc_cells(30, 4, 5, pad_frac=-0.09)
            if c_go is not None and c_st is not None:
                canvas = _make_dark_slate_canvas(ICON_PX)
                go_im = Image.fromarray(_to_square_rgb(c_go), mode="RGB").resize((50, 50), Image.Resampling.LANCZOS).convert("RGBA")
                st_im = Image.fromarray(_to_square_rgb(c_st), mode="RGB").resize((50, 50), Image.Resampling.LANCZOS).convert("RGBA")
                canvas.alpha_composite(go_im, (4, 31))
                canvas.alpha_composite(st_im, (58, 31))
                d = ImageDraw.Draw(canvas)
                d.rectangle((4, 31, 53, 80), outline=(52, 211, 153, 245), width=2)
                d.rectangle((58, 31, 107, 80), outline=(244, 63, 94, 245), width=2)
                return self._overlay_corner_tag(canvas, "绿起→红终", (15, 118, 110), (94, 234, 212))
            return self._build_icon_image("OVERLAY", "TRAFFIC_LIGHT_MARKER")

        slide_map: dict[str, tuple[int, int, tuple[int, int, int, int], tuple[str, tuple[int, int, int], tuple[int, int, int]] | None]] = {
            "ENC001_PUZZLE": (1, 2, (32, 446, 610, 1018), None),
            "ENC003_ENCHANTED": (3, 1, (160, 290, 612, 742), ("需强化+", (21, 128, 61), (134, 239, 172))),
            "ENC008_EXACT_COMBO": (8, 1, (36, 208, 886, 926), ("恰好=NC", (161, 98, 7), (253, 224, 71))),
            "ENC009_EQUAL_COMBO": (9, 1, (36, 198, 478, 640), ("首消同组", (107, 33, 168), (216, 180, 254))),
            "ENC010_ANTI_FW_OK": (10, 1, (166, 226, 886, 946), ("天降可✔", (21, 128, 61), (134, 239, 172))),
            "ENC010_ANTI_FW_BAD": (10, 2, (166, 280, 886, 1000), ("首消反击✕", (153, 27, 27), (252, 165, 165))),
            "ENC013_DIGITAL_NUM": (13, 1, (36, 552, 886, 1266), ("首消=N粒", (161, 98, 7), (253, 224, 71))),
            "ENC014_CROSS": (14, 1, (172, 412, 612, 852), None),
            "ENC015_T_SHAPE": (15, 1, (316, 422, 756, 862), None),
            "ENC016_L_SHAPE": (16, 1, (172, 422, 612, 862), None),
            "ENC018_ELEM_COMBO": (18, 2, (36, 370, 886, 1088), ("不含心C", (161, 98, 7), (253, 224, 71))),
            "ENC021_ORBIT_SEAL": (21, 1, (466, 346, 864, 744), ("法印=NC", (107, 33, 168), (216, 180, 254))),
            "ENC046_COMBO_NULLIFY": (46, 2, (36, 456, 496, 916), ("首消0攻✕", (107, 33, 168), (216, 180, 254))),
            "ENC052_STEP_HURT": (52, 1, (166, 520, 740, 1094), ("每步扣血", (153, 27, 27), (252, 165, 165))),
            "ENC054_CHAR_STOP": (54, 2, (34, 228, 174, 368), ("角色停入", (161, 98, 7), (253, 224, 71))),
            "ENC057_SAME_KIND": (57, 2, (36, 650, 886, 1246), ("首批同种", (3, 105, 161), (125, 211, 252))),
            "ENC058_DISTINCT_KIND": (58, 1, (36, 650, 486, 1100), ("首批不同", (21, 128, 61), (134, 239, 172))),
            "ENC060_STEP_RANGE": (60, 2, (296, 186, 624, 514), ("恰好N步", (107, 33, 168), (216, 180, 254))),
            "ENC061_STEP_LIMIT": (61, 1, (272, 316, 648, 692), ("≤N步内", (15, 118, 110), (94, 234, 212))),
            "ENC066_NO_CASCADE": (66, 1, (36, 228, 886, 944), ("禁天降", (153, 27, 27), (252, 165, 165))),
            "ENC067_ELEM_BURST": (67, 1, (36, 680, 886, 1264), ("累积N粒", (107, 33, 168), (216, 180, 254))),
            "ENC078_CHAR_PASS": (78, 1, (110, 222, 810, 922), ("仅角通行", (3, 105, 161), (125, 211, 252))),
            "ENC079_TEMP_CRIT": (79, 1, (36, 380, 496, 940), ("火升水降", (154, 52, 18), (253, 186, 116))),
            "ENC088_WAVE2": (88, 1, (36, 580, 886, 1264), ("次批天降", (3, 105, 161), (125, 211, 252))),
        }
        if preset in slide_map:
            sk, sl, box, tag = slide_map[preset]
            canvas = _crop_slide(sk, sl, box)
            if canvas is not None:
                if tag is not None:
                    canvas = self._overlay_corner_tag(canvas, tag[0], tag[1], tag[2])
                return canvas
        return None

    def _build_icon_board_preview(self, item_id: str) -> Image.Image:
        """Builds a crisp 112x112 right-hand on-board/terrain/mechanic visual preview for any board-relevant enemy icon."""
        spec = ENEMY_ICON_BOARD_PREVIEW_SPEC.get(item_id)
        if not spec:
            return self._build_fallback_vector_icon("ICON_BOARD", item_id)
        kind = spec[0]
        if kind == "REF":
            return self._build_icon_image(spec[1], spec[2])
        if kind == "ENC_BOARD":
            enc_img = self._build_enc_board_preview(spec[1])
            if enc_img is not None:
                return enc_img
            # Deterministic CI fallback when `backups/` is absent
            fallback_mini = {
                "ENC001_PUZZLE": "PUZZLE_STRICT",
                "ENC014_CROSS": "SHAPE_CROSS",
                "ENC015_T_SHAPE": "SHAPE_T",
                "ENC016_L_SHAPE": "SHAPE_L",
                "ENC008_EXACT_COMBO": "COMBO_EXACT",
                "ENC021_ORBIT_SEAL": "COMBO_SEAL",
                "ENC018_ELEM_COMBO": "COMBO_ELEM_ONLY",
                "ENC009_EQUAL_COMBO": "COMBO_EQUAL",
                "ENC057_SAME_KIND": "WAVE1_SAME",
                "ENC058_DISTINCT_KIND": "WAVE1_DISTINCT",
                "ENC088_WAVE2": "WAVE2_CASCADE",
                "ENC066_NO_CASCADE": "NO_CASCADE",
                "ENC013_DIGITAL_NUM": "DIGITAL_NUM",
                "ENC067_ELEM_BURST": "ELEM_BURST",
                "ENC079_TEMP_CRIT": "TEMP_CRIT",
                "ENC003_ENCHANTED": "ELEM_1",
                "ENC010_ANTI_FW_OK": "ANTI_FIRST_PURE",
                "ENC010_ANTI_FW_BAD": "ANTI_FIRST_COUNTER",
                "ENC046_COMBO_NULLIFY": "COMBO_NULLIFY",
                "ENC061_STEP_LIMIT": "STEP_LE",
                "ENC060_STEP_RANGE": "STEP_EQ",
                "ENC052_STEP_HURT": "STEP_HURT",
                "ENC054_CHAR_STOP": "ELEM_START_ORB",
                "ENC078_CHAR_PASS": "ELEM_START_ORB",
            }
            preset = fallback_mini.get(spec[1], "COMBO_MIN")
        else:
            preset = spec[1]
        base_g = [
            ["WATER", "FIRE", "WOOD"],
            ["LIGHT", "DARK", "HEART"],
            ["WOOD", "WATER", "FIRE"],
        ]

        # 1) Puzzle variants & Spatial Shapes
        if preset == "PUZZLE_STRICT":
            canvas = self._build_icon_image("OVERLAY", "PUZZLE")
            d = ImageDraw.Draw(canvas)
            d.rounded_rectangle((6, 6, ICON_PX - 6, ICON_PX - 6), radius=10, outline=(244, 63, 94, 240), width=3)
            return self._overlay_corner_tag(canvas, "禁外连", (153, 27, 27), (252, 165, 165))
        if preset == "PUZZLE_RACE":
            canvas = self._build_icon_image("OVERLAY", "PUZZLE")
            med = self._load_single_enemy_source("ICON413")
            if med is not None:
                canvas.alpha_composite(med.resize((36, 36), Image.Resampling.LANCZOS), (ICON_PX - 41, 6))
            return self._overlay_corner_tag(canvas, "族拼", (126, 34, 206), (216, 180, 254))
        if preset == "SHAPE_CROSS":
            g = [["FIRE", "WATER", "WOOD"], ["WATER", "WATER", "WATER"], ["DARK", "WATER", "LIGHT"]]
            c = self._draw_studio_grid_3x3(g, {(0, 1), (1, 0), (1, 1), (1, 2), (2, 1)})
            return self._overlay_corner_tag(c, "十字5珠", (15, 118, 110), (94, 234, 212))
        if preset == "SHAPE_FORBID_CROSS":
            g = [["FIRE", "WATER", "WOOD"], ["WATER", "WATER", "WATER"], ["DARK", "WATER", "LIGHT"]]
            c = self._draw_studio_grid_3x3(g, {(0, 1), (1, 0), (1, 1), (1, 2), (2, 1)}, hl_color=(244, 63, 94))
            d = ImageDraw.Draw(c)
            d.ellipse((14, 14, ICON_PX - 14, ICON_PX - 14), outline=(244, 63, 94, 245), width=5)
            d.line((24, ICON_PX - 24, ICON_PX - 24, 24), fill=(244, 63, 94, 245), width=6)
            return self._overlay_corner_tag(c, "禁十字", (153, 27, 27), (252, 165, 165))
        if preset == "SHAPE_T":
            g = [["WOOD", "WOOD", "WOOD"], ["FIRE", "WOOD", "WATER"], ["LIGHT", "WOOD", "DARK"]]
            c = self._draw_studio_grid_3x3(g, {(0, 0), (0, 1), (0, 2), (1, 1), (2, 1)})
            return self._overlay_corner_tag(c, "T字5珠", (21, 128, 61), (134, 239, 172))
        if preset == "SHAPE_L":
            g = [["LIGHT", "WATER", "FIRE"], ["LIGHT", "WOOD", "DARK"], ["LIGHT", "LIGHT", "LIGHT"]]
            c = self._draw_studio_grid_3x3(g, {(0, 0), (1, 0), (2, 0), (2, 1), (2, 2)})
            return self._overlay_corner_tag(c, "L字5珠", (161, 98, 7), (253, 224, 71))
        if preset == "SHAPE_2X2":
            g = [["FIRE", "FIRE", "WOOD"], ["FIRE", "FIRE", "WATER"], ["LIGHT", "DARK", "HEART"]]
            c = self._draw_studio_grid_3x3(g, {(0, 0), (0, 1), (1, 0), (1, 1)})
            return self._overlay_corner_tag(c, "田字2×2", (185, 28, 28), (252, 165, 165))
        if preset == "SHAPE_3X3":
            g = [["DARK", "DARK", "DARK"], ["DARK", "DARK", "DARK"], ["DARK", "DARK", "DARK"]]
            c = self._draw_studio_grid_3x3(g, {(r, col) for r in range(3) for col in range(3)}, dim_others=False)
            return self._overlay_corner_tag(c, "正方9珠", (107, 33, 168), (216, 180, 254))
        if preset == "SHAPE_COL":
            g = [["FIRE", "WATER", "WOOD"], ["LIGHT", "WATER", "DARK"], ["HEART", "WATER", "FIRE"]]
            c = self._draw_studio_grid_3x3(g, {(0, 1), (1, 1), (2, 1)}, hl_color=(56, 189, 248))
            return self._overlay_corner_tag(c, "整列消", (3, 105, 161), (125, 211, 252))

        # 2) Combo & Wave rules
        if preset in ("COMBO_MIN", "COMBO_MIN_FIRST", "COMBO_EXACT", "COMBO_EXACT_STAR", "COMBO_MAX", "COMBO_SEAL", "COMBO_ODDEVEN", "COMBO_ELEM_ONLY", "COMBO_EQUAL", "WAVE1_SAME", "WAVE1_DISTINCT", "WAVE1_KIND_N", "WAVE2_CASCADE", "NO_CASCADE", "COLD_QI"):
            g_rows = [
                ["WATER", "WATER", "WATER"],
                ["FIRE", "FIRE", "FIRE"],
                ["WOOD", "WOOD", "WOOD"],
            ]
            if preset == "COMBO_EQUAL":
                g_rows = [["LIGHT", "LIGHT", "LIGHT"], ["DARK", "DARK", "DARK"], ["WATER", "FIRE", "WOOD"]]
                c = self._draw_studio_grid_3x3(g_rows, {(0, 0), (0, 1), (0, 2), (1, 0), (1, 1), (1, 2)})
                return self._overlay_corner_tag(c, "组数相等", (107, 33, 168), (216, 180, 254))
            if preset == "WAVE1_SAME":
                g_rows = [["WATER", "WATER", "WATER"], ["FIRE", "WOOD", "LIGHT"], ["WATER", "WATER", "WATER"]]
                c = self._draw_studio_grid_3x3(g_rows, {(0, 0), (0, 1), (0, 2), (2, 0), (2, 1), (2, 2)}, hl_color=(56, 189, 248))
                return self._overlay_corner_tag(c, "首批同种", (3, 105, 161), (125, 211, 252))
            if preset == "WAVE1_DISTINCT":
                c = self._draw_studio_grid_3x3(g_rows, {(0, 0), (0, 1), (0, 2), (1, 0), (1, 1), (1, 2), (2, 0), (2, 1), (2, 2)}, dim_others=False)
                return self._overlay_corner_tag(c, "首批各1组", (21, 128, 61), (134, 239, 172))
            if preset == "WAVE1_KIND_N":
                c = self._draw_studio_grid_3x3(g_rows, {(0, 0), (0, 1), (0, 2), (1, 0), (1, 1), (1, 2)})
                return self._overlay_corner_tag(c, "首消N种", (15, 118, 110), (94, 234, 212))
            if preset == "COMBO_ELEM_ONLY":
                g_rows = [["WATER", "WATER", "WATER"], ["FIRE", "FIRE", "FIRE"], ["HEART", "HEART", "HEART"]]
                c = self._draw_studio_grid_3x3(g_rows, {(0, 0), (0, 1), (0, 2), (1, 0), (1, 1), (1, 2)}, forbid={(2, 0), (2, 1), (2, 2)})
                return self._overlay_corner_tag(c, "不含心C", (161, 98, 7), (253, 224, 71))
            if preset == "WAVE2_CASCADE":
                c = self._draw_studio_grid_3x3(g_rows, {(1, 0), (1, 1), (1, 2)}, hl_color=(56, 189, 248))
                d = ImageDraw.Draw(c)
                d.line((56, 14, 56, 54), fill=(125, 211, 252, 255), width=4)
                d.polygon([(48, 48), (64, 48), (56, 60)], fill=(125, 211, 252, 255))
                return self._overlay_corner_tag(c, "天降次批", (3, 105, 161), (125, 211, 252))
            if preset in ("NO_CASCADE", "COLD_QI"):
                c = self._draw_studio_grid_3x3(g_rows, {(0, 0), (0, 1), (0, 2)}, hl_color=(147, 197, 253))
                d = ImageDraw.Draw(c)
                d.line((28, 56, 84, 92), fill=(244, 63, 94, 240), width=5)
                d.line((84, 56, 28, 92), fill=(244, 63, 94, 240), width=5)
                return self._overlay_corner_tag(c, "禁天降" if preset == "NO_CASCADE" else "寒气禁降", (153, 27, 27), (252, 165, 165))
            c = self._draw_studio_grid_3x3(g_rows, {(0, 0), (0, 1), (0, 2), (1, 0), (1, 1), (1, 2), (2, 0), (2, 1), (2, 2)}, dim_others=False)
            tag_map = {
                "COMBO_MIN": ("总≥N连击", (21, 128, 61), (134, 239, 172)),
                "COMBO_MIN_FIRST": ("首消≥NC", (3, 105, 161), (125, 211, 252)),
                "COMBO_EXACT": ("恰好=NC", (161, 98, 7), (253, 224, 71)),
                "COMBO_EXACT_STAR": ("首消=NC", (161, 98, 7), (253, 224, 71)),
                "COMBO_MAX": ("总≤N上限", (153, 27, 27), (252, 165, 165)),
                "COMBO_SEAL": ("法印=NC", (107, 33, 168), (216, 180, 254)),
                "COMBO_ODDEVEN": ("奇/偶C", (3, 105, 161), (125, 211, 252)),
            }
            lbl, bgc, bdc = tag_map[preset]
            return self._overlay_corner_tag(c, lbl, bgc, bdc)

        # 3) Multi-element & Element Clear / Count / Burst rules
        if preset in ("ELEM_1", "ELEM_2", "ELEM_3", "ELEM_4", "ELEM_5", "ELEM_6"):
            n_req = int(preset.split("_")[1])
            elems = ["WATER", "FIRE", "WOOD", "LIGHT", "DARK", "HEART"]
            canvas = _make_dark_slate_canvas(ICON_PX)
            d = ImageDraw.Draw(canvas)
            d.rounded_rectangle((6, 14, ICON_PX - 6, 86), radius=8, fill=(36, 26, 20, 255), outline=(92, 74, 56, 255), width=2)
            for idx, el in enumerate(elems):
                rr, cc = divmod(idx, 3)
                ox, oy = 11 + cc * 31, 19 + rr * 32
                orb = self._get_mini_orb_rgba(el, 28)
                if idx >= n_req:
                    orb = ImageEnhance.Brightness(orb).enhance(0.28)
                canvas.alpha_composite(orb, (ox, oy))
                if idx < n_req:
                    d.rectangle((ox - 1, oy - 1, ox + 29, oy + 29), outline=(250, 204, 21, 255), width=2)
            lbls = {1: "必消1属", 2: "2属同消", 3: "3属同消", 4: "4属同消", 5: "5属同消", 6: "6色同消"}
            return self._overlay_corner_tag(canvas, lbls[n_req], (15, 118, 110), (94, 234, 212))

        if preset == "FULL_BOARD_ALL":
            c = self._draw_studio_grid_3x3(
                [["WATER", "WATER", "WATER"], ["FIRE", "FIRE", "FIRE"], ["WOOD", "WOOD", "WOOD"]],
                {(r, cc) for r in range(3) for cc in range(3)},
                dim_others=False,
                hl_color=(250, 204, 21),
            )
            return self._overlay_corner_tag(c, "全版清零", (161, 98, 7), (253, 224, 71))

        if preset == "CLEAR_ALL_ELEM":
            g = [["WATER", "FIRE", "WATER"], ["WOOD", "WATER", "LIGHT"], ["WATER", "DARK", "WATER"]]
            c = self._draw_studio_grid_3x3(g, {(0, 0), (0, 2), (1, 1), (2, 0), (2, 2)}, hl_color=(56, 189, 248))
            return self._overlay_corner_tag(c, "全消该色", (3, 105, 161), (125, 211, 252))

        if preset in ("DIGITAL_NUM", "MAX_ORBS", "GROUP_SIZE", "ELEM_BURST", "COND_DRAIN", "TEMP_CRIT"):
            g = [["DARK", "DARK", "DARK"], ["DARK", "DARK", "WATER"], ["FIRE", "WOOD", "LIGHT"]]
            if preset == "TEMP_CRIT":
                g = [["FIRE", "FIRE", "FIRE"], ["WOOD", "LIGHT", "DARK"], ["WATER", "WATER", "WATER"]]
                c = self._draw_studio_grid_3x3(g, {(0, 0), (0, 1), (0, 2), (2, 0), (2, 1), (2, 2)}, hl_color=(251, 146, 60))
                return self._overlay_corner_tag(c, "火升水降", (154, 52, 18), (253, 186, 116))
            hl = {(0, 0), (0, 1), (0, 2), (1, 0), (1, 1)}
            if preset == "GROUP_SIZE":
                g = [["FIRE", "FIRE", "FIRE"], ["FIRE", "WATER", "WOOD"], ["LIGHT", "DARK", "HEART"]]
                hl = {(0, 0), (0, 1), (0, 2), (1, 0)}
            c = self._draw_studio_grid_3x3(g, hl, hl_color=(216, 180, 254) if preset == "ELEM_BURST" else (250, 204, 21))
            tmap = {
                "DIGITAL_NUM": ("首消=N粒", (161, 98, 7), (253, 224, 71)),
                "MAX_ORBS": ("上限≤N粒", (153, 27, 27), (252, 165, 165)),
                "GROUP_SIZE": ("仅N粒连", (3, 105, 161), (125, 211, 252)),
                "ELEM_BURST": ("累积N粒", (107, 33, 168), (216, 180, 254)),
                "COND_DRAIN": ("消珠扣血", (153, 27, 27), (252, 165, 165)),
            }
            lbl, bgc, bdc = tmap[preset]
            return self._overlay_corner_tag(c, lbl, bgc, bdc)

        burst_pairs = {
            "BURST_ICE": ("WOOD", "WATER", "消木避水"),
            "BURST_FLAME": ("WATER", "FIRE", "消水避火"),
            "BURST_WIND": ("FIRE", "WOOD", "消火避木"),
            "BURST_HOLY": ("DARK", "LIGHT", "消暗避光"),
            "BURST_ABYSS": ("LIGHT", "DARK", "消光避暗"),
        }
        if preset in burst_pairs:
            good_el, bad_el, lbl = burst_pairs[preset]
            g = [[good_el, good_el, good_el], ["HEART", "HEART", "HEART"], [bad_el, bad_el, bad_el]]
            c = self._draw_studio_grid_3x3(g, {(0, 0), (0, 1), (0, 2)}, hl_color=(34, 197, 94), forbid={(2, 0), (2, 1), (2, 2)})
            return self._overlay_corner_tag(c, lbl, (15, 118, 110), (94, 234, 212))

        # 4) Anti-First-Wave & Forbid-All
        if preset in ("ANTI_FIRST_PURE", "ANTI_FIRST_COUNTER", "COMBO_NULLIFY", "FORBID_ALL", "RECOVERY_REV"):
            el = "HEART" if preset == "RECOVERY_REV" else "DARK"
            g = [[el, el, el], ["WATER", "FIRE", "WOOD"], ["LIGHT", "WOOD", "FIRE"]]
            c = self._draw_studio_grid_3x3(g, set(), dim_others=False, forbid={(0, 0), (0, 1), (0, 2)})
            tmap = {
                "ANTI_FIRST_PURE": ("首禁·伤1", (161, 98, 7), (253, 224, 71)),
                "ANTI_FIRST_COUNTER": ("首禁·反击", (153, 27, 27), (252, 165, 165)),
                "COMBO_NULLIFY": ("首禁·0C", (107, 33, 168), (216, 180, 254)),
                "FORBID_ALL": ("全批禁消", (153, 27, 27), (252, 165, 165)),
                "RECOVERY_REV": ("消心反伤", (157, 23, 77), (249, 168, 212)),
            }
            lbl, bgc, bdc = tmap[preset]
            return self._overlay_corner_tag(c, lbl, bgc, bdc)

        # 5) Steps
        if preset in ("STEP_LE", "STEP_EQ", "STEP_HURT"):
            c = self._draw_studio_grid_3x3(base_g, set(), dim_others=False)
            d = ImageDraw.Draw(c)
            pts = [(23, 88), (23, 56), (56, 56), (56, 23), (88, 23)]
            d.line(pts, fill=(250, 204, 21, 245), width=5)
            d.ellipse((16, 81, 30, 95), fill=(34, 197, 94, 255), outline=(255, 255, 255, 255), width=2)
            d.ellipse((81, 16, 95, 30), fill=(244, 63, 94, 255), outline=(255, 255, 255, 255), width=2)
            tmap = {
                "STEP_LE": ("≤N步内", (15, 118, 110), (94, 234, 212)),
                "STEP_EQ": ("恰好N步", (107, 33, 168), (216, 180, 254)),
                "STEP_HURT": ("每步扣血", (153, 27, 27), (252, 165, 165)),
            }
            lbl, bgc, bdc = tmap[preset]
            return self._overlay_corner_tag(c, lbl, bgc, bdc)

        # 6) Special collages & visual obscuration
        if preset == "SPOTLIGHT_DARK":
            c = self._draw_studio_grid_3x3(base_g, set(), dim_others=False)
            mask_dark = Image.new("RGBA", (ICON_PX, ICON_PX), (5, 7, 12, 232))
            md = ImageDraw.Draw(mask_dark)
            md.ellipse((28, 24, 84, 80), fill=(0, 0, 0, 0), outline=(226, 232, 240, 220), width=3)
            c.alpha_composite(mask_dark, (0, 0))
            return self._overlay_corner_tag(c, "漆黑照明", (30, 41, 59), (148, 163, 184))

        if preset == "DISGUISE_FAKE":
            c = self._draw_studio_grid_3x3(base_g, set(), dim_others=False)
            d = ImageDraw.Draw(c)
            d.rounded_rectangle((10, 10, ICON_PX - 10, ICON_PX - 10), radius=10, outline=(232, 121, 249, 235), width=3)
            d.text((34, 26), "?!", font=_load_font(42), fill=(250, 204, 21, 240))
            return self._overlay_corner_tag(c, "伪装骗色", (126, 34, 206), (232, 121, 249))

        if preset == "TERRAIN_COMBO":
            canvas = _make_dark_slate_canvas(ICON_PX)
            items_q = (("OVERLAY", "BURNING_TILE"), ("OVERLAY", "END_FORBIDDEN_BLOODBATH"), ("OVERLAY", "BLACK_HOLE"), ("OVERLAY", "STORM"))
            coords = ((6, 6), (58, 6), (6, 58), (58, 58))
            for (g2, i2), (qx, qy) in zip(items_q, coords):
                sub = self._build_icon_image(g2, i2).resize((48, 48), Image.Resampling.LANCZOS)
                canvas.alpha_composite(sub, (qx, qy))
            return canvas

        if preset == "FORBID_RACE_ORB":
            canvas = self._build_icon_image("RACE", "GOD")
            d = ImageDraw.Draw(canvas)
            d.ellipse((12, 12, ICON_PX - 12, ICON_PX - 12), outline=(244, 63, 94, 245), width=6)
            d.line((22, ICON_PX - 22, ICON_PX - 22, 22), fill=(244, 63, 94, 245), width=7)
            return self._overlay_corner_tag(canvas, "避消族珠", (153, 27, 27), (252, 165, 165))

        if preset == "ELEM_START_ORB":
            orb = self._get_studio_base_orb("WATER")
            canvas = self._render_board_crop_on_canvas(orb) if orb is not None else _make_dark_slate_canvas(ICON_PX)
            d = ImageDraw.Draw(canvas)
            d.ellipse((10, 10, ICON_PX - 10, ICON_PX - 10), outline=(250, 204, 21, 250), width=4)
            return self._overlay_corner_tag(canvas, "指定起手", (161, 98, 7), (253, 224, 71))

        if preset == "SEALED_CHAIN":
            orb = self._get_studio_base_orb("DARK")
            canvas = self._render_board_crop_on_canvas(orb) if orb is not None else _make_dark_slate_canvas(ICON_PX)
            d = ImageDraw.Draw(canvas)
            d.line((14, 14, ICON_PX - 14, ICON_PX - 14), fill=(180, 130, 80, 245), width=8)
            d.line((ICON_PX - 14, 14, 14, ICON_PX - 14), fill=(180, 130, 80, 245), width=8)
            d.line((14, 14, ICON_PX - 14, ICON_PX - 14), fill=(235, 210, 170, 220), width=3)
            d.line((ICON_PX - 14, 14, 14, ICON_PX - 14), fill=(235, 210, 170, 220), width=3)
            return self._overlay_corner_tag(canvas, "铁链封印", (88, 28, 135), (216, 180, 254))

        if preset == "RACE_MULTI":
            canvas = _make_dark_slate_canvas(ICON_PX)
            races_q = ("GOD", "DEMON", "HUMAN", "DRAGON")
            coords = ((6, 6), (58, 6), (6, 58), (58, 58))
            for rc, (qx, qy) in zip(races_q, coords):
                sub = self._build_icon_image("RACE", rc).resize((48, 48), Image.Resampling.LANCZOS)
                canvas.alpha_composite(sub, (qx, qy))
            return canvas

        return self._build_fallback_vector_icon("ICON_BOARD", item_id)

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
    for ui_id, zh_tip in ENEMY_ICON_TIPS_ZH.items():
        tips[f"ICON:{ui_id}"] = zh_tip
    for it in ENEMY_ICON_UI_CATALOG:
        key = f"ICON:{it['ui_id']}"
        if key not in tips:
            tips[key] = f"官方敌技状态栏图标：{it['zh']}（选中框后点击即可切换图标类别）"
    for cls_id in ENEMY_ICON_V4_CLASSES:
        key = f"ICON:{cls_id}"
        if key not in tips:
            tips[key] = f"官方敌技状态栏图标：{cls_id}（选中框后点击即可切换图标类别）"
    return tips
