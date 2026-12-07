# AutoDora-NEXT 三游戏统一训练命令与日志输出规范（`TRAINING_LOG_SPEC`）

> 适用范围：神魔之塔（`tos`）、《智龙迷城 0》（`pad0`）、经典《智龙迷城》（`pad_classic`）全部 5 个主力训练脚本及两级多 LoRA 微调管线。  
> 核心实现：[`ml/train_logger.py`](../ml/train_logger.py)（`UnifiedTrainLogger`）。

---

## 一、每个模型的训练命令是不是固定的？

**入口脚本与默认参数是固定的，超参数与运行模式可通过命令行开关灵活覆盖。**

所有训练统一使用项目隔离虚拟环境 `.\ml\.venv\Scripts\python.exe` 并加 **`-u`**（关闭 Python 输出缓冲，保证 Windows 终端和日志文件逐行实时刷新）：

### 1.1 五大主力模型标准训练命令总表

| 游戏 | `model_key` | 标准全量训练命令（默认配置） | 默认训练产物目录（gitignored） | 晋级正式目录方式 |
|---|---|---|---|---|
| **神魔之塔 (`tos`)** | `tos_enemy_icon_v4` | `.\ml\.venv\Scripts\python.exe -u ml/train_enemy_icon_v4.py --pretrain-epochs 15 --joint-epochs 22 --batch-size 6 --grad-accum 2 --dynamic-per-epoch 2000` | `ml/runs/enemy_icon_v4/` | 加 `--promote-to-assets`（先过黄金门禁再覆写） |
| **神魔之塔 (`tos`)** | `tos_board_master_v4` | `.\ml\.venv\Scripts\python.exe -u ml/train_board_master_v4.py --epochs 55 --batch-size 12 --lr 1.0e-3` | `ml/runs/board_master_v4/` | 加 `--promote-to-assets`（先过黄金门禁再覆写） |
| **神魔之塔 (`tos`)** | `tos_badge_micro_v4` | `.\ml\.venv\Scripts\python.exe -u ml/train_badge_micro_v4.py --epochs 42 --batch-size 64 --samples-per-epoch 24000 --lr 1.2e-3` | `ml/runs/badge_micro_v4/` | 加 `--promote-to-assets`（先过黄金门禁再覆写） |
| **智龙迷城 0 (`pad0`)** | `pad0_board_v1` | `.\ml\.venv\Scripts\python.exe -u ml/train_pad0_board.py --epochs 36 --batch-size 24 --lr 1.2e-3` | `ml/runs/pad0_board_v1/` | 结束自动跑黄金门禁，全通才覆写 |
| **经典智龙迷城 (`pad_classic`)** | `pad_classic_board_v1` | `.\ml\.venv\Scripts\python.exe -u ml/train_pad_classic_board.py --epochs 38 --batch-size 24 --lr 1.2e-3` | `ml/runs/pad_classic_board_v1/` | 结束自动跑黄金门禁，全通才覆写 |

> **神魔纯真实双基座完整重训手册**：新增真机素材后对 `#1 BoardMasterV4` 与 `#2 BadgeMicroV4` 同步完整重训的 6 步 SOP、8 项预留缺口槽位状态表与解锁门槛详见 **[`docs/TOS_V4_FULL_RETRAIN_PLAYBOOK.md`](./TOS_V4_FULL_RETRAIN_PLAYBOOK.md)**。

### 1.2 通用扩展参数（全部 5 个训练脚本统一支持）

- **专项 LoRA 微调模式**（不破坏冻结基础模型，只训练几百 KB 专项外挂）：
  ```powershell
  --lora-name <专项名> --base-ckpt ml/base_checkpoints/<model_key>_base_v1.pt --lora-rank 8 --lora-alpha 16
  ```
- **累积历史补丁总权重上限**（防灾难性遗忘，默认 `0.15` 即 `≤ 15%`）：
  ```powershell
  --max-supplement-share 0.15
  ```
- **多 LoRA 融合导出 & 黄金门禁验证**：
  ```powershell
  # 试跑融合与黄金 A/B 门禁（不改动正式 assets/models/）
  .\ml\.venv\Scripts\python.exe -u ml/tools/merge_loras_and_export.py --model <model_key> --dry-run

  # 正式融合、过门禁并晋级至 android/app/src/main/assets/models/
  .\ml\.venv\Scripts\python.exe -u ml/tools/merge_loras_and_export.py --model <model_key>

  # 独立运行三游戏黄金真机体检 / 与任意历史 Git Commit 做 A/B 对比
  .\ml\.venv\Scripts\python.exe -u ml/tools/run_regression_gate.py --game all
  ```

> 注：历史 V3 脚本（`train_board_master_v3.py`、`train_enemy_icon_v3.py`、`train_icon_digit_v3.py`）仅保留作兼容参考，后续神魔迭代统一使用 V4 脚本与 `#2 BadgeMicro`。

---

## 二、统一日志输出格式规范

所有 5 个训练脚本均已接入 [`ml/train_logger.py`](../ml/train_logger.py) 的 `UnifiedTrainLogger`，彻底消除各脚本零散 `print` 差异。

### 2.1 单行通用模板（5 列管道符分隔）

```text
YYYY-MM-DD HH:MM:SS | LEVEL | <game>:<model_key>       | <TAG>       | key1=val1 key2=val2 ...
```

| 列位 | 宽度/格式 | 含义与取值规则 |
|---|---|---|
| **第 1 列：时间戳** | `YYYY-MM-DD HH:MM:SS` | 本地墙上时间，精确到秒 |
| **第 2 列：日志级别** | `5` 字符左对齐 | `INFO`（正常进展）、`WARN`（门禁阻断或告警）、`ERROR`（异常终止） |
| **第 3 列：作用域** | `24` 字符左对齐 `<game>:<model_key>` | 例如 `tos:tos_enemy_icon_v4`、`tos:tos_board_master_v4`、`pad0:pad0_board_v1`、`pad_classic:pad_classic_board_v1` |
| **第 4 列：事件标签** | `11` 字符左对齐 `<TAG>` | 固定 9 大生命周期事件标签（见下表） |
| **第 5 列：键值对载荷** | `key=val` 空格分隔 | 布尔固定输出 `YES`/`NO`；极小/极大浮点数（`< 1e-3` 或 `>= 1e6`）自动用科学计数法 `1.23e-04`，常规小数保留 4 位；含空格的值自动加双引号 |

### 2.2 九大标准事件标签（`TAG`）与日志样例

按单次完整训练的先后顺序，固定输出以下 9 类事件：

| 顺序 | `TAG` | 触发时机 | 典型输出样例 |
|---|---|---|---|
| 1 | `RUN_START` | 启动训练时（首行） | `2026-12-05 00:10:02 \| INFO  \| tos:tos_enemy_icon_v4    \| RUN_START   \| run_id=20261205_001002 device=cuda amp=bfloat16 params=9.79M mode=full lora=OFF cmd="ml/train_enemy_icon_v4.py --pretrain-epochs 12 ..." topk=12 strip=448x768 lr=1.20e-03` |
| 2 | `DATA` | 数据集加载完成 | `2026-12-05 00:10:15 \| INFO  \| tos:tos_enemy_icon_v4    \| DATA        \| train_real=3182 mined_tr=274 mined_va=82 dyn_per_ep=2000 val_strips=1213 val_neg=527 multi3_val=84 supp_share=6.42%` |
| 3 | `PHASE_START` | 进入训练阶段前 | `2026-12-05 00:10:16 \| INFO  \| tos:tos_enemy_icon_v4    \| PHASE_START \| phase=phaseA_roi epochs=12 samples_per_ep=12000 real_boxes=1984 lr_2d=1.68e-03 lr_trunk=6.00e-04 lr_digit=2.16e-04` |
| 4 | `STEP` | 每轮内周期心跳（每 40/60/90/150 步及末步） | `2026-12-05 00:11:04 \| INFO  \| tos:tos_enemy_icon_v4    \| STEP        \| phase=phaseB_joint ep=01/16 step=150/864 lr=1.50e-03 l1=0.6124 l2=2.1480 vram_gb=4.21 elapsed_s=48.2 eta_s=229.0` |
| 5 | `EPOCH` | 每轮结束并在 `.eval()` 验证完成后 | `2026-12-05 00:15:30 \| INFO  \| tos:tos_enemy_icon_v4    \| EPOCH       \| phase=phaseB_joint ep=04/16 lr=1.34e-03 l1=0.1420 l2=0.8125 macro_f1=0.9120 cls43_acc=0.9580 bg_veto=0.9867 elem6_exact=0.9412 strict_acc=0.9920 ench_acc=0.9850 digit_acc=0.9910 race7_acc=0.9880 multi3_rec=0.9340 neg_fp=2/527 score=0.9354 best=YES ep_s=265.4` |
| 6 | `BEST_SAVED` | `best=YES` 时落盘最佳权重/LoRA | `2026-12-05 00:15:31 \| INFO  \| tos:tos_enemy_icon_v4    \| BEST_SAVED  \| phase=phaseB_joint ep=4 score=0.9354 path=ml\runs\enemy_icon_v4\enemy_icon_v4_best.pt` |
| 7 | `EXPORT` | 导出纯 FP32 ONNX、数值误差校验与 4T 测速完成 | `2026-12-05 01:12:08 \| INFO  \| tos:tos_enemy_icon_v4    \| EXPORT      \| onnx_mb=37.57 parity=1.18e-04 cpu_4t_ms=64.2 active_zero_fp=42/42 cal_neg_fp=0/527 elem6_exact=0.9520 digit_acc=0.9925 race7_acc=0.9910 multi3_rec=0.9510 path=ml\runs\enemy_icon_v4\candidate_enemy_icon_v4.onnx` |
| 8 | `GATE` | 黄金真机 A/B 防回退门禁裁决 | `2026-12-05 01:12:45 \| INFO  \| tos:tos_enemy_icon_v4    \| GATE        \| verdict=PASS_PROMOTED golden=72/72 regressions=0 improvements=3 report=ml\runs\enemy_icon_v4\ab_gate_report.json` |
| 9 | `RUN_END` | 整次训练结束（末行） | `2026-12-05 01:12:46 \| INFO  \| tos:tos_enemy_icon_v4    \| RUN_END     \| status=OK best_ep=15 total_s=3764.2 log=...\train.log csv=...\metrics.csv jsonl=...\events.jsonl onnx_mb=37.57` |

---

## 三、自动落盘文件地图（全部同步写出）

每次训练开始时，`UnifiedTrainLogger` 会自动在对应的 `ml/runs/<model>/` 下同步维护 **4 份实时日志/指标文件**，加上训练收尾的 **2 份深度评估报告**：

| 文件路径 | 更新频率 | 用途说明 |
|---|---|---|
| `ml/runs/<model>/train.log` | 每条日志实时追加 | **本次最新运行**的纯文本完整日志（与终端输出逐字一致） |
| `ml/runs/<model>/logs/<YYYYMMDD_HHMMSS>.log` | 每条日志实时追加 | **历史永久归档日志**，每次训练独立编号，永不覆盖旧记录 |
| `ml/runs/<model>/metrics.csv` | 每个 `EPOCH` 实时落盘 | **每轮一行的宽表 CSV**（自动扩展列），可直接用 Excel / pandas 画 Loss 与精度曲线 |
| `ml/runs/<model>/events.jsonl` | 每条事件实时追加 | **机器可读结构化事件流**（每行一个 JSON：`ts/level/game/model_key/tag/fields`） |
| `ml/runs/<model>/summary.json` 或 `eval_report.json` | 训练结束时写出 | 逐类阈值、逐类 Precision/Recall/F1、补丁占比审计、ONNX 精度/延迟汇总 |
| `ml/runs/<model>/ab_gate_report.json` | 过黄金门禁时写出 | 新旧模型在黄金真机回归套件上的逐条用例对比明细（含提升项与回退项） |

---

## 四、日志字段完整说明词典

### 4.1 通用字段（所有 5 个模型均包含）

| 字段名 | 所属标签 | 含义 | 正常目标 / 告警红线 |
|---|---|---|---|
| `run_id` | `RUN_START` | 本次运行唯一时间戳编号（`YYYYMMDD_HHMMSS`），对应 `logs/<run_id>.log` | — |
| `device` / `amp` | `RUN_START` | 训练硬件（`cuda`/`cpu`）与混合精度类型（RTX 4050 默认 `bfloat16`） | GPU 训练必须为 `device=cuda` |
| `params` | `RUN_START` | 模型总参数量（单位 `M` 百万） | 单模型 FP32 体积 ≈ `params × 4 MB`，须 `< 100 MiB` |
| `mode` / `lora` | `RUN_START` | `full`（全量从头训练）、`stage2`（断点续训）、`lora`（仅训 LoRA 适配器）；`lora` 为专项名或 `OFF` | LoRA 模式仅更新低秩权重 |
| `cmd` | `RUN_START` | 触发本次训练的完整 CLI 命令与参数，确保实验 100% 可复现 | — |
| `supp_packs` / `supp_share` | `DATA` | 自动加载的历史累积补丁包个数，以及补丁有效采样占比 | 硬封顶 `≤ 15.00%`（防止修新退旧） |
| `phase` | `PHASE_START` / `STEP` / `EPOCH` | 当前阶段名：单阶段模型固定为 `main`；`EnemyIconUnifiedV4` 分为 `phaseA_roi` 与 `phaseB_joint` | — |
| `ep` / `step` | `STEP` / `EPOCH` | 当前轮次 `当前/总轮数`、当前批进度 `当前批/总批数` | — |
| `lr` | `STEP` / `EPOCH` | 当前优化器主参数组学习率（余弦退火随轮次平滑下降） | 末轮降至初值约 `2%–3%` |
| `vram_gb` | `STEP` | CUDA 实时显存占用（GB） | RTX 4050 6GB 建议 `< 5.5 GB`，防止 OOM |
| `elapsed_s` / `eta_s` | `STEP` | 当前轮已耗时（秒）与当前轮剩余预计耗时（秒） | — |
| `score` / `best` | `EPOCH` | 模型综合选优总分；`best=YES` 表示刷新历史最佳并触发 `BEST_SAVED` | 总体应随轮次稳步上升 |
| `ep_s` | `EPOCH` | 该轮训练 + 验证总耗时（秒） | — |
| `onnx_mb` | `EXPORT` / `RUN_END` | 导出纯 `FP32` ONNX 文件大小（MB） | 严控 `< 100.0 MB`（GitHub 单文件上限） |
| `parity` | `EXPORT` | PyTorch 与 ONNX Runtime CPU 推理输出最大绝对误差 | 常规 `< 1.00e-05`；Top-12 检测模型 `< 5.00e-04` |
| `verdict` | `GATE` | 门禁结果：`PASS_PROMOTED`（全通并覆盖正式资产）或 `BLOCKED`（拦截，正式模型原封不动） | 任何回退必出 `WARN \| ... \| GATE \| verdict=BLOCKED` |
| `golden` / `regressions` / `improvements` | `GATE` | 黄金真机套件通过数 `通过/总数`、相较旧版退化用例数、相较旧版修复用例数 | 晋级硬标准：`regressions=0` |
| `status` / `best_ep` / `total_s` | `RUN_END` | 运行终态（`OK`/`ERROR`）、最佳轮次号、全程总耗时（秒） | — |

---

### 4.2 神魔之塔 `#3 EnemyIconUnifiedV4`（`tos:tos_enemy_icon_v4`）专属字段

覆盖 **7 项并发全能考核指标**（`43` 类敌技含 `ICON_VOID_MARK` 虛之印記 + `BACKGROUND` 否决 + `6` 属多标签 + 严格/强化 `+` + `0..99` 数字/算符/单位 + `7` 种族盾 + `2–3` 敌并发）：

| 字段名 | 出现标签 | 含义 | 目标基准 / 异常红线 |
|---|---|---|---|
| `l1` / `l2` | `STEP` / `EPOCH` | `l1` = Stage-1 热力图定位与框回归损失；`l2` = Stage-2 2D+1D 联合复核损失 | `l1 < 0.20`、`l2 < 1.20`（若 `l1` 卡在 `> 1.5` 说明 Stage-1 未收敛） |
| `macro_f1` | `EPOCH` | `42` 类敌技在独立验证集上阈值 `0.50` 时的条带级宏平均 F1 | 目标 **`≥ 0.90`**（旧 8 槽 1D 版仅 `0.71`） |
| `cls43_acc` | `EPOCH` | Stage-2 对真实前景敌技框的 `42` 类分类准确率（不含漏杀成 `BACKGROUND`） | 目标 **`≥ 0.94`**（若 `< 0.85` 说明 Stage-2 在错杀真图标） |
| `bg_veto` | `EPOCH` | Stage-2 对真机怪物躯干/UI/CD 硬负样本框正确判定为 `class 42 BACKGROUND` 的召回率 | 目标 **`≥ 0.97`** |
| `elem6_exact` | `EPOCH` | `6` 属性多标签（水/火/木/光/暗/心）**全 6 位同时完全匹配**的严格准确率 | 目标 **`≥ 0.92`**（旧 1D 版仅 `0.71`） |
| `strict_acc` / `ench_acc` | `EPOCH` | 严格盾边界（`is_strict`）与强化 `+` 标识（`is_enchanted`）二分类准确率 | 目标 **`≥ 0.97`** |
| `digit_acc` / `digit_op` / `digit_unit` | `EPOCH` | `icon_digits_val.npz` 上 `0..99/NO_DIGIT` 数值、算符（`>= / = / <=`）、单位（`COM/NUM/STEP/PCT/CD_IGNORE`）准确率 | 目标 **`≥ 0.985`**（热启动基线 `0.982`） |
| `race7_acc` | `EPOCH` | 7 大种族盾（神/魔/人/兽/龙/妖/机）独立验证准确率 | 目标 **`≥ 0.97`** |
| `multi3_rec` | `EPOCH` | 独立多敌并发基准（`84` 帧，每帧 `2–3` 敌人、`4–9` 个并发小图标，覆盖全部 `42` 类）端到端框级匹配召回率（`IoU ≥ 0.35` 且类准且非背景） | 目标 **`≥ 0.90`**（衡量多敌同屏不漏检能力） |
| `neg_fp` | `EPOCH` | 验证纯负样本条带（含 `CD`/悬浮栏/怪物躯干干扰，约 `527` 条）在粗阈值 `0.55` 下的误报数 | 训练末期目标 **`≤ 5/527`** |
| `active_zero_fp` / `cal_neg_fp` | `EXPORT` | 零误报阈值校准后激活的类别数（满分 `42/42`）与校准后在全部纯负条带上的误报数 | 晋级硬目标：**`42/42`** 且 **`cal_neg_fp=0/527`** |
| `cpu_4t_ms` | `EXPORT` | PC 桌面 4 线程 CPU 推理 `448×768` 单帧耗时（ms） | 仅作端侧参考，本模型以准确率绝对优先 |

---

### 4.3 神魔之塔 `#1 BoardMasterV4`（`tos:tos_board_master_v4`）专属字段

| 字段名 | 出现标签 | 含义 | 目标基准 |
|---|---|---|---|
| `loss` / `loss_headB` / `loss_elem` / `loss_haz` | `STEP` / `EPOCH` | 总损失 / `Head-B` 纯真机保守头损失 / 属色分类损失 / 17 类异常多标签损失 | 平稳单调下降 |
| `real_clean6` | `EPOCH` | `Head-A`（全谱系头）在纯真机非黑白盘面上的 6 色基础属准确率 | 目标 **`≥ 0.993`** |
| `headB_real6` | `EPOCH` | **`Head-B`（纯真机保守头）**在纯真机盘面上的 6 色准确率（零合成域污染） | 目标 **`≥ 0.992`** |
| `all_clean6` | `EPOCH` | `6×5 + 6×8` 全部验证盘面 6 色准确率 | 目标 **`≥ 0.990`** |
| `clean6_6x8` / `yt_6x8` | `EPOCH` | 全部 `6×8` 盘面准确率 / **纯真实 YouTube `6×8` 盲测盘面（`26` 盘）准确率** | `yt_6x8` 目标 **`≥ 0.985`** |
| `mono` | `EPOCH` | 黑白符石（`BLACK_WHITE`）复色识别准确率 | 目标 **`≥ 0.985`** |
| `var` | `EPOCH` | 强化 `+` / 弱化 `-` / 普通变体分类准确率 | 目标 **`≥ 0.950`** |
| `race_mac` | `EPOCH` | 8 类盘面珠子种族（无/神/魔/人/兽/龙/妖/机）宏平均召回率 | 目标 **`≥ 0.930`** |
| `haz_f1` | `EPOCH` | 17 类异常状态在 `0.50` 阈值下的宏平均 F1 | 目标 **`≥ 0.950`** |
| `active_haz_ovl` | `EXPORT` | 零误报校准后激活的「17 异常 + 8 地形」总数 | 满分 **`25/25`** |
| `cpu_6x5_ms` / `cpu_6x8_ms` | `EXPORT` | PC 4T CPU 推理单张 `6×5` / `6×8` 双帧棋盘耗时（ms） | `6×5` 约 `15–25 ms` |

---

### 4.4 神魔之塔 `#2 BadgeMicroNet-XL`（`tos:tos_badge_micro_v3`）专属字段

| 字段名 | 出现标签 | 含义 | 目标基准 |
|---|---|---|---|
| `loss_race` / `loss_mark` / `loss_mono` / `loss_aux` | `STEP` / `EPOCH` | 种族头 / 7 角标印记头 / 黑白复色头 / 3 辅助位（问号/加护/音符）损失 | 平稳下降 |
| `race_mac` | `EPOCH` | 8 类右上角种族徽章宏平均召回率 | 目标 **`≥ 0.935`** |
| `mark_mac` | `EPOCH` | 7 类角标印记（含虚之印记 `VOID_MARK`、力之印记 `POWER_MARK` 等）宏平均召回率 | 目标 **`≥ 0.990`** |
| `mono` | `EPOCH` | 单格高清 `64×64` 黑白符石 6 色复色准确率 | 目标 **`≥ 0.995`** |
| `traf` | `EPOCH` | 红绿灯 4 子态分类准确率 | 目标 **`≥ 0.995`** |
| `q_f1` / `blessed_f1` / `music_f1` | `EPOCH` | 问号珠（`QUESTION`）/ 加护盾珠（`BLESSED_SHIELD`）/ 音乐音符珠（`MUSIC_ORB`）F1 | 目标 **`≥ 0.930`** |
| `cpu_b4_ms` | `EXPORT` | PC 4T CPU 单次批推 `batch=4` 微切片耗时（ms） | 约 `8–15 ms` |

---

### 4.5 《智龙迷城 0》（`pad0:pad0_board_v1`）与经典《智龙迷城》（`pad_classic:pad_classic_board_v1`）专属字段

| 字段名 | 出现标签 | 含义 | 目标基准 |
|---|---|---|---|
| `loss` | `STEP` / `EPOCH` | `is_board + 12 色 + 8/12 机关标记` 联合训练损失 | 平稳下降 |
| `is_board` | `EPOCH` | 有效棋盘 vs 弹窗/动画/非盘面硬负样本分离准确率 | 目标 **`≥ 0.975`** |
| `elem` | `EPOCH` | 全 `12` 类珠色（水火木光暗心 + 邪魔/毒/猛毒/爆弹/隐藏/未知）准确率 | 目标 **`≥ 0.970`** |
| `basic6` | `EPOCH` | 6 基础珠（水/火/木/光/暗/心）准确率 | 目标 **`≥ 0.978`** |
| `flag_f1` | `EPOCH` | P&D 0（`8` 妨碍）或经典 P&D（`12` 机关含禁消/超暗/枝豆/钉珠）宏平均 F1 | 目标 **`≥ 0.930`** |
| `real_basic6` / `real_elem` | `EPOCH` | 纯实拍零增强验证集（`boards_6x5_val_real.npz`）上的 6 基础珠与 12 色准确率 | 目标 **`≥ 0.975`** |

---

## 五、日常看日志 3 秒速查指南

1. **看有没有跑在显卡上**：核对首行 `RUN_START` 里的 `device=cuda amp=bfloat16`；若出现 `device=cpu` 说明 CUDA 环境未生效，立即中止。
2. **看补丁有没有反客为主**：核对 `DATA` 里的 `supp_share`，正常应 `≤ 15.00%`；若过高会导致遗忘旧类。
3. **看每轮是不是真在进步**：只扫 `EPOCH` 行的 `score=... best=YES/NO`；如果是 `EnemyIconUnifiedV4`，额外盯紧 **`macro_f1`、`cls43_acc`、`elem6_exact`、`multi3_rec`、`digit_acc`、`race7_acc`、`neg_fp`** 七项齐升，不能只涨某一项而把另一项拉崩。
4. **看能不能安全发版到 App**：只看最后两条 `EXPORT` 与 `GATE`：
   - `onnx_mb < 100.0`、`parity` 达标、零误报激活满分；
   - `GATE` 必须为 `verdict=PASS_PROMOTED` 且 `regressions=0`。若出现 `WARN | ... | GATE | verdict=BLOCKED`，说明新模型存在真机回退，系统已自动拦下，正式 APK 资产完全安全未受污染。
5. **想事后画曲线或横向对比多次训练**：直接打开 `ml/runs/<model>/metrics.csv`（看每轮数值变化），或打开 `ml/runs/<model>/logs/` 对比历次 `<run_id>.log`。
