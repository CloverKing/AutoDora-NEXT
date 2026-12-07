# 《神魔之塔》100% 纯真实双基座（`#1 BoardMasterV4` + `#2 BadgeMicroV4`）完整重训与缺口解锁作战手册

> **适用范围**：神魔之塔（`tos`）100% 纯真实双异构盘面基座 **`#1 BoardMasterV4`**（全局 2D Transformer，`67.41 MiB FP32`）与 **`#2 BadgeMicroV4`**（`96×96` 双帧 `1.20×` 含格缝纯局部高频显微专家 + `#87` 盘外头像栏成员起动浮标，`29.21 MiB FP32`）。  
> **核心原则**：**严格 100% 纯真实（`0` 合成盘面、`0` 百科拼贴、`0` 视频泄漏）**；每当未来收集到缺失机制的真机录屏/截图后，**对 `#1` 与 `#2` 两颗基座模型同步执行完整重训（Full Base Retrain）**，同时保留全部接口、槽位、参数与可选多 LoRA 扩展能力。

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

### Step 1：归档新真机素材并抽取纯净双帧（零黄金泄漏）
```powershell
# A) 若为手机本地录屏：放入 backups/tos_user_recordings/<YYYYMMDD_tag>/ 并通过纯屏清洗或归档脚本提取
$env:PYTHONPATH="."
.\ml\.venv\Scripts\python.exe -u ml/tools/archive_and_ingest_user_tos_media.py

# B) 若需补充 1080p YouTube 实况视频（纯游戏屏裁切 + 自动 col0/col5 对齐门控）
.\ml\.venv\Scripts\python.exe -u ml/tools/fetch_tos_board_gap_youtube_1080p.py --round3 --per-query 2 --max-total-videos 16
```

### Step 2：启动三游戏物理隔离 · 顺序有条件两阶段标定工作台（`⓪` 前置放行 → `①/②` 精标 + `🧩 专项标定区`）
```powershell
$env:NO_PROXY="127.0.0.1,localhost"; $env:HTTP_PROXY=""; $env:HTTPS_PROXY=""; $env:PYTHONPATH="."
# 启动统一 V4 三游戏隔离顺序标定工作台 (http://127.0.0.1:7870)
powershell -ExecutionPolicy Bypass -File ml\start-annotator.ps1 -OpenBrowser
# 1) 顶栏选择目标游戏（神魔之塔 tos / 智龙迷城 0 pad0 / 经典智龙迷城 pad_classic，三游戏完全隔离）
# 2) 必须先在「⓪ 原始抽帧质检」确认双帧清晰稳定、校准分区框后按 Enter 放行 (crop_verified=1)，方可解锁后续步骤（未过 ⓪ 的历史脏数据 100% 屏蔽）
# 3) 在神魔「① 版面与队伍浮标精标」（含独立 6 槽队伍头像与 #87 起动浮标卡、无重复 7 大纯实图分区卡、零下拉框）与「② 敌技顶栏框标 (全百科119项·8分类+原位浮窗)」确认后按 Enter 保存 (label_verified=1)；可选使用「🧩 专项标定区」（已过⓪单格聚类速刷 / PP-OCRv5 全自动零手打敌技弹窗核验）
```

### Step 3：一键导出双锁认证纯净训练集（`verified_export_certificate.json`）
```powershell
$env:NO_PROXY="127.0.0.1,localhost"; $env:HTTP_PROXY=""; $env:HTTPS_PROXY=""; $env:PYTHONPATH="."
# 仅导出同时满足 crop_verified=1 & label_verified=1 & REVIEWED 的样本（0 伪标签混入），并签发训练证书
.\ml\.venv\Scripts\python.exe -u -m ml.tools.v3_annotator export-v4 --out ml/datasets/verified_v4
```
> **强制门禁（`ml/verified_gate.py`）**：五大训练脚本默认强制校验 `--data-dir` 下的 `verified_export_certificate.json`（`unverified_samples_included == 0`），严禁未审校伪标签混入重训！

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

### Step 6：全三游戏黄金真机总检、冻结新版只读底座、同步文档与提交 `dev`
```powershell
$env:NO_PROXY="127.0.0.1,localhost"; $env:HTTP_PROXY=""; $env:HTTPS_PROXY=""; $env:PYTHONPATH="."
# 1) 全三游戏 5 颗正式模型 246+ 黄金用例体检（零回退！）
.\ml\.venv\Scripts\python.exe -u ml/tools/run_regression_gate.py --game all
# 2) 冻结新一版 SHA-256 不可变基座（递增 --version v2 / v3 ...）
.\ml\.venv\Scripts\python.exe ml/tools/freeze_base_checkpoints.py --model tos_board_master_v4 --version v2 --force
.\ml\.venv\Scripts\python.exe ml/tools/freeze_base_checkpoints.py --model tos_badge_micro_v4 --version v2 --force
# 3) 全量 Python ML + Android JVM 单元测试
.\ml\.venv\Scripts\python.exe -m unittest discover -s ml/tests -p "test_*.py" -v
.\android\build-android.ps1 :core-vision:testDebugUnitTest
```
最后同步更新本手册第 2 节状态表、`README.md`、`docs/ARCHITECTURE.md`、`ml/README.md`，提交至 `origin/dev`。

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
