"""
Authoritative 141-Item Tower of Saviors Enemy Skill Hover Descriptions &
116-Item Board/Terrain/Mechanic Preview Recipes for `ml.tools.v3_annotator`.

Strict coverage guarantee (verified by `test_v3_annotator.py`):
  - Every `ui_id` in `ENEMY_ICON_UI_CATALOG` (all 141 items, including 25 `NON_BOARD` items)
    has a dedicated, specific entry in `ENEMY_ICON_TIPS_ZH` (0 generic placeholders!).
  - Every board-relevant `ui_id` (`not is_non_board_neg`, all 116 items) has a dedicated
    right-hand visual board/terrain/mechanic preview recipe in `ENEMY_ICON_BOARD_PREVIEW_SPEC`.
  - Non-board (`NON_BOARD`, 25 items) intentionally omit the board preview per user spec.
"""

from __future__ import annotations

ENEMY_ICON_TIPS_ZH: dict[str, str] = {
    # =========================================================================
    # Category 1: SHAPE_PUZZLE (拼图 · 形状 · 直排 · 10 项)
    # =========================================================================
    "ICON_PUZZLE": (
        "【#01 指定形狀拼圖盾】（灰褐凹凸拼图块图标）：盘面浮现金/银拼图框，须消除指定颜色的连通符石完全填满框内（普通拼图允许框外连结同色珠）；"
        "标定时请勾选盾牌要求的属性色（无属性色则不勾）。"
    ),
    "UI_PUZZLE_STRICT": (
        "【#01 嚴格拼圖盾（限框內·不可外連）】（带「限框」标注的拼图图标）：除完全填满拼图框外，严禁在框外额外连结同色符石，否则无法破盾；"
        "选中本项自动勾选「严格限形(S)」，底层归属 ICON_PUZZLE。"
    ),
    "UI_RACE_PUZZLE": (
        "【種族符石拼圖盾】（种族圆章 + 拼图块，ICON444~450）：要求在拼图框内消除指定种族（如机械/神/魔等）符石，部分关卡同步要求严格限框；"
        "请顺手点选下方对应种族徽章（若有），底层归属 ICON_PUZZLE。"
    ),
    "ICON_CROSS_SHIELD": (
        "【#14 十字盾 / 十字形消除盾】（3×3 网格内 5 颗发光十字珠）：须以「十字形（中心+上下左右共 5 粒，且通常限严格 5 粒不可多连）」首批消除指定属性符石才能破盾；"
        "勾选对应属性色（如有数字次数则填入数字）。"
    ),
    "ICON_FORBID_CROSS": (
        "【十之詛咒（禁消十字盾）】（十字盾叠加红色禁止斜杠）：严禁以十字形（5 珠十字连通）消除符石，触发将大幅减伤或招致反击；"
        "若限定单属则勾选该属性，全属禁十字则留空。"
    ),
    "ICON_T_SHAPE": (
        "【#15 T 字盾 / T 形消除盾】（3×3 网格内 5 颗 T 形发光珠）：须以「T 字形（横 3 + 竖 2 共 5 粒，四向旋转皆可，默认严格限形）」消除指定属性符石才能造成伤害；"
        "请勾选对应属性色。"
    ),
    "ICON_L_SHAPE": (
        "【#16 L 字盾 / L 形消除盾】（3×3 网格内 5 颗 L 形发光珠）：须以「L 字形（3×3 拐角共 5 粒，旋转/镜像皆可，默认严格限形）」消除指定属性符石才能造成伤害；"
        "请勾选对应属性色。"
    ),
    "ICON_SQUARE_2X2": (
        "【田字 2×2 盾（4 珠正方消除）】（2×2 四颗方块发光图标，ICON1376）：须消除「2×2 正方田字形（4 粒）」符石方可破盾；"
        "若图标带属性色请勾选对应属性。"
    ),
    "ICON_SQUARE_3X3": (
        "【正方 3×3 盾（9 珠方阵消除）】（金色 3×3 九宫格方块图标）：须以「3×3 实心九宫格（9 粒同色）」消除符石方可破盾；"
        "若限定属性请勾选对应属性。"
    ),
    "ICON_COLUMN_CLEAR": (
        "【直排 / 橫排消除盾】（竖排珠列+数字 1/2/3，ICON646~657）：须完整消除至少 N 条同色直排（5 粒）或横排（6 粒）方可造成伤害；"
        "请填写图标上的数字 N 及限定属性（如有）。"
    ),

    # =========================================================================
    # Category 2: COMBO_ELEM (连击 · 粒数 · 多属 · 34 项)
    # =========================================================================
    "ICON_MIN_COMBO": (
        "【最低連擊盾（≥N Combo）】（黑底白字「≥N」+ 金色 COM，ICON103~106 等）：本回合总连击数须达到 N Combo 或以上才能对敌人造成伤害；"
        "请在下方填入数字 N（自动预设 ≥ COM）。"
    ),
    "ICON_EXACT_COMBO": (
        "【#08 固定連擊盾（金環 =N COM）】（金色圆环框内黄色数字 + COM）：必须达成「恰好 N Combo」（多 1C 或少 1C 皆无效/减伤），部分变体带反击；"
        "请填入精确数字 N（自动预设 = COM）。"
    ),
    "UI_EXACT_COMBO_STAR": (
        "【固定首消連擊盾（白星芒圈 =N）】（白底黑色六芒星环 + 橙黄数字，ICON064/1084~1087）：经典「固定首批/总连击 =N」图标变体，多用于首批恰好 N Combo 盾；"
        "请填入数字 N（自动预设 = COM），底层归属 ICON_EXACT_COMBO。"
    ),
    "ICON_MAX_COMBO": (
        "【連擊上限盾（≤N Combo）】（黑底红字「≤N」+ 橙色 COM，ICON147~150 等）：本回合连击数不可超过 N Combo（超过则伤害归零或触发反击）；"
        "请填入上限数字 N（自动预设 ≤ COM）。"
    ),
    "ENC_021_COMBO_SEAL": (
        "【#21 指定連擊法印】（银白圆形雕花法印章，ICON1472）：进场或每回合随机指定一个目标 Combo 数（法印显示目标数字），须恰好达成该连击数才能破盾；"
        "若旁边有数字请填 =N COM，底层归属 ICON_EXACT_COMBO。"
    ),
    "ICON_ODD_EVEN_COMBO": (
        "【奇數 / 偶數連擊盾】（带「奇/偶」角标的连击盾）：仅当本回合总连击数为奇数（1/3/5/7…）或偶数（2/4/6/8…）时才会对敌人造成有效攻击伤害；"
        "无需勾选属性和数字。"
    ),
    "ENC_018_FIRST_ELEM_COMBO": (
        "【#18 首消屬性組數盾（不含心）】（五色圆环叠加「≥N」数字）：首批消除的「水火木光暗」五属性连击组数须 ≥N（心符石连击不计入）；"
        "请填入图标上的数字 N，底层归属 ICON_MIN_COMBO。"
    ),
    "ICON_EQUAL_COMBO": (
        "【#09 連擊相等盾（同組數）】（多色符石簇 + COM，ICON225 等）：首批或总计消除的指定多种属性符石连击组数必须完全相等（如光与暗连击数相等且 ≥1）；"
        "请勾选图标展示的对应属性。"
    ),
    "ICON_WAVE1_KIND": (
        "【#57 首消相同種類盾（多色珠×）】（红绿蓝多色符石叠加白「×」）：首批仅能消除「同 1 种（或指定种）」符石，严禁同时首批消除多种不同属性；"
        "有数字时填入 =N COM，底层归属 ICON_WAVE1_KIND。"
    ),
    "ENC_058_DISTINCT_KIND": (
        "【#58 首消不同種類盾（同色珠×）】（两枚同色蓝符石叠加白「×」）：首批每种属性最多只能消除 1 组（不可同一属性首批消出 2 组以上）；"
        "有数字时填入 =N COM，底层归属 ICON_WAVE1_KIND。"
    ),
    "UI_WAVE1_SAME_DOUBLE_Q": (
        "【首消指定種類數盾（雙問號灰框）】（灰底双枚问号圆珠「? ?」，ICON1685 / ICON797）：要求首批恰好消除指定 N 种不同属性符石（或同类连击数条件）；"
        "有数字请填入 N，底层归属 ICON_WAVE1_KIND。"
    ),
    "ENC_088_WAVE2_COMBO": (
        "【#88 次批消除盾（天降連擊）】（三块裂石上方带垂直下落速度线）：须靠「第 2 批及以后（天降叠珠）」达成指定连击数才能对敌人造成伤害，纯首批消除无效；"
        "有数字时填 ≥N COM，底层归属 ICON_MIN_COMBO。"
    ),
    "ICON_NO_CASCADE": (
        "【#66 只能消除首批（禁天降）】（下落符石叠加醒目红「✕」，ICON1378）：消除首批符石后，新掉落的符石不会产生任何次批连击（天降被锁死），大幅提高纯手转要求；"
        "无需勾选属性和数字。"
    ),
    "ENC_081_COLD_QI": (
        "【#81 寒之氣（禁天降光環）】（三柱幽蓝冰晶图标，ICON1549）：敌人散发寒之气，期间仅首批消除有效、后续掉落符石无法消除（物理等效禁天降）；"
        "底层归属 ICON_NO_CASCADE。"
    ),
    "ENC_004_TWO_ELEM": (
        "【#04 二屬同消盾】（银铜盾内嵌 2 颗不同色符石，ICON091）：本回合必须同时消除图标指定的 2 种属性符石方可对敌人造成伤害；"
        "请勾选盾牌内对应的 2 种属性（默认数值 2），底层归属 ICON_THREE_ELEMENTS。"
    ),
    "ICON_THREE_ELEMENTS": (
        "【#05 三屬同消盾】（银铜盾内嵌 3 颗属性符石，ICON092）：本回合必须同时消除指定 3 种（或任意 3 种）属性符石方可造成伤害；"
        "若指定具体颜色请多选对应属性（默认数值 3）。"
    ),
    "ENC_006_FOUR_ELEM": (
        "【#06 四屬同消盾】（银铜盾内嵌 4 颗属性符石，ICON093）：本回合必须同时消除 4 种指定/不同属性符石方可对敌人造成伤害；"
        "若有指定颜色请多选（默认数值 4），底层归属 ICON_THREE_ELEMENTS。"
    ),
    "ICON_FIVE_ELEMENTS": (
        "【#07 五屬同消盾（5 珠盾 / 五色環）】（金盾内 5 颗属性珠或五色圆环 ICON086）：本回合必须同时消除水、火、木、光、暗全部 5 种属性符石才能破盾；"
        "若图标含强化星芒请同步勾选「强化限定(E)」。"
    ),
    "UI_SIX_ELEMENTS": (
        "【六色同消盾（含心 · 6 珠金盾）】（金色徽章盾内嵌水火木光暗心全部 6 颗符石，ICON199/569）：必须同时消除五属 + 心符石共 6 种全部符石才能破盾；"
        "底层归属 ICON_FIVE_ELEMENTS。"
    ),
    "ICON_FULL_BOARD_CLEAR": (
        "【#11 全版消除盾（30 珠全清 ALL）】（多色符石叠加亮白「ALL」，ICON615）：必须一次性将版面上全部 30 粒（或 48 粒）符石彻底清空无残留，才能对敌人造成伤害；"
        "无需勾选单属性。"
    ),
    "ICON_CLEAR_ALL_ELEMENT": (
        "【#12 首消全某屬盾（? + ALL 灰框版）】（暗灰框单珠/问号叠加「ALL」）：首批消除版面上「所有」指定属性的符石（不能遗留任何 1 粒该色珠）方可破盾；"
        "请务必勾选对应的属性色！"
    ),
    "UI_CLEAR_ALL_FRAME": (
        "【#12 首消全某屬盾（灰框單屬珠 · 現代實機版）】（暗灰方框内单颗水/火/木/光/暗/心符石或单属纹章，如 ICON145/116/046~050）："
        "实机最常见的「全消心盾 / 全消水火木光暗盾」图标，要求首批消除场上所有该色符石（否则伤害变为 1）；"
        "请务必勾选框内对应的属性色（例如灰框心珠勾选『心』），底层归属 ICON_CLEAR_ALL_ELEMENT。"
    ),
    "UI_CLEAR_ALL_VORTEX": (
        "【#12 首消全某屬盾（單屬黑旋渦版）】（单色属性珠内嵌黑色吞噬漩涡，ICON381~386）：与「?+ALL」同属【首消全某属盾】的经典外观变体，须首批清空版面全部该色符石；"
        "请勾选对应属性色，底层归属 ICON_CLEAR_ALL_ELEMENT。"
    ),
    "ICON_DIGITAL_COUNT": (
        "【#13 首消粒數盾（NUM 銅盾）】（红铜盾印白字「NUM」+ 数字，ICON1427）：须首批恰好消除（或累计消除）N 粒指定属性符石方可造成伤害；"
        "请勾选对应属性并填写数字 N（预设 = NUM）。"
    ),
    "ICON_MAX_ELEM_ORBS": (
        "【單屬消珠上限盾（≤N 粒）】（NUM 盾叠加 ≤N 粒上限）：消除某属性符石的总粒数不可超过 N 粒，超出则攻击无效或受惩罚；"
        "请勾选对应属性并填写上限数字 N（预设 ≤ NUM）。"
    ),
    "ICON_ORB_GROUP_SIZE": (
        "【連珠粒數盾（僅限 N 消 / ≥N 連）】（同色成组符石块，ICON207/208）：仅允许指定粒数相连消除（如仅限 3 消 / 4 消 / ≥5 粒连消），否则无效；"
        "有数字请填 N（预设 = NUM），有属性请勾选。"
    ),
    "ICON_ELEM_BURST": (
        "【#67 累積符石盾（星芒 N 粒 / 屬性多消）】（紫色/各色八角星芒符石 + 数字，ICON1255~1259）：须在限定回合内累计消除 N 粒指定属性符石才能击破护盾；"
        "请勾选星芒对应的属性色并填写剩余粒数 N。"
    ),
    "ENC_064_COND_DRAIN": (
        "【#64 凝護（指定消珠扣血百分比）】（黑底白镐/月刃 + 50% 数值）：满足指定消珠/连击条件时按百分比扣除敌人生命或击破凝护盾；"
        "有属性或百分比数字请按需勾选，底层归属 ICON_ELEM_BURST。"
    ),
    "ENC_079_TEMP_CRITICAL": (
        "【#79 溫律臨界（溫度計溫差盾）】（蓝底白色温度计图标）：消除火珠升温、消除水珠降温，须将温度控制在指定临界区间才能有效输出；"
        "底层归属 ICON_DIGITAL_COUNT。"
    ),
    "ENC_089_ICE_BURST": (
        "【#89 冰魄暴劫（消木避水）】（蓝色冰锥雨图标）：消除木符石可削弱/击破敌人冰魄护盾，消除水符石会替敌人充能或触发强袭；"
        "已预设推荐属性[木]，底层归属 ICON_ELEM_BURST。"
    ),
    "ENC_090_FLAME_BURST": (
        "【#90 熔焰焚爆（消水避火）】（炽热金色火球漩涡图标）：消除水符石压制敌人熔焰能量，消除火符石会加速敌人引爆；"
        "已预设推荐属性[水]，底层归属 ICON_ELEM_BURST。"
    ),
    "ENC_091_WIND_BURST": (
        "【#91 風刃蔓藤（消火避木）】（翠绿风刃旋风图标）：消除火符石斩断敌人风刃蔓藤，消除木符石会强化敌人护盾；"
        "已预设推荐属性[火]，底层归属 ICON_ELEM_BURST。"
    ),
    "ENC_092_HOLY_BURST": (
        "【#92 聖劍裁決（消暗避光）】（金色交叉圣剑光芒图标）：消除暗符石瓦解敌人圣剑能量，消除光符石会增强敌人裁决攻势；"
        "已预设推荐属性[暗]，底层归属 ICON_ELEM_BURST。"
    ),
    "ENC_093_ABYSS_BURST": (
        "【#93 深淵滅襲（消光避暗）】（紫黑深渊漩涡图标）：消除光符石驱散敌人深渊能量，消除暗符石会触发深渊反噬；"
        "已预设推荐属性[光]，底层归属 ICON_ELEM_BURST。"
    ),

    # =========================================================================
    # Category 3: PROT_RACE_FORBID (强化 · 加护 · 7大种族 · 禁消 · 20 项)
    # =========================================================================
    "ICON_ENCHANTED_BREAKTHROUGH": (
        "【#03 強化突破盾（五芒星盾）】（绿/银盾内发光五芒星）：必须消除「强化符石（+）」才能对敌人造成有效伤害，未消强化珠则伤害大幅削减或归零；"
        "自动勾选「强化限定(E)」，若有指定属性色请勾选。"
    ),
    "UI_ENCHANTED_ORB_SHIELD": (
        "【#03 強化符石盾（金光裂紋珠版）】（闪耀金光的爆裂强化珠，ICON151）：【强化突破盾】的另一款经典实机图标，同样要求消除强化符石(+)破盾；"
        "自动勾选「强化限定(E)」，底层归属 ICON_ENCHANTED_BREAKTHROUGH。"
    ),
    "ICON_ORB_PROTECTION": (
        "【符石加護（青白光環盾）】（亮青色双环光盾，ICON464~489）：受加护的符石无法被引爆、移除或直接转化，部分敌技要求结算后版面留底 ≥1 粒该色加护珠；"
        "若指定属性色请勾选对应属性。"
    ),
    "UI_ORB_PROT_SILVER": (
        "【符石加護（青光裂紋銀盾 · 現代實機版）】（银白金属盾表面发光青色裂纹，ICON1055）：当前版本真机最常见的无色/通用符石加护盾图标，对应版面发光白盾加护珠；"
        "底层归属 ICON_ORB_PROTECTION。"
    ),
    "ICON_ANTI_FIRST_WAVE": (
        "【#10 反首消 X 符石盾（無箭頭 · 純減傷）】（银铜盾 + 属性珠，无反弹箭头）：首批消除指定属性符石时，敌人承受伤害变为 1（仅减伤、不反击）；"
        "解盾策略为首批禁消该色、允许次批天降消除，请务必勾选盾内属性色！"
    ),
    "UI_ANTI_FIRST_COUNTER": (
        "【#10 反首消 X 符石‧吸收反擊盾（帶白色 <↘ 反彈箭頭）】（银铜盾 + 属性珠 + 白色折线箭头，ICON418~423）：首批消除该色珠时敌人吸收/不受伤并反击 100%/200% 攻击力！"
        "请勾选属性色，底层共用 ICON_ANTI_FIRST_WAVE 并保留反击细分标签。"
    ),
    "UI_ANTI_FW_BROKEN_SHIELD": (
        "【#10 反首消符石盾（金裂盾通用版）】（金色裂开盾牌无珠，ICON402/544）：反首消盾的无色通用旧版图标，同样要求首批严禁消除指定属性符石；"
        "底层归属 ICON_ANTI_FIRST_WAVE。"
    ),
    "ENC_046_COMBO_NULLIFY": (
        "【#46 符石連擊零化】（亮紫红符文圆盾，ICON832）：首批消除指定属性符石时，该次连击数归零不计入 Combo 结算（等效首批避消该色）；"
        "请勾选对应属性，底层归属 ICON_ANTI_FIRST_WAVE。"
    ),
    "ICON_FORBID_ALL": (
        "【絕對禁消屬性盾（紅白斜槓圓）】（粗白/红边斜杠禁止圆环内嵌属性珠，ICON021/107~111）：全回合（含首批与次批天降）严禁消除该属性符石，一旦消除即攻击无效或反击；"
        "请务必勾选圈内对应的属性色！"
    ),
    "ENC_062_RECOVERY_REVERSAL": (
        "【#62 回復顛倒（消心反傷）】（银白底蓝绿双循环箭头 + 十字，ICON533）：消除心符石或发动回复技能时，回复量反转为扣除我方生命值（严禁消心）；"
        "已自动预设[心]，底层归属 ICON_FORBID_ALL。"
    ),
    "ICON_UNMATCHABLE": (
        "【#23 符石禁咒（無法消除）】（红白禁行圆环覆盖多色/单色符石，ICON597/625~627）：受禁咒属性符石表面出现半透明红圈「⊘」，即使 3 颗相连也无法消除；"
        "请勾选受禁咒的属性色。"
    ),
    "ICON_WEAKENED_FORBID": (
        "【弱化符石追擊 / 禁消弱化】（灰框内带减号枯萎纹的暗淡属性珠，ICON776~781）：版面出现弱化符石(-)，消除会降低全队攻击力或触发敌人追击，应尽量避消弱化珠；"
        "无需勾选数字。"
    ),
    "RACE_SHIELD_GOD": (
        "【神族符石盾】（金铜盾内发光【圣光圆球+四射星芒法轮】，ICON1491/413）：必须消除带神族圆章的符石才能对敌人造成有效伤害；"
        "已自动预设种族「神族(GOD)」，底层归属 ICON_RACE_SHIELD。"
    ),
    "RACE_SHIELD_DEMON": (
        "【魔族符石盾】（金铜盾内发光【三叉魔戟】，ICON1489/410）：必须消除带魔族圆章的符石才能对敌人造成有效伤害；"
        "已自动预设种族「魔族(DEMON)」，底层归属 ICON_RACE_SHIELD。"
    ),
    "RACE_SHIELD_HUMAN": (
        "【人類符石盾】（金铜盾内发光【人类侧脸头像】，ICON1493/414）：必须消除带人类圆章的符石才能对敌人造成有效伤害；"
        "已自动预设种族「人类(HUMAN)」，底层归属 ICON_RACE_SHIELD。"
    ),
    "RACE_SHIELD_BEAST": (
        "【獸族符石盾】（金铜盾内发光【四趾野兽爪印】，ICON1490/416）：必须消除带兽族圆章的符石才能对敌人造成有效伤害；"
        "已自动预设种族「兽族(BEAST)」，底层归属 ICON_RACE_SHIELD。"
    ),
    "RACE_SHIELD_DRAGON": (
        "【龍族符石盾】（金铜盾内发光【巨龙侧首与龙角】，ICON1494/411）：必须消除带龙族圆章的符石才能对敌人造成有效伤害；"
        "已自动预设种族「龙族(DRAGON)」，底层归属 ICON_RACE_SHIELD。"
    ),
    "RACE_SHIELD_ELF": (
        "【妖精符石盾】（金铜盾内发光【蝴蝶双翅】，ICON1492/412）：必须消除带妖精圆章的符石才能对敌人造成有效伤害；"
        "已自动预设种族「妖精(ELF)」，底层归属 ICON_RACE_SHIELD。"
    ),
    "RACE_SHIELD_MACHINA": (
        "【機械族符石盾】（金铜盾内发光【六角螺丝/螺栓】，ICON1488/415）：必须消除带机械族圆章的符石才能对敌人造成有效伤害；"
        "已自动预设种族「机械(MACHINA)」，底层归属 ICON_RACE_SHIELD。"
    ),
    "ICON_RACE_SHIELD": (
        "【通用種族符石盾（多族圓章群）】（红蓝绿多色种族符石簇，ICON774/775）：要求消除多种族符石或未指明单一具体种族的通用种族盾；"
        "若能辨认具体种族请优先改选上方 7 大具体种族盾！"
    ),

    # =========================================================================
    # Category 4: TERRAIN_STEP (地形 · 起结 · 步数 · 浮标 · 23 项)
    # =========================================================================
    "ICON_TRAFFIC_LIGHT": (
        "【#30 起結有序（紅綠燈漩渦盾）】（暗底金白发光旋转漩涡，ICON153）：版面出现绿色起点漩涡(GO)与/或红色终点漩涡(STOP)，必须从绿格起手并在红格停手才能正常攻击；"
        "无需勾选属性和数字。"
    ),
    "ENC_029_FLAME_END": (
        "【#29 火焰地形（指定停手終點）】（红圈内旋转火鸟/火纹徽章）：版面指定格出现粉红火焰漩涡，必须在该格结束转珠（物理规则同红灯终点，非触碰扣血）；"
        "底层归属 ICON_TRAFFIC_LIGHT。"
    ),
    "ICON_STARTING_BUOY": (
        "【#87 起動浮標盾】（青绿宝石嵌于金黄菱形浮标框，ICON811/750）：队伍成员头像或版面某格浮现发光菱形起动浮标，必须从该浮标位置起手移动符石才能破盾；"
        "若指定属性可勾选对应属性。"
    ),
    "ICON_CHAR_ORB_TERRAIN": (
        "【#54 角色符石地形盾（指定停入）】（金光背景黑色小人轮廓，ICON1511）：版面出现金色角色地形框，必须将我方角色符石移入框内停留方可破盾或减伤；"
        "无需勾选数字。"
    ),
    "ENC_078_CHAR_ORB_PASS": (
        "【#78 角色符石通行地形】（灰石凹框背景）：版面出现石质通行框，须让角色符石「经过」该地形区域（不必停在框内）；"
        "底层归属 ICON_CHAR_ORB_TERRAIN。"
    ),
    "ICON_STEP_LIMIT": (
        "【#61 步數限制（≤N 步）】（棕色皮靴叠加「≤N步」标识，ICON1339/432）：单回合移动符石总步数不得超过 N 步（达到上限自动强制停手）；"
        "请填入步数上限 N（自动预设 ≤ STEP）。"
    ),
    "ENC_060_STEP_RANGE": (
        "【#60 步數盾（指定 / 區間步數）】（棕色皮靴叠加「=N步」标识）：必须恰好移动 N 步（或落在指定步数区间内）才能对敌人造成有效伤害；"
        "请填入步数 N（自动预设 = STEP），底层归属 ICON_STEP_LIMIT。"
    ),
    "ENC_052_STEP_HURT": (
        "【#52 一步一傷（每步扣血）】（三道白银飞刺图标）：转珠过程中每移动 1 步就会扣除固定百分比生命值，须以极短步数速战速决；"
        "底层归属 ICON_STEP_LIMIT。"
    ),
    "ICON_BURNING_TRAIL": (
        "【#25 燃燒軌跡 / 燃燒地形（橙焰碰傷）】（明橙色跳动火焰，ICON016）：转珠经过的轨迹或指定燃烧格燃起火焰，手指每次触碰燃烧格即扣血；"
        "若带百分比数值可填入。"
    ),
    "UI_BURNING_TRAIL_LAVA": (
        "【#25 軌跡燃燒（焦黑熔岩裂石版）】（黑褐龟裂熔岩火纹石块，ICON298）：【轨迹燃烧 / 燃烧位置】的另一款常见敌技图标，经过燃烧轨迹格即扣血；"
        "底层归属 ICON_BURNING_TRAIL。"
    ),
    "ICON_CORROSION_TRAIL": (
        "【#26 黏腐 / 軌跡腐蝕（觸碰即停）】（荧光翠绿溅射黏液，ICON195）：版面或轨迹生成青绿腐蚀黏液，手指一经触碰立即强制停手并扣血；"
        "严禁穿过腐蚀格！"
    ),
    "ENC_027_MIASMA": (
        "【#27 瘴氣地形】（紫黑漂浮毒云团）：版面格位冒出毒绿孢子烟雾，手指经过会累积瘴气值%，蓄满触发剧毒扣血或负面状态；"
        "底层归属 ICON_TERRAIN_HAZARD_HINT。"
    ),
    "ENC_028_SCORCHING": (
        "【#28 / #96 灼熱地形（格內消傷）】（橙白爆裂熔岩十字光，ICON722）：手指经过灼热格不扣血，但若在灼热格「内部消除符石」会按格扣血；"
        "底层归属 ICON_TERRAIN_HAZARD_HINT。"
    ),
    "ENC_031_BLOODBATH": (
        "【#31 血浴地形（禁停手）】（暗红底发光猩红血光斑，ICON693）：版面格位浸泡在暗红血池中，手指可穿过但严禁在此停手（停手则全队攻击无效）；"
        "底层归属 ICON_TERRAIN_HAZARD_HINT。"
    ),
    "ENC_032_BLACK_HOLE": (
        "【#32 黑洞地形（禁停手·即死）】（黑球外绕灰白扭曲光环）：版面出现紫黑引力黑洞，手指可快速穿过但绝对严禁在此停手（停手即死/巨额扣血）；"
        "底层归属 ICON_TERRAIN_HAZARD_HINT。"
    ),
    "ENC_035_SHATTERED": (
        "【#35 碎裂地形（格內禁消）】（漆黑蛛网放射状碎裂底板）：碎裂格内无可用符石且不可在此消除，手指通常可穿过但有效转珠空间缩小；"
        "底层归属 ICON_TERRAIN_HAZARD_HINT。"
    ),
    "ENC_036_STORM": (
        "【#36 暴風地形（硬牆禁入）】（灰绿色旋转龙卷风图标）：暴风格位形成不可穿越的硬墙障碍，手指触碰即强制停手且内部符石无法消除；"
        "底层归属 ICON_TERRAIN_HAZARD_HINT。"
    ),
    "ENC_041_LIGHT_PRISON": (
        "【#41 連環光牢（雷射光束碰停）】（交叉发光翠绿激光石）：整行或整列贯穿激光束，手指一经触碰立即强制停手并受重创；"
        "底层归属 ICON_CORROSION_TRAIL。"
    ),
    "ENC_044_BARRIER": (
        "【#44 結界地形（僅限首消）】（亮绿色发光方格结界网）：结界框内的符石仅限「首批消除」，不可被天降、技能转化或引爆消除；"
        "底层归属 ICON_TERRAIN_HAZARD_HINT。"
    ),
    "ENC_053_TIME_REDUCE": (
        "【#53 縮時地形（碰減轉珠時間）】（双粉红向下箭头图标）：每次经过缩时沙漏地形都会立刻扣减剩余转珠时间；"
        "底层归属 ICON_TERRAIN_HAZARD_HINT。"
    ),
    "ENC_059_PURGATORY": (
        "【#59 煉獄之火（即死硬牆）】（青蓝色烈焰图标）：版面炼狱之火位置一经手指触碰即立刻扣除 100% 生命力（即死硬墙，严禁触碰）；"
        "底层归属 ICON_TERRAIN_HAZARD_HINT。"
    ),
    "ENC_080_MUD_SWAMP": (
        "【#80 泥沼地形（封攻減時）】（深棕圆形泥浆漩涡）：触碰泥沼格不仅缩减转珠时间，还会令对应位置成员陷入无法攻击状态；"
        "底层归属 ICON_TERRAIN_HAZARD_HINT。"
    ),
    "ICON_TERRAIN_HAZARD_HINT": (
        "【複合地形先兆（四合通用）】（四宫格复合地形图标）：当敌技图标属于混合/未知版面地形先兆、难以归入上述单一具体地形时选用；"
        "能认出具体地形请优先选上方对应单项。"
    ),

    # =========================================================================
    # Category 5: ORB_MARK (特殊珠 · 视觉遮蔽 · 6大印记/四气 · 29 项)
    # =========================================================================
    "ICON_VOID_MARK": (
        "【虛之印記（疊滿 10 重即死）】（紫粉圆环内嵌彼岸花印记，状态#16）：每消除 1 粒带虚之印记的符石叠加 1 层，叠满 10 层回合末即死（务必避消！）；"
        "若带属性或层数数字请勾选填写，独立第 43 类 ICON_VOID_MARK。"
    ),
    "ENC_019_POWER_MARK": (
        "【#19 力的印記】（银灰齿轮环内橙光握拳）：消除带力的印记的符石会累积印记层数（用于破盾或触发增益/敌人机制）；"
        "底层归属 ICON_VOID_MARK。"
    ),
    "ENC_068_YIN_QI": (
        "【#68 陰之氣（層數光環）】（紫黑新月与星芒光环 + 层数数字）：敌人持有 N 层阴之气（大幅减伤/增强攻势），需消除版面上带「净化印记（金圈满月）」的符石削减层数；"
        "如有层数数字请填写，底层归属 ICON_VOID_MARK。"
    ),
    "UI_MARK_GAZE": (
        "【淨化印記（金圈滿月 · 減陰氣）】（金圈满月星芒图标，印#15 · 常伴随 #68 阴之气出现）：提示敌人为版面符石附加净化印记，每消除 1 粒净化印记珠减少 1 层阴之气；"
        "底层归属 ICON_VOID_MARK。"
    ),
    "ENC_069_YANG_QI": (
        "【#69 陽之氣（層數光環）】（金黄烈日尖芒光环 + 层数数字）：敌人持有 N 层阳之气，需消除版面上带「淡化印记（红圈白剑）」的符石削减层数；"
        "如有层数数字请填写，底层归属 ICON_VOID_MARK。"
    ),
    "UI_MARK_CHASE": (
        "【淡化印記（紅圈白劍 · 減陽氣）】（红圈白剑图标，印#14 · 常伴随 #69 阳之气出现）：提示敌人为版面符石附加淡化印记，每消除 1 粒淡化印记珠减少 1 层阳之气；"
        "底层归属 ICON_VOID_MARK。"
    ),
    "ENC_072_THUNDER_QI": (
        "【#72 雷之氣（層數光環）】（金黄双闪电图标 + 层数数字）：敌人持有 N 层雷之气，需消除版面上带「除雷印记（铜圈避雷针）」的符石削减层数；"
        "如有层数数字请填写，底层归属 ICON_VOID_MARK。"
    ),
    "UI_MARK_WEATHER": (
        "【除雷印記（銅圈雷針 · 減雷氣）】（铜金圈内避雷针电弧，印#19 · 常伴随 #72 雷之气出现）：提示敌人为版面符石附加除雷印记，每消除 1 粒减少 1 层雷之气；"
        "底层归属 ICON_VOID_MARK。"
    ),
    "ENC_073_FLAME_QI": (
        "【#73 炎之氣（紅翼層數光環）】（暗红烈焰双翼图标 + 层数数字）：敌人持有 N 层炎之气，需消除版面上带「消炎印记（红圈绿叶）」的符石削减层数；"
        "如有层数数字请填写，底层归属 ICON_VOID_MARK。"
    ),
    "UI_MARK_SCORCH": (
        "【消炎印記（紅圈綠葉 · 減炎氣）】（红金圆环内绿叶扇纹，印#18 · 常伴随 #73 炎之气出现）：提示敌人为版面符石附加消炎印记，每消除 1 粒消炎印记珠减少 1 层炎之气；"
        "底层归属 ICON_VOID_MARK。"
    ),
    "ICON_MONOCHROME_DISGUISE": (
        "【#48 幽閉空間（黑白灰度版面）】（黑银灰阶爱心符石，ICON099）：整个盘面失去色彩变为黑白灰阶，端侧将自动激活色盲浮雕模型还原水火木光暗心底色；"
        "无需勾选属性和数字。"
    ),
    "ENC_049_DISGUISE": (
        "【#49 移形換影（偽裝騙色）】（七彩拼色圆轮，ICON202）：版面符石显示为伪装的错误颜色/外观以迷惑玩家，需依靠记忆或技能识破；"
        "底层归属 ICON_MONOCHROME_DISGUISE。"
    ),
    "UI_QUESTION_ORB_HINT": (
        "【問號符石 / 隱藏問號珠先兆（?）】（暗青发光圆球 + 白色「?」，ICON090/782）：敌人进场、每回合或死亡后将版面/掉落/轨迹符石转化为隐藏属性的「?」问号珠；"
        "底层对齐 ICON_TERRAIN_HAZARD_HINT（注意区分 #38 黑日食暗屏！）。"
    ),
    "ENC_038_SPOTLIGHT": (
        "【#38 漆黑照明 / #42 漆黑結聚（黑日食暗屏）】（黑底白光环日食图标）：将整个盘面笼罩在漆黑暗屏中，仅手指触碰或照明圈内可见符石；"
        "底层归属 ICON_TERRAIN_HAZARD_HINT（区别于 ICON090 问号圆球）。"
    ),
    "ICON_ELECTRIFIED_HINT": (
        "【電擊符石先兆】（紫灰圆珠缠绕青白闪电弧，ICON276）：敌人会在版面制造电击符石，手指触碰电击珠将立刻强制停手并扣血；"
        "无需勾选数字。"
    ),
    "UI_FROZEN_HINT": (
        "【凍結 / 冰封符石先兆（藍白冰柱）】（尖锐蓝白立柱冰晶，ICON002）：敌人制造冻结珠（首回合可消、未消则下回合冰封）或直接冰封珠（3 回合完全无法移动/消除）；"
        "底层归属 ICON_FROZEN_PETRIFIED_HINT。"
    ),
    "ICON_FROZEN_PETRIFIED_HINT": (
        "【石化符石先兆（黑灰岩塊）】（暗灰棱角岩石块，ICON001）：敌人将版面符石石化，石化珠不可移动也不可直接消除，需靠四邻消除符石逐层解封；"
        "底层归属 ICON_FROZEN_PETRIFIED_HINT。"
    ),
    "UI_COAGULATED_HINT": (
        "【凝結符石先兆（底冰灰岩）】（灰蓝巨岩底部包裹锯齿冰晶，ICON198）：敌人制造凝结符石，同样无法直接移动或消除，须在其四邻消除符石破除冰壳；"
        "底层归属 ICON_FROZEN_PETRIFIED_HINT。"
    ),
    "ICON_WEATHERED_BOMB_HINT": (
        "【風化符石先兆（綠光 X 晶）】（紫灰晶石闪耀亮绿 X 形光斑，ICON209）：版面出现风化符石，触碰立即强制停手并扣血，超时未消还可能自爆；"
        "底层归属 ICON_WEATHERED_BOMB_HINT。"
    ),
    "UI_BOMB_HINT": (
        "【爆破炸彈符石先兆】（灰黑六角机械地雷 + 中心红核，状态#09）：手指触碰炸弹珠即引爆扣血，或倒数归零引爆；"
        "底层归属 ICON_WEATHERED_BOMB_HINT。"
    ),
    "UI_BLOOD_LOCK_HINT": (
        "【鎖定 / 化血符石先兆（無色藤石塊）】（褐灰裂纹藤蔓石块，ICON222）：敌人将全版或随机符石锁定/化血（未消除时回血、扣血或减攻）；"
        "底层对齐 ICON_WEATHERED_BOMB_HINT（无色通用版）。"
    ),
    "UI_LOCKED_ORB_SHIELD": (
        "【單屬鎖定 / 化血符石盾（帶色石藤珠）】（具体属性珠外裹灰白石壳藤锁，ICON196/197）：敌人将指定属性（如心/暗）符石锁定/化血，请同步勾选对应属性色；"
        "底层对齐 ICON_WEATHERED_BOMB_HINT。"
    ),
    "UI_THORN_HINT": (
        "【荊棘 / 鋼線符石先兆】（暗灰圆球交错猩红铁丝荆棘网，ICON644）：版面符石缠绕带刺荆棘，手指每经过一次即扣除一定比例生命值；"
        "底层归属 ICON_WEATHERED_BOMB_HINT。"
    ),
    "ICON_LUMINOUS": (
        "【流光符石盾】（紫蓝圆形徽章内嵌白光四角星，ICON758~768）：版面生成带蓝金四角星的流光符石，按流光敌技要求消除或避消流光珠；"
        "独立训练大类 ICON_LUMINOUS。"
    ),
    "UI_MUSIC_ORB_HINT": (
        "【音樂符石先兆】（蓝紫发光圆球内嵌音符，ICON1053）：版面出现不可被转化的音乐符石，通常需配合指定音乐消除条件；"
        "底层归属 ICON_LUMINOUS。"
    ),
    "UI_FOAM_ORB_HINT": (
        "【泡沫符石先兆】（透明淡蓝水泡球，ICON1210）：符石被悬浮水泡包裹，可拖动换位但不能直接连消，须靠四邻消除符石戳破水泡；"
        "底层归属 ICON_WEAKENED_FORBID。"
    ),
    "UI_EVIL_ORB_HINT": (
        "【邪惡能量符石先兆】（深紫暗焰鬼火球，ICON817）：版面符石附着邪恶能量，消除会大幅削减该回合我方攻击力，应尽量避消；"
        "底层归属 ICON_WEAKENED_FORBID。"
    ),
    "UI_MAGIC_ORB_HINT": (
        "【魔力符石先兆（+3 Combo）】（浅蓝魔法阵五芒星圆环，ICON1617）：每消除 1 粒魔力符石额外 +3 Combo（正面增益或需控 C 关卡注意防爆 C）；"
        "底层归属 ICON_LUMINOUS。"
    ),
    "UI_BLOOD_THORN_HINT": (
        "【刺血符石先兆】（暗黑圆洞上下张开猩红尖牙，ICON1504/985）：版面出现刺血符石，消除每粒刺血珠会扣除我方固定比例生命值；"
        "底层对齐 ICON_WEATHERED_BOMB_HINT。"
    ),

    # =========================================================================
    # Category 6: NON_BOARD (非盘面转珠敌技 · 25 项 · 自动标为负样本防误报!)
    # =========================================================================
    "ENC_020_PCT_DEFENSE": (
        "【#20 百分比防禦盾（藍盾 · 非轉珠）】（亮蓝金属盾牌 + 百分比，ICON143）：减少指定比例伤害（如 50% / 90% 防御盾），不影响转珠规则；"
        "自动标为非转珠负样本，防止模型把蓝盾误判成加护盾或属性盾！"
    ),
    "ENC_075_IMMUNE": (
        "【#75 無法控制（STAT 紅叉 · 非轉珠）】（红叉叠加橙红字「STAT」）：敌人免疫控场（冰冻/石化/延迟/电击/魅惑等），不影响转珠；"
        "高频必备非转珠负样本！"
    ),
    "ENC_002_PRE_ATTACK": (
        "【#02 攻前盾（銅盾 · 非轉珠）】（古铜色金属盾牌）：在敌人发动首次攻击前承受的所有伤害归零（需挨打一次或靠无视攻前技），不影响转珠规划；"
        "自动标为非转珠负样本。"
    ),
    "ENC_045_DMG_REDUCE": (
        "【#45 減傷狀態（銀盾綠箭 · 非轉珠）】（银铜盾右下带绿色/黄色下箭头）：敌人处于减伤状态，不改变盘面转珠条件；"
        "自动标为非转珠负样本。"
    ),
    "ENC_022_RESIST_GAUGE": (
        "【#22 指定減傷抗性（50% 彩盾 · 非轉珠）】（多色心盾叠加「50%」）：对特定属性/种族伤害具备百分比减伤抗性，不改变转珠路径；"
        "自动标为非转珠负样本。"
    ),
    "ENC_037_HIT_SHIELD": (
        "【#37 連擊護盾（HIT! 盾 · 非轉珠）】（银盾叠加金字「HIT!」+ 次数）：需承受 N 次伤害段数（看队伍追打/直伤次数，非盘面 Combo），自动标为非转珠负样本防误报。"
    ),
    "ENC_034_COUNTER": (
        "【#34 敵人反擊傷害（白箭反傷盾 · 非轉珠）】（橙银裂盾 + 白色折线反弹箭头，无属性珠）：受到攻击时反击一定比例伤害，无特定转珠禁消属性；"
        "注意区别于带属性珠的「#10反 反首消反击盾」！本项自动标为非转珠负样本。"
    ),
    "ENC_047_RECOIL": (
        "【#47 反饋傷害（橙焰心 · 非轉珠）】（火焰爆裂爱心图标）：按造成伤害的一定比例反馈扣除召唤师生命力，不影响转珠条件；"
        "自动标为非转珠负样本。"
    ),
    "ENC_033_POISON": (
        "【#33 中毒（綠珠斜槓 · 非轉珠）】（白圈斜杠内绿毒泡）：我方每回合持续扣除一定比例生命力，不影响盘面转珠规则；"
        "自动标为非转珠负样本防误判成禁消木盾！"
    ),
    "ENC_056_STEALTH": (
        "【#56 隱身（白光眼/隱形 · 非轉珠）】（暗黑裂口亮白微光）：敌人处于隐身无法被选中/直伤状态，需挨打或靠破隐技解除；"
        "自动标为非转珠负样本。"
    ),
    "ENC_063_COUNTDOWN": (
        "【#63 終結倒數（紅眼骷髏 · 非轉珠）】（白骨红眼骷髅头 + 倒数回合）：倒数归零发动即死重击，不施加额外盘面解盾限制；"
        "自动标为非转珠负样本。"
    ),
    "ENC_085_IMMORTAL": (
        "【#85 即效永生 / 復活（金十字架 · 非轉珠）】（黑底金圈金色十字架）：敌人血量归零时保留 1 点生命或满血复活；"
        "自动标为非转珠负样本防误判成十字盾！"
    ),
    "ENC_095_DISPEL": (
        "【#95 附加消除 / 重置狀態（消附 · 非轉珠）】：进场或每回合消除我方所有附加效果并重置技能状态，不影响单回合转珠路径；"
        "自动标为非转珠负样本。"
    ),
    "ENC_017_KILL_ORDER": (
        "【#17 首殺盾（紅盾 1 · 非轉珠）】（暗红盾牌内白色数字 1）：须优先击杀或最后击杀指定顺序敌人，不改变盘面转珠规则；"
        "自动标为非转珠负样本。"
    ),
    "ENC_051_SKILL_RESET": (
        "【#51 / #76 / #77 技能重置 / 加 CD / 扣 EP（ACT 旋轉箭 · 非轉珠）】（蓝字 ACT / EP 叠加红圈箭头）：增加成员技能 CD 或扣除 EP，不改变盘面转珠；"
        "自动标为非转珠负样本。"
    ),
    "ENC_074_EP_COST": (
        "【#74 EP 代價（×2 EP · 非轉珠）】（棕框绿字「×2」+ 白字「EP」）：发动技能消耗额外 EP 倍率，不影响盘面转珠规则；"
        "自动标为非转珠负样本。"
    ),
    "ENC_024_HP_COST": (
        "【#24 / #50 / #94 開技扣血 / 能力點代價（50% 死神 · 非轉珠）】（红眼死神 50% 或烈焰肌肉剪影）：发动主动技能时扣除生命值或能力点，不影响盘面转珠；"
        "自动标为非转珠负样本。"
    ),
    "ENC_039_CHAOS_GAUGE": (
        "【#39 / #40 / #70 混沌 / 崩壞 / 鏽化值（惡魔骨徽 / 雙劍 · 非轉珠）】：敌人或场地累积混沌/崩坏/锈化槽，属于非转珠数值机制；"
        "自动标为非转珠负样本。"
    ),
    "ENC_043_CORRUPTION": (
        "【#43 腐化狀態（紫煙裂板 · 非轉珠）】（紫黑烟雾笼罩裂纹石板）：敌人附加腐化状态，削弱我方能力或造成持续负面影响；"
        "自动标为非转珠负样本。"
    ),
    "ENC_055_DEATH_BLAST": (
        "【#55 亡命爆擊（炸藥木桶 · 非轉珠）】（木桶印火苗图标）：敌人死亡时自爆造成巨额伤害，不影响当回合转珠规则；"
        "自动标为非转珠负样本。"
    ),
    "ENC_065_HP_CAP": (
        "【#65 囚錮生命上限（紅心框 · 非轉珠）】（暗红发光爱心方框）：锁定限制我方最大生命值上限，不影响盘面转珠规则；"
        "自动标为非转珠负样本。"
    ),
    "ENC_071_STONE_JAIL": (
        "【#71 石牢（封角色珠 · 非轉珠）】（白圈斜杠封锁人物剪影）：封印成员无法生成或使用角色符石，不影响盘面常规解盾；"
        "自动标为非转珠负样本。"
    ),
    "ENC_082_SPIRIT_SHIELD": (
        "【#82 靈罩 / #86 佑律（白框銀盾 · 非轉珠）】（亮白方框内银白光盾）：吸收/抵挡伤害的灵罩护盾或佑律减伤机制，不影响盘面转珠路径；"
        "自动标为非转珠负样本。"
    ),
    "ENC_083_PULSE_FLOW": (
        "【#83 脈流（彩虹頻譜 · 非轉珠）】（黑框内七彩音律波形频谱）：按脉流波形增幅或削弱敌人攻防的数值机制，不影响盘面转珠规则；"
        "自动标为非转珠负样本。"
    ),
    "ENC_084_STS_WEAK": (
        "【#84 我方效果欄狀態弱攻（金盾 STS · 非轉珠）】（金色金属盾印白字「STS」）：根据我方状态栏附加效果数量削减攻击力，高频出现但非转珠盾；"
        "自动标为非转珠负样本防误判成数字/属性盾！"
    ),
}


# Complete 116-item right-hand board/terrain/mechanic visual preview recipes
# for EVERY board-relevant (`not is_non_board_neg`) card in `ENEMY_ICON_UI_CATALOG`!
# Recipe formats:
#   ("REF", group, item_id)        -> directly renders existing verified studio board orb/terrain/race/mark
#   ("MINI_BOARD", preset_name)    -> renders crisp 112x112 studio-orb mini-board schematic
ENEMY_ICON_BOARD_PREVIEW_SPEC: dict[str, tuple[str, ...]] = {
    # --- Category 1: SHAPE_PUZZLE (10) ---
    "ICON_PUZZLE": ("REF", "OVERLAY", "PUZZLE"),
    "UI_PUZZLE_STRICT": ("MINI_BOARD", "PUZZLE_STRICT"),
    "UI_RACE_PUZZLE": ("MINI_BOARD", "PUZZLE_RACE"),
    "ICON_CROSS_SHIELD": ("MINI_BOARD", "SHAPE_CROSS"),
    "ICON_FORBID_CROSS": ("MINI_BOARD", "SHAPE_FORBID_CROSS"),
    "ICON_T_SHAPE": ("MINI_BOARD", "SHAPE_T"),
    "ICON_L_SHAPE": ("MINI_BOARD", "SHAPE_L"),
    "ICON_SQUARE_2X2": ("MINI_BOARD", "SHAPE_2X2"),
    "ICON_SQUARE_3X3": ("MINI_BOARD", "SHAPE_3X3"),
    "ICON_COLUMN_CLEAR": ("MINI_BOARD", "SHAPE_COL"),

    # --- Category 2: COMBO_ELEM (34) ---
    "ICON_MIN_COMBO": ("MINI_BOARD", "COMBO_MIN"),
    "ICON_EXACT_COMBO": ("MINI_BOARD", "COMBO_EXACT"),
    "UI_EXACT_COMBO_STAR": ("MINI_BOARD", "COMBO_EXACT_STAR"),
    "ICON_MAX_COMBO": ("MINI_BOARD", "COMBO_MAX"),
    "ENC_021_COMBO_SEAL": ("MINI_BOARD", "COMBO_SEAL"),
    "ICON_ODD_EVEN_COMBO": ("MINI_BOARD", "COMBO_ODDEVEN"),
    "ENC_018_FIRST_ELEM_COMBO": ("MINI_BOARD", "COMBO_ELEM_ONLY"),
    "ICON_EQUAL_COMBO": ("MINI_BOARD", "COMBO_EQUAL"),
    "ICON_WAVE1_KIND": ("MINI_BOARD", "WAVE1_SAME"),
    "ENC_058_DISTINCT_KIND": ("MINI_BOARD", "WAVE1_DISTINCT"),
    "UI_WAVE1_SAME_DOUBLE_Q": ("MINI_BOARD", "WAVE1_KIND_N"),
    "ENC_088_WAVE2_COMBO": ("MINI_BOARD", "WAVE2_CASCADE"),
    "ICON_NO_CASCADE": ("MINI_BOARD", "NO_CASCADE"),
    "ENC_081_COLD_QI": ("MINI_BOARD", "COLD_QI"),
    "ENC_004_TWO_ELEM": ("MINI_BOARD", "ELEM_2"),
    "ICON_THREE_ELEMENTS": ("MINI_BOARD", "ELEM_3"),
    "ENC_006_FOUR_ELEM": ("MINI_BOARD", "ELEM_4"),
    "ICON_FIVE_ELEMENTS": ("MINI_BOARD", "ELEM_5"),
    "UI_SIX_ELEMENTS": ("MINI_BOARD", "ELEM_6"),
    "ICON_FULL_BOARD_CLEAR": ("MINI_BOARD", "FULL_BOARD_ALL"),
    "ICON_CLEAR_ALL_ELEMENT": ("MINI_BOARD", "CLEAR_ALL_ELEM"),
    "UI_CLEAR_ALL_FRAME": ("MINI_BOARD", "CLEAR_ALL_ELEM"),
    "UI_CLEAR_ALL_VORTEX": ("MINI_BOARD", "CLEAR_ALL_ELEM"),
    "ICON_DIGITAL_COUNT": ("MINI_BOARD", "DIGITAL_NUM"),
    "ICON_MAX_ELEM_ORBS": ("MINI_BOARD", "MAX_ORBS"),
    "ICON_ORB_GROUP_SIZE": ("MINI_BOARD", "GROUP_SIZE"),
    "ICON_ELEM_BURST": ("MINI_BOARD", "ELEM_BURST"),
    "ENC_064_COND_DRAIN": ("MINI_BOARD", "COND_DRAIN"),
    "ENC_079_TEMP_CRITICAL": ("MINI_BOARD", "TEMP_CRIT"),
    "ENC_089_ICE_BURST": ("MINI_BOARD", "BURST_ICE"),
    "ENC_090_FLAME_BURST": ("MINI_BOARD", "BURST_FLAME"),
    "ENC_091_WIND_BURST": ("MINI_BOARD", "BURST_WIND"),
    "ENC_092_HOLY_BURST": ("MINI_BOARD", "BURST_HOLY"),
    "ENC_093_ABYSS_BURST": ("MINI_BOARD", "BURST_ABYSS"),

    # --- Category 3: PROT_RACE_FORBID (20) ---
    "ICON_ENCHANTED_BREAKTHROUGH": ("REF", "VARIANT", "ENCHANTED"),
    "UI_ENCHANTED_ORB_SHIELD": ("REF", "VARIANT", "ENCHANTED"),
    "ICON_ORB_PROTECTION": ("REF", "HAZARD", "BLESSED_SHIELD"),
    "UI_ORB_PROT_SILVER": ("REF", "HAZARD", "BLESSED_SHIELD"),
    "ICON_ANTI_FIRST_WAVE": ("MINI_BOARD", "ANTI_FIRST_PURE"),
    "UI_ANTI_FIRST_COUNTER": ("MINI_BOARD", "ANTI_FIRST_COUNTER"),
    "UI_ANTI_FW_BROKEN_SHIELD": ("MINI_BOARD", "ANTI_FIRST_PURE"),
    "ENC_046_COMBO_NULLIFY": ("MINI_BOARD", "COMBO_NULLIFY"),
    "ICON_FORBID_ALL": ("MINI_BOARD", "FORBID_ALL"),
    "ENC_062_RECOVERY_REVERSAL": ("MINI_BOARD", "RECOVERY_REV"),
    "ICON_UNMATCHABLE": ("REF", "HAZARD", "UNMATCHABLE"),
    "ICON_WEAKENED_FORBID": ("REF", "VARIANT", "WEAKENED"),
    "RACE_SHIELD_GOD": ("REF", "RACE", "GOD"),
    "RACE_SHIELD_DEMON": ("REF", "RACE", "DEMON"),
    "RACE_SHIELD_HUMAN": ("REF", "RACE", "HUMAN"),
    "RACE_SHIELD_BEAST": ("REF", "RACE", "BEAST"),
    "RACE_SHIELD_DRAGON": ("REF", "RACE", "DRAGON"),
    "RACE_SHIELD_ELF": ("REF", "RACE", "ELF"),
    "RACE_SHIELD_MACHINA": ("REF", "RACE", "MACHINA"),
    "ICON_RACE_SHIELD": ("MINI_BOARD", "RACE_MULTI"),

    # --- Category 4: TERRAIN_STEP (23) ---
    "ICON_TRAFFIC_LIGHT": ("REF", "OVERLAY", "TRAFFIC_LIGHT_MARKER"),
    "ENC_029_FLAME_END": ("REF", "OVERLAY", "FLAME_TERRAIN"),
    "ICON_STARTING_BUOY": ("REF", "OVERLAY", "BOARD_STARTING_BUOY"),
    "ICON_CHAR_ORB_TERRAIN": ("REF", "OVERLAY", "CHAR_ORB_TERRAIN"),
    "ENC_078_CHAR_ORB_PASS": ("REF", "OVERLAY", "CHAR_ORB_TERRAIN"),
    "ICON_STEP_LIMIT": ("MINI_BOARD", "STEP_LE"),
    "ENC_060_STEP_RANGE": ("MINI_BOARD", "STEP_EQ"),
    "ENC_052_STEP_HURT": ("MINI_BOARD", "STEP_HURT"),
    "ICON_BURNING_TRAIL": ("REF", "OVERLAY", "BURNING_TILE"),
    "UI_BURNING_TRAIL_LAVA": ("REF", "OVERLAY", "BURNING_TILE"),
    "ICON_CORROSION_TRAIL": ("REF", "OVERLAY", "STICKY_CORROSION"),
    "ENC_027_MIASMA": ("REF", "OVERLAY", "MIASMA"),
    "ENC_028_SCORCHING": ("REF", "OVERLAY", "SCORCHING_TILE"),
    "ENC_031_BLOODBATH": ("REF", "OVERLAY", "END_FORBIDDEN_BLOODBATH"),
    "ENC_032_BLACK_HOLE": ("REF", "OVERLAY", "BLACK_HOLE"),
    "ENC_035_SHATTERED": ("REF", "OVERLAY", "SHATTERED"),
    "ENC_036_STORM": ("REF", "OVERLAY", "STORM"),
    "ENC_041_LIGHT_PRISON": ("REF", "OVERLAY", "LIGHT_PRISON"),
    "ENC_044_BARRIER": ("REF", "OVERLAY", "BARRIER_TERRAIN"),
    "ENC_053_TIME_REDUCE": ("REF", "OVERLAY", "TIME_REDUCE_TERRAIN"),
    "ENC_059_PURGATORY": ("REF", "HAZARD", "PURGATORY_FIRE"),
    "ENC_080_MUD_SWAMP": ("REF", "OVERLAY", "MUD_SWAMP"),
    "ICON_TERRAIN_HAZARD_HINT": ("MINI_BOARD", "TERRAIN_COMBO"),

    # --- Category 5: ORB_MARK (29) ---
    "ICON_VOID_MARK": ("REF", "MARK", "VOID_MARK"),
    "ENC_019_POWER_MARK": ("REF", "MARK", "POWER_MARK"),
    "ENC_068_YIN_QI": ("REF", "MARK", "GAZE"),
    "UI_MARK_GAZE": ("REF", "MARK", "GAZE"),
    "ENC_069_YANG_QI": ("REF", "MARK", "CHASE"),
    "UI_MARK_CHASE": ("REF", "MARK", "CHASE"),
    "ENC_072_THUNDER_QI": ("REF", "MARK", "WEATHER_OMEN"),
    "UI_MARK_WEATHER": ("REF", "MARK", "WEATHER_OMEN"),
    "ENC_073_FLAME_QI": ("REF", "MARK", "SCORCH_MARK"),
    "UI_MARK_SCORCH": ("REF", "MARK", "SCORCH_MARK"),
    "ICON_MONOCHROME_DISGUISE": ("REF", "HAZARD", "BLACK_WHITE"),
    "ENC_049_DISGUISE": ("MINI_BOARD", "DISGUISE_FAKE"),
    "UI_QUESTION_ORB_HINT": ("REF", "ELEMENT", "HIDDEN"),
    "ENC_038_SPOTLIGHT": ("MINI_BOARD", "SPOTLIGHT_DARK"),
    "ICON_ELECTRIFIED_HINT": ("REF", "HAZARD", "ELECTRIFIED"),
    "UI_FROZEN_HINT": ("REF", "HAZARD", "FROZEN"),
    "ICON_FROZEN_PETRIFIED_HINT": ("REF", "HAZARD", "PETRIFIED"),
    "UI_COAGULATED_HINT": ("REF", "HAZARD", "COAGULATED"),
    "ICON_WEATHERED_BOMB_HINT": ("REF", "HAZARD", "WEATHERED"),
    "UI_BOMB_HINT": ("REF", "HAZARD", "BOMB"),
    "UI_BLOOD_LOCK_HINT": ("REF", "HAZARD", "BLOOD_DRAIN_LOCKED"),
    "UI_LOCKED_ORB_SHIELD": ("REF", "HAZARD", "BLOOD_DRAIN_LOCKED"),
    "UI_THORN_HINT": ("REF", "HAZARD", "THORN"),
    "ICON_LUMINOUS": ("REF", "HAZARD", "LUMINOUS"),
    "UI_MUSIC_ORB_HINT": ("REF", "HAZARD", "MUSIC_ORB"),
    "UI_FOAM_ORB_HINT": ("REF", "HAZARD", "FOAM"),
    "UI_EVIL_ORB_HINT": ("REF", "HAZARD", "EVIL_ENERGY"),
    "UI_MAGIC_ORB_HINT": ("REF", "HAZARD", "MAGIC_ORB"),
    "UI_BLOOD_THORN_HINT": ("REF", "HAZARD", "BLOOD_THORN"),
}
