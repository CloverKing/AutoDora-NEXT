# 《神魔之塔》100% 纯真实双基座（`#1 BoardMasterV4` + `#2 BadgeMicroV4`）完整重训与缺口解锁作战手册

> **适用范围**：神魔之塔（`tos`）100% 纯真实双异构盘面基座 **`#1 BoardMasterV4`**（全局 2D Transformer，`67.41 MiB FP32`）、**`#2 BadgeMicroV4`**（`96×96` 双帧 `1.20×` 含格缝纯局部高频显微专家 + `#87` 盘外头像栏成员起动浮标，`29.21 MiB FP32`）以及 **`#3 EnemyIconUnifiedV4`**（43 类 ABI 无损多敌人检测/读数/种族一体化模型，`37.61 MiB FP32`）。  
> **核心原则**：**严格双锁纯真实门禁（`ml/verified_gate.py`，`status='REVIEWED' AND crop_verified=1 AND label_verified=1`，`unverified_samples_included == 0`）**；零合成盘面、零百科拼贴、零视频泄漏。每当在标定台完成新一波真机/实况素材审校后，严格按本手册的 **Wave 1 → 4 分阶段重训路线图与 6 步标准 SOP** 推进模型升级。

---

## 一、双异构纯真实基座架构与预留槽位总览

两颗模型在 [`ml/schema.py`](../ml/schema.py) 与 Android [`HybridFusionPolicy.kt`](../android/core-vision/src/main/kotlin/com/autodora/next/vision/HybridFusionPolicy.kt) 中 **100% 共享同一份 68 维盘面 Schema + `#87` 成员起动浮标接口**，未来补齐任何缺口素材时**零代码/零接口改动**即可直接触发完整重训解锁：

| 特性 | `#1 BoardMasterV4`（全局上下文主干） | `#2 BadgeMicroV4`（异构局部显微专家） |
|---|---|---|
| **架构范式** | 双帧全盘面 CNN + **动态 2D Grid Transformer** + 队伍头像栏双输入 | **零 Transformer 偏置**：三流纯局部 SE-MBConv（严格色盲高通浮雕流 + 右上 `52×52` 零步幅圆章角标流 + `96×96` `2×2` 四象限双帧主干） |
| **输入张量** | `dual_board [1, 6, R×64, C×64]`（动态 `6×5`/`6×8`）+ `team_bar [1, 6, 72, 384]` | `micro_dual_patches [B, 6, 96, 96]`（`1.20×` 含格缝单格 或 单格头像槽，统一输入！） |
| **输出张量** | `cell_probs [1, R×C, 68]` · `member_buoy_probs [1, 7]` · `member_attr_probs [1, 6, 6]` | `cell_probs [B, 68]` · `traffic_probs [B, 4]` · `mono_elem_probs [B, 6]`（严格色盲）· `portrait_buoy_probs [B, 7]`（`#87` 盘外头像槽） |
| **参数 / FP32 体积** | `17.64M` / **`67.41 MiB`** | `7.64M` / **`29.21 MiB`** |
| **端侧融合分工** | 跨格拓扑主导（`PUZZLE`、`STORM`、`BARRIER_TERRAIN`、`LIGHT_PRISON` 权重 `80%`）+ 整盘基线 | 格内精细与单槽主导（8 种族、7 角标、色盲黑白复色 `82.89%`、暗化化血、加护、音乐、红绿灯子态、弱化、单槽 `#87` 头像浮标复核） |
| **正式资产路径** | `android/app/src/main/assets/models/board_master_v4.onnx` + `board_master_meta.json` | `android/app/src/main/assets/models/badge_micro_v4.onnx` + `badge_micro_meta.json` |
| **冻结底座路径** | `ml/base_checkpoints/tos_board_master_v4_base_v{N}.pt` | `ml/base_checkpoints/tos_badge_micro_v4_base_v{N}.pt` |
| **当前状态** | **已晋级上线**（`36/36` 黄金全通，`30/39` 激活，`ICE_SEALED` 待脏标清洗置 `1.01` 安全兜底，`sha256=fa481167a8e3`） | **已晋级上线**（`36/36` 黄金全通，`29/39` 激活含 `8/8` 地形全亮，`ICE_SEALED` 同步安全兜底，纯真实黑白浮雕复色 `82.89%`，头像浮标 `0/27,917` 误报，`sha256=fe933571c42f`） |

---

## 二、全 39 项状态 + 7 角标 + `#87` 头像浮标实时覆盖状态台账

> 机器可读台账由 [`ml/tools/build_tos_badge_micro_v4_pure_real_dataset.py`](../ml/tools/build_tos_badge_micro_v4_pure_real_dataset.py) 自动维护并输出至 gitignored `ml/datasets/phase4_v4/v4_coverage_status.json`。

### 2.1 当前纯真实语料总规模（`2026-12-06` 基线）
- **棋盘规模**：`6×5_train = 3,233` 盘 / `val = 914` 盘、`6×8_train = 68` 盘 / `val = 30` 盘（**`synth_boards = 0`**，`zero_video_leakage == True`）
- **单格总计**：训练集 **`100,254` 格** / 验证集 **`28,860` 格**
- **色盲浮雕流可用纯真实 6 属珠**：**`86,448` 格**（含真实黑白盘 `195` 格，零合成）
- **盘外 `#87` 头像栏单槽**：训练集 **`5,946` 槽**（`1,082` 精审负槽 + `4` 精审正浮标槽）/ 验证集 **`1,440` 槽**
- **红绿灯 4 态子分类**：训练集 `START_GO=185 / END_STOP=183 / BOTH=1`；验证集 `START_GO=109 / END_STOP=66 / BOTH=1`（`0` 模糊丢弃）

### 2.2 待补素材并完整重训解锁的 9 项预留/待洗槽位清单（`threshold = 1.01` 安全兜底中）

| # | Schema 组与位索引 | 字段名 | 中文含义 | 当前 `train` | 当前 `val` | 解锁门槛（纯真实） | 建议补采来源与重训动作 |
|---|---|---|---|---:|---:|---|---|
| 1 | `hazards[13]` (dim `35`) | `FOAM` | **泡沫符石** | `4` | `0` | `train >= 8` 格（再补 `≥1` 盘） | 手机录到泡沫关或补 1 支 1080p 视频 → 标定入库 → 双基座完整重训 |
| 2 | `extra[13]` (dim `60`) | `FLAME_TERRAIN` | **烈焰地形** | `4` | `7` | `train >= 8` 格（再补 `≥1` 盘） | 手机或 YouTube 补 1 支烈焰地形视频进 `train` → 双基座完整重训 |
| 3 | `extra[3]` (dim `50`) | `MIASMA` | **瘴气地形** | `0` | `0` | `train >= 8` 格（`≥2` 独立视频） | 遇瘴气关手机录 5 秒静帧 → 归档标定 → 双基座完整重训 |
| 4 | `extra[8]` (dim `55`) | `MUD_SWAMP` | **泥沼地形** | `0` | `0` | `train >= 8` 格（`≥2` 独立视频） | 遇泥沼关手机录 5 秒静帧 → 归档标定 → 双基座完整重训 |
| 5 | `extra[10]` (dim `57`) | `CORRODED` | **腐化符石** | `0` | `0` | `train >= 8` 格（`≥2` 独立视频） | 遇腐化符石关手机录 5 秒静帧 → 归档标定 → 双基座完整重训 |
| 6 | `extra[9]` (dim `56`) | `BOARD_STARTING_BUOY` | **盘面格内起动浮标** | `0` | `1` | `train >= 8` 格 | 仅指落于盘面格内的浮标；遇关录屏标定后重训解锁 |
| 7 | `extra[2]` (dim `49`) | `STICKY_CORROSION` | **黏腐 / 轨迹腐蚀** | `96` | `21` | `val` 漏标清洗后 `FPR <= 0.035%` | 抽检 `va65` 未标黏腐帧补标（去除假负样本）→ 双基座重训即解锁 |
| 8 | `extra[5]` (dim `52`) | `LIGHT_PRISON` | **连环光牢 / 激光束** | `9` | `0` | 扩至 `≥3` 独立视频防误报 | 现端侧已有 `detectLaserBeamLines` 零误报 CV 接管；多录几支不同色激光关后重训解锁 |
| 9 | `hazards[3]` (dim `25`) | `ICE_SEALED` | **冰封符石（3 回合紫晶冰块）** | `0`（原 `109` 脏标待清） | `0`（原 `30` 脏标待清） | 清除误标正常暗珠并补真冰封晶块 `≥20` 格 | `2026-12-06` 实机排查发现原 `v2_train/val_haz_p0/ice_sealed` `139` 格实为普通暗珠，已紧急置 `1.01` 兜底；下次全量重训前须彻底剔除脏标并补采真实冰封晶块（同步清理 `v2_val_v1/thorn_img1` 2 格色盲珠验证误标） |

> **同步扩容推荐项**（已上线但未来有新真机素材强烈建议顺手并入完整重训）：
> - **`#87` 队伍头像栏成员起动浮标**（目前仅 `4` 槽正样本，集中在暗属）：多补水/火/木/光 4 属不同队伍的真机浮标视频，可让 `#1` + `#2` 双模型在全 6 色队伍起动浮标上都达到 `99%+`；
> - **真实 `6×8` 违建盘面**（当前 `68` 训 / `30` 验）与 **真实黑白符石 `BLACK_WHITE`**（当前 `209` 训 / `85` 验）。

---

## 三、未来补齐真机素材后的「标准 6 步完整重训 SOP」

每次你提供新一批手机录屏/截图（含上述缺口机制）后，严格按以下 6 步顺序执行：

### Step 1：归档新真机素材 / 存量语料挖掘并抽取纯净双帧（零黄金泄漏）
```powershell
$env:PYTHONPATH="."
# A) 标准化三游戏三源素材摄取（附件上传 / 手机拉取 / --download-url 互联网下载；自动剔除 AutoDora 路径标记帧并入列 Stage-1 RAW_SCENE）
.\ml\.venv\Scripts\python.exe -u ml/tools/ingest_user_game_media.py --input "<video-or-screenshot>" --game tos --origin phone_pull
.\ml\.venv\Scripts\python.exe -u ml/tools/ingest_user_game_media.py --download-url "<YouTube-URL>" --game tos --origin youtube_download --delete-raw-after-ingest

# B) 存量语料库与历史长视频挖掘（Batch P1 5 组 v4 全屏语料湖 + 20261125 精选全屏截图 + Batch P2 18 支历史 .mp4 Smart Sampler V2 重抽；显式跳过仅裁条旧批次 legacy_tos_yt_longtail_1080p）
.\ml\.venv\Scripts\python.exe -u ml/tools/mine_stock_enemy_skill_corpus.py --dry-run --p1-budget 380
.\ml\.venv\Scripts\python.exe -u ml/tools/mine_stock_enemy_skill_corpus.py --apply --p1-budget 380
```

### Step 2：启动三游戏物理隔离 · 顺序有条件两阶段标定工作台（`⓪` 前置放行 → `①/②` 精标 + `🧩 专项标定区` + `/dossier`）
```powershell
$env:NO_PROXY="127.0.0.1,localhost"; $env:HTTP_PROXY=""; $env:HTTPS_PROXY=""; $env:PYTHONPATH="."
# 启动统一 V4 三游戏隔离顺序标定工作台 (http://127.0.0.1:7870，内置 /dossier 128 项权威敌技检索档案)
powershell -ExecutionPolicy Bypass -File ml\start-annotator.ps1 -OpenBrowser
# 1) 顶栏选择目标游戏（神魔之塔 tos / 智龙迷城 0 pad0 / 经典智龙迷城 pad_classic，三游戏完全隔离）
# 2) 必须先在「⓪ 原始抽帧质检」确认双帧清晰稳定、校准分区框后按 Enter 放行 (crop_verified=1)，方可解锁后续步骤（未过 ⓪ 的历史脏数据 100% 屏蔽）
# 3) 在神魔「① 版面与队伍浮标精标」（含 6 槽队伍头像与 #87 起动浮标、统一 4 态冻结/冰封与 1–3 层石化/凝结、加护/音乐留底与全地形纯实图画笔）与「② 敌技顶栏框标 (141→128 项逐项审校终版：102 转珠 + 26 非转珠硬负，含 3 类 7 种族直读与双图实貌浮窗)」确认后按 Enter 保存 (label_verified=1)；可选使用「🧩 专项标定区」（已过⓪单格聚类速刷 / PP-OCRv5 零手打弹窗核验）
```

### Step 3：一键导出双锁认证纯净训练集（`verified_export_certificate.json`）与重建 43 类无损图标库
```powershell
$env:NO_PROXY="127.0.0.1,localhost"; $env:HTTP_PROXY=""; $env:HTTPS_PROXY=""; $env:PYTHONPATH="."
# 1) 仅导出同时满足 crop_verified=1 & label_verified=1 & REVIEWED 的样本（0 伪标签混入），同步输出索引化 team_bar_idx 与真实 48×64 icon_digits_{train,val}.npz，并签发训练证书
.\ml\.venv\Scripts\python.exe -u -m ml.tools.v3_annotator export-v4 --out ml/datasets/verified_v4

# 2) 按最新 128 项审查名录无损重建 43 类敌技图标银行（36 活跃类 336 枚无损 PNG + 7 退役保留槽空置 + hard_neg_official_26/ 87 枚官方非转珠硬负，跨类污染 = 0）
.\ml\.venv\Scripts\python.exe -u ml/tools/build_v3_icon_bank.py
```
> **K.1 必改工程先决保障（已全部落地）**：
> 1. `exporter.py`：`boards_6x5/6x8` 同步紧凑保存 `team_bar_a/b` + `team_bar_idx`（`#1 BoardMasterV4` 不再丢失 `#87` 头像浮标），真实裁剪 `48×64` `icon_digits_{train,val}.npz`（`#3 EnemyIconUnifiedV4` 读数头端到端接入真实审校数字切片），并升级 **`assign_stratified_video_splits` 稀缺机制视频级零泄漏分层切分**（确保单视频稀缺机制 100% 进 `train`、多视频稀缺机制与纯负顶栏同时覆盖 `train/val`）；
> 2. `train_board_master_v4.py` & `train_badge_micro_v4.py`：若某次认证导出尚未含 `6×8` 审校盘，安全跳过 `6×8` 加载而绝不误用 `6×5` 30 格数组冒充 48 格；并在小验证集（`pos_cnt < 60`）下取零误报近峰值区间中位保守阈值，避免如 `BLESSED_SHIELD` 飙升至 `0.991` 导致召回骤降；
> 3. `build_v3_icon_bank.py`、`train_enemy_icon_v4.py` & `regression_gate.py`：以像素复核后的 **21 枚 3 类 7 种族映射**（`ICON_RACE_SHIELD` / `ICON_FORBID_ALL` 避消 7 种族彩虹盾 / `ICON_PUZZLE` 7 种族拼图）同时监督 `race8` 头，自动将 `hard_neg_official_26/` 全部 26 项非转珠官方图标并入硬负池；Phase B 同步采用 **实拍+程序化 `0..99` 数字防遗忘混训** 与 **合成/实拍数字双轨评测**；`regression_gate.py` 严格按白名单 `RETIRED_ENEMY_ICON_V4_CLASSES`（7 退役空 ABI 槽）校验 `36/36` 活跃类 100% 零误报与合成/实拍数字双轨指标（绝不放松黄金真机零回退底线）；
> 4. `build_golden_regression_suites.py`：自动过滤旧库中误标正常暗珠的 `ice_sealed`（139 格）与 `thorn_img1`（2 格）脏标，并增量纳入 128 项审校顶栏黄金回归集 `tos_enemy_icon_v4_audited`。
> 5. **强制门禁（`ml/verified_gate.py`）**：五大训练脚本默认强制校验 `--data-dir` 下的 `verified_export_certificate.json`（`unverified_samples_included == 0`），严禁绕过 `--allow-unverified` 晋级生产模型！

### Step 4：完整重训 `#1 BoardMasterV4` 基座（从头全量 55 轮，纯 `FP32` 导出）
```powershell
$env:NO_PROXY="127.0.0.1,localhost"; $env:HTTP_PROXY=""; $env:HTTPS_PROXY=""; $env:PYTHONPATH="."
$env:PYTORCH_CUDA_ALLOC_CONF="max_split_size_mb:128"
# 从零完整重训（强制通过 verified_v4 双锁证书门禁，RTX 4050 ~50 分钟，显存 ~3.3 GB）
.\ml\.venv\Scripts\python.exe -u ml/train_board_master_v4.py --data-dir ml/datasets/verified_v4 --epochs 55 --batch-size 12 --lr 1.0e-3 --promote-to-assets
```

### Step 5：完整重训 `#2 BadgeMicroV4` 基座（从头全量 42 轮，纯 `FP32` 导出）
```powershell
$env:NO_PROXY="127.0.0.1,localhost"; $env:HTTP_PROXY=""; $env:HTTPS_PROXY=""; $env:PYTHONPATH="."
$env:PYTORCH_CUDA_ALLOC_CONF="max_split_size_mb:128"
# 从零完整重训（共享同一份 verified_v4 双锁认证集，RTX 4050 ~20 分钟，显存 ~2.2 GB）
.\ml\.venv\Scripts\python.exe -u ml/train_badge_micro_v4.py --data-dir ml/datasets/verified_v4 --epochs 42 --batch-size 64 --samples-per-epoch 24000 --lr 1.2e-3 --promote-to-assets
```

### Step 5B：完整重训 `#3 EnemyIconUnifiedV4`（43 类 ABI 清洗版，Phase A 12 轮 + Phase B 18 轮）
```powershell
$env:NO_PROXY="127.0.0.1,localhost"; $env:HTTP_PROXY=""; $env:HTTPS_PROXY=""; $env:PYTHONPATH="."
$env:PYTORCH_CUDA_ALLOC_CONF="max_split_size_mb:128"
# 强制校验 verified_v4 双锁证书 + 无损 336 精灵银行 + hard_neg_official_26/ 硬负池 + 3 类 7 种族监督
# RTX 4050 6 GB 务必使用 --batch-size 4 --grad-accum 3（保持峰值显存 ~3.2 GB，避免 WDDM 共享内存抖动）
.\ml\.venv\Scripts\python.exe -u ml/train_enemy_icon_v4.py --data-dir ml/datasets/verified_v4 --pretrain-epochs 12 --joint-epochs 18 --batch-size 4 --grad-accum 3 --promote-to-assets
```

### Step 6：全三游戏黄金真机总检、冻结新版只读底座、同步文档与提交 `dev`
```powershell
$env:NO_PROXY="127.0.0.1,localhost"; $env:HTTP_PROXY=""; $env:HTTPS_PROXY=""; $env:PYTHONPATH="."
# 1) 刷新黄金真机回归库（自动过滤历史脏标 + 纳入 128 项审校顶栏）并全量体检（零回退！）
.\ml\.venv\Scripts\python.exe -u ml/tools/build_golden_regression_suites.py --game all
.\ml\.venv\Scripts\python.exe -u ml/tools/run_regression_gate.py --game all
# 2) 冻结新一版 SHA-256 不可变基座（递增 --version v2 / v3 ...）
.\ml\.venv\Scripts\python.exe ml/tools/freeze_base_checkpoints.py --model tos_board_master_v4 --version v2 --force
.\ml\.venv\Scripts\python.exe ml/tools/freeze_base_checkpoints.py --model tos_badge_micro_v4 --version v2 --force
.\ml\.venv\Scripts\python.exe ml/tools/freeze_base_checkpoints.py --model tos_enemy_icon_v4 --version v3 --force
# 3) 全量 Python ML + Android JVM 单元测试
.\ml\.venv\Scripts\python.exe -m unittest discover -s ml/tests -p "test_*.py" -v
.\android\build-android.ps1 :core-vision:testDebugUnitTest
```
最后同步更新本手册第 2 节状态表、`README.md`、`docs/ARCHITECTURE.md`、`ml/README.md`，提交至 `origin/dev`。

---

## 三点五、128 项审查后分阶段模型重训波次路线图（Wave 1 → 4）

| 波次 | 触发门槛（双锁 `REVIEWED`） | 重训模型与方式 | 目标验收指标与晋级门禁 |
| :--- | :--- | :--- | :--- |
| **Wave 1**（当前即刻可跑） | 已审校 `UPPER_STRIP ≥ 205` 条 + 无损 336 精灵库 + `hard_neg_official_26/` 87 枚硬负 | **`#3 EnemyIconUnifiedV4` v3**（Phase A 12 + Phase B 18，从头纯净重训） | `36/36` 活跃类零误报、`26/26` 非转珠 `FP = 0`、3 类 7 种族 `race8 ≥ 98%`、第 43 类 `ICON_VOID_MARK` 激活、`72/72` + 审校黄金零回退 |
| **Wave 2**（Batch P1+P2 审校后） | 标定台完成存量 Batch P1+P2 审校（`UPPER_STRIP ≥ 500`、`BOARDS ≥ 650`、`6×8 ≥ 20`） | **`#3 EnemyIconUnifiedV4` v4** + **`#1 BoardMasterV4` v2** + **`#2 BadgeMicroV4` v2** 三模同步全量重训 | 43 类实拍顶栏翻倍、解锁真实 `ICE_SEALED`（0 脏标）、`FOAM / FLAME / MIASMA / MUD_SWAMP / CORRODED / LIGHT_PRISON` 等长尾盘面头、`36/36` + 黄金全通 |
| **Wave 3**（Batch P3 长尾补采后） | 对照 `batch_p3_gap_report.json` 补采 `< 5` 样本稀缺敌技并通过标定台双锁确认 | **三模增量 / 全量精修**（或按需挂载 `LoRA` 热验证后合入主干） | 高频与中频敌技实拍覆盖 `≥ 90%`、真机录屏端到端解盾零误报 |
| **Wave 4**（日常双轨持续飞轮） | App 日常游玩导出 ZIP / 手机新录屏经 `ingest_user_game_media.py` 入列标定 | 按季度或版本大更周期滚动刷新 `verified_v4` 与冻结底座 `base_v{N}` | 严格通过三道 `regression_gate.py` 黄金 A/B 门禁后方可晋级 `assets/models/` |

---

## 四、预留参数与扩展接口速查表

两套训练脚本（[`ml/train_board_master_v4.py`](../ml/train_board_master_v4.py) 与 [`ml/train_badge_micro_v4.py`](../ml/train_badge_micro_v4.py)）统一预留以下完整 CLI 开关：

| 参数开关 | 默认值 (`#1` / `#2`) | 用途说明 |
|---|---|---|
| `--epochs` | `55` / `42` | 完整重训总轮数（随语料增长可上调至 `60–70` / `48–55`） |
| `--batch-size` | `12` / `64` | RTX 4050 6 GB 零 OOM 最优批大小 |
| `--samples-per-epoch` | 全盘 / `24000` | `#2` 每轮类别均衡采样单格+头像槽总数 |
| `--lr` | `1.0e-3` / `1.2e-3` | AdamW 初始学习率（余弦退火至 `2%`） |
| `--stage2-finetune` + `--resume-ckpt` | `False` / `None` | 可选断点续训或微调精修模式（默认从零完整重训） |
| `--max-supplement-share` | `0.15` | 历史补丁总采样占比封顶红线（防灾难性遗忘） |
| `--promote-to-assets` | `False` | 训练完成后自动过三道黄金 A/B 门禁并原子晋级至 `assets/models/` |
| `--lora-name` + `--base-ckpt` + `--lora-rank` | 关闭 (`""`) | 保留双层多 LoRA 快速热验证/紧急热修通道（零改动兼容 `merge_loras_and_export.py`） |
