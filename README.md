# AutoDora-NEXT

> **面向《神魔之塔》（Tower of Saviors）、《智龙迷城 0》（Puzzle & Dragons 0）与经典《智龙迷城》（パズル＆ドラゴンズ / Puzzle & Dragons）三游戏隔离架构及现代 Android 设备（Android 10 ~ Android 16+）的免 Root、动态棋盘自适应、全组合解盾与觉醒、高阶转盘取珠、自动主动技编排、1:1 盘面编排、C++20 本地高速引擎驱动的新一代智能转珠辅助工程。**

[![Version](https://img.shields.io/badge/version-v1.0.0-2E7D32.svg)](https://github.com/CloverKing/AutoDora-NEXT/releases)
[![Android](https://img.shields.io/badge/Android-10%20~%2016%2B%20(API%2029%E2%80%9335)-3DDC84.svg?logo=android&logoColor=white)](./android)
[![C++20](https://img.shields.io/badge/Solver-C%2B%2B20%20NDK%2064--bit-00599C.svg?logo=cplusplus&logoColor=white)](./solver-core)
[![Tests](https://img.shields.io/badge/Tests-76%20C%2B%2B%20%2B%20210%20JVM%20%2B%2057%20ML%20Passing-2E7D32.svg)](#快速安装构建与测试)
[![i18n](https://img.shields.io/badge/i18n-%E7%AE%80%E4%B8%AD%20%7C%20%E7%B9%81%E4%B8%AD%20%7C%20English-7B1FA2.svg)](#5-多语言主题与应用内更新)

---

## 应用界面一览

> 以下全部截图均直接采集自 Android 16 模拟器运行 `AutoDora-NEXT v0.10.0` 安装包（仅展示应用自身界面与演示编排版面，不含第三方游戏版权素材）。

### 主控台（4-Tab Material You 启动页 · 彩色分组抽屉 · 全抽屉 `(?)` 帮助）

| 概览（策略摘要 · 权限检查） | 统一策略工作台（6 色抽屉） | 设置（AI 双采集 · 横竖排/靠左右 · 三语） | 辅助模式（按住触发 · 四态颠倒） | 引擎实测 & 应用内更新 |
| :---: | :---: | :---: | :---: | :---: |
| <img src="./docs/images/01-overview.png" width="175" alt="概览页" /> | <img src="./docs/images/02-strategy.png" width="175" alt="统一策略工作台" /> | <img src="./docs/images/03-settings.png" width="175" alt="设置与横竖排靠左右切换" /> | <img src="./docs/images/08-assist-modes.png" width="175" alt="按住触发与四态颠倒操控" /> | <img src="./docs/images/04-about-update.png" width="175" alt="本地测速与应用内更新" /> |

### 游戏内悬浮交互（4 态磁吸矢量胶囊 · 单抽屉调参 · 6 抽屉盘面编排 · 实时路径预览）

| 竖排靠右 + 4 态热切设置 | 游戏内 3-Tab 悬浮调参面板（单抽屉手风琴） | 1:1 盘面编排（6 色单开互斥抽屉 + 自定义操作） | 路径预览与消珠结果卡片（逐盾 `✓` 判定 + Top-5） |
| :---: | :---: | :---: | :---: |
| <img src="./docs/images/09-vertical-bar.png" width="215" alt="竖排靠右悬浮栏与4态热切" /> | <img src="./docs/images/05-floating-drawer.png" width="215" alt="游戏内3-Tab悬浮调参面板" /> | <img src="./docs/images/06-board-editor.png" width="215" alt="1:1盘面编排单开抽屉" /> | <img src="./docs/images/07-path-preview.png" width="215" alt="实时路径预览与结果卡片" /> |

---

## 核心功能详解

### 1. C++20 64-bit 高性能动态解盘内核（`solver-core`）

- **任意规格动态棋盘**：彻底打破 `6×5` 硬编码限制，原生支持 **`3×3` ~ `8×8`**（含标准 `6×5` 与主角/黑金 **`6×8` 违建扩版**），以 `uint64_t` 位掩码在单条 CPU 指令内完成障碍与地形碰撞判定。
- **超长步数与毫秒级算力**：步数上限支持 **`8 ~ 300` 步**，多线程 Beam Search（算力档位 `32 ~ 800`）单次返回 **Top-5 多样化候选方案**；模拟器实测 `6×5` 盘面约 `90–110ms` 出解、`6×8` 违建盘约 `170ms` 达成 `12+` 连击。
- **全量对照 128 项标定台敌技档案 & 98 项官方敌技 & 499 条实爬权威敌技库 & 22 项符石状态 & 7 大种族**：
  - **连击类**：高连击、最低总/首连击、**连击上限盾（`≤N Combo`，自动压制天降连击）**、首消属性组数（严格排除心珠）、固定总/首连击、奇/偶连击、**次批叠珠连击（支持 `≥N` 与精确 `=N` 次批连击）**、同属连击、任意 `2~6` 属连击相等、首消相同/不同种类盾（完整支持心符石通用）、禁天降（只能消除首批/寒之气）、0C 空转。
  - **属性、珠数、起手与种族类**：二/三/四/五属/六色（支持天降叠珠或严格首消）、强化突破、**7 大官方种族符石盾与禁消种族盾（`forbid_race_orb_shield`，神/魔/人/兽/龙/妖/机械）**、**指定属性起手盾（`start_element_shield`）**、**温律临界（`temp_balance_shield`，升温/降温双属目标珠数差）**、**单属精确 `=N` 粒消除盾（`exact_elem_orbs_shield`）**、首消数字盾、首消全版、首消全某属、单色多消/累积盾（`3~30` 粒）、单属消珠上限盾（`≤N` 粒）、**符石加护 / 音乐留底（结算后盘面至少保留 `≥1` 颗指定属性）**、符石禁咒（模拟层彻底不可消）、反首消叠珠、绝对禁消、回复颠倒、**增强版 6×5 单属性规则矩阵（与 `43` 项波次解盾胶囊 100% 双向实时同步）**（全 17 种消珠形态内嵌展开选择器：`默认 / 切3 / 2珠 / 4~9珠 / 横排 / 直排 / 十字 / L形 / T形 / 田字2×2 / 正方3×3 / 全消` × 优先与留底 `普通 / 优先 / 留底≥1 / 保留` × 消除时机 `任意 / 首消 / 叠珠 / 禁消` × 内嵌进阶条件面板 `1~5消 / ≥N粒·=N粒·≤N粒 / 首消组数 / 强化+·种族`，双端内置 **`全矩阵重置`**）。
  - **拼图、形状与直排/横排**：单/双拼图（严格不黏连 / 宽松 / 强化 / 指定属 / **7 种族拼图**）、**统一「形状 + 次数 + 选填属性色」独立形状盾体系**（覆盖严格 5 粒 **十字 `1~3` 组**（含多十字不同属性开关与互斥 **避消十字 / 十之诅咒**）、**L 字限盾 `1~3` 组**、**T 字限盾 `1~3` 组**、**田字 2×2 `1~3` 组**、**正方 3×3 `1~2` 组**，C++20 求解器内置已成型形状保护奖励与不重叠次优位置激光引导，且 OCR/敌技图标/胶囊标签全链路支持 `≥2 組` / `雙` / `×N` 多次数）、全直排 `≥4` 消及第 `1~6` 直排独立升华（3/4/5 消）与第 `1~5` 横排消除。
  - **22 项符石状态、自定义操作硬约束与 12 项盘面地形**：风化（避碰或可选撞除）、电击、**冻结 / 冰封（4 态统一：冰封可正常拖曳换位仅不可直消，与未冻态独立展示）**、石化 & 凝结（每波四邻至多解一重，支持 1–3 层）、化血 & **经典锁定符石**（全波必消 / 全版 30 颗锁定时渐进最大化消除）、**爆破炸弹（仅触碰扣血避让，未消无必清强惩罚）**、**荆棘符石 / 钢线符石**（默认 0 触碰严避）、泡沫（可移动 + 重力追踪四邻破裂）、邪恶能量 / 刺血 / 弱化、魔力符石（每消 `+3 Combo`）、流光符石、**加护留底 & 音乐留底（`TileFlagBits.BLESSED_SHIELD / MUSIC_ORB`）**、**炼狱之火与燃烧符石（移动轨迹禁碰避伤，并新增「燃烧/炼狱符石必消」开关驱动周围珠配对消除）**，支持按障碍独立开关自动必消策略（未清完必消障碍时引擎自动压低无关副连击权重并聚焦可移动锚点配珠）；**自定义必消此珠（`Priority`）与保留不消（`Reserve`）升级为 `-100,000` 最高优先级硬约束（实时追踪交换落点并排斥邻珠误消）**；12 项独立地形完整覆盖燃烧/灼热容错次数、黑洞 & 血浴（禁止停手）、结界地形、碎裂、暴风（自动剥离伪状态干扰）、**黏腐、瘴气、火焰、缩时（`TimeReduceTerrain`）、泥沼（`MudSwamp`）**、轨迹燃烧/腐蚀、起结有序、四态步数盾（`限≤N步 / A~B步 / 恰好=N步`）、单策略八向斜转覆盖、顺序途经打卡点 `①~④`、角色符石通行（含 **`mustPassCharOrb` 必穿约束**）与停放地形。
- **无互斥自由组合 + 逐盾实时核验**：所有规则解耦为可叠加的硬约束与软目标，结果卡片逐条回显每项波次盾的 **`✓` 达成 / `✗` 未达成** 状态灯号。
- **双游戏支持：《Puzzle & Dragons 0（智龙迷城 0）》原生引擎（`feat/pad0-support`）**：
  - **前台包名自动切换 & 竖/横屏双校准**：通过无障碍窗口事件自动识别 `com.madhead.tos.*` 与 `jp.gungho.hangerss` 并切换游戏模式（亦可在启动页顶部与悬浮栏快捷页一键热切）；P&D 0 独立持久化竖屏/横屏双套校准框，支持 **`6×5 / 7×6 / 5×4`** 动态棋盘。
  - **C++20 10 色珠种 + 全觉醒形态 + 5 档火力输出倾向 + 盘面机关**：向后兼容扩展 **邪魔 / 毒 / 猛毒 / 爆弹** 4 种 P&D 专属可消珠（爆弹必消 `-180,000` 硬约束、默认避毒/猛毒、邪魔三态策略）、**不可消除色（消せない）** 6 色一键屏蔽、**操作不可胶带（不可起手/经过但可消除）**、**普通暗闇（划过即显色，自动破黑续解）vs 超暗闇（黑圈+墨镜+居中红倒数，自由穿行零荆棘误罚、绝不误触发扫盘）**、锁定（L 字优先解锁）、云、荆棘与减珠；完整支持 **5 档《智龙迷城 0》全局火力输出倾向（`Pad0DamageStyle`：`切3高连击 / 4珠TPA / 5珠全体 / 6+连消 / 8+连+1C`，在保住 `≥7C / ≥10C` 连击底线后按官方觉醒倍率自动构建最优形状并把余珠切 3 保连击）**、**单色多珠（4/5/6/8/9 珠 + 目标色/自动最丰色）**、12 形态单色觉醒矩阵，以及 **TPA 4 珠（3.5×）、L 字（4.5× +1C +解锁）、十字（8× +2C）、3×3 无效贯通（5×）、心直排追打（FUA）、心 3×3 超追打（SFUA）、横排列强、10+/12+ 超连结豆枝**。
  - **高阶转盘取珠 & 暗闇全黑版一笔破黑续解（`Pad0RoulettePlanner` + `Pad0BlindSweepPlanner` + `executeSweepHoldAndReplan`）**：多帧测算转盘变色周期并在缺珠时自动停顿取珠续滑；遇到全黑版/局部暗闇（`≥4` 格黑珠）时提供 **关闭 / 自动破黑续解（默认）/ 自动仅扫黑 / 强扫全黑续解** 四态解盘——「破黑续解」在单回合内一笔蛇形极速扫开全部黑珠（`6×5` 仅 `29` 步约 `1.4s`）且不松手，原地实拍显色盘面并触发 C++20 固定起点极速重算，无缝继续拖珠打满高连击/觉醒斩杀。
  - **1–5 号位全自动主动技释放编排（`Pad0SkillAutomator`）**：适配 P&D 0 真实 5 怪兽卡槽，支持每回合循环、缺指定色、缺心珠、出现妨碍珠、指定波次等条件触发与优先级顺序宏，自动检测技能亮灯头像并可选自动点击确认框，待转色稳定后再解版。
  - **绝对隔离的 P&D 0 专用视觉 & 对标神魔 6 抽屉统一 UI**：`GameRecognizerRouter` 确保神魔 ONNX 与敌技 OCR 绝不干扰 P&D 0；独立 `pad0/` 训练采集域；启动页与游戏内悬浮调参抽屉完全对齐神魔 6 色抽屉分组（`① 目标与连击 → ② 属性与珠数 [含 5 列单色矩阵：禁消/全消/首次全消/叠珠/留底≥1/条件▾/全矩阵重置] → ③ 觉醒与形态 → ④ 机关与妨碍 → ⑤ 预算与起手 → ⑥ 预设与棋盘`），全面补齐通用基础选项（5 组目标、精确/奇偶/上限连击+禁天降、至少消色/首消必含、步数/算力/斜转/起手覆写、强制切 3/首波/4 珠策略），零括号冗余文案，全 10 处抽屉配备对标神魔标准的 `(?)` 深度实战帮助。
- **三游戏扩展：经典《智龙迷城》（パズル＆ドラゴンズ / Puzzle & Dragons · `feat/pad-classic-support`）**：
  - **四区服包名自动识别 & 绝对隔离三游戏切换 & 亚像素 2D 锁框防算 C 偏差**：自动识别日服 `jp.gungho.pad`、美服 `jp.gungho.padEN`、港台服 `jp.gungho.padHT` 与韩服 `jp.gungho.padKO` 并自动切换至 `GameProfile.PAD_CLASSIC`（启动页与悬浮栏支持 `神魔之塔 / 智龙迷城 0 / 智龙迷城` 一键热切）；独立校准槽、独立 `padClassicMaxSteps`（默认 `60` 步）、原生 OpenGL 引擎默认开启 **8 向斜转** 且免 Unity 归零停泊；`PadClassicBoardRecognizer.autoDetectBoardBounds` 升级为 **2D 珠心/格缝相关匹配 + HP 血条黑分隔谷值对齐（全 7 帧实机误差 `±0.5px`，免疫第 5 行亮珠下缘导致的 `-12px` 上偏与全面屏边界）**，并结合 `PathInterpolator` **45° 斜转起/终点零抖动与 `22–32ms` 跨角直跃（`diagonalSpeedFactor = 0.48f`, `humanMode = false`）**，彻底消除斜滑擦边触发邻格误换导致的算 C 与实消不符；`training_inbox/pad_classic/` 端侧采集域与神魔/P&D 0 完全隔离。
  - **C++20 经典 P&D 专属觉醒、控伤上限、固定起手与对标神魔 6 抽屉统一策略工作台**：新增 **`Variant::Nail`（钉珠，每消 1 颗追加敌方 1% 最大 HP 固定重力）** 与 **`Variant::ComboDrop`（枝豆，消除自动 +1C）**；完整落地 **7 档经典 P&D 觉醒火力倾向（`PadClassicDamageStyle`：`切3高连击 / 4珠TPA 2.2× / 严格整横排列强 +20% / 12连超连结 12× / 3×3无效贯通 3.5× / 5珠T字 8× / 5珠L字 2.2×`）**、**伤害吸收控伤上限（`≤5C / ≤7C / ≤9C` + `禁天降`）**、**固定起手位置（`操作開始位置固定`）自动识别 + 高光保护软膝提亮（自动锚定白色手指亮格为 `START_ALLOWED` 并还原暗化 29 格，且同时存在全黑时从固定起点展开扫黑）**、**心 L 字 5% 减伤盾（`padClassicRequireHeartL`，缺心自动联动转盘抽补第 5 颗心珠）**、**十字消自动解除超暗闇目觉（`padClassicCrossClearSuperBlind`）**、**钉珠优先消除** 与经典 P&D 实值 **4% 荆棘触碰严避**；启动页（[`PadClassicUiPanels.kt`](./android/app/src/main/kotlin/com/autodora/next/ui/PadClassicUiPanels.kt) 统一组件 `PadUnifiedStrategyTab`）与游戏内悬浮调参抽屉（`OverlayTuningDrawer`）1:1 对齐神魔 **6 色抽屉分组**、**5 列全功能单色规则矩阵**（形态 19 项含「全消 / 首次全消」× 优先 4 态含「留底≥1」× 时机 4 态含「禁消 / 叠珠」× 条件▾内联微面板 + 一键 `全矩阵重置`）、零括号简洁标签及全 10 处抽屉神魔级 `(?)` 帮助说明。
  - **专属 25 维纯 `FP32` ONNX 模型（`PadClassicBoardNetV1` v1.1 · `pad_classic_board_v1.onnx`, `7.50 MB`, `1.96M` 参数）**：基于精选 24 部正版经典 P&D YouTube 语料计划（已实采 `16` 部多珠皮/多规格高清实况视频 `480` 组双帧）并结合真机小米 15 实录样本精确标定本家白骷髅毒珠、暗青锯齿妨碍珠、右上角枝豆、左上角金锁、四角白金轮盘环与暗化强化心（零视频泄漏，`train = 686 / val = 102`），原生动态支持 **`6×5 / 7×6 / 5×4`**，统一输出 12 珠种 + 12 标记（含 `SUPER_BLIND / NAIL / COMBO_DROP / UNMATCHABLE`），在端侧自动汇总盘面红 `×` 不可消除色并实时同步至求解器；`6×5` 独立验证集 **`is_board = 98.33%` / `basic6 = 98.34%`（纯实拍 `98.42%`）/ 12 标记宏 F1 `93.75%`**，零样本多规格纯实拍 **`7×6` `97.90%` / `5×4` `96.06%`**，实机盲测未见录屏 `201313` 与 Boss 固定起手暗化局 `201420` 均达 **`30/30`（`is_board = 0.9997–0.9999`）**，PyTorch vs ORT 误差 `1.07e-06`。
  - **6 格队长+4 队员+战友主动技自动化 & 风格统一三游戏 UI**：专属 [`PadClassicSkillAutomator`](./android/core-touch/src/main/kotlin/com/autodora/next/touch/PadClassicSkillAutomator.kt) 支持 `1–6` 号位亮灯检测、变身/循环/缺珠/妨碍触发与先后顺序宏；新增 [`PadClassicUiPanels.kt`](./android/app/src/main/kotlin/com/autodora/next/ui/PadClassicUiPanels.kt)、6 套经典 P&D 内置预设、全抽屉 `(?)` 深度说明与 `钉珠 / 枝豆` 1:1 盘面编排画笔。

### 2. 免 Root 零拷贝采集与多帧融合 CV 识盘（`core-capture` + `core-vision`）

- **双模免 Root 屏幕采集（兼容系统录屏）与全态血条锚定**：
  - **无障碍截屏模式（Android 11+ 默认推荐）**：通过系统无障碍按需直采画面，**完全不占用系统独占的录屏通道**，小米 15 / HyperOS 等机型开启本应用后系统录屏全程可用，且免每次启动弹窗授权、无久放断流黑屏；支持 `370ms` 防限流节拍、2 帧半周期闪光融合与低扰动后台问号记忆监听。
  - **高速录屏采集模式（可选 / Android 10 回退 · GPU 零拷贝内置录屏存相册）**：基于 `MediaProjection` + OpenGL ES 2.0 `SurfaceTexture` 单一 `VirtualDisplay` 零拷贝双路分发（Android 14–16 合规零冲突），在切换回无障碍截屏或停止悬浮助手时**自动先收尾存片再释放录屏通道**立即归还系统录屏；同时在该模式下于**主悬浮栏提供内置录屏按钮**（可在设置中自由开关是否显示），零 CPU 缩放直连硬件 H.264 编码器（真机硬编 60fps / 8Mbps，完整录制游戏画面与悬浮栏/识别标注/计算路径），免存储权限直存系统相册（`Movies/AutoDora-NEXT/`）。
  - **起动浮标（Wiki No.5893 / No.7403）与消除起动浮标角色符石盾（No.5894）全链路自动支持**：实时检测暗化盘面并执行线性亮度增益还原（30/30 精准识盘、彻底消除暗化误判 `?`/`石`），同步自动识别 6 格队伍头像上的发光菱形「起动浮标」位置及其左上角属性徽标（5 属实图 100% 校准），自动拦截后台转场误清并零配置垂直下拉角色符石进场（校准头像中心 `topPx - 0.77*ch`，稳固按住 `≥45ms` + 严格垂直穿越血条 `72–140ms`，首步不计步且覆盖第 1 行障碍）、自动将其纳入首批消除破盾；双端策略页补充 **`自动起动浮标`** 开关、手动 1–6 号位 **`自动属性 / 5 色`** 选择器与 **`起动浮标盾`** 波次盾，盘面编排同步新增 **`起动浮标`** 画笔（支持直点头像或对应直行标记，与盘面绿灯互斥）。
  - 配备全态血条锚定防误判（无缝覆盖 **`0%–100%`** 全部血量状态：绿/珊瑚红/粉紫/青蓝血条、**`1%–30%` 极低/低血亮红数字危急血条以及 `1/584001` 空血暗槽 + 左侧红心徽章识别**，并兼容密集路径与左上角珠色徽章遮角，彻底杜绝低血队计算后路径闪消、空血队误判队伍头像为假 `6×6` 违建或「自动校准」误吸 Boss 血条），并严格拦截敌技详情弹窗（含金色标题栏）与暖米色/全高活动横幅防非战斗误判。
- **真实游戏标定多帧融合识盘 + 端侧纯 ONNX `ORT NEON 4T FP32` 多头 AI 混合引擎（`v0.5.0 – Phase 4 V3` 持续进化）**：
  - **`CV-Rule-v2.8` 规则基线 + 双侧跨缝光牢/激光检测与侧翼去光晕还原**：6 属性精准 HSV 分类（自动排除右上角种族徽章与印记象限防偏色）；**7 大种族圆章几何特征识别**；强化星芒、`?` 问号珠（含 `±3px` 深青边缘容差）与白边护盾珠；新增 **全列/全行【連環光牢】/激光束双侧跨暗缝检测（`detectLaserBeamLines`）与暗缝实测光晕 RGB 自适应剥离（`recoverLaserCellState`）**（在白核+荧光绿/彩光晕贯穿整列时 100% 还原底层 6 色符石、拦截伪起手/伪炼狱/伪强化误判，并自动标记 `STICKY_TILE` 触碰即停约束）、**6 色元素着色邪能外焰** 与 **全版 30/30 血浴地形放行（含深红暗池防误计暗化）**，结合 19 项异常/地形零误报检出。
  - **端侧纯 ONNX `ORT NEON 4T FP32` 全员 V4 纯真实底座（`BoardMasterV4` + `BadgeMicroV4` + `EnemyIconUnifiedV4` · 较旧 7 模 V3 栈净瘦身 `36.41 MiB`）**：统一由 [`OrtSessionHelper`](./android/core-vision/src/main/kotlin/com/autodora/next/vision/OrtSessionHelper.kt) 驱动 4 线程 ARM64 NEON `MLAS` 原生 `FP32` 推理与 `MappedByteBuffer` 零堆内存 `mmap` 映射；神魔三大主力视觉模型全面晋级 V4：① **100% 纯真机与实况语料（`0` 合成贴图）68 维 + `#87` 队伍头像栏成员起动浮标全局主干 `#1 BoardMasterV4`**（`board_master_v4.onnx`, `17.64M` 参数 / `67.41 MiB FP32`，退役旧 `V3-XL` + `V2-Real` 净减 `-30.13 MiB`，原生激活 **`30/39`** 类，`ICE_SEALED` 神经头因旧数据暗珠脏标临时置 `1.01` 安全兜底并由加护互斥 + 神经 `THORN` 否决机制实现实机零误报，`36/36` 黄金真机全通，小米 15 全版暗化血 **`30/30` 属性 + `30/30` 化血检出 `0` 误报**、加护珠 **`4/4`**）；② **100% 纯真实异构局部显微专家 `#2 BadgeMicroV4`**（`badge_micro_v4.onnx`, `7.64M` 参数 / `29.21 MiB FP32`，退役旧合成 `badge_micro_v3.onnx`，零 Transformer 偏置 + `96×96` 双帧 `1.20×` 含格缝视野 + 严格色盲高通浮雕流使未见纯真实黑白盘复色跃升至 **`82.89%`**，原生激活 **`29/39`** 类含 **`8/8`** 地形全亮并独立复核盘外 **`#87` 头像栏起动浮标** `0/27,917` 零误报，`36/36` 黄金真机全通）；③ **43 类一体化多敌人敌技检测/读数/种族融合模型 `#3 EnemyIconUnifiedV4`（v2 清洗重训版 + 第 43 类 `ICON_VOID_MARK` 虛之印記）**（`enemy_icon_v4.onnx`, `37.61 MiB`，净除 `1,040` 张脏负样本并新增 Round 2 定向 1080p 补漏挖矿 `939` 帧/`1,220` 实拍框、现版无箭头反首消/黑底 6 属全消/青白加护盾与 `ICON143` 蓝防御盾硬负干扰 + `CD` 竖排/20:9 拉伸 + `is_exhaustive` 半标防误压，达成 **`42/42` 零误报（`0/365`）**、`cls43=97.02%`、`elem6=98.07%`、`digit=98.04%`、`race7=100%`、`multi3_rec=97.90%`、`72/72` 黄金全通；现已全面扩展第 43 类 `ICON_VOID_MARK` 虛之印記图标、`TosEnemySkillParserV2` `【虛之印記-屬】` 自动避消与 `HybridFusionPolicy` 版面 `VOID_MARK -> HazardBits.RESERVE` 保留不消保护，防止叠满 10 重印记即死，退役旧 `V3`+`IconDigit` 净减 `-14.92 MiB`）。全量三游戏原始视频与实战截图（`115` 个标准批次 / `668` 组原始双帧）已 100% 完成标准化拆解入库与**三游戏顶层物理隔离、顺序有条件（`⓪ → ① [→ ②]` + `🧩 专项标定区` 硬性前置 `crop_verified=1` 门禁 + 全高清实图零下拉框面板 + `PP-OCRv5` 零手打弹窗核验）标定工作台**入列，双基座与敌技模型未来重训 SOP 见 [`docs/TOS_V4_FULL_RETRAIN_PLAYBOOK.md`](./docs/TOS_V4_FULL_RETRAIN_PLAYBOOK.md)。
  - **端侧无上限双轨训练数据自动采集与一键导出（`v0.5.1`）**：后台与交互采集链路同步落盘至 `filesDir/training_inbox` + Room `AutoDoraDatabase v2`，同时记录 **① 盘面静止双帧 WebP + 1:1 盘面编排 P0 人工纠错真值** 与 **② 战中长按敌技弹窗 / 关卡资讯 WebP**；采用高敏文本对比签名去重、**不设容量与张数上限**，支持在「设置 → 端侧训练素材自动采集」随时一键导出完整 ZIP（保存至 `Download/AutoDora-NEXT/` 并调起系统分享）；同时悬浮窗内提示升级为**独立于主控布局之外的 `WindowManager` 透传悬浮状态胶囊**，提示显隐全程零像素挤压下方波次盾栏、结果摘要与抽屉面板，且彻底杜绝系统底部 `Toast` 横幅遮挡第 4–5 行符石与污染训练抓帧。
  - **纯 Mobile 高速 `PP-OCRv5`（Phase 6B 全面提速并退役 `rec_server` 净减 `80.66 MiB`）常驻敌技识别与 Tier-0 编排最高优先仲裁闭环**：零 Google 服务依赖集成常驻高速 **`ch_PP-OCRv5_{det,rec}_mobile.onnx`**（仅 `20.46 MiB` 纯 `FP32`，较旧 `det_server + rec_server` 累计净瘦身 **`-164.70 MiB`**），搭载 **`~0.3 ms` 暗箱紧致预裁剪（`findTightDarkCardBounds`）**、原生 BGR 通道校准、等比右零填充（`REC_MAX_W = 1024`）、低分紧框自适应留白（恢复 `576×1280` 真机长句 `4/4` 全中）、**宽度分桶 Mini-Batch 批量推理（`maxBatch = 6`）**、神魔领域 `1,099` 词表 CTC 先验（`0.70`）及纯日语新字体自动繁化（`撃→擊`）；104 张跨分辨率真实弹窗实测在 23 张 `1080p` 实机截图上取得 **`64/64 = 100%`** 敌技标题真值命中（反超 `rec_server` `63/64`，灰字无视行 `0` 错字）、`27/27 (100%)` 规则解析等价，桌面 4T CPU 延迟 **`p50 = 85.4 ms`**（关前长关卡资讯 **`136.1 ms`**，较旧 `mobile+server` 级联提速 **`4×–8×`**），战中长按敌人（如 `【連環光牢】`、`【反首消木符石盾】`）`0.2s` 级秒出结果，识别期间自动暂停后台盘面抓帧并全程显示三阶段状态回显（`🔍 开始识别敌技… → ⏳ 敌技文字识别中… → ✓ 敌技识别完成`）：
    - **采集归档与战斗策略严格分离**：所有识别出的敌技（含**灰字已被队长/队伍无视的技能**）均按键值去重**100% 原文归档**至本地 Room `captured_enemy_skills` 知识库并计入 ZIP 导出；而在战斗解版装配时，通过实机校准的亮度/饱和度门控动态忽略灰字无效技能，并在波次盾栏以可点按复原的 **`⊘ 灰字已无视×N`** 灰色胶囊展示。
    - **五级严格优先级仲裁（`1:1 已编排版面 Tier-0` 最高锁定）+ 双保险过关自动清零**：严格遵守 **`1:1 已保存编排版面 (Tier-0) > 用户手动盾牌 > 弹窗 OCR (✦AI) > 敌技图标 > 盘面自动特征`**——保存编排版面时通过 `reconcileWithEditedBoard` 自动剥离实盘上未出现在编排版面中的残留自动策略（如误判的 `✦AI 起结有序 / 拼图 / 起动浮标`），且在 `已编排版面` 生效期间彻底冻结后台盘面与图标自动加盾（绝不覆写玩家手改版面）；结果卡片所有 `🛡` 自动避障徽标（含新增 `🛡 避光牢/黏腐×N`）点击 `×` 即在求解前真实剥离对应约束位。
  - **关前全波次剧本、视觉联动与知识库闭环（`v0.7.0`）**：
    - **关前全波次剧本 & Wiki 联动（`StageWaveScript`）**：识别「关卡资讯」时自动按 `WAVE 1..N / BOSS` 切分剧本存入 Room `AutoDoraDatabase v3` 并一键激活，支持悬浮窗 **`‹ W2/5 › ×`** 波次步进器与导入外部爬库 Wiki JSON（自动按现行规则编译解版芯片），实现进关看一次资讯、全程免逐波长按敌人。
    - **`BoardVisualHints` 视觉反哺**：识别「幽闭空间」时自动切换 `HybridFusionPolicy` 灰度判色增强通道（悬浮栏同步显示 `◐ 幽闭AI`）；识别「移形换影」时显示可点击的 **`⚠ 移形换影·编排`** 一键直达 1:1 盘面编排。
    - **主控台「敌技知识库、热更新与离线试算器」**：实时浏览与筛选本地已采集敌技（`已解析 / 非盘面 / 待补规则`）、一键复制待补新敌技文本、导入/恢复 **`tos_enemy_skill_rules_v2.json` 规则热更新**，并内置离线文案试算器实时预览生成盾牌；PC 端同步补齐 [ml/](./ml/README.md) ZIP 回流加权（P0=4.0×）、视频双帧去重及 Stage 2A `BoardMasterGridNet` / Stage 2B `EnemyIconNet` ONNX 训练导出管线。
  - **全量明显符石状态自动识别（全 6 色笛卡尔积通用去色偏 + 2026-12-03 真机标定加固）**：**加护符石（`护`，`TileFlagBits.BLESSED_SHIELD`：CV 外环白青金属框 `4/4` + `BadgeMicroV3` `4/4` + `EnemyIconV3` 无色青盾 `ICON_ORB_PROTECTION` 联检，自动按加护珠主属挂载 `keep_element_at_least_one` 留底≥1 策略并在清盘/编排改动时自动剥离）**、**全版 30/30 暗化化血 / 锁定符石（`血`，低饱和暗化水/光珠 30/30 零漏检 + `BoardMasterV3-XL` 暗化心珠 `30/30 = 100%` 复色 + `strict` 防石壳误判种族 + `AutoGridDetector.isDimmedTransitionBoard` 中位饱和度守卫与暗盘预览豁免防求解后 1.3s 路径误清）**、**电击符石（`电`，支持闪光峰值与低亮弱电弧全 6 色双相检测、剥离电光还原底层珠色并豁免红绿灯误起手，永不误判为 `?`）**、**冻结（`冻`）与冰封（`冰`）颜色无关方形晶格检测（6 色全覆盖且与暗珠冰封清晰解耦，同时豁免木/火冻结误报红绿灯）**、**爆破炸弹（`炸`，中心红核+金属灰环+外缘底色还原）**、**邪恶能量（`邪`，放宽至光/心较亮暗化底珠通用）**、**炼狱之火（`狱`，洋红火环主导保护防底色干扰）**、**石化符石（`石`）**、**荆棘符石（`棘`）**。
  - **盘面地形与盾框自动识别**：**燃烧地形（`燃`，去除光珠高亮偏置全 6 色通用，并收紧拼图金框至纯黄金色 `35°–64°` 彻底杜绝连续 `1×6` 燃烧横行/围城被误判为拼图盾）**、**血浴地形（`浴`）**、**碎裂地形（`碎`，优先区分于暴风雾气）**、暴风区域（`暴风`）、经典金色与现代金属拼图框、**起结有序 V4 零误报识别**（24 角度外环绿芒扫描突破种族角标遮挡、豁免加护白边与纯木珠误判绿灯起手、收紧无绿灯独立红灯门控防普通火珠误判，并叠加结构性敌技图标 2 帧一致门控与 `EnemyIconV3` `≥ 0.85/0.94` 零误报底线）；所有自动检出状态与地形均在路径预览层同步渲染高对比角标。
  - **严格独立的战前/战中双采集开关、差异化 4 语言实时提示与无阻塞战中弹窗识别**：在「设置 → 敌技识别与采集」彻底解耦 **「实时采集战前关卡资讯（`autoCapturePreBattleStageInfo`）」** 与 **「实时采集战中敌人技能（`autoCaptureInBattleEnemyInfo`）」**（不再受训练素材录制开关劫持，关闭战前采集时战中长按敌技识别 100% 独立生效）；`FlashRevealMemoryTracker` V3 通过左右露出盘面边珠与头像条精确区分「战前关卡资讯」与「战中长按敌技弹窗」（暗背景关卡与水珠底行 `38/38 = 100%` 准确分离），并在路径预览遮挡弹窗时自动先隐藏路径再瞬时 OCR；全程分离 **战前（`📋 正在采集战前关卡资讯…`）** 与 **战中（`🔍 正在识别战中敌人技能…`）** 四语言 HUD/Toast 提示文案。
  - 结界地形兼容识别，以及非战斗活动列表（强制校验盘面上方血条隔离带，根除自身半透明记忆圆圈自激反馈循环）、关卡转场、`VICTORY` 结算画面与敌技详情弹窗的自动静默拦截，彻底消除非战斗残留浮动识别层。
- **全屏问号珠双模破局**：
  - **先露后藏记忆快照（`FlashRevealMemoryTracker`）**：后台静默锁定翻面前的清晰盘面，全版变 `?` 后自动透视叠画并直接求解。
  - **免 Root 按住重算（Hold-and-Replan · 原生兼容「起结有序」）**：主开关 **「按住转珠重算」** 下设隶属触发子项——**「原地按住」**（适用触碰即显形的风化‧转/烟雾）与 **「微移 1 格」**（适用需起手轻移才翻开的问号‧转）；触碰前自动执行零转珠耗时多帧/补帧扫描并由 [`HoldReplanPlanner`](./android/core-model/src/main/kotlin/com/autodora/next/model/HoldReplanPlanner.kt) 优先锁定 **「起结有序」绿灯起手格（`START_ALLOWED`）**（同步兼容 1:1 编排手标起终点），智能择优安全正交邻格微移翻盘（避开不可通行障碍与红灯终点），并将预扫到的 **红灯停手格（`END_REQUIRED`）**、拼图框与自定义格标安全承接至显形盘面且自动对步数盾扣除已消耗的 1 步微移；内置两项独立参数：**「按住显形等待上限（`240–900 ms`）」**（仅限翻牌动画超时，轮询显形即提前退出）与 **「按住显形后解盘时间上限（`0.15–3.5 s`，默认 `0.4 s`，双端快捷档 `0.3s / 0.6s / 1.2s / 2.0s / 3.5s`）」**——随预算自动放宽步数（最高 80 步）与算力宽度（最高 600）并修复单起点早期波束坍缩，配合心跳保活无缝续滑。

### 3. 免 Root 双触控引擎（Shizuku 120Hz 高帧注入 + 无障碍精准分段）与 6 档统一速度（`core-touch`）

- **双触控执行引擎（`DualEngineTouchExecutor` · 启动页 & 悬浮抽屉三态切换：`自动优选 / 仅无障碍 / 仅 Shizuku`）**：
  - **Shizuku 120Hz 高帧引擎（推荐·免 Root：`ShizukuInputUserService` + `ShizukuTouchExecutor`）**：通过 Shizuku (`UID 2000` 无线调试或 PC ADB 启动，启动后可断 Wi-Fi) 以单次 AIDL 零分段断点注入 **`120Hz` 连续触控流**（兼容 Android 10–17 `InputManagerGlobal` / `InputManager` / `IInputManager` 三级反射，小米 15 真机实测 50 步路线 `±1–4ms` 精度、0 丢包、0 卡顿），并同步支持划完左下角自动归零防手点错位；在「自动优选」模式下若系统未开启注入权限（如小米/HyperOS 尚未勾选「USB 调试（安全设置）」）则自动透明回退无障碍并提示原因。
  - **无障碍精准分段引擎（通用免依赖：`AccessibilityTouchExecutor` + `PathInterpolator`）**：基于 `AccessibilityService` (`dispatchGesture` + `willContinue`)，将起手按稳、45° 对角斜转、首步防滑拐保护、长路径分段续接与终点停稳拆分为独立分段，杜绝系统匀速压缩导致的丢步或首消偏差；在《智龙迷城 0》模式下与 Shizuku 共享 **「划完左下角归零（`pad0AutoParkBottomLeft`，默认开启）」**——在每轮 `ACTION_UP` 后等待 `160ms`（落于棋盘锁定的消珠连击动画期内），于严格避开 HyperOS 左侧返回手势区（`> 74px`）与底部 `150ms` 延迟区（`< H - 103px`）且 Unity 模长严格小于全部珠心的安全左下角点（小米 15 约 `(78.4, 2563.2)`）执行 `70ms / 4px` 实帧轻点，将系统分配的虚拟指针 `deviceId=-1` 模长归零，根治自动转完后手动点盘面错位（注：未 Root Android 14–17 `InputDispatcher` 会把所有非 Root 注入事件重标为 `deviceId=-1`，故进新副本首次自动转珠前仍需真手指轻点一次左下角边框清零物理屏坐标，之后整场全部波次 120Hz 零偏差走通）。
- **6 档统一划动速度（启动页 & 悬浮抽屉 1:1 同步）**：

| 档位 | `极速 2s` | `快转 3s` | `敏捷 4s` | `标准 5s` | `舒缓 6s` | `稳健 7s` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **单格划动耗时** | `24 ms` | `38 ms` | `52 ms` | `68 ms` | `82 ms` | `95 ms` |
| **适用场景** | 2 秒极速转珠 / 速刷 | 3 秒紧迫限时关 | 中高速日常 / 高帧率机 | 默认均衡（推荐） | 复杂斜转稳健执行 | 低帧率或超稳防断触 |

> **说明**：上方 `2s ~ 7s` 表示适配常规 `25–30` 步盘面的目标转珠时间档位，下方 `xx ms` 为滑动穿过单个棋盘格的时间；亦可在滑杆上 `20–140 ms` 自由微调。

- **操控辅助与安全保护**：支持角色符石从头像列垂直下拉（下拉不计步）、拟人化微抖动、**双端统一四态「颠倒方向操控」（`正常 / 左右颠倒 / 上下颠倒 / 双向 180°`，适配心镜迷宫/镜面反转与左右移动颠倒关卡，在启动页设置与悬浮窗快捷/设置 1:1 同步）**、默认「试跑确认模式（先画线确认再点执行）」、倒数执行与主栏内嵌红色急停一键中止。

### 4. 紧凑悬浮胶囊、统一彩色抽屉与 1:1 盘面编排（`app` + `core-data`）

- **紧凑矢量悬浮栏（4 态布局 · 左右自动吸边 · 重启位置记忆）**：
  - 圆形 App 图标手柄（支持拖动、点击折叠/展开）+ 常驻 8 个高辨识度矢量图标：`✦ 计算` · `▶ 执行` · `■ 急停` · `〰 路径`（**按游戏独立持久化记忆开关状态，关闭后每次计算/执行绝不自动恢复显示路径线与左上角珠色点**，方便录制无遮挡纯净实机素材） · `▤ 结果卡片`（顶部实时展示棋盘规格、首/总连击、步数、**`⚡x.xx秒` 计算耗时与 `👆x.xx秒` 预计实际转珠时长**，切换划动速度即时刷新，触发起动浮标/角色珠起手时同步回显 `⚓号位+属性`）· `▦ 校准网格` · `🎚 调参抽屉` · `✕ 关闭`（切换至「高速录屏采集」模式时自动增显 **`● 录屏`** 按钮，并可在设置中自由开关是否显示于悬浮栏）。
  - 在启动页或悬浮抽屉「设置 → 外观、主题与语言」中可随时 1:1 同步热切 **排列方向（横排 / 竖排）** 与 **停靠侧（靠左 / 靠右）** 共 4 种形态：
    - **横排靠左**：App 图标居左贴边，主栏向右展开；**横排靠右**：App 图标居右贴边，主栏向左展开，折叠与展开单球均锁定右边缘不跳动。
    - **竖排靠左 / 靠右**：停靠左侧时次级面板向右侧并列展开，停靠右侧时向左侧并列展开并自动按剩余宽度缩放防裁切。
  - **左右磁吸与持久化记忆**：拖动圆形悬浮球松手后按中线自动平滑吸附至屏幕左/右边缘，并自动记忆排列方向、停靠侧与纵向高度，下次重启悬浮助手无缝复原原位。
- **双端统一高密度紧凑抽屉 + 全界面零 `...` 截断 + 全抽屉 `(?)` 帮助说明**：
  - **启动页（4-Tab：概览 / 策略 / 敌技 / 设置）**：全局紧凑排版（`35dp` 输入框、`0.78×` 精简开关、自适应流式按钮零省略号），所有分页的每一个彩色抽屉标题栏均配备圆形 **`(?)` 帮助按钮**；策略页 6 大抽屉按实战决策流统一排序（`① 目标与连击 → ② 属性与珠数 → ③ 拼图与形状 → ④ 路径与地形 → ⑤ 预算与起手 → ⑥ 队长与特性`）；**「敌技」页全面内嵌化（彻底移除浏览器大弹窗）**，提供内置 `140` 关一键导入、按游戏入口（`古神遺跡 / 大型活動 / 故事模式 / 育成訓練 / 遺跡特許 / 战中采集`）→ 活动分区 → 副本系列三级联动筛选、内置 `499` 条权威敌技一键载入与每页 `6` 条原位展开详情；「设置」页将实时采集拆分为独立的 **「实时采集战前关卡资讯」** 与 **「实时采集战中敌人技能」** 双开关。
  - **游戏内悬浮面板（快捷 / 策略 / 设置 · 支持底部拖拽自由调节面板高度）**：与启动页保持 100% 模块顺序、配色、选项（含紧凑无留白 6 档划动速度网格与「燃烧/炼狱符石必消」开关）与 `(?)` 帮助弹窗对齐，调参面板与 1:1 盘面编排底部均内置 **`══ 拖拽调整高度 ══`** 手柄（实时无级拉伸并持久化记忆高度，双击手柄恢复自适应高度），所有波次解盾胶囊（`✦AI / ✦库`）、视觉先验胶囊与结果卡片 `🛡` 盘面自动策略胶囊均支持点击 `×` 单独移除并与 6×5 矩阵实时双向同步。
- **1:1 交互式盘面编排（6 色单开互斥抽屉 · 新增蓝色「自定义操作」· 自动保存）**：
  - **打开自动实时识盘 + 一键「重新识盘」+ 主栏「算/行」自动保存**：打开编排即自动采集实盘预填 30 格珠色与异常地形；涂抹修改后无需繁琐多步确认，**直接点击主悬浮栏「✦ 计算 / ▶ 执行」即自动保存当前编排盘面并立即求解**！
  - 划分 **6 大彩色单开互斥抽屉**（`珠色与珠型` / `种族符石` / `拼图与起结有序` / `符石状态` / `盘面地形` / **新增蓝色 `自定义操作`**，每组均配 `(?)` 说明）：其中「自定义操作」专设 **必消此珠（`必`）/ 保留不消（`留`）/ 锁定不动（`定`）/ 禁碰禁行（`禁`）/ 顺序途经 `①~④` / 禁止停手 / 格内禁消 / 指定起终点**，并提供 **「跨回合锁定自定义标记」**（同波多回合换盘自动继承自定义格标，过波自动清空）与 **「清空自定义」**（仅清自定义操作，保留识盘珠色与原生状态）。
- **单一实时作战策略 + 波次解盾双向联动**：全局维护实时自动保存的作战策略，双端 6×5 单属性规则矩阵支持 17 种消珠形态与进阶条件内嵌展开，叠加参数化波次盾与四级敌技协同识别（手动编修 `MANUAL_EDIT` > 实时正则 > 499 权威库骨架模糊兜底 `✦库` + 全时 `EnemyIconV1` 图标补盾）。

### 5. 多语言、主题与应用内更新

- **四套资源三语实时热切**：内置 **简体中文 / 繁體中文 / English / 跟随系统**（`1,149` 项面向玩家的纯终态文案词条 100% 四语言对齐，含三游戏全界面抽屉 `(?)` 深度实战指南、战前采集与战中敌技识别差异化实时提示、P&D / P&D 0 零括号精炼标签，且弹窗独立绑定选定语言上下文），无需重启应用实时刷新主界面与悬浮窗。
- **Material You 双主题联动与暗色高对比适配**：支持 **跟随系统 / 明亮 / 黑暗** 三态，主控台与游戏内悬浮栏/调参面板/编排面板同步换肤，并对暗色模式下的「本波已启用解盾」激活条与彩色抽屉摘要徽章进行独立高对比度适配（彻底杜绝动态取色下浅底浅字问题）。
- **应用内双通道检更与自动安装**：在「设置 → 关于与版本」内置 GitHub 仓库入口与检查更新，采用 **`api.github.com` → `github.com/releases.atom` + `expanded_assets` 免限流自动降级双通道**（彻底规避共享 IP/代理环境下的匿名 API `HTTP 403` 限流）；发现新版本后点击 **「下载并安装」** 直接在 App 内流式下载 GitHub Release 安装包（自动跟随 CDN 重定向、实时 MB/百分比进度条、随时取消、旧缓存自动清理、`PK\x03\x04` 完整校验），下载完成自动通过 `FileProvider` 拉起 Android 系统安装器完成升级（若尚未允许「安装未知应用」，自动引导授权并在返回后无缝续接安装）。

---

## 核心文档

| 文档 | 内容说明 |
| :--- | :--- |
| [docs/ARCHITECTURE.md](./docs/ARCHITECTURE.md) | **v3.0 系统架构与分阶段规划手册**：动态棋盘、多帧 CV、C++20 求解引擎、三游戏隔离架构、悬浮交互、1:1 编排、应用内更新与 Phase 1–4 演进路线图 |
| [docs/PAD_CLASSIC_MECHANICS_CATALOG.md](./docs/PAD_CLASSIC_MECHANICS_CATALOG.md) | **经典《智龙迷城》（パズル＆ドラゴンズ）2025–2026 全机制深度调研与 24 部 YouTube 训练语料清单**：对照 TOS / P&D 0 / Classic P&D 差异、四区服包名、觉醒倍率与语料来源 |
| [docs/TOS_ENEMY_SKILL_DOSSIER.md](./docs/TOS_ENEMY_SKILL_DOSSIER.md) | **《神魔之塔》全量 128 项标定台敌技权威档案（141→128 逐项审校终版）**：涵盖 102 项转珠敌技 + 26 项非转珠硬负 + 20 项退役映射，含官方小图标索引、文字说明、版面/地形实貌、转珠规则、C++20/Android 符号及 App 解盾选项组合（标定台 `/dossier` 内置离线检索视图） |
| [docs/TOS_COMPLETE_MECHANICS_CATALOG.md](./docs/TOS_COMPLETE_MECHANICS_CATALOG.md) | **《神魔之塔》13 年（2013–2026）全机制全景手册**：实时追踪全谱系敌技、特殊符石、地形与队伍机制的当前落地状态 |
| [docs/enemy_skill_audit.md](./docs/enemy_skill_audit.md) | **《神魔百科 · 敵人技能》98 项全量结构化审计报告**：逐项核验官方正/误示例与引擎落地详情 |
| [docs/runestone_status_audit.md](./docs/runestone_status_audit.md) | **全量 22 项「符石狀態」物理核验报告**（官方百科 20 项 + 百科外经典锁定/荆棘 2 项）：逐项核验物理细节、CV 标定与编绘画笔映射 |
| [docs/LEGACY_AUTODORA_ANALYSIS.md](./docs/LEGACY_AUTODORA_ANALYSIS.md) | 旧版 `AutoDora-V3.4.3.apk` 深度拆解与继承升级对照表 |
| [ml/README.md](./ml/README.md) | Phase 4 端侧纯 ONNX `ORT 4T FP32` 管线说明（半自动标定工作台、零泄漏 `phase4_v3` 全栈语料库、`BoardMasterGridNet`、`EnemyIconNet` 与 `PP-OCRv5_server`） |
| [docs/youtube_low_recall_acquisition_plan.md](./docs/youtube_low_recall_acquisition_plan.md) | 低识别率版面与战中敌技图标 YouTube 补充采集清单与一键抽帧工具说明 |
| [docs/youtube_broad_corpus_plan.md](./docs/youtube_broad_corpus_plan.md) | 面向下一代大参数模型（V3）储备的 10 大维度 72 词簇广谱 YouTube 双帧实战语料方案 |
| [docs/phase4_v3_scaling_plan.md](./docs/phase4_v3_scaling_plan.md) | **Phase 4 V3-XL 纯 FP32 全栈扩参方案（6 专精模块 `~86.9M` 参数、半自动标定工作台设计、端侧 `XNNPACK` 算力实测与语料评估）** |

> **标定与合规原则**：所有棋盘几何探测、视觉色域与特化识别标定均严格基于真实《神魔之塔》游戏画面实测验证；仓库内绝不包含任何受版权保护的第三方游戏截图、角色立绘或原始游戏素材。

---

## 仓库结构

```text
AutoDora-NEXT/
├── solver-core/                  # 纯 C++20 高性能解盘引擎（CMake，零 Android 依赖，3×3~8×8，最高 300 步）
│   ├── include/autodora/         # types.hpp, board.hpp, rules.hpp, simulator.hpp, evaluator.hpp, solver.hpp
│   ├── src/                      # 精确消除物理模拟、全机制解盾评估、多线程 Beam Search、Top-K 多样化筛选
│   └── tests/                    # 56 项 C++20 单元测试与多盾/违建/起动浮标/硬必消保留/必消障碍聚焦/3×3&十之诅咒回归集
├── android/                      # Android 原生多模块工程（Kotlin 2.1 + Compose M3 + Hilt + Room + DataStore + NDK）
│   ├── app/                      # 4-Tab 紧凑启动台（概览/策略/内嵌敌技中枢/设置）、独立零抖动 HUD 胶囊、可拖拽调高 3-Tab 面板与 6 抽屉 1:1 盘面编排、全抽屉 (?) 帮助
│   ├── core-model/               # 跨层不可变模型（含三级关卡入口分类 StageHierarchyHelper）、RuleComposer、ShieldVerdictEvaluator
│   ├── core-capture/             # 双模采集（无障碍截屏 + MediaProjection + 内置 H.264 录屏存相册）、血条锚定 6×5↔6×8 自动规格探测
│   ├── core-vision/              # 非瀑布多得分 CvBoardRecognizer + 18 维先验滤波、ORT NEON 4T FP32 零拷贝 mmap ONNX 混合识盘（2×2 盒式抗混叠）、全时协同 EnemyIconOnnxClassifier、常驻 PP-OCRv5_server 紧致裁剪 PaddleOcrOnnxEngine + TosEnemySkillParserV2
│   ├── core-touch/               # 免 Root AccessibilityService 分段手势、角色珠下拉、按住重算续滑、6 档速度与镜像反转
│   ├── core-data/                # DataStore 设置（含战前/战中拆分采集与跨回合自定义锁）、Room v4（含三级关卡波次剧本与敌技库）、ActiveStrategyStore 双向同步、内置 140 关 & 499 敌技导入
│   └── solver-jni/               # NDK/JNI 桥接（arm64-v8a / armeabi-v7a / x86_64，-O3 优化）
├── ml/                           # V4 三游戏两阶段原始与分区标定工作台、双锁硬门禁证书 (verified_gate.py) 与纯 ONNX FP32 训练管线
└── docs/                         # 系统架构、机制全景手册、百科审计规范与应用干净截图（docs/images/）
```

---

## 开发进度与版本里程碑

- [x] **Phase 1（`v0.1.0`）**：纯 C++20 `3×3~8×8` 64-bit 动态解盘引擎（支持最高 300 步）+ Android 多模块骨架 + JNI 跨平台编译。
- [x] **Phase 2 & 2.5（`v0.2.x` – `v0.3.x`）**：免 Root 零拷贝 `MediaProjection` + 血条锚定 `6×5`/`6×8` 实图精准标定 + 先露后藏问号记忆 + 免 Root 按住重算续滑 + 经典/现代拼图框、起结有序漩涡、暴风、化血、结界与 VICTORY 过滤 + 逐盾 `✓/✗` 实时判定 + 方向逆转镜像与首步防拐保护。
- [x] **Phase 3 & 3.5（`v0.4.0` – `v0.4.9`）**：
  - **全量 98 敌技 + 22 符石状态（官方百科 20 项 + 百科外经典锁定/荆棘 2 项）+ 7 大官方种族审计与引擎/CV/编排闭环升级**。
  - **Material 3 / Material You 3-Tab 启动页 + 同色系悬浮 3-Tab 单抽屉调参面板 + 4 态磁吸记忆悬浮栏**（横排靠左/横排靠右向左展开/竖排靠左/竖排靠右，松手左右平滑吸边并持久记忆停靠侧与纵坐标）。
  - **5 色单开互斥抽屉 1:1 盘面编排（打开即自动识盘 + 一键「重新识盘」）**（仅允许单一抽屉展开防遮挡 + 激活画笔标题徽标、单点互斥绿/红漩涡、多格角色通行/停放、18 项齐整符石状态画笔含荆棘/锁定、独立清除格标、「保存版面 → 主栏计算/执行」工作流）。
  - **双模免 Root 屏幕采集（Android 11+ 默认无障碍截屏兼容系统录屏 + 可选高速录屏采集自动释放 & 悬浮栏内置 H.264 MP4 录屏直存系统相册）** + **成员起动浮标（Wiki No.5893/7403）与消除起动浮标角色符石盾（No.5894）全链路自动支持**（暗化盘面线性亮度还原 + 发光头像浮标与左上角属性自动识别 + 校准头像中心严格垂直下拉 + 零配置首批消破盾 + 策略/编排双端配置）+ **空血 `1 HP` 暗槽血条锚定防假违建** + **非战斗悬浮自激拦截** + **18 项异常状态/地形自动 CV 识别与全 6 色笛卡尔积去色偏**（电击双相+底色还原、颜色无关晶格冻结/冰封、炸弹、邪能、炼狱、燃烧/血浴/碎裂、7 种族圆章 V3、起结有序 V4、石化、全版 30 颗锁定·化血、荆棘 + 跨机制防误判隔离）+ **精准 45° 斜转 `1.414×` 弧长计时** + **双端 1:1 统一四态颠倒方向操控 & 嵌套按住触发子卡片 & 可配按住显形后解盘时间（`0.15–3.5s`）** + **6 档统一速度（`2s~7s`）**、**单一自动保存策略（一键恢复默认）+ 16 形态×`1~5消` 单属性规则矩阵（一键全矩阵重置）+ 暗色模式高对比度适配**、**三语纯终态文案热切（599 词条）** 与 **免 403 限流双通道检更 + 应用内流式下载与 `FileProvider` 自动安装**。
- [x] **Phase 4 首版与端侧双轨采集（`v0.5.0` – `v0.6.0`）**：
  - `v0.5.0`：端侧多头轻量 CNN `AutoDoraOrbNetV1`（`84,191` 参数，BN 折叠 FP32 `.tflite` `340.4 KB`）+ 近零误报 `HybridFusionPolicy` 混合识盘正式上线；`CV-Rule-v2.7` 补齐 6 色元素着色邪能外焰、全版 30/30 血浴地形放行与 `?` 边缘漂移容差；Settings 支持 AI 混合识盘开关与规则 CV 无缝兜底。
  - `v0.5.1`：新增 **无上限双轨端侧训练素材自采集飞轮**（`Room v2` + `TrainingDataRepository` + 弹窗分类器 `classifyDarkModalForCapture` + `OverlayControllerService` 4 处采样钩子），同步收集「盘面静止双帧 + 1:1 编排 P0 人工纠错真值」与「战中长按敌技弹窗 / 关卡资讯」，在「设置」卡片提供统计、开关、一键导出 ZIP（`MediaStore.Downloads` + `FileProvider` 分享）与确认清空。
  - `v0.6.0`：集成 `ONNX Runtime Mobile 1.32.0` + 纯离线繁简中文 `PP-OCRv5 Mobile`（`ch_PP-OCRv5_{det,rec}_mobile.onnx`）与 `TosEnemySkillParserV2`（全 63 项盘面敌技规则 + `HP/DEF 0` 与 UI 铬条拦截），实现战中弹窗静默识别、**灰字无视技能本地全文归档与实战动态跳过双轨分离**、`ActiveStrategyStore` 四级仲裁（`✦AI` 临时盾 + 换波自动清除）以及结果卡片 `BoardAutoPolicySummary` 盘面自动避障摘要。
- [x] **Phase 4.2 非素材闭环、采集门控修复与知识库完整管理（`v0.7.0` – `v0.7.2`）**：
  - `v0.7.0`：完成 **`StageWaveScriptParser` + Room `v3` 全波次剧本 & Wiki JSON 导入**（悬浮窗 `‹ W2/5 ›` 步进器）、**`WaveTransitionDetector` 上方敌区 dHash 无黑屏直切双保险换波检测**、**`BoardVisualHints` 视觉联动**（幽闭空间 AI 灰度判色增强 & 移形换影一键编排）、主控台热更新/离线文案试算器，以及 PC 端 **`ml/` 数据回流加权与 `BoardMasterGridNet` / `EnemyIconNet` ONNX 训练导出脚手架**。
  - `v0.7.1`：新增 **`BoardCaptureQualityGate` + `BoardTurnStabilityTracker` 静止双帧稳定门控**（每回合仅采 1 对清晰可操作双帧，彻底拒绝消珠黑格/天降 Combo 爆炸/暗化回合末与选战友误采）、收紧 `PaddleOcrOnnxEngine` ROI 避开悬浮条与 Toast 并将敌技落盘移至 `isAuthenticEnemySkillScreen` 强校验之后、修复 `【X連撃零化】` / `【≥N連撃盾】` / `【電撃之水】` 解析与长按识别明确 Toast 反馈；设置页采集抽屉改用独立 **`Rose` 玫瑰红** 区分 `Teal`，并上线 **敌技知识库完整增删改查管理面板（`+ 新增` / 编辑 / 删除 / 搜索 / 状态筛选 / `清理噪音` / `全部重算` / `清空`）**。
  - `v0.7.2`：**唯一权威敌技清洗统一 + 全量 A4 380 条基准与 A1 实爬规则对齐 + A2 灰字阈值实测标定（`p92 ≤ 178`, `fgChroma ≤ 38`）+ 关前剧本编译器** — 端侧 `TosEnemySkillParserV2` 同步游戏排版智能去换行与跨行 `【标题】` 修复（彻底修正 `•` 子条款碎片化与 `40連撃盾` 零 Combo 误判），扩展 `tos_enemy_skill_rules_v2.json` (`2026.11-v2.1`) 与 `BoardVisualHints`（新增隐藏/冻石/风化炸弹/印记圣果 4 维标志）以及 `KNOWN_NON_BOARD_KEYWORDS`，新增 PC 端 [build_unified_enemy_skill_master.py](./ml/tools/build_unified_enemy_skill_master.py)（A1 实爬最高权威 + 百科 98 项去重兜底）与 [compile_stage_wiki_bundle.py](./ml/tools/compile_stage_wiki_bundle.py)。
- [x] **Phase 4.3 Stage 2A + 2B GPU 训练与端侧双 ONNX 协同上线（`v0.8.0`）**：
  - **Stage 2A `BoardMasterGridNetV2` ONNX（`board_master_v2.onnx`, `2,125.2 KB`, `536,719` 参数）**：升级为纯张量动态 `DynamicGridAttnBlock` + `8×8` 网格编码，单模型原生动态支持 `6×5`（`9.17 ms` 桌面 CPU）与 `6×8`（`14.74 ms` 桌面 CPU），ORT parity 最大误差 **`1.76e-06`**；基于 **`phase4_v2` 1,276 盘 / 38,280 格（含 63 组真机闪烁双帧 + `race_missing` + `hazards_p0/p1` + `overlays_p0` + 8 套合作皮肤）** 在 RTX 4050 完成 GPU 训练与均衡种族微调，验证集 **`is_rune = 99.24%`、`clean6_elem = 96.88%`、`phase4_v1_clean6 = 95.05%`、`race = 94.00%`（`race_macro_recall = 44.04%`，Human 100% / Demon 47.4% / Elf 33.3% / Dragon 25.0%）**，并落地 `FROZEN (0.40)`、`BOMB (0.71)`、`BURNING_TILE (0.40)`、`SCORCHING_TILE (0.40)`、`TRAFFIC_LIGHT_MARKER (0.98)` 零误报门槛 + 其余稀疏项 `1.01` 安全熔断，接入 [`BoardMasterOnnxClassifier`](./android/core-vision/src/main/kotlin/com/autodora/next/vision/BoardMasterOnnxClassifier.kt) 并保持 `LiteRT → 纯 CV` 无缝降级。
  - **Stage 2B `EnemyIconNetV1` ONNX（`enemy_icon_v1.onnx`, `991.9 KB`, `251,256` 参数）**：基于 A3 `1,632` 枚敌技图标 + `833` 张实战顶栏以 `12,000` 合成条带/轮次完成 RTX 4050 GPU 训练（桌面 CPU `1.71 ms`，ORT parity `3.73e-07`），`1,200` 组独立验证集实现 **`300/300` 纯负样本零误报（`neg_fp = 0/300`）** 与 **`7/24` 活跃类高精度激活**（`ICON_PUZZLE / ICON_FULL_CLEAR / ICON_STARTING_BUOY / ICON_MONOCHROME_DISGUISE` 精确率 `100%`），接入 [`EnemyIconOnnxClassifier`](./android/core-vision/src/main/kotlin/com/autodora/next/vision/EnemyIconOnnxClassifier.kt) 与 `OverlayControllerService` **Tier-3 2-tick 稳态敌区图标扫描**，无剧本未长按时自动补盾并在暗色黑白珠关卡联动触发 AI 灰度复色通道。
  - **权威敌技库与关前剧本同步扩容**：唯一权威敌技库扩充至 **`499` 条**（`429` A1 实爬 + `70` 百科兜底），同步补全 `TosEnemySkillParserV2` 形状盾（`【火限制形狀盾】` 等）与 `精靈守護 / 符石淨化 / 能力繼承` 解析；`compile_stage_wiki_bundle.py` 编译刷新至 **`140` 关 / `498` 波 / `101` Boss 阶段 / `1,255` 条敌技**。
- [x] **Phase 4.4 启动台 4-Tab 重构 + 敌技中枢 + 悬浮抽屉 1:1 同步（`v0.8.1`）**：
  - **启动台 4-Tab 重构（`概览 / 策略 / 敌技 / 设置`）** 与游戏内悬浮抽屉 `✦ 立即扫描敌技/图标`、分页剧本选择及 `⊘` 灰字撤回策略一键恢复。
- [x] **Phase 4.5 全界面紧凑零截断重构 + 499 敌技闭环 + 双 ONNX 全量清洗重训与协同闭环（`v0.9.0` – `v0.9.2`）**：
  - **M1 & M8 全局紧凑排版、零 `...` 截断与全抽屉 `(?)` 帮助体系**：重构启动页 4-Tab、悬浮抽屉 3-Tab 与盘面编排 6 抽屉，全交互按钮/胶囊/矩阵单元格零省略号截断，四语言同步扩充至 **`864` 项词条**并为全部抽屉配备结构化 `(?)` 实战帮助指南。
  - **M2 非瀑布多得分视觉 + 黑白珠双模 100% 复色 + 稳态门控与防自激闭环（`v0.9.1–v0.9.2` 升级）**：`CvBoardRecognizer` 升级为独立多得分仲裁、内置 24×24 官方图鉴轮廓高通匹配器 [`MonochromeOrbMatcher`](./android/core-vision/src/main/kotlin/com/autodora/next/vision/MonochromeOrbMatcher.kt)，并与全量清洗重训的 `BoardMasterGridNetV2`（真实双调黑白精灵增广，`BLACK_WHITE` 检出率 `100%`）执行 `50/50` 概率融合（实机盲测黑白拼图盘纯 CV 与混合模式均达 **`30/30 = 100%`** 复色精度）；`BoardCaptureQualityGate` 新增系统录屏/通知白色横条 Toast 遮挡拦截（`SYSTEM_TOAST_OCCLUSION`）与双帧静态稳定门控，`ActiveStrategyStore.mergeBoardDerivedSignals` 严格仅在连续 `≥2` 帧静止有效盘面反哺真实棋盘结构机制（黑白幽闭空间、起动浮标、起结有序与双帧确认拼图框），彻底切断单帧连击闪光/过场横幅伪拼图幻觉与电击/冰冻先验标签自激闭环。
  - **M3 499 敌技缺口闭环 + 复合敌技全参数升级 + 双端策略标签自动回显**：C++20 与双端策略补齐 `max_combo ≤N`、`square_3x3`（正方 3×3）、`forbid_cross`（十之诅咒）、`keep_element_at_least_one`（符石加护留底≥1）、`max_element_orbs ≤N`、`rowRules` 1–5 横排、四态步数盾（含 `exact_steps =N`）、燃烧/瘴气容错、分项障碍必清开关与单策略斜转覆盖；`TosEnemySkillParserV2` 完整提取 `【X限制形狀盾】`（严格+强化+指定色）、无数字 `【指定連擊法印】`、属性田字/L/T 形盾与同属多组连击盾，支持同波多怪属性掩码自动合并（如 `全消火 + 全消木 → 首消全清:火木`）与局部盾牌无损升级（`拼图 → 严格拼图·水`）；双端「策略」分页在 AI 检出敌技后自动展开对应手风琴卡片、自动切换属性消除限制子模式（`反首消 / 禁消 / 首消全清 / 留底≥1 / 禁咒`）并全域高亮 `✦` AI 回显控件。
  - **M4, M6 & M7 多源敌技协同识别（36 类 CenterNet `EnemyIconNetV2` + 盒式抗混叠与自遮罩 + 关键点数值/颜色直读）+ 内嵌三级剧本/499 敌技库（`v0.9.1–v0.9.2` 升级）**：升级 Stage 2B [`EnemyIconOnnxClassifier`](./android/core-vision/src/main/kotlin/com/autodora/next/vision/EnemyIconOnnxClassifier.kt) 为 `[1, 3, 160, 256]` 36 类 Anchor-Free CenterNet（双输出 `icon_probs` + `icon_peaks` 亚像素峰值坐标，加入盒式面积抗混叠下采样、悬浮栏 `excludeRect` 自遮罩与锐利怪物躯干硬负样本重训，验证集宏 F1 `0.6175`、`neg_fp = 0/450`、零误报激活 **`25/36`** 类），联动 [`EnemyBadgeDigitExtractor`](./android/core-vision/src/main/kotlin/com/autodora/next/vision/EnemyBadgeDigitExtractor.kt) + `PP-OCRv5` 数字白名单 CTC 与峰值 HSV 元素判色免长按直读战中徽标（如 `≥5 COM → min_combo(5)`、`NUM 17 → digital_orb_count(17)`、单色反首消/全消/相等连击）；同时修复暗色背景关卡弹窗分类（联立队伍头像/血条可见度区分战中长按弹窗与全屏关卡资讯，弹窗检测自动切入 `130ms` 快轮询），配合 [`EnemySkillKnowledgeMatcher`](./android/core-vision/src/main/kotlin/com/autodora/next/vision/EnemySkillKnowledgeMatcher.kt) 四级重水合、Room `v4` 内嵌 `140` 关剧本与 `499` 条权威敌技。
  - **M5 自定义必消/保留硬约束 + 第 6 组蓝色「自定义操作」编排抽屉**：C++20 `Priority`（必消）与 `Reserve`（保留）升级为 `-100,000` 硬约束并附同色排斥护盾；盘面编排新增蓝色「自定义操作」抽屉（含顺序途经 `①~④`、跨回合锁定、仅清自定义操作与点主栏「算/行」自动保存），结果卡片新增 `✓ 编排必消×N` / `✓ 编排保留×N` 核验。
- [x] **Phase 4 V3-XL + V2-Real 纯 `FP32` 全栈 9 模型四路共识架构升级、高密度防遮挡交互与真机实战精修（`v0.10.0 – v0.10.2`）**：
  - **Step 1 & 2（半自动标定工作台 + 电脑端零账号依赖全栈语料闭环）**：上线 [`ml/tools/v3_annotator/`](./ml/tools/v3_annotator/) 四视图主动学习工作台与 [`build_phase4_v3_dataset.py`](./ml/tools/build_phase4_v3_dataset.py) 无锁只读编译器（`zero_video_leakage == True`，全活跃类独立验证集 `pos_val ≥ 50`）。
  - **Step 3（`ORT NEON 4T FP32` 零堆拷贝 `mmap` 底座 + 服务器级 `PP-OCRv5_server` + 顶部非遮挡胶囊 + 真机 `v0.10.1` 防闪退加固）**：全面退役 `.tflite` / `LiteRT`，通过 [`OrtSessionHelper`](./android/core-vision/src/main/kotlin/com/autodora/next/vision/OrtSessionHelper.kt) 实现未压缩 `.onnx` 零堆内存映射与 4 线程 ARM64 NEON `MLAS` `CPUExecutionProvider` 并发锁保护（修复 `onnxruntime-android:1.32.0` 中 `XNNPACKExecutionProvider` 在动态轴 `Softmax` 传入负步长导致骁龙 8 至尊版 / Android 15+ Scudo 保护页 `SIGSEGV` 闪退及连带无障碍服务进入「故障」状态的问题，并在启动页新增无障碍未绑定「去重开」检测）；弹窗离线识字升级为 `ch_PP-OCRv5_{det,rec}_server.onnx`（`84.04 MB + 80.66 MB` 纯 `FP32`，配 `~0.3 ms` 暗箱紧致预裁剪与 60s 空闲自动卸载），并将遮挡第 4–5 行棋盘的底部系统 `Toast` 替换为顶栏内嵌 `hudBannerPill`。
  - **Step 4（`#3 EnemyIconNetV3-XL` `10.36M` + `#4 IconDigitRoIHead-XL` `3.38M` 协同敌技与专职读数上线）**：[`EnemyIconOnnxClassifier`](./android/core-vision/src/main/kotlin/com/autodora/next/vision/EnemyIconOnnxClassifier.kt) 升级为 `512×288` 超清输入 + `/4` (`128×72`) BiFPN + `/16` 3 层全局自注意力 + 图内 `3×3 MaxPool` Top-8 多实例与 13 维复合属性头（`enemy_icon_v3.onnx`，`39.62 MB FP32`，ORT parity `2.15e-06`），在 `1,105` 张独立验证顶栏实现 **`42/42` 全类别零误报激活**、宏 F1 **`0.9425`**、**`neg_fp = 0/520`**，复合严格位 `100%` / 强化位 `98.44%` / 数字位 `99.86%` 并原生支持多怪同盾属性掩码并集；新增专职图标读数 [`IconDigitOnnxRecognizer`](./android/core-vision/src/main/kotlin/com/autodora/next/vision/IconDigitOnnxRecognizer.kt)（`icon_digit_v3.onnx`，`12.91 MB FP32`，标准读数准确率 **`99.91%`**、符号 **`99.88%`**、单位 **`99.94%`**、`CD` 倒计时干扰拦截 **`100%`**），彻底剥离战中汉字 OCR 唤醒开销。
  - **Step 5（`#1 BoardMasterGridNetV3-XL` `25.00M` + `#2 BadgeMicroNet-XL` `5.39M` 净化重训与原生 `1080p` 二阶段盘面主干上线）**：剔除历史弱标题伪种族污染样本（`2,469` 格）并统一 `BadgeMicro` 全格 `64×64` 盒式抗混叠裁切与 `DualBoardPreprocessor` `2×2` 亚像素抗混叠下采样；[`BoardMasterOnnxClassifier`](./android/core-vision/src/main/kotlin/com/autodora/next/vision/BoardMasterOnnxClassifier.kt) 采用 9 通道时序差分 + 三流空间解耦 + 6 层 `d=512` 2D Grid Transformer（`board_master_v3.onnx`，`95.46 MB FP32`，ORT parity `1.49e-06`），在 `819` 张独立验证双帧盘面达成 **`is_rune = 99.88%`**、**`clean6_6x8 = 99.75%` / `clean6_6x5 = 99.09%`**、**`mono_elem = 99.19%`**、**`race_macro_recall = 93.97%`（`NONE = 99.58%`）**、**`haz_macro_f1 = 0.9559`** 及 **`25/25` 全异常与地形零误报激活**；联动 [`BadgeMicroOnnxVerifier`](./android/core-vision/src/main/kotlin/com/autodora/next/vision/BadgeMicroOnnxVerifier.kt)（`badge_micro_v3.onnx`，`20.57 MB FP32`，原生高清验证集 **`race_macro_recall = 93.82%` [`NONE = 99.40%`]**、**角标印记宏召回 `100.00%`**、**黑白复色 `99.95%`**、**红绿灯子态 `99.82%`**）与暴风/碎裂列状态净化门控，根除真机普通珠伪种族与暴风伪异常幻觉。
  - **Step 6 & 真机实战精修（全栈 9 颗纯 `FP32` 模型 `92.99M` 四路共识集成 + 两级级联秒级敌技 OCR + 光牢激光去光晕识盘 + 编排版面最高优先级锁定）**：恢复并在 **100% 纯真机战斗盘面（`0` 合成贴图）** 上重训 [`BoardMasterGridNetV2-Real`](./ml/train_board_master_v2_real.py)（`board_master_v2.onnx`, `2.08 MB FP32`），同时对 `BoardMasterGridNetV3-XL` 与 `BadgeMicroNet-XL` 完成真机域 `3.2×` 加权与激光/实战粒子抗光晕增量精调（`25/25` 类高安全阈值 `0.92–0.996` 校准，实机绿色【連環光牢】激光盘双主干与融合均达 **`30/30 = 100%`** 且 0 伪特殊珠误报，13 段小米 15 实录 `990` 格 0 幻觉误报）；敌技弹窗升级为 `PP-OCRv5 Mobile + 选择性 Server` 两级级联常驻引擎並隔离后台抓帧抢核（单弹窗延迟从多秒级骤降至 **`~55–180 ms`**）；新增双侧跨暗缝激光列/行检测与侧翼去光晕底色还原（自动标记 `避光牢/黏腐` 触碰即停）；并通过 `ActiveStrategyStore.reconcileWithEditedBoard` 严格锁定 **1:1 已编排版面为最高优先级**（保存编排立即清洗残留误检策略并冻结后台自动识盘覆盖）。
- [x] **双游戏引擎拓展 — 《智龙迷城 0》（Puzzle & Dragons 0 / `jp.gungho.hangerss` · `feat/pad0-support`）**：
  - **独立双游戏架构与 100% 同款 UI 风格**：单 APK 支持启动页/悬浮栏手动热切与无障碍前台包名自动切换（`com.madhead.tos.* ↔ jp.gungho.hangerss`），竖屏/横屏校准槽、6 套 P&D 0 内置预设（新增「4珠TPA高连击」与「6+连消保连击」）、5 档全局火力输出倾向、5 槽主动技自动化、高阶转盘取珠、`training_inbox/pad0/` 端侧采集域均与神魔严格隔离。
  - **C++20 完整 P&D 0 机制（`63/63` 单测）**：向后兼容 10 消珠种（水火木光暗心 + 邪魔/毒/猛毒/爆弹）、`PadLocked/PadBlind/PadSuperBlind/PadMinus/Thorn` 与 `PadTape`（禁穿可消）/`PadCloud`/`PadRoulette`、不可消除色（`unmatchableElementsMask`）、5 档官方倍率校准的全局火力输出倾向（`Pad0DamageStyle`：`切3高连击 / 4珠TPA 3.5× / 5珠全体 / 6+连消 1.3^N / 8+连消 +1C`）与 12 形态单色觉醒矩阵（TPA 4 消、5 珠全体、6+/8+ 连消、L 形+解锁、十字、3×3 贯通、心纵追打 FUA、心 3×3 超追打 SFUA、横排、10/12 连消）及爆弹必清/避毒/邪魔三态策略。
  - **专属 `Pad0BoardNetV1` v1.1 纯 `FP32` ONNX 端侧模型（`pad0_board_v1.onnx`, `7.50 MB`, `1.96M` 参数）**：融合 `20` 部正版 YouTube 高清实况与 **小米 15 全量 `10` 段真机实录无遮挡盘面**（`--real-device-dir` `3.5×` 加权 + Row-0 Toast 拦截 + 紫角白骷髅毒珠与暗青锯齿妨碍珠像素标定，严格按 `video_id` 零视频泄漏划分：`train = 1,050 / val = 275 / val_real = 124`，11 部 YT + 8 段真机训练、4 部 YT + 2 段真机独立验证），RTX 4050 完成 40 轮动态重训导出（ORT parity **`6.56e-07`**）；零泄漏验证集 **`is_board = 97.01%` / `element = 97.51%` / `basic6 = 97.81%` / `real_basic6 = 97.40%` / 8 妨碍宏 F1 `93.41%`**（`MINUS 99.53% / LOCKED 99.11% / CLOUD 100% / BLIND 96.18% / TAPE 93.94% / ENHANCED 93.01%`），**`10` 盘完全未见小米 15 真机盲测 `300/300 is_board = 100%`（常规盘与 `30/30` 全黑暗闇盘均零错判）**；通过 [`Pad0BoardOnnxClassifier`](./android/core-vision/src/main/kotlin/com/autodora/next/vision/Pad0BoardOnnxClassifier.kt) 零拷贝 `mmap` 接入 [`Pad0BoardRecognizer`](./android/core-vision/src/main/kotlin/com/autodora/next/vision/Pad0BoardRecognizer.kt) 并与神魔 ONNX 完全隔离。
  - **P&D 0 双引擎触控（Shizuku 120Hz 高帧注入 + 双引擎左下角归零与 `BLOCK_UNTRUSTED` 零遮挡直通）**：
    - **Shizuku 120Hz 零分段高帧流**：通过 [`ShizukuInputUserService`](./android/core-touch/src/main/kotlin/com/autodora/next/touch/shizuku/ShizukuInputUserService.kt) 与 [`ShizukuTouchExecutor`](./android/core-touch/src/main/kotlin/com/autodora/next/touch/shizuku/ShizukuTouchExecutor.kt) 在单次进程内以 `120Hz`（`8ms` 节拍）连续注入轨迹，彻底消除 Android 16–17 / HyperOS 无障碍分段 IPC 卡顿（小米 15 实测 10/10 轮 `±1–4ms` 精度、0 丢包）；并在概览权限页、主控台设置与游戏内悬浮抽屉提供 **`自动优选 / 仅无障碍 / 仅 Shizuku`** 三态切换及一键授权/配置指南。
    - **双引擎划完左下角归零与 `BLOCK_UNTRUSTED` 零遮挡直通**：执行期间自动隐藏全屏预览线与 HUD 胶囊（`View.GONE` 彻底零遮挡 + `alpha=0.72f` + `150ms` 物理触控收尾），提供 **稳健分段 / 单笔平滑 / 无预点直划** 三策略切换、HyperOS 侧边/底边 `≤14%` 格心安全避让、独立 P&D 0 步数上限（`pad0MaxSteps`，默认 `52` 步）、Unity 60Hz 安全步速曲线（`≥48ms/格`），以及双引擎通用的 **「划完左下角归零（`pad0AutoParkBottomLeft`）」**（由于未 Root Android `InputDispatcher` 会将所有注入事件重标为 `deviceId=-1`，划完自动轻点左下角边框归零虚拟指针，根治自动转完后手动点击盘面错位；进新副本首次轻点一次左下角边框后整场全部波次零偏差走通）。

- [x] **三游戏引擎扩展 — 经典《智龙迷城》（パズル＆ドラゴンズ / `jp.gungho.pad*` · `feat/pad-classic-support`）**：
  - **四区服自动识别 + 绝对隔离架构 + 固定起手自动提亮**：自动识别 `jp.gungho.pad / padEN / padHT / padKO`，三游戏启动台/悬浮栏热切、原生 OpenGL 8 向斜转（免 Unity 归零停泊）、20:9 屏自适应校准槽（`bottomRatio = 0.953`）与 `padClassicMaxSteps`（默认 `60` 步）、**Boss 固定起手位置（`操作開始位置固定`）自动识别与软膝高光保护提亮**、6 套经典 P&D 内置预设、6 格（队长+4队员+战友）`PadClassicSkillAutomator` 主动技自动化与 `training_inbox/pad_classic/` 隔离采集域。
  - **C++20 经典 P&D 专属机制（`67/67` 单测）+ 双端 5 列对标神魔单色矩阵**：新增 `Variant::Nail`（钉珠 1% 重力）与 `Variant::ComboDrop`（枝豆 +1C）、7 档 `PadClassicDamageStyle`（含严格整横排列强 / 12连超连结 12× / 3×3 VDP 3.5× / 5珠T字 8× / 5珠L字 2.2× / 4珠TPA 2.2×）、伤害吸收控伤上限（`≤5C/≤7C/≤9C` + 禁天降）、心 L 字 5% 减伤盾（联动转盘补第 5 颗心）、十字消自动解除超暗闇目觉、4% 荆棘触碰惩罚，以及 **严格分离的总全消（`ClearAll` 允许叠消）vs 首次全消（`clearAllFirstWave`）+ 禁消/留底≥1/叠珠 5 列单色矩阵（启动页与悬浮抽屉 1:1 同步）**。
  - **专属 25 维 `PadClassicBoardNetV1` v1.1 纯 `FP32` ONNX（`pad_classic_board_v1.onnx`, `7.50 MB`, `1.96M` 参数）**：融合 16 部高清多规格 YouTube 实况与真机小米 15 实录标定样本（精确区分白骷髅毒珠、暗青锯齿妨碍珠、枝豆、金锁、四角白金轮盘环与暗化强化心），在 RTX 4050 完成零视频泄漏重训（`6×5` 独立验证 `basic6 = 98.34%` / 纯实拍 `98.42%` / 12 标记宏 F1 `93.75%`；零样本实拍 `7×6 = 97.90%`、`5×4 = 96.06%`；实机盲测 `30/30`；ORT parity `1.07e-06`），并自动将检出的红 `×` 不可消除色实时同步至求解器。

- [x] **三游戏隔离架构全面合流 + Shizuku 120Hz 双触控 + 神魔真机实战精修 + 三游戏防回退门禁（`v0.11.0`）**：
  - **三游戏原生彻底隔离合流（神魔之塔 / 智龙迷城 0 / 经典智龙迷城）**：单 APK 完整集成 P&D 0（21 维 `pad0_board_v1.onnx` v1.1、暗闇一笔破黑续解、5 槽主动技、Shizuku 120Hz + 左下角归零）与经典 P&D 四区服（25 维 `pad_classic_board_v1.onnx` v1.1 动态 `6×5/7×6/5×4`、亚像素 2D 锁框防算 C 偏差、钉珠/枝豆/心 L/固定起手提亮、6 槽主动技），并将三游戏的 **划动速度、算力宽度、步数上限、斜转、预览确认、倒计时、颠倒操控、触控/采集引擎、AI 混合识盘与珠色角标、素材采集、跨回合锁定自定义格标、悬浮栏横竖排/停靠/位置/高度、独立手绘编排版面、独立本地测速报告、独立 P&D 波次步进与工厂策略还原** 全部按 `GameProfile` 严格隔离（仅全局主题/语言/自动切换共用）；同时统一三游戏 Tab 3（敌技/主动技）卡片边距与 Tab 2（策略）全芯片 `27dp` 紧凑高度，实装 `PadGridSpecDetector` `AUTO` 真 `6×5/7×6/5×4` 自动网格判别并清理 P&D 模式中全部神魔专属无效开关与旧 V3 文案。
  - **神魔之塔 2026-12-03 真机实战闭环 + 3 模型 RTX 4050 重训**：实装加护符石（`TileFlagBits.BLESSED_SHIELD`）CV+AI 联检与自动挂载 `keep_element_at_least_one`（留底≥1）；全版 30/30 暗化化血复色由 `24/30` 跃升至 **`30/30`** 并修复 1.3s 路径闪消与伪种族角标；收紧起结有序 V4 与结构性敌技图标 2 帧一致门控消除误报；彻底解耦战前/战中双采集开关并分离 4 语言提示文案（`1,101` 词条），升级暗背景/路径遮挡弹窗识别 V3（`38/38 = 100%`）。
  - **三游戏独立防回退体系（`ml/supplement_loader.py` + `ml/regression_gate.py`）**：三游戏各自建立只增不减黄金真机回归库（神魔 `144` + P&D 0 `42` + 经典 P&D `60` = **`246` 条**）、强制新旧 `.onnx` A/B 晋级门禁与全量累积补丁 `≤ 15%` 权重封顶。

- [x] **正式里程碑 — 全栈纯真实 V4 视觉体系 + 纯 Mobile 秒级 OCR + 统一「形状 + 次数」体系（`v1.0.0` · 当前正式版）**：
  - **神魔全栈 V4 纯真实 3 基座正式晋级（彻底退役 V2/V3 合成旧权重与 `det_server`/`rec_server`，总计净瘦身 `-195+ MiB`）**：
    - `#1 BoardMasterV4`（`67.41 MiB FP32`，100% 纯真实 68 维 + `#87` 队伍头像栏成员起动浮标，`31/39` 原生激活，`36/36` 黄金真机全通）；
    - `#2 BadgeMicroV4`（`29.21 MiB FP32`，`96×96` 含格缝双帧 + 严格数学色盲高通浮雕流，`30/39` 原生激活，未见纯真实黑白盘复色 `82.89%` [`+34.56%`]，`#87` 头像浮标 `99.99%`，`36/36` 黄金真机全通）；
    - `#3 EnemyIconUnifiedV4` v2（`37.61 MiB FP32`，`12`-槽 `2D+1D` 单模型合并原 V3 双模型，彻底净除 `1,040` 张脏负样本并补采 Round 2 实拍重训，`42/42` 零误报激活，`cal_neg_fp=0/365`，`multi3_rec=97.90%`，`72/72` 黄金真机全通）；
    - 纯 Mobile `PP-OCRv5` Phase 6B 端侧深度提速（神魔领域 CTC 先验 + 零分配复用缓冲 + 滚动波次拼接）。
  - **神魔「形状 + 次数」全链路升级与实战稳定性闭环**：启动页与战中悬浮抽屉 ③ 统一升级为 **「形状 + 次数 + 属性色」** 配置（十字 / L字 / T字 / 田字2×2 / 正方3×3 + 禁十字），C++20 求解器新增多组不重叠形状渐进引导（`2× 水 L 字限盾` 实盘 4 向稳定求解），OCR/图标/胶囊/逐盾判定全链路同步次数；修复全屏问号 + 起结有序按住转起点锚定与终点续滑；根治误报 `解冰封`/`避荆棘` 并将盘面自动策略胶囊双向同步至主浮动栏 Tag 区与解算结果卡片。
  - **神魔 141→128 项全量敌技逐项审校、引擎全覆盖补齐与存量语料挖掘闭环（`dev`）**：完成标定台 128 项无损官方图标与 99 项版面实貌重构 + 自动生成全量权威档案 [`docs/TOS_ENEMY_SKILL_DOSSIER.md`](./docs/TOS_ENEMY_SKILL_DOSSIER.md)（标定台 `/dossier` 可检索）；C++20 / JNI（`ruleInts[136]`）/ Android 全链路补齐冰封可移、炸弹非强必清、缩时/泥沼/音乐留底地形位、禁种族盾、属性起手盾、单属精确粒数、温律临界、7 种族拼图、精确次批连击与 12 地形编绘画笔；重建 43 类无损官方敌技图标库（36 活跃类 336 精灵 + `hard_neg_official_26/` 87 枚官方硬负 + 21 枚 3 类 7 种族监督）、修复 `verified_v4` 导出器 `team_bar_idx` 与真实 `48×64` `icon_digits` 切片；通过 `mine_stock_enemy_skill_corpus.py` 跳过仅裁条旧批次并挖掘入列 **`458`** 组纯净全屏 Stage-1 `RAW_SCENE` 待检样本（P1a 语料湖 `280` + P1b 精选全屏 `78` + P2 18 支历史 `.mp4` 重抽 `100`）；全仓 **`343`** 项自动化单测（`76` C++ + `210` JVM + `57` ML）与 `1,149` 项四语言词条 100% 通过。

---

## 快速安装、构建与测试

### 1. 直接安装预编译 APK

前往 [GitHub Releases](https://github.com/CloverKing/AutoDora-NEXT/releases) 下载最新正式版签名安装包（`AutoDora-NEXT-v1.0.0-release.apk`），安装后：
1. 在「概览 → 运行权限检查」依次授予 **悬浮窗**、**无障碍自动转珠** 与 **屏幕采集（选择「整个屏幕」）** 三项权限；
2. 若在 Android 13+ / HyperOS / One UI / ColorOS 遇到无障碍开关受限，按概览页「无障碍受限设置指引」点击「应用详情 → 右上角 `⋮` → 允许受限设置」后即可开启；
3. 后续版本可直接在 App 内「设置 → 关于与版本 → 检查更新 → 下载并安装」一键原地升级。

### 2. C++20 解盘引擎单元测试（76/76）

```powershell
powershell -ExecutionPolicy Bypass -File solver-core/run-tests.ps1
```

### 3. Android 全模块 JVM 单测（210/210）与 APK 构建

```powershell
# 运行全部模块单元测试并构建 Debug APK
powershell -ExecutionPolicy Bypass -File android/build-android.ps1 :core-model:test :core-capture:testDebugUnitTest :core-vision:testDebugUnitTest :core-touch:testDebugUnitTest :core-data:testDebugUnitTest :app:testDebugUnitTest :app:assembleDebug

# 构建签名 Release APK
powershell -ExecutionPolicy Bypass -File android/build-android.ps1 :app:assembleRelease --max-workers=1
```

### 4. PC 端权威库清洗、三游戏防回退门禁、标准素材摄取、存量语料挖掘与 ML 管线单测（57/57）

```powershell
ml\.venv\Scripts\python.exe -m unittest discover -s ml\tests -v

# 三游戏统一素材标准摄取管线（覆盖附件上传 / 手机拉取 / --download-url YouTube 等互联网下载三源；内置 5 档时长自适应两遍智能抽帧、跨游标题防火墙、纯净版面/头像栏/敌人区域/弹窗/UI 审计帧分流并入列两阶段标定台）
ml\.venv\Scripts\python.exe -u ml/tools/ingest_user_game_media.py --input "<video-or-screenshot>" --game tos|pad0|pad_classic --origin phone_pull|chat_attachment|youtube_download|web_download
ml\.venv\Scripts\python.exe -u ml/tools/ingest_user_game_media.py --download-url "<YouTube-or-web-URL>" --game tos|pad0|pad_classic --origin youtube_download

# 神魔存量语料湖与 18 支历史长视频挖掘（严格跳过仅裁条 legacy_tos_yt_longtail_1080p，输出 QA 拼图、重复 .mp4 只读报告与 Batch P3 缺口清单）
ml\.venv\Scripts\python.exe -u ml/tools/mine_stock_enemy_skill_corpus.py --dry-run --p1-budget 380

# 生成与校验 128 项神魔敌技权威档案（docs/TOS_ENEMY_SKILL_DOSSIER.md + 离线 HTML + JSON）
ml\.venv\Scripts\python.exe -u ml/tools/v3_annotator/build_enemy_skill_dossier.py --verify-symbols

# 构建三游戏独立黄金真机回归库（神魔 144 + P&D 0 42 + 经典 P&D 60 = 246 条）并执行 A/B 门禁体检
ml\.venv\Scripts\python.exe ml/tools/build_golden_regression_suites.py --game all
ml\.venv\Scripts\python.exe ml/tools/run_regression_gate.py --game all

# 启动 V3 四视图半自动标定与主动学习工作台 (http://127.0.0.1:7870)
powershell -ExecutionPolicy Bypass -File ml/start-annotator.ps1 -OpenBrowser
# 或直接双击运行 ml\start-annotator.bat

# 编译零泄漏 Phase 4 V3 神魔全栈训练集与审计报告 (只读读取 SQLite，与标定台并行不冲突)
ml\.venv\Scripts\python.exe ml/tools/build_phase4_v3_dataset.py

# P&D 0 专属高清素材采集、零泄漏数据集构建与 Pad0BoardNetV1 ONNX 训练导出
ml\.venv\Scripts\python.exe ml/tools/download_pad0_corpus.py
ml\.venv\Scripts\python.exe ml/tools/build_pad0_dataset.py
ml\.venv\Scripts\python.exe -m ml.train_pad0_board --epochs 40

# 经典 P&D 专属高清素材采集、多规格零泄漏数据集构建与 PadClassicBoardNetV1 ONNX 训练导出
ml\.venv\Scripts\python.exe ml/tools/download_pad_classic_corpus.py
ml\.venv\Scripts\python.exe ml/tools/build_pad_classic_dataset.py
ml\.venv\Scripts\python.exe -m ml.train_pad_classic_board --epochs 40
```
