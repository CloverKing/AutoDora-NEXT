# AutoDora-NEXT Phase 4 V3 全栈模型扩参与训练语料评估方案

> **设计优先级准则**：**① 最佳端侧识别成功率（第一优先）** > **② 端侧实时算力与延迟边界（第二优先）** > **③ APK 体积不设硬约束（脱敏）**  
> **硬件参考基线**：主力真机 **小米 15（`SM8750` 骁龙 8 Elite · 8 核 Oryon · 16 GB RAM）** + 兼顾主流中高阶 Android 机型（骁龙 7+ Gen 2 / 8 Gen 2 / 天玑 8200+）。

---

## 一、全栈盘点：App 现存全部 5 颗模型摸底与端侧算力账本

### 1.1 现行 `v0.9.2` 内置的全部 5 颗神经网络模型现状

当前签名包 `AutoDora-NEXT-v0.9.2-release.apk` 总体积为 **`231.14 MB`**，其中 [`android/app/src/main/assets/`](../android/app/src/main/assets) 共打包了 **5 颗模型**（合计 `6.35M` 参数，`24.61 MB`，仅占 APK 体积的 `10.6%`）：

| 序号 | 现存模型资产 | 引擎与架构 | 当前参数量 | 当前体积 | 真实运行状态与职责诊断 |
| :-: | :--- | :--- | :---: | :---: | :--- |
| **#1** | [`board_master_v2.onnx`](../android/app/src/main/assets/models/board_master_v2.onnx) | ONNX · `BoardMasterGridNetV2` | `0.54M` (`536K`) | `2.08 MB` | **主力运行中**：双帧全盘面（`6×5 / 6×8`）珠色、种族、异常、地形识别；受限于 `128` 维窄瓶颈与 `/8` 池化，小种族章与跨格地形召回受限。 |
| **#2** | [`enemy_icon_v1.onnx`](../android/app/src/main/assets/models/enemy_icon_v1.onnx) | ONNX · `EnemyIconNetV2` | `0.45M` (`449K`) | `1.74 MB` | **主力运行中**：战中敌方状态图标定位分类；受限于 `256×160` `/8` 低分辨率与每类单峰值 `amax`，微型图标细节与同波多怪同类图标易漏检。 |
| **#3** | [`orb_multihead_v1.tflite`](../android/app/src/main/assets/models/orb_multihead_v1.tflite) | LiteRT · `AutoDoraOrbNetV1` | `0.08M` (`84K`) | `0.33 MB` | **已休眠闲置**：见 [`HybridBoardRecognizer.kt`](../android/core-vision/src/main/kotlin/com/autodora/next/vision/HybridBoardRecognizer.kt)，只要 `#1` 正常加载，`#3` 全程不执行，却额外拖累一整套 `tensorflow-lite` C++ 动态库。 |
| **#4** | [`ch_PP-OCRv5_det_mobile.onnx`](../android/app/src/main/assets/ocr/ch_PP-OCRv5_det_mobile.onnx) | ONNX · `PP-OCRv5 Mobile Det` | `1.17M` | `4.60 MB` | **主力运行中**：弹窗文字行检测；当前限制长边 `960px`，在超长「关卡资讯」密集排版时偶发相邻行粘连或漏框。 |
| **#5** | [`ch_PP-OCRv5_rec_mobile.onnx`](../android/app/src/main/assets/ocr/ch_PP-OCRv5_rec_mobile.onnx) | ONNX · `PP-OCRv5 Mobile Rec` | `4.11M` | `15.86 MB` | **主力超负荷兼职**：① 识别弹窗繁体敌技正文（对暗灰字与繁体形近字偶有误读）；② 被迫兼职读战中 `16×16 px` 描边像素艺术数字（`≥5 / NUM 17`），域不匹配。 |

### 1.2 V3 全栈模型重构总览（`6.35M` → `~37.85M` 参数 · 统一纯 ONNX 引擎）

围绕「准确率第一、端侧算力第二」，V3 将全 App 5 颗模型重构为 **职责完全正交、无历史冗余、统一由 `ONNX Runtime + XNNPACK FP16` 加速的 6 颗专精模型/子模块体系**（退役闲置 `.tflite` 并移除冗余 `LiteRT` 原生库）：

| 功能域 | 现行 `v0.9.2` (`6.35M`) | **V3 全栈扩参方案 (`~37.85M`)** | V3 体积 (FP16) | 升级核心收益 |
| :--- | :--- | :--- | :---: | :--- |
| **1. 全盘面多模态主干** | `BoardMasterV2` (`0.54M`) | **`BoardMasterGridNetV3` (`10.11M`, 18.8×)** | `19.3 MB` | 9通道闪烁差分 + 跨格拼图/燃烧接缝流 + 4层全局 Grid Transformer |
| **2. 角标高清显微复核**<br/>*(替代原 `#3` 闲置 `.tflite`)* | `orb_multihead_v1.tflite` (`0.08M` 闲置) | **`BadgeMicroNet` (`1.50M` ONNX · 新增)**<br/>*(同时退役 `.tflite` 与 LiteRT 库)* | `2.9 MB` | 直接裁剪手机 `1080p` 原图未缩放 `48×48` 角标区，二次显微复核 7 大种族章与四角漩涡 |
| **3. 战中敌技多实例检测** | `EnemyIconNetV2` (`0.45M`) | **`EnemyIconNetV3` (`3.27M`, 7.3×)** | `6.2 MB` | `448×256` `/4` BiFPN（小图标面积放大 `12.3×`）+ Top-8 多怪多实例 + 12维复合属性头 |
| **4. 战中图标专属读数**<br/>*(从通用汉字 OCR 剥离)* | 借调 `#5` 印刷体汉字 OCR 硬读 | **`IconDigitRoIHead` (`0.80M` ONNX · 新增)** | `1.6 MB` | 专职识别游戏描边艺术数字 `0..30` 与比较符 `≥ / = / ≤`，准确率从 `~75%` 拉升至 `99%+` |
| **5. 弹窗文本框检测 (`Det`)** | `PP-OCRv5_det_mobile` (`1.17M`, `960px`) | **`PP-OCRv5_det_mobile` 高清精调版 (`1.17M`, `1280px`)** | `4.6 MB` | 规避 `84MB` Server Det 的 `1.2s` 算力灾难，提清至 `1280px` + 暗色弹窗微调，行召回近 `100%` |
| **6. 弹窗繁体字识别 (`Rec`)** | `PP-OCRv5_rec_mobile` (`4.11M`) | **升级官方 `PP-OCRv5_server_rec` (`~21.0M`, 5.1×)** | `40.5 MB` | 服务器级 SVTR 大模型，彻底攻克生僻繁体字、形近字（`首消/直消`、`木/水`）与暗灰无视字 |
| **全栈总计** | **`6.35M` 参数 (`24.6 MB`)** | **`~37.85M` 参数（总容量提升 `6.0×`）** | **`~75.1 MB`** | **全链路统一 ONNX + XNNPACK 4T FP16，卸载冗余 LiteRT 动态库省回 `~15 MB`** |

- **端侧算力核心定律：参数量 ≠ 推理延迟，真正决定端侧延迟的是「高分辨率层通道数 (`H × W × C²`)」、「触发频率」与「硬件执行提供器 (`Execution Provider`)」**。  
  审计当前 [`BoardMasterOnnxClassifier.kt`](../android/core-vision/src/main/kotlin/com/autodora/next/vision/BoardMasterOnnxClassifier.kt)、[`EnemyIconOnnxClassifier.kt`](../android/core-vision/src/main/kotlin/com/autodora/next/vision/EnemyIconOnnxClassifier.kt) 与 [`PaddleOcrOnnxEngine.kt`](../android/core-vision/src/main/kotlin/com/autodora/next/vision/PaddleOcrOnnxEngine.kt) 可见，当前全部锁死在 **2 线程纯 CPU**，尚未开启 `ONNX Runtime Mobile` 内置的 **ARMv8.2/v9 FP16 `XNNPACK` 4 大核加速委托**（零驱动碎片化、动态尺寸零重编译、实测提速 **`2.8× ~ 4.0×`**）。

### 1.3 全场景端侧延迟实测与推演预算表

| 触发时机与频率 | 涉及的 V3 模型链路 | 允许延迟上限 | 桌面 ORT 4T 纯 CPU 实测 | **小米 15 (`SM8750`) XNNPACK FP16** | **中阶机 (7+ Gen 2 / 8200) XNNPACK FP16** |
| :--- | :--- | :---: | :---: | :---: | :---: |
| **点「算/行」单次识盘 (`6×5`)** | `BoardMasterV3 (10.11M)` + 疑似格 `BadgeMicroNet (1.5M)` | `≤ 35 ms` | `35.8 ms` | **`~11 – 15 ms`** | **`~20 – 27 ms`** |
| **违建扩版单次识盘 (`6×8`)** | `BoardMasterV3 (10.11M)` + `BadgeMicroNet (1.5M)` | `≤ 50 ms` | `55.5 ms` | **`~16 – 22 ms`** | **`~30 – 40 ms`** |
| **按住重算 (`Hold-and-Replan`)** | `BoardMasterV3 (10.11M)`（总预算 `400ms`） | `≤ 25 ms` | `33.5 ms` | **`~9 – 13 ms`** | **`~18 – 24 ms`** |
| **后台静止敌技扫描 (`1.8s`/次)** | `EnemyIconV3 (3.27M)` + 命中框 `IconDigitRoIHead (0.8M)` | `≤ 40 ms` | `25.4 ms` | **`~7 – 11 ms`** | **`~14 – 19 ms`** |
| **战中长按敌技弹窗 *(单次按需)*** | `PP-OCRv5_det (1280px)` + `PP-OCRv5_server_rec (4~8行)` | `≤ 300 ms` | `~260 ms` | **`~120 – 185 ms`** | **`~230 – 310 ms`** |
| **战前关卡资讯弹窗 *(进关一次)*** | `PP-OCRv5_det (1280px)` + `PP-OCRv5_server_rec (15~25行)` | `≤ 800 ms` | `~620 ms` | **`~280 – 420 ms`** | **`~520 – 680 ms`** |

---

## 二、盘面双模型协同扩参：`BoardMasterGridNetV3` (`10.11M`) + `BadgeMicroNet` (`1.50M`)

### 2.1 现行 `V2` (`536K`) 的四大瓶颈与 `#3` `.tflite` 的替代逻辑

1. **过早 `/8` 下采样压碎右上角种族圆章**：`V2` 连续 3 次 `stride=2` 将 `64×64` 压至 `8×8` 后混入单一 `128` 维向量，右上角 `14×14 px` 精细种族徽章被珠心强光淹没（`GOD` 召回仅 `45.2%`、`BEAST 46.0%`、`MACHINA 54.4%`）。
2. **缺乏跨格接缝感受野**：拼图金框 (`PUZZLE`)、燃烧横行 (`BURNING_TILE`)、灼热 (`SCORCHING_TILE`) 与碎裂 (`SHATTERED`) 位于格间交界处，导致 `V2` 中 `7/8` 类地形被迫以 `threshold=1.01` 熔断。
3. **缺少显式跨帧差分流**：电击弱电弧、流光呼吸、漩涡旋转的 `|FrameA - FrameB|` 信号未显式提取。
4. **为什么不直接扩参 `#3 orb_multihead_v1.tflite`，而是改建 `BadgeMicroNet`？**
   - `orb_multihead_v1` 是单帧孤立 `64×64` 切块模型，与 `BoardMaster` 功能 100% 重复且已被架空；
   - 真正的物理极限在于：**整盘缩放到 `384×320` 时，手机原图每格约 `168×168 px` 被缩小了 `2.6` 倍**！右上角种族圆章在原图上有清晰的 `44×44 px` 翅膀/齿轮/兽爪纹理，缩到 `64×64` 格内只剩 `15×15 px`。因此新建一颗专吃 **手机 `1080p` 未缩放原图角标切片 (`48×48`)** 的 **`BadgeMicroNet` (`1.50M` ONNX)** 做二次显微复核，才是对症下药的升级路径。

### 2.2 `BoardMasterGridNetV3` + `BadgeMicroNet` 协同架构图

```mermaid
flowchart TD
    In["双帧对齐输入: FrameA + FrameB (rows*64 × cols*64)"] --> Diff["9通道时序增强入口: [RGB_a, RGB_b, 2.0*|RGB_a - RGB_b|]"]
    Diff --> S1["Stage 1 (/2 · 48ch) -> Stage 2 (/4 · 96ch · 16×16/格)"]
    S1 --> QBranch["流 A · 4×4 象限保真流 (768d)<br/>独立切片右上象限 q_top_right (192d)"]
    S1 --> SeamBranch["流 B · 5×5 跨格接缝流 (128d)<br/>跨越相邻格边界提取拼图金线/燃烧连框/碎裂裂纹"]
    S1 --> S3["Stage 3 (/8 · 256ch · k=5 MBConv×3 + 高通浮雕旁路)"]
    S3 --> CoreBranch["流 C · 珠体与黑白浮雕核心流 (256d)"]
    QBranch --> Fuse["多尺度融合投影 (1152d -> 384d + 动态 2D 相对位置编码)"]
    SeamBranch --> Fuse
    CoreBranch --> Fuse
    Fuse --> Ctx["4层 8头 2D Grid Transformer (d=384, FFN=1536)<br/>全盘 30/48 格联合校准暗化/结界偏色/黑白珠对比度"]
    Ctx --> Heads["解耦双层 MLP 多头输出 (元素/强化/种族初筛/17异常 ASL/8跨格地形)"]
    Heads -->|"对种族/四角印记置信度 ∈ [0.20..0.90] 的候选格"| Micro["BadgeMicroNet (1.50M ONNX)<br/>回原图 1080p 裁剪未压缩 48×48 角标区做高倍显微终审!"]
```

- **主干职责 (`BoardMasterGridNetV3`, `10.11M`)**：单次推理输出全盘 `30/48` 格完整 47 维预测；内置可学习高通浮雕旁路将单模型黑白珠准确率从 `53.3%` 拉升至 **`98%+`**，`5×5` 跨格接缝流彻底打通拼图盾与地形框识别，`ASL` 非对称损失释放长尾异常召回。
- **显微复核职责 (`BadgeMicroNet`, `1.50M`)**：仅当某格存在种族章或起结漩涡嫌疑（或当前波次开启种族盾/起结盾先验）时，直接从 `DirectBitmapVisionFrame` 原生分辨率帧切出右上角/四角 `48×48` 高清块送入复核，将 **神/兽/机械/妖精等精细徽章召回率与精确率推向 `96% ~ 99%+`**，同时卸载冗余的 `.tflite` 引擎。

---

## 三、战中敌技图标与专属读数：`EnemyIconNetV3` (`3.27M`) + `IconDigitRoIHead` (`0.80M`)

### 3.1 彻底解决「小图标糊、多怪漏检、像素数字读不准」三大顽疾

```mermaid
flowchart LR
    Strip["高清顶栏输入: 448×256 RGB<br/>(盒式抗混叠 + 悬浮栏自遮罩)"] --> Backbone["4阶多尺度主干 (MBConv)<br/>/2(40) -> /4(80) -> /8(176) -> /16(320)"]
    Backbone --> BiFPN["BiFPN 双向汇聚至 /4 高清网格<br/>[B, 128ch, 64, 112] (微型图标特征面积扩大 12.3×)"]
    BiFPN --> ClsHead["42类高斯热力图 + 图内 3×3 MaxPool NMS<br/>原生输出全屏 Top-8 独立图标实例!"]
    BiFPN --> AttrHead["每实例 12维复合属性头<br/>6位元素掩码 + 严格位 + 强化位 + 数字位 + 回归框(dx,dy,w,h)"]
    ClsHead --> CheckDigit{"has_digit == 1 ?"}
    AttrHead --> CheckDigit
    CheckDigit -->|"是 (如 ≥5 COM / ≤6 / NUM 17 / 步数)"| DigitNet["IconDigitRoIHead (0.80M ONNX)<br/>回原图裁 32×48 高清角标 -> 专职分类 0..30 + 比较符(≥/=/≤)"]
    CheckDigit -->|"否"| Emit["直接组装完整复合解盾芯片 (如 严格强化拼图·水 / 首消全清:水光暗)"]
    DigitNet --> Emit
```

1. **`EnemyIconNetV3` (`3.27M`) 四大核心进化**：
   - **`448×256` 高清输入 + `/4` BiFPN (`112×64`)**：多怪并排微型图标在特征图上从 `1.1×0.9` 格扩大至 **`4.0×3.5` 格**，五属小圆点、腐蚀纹路、十字/十之诅咒细节清晰可辨，同时借 `/16` 层全局视野保持怪物立绘 **0 误报**。
   - **ONNX 图内 `3×3 MaxPool` Top-8 多实例输出**：废除每类单一 `amax`，同波 3~4 只小怪挂「全消水 + 全消光 + 全消暗」或双「连击盾」一次全检出。
   - **每实例 12 维复合属性头**：端到端同步输出 `elem_mask[6]` + `is_strict` + `is_enchanted` + `has_digit` + 精确边界框，终结“复合盾只识别出一半”的问题。
   - **`42` 类精细词表**：拆分 `全版消除` vs `首消全某属`、`十字盾` vs `十之诅咒禁十字`，新增 `正方 3×3`、`符石加护留底≥1`、`单属限消≤N粒`。
2. **`IconDigitRoIHead` (`0.80M` ONNX · 专职角标读数模型)**：
   - 取代原先借用 `15.8MB` 通用印刷体汉字 OCR 硬猜 `16px` 描边艺术数字的做法；
   - 输入为原图高清裁剪的 `32×48` 图标数字区，直接输出 **双头离散分类：`value_class ∈ [0..30]` + `op_class ∈ [≥, =, ≤, NONE]`**，推理耗时仅 **`~1.2 ms`**，目标读数准确率 **`≥ 99%`**。

---

## 四、离线弹窗 OCR 双模型差异化扩参方案（`#4 Det` 提清精调 + `#5 Rec` 升 `21M` Server 版）

- **为什么 OCR 的 `#5 Rec` 强烈推荐直接上 `21M` Server 大模型，而 `#4 Det` 不盲目换 `84MB` Server 大模型？**
  - **`Det`（检测）跑在整屏大图 (`960×640`) 上**：官方 `PP-OCRv5_server_det`（ResNet50-vd + DBNet++，`~22M` 参数 / `84 MB`）单帧计算量高达 **`75 ~ 110 GFLOPs`**（是 `mobile_det` 的 `18` 倍），在手机端扫一次「关卡资讯」整屏会卡顿 **`800 ~ 1,500 ms`**，而神魔弹窗全是规整水平排版的矩形文字行。
  - **`Rec`（识别）只在打开弹窗时按单行窄条 (`48×320`) 运行**：换上 **`21M` 参数的满血 `PP-OCRv5_server_rec`（FP16 约 `40.5 MB`）**，开启 `XNNPACK FP16` 后读完整个长按敌技弹窗（4~8 行）在小米 15 上仅需 **`~90 – 160 ms`**，算力无感且能直接解决繁体错别字与暗灰字漏识。

### 4.1 `#4` 文本框检测升级方案：`PP-OCRv5_det_mobile` 高清输入 (`1280px`) + 暗箱行距精调
- 将 [`PaddleOcrOnnxEngine.kt`](../android/core-vision/src/main/kotlin/com/autodora/next/vision/PaddleOcrOnnxEngine.kt) 的 `DET_MAX_SIDE` 从 `960` 提升至 **`1280`**（消除多波次关卡资讯弹窗小字行距压缩粘连），调优 DBNet `box_thresh / unclip_ratio` 并开启 `XNNPACK 4T`（单次检测仅 `~45 ms`）；若极端多阶段弹窗仍有粘连，可用本地采集的 `100+` 张真实神魔弹窗对 `mobile_det` 做轻量领域微调。

### 4.2 `#5` 繁体文字识别升级方案：引入 `PP-OCRv5_server_rec` FP16 (`~21.0M` 参数)
- 将 `ch_PP-OCRv5_rec_mobile.onnx` (`4.11M`) 升级为官方同代满血版 **`ch_PP-OCRv5_server_rec_fp16.onnx`（约 `21.0M` 参数，`~40.5 MB`，共享同一套 `18,383` 字表，零后处理改动即插即用）**，大幅提升复杂繁体笔划、形近关键机制词（`首消` vs `直消`、`水` vs `木`）以及已被队长无视的低对比度暗灰字技能行（`p92 ≈ 102`）的首字准确率。

---

## 五、训练语料全面盘点：是否还需要补充素材？（全栈 6 模块定量评估）

**总体结论：不需要再盲目泛爬常规关卡视频，但必须执行「1 项本地 `1,875` 组存量金矿激活 + 4 项高精度短板定向补齐」。**

### 5.1 零下载成本即可直接激活的本地存量金矿

1. **盘面与种族存量金矿（`youtube_broad_corpus_v1` 已在本地磁盘待命）**：
   - 包含 **`1,737` 组 `6×5` 静止双帧对 + `138` 组 `6×8` 违建双帧对 + `1,737` 条真实顶栏 + `62` 张暗色弹窗**（含兽族 `158` 盘、机械族 `144` 盘、神/妖/魔/龙 `323` 盘、黑白/问号/浮标 `158` 盘、地形覆盖 `145` 盘、灾厄/月挑战 `461` 盘）。
   - 半自动标注激活后，盘面库直接从 `1,128` 盘跃升 **`2.66×` 至 `3,003` 盘（`92,000+` 格，真实闪烁双帧扩大 `22.6×`）**，并同步切出上万枚真实角标供 **`BadgeMicroNet`** 训练。
2. **弹窗 OCR 评测与校准金矿**：
   - 本地已有 `enemy_popups_live (23 张)` + `youtube_broad_corpus_v1 (62 张)` + 真机录像弹窗 + `enemy_text_bench (380 条权威用例)`，可直接用于 `PP-OCRv5_server_rec` 与 `1280px Det` 的端到端对标，**OCR 模块无需额外下载外部训练素材**。

### 5.2 必须定向补齐的「四大精准数据缺口」

| 缺口编号 | 服务模型 | 缺口内容 | 当前存量 | 补充方案与目标规模 |
| :---: | :--- | :--- | :---: | :--- |
| **缺口 A（最高优）** | `BoardMasterV3`<br/>`BadgeMicroNet`<br/>`EnemyIconV3` | **真机零压缩原生采集包** (`device_exports`) | **`0` 张** | 从真机导出日常累积的 `AutoDora_TrainingData_*.zip` 无损 `WebP` 原图（`100 ~ 300` 组实盘 + 顶栏 + 弹窗），消除 YouTube `YUV420` 压缩伪影，作为 `BadgeMicroNet` 原图 `48×48` 显微模型的黄金真值。 |
| **缺口 B（核心突破）** | `EnemyIconV3`<br/>`IconDigitRoIHead` | **战中真实敌技图标与数字角标实框标注** | **`0` 张真实正样本** | **免新下载**：从本地已有 **`2,591` 条真实顶栏 + 真机视频** 中筛出 **`600 ~ 800` 条含图标顶栏** 标注真实边界框、属性修饰位与角标数字真值，按「60% 真实战中框 + 40% 官方精灵合成」混合训练。 |
| **缺口 C（长尾清零）** | `BoardMasterV3` | **10 项极稀疏盘面异常与跨格地形** | 单类 `< 65` 格 | 定向补采 **`25 ~ 35` 部特定机制高清视频**，补齐 `STORM (8格)`、`THORN (14格)`、`FROZEN (20格)`、`BURNING_TILE (21格)`、`SHATTERED (23格)`、`PUZZLE (27格)`、`PETRIFIED (41格)`、`BLOODBATH (42格)`、`BLACK_HOLE (44格)` 及高亮光/水珠 `GOD` 神族章至每类 `≥ 250` 格。 |
| **缺口 D（词表闭环）** | `EnemyIconV3`<br/>`IconDigitRoIHead` | **6 项缺失新版官方敌技源图标 + 描边数字合成器** | `0 ~ 3` 枚源图 | ① 从维基/百科补抠 `强化突破 / 田字2×2 / 首消数字盾 / 正方3×3 / 十之诅咒 / 符石加护` 源图标；<br/>② 构建神魔游戏字体描边阴影数字生成器（`0..30` × `≥/=/≤`），与缺口 B 真实角标切片联合训练 `IconDigitRoIHead`。 |

---

## 六、V3 全栈五步落地执行路线图

1. **Phase V3-1 — 全栈语料工程**：拉取真机无损导出包（缺口 A）+ 激活本地 `1,875` 组广谱双帧盘面并切取原图 `48×48` 角标库 + 标注 `600~800` 条真实战中敌技顶栏与数字角标（缺口 B）+ 补采 `~30` 部极稀疏机制视频与 `6` 类缺失源图标（缺口 C & D）。
2. **Phase V3-2 — 端侧加速底座与 OCR 升级**：全引擎解锁 **ORT `XNNPACK FP16 (4大核)`** 加速委托并退役冗余 `.tflite` / `LiteRT`；升级 `#5` 至 **`PP-OCRv5_server_rec` FP16 (`~21M`)** + `#4` 提清至 **`1280px`** 并完成弹窗基准实测。
3. **Phase V3-3 — 训练 `EnemyIconV3` + `IconDigitRoIHead`**：训练导出 `EnemyIconNetV3 (3.27M)` 与 `IconDigitRoIHead (0.80M)`，目标激活 `38+/42` 类、宏 F1 `≥ 0.88`、图标读数 `≥ 99%`、盲测 0 误报。
4. **Phase V3-4 — 训练 `BoardMasterV3` + `BadgeMicroNet`**：训练导出 `BoardMasterGridNetV3 (10.11M)` 与原图角标显微模型 `BadgeMicroNet (1.50M)`，目标 6色净准确率 `≥ 99%`、单模型黑白珠 `≥ 98%`、8类种族宏召回 `≥ 94%`。
5. **Phase V3-5 — 全链路联调与真机回归**：全模型 FP16 打包集成，通过全套自动化单测与真机盲测后合入发版。
