"""
Authoritative 128-Item Tower of Saviors Enemy Skill Hover Descriptions &
99-Item Board/Terrain/Mechanic Preview Recipes for `ml.tools.v3_annotator`.

Strict coverage guarantee (verified by `test_v3_annotator.py`):
  - Every `ui_id` in `ENEMY_ICON_UI_CATALOG` (all 128 items: 102 board-relevant + 26 `NON_BOARD`)
    has a dedicated, audited Chinese rule description in `ENEMY_ICON_TIPS_ZH` (0 generic placeholders).
  - Every `ui_id` with `has_board_preview=True` (all 99 items) has a dedicated right-hand
    board/terrain/mechanic visual preview recipe in `ENEMY_ICON_BOARD_PREVIEW_SPEC`.
  - The 3 pure-HUD numeric board items (`UI_WAVE1_SAME_DOUBLE_Q`, `UI_WAVE1_THREE_Q_ORBS`,
    `ENC_064_COND_DRAIN`) and all 26 `NON_BOARD` items intentionally omit right-hand board previews.
"""

from __future__ import annotations

ENEMY_ICON_TIPS_ZH: dict[str, str] = {
    # =========================================================================
    # Category 1: SHAPE_PUZZLE (拼图 · 形状 · 4 项)
    # =========================================================================
    "ICON_PUZZLE": (
        "【#01 指定形狀拼圖盾（含普通 / 嚴格限框 / 強化 / 種族拼圖）】（灰褐凹凸拼图块 ICON051 / 种族拼图 ICON444~450）："
        "盘面浮现金/银拼图框，须消除指定颜色或种族的连通符石完全填满框内；普通拼图允许框外连结同色珠，严格拼图严禁框外连结。"
        "标定时按实际盾面组合勾选【属性色】【种族】【严格限形(S)】【强化限定(E)】。"
    ),
    "ICON_CROSS_SHIELD": (
        "【#14 十字限盾（限 5 珠）】（3×3 网格内 5 颗发光十字珠，无损主图 ICON868，含五色变体 ICON986~990）："
        "须在首批以恰好 5 粒符石组成「十字形（中心+上下左右，不可额外粘连同色珠）」消除指定属性符石才能破盾；"
        "勾选对应属性色，多组十字盾请同步填入数字组数。"
    ),
    "ICON_T_SHAPE": (
        "【#15 T 字限盾（限 5 珠）】（3×3 网格内 5 颗发光 T 字珠，无损主图 ICON1307，含五色变体 ICON1308~1312）："
        "须在首批以恰好 5 粒符石组成「T 字形（横 3 + 中竖 2，四向旋转皆可，不可额外粘连同色珠）」消除指定属性符石才能破盾；"
        "勾选对应属性色，多组 T 盾请同步填入数字组数。"
    ),
    "ICON_L_SHAPE": (
        "【#16 L 字限盾（限 5 珠）】（3×3 网格内 5 颗发光 L 字珠，无损主图 ICON1301，含五色变体 ICON1302~1306）："
        "须在首批以恰好 5 粒符石组成「L 字形（3×3 拐角 5 粒，旋转/镜像皆可，不可额外粘连同色珠）」消除指定属性符石才能破盾；"
        "勾选对应属性色，多组 L 盾请同步填入数字组数。"
    ),

    # =========================================================================
    # Category 2: COMBO_ELEM (连击 · 粒数 · 多属 · 30 项)
    # =========================================================================
    "ICON_MIN_COMBO": (
        "【最低連擊盾（總計 ≥N COM）】（黑底白字「≥N」+ 金色 COM，无损 ICON103~106 等，涵盖 ≥1..≥500 COM）："
        "本回合总连击数（含首批与次批天降）须达到 N Combo 或以上才能对敌人造成有效伤害；请在下方填入数字 N（自动预设 ≥ COM）。"
    ),
    "UI_MIN_FIRST_COMBO": (
        "【首消最低連擊盾（銀環五芒星 ≥N COM）】（银白圆环五芒星 + 数字，无损原图族 ICON737~746，涵盖首消 ≥1..≥10 COM）："
        "仅计算「首批消除」的连击数须达到 N Combo 或以上（次批天降不计入！）；已自动预设严格首消与 ≥ COM，请填入目标数字 N。"
    ),
    "ICON_EXACT_COMBO": (
        "【#08 固定連擊盾（銀環星芒 =N COM）】（银/金星芒圆环 + 黄色数字，无损主图 ICON069，完整涵盖 ICON064~069 / 294~297 / 1195~1197 / 1084~1087）："
        "通常要求「首批消除（或总计）」恰好达成 N Combo（多 1C 或少 1C 皆伤害归 1，部分变体带反击）；请填入精确数字 N（自动预设 = COM）。"
    ),
    "ICON_MAX_COMBO": (
        "【連擊上限盾（總計 ≤N COM）】（黑底红字「≤N」+ 橙色 COM，无损主图 ICON147，完整涵盖 ≤1..≤20 COM 全部 27 枚原图）："
        "本回合总连击数（含天降！）不可超过 N Combo，超出则伤害变为 1（部分变体附带反击）；请填入上限数字 N（自动预设 ≤ COM）。"
    ),
    "ENC_021_COMBO_SEAL": (
        "【#21 指定連擊法印（環繞銀章）】（银白雕花圆形法印章，无损 ICON1472）：敌人身旁环绕 N 枚发光银章指示本回合须「首批恰好消除 N Combo」，"
        "未达成则无法发动攻击且敌人额外反击；与 #46 符石连击零化不同，有数字请填 =N COM，底层归属 ICON_EXACT_COMBO。"
    ),
    "ENC_018_FIRST_ELEM_COMBO": (
        "【#18 首消屬性組數盾（不含心）】（五色圆环叠加「≥N」数字，无损主图 ICON715，涵盖 ICON714~720 ≥4..≥10 与 ICON1398~1407 ≥11..≥20）："
        "仅计算「首批消除」的水/火/木/光/暗五属性连击组数须 ≥N（同色分多组均计入，但消除心符石不计入！）；请填入数字 N，底层归属 ICON_MIN_COMBO。"
    ),
    "ICON_EQUAL_COMBO": (
        "【#09 連擊相等盾（首消同組數）】（多色符石簇 + COM，无损主图 ICON371，涵盖含心在内的全部 43 枚 2~6 色原图）："
        "严格仅看「首批消除」：图标指定的各属性（可含心珠）连击组数必须完全相等且 ≥1（未指定的其他属性可自由消除），否则伤害变为 1；请勾选图标上的对应属性。"
    ),
    "ICON_WAVE1_KIND": (
        "【#57 首消相同種類盾（多色法印×）】（多色符石叠加白「×」，无损 ICON626）："
        "仅能首批消除「同 1 种属性」符石（心符石常作百搭或不限，依关卡环绕法印数决定目标组数 N），严禁同时首批消除多种不同属性；有数字时填 =N COM。"
    ),
    "ENC_058_DISTINCT_KIND": (
        "【#58 首消不同種類盾（同色法印×）】（同色双珠叠加白「×」，无损 ICON625，含 ICON774/775 变体）："
        "首批消除的每种属性最多只能消出 1 组（不可同属性首批消出 2 组以上，心珠可作补充视关卡法印数定 N）；有数字时填 =N COM，底层归属 ICON_WAVE1_KIND。"
    ),
    "UI_WAVE1_SAME_DOUBLE_Q": (
        "【首消指定符石盾（2 種各 N 粒 · 雙?）】（暗灰双问号圆珠「? ?」，无损 ICON1685 / SKI1685）："
        "纯 HUD 数值条件盾（无版面特殊珠变化）：要求首批恰好消除 2 种指定属性符石各 N 粒（例如首批消 15 水 + 15 火）；"
        "请勾选对应 2 色属性并填入单色粒数 N（单位 NUM），底层归属 ICON_DIGITAL_COUNT。"
    ),
    "UI_WAVE1_THREE_Q_ORBS": (
        "【首消指定符石盾（3 種各 N 粒 · 三?）】（暗灰三问号圆珠「? ? ?」，无损 ICON1686 / SKI1686）："
        "纯 HUD 数值条件盾（无版面特殊珠变化）：要求首批恰好消除 3 种指定属性符石各 N 粒（例如首批消 10 水 + 10 火 + 10 木）；"
        "请勾选对应 3 色属性并填入单色粒数 N（单位 NUM），底层归属 ICON_DIGITAL_COUNT。"
    ),
    "ENC_088_WAVE2_COMBO": (
        "【#88 次批消除盾（第 2 批天降 =N / ≥N）】（三块下落裂石，无损主图 ICON1365，完整涵盖带数字变体 ICON646~651 =1..6 与 ICON652~657 ≥1..≥6）："
        "仅计算「第 2 批（首消后首次叠珠/天降）」的连击数须达成恰好 =N 或 ≥N（首批与第 3 批以后不计入！）；请按实机数字填入 =N 或 ≥N COM，底层归属 ICON_MIN_COMBO。"
    ),
    "ICON_NO_CASCADE": (
        "【#66 只能消除首批（禁天降）】（下落符石叠加醒目红「✕」，无损 ICON1378）："
        "消除首批符石后，不论盘面原有落珠或上方天降新珠均无法产生任何次批连击（强制仅 1 批结算）；无需勾选属性和数字。"
    ),
    "ENC_081_COLD_QI": (
        "【#81 寒之氣（層數光環 · 禁天降）】（三柱幽蓝冰晶，无损 ICON1549）："
        "敌人身上存在寒之气（≥0 层）期间生效 3 条规则：①符石不能被转化/引爆/移除；②不能额外增加符石；③只能消除首批符石（等效禁天降）；层数归 0 时回合末消失。"
        "如有层数数字请填入，底层归属 ICON_NO_CASCADE。"
    ),
    "ENC_004_TWO_ELEM": (
        "【#04 二屬同消盾】（银铜盾内嵌 2 颗不同色符石，无损主图 ICON093，含强化/发光变体 ICON454 / 189 / 847）："
        "本回合必须同时消除图标指定的 2 种属性符石（含天降累计）方可造成有效伤害；请多选对应 2 种属性（默认数值 2；带星芒勾选强化），底层归属 ICON_THREE_ELEMENTS。"
    ),
    "ICON_THREE_ELEMENTS": (
        "【#05 三屬同消盾】（银铜盾内嵌 3 颗发光属性符石，无损主图 ICON092，含强化/发光变体 ICON455 / 191 / 848~854）："
        "本回合必须同时消除图标指定的 3 种（或任意 3 种）属性符石（含天降累计）方可造成有效伤害；请多选对应属性色（默认数值 3；带星芒勾选强化）。"
    ),
    "ENC_006_FOUR_ELEM": (
        "【#06 四屬同消盾】（银铜盾内嵌 4 颗属性符石，无损主图 ICON187，含强化变体 ICON456 / 192 水火木光强化）："
        "本回合必须同时消除图标指定的 4 种属性符石（含天降累计）方可造成有效伤害；请多选对应属性色（默认数值 4），底层归属 ICON_THREE_ELEMENTS。"
    ),
    "ICON_FIVE_ELEMENTS": (
        "【#07 五屬同消盾（5 色盾 / 五色環）】（银/金盾内嵌水火木光暗 5 颗符石或五色环，无损主图 ICON094，完整涵盖 ICON190 / 199 / 569 / 086）："
        "本回合必须同时消除水、火、木、光、暗全部 5 种属性符石（已自动预设五属）；若图标带强化星芒请同步勾选「强化限定(E)」。"
    ),
    "ICON_FULL_BOARD_CLEAR": (
        "【#11 全版消除盾（30 珠全清 ALL）】（多色符石叠加亮白「ALL」，无损 ICON615 / SKI615 / SI480）："
        "必须仅靠「首批消除（不含天降）」将版面上全部 30 粒（或 48 粒）符石一次性完全清空 0 残留才能破盾；无需勾选单属性。"
    ),
    "ICON_CLEAR_ALL_ELEMENT": (
        "【#12 全消盾（首消全某屬 ?+ALL 版）】（暗灰框问号/单珠叠加「ALL」，无损主图 ICON797，涵盖五色 ICON797~801，切勿混入红叉禁全消 ICON1626~1628）："
        "必须「首批消除」版面上所有指定属性符石（首批结算后场上不可残留 1 粒该色珠）方可破盾；请务必勾选对应属性色（灰框单属纹章/心珠请选下方 #12框）。"
    ),
    "UI_CLEAR_ALL_FRAME": (
        "【#12框 全消盾（灰框紋章 / 心珠 · 現代實機版）】（暗灰方框内五属纯纹章 ICON072 水 / 071 火 / 073 木 / 070 光 / 074 暗 [副本 1190~1194] 或满格心珠 ICON116）："
        "实机最高频的「首消全水/火/木/光/暗/心盾」，要求首批 0 残留消除全部该色符石；请务必勾选对应属性色！（避坑：带四角金爪的 046~050/145 为旧单次符石盾、776~781 为复制转属，均非本项）。"
    ),
    "ICON_DIGITAL_COUNT": (
        "【#13 首消粒數盾（NUM 銅盾）】（红铜盾印白字「NUM」+ 数字，无损 ICON1427）："
        "严格仅计算「首批消除」的全体符石总粒数（不区分属性色！与 #67 单属累积星芒盾区分）须恰好等于（或 ≥/≤）目标粒数 N 才能破盾；请填入数字 N（预设 = NUM）。"
    ),
    "ICON_ELEM_BURST": (
        "【#67 累積符石盾（八角星芒 N 粒）】（各色八角星芒符石 + 数字，无损主图 ICON1259，完整涵盖 8 枚星芒 ICON1255~1259 / 1495 / 1502 心 / 1503 空心，严禁混入刺血红牙 ICON1505~1510）："
        "须在单回合或跨回合累计消除 N 粒指定属性符石方可击破护盾；请勾选对应属性色并填入剩余粒数 N。"
    ),
    "ENC_064_COND_DRAIN": (
        "【#64 凝護（條件自殘扣血）】（黑底弯白镰刃 + 百分比，无损主图 ICON1326，完整涵盖 9 枚镰刃 ICON1320~1328：1/2/5/10/20/25/50/100% 及裸镰）："
        "纯 HUD 机制（无版面特殊珠变化）：敌人常规受击伤害归 0，须达成指定消珠/连击条件触发凝护扣除敌人固定百分比生命力；按需勾选属性与百分比数字（PCT），底层归属 ICON_ELEM_BURST。"
    ),
    "ENC_079_TEMP_CRITICAL": (
        "【#79 溫律臨界（溫度計溫差盾）】（蓝底白色温度计，无损 ICON1083）："
        "场景双属温度计机制：仅计算「首批消除」，消除升温属性（常为火）升温、消除降温属性（常为水）降温，须使回合结束温度落在目标临界区间（如 ±0 或指定温差），否则全队攻击归 0；"
        "无需单选属性，有临界数可填入数字，底层归属 ICON_DIGITAL_COUNT。"
    ),
    "ENC_089_ICE_BURST": (
        "【#89 冰魄暴劫（消木避水 · 死亡自爆 %）】（蓝色冰锥雨，无损 ICON1619）："
        "敌人死亡后按当前百分比对召唤师发动自爆扣血；首批每消除指定木符石降低自爆 %、首批消除水符石则增加自爆 %（请尽量消木避水）；"
        "有百分比数值请填入（单位 PCT），底层归属 ICON_ELEM_BURST。"
    ),
    "ENC_090_FLAME_BURST": (
        "【#90 熔焰焚爆（消水避火 · 死亡自爆 %）】（炽热金色火球漩涡，无损 ICON1620）："
        "敌人死亡后按当前百分比对召唤师发动自爆扣血；首批每消除水符石降低自爆 %、首批消除火符石则增加自爆 %（请尽量消水避火）；"
        "有百分比数值请填入（单位 PCT），底层归属 ICON_ELEM_BURST。"
    ),
    "ENC_091_WIND_BURST": (
        "【#91 風刃蔓藤（消火避木 · 死亡自爆 %）】（翠绿风刃旋风，无损 ICON1621）："
        "敌人死亡后按当前百分比对召唤师发动自爆扣血；首批每消除火符石降低自爆 %、首批消除木符石则增加自爆 %（请尽量消火避木）；"
        "有百分比数值请填入（单位 PCT），底层归属 ICON_ELEM_BURST。"
    ),
    "ENC_092_HOLY_BURST": (
        "【#92 聖劍裁決（消暗避光 · 死亡自爆 %）】（金色交叉圣剑光芒，无损 ICON1622）："
        "敌人死亡后按当前百分比对召唤师发动自爆扣血；首批每消除暗符石降低自爆 %、首批消除光符石则增加自爆 %（请尽量消暗避光）；"
        "有百分比数值请填入（单位 PCT），底层归属 ICON_ELEM_BURST。"
    ),
    "ENC_093_ABYSS_BURST": (
        "【#93 深淵滅襲（消光避暗 · 死亡自爆 %）】（紫黑深渊漩涡，无损 ICON1623）："
        "敌人死亡后按当前百分比对召唤师发动自爆扣血；首批每消除光符石降低自爆 %、首批消除暗符石则增加自爆 %（请尽量消光避暗）；"
        "有百分比数值请填入（单位 PCT），底层归属 ICON_ELEM_BURST。"
    ),

    # =========================================================================
    # Category 3: PROT_RACE_FORBID (强化 · 加护 · 7大种族 · 禁消 · 17 项)
    # =========================================================================
    "ICON_ENCHANTED_BREAKTHROUGH": (
        "【#03 強化突破盾（五芒星盾）】（银绿盾内发光五芒星，无损 ICON087，严禁混入风化金裂石 ICON151）："
        "各属性独立判定：发动攻击的成员必须消除对应属性的「强化符石（+）」才能对该敌人造成正常伤害，否则该属性伤害变为 1；已自动勾选「强化限定(E)」，无需单选属性色。"
    ),
    "ICON_ORB_PROTECTION": (
        "【珠#06 符石加護（青白十字盾）】（青白发光十字金属盾，无损 ICON721 / SKI721，严禁混入虚之印记 ICON468 或深蓝防御盾 ICON143）："
        "版面受加护的符石包裹发光银白大盾牌，不可被引爆、移除或直接转化；对应敌技常要求回合结束盘面保留 ≥1 粒加护珠（切忌消光！）。可按需勾选属性色。"
    ),
    "ICON_ANTI_FIRST_WAVE": (
        "【#10 反首消盾（無箭頭 · 純減傷）】（银铜盾 + 属性珠、无白色反弹箭头，无损全 6 色族 ICON1465~1470）："
        "【#10 四象限①】首批消除指定属性符石时，敌人承受伤害变为 1（不触发反击；次批天降消除该色则正常有效！）；请务必勾选盾内属性色。"
    ),
    "UI_ANTI_FIRST_COUNTER": (
        "【#10反 反首消反擊盾（帶白色 <↘ 反彈箭頭）】（银铜盾/金涡盾 + 属性珠 + 白色折线反弹箭头，无损 12 枚全族 ICON418~423 纯反击 + ICON1654~1659 化血反击）："
        "【#10 四象限②④】首批消除指定属性符石时，敌人伤害归 1（银盾）或吸伤回血（金涡），并向召唤师发动自身攻击力 100%/200% 反击！次批天降消除有效；请务必勾选属性色。"
    ),
    "UI_ANTI_FW_BROKEN_SHIELD": (
        "【#10化 反首消·化血盾（金旋渦無箭頭）】（金色旋转旋涡盾 + 属性珠、无反弹箭头，无损 6 色族 ICON1648~1653 + 通用 ICON402）："
        "【#10 四象限③】首批消除指定属性符石时，全队攻击转化为敌人回复生命力（化血吸伤、无反击伤害；次批天降消除有效）；请勾选属性色，底层归属 ICON_ANTI_FIRST_WAVE。"
    ),
    "ENC_046_COMBO_NULLIFY": (
        "【#46 符石連擊零化】（紫红/各色符文圆盾，无损 6 色全族 ICON827~832）："
        "首批消除指定属性符石时，该回合全队攻击力变为 0（并非仅 Combo 归 0！），且敌人额外按首批消除该色组数发动相应次数追打；次批天降消除有效！请勾选对应属性色，底层归属 ICON_ANTI_FIRST_WAVE。"
    ),
    "ENC_062_RECOVERY_REVERSAL": (
        "【#62 回復顛倒（消心反傷）】（粉红爱心底 + 白色双循环箭头 + 白色十字，无损主图 ICON533 + 变体 ICON1130）："
        "消除心符石（或兼具心符石效果的珠子）时，回复量反转为扣除我方生命值（无视回复力倍率；不影响主动技直接补血）；已自动预设[心]，底层归属 ICON_FORBID_ALL。"
    ),
    "ICON_UNMATCHABLE": (
        "【#23 符石禁咒（無法消除 · 單色斜槓圓）】（白/红边斜杠禁止圆环，无损全族：单色 12 枚 ICON111 / 107~110 / 021 / 1028~1033 + 通用 ICON597）："
        "受禁咒属性符石表面覆盖红圈「⊘」，物理上即使 3 颗相连也无法消除（同时涵盖绝对禁消单色斜杠标）；请务必勾选对应属性色！"
    ),
    "ICON_WEAKENED_FORBID": (
        "【珠#07 弱化符石 / 弱化鎖定】（暗淡属性珠 + 枯萎纹，无损 6 色全族 ICON268 / 263~267，严禁混入复制转属 ICON776~781）："
        "版面出现弱化符石（-），每消除 1 粒弱化符石都会削减全队攻击力（注意：发动龙刻脉动消珠同样计为消除弱化珠！），请尽量避消；可勾选指定属性色。"
    ),
    "RACE_SHIELD_GOD": (
        "【神族符石盾（必消 · 銀圓章）】（银边圆章内【圣光圆球+四射星芒法轮】，唯一无损 ICON413 / SKI413）："
        "必须消除带神族圆章的符石才能对敌人造成有效伤害！三图区分：ICON413=必消神族珠、ICON1491(彩虹盾)=避消神族珠、ICON140=非神族外防御(非转珠)。已预设 GOD。"
    ),
    "RACE_SHIELD_DEMON": (
        "【魔族符石盾（必消 · 銀圓章）】（银边圆章内【三叉魔戟】，唯一无损 ICON410 / SKI410）："
        "必须消除带魔族圆章的符石才能对敌人造成有效伤害！三图区分：ICON410=必消魔族珠、ICON1489(彩虹盾)=避消魔族珠、ICON142=非魔族外防御(非转珠)。已预设 DEMON。"
    ),
    "RACE_SHIELD_HUMAN": (
        "【人類符石盾（必消 · 銀圓章）】（银边圆章内【人类侧脸头像】，唯一无损 ICON414 / SKI414）："
        "必须消除带人类圆章的符石才能对敌人造成有效伤害！三图区分：ICON414=必消人类珠、ICON1493(彩虹盾)=避消人类珠、ICON139=非人类外防御(非转珠)。已预设 HUMAN。"
    ),
    "RACE_SHIELD_BEAST": (
        "【獸族符石盾（必消 · 銀圓章）】（银边圆章内【四趾野兽爪印】，唯一无损 ICON416 / SKI416）："
        "必须消除带兽族圆章的符石才能对敌人造成有效伤害！三图区分：ICON416=必消兽族珠、ICON1490(彩虹盾)=避消兽族珠、ICON138=非兽族外防御(非转珠)。已预设 BEAST。"
    ),
    "RACE_SHIELD_DRAGON": (
        "【龍族符石盾（必消 · 銀圓章）】（银边圆章内【巨龙侧首与龙角】，唯一无损 ICON411 / SKI411）："
        "必须消除带龙族圆章的符石才能对敌人造成有效伤害！三图区分：ICON411=必消龙族珠、ICON1494(彩虹盾)=避消龙族珠、ICON141=非龙族外防御(非转珠)。已预设 DRAGON。"
    ),
    "RACE_SHIELD_ELF": (
        "【妖精符石盾（必消 · 銀圓章）】（银边圆章内【蝴蝶双翅】，唯一无损 ICON412 / SKI412）："
        "必须消除带妖精圆章的符石才能对敌人造成有效伤害！三图区分：ICON412=必消妖精珠、ICON1492(彩虹盾)=避消妖精珠、ICON137=非妖精外防御(非转珠)。已预设 ELF。"
    ),
    "RACE_SHIELD_MACHINA": (
        "【機械族符石盾（必消 · 銀圓章）】（银边圆章内【六角螺丝/螺栓】，唯一无损 ICON415 / SKI415）："
        "必须消除带机械族圆章的符石才能对敌人造成有效伤害！三图区分：ICON415=必消机械珠、ICON1488(彩虹盾)=避消机械珠、ICON747=非机械外防御(非转珠)。已预设 MACHINA。"
    ),
    "UI_FORBID_RACE_ORB": (
        "【消種族符石弱攻（避消 · 金彩虹盾）】（金铜彩虹盾内嵌 7 族纹章，无损全 7 族 ICON1488 机 / 1489 魔 / 1490 兽 / 1491 神 / 1492 妖 / 1493 人 / 1494 龙）："
        "与上方银圆章 180° 相反！本回合一旦消除对应种族符石，全队攻击力大幅削减至 10% 或 0%（必须严格避消该种族符石！）；请在下方种族栏点选对应种族，底层隔离归属 ICON_FORBID_ALL。"
    ),

    # =========================================================================
    # Category 4: TERRAIN_STEP (地形 · 起结 · 步数 · 浮标 · 23 项)
    # =========================================================================
    "ICON_TRAFFIC_LIGHT": (
        "【#30 起結有序（紅綠燈漩渦盾）】（暗底金白旋转漩涡，无损 ICON153）："
        "版面出现绿色起点漩涡(GO)与/或红色终点漩涡(STOP)，必须从绿格起手并在红格停手；否则①全队攻击力变为 0、②完全无法回复生命力！无需勾选属性和数字。"
    ),
    "ENC_029_FLAME_END": (
        "【#29 火焰地形（指定停手終點）】（红圈旋转火纹徽章，无损 ICON465 / SKI465）："
        "版面指定格出现粉红火焰漩涡，必须在火焰格结束转珠（物理规则同红灯终点，非触碰扣血！）；若未在火焰格停手，每个攻击击中敌人的成员均会受到反伤；底层归属 ICON_TRAFFIC_LIGHT。"
    ),
    "ICON_STARTING_BUOY": (
        "【#87 起動浮標盾】（青绿宝石金黄菱形浮标，无损 ICON811）："
        "队伍头像栏（或盘面单格）亮起发光金色菱形起动浮标，必须从该浮标位置起手移动符石（触发角色珠下拉）才能破盾；无属性色修饰（指定属性起手请选下方「手起」ICON750~755）。"
    ),
    "UI_ELEM_START_ORB": (
        "【指定屬性符石起手盾（金手指標）】（属性珠 + 金色指向手指，无损全 6 色族 ICON750 水 / 751 火 / 752 木 / 753 光 / 754 暗 / 755 心）："
        "必须从版面上任意一颗指定属性的符石起手开始移动（无队伍头像菱形浮标）；请务必勾选对应的起手属性色，底层归属 ICON_STARTING_BUOY。"
    ),
    "ICON_CHAR_ORB_TERRAIN": (
        "【#54 角色符石地形盾（指定停入）】（金光背景黑色小人轮廓，唯一无损 ICON667 / SKI667，切勿混入 #78 的 ICON1511）："
        "版面出现亮金色角色地形框，转珠结束时必须将对应成员的角色符石停放在金框内，该成员才能正常攻击（未停入则攻击归 0）；无需勾选数字。"
    ),
    "ENC_078_CHAR_ORB_PASS": (
        "【#78 角色符石通行地形（單向准入屏障）】（灰石凹框背景，无损 ICON1511）："
        "①地形格内的符石无法消除；②仅允许指定/敌属角色符石穿越通过（普通珠及其他角色珠不可进入，直接撞墙阻挡！并非要求必须踩遍全格）；底层归属 ICON_CHAR_ORB_TERRAIN。"
    ),
    "ICON_STEP_LIMIT": (
        "【#61 步數限制（≤N 步強制停手）】（皮靴 + ≤N步，无损原图 ICON1339 / 432）："
        "单回合移动符石总步数不得超过 N 步（达到步数上限立刻强制停手结算；区别于 #60 步数盾的达成条件）；请填入步数上限 N（自动预设 ≤ STEP）。"
    ),
    "ENC_060_STEP_RANGE": (
        "【#60 步數盾（指定 / 區間步數）】（皮靴 + =N步，无损原图 ICON432 / 1339）："
        "实机敌人脚下显现白色/红色法阵数字提示，必须恰好移动 N 步（或落在指定区间步数内）才能对敌人造成有效攻击伤害；请填入步数 N（预设 = STEP），底层归属 ICON_STEP_LIMIT。"
    ),
    "ENC_052_STEP_HURT": (
        "【#52 一步一傷（每步扣血）】（五道银白飞刺 ICON009 + 一步一削变体 ICON1609）："
        "转珠过程中每移动 1 步即扣除固定数值或百分比生命力（走步越少越安全）；无需勾选属性，底层归属 ICON_STEP_LIMIT。"
    ),
    "ICON_BURNING_TRAIL": (
        "【#25 燃燒軌跡 / 燃燒地形（橙焰碰傷）】（明橙色跳动火焰，无损 ICON016）："
        "转珠经过的轨迹或指定燃烧格燃起金橙烈焰，手指每次触碰燃烧格即扣除固定点或百分比生命力（注意区别于 #59 蓝紫即死炼狱之火 ICON1329 与 #73 炎之气 ICON1553）。"
    ),
    "ICON_CORROSION_TRAIL": (
        "【#26 黏腐 / 軌跡腐蝕（觸碰即停）】（荧光翠绿溅射黏液，无损主图 ICON195 + 变体 ICON1187）："
        "版面或转珠轨迹生成翠绿腐蚀黏液，手指一经触碰立即强制停止移动符石（不额外扣血）；严禁穿过黏腐格！"
    ),
    "ENC_027_MIASMA": (
        "【#27 瘴氣地形（100% 回合末即死）】（紫黑毒云团，无损主图 ICON589 + 变体 ICON1123）："
        "版面格位漂浮毒绿孢子瘴气雾，手指每次经过累积瘴气值 %，一旦达 100% 回合结束时立即扣除 100% 生命力（即死！）；底层归属 ICON_TERRAIN_HAZARD_HINT。"
    ),
    "ENC_028_SCORCHING": (
        "【#28 / #96 灼熱地形（格內消傷）】（橙白爆裂熔岩十字光，无损 ICON722）："
        "手指经过灼热格不扣血，但在灼热格「内部消除符石」会按格扣除固定/按敌攻比例生命力（【护盾】类技能可抵挡此伤害）；底层归属 ICON_TERRAIN_HAZARD_HINT。"
    ),
    "ENC_031_BLOODBATH": (
        "【#31 血浴地形（禁停手）】（暗红血池猩红手爪星芒，无损 ICON693）："
        "版面格位浸泡在暗红血池中，手指可正常穿过，但严禁在血浴格结束转珠（停手则全队攻击无效/无法发动攻击）；底层归属 ICON_TERRAIN_HAZARD_HINT。"
    ),
    "ENC_032_BLACK_HOLE": (
        "【#32 黑洞地形（禁停手 · 0攻+即死）】（紫黑引力光环球，无损主图 ICON1064，同款 ICON629 / 1430）："
        "版面出现紫黑扭曲引力黑洞，手指可快速穿过，但绝对严禁在此停手——停手同时触发双重惩罚：①全队攻击归 0、②扣除召唤师 100% 生命力即死；底层归属 ICON_TERRAIN_HAZARD_HINT。"
    ),
    "ENC_035_SHATTERED": (
        "【#35 碎裂地形（格內禁消）】（漆黑放射状蛛网碎裂底板，无损 ICON864）："
        "碎裂格内的符石无法被消除或引爆，但手指转珠时可正常穿过移动；底层归属 ICON_TERRAIN_HAZARD_HINT。"
    ),
    "ENC_036_STORM": (
        "【#36 暴風地形（硬牆禁入 · 禁消）】（灰绿旋转龙卷风，无损主图 ICON211 + 变体 ICON1122 / 1012）："
        "暴风格内的符石无法消除或引爆，且手指一经触碰立即强制停止移动（等效硬墙障碍）；底层归属 ICON_TERRAIN_HAZARD_HINT。"
    ),
    "ENC_041_LIGHT_PRISON": (
        "【#41 連環光牢 / 縱橫射擊（碰停雷射）】（交叉翠绿激光石，无损主图 ICON209 / SKI209 + 变体 ICON1199 / 1126，严禁与珠#02风化 ICON151 混淆！）："
        "整行或整列贯穿翠绿/青白激光束，手指一经触碰立即强制停止移动符石；底层归属 ICON_CORROSION_TRAIL。"
    ),
    "ENC_044_BARRIER": (
        "【#44 結界地形（僅限首消）】（亮绿发光方格结界网，无损 ICON723 / SKI723）："
        "结界框内的符石仅能通过「首批消除」消除，不可天降消除、不可被技能转化或引爆，但手指可正常穿过移动；底层归属 ICON_TERRAIN_HAZARD_HINT。"
    ),
    "ENC_053_TIME_REDUCE": (
        "【#53 縮時地形（碰減轉珠時間）】（倾斜玫粉沙漏 + 向下箭头，无损 ICON1102；2025.2 版已合并原时间黑洞）："
        "手指每次经过缩时沙漏格即立即扣减剩余移动符石时间（务必绕开防超时断珠！）；底层归属 ICON_TERRAIN_HAZARD_HINT。"
    ),
    "ENC_059_PURGATORY": (
        "【#59 煉獄之火（即死硬牆）】（青蓝色烈焰，无损 ICON1329 / SKI1329）："
        "版面呈现耀眼蓝紫烈焰，手指一经触碰立即扣除召唤师 100% 生命力（无视减伤与意志技能，严禁任何触碰！区别于 #25 橙焰普通燃烧）；底层归属 ICON_TERRAIN_HAZARD_HINT。"
    ),
    "ENC_080_MUD_SWAMP": (
        "【#80 泥沼地形（封全員攻 + 縮時）】（深棕圆形泥浆漩涡，无损 ICON1618）："
        "手指触碰泥沼格后该格泥沼消失，但会同时缩减移动时间并使「全体成员」陷入泥沼无法攻击状态（务必绕开 0 触碰！）；底层归属 ICON_TERRAIN_HAZARD_HINT。"
    ),
    "UI_FOG_TERRAIN": (
        "【霧化地型（白霧遮珠）】（黑框灰白迷雾方块，无损原图 ICON810 / SKI810）："
        "随机或指定位置（如 2/4/6/8/10 格）笼罩浓密白雾遮挡格内符石属性，部分变体会于回合结束时将雾化格转化为指定属性；底层归属 ICON_TERRAIN_HAZARD_HINT。"
    ),

    # =========================================================================
    # Category 5: ORB_MARK (特殊珠 · 视觉遮蔽 · 6大印记/四气 · 28 项)
    # =========================================================================
    "ICON_VOID_MARK": (
        "【虛之印記（疊滿 10 重即死）】（带金属金边紫粉彼岸花圆印，无损主图 ICON468 + 1~10 重层数图族 ICON480~489）："
        "每消除 1 粒带虚之印记的符石叠加 1/2 重，叠满 10 重回合末即死（务必避消！）；敌侧无数字图与我方左侧层数图均标本项并填写层数，独立第 43 类 ICON_VOID_MARK。"
    ),
    "ENC_019_POWER_MARK": (
        "【#19 力的印記】（银灰齿轮环内橙光握拳，无损主图 ICON517 + 1~10 重层数图族 ICON521~530）："
        "消除带力的印记符石可累积印记重数，必须叠满指定最高重数（常为 10 重）方能对敌人造成有效伤害；如有层数请填入数字，底层归属 ICON_VOID_MARK。"
    ),
    "ENC_068_YIN_QI": (
        "【#68 陰之氣（層數光環）】（紫黑新月与星芒光环 + 层数数字，无损 ICON1331）："
        "敌人持有阴之气（≥0 层）时，全体成员被拘束禁止发动龙刻脉动、主动技与龙刻技；每消除 1 粒「净化印记」符石减 1 层，0 层回合末解除。请填入层数，底层归属 ICON_VOID_MARK。"
    ),
    "UI_MARK_GAZE": (
        "【印#15 淨化印記（金圈滿月 · 減陰氣）】（金圈满月星芒，无损 ICON617 / SKI617，全属性共用）："
        "常伴随 #68 阴之气一同出现：每回合为指定属性符石附加净化印记，每消除 1 粒减少敌人 1 层阴之气（召唤师死亡清空）；底层归属 ICON_VOID_MARK。"
    ),
    "ENC_069_YANG_QI": (
        "【#69 陽之氣（層數光環）】（金黄烈日尖芒光环 + 层数数字，无损 ICON1332）："
        "敌人持有阳之气（≥0 层）时：①无法受到伤害或血量消耗；②将我方攻击伤害转化为自身回血；③免疫所有控制状态；每消除 1 粒「淡化印记」符石减 1 层，0 层回合末消失。请填入层数，底层归属 ICON_VOID_MARK。"
    ),
    "UI_MARK_CHASE": (
        "【印#14 淡化印記（紅圈白劍 · 減陽氣）】（红圈白剑，无损 ICON1330 / SKI1330，全属性共用）："
        "常伴随 #69 阳之气一同出现：每回合为指定属性符石附加淡化印记，每消除 1 粒减少敌人 1 层阳之气；底层归属 ICON_VOID_MARK。"
    ),
    "ENC_072_THUNDER_QI": (
        "【#72 雷之氣（層數光環）】（金黄双闪电 + 层数数字，无损 ICON1551）："
        "敌人持有雷之气（≥0 层）时：①每个攻击击中敌人的成员受到指定伤害（常 100 万）；②陷入永久触电（封主动技/角色珠/流光入头像）；每消除 1 粒「除雷印记」符石减 1 层，0 层回合末消失。请填入层数，底层归属 ICON_VOID_MARK。"
    ),
    "UI_MARK_WEATHER": (
        "【印#19 除雷印記（銅圈雷針 · 減雷氣）】（铜金圈避雷针电弧，无损 ICON1552 / SKI1552，全属性共用）："
        "常伴随 #72 雷之气一同出现：每回合为指定属性符石附加除雷印记，每消除 1 粒减少敌人 1 层雷之气（召唤师死亡清空）；底层归属 ICON_VOID_MARK。"
    ),
    "ENC_073_FLAME_QI": (
        "【#73 炎之氣（紅翼層數光環）】（暗红烈焰双翼 + 层数数字，无损 ICON1553 / SKI1553）："
        "敌人持有炎之气（≥0 层）时：①数值/次数护盾失效；②无视所有减伤与意志技能；③敌人死亡时消耗召唤师 100% 生命力即死！每消除 1 粒「消炎印记」符石减 1 层，0 层回合末消失。请填入层数，底层归属 ICON_VOID_MARK。"
    ),
    "UI_MARK_SCORCH": (
        "【印#18 消炎印記（紅圈綠葉 · 減炎氣）】（红金圆环绿叶扇纹，无损 ICON1554 / SKI1554，全属性共用）："
        "常伴随 #73 炎之气一同出现：每回合为指定属性符石附加消炎印记，每消除 1 粒减少敌人 1 层炎之气（召唤师死亡清空）；底层归属 ICON_VOID_MARK。"
    ),
    "ICON_MONOCHROME_DISGUISE": (
        "【#48 幽閉空間（黑白灰度版面）】（黑银灰阶爱心符石，无损主图 ICON099 + 石框银心幽闭之途 ICON1200）："
        "整个盘面（或转珠经过轨迹）褪为黑白灰阶，端侧将自动激活色盲浮雕模型还原水火木光暗心底色；无需勾选属性和数字。"
    ),
    "ENC_049_DISGUISE": (
        "【#49 移形換影（偽裝騙色）】（七彩拼色圆轮，无损 ICON202）："
        "版面符石被幻化为错误伪装色/外观（无法直接从外观判断真实本质，需靠记忆或技能识破）；底层归属 ICON_MONOCHROME_DISGUISE。"
    ),
    "UI_QUESTION_ORB_HINT": (
        "【問號符石 / 隱藏問號珠先兆（?）】（暗青发光圆球 + 白色「?」，唯一无损 ICON090 / SKI090）："
        "敌人制造问号珠 / 问号珠·结 / 问号珠·转 / 隐匿之途，将盘面/掉落/轨迹符石转为隐藏属性的「?」问号珠；底层对齐 ICON_TERRAIN_HAZARD_HINT（注意区分 #38 黑日食暗屏 ICON629）。"
    ),
    "ENC_038_SPOTLIGHT": (
        "【#38 漆黑照明 / #42 漆黑結聚（黑日食暗屏）】（黑底白光环日食图标，无损 ICON629）："
        "#38 漆黑照明使全盘陷入漆黑仅照亮手指触碰范围；#42 漆黑结聚则仅手指及周边陷入漆黑；底层归属 ICON_TERRAIN_HAZARD_HINT（区别于 ICON090 问号圆球）。"
    ),
    "ICON_ELECTRIFIED_HINT": (
        "【珠#01 電擊符石先兆】（褐灰裂纹石块斜劈青白闪电，无损原图 ICON276 / SKI276）："
        "敌人会在版面制造电击符石——①一经触碰立即强制停止移动符石（不扣血）；②回合结束若仍有电击符石未被消除，全队攻击力变为 0（主动技转色或龙刻无法解除电击状态）；无需勾选属性和数字。"
    ),
    "UI_FROZEN_HINT": (
        "【珠#03 凍結 / 冰封符石先兆（冰晶灰岩）】（蓝灰石块底包冰晶 ICON198 为冻结，冰晶包覆过半 ICON205 为直接冰封；注：蓝冰柱 ICON002 为打在敌人身上的控场 Debuff）："
        "①「半冰冻」首回合可正常消除/转化/引爆，未消则下回合进入 3 回合冰封；②「冰封」历 3→2→1 回合自动溶解，期间不可消除/转化/引爆，但转珠时仍可正常触碰移动！底层归属 ICON_FROZEN_PETRIFIED_HINT。"
    ),
    "ICON_FROZEN_PETRIFIED_HINT": (
        "【珠#04 石化符石先兆（紅紋黑岩）】（暗蓝黑龟裂透红熔岩块，无损原图 ICON298 / SKI298；注：灰白石堆 ICON001 为敌方控场 Debuff，切勿与 #25 燃烧混淆）："
        "敌人施加 1~3 重石化——石化珠不可移动也不可直接消除，须在其上下左右四邻消除符石逐层解封（首批每次仅解 1 重）；未清常触发敌方高倍防御。底层归属 ICON_FROZEN_PETRIFIED_HINT。"
    ),
    "UI_COAGULATED_HINT": (
        "【珠#05 凝結符石先兆（紅晶冰殼）】（鲜红切面结晶 ICON676 / SKI676 + 青晶变体 ICON623，版面实貌为青蓝冰川结晶壳）："
        "施加 1~3 重凝结——不可移动/消除/转化/引爆，须四邻消除逐层破冰（普通炸冻/石化技无效）；场上凝结愈多敌人减伤愈高，且敌人攻击按残留数额外追打！底层归属 ICON_FROZEN_PETRIFIED_HINT。"
    ),
    "ICON_WEATHERED_BOMB_HINT": (
        "【珠#02 風化符石先兆（金裂石）】（金黄爆裂裂纹石块，无损原图 ICON151 / SKI151；注：绿X灰石 ICON209 为 #41 连环光牢，亦勿误标为 #03 强化盾）："
        "制造风化符石（风化·先 / 风化·转）——一经触碰立即强制停手并按敌技扣血（无倒数自爆），击杀敌人后风化仍留存盘面须消除解除；底层归属 ICON_WEATHERED_BOMB_HINT。"
    ),
    "UI_BOMB_HINT": (
        "【珠#09 爆破炸彈符石先兆】（灰黑六角机械地雷 + 中央红核，无损 ICON833）："
        "版面生成爆破炸弹——手指一经触碰即扣除指定血量（如 15,000 点，不强制停手且【护盾】可抵挡；注意神魔炸弹无倒数归零自爆，不碰即安全，切勿与《智龙迷城》爆弹混淆！）；底层归属 ICON_WEATHERED_BOMB_HINT。"
    ),
    "UI_BLOOD_LOCK_HINT": (
        "【珠#08 鎖定 / 化血符石先兆（無色藤石塊）】（褐灰裂纹藤蔓石块，无损 ICON222 / SKI222）："
        "官方化血与锁定通用敌技图标——若回合末仍有化血珠未消，则①无法造成伤害、②敌人吸伤回血（锁定变体则未消回血/引爆扣血/每消减攻 20%）；可勾选锁定属性色，底层对齐 ICON_WEATHERED_BOMB_HINT。"
    ),
    "UI_LOCKED_ORB_SHIELD": (
        "【心藤 心符石鎖定 / 化血（SI218）】（粉红心珠外裹灰白石壳藤锁，无损 ICON196 / SI218；水火木光暗无独立石藤图标均归上方珠#08 ICON222）："
        "敌人将心符石锁定或化血，已自动预设[心]，底层对齐 ICON_WEATHERED_BOMB_HINT。"
    ),
    "UI_SEALED_CHAIN_ORB": (
        "【封印符石 / 禁石鎖定（鐵鏈灰岩 · SI223）】（灰紫岩交叉尖刺铜链，无损 ICON197 / SI223）："
        "对应双重封印符石（未消禁转珠）或禁石锁定 2 回（消除封锁成员主动技 2 回）；底层对齐 ICON_WEATHERED_BOMB_HINT。"
    ),
    "UI_THORN_HINT": (
        "【鋼線 / 荊棘符石先兆（SI468）】（银魂钢线/荆棘符石，无损原图 ICON815 / SI468，同义换皮 ESEA017）："
        "不可被技能转化，手指每触碰经过 1 次按敌人攻击力比例扣除生命值；底层归属 ICON_WEATHERED_BOMB_HINT。"
    ),
    "UI_MUSIC_ORB_HINT": (
        "【珠#10 音樂符石先兆】（蓝紫发光音符圆球，无损 ICON1053）："
        "不可被转化！关键铁律：场上切忌将音乐珠全部消光（必须保留 ≥1 粒）——若版面无音乐符石，则无法对敌人造成伤害，且回合末敌人攻击力永久 10 倍并永久无视所有减伤与意志技能！底层归属 ICON_LUMINOUS。"
    ),
    "UI_FOAM_ORB_HINT": (
        "【珠#13 泡沫符石先兆】（透明淡蓝水泡球，无损 ICON1210）："
        "不能直接消除、转化或引爆（可拖动换位），须在泡沫符石上下左右四侧消除其中 1 格符石戳破解除；未解除则全队攻击力变为 0！底层归属 ICON_WEAKENED_FORBID。"
    ),
    "UI_EVIL_ORB_HINT": (
        "【珠#12 邪惡能量符石先兆】（黑角裂纹灰雾岩，无损官方原图 ICON427）："
        "不能还原、不能转化为强化符石；每消除 1 粒邪恶能量符石都会按比例大幅削减全队攻击力（应尽量避消）；底层归属 ICON_WEAKENED_FORBID。"
    ),
    "UI_BLOOD_THORN_HINT": (
        "【珠#20 刺血符石先兆】（暗黑圆洞上下张开猩红尖牙，无损 7 色全族 ICON1504 通用 + ICON1505~1510 水火木光暗心）："
        "每消除 1 粒刺血符石即扣除召唤师指定百分比生命力（常见 10% / 100%，且常规减伤与意志技能通常无效！）；可勾选属性色，底层对齐 ICON_WEATHERED_BOMB_HINT。"
    ),

    # =========================================================================
    # Category 6: NON_BOARD (非盘面转珠敌技 · 26 项 · 自动标为负样本防误报!)
    # =========================================================================
    "ENC_020_PCT_DEFENSE": (
        "【#20 百分比防禦盾（單回合扣血上限 · 深藍豎脊盾 · 非轉珠）】（深蓝光滑竖脊盾，无损 ICON143）："
        "每回合最多只能对敌人造成其最大生命值指定 % 的攻击伤害（单回合扣血上限，类似根性，并非 #45 常规减伤！）。"
        "醒目避坑：深蓝竖脊盾(143) 为非转珠负样本，浅青白发光十字盾(721) 才是珠#06符石加护！"
    ),
    "ENC_075_IMMUNE": (
        "【#75 無法控制（× STAT · 非轉珠）】（红叉叠加橙红字「STAT」，无损 ICON031 / SKI031 / SI124）："
        "敌人不会被附上任何控制状态（免疫冰冻/石化/延迟/电击/魅惑等），不影响转珠规则；区分 ICON186(↻STAT 附加消除) 与 ICON030(×ACT 封主动技)。"
    ),
    "ENC_002_PRE_ATTACK": (
        "【#02 攻前盾（古銅盾 · 非轉珠）】（古铜色金属盾牌，无损 ICON028 / 副本 ICON1139）："
        "敌人无视任何攻击伤害（伤害减至 1），直至敌人发动首次（或指定回合数）攻击为止；不影响转珠规划（区分带绿双上箭头的 #45 ICON003）。"
    ),
    "ENC_045_DMG_REDUCE": (
        "【#45 減傷狀態（銀盾綠雙上箭頭 · 非轉珠）】（银铜盾右下带绿色双上箭头，无损 ICON003）："
        "敌人处于减伤状态减少所受伤害，不改变盘面转珠规则（注意区分无箭头的 #02 攻前盾 ICON028 与下箭头破防 ICON004）。"
    ),
    "ENC_022_RESIST_GAUGE": (
        "【#22 指定減傷抗性（動態抗性條 · 非轉珠）】（彩晶盾 50%，无损主图 ICON536，涵盖全色晶盾 534~536/964~970、单色晶盾 913~955、COM% 956~963）："
        "敌人拥有动态抗性条（上限 100%，抗性愈高所受伤害愈低），不改变单回合盘面转珠规则，自动标为非转珠负样本。"
    ),
    "ENC_037_HIT_SHIELD": (
        "【#37 連擊護盾（HIT! 盾 · 非轉珠）】（银铜盾金字 HIT!，无损主图 ICON1349 + 五属限定 ICON1475~1479）："
        "须承受 N 次伤害段数（看队伍追打/直伤攻击次数，非盘面 Combo 数！），自动标为非转珠负样本防误报。"
    ),
    "ENC_034_COUNTER": (
        "【#34 敵人反擊傷害（白箭反傷盾 · 非轉珠）】（裂盾 + 白色折线反弹箭头、无属性珠，无损 ICON023）："
        "敌人受到攻击时根据自身攻击力发动反击，无特定禁消属性；注意区别于带属性珠的 #10反 反首消反击盾(ICON418~423) 与 #47 反馈伤害(ICON101)。"
    ),
    "ENC_047_RECOIL": (
        "【#47 反饋傷害（橙焰心 · 非轉珠）】（火焰爆裂爱心，无损 ICON101）："
        "对每个发动攻击及击中敌人的成员造成反馈伤害（区别于按敌攻反击的 #34 ICON023），不影响转珠条件，自动标为非转珠负样本。"
    ),
    "ENC_033_POISON": (
        "【#33 中毒（綠毒泡 · 非轉珠）】（实机裸绿毒泡 ICON005，完整涵盖斜杠版 ICON156、寄生红泡 ICON006 与 30/50/70/90% 实机毒泡 ICON672~675）："
        "我方每回合持续扣除一定比例生命力，不影响盘面转珠规则；自动标为非转珠负样本防误判成禁消木盾！"
    ),
    "ENC_056_STEALTH": (
        "【#56 隱身（綠草叢 · 非轉珠）】（绿草丛 + 十字闪光，无损 ICON377；旧关常配 ICON028+敌身半透明）："
        "敌人处于隐身无法被常规攻击选中状态，需挨打或靠直伤/血量消耗技能破隐；不影响转珠规则，自动标为非转珠负样本。"
    ),
    "ENC_063_COUNTDOWN": (
        "【#63 終結倒數（紅眼骷髏 · 非轉珠）】（红眼骷髅头 ICON015，涵盖死神 100% ICON813 与缩边骷髅 ICON1198）："
        "倒数归零发动即死重击（注意区分 #24 开技扣血死神 ICON806~809），不施加额外盘面解盾限制，自动标为非转珠负样本。"
    ),
    "ENC_085_IMMORTAL": (
        "【#85 即效永生（金十字 · 非轉珠）】（黑底金圈金色十字架，无损 ICON082，不混入 ICON117）："
        "每回合开始/结束及每次发动主动技或龙刻时，敌人完全回复生命力！注意区分 #14 十字限盾，本项自动标为非转珠负样本。"
    ),
    "ENC_095_DISPEL": (
        "【#95 附加消除 / 重置狀態（↻ STAT · 非轉珠）】（旋转箭头叠加 STAT，无损 ICON186 / SKI186）："
        "进场或每回合消除我方所有附加效果并重置技能状态（区分 #75 ×STAT ICON031 与 #51 ↻ACT ICON029），自动标为非转珠负样本。"
    ),
    "ENC_017_KILL_ORDER": (
        "【#17 首殺盾（紅盾 1/2/3 · 非轉珠）】（暗红盾牌白字 1/2/3，无损全族 ICON1161 / 1162 / 1163）："
        "须按指定先后顺序击杀场内敌人，不改变单回合盘面转珠规则，自动标为非转珠负样本。"
    ),
    "ENC_051_SKILL_RESET": (
        "【#51 / #76 / #77 技能重置 / 封主動 / 扣 EP（非轉珠）】（主图 ICON029 ↻ACT，涵盖 #77 ICON1355 ↻EP、封主动技 ICON030 ×ACT 与白箭 ICON097）："
        "重置/延长成员技能 CD、封锁主动技或扣除 EP，不改变盘面转珠规则，自动标为非转珠负样本。"
    ),
    "ENC_074_EP_COST": (
        "【#74 EP 代價（×N EP · 非轉珠）】（棕框倍率 + EP，无损主图 ICON1435 ×2 EP，涵盖 ×3/×4/×5 及 /2 EP 全族 ICON1434~1438）："
        "发动技能消耗额外 EP 倍率，不影响盘面转珠规则，自动标为非转珠负样本。"
    ),
    "ENC_024_HP_COST": (
        "【#24 / #50 / #94 開技扣血 / 能力代價 / 兩相消耗（非轉珠）】（主图 ICON808 50%死神，完整涵盖 #24 20/25/50/99%死神 ICON806~809、#50 能力点 ICON018 与 #94 两相消耗 ICON1645~1646）："
        "发动主动技能时扣除生命值或消耗能力点，不影响盘面转珠规则，自动标为非转珠负样本。"
    ),
    "ENC_039_CHAOS_GAUGE": (
        "【#39 / #40 / #70 混沌 / 崩壞 / 鏽化值（非轉珠）】（主图 #39 混沌值 ICON834，涵盖 #40 崩坏值 ICON1131 与 #70 锈化值 ICON1274）："
        "敌人或场地累积混沌/崩坏/锈化槽数值机制，不直接改变单回合盘面解盾规则，自动标为非转珠负样本。"
    ),
    "ENC_043_CORRUPTION": (
        "【#43 腐化外框（紫煙修飾 · 非轉珠）】（紫黑烟雾修饰框，无损 ICON670）："
        "套在任意敌技外围的紫烟元修饰框（可用腐化龙刻或无视腐化技能穿透）；若框内裹着转珠盾请标内层转珠盾，独立紫烟框标为非转珠负样本。"
    ),
    "ENC_055_DEATH_BLAST": (
        "【#55 亡命爆擊（炸藥木桶 · 非轉珠）】（爆炸炸药木桶 ICON095 + 斜杠变体 ICON160）："
        "敌人死亡后会对召唤师造成指定伤害，不影响当回合盘面转珠规则，自动标为非转珠负样本。"
    ),
    "ENC_065_HP_CAP": (
        "【#65 囚錮生命上限（發光紅心 · 非轉珠）】（无字发光红心 ICON912 + 实机 10%~90% 全族 ICON903~911）："
        "囚锢召唤师指定 % 总生命力（最多囚锢至 1 点），回复生命力时无法回复被囚锢部分；不影响盘面转珠规则，自动标为非转珠负样本。"
    ),
    "ENC_071_STONE_JAIL": (
        "【#71 石牢（石框金指斜槓 · 非轉珠）】（石框金边手指 + 白圈斜杠，无损 ICON1544）："
        "角色头像下方升起石牢阻挡，不能发动角色符石，且流光符石/符石不能置入角色头像；不影响盘面常规转珠解盾，自动标为非转珠负样本。"
    ),
    "ENC_082_SPIRIT_SHIELD": (
        "【#82 靈罩（發光方框盾 · 非轉珠）】（亮白及水火木光暗心 7 色发光方框盾，无损全族 ICON1514~1519, 1615）："
        "当「灵罩」数量归 0 时 ⇒ 扣除召唤师 100% 生命力即死！独立状态图标不直接指定当回合转珠路径，自动标为非转珠负样本。"
    ),
    "ENC_086_BLESSING_LAW": (
        "【#86 佑律（三垂珠 · 非轉珠）】（暗格内三颗错落垂落符石，无色 ICON1600 及水/火/木/光/暗/心六色 ICON1601~1606）："
        "进场时、每回合结束时及每次发动主动技能 ⇒ 所有被移除及引爆的符石以指定属性符石代替；不改变当回合手转消珠判定，自动标为非转珠负样本。"
    ),
    "ENC_083_PULSE_FLOW": (
        "【#83 脈流（彩虹頻譜 · 非轉珠）】（彩虹通用 ICON1598 + 白芒/水/火/木/光/暗 6 色频谱 ICON1557~1562）："
        "与当前脉流不同属性的成员（白芒脉流除外）不能发动主动技能（召唤师死亡重置白芒脉流），部分关卡附带非对应脉流弱攻；不影响盘面转珠规则，自动标为非转珠负样本。"
    ),
    "ENC_084_STS_WEAK": (
        "【#84 狀態弱攻（金盾 STS · 非轉珠）】（金色金属盾 + 白金红边 STS，无损 ICON1625）："
        "根据我方效果栏状态数量，敌人减少所受伤害（实机盾旁常跟动态减伤 %，如 STS 20%）；高频出现但不影响转珠规则，自动标为非转珠负样本防误判成数字/属性盾！"
    ),
}


# Complete 99-item right-hand board/terrain/mechanic visual preview recipes
# for EVERY item in `ENEMY_ICON_UI_CATALOG` with `has_board_preview=True`!
# Recipe formats:
#   ("REF", group, item_id)        -> directly renders verified studio board orb/terrain/race/mark
#   ("ENC_BOARD", preset_name)     -> renders official borderless encyclopedia/real gameplay crop (with deterministic fallback)
#   ("MINI_BOARD", preset_name)    -> renders crisp 112x112 studio-orb mini-board schematic
ENEMY_ICON_BOARD_PREVIEW_SPEC: dict[str, tuple[str, ...]] = {
    # --- Category 1: SHAPE_PUZZLE (4) ---
    "ICON_PUZZLE": ("ENC_BOARD", "ENC001_PUZZLE"),
    "ICON_CROSS_SHIELD": ("ENC_BOARD", "ENC014_CROSS"),
    "ICON_T_SHAPE": ("ENC_BOARD", "ENC015_T_SHAPE"),
    "ICON_L_SHAPE": ("ENC_BOARD", "ENC016_L_SHAPE"),

    # --- Category 2: COMBO_ELEM (27 of 30; 3 pure-HUD numeric items intentionally omitted) ---
    "ICON_MIN_COMBO": ("MINI_BOARD", "COMBO_MIN"),
    "UI_MIN_FIRST_COMBO": ("MINI_BOARD", "COMBO_MIN_FIRST"),
    "ICON_EXACT_COMBO": ("ENC_BOARD", "ENC008_EXACT_COMBO"),
    "ICON_MAX_COMBO": ("MINI_BOARD", "COMBO_MAX"),
    "ENC_021_COMBO_SEAL": ("ENC_BOARD", "ENC021_ORBIT_SEAL"),
    "ENC_018_FIRST_ELEM_COMBO": ("ENC_BOARD", "ENC018_ELEM_COMBO"),
    "ICON_EQUAL_COMBO": ("ENC_BOARD", "ENC009_EQUAL_COMBO"),
    "ICON_WAVE1_KIND": ("ENC_BOARD", "ENC057_SAME_KIND"),
    "ENC_058_DISTINCT_KIND": ("ENC_BOARD", "ENC058_DISTINCT_KIND"),
    "ENC_088_WAVE2_COMBO": ("ENC_BOARD", "ENC088_WAVE2"),
    "ICON_NO_CASCADE": ("ENC_BOARD", "ENC066_NO_CASCADE"),
    "ENC_081_COLD_QI": ("MINI_BOARD", "COLD_QI"),
    "ENC_004_TWO_ELEM": ("MINI_BOARD", "ELEM_2"),
    "ICON_THREE_ELEMENTS": ("MINI_BOARD", "ELEM_3"),
    "ENC_006_FOUR_ELEM": ("MINI_BOARD", "ELEM_4"),
    "ICON_FIVE_ELEMENTS": ("MINI_BOARD", "ELEM_5"),
    "ICON_FULL_BOARD_CLEAR": ("MINI_BOARD", "FULL_BOARD_ALL"),
    "ICON_CLEAR_ALL_ELEMENT": ("MINI_BOARD", "CLEAR_ALL_ELEM"),
    "UI_CLEAR_ALL_FRAME": ("MINI_BOARD", "CLEAR_ALL_ELEM"),
    "ICON_DIGITAL_COUNT": ("ENC_BOARD", "ENC013_DIGITAL_NUM"),
    "ICON_ELEM_BURST": ("ENC_BOARD", "ENC067_ELEM_BURST"),
    "ENC_079_TEMP_CRITICAL": ("ENC_BOARD", "ENC079_TEMP_CRIT"),
    "ENC_089_ICE_BURST": ("MINI_BOARD", "BURST_ICE"),
    "ENC_090_FLAME_BURST": ("MINI_BOARD", "BURST_FLAME"),
    "ENC_091_WIND_BURST": ("MINI_BOARD", "BURST_WIND"),
    "ENC_092_HOLY_BURST": ("MINI_BOARD", "BURST_HOLY"),
    "ENC_093_ABYSS_BURST": ("MINI_BOARD", "BURST_ABYSS"),

    # --- Category 3: PROT_RACE_FORBID (17) ---
    "ICON_ENCHANTED_BREAKTHROUGH": ("ENC_BOARD", "ENC003_ENCHANTED"),
    "ICON_ORB_PROTECTION": ("REF", "HAZARD", "BLESSED_SHIELD"),
    "ICON_ANTI_FIRST_WAVE": ("ENC_BOARD", "ENC010_ANTI_FW_OK"),
    "UI_ANTI_FIRST_COUNTER": ("ENC_BOARD", "ENC010_ANTI_FW_BAD"),
    "UI_ANTI_FW_BROKEN_SHIELD": ("ENC_BOARD", "ENC010_ANTI_FW_OK"),
    "ENC_046_COMBO_NULLIFY": ("ENC_BOARD", "ENC046_COMBO_NULLIFY"),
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
    "UI_FORBID_RACE_ORB": ("MINI_BOARD", "FORBID_RACE_ORB"),

    # --- Category 4: TERRAIN_STEP (23) ---
    "ICON_TRAFFIC_LIGHT": ("ENC_BOARD", "ENC030_TRAFFIC_LIGHT"),
    "ENC_029_FLAME_END": ("REF", "OVERLAY", "FLAME_TERRAIN"),
    "ICON_STARTING_BUOY": ("ENC_BOARD", "REAL087_TEAM_BUOY"),
    "UI_ELEM_START_ORB": ("MINI_BOARD", "ELEM_START_ORB"),
    "ICON_CHAR_ORB_TERRAIN": ("ENC_BOARD", "ENC054_CHAR_STOP"),
    "ENC_078_CHAR_ORB_PASS": ("ENC_BOARD", "ENC078_CHAR_PASS"),
    "ICON_STEP_LIMIT": ("ENC_BOARD", "ENC061_STEP_LIMIT"),
    "ENC_060_STEP_RANGE": ("ENC_BOARD", "ENC060_STEP_RANGE"),
    "ENC_052_STEP_HURT": ("ENC_BOARD", "ENC052_STEP_HURT"),
    "ICON_BURNING_TRAIL": ("REF", "OVERLAY", "BURNING_TILE"),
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
    "UI_FOG_TERRAIN": ("ENC_BOARD", "REAL_FOG_TERRAIN"),

    # --- Category 5: ORB_MARK (28) ---
    "ICON_VOID_MARK": ("REF", "MARK", "VOID_MARK"),
    "ENC_019_POWER_MARK": ("REF", "MARK", "POWER_MARK"),
    "ENC_068_YIN_QI": ("REF", "MARK", "GAZE"),
    "UI_MARK_GAZE": ("ENC_BOARD", "STATUS15_GAZE_ORB"),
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
    "UI_SEALED_CHAIN_ORB": ("MINI_BOARD", "SEALED_CHAIN"),
    "UI_THORN_HINT": ("REF", "HAZARD", "THORN"),
    "UI_MUSIC_ORB_HINT": ("REF", "HAZARD", "MUSIC_ORB"),
    "UI_FOAM_ORB_HINT": ("REF", "HAZARD", "FOAM"),
    "UI_EVIL_ORB_HINT": ("REF", "HAZARD", "EVIL_ENERGY"),
    "UI_BLOOD_THORN_HINT": ("REF", "HAZARD", "BLOOD_THORN"),
}
