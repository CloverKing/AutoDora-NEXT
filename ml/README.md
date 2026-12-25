# AutoDora-NEXT 端侧纯 `FP32` 全栈 ONNX 视觉训练管线（`ml/`）

> **统一训练命令与日志输出规范**：三游戏全部主力训练脚本已接入统一日志器 [`ml/train_logger.py`](./train_logger.py)（同步输出终端、`train.log`、历史归档 `logs/<run_id>.log`、`metrics.csv`、`events.jsonl`）。完整命令总表、9 大事件格式与全指标词典详见 **[`docs/TRAINING_LOG_SPEC.md`](../docs/TRAINING_LOG_SPEC.md)**；神魔 `#1 BoardMasterV4` 与 `#2 BadgeMicroV4` 纯真实双基座未来补齐素材后的 **6 步完整重训 SOP 与 8 项预留缺口槽位状态表**详见 **[`docs/TOS_V4_FULL_RETRAIN_PLAYBOOK.md`](../docs/TOS_V4_FULL_RETRAIN_PLAYBOOK.md)**。

本目录实现了三游戏隔离、纯 `FP32` ONNX（`ORT NEON 4T` + 零堆内存 `MappedByteBuffer mmap`）与 **两级多 LoRA** 视觉训练、纯游戏屏语料湖清洗、主动审校标定与强制黄金门禁流水线。当前生产端已全面升级整合为 **5 颗主力视觉模型（`149.23 MiB`）+ 2 颗纯 Mobile 离线 OCR 模型（`20.46 MiB`），全栈 7 颗纯 `FP32` 模型合计仅 `169.69 MiB`（较旧 V3+Server 栈 `370.80 MiB` 净瘦身 `-201.11 MiB` / `-54.2%`）**：
- **神魔之塔 (`tos` · 3 颗全员 V4 主模型，合计 `134.23 MiB`)**：① **100% 纯真实 68 维 + `#87` 队伍头像栏成员起动浮标统一盘面主干 `#1 BoardMasterV4`**（`board_master_v4.onnx`, `17.64M` 参数 / `67.41 MiB FP32`，一键退役旧 `V3-XL` `95.46 MiB` + `V2-Real` `2.08 MiB` 净减 `-30.13 MiB`，`0` 合成贴图训练，激活 `31/39` 类含加护/音乐/结界/红绿灯/暗化血，`36/36` 黄金真机全通，小米 15 全版暗化血 `30/30` 属性 + `30/30` 化血检出 `0` 误报）；② **100% 纯真实异构 `96×96` 双帧 `1.20×` 含格缝全状态显微专家 + `#87` 盘外头像浮标 `#2 BadgeMicroV4`**（`badge_micro_v4.onnx`, `7.64M` 参数 / `29.21 MiB FP32`，退役旧合成 `badge_micro_v3.onnx`，零 Transformer 偏置 + 严格色盲高通浮雕流使未见纯真实黑白盘复色跃升至 **`82.89%`**，原生激活 **`30/39`** 类含 **`8/8`** 地形全亮，`#87` 头像浮标 `0/27,917` 零误报，桌面 4T `b4=33.0ms / b6=53.5ms`，`36/36` 黄金真机全通）；③ 战中 43 类多敌人一体检测/读数/种族融合模型 **`#3 EnemyIconUnifiedV4`（v2 清洗重训版 + 第 43 类 `ICON_VOID_MARK` 虛之印記扩展）**（`enemy_icon_v4.onnx`, `9.79M` 参数 / `37.61 MiB FP32`，退役旧 `V3` + `IconDigit` 净减 `-14.92 MiB`，当前正式资产 `42/42` 零误报 `0/365`、`cls43=97.02%`、`elem6=98.07%`、`digit=98.04%`、`race7=100%`、`multi3_rec=97.90%`、`72/72` 黄金全通，训练/标定/端侧推理已原生升级 43 类支持 `ICON_VOID_MARK`）；
- **《智龙迷城 0》(`pad0`)** 与 **经典《智龙迷城》(`pad_classic`)**：各自独立部署 **`Pad0BoardNetV1`**（`7.50 MiB`, `42/42` 黄金全通）与 **`PadClassicBoardNetV1`**（`7.50 MiB`, `60/60` 黄金全通）；
- **离线敌技 OCR（`assets/ocr/` · Phase 6B 纯 Mobile 满速栈 `20.46 MiB`）**：常驻 `ch_PP-OCRv5_det_mobile.onnx`（`4.60 MiB`）+ `ch_PP-OCRv5_rec_mobile.onnx`（`15.86 MiB`），采用原生 BGR + 等比右零填充（`REC_MAX_W=1024`）+ 低分紧框自适应留白 + 宽度分桶批推理（`maxBatch=6`）+ `1,099` 词表 CTC 先验（`0.70`）+ 纯日语新字体繁化；经 [`ml/tools/benchmark_tos_ocr_phase6b.py`](./tools/benchmark_tos_ocr_phase6b.py) 104 张实机与多分辨率弹窗压测验证 **`64/64 = 100%`** 实机标题真值、**`27/27`** 规则解析等价且提速 **`4×–8×`** 后正式退役 `ch_PP-OCRv5_rec_server.onnx`（再省 `-80.66 MiB`；`det_server` 已于 Phase 6A 退役 `-84.04 MiB`）。

## 1. 训练与导出流水线

### Step 1：半自动抽帧切珠（`ml/tools/extract_tos_dataset.py`）

基于 `yt-dlp` + `ffmpeg` + 自动 `6×5` 战斗盘面定位，支持竖屏录屏与 16:9 YouTube 视频去侧栏定位、去重与 `64×64` 切片导出（全部第三方原始媒体统一保存于被 `.gitignore` 忽略的 `backups/user_training_media/`）：

```powershell
ml\.venv\Scripts\python.exe ml/tools/extract_tos_dataset.py --url "https://www.youtube.com/watch?v=XXXX" --tag clip_tag --fps 0.5
ml\.venv\Scripts\python.exe ml/tools/extract_tos_dataset.py --input path/to/recording.mp4 --tag local_clip
```

### Step 2：多头数据集构建（`ml/tools/build_phase4_dataset.py`）

从本地整理标注媒体与 `is_rune = 0` 硬负样本弹窗构建按视频/盘面严格隔离分组的训练与验证集（输出至 `.gitignore` 忽略的 `ml/datasets/phase4_v1/{train,val}.npz`）：
- 当前 `phase4_v1` 规模：**`6,486` 格样本**（跨 `146` 个独立盘面/视频组：`train = 4,979`、`val = 1,507`），带局部标签掩码与 `qa_label_check.jpg` 坐标可视化校验。

### Step 3：RTX 4050 GPU 训练（`ml/train_orb_cnn.py`）

```powershell
ml\.venv\Scripts\python.exe -m ml.train_orb_cnn
```
- **架构 (`ml/model_arch.py`)**：`AutoDoraOrbNetV1`（`84,191` 参数，深度可分离卷积 + 双分支全局池化 & 2×2 空间分支，适配四角旋涡与右上角种族徽章）。
- **增强策略**：逆频率 `WeightedRandomSampler`、`±3px` 边框抖动、暗化遮罩滤镜与 `12%` 合成灰度黑白珠增强。
- **验证集实测指标（`ml/runs/phase4_v1/eval_report.json`）**：
  - `is_rune_acc = 0.9628`（有效符石与非战斗弹窗分离）
  - `element_acc = 0.9271` | `clean_6color_element_acc = 0.9626`
  - `variant_acc = 0.8646`（普通 / 强化 `+` / 弱化 `-`）
  - `race_acc = 0.8682`（`HUMAN recall = 1.000`，`NONE recall = 0.934`）

### Step 4：BN 折叠直出 FP32 LiteRT 与近零误报阈值校准（`ml/export_litert.py`）

```powershell
ml\.venv\Scripts\python.exe -m ml.export_litert
```
- **直接 Keras → TFLite FP32 导出**（绕过 TF 2.21 FP16 转换 `NaN` 缺陷）：生成 `340.4 KB` (`348,548 B`) 的 `orb_multihead_v1.tflite`，并以未压缩模式（`compress_type = 0`）打包进 APK `assets/models/`。
- **PyTorch vs LiteRT 数值一致性与桌面 4 线程 CPU 实测耗时**：
  - `6×5` (`batch = 30`)：`max_abs_diff = 1e-6`，`2.07 ms`
  - `6×8` (`batch = 48`)：`max_abs_diff = 1e-6`，`3.91 ms`
- **近零误报生产级阈值校准**：在 `val.npz` 上对 `[0.65..0.99]` 扫描，仅采纳满足 `FP == 0` 或 `(TP >= 5 && FP <= 1 && precision >= 0.94)` 的阈值，其余高噪声/低样本类别自动设为 **`0.98` 安全兜底（fail-safe）** 由规则 CV 主导，写入 `model_meta.json`：
  - `BOMB` (`th=0.93`, `P=1.00`, `R=0.9333`, `FP=0`)、`BLOOD_THORN` (`th=0.97`, `P=1.00`, `R=0.50`, `FP=0`)、`MAGIC_ORB` (`th=0.65`, `P=1.00`, `R=0.2857`, `FP=0`)、`BURNING_TILE` (`th=0.65`, `P=1.00`, `R=1.00`, `FP=0`)、`SCORCHING_TILE` (`th=0.65`, `P=1.00`, `R=0.05`, `FP=0`)。

## 2. 47 维多头输出 Schema（`ml/schema.py` ↔ `HybridFusionPolicy.kt`）

- **输入**：`[Cols × Rows, 64, 64, 3]` Float32 RGB（`[0, 1]` 归一化，支持 `6×5` 与 `6×8` 动态 batch）。
- **输出（47 维拼接向量）**：
  1. `head_is_rune` `[0]` (1, Sigmoid)：是否有效符石格
  2. `head_element` `[1..9]` (9, Softmax)：对齐 `Element(0..8)`（水/火/木/光/暗/心/问号 `?`/未知/墙）
  3. `head_variant` `[10..13]` (4, Softmax)：对齐 `Variant(0..3)`（普通/强化 `+`/弱化 `-`/未知）
  4. `head_race` `[14..21]` (8, Softmax)：无种族 / 神 / 魔 / 人 / 兽 / 龙 / 妖精 / 机械
  5. `head_hazards` `[22..38]` (17, Sigmoid 多标签)：17 类核心异常/锁定/刺血/炸弹等位
  6. `head_tile_overlay` `[39..46]` (8, Sigmoid 多标签)：拼图 / 暴风 / 碎裂 / 燃烧 / 灼热 / 血浴 / 黑洞 / 红绿灯

## 3. 端侧无上限双轨采集飞轮、PP-OCRv5 ONNX 离线识字与合规规范（`v0.5.1–v0.6.0`）

- **App 端侧双轨采集导出格式**：`v0.5.1` 已上线 `TrainingDataRepository` + `Room AutoDoraDatabase v2`，在日常游玩时无上限收集两类高价值样本并一键打包导出 `AutoDora_TrainingData_<ts>.zip`（含根目录 `manifest.json`、`enemy_skills_master.json`、`boards/*_{a,b}.webp`、`viewports/*_upper.webp`、`enemy_popups/*_full.webp` 与 `meta/*.json` 含 P0 人工编排纠错 diff）；导出的 ZIP 可直接解压归档至 `backups/phase4_v2_inbox/device_exports/` 对接下一代 `BoardMasterGridNet` 与 `EnemyPopupParser` 训练。
- **纯离线满血 `PP-OCRv5_server`（`FP32`）推理资产（`Phase 4 V3 Step 3`）**：`android/app/src/main/assets/ocr/` 升级集成服务器级 `ch_PP-OCRv5_det_server.onnx` (`88,118,768 B`)、`ch_PP-OCRv5_rec_server.onnx` (`84,577,022 B`) 与 `ppocrv5_dict.txt` (`18,383` 字表)，由 `ONNX Runtime 1.32.0` (`XNNPACK 4T FP32` + `mmap` 零堆拷贝) 驱动 `PaddleOcrOnnxEngine`（内置 `~0.3 ms` 暗箱紧致预裁剪、同行识别前合并与 60 秒空闲自动卸载 Session）+ `TosEnemySkillParserV2`；识别出的全部技能（含灰字无视技能）均按 `skillHash` 实时累积写入 Room `captured_enemy_skills` 知识库（随训练集 ZIP 导出至 `enemy_skills_master.json`）。
- **PC 端权威敌技整合、关卡百科编译与 Stage 2A / 2B 训练管线（`v0.7.0–v0.8.0`）**：
  - `ml/tools/build_unified_enemy_skill_master.py`：只读融合 A1 实爬 `authoritative_enemy_skills_dedup.json`（最高权威）与 `docs/enemy_skill_encyclopedia_spec.json`（仅补充未覆盖条目），执行跨行 `【标题】` 修复、排版换行智能连接、场景尾巴剥离、严格近重复合并与 `rules_v2` 前后覆盖率审计，输出唯一权威库到 gitignored `ml/datasets/enemy_skill_master_clean/unified_enemy_skill_master.json`（当前 **`499` 条**：`A1 = 429 + 百科兜底 = 70`）；
  - `ml/tools/compile_stage_wiki_bundle.py`：只读编译 A1 `tos_current_version_stage_wiki.json`，传播每波 `scene_skill`、将多阶段 Boss (`phases`) 拆分为独立连续波次并生成 App 可直接导入的 `tos_stage_wiki_import_bundle.json`（当前 **`140` 关 / `498` 波 / `101` 阶段 / `1,255` 技能**；随 A1 爬虫增量随时重跑秒级刷新）；
  - `ml/tools/ingest_device_export.py`：一键解包真机训练 ZIP，按 `BOARD_EDITOR_CORRECTION = 4.0×` / `P1 = 2.0×` / `P2 = 1.0×` 分配采样权重，并与 `tos_enemy_skill_rules_v2.json` 比对输出未覆盖新技能清单 `unparsed_skills_report.json`；
  - `ml/tools/extract_youtube_frames.py`：提取间距约 `0.35s` 的静止双帧 WebP 配对（保留电击/燃烧/漩涡闪烁态）并执行 64-bit dHash 去重；
  - `ml/tools/download_low_recall_topup.py` & `ml/tools/download_broad_youtube_corpus.py`：对照 [docs/youtube_low_recall_acquisition_plan.md](../docs/youtube_low_recall_acquisition_plan.md) 与 [docs/youtube_broad_corpus_plan.md](../docs/youtube_broad_corpus_plan.md)，不仅完成首批 `42` 部低召回针对性视频（`549` 组盘面与顶栏，经周期接缝精裁并入当前增量重训），还完成了面向下一代大参数模型储备的 **10 大维度 72 词簇广谱双帧采集**（首轮已入库 **`110` 部新视频**：`1,737` 组 `(t, t+0.33s)` 标准 `6×5` 静止双帧对、`138` 组 `6×8` 违建双帧对、`1,737` 条战中顶栏与 `62` 张暗色敌技弹窗，保存于 `backups/phase4_v2_inbox/youtube_broad_corpus_v1/`）；
  - **Stage 2A `BoardMasterGridNetV2`（`ml/tools/build_phase4_v2_board_dataset.py` + `ml/train_board_master.py` + `ml/board_master_arch.py`）**：并入 `topup_v090_low_recall` 亚像素 `6×5` 接缝周期精裁盘面并搭载平移容错圆章检测器 `detect_race_medallion_cell64`，在 **`1,128` 张高净度盘面（`33,840` 格：`train = 864`、`val = 264`，`83` 组真实闪烁双帧）** 上完成增量重训导出 `board_master_v2.onnx`（`536,719` 参数，`2,125.2 KB`，动态支持 `6×5`/`6×8` → `[1, Rows×Cols, 47]`，ORT parity `1.61e-06`，桌面 4T CPU `6.16 ms` / `9.52 ms`）；验证集 `clean_6color_element = 0.9731`、`variant_acc = 0.8986`、**8 类种族宏平均召回率跃升至 `0.6802`**（`NONE 93.6%`、`GOD 45.2%`、`DEMON 72.3%`、`HUMAN 77.1%`、`BEAST 46.0%`、`DRAGON 83.1%`、`ELF 72.6%`、`MACHINA 54.4%`），零误报激活 `ICE_SEALED (0.95)`、`BLOOD_DRAIN_LOCKED (0.64)`、`PETRIFIED (0.58)`、`BOMB (0.90)`、`BLACK_WHITE (0.99)`、`COAGULATED (0.58)`、`FOAM (0.85)`、`LUMINOUS (0.95)`、`MAGIC_ORB (0.94)`、`BLOOD_THORN (0.84)` 与 `TRAFFIC_LIGHT_MARKER (0.81)`，配合置信度门控融合 `MonochromeOrbMatcher` 在盲测黑白拼图盘保持 **`30/30 = 100%`** 复色；
  - **Stage 2B `EnemyIconNetV2`（`ml/tools/build_enemy_icon_dataset.py` + `ml/train_enemy_icon.py` + `ml/enemy_icon_arch.py`）**：并入 `topup_v090_low_recall`、`youtube_mechanic_v1` 与 `youtube_broad_corpus_v1` 实战顶栏背景（`train = 688`、`val = 166`，每轮 `14,000` 条合成条带），修复负样本右侧敌人图标镜像泄漏并在上区注入锐利怪物躯干/悬浮 UI 胶囊硬负样本（保留下部怪物立绘与头像栏 100% 原生锐度），导出双输出 `enemy_icon_v1.onnx`（`449,388` 参数，`1,780.4 KB`，输出 `icon_probs [B, 36]` + `icon_peaks [B, 36, 2]`，ORT parity `1.91e-06`，桌面 4T CPU `3.53 ms`，验证集宏 F1 跃升至 **`0.6175`**，`neg_fp = 0/450`，零误报激活 **`25/36`** 类），配合端侧 `EnemyIconStripPreprocessor` 盒式面积抗混叠下采样与悬浮栏 `excludeRect` 自遮罩，在 10 段真机盲测视频实现 **0 幻觉误报** 并直读 `≥5 COM`、`指定連擊法印` 与 `NUM 17`；
  - **Phase 4 V3 半自动标定与主动学习工作台（`ml/tools/v3_annotator/` · 一键启动脚本 `ml/start-annotator.ps1` / `ml/start-annotator.bat`）**：对照 [docs/phase4_v3_scaling_plan.md](../docs/phase4_v3_scaling_plan.md)，提供离线四师联合预标与三级冲突分流（`GREEN` 直通 / `AMBER` 聚类批标 / `RED` 分歧置顶）、SQLite 多步撤销库、全分类标准实机无裁切图像+文字画笔卡片与双图悬停放大镜（`ref_atlas.py` 动态合成完整版面符石/地形实貌 + 官方无损种族圆章 `ICON410..416`/角标印记/敌技图标双图对照，完整覆盖 **19 类特殊符石含加护盾珠 `BLESSED_SHIELD` [键 `K`] 与音乐音符 `MUSIC_ORB`** 及 **6 类右上敌技角标印记含官方原画虚之印记 `VOID_MARK` 与力的印记 `POWER_MARK`**，严格遵循零第三方图片入 Git 规范）、按住 `V` 瞬时透视纯净原图 + 顶栏外部引线零遮挡防碰撞标签 + 框体拖拽/四角微调手柄、单格/单子分类独立 `⊘看不清(免算)` 误差掩码及按 `video_id` 零泄漏隔离导出器；
  - **Phase 4 V3 零账号依赖电脑端全栈语料闭环管线（Step 2）**：
    - `ml/tools/build_v3_icon_bank.py`：构建覆盖全部 **42 类 V3 敌技图标（`42/42 = 100%`）** 的 `603` 枚 `64×64` 高清透明底 RGBA 源图标库（含 `正方3×3`、`十之诅咒`、`符石加护`、`单属消珠上限`、`奇偶连击`、`全版消除` vs `首消全某属` 多属性变体，按 `train/val` 精灵隔离）；
    - `ml/tools/download_v3_longtail_1080p60.py`：定向补采 `1080p60` 高码率稀疏长尾机制视频（同步保存原生 `1080p` `boards_native/`、`384×320` 对齐双帧、`512×288` 抗混叠顶栏与暗色弹窗，完全隔离于 `backups/phase4_v2_inbox/youtube_v3_longtail_1080p60/`）；
    - `ml/tools/synthesize_v3_high_fidelity.py`：基于 13 段真机实录底图与官方无损百科精灵，生成严格按 `video_id` 隔离的四路 `YUV420` 退化感知高保真合成库（双帧闪烁 `6×5`/`6×8` 棋盘、`64×64` 显微块、`512×288` 多实例顶栏、`64×48` 含 `CD_IGNORE` 干扰项的 `0..99` 数字角标切片）；
    - `ml/tools/build_phase4_v3_dataset.py`：以纯只读快照（`?mode=ro`）并行读取在线标定库 `annotations.sqlite`（已合入最新 `126` 盘人工审校盘面与 `40` 条人工审校顶栏），融合 `phase4_v2` 实拍盘面、`1080p60` 长尾双帧、真机域合成库及可选手机历史导出 ZIP，强制核验 **`zero_video_leakage == True`** 且**全部活跃类别独立验证集正样本 `pos_val ≥ 50`**，输出 `ml/datasets/phase4_v3/` 与 `dataset_audit_report.json`；
  - **Phase 4 V3-XL 战中敌技双模型训练与导出（Step 4 & 2026-12-03 真机微调 · `#3 EnemyIconNetV3-XL` + `#4 IconDigitRoIHead-XL`）**：
    - `ml/enemy_icon_v3_arch.py` + `ml/train_enemy_icon_v3.py`：构建 `10,362,503` 参数（`39.62 MB FP32`）的 `EnemyIconNetV3XL`（`512×288` 输入 → `/4` `72×128` BiFPN + `/16` 3 层全局自注意力 + 42 类 CenterNet 热力图 + 13 维复合属性头 + 图内 `3×3 MaxPool` Top-8 输出），并入 `supplement_20261203` 真机无色青盾 `ICON_ORB_PROTECTION` 精灵与哥特殿堂小怪/暗化 Boss 硬负样本并实施保守零误报门槛下限（结构性高影响图标 `ICON_TRAFFIC_LIGHT` / `ICON_CHAR_ORB_TERRAIN` / `ICON_STARTING_BUOY` / `ICON_PUZZLE` 下限 `≥ 0.85` 且 `prec ≥ 0.98`，常规类下限 `≥ 0.65`），导出 `enemy_icon_v3.onnx`（ORT parity `3.99e-06`），在 `1,131` 张独立验证顶栏（含 `527` 张真机纯负与怪物躯干/CD/UI 干扰顶栏）达成 **`42/42` 全类别零误报激活**、**`macro_f1@0.5 = 0.9600`**、**`neg_fp = 0/527`**，Top-8 匹配实例 `mean_box_iou = 0.8383`、`strict_acc = 100.0%`、`enchanted_acc = 98.90%`、`has_digit_acc = 99.69%`；实机小米 15 验证 `111402` 加护青盾 `0.974–0.989` 稳定检出，`111802` 小怪与 `112634` Boss `0` 误报（`CHAR ≤ 0.151`、`TL ≤ 0.041`）；
    - `ml/icon_digit_arch.py` + `ml/train_icon_digit_v3.py`：构建 `3,376,255` 参数（`12.91 MB FP32`）的 `IconDigitRoIHeadXL`（`48×64` 原图切片输入 + 水平序列自注意力 → `0..99/NONE` 数值 + `[NONE, >=, =, <=]` 符号 + `[NONE, COM, NUM, STEP, PCT, CD_IGNORE]` 单位），导出 `icon_digit_v3.onnx`（ORT parity `7.63e-06`），标准集读数准确率 **`99.91%`**、符号 **`99.88%`**、单位 **`99.94%`**、`CD` 倒计时干扰拦截 **`100.0%`**；
  - **Phase 4 V3-XL 二阶段盘面双模型净化重训与导出（Step 5 · `#1 BoardMasterGridNetV3-XL` + `#2 BadgeMicroNet-XL`）**：
    - `ml/tools/build_phase4_v3_dataset.py` + `ml/tools/v3_annotator/exporter.py`：引入 `_has_real_race_badge_64` 几何圆章校验自动清洗历史 `phase4_v2` 视频弱标题污染在普通珠上的 `2,469` 格伪种族标签，并将 `BadgeMicro` 训练切片与端侧 `BadgeMicroOnnxVerifier` 1:1 统一为全格 `64×64` 盒式抗混叠裁切；
    - `ml/board_master_v3_arch.py` + `ml/train_board_master_v3.py`：构建 `25,004,527` 参数（`95.46 MB FP32`，严格低于 GitHub `100 MiB` 单文件上限）的 `BoardMasterGridNetV3XL`（图内 9 通道时序差分 + 三流空间解耦含 `s2[:,:,:,8:]` 右上圆章高分辨率跳连、`5×5` 跨缝拼图流与 Sobel/Laplacian 高通浮雕流 + 动态 `2D` 行列位置编码 + 6 层 `d=512` Grid Transformer），在 `1,930` 张训练盘面 / `819` 张独立验证盘面上完成均衡负样本权重与上平台零误报阈值（`fp_rate ≤ 0.0006`）重训，导出 `board_master_v3.onnx`（ORT parity `1.49e-06`），验证集达成 **`is_rune_acc = 99.88%`**、**`clean6_6x8_acc = 99.75%` / `clean6_6x5_acc = 99.09%`**、**`mono_elem_acc = 99.19%`**、**`val_race_macro_recall = 93.97%`（`NONE = 99.58%`）**、**`haz_macro_f1 = 0.9559`** 及 **`25/25` 全异常与地形激活**；
    - `ml/badge_micro_arch.py` + `ml/train_badge_micro_v3.py`：构建 `5,392,741` 参数（`20.57 MB FP32`）的 `BadgeMicroNetXL`（高通 Sobel/Laplacian 双流 + 零步幅 `34×34` 右上圆章聚焦流 + 全格流 → 8 种族 / 7 角标印记 / 4 红绿灯子态 / 6 黑白复色 / 3 辅助位），导出 `badge_micro_v3.onnx`（ORT parity `4.32e-07`），独立验证集达成 **`val_race_macro_recall = 93.82%`（`NONE = 99.40%`）**、**`val_mark_macro_recall = 100.00%`**、**`val_mono_elem_acc = 99.95%`**、**`val_traffic_acc = 99.82%`**；
  - **Phase 4 V3-XL + 纯实机 V2-Real 抗光晕/暗化化血/加护符石 Stage-2 精调、两级级联秒级 OCR 与真机盲测回归（Step 6 & 2026-12-03 · `ml/tools/build_tos_20261203_supplement.py` + `ml/train_board_master_v2_real.py`）**：
    - 新增 `ml/tools/build_tos_20261203_supplement.py` 构建 gitignored `supplement_20261203`（`120` 盘真机暗化 30/30 化血与 6 色加护符石增广盘、`1,032/208` 块原生高清加护与无种族硬负样本切片、真机无色青盾与哥特殿堂负顶栏），在 RTX 4050 上对 3 颗神魔主模型执行 Stage-2 增量重训与零误报阈值标定：
      - `#1 BoardMasterGridNetV3-XL`（`95.46 MB FP32`, parity `3.10e-06`）：`is_rune = 99.89%`、`clean6 = 99.15%`（`6×8 = 99.77%`）、`mono = 99.13%`、`race_macro_recall = 93.57%`（`NONE = 99.51%`）、`25/25` 全激活；小米 15 未见 `112634` 全版 30/30 暗化化血盘由 `24/30`（6/6 心误判暗）跃升至 **`30/30 = 100.0%`**（`BLOOD_DRAIN` `0.79–0.99`，`0` 伪种族、`0` 伪红绿灯），`111402` 加护盘 **`30/30 = 100.0%`**；
      - `#2 BadgeMicroNet-XL`（`20.57 MB FP32`, parity `4.17e-07`）：`race_macro_recall = 94.10%`（`NONE = 99.57%`）、`mono = 99.92%`、`blessed_f1 = 0.932–0.970`；真机 `111402` **`4/4` 加护检出（`0.987–0.993`）**、`0/86` 误报、**`0/90` 伪种族**（原 11 误报 `BEAST`）、`0/90` 伪红绿灯；
      - 互补纯实机 `BoardMasterGridNetV2-Real`（`2.08 MB FP32`, parity `1.73e-06`）持续与 `V3-XL` 执行四路共识融合；全栈 9 个未压缩 `.onnx` 模型总计 **`92.99M` 纯 `FP32` 参数 / `355.79 MB`**（零量化算子，全部严格 `< 100 MiB` 单文件上限）；两级级联弹窗 OCR 桌面 4T CPU 端到端延迟 **`p50 = 53.77 ms`**（真机 `~180 ms`）。
  - **Phase 4 V4 · 100% 纯真实 `#1 BoardMasterV4`（68 维 + `#87` 队伍头像栏成员起动浮标）与 `#3 EnemyIconUnifiedV4` 正式晋级（2026-12-06）**：
    - `ml/board_master_v4_arch.py` + `ml/train_board_master_v4.py` + `ml/tools/build_tos_board_v4_pure_real_dataset.py` + `ml/tools/archive_and_ingest_user_tos_media.py` + `ml/tools/merge_recovered_and_round3_into_v4.py`：在 **`100%` 纯真实语料**（`6×5_train = 3,233` 盘 / `val = 914` 盘、`6×8_train = 68` 盘 / `val = 30` 盘、`987` 条真实队伍头像栏，`synth_boards = 0`、`zero_video_leakage == True`，含 24 支历史真机录屏归档、第 3 批 1080p YouTube 定向补漏、彻底清除历史 `HYcWvlicodY` 假化血污染并启用无损行列置换 `6!×5!`）上完成 GPU 训练与纯真机 `27,420` 格零/近零误报阈值标定，导出 `board_master_v4.onnx`（`17.64M` 参数 / `67.41 MiB FP32`，parity `4.56e-06`），原生激活 **`31/39`** 类（含 `BLESSED_SHIELD`、`MUSIC_ORB` `P=100%`、`BARRIER_TERRAIN` `F1=96.7%`、`TRAFFIC_LIGHT_MARKER`、`BLOOD_DRAIN_LOCKED`、`WITHERED_VINE`、`SLEEP`、`CHAR_ORB_TERRAIN`、`TIME_REDUCE_TERRAIN`）；黄金真机 A/B 门禁达成 **`36/36` 全通、`0` 回退、`+2` 项反超旧版改进**（小米 15 全版暗化血 `112634` 达成 **`30/30` 属性 + `30/30` 化血检出 `0` 误报**，`111402` 加护 **`4/4`**，`111802` 洁净盘 **`0` 误报**），同时固化只读 SHA-256 基础权重 `ml/base_checkpoints/tos_board_master_v4_base_v1.pt` 并退役 `board_master_v3.onnx` 与 `board_master_v2.onnx`（净瘦身 `-30.13 MiB`）。
    - `ml/badge_micro_v4_arch.py` + `ml/train_badge_micro_v4.py` + `ml/tools/build_tos_badge_micro_v4_pure_real_dataset.py`：**100% 纯真实异构局部显微新基座 `#2 BadgeMicroV4` 正式训练晋级**（`7.64M` 参数 / `29.21 MiB FP32`，parity `5.96e-07`，桌面 4T CPU `b4=33.03 ms / b6=53.46 ms`，`96×96` 双帧 `1.20×` 含格缝视野，零 Transformer 偏置；三流含严格数学色盲高通浮雕流、`52×52` 右上零步幅圆章角标流与 `2×2` 四象限双帧主干，统一输出 `cell_probs[68]` + `traffic_probs[4]` + `mono_elem_probs[6]` + **`#87` 盘外队伍头像栏单槽 `portrait_buoy_probs[7]`**）；在 `100,254` 训 / `28,860` 验纯真实单格（`synth=0`）与 `5,946` 训 / `1,440` 验头像槽上完成 `42` 轮从零训练 + `6` 轮红绿灯先验收口（`traf_w=[1.5,1.1,1.1,1.4]`），原生激活 **`30/39`** 类（`haz=14/17`、`ovl=8/8` 全亮、`extra=8/14`），色盲浮雕流全真实珠复色 **`96.10%`**、未见纯真实黑白盘复色 **`82.89%`**（较旧合成 `V3-XL` `+34.56%`、较 `#1` `+25.00%`），`clean6 = 98.38%`、`race_mac = 87.10%`、`traf = 98.23%`、`#87` 头像浮标 `99.99%`（`0 / 27,917` 误报），通过 **`36/36` 黄金真机 A/B 门禁（`0` 回退，小米 15 `111402` 加护 `4/4` 零误报、`111802 / 112634` `0` 误报）**，退役旧 `badge_micro_v3.onnx` 并冻结只读 SHA-256 底座 `ml/base_checkpoints/tos_badge_micro_v4_base_v1.pt`（`sha256=fe933571c42f`）；与 `#1` 同受 [`docs/TOS_V4_FULL_RETRAIN_PLAYBOOK.md`](../docs/TOS_V4_FULL_RETRAIN_PLAYBOOK.md) 统一管理。
    - `ml/train_enemy_icon_v4.py` + `ml/tools/fetch_tos_gap_youtube_1080p.py`（`--round2`）+ `ml/tools/mine_clean_real_enemy_huds.py`：**`#3 EnemyIconUnifiedV4` v2 脏样本彻底清洗 + Round 2 定向补漏与从零完整重训晋级（2026-12-06）**：
      - 彻底净除 `enemy_strips_manifest.json` 中 `1,040` 张含真实 Boss 敌技图标的脏 `yt_broad_v1` 负样本，修正全部 `33` 张 `xiaomi15_real_videos_v1` 标注（全 21 帧正样本目视零偏框），新增 Round 2 定向 1080p 补漏 `403` 张入库（全库非黄金实拍达 `4,022` 张），经 `mine_clean_real_enemy_huds.py` 与目视质检产出 `939` 帧 / `1,220` 个纯正 1080p 实拍框（含新补入的冻结/石化 `41`、流光 `7`、起动浮标 `5`、L 盾 `29`、T 盾 `22`、拼图 `26`、种族盾 `13`、护珠 `37`）；同步在 `supplements/20261206/enemy_icon_20261206/` 补齐 `33` 张现版图标（全 6 属黑底「首消全清」、全 6 属无箭头「反首消」、青白「符石加护」）与 `31` 张真实非解盾硬负图标（含 `ICON143` 蓝色防御盾 50%）；
      - 升级 `train_enemy_icon_v4.py`：`is_exhaustive` 半标安全损失掩码（防未标同帧图标收到假负梯度）、`CD` 下方 `62%` 竖排堆叠 + 穿插真实非解盾硬负干扰 + `20:9` 横向拉伸（`0.95×–1.48×`）+ 顶部悬浮栏遮挡模拟，完成 Phase A 12 轮 + Phase B 18 轮从零 GPU 重训并导出 `enemy_icon_v4.onnx`（`37.61 MiB FP32`，parity `9.42e-06`，`sha256=0d147b7f7745`），达成 **`42/42` 零误报激活（`cal_neg_fp=0/365`）**、`cls43_acc=97.02%`、`bg_veto=99.20%`、`elem6_exact=98.07%`、`strict_acc=100.0%`、`ench_acc=99.57%`、`digit_acc=98.04%`、`race7_acc=100.0%`、`multi3_rec=97.90%`（`+3.79%`）及 **`72/72` 黄金真机门禁全通（`0` 回退）**；在 100% 未见的小米 15 最新实机录屏上实现 `175241` 反首消暗 `0.984–0.988 (el=暗, bg=0.00)` 且 100% 拒判蓝防御盾、`175336` 全消光 `0.885–0.925 (el=光)`、`175415` 符石加护 `0.989–0.990`，全部 `12/12` `xm15` 与 `4/4` `111802/112634` 纯负顶栏 `0` 误报，并冻结只读底座 `ml/base_checkpoints/tos_enemy_icon_v4_base_v2.pt`（`sha256=cf6df8a71478`）。
  - **三游戏三源时长自适应智能抽帧、标准化素材摄取、两阶段原始与分区标定工作台及双锁硬门禁管线（`ml/tools/smart_video_sampler.py` + `ml/tools/ingest_user_game_media.py` + `ml/tools/v3_annotator/` + `ml/verified_gate.py`）**：
    - `ml/tools/smart_video_sampler.py` + `ml/tools/ingest_user_game_media.py`：统一承接所有经由 **对话框附件上传（`chat_attachment`）**、**手机 `adb pull` 拉取（`phone_pull`）** 及 **YouTube 等互联网下载（`youtube_download` / `web_download`，支持 `--download-url` 一键预检标题下载并自动清理临时大视频）** 的 `tos / pad0 / pad_classic` 实机视频与截图；搭载 **5 档时长与来源自适应两遍智能抽帧引擎（`smart_extract_video_pairs`）**（`≤12s` 微短录屏 `4.0 fps`、`12~60s` 短录屏 `2.5 fps`、`1~4m` 完整关卡 `2.0 fps`、`4~15m` 中长视频 `1.0 fps`、`15~60m+` 超长实况自适应全长扫描绝不截断；Pass 1 单进程低清全时域扫描自动剥离 16:9 左右直播侧栏、定位转珠前静止回合高原与神魔长按暗色敌技弹窗高原、过滤消珠/过场白闪残影、将计算前纯净回合与计算后带 AutoDora 路径标记帧物理隔离并优先锁定计算前纯净高原，再以 2D `8×9` 块均值 `dHash64` 去重 + 敌人波次/弹窗/盘面多样性子模优选决策时刻 `t*`；Pass 2 并发原画提取 `(t*, t*+0.33s)` 静态双帧对，并通过 **`detect_autodora_board_overlay`（跨 `720p~1440p` 与 `6×5 / 7×6 / 6×8` 真机实测校准：`±12px` 平移容错同偏移左上角彩色珠点 + 黑边外环谷值校验 + 无网格连通域 `起` 绿底白环轨迹章 + 1:1 编排白圈层 + 青色校准网格 + 深/浅色悬浮抽屉检测，600+ 真机帧与多游戏实录 `.mp4` 正负双向核验）** 在抽帧阶段自动回溯前序洁净帧或直接剔除 AutoDora 标记帧，绝不送入标定台人工剔除；同步接入标定台 `📥 导入原始素材` 与 `clean_game_viewport.py`）；配合跨游戏标题防火墙（`is_authentic_title`）、`video_id` 零泄漏 `split_locks`、独立洁净度分流 + ONNX 非盘面界面过滤，输出 `raw_frames/`、`boards/`、`team_bars/`、`enemy_huds/`、`popups/`、`manifest.json`（含 `sampling_report`）并仅将纯净无污染帧自动入列标定台第一阶段 `RAW_SCENE` 待检队列；
    - `ml/tools/v3_annotator/`（一键启动 `ml/start-annotator.ps1`）：全面重构为 **V4 三游戏顶层物理隔离 · 顺序有条件（`✂ 素材截取范围标定 [SOURCE_CROP]` → `⓪` → `① [→ ②]`）+ 各游戏专属 `🧩 专项标定区` + 内置 `/dossier` 128 项权威敌技档案工作台**——顶栏一级切换 `神魔之塔 (tos)` / `智龙迷城 0 (pad0)` / `经典智龙迷城 (pad_classic)`（彻底废除混排队列）；**前置总闸 `✂ 素材截取范围标定` (`SOURCE_CROP`)** 在未裁切的完整原画/16:9 实况视频上通过 8 控点拖拽、精确像素输入与左右边界 3× 放大质检人工锁定真实游戏屏框（同视频仅需定框 1 次，确认后直接将 `viewport_box_norm` 透传给 Pass-1/Pass-2 抽帧引擎以支持偏置 16:9 与 iPad `1.30..2.45` 平板画面，采用无色差暗底弹窗判别防暗化攻击帧误入并自动跳过片尾订阅卡送入 `⓪`，`📥 导入原始素材` 与 `ingest_user_game_media.py --source-crop-first` 全线打通）；**分区总闸 `⓪ 原始抽帧质检`**核验双帧清晰稳定并校准专属分区框，放行置 `crop_verified = 1`；神魔 `① 版面与队伍浮标精标` 统一 **4 态冻结/冰封画笔**、**1–3 层石化/凝结层数选择器**、加护/音乐留底与 6 槽队伍头像 `#87` 起动浮标；神魔 `② 敌技顶栏框标` 经全量 141→128 项逐项审校重构为 **8 大分类 · 128 项无损官方图标库**（**`102` 项转珠敌技 [`99` 项带 1:1 右侧版面/地形实貌图 + `3` 项纯顶栏] + `26` 项官方非转珠硬负样本**，保留全部 43 类 V4 ONNX ABI 槽位向后兼容，解锁 `ICON_PUZZLE` 与 `UI_FORBID_RACE_ORB` 7 种族徽章选择器并修正 `ICON_THREE_ELEMENTS` 属性开关，内置 `/dossier` 与 `/dossier/json` 离线检索全量敌技档案 [`docs/TOS_ENEMY_SKILL_DOSSIER.md`](../docs/TOS_ENEMY_SKILL_DOSSIER.md)）；`build_v3_icon_bank.py` 重建 **43 类无损官方图标银行**（`36` 活跃类 `336` 枚无损 PNG + `7` 退役槽安全空置 + `hard_neg_official_26/` `87` 枚官方非转珠硬负含 `#33 ICON672..675` 百分比中毒变体，跨类污染 `= 0`），`train_enemy_icon_v4.py` 扩展 **21 枚 3 类 7 种族监督（`ICON_RACE_SHIELD` / `ICON_FORBID_ALL` / `ICON_PUZZLE`）** 并自动合并官方 26 硬负池；
    - `export_verified_v4_dataset`（`export-v4`）+ `ml/verified_gate.py` + `ml/regression_gate.py` + `ml/tools/mine_stock_enemy_skill_corpus.py` + `ml/tools/audit_and_clean_pending_raw_scenes.py`：严格仅导出 `status == 'REVIEWED' AND crop_verified == 1 AND label_verified == 1` 的样本（`unverified_samples_included == 0`），搭载 **`assign_stratified_video_splits` 稀缺机制视频级零泄漏分层切分**（保证单视频稀缺机制归入 `train`、多视频稀缺机制与纯负顶栏同时覆盖 `train/val`，零视频泄漏），同步紧凑输出 `team_bar_a/b + team_bar_idx` 与真实 `48×64` 审校数字切片 `icon_digits_{train,val}.npz`，并签发 SHA-256 `verified_export_certificate.json`；`extract_tos_dataset.py` / `clean_game_viewport.py` / `smart_video_sampler.py` 全面升级 2D `6×5` 暗缝+符号无关 `k=6` 谐波居中锁框（免疫 `<100%` 血条偏切）、原生 `20:9` 竖屏手机完整保留不截断、`verify_tos_turn_gap_and_crop` 非回合压暗盘面/攻击动画/`WARNING` 红色横幅/不对称侧栏漏入/静态天降空洞/右下 `Combo!!` 爆字/字幕与悬浮 Toast 自动拦截；`train_enemy_icon_v4.py` 补齐验证集去框真实背景池（`151` 训/`54` 验）、Phase B 实拍+程序化 `0..99` 数字防遗忘混训、合成/实拍数字双轨评测、全 36 活跃类零泄漏阈值校准与显存清理；`regression_gate.py` 升级 128 项审校 `RETIRED_ENEMY_ICON_V4_CLASSES`（7 退役空 ABI 槽显式白名单，仍强制 36/36 活跃类 100% 零误报）与合成/实拍数字双轨门禁，小验证集（`pos_cnt < 60`）采用近峰值零误报中位保守阈值防召回悬崖。
  - 完整 Python 自动化单测 **`62 / 62` 全通**，三游戏黄金真机体检 **`5/5` 模型**全通。
- **严禁提交第三方版权素材或大体积训练中间产物**：`backups/`、`ml/datasets/`、`ml/runs/`、`ml/checkpoints/` 与 `ml/.venv/` 均已配置 `.gitignore` 忽略，Git 仓库仅保留纯训练/导出脚本与轻量化自主/公开端侧推理资产（`assets/models/` 与 `assets/ocr/`）。

---

## 4. 《智龙迷城 0》（Puzzle & Dragons 0）专属端侧 ONNX 管线（`Pad0BoardNetV1`）

与神魔之塔 ONNX 模型严格隔离，专为 P&D 0 构建独立的 21 维多头双帧动态棋盘架构（`ml/pad0_schema.py` + `ml/pad0_board_arch.py` ↔ `Pad0BoardOnnxClassifier.kt`）：

- **输入**：`dual_board` `[B, 6, Rows×64, Cols×64]` Float32 RGB（`[frame_a, frame_b]`，图内拼接 `|frame_b - frame_a|` 9 通道以直接照亮转盘格与闪烁 `+`），单模型原生动态支持 **`5×4` / `6×5` / `7×6`** 及任意 `3..8` 网格。
- **输出（21 维）**：`is_board` `[0]` (1, Sigmoid) + `element` `[1..13]` (12, Softmax：`水/火/木/光/暗/心/邪魔/毒/猛毒/爆弹/隐藏/未知`) + `flags` `[13..21]` (8, Sigmoid：`ENHANCED + / MINUS - / LOCKED(左上金锁) / BLIND / THORN(对角刺条) / CLOUD / TAPE / ROULETTE`)。
- **素材采集与零泄漏数据集（`download_pad0_corpus.py` → `build_pad0_dataset.py` v1.1）**：
  - 采集 `20` 部正版 `パズドラゼロ / 龍族拼圖0 / Puzzle & Dragons 0` 高清实况视频（`487` 组真实双帧 + `114` 组硬负样本，横竖屏与经典/史莱姆/扑克牌三种珠皮全覆盖）+ **小米 15 全量 `10` 段真机录屏提取的无遮挡干净双帧**（严格按视频切分：`8` 段真机 `41` 组进训练 `--real-device-dir` `3.5×` 加权 + Row-0 白色 Toast 拦截；`2` 段真机 `10` 组留作 100% 未见盲测）；同步升级真机紫角白骷髅毒珠与暗青锯齿妨碍珠预标定与合成器；
  - 经时域中值外框定位 + 逐帧 6×5 径向对齐门控（自动将非盘面弹窗转为 `is_board=0` 硬负样本）按 `video_id` 严格零泄漏划分：**`train = 1,050` 盘（`306` 实拍含 `41` 真机 + `612` 合成 + `132` 负样本）、`val = 275` 盘、`val_real = 124` 盘纯真机未增强基准**。
- **RTX 4050 多规格动态重训与实测指标（v1.1 · `train_pad0_board.py` → `assets/models/pad0_board_v1.onnx`, `7.50 MB FP32`, `1.96M` 参数）**：
  - PyTorch vs ONNX Runtime 跨 `5×4 / 6×5 / 7×6` 最大绝对误差 **`6.56e-07`**；桌面 4 线程 CPU 延迟：**`5×4` `7.88 ms` / `6×5` `11.55 ms` / `7×6` `17.04 ms`**；
  - 零泄漏验证集：**`is_board = 97.01%`**、**`element_acc = 97.51%`**、**`basic6_acc = 97.81%`**、**纯实拍 `real_basic6 = 97.40%`**、**8 妨碍宏 F1 `93.41%`**（`CLOUD 100% / MINUS 99.53% / LOCKED 99.11% / BLIND 96.18% / TAPE 93.94% / ENHANCED 93.01% / THORN 85.04%`）；
  - **`10` 盘完全未见小米 15 真机盲测**：**`300/300` `is_board = 100.0%`**，所有静止常规盘与 `30/30` 全黑暗闇盲盘均达 **`30/30` 零错判**（含悬浮路径箭头叠加盘亦达 `30/30` 零误报）。

```powershell
# 1) 采集正版 P&D 0 高清双帧素材到 gitignored backups/pad0_training_inbox/
ml\.venv\Scripts\python.exe ml/tools/download_pad0_corpus.py --max-videos 22 --max-pairs 32

# 2) 零泄漏数据集构建与 QA 拼图生成
ml\.venv\Scripts\python.exe ml/tools/build_pad0_dataset.py --synth-per-real 2

# 3) RTX 4050 多规格训练、阈值校准并导出纯 FP32 ONNX 至 assets/models/pad0_board_v1.onnx
ml\.venv\Scripts\python.exe -m ml.train_pad0_board --epochs 40 --batch-size 24
```

---

## 5. 经典《智龙迷城》（パズル＆ドラゴンズ / Classic P&D）专属 25 维端侧 ONNX 管线（`PadClassicBoardNetV1`）

与神魔之塔（47 维）及 P&D 0（21 维）严格隔离，专为经典《智龙迷城》构建独立的 25 维多头双帧动态棋盘架构（`ml/pad_classic_schema.py` + `ml/pad_classic_board_arch.py` ↔ `PadClassicBoardOnnxClassifier.kt`）：

- **输入**：`dual_board` `[B, 6, Rows×64, Cols×64]` Float32 RGB（`[frame_a, frame_b]`，图内拼接 `|frame_b - frame_a|` 9 通道直接照亮转盘与动态特效），单模型原生动态支持 **`5×4` / `6×5` / `7×6`**。
- **输出（25 维）**：`is_board` `[0]` (1, Sigmoid) + `element` `[1..13]` (12, Softmax：`水/火/木/光/暗/心/邪魔/毒/猛毒/爆弹/隐藏/未知`) + `flags` `[13..25]` (12, Sigmoid：`ENHANCED / MINUS / LOCKED / BLIND / SUPER_BLIND / THORN / NAIL / COMBO_DROP / UNMATCHABLE / CLOUD / TAPE / ROULETTE`)；端侧额外根据 `UNMATCHABLE`（红 `×`）自动推断 `unmatchableElementsMask` 同步至 C++20 求解器。
- **素材采集与零泄漏多规格数据集（`download_pad_classic_corpus.py` → `build_pad_classic_dataset.py`）**：
  - 完整 24 部精选正版经典 P&D YouTube 语料清单见 [docs/PAD_CLASSIC_MECHANICS_CATALOG.md](../docs/PAD_CLASSIC_MECHANICS_CATALOG.md)（严格过滤拦截 P&D 0 / TOS 误入视频）；已实采 **`16` 部多珠皮、多区服、多规格（`6×5` / `7×6` / `5×4`）高清实况视频（`480` 组双帧 + 硬负样本）** 存至 gitignored `backups/pad_classic_training_inbox/youtube_corpus_v1/`；
  - 按 `video_id` 严格零视频泄漏构建 `ml/datasets/pad_classic_v1/`（支持 `--real-device-dir` 回流真机实录并按真机像素重新标定白骷髅毒珠、暗青锯齿妨碍珠、右上角枝豆、金锁、四角白金轮盘环与暗化强化心）：`boards_6x5_train.npz`（`686` 盘：`133` 实拍 + `399` 机关增强 + `121` 硬负样本 + `33` 真机小米 15 增强，含 8 部 YouTube 视频 + 真机 `201229/201420`，严格留出 `201313` 为 100% 未见实机盲测集）、`boards_6x5_val.npz`（`102` 盘，2 部独立验证视频）、`boards_6x5_val_real.npz`（`35` 盘纯实拍）、原生 `7×6` 实拍集 `boards_7x6_real.npz`（`64` 盘）与原生 `5×4` 实拍集 `boards_5x4_real.npz`（`37` 盘）。
- **RTX 4050 GPU 训练与纯 `FP32` 导出指标（v1.1 · `train_pad_classic_board.py` → `assets/models/pad_classic_board_v1.onnx`, `7.50 MB FP32`, `1.96M` 参数）**：
  - PyTorch vs ONNX Runtime 跨 `5×4 / 6×5 / 7×6` 最大绝对误差 **`1.07e-06`**；
  - 零泄漏 `6×5` 验证集：**`is_board = 98.33%`**、**`element_acc = 97.09%`**、**`basic6_acc = 98.34%`**、**12 标记宏 F1 `93.75%`**（`LOCKED 100% / SUPER_BLIND 100% / NAIL 100% / UNMATCHABLE 100% / THORN 98.36% / TAPE 97.67% / ENHANCED 96.69% / CLOUD 96.30% / MINUS 95.24% / COMBO_DROP 95.12%`；`POISON` 精确率/召回率均 `100%`）；纯实拍 `6×5` 验证集 **`is_board = 100.0%` / `basic6_acc = 98.42%`**；
  - 零样本跨规格纯实拍验证：**`7×6`（`64` 盘）`is_board = 98.36% / basic6 = 97.90%`**、**`5×4`（`37` 盘）`is_board = 96.22% / basic6 = 96.06%`**；
  - 真机小米 15（`jp.gungho.padEN`）完全未见盲测 `201313`（毒+妨碍+轮盘）与 Boss 固定起手暗化局 `201420`（全盘锁定/枝豆/双轮盘，经软膝提亮）均达成 **`30/30` 零错判（`is_board = 0.9997–0.9999`，`ROULETTE 5/5`、`COMBO_DROP 4/4`、`0` 误报）**。

```powershell
# 1) 采集正版经典 P&D 多规格高清双帧素材到 gitignored backups/pad_classic_training_inbox/
ml\.venv\Scripts\python.exe ml/tools/download_pad_classic_corpus.py --max-pairs 30

# 2) 构建零视频泄漏多规格数据集与 QA 可视化核验图
ml\.venv\Scripts\python.exe ml/tools/build_pad_classic_dataset.py --synth-per-real 3

# 3) RTX 4050 训练、校准 12 标记安全阈值并导出纯 FP32 ONNX 至 assets/models/pad_classic_board_v1.onnx
ml\.venv\Scripts\python.exe -m ml.train_pad_classic_board --epochs 40 --batch-size 24
```

---

## 6. 三游戏独立防回退体系（累积补丁 `≤ 15%` 封顶 + 黄金真机回归库 + 强制 A/B 门禁）

为根治迭代微调中的「灾难性遗忘（修新退旧）」，全仓库对 **神魔之塔（`tos`）**、**智龙迷城 0（`pad0`）** 与 **经典智龙迷城（`pad_classic`）** 三套模型各自独立落实了三道硬保障，并已深度接入全部 5 个训练脚本（`train_board_master_v3.py`、`train_badge_micro_v3.py`、`train_enemy_icon_v3.py`、`train_pad0_board.py`、`train_pad_classic_board.py`）：

1. **三游戏独立累积补丁自动加载 + `≤ 15%` 总权重封顶（[`ml/supplement_loader.py`](./supplement_loader.py)）**：
   - 独立目录（全部位于 `.gitignore` 忽略的 `ml/datasets/` 下）：`ml/datasets/phase4_v3/supplements/*/`（神魔）、`ml/datasets/pad0_v1/supplements/*/`（P&D 0）、`ml/datasets/pad_classic_v1/supplements/*/`（经典 P&D）；自动兼容去重历史 `supplement_*` 目录，确保以往每轮修好的难例永久留在训练回放中。
   - 当全部历史补丁合计有效采样权重超过 `--max-supplement-share`（默认 `0.15` 即 `15%`）时，按等比统一缩放补丁权重（保持各历史补丁相对优先级，绝不淹没全谱系基础训练集），并将缩放审计写入 `eval_report.json` / `summary.json`。
2. **三游戏独立只增不减「黄金真机回归库」（[`ml/tools/build_golden_regression_suites.py`](./tools/build_golden_regression_suites.py)）**：
   - 独立清单（全部 gitignored）：`ml/datasets/golden_regression/{tos,pad0,pad_classic}/manifest.json`（总计 **`246` 条**真机与多规格实拍用例，合并更新时严格保留历史登记条目）：
     - **神魔之塔（`tos` · `144` 条）**：`BoardMasterV3` `36` 盘 + `BadgeMicroV3` `36` 盘 + `EnemyIconV3` `72` 条顶栏（完整覆盖 13 段历史小米 15 视频 + 2026-12-03 加护/哥特小怪/30 格暗化血真机录屏）；
     - **智龙迷城 0（`pad0` · `42` 条）**：全部 10 盘小米 15 未见盲测盘 + 实拍验证集 + 硬负样本；
     - **经典智龙迷城（`pad_classic` · `60` 条）**：小米 15 实录（毒/妨碍/锁定/枝豆/轮盘）+ 原生 `6×5 / 7×6 / 5×4` 多规格实拍 + 硬负样本。
3. **候选暂存 + 强制新旧 `.onnx` A/B 晋级门禁（[`ml/regression_gate.py`](./regression_gate.py) + [`ml/tools/run_regression_gate.py`](./tools/run_regression_gate.py)）**：
   - 所有训练脚本均先导出至 `ml/runs/<model>/candidate_*.onnx`，经三道自动门禁全部通过后才原子覆盖 `android/app/src/main/assets/models/` 并自动备份旧版至 `ml/runs/<model>/backups/<ts>/`：
     - **门禁 ① 纯 FP32 与 `< 100 MiB` 完整性校验**；
     - **门禁 ② 验证集核心指标跌幅红线**（活跃类别 `0` 跌、校准负样本误报 `0` 增、核心精度跌幅 `≤ 0.5%–1.0%`）；
     - **门禁 ③ 黄金真机逐盘零回退 A/B 对比**（任意一条历史通过的真机用例 `PASS → FAIL`、真值格精度下滑或误报数增加，立即阻断覆盖并保持正式模型原封不动）。

```powershell
# 构建/刷新三游戏独立黄金真机回归库与累积补丁目录
ml\.venv\Scripts\python.exe ml/tools/build_golden_regression_suites.py --game all

# 对全部三游戏正式模型运行黄金真机体检，或与任意历史 Git Commit 做新旧 A/B 对比
ml\.venv\Scripts\python.exe ml/tools/run_regression_gate.py --game all
ml\.venv\Scripts\python.exe ml/tools/run_regression_gate.py --game tos --baseline-git-ref 05b2a40
```
