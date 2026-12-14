# 神魔之塔全量敌技档案（AutoDora-NEXT 128 项权威百科 & 求解器/App 全链路映射）

> **自动生成自单一事实源** [`enemy_skill_dossier_data.py`](../ml/tools/v3_annotator/enemy_skill_dossier_data.py)（更新日期：`2026-12-14 13:30`）。  
> **零版权图入库声明**：本入库 Markdown 仅包含纯文本结构化规则与代码符号映射；完整图文版（内嵌全部无损 APK 敌技小图标、同族多色变体阵列与官方实机版面/地形实貌图）本地自动生成于 gitignored 的 `backups/tos_enemy_skill_dossier/index.html`，可在标定台顶栏点击 **`📖 敌技全档案`**（`http://127.0.0.1:7870/dossier`）一键离线检索查阅。

## 1. 全景统计总览

- **正式生效敌技总计**：**`128` 项**（其中 **`102` 项转珠相关敌技** + **`26` 项非转珠硬负样本**）
- **具版面珠/地形视觉预览**：**`99` 项**（其余 `3` 项纯 HUD 数值项 + `26` 项非转珠项明确无版面外观变化）
- **141 → 128 审查删并溯源记录**：**`20` 项**（`100%` 保持底层 43 类 V4 视觉模型槽位零破坏兼容）

### 按标定台 6 大分类统计

| 分类代码 | 中文分类名 | 条目数 | 求解器领域 |
|---|---|---:|---|
| `SHAPE_PUZZLE` | 拼图·形状盾 | **4** | 形状与拼图约束 |
| `COMBO_ELEM` | 连击·数量·多属 | **30** | 连击/属性/粒数约束 |
| `PROT_RACE_FORBID` | 强化·加护·7族·禁消 | **17** | 强化/留底/种族/禁消约束 |
| `TERRAIN_STEP` | 地形·起结·步数·浮标 | **23** | 起停/步数/固定地形约束 |
| `ORB_MARK` | 特殊珠·视觉·印记 | **28** | 符石障碍/印记/视觉补偿 |
| `NON_BOARD` | 非转珠敌技(负样本) | **26** | 非转珠负样本(不挂转珠盾) |

### 按求解器与 App 闭环覆盖分级统计

| 覆盖分级 | 项数 | 说明 |
|---|---:|---|
| ✅ 自动识别+自动挂盾 | **74** | `FULL_AUTO` |
| 🟡 支持手动选盾/盘面画笔 | **3** | `MANUAL_OR_BRUSH` |
| ✅ 已补齐解算/物理闭环 | **25** | `SOLVER_GAP_FIXED` |
| ⛔ 非转珠敌技(负样本) | **26** | `NON_BOARD` |

---

## 2. 分类全量敌技详解（128 项）

### 2.1 拼图·形状盾（`SHAPE_PUZZLE` · 共 4 项）

| # | `ui_id` / 百科号 | 敌技名称 | 无损图标族 / SKI | 底层 V4 类 & C++20 求解器符号 | App 解盾芯片 / 画笔 | 覆盖状态 |
|---:|---|---|---|---|---|---|
| 001 | `ICON_PUZZLE` `#01` | **指定形状拼图盾** | `ENC:001, ICON051, ICON444, ICON445, ICON446...` | `ICON_PUZZLE` → `RuleConfig.puzzle1`, `RuleConfig.puzzle2`, `PuzzleShieldRule.strictNoExternalTouch`, `PuzzleShieldRule.requiredElement` (+4) | `puzzle_shield` / `strict_puzzle` / `loose_puzzle` / `enchanted_puzzle` / 🖌️拼图区1 (Puzzle1) / 🖌️拼图区2 (Puzzle2) | Phase2新闭环 |
| 002 | `ICON_CROSS_SHIELD` `#14` | **十字限盾(限5珠)** | `ICON868, ICON986, ICON987, ICON988, ICON989...` | `ICON_CROSS_SHIELD` → `RuleConfig.crossShield`, `CrossShieldRule.requiredCount`, `CrossShieldRule.strict5Orbs`, `CrossShieldRule.requiredElementsMask` | `cross_shield` / `cross_shield_2` | 全自动闭环 |
| 003 | `ICON_T_SHAPE` `#15` | **T字限盾(限5珠)** | `ICON1307, ICON1308, ICON1309, ICON1310, ICON1311...` | `ICON_T_SHAPE` → `RuleConfig.shapeShield`, `ShapeShieldRule.requireTCount`, `ShapeShieldRule.tElementsMask`, `ShapeShieldRule.strictShape` | `t_shape` | Phase2新闭环 |
| 004 | `ICON_L_SHAPE` `#16` | **L字限盾(限5珠)** | `ICON1301, ICON1302, ICON1303, ICON1304, ICON1305...` | `ICON_L_SHAPE` → `RuleConfig.shapeShield`, `ShapeShieldRule.requireLCount`, `ShapeShieldRule.lElementsMask`, `ShapeShieldRule.strictShape` | `l_shape` | Phase2新闭环 |

#### `001` 指定形状拼图盾 (`ICON_PUZZLE`)
- **图标与编号**：SKI051 / ENC#01 / SKI444~450 (7族拼图)｜无损图池：`ENC:001, ICON051, ICON444, ICON445, ICON446, ICON447, ICON448, ICON449, ICON450`
- **易混避坑**：与 #14/#15/#16 任意位置形状限盾不同，拼图盾在盘面有固定金色外框。
- **权威规则说明**：【#01 指定形狀拼圖盾（含普通 / 嚴格限框 / 強化 / 種族拼圖）】（灰褐凹凸拼图块 ICON051 / 种族拼图 ICON444~450）：盘面浮现金/银拼图框，须消除指定颜色或种族的连通符石完全填满框内；普通拼图允许框外连结同色珠，严格拼图严禁框外连结。标定时按实际盾面组合勾选【属性色】【种族】【严格限形(S)】【强化限定(E)】。
- **版面实貌**：盘面指定格子外围显示金色拼图框（官方百科 skill_001/slide_2 5格金框 T 形），支持双拼图区。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=框内同色/指定属/含强化/含种族符石连成整块消除；严格模式框外四邻不可黏连同色｜波次=仅计首批消除 (Wave-1)｜解层=无多层解层
- **解算与 App 入口**：分类=`形状与拼图盾 (PuzzleShieldRule)`｜入口=策略Tab / 悬浮窗 Drawer ③「形状与拼图」+ 盘面编辑器拼图画笔｜覆盖=✅ 已补齐解算/物理闭环（Phase 2 补齐 PuzzleShieldRule 7 族种族限制 (requiredRaceTypesMask) 与拼图种族行 UI。）
- **标定台规范**：属性多选(`elem`) · 7族选择(`race`)
- **141项审查勘误**：合并原 #001/#002/#003 为单一拼图项，开放属性/7族/严格/强化全修饰器；右图升级为 skill_001/slide_2 完整 5 格金框。

#### `002` 十字限盾(限5珠) (`ICON_CROSS_SHIELD`)
- **图标与编号**：SKI868 (通用) / SKI986~990 (五属) / ENC#14｜无损图池：`ICON868, ICON986, ICON987, ICON988, ICON989, ICON990`
- **易混避坑**：勿与 #85 即效永生 (金光十字 ICON082) 混淆。
- **权威规则说明**：【#14 十字限盾（限 5 珠）】（3×3 网格内 5 颗发光十字珠，无损主图 ICON868，含五色变体 ICON986~990）：须在首批以恰好 5 粒符石组成「十字形（中心+上下左右，不可额外粘连同色珠）」消除指定属性符石才能破盾；勾选对应属性色，多组十字盾请同步填入数字组数。
- **版面实貌**：官方百科 skill_014/slide_1 绿框 5 粒十字形状消除演示（盘面无固定框，任意位置成十字）。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=首批消除恰好 5 粒同色十字形状（不可黏连多余同色），多色选盾须每色各成独立十字｜波次=仅计首批消除 (Wave-1)｜解层=无多层解层
- **解算与 App 入口**：分类=`形状盾 (CrossShieldRule)`｜入口=策略Tab / 悬浮窗 Drawer ③「形状与拼图」→ 十字盾 (组数 + 颜色)｜覆盖=✅ 自动识别+自动挂盾（已支持单/双/三十字、严格 5 珠、多色 AND 独立判定与自动挂盾。）
- **标定台规范**：属性多选(`elem`) · 数字(`NONENONE`)
- **141项审查勘误**：左图升无损 ICON868 (+#14)；右图改 skill_014/slide_1；开启 digit=True 录入组数。

#### `003` T字限盾(限5珠) (`ICON_T_SHAPE`)
- **图标与编号**：SKI1307 (通用) / SKI1308~1312 (五属) / ENC#15｜无损图池：`ICON1307, ICON1308, ICON1309, ICON1310, ICON1311, ICON1312`
- **易混避坑**：注意区分 #15 T 字(3+2) 与 #16 L 字(3+2 拐角) 及固定格 #01 拼图。
- **权威规则说明**：【#15 T 字限盾（限 5 珠）】（3×3 网格内 5 颗发光 T 字珠，无损主图 ICON1307，含五色变体 ICON1308~1312）：须在首批以恰好 5 粒符石组成「T 字形（横 3 + 中竖 2，四向旋转皆可，不可额外粘连同色珠）」消除指定属性符石才能破盾；勾选对应属性色，多组 T 盾请同步填入数字组数。
- **版面实貌**：官方百科 skill_015/slide_1 绿框 5 粒水 T 字形消除演示（4 旋转方向均有效）。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=首批消除恰好 5 粒 T 字形（4 旋转，不黏连多余同色）；多色双/三 T 须各色同时满足｜波次=仅计首批消除 (Wave-1)｜解层=无多层解层
- **解算与 App 入口**：分类=`形状盾 (ShapeShieldRule)`｜入口=策略Tab / 悬浮窗 Drawer ③「形状与拼图」→ T 形盾 (组数 + 多色)｜覆盖=✅ 已补齐解算/物理闭环（Phase 2 修复多色 T 盾从 OR 改为 AND 严格逐色校验并支持异色约束。）
- **标定台规范**：属性多选(`elem`) · 数字(`NONENONE`)
- **141项审查勘误**：左图升无损 ICON1307 (+#15)；右图改 skill_015/slide_1；补齐 digit=True 支持组数。

#### `004` L字限盾(限5珠) (`ICON_L_SHAPE`)
- **图标与编号**：SKI1301 (通用) / SKI1302~1306 (五属) / ENC#16｜无损图池：`ICON1301, ICON1302, ICON1303, ICON1304, ICON1305, ICON1306`
- **易混避坑**：与经典 P&D 心 L 字不同，神魔 #16 L 限盾要求严格 5 粒 3×3 拐角不黏连。
- **权威规则说明**：【#16 L 字限盾（限 5 珠）】（3×3 网格内 5 颗发光 L 字珠，无损主图 ICON1301，含五色变体 ICON1302~1306）：须在首批以恰好 5 粒符石组成「L 字形（3×3 拐角 5 粒，旋转/镜像皆可，不可额外粘连同色珠）」消除指定属性符石才能破盾；勾选对应属性色，多组 L 盾请同步填入数字组数。
- **版面实貌**：官方百科 skill_016/slide_1 绿框 5 粒水 L 字形消除演示（4 旋转方向均有效）。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=首批消除恰好 5 粒 L 字形（3×3 拐角，不黏连多余同色）；多色 L 盾须各色同时满足｜波次=仅计首批消除 (Wave-1)｜解层=无多层解层
- **解算与 App 入口**：分类=`形状盾 (ShapeShieldRule)`｜入口=策略Tab / 悬浮窗 Drawer ③「形状与拼图」→ L 形盾 (组数 + 多色)｜覆盖=✅ 已补齐解算/物理闭环（Phase 2 修复多色 L 盾从 OR 改为 AND 严格逐色校验并支持异色约束。）
- **标定台规范**：属性多选(`elem`) · 数字(`NONENONE`)
- **141项审查勘误**：左图升无损 ICON1301 (+#16)；右图改 skill_016/slide_1；补齐 digit=True 支持组数。

### 2.2 连击·数量·多属（`COMBO_ELEM` · 共 30 项）

| # | `ui_id` / 百科号 | 敌技名称 | 无损图标族 / SKI | 底层 V4 类 & C++20 求解器符号 | App 解盾芯片 / 画笔 | 覆盖状态 |
|---:|---|---|---|---|---|---|
| 005 | `ICON_MIN_COMBO` | **最低连击盾(总计≥N COM)** | `ICON103, ICON104, ICON105, ICON106` | `ICON_MIN_COMBO` → `RuleConfig.minTotalCombo` | `min_combo` | 全自动闭环 |
| 006 | `UI_MIN_FIRST_COMBO` `首≥N` | **首消最低连击盾(银环五芒星 ≥N)** | `ICON739, ICON737, ICON738, ICON740, ICON741...` | `ICON_MIN_COMBO` → `RuleConfig.minFirstWaveCombo` | `min_first_combo` | Phase2新闭环 |
| 007 | `ICON_EXACT_COMBO` `#08` | **固定连击盾(银环星芒=N)** | `ICON069, ICON064, ICON065, ICON066, ICON067...` | `ICON_EXACT_COMBO` → `RuleConfig.exactFirstWaveCombo`, `RuleConfig.exactTotalCombo`, `RuleConfig.avoidSkyfallRisk` | `exact_first_combo` / `exact_combo` | 全自动闭环 |
| 008 | `ICON_MAX_COMBO` | **连击上限盾(总计≤N COM)** | `ICON147, ICON148, ICON149, ICON150` | `ICON_MAX_COMBO` → `RuleConfig.maxTotalCombo`, `RuleConfig.avoidSkyfallRisk` | `max_combo` | 全自动闭环 |
| 009 | `ENC_021_COMBO_SEAL` `#21` | **指定连击法印(环绕银章)** | `ICON1472` | `ICON_EXACT_COMBO` → `RuleConfig.exactFirstWaveCombo`, `RuleConfig.avoidSkyfallRisk` | `exact_first_combo` | 全自动闭环 |
| 010 | `ENC_018_FIRST_ELEM_COMBO` `#18` | **首消属性组数盾(不含心)** | `ICON715, ICON714, ICON716, ICON717, ICON718...` | `ICON_MIN_COMBO` → `RuleConfig.minFirstWaveElementalCombo` | `min_first_elem_combo` | 全自动闭环 |
| 011 | `ICON_EQUAL_COMBO` `#09` | **连击相等盾(首消同组数)** | `ICON371, ICON370, ICON225` | `ICON_EQUAL_COMBO` → `RuleConfig.requireEqualPairCombos`, `RuleConfig.equalComboElementsMask`, `RuleConfig.equalPairElemA`, `RuleConfig.equalPairElemB` | `equal_pair_light_dark` | 全自动闭环 |
| 012 | `ICON_WAVE1_KIND` `#57` | **首消相同种类盾(多色法印×)** | `ICON626` | `ICON_WAVE1_KIND` → `RuleConfig.wave1KindMode`, `Wave1KindMode::SameKindHeartWild`, `RuleConfig.exactFirstWaveCombo` | `wave1_same_kind` | 全自动闭环 |
| 013 | `ENC_058_DISTINCT_KIND` `#58` | **首消不同种类盾(同色法印×)** | `ICON625, ICON774, ICON775` | `ICON_WAVE1_KIND` → `RuleConfig.wave1KindMode`, `Wave1KindMode::DistinctKindHeartWild`, `RuleConfig.exactFirstWaveCombo` | `wave1_distinct_kind` | 全自动闭环 |
| 014 | `UI_WAVE1_SAME_DOUBLE_Q` `双?` | **首消指定符石盾(2种各N粒·双?)** | `ICON1685` | `ICON_DIGITAL_COUNT` → `ElementRule.exactFirstWaveOrbs` | `exact_elem_orbs_shield` | Phase2新闭环 |
| 015 | `UI_WAVE1_THREE_Q_ORBS` `三?` | **首消指定符石盾(3种各N粒·三?)** | `ICON1686` | `ICON_DIGITAL_COUNT` → `ElementRule.exactFirstWaveOrbs` | `exact_elem_orbs_shield` | Phase2新闭环 |
| 016 | `ENC_088_WAVE2_COMBO` `#88` | **次批消除盾(第2批=N/≥N)** | `ICON1365, ICON646, ICON647, ICON648, ICON649...` | `ICON_MIN_COMBO` → `RuleConfig.minSecondWaveCombo`, `RuleConfig.exactSecondWaveCombo`, `RuleConfig.requiredSecondWaveElementsMask` | `second_wave_combo` | Phase2新闭环 |
| 017 | `ICON_NO_CASCADE` `#66` | **只能消除首批(禁天降)** | `ICON1378` | `ICON_NO_CASCADE` → `RuleConfig.disableCascades` | `no_cascade` | 全自动闭环 |
| 018 | `ENC_081_COLD_QI` `#81` | **寒之气(禁天降)** | `ICON1549` | `ICON_NO_CASCADE` → `RuleConfig.disableCascades` | `no_cascade` | 全自动闭环 |
| 019 | `ENC_004_TWO_ELEM` `#04` | **二属同消盾** | `ICON093, ICON454, ICON189, ICON847` | `ICON_THREE_ELEMENTS` → `RuleConfig.requiredTotalElementsMask`, `RuleConfig.requiredEnchantedElementsMask`, `RuleConfig.minDistinctElements` | `require_elements` / `require_enchanted_elements` | Phase2新闭环 |
| 020 | `ICON_THREE_ELEMENTS` `#05` | **三属同消盾** | `ICON092, ICON455, ICON191, ICON848, ICON849...` | `ICON_THREE_ELEMENTS` → `RuleConfig.requiredTotalElementsMask`, `RuleConfig.requiredEnchantedElementsMask`, `RuleConfig.minDistinctElements` | `three_elements` / `require_elements` / `require_enchanted_elements` | Phase2新闭环 |
| 021 | `ENC_006_FOUR_ELEM` `#06` | **四属同消盾** | `ICON187, ICON456, ICON192` | `ICON_THREE_ELEMENTS` → `RuleConfig.requiredTotalElementsMask`, `RuleConfig.requiredEnchantedElementsMask`, `RuleConfig.minDistinctElements` | `require_elements` / `require_enchanted_elements` | Phase2新闭环 |
| 022 | `ICON_FIVE_ELEMENTS` `#07` | **五属同消盾(5色盾/环)** | `ICON094, ICON190, ICON199, ICON569, ICON086` | `ICON_FIVE_ELEMENTS` → `RuleConfig.requiredTotalElementsMask`, `RuleConfig.requiredEnchantedElementsMask` | `five_elements` / `five_elements_enchanted` | 全自动闭环 |
| 023 | `ICON_FULL_BOARD_CLEAR` `#11` | **全版消除盾(30珠全清ALL)** | `ICON615` | `ICON_FULL_BOARD_CLEAR` → `RuleConfig.requireFirstWaveFullClear` | `first_wave_full_clear` | 全自动闭环 |
| 024 | `ICON_CLEAR_ALL_ELEMENT` `#12` | **全消盾(首消全某属?ALL)** | `ICON797, ICON798, ICON799, ICON800, ICON801` | `ICON_CLEAR_ALL_ELEMENT` → `ElementRule.clearAllFirstWave` | `clear_all_element` | 全自动闭环 |
| 025 | `UI_CLEAR_ALL_FRAME` `#12框` | **全消盾(灰框纹章/心珠)** | `ICON072, ICON071, ICON073, ICON070, ICON074...` | `ICON_CLEAR_ALL_ELEMENT` → `ElementRule.clearAllFirstWave` | `clear_all_element` | 全自动闭环 |
| 026 | `ICON_DIGITAL_COUNT` `#13` | **首消粒数盾(NUM)** | `ICON1427` | `ICON_DIGITAL_COUNT` → `RuleConfig.exactFirstWaveTotalOrbs` | `digital_orb_count` | 全自动闭环 |
| 027 | `ICON_ELEM_BURST` `#67` | **累积符石盾(星芒N粒)** | `ICON1259, ICON1255, ICON1256, ICON1257, ICON1258...` | `ICON_ELEM_BURST` → `RuleConfig.maximizeElementOrbIndex`, `ElementRule.minTotalOrbs`, `ElementRule.priority` | `elem_burst_shield` | 全自动闭环 |
| 028 | `ENC_064_COND_DRAIN` `#64` | **凝护(条件自残扣血)** | `ICON1326, ICON1320, ICON1321, ICON1322, ICON1323...` | `ICON_ELEM_BURST` → `ElementRule.priority`, `RuleConfig.maximizeElementOrbIndex`, `RuleConfig.requiredTotalElementsMask` | `elem_burst_shield` / `require_elements` | 手选/画笔可用 |
| 029 | `ENC_079_TEMP_CRITICAL` `#79` | **温律临界(温差盾)** | `ICON1083` | `ICON_DIGITAL_COUNT` → `RuleConfig.tempBalance`, `TempBalanceRule.enabled`, `TempBalanceRule.upElem`, `TempBalanceRule.downElem` (+1) | `temp_balance_shield` | Phase2新闭环 |
| 030 | `ENC_089_ICE_BURST` `#89` | **冰魄暴劫(消木避水)** | `ICON1619` | `ICON_ELEM_BURST` → `ElementRule.priority`, `ElementRule.timing`, `MatchTiming::ForbidFirstWaveAllowCascade` | `elem_burst_shield` / `anti_first_wave` | 全自动闭环 |
| 031 | `ENC_090_FLAME_BURST` `#90` | **熔焰焚爆(消水避火)** | `ICON1620` | `ICON_ELEM_BURST` → `ElementRule.priority`, `ElementRule.timing`, `MatchTiming::ForbidFirstWaveAllowCascade` | `elem_burst_shield` / `anti_first_wave` | 全自动闭环 |
| 032 | `ENC_091_WIND_BURST` `#91` | **风刃蔓藤(消火避木)** | `ICON1621` | `ICON_ELEM_BURST` → `ElementRule.priority`, `ElementRule.timing`, `MatchTiming::ForbidFirstWaveAllowCascade` | `elem_burst_shield` / `anti_first_wave` | 全自动闭环 |
| 033 | `ENC_092_HOLY_BURST` `#92` | **圣剑裁决(消暗避光)** | `ICON1622` | `ICON_ELEM_BURST` → `ElementRule.priority`, `ElementRule.timing`, `MatchTiming::ForbidFirstWaveAllowCascade` | `elem_burst_shield` / `anti_first_wave` | 全自动闭环 |
| 034 | `ENC_093_ABYSS_BURST` `#93` | **深渊灭袭(消光避暗)** | `ICON1623` | `ICON_ELEM_BURST` → `ElementRule.priority`, `ElementRule.timing`, `MatchTiming::ForbidFirstWaveAllowCascade` | `elem_burst_shield` / `anti_first_wave` | 全自动闭环 |

#### `005` 最低连击盾(总计≥N COM) (`ICON_MIN_COMBO`)
- **图标与编号**：SKI103~106 等 (总计 ≥1~500 COM)｜无损图池：`ICON103, ICON104, ICON105, ICON106`
- **易混避坑**：红边紫盾为总计 Combo(含天降)；银环五芒星 ICON737~746 为首消最低连击盾，不可混标。
- **权威规则说明**：【最低連擊盾（總計 ≥N COM）】（黑底白字「≥N」+ 金色 COM，无损 ICON103~106 等，涵盖 ≥1..≥500 COM）：本回合总连击数（含首批与次批天降）须达到 N Combo 或以上才能对敌人造成有效伤害；请在下方填入数字 N（自动预设 ≥ COM）。
- **版面实貌**：示意图：连消达标 ≥N Combo（含天降叠珠总计）。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=全回合累计 Combo ≥ N（允许天降叠珠补足）｜波次=全回合累计 (含天降)｜解层=无多层解层
- **解算与 App 入口**：分类=`连击盾 (Combo)`｜入口=策略Tab / 悬浮窗 Drawer ①「连击与次批」→ 最低连击 ≥N｜覆盖=✅ 自动识别+自动挂盾（ONNX 识别 + 数字读数自动挂 min_combo 芯片。）
- **标定台规范**：数字(`>=COM`)
- **141项审查勘误**：移除错误回退 ENC:018，纯无损 ICON103/104/105；区分新增项首消最低连击盾。

#### `006` 首消最低连击盾(银环五芒星 ≥N) (`UI_MIN_FIRST_COMBO`)
- **图标与编号**：SKI737~746 (银环蓝白五芒星 ≥1~≥10)｜无损图池：`ICON739, ICON737, ICON738, ICON740, ICON741, ICON742, ICON743, ICON744, ICON745, ICON746`
- **易混避坑**：与 ICON_EXACT_COMBO (#08 固定连击 =N) 同为银环五芒星基底，但本项右下带「≥N」而非「=N」。
- **权威规则说明**：【首消最低連擊盾（銀環五芒星 ≥N COM）】（银白圆环五芒星 + 数字，无损原图族 ICON737~746，涵盖首消 ≥1..≥10 COM）：仅计算「首批消除」的连击数须达到 N Combo 或以上（次批天降不计入！）；已自动预设严格首消与 ≥ COM，请填入目标数字 N。
- **版面实貌**：示意图：仅计首批消除 Combo ≥ N（红叉标示不计天降）。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=仅首批消除组数 ≥ N（后续天降连击不计入达标判定）｜波次=仅计首批消除 (Wave-1)｜解层=无多层解层
- **解算与 App 入口**：分类=`连击盾 (Combo)`｜入口=策略Tab / 悬浮窗 Drawer ①「连击与次批」→ 首消 ≥N C｜覆盖=✅ 已补齐解算/物理闭环（Phase 2 修复 EnemyIconOnnxClassifier 在 isStrict 时发射 min_first_combo。）
- **标定台规范**：数字(`>=COM`)
- **141项审查勘误**：141项审查新增项 #1：补齐原面板彻底缺失的 10 张原生首消最低连击图标 ICON737~746。

#### `007` 固定连击盾(银环星芒=N) (`ICON_EXACT_COMBO`)
- **图标与编号**：SKI064~069 / 294~297 / 1084~1087 / 1195~1197 / ENC#08｜无损图池：`ICON069, ICON064, ICON065, ICON066, ICON067, ICON068, ICON1084, ICON1085, ICON1086, ICON1087`
- **易混避坑**：与 #21 指定连击法印 (环绕银章) 均限首批精确 Combo，但本项为银环星芒+数字。
- **权威规则说明**：【#08 固定連擊盾（銀環星芒 =N COM）】（银/金星芒圆环 + 黄色数字，无损主图 ICON069，完整涵盖 ICON064~069 / 294~297 / 1195~1197 / 1084~1087）：通常要求「首批消除（或总计）」恰好达成 N Combo（多 1C 或少 1C 皆伤害归 1，部分变体带反击）；请填入精确数字 N（自动预设 = COM）。
- **版面实貌**：官方百科 skill_008/slide_1 标注 1~5 组首批消除实机盘面。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=首批消除组数恰好 = N；超出或不足均无效（需规避意外天降破坏或配合控珠）｜波次=仅计首批消除 (Wave-1)｜解层=无多层解层
- **解算与 App 入口**：分类=`连击盾 (Combo)`｜入口=策略Tab / 悬浮窗 Drawer ①「连击与次批」→ 首消 =N C / 总计 =N C｜覆盖=✅ 自动识别+自动挂盾（已完整支持精确首批/总计 Combo 与天降风险规避。）
- **标定台规范**：数字(`=COM`)
- **141项审查勘误**：合并原 #012/#013，统一无损 ICON069 (+#08) 并纳入 ICON1084~1087，移除错图 ICON1472；右图改 skill_008/slide_1。

#### `008` 连击上限盾(总计≤N COM) (`ICON_MAX_COMBO`)
- **图标与编号**：SKI147~150 / 972~974 / 1299~1300 / 1520~1537 (≤1~≤20 COM)｜无损图池：`ICON147, ICON148, ICON149, ICON150`
- **易混避坑**：红盾「≤N」表示总连击上限，超过上限伤害减至 1（切勿与 ≥N 混标）。
- **权威规则说明**：【連擊上限盾（總計 ≤N COM）】（黑底红字「≤N」+ 橙色 COM，无损主图 ICON147，完整涵盖 ≤1..≤20 COM 全部 27 枚原图）：本回合总连击数（含天降！）不可超过 N Combo，超出则伤害变为 1（部分变体附带反击）；请填入上限数字 N（自动预设 ≤ COM）。
- **版面实貌**：示意图：严格控 C 使其总连击 ≤ N（避免多余天降）。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=全回合累计 Combo ≤ N（含天降，需控制消除避免超 C 降伤至 1）｜波次=全回合累计 (含天降)｜解层=无多层解层
- **解算与 App 入口**：分类=`连击盾 (Combo)`｜入口=策略Tab / 悬浮窗 Drawer ①「连击与次批」→ 上限连击 ≤N｜覆盖=✅ 自动识别+自动挂盾（已完整支持总连击上限与自动防天降风险评分。）
- **标定台规范**：数字(`<=COM`)
- **141项审查勘误**：全量扫描补齐 27 张 APK 原生 ≤1~≤20 图标至训练银行；文案精修为总计含天降。

#### `009` 指定连击法印(环绕银章) (`ENC_021_COMBO_SEAL`)
- **图标与编号**：SKI1472 / ENC#21｜无损图池：`ICON1472`
- **易混避坑**：须与 #46 符石连击零化、#57/#58 种类法印区分：本项为环绕敌身的银白色连击法印，数目即目标首消 C。
- **权威规则说明**：【#21 指定連擊法印（環繞銀章）】（银白雕花圆形法印章，无损 ICON1472）：敌人身旁环绕 N 枚发光银章指示本回合须「首批恰好消除 N Combo」，未达成则无法发动攻击且敌人额外反击；与 #46 符石连击零化不同，有数字请填 =N COM，底层归属 ICON_EXACT_COMBO。
- **版面实貌**：官方百科 skill_021/slide_1 敌身周围环绕 5 枚发光银白法印实机图。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=首批消除恰好等于法印数量 N 组（多消或少消均无法发动攻击且遭反击）｜波次=仅计首批消除 (Wave-1)｜解层=无多层解层
- **解算与 App 入口**：分类=`连击盾 (Combo)`｜入口=策略Tab / 悬浮窗 Drawer ①「连击与次批」→ 首消 =N C｜覆盖=✅ 自动识别+自动挂盾（映射到精确首消 =N Combo 芯片。）
- **标定台规范**：数字(`=COM`)
- **141项审查勘误**：左图升无损 ICON1472 (+#21)；右图改 skill_021/slide_1 环绕法印实图；重写精准机制说明。

#### `010` 首消属性组数盾(不含心) (`ENC_018_FIRST_ELEM_COMBO`)
- **图标与编号**：SKI714~720 (≥4~≥10) / SKI1398~1407 (≥11~≥20) / ENC#18｜无损图池：`ICON715, ICON714, ICON716, ICON717, ICON718, ICON719, ICON720`
- **易混避坑**：与普通 ≥N 连击不同：只计五属水火木光暗首批组数，严格排除心符石！
- **权威规则说明**：【#18 首消屬性組數盾（不含心）】（五色圆环叠加「≥N」数字，无损主图 ICON715，涵盖 ICON714~720 ≥4..≥10 与 ICON1398~1407 ≥11..≥20）：仅计算「首批消除」的水/火/木/光/暗五属性连击组数须 ≥N（同色分多组均计入，但消除心符石不计入！）；请填入数字 N，底层归属 ICON_MIN_COMBO。
- **版面实貌**：官方百科 skill_018/slide_2 展示 4 组属性珠 + 红框排除心珠。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=首批消除水/火/木/光/暗属性符石组数 ≥ N（同色多组计多组，心珠完全不计入）｜波次=仅计首批消除 (Wave-1)｜解层=无多层解层
- **解算与 App 入口**：分类=`连击盾 (Combo)`｜入口=策略Tab / 悬浮窗 Drawer ①「连击与次批」→ 首消属性组数 ≥N (不含心)｜覆盖=✅ 自动识别+自动挂盾（C++20 独立统计 minFirstWaveElementalCombo（严格剔除心珠）。）
- **标定台规范**：数字(`>=COM`)
- **141项审查勘误**：左图升无损 ICON715 (+#18) 覆盖全 17 张原图；移除错误 ICON103 回退；右图改 skill_018/slide_2。

#### `011` 连击相等盾(首消同组数) (`ICON_EQUAL_COMBO`)
- **图标与编号**：SKI371 / SKI370 / SKI225 等 43 张 2~6 珠 COM 原图 / ENC#09｜无损图池：`ICON371, ICON370, ICON225`
- **易混避坑**：严格只计首批消除组数相等（含心珠变体），未指定属性自由消除。
- **权威规则说明**：【#09 連擊相等盾（首消同組數）】（多色符石簇 + COM，无损主图 ICON371，涵盖含心在内的全部 43 枚 2~6 色原图）：严格仅看「首批消除」：图标指定的各属性（可含心珠）连击组数必须完全相等且 ≥1（未指定的其他属性可自由消除），否则伤害变为 1；请勾选图标上的对应属性。
- **版面实貌**：官方百科 skill_009/slide_1 展示水(1)/火(1)/木(1) 首批同等组数绿框。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=首批消除指定 2~6 种符石各自组数必须完全相等（且通常须 ≥1 组）｜波次=仅计首批消除 (Wave-1)｜解层=无多层解层
- **解算与 App 入口**：分类=`连击盾 (Combo)`｜入口=策略Tab / 悬浮窗 Drawer ①「连击与次批」→ 多属首消等 C｜覆盖=✅ 自动识别+自动挂盾（支持 2~6 属通用掩码 equalComboElementsMask（含心珠）。）
- **标定台规范**：属性多选(`elem`)
- **141项审查勘误**：左图升无损 ICON371 (+#09)；右图改 skill_009/slide_1；修正仅计首批且含心珠规则说明。

#### `012` 首消相同种类盾(多色法印×) (`ICON_WAVE1_KIND`)
- **图标与编号**：SKI626 / ENC#57｜无损图池：`ICON626`
- **易混避坑**：与 #58 同色法印互补：本项图标为五彩多色法印+红×（禁用多色 → 须消同一种属+心通用）。
- **权威规则说明**：【#57 首消相同種類盾（多色法印×）】（多色符石叠加白「×」，无损 ICON626）：仅能首批消除「同 1 种属性」符石（心符石常作百搭或不限，依关卡环绕法印数决定目标组数 N），严禁同时首批消除多种不同属性；有数字时填 =N COM。
- **版面实貌**：官方百科 skill_057/slide_2 展示全水+心通用首批同种类消除。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=首批非心消除组须全为同一种属性（心珠作为万能通配符可混消），总组数须达 N｜波次=仅计首批消除 (Wave-1)｜解层=无多层解层
- **解算与 App 入口**：分类=`连击种类盾 (Wave1KindMode)`｜入口=策略Tab / 悬浮窗 Drawer ①「连击与次批」→ 首消同种类 C｜覆盖=✅ 自动识别+自动挂盾（C++20 原生实现 SameKindHeartWild 含心通配规则。）
- **标定台规范**：数字(`=COM`)
- **141项审查勘误**：左图升无损 ICON626 (+#57) 移除错误 ICON797 回退；右图改 skill_057/slide_2。

#### `013` 首消不同种类盾(同色法印×) (`ENC_058_DISTINCT_KIND`)
- **图标与编号**：SKI625 / SKI774~775 (异色3C/5C) / ENC#58｜无损图池：`ICON625, ICON774, ICON775`
- **易混避坑**：与 #57 多色法印互补：本项图标为纯单色蓝法印+红×（禁同色多组 → 须消不同种属+心通用）。
- **权威规则说明**：【#58 首消不同種類盾（同色法印×）】（同色双珠叠加白「×」，无损 ICON625，含 ICON774/775 变体）：首批消除的每种属性最多只能消出 1 组（不可同属性首批消出 2 组以上，心珠可作补充视关卡法印数定 N）；有数字时填 =N COM，底层归属 ICON_WAVE1_KIND。
- **版面实貌**：官方百科 skill_058/slide_1 展示水(1)/木(2)/火(3) 首消各不同种属。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=首批非心消除的每种属性至多 1 组（不可同色消 2 组；心珠可多组作万能通配），总组数须达 N｜波次=仅计首批消除 (Wave-1)｜解层=无多层解层
- **解算与 App 入口**：分类=`连击种类盾 (Wave1KindMode)`｜入口=策略Tab / 悬浮窗 Drawer ①「连击与次批」→ 首消不同种类 C｜覆盖=✅ 自动识别+自动挂盾（C++20 原生实现 DistinctKindHeartWild 含心通配规则。）
- **标定台规范**：数字(`=COM`)
- **141项审查勘误**：左图升无损 ICON625 (+#58) 并归入原错放于种族盾的 ICON774/775；右图改 skill_058/slide_1。

#### `014` 首消指定符石盾(2种各N粒·双?) (`UI_WAVE1_SAME_DOUBLE_Q`)
- **图标与编号**：SKI1685 (8333~8342: 首消2种指定符石各N粒)｜无损图池：`ICON1685`
- **易混避坑**：实为「首批消除 2 种指定属性符石各恰好 N 粒（如水15+火15）」，并非同种类 C 盾；与三? ICON1686 独立成对。
- **权威规则说明**：【首消指定符石盾（2 種各 N 粒 · 雙?）】（暗灰双问号圆珠「? ?」，无损 ICON1685 / SKI1685）：纯 HUD 数值条件盾（无版面特殊珠变化）：要求首批恰好消除 2 种指定属性符石各 N 粒（例如首批消 15 水 + 15 火）；请勾选对应 2 色属性并填入单色粒数 N（单位 NUM），底层归属 ICON_DIGITAL_COUNT。
- **版面实貌**：无版面特殊珠/地形外观变化（纯 HUD 图标 + 指定色与粒数）。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=首批消除所选 2 种属性符石各自恰好 = N 粒（不可多消或少消）｜波次=仅计首批消除 (Wave-1)｜解层=无多层解层
- **解算与 App 入口**：分类=`首批单属精确粒数盾 (ElementRule)`｜入口=策略Tab / 悬浮窗 Drawer ②「数量与属性」→ 多色首批各 =N 粒｜覆盖=✅ 已补齐解算/物理闭环（Phase 2 新增 exact_elem_orbs_shield 快捷芯片并在 evaluator.cpp 补齐 unmetFocusShield 引导。）
- **标定台规范**：属性多选(`elem`) · 数字(`=NUM`)
- **141项审查勘误**：彻底纠偏原误义并剥离三?为独立项；左图纯无损 ICON1685，置 has_board_preview=False。

#### `015` 首消指定符石盾(3种各N粒·三?) (`UI_WAVE1_THREE_Q_ORBS`)
- **图标与编号**：SKI1686 (8343~8352: 首消3种指定符石各N粒)｜无损图池：`ICON1686`
- **易混避坑**：与双? ICON1685 同族，但圆环内为 3 个「?」（要求 3 种属性各恰好 N 粒，如 10+10+10）。
- **权威规则说明**：【首消指定符石盾（3 種各 N 粒 · 三?）】（暗灰三问号圆珠「? ? ?」，无损 ICON1686 / SKI1686）：纯 HUD 数值条件盾（无版面特殊珠变化）：要求首批恰好消除 3 种指定属性符石各 N 粒（例如首批消 10 水 + 10 火 + 10 木）；请勾选对应 3 色属性并填入单色粒数 N（单位 NUM），底层归属 ICON_DIGITAL_COUNT。
- **版面实貌**：无版面特殊珠/地形外观变化（纯 HUD 图标 + 指定色与粒数）。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=首批消除所选 3 种属性符石各自恰好 = N 粒｜波次=仅计首批消除 (Wave-1)｜解层=无多层解层
- **解算与 App 入口**：分类=`首批单属精确粒数盾 (ElementRule)`｜入口=策略Tab / 悬浮窗 Drawer ②「数量与属性」→ 多色首批各 =N 粒｜覆盖=✅ 已补齐解算/物理闭环（Phase 2 新增 exact_elem_orbs_shield 快捷芯片并在 evaluator.cpp 补齐 unmetFocusShield 引导。）
- **标定台规范**：属性多选(`elem`) · 数字(`=NUM`)
- **141项审查勘误**：141项审查新增项 #2：依确认拆分 ICON1686 独立成项，纯无损左图，置 has_board_preview=False。

#### `016` 次批消除盾(第2批=N/≥N) (`ENC_088_WAVE2_COMBO`)
- **图标与编号**：SKI1365 / SKI646~651 (=1~6) / SKI652~657 (≥1~≥6) / ENC#88｜无损图池：`ICON1365, ICON646, ICON647, ICON648, ICON649, ICON650, ICON651, ICON652, ICON653, ICON654, ICON655, ICON656, ICON657`
- **易混避坑**：原误挂为「直排全消」的 ICON646~657 实为本项天降/次批连击盾全族！
- **权威规则说明**：【#88 次批消除盾（第 2 批天降 =N / ≥N）】（三块下落裂石，无损主图 ICON1365，完整涵盖带数字变体 ICON646~651 =1..6 与 ICON652~657 ≥1..≥6）：仅计算「第 2 批（首消后首次叠珠/天降）」的连击数须达成恰好 =N 或 ≥N（首批与第 3 批以后不计入！）；请按实机数字填入 =N 或 ≥N COM，底层归属 ICON_MIN_COMBO。
- **版面实貌**：官方百科 skill_088/slide_1 展示首批消底排后由上排直落形成第 2 批连消。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=必须依靠第 1 批消除后的下落叠珠，在第 2 批（次批）达成 ≥N 或恰好 =N Combo｜波次=严格判定第 2 批 (Wave-2 叠珠)｜解层=无多层解层
- **解算与 App 入口**：分类=`次批消除盾 (SecondWaveCombo)`｜入口=策略Tab / 悬浮窗 Drawer ①「连击与次批」→ 次批叠珠 (≥N / =N 模式)｜覆盖=✅ 已补齐解算/物理闭环（Phase 2 新增 exactSecondWaveCombo (=N) 并在悬浮窗 Drawer ① 补齐漏接的次批控制区。）
- **标定台规范**：数字(`>=COM`)
- **141项审查勘误**：合并原误标的 #010 ICON_COLUMN_CLEAR 与 #022，统一全 13 张无损图标；右图改 skill_088/slide_1。

#### `017` 只能消除首批(禁天降) (`ICON_NO_CASCADE`)
- **图标与编号**：SKI1378 / ENC#66｜无损图池：`ICON1378`
- **易混避坑**：注意本项物理禁绝一切第 2 批及以后的掉落连消（既禁板外天降也禁板内叠珠）！
- **权威规则说明**：【#66 只能消除首批（禁天降）】（下落符石叠加醒目红「✕」，无损 ICON1378）：消除首批符石后，不论盘面原有落珠或上方天降新珠均无法产生任何次批连击（强制仅 1 批结算）；无需勾选属性和数字。
- **版面实貌**：官方百科 skill_066/slide_1 展示消后上方补珠不触发二批消除。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=物理关闭全部第 2 波及以后消除，仅结算首批消除结果｜波次=物理锁死仅首批 (disableCascades=true)｜解层=无多层解层
- **解算与 App 入口**：分类=`天降禁绝物理 (Cascade)`｜入口=策略Tab / 悬浮窗 Drawer ①「连击与次批」→ 禁天降(仅首批)｜覆盖=✅ 自动识别+自动挂盾（模拟器物理关闭第 2 波循环，ONNX 自动识别。）
- **标定台规范**：无额外修饰器
- **141项审查勘误**：左图升无损 ICON1378 (+#66) 修复原缺角；右图改 skill_066/slide_1。

#### `018` 寒之气(禁天降) (`ENC_081_COLD_QI`)
- **图标与编号**：SKI1549 / ENC#81｜无损图池：`ICON1549`
- **易混避坑**：与 #66 同具禁天降物理，但本项属五之气层数体系（归 0 回合末消失），且禁转/禁爆/禁额外增珠。
- **权威规则说明**：【#81 寒之氣（層數光環 · 禁天降）】（三柱幽蓝冰晶，无损 ICON1549）：敌人身上存在寒之气（≥0 层）期间生效 3 条规则：①符石不能被转化/引爆/移除；②不能额外增加符石；③只能消除首批符石（等效禁天降）；层数归 0 时回合末消失。如有层数数字请填入，底层归属 ICON_NO_CASCADE。
- **版面实貌**：示意图：寒之气层数环 + 仅计首批禁天降效果。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=寒之气层数 > 0 期间：无法转化/引爆/移除、无法额外增珠，且只能消除首批符石｜波次=物理锁死仅首批 (disableCascades=true)｜解层=无多层解层
- **解算与 App 入口**：分类=`五气/天降禁绝 (Cascade)`｜入口=策略Tab / 悬浮窗 Drawer ①「连击与次批」→ 禁天降(仅首批)｜覆盖=✅ 自动识别+自动挂盾（自动映射禁天降规则，支持层数标注。）
- **标定台规范**：数字(`NONENONE`)
- **141项审查勘误**：左图升纯无损 ICON1549 (+#81)；开启 digit=True 对齐其余 4 之气；补全官方 3 条完整机制。

#### `019` 二属同消盾 (`ENC_004_TWO_ELEM`)
- **图标与编号**：SKI093 / SKI454 / SKI189 / SKI847 / ENC#04｜无损图池：`ICON093, ICON454, ICON189, ICON847`
- **易混避坑**：剔除错混的双龙图标 ICON091；注意区分纯二属盾与二属强化盾（珠面发光+勾强）。
- **权威规则说明**：【#04 二屬同消盾】（银铜盾内嵌 2 颗不同色符石，无损主图 ICON093，含强化/发光变体 ICON454 / 189 / 847）：本回合必须同时消除图标指定的 2 种属性符石（含天降累计）方可造成有效伤害；请多选对应 2 种属性（默认数值 2；带星芒勾选强化），底层归属 ICON_THREE_ELEMENTS。
- **版面实貌**：示意图：同时消除指定的 2 种属性符石。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=全回合累计同时消除指定 2 种属性符石（强化变体须该 2 属均含强化珠）｜波次=全回合累计 (含天降)｜解层=无多层解层
- **解算与 App 入口**：分类=`多属同消盾 (RequiredElements)`｜入口=策略Tab / 悬浮窗 Drawer ②「数量与属性」→ 6×5 属性矩阵 / 多属必消｜覆盖=✅ 已补齐解算/物理闭环（Phase 2 修复 EnemyIconOnnxClassifier 保留 ICON_THREE_ELEMENTS 神经网络 elemMask 与强化标志。）
- **标定台规范**：属性多选(`elem`) · 数字(`NONENONE`)
- **141项审查勘误**：左图纯无损 ICON093/454/189/847；修复底层 ICON_THREE_ELEMENTS elem=False -> True。

#### `020` 三属同消盾 (`ICON_THREE_ELEMENTS`)
- **图标与编号**：SKI092 / SKI455 / SKI191 / SKI848~854 / ENC#05｜无损图池：`ICON092, ICON455, ICON191, ICON848, ICON849, ICON850, ICON851, ICON852, ICON853, ICON854`
- **易混避坑**：与 #04/#06 同属多属盾家族，需按颜色勾选实际要求的水火木光暗组合及是否强化。
- **权威规则说明**：【#05 三屬同消盾】（银铜盾内嵌 3 颗发光属性符石，无损主图 ICON092，含强化/发光变体 ICON455 / 191 / 848~854）：本回合必须同时消除图标指定的 3 种（或任意 3 种）属性符石（含天降累计）方可造成有效伤害；请多选对应属性色（默认数值 3；带星芒勾选强化）。
- **版面实貌**：示意图：同时消除指定的 3 种属性符石（含银盾发光三珠变体）。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=全回合累计同时消除指定 3 种属性符石（强化版须含强化珠）｜波次=全回合累计 (含天降)｜解层=无多层解层
- **解算与 App 入口**：分类=`多属同消盾 (RequiredElements)`｜入口=策略Tab / 悬浮窗 Drawer ②「数量与属性」→ 三属/指定属性必消｜覆盖=✅ 已补齐解算/物理闭环（Phase 2 修复 EnemyIconOnnxClassifier 不再丢弃 elemMask/isEnchanted。）
- **标定台规范**：属性多选(`elem`) · 数字(`NONENONE`)
- **141项审查勘误**：左图全系无损 ICON092/455/191/848~854；修复 schema_v3 L232 elem=True；清洗 3 条误检 DB 框。

#### `021` 四属同消盾 (`ENC_006_FOUR_ELEM`)
- **图标与编号**：SKI187 / SKI456 / SKI192 (水火木光强化) / ENC#06｜无损图池：`ICON187, ICON456, ICON192`
- **易混避坑**：已修正历史笔误：ICON192 实为「水火木光强化盾」(W|F|G|L) 而非含心珠！
- **权威规则说明**：【#06 四屬同消盾】（银铜盾内嵌 4 颗属性符石，无损主图 ICON187，含强化变体 ICON456 / 192 水火木光强化）：本回合必须同时消除图标指定的 4 种属性符石（含天降累计）方可造成有效伤害；请多选对应属性色（默认数值 4），底层归属 ICON_THREE_ELEMENTS。
- **版面实貌**：示意图：同时消除指定的 4 种属性符石。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=全回合累计同时消除指定 4 种属性符石（强化版须含强化珠）｜波次=全回合累计 (含天降)｜解层=无多层解层
- **解算与 App 入口**：分类=`多属同消盾 (RequiredElements)`｜入口=策略Tab / 悬浮窗 Drawer ②「数量与属性」→ 指定 4 属必消｜覆盖=✅ 已补齐解算/物理闭环（Phase 2 修复后精确透传 4 色掩码与强化要求。）
- **标定台规范**：属性多选(`elem`) · 数字(`NONENONE`)
- **141项审查勘误**：剔除错图 ICON093；同步修复 gen_icon_templates_complete.py L122 ICON192 笔误。

#### `022` 五属同消盾(5色盾/环) (`ICON_FIVE_ELEMENTS`)
- **图标与编号**：SKI094 / SKI190 / SKI199 / SKI569 / SKI086 / ENC#07｜无损图池：`ICON094, ICON190, ICON199, ICON569, ICON086`
- **易混避坑**：ICON199 金盾与 ICON569 发光方框实为 5 珠（无心珠），原虚构「六色盾」已删除并归入本项。
- **权威规则说明**：【#07 五屬同消盾（5 色盾 / 五色環）】（银/金盾内嵌水火木光暗 5 颗符石或五色环，无损主图 ICON094，完整涵盖 ICON190 / 199 / 569 / 086）：本回合必须同时消除水、火、木、光、暗全部 5 种属性符石（已自动预设五属）；若图标带强化星芒请同步勾选「强化限定(E)」。
- **版面实貌**：示意图：水火木光暗五属同消（勾选强化即五属强化盾）。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=全回合累计同时消除水、火、木、光、暗全部 5 种属性符石（强化版 5 属皆须含强化珠）｜波次=全回合累计 (含天降)｜解层=无多层解层
- **解算与 App 入口**：分类=`多属同消盾 (RequiredElements)`｜入口=策略Tab / 悬浮窗 Drawer ②「数量与属性」→ 五属盾 / 五属强化盾｜覆盖=✅ 自动识别+自动挂盾（已完整支持五属盾/五属强化盾自动识别与解算。）
- **标定台规范**：无额外修饰器
- **141项审查勘误**：合并原虚构 #029 六色盾图池 ICON199/569；预置五属 preset_elem；迁移清理 30 条待审误标。

#### `023` 全版消除盾(30珠全清ALL) (`ICON_FULL_BOARD_CLEAR`)
- **图标与编号**：SKI615 / SI480 / ENC#11｜无损图池：`ICON615`
- **易混避坑**：仅指全盘 30 粒符石（6×5 全版）首批 100% 消除，勿与 #12 单属全消混标。
- **权威规则说明**：【#11 全版消除盾（30 珠全清 ALL）】（多色符石叠加亮白「ALL」，无损 ICON615 / SKI615 / SI480）：必须仅靠「首批消除（不含天降）」将版面上全部 30 粒（或 48 粒）符石一次性完全清空 0 残留才能破盾；无需勾选单属性。
- **版面实貌**：示意图：整盘 30 粒符石于首批全部消除无任何残留。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=首批消除清空盘面全部 30 粒（或全部可消）符石，不可依赖天降补消｜波次=仅计首批消除 (Wave-1)｜解层=无多层解层
- **解算与 App 入口**：分类=`全版消除盾 (FullClear)`｜入口=策略Tab / 悬浮窗 Drawer ②「数量与属性」→ 首消全版｜覆盖=✅ 自动识别+自动挂盾（已完整支持首消全版硬约束与自动识别。）
- **标定台规范**：无额外修饰器
- **141项审查勘误**：左图升纯无损 ICON615 (+#11)；接收 #028/#031 迁入的 13 个真实 ALL 框。

#### `024` 全消盾(首消全某属?ALL) (`ICON_CLEAR_ALL_ELEMENT`)
- **图标与编号**：SKI797~801 (水火木光暗 ?ALL) / ENC#12｜无损图池：`ICON797, ICON798, ICON799, ICON800, ICON801`
- **易混避坑**：严防混入红叉禁全消 ICON1626~1628 与移除攻击黑旋涡 ICON381~385。
- **权威规则说明**：【#12 全消盾（首消全某屬 ?+ALL 版）】（暗灰框问号/单珠叠加「ALL」，无损主图 ICON797，涵盖五色 ICON797~801，切勿混入红叉禁全消 ICON1626~1628）：必须「首批消除」版面上所有指定属性符石（首批结算后场上不可残留 1 粒该色珠）方可破盾；请务必勾选对应属性色（灰框单属纹章/心珠请选下方 #12框）。
- **版面实貌**：示意图：首批消光场上全部指定属性符石（0 残留）。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=首批消除清空盘面上现有的全部该属性符石（0 残留，不含后续天降新落珠）｜波次=仅计首批消除 (Wave-1)｜解层=无多层解层
- **解算与 App 入口**：分类=`单属全消盾 (ElementRule)`｜入口=策略Tab / 悬浮窗 Drawer ②「6×5 属性矩阵」→ 该属「全消」｜覆盖=✅ 自动识别+自动挂盾（支持单属及多敌同波多属掩码合并全消。）
- **标定台规范**：属性多选(`elem`)
- **141项审查勘误**：剔除误混的黑旋涡 ICON381；规范 15 个灰框已审框归属 UI_CLEAR_ALL_FRAME。

#### `025` 全消盾(灰框纹章/心珠) (`UI_CLEAR_ALL_FRAME`)
- **图标与编号**：SKI070~074 (五属灰框纯纹章) / SKI116 (满格心珠) / SKI1190~1194｜无损图池：`ICON072, ICON071, ICON073, ICON070, ICON074, ICON116`
- **易混避坑**：与 #12 ?ALL (ICON797~801) 规则相同，仅图标为经典灰框纯纹章/满心；切勿与四角金爪单次盾 ICON046~050/145 混标！
- **权威规则说明**：【#12框 全消盾（灰框紋章 / 心珠 · 現代實機版）】（暗灰方框内五属纯纹章 ICON072 水 / 071 火 / 073 木 / 070 光 / 074 暗 [副本 1190~1194] 或满格心珠 ICON116）：实机最高频的「首消全水/火/木/光/暗/心盾」，要求首批 0 残留消除全部该色符石；请务必勾选对应属性色！（避坑：带四角金爪的 046~050/145 为旧单次符石盾、776~781 为复制转属，均非本项）。
- **版面实貌**：示意图：首批消光场上全部指定属性/心符石（0 残留）。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=首批消除清空盘面上全部该属性/心符石（0 残留）｜波次=仅计首批消除 (Wave-1)｜解层=无多层解层
- **解算与 App 入口**：分类=`单属全消盾 (ElementRule)`｜入口=策略Tab / 悬浮窗 Drawer ②「6×5 属性矩阵」→ 该属「全消」｜覆盖=✅ 自动识别+自动挂盾（底层与 ICON_CLEAR_ALL_ELEMENT 共享全消解算闭环。）
- **标定台规范**：属性多选(`elem`)
- **141项审查勘误**：左图彻底纠偏为全 6 色真身 ICON072/071/073/070/074/116（踢金爪 ICON145/047）；18/18 已审全保留。

#### `026` 首消粒数盾(NUM) (`ICON_DIGITAL_COUNT`)
- **图标与编号**：SKI1427 / ENC#13｜无损图池：`ICON1427`
- **易混避坑**：不限属性、只计首批总消除粒数恰好 = N；与 #67 累积星芒 N 粒（指定属可跨回合累计）不同。
- **权威规则说明**：【#13 首消粒數盾（NUM 銅盾）】（红铜盾印白字「NUM」+ 数字，无损 ICON1427）：严格仅计算「首批消除」的全体符石总粒数（不区分属性色！与 #67 单属累积星芒盾区分）须恰好等于（或 ≥/≤）目标粒数 N 才能破盾；请填入数字 N（预设 = NUM）。
- **版面实貌**：官方百科 skill_013/slide_1 绿框 26 粒混色首批消除 + 发光 26 银环。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=首批消除所有颜色符石总粒数恰好 = N（不可多 1 粒也不可少 1 粒）｜波次=仅计首批消除 (Wave-1)｜解层=无多层解层
- **解算与 App 入口**：分类=`数字粒数盾 (ExactTotalOrbs)`｜入口=策略Tab / 悬浮窗 Drawer ②「数量与属性」→ 数字盾 =N 颗｜覆盖=✅ 自动识别+自动挂盾（ONNX 读数自动挂 digital_orb_count，C++20 精确搜索总粒数。）
- **标定台规范**：数字(`=NUM`)
- **141项审查勘误**：左图升无损 ICON1427 (+#13)；右图改 skill_013/slide_1；关闭误开的 elem=False；接收 #036 迁入的 NUM 17 框。

#### `027` 累积符石盾(星芒N粒) (`ICON_ELEM_BURST`)
- **图标与编号**：SKI1255~1259 / SKI1495 / SKI1502 (心) / SKI1503 (空心) / ENC#67｜无损图池：`ICON1259, ICON1255, ICON1256, ICON1257, ICON1258, ICON1495, ICON1502, ICON1503`
- **易混避坑**：严禁混入血红利齿刺血图标 ICON1505~1510（已移出本类归位珠#20 刺血）。
- **权威规则说明**：【#67 累積符石盾（八角星芒 N 粒）】（各色八角星芒符石 + 数字，无损主图 ICON1259，完整涵盖 8 枚星芒 ICON1255~1259 / 1495 / 1502 心 / 1503 空心，严禁混入刺血红牙 ICON1505~1510）：须在单回合或跨回合累计消除 N 粒指定属性符石方可击破护盾；请勾选对应属性色并填入剩余粒数 N。
- **版面实貌**：官方百科 skill_067/slide_1 白框暗珠 + 30 粒紫星芒护盾光环。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=全回合单次或跨回合累计消除指定属性达 N 粒破盾（尽量最大化消除该属符石）｜波次=全回合累计 (含天降，可跨回合)｜解层=无多层解层
- **解算与 App 入口**：分类=`累积属性粒数盾 (ElementBurst)`｜入口=策略Tab / 悬浮窗 Drawer ②「数量与属性」→ 累积某属最大化 / 6×5 矩阵高优｜覆盖=✅ 自动识别+自动挂盾（ONNX 识别属性与数字自动拉高该属消珠权重最大化消珠。）
- **标定台规范**：属性多选(`elem`) · 数字(`NONENUM`)
- **141项审查勘误**：补全 8 张无损八芒星原图族并剔除错混刺血 ICON1505~1510；右图改 skill_067/slide_1。

#### `028` 凝护(条件自残扣血) (`ENC_064_COND_DRAIN`)
- **图标与编号**：SKI1320~1328 (1/2/5/10/20/25/50/100% 及裸弯镰) / ENC#64｜无损图池：`ICON1326, ICON1320, ICON1321, ICON1322, ICON1323, ICON1324, ICON1325, ICON1327, ICON1328`
- **易混避坑**：白色弯镰为凝护（常规攻击无效，满足特定消珠条件令敌人自残扣指定 % 血）。
- **权威规则说明**：【#64 凝護（條件自殘扣血）】（黑底弯白镰刃 + 百分比，无损主图 ICON1326，完整涵盖 9 枚镰刃 ICON1320~1328：1/2/5/10/20/25/50/100% 及裸镰）：纯 HUD 机制（无版面特殊珠变化）：敌人常规受击伤害归 0，须达成指定消珠/连击条件触发凝护扣除敌人固定百分比生命力；按需勾选属性与百分比数字（PCT），底层归属 ICON_ELEM_BURST。
- **版面实貌**：无版面特殊珠/地形外观变化（纯 HUD 弯镰+百分比图标）。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=常规攻击对敌无效，须按关卡条件（如消除指定属性/强化/连击）触发敌人自扣指定 % 生命｜波次=按关卡条件（多为全回合或首批）｜解层=无多层解层
- **解算与 App 入口**：分类=`条件自残护盾 (复合配置)`｜入口=策略Tab / 悬浮窗 Drawer ② 按条件组合对应属性/连击盾｜覆盖=🟡 支持手动选盾/盘面画笔（凝护具体触发条件随关卡不同，弹窗 OCR 自动解析具体条件或由用户组合对应属性/连击芯片。）
- **标定台规范**：属性多选(`elem`) · 数字(`NONEPCT`)
- **141项审查勘误**：左图升无损 ICON1326 (+#64) 收全 9 张弯镰；移除误导紫珠右图 (has_board_preview=False)；开启 digit=True (PCT)。

#### `029` 温律临界(温差盾) (`ENC_079_TEMP_CRITICAL`)
- **图标与编号**：SKI1083 / ENC#79｜无损图池：`ICON1083`
- **易混避坑**：盘面右侧带垂直红蓝温度计条；首批消除降温/升温二属粒数决定温度偏移。
- **权威规则说明**：【#79 溫律臨界（溫度計溫差盾）】（蓝底白色温度计，无损 ICON1083）：场景双属温度计机制：仅计算「首批消除」，消除升温属性（常为火）升温、消除降温属性（常为水）降温，须使回合结束温度落在目标临界区间（如 ±0 或指定温差），否则全队攻击归 0；无需单选属性，有临界数可填入数字，底层归属 ICON_DIGITAL_COUNT。
- **版面实貌**：官方百科 skill_079/slide_1 红虚框 6 火 + 蓝虚框 6 水 + 垂直温度计实貌。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=首批消除升温属（常火）增温、降温属（常水）降温，须令结算后温度落于绿色临界区间（否则全队攻归 0）｜波次=仅计首批消除 (Wave-1)｜解层=无多层解层
- **解算与 App 入口**：分类=`温律临界平衡盾 (TempBalanceRule)`｜入口=策略Tab / 悬浮窗 Drawer ②「数量与属性」→ 温律临界 (升温色/降温色/目标差 Δ)｜覆盖=✅ 已补齐解算/物理闭环（Phase 2 新增 C++20 TempBalanceRule 双向粒数差硬约束与 App 温律临界解盾控件。）
- **标定台规范**：数字(`NONENONE`)
- **141项审查勘误**：左图升无损 ICON1083 (+#79)；右图改 skill_079/slide_1；关闭 elem=False，保留数值标注。

#### `030` 冰魄暴劫(消木避水) (`ENC_089_ICE_BURST`)
- **图标与编号**：SKI1619 / ENC#89｜无损图池：`ICON1619`
- **易混避坑**：五属死亡自爆家族：消克制属减自爆%，消本属加自爆%；本项为冰魄（消木减%、避水）。
- **权威规则说明**：【#89 冰魄暴劫（消木避水 · 死亡自爆 %）】（蓝色冰锥雨，无损 ICON1619）：敌人死亡后按当前百分比对召唤师发动自爆扣血；首批每消除指定木符石降低自爆 %、首批消除水符石则增加自爆 %（请尽量消木避水）；有百分比数值请填入（单位 PCT），底层归属 ICON_ELEM_BURST。
- **版面实貌**：示意图：消木降冰魄自爆 %、避消水防止自爆倍率上升。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=首批每消 1 粒木珠减自爆 %，每消 1 粒水珠增自爆 %；敌死按当前 % 扣召唤师血｜波次=仅计首批消除 (Wave-1)｜解层=无多层解层
- **解算与 App 入口**：分类=`五属自爆控色 (ElementRule)`｜入口=策略Tab / 悬浮窗 Drawer ②「6×5 属性矩阵」→ 木高优 + 水反首消/避消｜覆盖=✅ 自动识别+自动挂盾（可直接用 6×5 属性矩阵组合「高优木 + 避消水」精确压低自爆百分比。）
- **标定台规范**：数字(`NONEPCT`)
- **141项审查勘误**：左图升无损 ICON1619 (+#89)；关 elem 开 digit (PCT)；按官方死亡自爆机制重写文案。

#### `031` 熔焰焚爆(消水避火) (`ENC_090_FLAME_BURST`)
- **图标与编号**：SKI1620 / ENC#90｜无损图池：`ICON1620`
- **易混避坑**：五属自爆家族之火版：消水减%、避火。
- **权威规则说明**：【#90 熔焰焚爆（消水避火 · 死亡自爆 %）】（炽热金色火球漩涡，无损 ICON1620）：敌人死亡后按当前百分比对召唤师发动自爆扣血；首批每消除水符石降低自爆 %、首批消除火符石则增加自爆 %（请尽量消水避火）；有百分比数值请填入（单位 PCT），底层归属 ICON_ELEM_BURST。
- **版面实貌**：示意图：消水降熔焰自爆 %、避消火防升 %。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=首批每消 1 粒水珠减自爆 %，每消 1 粒火珠增自爆 %｜波次=仅计首批消除 (Wave-1)｜解层=无多层解层
- **解算与 App 入口**：分类=`五属自爆控色 (ElementRule)`｜入口=策略Tab / 悬浮窗 Drawer ②「6×5 属性矩阵」→ 水高优 + 火反首消/避消｜覆盖=✅ 自动识别+自动挂盾（通过属性矩阵组合水高优+避消火实现控温防自爆。）
- **标定台规范**：数字(`NONEPCT`)
- **141项审查勘误**：左图升无损 ICON1620 (+#90)；关 elem 开 digit (PCT)；按官方机制重写文案。

#### `032` 风刃蔓藤(消火避木) (`ENC_091_WIND_BURST`)
- **图标与编号**：SKI1621 / ENC#91｜无损图池：`ICON1621`
- **易混避坑**：五属自爆家族之木版：消火减%、避木。
- **权威规则说明**：【#91 風刃蔓藤（消火避木 · 死亡自爆 %）】（翠绿风刃旋风，无损 ICON1621）：敌人死亡后按当前百分比对召唤师发动自爆扣血；首批每消除火符石降低自爆 %、首批消除木符石则增加自爆 %（请尽量消火避木）；有百分比数值请填入（单位 PCT），底层归属 ICON_ELEM_BURST。
- **版面实貌**：示意图：消火降风刃自爆 %、避消木防升 %。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=首批每消 1 粒火珠减自爆 %，每消 1 粒木珠增自爆 %｜波次=仅计首批消除 (Wave-1)｜解层=无多层解层
- **解算与 App 入口**：分类=`五属自爆控色 (ElementRule)`｜入口=策略Tab / 悬浮窗 Drawer ②「6×5 属性矩阵」→ 火高优 + 木反首消/避消｜覆盖=✅ 自动识别+自动挂盾（通过属性矩阵组合火高优+避消木实现防自爆。）
- **标定台规范**：数字(`NONEPCT`)
- **141项审查勘误**：左图升无损 ICON1621 (+#91) 修复左侧藤蔓切边缺口；关 elem 开 digit (PCT)。

#### `033` 圣剑裁决(消暗避光) (`ENC_092_HOLY_BURST`)
- **图标与编号**：SKI1622 / ENC#92｜无损图池：`ICON1622`
- **易混避坑**：五属自爆家族之光版：消暗减%、避光。
- **权威规则说明**：【#92 聖劍裁決（消暗避光 · 死亡自爆 %）】（金色交叉圣剑光芒，无损 ICON1622）：敌人死亡后按当前百分比对召唤师发动自爆扣血；首批每消除暗符石降低自爆 %、首批消除光符石则增加自爆 %（请尽量消暗避光）；有百分比数值请填入（单位 PCT），底层归属 ICON_ELEM_BURST。
- **版面实貌**：示意图：消暗降圣剑自爆 %、避消光防升 %。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=首批每消 1 粒暗珠减自爆 %，每消 1 粒光珠增自爆 %｜波次=仅计首批消除 (Wave-1)｜解层=无多层解层
- **解算与 App 入口**：分类=`五属自爆控色 (ElementRule)`｜入口=策略Tab / 悬浮窗 Drawer ②「6×5 属性矩阵」→ 暗高优 + 光反首消/避消｜覆盖=✅ 自动识别+自动挂盾（通过属性矩阵组合暗高优+避消光实现防自爆。）
- **标定台规范**：数字(`NONEPCT`)
- **141项审查勘误**：左图升无损 ICON1622 (+#92) 修复左边缘缺口；关 elem 开 digit (PCT)。

#### `034` 深渊灭袭(消光避暗) (`ENC_093_ABYSS_BURST`)
- **图标与编号**：SKI1623 / ENC#93｜无损图池：`ICON1623`
- **易混避坑**：五属自爆家族之暗版：消光减%、避暗。
- **权威规则说明**：【#93 深淵滅襲（消光避暗 · 死亡自爆 %）】（紫黑深渊漩涡，无损 ICON1623）：敌人死亡后按当前百分比对召唤师发动自爆扣血；首批每消除光符石降低自爆 %、首批消除暗符石则增加自爆 %（请尽量消光避暗）；有百分比数值请填入（单位 PCT），底层归属 ICON_ELEM_BURST。
- **版面实貌**：示意图：消光降深渊自爆 %、避消暗防升 %。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=首批每消 1 粒光珠减自爆 %，每消 1 粒暗珠增自爆 %｜波次=仅计首批消除 (Wave-1)｜解层=无多层解层
- **解算与 App 入口**：分类=`五属自爆控色 (ElementRule)`｜入口=策略Tab / 悬浮窗 Drawer ②「6×5 属性矩阵」→ 光高优 + 暗反首消/避消｜覆盖=✅ 自动识别+自动挂盾（通过属性矩阵组合光高优+避消暗实现防自爆。）
- **标定台规范**：数字(`NONEPCT`)
- **141项审查勘误**：左图升无损 ICON1623 (+#93)；关 elem 开 digit (PCT)；按官方死亡自爆重写文案。

### 2.3 强化·加护·7族·禁消（`PROT_RACE_FORBID` · 共 17 项）

| # | `ui_id` / 百科号 | 敌技名称 | 无损图标族 / SKI | 底层 V4 类 & C++20 求解器符号 | App 解盾芯片 / 画笔 | 覆盖状态 |
|---:|---|---|---|---|---|---|
| 035 | `ICON_ENCHANTED_BREAKTHROUGH` `#03` | **强化突破盾(五芒星盾)** | `ICON087` | `ICON_ENCHANTED_BREAKTHROUGH` → `RuleConfig.requireAnyEnchantedOrb`, `RuleConfig.requiredEnchantedElementsMask`, `ElementRule.requireEnchanted` | `require_enchanted_elements` / `any_enchanted_orb_shield` | Phase2新闭环 |
| 036 | `ICON_ORB_PROTECTION` `珠#06` | **符石加护(青白十字盾)** | `ICON721` | `ICON_ORB_PROTECTION` → `ElementPriority::KeepAtLeastOne`, `TileFlagBits::BlessedShield` | `keep_element_at_least_one` / 🖌️加护留底 (BlessedShield) | Phase2新闭环 |
| 037 | `ICON_ANTI_FIRST_WAVE` `#10` | **反首消盾(无箭头·纯减伤)** | `ICON1465, ICON1466, ICON1467, ICON1468, ICON1469...` | `ICON_ANTI_FIRST_WAVE` → `ElementRule.timing`, `MatchTiming::ForbidFirstWaveAllowCascade` | `anti_first_wave` | 全自动闭环 |
| 038 | `UI_ANTI_FIRST_COUNTER` `#10反` | **反首消反击盾(带反弹箭头)** | `ICON418, ICON419, ICON420, ICON421, ICON422...` | `ICON_ANTI_FIRST_WAVE` → `ElementRule.timing`, `MatchTiming::ForbidFirstWaveAllowCascade` | `anti_first_wave` | 全自动闭环 |
| 039 | `UI_ANTI_FW_BROKEN_SHIELD` `#10化` | **反首消·化血盾(金旋涡无箭头)** | `ICON1648, ICON1649, ICON1650, ICON1651, ICON1652...` | `ICON_ANTI_FIRST_WAVE` → `ElementRule.timing`, `MatchTiming::ForbidFirstWaveAllowCascade` | `anti_first_wave` | 全自动闭环 |
| 040 | `ENC_046_COMBO_NULLIFY` `#46` | **符石连击零化** | `ICON832, ICON827, ICON828, ICON829, ICON830...` | `ICON_ANTI_FIRST_WAVE` → `ElementRule.timing`, `MatchTiming::ForbidFirstWaveAllowCascade` | `anti_first_wave` | 全自动闭环 |
| 041 | `ENC_062_RECOVERY_REVERSAL` `#62` | **回复颠倒(消心反伤)** | `ICON533, ICON1130` | `ICON_FORBID_ALL` → `ElementRule.timing`, `MatchTiming::ForbidAll` | `forbid_all_heart` / `forbid_all` | 全自动闭环 |
| 042 | `ICON_UNMATCHABLE` `#23` | **符石禁咒(无法消除)** | `ICON111, ICON107, ICON108, ICON109, ICON110...` | `ICON_UNMATCHABLE` → `RuleConfig.unmatchableElementsMask` | `unmatchable_elements` | 全自动闭环 |
| 043 | `ICON_WEAKENED_FORBID` `珠#07` | **弱化符石/弱化锁定** | `ICON268, ICON263, ICON264, ICON265, ICON266...` | `ICON_WEAKENED_FORBID` → `RuleConfig.forbidWeakenedOrbs`, `Variant::Weakened` | `forbid_weakened_orb` / 🖌️弱化珠 (Weakened) | 全自动闭环 |
| 044 | `RACE_SHIELD_GOD` | **神族符石盾** | `ICON413` | `ICON_RACE_SHIELD` → `RuleConfig.requiredRaceTypesMask`, `RaceType::God` | `race_orb_shield` / 🖌️种族珠·神族 (RaceType::God) | 全自动闭环 |
| 045 | `RACE_SHIELD_DEMON` | **魔族符石盾** | `ICON410` | `ICON_RACE_SHIELD` → `RuleConfig.requiredRaceTypesMask`, `RaceType::Demon` | `race_orb_shield` / 🖌️种族珠·魔族 (RaceType::Demon) | 全自动闭环 |
| 046 | `RACE_SHIELD_HUMAN` | **人类符石盾** | `ICON414` | `ICON_RACE_SHIELD` → `RuleConfig.requiredRaceTypesMask`, `RaceType::Human` | `race_orb_shield` / 🖌️种族珠·人类 (RaceType::Human) | 全自动闭环 |
| 047 | `RACE_SHIELD_BEAST` | **兽族符石盾** | `ICON416` | `ICON_RACE_SHIELD` → `RuleConfig.requiredRaceTypesMask`, `RaceType::Beast` | `race_orb_shield` / 🖌️种族珠·兽类 (RaceType::Beast) | 全自动闭环 |
| 048 | `RACE_SHIELD_DRAGON` | **龙族符石盾** | `ICON411` | `ICON_RACE_SHIELD` → `RuleConfig.requiredRaceTypesMask`, `RaceType::Dragon` | `race_orb_shield` / 🖌️种族珠·龙类 (RaceType::Dragon) | 全自动闭环 |
| 049 | `RACE_SHIELD_ELF` | **妖精符石盾** | `ICON412` | `ICON_RACE_SHIELD` → `RuleConfig.requiredRaceTypesMask`, `RaceType::Elf` | `race_orb_shield` / 🖌️种族珠·妖精 (RaceType::Elf) | 全自动闭环 |
| 050 | `RACE_SHIELD_MACHINA` | **机械族符石盾** | `ICON415` | `ICON_RACE_SHIELD` → `RuleConfig.requiredRaceTypesMask`, `RaceType::Machina` | `race_orb_shield` / 🖌️种族珠·机械族 (RaceType::Machina) | 全自动闭环 |
| 051 | `UI_FORBID_RACE_ORB` `避族` | **消种族符石弱攻(避消·彩虹盾)** | `ICON1491, ICON1488, ICON1489, ICON1490, ICON1492...` | `ICON_FORBID_ALL` → `RuleConfig.forbidRaceTypesMask` | `forbid_race_orb_shield` / 🖌️种族珠(神/魔/人/兽/龙/妖/机) | Phase2新闭环 |

#### `035` 强化突破盾(五芒星盾) (`ICON_ENCHANTED_BREAKTHROUGH`)
- **图标与编号**：SKI087 / ENC#03｜无损图池：`ICON087`
- **易混避坑**：彻底剔除曾误混入本类的金裂石 ICON151（实为风化符石先兆）。
- **权威规则说明**：【#03 強化突破盾（五芒星盾）】（银绿盾内发光五芒星，无损 ICON087，严禁混入风化金裂石 ICON151）：各属性独立判定：发动攻击的成员必须消除对应属性的「强化符石（+）」才能对该敌人造成正常伤害，否则该属性伤害变为 1；已自动勾选「强化限定(E)」，无需单选属性色。
- **版面实貌**：官方百科 skill_003/slide_1 展示消除含强化符石破盾对勾实貌。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=各属性独立判定：消除该属性符石中必须至少含 1 粒强化符石，否则该属性攻击伤害减至 1｜波次=全回合累计 (含天降)｜解层=无多层解层
- **解算与 App 入口**：分类=`强化突破盾 (Enchanted)`｜入口=策略Tab / 悬浮窗 Drawer ②「数量与属性」→ 强化突破盾 / 指定强化｜覆盖=✅ 已补齐解算/物理闭环（Phase 2 修复 EnemyIconOnnxClassifier 死芯片名 specific_enchanted_shield -> require_enchanted_elements。）
- **标定台规范**：无额外修饰器
- **141项审查勘误**：左图纯无损 ICON087 (+#03)；右图改 skill_003/slide_1；删除伪项 #046 并清理误混 ICON151。

#### `036` 符石加护(青白十字盾) (`ICON_ORB_PROTECTION`)
- **图标与编号**：SKI721 / 符石状态 珠#06｜无损图池：`ICON721`
- **易混避坑**：与深蓝光滑竖脊盾 #20 %防御盾 (ICON143) 极易混淆！加护盾为浅青白发光十字盾，严防混入紫色圆章 ICON464~489（虚之印记）。
- **权威规则说明**：【珠#06 符石加護（青白十字盾）】（青白发光十字金属盾，无损 ICON721 / SKI721，严禁混入虚之印记 ICON468 或深蓝防御盾 ICON143）：版面受加护的符石包裹发光银白大盾牌，不可被引爆、移除或直接转化；对应敌技常要求回合结束盘面保留 ≥1 粒加护珠（切忌消光！）。可按需勾选属性色。
- **版面实貌**：官方 status_06/orb_0.png 浅青白半透明盾罩覆盖的加护水珠实貌。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=加护符石不可被转化/引爆/移除；场上未消光保留至少 1 粒加护符石才可对敌造成伤害（切忌消光！）｜波次=回合结算后盘面残留判定｜解层=无多层解层
- **解算与 App 入口**：分类=`符石加护留底 (KeepAtLeastOne)`｜入口=策略Tab / 悬浮窗 Drawer ②「留底 ≥1」+ 盘面编辑器「加护留底」画笔｜覆盖=✅ 已补齐解算/物理闭环（Phase 2 纠正 TosRunestoneStatusCatalog 将加护误标为 PRIORITY 逼着消光的严重 Bug，并在编辑器补齐加护画笔。）
- **标定台规范**：属性多选(`elem`)
- **141项审查勘误**：左图纠偏为真身无损 ICON721 (珠#06)；删除误猜伪项 ICON1055；抢救回 6 个误标为 #20 的已审框，迁出 4 个紫色虚印框。

#### `037` 反首消盾(无箭头·纯减伤) (`ICON_ANTI_FIRST_WAVE`)
- **图标与编号**：SKI1465~1470 (六色银盾无箭头) / ENC#10｜无损图池：`ICON1465, ICON1466, ICON1467, ICON1468, ICON1469, ICON1470`
- **易混避坑**：#10 反首消 2×2 矩阵之一（无箭头+银盾 = 纯减伤/化血无反击）；切勿与带白色反弹箭头 #10反 混标！
- **权威规则说明**：【#10 反首消盾（無箭頭 · 純減傷）】（银铜盾 + 属性珠、无白色反弹箭头，无损全 6 色族 ICON1465~1470）：【#10 四象限①】首批消除指定属性符石时，敌人承受伤害变为 1（不触发反击；次批天降消除该色则正常有效！）；请务必勾选盾内属性色。
- **版面实貌**：官方百科 skill_010/slide_1 绿对勾演示：避开首批消水，改由第 2 批天降消水破盾。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=严禁首批消除指定属性符石（否则伤害减至 1），允许第 2 批及以后天降叠珠消除｜波次=禁止 Wave-1，允许 Wave-2+ 叠珠｜解层=无多层解层
- **解算与 App 入口**：分类=`反首消盾 (MatchTiming)`｜入口=策略Tab / 悬浮窗 Drawer ②「6×5 属性矩阵」→ 该属「反首消(叠珠)」｜覆盖=✅ 自动识别+自动挂盾（ONNX 自动识别属性并挂反首消，C++20 优先规划叠珠避首消。）
- **标定台规范**：属性多选(`elem`)
- **141项审查勘误**：将 ICON1465~1470 从旧单属盾正确归位至本类；右图升级为百科 skill_010/slide_1 正例。

#### `038` 反首消反击盾(带反弹箭头) (`UI_ANTI_FIRST_COUNTER`)
- **图标与编号**：SKI418~423 (银盾带箭) / SKI1654~1659 (金涡带箭) / ENC#10反｜无损图池：`ICON418, ICON419, ICON420, ICON421, ICON422, ICON423, ICON1654, ICON1655, ICON1656, ICON1657, ICON1658, ICON1659`
- **易混避坑**：#10 2×2 矩阵带反弹箭头两项（首消不仅减伤/化血，还会触发 100%~200% 高额反击）。
- **权威规则说明**：【#10反 反首消反擊盾（帶白色 <↘ 反彈箭頭）】（银铜盾/金涡盾 + 属性珠 + 白色折线反弹箭头，无损 12 枚全族 ICON418~423 纯反击 + ICON1654~1659 化血反击）：【#10 四象限②④】首批消除指定属性符石时，敌人伤害归 1（银盾）或吸伤回血（金涡），并向召唤师发动自身攻击力 100%/200% 反击！次批天降消除有效；请务必勾选属性色。
- **版面实貌**：官方百科 skill_010/slide_2 红叉反例：首批 3 连消水触发反首消惩罚。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=严禁首批消除指定属性符石（首消立即减伤/敌回血并触发敌人强力反击），仅允许天降叠珠消除｜波次=禁止 Wave-1，允许 Wave-2+ 叠珠｜解层=无多层解层
- **解算与 App 入口**：分类=`反首消盾 (MatchTiming)`｜入口=策略Tab / 悬浮窗 Drawer ②「6×5 属性矩阵」→ 该属「反首消(叠珠)」｜覆盖=✅ 自动识别+自动挂盾（底层归属 ICON_ANTI_FIRST_WAVE，自动按严避首批叠珠求解。）
- **标定台规范**：属性多选(`elem`)
- **141项审查勘误**：覆盖全 12 张无损带箭反击原图；右图换为百科 skill_010/slide_2 红叉反例与正例成对对照。

#### `039` 反首消·化血盾(金旋涡无箭头) (`UI_ANTI_FW_BROKEN_SHIELD`)
- **图标与编号**：SKI1648~1653 (六色金旋涡无箭头) / SKI402 (通用) / ENC#10化｜无损图池：`ICON1648, ICON1649, ICON1650, ICON1651, ICON1652, ICON1653, ICON402`
- **易混避坑**：#10 2×2 矩阵之金旋涡无箭头（首消化血回血但无反击）；彻底剔除无关红圈反伤 ICON544。
- **权威规则说明**：【#10化 反首消·化血盾（金旋渦無箭頭）】（金色旋转旋涡盾 + 属性珠、无反弹箭头，无损 6 色族 ICON1648~1653 + 通用 ICON402）：【#10 四象限③】首批消除指定属性符石时，全队攻击转化为敌人回复生命力（化血吸伤、无反击伤害；次批天降消除有效）；请勾选属性色，底层归属 ICON_ANTI_FIRST_WAVE。
- **版面实貌**：官方百科 skill_010/slide_1 叠珠演示。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=严禁首批消除指定属性符石（首消将伤害转化为敌人回复血量，无额外反击），允许天降叠珠消除｜波次=禁止 Wave-1，允许 Wave-2+ 叠珠｜解层=无多层解层
- **解算与 App 入口**：分类=`反首消盾 (MatchTiming)`｜入口=策略Tab / 悬浮窗 Drawer ②「6×5 属性矩阵」→ 该属「反首消(叠珠)」｜覆盖=✅ 自动识别+自动挂盾（底层与反首消统一按 ForbidFirstWaveAllowCascade 解算。）
- **标定台规范**：属性多选(`elem`)
- **141项审查勘误**：更名 #10化 反首消·化血盾；升级 ICON1648~1653 + 402；清除错混 ICON544。

#### `040` 符石连击零化 (`ENC_046_COMBO_NULLIFY`)
- **图标与编号**：SKI827~832 (六色粉紫花纹圆章) / ENC#46｜无损图池：`ICON832, ICON827, ICON828, ICON829, ICON830, ICON831`
- **易混避坑**：此前水/火/木/光四色 ICON827~830 被严重错归为种族盾！现已全量归位本项。
- **权威规则说明**：【#46 符石連擊零化】（紫红/各色符文圆盾，无损 6 色全族 ICON827~832）：首批消除指定属性符石时，该回合全队攻击力变为 0（并非仅 Combo 归 0！），且敌人额外按首批消除该色组数发动相应次数追打；次批天降消除有效！请勾选对应属性色，底层归属 ICON_ANTI_FIRST_WAVE。
- **版面实貌**：官方百科 skill_046/slide_2 红叉实机版面（首批消除该属导致全队攻归 0 + 按组追打）。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=严禁首批消除指定属性符石（否则全队攻击力归 0 且敌人按首批消除组数额外追打），天降叠珠可消｜波次=禁止 Wave-1，允许 Wave-2+ 叠珠｜解层=无多层解层
- **解算与 App 入口**：分类=`反首消盾 (MatchTiming)`｜入口=策略Tab / 悬浮窗 Drawer ②「6×5 属性矩阵」→ 该属「反首消(叠珠)」｜覆盖=✅ 自动识别+自动挂盾（全 6 色归位 ICON_ANTI_FIRST_WAVE，自动按反首消叠珠避开。）
- **标定台规范**：属性多选(`elem`)
- **141项审查勘误**：补全 6 色 ICON827~832；纠正规则文案（非 Combo 归 0 而是全队攻归 0 + 按组追打）；抢救迁入 4 个火 ICON828 已审框。

#### `041` 回复颠倒(消心反伤) (`ENC_062_RECOVERY_REVERSAL`)
- **图标与编号**：SKI533 / SKI1130 / ENC#62｜无损图池：`ICON533, ICON1130`
- **易混避坑**：白色双循环箭头 + 粉红心形底 + 白色十字；仅对消除心珠/兼具心效果反伤，不影响主动技补血。
- **权威规则说明**：【#62 回復顛倒（消心反傷）】（粉红爱心底 + 白色双循环箭头 + 白色十字，无损主图 ICON533 + 变体 ICON1130）：消除心符石（或兼具心符石效果的珠子）时，回复量反转为扣除我方生命值（无视回复力倍率；不影响主动技直接补血）；已自动预设[心]，底层归属 ICON_FORBID_ALL。
- **版面实貌**：示意图：全回合绝对禁消心符石（消除心珠将回复转为等量自伤扣血）。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=全回合（含首批与天降）严禁消除心符石或兼具心效果符石，否则回复力转为扣除自身血量｜波次=全回合绝对禁消 (ForbidAll)｜解层=无多层解层
- **解算与 App 入口**：分类=`绝对禁消盾 (ForbidAll)`｜入口=策略Tab / 悬浮窗 Drawer ②「全禁消心珠」/ 6×5 矩阵「禁消」｜覆盖=✅ 自动识别+自动挂盾（ONNX 识别自动挂全禁消心珠，C++20 严格防首批及天降消心。）
- **标定台规范**：属性多选(`elem`)
- **141项审查勘误**：左图升无损 ICON533/1130 (+#62)；修正外观描述与不干扰主动补血规则；回填待审框 ui_id。

#### `042` 符石禁咒(无法消除) (`ICON_UNMATCHABLE`)
- **图标与编号**：SKI021 / SKI107~111 / SKI1028~1033 (12张单色白斜杠) / SKI597 / ENC#23｜无损图池：`ICON111, ICON107, ICON108, ICON109, ICON110, ICON021, ICON1028, ICON1029, ICON1030, ICON1031, ICON1032, ICON1033, ICON597`
- **易混避坑**：与 #62 消心反伤不同：#23 符石禁咒是物理上无法消除（即使 3 连也不触发消除）；原重复项 ICON_FORBID_ALL 单色斜杠已合并入本项。
- **权威规则说明**：【#23 符石禁咒（無法消除 · 單色斜槓圓）】（白/红边斜杠禁止圆环，无损全族：单色 12 枚 ICON111 / 107~110 / 021 / 1028~1033 + 通用 ICON597）：受禁咒属性符石表面覆盖红圈「⊘」，物理上即使 3 颗相连也无法消除（同时涵盖绝对禁消单色斜杠标）；请务必勾选对应属性色！
- **版面实貌**：官方 status 禁咒红圈斜杠珠实貌。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=指定属性符石获得不可消除状态（即使排成 3 连也完全不消除、不计 Combo，可正常移动占位）｜波次=全回合不可消除 (物理锁禁)｜解层=无多层解层
- **解算与 App 入口**：分类=`符石禁咒物理 (Unmatchable)`｜入口=策略Tab / 悬浮窗 Drawer ②「6×5 属性矩阵」→ 该属「禁咒/不可消」｜覆盖=✅ 自动识别+自动挂盾（模拟器物理屏蔽该属性消除判定，确保排珠不误判伪 Combo。）
- **标定台规范**：属性多选(`elem`)
- **141项审查勘误**：合并原 #053 重复单色斜杠及 7 个已审框；左图升最高频无损 ICON111 (+#23) 并升 hot=True；剔除错写 ICON625~627。

#### `043` 弱化符石/弱化锁定 (`ICON_WEAKENED_FORBID`)
- **图标与编号**：SKI263~268 (六色弱化灰珠图标) / 符石状态 珠#07｜无损图池：`ICON268, ICON263, ICON264, ICON265, ICON266, ICON267`
- **易混避坑**：此前被严重错配为复制转属 ICON776~781 及化血心 ICON196！现已彻底还原为弱化六色 ICON263~268。
- **权威规则说明**：【珠#07 弱化符石 / 弱化鎖定】（暗淡属性珠 + 枯萎纹，无损 6 色全族 ICON268 / 263~267，严禁混入复制转属 ICON776~781）：版面出现弱化符石（-），每消除 1 粒弱化符石都会削减全队攻击力（注意：发动龙刻脉动消珠同样计为消除弱化珠！），请尽量避消；可勾选指定属性色。
- **版面实貌**：官方 status_07/orb_0.png 暗淡下沉弱化水珠实貌。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=每消除 1 粒弱化符石按比例降低全队攻击力（常见 -20%），未消或避消则无减攻（龙刻算消除）｜波次=全回合累计｜解层=无多层解层
- **解算与 App 入口**：分类=`弱化符石避消 (Weakened)`｜入口=策略Tab / 悬浮窗 Drawer ④「避消弱化」+ 盘面编辑器「弱化」画笔｜覆盖=✅ 自动识别+自动挂盾（盘面自动检出弱化珠且支持敌技自动启用避消弱化。）
- **标定台规范**：属性多选(`elem`)
- **141项审查勘误**：更名珠#07 弱化符石/弱化锁定；左图换纯无损 ICON268 (全 6 色 263~268)；开启 elem=True；清理 28 个 ICON777/780 误标框。

#### `044` 神族符石盾 (`RACE_SHIELD_GOD`)
- **图标与编号**：SKI413 (银圈神族符石盾)｜无损图池：`ICON413`
- **易混避坑**：三图必分：ICON413 银圈神徽=正向必消神族珠；ICON1491 彩虹盾=180°反义避消神族珠；ICON140=非神族外防御(非转珠)。
- **权威规则说明**：【神族符石盾（必消 · 銀圓章）】（银边圆章内【圣光圆球+四射星芒法轮】，唯一无损 ICON413 / SKI413）：必须消除带神族圆章的符石才能对敌人造成有效伤害！三图区分：ICON413=必消神族珠、ICON1491(彩虹盾)=避消神族珠、ICON140=非神族外防御(非转珠)。已预设 GOD。
- **版面实貌**：神族符石实貌（带神族专属角标纹章的符石）。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=必须消除神族符石才能对敌人造成正常伤害（多为首批或累计含神族珠）｜波次=首批或全回合含神族珠｜解层=无多层解层
- **解算与 App 入口**：分类=`正向种族符石盾 (RaceShield)`｜入口=策略Tab / 悬浮窗 Drawer ②「种族符石盾」→ 神族｜覆盖=✅ 自动识别+自动挂盾（ONNX 种族头自动识别并挂神族正向盾。）
- **标定台规范**：7族选择(`race`)
- **141项审查勘误**：剔除 180° 反义的 ICON1491 至独立新项 UI_FORBID_RACE_ORB，纯保留 ICON413。

#### `045` 魔族符石盾 (`RACE_SHIELD_DEMON`)
- **图标与编号**：SKI410 (银圈魔族符石盾)｜无损图池：`ICON410`
- **易混避坑**：三图必分：ICON410=正向必消魔族珠；ICON1489=反义避消魔族珠；ICON142=非魔族防御(非转珠)。
- **权威规则说明**：【魔族符石盾（必消 · 銀圓章）】（银边圆章内【三叉魔戟】，唯一无损 ICON410 / SKI410）：必须消除带魔族圆章的符石才能对敌人造成有效伤害！三图区分：ICON410=必消魔族珠、ICON1489(彩虹盾)=避消魔族珠、ICON142=非魔族外防御(非转珠)。已预设 DEMON。
- **版面实貌**：魔族符石实貌（带魔族角标纹章）。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=必须消除魔族符石才能破盾造成伤害｜波次=首批或全回合含魔族珠｜解层=无多层解层
- **解算与 App 入口**：分类=`正向种族符石盾 (RaceShield)`｜入口=策略Tab / 悬浮窗 Drawer ②「种族符石盾」→ 魔族｜覆盖=✅ 自动识别+自动挂盾（ONNX 种族头自动识别并挂魔族正向盾。）
- **标定台规范**：7族选择(`race`)
- **141项审查勘误**：剔除 180° 反义的 ICON1489，纯保留 ICON410。

#### `046` 人类符石盾 (`RACE_SHIELD_HUMAN`)
- **图标与编号**：SKI414 (银圈人类符石盾)｜无损图池：`ICON414`
- **易混避坑**：三图必分：ICON414=正向必消人族珠；ICON1493=反义避消人族珠；ICON139=非人族防御(非转珠)。
- **权威规则说明**：【人類符石盾（必消 · 銀圓章）】（银边圆章内【人类侧脸头像】，唯一无损 ICON414 / SKI414）：必须消除带人类圆章的符石才能对敌人造成有效伤害！三图区分：ICON414=必消人类珠、ICON1493(彩虹盾)=避消人类珠、ICON139=非人类外防御(非转珠)。已预设 HUMAN。
- **版面实貌**：人类符石实貌（带人类角标纹章）。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=必须消除人类符石才能破盾造成伤害｜波次=首批或全回合含人族珠｜解层=无多层解层
- **解算与 App 入口**：分类=`正向种族符石盾 (RaceShield)`｜入口=策略Tab / 悬浮窗 Drawer ②「种族符石盾」→ 人类｜覆盖=✅ 自动识别+自动挂盾（ONNX 种族头自动识别并挂人族正向盾。）
- **标定台规范**：7族选择(`race`)
- **141项审查勘误**：剔除 180° 反义的 ICON1493，纯保留 ICON414。

#### `047` 兽族符石盾 (`RACE_SHIELD_BEAST`)
- **图标与编号**：SKI416 (银圈兽类符石盾)｜无损图池：`ICON416`
- **易混避坑**：三图必分：ICON416=正向必消兽族珠；ICON1490=反义避消兽族珠；ICON138=非兽族防御(非转珠)。
- **权威规则说明**：【獸族符石盾（必消 · 銀圓章）】（银边圆章内【四趾野兽爪印】，唯一无损 ICON416 / SKI416）：必须消除带兽族圆章的符石才能对敌人造成有效伤害！三图区分：ICON416=必消兽族珠、ICON1490(彩虹盾)=避消兽族珠、ICON138=非兽族外防御(非转珠)。已预设 BEAST。
- **版面实貌**：兽类符石实貌（带兽类角标纹章）。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=必须消除兽类符石才能破盾造成伤害｜波次=首批或全回合含兽族珠｜解层=无多层解层
- **解算与 App 入口**：分类=`正向种族符石盾 (RaceShield)`｜入口=策略Tab / 悬浮窗 Drawer ②「种族符石盾」→ 兽类｜覆盖=✅ 自动识别+自动挂盾（ONNX 种族头自动识别并挂兽类正向盾。）
- **标定台规范**：7族选择(`race`)
- **141项审查勘误**：剔除 180° 反义的 ICON1490，纯保留 ICON416。

#### `048` 龙族符石盾 (`RACE_SHIELD_DRAGON`)
- **图标与编号**：SKI411 (银圈龙类符石盾)｜无损图池：`ICON411`
- **易混避坑**：三图必分：ICON411=正向必消龙族珠；ICON1494=反义避消龙族珠；ICON141=非龙族防御(非转珠)。
- **权威规则说明**：【龍族符石盾（必消 · 銀圓章）】（银边圆章内【巨龙侧首与龙角】，唯一无损 ICON411 / SKI411）：必须消除带龙族圆章的符石才能对敌人造成有效伤害！三图区分：ICON411=必消龙族珠、ICON1494(彩虹盾)=避消龙族珠、ICON141=非龙族外防御(非转珠)。已预设 DRAGON。
- **版面实貌**：龙类符石实貌（带龙类角标纹章）。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=必须消除龙类符石才能破盾造成伤害｜波次=首批或全回合含龙族珠｜解层=无多层解层
- **解算与 App 入口**：分类=`正向种族符石盾 (RaceShield)`｜入口=策略Tab / 悬浮窗 Drawer ②「种族符石盾」→ 龙类｜覆盖=✅ 自动识别+自动挂盾（ONNX 种族头自动识别并挂龙类正向盾。）
- **标定台规范**：7族选择(`race`)
- **141项审查勘误**：剔除 180° 反义的 ICON1494，纯保留 ICON411。

#### `049` 妖精符石盾 (`RACE_SHIELD_ELF`)
- **图标与编号**：SKI412 (银圈妖精符石盾)｜无损图池：`ICON412`
- **易混避坑**：三图必分：ICON412=正向必消妖精珠；ICON1492=反义避消妖精珠；ICON137=非妖精防御(非转珠)。
- **权威规则说明**：【妖精符石盾（必消 · 銀圓章）】（银边圆章内【蝴蝶双翅】，唯一无损 ICON412 / SKI412）：必须消除带妖精圆章的符石才能对敌人造成有效伤害！三图区分：ICON412=必消妖精珠、ICON1492(彩虹盾)=避消妖精珠、ICON137=非妖精外防御(非转珠)。已预设 ELF。
- **版面实貌**：妖精符石实貌（带妖精角标纹章）。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=必须消除妖精符石才能破盾造成伤害｜波次=首批或全回合含妖精珠｜解层=无多层解层
- **解算与 App 入口**：分类=`正向种族符石盾 (RaceShield)`｜入口=策略Tab / 悬浮窗 Drawer ②「种族符石盾」→ 妖精｜覆盖=✅ 自动识别+自动挂盾（ONNX 种族头自动识别并挂妖精正向盾。）
- **标定台规范**：7族选择(`race`)
- **141项审查勘误**：剔除 180° 反义的 ICON1492，纯保留 ICON412。

#### `050` 机械族符石盾 (`RACE_SHIELD_MACHINA`)
- **图标与编号**：SKI415 (银圈机械族符石盾)｜无损图池：`ICON415`
- **易混避坑**：三图必分：ICON415=正向必消机械珠；ICON1488=反义避消机械珠；ICON747=非机械族黄铜齿轮防御(非转珠)。
- **权威规则说明**：【機械族符石盾（必消 · 銀圓章）】（银边圆章内【六角螺丝/螺栓】，唯一无损 ICON415 / SKI415）：必须消除带机械族圆章的符石才能对敌人造成有效伤害！三图区分：ICON415=必消机械珠、ICON1488(彩虹盾)=避消机械珠、ICON747=非机械外防御(非转珠)。已预设 MACHINA。
- **版面实貌**：机械族符石实貌（带机械族角标纹章）。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=必须消除机械族符石才能破盾造成伤害｜波次=首批或全回合含机械珠｜解层=无多层解层
- **解算与 App 入口**：分类=`正向种族符石盾 (RaceShield)`｜入口=策略Tab / 悬浮窗 Drawer ②「种族符石盾」→ 机械族｜覆盖=✅ 自动识别+自动挂盾（ONNX 种族头自动识别并挂机械族正向盾。）
- **标定台规范**：7族选择(`race`)
- **141项审查勘误**：剔除 180° 反义的 ICON1488，纯保留 ICON415。

#### `051` 消种族符石弱攻(避消·彩虹盾) (`UI_FORBID_RACE_ORB`)
- **图标与编号**：SKI1488(机)/1489(魔)/1490(兽)/1491(神)/1492(妖)/1493(人)/1494(龙)｜无损图池：`ICON1491, ICON1488, ICON1489, ICON1490, ICON1492, ICON1493, ICON1494`
- **易混避坑**：彩虹渐变盾+斜杠/反义语义，与银圈正向种族盾 ICON410~416 呈 180° 相反（必须避消对应种族珠）！
- **权威规则说明**：【消種族符石弱攻（避消 · 金彩虹盾）】（金铜彩虹盾内嵌 7 族纹章，无损全 7 族 ICON1488 机 / 1489 魔 / 1490 兽 / 1491 神 / 1492 妖 / 1493 人 / 1494 龙）：与上方银圆章 180° 相反！本回合一旦消除对应种族符石，全队攻击力大幅削减至 10% 或 0%（必须严格避消该种族符石！）；请在下方种族栏点选对应种族，底层隔离归属 ICON_FORBID_ALL。
- **版面实貌**：示意图：严禁消除指定种族符石（消除将致攻击力降至 10% 或 0%）。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=全回合（含首批与天降）严禁消除指定种族符石，否则攻击伤害剧减至 10%/0%｜波次=全回合严格避消｜解层=无多层解层
- **解算与 App 入口**：分类=`避消种族符石盾 (ForbidRace)`｜入口=策略Tab / 悬浮窗 Drawer ②「避消种族符石」7 族选择器｜覆盖=✅ 已补齐解算/物理闭环（Phase 2 全栈新增 C++20 forbidRaceTypesMask、App 避消 7 族 UI、ONNX/OCR 反向区分；Phase 3 彻底从正向种族银行剥离至 ICON_FORBID_ALL。）
- **标定台规范**：7族选择(`race`)
- **141项审查勘误**：141项审查新增项 #3：根治历史上把 7 张反义彩虹盾误塞入正向种族盾的致命污染。

### 2.4 地形·起结·步数·浮标（`TERRAIN_STEP` · 共 23 项）

| # | `ui_id` / 百科号 | 敌技名称 | 无损图标族 / SKI | 底层 V4 类 & C++20 求解器符号 | App 解盾芯片 / 画笔 | 覆盖状态 |
|---:|---|---|---|---|---|---|
| 052 | `ICON_TRAFFIC_LIGHT` `#30` | **起结有序(红绿灯)** | `ICON153` | `ICON_TRAFFIC_LIGHT` → `TileFlagBits::StartAllowed`, `TileFlagBits::EndRequired` | `traffic_light` / 🖌️起手绿灯 (StartAllowed) / 🖌️终点红灯 (EndRequired) | 全自动闭环 |
| 053 | `ENC_029_FLAME_END` `#29` | **火焰地形(指定终点)** | `ICON465` | `ICON_TRAFFIC_LIGHT` → `TileFlagBits::EndRequired` | `traffic_light` / 🖌️终点红灯/火焰终点 (EndRequired) | 全自动闭环 |
| 054 | `ICON_STARTING_BUOY` `#87` | **起动浮标盾** | `ICON811` | `ICON_STARTING_BUOY` → `RuleConfig.useCharacterOrb`, `RuleConfig.characterOrbCol`, `TileFlagBits::StartAllowed` | `char_orb_terrain` / 🖌️队伍头像栏浮标 / 起手格 | 全自动闭环 |
| 055 | `UI_ELEM_START_ORB` `手起` | **指定属性符石起手盾(手指标)** | `ICON750, ICON751, ICON752, ICON753, ICON754...` | `ICON_STARTING_BUOY` → `RuleConfig.requiredStartElementMask` | `start_element_shield` | Phase2新闭环 |
| 056 | `ICON_CHAR_ORB_TERRAIN` `#54` | **角色符石地形盾(停入)** | `ICON667` | `ICON_CHAR_ORB_TERRAIN` → `RuleConfig.useCharacterOrb`, `RuleConfig.requireCharOrbEnd`, `TileFlagBits::CharOrbEnd` | `char_orb_terrain` / 🖌️角色停放格 (CharOrbEnd) | 全自动闭环 |
| 057 | `ENC_078_CHAR_ORB_PASS` `#78` | **角色符石通行地形** | `ICON1511` | `ICON_CHAR_ORB_TERRAIN` → `TileFlagBits::CharOrbPass`, `RuleConfig.requireCharOrbPass` | `char_orb_terrain` / 🖌️角色通行格 (CharOrbPass) | Phase2新闭环 |
| 058 | `ICON_STEP_LIMIT` `#61` | **步数限制(≤N步)** | `SYNTH_STEP_LE, ICON1339, ICON432` | `ICON_STEP_LIMIT` → `RuleConfig.maxSteps` | `step_limit` | 全自动闭环 |
| 059 | `ENC_060_STEP_RANGE` `#60` | **步数盾(指定/区间步)** | `SYNTH_STEP_EQ, ICON432, ICON1339` | `ICON_STEP_LIMIT` → `RuleConfig.minSteps`, `RuleConfig.maxSteps`, `RuleConfig.exactSteps` | `step_range` / `exact_steps` | 全自动闭环 |
| 060 | `ENC_052_STEP_HURT` `#52` | **一步一伤(每步扣血)** | `ICON009, ICON1609` | `ICON_STEP_LIMIT` → `RuleConfig.stepPenaltyWeight` | `step_hurt_minimize` | 全自动闭环 |
| 061 | `ICON_BURNING_TRAIL` `#25` | **燃烧轨迹/地形(橙焰碰伤)** | `ICON016` | `ICON_BURNING_TRAIL` → `RuleConfig.trailBurningEnabled`, `RuleConfig.maxTrailHurts`, `RuleConfig.maxBurningTileHurts`, `TileFlagBits::BurningTile` (+1) | `zero_trail_burning` / 🖌️燃烧地形 (BurningTile) | 全自动闭环 |
| 062 | `ICON_CORROSION_TRAIL` `#26` | **黏腐/轨迹腐蚀(碰停)** | `ICON195, ICON1187` | `ICON_CORROSION_TRAIL` → `RuleConfig.trailCorrosionEnabled`, `TileFlagBits::StickyTile`, `TileFlagBits::TrailCorrosion`, `HazardBits::Corroded` | `trail_corrosion` / 🖌️黏腐/光牢 (StickyTile) | Phase2新闭环 |
| 063 | `ENC_027_MIASMA` `#27` | **瘴气地形** | `ICON589, ICON1123` | `ICON_TERRAIN_HAZARD_HINT` → `TileFlagBits::Miasma`, `RuleConfig.maxMiasmaHits` | 🖌️瘴气地形 (Miasma) | Phase2新闭环 |
| 064 | `ENC_028_SCORCHING` `#28` | **灼热地形(格内消伤)** | `ICON722` | `ICON_TERRAIN_HAZARD_HINT` → `TileFlagBits::ScorchingTile` | 🖌️灼热地形 (ScorchingTile) | 全自动闭环 |
| 065 | `ENC_031_BLOODBATH` `#31` | **血浴地形(禁停手)** | `ICON693` | `ICON_TERRAIN_HAZARD_HINT` → `TileFlagBits::EndForbidden` | 🖌️血浴地形 (EndForbidden) | 全自动闭环 |
| 066 | `ENC_032_BLACK_HOLE` `#32` | **黑洞地形(禁停手)** | `ICON1064, ICON629, ICON1430` | `ICON_TERRAIN_HAZARD_HINT` → `TileFlagBits::BlackHole` | 🖌️黑洞地形 (BlackHole) | 全自动闭环 |
| 067 | `ENC_035_SHATTERED` `#35` | **碎裂地形(格内禁消)** | `ICON864` | `ICON_TERRAIN_HAZARD_HINT` → `TileFlagBits::Shattered` | 🖌️碎裂地形 (Shattered) | 全自动闭环 |
| 068 | `ENC_036_STORM` `#36` | **暴风地形(硬墙禁入)** | `ICON211, ICON1122, ICON1012` | `ICON_TERRAIN_HAZARD_HINT` → `TileFlagBits::Storm` | 🖌️暴风地形 (Storm) | 全自动闭环 |
| 069 | `ENC_041_LIGHT_PRISON` `#41` | **连环光牢(触碰即停)** | `ICON209, ICON1199, ICON1126` | `ICON_CORROSION_TRAIL` → `TileFlagBits::StickyTile`, `HazardBits::LightPrison` | 🖌️黏腐/光牢 (StickyTile) | Phase2新闭环 |
| 070 | `ENC_044_BARRIER` `#44` | **结界地形(仅首消)** | `ICON723` | `ICON_TERRAIN_HAZARD_HINT` → `TileFlagBits::BarrierFirstWaveOnly` | 🖌️结界地形 (BarrierFirstWaveOnly) | Phase2新闭环 |
| 071 | `ENC_053_TIME_REDUCE` `#53` | **缩时地形(碰减时间)** | `ICON1102` | `ICON_TERRAIN_HAZARD_HINT` → `TileFlagBits::TimeReduce`, `HazardBits::WitheredVine` | 🖌️缩时地形 (TimeReduce) | Phase2新闭环 |
| 072 | `ENC_059_PURGATORY` `#59` | **炼狱之火(即死硬墙)** | `ICON1329` | `ICON_TERRAIN_HAZARD_HINT` → `HazardBits::PurgatoryFire`, `TileFlagBits::NoPass` | 🖌️炼狱之火 (PurgatoryFire) | 全自动闭环 |
| 073 | `ENC_080_MUD_SWAMP` `#80` | **泥沼地形(封攻减时)** | `ICON1618` | `ICON_TERRAIN_HAZARD_HINT` → `TileFlagBits::MudSwamp` | 🖌️泥沼地形 (MudSwamp) | Phase2新闭环 |
| 074 | `UI_FOG_TERRAIN` `雾化` | **雾化地形(白雾遮珠)** | `ICON810` | `ICON_TERRAIN_HAZARD_HINT` → `HazardBits::Question` | 🖌️问号/未知珠 (Question) | 手选/画笔可用 |

#### `052` 起结有序(红绿灯) (`ICON_TRAFFIC_LIGHT`)
- **图标与编号**：SKI153 / ENC#30｜无损图池：`ICON153`
- **易混避坑**：与 #29 火焰终点（仅限停手）不同，红绿灯同时约束起手点(绿 GO)与停手点(红涡)。
- **权威规则说明**：【#30 起結有序（紅綠燈漩渦盾）】（暗底金白旋转漩涡，无损 ICON153）：版面出现绿色起点漩涡(GO)与/或红色终点漩涡(STOP)，必须从绿格起手并在红格停手；否则①全队攻击力变为 0、②完全无法回复生命力！无需勾选属性和数字。
- **版面实貌**：官方百科 skill_030/slide_1 实拍：绿光 GO 起手格 + 红光旋涡终点格。
- **转珠物理规则**：起手=必须从绿色起手格起手｜穿越/触碰=无特殊惩罚｜停手=必须停在红色终点格结束（否则全队攻归 0 且无法回血）｜消除/解除=常规 3 连消除｜波次=起停路径约束｜解层=无多层解层
- **解算与 App 入口**：分类=`起结路径约束 (TrafficLight)`｜入口=策略Tab / 悬浮窗 Drawer ⑤「地形与路径」→ 起结有序 + 盘面编辑器｜覆盖=✅ 自动识别+自动挂盾（盘面视觉自动定位绿/红灯格，C++20 严格约束起手与停手。）
- **标定台规范**：无额外修饰器
- **141项审查勘误**：左图纯无损 ICON153 (+#30)；右图升为官方 skill_030/slide_1 实拍双格；补全攻归 0 + 无法回血双惩罚。

#### `053` 火焰地形(指定终点) (`ENC_029_FLAME_END`)
- **图标与编号**：SKI465 / ENC#29｜无损图池：`ICON465`
- **易混避坑**：与 #25 燃烧碰伤、#59 炼狱即死不同：#29 火焰地形允许穿越，仅要求停手结束于火焰格内！
- **权威规则说明**：【#29 火焰地形（指定停手終點）】（红圈旋转火纹徽章，无损 ICON465 / SKI465）：版面指定格出现粉红火焰漩涡，必须在火焰格结束转珠（物理规则同红灯终点，非触碰扣血！）；若未在火焰格停手，每个攻击击中敌人的成员均会受到反伤；底层归属 ICON_TRAFFIC_LIGHT。
- **版面实貌**：官方百科 skill_029/slide_1 无白边内裁火焰终点格。
- **转珠物理规则**：起手=无限制｜穿越/触碰=可安全穿越经过｜停手=必须停手于指定火焰终点格内（否则每名攻击击中敌人的成员均受高额反伤）｜消除/解除=常规 3 连消除｜波次=停手点路径约束｜解层=无多层解层
- **解算与 App 入口**：分类=`停手路径约束 (EndRequired)`｜入口=策略Tab / 悬浮窗 Drawer ⑤「起结有序」+ 盘面编辑器终点画笔｜覆盖=✅ 自动识别+自动挂盾（复用 EndRequired 终点约束，允许中途任意穿越仅强制停手。）
- **标定台规范**：无额外修饰器
- **141项审查勘误**：左图纯无损 ICON465 (+#29)；右图消除原白边噪声，精确内裁 skill_029/slide_1 (row2,col3)。

#### `054` 起动浮标盾 (`ICON_STARTING_BUOY`)
- **图标与编号**：SKI811 / ENC#87｜无损图池：`ICON811`
- **易混避坑**：专指队伍头像上方悬浮的金色菱形起动浮标；6 色属性珠+金手起手图标 ICON750~755 已拆至独立项 UI_ELEM_START_ORB。
- **权威规则说明**：【#87 起動浮標盾】（青绿宝石金黄菱形浮标，无损 ICON811）：队伍头像栏（或盘面单格）亮起发光金色菱形起动浮标，必须从该浮标位置起手移动符石（触发角色珠下拉）才能破盾；无属性色修饰（指定属性起手请选下方「手起」ICON750~755）。
- **版面实貌**：实机队伍头像栏第 5 槽位上方悬浮金菱起动浮标实拍。
- **转珠物理规则**：起手=必须从带有金色起动浮标的对应列/角色头像下拉起手（发动角色珠）｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=常规 3 连消除｜波次=起手约束｜解层=无多层解层
- **解算与 App 入口**：分类=`起动浮标与角色珠 (CharacterOrb)`｜入口=策略Tab / 悬浮窗 Drawer ⑤「角色珠起手」+ #1/#2 头像浮标自动检测｜覆盖=✅ 自动识别+自动挂盾（BoardMasterV4 / BadgeMicroV4 自动识别头像栏起动浮标列并自动配置下拉起手。）
- **标定台规范**：无额外修饰器
- **141项审查勘误**：左图纯无损 ICON811 (+#87)；关闭 elem=False；剥离 ICON750~755；右图换用真实金菱浮标实拍；删 3 条垃圾待审框。

#### `055` 指定属性符石起手盾(手指标) (`UI_ELEM_START_ORB`)
- **图标与编号**：SKI750(水)/751(火)/752(木)/753(光)/754(暗)/755(心)｜无损图池：`ICON750, ICON751, ICON752, ICON753, ICON754, ICON755`
- **易混避坑**：与 #87 金菱浮标（指定位置/头像）不同，本项为 6 色珠+金色食指，要求必须抓起指定属性符石起手！
- **权威规则说明**：【指定屬性符石起手盾（金手指標）】（属性珠 + 金色指向手指，无损全 6 色族 ICON750 水 / 751 火 / 752 木 / 753 光 / 754 暗 / 755 心）：必须从版面上任意一颗指定属性的符石起手开始移动（无队伍头像菱形浮标）；请务必勾选对应的起手属性色，底层归属 ICON_STARTING_BUOY。
- **版面实貌**：示意图：金色手指标记必须从指定颜色符石格子起手转珠。
- **转珠物理规则**：起手=必须以指定属性（水/火/木/光/暗/心）的任意一粒符石作为起手珠开始移动｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=常规 3 连消除｜波次=起手属性约束｜解层=无多层解层
- **解算与 App 入口**：分类=`起手属性约束 (StartElement)`｜入口=策略Tab / 悬浮窗 Drawer ⑤「地形与路径」→ 指定属性起手盾 (6色)｜覆盖=✅ 已补齐解算/物理闭环（Phase 2 新增 C++20 requiredStartElementMask (canStartAtCell 过滤) + App 6 色起手控制 + OCR 提取。）
- **标定台规范**：属性多选(`elem`)
- **141项审查勘误**：141项审查新增项 #4：从 #067 ICON_STARTING_BUOY 正确拆出全部 6 色属性手起图标 ICON750~755。

#### `056` 角色符石地形盾(停入) (`ICON_CHAR_ORB_TERRAIN`)
- **图标与编号**：SKI667 / ENC#54｜无损图池：`ICON667`
- **易混避坑**：原误混入 #78 角色通行地形图标 ICON1511！本项为 #54 角色符石停放地形（黄框，仅停手要求）。
- **权威规则说明**：【#54 角色符石地形盾（指定停入）】（金光背景黑色小人轮廓，唯一无损 ICON667 / SKI667，切勿混入 #78 的 ICON1511）：版面出现亮金色角色地形框，转珠结束时必须将对应成员的角色符石停放在金框内，该成员才能正常攻击（未停入则攻击归 0）；无需勾选数字。
- **版面实貌**：官方百科 skill_054/slide_2 [0,0] 角色符石停放于黄框地形内实拍。
- **转珠物理规则**：起手=须拉出对应成员角色符石｜穿越/触碰=无特殊惩罚｜停手=转珠结束时角色符石必须停放于黄色地形格内（未停入者攻归 0）｜消除/解除=常规 3 连消除｜波次=角色珠停放约束｜解层=无多层解层
- **解算与 App 入口**：分类=`角色符石地形 (CharOrbEnd)`｜入口=策略Tab / 悬浮窗 Drawer ⑤「角色珠通行/停放」+ 盘面编辑器｜覆盖=✅ 自动识别+自动挂盾（C++20 完整模拟角色符石下拉与停放点校验。）
- **标定台规范**：无额外修饰器
- **141项审查勘误**：左图纯无损 ICON667 (+#54) 踢错图 ICON1511；右图升级为 skill_054/slide_2；清除 43 条垃圾待审框。

#### `057` 角色符石通行地形 (`ENC_078_CHAR_ORB_PASS`)
- **图标与编号**：SKI1511 / ENC#78｜无损图池：`ICON1511`
- **易混避坑**：切勿与 #54 停放黄框混淆！#78 是单向准入屏障（非指定角色珠无法进入，且格内符石不可消除），绝非强迫全部踩遍。
- **权威规则说明**：【#78 角色符石通行地形（單向准入屏障）】（灰石凹框背景，无损 ICON1511）：①地形格内的符石无法消除；②仅允许指定/敌属角色符石穿越通过（普通珠及其他角色珠不可进入，直接撞墙阻挡！并非要求必须踩遍全格）；底层归属 ICON_CHAR_ORB_TERRAIN。
- **版面实貌**：官方百科 skill_078/slide_1 半透明护盾屏障 + 红叉拦截非角色珠实拍。
- **转珠物理规则**：起手=无限制｜穿越/触碰=仅指定角色符石可穿越进入；普通符石及其他角色珠视为禁行硬墙｜停手=无限制｜消除/解除=地形格内符石不可消除（需移出格外交消）｜波次=单向准入+格内禁消｜解层=无多层解层
- **解算与 App 入口**：分类=`角色通行屏障 (CharOrbPass)`｜入口=策略Tab / 悬浮窗 Drawer ⑤ + 盘面编辑器「角色通行」画笔｜覆盖=✅ 已补齐解算/物理闭环（Phase 2 修复 evaluator.cpp 原本无条件强迫踩遍所有 CharOrbPass 格的物理 Bug（改为由 requireCharOrbPass 控制）。）
- **标定台规范**：无额外修饰器
- **141项审查勘误**：左图纯无损 ICON1511 (+#78)；右图改 skill_078/slide_1；彻底翻转原颠倒的规则文案。

#### `058` 步数限制(≤N步) (`ICON_STEP_LIMIT`)
- **图标与编号**：SKI432 / SKI1339 (≤N步) / ENC#61｜无损图池：`SYNTH_STEP_LE, ICON1339, ICON432`
- **易混避坑**：与 #60 步数盾（需恰好/区间步数破盾，超/不足均无效）不同，#61 为倒数上限 ≤N 步到步即强制停手。
- **权威规则说明**：【#61 步數限制（≤N 步強制停手）】（皮靴 + ≤N步，无损原图 ICON1339 / 432）：单回合移动符石总步数不得超过 N 步（达到步数上限立刻强制停手结算；区别于 #60 步数盾的达成条件）；请填入步数上限 N（自动预设 ≤ STEP）。
- **版面实貌**：官方百科 skill_061/slide_1 珠面 23 步倒数靴子/沙漏实貌。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=移动步数达上限 N 即强制立即停手（≤N 步内完成排珠）｜消除/解除=常规 3 连消除｜波次=步数上限约束｜解层=无多层解层
- **解算与 App 入口**：分类=`步数约束 (StepLimit)`｜入口=策略Tab / 悬浮窗 Drawer ⑤「步数限制 ≤N」｜覆盖=✅ 自动识别+自动挂盾（C++20 严格限制搜索深度 ≤ maxSteps。）
- **标定台规范**：数字(`<=STEP`)
- **141项审查勘误**：右图升官方 skill_061/slide_1 实拍倒数珠；删 1 个已审龙爪误标框及垃圾待审。

#### `059` 步数盾(指定/区间步) (`ENC_060_STEP_RANGE`)
- **图标与编号**：SKI432 / SKI1339 (=N步 / M~N步) / ENC#60｜无损图池：`SYNTH_STEP_EQ, ICON432, ICON1339`
- **易混避坑**：敌身带白色/红色步数光环（达到区间变亮，超出变红），须精准落于区间内。
- **权威规则说明**：【#60 步數盾（指定 / 區間步數）】（皮靴 + =N步，无损原图 ICON432 / 1339）：实机敌人脚下显现白色/红色法阵数字提示，必须恰好移动 N 步（或落在指定区间步数内）才能对敌人造成有效攻击伤害；请填入步数 N（预设 = STEP），底层归属 ICON_STEP_LIMIT。
- **版面实貌**：官方百科 skill_060/slide_2 敌身白色 26 步法阵光环实拍。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=总移动步数必须恰好 = N 或落于 [minSteps, maxSteps] 区间内才能破盾｜消除/解除=常规 3 连消除｜波次=精确/区间步数约束｜解层=无多层解层
- **解算与 App 入口**：分类=`步数约束 (StepRange)`｜入口=策略Tab / 悬浮窗 Drawer ⑤「步数盾 (=N / 区间)」｜覆盖=✅ 自动识别+自动挂盾（C++20 原生支持 exactSteps 与 [minSteps, maxSteps] 双边界。）
- **标定台规范**：数字(`=STEP`)
- **141项审查勘误**：右图升官方 skill_060/slide_2 法阵实拍；移除 ENC:060 回退；精准区分 #60 与 #61。

#### `060` 一步一伤(每步扣血) (`ENC_052_STEP_HURT`)
- **图标与编号**：SKI009 (5尖刺) / SKI1609 (一步一削) / ENC#52｜无损图池：`ICON009, ICON1609`
- **易混避坑**：一步一伤每走 1 步扣血（含固定点或 % 生命），非硬步数上限但需极度省步。
- **权威规则说明**：【#52 一步一傷（每步扣血）】（五道银白飞刺 ICON009 + 一步一削变体 ICON1609）：转珠过程中每移动 1 步即扣除固定数值或百分比生命力（走步越少越安全）；无需勾选属性，底层归属 ICON_STEP_LIMIT。
- **版面实貌**：官方百科 skill_052/slide_1 血条 -34 扣血实拍。
- **转珠物理规则**：起手=无限制｜穿越/触碰=每移动 1 步立即扣除固定或百分比血量，需最小化步数完成解盾｜停手=无限制｜消除/解除=常规 3 连消除｜波次=步数惩罚优化｜解层=无多层解层
- **解算与 App 入口**：分类=`步数省步惩罚 (StepPenalty)`｜入口=策略Tab / 悬浮窗 Drawer ⑤「一步一伤省步」｜覆盖=✅ 自动识别+自动挂盾（激活后大幅提高 stepPenaltyWeight 自动寻找最短可行路径。）
- **标定台规范**：无额外修饰器
- **141项审查勘误**：左图纯无损 ICON009 (+#52) 并纳入 ICON1609 副模板；右图升 skill_052/slide_1。

#### `061` 燃烧轨迹/地形(橙焰碰伤) (`ICON_BURNING_TRAIL`)
- **图标与编号**：SKI016 / ENC#25｜无损图池：`ICON016`
- **易混避坑**：与 #59 炼狱之火（触碰即死蓝紫焰）不同：#25 为橙红火焰，碰 1 次扣指定血量可穿越；原错配黑岩 ICON298 已归还石化。
- **权威规则说明**：【#25 燃燒軌跡 / 燃燒地形（橙焰碰傷）】（明橙色跳动火焰，无损 ICON016）：转珠经过的轨迹或指定燃烧格燃起金橙烈焰，手指每次触碰燃烧格即扣除固定点或百分比生命力（注意区别于 #59 蓝紫即死炼狱之火 ICON1329 与 #73 炎之气 ICON1553）。
- **版面实貌**：官方百科 skill_025/slide_1 无白边橙红燃烧火焰格实拍。
- **转珠物理规则**：起手=无限制｜穿越/触碰=每触碰经过燃烧格或燃烧轨迹扣固定/%血量（不强制停手），默认 0 碰严避｜停手=无限制｜消除/解除=常规 3 连消除｜波次=路径避碰约束｜解层=无多层解层
- **解算与 App 入口**：分类=`燃烧轨迹/地形 (Burning)`｜入口=策略Tab / 悬浮窗 Drawer ⑤「轨迹燃烧 0 伤」+ 盘面编辑器「燃烧」画笔｜覆盖=✅ 自动识别+自动挂盾（同时支持动态燃烧轨迹与固定燃烧地形 0 碰求解。）
- **标定台规范**：无额外修饰器
- **141项审查勘误**：左图纯无损 ICON016 (+#25)；删除错配项 #074 (ICON298 归石化)；右图消白边；回填 4 条老已审框 ui_id。

#### `062` 黏腐/轨迹腐蚀(碰停) (`ICON_CORROSION_TRAIL`)
- **图标与编号**：SKI195 / SKI1187 / ENC#26｜无损图池：`ICON195, ICON1187`
- **易混避坑**：官方 #26 黏腐核心机制为「触碰立即强制停手」（非扣血）；与 #41 连环光牢共享触碰即停物理。
- **权威规则说明**：【#26 黏腐 / 軌跡腐蝕（觸碰即停）】（荧光翠绿溅射黏液，无损主图 ICON195 + 变体 ICON1187）：版面或转珠轨迹生成翠绿腐蚀黏液，手指一经触碰立即强制停止移动符石（不额外扣血）；严禁穿过黏腐格！
- **版面实貌**：官方百科 skill_026/slide_1 无白边紫褐黏液腐蚀水珠实拍。
- **转珠物理规则**：起手=无限制｜穿越/触碰=一经触碰立即强制停止移动符石（不扣血）；轨迹腐蚀模式严禁重访自己走过的格子｜停手=无限制｜消除/解除=常规 3 连消除｜波次=路径硬障碍/自避｜解层=无多层解层
- **解算与 App 入口**：分类=`黏腐/轨迹腐蚀 (Corrosion)`｜入口=策略Tab / 悬浮窗 Drawer ⑤「轨迹腐蚀自避」+ 盘面编辑器「黏腐/光牢」画笔｜覆盖=✅ 已补齐解算/物理闭环（Phase 2 在盘面编辑器补齐缺失的「黏腐/光牢」固定地形画笔。）
- **标定台规范**：无额外修饰器
- **141项审查勘误**：左图纯无损 ICON195/1187 (+#26)；右图消白 L 边；删除 23/23 误报待审框。

#### `063` 瘴气地形 (`ENC_027_MIASMA`)
- **图标与编号**：SKI589 / SKI1123 / ENC#27｜无损图池：`ICON589, ICON1123`
- **易混避坑**：触碰后若未规避，回合结束时依瘴气层数扣除最高 100% 血量即死！
- **权威规则说明**：【#27 瘴氣地形（100% 回合末即死）】（紫黑毒云团，无损主图 ICON589 + 变体 ICON1123）：版面格位漂浮毒绿孢子瘴气雾，手指每次经过累积瘴气值 %，一旦达 100% 回合结束时立即扣除 100% 生命力（即死！）；底层归属 ICON_TERRAIN_HAZARD_HINT。
- **版面实貌**：官方百科 skill_027/slide_1 row2 col2 无白边红火珠覆鲜绿瘴气孢子实拍。
- **转珠物理规则**：起手=无限制｜穿越/触碰=经过瘴气格会触发剧毒瘴气（高危扣血/回合末 100% 血即死），默认 maxMiasmaHits=0 严避｜停手=无限制｜消除/解除=常规 3 连消除｜波次=路径避碰约束｜解层=无多层解层
- **解算与 App 入口**：分类=`瘴气地形 (Miasma)`｜入口=盘面自动检出 + 盘面编辑器「瘴气」画笔 (Phase 2 补齐)｜覆盖=✅ 已补齐解算/物理闭环（C++20 完整支持 TileFlagBits::Miasma 0 碰硬约束，Phase 2 在盘面编辑器补齐「瘴气」画笔。）
- **标定台规范**：无额外修饰器
- **141项审查勘误**：左图无损 ICON589/1123 (+#27)；右图改红珠高对比无白边实拍；补全回合末 100% 即死文案。

#### `064` 灼热地形(格内消伤) (`ENC_028_SCORCHING`)
- **图标与编号**：SKI722 / ENC#28｜无损图池：`ICON722`
- **易混避坑**：与 #25 燃烧截然不同：#28 灼热地形可以安全自由穿越，仅在格内消除符石时才触发扣血！
- **权威规则说明**：【#28 / #96 灼熱地形（格內消傷）】（橙白爆裂熔岩十字光，无损 ICON722）：手指经过灼热格不扣血，但在灼热格「内部消除符石」会按格扣除固定/按敌攻比例生命力（【护盾】类技能可抵挡此伤害）；底层归属 ICON_TERRAIN_HAZARD_HINT。
- **版面实貌**：官方百科 skill_028/slide_1 无白边暗红灼热熔纹格实拍。
- **转珠物理规则**：起手=无限制｜穿越/触碰=可安全穿越经过无惩罚｜停手=无限制｜消除/解除=于灼热地形格内消除符石时触发固定或按敌攻扣血（护盾可挡），需尽量避开格内消除｜波次=格内消除避让｜解层=无多层解层
- **解算与 App 入口**：分类=`灼热地形 (ScorchingTile)`｜入口=盘面自动检出 + 盘面编辑器「灼热」画笔｜覆盖=✅ 自动识别+自动挂盾（C++20 精确区分穿越无伤与格内消除扣血。）
- **标定台规范**：无额外修饰器
- **141项审查勘误**：左图纯无损 ICON722 (+#28)；右图消左白线；补全固定/敌攻扣血与护盾可挡说明。

#### `065` 血浴地形(禁停手) (`ENC_031_BLOODBATH`)
- **图标与编号**：SKI693 / ENC#31｜无损图池：`ICON693`
- **易混避坑**：暗红血掌+星芒，可安全穿越经过，但严禁于此格结束停手。
- **权威规则说明**：【#31 血浴地形（禁停手）】（暗红血池猩红手爪星芒，无损 ICON693）：版面格位浸泡在暗红血池中，手指可正常穿过，但严禁在血浴格结束转珠（停手则全队攻击无效/无法发动攻击）；底层归属 ICON_TERRAIN_HAZARD_HINT。
- **版面实貌**：官方百科 skill_031/slide_1 无白边血浴心珠格实拍。
- **转珠物理规则**：起手=无限制｜穿越/触碰=可安全穿越经过｜停手=严禁在此格结束转珠（否则触发血浴重伤/反伤）｜消除/解除=常规 3 连消除｜波次=停手禁区｜解层=无多层解层
- **解算与 App 入口**：分类=`禁停地形 (EndForbidden)`｜入口=盘面自动检出 + 盘面编辑器「血浴」画笔｜覆盖=✅ 自动识别+自动挂盾（C++20 严格禁止终点落于 EndForbidden 格。）
- **标定台规范**：无额外修饰器
- **141项审查勘误**：左图纯无损 ICON693 (+#31)；右图消白边；迁出 1 条误标炎之气已审框至 ENC_073_FLAME_QI。

#### `066` 黑洞地形(禁停手) (`ENC_032_BLACK_HOLE`)
- **图标与编号**：SKI1064 / SKI629 / SKI1430 / ENC#32｜无损图池：`ICON1064, ICON629, ICON1430`
- **易混避坑**：紫黑旋涡，严禁停手（双惩罚：全队攻归 0 且扣除 100% 血量即死）。
- **权威规则说明**：【#32 黑洞地形（禁停手 · 0攻+即死）】（紫黑引力光环球，无损主图 ICON1064，同款 ICON629 / 1430）：版面出现紫黑扭曲引力黑洞，手指可快速穿过，但绝对严禁在此停手——停手同时触发双重惩罚：①全队攻击归 0、②扣除召唤师 100% 生命力即死；底层归属 ICON_TERRAIN_HAZARD_HINT。
- **版面实貌**：官方百科 skill_032/slide_1 row5 col4 无白边金光珠紫黑旋涡实拍。
- **转珠物理规则**：起手=无限制｜穿越/触碰=可穿越经过｜停手=严禁在黑洞格内停手（否则全队攻归 0 并立即扣除 100% 生命力）｜消除/解除=常规 3 连消除｜波次=停手禁区｜解层=无多层解层
- **解算与 App 入口**：分类=`禁停地形 (BlackHole)`｜入口=盘面自动检出 + 盘面编辑器「黑洞」画笔｜覆盖=✅ 自动识别+自动挂盾（C++20 严格禁止终点落于 BlackHole 格。）
- **标定台规范**：无额外修饰器
- **141项审查勘误**：左图纯无损 ICON1064/629/1430 (+#32)；右图升金珠无白边高对比裁切；补全双惩罚文案。

#### `067` 碎裂地形(格内禁消) (`ENC_035_SHATTERED`)
- **图标与编号**：SKI864 / ENC#35｜无损图池：`ICON864`
- **易混避坑**：格内允许自由穿越搬珠，但落在该格内的符石无法被消除或引爆。
- **权威规则说明**：【#35 碎裂地形（格內禁消）】（漆黑放射状蛛网碎裂底板，无损 ICON864）：碎裂格内的符石无法被消除或引爆，但手指转珠时可正常穿过移动；底层归属 ICON_TERRAIN_HAZARD_HINT。
- **版面实貌**：官方百科 skill_035/slide_1 无白边裂纹碎裂格实拍。
- **转珠物理规则**：起手=无限制｜穿越/触碰=可自由穿越经过与移出符石｜停手=无限制｜消除/解除=碎裂地形格内的符石无法被消除或引爆｜波次=格内禁消物理｜解层=无多层解层
- **解算与 App 入口**：分类=`碎裂禁消 (Shattered)`｜入口=盘面自动检出 + 盘面编辑器「碎裂」画笔｜覆盖=✅ 自动识别+自动挂盾（模拟器物理屏蔽 Shattered 格内消除，自动将珠拉出格外交消。）
- **标定台规范**：无额外修饰器
- **141项审查勘误**：左图纯无损 ICON864 (+#35)；右图消左白线；保留全部 4/4 已审框。

#### `068` 暴风地形(硬墙禁入) (`ENC_036_STORM`)
- **图标与编号**：SKI211 / SKI1122 / SKI1012 / ENC#36｜无损图池：`ICON211, ICON1122, ICON1012`
- **易混避坑**：与 #35 碎裂不同：暴风格既禁消又禁入，触碰瞬间强制停手！
- **权威规则说明**：【#36 暴風地形（硬牆禁入 · 禁消）】（灰绿旋转龙卷风，无损主图 ICON211 + 变体 ICON1122 / 1012）：暴风格内的符石无法消除或引爆，且手指一经触碰立即强制停止移动（等效硬墙障碍）；底层归属 ICON_TERRAIN_HAZARD_HINT。
- **版面实貌**：官方百科 skill_036/slide_1 row4 col6 无白边同心旋风木珠格实拍。
- **转珠物理规则**：起手=无限制｜穿越/触碰=硬墙禁入，触碰瞬间立即强制停止转珠｜停手=无限制｜消除/解除=暴风格内符石不可被消除或引爆｜波次=硬墙禁入+格内禁消｜解层=无多层解层
- **解算与 App 入口**：分类=`暴风硬墙 (Storm)`｜入口=盘面自动检出 + 盘面编辑器「暴风」画笔｜覆盖=✅ 自动识别+自动挂盾（C++20 路径搜索视为不可进入硬墙且屏蔽格内消除。）
- **标定台规范**：无额外修饰器
- **141项审查勘误**：左图无损 ICON211/1122/1012 (+#36)；右图升无白边木珠同心旋风实拍；保留 3/3 已审框。

#### `069` 连环光牢(触碰即停) (`ENC_041_LIGHT_PRISON`)
- **图标与编号**：SKI209 / SKI1199 / SKI1126 / ENC#41｜无损图池：`ICON209, ICON1199, ICON1126`
- **易混避坑**：重大勘误：绿 X 灰石 ICON209 实为本项「纵横射击/连环光牢」，绝非风化符石（风化为金裂石 ICON151）！
- **权威规则说明**：【#41 連環光牢 / 縱橫射擊（碰停雷射）】（交叉翠绿激光石，无损主图 ICON209 / SKI209 + 变体 ICON1199 / 1126，严禁与珠#02风化 ICON151 混淆！）：整行或整列贯穿翠绿/青白激光束，手指一经触碰立即强制停止移动符石；底层归属 ICON_CORROSION_TRAIL。
- **版面实貌**：官方水珠绿十字激光光牢实拍。
- **转珠物理规则**：起手=无限制｜穿越/触碰=触碰光牢瞬间强制停止移动符石（不扣血）｜停手=无限制｜消除/解除=可绕行避免触碰或依关卡通关策略消除｜波次=触碰即停屏障｜解层=无多层解层
- **解算与 App 入口**：分类=`连环光牢 (StickyTile/LightPrison)`｜入口=盘面自动检出 + 盘面编辑器「黏腐/光牢」画笔 (Phase 2 补齐)｜覆盖=✅ 已补齐解算/物理闭环（Phase 2 在盘面编辑器补齐光牢/黏腐地形画笔，底层物理严格 0 碰避让。）
- **标定台规范**：无额外修饰器
- **141项审查勘误**：揪出跨类错配：ICON209 归位本项并抢救迁回 xm15_c2_laser 2 个已审框；删去文案「并受重创」误述。

#### `070` 结界地形(仅首消) (`ENC_044_BARRIER`)
- **图标与编号**：SKI723 / ENC#44｜无损图池：`ICON723`
- **易混避坑**：盘面亮绿矩形结界框（非蓝紫！），可自由穿越，但格内仅首批消除有效、天降不消。
- **权威规则说明**：【#44 結界地形（僅限首消）】（亮绿发光方格结界网，无损 ICON723 / SKI723）：结界框内的符石仅能通过「首批消除」消除，不可天降消除、不可被技能转化或引爆，但手指可正常穿过移动；底层归属 ICON_TERRAIN_HAZARD_HINT。
- **版面实貌**：官方百科 skill_044/slide_1 左上 2×2 亮绿外框结界实拍。
- **转珠物理规则**：起手=无限制｜穿越/触碰=可自由穿越经过｜停手=无限制｜消除/解除=结界内符石不能转化/引爆，且仅首批消除有效，天降落入结界内不会触发二批消除｜波次=格内仅首批有效｜解层=无多层解层
- **解算与 App 入口**：分类=`结界地形 (BarrierFirstWaveOnly)`｜入口=盘面自动检出 + 盘面编辑器「结界」画笔 (Phase 2 补齐)｜覆盖=✅ 已补齐解算/物理闭环（C++20 完整模拟 BarrierFirstWaveOnly，Phase 2 在盘面编辑器补齐「结界」画笔。）
- **标定台规范**：无额外修饰器
- **141项审查勘误**：左图纯无损 ICON723 (+#44)；右图升 skill_044/slide_1 左上 2×2 亮绿框；修正 ref_atlas「蓝紫」笔误。

#### `071` 缩时地形(碰减时间) (`ENC_053_TIME_REDUCE`)
- **图标与编号**：SKI1102 / ENC#53 (2025.2版合并时间黑洞)｜无损图池：`ICON1102`
- **易混避坑**：外观为倾斜玫粉沙漏+向下箭头（非双箭头）；固定坐标地形，触碰扣除剩余转珠时间。
- **权威规则说明**：【#53 縮時地形（碰減轉珠時間）】（倾斜玫粉沙漏 + 向下箭头，无损 ICON1102；2025.2 版已合并原时间黑洞）：手指每次经过缩时沙漏格即立即扣减剩余移动符石时间（务必绕开防超时断珠！）；底层归属 ICON_TERRAIN_HAZARD_HINT。
- **版面实貌**：官方百科 skill_053/slide_1 row1 col4 无白边绿珠缩时地形实拍。
- **转珠物理规则**：起手=无限制｜穿越/触碰=每经过缩时地形格大幅扣除剩余转珠秒数（不强制停手但易超时断珠），求解器应强避碰｜停手=无限制｜消除/解除=常规 3 连消除｜波次=固定地形路径惩罚｜解层=无多层解层
- **解算与 App 入口**：分类=`缩时地形 (TimeReduce)`｜入口=盘面编辑器「缩时」画笔 (Phase 2 补齐)｜覆盖=✅ 已补齐解算/物理闭环（Phase 2 新增固定坐标位 TileFlagBits::TimeReduce (bit 25) 强避碰扣分与编辑器「缩时」画笔。）
- **标定台规范**：无额外修饰器
- **141项审查勘误**：左图纯无损 ICON1102 (+#53)；右图升无白边高对比绿珠实拍；修正沙漏外观描述。

#### `072` 炼狱之火(即死硬墙) (`ENC_059_PURGATORY`)
- **图标与编号**：SKI1329 / ENC#59｜无损图池：`ICON1329`
- **易混避坑**：与 #25 橙焰燃烧截然不同：#59 为蓝紫烈焰，一经触碰立即扣除 100% 血量且无视减伤/意志！
- **权威规则说明**：【#59 煉獄之火（即死硬牆）】（青蓝色烈焰，无损 ICON1329 / SKI1329）：版面呈现耀眼蓝紫烈焰，手指一经触碰立即扣除召唤师 100% 生命力（无视减伤与意志技能，严禁任何触碰！区别于 #25 橙焰普通燃烧）；底层归属 ICON_TERRAIN_HAZARD_HINT。
- **版面实貌**：官方百科 skill_059/slide_1 row1 col1 无白边蓝紫烈焰心珠实拍。
- **转珠物理规则**：起手=无限制｜穿越/触碰=绝对即死硬墙：触碰即扣 100% 血量且无视减伤与意志｜停手=无限制｜消除/解除=常规 3 连消除｜波次=绝对禁入硬墙｜解层=无多层解层
- **解算与 App 入口**：分类=`炼狱即死 (PurgatoryFire)`｜入口=盘面自动检出 + 盘面编辑器「炼狱」画笔｜覆盖=✅ 自动识别+自动挂盾（C++20 视为绝对不可踏入硬墙。）
- **标定台规范**：无额外修饰器
- **141项审查勘误**：左图纯无损 ICON1329 (+#59)；撤除假淡紫八角合成图，换为 skill_059/slide_1 真实蓝紫烈焰。

#### `073` 泥沼地形(封攻减时) (`ENC_080_MUD_SWAMP`)
- **图标与编号**：SKI1618 / ENC#80｜无损图池：`ICON1618`
- **易混避坑**：固定坐标泥沼格：触碰后该格泥沼消失，但令全队所有成员附加泥沼禁攻状态并扣转珠时间！
- **权威规则说明**：【#80 泥沼地形（封全員攻 + 縮時）】（深棕圆形泥浆漩涡，无损 ICON1618）：手指触碰泥沼格后该格泥沼消失，但会同时缩减移动时间并使「全体成员」陷入泥沼无法攻击状态（务必绕开 0 触碰！）；底层归属 ICON_TERRAIN_HAZARD_HINT。
- **版面实貌**：官方百科 skill_080/slide_1 row4 col2 无红边泥沼水珠格实拍。
- **转珠物理规则**：起手=无限制｜穿越/触碰=触碰泥沼格将令全体成员附加泥沼状态（不能攻击）并缩减转珠时间，默认 0 碰严避｜停手=无限制｜消除/解除=常规 3 连消除｜波次=固定地形硬避碰｜解层=无多层解层
- **解算与 App 入口**：分类=`泥沼地形 (MudSwamp)`｜入口=盘面编辑器「泥沼」画笔 (Phase 2 补齐)｜覆盖=✅ 已补齐解算/物理闭环（Phase 2 新增固定坐标位 TileFlagBits::MudSwamp (bit 26) 默认 0 碰硬避与编辑器「泥沼」画笔。）
- **标定台规范**：无额外修饰器
- **141项审查勘误**：左图纯无损 ICON1618 (+#80)；右图精确内裁去红边；修正为「全队禁攻」；迁出 1 条误标 ICON222 框。

#### `074` 雾化地形(白雾遮珠) (`UI_FOG_TERRAIN`)
- **图标与编号**：SKI810 (雾化地形)｜无损图池：`ICON810`
- **易混避坑**：与问号珠 ? (ICON090) 不同，本项为浓密白雾方块遮挡格内符石色，回合末常将雾格转为指定属。
- **权威规则说明**：【霧化地型（白霧遮珠）】（黑框灰白迷雾方块，无损原图 ICON810 / SKI810）：随机或指定位置（如 2/4/6/8/10 格）笼罩浓密白雾遮挡格内符石属性，部分变体会于回合结束时将雾化格转化为指定属性；底层归属 ICON_TERRAIN_HAZARD_HINT。
- **版面实貌**：实拍白雾浓云遮挡盘面单格实貌 (media_1795580220715 row2 col2)。
- **转珠物理规则**：起手=无限制｜穿越/触碰=可自由移动穿越，视觉遮挡需依靠双帧透视/手标或稳健策略｜停手=无限制｜消除/解除=正常参与消除｜波次=视觉遮挡地形｜解层=无多层解层
- **解算与 App 入口**：分类=`视觉遮挡先兆 (Fog/Hidden)`｜入口=视觉提示条 + 盘面编辑器｜覆盖=🟡 支持手动选盾/盘面画笔（触发盘面未知/遮挡视觉提示，配合记忆追踪或手标还原真色。）
- **标定台规范**：无额外修饰器
- **141项审查勘误**：141项审查新增项 #5：从废除的四合合成项拆出真实官方雾化地形 ICON810 并抢救迁入 1 个实拍已审雾框。

### 2.5 特殊珠·视觉·印记（`ORB_MARK` · 共 28 项）

| # | `ui_id` / 百科号 | 敌技名称 | 无损图标族 / SKI | 底层 V4 类 & C++20 求解器符号 | App 解盾芯片 / 画笔 | 覆盖状态 |
|---:|---|---|---|---|---|---|
| 075 | `ICON_VOID_MARK` | **虚之印记(10重即死)** | `ICON468, ICON480, ICON481, ICON482, ICON483...` | `ICON_VOID_MARK` → `HazardBits::Reserve`, `ElementRule.maxTotalOrbs`, `ElementRule.priority` | `forbid_all` / `max_element_orbs` / 🖌️单格保留不消 (Reserve) | 全自动闭环 |
| 076 | `ENC_019_POWER_MARK` `#19` | **力的印记** | `ICON517, ICON521, ICON522, ICON523, ICON524...` | `ICON_VOID_MARK` → `HazardBits::Priority`, `ElementRule.priority` | `elem_burst_shield` / 🖌️单格优先必消 (Priority) | 全自动闭环 |
| 077 | `ENC_068_YIN_QI` `#68` | **阴之气(层数光环)** | `ICON1331` | `ICON_VOID_MARK` → `HazardBits::Priority`, `ElementRule.priority` | `elem_burst_shield` / 🖌️单格优先必消 (Priority) | 全自动闭环 |
| 078 | `UI_MARK_GAZE` `印#15` | **净化印记(金圈满月·减阴气)** | `ICON617` | `ICON_VOID_MARK` → `HazardBits::Priority`, `ElementRule.priority` | `elem_burst_shield` / 🖌️单格优先必消 (Priority) | 全自动闭环 |
| 079 | `ENC_069_YANG_QI` `#69` | **阳之气(层数光环)** | `ICON1332` | `ICON_VOID_MARK` → `HazardBits::Priority`, `ElementRule.priority` | `elem_burst_shield` / 🖌️单格优先必消 (Priority) | 全自动闭环 |
| 080 | `UI_MARK_CHASE` `印#14` | **淡化印记(红圈白剑·减阳气)** | `ICON1330` | `ICON_VOID_MARK` → `HazardBits::Priority`, `ElementRule.priority` | `elem_burst_shield` / 🖌️单格优先必消 (Priority) | 全自动闭环 |
| 081 | `ENC_072_THUNDER_QI` `#72` | **雷之气(层数光环)** | `ICON1551` | `ICON_VOID_MARK` → `HazardBits::Priority`, `ElementRule.priority` | `elem_burst_shield` / 🖌️单格优先必消 (Priority) | 全自动闭环 |
| 082 | `UI_MARK_WEATHER` `印#19` | **除雷印记(铜圈雷针·减雷气)** | `ICON1552` | `ICON_VOID_MARK` → `HazardBits::Priority`, `ElementRule.priority` | `elem_burst_shield` / 🖌️单格优先必消 (Priority) | 全自动闭环 |
| 083 | `ENC_073_FLAME_QI` `#73` | **炎之气(红翼层数光环)** | `ICON1553` | `ICON_VOID_MARK` → `HazardBits::Priority`, `ElementRule.priority` | `elem_burst_shield` / 🖌️单格优先必消 (Priority) | 全自动闭环 |
| 084 | `UI_MARK_SCORCH` `印#18` | **消炎印记(红圈绿叶·减炎气)** | `ICON1554` | `ICON_VOID_MARK` → `HazardBits::Priority`, `ElementRule.priority` | `elem_burst_shield` / 🖌️单格优先必消 (Priority) | 全自动闭环 |
| 085 | `ICON_MONOCHROME_DISGUISE` `#48` | **幽闭空间(黑白灰度)** | `ICON099, ICON1200` | `ICON_MONOCHROME_DISGUISE` → `HazardBits::BlackWhite` | 🖌️黑白珠 (BlackWhite) | 全自动闭环 |
| 086 | `ENC_049_DISGUISE` `#49` | **移形换影(伪装骗色)** | `ICON202` | `ICON_MONOCHROME_DISGUISE` → — | 🖌️手动改色校验 | 全自动闭环 |
| 087 | `UI_QUESTION_ORB_HINT` `问号?` | **问号/隐藏符石先兆(?)** | `ICON090` | `ICON_TERRAIN_HAZARD_HINT` → `HazardBits::Question`, `RuleConfig.fixedStartCell` | 🖌️问号珠 (Question) | 全自动闭环 |
| 088 | `ENC_038_SPOTLIGHT` `#38` | **漆黑照明/结聚(黑日食暗屏)** | `ICON629` | `ICON_TERRAIN_HAZARD_HINT` → `HazardBits::Question` | 🖌️问号/未知珠 (Question) | 全自动闭环 |
| 089 | `ICON_ELECTRIFIED_HINT` `珠#01` | **电击符石先兆** | `ICON276` | `ICON_ELECTRIFIED_HINT` → `HazardBits::Electrified`, `RuleConfig.mustClearElectrified` | 🖌️电击珠 (Electrified) | 全自动闭环 |
| 090 | `UI_FROZEN_HINT` `珠#03` | **冻结/冰封符石先兆(冰晶灰岩)** | `ICON198, ICON205` | `ICON_FROZEN_PETRIFIED_HINT` → `HazardBits::Frozen`, `HazardBits::IceSealed`, `RuleConfig.prioritizeFrozen` | 🖌️冻结珠 (Frozen) / 🖌️冰封珠 (IceSealed) | Phase2新闭环 |
| 091 | `ICON_FROZEN_PETRIFIED_HINT` `珠#04` | **石化符石先兆(红纹黑岩)** | `ICON298` | `ICON_FROZEN_PETRIFIED_HINT` → `HazardBits::Petrified`, `RuleConfig.prioritizePetrifiedClear` | 🖌️石化珠 (Petrified) | 全自动闭环 |
| 092 | `UI_COAGULATED_HINT` `珠#05` | **凝结符石先兆(红晶冰壳)** | `ICON676, ICON623` | `ICON_FROZEN_PETRIFIED_HINT` → `HazardBits::Coagulated`, `RuleConfig.prioritizePetrifiedClear` | 🖌️凝结珠 (Coagulated) | 全自动闭环 |
| 093 | `ICON_WEATHERED_BOMB_HINT` `珠#02` | **风化符石先兆(金裂石)** | `ICON151` | `ICON_WEATHERED_BOMB_HINT` → `HazardBits::Weathered`, `RuleConfig.allowHitWeatheredToClear` | 🖌️风化珠 (Weathered) | 全自动闭环 |
| 094 | `UI_BOMB_HINT` `珠#09` | **爆破炸弹符石先兆** | `ICON833` | `ICON_WEATHERED_BOMB_HINT` → `HazardBits::Bomb`, `RuleConfig.mustClearBomb` | 🖌️炸弹珠 (Bomb) | Phase2新闭环 |
| 095 | `UI_BLOOD_LOCK_HINT` `珠#08` | **锁定/化血符石先兆(无色藤石)** | `ICON222` | `ICON_WEATHERED_BOMB_HINT` → `HazardBits::BloodDrain`, `HazardBits::LockedHurt`, `HazardBits::LockedAtkDown`, `RuleConfig.mustClearBloodDrain` | 🖌️化血/锁定珠 (BloodDrain) | 全自动闭环 |
| 096 | `UI_LOCKED_ORB_SHIELD` `心藤` | **心符石锁定/化血(SI218)** | `ICON196` | `ICON_WEATHERED_BOMB_HINT` → `HazardBits::BloodDrain`, `HazardBits::LockedHurt`, `RuleConfig.mustClearBloodDrain` | 🖌️化血/锁定珠 (BloodDrain) | 全自动闭环 |
| 097 | `UI_SEALED_CHAIN_ORB` `铁链` | **封印符石/禁石锁定(铁链灰岩)** | `ICON197` | `ICON_WEATHERED_BOMB_HINT` → `HazardBits::Locked`, `HazardBits::LockedHurt`, `HazardBits::LockedAtkDown` | 🖌️化血/锁定珠 (BloodDrain) / 🖌️单格优先/保留 | 手选/画笔可用 |
| 098 | `UI_THORN_HINT` `钢线` | **钢线/荆棘符石先兆** | `ICON815` | `ICON_WEATHERED_BOMB_HINT` → `HazardBits::Thorn` | 🖌️荆棘珠 (Thorn) | 全自动闭环 |
| 099 | `UI_MUSIC_ORB_HINT` `珠#10` | **音乐符石先兆** | `ICON1053` | `ICON_LUMINOUS` → `TileFlagBits::MusicOrb`, `ElementPriority::KeepAtLeastOne` | `keep_element_at_least_one` / 🖌️音乐留底 (MusicOrb) | Phase2新闭环 |
| 100 | `UI_FOAM_ORB_HINT` `珠#13` | **泡沫符石先兆** | `ICON1210` | `ICON_WEAKENED_FORBID` → `HazardBits::Foam`, `RuleConfig.mustClearFoam` | 🖌️泡沫珠 (Foam) | 全自动闭环 |
| 101 | `UI_EVIL_ORB_HINT` `珠#12` | **邪恶能量符石先兆** | `ICON427` | `ICON_WEAKENED_FORBID` → `HazardBits::EvilEnergy` | 🖌️邪恶能量珠 (EvilEnergy) | 全自动闭环 |
| 102 | `UI_BLOOD_THORN_HINT` `珠#20` | **刺血符石先兆** | `ICON1504, ICON1505, ICON1506, ICON1507, ICON1508...` | `ICON_WEATHERED_BOMB_HINT` → `HazardBits::BloodThorn`, `ElementRule.maxTotalOrbs` | 🖌️刺血珠 (BloodThorn) | 全自动闭环 |

#### `075` 虚之印记(10重即死) (`ICON_VOID_MARK`)
- **图标与编号**：SKI468 / SKI480~489 (1~10重层数) / 印#16｜无损图池：`ICON468, ICON480, ICON481, ICON482, ICON483, ICON484, ICON485, ICON486, ICON487, ICON488, ICON489`
- **易混避坑**：此前有 4 个紫色虚印被误标进 ICON_ORB_PROTECTION！敌侧无数字图与我方左侧 1~10 层图均标本项。
- **权威规则说明**：【虛之印記（疊滿 10 重即死）】（带金属金边紫粉彼岸花圆印，无损主图 ICON468 + 1~10 重层数图族 ICON480~489）：每消除 1 粒带虚之印记的符石叠加 1/2 重，叠满 10 重回合末即死（务必避消！）；敌侧无数字图与我方左侧层数图均标本项并填写层数，独立第 43 类 ICON_VOID_MARK。
- **版面实貌**：带紫菊花虚之印记角标的符石实貌。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=每消除 1 粒虚之印记符石叠加层数，叠至 10 重立即即死！须严控避消虚印符石｜波次=全回合累积层数避消｜解层=无多层解层
- **解算与 App 入口**：分类=`印记避消 (VoidMark)`｜入口=策略Tab / 悬浮窗「保留/避消」+ 盘面编辑器「保留」画笔｜覆盖=✅ 自动识别+自动挂盾（专用第 43 类 ICON_VOID_MARK 识别，支持单格保留或按色限消。）
- **标定台规范**：属性多选(`elem`) · 数字(`NONENONE`)
- **141项审查勘误**：左图升无损 ICON468 + 全 10 重层数 ICON480~489；接收 4 框自 #047 迁入；精准回填 11 个左侧层数框数字。

#### `076` 力的印记 (`ENC_019_POWER_MARK`)
- **图标与编号**：SKI517 / SKI521~530 (1~10重层数) / ENC#19｜无损图池：`ICON517, ICON521, ICON522, ICON523, ICON524, ICON525, ICON526, ICON527, ICON528, ICON529, ICON530`
- **易混避坑**：与虚之印记避消相反：力的印记必须优先消除叠加至满重（常 10 重）才可对敌造成伤害。
- **权威规则说明**：【#19 力的印記】（银灰齿轮环内橙光握拳，无损主图 ICON517 + 1~10 重层数图族 ICON521~530）：消除带力的印记符石可累积印记重数，必须叠满指定最高重数（常为 10 重）方能对敌人造成有效伤害；如有层数请填入数字，底层归属 ICON_VOID_MARK。
- **版面实貌**：带银拳齿轮力的印记角标符石实貌（无损 ICON517 角标）。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=消除带力的印记符石累积层数，叠满指定最高重数（常 10 重）后才可对敌造成伤害｜波次=跨回合高优累计消除｜解层=无多层解层
- **解算与 App 入口**：分类=`印记高优消除 (PowerMark)`｜入口=盘面编辑器「优先必消」画笔 / 6×5 属性矩阵高优｜覆盖=✅ 自动识别+自动挂盾（高优清除带力的印记珠快速叠满层数。）
- **标定台规范**：属性多选(`elem`) · 数字(`NONENONE`)
- **141项审查勘误**：左图升无损 ICON517 + 1~10 重 ICON521~530；开启 digit=True 录入层数；右图角标升级无损 ICON517。

#### `077` 阴之气(层数光环) (`ENC_068_YIN_QI`)
- **图标与编号**：SKI1331 / ENC#68｜无损图池：`ICON1331`
- **易混避坑**：非减伤/增攻！官方规则：阴之气 ≥0 拘束全队禁止主动技/龙刻，须消净化印记珠减层，归 0 回合末解除。
- **权威规则说明**：【#68 陰之氣（層數光環）】（紫黑新月与星芒光环 + 层数数字，无损 ICON1331）：敌人持有阴之气（≥0 层）时，全体成员被拘束禁止发动龙刻脉动、主动技与龙刻技；每消除 1 粒「净化印记」符石减 1 层，0 层回合末解除。请填入层数，底层归属 ICON_VOID_MARK。
- **版面实貌**：配套「净化印记 (金圈满月)」符石实貌（每消 1 粒减 1 层阴之气）。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=优先消除带净化印记的符石快速削减阴之气层数至 0｜波次=跨回合削层高优｜解层=无多层解层
- **解算与 App 入口**：分类=`五气削层 (Qi/Mark)`｜入口=盘面自动高优消除对应印记珠 / 盘面编辑器「优先」画笔｜覆盖=✅ 自动识别+自动挂盾（与净化印记联动，优先消除带印记符石减层。）
- **标定台规范**：数字(`NONENONE`)
- **141项审查勘误**：左图纯无损 ICON1331 (+#68) 剔除跨类串扰；彻底纠正原误写的减伤增攻文案。

#### `078` 净化印记(金圈满月·减阴气) (`UI_MARK_GAZE`)
- **图标与编号**：SKI617 / 印#15｜无损图池：`ICON617`
- **易混避坑**：全属性共用金圈满月图标 ICON617，专门用于削减敌方 #68 阴之气。
- **权威规则说明**：【印#15 淨化印記（金圈滿月 · 減陰氣）】（金圈满月星芒，无损 ICON617 / SKI617，全属性共用）：常伴随 #68 阴之气一同出现：每回合为指定属性符石附加净化印记，每消除 1 粒减少敌人 1 层阴之气（召唤师死亡清空）；底层归属 ICON_VOID_MARK。
- **版面实貌**：官方 status_15/orb_0.png 高对比金圈满月净化印记水珠实拍。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=每消除 1 粒净化印记珠减少敌人 1 层阴之气（召唤师死亡清空）｜波次=全回合高优消除｜解层=无多层解层
- **解算与 App 入口**：分类=`印记高优消除 (Mark)`｜入口=盘面自动高优消除 / 盘面编辑器「优先」画笔｜覆盖=✅ 自动识别+自动挂盾（标记或自动检出印记珠后拉高该格/该色消珠权重。）
- **标定台规范**：属性多选(`elem`)
- **141项审查勘误**：左图升 APK 无损 ICON617 (印#15)；右图换官方 status_15/orb_0.png 高对比实拍。

#### `079` 阳之气(层数光环) (`ENC_069_YANG_QI`)
- **图标与编号**：SKI1332 / ENC#69｜无损图池：`ICON1332`
- **易混避坑**：阳之气 ≥0 期间：无法造伤/消耗、吸伤回血且免疫状态；须消淡化印记珠归 0 后回合末解除。
- **权威规则说明**：【#69 陽之氣（層數光環）】（金黄烈日尖芒光环 + 层数数字，无损 ICON1332）：敌人持有阳之气（≥0 层）时：①无法受到伤害或血量消耗；②将我方攻击伤害转化为自身回血；③免疫所有控制状态；每消除 1 粒「淡化印记」符石减 1 层，0 层回合末消失。请填入层数，底层归属 ICON_VOID_MARK。
- **版面实貌**：配套「淡化印记 (红圈白剑)」符石实貌（每消 1 粒减 1 层阳之气）。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=优先消除带淡化印记的符石削减阳之气层数至 0｜波次=跨回合削层高优｜解层=无多层解层
- **解算与 App 入口**：分类=`五气削层 (Qi/Mark)`｜入口=盘面自动高优消除对应印记珠 / 盘面编辑器「优先」画笔｜覆盖=✅ 自动识别+自动挂盾（与淡化印记联动优先消珠削层。）
- **标定台规范**：数字(`NONENONE`)
- **141项审查勘误**：左图纯无损 ICON1332 (+#69)；补齐 3 条官方核心效果；右图角标升无损 ICON1330。

#### `080` 淡化印记(红圈白剑·减阳气) (`UI_MARK_CHASE`)
- **图标与编号**：SKI1330 / 印#14｜无损图池：`ICON1330`
- **易混避坑**：全属性共用红圈白剑图标 ICON1330，专门用于削减敌方 #69 阳之气。
- **权威规则说明**：【印#14 淡化印記（紅圈白劍 · 減陽氣）】（红圈白剑，无损 ICON1330 / SKI1330，全属性共用）：常伴随 #69 阳之气一同出现：每回合为指定属性符石附加淡化印记，每消除 1 粒减少敌人 1 层阳之气；底层归属 ICON_VOID_MARK。
- **版面实貌**：带红圈白剑淡化印记角标的符石实貌（无损 ICON1330）。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=每消除 1 粒淡化印记珠减少敌人 1 层阳之气｜波次=全回合高优消除｜解层=无多层解层
- **解算与 App 入口**：分类=`印记高优消除 (Mark)`｜入口=盘面自动高优消除 / 盘面编辑器「优先」画笔｜覆盖=✅ 自动识别+自动挂盾（高优消除带淡化印记符石。）
- **标定台规范**：属性多选(`elem`)
- **141项审查勘误**：左图升无损 ICON1330 (印#14)；右图角标同步升级无损 ICON1330。

#### `081` 雷之气(层数光环) (`ENC_072_THUNDER_QI`)
- **图标与编号**：SKI1551 / ENC#72｜无损图池：`ICON1551`
- **易混避坑**：雷之气 ≥0 期间击中敌人会遭高额反伤（常 100 万）且陷入永久触电，须消除雷印记珠归 0。
- **权威规则说明**：【#72 雷之氣（層數光環）】（金黄双闪电 + 层数数字，无损 ICON1551）：敌人持有雷之气（≥0 层）时：①每个攻击击中敌人的成员受到指定伤害（常 100 万）；②陷入永久触电（封主动技/角色珠/流光入头像）；每消除 1 粒「除雷印记」符石减 1 层，0 层回合末消失。请填入层数，底层归属 ICON_VOID_MARK。
- **版面实貌**：配套「除雷印记 (铜圈雷针)」光珠实貌（无损 ICON1552 角标）。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=优先消除带除雷印记符石削减雷之气层数至 0｜波次=跨回合削层高优｜解层=无多层解层
- **解算与 App 入口**：分类=`五气削层 (Qi/Mark)`｜入口=盘面自动高优消除对应印记珠 / 盘面编辑器「优先」画笔｜覆盖=✅ 自动识别+自动挂盾（与除雷印记联动高优消除。）
- **标定台规范**：数字(`NONENONE`)
- **141项审查勘误**：左图纯无损 ICON1551 (+#72)；补全反伤+永久触电官方完整规则。

#### `082` 除雷印记(铜圈雷针·减雷气) (`UI_MARK_WEATHER`)
- **图标与编号**：SKI1552 / 印#19｜无损图池：`ICON1552`
- **易混避坑**：全属性共用铜圈雷针图标 ICON1552，专门用于削减敌方 #72 雷之气。
- **权威规则说明**：【印#19 除雷印記（銅圈雷針 · 減雷氣）】（铜金圈避雷针电弧，无损 ICON1552 / SKI1552，全属性共用）：常伴随 #72 雷之气一同出现：每回合为指定属性符石附加除雷印记，每消除 1 粒减少敌人 1 层雷之气（召唤师死亡清空）；底层归属 ICON_VOID_MARK。
- **版面实貌**：带铜圈雷针除雷印记角标符石实貌（无损 ICON1552）。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=每消除 1 粒除雷印记珠减少敌人 1 层雷之气｜波次=全回合高优消除｜解层=无多层解层
- **解算与 App 入口**：分类=`印记高优消除 (Mark)`｜入口=盘面自动高优消除 / 盘面编辑器「优先」画笔｜覆盖=✅ 自动识别+自动挂盾（高优消除带除雷印记符石。）
- **标定台规范**：属性多选(`elem`)
- **141项审查勘误**：左图与右图角标全面升级无损 ICON1552 (印#19)。

#### `083` 炎之气(红翼层数光环) (`ENC_073_FLAME_QI`)
- **图标与编号**：SKI1553 / ENC#73｜无损图池：`ICON1553`
- **易混避坑**：红翼层数光环，切勿误标为 #31 血浴（ICON693）！炎之气未归 0 击杀敌人将自扣 100% 血。
- **权威规则说明**：【#73 炎之氣（紅翼層數光環）】（暗红烈焰双翼 + 层数数字，无损 ICON1553 / SKI1553）：敌人持有炎之气（≥0 层）时：①数值/次数护盾失效；②无视所有减伤与意志技能；③敌人死亡时消耗召唤师 100% 生命力即死！每消除 1 粒「消炎印记」符石减 1 层，0 层回合末消失。请填入层数，底层归属 ICON_VOID_MARK。
- **版面实貌**：配套「消炎印记 (红圈绿叶)」火珠实貌（无损 ICON1554 角标）。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=优先消除带消炎印记符石将炎之气削减至 0（防止击杀敌方时自爆 100% 血量）｜波次=跨回合削层高优｜解层=无多层解层
- **解算与 App 入口**：分类=`五气削层 (Qi/Mark)`｜入口=盘面自动高优消除对应印记珠 / 盘面编辑器「优先」画笔｜覆盖=✅ 自动识别+自动挂盾（与消炎印记联动高优消除。）
- **标定台规范**：数字(`NONENONE`)
- **141项审查勘误**：左图纯无损 ICON1553 (+#73)；补全 3 条官方核心效果；接收 1 框自 #078 血浴迁入。

#### `084` 消炎印记(红圈绿叶·减炎气) (`UI_MARK_SCORCH`)
- **图标与编号**：SKI1554 / 印#18｜无损图池：`ICON1554`
- **易混避坑**：全属性共用红圈绿叶图标 ICON1554，专门用于削减敌方 #73 炎之气。
- **权威规则说明**：【印#18 消炎印記（紅圈綠葉 · 減炎氣）】（红金圆环绿叶扇纹，无损 ICON1554 / SKI1554，全属性共用）：常伴随 #73 炎之气一同出现：每回合为指定属性符石附加消炎印记，每消除 1 粒减少敌人 1 层炎之气（召唤师死亡清空）；底层归属 ICON_VOID_MARK。
- **版面实貌**：带红圈绿叶消炎印记角标符石实貌（无损 ICON1554）。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=每消除 1 粒消炎印记珠减少敌人 1 层炎之气｜波次=全回合高优消除｜解层=无多层解层
- **解算与 App 入口**：分类=`印记高优消除 (Mark)`｜入口=盘面自动高优消除 / 盘面编辑器「优先」画笔｜覆盖=✅ 自动识别+自动挂盾（高优消除带消炎印记符石。）
- **标定台规范**：属性多选(`elem`)
- **141项审查勘误**：左图与右图角标全面升级无损 ICON1554 (印#18)；保留 3/3 已审框。

#### `085` 幽闭空间(黑白灰度) (`ICON_MONOCHROME_DISGUISE`)
- **图标与编号**：SKI099 (#48 幽闭空间) / SKI1200 (幽闭之途) / ENC#48｜无损图池：`ICON099, ICON1200`
- **易混避坑**：盘面整盘或轨迹变为黑白灰度；由 #1/#2 纯视觉神经网络识别灰度符石内纹路复原 6 属真色。
- **权威规则说明**：【#48 幽閉空間（黑白灰度版面）】（黑银灰阶爱心符石，无损主图 ICON099 + 石框银心幽闭之途 ICON1200）：整个盘面（或转珠经过轨迹）褪为黑白灰阶，端侧将自动激活色盲浮雕模型还原水火木光暗心底色；无需勾选属性和数字。
- **版面实貌**：官方黑白灰度符石实貌（依赖纹路区分水火木光暗心）。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=纯视觉干扰，物理消珠按符石真实属性判定｜波次=视觉纹路复色｜解层=无多层解层
- **解算与 App 入口**：分类=`视觉复色先兆 (VisualHints)`｜入口=自动触发视觉黑白复色模式 + 盘面编辑器校验｜覆盖=✅ 自动识别+自动挂盾（ONNX 检出后向 BoardMasterV4/BadgeMicroV4 开启黑白视觉先验提示。）
- **标定台规范**：无额外修饰器
- **141项审查勘误**：左图无损 ICON099/1200 (+#48)；清理 9 条待审（2 补 ui_id、4 迁移形换影、3 删 CD 误检）。

#### `086` 移形换影(伪装骗色) (`ENC_049_DISGUISE`)
- **图标与编号**：SKI202 / ENC#49｜无损图池：`ICON202`
- **易混避坑**：与 #48 黑白不同，#49 将符石伪装成错误颜色（移形换影），需通过视觉识别或记忆透视辨真色。
- **权威规则说明**：【#49 移形換影（偽裝騙色）】（七彩拼色圆轮，无损 ICON202）：版面符石被幻化为错误伪装色/外观（无法直接从外观判断真实本质，需靠记忆或技能识破）；底层归属 ICON_MONOCHROME_DISGUISE。
- **版面实貌**：示意图：伪装骗色符石（外显色与真实属性不一致）。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=纯视觉骗色干扰，物理按真实底色消除｜波次=视觉先兆提示｜解层=无多层解层
- **解算与 App 入口**：分类=`视觉骗色先兆 (VisualHints)`｜入口=自动弹出伪装视觉提示 + 盘面编辑器速改｜覆盖=✅ 自动识别+自动挂盾（自动触发 BoardVisualHints.hasDisguise 警示条。）
- **标定台规范**：无额外修饰器
- **141项审查勘误**：左图纯无损 ICON202 (+#49)；承接 #098 分流迁入的 4 个真移形换影待审框。

#### `087` 问号/隐藏符石先兆(?) (`UI_QUESTION_ORB_HINT`)
- **图标与编号**：SKI090 (问号/隐藏符石)｜无损图池：`ICON090`
- **易混避坑**：与 #38 漆黑照明（黑日食暗屏 ICON629）及雾化（ICON810）区分；剔除错误副模板 ICON782。
- **权威规则说明**：【問號符石 / 隱藏問號珠先兆（?）】（暗青发光圆球 + 白色「?」，唯一无损 ICON090 / SKI090）：敌人制造问号珠 / 问号珠·结 / 问号珠·转 / 隐匿之途，将盘面/掉落/轨迹符石转为隐藏属性的「?」问号珠；底层对齐 ICON_TERRAIN_HAZARD_HINT（注意区分 #38 黑日食暗屏 ICON629）。
- **版面实貌**：实拍黑绿发光问号「?」隐藏符石实貌。
- **转珠物理规则**：起手=无限制｜穿越/触碰=抓起/划过（问号·转）或常规移动可触发实时重算；未知珠无法直接确认配对｜停手=无限制｜消除/解除=常规 3 连消除｜波次=视觉隐藏/起手重算｜解层=无多层解层
- **解算与 App 入口**：分类=`隐藏珠先兆 (Question)`｜入口=视觉提示 + 起手后定点重算 (fixedStartCell)｜覆盖=✅ 自动识别+自动挂盾（支持问号珠识别、提示与起手定点重算机制。）
- **标定台规范**：无额外修饰器
- **141项审查勘误**：纯留无损 ICON090；剔除误配 ICON782；承接 #087 迁入的 3 个已审问号框（共 6 框）。

#### `088` 漆黑照明/结聚(黑日食暗屏) (`ENC_038_SPOTLIGHT`)
- **图标与编号**：SKI629 / ENC#38 (漆黑照明) & #42 (漆黑结聚)｜无损图池：`ICON629`
- **易混避坑**：黑日食白光环：#38 全盘漆黑仅照亮手指周边，#42 手指周边反陷入漆黑；严禁混为问号珠。
- **权威规则说明**：【#38 漆黑照明 / #42 漆黑結聚（黑日食暗屏）】（黑底白光环日食图标，无损 ICON629）：#38 漆黑照明使全盘陷入漆黑仅照亮手指触碰范围；#42 漆黑结聚则仅手指及周边陷入漆黑；底层归属 ICON_TERRAIN_HAZARD_HINT（区别于 ICON090 问号圆球）。
- **版面实貌**：示意图：全盘漆黑仅局部照明光圈可见盘面。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=纯视野遮蔽，物理消除按真实盘面属性执行｜波次=视觉遮蔽先兆｜解层=无多层解层
- **解算与 App 入口**：分类=`视野遮蔽先兆 (VisualHints)`｜入口=自动弹出漆黑照明视觉提示｜覆盖=✅ 自动识别+自动挂盾（自动触发 BoardVisualHints.hasHiddenOrbs。）
- **标定台规范**：无额外修饰器
- **141项审查勘误**：左图纯无损单模板 ICON629 (+#38)；顺带修复 ref_atlas 遗留 QUESTION->ENC:038 错配。

#### `089` 电击符石先兆 (`ICON_ELECTRIFIED_HINT`)
- **图标与编号**：SKI276 / 符石状态 珠#01｜无损图池：`ICON276`
- **易混避坑**：触碰电击珠仅强制停手、不扣血；但回合末若有残留未消，全队攻归 0！
- **权威规则说明**：【珠#01 電擊符石先兆】（褐灰裂纹石块斜劈青白闪电，无损原图 ICON276 / SKI276）：敌人会在版面制造电击符石——①一经触碰立即强制停止移动符石（不扣血）；②回合结束若仍有电击符石未被消除，全队攻击力变为 0（主动技转色或龙刻无法解除电击状态）；无需勾选属性和数字。
- **版面实貌**：官方 status_01/orb_0.png 蓝白电弧缠绕符石实貌。
- **转珠物理规则**：起手=无限制｜穿越/触碰=一经触碰立即强制停手（不扣血）｜停手=无限制｜消除/解除=回合结束前必须全部消除（否则全队攻归 0）；转色/龙刻无法解除电击状态｜波次=禁碰且必全消｜解层=无多层解层
- **解算与 App 入口**：分类=`电击障碍珠 (Electrified)`｜入口=盘面自动检出 + 盘面编辑器「电击」画笔｜覆盖=✅ 自动识别+自动挂盾（C++20 强制 0 碰绕行且必须将全部电击珠消净。）
- **标定台规范**：无额外修饰器
- **141项审查勘误**：纯无损 ICON276；修正文案（不扣血、仅攻归 0 可回血）；回填 13 条 ui_id 并删 3 条误报。

#### `090` 冻结/冰封符石先兆(冰晶灰岩) (`UI_FROZEN_HINT`)
- **图标与编号**：SKI198 (半冰冻) / SKI205 (直接冰封) / 符石状态 珠#03｜无损图池：`ICON198, ICON205`
- **易混避坑**：原误配 ICON002（实为打在敌身的控场冰冻 Debuff）！物理关键：冰封期间不可消但**仍可正常触碰移动**！
- **权威规则说明**：【珠#03 凍結 / 冰封符石先兆（冰晶灰岩）】（蓝灰石块底包冰晶 ICON198 为冻结，冰晶包覆过半 ICON205 为直接冰封；注：蓝冰柱 ICON002 为打在敌人身上的控场 Debuff）：①「半冰冻」首回合可正常消除/转化/引爆，未消则下回合进入 3 回合冰封；②「冰封」历 3→2→1 回合自动溶解，期间不可消除/转化/引爆，但转珠时仍可正常触碰移动！底层归属 ICON_FROZEN_PETRIFIED_HINT。
- **版面实貌**：官方 status_03/orb_0.png 冻结/冰封符石实貌（Stage ①/② 统一支持 4 态子选项：半冰冻/冰封3/2/1回）。
- **转珠物理规则**：起手=无限制｜穿越/触碰=半冰冻与冰封 1~3 回均**可正常触碰移动**（非硬墙！）｜停手=无限制｜消除/解除=半冰冻首回合可正常消除/转化/引爆（未消则进 3 回冰封）；冰封 3/2/1 回期间不可消除/转化/引爆，回合结束自动融化 1 阶｜波次=可移动·冰封期不可消｜解层=4态: 半冰冻 → 冰封3回 → 冰封2回 → 冰封1回 → 溶解
- **解算与 App 入口**：分类=`冻结/冰封物理 (Frozen/IceSealed)`｜入口=盘面自动检出 + 盘面编辑器「冻结 / 冰封」画笔｜覆盖=✅ 已补齐解算/物理闭环（Phase 2 修复 board.hpp Cell::isImmovable() 误把 IceSealed 当硬墙不可移动的核心物理 Bug！）
- **标定台规范**：扩展胶囊(`FREEZE_4`)
- **141项审查勘误**：左图纠偏为无损 ICON198/205 (珠#03) 剔除 ICON002；Stage ①/② 上线统一 4 态胶囊；抢救迁入 7 个已审 ICON205 框。

#### `091` 石化符石先兆(红纹黑岩) (`ICON_FROZEN_PETRIFIED_HINT`)
- **图标与编号**：SKI298 / 符石状态 珠#04｜无损图池：`ICON298`
- **易混避坑**：原误配 ICON001（敌身石化 Debuff），而真身红纹黑岩 ICON298 曾错挂在 #25 燃烧下！
- **权威规则说明**：【珠#04 石化符石先兆（紅紋黑岩）】（暗蓝黑龟裂透红熔岩块，无损原图 ICON298 / SKI298；注：灰白石堆 ICON001 为敌方控场 Debuff，切勿与 #25 燃烧混淆）：敌人施加 1~3 重石化——石化珠不可移动也不可直接消除，须在其上下左右四邻消除符石逐层解封（首批每次仅解 1 重）；未清常触发敌方高倍防御。底层归属 ICON_FROZEN_PETRIFIED_HINT。
- **版面实貌**：官方 status_04/orb_0.png 龟裂黑岩石化符石实貌（支持 1重/2重/3重 子选项）。
- **转珠物理规则**：起手=无限制｜穿越/触碰=不可移动（硬阻挡无法拖拽或互换）｜停手=无限制｜消除/解除=不可直接消除；须消除其上下左右四邻符石每次解除 1 重石化（首批最多解 1 重，多重需天降连消或解石化技）｜波次=不可移动·四邻解层｜解层=3重: 3重 → 2重 → 1重 → 还原
- **解算与 App 入口**：分类=`石化障碍珠 (Petrified)`｜入口=盘面自动检出 + 盘面编辑器「石化」画笔｜覆盖=✅ 自动识别+自动挂盾（C++20 严格设为不可移动并启用四邻消除解层加权。）
- **标定台规范**：扩展胶囊(`PETRIFY_3`)
- **141项审查勘误**：左图归还官方无损 ICON298 (珠#04) 剔除 ICON001；Stage ①/② 上线 1~3 重石化胶囊；保留 1 个已审真框。

#### `092` 凝结符石先兆(红晶冰壳) (`UI_COAGULATED_HINT`)
- **图标与编号**：SKI676 (红晶) / SKI623 (青晶) / 符石状态 珠#05｜无损图池：`ICON676, ICON623`
- **易混避坑**：原误配 ICON198（实为冻结）！敌技栏为鲜红切面结晶 ICON676，盘面实貌为青蓝冰川结晶壳。
- **权威规则说明**：【珠#05 凝結符石先兆（紅晶冰殼）】（鲜红切面结晶 ICON676 / SKI676 + 青晶变体 ICON623，版面实貌为青蓝冰川结晶壳）：施加 1~3 重凝结——不可移动/消除/转化/引爆，须四邻消除逐层破冰（普通炸冻/石化技无效）；场上凝结愈多敌人减伤愈高，且敌人攻击按残留数额外追打！底层归属 ICON_FROZEN_PETRIFIED_HINT。
- **版面实貌**：官方 status_05/orb_0.png 亮青蓝冰川结晶壳凝结符石实貌（支持 1重/2重/3重）。
- **转珠物理规则**：起手=无限制｜穿越/触碰=不可移动（硬阻挡）｜停手=无限制｜消除/解除=不可直接消除/转化/引爆，须消除四邻每波解 1 重；场上残留愈多敌减伤愈高且敌攻按残留数追打｜波次=不可移动·四邻解层｜解层=3重: 3重 → 2重 → 1重 → 还原
- **解算与 App 入口**：分类=`凝结障碍珠 (Coagulated)`｜入口=盘面自动检出 + 盘面编辑器「凝结」画笔｜覆盖=✅ 自动识别+自动挂盾（C++20 完整模拟不可移动与四邻逐波解层加权。）
- **标定台规范**：扩展胶囊(`COAG_3`)
- **141项审查勘误**：左图纠偏为无损 ICON676/623 (珠#05) 踢 ICON198；Stage ①/② 上线 1~3 重凝结胶囊。

#### `093` 风化符石先兆(金裂石) (`ICON_WEATHERED_BOMB_HINT`)
- **图标与编号**：SKI151 / 符石状态 珠#02｜无损图池：`ICON151`
- **易混避坑**：重大勘误：真风化是金裂石 ICON151（曾被误挂在强化珠盾！），原挂在此处的绿 X 灰石 ICON209 实为 #41 连环光牢。
- **权威规则说明**：【珠#02 風化符石先兆（金裂石）】（金黄爆裂裂纹石块，无损原图 ICON151 / SKI151；注：绿X灰石 ICON209 为 #41 连环光牢，亦勿误标为 #03 强化盾）：制造风化符石（风化·先 / 风化·转）——一经触碰立即强制停手并按敌技扣血（无倒数自爆），击杀敌人后风化仍留存盘面须消除解除；底层归属 ICON_WEATHERED_BOMB_HINT。
- **版面实貌**：官方 status_02/orb_0.png 金色爆裂裂纹风化符石实貌。
- **转珠物理规则**：起手=无限制｜穿越/触碰=一经触碰立即强制停手（并常同步扣除 3000/15000/% 血量）；直接抓起可破风化但立刻断珠｜停手=无限制｜消除/解除=需通过消除解除（敌死后风化仍残留盘面）｜波次=禁碰·消除解除｜解层=无多层解层
- **解算与 App 入口**：分类=`风化障碍珠 (Weathered)`｜入口=盘面自动检出 + 盘面编辑器「风化」画笔｜覆盖=✅ 自动识别+自动挂盾（C++20 默认 0 碰严避风化并鼓励安全消除解除。）
- **标定台规范**：无额外修饰器
- **141项审查勘误**：左图归还官方无损 ICON151 (珠#02)；迁出 2 框光牢至 #082；接收真风化框；清理 103 条误报待审。

#### `094` 爆破炸弹符石先兆 (`UI_BOMB_HINT`)
- **图标与编号**：SKI833 / 符石状态 珠#09｜无损图池：`ICON833`
- **易混避坑**：重大物理勘误：神魔爆破炸弹为「触碰扣血（不强制停手）」，**绝无《智龙迷城》倒数归零自爆必消机制**！
- **权威规则说明**：【珠#09 爆破炸彈符石先兆】（灰黑六角机械地雷 + 中央红核，无损 ICON833）：版面生成爆破炸弹——手指一经触碰即扣除指定血量（如 15,000 点，不强制停手且【护盾】可抵挡；注意神魔炸弹无倒数归零自爆，不碰即安全，切勿与《智龙迷城》爆弹混淆！）；底层归属 ICON_WEATHERED_BOMB_HINT。
- **版面实貌**：官方 status_09/orb_0.png 六角红核爆破炸弹符石实貌。
- **转珠物理规则**：起手=无限制｜穿越/触碰=触碰经过即扣除指定生命力（如 15,000，不强制停手，护盾可挡）｜停手=无限制｜消除/解除=可常规消除但不强制必须首消清光（不碰即安全）｜波次=避碰扣血（非必消）｜解层=无多层解层
- **解算与 App 入口**：分类=`爆破炸弹珠 (Bomb)`｜入口=盘面自动检出 + 盘面编辑器「炸弹」画笔｜覆盖=✅ 已补齐解算/物理闭环（Phase 2 修复 rules.hpp mustClearBomb 默认改为 false（与 PAD0 彻底解耦），严避触碰而不强迫盲消。）
- **标定台规范**：无额外修饰器
- **141项审查勘误**：左图升无损 ICON833 (珠#09)；彻底清除 PAD 倒数自爆串味误述。

#### `095` 锁定/化血符石先兆(无色藤石) (`UI_BLOOD_LOCK_HINT`)
- **图标与编号**：SKI222 / 符石状态 珠#08｜无损图池：`ICON222`
- **易混避坑**：褐灰无色藤蔓石块为通用化血/锁定图标；粉红心珠专版藤蔓为心藤 ICON196。
- **权威规则说明**：【珠#08 鎖定 / 化血符石先兆（無色藤石塊）】（褐灰裂纹藤蔓石块，无损 ICON222 / SKI222）：官方化血与锁定通用敌技图标——若回合末仍有化血珠未消，则①无法造成伤害、②敌人吸伤回血（锁定变体则未消回血/引爆扣血/每消减攻 20%）；可勾选锁定属性色，底层对齐 ICON_WEATHERED_BOMB_HINT。
- **版面实貌**：官方 status_08/orb_0.png 红暗锁链藤蔓化血/锁定符石实貌。
- **转珠物理规则**：起手=无限制｜穿越/触碰=化血/常规锁定可移动；部分重锁不可移动｜停手=无限制｜消除/解除=回合末若有化血珠未消，无法对敌造伤且敌回复等量血（必首消清光！）｜波次=必首消清光｜解层=无多层解层
- **解算与 App 入口**：分类=`化血/锁定珠 (BloodDrain/Locked)`｜入口=盘面自动检出 + 盘面编辑器「化血」画笔｜覆盖=✅ 自动识别+自动挂盾（C++20 强制首消清光所有化血符石。）
- **标定台规范**：属性多选(`elem`)
- **141项审查勘误**：纯留无损 ICON222 (珠#08)；保留 10 已审并同步 class_id，承接 #086(1) 与 #106(6) 迁入框。

#### `096` 心符石锁定/化血(SI218) (`UI_LOCKED_ORB_SHIELD`)
- **图标与编号**：SKI196 / Fandom SI218 (心符石锁定/化血)｜无损图池：`ICON196`
- **易混避坑**：粉红心珠缠绕铁藤专指心属锁定/化血（水火木光暗共用无色藤石 ICON222）；铁链灰岩 ICON197 已拆出为独立封印符石。
- **权威规则说明**：【心藤 心符石鎖定 / 化血（SI218）】（粉红心珠外裹灰白石壳藤锁，无损 ICON196 / SI218；水火木光暗无独立石藤图标均归上方珠#08 ICON222）：敌人将心符石锁定或化血，已自动预设[心]，底层对齐 ICON_WEATHERED_BOMB_HINT。
- **版面实貌**：官方 status_08/orb_0.png 化血锁定实貌（心属性专版）。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=心符石附加化血或锁定，通常须首批消除清光心化血（或避消减攻锁心）｜波次=首批必消/依锁定子类型｜解层=无多层解层
- **解算与 App 入口**：分类=`心符石锁定/化血 (BloodDrain)`｜入口=盘面自动检出 + 盘面编辑器「化血」画笔｜覆盖=✅ 自动识别+自动挂盾（预置心属性并归属化血/锁定处理闭环。）
- **标定台规范**：属性多选(`elem`)
- **141项审查勘误**：更名「心藤 心符石锁定/化血(SI218)」；纯留无损 ICON196 预置心属；拆出 ICON197 为独立项。

#### `097` 封印符石/禁石锁定(铁链灰岩) (`UI_SEALED_CHAIN_ORB`)
- **图标与编号**：SKI197 / Fandom SI223 (封印符石 / 禁石锁定)｜无损图池：`ICON197`
- **易混避坑**：灰紫岩交叉尖刺铜链（非心珠藤蔓 ICON196）：双重封印未消禁转珠，禁石锁定消除封成员主动技 2 回。
- **权威规则说明**：【封印符石 / 禁石鎖定（鐵鏈灰岩 · SI223）】（灰紫岩交叉尖刺铜链，无损 ICON197 / SI223）：对应双重封印符石（未消禁转珠）或禁石锁定 2 回（消除封锁成员主动技 2 回）；底层对齐 ICON_WEATHERED_BOMB_HINT。
- **版面实貌**：示意图：铁链封印锁定符石实貌。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=依关卡变体：双重封印须首批清除防下回合禁转珠；禁石锁定消除将封锁对应成员主动技 2 回合｜波次=依变体必消或避消｜解层=无多层解层
- **解算与 App 入口**：分类=`封印/锁定符石 (Locked)`｜入口=盘面编辑器锁定/优先/保留画笔｜覆盖=🟡 支持手动选盾/盘面画笔（底层支持 LockedHurt(必消) 与 LockedAtkDown/Reserve(避消) 双轨应对。）
- **标定台规范**：无额外修饰器
- **141项审查勘误**：141项审查新增项 #6：自原 #109 拆分真实官方铁链封印符石 ICON197 (SI223)。

#### `098` 钢线/荆棘符石先兆 (`UI_THORN_HINT`)
- **图标与编号**：SKI815 / Fandom SI468 (钢线) & ESEA017 (荆棘)｜无损图池：`ICON815`
- **易混避坑**：此前误用鬼灭累红丝网 ICON644 且在 build_enemy_icon_dataset.py 中将 ICON815 错归黑白！现已彻底纠偏。
- **权威规则说明**：【鋼線 / 荊棘符石先兆（SI468）】（银魂钢线/荆棘符石，无损原图 ICON815 / SI468，同义换皮 ESEA017）：不可被技能转化，手指每触碰经过 1 次按敌人攻击力比例扣除生命值；底层归属 ICON_WEATHERED_BOMB_HINT。
- **版面实貌**：精准校准后的无底漏角荆棘/钢线符石实拍（exact_board_box=(3,544,458,922)）。
- **转珠物理规则**：起手=无限制｜穿越/触碰=可移动、可消除、不可转化；移动经过每触碰 1 次即按敌人攻击力扣除召唤师血量（默认 0 碰严避）｜停手=无限制｜消除/解除=常规 3 连消除｜波次=移动严避触碰｜解层=无多层解层
- **解算与 App 入口**：分类=`荆棘/钢线珠 (Thorn)`｜入口=盘面自动检出 + 盘面编辑器「荆棘」画笔｜覆盖=✅ 自动识别+自动挂盾（C++20 路径搜索对 Thorn 施加 0 碰强惩罚自动绕行。）
- **标定台规范**：无额外修饰器
- **141项审查勘误**：更名钢线/荆棘符石先兆；左图纯无损 ICON815 踢 ICON644；校准右图裁切消除底部光珠漏角。

#### `099` 音乐符石先兆 (`UI_MUSIC_ORB_HINT`)
- **图标与编号**：SKI1053 / 符石状态 珠#10｜无损图池：`ICON1053`
- **易混避坑**：重大规则勘误：**切忌消光音乐符石！**场上无音乐珠时无法造伤且回合末敌攻永久 10 倍并无视减伤意志！
- **权威规则说明**：【珠#10 音樂符石先兆】（蓝紫发光音符圆球，无损 ICON1053）：不可被转化！关键铁律：场上切忌将音乐珠全部消光（必须保留 ≥1 粒）——若版面无音乐符石，则无法对敌人造成伤害，且回合末敌人攻击力永久 10 倍并永久无视所有减伤与意志技能！底层归属 ICON_LUMINOUS。
- **版面实貌**：官方 status_10/orb_0.png 紫色发光音符音乐符石实貌。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=不可转化；盘面**必须至少保留 1 粒音乐符石不被消光**（消光即无伤+敌永 10 倍攻穿减伤意志）｜波次=结算后盘面至少保留 ≥1 粒｜解层=无多层解层
- **解算与 App 入口**：分类=`音乐符石留底 (MusicOrb)`｜入口=盘面自动检出 + 盘面编辑器「音乐留底」画笔 (Phase 2 补齐)｜覆盖=✅ 已补齐解算/物理闭环（Phase 2 纠正 TosRunestoneStatusCatalog 误标 PRIORITY 反义 Bug，新增 TileFlagBits::MusicOrb (bit 27) 强制至少留 1 粒！）
- **标定台规范**：无额外修饰器
- **141项审查勘误**：左图纯无损 ICON1053 (珠#10)；补齐不可转化与切忌消光的致命惩罚机制。

#### `100` 泡沫符石先兆 (`UI_FOAM_ORB_HINT`)
- **图标与编号**：SKI1210 / 符石状态 珠#13｜无损图池：`ICON1210`
- **易混避坑**：不可移动/消除/转化/引爆，须消除其上下左右四邻至少 1 格符石令泡沫破裂解除（未解除全队攻归 0）。
- **权威规则说明**：【珠#13 泡沫符石先兆】（透明淡蓝水泡球，无损 ICON1210）：不能直接消除、转化或引爆（可拖动换位），须在泡沫符石上下左右四侧消除其中 1 格符石戳破解除；未解除则全队攻击力变为 0！底层归属 ICON_WEAKENED_FORBID。
- **版面实貌**：官方 status_13/orb_0.png 彩色半透明气泡包裹的泡沫符石实貌。
- **转珠物理规则**：起手=无限制｜穿越/触碰=不可移动｜停手=无限制｜消除/解除=不可直接消除/转化/引爆，须消除上下左右四邻任意 1 格符石立即破裂解除（未解除全队攻归 0）｜波次=四邻消除破裂｜解层=无多层解层
- **解算与 App 入口**：分类=`泡沫障碍珠 (Foam)`｜入口=盘面自动检出 + 盘面编辑器「泡沫」画笔｜覆盖=✅ 自动识别+自动挂盾（C++20 强制通过四邻消除破裂所有泡沫符石。）
- **标定台规范**：无额外修饰器
- **141项审查勘误**：左图纯无损 ICON1210 (珠#13)；补齐未解除全队攻击力变 0 的官方规则。

#### `101` 邪恶能量符石先兆 (`UI_EVIL_ORB_HINT`)
- **图标与编号**：SKI427 / 符石状态 珠#12｜无损图池：`ICON427`
- **易混避坑**：此前误配为紫焰 ICON817！真身为黑角裂纹灰雾岩 ICON427（与珠#12 百科徽章余弦 0.9757）。
- **权威规则说明**：【珠#12 邪惡能量符石先兆】（黑角裂纹灰雾岩，无损官方原图 ICON427）：不能还原、不能转化为强化符石；每消除 1 粒邪恶能量符石都会按比例大幅削减全队攻击力（应尽量避消）；底层归属 ICON_WEAKENED_FORBID。
- **版面实貌**：官方 status_12/orb_0.png 黑紫邪气缠绕的邪恶能量符石实貌。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=不可还原、不可转为强化符石；每消除 1 粒邪恶能量符石全队攻击力按比例下降（尽量避消）｜波次=全回合避消降伤｜解层=无多层解层
- **解算与 App 入口**：分类=`邪恶能量避消 (EvilEnergy)`｜入口=盘面自动检出 + 盘面编辑器「邪恶能量」画笔｜覆盖=✅ 自动识别+自动挂盾（C++20 对消除邪恶能量珠施加减攻扣分自动避消。）
- **标定台规范**：无额外修饰器
- **141项审查勘误**：左图纠偏为官方无损 ICON427 (珠#12) 剔除紫焰 ICON817；补全不可还原/强化规则。

#### `102` 刺血符石先兆 (`UI_BLOOD_THORN_HINT`)
- **图标与编号**：SKI1504 (无色) / SKI1505~1510 (六色血牙) / 符石状态 珠#20｜无损图池：`ICON1504, ICON1505, ICON1506, ICON1507, ICON1508, ICON1509, ICON1510`
- **易混避坑**：此前六色血牙 ICON1505~1510 曾错混入 #67 累积符石盾！现已全量归位本项（删误写白牙 ICON985）。
- **权威规则说明**：【珠#20 刺血符石先兆】（暗黑圆洞上下张开猩红尖牙，无损 7 色全族 ICON1504 通用 + ICON1505~1510 水火木光暗心）：每消除 1 粒刺血符石即扣除召唤师指定百分比生命力（常见 10% / 100%，且常规减伤与意志技能通常无效！）；可勾选属性色，底层对齐 ICON_WEATHERED_BOMB_HINT。
- **版面实貌**：实拍血红尖刺围绕的刺血符石实貌。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=每消除 1 粒刺血符石扣除召唤师指定 % 生命力（常见 10%/100%，常规减伤意志通常无效），须严格避消｜波次=全回合严避消除｜解层=无多层解层
- **解算与 App 入口**：分类=`刺血符石避消 (BloodThorn)`｜入口=盘面自动检出 + 盘面编辑器「刺血」画笔｜覆盖=✅ 自动识别+自动挂盾（C++20 对消除刺血符石施加高额扣分自动严避。）
- **标定台规范**：属性多选(`elem`)
- **141项审查勘误**：左图升级全 7 色无损 ICON1504~1510 (珠#20)；开启 elem=True；剔除 ICON985 误写。

### 2.6 非转珠敌技(负样本)（`NON_BOARD` · 共 26 项）

| # | `ui_id` / 百科号 | 敌技名称 | 无损图标族 / SKI | 底层 V4 类 & C++20 求解器符号 | App 解盾芯片 / 画笔 | 覆盖状态 |
|---:|---|---|---|---|---|---|
| 103 | `ENC_020_PCT_DEFENSE` `#20` | **% 防御盾(蓝盾·非转珠)** | `ICON143` | `HARD_NEG_MONSTER_PART` → — | — | 非转珠负样本 |
| 104 | `ENC_075_IMMUNE` `#75` | **无法控制(免疫·非转珠)** | `ICON031` | `HARD_NEG_MONSTER_PART` → — | — | 非转珠负样本 |
| 105 | `ENC_002_PRE_ATTACK` `#02` | **攻前盾(铜盾·非转珠)** | `ICON028` | `HARD_NEG_MONSTER_PART` → — | — | 非转珠负样本 |
| 106 | `ENC_045_DMG_REDUCE` `#45` | **减伤状态(绿箭盾·非转珠)** | `ICON003` | `HARD_NEG_MONSTER_PART` → — | — | 非转珠负样本 |
| 107 | `ENC_022_RESIST_GAUGE` `#22` | **指定减伤抗性(50%盾)** | `ICON536, ICON966, ICON916, ICON959` | `HARD_NEG_MONSTER_PART` → — | — | 非转珠负样本 |
| 108 | `ENC_037_HIT_SHIELD` `#37` | **连击护盾(HIT!·非转珠)** | `ICON1349, ICON1475, ICON1476, ICON1477, ICON1478...` | `HARD_NEG_MONSTER_PART` → — | — | 非转珠负样本 |
| 109 | `ENC_034_COUNTER` `#34` | **敌人反击伤害(反伤盾)** | `ICON023` | `HARD_NEG_MONSTER_PART` → — | — | 非转珠负样本 |
| 110 | `ENC_047_RECOIL` `#47` | **反馈伤害(非转珠)** | `ICON101` | `HARD_NEG_MONSTER_PART` → — | — | 非转珠负样本 |
| 111 | `ENC_033_POISON` `#33` | **中毒(绿毒泡·非转珠)** | `ICON005, ICON156, ICON006, ICON672, ICON673...` | `HARD_NEG_MONSTER_PART` → — | — | 非转珠负样本 |
| 112 | `ENC_056_STEALTH` `#56` | **隐身(绿草丛·非转珠)** | `ICON377` | `HARD_NEG_MONSTER_PART` → — | — | 非转珠负样本 |
| 113 | `ENC_063_COUNTDOWN` `#63` | **终结倒数(骷髅·非转珠)** | `ICON015, ICON813, ICON1198` | `HARD_NEG_MONSTER_PART` → — | — | 非转珠负样本 |
| 114 | `ENC_085_IMMORTAL` `#85` | **即效永生(金十字·非转珠)** | `ICON082` | `HARD_NEG_MONSTER_PART` → — | — | 非转珠负样本 |
| 115 | `ENC_095_DISPEL` `#95` | **附加消除/重置状态** | `ICON186` | `HARD_NEG_MONSTER_PART` → — | — | 非转珠负样本 |
| 116 | `ENC_017_KILL_ORDER` `#17` | **首杀盾(红盾1·非转珠)** | `ICON1161, ICON1162, ICON1163` | `HARD_NEG_MONSTER_PART` → — | — | 非转珠负样本 |
| 117 | `ENC_051_SKILL_RESET` `#51/#76/#77` | **技能重置/加CD/扣EP** | `ICON029, ICON1355, ICON030, ICON097` | `HARD_NEG_MONSTER_PART` → — | — | 非转珠负样本 |
| 118 | `ENC_074_EP_COST` `#74` | **EP 代价(×2 EP·非转珠)** | `ICON1435, ICON1436, ICON1437, ICON1438, ICON1434` | `HARD_NEG_MONSTER_PART` → — | — | 非转珠负样本 |
| 119 | `ENC_024_HP_COST` `#24/#50/#94` | **开技扣血/能力代价** | `ICON808, ICON806, ICON807, ICON809, ICON018...` | `HARD_NEG_MONSTER_PART` → — | — | 非转珠负样本 |
| 120 | `ENC_039_CHAOS_GAUGE` `#39/#40/#70` | **混沌/崩坏/锈化值** | `ICON834, ICON1131, ICON1274` | `HARD_NEG_MONSTER_PART` → — | — | 非转珠负样本 |
| 121 | `ENC_043_CORRUPTION` `#43` | **腐化外框(紫烟修饰·非转珠)** | `ICON670` | `HARD_NEG_MONSTER_PART` → — | — | 非转珠负样本 |
| 122 | `ENC_055_DEATH_BLAST` `#55` | **亡命爆击(炸药桶)** | `ICON095, ICON160` | `HARD_NEG_MONSTER_PART` → — | — | 非转珠负样本 |
| 123 | `ENC_065_HP_CAP` `#65` | **囚锢生命上限(红心框)** | `ICON912, ICON907, ICON903, ICON904, ICON905...` | `HARD_NEG_MONSTER_PART` → — | — | 非转珠负样本 |
| 124 | `ENC_071_STONE_JAIL` `#71` | **石牢(封角色珠)** | `ICON1544` | `HARD_NEG_MONSTER_PART` → — | — | 非转珠负样本 |
| 125 | `ENC_082_SPIRIT_SHIELD` `#82` | **灵罩(发光方框盾·非转珠)** | `ICON1514, ICON1515, ICON1516, ICON1517, ICON1518...` | `HARD_NEG_MONSTER_PART` → — | — | 非转珠负样本 |
| 126 | `ENC_086_BLESSING_LAW` `#86` | **佑律(三垂珠·非转珠)** | `ICON1600, ICON1601, ICON1602, ICON1603, ICON1604...` | `HARD_NEG_MONSTER_PART` → — | — | 非转珠负样本 |
| 127 | `ENC_083_PULSE_FLOW` `#83` | **脉流(彩虹频谱·非转珠)** | `ICON1598, ICON1557, ICON1558, ICON1559, ICON1560...` | `HARD_NEG_MONSTER_PART` → — | — | 非转珠负样本 |
| 128 | `ENC_084_STS_WEAK` `#84` | **状态弱攻(金盾STS·非转珠)** | `ICON1625` | `HARD_NEG_MONSTER_PART` → — | — | 非转珠负样本 |

#### `103` % 防御盾(蓝盾·非转珠) (`ENC_020_PCT_DEFENSE`)
- **图标与编号**：SKI143 / ENC#20｜无损图池：`ICON143`
- **易混避坑**：高危易混！深蓝光滑竖脊盾 (ICON143) 为单回合扣血上限 % 防御盾，绝非浅青白发光十字加护盾 (ICON721)！
- **权威规则说明**：【#20 百分比防禦盾（單回合扣血上限 · 深藍豎脊盾 · 非轉珠）】（深蓝光滑竖脊盾，无损 ICON143）：每回合最多只能对敌人造成其最大生命值指定 % 的攻击伤害（单回合扣血上限，类似根性，并非 #45 常规减伤！）。醒目避坑：深蓝竖脊盾(143) 为非转珠负样本，浅青白发光十字盾(721) 才是珠#06符石加护！
- **版面实貌**：无版面符石/地形视觉变化（非转珠敌技）。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=每回合最多只能对敌人造成其最大生命值指定 % 的伤害（类似根性），不改变当回合手转消珠路径｜波次=全回合累计(含天降)｜解层=无多层解层
- **解算与 App 入口**：分类=`非转珠负样本 (HARD_NEG)`｜入口=不挂转珠盾（进入 #3 视觉模型官方 26 项硬负样本池）｜覆盖=⛔ 非转珠敌技(负样本)（非转珠机制，防模型误报为符石加护。）
- **标定台规范**：非转珠负样本
- **141项审查勘误**：左图纯无损 ICON143 (+#20)；重大文案勘误（单回合扣血上限而非减伤）；抢救迁出 6 个误标的 ICON721 加护已审框。

#### `104` 无法控制(免疫·非转珠) (`ENC_075_IMMUNE`)
- **图标与编号**：SKI031 / SI124 / ENC#75｜无损图池：`ICON031`
- **易混避坑**：× STAT 免疫控场，注意与 ↻ STAT 附加消除 (ICON186) 和 × ACT 封主动技 (ICON030) 区分。
- **权威规则说明**：【#75 無法控制（× STAT · 非轉珠）】（红叉叠加橙红字「STAT」，无损 ICON031 / SKI031 / SI124）：敌人不会被附上任何控制状态（免疫冰冻/石化/延迟/电击/魅惑等），不影响转珠规则；区分 ICON186(↻STAT 附加消除) 与 ICON030(×ACT 封主动技)。
- **版面实貌**：无版面符石/地形视觉变化（非转珠敌技）。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=敌人不会被附上任何控制/异常状态，不影响当回合转珠解盾｜波次=全回合累计(含天降)｜解层=无多层解层
- **解算与 App 入口**：分类=`非转珠负样本 (HARD_NEG)`｜入口=不挂转珠盾（官方硬负样本）｜覆盖=⛔ 非转珠敌技(负样本)（纯控场免疫提示，不影响转珠路径。）
- **标定台规范**：非转珠负样本
- **141项审查勘误**：左图纯无损 ICON031 (+#75)；精修官方规则与三图区分。

#### `105` 攻前盾(铜盾·非转珠) (`ENC_002_PRE_ATTACK`)
- **图标与编号**：SKI028 / SKI1139 / ENC#02｜无损图池：`ICON028`
- **易混避坑**：青铜空盾为攻前盾（敌人发动首次攻击前伤害减至 1），勿与绿色双上箭减伤 ICON003 混标。
- **权威规则说明**：【#02 攻前盾（古銅盾 · 非轉珠）】（古铜色金属盾牌，无损 ICON028 / 副本 ICON1139）：敌人无视任何攻击伤害（伤害减至 1），直至敌人发动首次（或指定回合数）攻击为止；不影响转珠规划（区分带绿双上箭头的 #45 ICON003）。
- **版面实貌**：无版面符石/地形视觉变化（非转珠敌技）。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=敌人无视攻击伤害（伤变 1）直至发动首次/指定回合攻击，不影响常规消珠物理｜波次=全回合累计(含天降)｜解层=无多层解层
- **解算与 App 入口**：分类=`非转珠负样本 (HARD_NEG)`｜入口=不挂转珠盾（官方硬负样本）｜覆盖=⛔ 非转珠敌技(负样本)（仅提示本回合需挨打后破盾，不改消珠约束。）
- **标定台规范**：非转珠负样本
- **141项审查勘误**：左图纯无损 ICON028 (+#02)；精修攻前盾规则与区分说明。

#### `106` 减伤状态(绿箭盾·非转珠) (`ENC_045_DMG_REDUCE`)
- **图标与编号**：SKI003 / ENC#45｜无损图池：`ICON003`
- **易混避坑**：绿色双上箭头（非下箭头！）表示敌方防御/减伤状态，注意与破防 ICON004 区分。
- **权威规则说明**：【#45 減傷狀態（銀盾綠雙上箭頭 · 非轉珠）】（银铜盾右下带绿色双上箭头，无损 ICON003）：敌人处于减伤状态减少所受伤害，不改变盘面转珠规则（注意区分无箭头的 #02 攻前盾 ICON028 与下箭头破防 ICON004）。
- **版面实貌**：无版面符石/地形视觉变化（非转珠敌技）。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=敌人所受伤害按比例减少，不改变转珠物理或消珠规则｜波次=全回合累计(含天降)｜解层=无多层解层
- **解算与 App 入口**：分类=`非转珠负样本 (HARD_NEG)`｜入口=不挂转珠盾（官方硬负样本）｜覆盖=⛔ 非转珠敌技(负样本)（数值减伤状态，非转珠规则。）
- **标定台规范**：非转珠负样本
- **141项审查勘误**：左图纯无损 ICON003 (+#45)；修正原「下箭头」笔误为「绿色双上箭头」。

#### `107` 指定减伤抗性(50%盾) (`ENC_022_RESIST_GAUGE`)
- **图标与编号**：SKI534~536 / 913~970 (含全色晶盾、单色晶盾与 COM%) / ENC#22｜无损图池：`ICON536, ICON966, ICON916, ICON959`
- **易混避坑**：动态抗性条（上限 100%），抗性愈高所受伤害愈低，属非转珠机制。
- **权威规则说明**：【#22 指定減傷抗性（動態抗性條 · 非轉珠）】（彩晶盾 50%，无损主图 ICON536，涵盖全色晶盾 534~536/964~970、单色晶盾 913~955、COM% 956~963）：敌人拥有动态抗性条（上限 100%，抗性愈高所受伤害愈低），不改变单回合盘面转珠规则，自动标为非转珠负样本。
- **版面实貌**：无版面符石/地形视觉变化（非转珠敌技）。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=按属性/条件动态累积抗性条降伤，不直接强制单一手转路径｜波次=全回合累计(含天降)｜解层=无多层解层
- **解算与 App 入口**：分类=`非转珠负样本 (HARD_NEG)`｜入口=不挂转珠盾（官方硬负样本）｜覆盖=⛔ 非转珠敌技(负样本)（全族纳入硬负池防误报为多属盾。）
- **标定台规范**：非转珠负样本
- **141项审查勘误**：左图纯无损 ICON536/966/916/959 (+#22)；补全动态抗性条与全族图号说明。

#### `108` 连击护盾(HIT!·非转珠) (`ENC_037_HIT_SHIELD`)
- **图标与编号**：SKI1349 (通用) / SKI1475~1479 (五属 HIT!) / ENC#37｜无损图池：`ICON1349, ICON1475, ICON1476, ICON1477, ICON1478, ICON1479`
- **易混避坑**：计算我方队伍攻击/追打段数而非盘面 Combo，勿误标为最低连击盾。
- **权威规则说明**：【#37 連擊護盾（HIT! 盾 · 非轉珠）】（银铜盾金字 HIT!，无损主图 ICON1349 + 五属限定 ICON1475~1479）：须承受 N 次伤害段数（看队伍追打/直伤攻击次数，非盘面 Combo 数！），自动标为非转珠负样本防误报。
- **版面实貌**：无版面符石/地形视觉变化（非转珠敌技）。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=须累计达到指定攻击/追打次数（HIT 数）破盾，不要求盘面特定 Combo 数｜波次=全回合累计(含天降)｜解层=无多层解层
- **解算与 App 入口**：分类=`非转珠负样本 (HARD_NEG)`｜入口=不挂转珠盾（官方硬负样本）｜覆盖=⛔ 非转珠敌技(负样本)（防止模型把 HIT! 盾误识为 COM 连击盾。）
- **标定台规范**：非转珠负样本
- **141项审查勘误**：左图无损 ICON1349 + 补齐五属 ICON1475~1479 (+#37)。

#### `109` 敌人反击伤害(反伤盾) (`ENC_034_COUNTER`)
- **图标与编号**：SKI023 / ENC#34｜无损图池：`ICON023`
- **易混避坑**：纯双箭反伤盾无属性珠；若带水火木光暗心珠+反弹箭头则属 #10反 反首消反击盾！
- **权威规则说明**：【#34 敵人反擊傷害（白箭反傷盾 · 非轉珠）】（裂盾 + 白色折线反弹箭头、无属性珠，无损 ICON023）：敌人受到攻击时根据自身攻击力发动反击，无特定禁消属性；注意区别于带属性珠的 #10反 反首消反击盾(ICON418~423) 与 #47 反馈伤害(ICON101)。
- **版面实貌**：无版面符石/地形视觉变化（非转珠敌技）。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=受到攻击时依敌人自身攻击力反击，不限制特定属性消珠｜波次=全回合累计(含天降)｜解层=无多层解层
- **解算与 App 入口**：分类=`非转珠负样本 (HARD_NEG)`｜入口=不挂转珠盾（官方硬负样本）｜覆盖=⛔ 非转珠敌技(负样本)（防止与带属性珠的 #10反 反首消反击盾混淆。）
- **标定台规范**：非转珠负样本
- **141项审查勘误**：左图纯无损 ICON023 (+#34)；保留 1 个已审实拍真框。

#### `110` 反馈伤害(非转珠) (`ENC_047_RECOIL`)
- **图标与编号**：SKI101 / ENC#47｜无损图池：`ICON101`
- **易混避坑**：对每个发动攻击并击中敌人的成员造成反馈伤害，与 #34 反击盾类似但按击中成员数计。
- **权威规则说明**：【#47 反饋傷害（橙焰心 · 非轉珠）】（火焰爆裂爱心，无损 ICON101）：对每个发动攻击及击中敌人的成员造成反馈伤害（区别于按敌攻反击的 #34 ICON023），不影响转珠条件，自动标为非转珠负样本。
- **版面实貌**：无版面符石/地形视觉变化（非转珠敌技）。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=每名攻击击中敌人的成员触发反馈伤害，不改变转珠物理｜波次=全回合累计(含天降)｜解层=无多层解层
- **解算与 App 入口**：分类=`非转珠负样本 (HARD_NEG)`｜入口=不挂转珠盾（官方硬负样本）｜覆盖=⛔ 非转珠敌技(负样本)（纯数值反馈状态。）
- **标定台规范**：非转珠负样本
- **141项审查勘误**：左图纯无损 ICON101 (+#47)；精修官方规则。

#### `111` 中毒(绿毒泡·非转珠) (`ENC_033_POISON`)
- **图标与编号**：SKI005 (裸绿毒泡) / SKI156 (斜杠) / SKI006 (红泡寄生) / SKI672~675 (30/50/70/90% 毒泡) / ENC#33｜无损图池：`ICON005, ICON156, ICON006, ICON672, ICON673, ICON674, ICON675`
- **易混避坑**：回合末中毒扣血状态，与盘面 #27 瘴气地形（需避碰）不同；已依确认纳入百分比毒泡变体 ICON672~675。
- **权威规则说明**：【#33 中毒（綠毒泡 · 非轉珠）】（实机裸绿毒泡 ICON005，完整涵盖斜杠版 ICON156、寄生红泡 ICON006 与 30/50/70/90% 实机毒泡 ICON672~675）：我方每回合持续扣除一定比例生命力，不影响盘面转珠规则；自动标为非转珠负样本防误判成禁消木盾！
- **版面实貌**：无版面符石/地形视觉变化（非转珠敌技）。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=每回合结束扣除固定或指定 % 生命力（含寄生红泡），不改变盘面转珠物理｜波次=全回合累计(含天降)｜解层=无多层解层
- **解算与 App 入口**：分类=`非转珠负样本 (HARD_NEG)`｜入口=不挂转珠盾（官方硬负样本）｜覆盖=⛔ 非转珠敌技(负样本)（完整收录 7 张毒泡图入硬负池，防止与瘴气或数字盾混淆。）
- **标定台规范**：非转珠负样本
- **141项审查勘误**：更名中毒(绿毒泡·非转珠)；左图无损 ICON005/156/006 + 依决议纳入百分比变体 ICON672~675。

#### `112` 隐身(绿草丛·非转珠) (`ENC_056_STEALTH`)
- **图标与编号**：SKI377 (绿草丛+十字闪光) / ENC#56｜无损图池：`ICON377`
- **易混避坑**：外观实为绿草丛+闪光；常规转珠无法造成伤害，须靠直伤/消耗/破隐技破除。
- **权威规则说明**：【#56 隱身（綠草叢 · 非轉珠）】（绿草丛 + 十字闪光，无损 ICON377；旧关常配 ICON028+敌身半透明）：敌人处于隐身无法被常规攻击选中状态，需挨打或靠直伤/血量消耗技能破隐；不影响转珠规则，自动标为非转珠负样本。
- **版面实貌**：无版面符石/地形视觉变化（非转珠敌技）。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=敌人隐身免疫常规转珠攻击（直伤/消耗技可破隐），不改变盘面消珠规则｜波次=全回合累计(含天降)｜解层=无多层解层
- **解算与 App 入口**：分类=`非转珠负样本 (HARD_NEG)`｜入口=不挂转珠盾（官方硬负样本）｜覆盖=⛔ 非转珠敌技(负样本)（非转珠隐身状态。）
- **标定台规范**：非转珠负样本
- **141项审查勘误**：左图纯无损 ICON377 (+#56)；纠正绿草丛外观与直伤破隐规则。

#### `113` 终结倒数(骷髅·非转珠) (`ENC_063_COUNTDOWN`)
- **图标与编号**：SKI015 (红眼骷髅) / SKI813 (死神100%) / SKI1198 / ENC#63｜无损图池：`ICON015, ICON813, ICON1198`
- **易混避坑**：切勿与 #24 开技扣血死神 (ICON806~809) 混标；倒数归 0 触发必杀，不影响当回合消珠规则。
- **权威规则说明**：【#63 終結倒數（紅眼骷髏 · 非轉珠）】（红眼骷髅头 ICON015，涵盖死神 100% ICON813 与缩边骷髅 ICON1198）：倒数归零发动即死重击（注意区分 #24 开技扣血死神 ICON806~809），不施加额外盘面解盾限制，自动标为非转珠负样本。
- **版面实貌**：无版面符石/地形视觉变化（非转珠敌技）。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=回合倒数归 0 发动即死攻击，不改变盘面消珠规则｜波次=全回合累计(含天降)｜解层=无多层解层
- **解算与 App 入口**：分类=`非转珠负样本 (HARD_NEG)`｜入口=不挂转珠盾（官方硬负样本）｜覆盖=⛔ 非转珠敌技(负样本)（全族入硬负池，防止误识为三属盾或数字盾。）
- **标定台规范**：非转珠负样本
- **141项审查勘误**：左图无损 ICON015/813/1198 (+#63)；接收 #026 迁入的 1 个红眼骷髅待审框。

#### `114` 即效永生(金十字·非转珠) (`ENC_085_IMMORTAL`)
- **图标与编号**：SKI082 / ENC#85｜无损图池：`ICON082`
- **易混避坑**：重大区分：金光十字 ICON082 为「即效永生」（每回合起结及开技/龙刻回满血），绝非 #14 十字限盾！
- **权威规则说明**：【#85 即效永生（金十字 · 非轉珠）】（黑底金圈金色十字架，无损 ICON082，不混入 ICON117）：每回合开始/结束及每次发动主动技或龙刻时，敌人完全回复生命力！注意区分 #14 十字限盾，本项自动标为非转珠负样本。
- **版面实貌**：无版面符石/地形视觉变化（非转珠敌技）。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=敌人于回合起结及每次发动主动技/龙刻时完全回复血量，不改变盘面转珠规则｜波次=全回合累计(含天降)｜解层=无多层解层
- **解算与 App 入口**：分类=`非转珠负样本 (HARD_NEG)`｜入口=不挂转珠盾（官方硬负样本）｜覆盖=⛔ 非转珠敌技(负样本)（关键硬负样本：专门防止与 #14 十字限盾混淆。）
- **标定台规范**：非转珠负样本
- **141项审查勘误**：更名即效永生(金十字·非转珠)；左图纯无损 ICON082 (+#85)；彻底纠正原错误规则文案。

#### `115` 附加消除/重置状态 (`ENC_095_DISPEL`)
- **图标与编号**：SKI186 (↻ STAT) / ENC#95｜无损图池：`ICON186`
- **易混避坑**：附加效果消除与重置，区分 × STAT 免疫 (ICON031) 与 ↻ ACT 技能重置 (ICON029)。
- **权威规则说明**：【#95 附加消除 / 重置狀態（↻ STAT · 非轉珠）】（旋转箭头叠加 STAT，无损 ICON186 / SKI186）：进场或每回合消除我方所有附加效果并重置技能状态（区分 #75 ×STAT ICON031 与 #51 ↻ACT ICON029），自动标为非转珠负样本。
- **版面实貌**：无版面符石/地形视觉变化（非转珠敌技）。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=消除我方全部附加状态并重置技能，不影响转珠物理｜波次=全回合累计(含天降)｜解层=无多层解层
- **解算与 App 入口**：分类=`非转珠负样本 (HARD_NEG)`｜入口=不挂转珠盾（官方硬负样本）｜覆盖=⛔ 非转珠敌技(负样本)（淘汰合成图，真原图入硬负池。）
- **标定台规范**：非转珠负样本
- **141项审查勘误**：淘汰 SYNTH_DISPEL，升级纯无损 ICON186 (+#95)。

#### `116` 首杀盾(红盾1·非转珠) (`ENC_017_KILL_ORDER`)
- **图标与编号**：SKI1161(1) / SKI1162(2) / SKI1163(3) / ENC#17｜无损图池：`ICON1161, ICON1162, ICON1163`
- **易混避坑**：红盾数字 1/2/3 表示须依序击杀敌人，绝非 1C/2C/3C 最低连击盾！
- **权威规则说明**：【#17 首殺盾（紅盾 1/2/3 · 非轉珠）】（暗红盾牌白字 1/2/3，无损全族 ICON1161 / 1162 / 1163）：须按指定先后顺序击杀场内敌人，不改变单回合盘面转珠规则，自动标为非转珠负样本。
- **版面实貌**：无版面符石/地形视觉变化（非转珠敌技）。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=仅要求击杀多敌先后顺序，不限制盘面 Combo 或消除形状｜波次=全回合累计(含天降)｜解层=无多层解层
- **解算与 App 入口**：分类=`非转珠负样本 (HARD_NEG)`｜入口=不挂转珠盾（官方硬负样本）｜覆盖=⛔ 非转珠敌技(负样本)（高危红盾数字硬负：专门防止误判为最低连击盾！）
- **标定台规范**：非转珠负样本
- **141项审查勘误**：左图全族无损 ICON1161~1163 (+#17)；保留 2/2 真实已审红盾 1 框。

#### `117` 技能重置/加CD/扣EP (`ENC_051_SKILL_RESET`)
- **图标与编号**：SKI029 (↻ACT) / SKI1355 (↻EP #77) / SKI030 (×ACT) / SKI097 / ENC#51/#76/#77｜无损图池：`ICON029, ICON1355, ICON030, ICON097`
- **易混避坑**：涵盖技能重置、加 CD、扣 EP 与封主动技四类非转珠主动技干扰图标。
- **权威规则说明**：【#51 / #76 / #77 技能重置 / 封主動 / 扣 EP（非轉珠）】（主图 ICON029 ↻ACT，涵盖 #77 ICON1355 ↻EP、封主动技 ICON030 ×ACT 与白箭 ICON097）：重置/延长成员技能 CD、封锁主动技或扣除 EP，不改变盘面转珠规则，自动标为非转珠负样本。
- **版面实貌**：无版面符石/地形视觉变化（非转珠敌技）。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=重置/封锁主动技或增 CD/扣 EP，不影响转珠消珠规则｜波次=全回合累计(含天降)｜解层=无多层解层
- **解算与 App 入口**：分类=`非转珠负样本 (HARD_NEG)`｜入口=不挂转珠盾（官方硬负样本）｜覆盖=⛔ 非转珠敌技(负样本)（四张原图入硬负池。）
- **标定台规范**：非转珠负样本
- **141项审查勘误**：左图无损 ICON029/1355/030/097；角标升级为 #51/#76/#77。

#### `118` EP 代价(×2 EP·非转珠) (`ENC_074_EP_COST`)
- **图标与编号**：SKI1435(×2) / SKI1436(×3) / SKI1437(×4) / SKI1438(×5) / SKI1434(/2) / ENC#74｜无损图池：`ICON1435, ICON1436, ICON1437, ICON1438, ICON1434`
- **易混避坑**：倍增或减半主动技 EP 消耗，非转珠规则。
- **权威规则说明**：【#74 EP 代價（×N EP · 非轉珠）】（棕框倍率 + EP，无损主图 ICON1435 ×2 EP，涵盖 ×3/×4/×5 及 /2 EP 全族 ICON1434~1438）：发动技能消耗额外 EP 倍率，不影响盘面转珠规则，自动标为非转珠负样本。
- **版面实貌**：无版面符石/地形视觉变化（非转珠敌技）。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=改变成员发动主动技所需 EP 消耗倍率，不改变转珠物理｜波次=全回合累计(含天降)｜解层=无多层解层
- **解算与 App 入口**：分类=`非转珠负样本 (HARD_NEG)`｜入口=不挂转珠盾（官方硬负样本）｜覆盖=⛔ 非转珠敌技(负样本)（全 5 张 EP 倍率图标入硬负池防误识数字。）
- **标定台规范**：非转珠负样本
- **141项审查勘误**：左图纯无损全族 ICON1435~1438 + 1434 (+#74)。

#### `119` 开技扣血/能力代价 (`ENC_024_HP_COST`)
- **图标与编号**：SKI806~809 (20/25/50/99%死神) / SKI018 (#50能力点) / SKI1645~1646 (#94两相消耗)｜无损图池：`ICON808, ICON806, ICON807, ICON809, ICON018, ICON1645, ICON1646`
- **易混避坑**：开技扣血代价（与 #63 终结倒数骷髅区分），涵盖 #24/#50/#94。
- **权威规则说明**：【#24 / #50 / #94 開技扣血 / 能力代價 / 兩相消耗（非轉珠）】（主图 ICON808 50%死神，完整涵盖 #24 20/25/50/99%死神 ICON806~809、#50 能力点 ICON018 与 #94 两相消耗 ICON1645~1646）：发动主动技能时扣除生命值或消耗能力点，不影响盘面转珠规则，自动标为非转珠负样本。
- **版面实貌**：无版面符石/地形视觉变化（非转珠敌技）。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=发动主动技能时扣除指定 % 血量或能力点，不影响转珠路径｜波次=全回合累计(含天降)｜解层=无多层解层
- **解算与 App 入口**：分类=`非转珠负样本 (HARD_NEG)`｜入口=不挂转珠盾（官方硬负样本）｜覆盖=⛔ 非转珠敌技(负样本)（7 张原图全族入硬负池。）
- **标定台规范**：非转珠负样本
- **141项审查勘误**：左图无损 ICON808/806/807/809/018/1645/1646；角标升级为 #24/#50/#94。

#### `120` 混沌/崩坏/锈化值 (`ENC_039_CHAOS_GAUGE`)
- **图标与编号**：SKI834 (#39 混沌值) / SKI1131 (#40 崩坏值) / SKI1274 (#70 锈化值)｜无损图池：`ICON834, ICON1131, ICON1274`
- **易混避坑**：关卡场景进度值图标，统一涵盖 #39/#40/#70。
- **权威规则说明**：【#39 / #40 / #70 混沌 / 崩壞 / 鏽化值（非轉珠）】（主图 #39 混沌值 ICON834，涵盖 #40 崩坏值 ICON1131 与 #70 锈化值 ICON1274）：敌人或场地累积混沌/崩坏/锈化槽数值机制，不直接改变单回合盘面解盾规则，自动标为非转珠负样本。
- **版面实貌**：无版面符石/地形视觉变化（非转珠敌技）。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=场景累积值达到阈值触发对应负面效果，不直接改变单回合消珠规则｜波次=全回合累计(含天降)｜解层=无多层解层
- **解算与 App 入口**：分类=`非转珠负样本 (HARD_NEG)`｜入口=不挂转珠盾（官方硬负样本）｜覆盖=⛔ 非转珠敌技(负样本)（3 张场景值原图入硬负池。）
- **标定台规范**：非转珠负样本
- **141项审查勘误**：左图纯无损 ICON834/1131/1274；角标升级为 #39/#40/#70。

#### `121` 腐化外框(紫烟修饰·非转珠) (`ENC_043_CORRUPTION`)
- **图标与编号**：SKI670 / ENC#43｜无损图池：`ICON670`
- **易混避坑**：元修饰外框！套在任意敌技外围的紫烟腐化框（可用腐化龙刻穿透）；实拍遇内层转珠盾时务必标内层盾！
- **权威规则说明**：【#43 腐化外框（紫煙修飾 · 非轉珠）】（紫黑烟雾修饰框，无损 ICON670）：套在任意敌技外围的紫烟元修饰框（可用腐化龙刻或无视腐化技能穿透）；若框内裹着转珠盾请标内层转珠盾，独立紫烟框标为非转珠负样本。
- **版面实貌**：无版面符石/地形视觉变化（敌技图标外围紫烟元修饰）。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=令内层敌技附加腐化抗性（可用无视腐化技能/腐化龙刻穿透），外框本身不决定消珠规则｜波次=全回合累计(含天降)｜解层=无多层解层
- **解算与 App 入口**：分类=`非转珠元修饰 (HARD_NEG)`｜入口=不挂转珠盾（依内层实际转珠盾挂盾）｜覆盖=⛔ 非转珠敌技(负样本)（纯外框参考项，明确提示标定员标注内层实质盾。）
- **标定台规范**：非转珠负样本
- **141项审查勘误**：更名腐化外框(紫烟修饰·非转珠)；左图纯无损 ICON670 (+#43)；彻底修正官方元修饰机制文案。

#### `122` 亡命爆击(炸药桶) (`ENC_055_DEATH_BLAST`)
- **图标与编号**：SKI095 (爆炸木桶) / SKI160 (斜杠木桶) / ENC#55｜无损图池：`ICON095, ICON160`
- **易混避坑**：敌人死亡后对召唤师造成指定伤害（亡命爆击），不影响盘面转珠规则。
- **权威规则说明**：【#55 亡命爆擊（炸藥木桶 · 非轉珠）】（爆炸炸药木桶 ICON095 + 斜杠变体 ICON160）：敌人死亡后会对召唤师造成指定伤害，不影响当回合盘面转珠规则，自动标为非转珠负样本。
- **版面实貌**：无版面符石/地形视觉变化（非转珠敌技）。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=敌死后触发固定/百分比爆炸伤害，与当回合消珠路径无关｜波次=全回合累计(含天降)｜解层=无多层解层
- **解算与 App 入口**：分类=`非转珠负样本 (HARD_NEG)`｜入口=不挂转珠盾（官方硬负样本）｜覆盖=⛔ 非转珠敌技(负样本)（双原图入硬负池。）
- **标定台规范**：非转珠负样本
- **141项审查勘误**：左图纯无损 ICON095/160 (+#55)；按官方实机原文精修。

#### `123` 囚锢生命上限(红心框) (`ENC_065_HP_CAP`)
- **图标与编号**：SKI912 (无字发光红心) / SKI903~911 (10%~90%) / ENC#65｜无损图池：`ICON912, ICON907, ICON903, ICON904, ICON905, ICON906, ICON908, ICON909, ICON910, ICON911`
- **易混避坑**：红心血量上限囚锢（不可回复被囚锢部分），绝非 #62 回复颠倒或心珠盾！
- **权威规则说明**：【#65 囚錮生命上限（發光紅心 · 非轉珠）】（无字发光红心 ICON912 + 实机 10%~90% 全族 ICON903~911）：囚锢召唤师指定 % 总生命力（最多囚锢至 1 点），回复生命力时无法回复被囚锢部分；不影响盘面转珠规则，自动标为非转珠负样本。
- **版面实貌**：无版面符石/地形视觉变化（非转珠敌技）。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=囚锢召唤师指定 % 总生命上限（最低至 1 点），不影响转珠消珠规则｜波次=全回合累计(含天降)｜解层=无多层解层
- **解算与 App 入口**：分类=`非转珠负样本 (HARD_NEG)`｜入口=不挂转珠盾（官方硬负样本）｜覆盖=⛔ 非转珠敌技(负样本)（10 张红心囚锢图标全族入硬负池，严防误报为心珠全消/消心反伤。）
- **标定台规范**：非转珠负样本
- **141项审查勘误**：左图升无损 ICON912 + 收全 10%~90% 全族 ICON903~911 (+#65)。

#### `124` 石牢(封角色珠) (`ENC_071_STONE_JAIL`)
- **图标与编号**：SKI1544 / ENC#71｜无损图池：`ICON1544`
- **易混避坑**：石框金边手指+白圈斜杠：角色头像下方升起石牢，禁止发动角色符石及将流光珠置入头像。
- **权威规则说明**：【#71 石牢（石框金指斜槓 · 非轉珠）】（石框金边手指 + 白圈斜杠，无损 ICON1544）：角色头像下方升起石牢阻挡，不能发动角色符石，且流光符石/符石不能置入角色头像；不影响盘面常规转珠解盾，自动标为非转珠负样本。
- **版面实貌**：无版面符石/地形视觉变化（头像栏下方升石牢，盘面常规转珠不变）。
- **转珠物理规则**：起手=禁止从被石牢封锁的角色头像下拉发动角色符石，亦不可将流光/符石置入头像｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=盘面常规转珠消珠规则不受影响｜波次=全回合累计(含天降)｜解层=无多层解层
- **解算与 App 入口**：分类=`非转珠头像封锁 (HARD_NEG)`｜入口=不挂转珠盾（官方硬负样本）｜覆盖=⛔ 非转珠敌技(负样本)（非盘面转珠盾，防与属性起手金手图标 ICON750~755 混淆。）
- **标定台规范**：非转珠负样本
- **141项审查勘误**：左图纯无损 ICON1544 (+#71)；纠正石框禁指外观描述并补全角色珠/流光珠禁置入规则。

#### `125` 灵罩(发光方框盾·非转珠) (`ENC_082_SPIRIT_SHIELD`)
- **图标与编号**：SKI1514~1519 / SKI1615 (白/水/火/木/光/暗/心 7色发光方框盾) / ENC#82｜无损图池：`ICON1514, ICON1515, ICON1516, ICON1517, ICON1518, ICON1519, ICON1615`
- **易混避坑**：独立机制「灵罩」：当灵罩数量归 0 时扣除召唤师 100% 血量；原混入的 #86 佑律已拆为独立项。
- **权威规则说明**：【#82 靈罩（發光方框盾 · 非轉珠）】（亮白及水火木光暗心 7 色发光方框盾，无损全族 ICON1514~1519, 1615）：当「灵罩」数量归 0 时 ⇒ 扣除召唤师 100% 生命力即死！独立状态图标不直接指定当回合转珠路径，自动标为非转珠负样本。
- **版面实貌**：无版面符石/地形视觉变化（非转珠敌技）。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=灵罩计数归 0 立即扣除召唤师 100% 生命力，独立状态栏计数不直接指定单回合转珠路径｜波次=全回合累计(含天降)｜解层=无多层解层
- **解算与 App 入口**：分类=`非转珠负样本 (HARD_NEG)`｜入口=不挂转珠盾（官方硬负样本）｜覆盖=⛔ 非转珠敌技(负样本)（7 色发光方框盾全入硬负池，严防误报为单色盾。）
- **标定台规范**：非转珠负样本
- **141项审查勘误**：拆出 #86 佑律；专注 #82 灵罩并升级全 7 色无损 ICON1514~1519/1615；纠正归 0 扣 100% 血规则。

#### `126` 佑律(三垂珠·非转珠) (`ENC_086_BLESSING_LAW`)
- **图标与编号**：SKI1600 (无色) / SKI1601~1606 (六色三垂珠) / ENC#86｜无损图池：`ICON1600, ICON1601, ICON1602, ICON1603, ICON1604, ICON1605, ICON1606`
- **易混避坑**：暗格内三颗错落垂落符石：被移除及引爆的符石以指定属符石代替，不改变手转消珠判定。
- **权威规则说明**：【#86 佑律（三垂珠 · 非轉珠）】（暗格内三颗错落垂落符石，无色 ICON1600 及水/火/木/光/暗/心六色 ICON1601~1606）：进场时、每回合结束时及每次发动主动技能 ⇒ 所有被移除及引爆的符石以指定属性符石代替；不改变当回合手转消珠判定，自动标为非转珠负样本。
- **版面实貌**：无版面符石/地形视觉变化（非转珠敌技）。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=进场、回合结束及开主动技时，所有被移除/引爆的符石以指定属性符石代替，不改变当回合手转消除物理｜波次=全回合累计(含天降)｜解层=无多层解层
- **解算与 App 入口**：分类=`非转珠负样本 (HARD_NEG)`｜入口=不挂转珠盾（官方硬负样本）｜覆盖=⛔ 非转珠敌技(负样本)（全 7 色三垂珠入硬负池，防误报为三属盾。）
- **标定台规范**：非转珠负样本
- **141项审查勘误**：141项审查新增项 #7：自原 #139 拆出真实官方 #86 佑律，收录无损 ICON1600~1606。

#### `127` 脉流(彩虹频谱·非转珠) (`ENC_083_PULSE_FLOW`)
- **图标与编号**：SKI1598 (彩虹频谱) / SKI1557~1562 (白芒/水/火/木/光/暗 6色频谱) / ENC#83｜无损图池：`ICON1598, ICON1557, ICON1558, ICON1559, ICON1560, ICON1561, ICON1562`
- **易混避坑**：与当前脉流不同属性的成员（不含白芒）不能发动主动技能，死亡重置为白芒脉流。
- **权威规则说明**：【#83 脈流（彩虹頻譜 · 非轉珠）】（彩虹通用 ICON1598 + 白芒/水/火/木/光/暗 6 色频谱 ICON1557~1562）：与当前脉流不同属性的成员（白芒脉流除外）不能发动主动技能（召唤师死亡重置白芒脉流），部分关卡附带非对应脉流弱攻；不影响盘面转珠规则，自动标为非转珠负样本。
- **版面实貌**：无版面符石/地形视觉变化（非转珠敌技）。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=限制与当前脉流不同属成员发动主动技能（部分关卡配非对应脉流弱攻），不改盘面转珠规则｜波次=全回合累计(含天降)｜解层=无多层解层
- **解算与 App 入口**：分类=`非转珠负样本 (HARD_NEG)`｜入口=不挂转珠盾（官方硬负样本）｜覆盖=⛔ 非转珠敌技(负样本)（7 张频谱图入硬负池。）
- **标定台规范**：非转珠负样本
- **141项审查勘误**：左图全 7 色无损 ICON1598 + 1557~1562 (+#83)；纠正官方主动技限制与白芒重置规则。

#### `128` 状态弱攻(金盾STS·非转珠) (`ENC_084_STS_WEAK`)
- **图标与编号**：SKI1625 (金色金属盾+STS) / ENC#84｜无损图池：`ICON1625`
- **易混避坑**：极高频出现！盾旁常带动态减伤 %（如 STS 20%），严防模型将其误识为数字盾或属性盾！
- **权威规则说明**：【#84 狀態弱攻（金盾 STS · 非轉珠）】（金色金属盾 + 白金红边 STS，无损 ICON1625）：根据我方效果栏状态数量，敌人减少所受伤害（实机盾旁常跟动态减伤 %，如 STS 20%）；高频出现但不影响转珠规则，自动标为非转珠负样本防误判成数字/属性盾！
- **版面实貌**：无版面符石/地形视觉变化（非转珠敌技）。
- **转珠物理规则**：起手=无限制｜穿越/触碰=无特殊惩罚｜停手=无限制｜消除/解除=根据我方效果栏状态数量动态减少敌人所受伤害，不影响盘面转珠物理｜波次=全回合累计(含天降)｜解层=无多层解层
- **解算与 App 入口**：分类=`非转珠负样本 (HARD_NEG)`｜入口=不挂转珠盾（官方高频硬负样本）｜覆盖=⛔ 非转珠敌技(负样本)（高频热标硬负样本，重点防止误触发数字/百分比读数盾。）
- **标定台规范**：非转珠负样本
- **141项审查勘误**：左图纯无损 ICON1625 (+#84, hot=True)；对齐官方按我方状态数减伤原文。

---

## 3. Phase 2 解算器物理勘误与新约束闭环清单

| # | `ui_id` | 敌技名称 | 核心升级与修复说明 |
|---:|---|---|---|
| 001 | `ICON_PUZZLE` | **指定形状拼图盾** | Phase 2 补齐 PuzzleShieldRule 7 族种族限制 (requiredRaceTypesMask) 与拼图种族行 UI。 |
| 003 | `ICON_T_SHAPE` | **T字限盾(限5珠)** | Phase 2 修复多色 T 盾从 OR 改为 AND 严格逐色校验并支持异色约束。 |
| 004 | `ICON_L_SHAPE` | **L字限盾(限5珠)** | Phase 2 修复多色 L 盾从 OR 改为 AND 严格逐色校验并支持异色约束。 |
| 006 | `UI_MIN_FIRST_COMBO` | **首消最低连击盾(银环五芒星 ≥N)** | Phase 2 修复 EnemyIconOnnxClassifier 在 isStrict 时发射 min_first_combo。 |
| 014 | `UI_WAVE1_SAME_DOUBLE_Q` | **首消指定符石盾(2种各N粒·双?)** | Phase 2 新增 exact_elem_orbs_shield 快捷芯片并在 evaluator.cpp 补齐 unmetFocusShield 引导。 |
| 015 | `UI_WAVE1_THREE_Q_ORBS` | **首消指定符石盾(3种各N粒·三?)** | Phase 2 新增 exact_elem_orbs_shield 快捷芯片并在 evaluator.cpp 补齐 unmetFocusShield 引导。 |
| 016 | `ENC_088_WAVE2_COMBO` | **次批消除盾(第2批=N/≥N)** | Phase 2 新增 exactSecondWaveCombo (=N) 并在悬浮窗 Drawer ① 补齐漏接的次批控制区。 |
| 019 | `ENC_004_TWO_ELEM` | **二属同消盾** | Phase 2 修复 EnemyIconOnnxClassifier 保留 ICON_THREE_ELEMENTS 神经网络 elemMask 与强化标志。 |
| 020 | `ICON_THREE_ELEMENTS` | **三属同消盾** | Phase 2 修复 EnemyIconOnnxClassifier 不再丢弃 elemMask/isEnchanted。 |
| 021 | `ENC_006_FOUR_ELEM` | **四属同消盾** | Phase 2 修复后精确透传 4 色掩码与强化要求。 |
| 029 | `ENC_079_TEMP_CRITICAL` | **温律临界(温差盾)** | Phase 2 新增 C++20 TempBalanceRule 双向粒数差硬约束与 App 温律临界解盾控件。 |
| 035 | `ICON_ENCHANTED_BREAKTHROUGH` | **强化突破盾(五芒星盾)** | Phase 2 修复 EnemyIconOnnxClassifier 死芯片名 specific_enchanted_shield -> require_enchanted_elements。 |
| 036 | `ICON_ORB_PROTECTION` | **符石加护(青白十字盾)** | Phase 2 纠正 TosRunestoneStatusCatalog 将加护误标为 PRIORITY 逼着消光的严重 Bug，并在编辑器补齐加护画笔。 |
| 051 | `UI_FORBID_RACE_ORB` | **消种族符石弱攻(避消·彩虹盾)** | Phase 2 全栈新增 C++20 forbidRaceTypesMask、App 避消 7 族 UI、ONNX/OCR 反向区分；Phase 3 彻底从正向种族银行剥离至 ICON_FORBID_ALL。 |
| 055 | `UI_ELEM_START_ORB` | **指定属性符石起手盾(手指标)** | Phase 2 新增 C++20 requiredStartElementMask (canStartAtCell 过滤) + App 6 色起手控制 + OCR 提取。 |
| 057 | `ENC_078_CHAR_ORB_PASS` | **角色符石通行地形** | Phase 2 修复 evaluator.cpp 原本无条件强迫踩遍所有 CharOrbPass 格的物理 Bug（改为由 requireCharOrbPass 控制）。 |
| 062 | `ICON_CORROSION_TRAIL` | **黏腐/轨迹腐蚀(碰停)** | Phase 2 在盘面编辑器补齐缺失的「黏腐/光牢」固定地形画笔。 |
| 063 | `ENC_027_MIASMA` | **瘴气地形** | C++20 完整支持 TileFlagBits::Miasma 0 碰硬约束，Phase 2 在盘面编辑器补齐「瘴气」画笔。 |
| 069 | `ENC_041_LIGHT_PRISON` | **连环光牢(触碰即停)** | Phase 2 在盘面编辑器补齐光牢/黏腐地形画笔，底层物理严格 0 碰避让。 |
| 070 | `ENC_044_BARRIER` | **结界地形(仅首消)** | C++20 完整模拟 BarrierFirstWaveOnly，Phase 2 在盘面编辑器补齐「结界」画笔。 |
| 071 | `ENC_053_TIME_REDUCE` | **缩时地形(碰减时间)** | Phase 2 新增固定坐标位 TileFlagBits::TimeReduce (bit 25) 强避碰扣分与编辑器「缩时」画笔。 |
| 073 | `ENC_080_MUD_SWAMP` | **泥沼地形(封攻减时)** | Phase 2 新增固定坐标位 TileFlagBits::MudSwamp (bit 26) 默认 0 碰硬避与编辑器「泥沼」画笔。 |
| 090 | `UI_FROZEN_HINT` | **冻结/冰封符石先兆(冰晶灰岩)** | Phase 2 修复 board.hpp Cell::isImmovable() 误把 IceSealed 当硬墙不可移动的核心物理 Bug！ |
| 094 | `UI_BOMB_HINT` | **爆破炸弹符石先兆** | Phase 2 修复 rules.hpp mustClearBomb 默认改为 false（与 PAD0 彻底解耦），严避触碰而不强迫盲消。 |
| 099 | `UI_MUSIC_ORB_HINT` | **音乐符石先兆** | Phase 2 纠正 TosRunestoneStatusCatalog 误标 PRIORITY 反义 Bug，新增 TileFlagBits::MusicOrb (bit 27) 强制至少留 1 粒！ |

---

## 4. 附录：141 → 128 审查删并退役溯源表（20 项）

| 原编号 | 原 `ui_id` | 原名称 | 处理动作 | 归并/去向 | 底层兼容策略 | 审查依据 |
|---|---|---|---|---|---|---|
| #002 | `UI_PUZZLE_STRICT` | 严格拼图盾(禁黏连) | **MERGED** | `ICON_PUZZLE` | alias -> ICON_PUZZLE | 与 #001 拼图盾属同图标不同修饰，合并为统一拼图项并开放属性/种族/严格/强化全修饰器。 |
| #003 | `UI_RACE_PUZZLE` | 种族拼图盾(7族框) | **MERGED** | `ICON_PUZZLE` | alias -> ICON_PUZZLE | 7 族拼图 (ICON444~450) 合并入统一 ICON_PUZZLE 并开放种族选择器。 |
| #005 | `ICON_FORBID_CROSS` | 避消十字(十之诅咒) | **DELETED** | `— (保留C++解算器规则)` | 保留 43 类兼容槽位 | 1,632 张 APK 原图中无对应敌技小图标（实为场景技，合成伪图，DB=0）；C++20 forbidCross 规则与 App 芯片完整保留。 |
| #008 | `ICON_SQUARE_2X2` | 田字 2×2 盾 | **DELETED** | `— (保留C++解算器规则)` | 保留 43 类兼容槽位 | 原图 ICON1376 实为玩家技能标签「4 消」而非敌技田字盾（DB=0）；解算器 square_2x2 规则保留。 |
| #009 | `ICON_SQUARE_3X3` | 正方 3×3 九宫盾 | **DELETED** | `— (保留C++解算器规则)` | 保留 43 类兼容槽位 | 纯合成假图 SYNTH_SQUARE_3X3，游戏内无原生敌技图标（DB=0）；解算器 square_3x3 规则保留。 |
| #010 | `ICON_COLUMN_CLEAR` | 直排全消/昇华盾 | **MERGED** | `ENC_088_WAVE2_COMBO` | alias -> ENC_088_WAVE2_COMBO | 实测 ICON646~657 实为天降/次批连击盾 (=1~6 / ≥1~6) 而非直排全消！并入 #88 次批消除盾，保留解算器直排规则。 |
| #013 | `UI_EXACT_COMBO_STAR` | 固定连击盾(星芒变体) | **MERGED** | `ICON_EXACT_COMBO` | alias -> ICON_EXACT_COMBO | 与 #012 固定连击盾 100% 相同（DB=0），将 ICON1084~1087 模板并入 ICON_EXACT_COMBO。 |
| #016 | `ICON_ODD_EVEN_COMBO` | 奇偶连击盾 | **DELETED** | `— (保留C++解算器规则)` | 保留 43 类兼容槽位 | 纯合成假图（把「奇/偶」硬贴在 ICON1472 上），游戏内无敌技奇偶图标（仅玩家队长技，DB=0）；保留解算器 odd/even 芯片。 |
| #029 | `UI_SIX_ELEMENTS` | 六色同消盾(含心·6珠金盾) | **MERGED** | `ICON_FIVE_ELEMENTS` | alias -> ICON_FIVE_ELEMENTS | 实测 ICON199 金盾与 ICON569 发光框均为 5 珠无心珠，虚构六色盾移出面板并将图池并入 ICON_FIVE_ELEMENTS。 |
| #033 | `UI_CLEAR_ALL_VORTEX` | 全消盾(黑旋涡变体) | **DELETED** | `— (改归非转珠负样本)` | 解除 clear_all_element 错配 | ICON381~385/401 实为「移除攻击/回结灭X狂击」非全消盾（且旧文案误含毒锅 ICON386，DB=0）。 |
| #035 | `ICON_MAX_ELEM_ORBS` | 单属上限粒数盾 | **DELETED** | `— (保留C++解算器规则)` | 保留 43 类兼容槽位 | 纯合成伪图 SYNTH_MAX_ELEM_ORBS，APK 中无原生敌技小图标（DB=0）；保留解算器 maxTotalOrbs 约束。 |
| #036 | `ICON_ORB_GROUP_SIZE` | 首消单组粒数盾(二消) | **DELETED** | `ICON_DIGITAL_COUNT (唯一误标框迁入)` | 保留 43 类兼容槽位 | ICON207/208 实为玩家侧二消增益图标；库内唯一 1 个已审框实为 [NUM] 17 已抢救迁入 ICON_DIGITAL_COUNT。 |
| #046 | `UI_ENCHANTED_ORB_SHIELD` | 强化珠盾(金光裂纹珠) | **DELETED** | `ICON_WEATHERED_BOMB_HINT` | alias -> ICON_WEATHERED_BOMB_HINT | 重大错配：金裂石 ICON151 实为珠#02 风化符石先兆！全量归位风化并迁出已审/存疑 ICON151 框。 |
| #048 | `UI_ORB_PROT_SILVER` | 符石加护(青光裂纹银盾·现版) | **DELETED** | `ICON_ORB_PROTECTION` | alias -> ICON_ORB_PROTECTION | 误猜重复项（ICON1055 非加护盾），符石加护统一由官方真身 ICON721 覆盖并删除污染补充图 modern_orb_prot_icon1055.png。 |
| #053 | `ICON_FORBID_ALL` | 绝对禁消属性盾(单色斜杠) | **MERGED** | `ICON_UNMATCHABLE` | 底层 ICON_FORBID_ALL 留给 #62 与避消7族 | 12 张单色白斜杠 ICON021/107~111/1028~1033 实为 #23 符石禁咒，全量并入 ICON_UNMATCHABLE（含 7 个已审框）。 |
| #064 | `ICON_RACE_SHIELD` | 通用种族盾(多族圆章群) | **DELETED** | `RACE_SHIELD_GOD..MACHINA (7项全覆盖)` | 保留底层 ICON_RACE_SHIELD 类别 | 冗余脏总项（混入 ICON774/775、反义 ICON1491 及 4 个火连击零化已审框），由 7 个独立种族单项 100% 精准覆盖。 |
| #074 | `UI_BURNING_TRAIL_LAVA` | 轨迹燃烧(焦黑熔岩裂石) | **DELETED** | `ICON_FROZEN_PETRIFIED_HINT` | alias -> ICON_FROZEN_PETRIFIED_HINT | 重大错配：ICON298 实为珠#04 石化符石先兆而非燃烧轨迹！已归位石化并修复上游模板映射。 |
| #087 | `ICON_TERRAIN_HAZARD_HINT` | 复合地形先兆(四合通用) | **DELETED** | `13项独立地形 + UI_FOG_TERRAIN` | 保留底层 ICON_TERRAIN_HAZARD_HINT 类别 | 四合合成伪图按钮移出面板（保留底层 V4 大类）；已审 3 问号 + 1 雾框全部精准抢救迁入，删 77 个无主噪声框。 |
| #111 | `ICON_LUMINOUS` | 流光符石先兆(珠#11) | **DELETED** | `— (保留Stage ①流光珠画笔)` | 保留 43 类兼容槽位 | 流光珠为我方时光牌生成的己方系统符石（非敌技），原图 ICON758~768 为紫五角星计数误配；删除 28/28 误报待审框。 |
| #115 | `UI_MAGIC_ORB_HINT` | 魔力符石先兆(珠#17) | **DELETED** | `— (保留Stage ①魔力珠画笔)` | 无 DB 框影响 | 珠#17 魔力符石为我方角色生成的正面增益珠（非敌技），移出 Stage ② 敌技栏并保留 Stage ① 画笔（同步修复心珠漏角）。 |
