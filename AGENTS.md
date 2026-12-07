# AutoDora-NEXT Agent Guidelines

## Starting the Android Emulator (Windows)

When asked to start or reopen the Android emulator so the user can see and interact with it on Windows:

1. **Do NOT launch `emulator.exe` or `android emulator start` directly from `run_command`**.
   - Commands executed via `run_command` run on an isolated Windows desktop (hidden from `WinSta0\Default`), so the emulator window will not be visible on the user's screen, and non-daemon child processes exit when the command finishes.
2. **Always start the emulator through the Android Device Hub sidecar HTTP API** (which runs in the user's interactive desktop session):
   - Read the active loopback port from the latest `Device Hub listening on http://localhost:<PORT>` line in:
     `%USERPROFILE%\.gemini\antigravity\sidecar_data\android-cli-plugin\device-hub\logs\sidecar.log`
   - Query available AVDs via `GET http://127.0.0.1:<PORT>/api/devices` (primary test AVD: `medium_phone_api36_play`).
   - Start the AVD via:
     ```powershell
     Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:<PORT>/api/start" `
       -ContentType "application/json" `
       -Body '{"device":"medium_phone_api36_play","cold":false}'
     ```
   - Wait until `adb wait-for-device` returns and `adb -s emulator-5554 shell getprop sys.boot_completed` equals `1`, then ensure overlay & accessibility permissions are active and launch `com.autodora.next/.MainActivity`.
3. **Surface the sidecar pane pill** `[Android Device Hub](sidecar://android-cli-plugin/device-hub/)` so the user can also mirror/control the emulator inside Antigravity.

## Three-Game User Media Standard Ingestion, Visual Audit, Two-Stage Workbench & Verified-Only Training Policy (Mandatory)

Whenever **any** game video or screenshot enters the project from **ANY of the 3 origins** — **(1) chat attachments sent by the user** (`chat_attachment`), **(2) phone pulls via `adb pull`** (`phone_pull`), **OR (3) YouTube / internet downloads** (`youtube_download` / `web_download`) — for **any of the 3 games** (`tos` 神魔之塔, `pad0` 智龙迷城 0, `pad_classic` 经典智龙迷城), you **MUST** execute the standardized ingestion, visual audit, two-stage workbench calibration, and verified-only training workflow:

1. **Run the standardized 3-game ingestion CLI (`ml/tools/ingest_user_game_media.py`)**:
   ```powershell
   $env:PYTHONPATH="."; .\ml\.venv\Scripts\python.exe -u ml/tools/ingest_user_game_media.py `
     --input "<local-video-or-screenshot>" `  # OR --download-url "<YouTube/web URL>"
     --game tos|pad0|pad_classic `
     --origin phone_pull|chat_attachment|youtube_download|web_download `
     --source-url "<optional YouTube/web URL>" `
     --video-id "<optional YouTube video_id>" `
     --title "<optional video/page title for cross-game firewall>" `
     --note "<brief context>"
   ```
   - For **`phone_pull` / `chat_attachment`**: automatically archives the raw file (SHA-256 deduplicated) into gitignored `backups/<game>_user_recordings/ingested_inbox/`.
   - For **`youtube_download` / `web_download`**: supports direct `--download-url` (`yt-dlp` pre-download title firewall + temp `.mp4` auto-cleanup), enforces `is_authentic_title`, binds `video_id`-level zero-leakage `split_locks`, and supports `--delete-raw-after-ingest` so bulky downloaded `.mp4` files are cleanly removed right after separated clean `boards/` & `enemy_huds/` are saved.
   - Uses the **Two-Pass Duration- & Source-Adaptive Smart Video Sampler (`ml/tools/smart_video_sampler.py`)** (`2s` micro-clips @ `4.0 fps` up to `60m+` YouTube videos scanned full-length with 16:9 sidebar stripping, static turn & ToS popup plateau detection, 2D block-averaged `dHash64` deduplication, wave/popup/board diversity selection, and **extraction-time automatic filtering + pre-calculation rewind of frames bearing AutoDora's own path lines, `起`/`终` markers, top-left orb-color dots, or floating drawers** — never truncating long videos, sampling swipe/cascade blur, or pushing AutoDora-marked frames into the Workbench) to extract crisp static dual-frame pairs `(t*, t*+0.33s)` (`raw_frames/`), detects pure board geometry (`6x5`/`6x8` for ToS, `5x4`/`6x5`/`7x6` for P&D 0 & Classic P&D), automatically rejects non-game desktop/launcher wallpapers and filters dark/light AutoDora floating drawers, orb-dot/path markings, modals, and attack flashes into `ui_audit_frames/`, **separately saves** `boards/`, `team_bars/`, `enemy_huds/` (`768x448` HD for ToS), `popups/`, and `manifest.json` (with `sampling_report`) into `backups/corpus_lake/<game>/user_media_staging/<batch_id>/`, registers clean pairs into `corpus_registry.sqlite`, **AND automatically enqueues ONLY clean unpolluted raw frame pairs into the Stage-1 Workbench (`RAW_SCENE`, `crop_verified=0, label_verified=0`)**.
2. **Mandatory Visual Inspection + Cross-Verification (`read_file`)**:
   - Always open the generated QA contact sheets (`qa/qa_full_timeline.jpg`, `qa/qa_boards_grid.jpg`, `qa/qa_enemy_huds_grid.jpg`, and `qa/qa_popups.jpg` if present) via `read_file` and **visually inspect** every key scene alongside the automated ONNX baseline readout and game mechanics knowledge:
     - Board grid spec, base elements, enchanted/weakened/locked/special runestones, terrains, corner marks, and team portrait buoys;
     - Enemy count, `CD` values, enemy skill icons, numeric/element/race badges, long-press skill text, and non-solver distractors;
     - App overlay status, active shield chips, solved path/combo behavior, and any visual/model/solver mismatches.
   - Report the structured visual + model analysis cleanly to the user so every phone recording, chat attachment, and YouTube/web download immediately accumulates cleanly into future training corpora AND drives root-cause engineering fixes.
3. **Mandatory Two-Stage 3-Game Isolated & Sequential Conditional Annotation Workbench (`ml/start-annotator.ps1`)**:
   - Launch via `powershell -ExecutionPolicy Bypass -File ml\start-annotator.ps1 -OpenBrowser` (serving `ml/tools/v3_annotator` on `http://127.0.0.1:7870`), strictly separated at the top level by game (`tos` 神魔之塔 / `pad0` 智龙迷城 0 / `pad_classic` 经典智龙迷城 — zero mixed `"ALL"` queue):
     - **Stage 1 (`⓪ 原始抽帧与分区质检` / `RAW_SCENE` — Mandatory Prerequisite Gate)**: verify dual-frame `(Frame A ↔ Frame B)` clarity & zero motion blur, inspect/drag/resize per-game crop boxes (**敌人与敌技顶栏框 `enemy_hud_box_norm`**, ToS **队伍头像浮标栏 `team_bar_box_norm`**, **版面网格区 `board_box_norm`** [`6x5..6x8` for ToS, `5x4/6x5/7x6` for P&D 0 & Classic P&D], optional ToS **长按敌技弹窗框 `popup_box_norm`**), reject blurry/non-battle frames (cascading revocation to any downstream children), and approve (`crop_verified = 1`) to unlock downstream steps.
     - **Stage 2 Sequential Main Steps (`① 版面与队伍浮标精标` [all 3 games, dedicated per-game visual palettes] → ToS `② 敌技顶栏框标 [全百科119项·8分类+原位浮窗]`) & Per-Game Special Calibration Zone (`🧩 专项标定区`: verified-only single-cell cluster batch brush & ToS auto `PP-OCRv5` zero-typing popup skill verification)**: ALL downstream main steps and special tabs **strictly require `crop_verified = 1`** (zero unapproved dirty data ever enters Stage 2 or Special tabs), marking `label_verified = 1, status = 'REVIEWED'` upon whole-sample human confirmation.
4. **Hard Verified-Only Training Rule (`ml/verified_gate.py` — Zero Unverified Pseudo-Labels)**:
   - **ALL future training runs** across all 5 models (`train_board_master_v4.py`, `train_badge_micro_v4.py`, `train_enemy_icon_v4.py`, `train_pad0_board.py`, `train_pad_classic_board.py`) **MUST** use datasets exported via `ml.tools.v3_annotator export-v4` (or UI **`⚡ 导出已标定 V4 训练集`**), which strictly enforces `status == 'REVIEWED' AND crop_verified == 1 AND label_verified == 1` (`unverified_samples_included == 0`) and writes `verified_export_certificate.json`.
   - Never bypass `require_verified_dataset_gate` (`--allow-unverified`) when training models intended for production promotion (`android/app/src/main/assets/models/`).

## Documentation & Screenshot Synchronization Policy (Mandatory)

Whenever performing **any** feature addition, functional optimization, solver/vision/touch improvement, UI/UX adjustment, or version bump, **always update the corresponding documentation files in the same commit**:

1. **`README.md`**:
   - Keep version badges, feature descriptions, UI drawer/toolbar/speed/workflow explanations, test counts, and build commands 100% synchronized with the latest APK.
   - Whenever visible App UI screens, floating panels, or Board Editor layouts change meaningfully, recapture clean app-only screenshots from the Android emulator into `docs/images/` (strictly zero copyrighted game artwork!) and update `README.md`.
2. **Design & Planning Docs (`docs/` & `ml/`)**:
   - Update `docs/ARCHITECTURE.md` whenever modules, pipelines, solver rules, vision capabilities, touch mechanics, update flows, test suites, or Phase milestones change.
   - Update `docs/TOS_COMPLETE_MECHANICS_CATALOG.md`, `docs/enemy_skill_audit.md`, and `docs/runestone_status_audit.md` whenever game mechanics, shield rules, hazard physics, CV detectors, or Board Editor brushes are added or modified.
   - Update `ml/README.md` whenever Phase 4 CNN heads, training data schema, or model export specifications change.

## Versioning, Git Commit, Push & GitHub Release Workflow

1. **Semantic Versioning 2.0.0 (`MAJOR.MINOR.PATCH`)** in `android/app/build.gradle.kts`:
   - `versionName = "$appVersionMajor.$appVersionMinor.$appVersionPatch"` (e.g. `0.3.0`, `0.3.1`, `0.4.0`, `1.0.0`)
   - `versionCode = appVersionMajor * 10000 + appVersionMinor * 100 + appVersionPatch` (e.g. `300`, `301`, `400`, `10000`)
   - Increment `PATCH` on every bugfix release, `MINOR` on new feature milestones, `MAJOR` on breaking/GA milestones.
2. **Commit & push iterative work on `dev` (NO Release on `dev`)**:
   - Run all C++20 solver tests and Android unit tests before committing.
   - Verify all relevant documentation files (`README.md`, `docs/*.md`, `ml/README.md`) and affected clean screenshots (`docs/images/`) are updated alongside code changes.
   - Stage only clean project files (never commit `backups/`, personal paths, or copyrighted game assets) using Conventional Commits (`fix(...):`, `feat(...):`, `docs(...):`, `chore(...):`), and push commits to `origin/dev`.
   - **Do NOT create a release tag or publish a GitHub Release while working on `dev`!**
3. **Publish GitHub Releases ONLY when merging `dev` back into `main` (Mandatory)**:
   - Only when `dev` is merged back into `main`: finalize the version bump in `android/app/build.gradle.kts`, push `main` and annotated tag `v<versionName>` to `origin`, build the signed installable APK (`.\android\build-android.ps1 :app:assembleRelease`), and publish a GitHub Release via `gh release create v<versionName> <apk> --title "AutoDora-NEXT v<versionName>" --notes "..."` (use `--prerelease` while `MAJOR == 0`).
