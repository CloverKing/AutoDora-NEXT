/* AutoDora V3 Semi-Automatic Annotator & Active-Learning Workbench Frontend */
(() => {
  const ELEM_COLORS = {
    WATER: "#38bdf8", FIRE: "#f43f5e", WOOD: "#22c55e",
    LIGHT: "#facc15", DARK: "#a855f7", HEART: "#f472b6",
    JAMMER: "#94a3b8", POISON: "#c084fc", MORTAL_POISON: "#7e22ce", BOMB: "#fb923c",
    HIDDEN: "#64748b", UNKNOWN: "#94a3b8", EMPTY: "#1e293b",
  };
  const ELEM_SHORT = {
    WATER: "水", FIRE: "火", WOOD: "木", LIGHT: "光", DARK: "暗",
    HEART: "心", JAMMER: "邪", POISON: "毒", MORTAL_POISON: "猛", BOMB: "爆",
    HIDDEN: "隐", UNKNOWN: "底?", UNCERTAIN: "底?", EMPTY: "空",
  };
  const RACE_SHORT = {
    NONE: "", GOD: "神", DEMON: "魔", HUMAN: "人",
    BEAST: "兽", DRAGON: "龙", ELF: "妖", MACHINA: "机", UNCERTAIN: "族?",
  };
  const HAZ_SHORT = {
    BLESSED_SHIELD: "护", MUSIC_ORB: "音",
    WEATHERED: "风", ELECTRIFIED: "电", FROZEN: "冻", ICE_SEALED: "冰",
    BLOOD_DRAIN_LOCKED: "锁", PETRIFIED: "石", BOMB: "炸", QUESTION: "?",
    BLACK_WHITE: "黑白", PURGATORY_FIRE: "狱", EVIL_ENERGY: "邪", THORN: "棘",
    COAGULATED: "凝", FOAM: "泡", LUMINOUS: "流", MAGIC_ORB: "魔", BLOOD_THORN: "刺",
    STICKY_CORROSION: "黏", MIASMA: "瘴", CHAR_ORB_TERRAIN: "角", LIGHT_PRISON: "牢",
    BARRIER_TERRAIN: "界", TIME_REDUCE_TERRAIN: "缩", MUD_SWAMP: "沼", BOARD_STARTING_BUOY: "标",
    HIGANBANA_TERRAIN: "葬花",
    CORRODED: "腐", WITHERED_VINE: "藤", SLEEP: "眠", FLAME_TERRAIN: "炎",
    ENHANCED: "+", MINUS: "-", LOCKED: "锁", BLIND: "暗", SUPER_BLIND: "超暗",
    CLOUD: "云", TAPE: "封", ROULETTE: "轮", NAIL: "钉", COMBO_DROP: "豆", UNMATCHABLE: "禁",
  };
  const OVL_SHORT = {
    PUZZLE: "拼",
    STORM: "暴风",
    SHATTERED: "碎裂",
    BURNING_TILE: "燃",
    SCORCHING_TILE: "灼",
    END_FORBIDDEN_BLOODBATH: "血浴",
    BLACK_HOLE: "黑洞",
    TRAFFIC_LIGHT_MARKER: "漩涡",
  };
  const MARK_SHORT = {
    NONE: "",
    CHASE: "淡印",
    GAZE: "净印",
    SCORCH_MARK: "炎印",
    WEATHER_OMEN: "雷印",
    VOID_MARK: "虚印",
    POWER_MARK: "力印",
    UNCERTAIN: "印?",
  };

  const V4_TERRAIN_SET = new Set([
    "STICKY_CORROSION", "MIASMA", "CHAR_ORB_TERRAIN", "LIGHT_PRISON",
    "BARRIER_TERRAIN", "TIME_REDUCE_TERRAIN", "MUD_SWAMP",
    "BOARD_STARTING_BUOY", "FLAME_TERRAIN", "HIGANBANA_TERRAIN",
  ]);
  const SLOT_ATTR_CYCLE = ["UNKNOWN", "WATER", "FIRE", "WOOD", "LIGHT", "DARK", "EMPTY"];
  const SLOT_ATTR_ZH = {
    UNKNOWN: "属?", WATER: "水", FIRE: "火", WOOD: "木", LIGHT: "光", DARK: "暗", EMPTY: "空槽",
  };

  let schema = null;
  let activeGame = "tos"; // Strict 3-game isolation: "tos" | "pad0" | "pad_classic"
  let currentMode = "RAW"; // RAW | BOARD | STRIP | CLUSTER | POPUP
  let latestStats = null;
  let sampleList = [];
  let currentIndex = -1;
  let currentSample = null;
  let imgTeamA = null;
  let activePaletteGame = "tos";

  // Pre-Stage-0 SOURCE_CROP & Stage-0 RAW_SCENE Interactive Crop Box State
  let sourceCropDrag = null; // { mode: 'MOVE'|'RESIZE', handle?, x0, y0, orig }
  let activeRawBoxKey = "board_box_norm";
  let rawDrag = null; // { mode: 'MOVE'|'RESIZE', boxKey, corner?, x0, y0, orig }

  // Canvas & Dual-Frame State
  const mainCanvas = document.getElementById("mainCanvas");
  const ctx = mainCanvas.getContext("2d");
  const popupCanvas = document.getElementById("popupCanvas");
  const pctx = popupCanvas.getContext("2d");

  let imgA = null;
  let imgB = null;
  let showingFrameB = false;
  let showDiffHeatmap = false;
  let overlayMode = "COMPACT"; // COMPACT | MINIMAL | RAW
  let peekingRaw = false;      // Hold V to instantaneously hide 100% of overlays
  let hoverBoardCellIdx = 0;
  let zoom = 1.5;

  // Active Board Brush State
  let activeBrush = { kind: "ELEMENT", value: "WATER" };
  let isDraggingBoard = false;
  let dragStartCell = null;
  let dragCurrCell = null;

  // Mode 3 Strip Box & Complete 119-Icon Picker State
  let selectedBoxIdx = -1;
  let stripDrag = null; // { mode: 'NEW'|'MOVE'|'RESIZE', corner?, x0, y0, x1, y1, origBbox }
  let activeStripCat = "HOT";
  let activeStripPresetUiId = "ICON_MIN_COMBO";
  let sqpActiveCat = "HOT";
  let panState = null; // { vp, x0, y0, sl0, st0 }

  // Mode 2 Cluster Wall State
  let clusterItems = [];
  let selectedPatchIds = new Set();
  let activeClusterId = "ALL";
  let lassoStart = null;

  function setStatus(msg) {
    document.getElementById("statusMessage").textContent = msg;
  }

  async function apiGet(url) {
    const r = await fetch(url);
    return await r.json();
  }

  async function apiPost(url, body = {}) {
    const r = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    return await r.json();
  }

  function loadImage(src) {
    return new Promise((resolve) => {
      if (!src) return resolve(null);
      const im = new Image();
      im.onload = () => resolve(im);
      im.onerror = () => resolve(null);
      im.src = src;
    });
  }

  function getGamePipelineStats(gId = activeGame) {
    const def = {
      source_crop_total: 0, source_crop_pending: 0, source_crop_flagged: 0, source_crop_approved: 0, source_crop_rejected: 0,
      raw_total: 0, raw_pending: 0, raw_flagged: 0, raw_approved: 0, raw_rejected: 0,
      board_unlocked: 0, board_pending: 0, board_flagged: 0, board_verified: 0,
      strip_unlocked: 0, strip_pending: 0, strip_flagged: 0, strip_verified: 0,
      popup_unlocked: 0, popup_pending: 0, popup_flagged: 0, popup_verified: 0,
      patch_unlocked: 0, verified_ready: 0,
    };
    if (!latestStats || !latestStats.by_game_pipeline) return def;
    return { ...def, ...(latestStats.by_game_pipeline[gId] || {}) };
  }

  function isStepUnlocked(stepDef, gId = activeGame) {
    if (!stepDef || !stepDef.prereq) return true;
    const gp = getGamePipelineStats(gId);
    return (gp[stepDef.prereq] || 0) > 0;
  }

  function formatStepCountText(mode, gp, isSpecial = false) {
    const fl = (n) => (n > 0 ? ` · ❓${n}` : "");
    if (mode === "CROP") return `待框 ${gp.source_crop_pending}${fl(gp.source_crop_flagged)} · 已定 ${gp.source_crop_approved}`;
    if (mode === "RAW") return `待检 ${gp.raw_pending}${fl(gp.raw_flagged)} · 已放行 ${gp.raw_approved}`;
    if (mode === "BOARD") return gp.board_unlocked > 0 ? `待标 ${gp.board_pending}${fl(gp.board_flagged)} · ✓${gp.board_verified}` : "🔒 需先过⓪";
    if (mode === "STRIP") return gp.strip_unlocked > 0 ? `待标 ${gp.strip_pending}${fl(gp.strip_flagged)} · ✓${gp.strip_verified}` : "🔒 需先过⓪";
    if (mode === "CLUSTER") return gp.board_unlocked > 0 ? `已过⓪ ${gp.board_unlocked}盘` : "🔒 需先过⓪";
    if (mode === "POPUP") return gp.popup_unlocked > 0 ? `待核 ${gp.popup_pending}${fl(gp.popup_flagged)} · ✓${gp.popup_verified}` : "🔒 需先过⓪";
    return "";
  }

  function renderWorkflowNav() {
    if (!schema || !schema.game_workflows) return;
    const wf = schema.game_workflows[activeGame] || schema.game_workflows.tos;
    const gp = getGamePipelineStats(activeGame);

    document.querySelectorAll(".game-tab").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.game === activeGame);
    });

    const mainNav = document.getElementById("mainStepsNav");
    mainNav.innerHTML = `<span class="wf-zone-label">主流程 (按序解锁):</span>`;
    (wf.main_steps || []).forEach((st, idx) => {
      if (idx > 0) {
        const arr = document.createElement("span");
        arr.className = "wf-arrow";
        arr.textContent = "→";
        mainNav.appendChild(arr);
      }
      const unlocked = isStepUnlocked(st, activeGame);
      const b = document.createElement("button");
      b.className = "mode-tab" + (currentMode === st.mode ? " active" : "") + (!unlocked ? " locked-step" : "");
      b.dataset.mode = st.mode;
      b.title = st.desc || "";
      b.innerHTML = `<span>${st.title}</span><span class="step-count-pill">${formatStepCountText(st.mode, gp, false)}</span>`;
      b.onclick = () => { hideRefHoverCard(); switchMode(st.mode); };
      mainNav.appendChild(b);
    });

    const spNav = document.getElementById("specialTabsNav");
    spNav.innerHTML = `<span class="wf-zone-label" style="color:#d8b4fe;">🧩 专项标定区:</span>`;
    (wf.special_tabs || []).forEach((sp) => {
      const unlocked = isStepUnlocked(sp, activeGame);
      const b = document.createElement("button");
      b.className = "mode-tab special-tab" + (currentMode === sp.mode ? " active" : "") + (!unlocked ? " locked-step" : "");
      b.dataset.mode = sp.mode;
      b.innerHTML = `<span>${sp.title}</span><span class="step-count-pill">${formatStepCountText(sp.mode, gp, true)}</span>`;
      b.onclick = () => { hideRefHoverCard(); switchMode(sp.mode); };
      spNav.appendChild(b);
    });
  }

  async function refreshGlobalStats() {
    latestStats = await apiGet("/api/stats");
    const gTos = getGamePipelineStats("tos");
    const gPad0 = getGamePipelineStats("pad0");
    const gPadC = getGamePipelineStats("pad_classic");

    const cpTag = (gp) => (gp.source_crop_pending > 0 ? `✂待框${gp.source_crop_pending} · ` : "");
    const elTos = document.getElementById("gtStatTos");
    if (elTos) elTos.textContent = `${cpTag(gTos)}⓪待检${gTos.raw_pending}/已过${gTos.raw_approved} · ①盘✓${gTos.board_verified} · ②敌✓${gTos.strip_verified}`;
    const elPad0 = document.getElementById("gtStatPad0");
    if (elPad0) elPad0.textContent = `${cpTag(gPad0)}⓪待检${gPad0.raw_pending}/已过${gPad0.raw_approved} · ①盘✓${gPad0.board_verified}`;
    const elPadC = document.getElementById("gtStatPadClassic");
    if (elPadC) elPadC.textContent = `${cpTag(gPadC)}⓪待检${gPadC.raw_pending}/已过${gPadC.raw_approved} · ①盘✓${gPadC.board_verified}`;

    const cur = getGamePipelineStats(activeGame);
    const vReadyAll = latestStats.verified_ready_for_training || 0;
    document.getElementById("globalStatPill").innerHTML =
      `当前游戏双锁就绪 <b>${cur.verified_ready}</b> | 全三游戏可训总计 🏅<b>${vReadyAll}</b>`;
    renderWorkflowNav();
  }

  const REF_VER = "35";

  const SUBTYPE_PILL_GROUPS = {
    FREEZE_4: [
      { id: "FROZEN", zh: "半冰冻·可消" },
      { id: "ICE_SEALED_3", zh: "冰封1·全冻3回" },
      { id: "ICE_SEALED_2", zh: "冰封2·微融2回" },
      { id: "ICE_SEALED_1", zh: "冰封3·浅融1回" },
    ],
    PETRIFY_3: [
      { id: "PETRIFY_1", zh: "1重石化" },
      { id: "PETRIFY_2", zh: "2重石化" },
      { id: "PETRIFY_3", zh: "3重石化" },
    ],
    COAG_3: [
      { id: "COAG_1", zh: "1重凝结" },
      { id: "COAG_2", zh: "2重凝结" },
      { id: "COAG_3", zh: "3重凝结" },
    ],
  };
  let activeBoardHazardSubtype = { FROZEN: "FROZEN", PETRIFIED: "PETRIFY_1", COAGULATED: "COAG_1" };

  // Items in RACE / MARK / VARIANT / HAZARD / OVERLAY that have a paired standalone enlarged emblem or skill icon (`group=SKILL_SUB`)
  const HAS_PAIRED_SKILL_SUB = new Set([
    "GOD", "DEMON", "HUMAN", "BEAST", "DRAGON", "ELF", "MACHINA",
    "VOID_MARK", "POWER_MARK", "CHASE", "GAZE", "SCORCH_MARK", "WEATHER_OMEN", "TEAM_BUOY",
    "ENCHANTED", "WEAKENED",
    "BLESSED_SHIELD", "MUSIC_ORB", "UNMATCHABLE",
    "WEATHERED", "ELECTRIFIED", "FROZEN", "ICE_SEALED", "BLOOD_DRAIN_LOCKED",
    "PETRIFIED", "BOMB", "QUESTION", "BLACK_WHITE", "PURGATORY_FIRE",
    "EVIL_ENERGY", "THORN", "COAGULATED", "FOAM", "LUMINOUS", "MAGIC_ORB", "BLOOD_THORN",
    "STICKY_CORROSION", "MIASMA", "CHAR_ORB_TERRAIN", "LIGHT_PRISON", "BARRIER_TERRAIN",
    "TIME_REDUCE_TERRAIN", "MUD_SWAMP", "BOARD_STARTING_BUOY", "CORRODED", "WITHERED_VINE", "SLEEP", "FLAME_TERRAIN",
    "PUZZLE", "PUZZLE_NORMAL", "PUZZLE_STRICT", "PUZZLE_DUAL_1", "PUZZLE_DUAL_2",
    "STORM", "SHATTERED", "BURNING_TILE", "SCORCHING_TILE",
    "END_FORBIDDEN_BLOODBATH", "BLACK_HOLE",
    "TRAFFIC_LIGHT_MARKER", "TRAFFIC_START_GO", "TRAFFIC_END_STOP", "TRAFFIC_BOTH",
  ]);

  // Reverse map from Mode-3 Enemy Skill Icon -> corresponding on-board runestone/terrain preview!
  const ICON_TO_BOARD_PREVIEW = {
    ICON_PUZZLE: ["OVERLAY", "PUZZLE"],
    ICON_ENCHANTED_BREAKTHROUGH: ["VARIANT", "ENCHANTED"],
    ICON_ORB_PROTECTION: ["HAZARD", "BLESSED_SHIELD"],
    ICON_UNMATCHABLE: ["HAZARD", "UNMATCHABLE"],
    ICON_RACE_SHIELD: ["RACE", "GOD"],
    ICON_TRAFFIC_LIGHT: ["OVERLAY", "TRAFFIC_LIGHT_MARKER"],
    ICON_MONOCHROME_DISGUISE: ["HAZARD", "BLACK_WHITE"],
    UI_QUESTION_ORB_HINT: ["ELEMENT", "HIDDEN"],
    ICON_LUMINOUS: ["HAZARD", "LUMINOUS"],
    ICON_WEAKENED_FORBID: ["HAZARD", "BLOOD_DRAIN_LOCKED"],
    UI_BLOOD_LOCK_HINT: ["HAZARD", "BLOOD_DRAIN_LOCKED"],
    UI_THORN_HINT: ["HAZARD", "THORN"],
    ICON_ELECTRIFIED_HINT: ["HAZARD", "ELECTRIFIED"],
    ICON_FROZEN_PETRIFIED_HINT: ["HAZARD", "PETRIFIED"],
    ICON_WEATHERED_BOMB_HINT: ["HAZARD", "BOMB"],
    ICON_TERRAIN_HAZARD_HINT: ["OVERLAY", "BURNING_TILE"],
    ICON_BURNING_TRAIL: ["OVERLAY", "BURNING_TILE"],
    ICON_VOID_MARK: ["MARK", "VOID_MARK"],
    UI_MARK_SCORCH: ["MARK", "SCORCH_MARK"],
    UI_MARK_CHASE: ["MARK", "CHASE"],
    UI_MARK_GAZE: ["MARK", "GAZE"],
    UI_MARK_WEATHER: ["MARK", "WEATHER_OMEN"],
  };

  function shortCardLabel(zh) {
    return String(zh || "")
      .replace(/^⊘/, "")
      .replace(/看不清\(免算\)/g, "免算")
      .replace(/地形$/g, "");
  }

  function showRefHoverCard(anchorEl) {
    const card = document.getElementById("refHoverPreview");
    if (!card || !anchorEl) return;
    const grp = anchorEl.dataset.refGroup;
    const id = anchorEl.dataset.refId;
    const zh = anchorEl.dataset.refZh || id;
    if (!grp || !id) return;

    const mainImg = document.getElementById("refHoverMainImg");
    const mainCap = document.getElementById("refHoverMainCap");
    const subWrap = document.getElementById("refHoverSubWrap");
    const subImg = document.getElementById("refHoverSubImg");
    const subCap = document.getElementById("refHoverSubCap");
    const titleEl = document.getElementById("refHoverTitle");
    const tipEl = document.getElementById("refHoverTip");

    mainImg.src = `/api/ref_icon?group=${encodeURIComponent(grp)}&id=${encodeURIComponent(id)}&v=${REF_VER}`;
    if (grp === "ICON") {
      mainCap.textContent = "敌技状态栏图标";
      const icMeta = getEnemyCatalogList().find((x) => (x.ui_id || x.id) === id);
      const hasPreview = icMeta ? (icMeta.has_board_preview !== false && !icMeta.is_non_board_neg) : true;
      if (hasPreview) {
        subImg.src = `/api/ref_icon?group=ICON_BOARD&id=${encodeURIComponent(id)}&v=${REF_VER}`;
        subCap.textContent = "版面符石/地形/实貌";
        subWrap.classList.remove("hidden");
      } else {
        subWrap.classList.add("hidden");
      }
    } else {
      mainCap.textContent = (grp === "OVERLAY") ? "版面地形+符石实貌" : "版面完整符石实貌";
      if ((grp === "RACE" || grp === "MARK" || grp === "HAZARD" || grp === "OVERLAY" || grp === "VARIANT") && HAS_PAIRED_SKILL_SUB.has(id)) {
        subImg.src = `/api/ref_icon?group=SKILL_SUB&id=${encodeURIComponent(id)}&v=${REF_VER}`;
        subCap.textContent = (grp === "RACE")
          ? "右上种族圆章放大图"
          : (grp === "MARK" ? "右上角标印记放大图" : "对应敌技图标");
        subWrap.classList.remove("hidden");
      } else {
        subWrap.classList.add("hidden");
      }
    }

    titleEl.textContent = zh;
    const tips = (schema && schema.visual_tips) || {};
    tipEl.textContent = tips[`${grp}:${id}`] || "标准游戏内实机图像对照（点击按钮即可切换该画笔）";

    const r = anchorEl.getBoundingClientRect();
    card.classList.remove("hidden");
    const cardH = card.offsetHeight || 240;
    if (currentMode === "CLUSTER") {
      card.style.right = "auto";
      card.style.left = `${Math.max(16, Math.min(window.innerWidth - 320, r.left))}px`;
      card.style.top = `${Math.min(window.innerHeight - cardH - 12, r.bottom + 8)}px`;
    } else {
      card.style.left = "auto";
      card.style.right = "454px";
      const idealTop = Math.max(58, Math.min(window.innerHeight - cardH - 12, r.top - 30));
      card.style.top = `${idealTop}px`;
    }
  }

  function hideRefHoverCard() {
    const card = document.getElementById("refHoverPreview");
    if (card) card.classList.add("hidden");
  }

  function buildPalettes(forGame = "tos") {
    activePaletteGame = forGame || "tos";
    const isPad = activePaletteGame === "pad0" || activePaletteGame === "pad_classic";

    // Sync Stage-1 Grid Spec dropdown & Stage-1 region toggles for this dedicated game
    const wf = (schema.game_workflows && schema.game_workflows[activePaletteGame]) || {};
    const specSel = document.getElementById("selRawGridSpec");
    if (specSel) {
      const specLabels = {
        "6x5": "6 × 5 标准盘面",
        "6x6": "6 × 6 扩版违建",
        "6x7": "6 × 7 扩版违建",
        "6x8": "6 × 8 扩版违建",
        "7x6": "7 × 6 大盘面",
        "5x4": "5 × 4 小盘面",
      };
      specSel.innerHTML = "";
      (wf.grid_specs || ["6x5"]).forEach((sp) => {
        const opt = document.createElement("option");
        opt.value = sp;
        opt.textContent = specLabels[sp] || sp;
        specSel.appendChild(opt);
      });
    }
    const rawGameBadge = document.getElementById("lblRawLockedGameBadge");
    if (rawGameBadge) rawGameBadge.textContent = activePaletteGame.toUpperCase();
    const rowRawPopup = document.getElementById("rowRawHasPopup");
    if (rowRawPopup) rowRawPopup.classList.toggle("hidden", isPad);
    const btnSnapTb = document.getElementById("btnSnapTeamBar");
    if (btnSnapTb) btnSnapTb.classList.toggle("hidden", isPad);
    const lblHudTxt = document.getElementById("lblRawHasHudTxt");
    if (lblHudTxt) {
      lblHudTxt.textContent = isPad
        ? "包含『怪物顶栏参考区』(琥珀框 · 仅留档备查)"
        : "包含『敌人与敌技区』(琥珀框 → 切入 ② 敌技台)";
    }

    // Sync Special Cluster Group options per game
    const clSel = document.getElementById("selClusterGroup");
    if (clSel) {
      clSel.innerHTML = isPad
        ? `<option value="PAD_FLAG">宝珠与盘面状态聚类 (PAD_FLAG)</option><option value="PAD_ELEMENT">特殊障碍珠底色聚类 (邪魔/毒/猛毒/爆弹)</option>`
        : `<option value="RACE">7大种族圆章聚类 (RACE)</option><option value="HAZARD">特殊符石状态/地形聚类 (HAZARD)</option><option value="MARK">6类右上角标印记聚类 (MARK)</option>`;
    }

    const makeBtns = (containerId, list, brushKind, refGroupOverride = null) => {
      const wrap = document.getElementById(containerId);
      if (!wrap) return;
      wrap.innerHTML = "";
      list.forEach((item) => {
        const effKind = item.kind || brushKind;
        const effVal = item.submode || item.id;
        const refGrp = refGroupOverride || (effKind === "PUZZLE_SUB" || effKind === "TRAFFIC_SUB" || effKind === "V4_TERRAIN" ? "OVERLAY" : brushKind);
        const b = document.createElement("button");
        b.className = "brush-btn visual-card";
        b.dataset.kind = effKind;
        b.dataset.val = effVal;
        b.dataset.cardId = item.id;
        b.dataset.refGroup = refGrp;
        b.dataset.refId = item.id;
        b.dataset.refZh = item.key ? `${item.zh} (快捷键 ${item.key})` : item.zh;
        const imgUrl = `/api/ref_icon?group=${encodeURIComponent(refGrp)}&id=${encodeURIComponent(item.id)}&v=${REF_VER}`;
        const kbdHtml = item.key ? `<span class="vc-kbd">${item.key}</span>` : "";
        b.innerHTML = `
          <div class="vc-thumb-wrap">
            <img class="vc-main-img" src="${imgUrl}" alt="" loading="lazy" />
            ${kbdHtml}
          </div>
          <span class="vc-label">${shortCardLabel(item.zh)}</span>
        `;
        b.onclick = () => selectBrush(effKind, effVal, item.zh, item.id);
        wrap.appendChild(b);
      });
    };

    if (isPad) {
      document.getElementById("lblElementsTitle").textContent =
        activePaletteGame === "pad_classic"
          ? "① 经典 P&D 12类宝珠底色 (含邪魔/毒/猛毒/爆弹 · 键 1~6)"
          : "① 智龙迷城 0 12类宝珠底色 (含邪魔/毒/猛毒/爆弹 · 键 1~6)";
      makeBtns("paletteElements", schema.pad_elements || schema.elements, "ELEMENT", "PAD_ELEMENT");
      const flList = activePaletteGame === "pad_classic" ? (schema.pad_classic_flags || []) : (schema.pad0_flags || []);
      makeBtns("paletteHazards", flList, "HAZARD", "PAD_FLAG");
      document.getElementById("lblHazardsTitle").textContent =
        activePaletteGame === "pad_classic"
          ? "② 经典 P&D 专属 12类觉醒与敌技状态 (含超暗闇/钉珠/枝豆/禁消×)"
          : "② 智龙迷城 0 专属 8类宝珠与盘面状态 (点击叠加/取消)";
    } else {
      document.getElementById("lblElementsTitle").textContent = "① 基础珠色与空洞缺格 (9项 · 键 1~6 / Q 全遮问号)";
      makeBtns("paletteElements", schema.elements, "ELEMENT", "ELEMENT");
      makeBtns("paletteVariants", schema.variants, "VARIANT", "VARIANT");
      makeBtns("paletteRaces", schema.races, "RACE", "RACE");
      makeBtns("paletteMarks", schema.corner_marks, "MARK", "MARK");
      makeBtns("paletteHazards", schema.tos_orb_hazards || schema.hazards, "HAZARD", "HAZARD");
      makeBtns("paletteRareHazards", schema.tos_rare_hazards || [], "HAZARD", "HAZARD");
      makeBtns("paletteOverlays", schema.tos_terrains || schema.overlays, "OVERLAY", "OVERLAY");
      document.getElementById("lblHazardsTitle").textContent = "⑤ 19类单颗特殊符石状态 (冻结/冰封4态合一 · 含加护白盾[K] / 禁咒禁消⊘)";
    }

    [
      "cardTeamBuoy", "cardBoardEnv", "cardVariants", "cardRaces", "cardMarks", "cardOverlays",
      "rareHazardsDrawer", "rowMonoBoard", "rowDisguisedBoard", "btnBrushOvlUncertain",
    ].forEach((cid) => {
      const el = document.getElementById(cid);
      if (el) el.classList.toggle("hidden", isPad);
    });

    document.getElementById("btnClearCellStates").onclick = () =>
      selectBrush("ERASE_STATES", "ERASE", "橡皮擦(清状态)", "ERASE_STATES");
    document.getElementById("btnBrushIgnoreCell").onclick = () =>
      selectBrush("IGNORE_CELL", "TOGGLE", "⊘整格跳过(免算)", "IGNORE_CELL");
    document.getElementById("btnBrushHazUncertain").onclick = () =>
      selectBrush("HAZ_UNCERTAIN", "TOGGLE", "⊘状态免算", "HAZ_UNCERTAIN");
    document.getElementById("btnBrushOvlUncertain").onclick = () =>
      selectBrush("OVL_UNCERTAIN", "TOGGLE", "⊘地形免算", "OVL_UNCERTAIN");

    // Strip 6-element visual buttons
    const se = document.getElementById("stripElemButtons");
    se.innerHTML = "";
    const sixElems = ["WATER", "FIRE", "WOOD", "LIGHT", "DARK", "HEART"];
    ["水", "火", "木", "光", "暗", "心"].forEach((lbl, i) => {
      const eid = sixElems[i];
      const b = document.createElement("button");
      b.className = "brush-btn visual-card";
      b.dataset.eidx = String(i);
      b.dataset.refGroup = "ELEMENT";
      b.dataset.refId = eid;
      b.dataset.refZh = `该敌技指定【${lbl}属性】(快捷键 ${i + 1} · 无属性盾不选，多属盾可多选)`;
      b.innerHTML = `
        <div class="vc-thumb-wrap">
          <img class="vc-main-img" src="/api/ref_icon?group=ELEMENT&id=${eid}&v=${REF_VER}" alt="" loading="lazy" />
          <span class="vc-kbd">${i + 1}</span>
        </div>
        <span class="vc-label">${lbl}</span>
      `;
      b.onclick = () => toggleSelectedBoxElem(i);
      se.appendChild(b);
    });
    buildStripControls();
    renderIconClassList("");
    selectBrush("ELEMENT", "WATER", "水", "WATER");
  }

  function getEnemyCatalogList() {
    return (schema && (schema.enemy_icons_ui || schema.enemy_icons_v4 || schema.enemy_icons_v3)) || [];
  }

  function findEnemyIconSpec(uiOrClassId, boxObj = null) {
    const list = getEnemyCatalogList();
    if (!list.length) return null;
    if (boxObj) {
      const uid = boxObj.ui_id || boxObj.fine_skill_id || "";
      if (uid) {
        const hitU = list.find((x) => x.ui_id === uid || x.id === uid);
        if (hitU) return hitU;
      }
      if (boxObj.class_id === "ICON_RACE_SHIELD" && boxObj.race_shield && boxObj.race_shield !== "NONE") {
        const hitR = list.find((x) => x.ui_id === `RACE_SHIELD_${boxObj.race_shield}`);
        if (hitR) return hitR;
      }
    }
    return list.find((x) => x.ui_id === uiOrClassId || x.id === uiOrClassId || x.class_id === uiOrClassId) || null;
  }

  function applyEnemyIconSpecToBox(bx, spec) {
    if (!bx || !spec) return;
    const prevUi = bx.ui_id || bx.class_id;
    bx.ui_id = spec.ui_id || spec.id;
    bx.fine_skill_id = bx.ui_id;
    bx.class_id = spec.class_id;
    bx.is_ignore_region = false;

    if (spec.is_non_board_neg || spec.class_id === "HARD_NEG_MONSTER_PART") {
      bx.is_hard_negative = true;
      bx.class_id = "HARD_NEG_MONSTER_PART";
      bx.elem_mask = [0, 0, 0, 0, 0, 0];
      bx.race_shield = "NONE";
      bx.race_idx = 0;
      bx.is_strict = false;
      bx.is_enchanted = false;
      bx.has_digit = false;
      bx.digit_uncertain = false;
      bx.digit_op = "NONE";
      bx.digit_value = null;
      bx.digit_unit = "NONE";
      return;
    }

    bx.is_hard_negative = false;
    const raceOrder = ["NONE", "GOD", "DEMON", "HUMAN", "BEAST", "DRAGON", "ELF", "MACHINA"];
    const supportsRace =
      spec.class_id === "ICON_RACE_SHIELD"
      || spec.class_id === "ICON_PUZZLE"
      || spec.ui_id === "UI_FORBID_RACE_ORB"
      || !!spec.race;
    if (supportsRace) {
      const rName = spec.preset_race && spec.preset_race !== "NONE" ? spec.preset_race : (bx.race_shield || "NONE");
      bx.race_shield = rName;
      bx.race_idx = Math.max(0, raceOrder.indexOf(rName));
    } else {
      bx.race_shield = "NONE";
      bx.race_idx = 0;
    }
    if (!spec.subtype_kind) {
      bx.hazard_subtype = "NONE";
    } else if (!bx.hazard_subtype || bx.hazard_subtype === "NONE") {
      const grpPills = SUBTYPE_PILL_GROUPS[spec.subtype_kind];
      bx.hazard_subtype = grpPills && grpPills.length ? grpPills[0].id : "NONE";
    }

    if (Array.isArray(spec.preset_elem) && spec.preset_elem.some((v) => v > 0)) {
      bx.elem_mask = [...spec.preset_elem];
    } else if (!spec.elem) {
      // Switching to a colorless shield (e.g. 固定连击盾 / 全版消除盾 / 起结有序) clears stale element selections!
      bx.elem_mask = [0, 0, 0, 0, 0, 0];
    } else if (!Array.isArray(bx.elem_mask) || bx.elem_mask.length !== 6) {
      bx.elem_mask = [0, 0, 0, 0, 0, 0];
    }

    bx.is_strict = !!spec.preset_strict;
    bx.is_enchanted = !!spec.preset_ench;

    if (spec.digit) {
      bx.has_digit = true;
      if (spec.preset_op && spec.preset_op !== "NONE") bx.digit_op = spec.preset_op;
      else if (!bx.digit_op) bx.digit_op = "NONE";
      if (spec.preset_unit && spec.preset_unit !== "NONE") bx.digit_unit = spec.preset_unit;
      else if (!bx.digit_unit) bx.digit_unit = "NONE";
      if (spec.preset_val !== null && spec.preset_val !== undefined) {
        bx.digit_value = spec.preset_val;
        bx.digit_uncertain = false;
      } else if (prevUi !== bx.ui_id && bx.digit_value === null) {
        bx.digit_value = null;
      }
    } else {
      // Crucial fix: switching to a non-digit icon (e.g. 符石加护 / 拼图盾) cleanly clears any stale digit!
      bx.has_digit = false;
      bx.digit_uncertain = false;
      bx.digit_op = "NONE";
      bx.digit_value = null;
      bx.digit_unit = "NONE";
    }
  }

  function makeBoxFromPresetSpec(x1, y1, x2, y2, spec) {
    const bx = {
      class_id: "ICON_MIN_COMBO",
      ui_id: "ICON_MIN_COMBO",
      fine_skill_id: "ICON_MIN_COMBO",
      is_hard_negative: false,
      is_ignore_region: false,
      bbox_norm: [x1, y1, x2, y2],
      elem_mask: [0, 0, 0, 0, 0, 0],
      race_shield: "NONE",
      race_idx: 0,
      hazard_subtype: "NONE",
      is_strict: false,
      is_enchanted: false,
      has_digit: false,
      digit_uncertain: false,
      digit_op: "NONE",
      digit_value: null,
      digit_unit: "NONE",
    };
    const effSpec = spec || findEnemyIconSpec(activeStripPresetUiId) || getEnemyCatalogList()[0];
    if (effSpec) applyEnemyIconSpecToBox(bx, effSpec);
    return bx;
  }

  function buildStripControls() {
    // 1) 8-Category Filter Tabs (Main Panel + Quick Popover)
    const cats = (schema && schema.enemy_icon_categories) || [
      { id: "HOT", zh: "★高频常用" }, { id: "ALL", zh: "全部" },
    ];
    const renderCatRow = (wrapId, getCur, onPick) => {
      const w = document.getElementById(wrapId);
      if (!w) return;
      w.innerHTML = "";
      cats.forEach((c) => {
        const b = document.createElement("button");
        b.className = "cat-tab" + (c.id === "NON_BOARD" ? " neg-cat" : "") + (getCur() === c.id ? " active" : "");
        b.textContent = c.zh;
        b.onclick = () => onPick(c.id);
        w.appendChild(b);
      });
    };
    renderCatRow("stripCategoryTabs", () => activeStripCat, (cid) => {
      activeStripCat = cid;
      buildStripControls();
      renderIconClassList(document.getElementById("inpIconFilter").value);
    });
    renderCatRow("sqpCatTabs", () => sqpActiveCat, (cid) => {
      sqpActiveCat = cid;
      buildStripControls();
      renderSqpGrid(document.getElementById("inpSqpSearch").value);
    });

    // 2) 7-Race Shield Quick Row
    const raceRow = document.getElementById("stripRaceRow");
    if (raceRow) {
      raceRow.innerHTML = `<span style="font-size:11px;color:var(--text-muted);align-self:center;margin-right:2px;">种族盾:</span>`;
      const races = [
        ["NONE", "非种族"], ["GOD", "神"], ["DEMON", "魔"], ["HUMAN", "人"],
        ["BEAST", "兽"], ["DRAGON", "龙"], ["ELF", "妖"], ["MACHINA", "机"],
      ];
      races.forEach(([rid, rzh], rIdx) => {
        const b = document.createElement("button");
        b.className = "mini-pill-btn";
        b.dataset.race = rid;
        b.textContent = rzh;
        b.onclick = () => {
          if (!currentSample || currentMode !== "STRIP" || selectedBoxIdx < 0) return;
          const bx = currentSample.annotation.boxes[selectedBoxIdx];
          if (rid === "NONE") {
            bx.race_shield = "NONE";
            bx.race_idx = 0;
          } else if (bx.class_id === "ICON_PUZZLE" || bx.ui_id === "UI_FORBID_RACE_ORB") {
            // Preserve Puzzle / Forbid-Race class while attaching specific 7-race modifier!
            bx.race_shield = rid;
            bx.race_idx = rIdx;
          } else {
            bx.class_id = "ICON_RACE_SHIELD";
            bx.ui_id = `RACE_SHIELD_${rid}`;
            bx.fine_skill_id = bx.ui_id;
            bx.is_hard_negative = false;
            bx.is_ignore_region = false;
            bx.race_shield = rid;
            bx.race_idx = rIdx;
            bx.has_digit = false;
            bx.digit_value = null;
          }
          syncStripInspector();
          renderMainCanvas();
        };
        raceRow.appendChild(b);
      });
    }

    // 3) Single-Source 1-Click Digit Chips (Operators + Common Numbers + Units)
    const opWrap = document.getElementById("digitOpPills");
    if (opWrap) {
      opWrap.innerHTML = `<span style="font-size:11px;color:var(--text-muted);align-self:center;width:40px;">算符:</span>`;
      [["NONE", "无"], [">=", "≥ 以上"], ["=", "= 恰好"], ["<=", "≤ 上限"]].forEach(([op, lbl]) => {
        const b = document.createElement("button");
        b.className = "mini-pill-btn";
        b.dataset.dop = op;
        b.textContent = lbl;
        b.onclick = () => {
          if (!currentSample || currentMode !== "STRIP" || selectedBoxIdx < 0) return;
          const bx = currentSample.annotation.boxes[selectedBoxIdx];
          bx.digit_op = op;
          if (op !== "NONE") bx.has_digit = true;
          syncStripInspector();
          renderMainCanvas();
        };
        opWrap.appendChild(b);
      });
    }

    const numWrap = document.getElementById("digitQuickNumPills");
    if (numWrap) {
      numWrap.innerHTML = `<span style="font-size:11px;color:var(--text-muted);align-self:center;width:40px;">常值:</span>`;
      [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 12, 15, 20, 30].forEach((n) => {
        const b = document.createElement("button");
        b.className = "mini-pill-btn";
        b.dataset.dnum = String(n);
        b.textContent = String(n);
        b.onclick = () => {
          if (!currentSample || currentMode !== "STRIP" || selectedBoxIdx < 0) return;
          const bx = currentSample.annotation.boxes[selectedBoxIdx];
          bx.has_digit = true;
          bx.digit_uncertain = false;
          bx.digit_value = n;
          syncStripInspector();
          renderMainCanvas();
        };
        numWrap.appendChild(b);
      });
    }

    const unitWrap = document.getElementById("digitUnitPills");
    if (unitWrap) {
      unitWrap.innerHTML = `<span style="font-size:11px;color:var(--text-muted);align-self:center;width:40px;">单位:</span>`;
      [
        ["NONE", "无单位"], ["COM", "COM(连击)"], ["NUM", "NUM(粒数)"],
        ["STEP", "STEP(步数)"], ["PCT", "%(比例)"], ["CD_IGNORE", "CD(忽略)"],
      ].forEach(([u, lbl]) => {
        const b = document.createElement("button");
        b.className = "mini-pill-btn";
        b.dataset.dunit = u;
        b.textContent = lbl;
        b.onclick = () => {
          if (!currentSample || currentMode !== "STRIP" || selectedBoxIdx < 0) return;
          const bx = currentSample.annotation.boxes[selectedBoxIdx];
          bx.digit_unit = u;
          if (u !== "NONE") bx.has_digit = true;
          syncStripInspector();
          renderMainCanvas();
        };
        unitWrap.appendChild(b);
      });
    }
  }

  function filterEnemyIcons(filterStr, catId) {
    const q = (filterStr || "").trim().toLowerCase();
    const list = getEnemyCatalogList();
    return list.filter((ic) => {
      if (q) {
        const hay = `${ic.zh} ${ic.py || ""} ${ic.enc || ""} ${ic.ui_id || ""} ${ic.class_id || ""}`.toLowerCase();
        return hay.includes(q);
      }
      if (catId === "ALL") return true;
      if (catId === "HOT") return !!ic.hot;
      return ic.cat === catId;
    });
  }

  function handlePickEnemyIconSpec(ic, closePopover = false) {
    activeStripPresetUiId = ic.ui_id || ic.id;
    const presetBadge = document.getElementById("stripPresetBrushBadge");
    if (presetBadge) presetBadge.textContent = `画笔: ${ic.zh.split("(")[0]}`;

    if (currentSample && currentMode === "STRIP" && selectedBoxIdx >= 0 && currentSample.annotation.boxes[selectedBoxIdx]) {
      const bx = currentSample.annotation.boxes[selectedBoxIdx];
      applyEnemyIconSpecToBox(bx, ic);
      syncStripInspector();
      renderMainCanvas();
      setStatus(`✓ 已将框 #${selectedBoxIdx + 1} 设为「${ic.zh}」${ic.is_non_board_neg ? "（自动归为非转珠负样本框，防误报！）" : ""}`);
    } else {
      renderIconClassList(document.getElementById("inpIconFilter").value);
      setStatus(`✦ 已选定默认画笔「${ic.zh}」：现在直接在左侧敌人画面拖拽拉框即可一键生成！`);
    }
    if (closePopover) hideStripQuickPopover();
  }

  function formatBoxElemSuffix(bx) {
    if (!bx || !Array.isArray(bx.elem_mask)) return "";
    const names = ["水", "火", "木", "光", "暗", "心"];
    const picked = names.filter((_, idx) => !!bx.elem_mask[idx]);
    return picked.length ? `[${picked.join("")}]` : "";
  }

  function renderIconClassList(filterStr) {
    const wrap = document.getElementById("iconClassList");
    if (!wrap) return;
    wrap.innerHTML = "";
    const filtered = filterEnemyIcons(filterStr, activeStripCat);
    const activeBox = (currentSample && currentMode === "STRIP" && selectedBoxIdx >= 0)
      ? (currentSample.annotation.boxes || [])[selectedBoxIdx]
      : null;
    const activeBoxSpec = activeBox ? findEnemyIconSpec(activeBox.ui_id || activeBox.class_id, activeBox) : null;

    // If user selected a box on canvas whose card isn't in the current category tab, pin it right at the top!
    const displayList = [...filtered];
    if (activeBoxSpec && !(filterStr || "").trim()) {
      const aUid = activeBoxSpec.ui_id || activeBoxSpec.id;
      if (!displayList.some((x) => (x.ui_id || x.id) === aUid)) {
        displayList.unshift(activeBoxSpec);
      }
    }

    displayList.forEach((ic) => {
      const uid = ic.ui_id || ic.id;
      const b = document.createElement("button");
      b.className = "brush-btn enemy-icon-card" + (ic.is_non_board_neg ? " non-board-card" : "");
      if (activeBoxSpec && (activeBoxSpec.ui_id || activeBoxSpec.id) === uid) {
        b.classList.add("active");
      } else if (!activeBox && activeStripPresetUiId === uid) {
        b.classList.add("preset-brush");
      }
      b.dataset.refGroup = "ICON";
      b.dataset.refId = uid;
      b.dataset.refZh = `${ic.enc ? ic.enc + " " : ""}${ic.zh}`;
      const encHtml = ic.enc ? `<span class="eic-enc">${ic.enc}</span>` : "";
      b.innerHTML = `
        <div class="eic-thumb">
          <img src="/api/ref_icon?group=ICON&id=${encodeURIComponent(uid)}&v=${REF_VER}" alt="" loading="lazy" />
          ${encHtml}
        </div>
        <span class="eic-txt">${ic.zh}</span>
      `;
      b.onclick = () => handlePickEnemyIconSpec(ic, false);
      wrap.appendChild(b);
    });
  }

  function openStripQuickPopover(anchorClientX, anchorClientY) {
    const pop = document.getElementById("stripQuickPopover");
    if (!pop || currentMode !== "STRIP" || selectedBoxIdx < 0) return;
    document.getElementById("sqpTitle").textContent = `⚡ 快速设定框 #${selectedBoxIdx + 1} 敌技类别`;
    const inp = document.getElementById("inpSqpSearch");
    inp.value = "";
    renderSqpGrid("");
    pop.classList.remove("hidden");
    const pw = 392, ph = 380;
    const left = Math.max(16, Math.min(window.innerWidth - pw - 460, anchorClientX + 18));
    const top = Math.max(64, Math.min(window.innerHeight - ph - 16, anchorClientY - 40));
    pop.style.left = `${left}px`;
    pop.style.top = `${top}px`;
    setTimeout(() => inp.focus(), 20);
  }

  function hideStripQuickPopover() {
    const pop = document.getElementById("stripQuickPopover");
    if (pop) pop.classList.add("hidden");
  }

  function renderSqpGrid(filterStr) {
    const wrap = document.getElementById("sqpGrid");
    if (!wrap) return;
    wrap.innerHTML = "";
    const filtered = filterEnemyIcons(filterStr, sqpActiveCat);
    const activeBox = (currentSample && selectedBoxIdx >= 0) ? (currentSample.annotation.boxes || [])[selectedBoxIdx] : null;
    const activeSpec = activeBox ? findEnemyIconSpec(activeBox.ui_id || activeBox.class_id, activeBox) : null;
    filtered.forEach((ic) => {
      const uid = ic.ui_id || ic.id;
      const b = document.createElement("button");
      b.className = "brush-btn enemy-icon-card" + (ic.is_non_board_neg ? " non-board-card" : "");
      if (activeSpec && (activeSpec.ui_id || activeSpec.id) === uid) b.classList.add("active");
      const encHtml = ic.enc ? `<span class="eic-enc">${ic.enc}</span>` : "";
      b.innerHTML = `
        <div class="eic-thumb">
          <img src="/api/ref_icon?group=ICON&id=${encodeURIComponent(uid)}&v=${REF_VER}" alt="" loading="lazy" />
          ${encHtml}
        </div>
        <span class="eic-txt">${ic.zh}</span>
      `;
      b.onclick = () => handlePickEnemyIconSpec(ic, true);
      wrap.appendChild(b);
    });
  }

  function selectBrush(kind, value, labelZh, cardId = null) {
    activeBrush = { kind, value, cardId: cardId || value };
    document.querySelectorAll("#boardPalettePane .brush-btn").forEach((el) => {
      if (el.closest("#cardTeamBuoy")) return;
      const matchData = el.dataset.kind === kind && el.dataset.val === value;
      const matchSpecial =
        (kind === "IGNORE_CELL" && el.id === "btnBrushIgnoreCell") ||
        (kind === "HAZ_UNCERTAIN" && el.id === "btnBrushHazUncertain") ||
        (kind === "OVL_UNCERTAIN" && el.id === "btnBrushOvlUncertain") ||
        (kind === "ERASE_STATES" && el.id === "btnClearCellStates");
      el.classList.toggle("active", matchData || matchSpecial);
    });
    document.getElementById("curBrushBadge").textContent = `${labelZh || value}`;
    renderBoardHazardSubtypeBar();
  }

  function renderBoardHazardSubtypeBar() {
    const bar = document.getElementById("boardHazardSubtypeBar");
    if (!bar) return;
    if (activeGame !== "tos" || activeBrush.kind !== "HAZARD") {
      bar.classList.add("hidden");
      bar.innerHTML = "";
      return;
    }
    const kindMap = { FROZEN: "FREEZE_4", PETRIFIED: "PETRIFY_3", COAGULATED: "COAG_3" };
    const titleMap = { FROZEN: "冻结/冰封 4态:", PETRIFIED: "石化层数:", COAGULATED: "凝结层数:" };
    const sk = kindMap[activeBrush.value];
    if (!sk || !SUBTYPE_PILL_GROUPS[sk]) {
      bar.classList.add("hidden");
      bar.innerHTML = "";
      return;
    }
    const curSub = activeBoardHazardSubtype[activeBrush.value] || SUBTYPE_PILL_GROUPS[sk][0].id;
    bar.innerHTML = `<span class="subtype-title">${titleMap[activeBrush.value]}</span>`;
    SUBTYPE_PILL_GROUPS[sk].forEach((opt) => {
      const b = document.createElement("button");
      b.className = "mini-pill-btn" + (curSub === opt.id ? " active" : "");
      b.textContent = opt.zh;
      b.onclick = () => {
        activeBoardHazardSubtype[activeBrush.value] = opt.id;
        document.getElementById("curBrushBadge").textContent = opt.zh;
        renderBoardHazardSubtypeBar();
      };
      bar.appendChild(b);
    });
    bar.classList.remove("hidden");
  }

  function findActiveModeConfig(gId, mode) {
    const wf = (schema && schema.game_workflows && schema.game_workflows[gId]) || null;
    if (!wf) return { def: null, isSpecial: false };
    const mStep = (wf.main_steps || []).find((s) => s.mode === mode);
    if (mStep) return { def: mStep, isSpecial: false };
    const spStep = (wf.special_tabs || []).find((s) => s.mode === mode);
    if (spStep) return { def: spStep, isSpecial: true };
    return { def: null, isSpecial: false };
  }

  async function switchGame(newGame) {
    if (!["tos", "pad0", "pad_classic"].includes(newGame)) return;
    activeGame = newGame;
    activeClusterId = "ALL";
    buildPalettes(activeGame);
    await refreshGlobalStats();
    const { def } = findActiveModeConfig(activeGame, currentMode);
    if (!def || !isStepUnlocked(def, activeGame)) {
      await switchMode("RAW");
    } else {
      await switchMode(currentMode);
    }
  }

  async function switchMode(mode) {
    const { def, isSpecial } = findActiveModeConfig(activeGame, mode);
    if (!def && mode !== "RAW") {
      mode = "RAW";
    }
    currentMode = mode;
    renderWorkflowNav();

    const ws = document.getElementById("mainWorkspace");
    const rightPane = document.getElementById("rightInspector");
    const cropPane = document.getElementById("sourceCropInspectorPane");
    const rawPane = document.getElementById("rawInspectorPane");
    const boardPane = document.getElementById("boardPalettePane");
    const stripPane = document.getElementById("stripInspectorPane");
    const sampleFilter = document.getElementById("sampleFilterBox");
    const clusterFilter = document.getElementById("clusterFilterBox");
    const stdToolbar = document.getElementById("standardToolbar");
    const clsToolbar = document.getElementById("clusterToolbar");
    const canvasVp = document.getElementById("canvasViewport");
    const thumbVp = document.getElementById("thumbWallViewport");
    const popupVp = document.getElementById("popupSplitViewport");
    const specBanner = document.getElementById("specialSpecBanner");
    const gateLockVp = document.getElementById("gateLockViewport");

    // 1) Render Detailed Special Calibration Specification Banner whenever in Special Calibration Zone
    if (isSpecial && def && def.spec) {
      specBanner.innerHTML = `
        <div class="special-spec-item"><b>📌 标定内容：</b>${def.spec.what}</div>
        <div class="special-spec-item"><b>🎯 模型与引擎用途：</b>${def.spec.purpose}</div>
        <div class="special-spec-item"><b>🛡 硬性前置条件：</b>${def.spec.gate}</div>
        <div class="special-spec-item"><b>⌨ 标准标定方法：</b>${def.spec.method}</div>
      `;
      specBanner.classList.remove("hidden");
    } else {
      specBanner.classList.add("hidden");
    }

    // 2) Enforce Hard Sequential Prerequisite Gate (`⓪` MUST pass before any downstream step or special tab!)
    const unlocked = isStepUnlocked(def, activeGame);
    if (!unlocked) {
      currentSample = null;
      currentIndex = -1;
      sampleList = [];
      document.getElementById("leftListContainer").innerHTML =
        `<div style="padding:14px;font-size:12px;color:#94a3b8;line-height:1.5;">🔒 前置步骤 <b>⓪ 原始抽帧质检</b> 尚未放行当前游戏的对应样本。<br/>严禁未质检脏数据进入本队列！</div>`;
      sampleFilter.classList.add("hidden");
      clusterFilter.classList.add("hidden");
      stdToolbar.classList.add("hidden");
      clsToolbar.classList.add("hidden");
      canvasVp.classList.add("hidden");
      thumbVp.classList.add("hidden");
      popupVp.classList.add("hidden");
      ws.classList.add("single-pane");
      rightPane.classList.add("hidden");
      document.getElementById("gateLockTitle").textContent = `🔒 ${def ? def.title : mode} · 前置条件未解锁`;
      document.getElementById("gateLockDesc").textContent =
        (def && def.prereq_msg) || "必须先在「⓪ 原始抽帧质检」中放行清晰稳定的原始帧，后续标定与专项标定仅加载 ⓪ 通过的纯净素材！";
      gateLockVp.classList.remove("hidden");
      setStatus("🔒 当前步骤处于锁定保护状态：请先完成前置步骤 ⓪ 原始抽帧质检");
      return;
    }

    gateLockVp.classList.add("hidden");
    sampleFilter.classList.toggle("hidden", mode === "CLUSTER");
    clusterFilter.classList.toggle("hidden", mode !== "CLUSTER");
    stdToolbar.classList.toggle("hidden", mode === "CLUSTER");
    clsToolbar.classList.toggle("hidden", mode !== "CLUSTER");
    canvasVp.classList.toggle("hidden", mode === "CLUSTER" || mode === "POPUP");
    thumbVp.classList.toggle("hidden", mode !== "CLUSTER");
    popupVp.classList.toggle("hidden", mode !== "POPUP");

    if (mode === "CLUSTER" || mode === "POPUP") {
      ws.classList.add("single-pane");
      rightPane.classList.add("hidden");
    } else {
      ws.classList.remove("single-pane");
      rightPane.classList.remove("hidden");
      if (cropPane) cropPane.classList.toggle("hidden", mode !== "CROP");
      rawPane.classList.toggle("hidden", mode !== "RAW");
      boardPane.classList.toggle("hidden", mode !== "BOARD");
      stripPane.classList.toggle("hidden", mode !== "STRIP");
    }

    hideStripQuickPopover();
    setZoom(defaultZoomForMode(mode), false);
    syncToolbarForMode();

    if (mode === "CLUSTER") {
      await loadClusterMode();
    } else {
      await loadSampleQueue();
    }
  }

  function defaultZoomForMode(mode = currentMode) {
    if (mode === "CROP") return 1.0;
    if (mode === "RAW") return 1.0;
    if (mode === "BOARD") return 1.4;
    if (mode === "STRIP") return 1.15;
    if (mode === "POPUP") return 1.0;
    return 1.0;
  }

  function setZoom(val, rerender = true) {
    zoom = Math.max(0.5, Math.min(5.0, Math.round(val * 20) / 20));
    const lbl = document.getElementById("zoomLabel");
    if (lbl) lbl.textContent = `${zoom.toFixed(2).replace(/\.00$/, ".0").replace(/(\.\d)0$/, "$1")}×`;
    if (rerender) {
      if (currentMode === "POPUP") renderPopupStudio();
      else renderMainCanvas();
    }
  }

  function syncToolbarForMode() {
    const dualGrp = document.getElementById("dualFrameGroup");
    const histGrp = document.getElementById("historyBtnGroup");
    const btnSave = document.getElementById("btnSaveNext");
    const btnRej = document.getElementById("btnReject");
    const hasDual = (currentMode === "CROP" || currentMode === "RAW" || currentMode === "BOARD") && (!currentSample || !!imgB);
    if (dualGrp) dualGrp.classList.toggle("hidden", !hasDual);
    if (histGrp) histGrp.classList.toggle("hidden", currentMode === "RAW" || currentMode === "CROP");
    if (btnSave) {
      btnSave.className = (currentMode === "RAW" || currentMode === "CROP") ? "btn btn-success" : "btn btn-primary";
      const lblMap = {
        CROP: "✓ 确认屏框并抽帧送入 ⓪ (Enter)",
        RAW: "✓ 裁切放行并下一张 (Enter)",
        BOARD: "✓ 确认整盘并下一张 (Enter)",
        STRIP: "✓ 确认敌技并下一张 (Enter)",
        POPUP: "✓ 确认识字并下一张 (Enter)",
      };
      btnSave.textContent = lblMap[currentMode] || "✓ 保存并下一张 (Enter)";
    }
    if (btnRej) {
      btnRej.textContent = currentMode === "CROP"
        ? "✕ 剔除无效素材 (X)"
        : (currentMode === "RAW" ? "✕ 废帧剔除 (X)" : "✕ 剔除此样本 (X)");
    }
  }

  function currentApiKind() {
    if (currentMode === "CROP") return "SOURCE_CROP";
    if (currentMode === "RAW") return "RAW_SCENE";
    if (currentMode === "STRIP") return "UPPER_STRIP";
    if (currentMode === "POPUP") return "ENEMY_POPUP";
    return "BOARD_PAIR";
  }

  async function loadSampleQueue() {
    const kind = currentApiKind();
    const game = activeGame;
    const triage = document.getElementById("selTriage").value;
    const status = document.getElementById("selStatus").value;
    const mech = encodeURIComponent(document.getElementById("inpMechanic").value.trim());
    const q = encodeURIComponent(document.getElementById("inpSearch").value.trim());
    const cropOnly = (kind === "RAW_SCENE" || kind === "SOURCE_CROP") ? "0" : "1";
    const data = await apiGet(`/api/samples?kind=${kind}&game=${game}&crop_verified_only=${cropOnly}&triage=${triage}&status=${status}&mechanic=${mech}&q=${q}&limit=250`);
    sampleList = data.items || [];
    renderSampleSidebar();
    if (sampleList.length > 0) {
      await openSampleAt(0);
    } else {
      currentSample = null;
      currentIndex = -1;
      ctx.clearRect(0, 0, mainCanvas.width, mainCanvas.height);
      setStatus(kind === "SOURCE_CROP"
        ? "当前游戏暂无待定屏框的原始素材（可点右上角「📥 导入原始素材」导入未裁切视频或截图）"
        : "当前筛选条件下没有样本");
    }
  }

  function renderSampleSidebar() {
    const listEl = document.getElementById("leftListContainer");
    listEl.innerHTML = "";
    sampleList.forEach((it, idx) => {
      const div = document.createElement("div");
      div.className = "sample-item" + (idx === currentIndex ? " selected" : "");
      const dualLock = (it.crop_verified && it.label_verified) ? "🏅双锁" : (it.crop_verified ? "✂已裁" : "");
      const stIcon = it.status === "REVIEWED"
        ? `✓已审 ${dualLock}`
        : (it.status === "FLAGGED"
            ? "❓存疑待查"
            : (it.status === "REJECTED" ? "✕废帧" : `${it.status} ${dualLock}`));
      div.innerHTML = `
        <div class="sample-head">
          <span class="badge badge-${it.triage_tier}">[${(it.game || "tos").toUpperCase()}] ${it.triage_tier}</span>
          <span class="status-dot status-${it.status}">${stIcon}</span>
        </div>
        <div class="sample-sub" title="${it.title}">${it.title || it.sample_id}</div>
        <div class="sample-sub" style="color:#64748b;">${(it.mechanic_tags || []).slice(0, 4).join(" · ") || it.dimension}</div>
      `;
      div.onclick = () => openSampleAt(idx);
      listEl.appendChild(div);
    });
  }

  async function openSampleAt(idx) {
    if (idx < 0 || idx >= sampleList.length) return;
    currentIndex = idx;
    renderSampleSidebar();
    const sid = sampleList[idx].sample_id;
    currentSample = await apiGet(`/api/sample/${encodeURIComponent(sid)}`);
    showingFrameB = false;
    selectedBoxIdx = (currentSample.annotation.boxes && currentSample.annotation.boxes.length > 0) ? 0 : -1;

    const urlA = `/api/media?path=${encodeURIComponent(currentSample.media_a_path)}`;
    const urlB = currentSample.media_b_path ? `/api/media?path=${encodeURIComponent(currentSample.media_b_path)}` : null;
    const isTosBoard = currentMode === "BOARD" && (currentSample.game || activeGame) === "tos";
    const hasTeamExtra = currentSample.extra_media_path && currentSample.extra_media_path.toLowerCase().includes("team");
    const urlTeam = isTosBoard
      ? (hasTeamExtra
          ? `/api/media?path=${encodeURIComponent(currentSample.extra_media_path)}`
          : `/api/team_bar_crop?sample_id=${encodeURIComponent(sid)}`)
      : null;
    [imgA, imgB, imgTeamA] = await Promise.all([loadImage(urlA), loadImage(urlB), loadImage(urlTeam)]);
    hideStripQuickPopover();
    syncToolbarForMode();

    document.getElementById("sampleMetaInfo").textContent =
      `[${idx + 1}/${sampleList.length}] [${(currentSample.game || activeGame).toUpperCase()}] ${currentSample.video_id} (${currentSample.cols}×${currentSample.rows})`;

    if (currentMode === "CROP") {
      syncSourceCropInspector();
      renderMainCanvas();
      updateSourceCropPreviews();
    } else if (currentMode === "RAW") {
      syncRawInspector();
      renderMainCanvas();
      updateRawCropPreviews();
    } else if (currentMode === "BOARD") {
      const sampleGame = currentSample.game || currentSample.annotation.game || activeGame;
      if (sampleGame !== activePaletteGame) {
        buildPalettes(sampleGame);
      }
      syncBoardGlobals();
      renderTeamBarCanvas();
      hoverBoardCellIdx = 0;
      renderMainCanvas();
      updateBoardRawCellPreview(0);
    } else if (currentMode === "STRIP") {
      syncStripInspector();
      renderMainCanvas();
    } else if (currentMode === "POPUP") {
      if (!currentSample.annotation.lines || currentSample.annotation.lines.length === 0) {
        await runAutoPopupOcr(false);
      } else {
        renderPopupStudio();
      }
    }
  }

  function cycleOverlayMode() {
    const order = ["COMPACT", "MINIMAL", "RAW"];
    overlayMode = order[(order.indexOf(overlayMode) + 1) % order.length];
    updateOverlayBtnLabel();
    renderMainCanvas();
    if (currentMode === "POPUP") renderPopupStudio();
  }

  function updateOverlayBtnLabel() {
    const btn = document.getElementById("btnOverlayMode");
    if (!btn) return;
    if (peekingRaw) {
      btn.textContent = "👁 透视原图中 (松开V恢复)";
      btn.classList.add("active");
      return;
    }
    const map = {
      COMPACT: "👁 标记: 精简不挡图 (按住V原图)",
      MINIMAL: "👁 标记: 仅极简细框 (按住V原图)",
      RAW: "👁 标记: 纯原图无框 (按T恢复)",
    };
    btn.textContent = map[overlayMode] || map.COMPACT;
    btn.classList.toggle("active", overlayMode !== "COMPACT");
  }

  function updateBoardRawCellPreview(cellIdx) {
    if (!currentSample || currentMode !== "BOARD" || !imgA) return;
    const cols = currentSample.annotation.cols || 6;
    const rows = currentSample.annotation.rows || 5;
    const cells = currentSample.annotation.cells || [];
    if (cellIdx < 0 || cellIdx >= cells.length) return;
    const r = Math.floor(cellIdx / cols);
    const c = cellIdx % cols;
    const sw = imgA.width / cols;
    const sh = imgA.height / rows;

    const cA = document.getElementById("boardRawCellA");
    const cB = document.getElementById("boardRawCellB");
    if (cA) {
      const gA = cA.getContext("2d");
      gA.clearRect(0, 0, cA.width, cA.height);
      gA.drawImage(imgA, c * sw, r * sh, sw, sh, 0, 0, cA.width, cA.height);
    }
    if (cB) {
      const gB = cB.getContext("2d");
      gB.clearRect(0, 0, cB.width, cB.height);
      const srcB = imgB || imgA;
      gB.drawImage(srcB, c * (srcB.width / cols), r * (srcB.height / rows), srcB.width / cols, srcB.height / rows, 0, 0, cB.width, cB.height);
    }
    const coordEl = document.getElementById("hoverCellCoord");
    if (coordEl) coordEl.textContent = `R${r + 1}, C${c + 1}`;
    const cell = cells[cellIdx];
    const sumEl = document.getElementById("hoverCellSummary");
    if (sumEl && cell) {
      const isDis = Array.isArray(currentSample.disagreement_indices) && currentSample.disagreement_indices.includes(cellIdx);
      const disHint = isDis
        ? `<br/><span style="color:#fda4af;">🔴 红虚线 = AI预标存疑提示 (不进训练集 · 点击标定或擦除即消隐)</span>`
        : "";
      if (cell.ignore_cell) {
        sumEl.innerHTML = `<b style="color:#fcd34d;">⊘ 整格跳过(免算)</b> · 按住 <span class="kbd">V</span> 看原图${disHint}`;
      } else {
        const hzTxt = cell.hazards_uncertain ? "态免算" : ((cell.hazards || []).map((h) => HAZ_SHORT[h] || h).join("+") || "无状态");
        const ovFmt = (cell.overlays || []).map((o) => {
          if (o === "TRAFFIC_LIGHT_MARKER") {
            const ts = cell.traffic_submode || "START_GO";
            return ts === "END_STOP" ? "红终" : (ts === "BOTH" ? "起终" : "绿起");
          }
          return OVL_SHORT[o] || o;
        });
        const ovTxt = cell.overlays_uncertain ? "地免算" : (ovFmt.join("+") || "无地形");
        const mkDisp = MARK_SHORT[cell.corner_mark || "NONE"] || "无";
        sumEl.innerHTML = `底色: <b>${ELEM_SHORT[cell.element] || cell.element}</b> · 变体: <b>${cell.variant}</b> · 种族: <b>${RACE_SHORT[cell.race] || "无"}</b> · 印记: <b>${mkDisp}</b><br/>状态: <b>${hzTxt}</b> · 地形: <b>${ovTxt}</b>${disHint}`;
      }
    }
  }

  function updateStripRawCropPreview() {
    const cv = document.getElementById("stripRawCropCanvas");
    if (!cv || !currentSample || currentMode !== "STRIP" || !imgA) return;
    const g = cv.getContext("2d");
    g.fillStyle = "#0b0e14";
    g.fillRect(0, 0, cv.width, cv.height);
    const boxes = currentSample.annotation.boxes || [];
    if (selectedBoxIdx < 0 || selectedBoxIdx >= boxes.length) return;
    const [x1, y1, x2, y2] = boxes[selectedBoxIdx].bbox_norm;
    const bw = Math.max(0.02, x2 - x1);
    const bh = Math.max(0.02, y2 - y1);
    const px0 = Math.max(0, (x1 - bw * 0.35) * imgA.width);
    const py0 = Math.max(0, (y1 - bh * 0.35) * imgA.height);
    const px1 = Math.min(imgA.width, (x2 + bw * 0.65) * imgA.width);
    const py1 = Math.min(imgA.height, (y2 + bh * 0.35) * imgA.height);
    const sw = Math.max(4, px1 - px0);
    const sh = Math.max(4, py1 - py0);
    const scale = Math.min(cv.width / sw, cv.height / sh);
    const dw = sw * scale;
    const dh = sh * scale;
    g.drawImage(imgA, px0, py0, sw, sh, (cv.width - dw) * 0.5, (cv.height - dh) * 0.5, dw, dh);
  }

  function rectsOverlap(a, b) {
    return !(a.x2 < b.x1 || a.x1 > b.x2 || a.y2 < b.y1 || a.y1 > b.y2);
  }

  function iconZhShort(classId, boxObj = null) {
    const spec = findEnemyIconSpec(classId, boxObj);
    if (spec) {
      const base = spec.zh.split("(")[0];
      return spec.is_non_board_neg ? `[负]${base}` : base;
    }
    return String(classId || "").replace("ICON_", "");
  }

  function syncBoardGlobals() {
    if (!currentSample) return;
    const a = currentSample.annotation;
    const monoChk = document.getElementById("chkMonoBoard");
    if (monoChk) monoChk.checked = !!a.is_monochrome_space;
    const disChk = document.getElementById("chkDisguisedBoard");
    if (disChk) disChk.checked = !!a.is_disguised_illusion;
    if (!Array.isArray(a.team_slot_elements) || a.team_slot_elements.length !== 6) {
      a.team_slot_elements = ["UNKNOWN", "UNKNOWN", "UNKNOWN", "UNKNOWN", "UNKNOWN", "UNKNOWN"];
    }
    renderTeamSlotAttrButtons();
  }

  function renderTeamSlotAttrButtons() {
    const wrap = document.getElementById("teamSlotAttrRow");
    if (!wrap || !currentSample) return;
    const a = currentSample.annotation;
    const slots = a.team_slot_elements || ["UNKNOWN", "UNKNOWN", "UNKNOWN", "UNKNOWN", "UNKNOWN", "UNKNOWN"];
    wrap.innerHTML = "";
    for (let i = 0; i < 6; i++) {
      const val = slots[i] || "UNKNOWN";
      const b = document.createElement("button");
      b.className = "slot-attr-btn";
      b.style.color = ELEM_COLORS[val] || "#cbd5e1";
      b.style.borderColor = val !== "UNKNOWN" ? (ELEM_COLORS[val] || "#64748b") : "#334155";
      b.textContent = `${i + 1}:${SLOT_ATTR_ZH[val] || "属?"}`;
      b.onclick = () => {
        const nextIdx = (SLOT_ATTR_CYCLE.indexOf(val) + 1) % SLOT_ATTR_CYCLE.length;
        a.team_slot_elements[i] = SLOT_ATTR_CYCLE[nextIdx];
        renderTeamSlotAttrButtons();
        renderTeamBarCanvas();
      };
      wrap.appendChild(b);
    }
  }

  function renderTeamBarCanvas() {
    const cv = document.getElementById("teamBarCanvas");
    if (!cv || !currentSample || currentMode !== "BOARD") return;
    const a = currentSample.annotation;
    const g = cv.getContext("2d");
    g.fillStyle = "#0b0e14";
    g.fillRect(0, 0, cv.width, cv.height);
    if (imgTeamA) {
      g.drawImage(imgTeamA, 0, 0, cv.width, cv.height);
    } else {
      g.fillStyle = "#94a3b8";
      g.font = "11px Microsoft YaHei UI, sans-serif";
      g.fillText("此历史样本无独立头像切片 · 仍可直接点击下方 1~6 槽位标定浮标", 18, 35);
    }
    const buoyUnc = !!a.buoy_uncertain;
    const buoyCol = buoyUnc ? 0 : parseInt(a.starting_buoy_col || 0, 10);
    const slots = a.team_slot_elements || [];
    const sw = cv.width / 6;

    for (let i = 0; i < 6; i++) {
      const x = i * sw;
      const isAct = !buoyUnc && buoyCol === (i + 1);
      g.strokeStyle = buoyUnc ? "rgba(245,158,11,0.75)" : (isAct ? "#38bdf8" : "rgba(255,255,255,0.24)");
      g.lineWidth = isAct ? 3 : 1.2;
      g.strokeRect(x + 1, 1, sw - 2, cv.height - 2);
      g.fillStyle = isAct ? "rgba(56,189,248,0.92)" : "rgba(15,23,42,0.78)";
      g.fillRect(x + 2, 2, isAct ? 48 : 28, 15);
      g.fillStyle = isAct ? "#000" : (ELEM_COLORS[slots[i]] || "#cbd5e1");
      g.font = "bold 10px Consolas, Microsoft YaHei UI, sans-serif";
      const slotSub = slots[i] && slots[i] !== "UNKNOWN" ? SLOT_ATTR_ZH[slots[i]].slice(0, 1) : "";
      g.fillText(isAct ? `★#${i + 1}浮标` : `${i + 1}${slotSub}`, x + 4, 13);
    }
    if (buoyUnc) {
      g.fillStyle = "rgba(15, 23, 42, 0.56)";
      g.fillRect(0, 0, cv.width, cv.height);
      g.fillStyle = "#fcd34d";
      g.font = "bold 12px Microsoft YaHei UI, sans-serif";
      g.fillText("⊘ 头像栏已设为『浮标免算』(跳过浮标与槽位训练误差)", 28, 36);
    }

    const badge = document.getElementById("buoyStatusBadge");
    if (badge) {
      if (buoyUnc) { badge.className = "badge badge-AMBER"; badge.textContent = "⊘浮标免算"; }
      else if (buoyCol > 0) { badge.className = "badge badge-GREEN"; badge.textContent = `★ #${buoyCol}号位浮标`; }
      else { badge.className = "badge badge-AMBER"; badge.textContent = "无起动浮标"; }
    }
    const pillsWrap = document.getElementById("buoyDirectSlotPills");
    if (pillsWrap) {
      pillsWrap.innerHTML = "";
      const opts = [
        { label: "无浮标", act: !buoyUnc && buoyCol === 0, fn: () => { a.buoy_uncertain = false; a.starting_buoy_col = 0; renderTeamBarCanvas(); } },
        ...[1, 2, 3, 4, 5, 6].map((s) => ({
          label: `#${s}`,
          act: !buoyUnc && buoyCol === s,
          fn: () => { a.buoy_uncertain = false; a.starting_buoy_col = (buoyCol === s && !buoyUnc) ? 0 : s; renderTeamBarCanvas(); },
        })),
        { label: "⊘浮标免算", amber: true, act: buoyUnc, fn: () => { a.buoy_uncertain = !buoyUnc; if (a.buoy_uncertain) a.starting_buoy_col = 0; renderTeamBarCanvas(); } },
      ];
      opts.forEach((op) => {
        const b = document.createElement("button");
        b.className = "mini-pill-btn" + (op.amber ? " amber" : "") + (op.act ? " active" : "");
        b.textContent = op.label;
        b.onclick = op.fn;
        pillsWrap.appendChild(b);
      });
    }
  }

  function syncSourceCropInspector() {
    if (!currentSample || currentMode !== "CROP") return;
    const a = currentSample.annotation;
    const g = a.game || currentSample.game || "tos";
    document.getElementById("lblCropGameBadge").textContent = g.toUpperCase();
    document.getElementById("selCropGame").value = g;
    const badge = document.getElementById("cropMediaBadge");
    if (a.media_type === "video") {
      badge.textContent = `视频 · ${(a.duration_s || 0).toFixed(0)}s`;
      badge.className = "badge badge-AMBER";
    } else {
      badge.textContent = "原始截图";
      badge.className = "badge badge-GREEN";
    }
    const spec = `${a.cols || 6}x${a.rows || 5}`;
    const specSel = document.getElementById("selCropGridSpec");
    if (specSel && [...specSel.options].some((o) => o.value === spec)) specSel.value = spec;
    const mpInp = document.getElementById("inpCropMaxPairs");
    if (mpInp) mpInp.value = String(a.target_pairs || 0);
    syncSourceCropPixelInputs();
  }

  function syncSourceCropPixelInputs() {
    if (!currentSample || currentMode !== "CROP" || !imgA) return;
    const b = currentSample.annotation.viewport_box_norm || [0, 0, 1, 1];
    const w = imgA.width, h = imgA.height;
    const px1 = Math.round(b[0] * w), py1 = Math.round(b[1] * h);
    const px2 = Math.round(b[2] * w), py2 = Math.round(b[3] * h);
    const cw = Math.max(1, px2 - px1), ch = Math.max(1, py2 - py1);
    document.getElementById("inpCropX1").value = String(px1);
    document.getElementById("inpCropY1").value = String(py1);
    document.getElementById("inpCropX2").value = String(px2);
    document.getElementById("inpCropY2").value = String(py2);
    document.getElementById("lblCropOrigSize").textContent = `原图: ${w}×${h}`;
    document.getElementById("lblCropOutSize").textContent = `裁出: ${cw}×${ch}`;
    document.getElementById("lblCropAspect").textContent = `高宽比: ${(ch / cw).toFixed(2)}`;
  }

  function updateSourceCropPreviews() {
    if (!currentSample || currentMode !== "CROP" || !imgA) return;
    const a = currentSample.annotation;
    const b = a.viewport_box_norm || [0, 0, 1, 1];
    const src = (showingFrameB && imgB) ? imgB : imgA;
    const w = src.width, h = src.height;
    const x1 = b[0] * w, y1 = b[1] * h, x2 = b[2] * w, y2 = b[3] * h;
    const cw = Math.max(4, x2 - x1), ch = Math.max(4, y2 - y1);

    const drawEdgeZoom = (canvasId, isRight) => {
      const cv = document.getElementById(canvasId);
      if (!cv) return;
      const g = cv.getContext("2d");
      g.fillStyle = "#0b0e14";
      g.fillRect(0, 0, cv.width, cv.height);
      const bandY0 = y1 + ch * 0.42;
      const bandH = Math.max(16, ch * 0.54);
      const outW = cw * 0.05;
      const inW = cw * 0.16;
      const sx0 = isRight ? (x2 - inW) : (x1 - outW);
      const sw = outW + inW;
      const clipX0 = Math.max(0, sx0);
      const clipX1 = Math.min(w, sx0 + sw);
      if (clipX1 > clipX0) {
        const dx0 = ((clipX0 - sx0) / sw) * cv.width;
        const dw = ((clipX1 - clipX0) / sw) * cv.width;
        g.drawImage(src, clipX0, bandY0, clipX1 - clipX0, bandH, dx0, 0, dw, cv.height);
      }
      const lineX = isRight ? (inW / sw) * cv.width : (outW / sw) * cv.width;
      g.save();
      g.strokeStyle = "#10b981";
      g.lineWidth = 2.2;
      g.setLineDash([5, 3]);
      g.beginPath(); g.moveTo(lineX, 0); g.lineTo(lineX, cv.height); g.stroke();
      g.restore();
    };
    drawEdgeZoom("cropPreviewEdgeL", false);
    drawEdgeZoom("cropPreviewEdgeR", true);

    const fullCv = document.getElementById("cropPreviewFull");
    if (fullCv) {
      const g = fullCv.getContext("2d");
      g.fillStyle = "#0b0e14";
      g.fillRect(0, 0, fullCv.width, fullCv.height);
      const scale = Math.min(fullCv.width / cw, fullCv.height / ch);
      const dw = cw * scale, dh = ch * scale;
      const ox = (fullCv.width - dw) / 2, oy = (fullCv.height - dh) / 2;
      g.drawImage(src, x1, y1, cw, ch, ox, oy, dw, dh);
      const cols = a.cols || 6;
      g.save();
      g.strokeStyle = "rgba(56, 189, 248, 0.55)";
      g.setLineDash([3, 3]);
      g.lineWidth = 1.0;
      for (let c = 1; c < cols; c++) {
        const gx = ox + (c * dw) / cols;
        g.beginPath(); g.moveTo(gx, oy + dh * 0.45); g.lineTo(gx, oy + dh); g.stroke();
      }
      g.strokeStyle = "#10b981";
      g.setLineDash([]);
      g.lineWidth = 1.6;
      g.strokeRect(ox, oy, dw, dh);
      g.restore();
    }
    syncSourceCropPixelInputs();
  }

  function syncRawInspector() {
    if (!currentSample || currentMode !== "RAW") return;
    const a = currentSample.annotation;
    document.getElementById("chkRawHasBoard").checked = a.has_board !== false;
    document.getElementById("chkRawHasHud").checked = a.has_enemy_hud !== false;
    document.getElementById("chkRawHasPopup").checked = !!a.has_popup;
    const g = a.game || currentSample.game || "tos";
    document.getElementById("selRawGame").value = g;
    const spec = `${a.cols || 6}x${a.rows || 5}`;
    const specSel = document.getElementById("selRawGridSpec");
    if ([...specSel.options].some((o) => o.value === spec)) specSel.value = spec;
    document.getElementById("lblRawSharpness").textContent = `清晰度: ${(a.sharpness || 0).toFixed(1)}`;
    document.getElementById("lblRawDiff").textContent = `双帧差分: ${((a.frame_diff || 0) * 100).toFixed(2)}%`;
    const badge = document.getElementById("rawStabilityBadge");
    if (a.is_clear_and_stable === false) {
      badge.className = "badge badge-RED";
      badge.textContent = "AI初筛: 疑似模糊/遮挡(请核实)";
    } else {
      badge.className = "badge badge-GREEN";
      badge.textContent = "AI初筛: 清晰稳定";
    }
    document.getElementById("rawTeamPreviewTitle").classList.toggle("hidden", g !== "tos");
    document.getElementById("rawPreviewTeam").classList.toggle("hidden", g !== "tos");
  }

  function updateRawCropPreviews() {
    if (!currentSample || currentMode !== "RAW" || !imgA) return;
    const a = currentSample.annotation;
    const src = (showingFrameB && imgB) ? imgB : imgA;
    const drawBoxTo = (canvasId, boxNorm, drawGridCols = 0, drawGridRows = 0) => {
      const cv = document.getElementById(canvasId);
      if (!cv) return;
      const g = cv.getContext("2d");
      g.fillStyle = "#0b0e14";
      g.fillRect(0, 0, cv.width, cv.height);
      if (!boxNorm || boxNorm.length !== 4) return;
      const [x1, y1, x2, y2] = boxNorm;
      if (x2 - x1 < 0.02 || y2 - y1 < 0.02) return;
      g.drawImage(src, x1 * src.width, y1 * src.height, (x2 - x1) * src.width, (y2 - y1) * src.height, 0, 0, cv.width, cv.height);
      if (drawGridCols > 0 && drawGridRows > 0) {
        g.save();
        g.strokeStyle = "rgba(56, 189, 248, 0.78)";
        g.setLineDash([4, 3]);
        g.lineWidth = 1.2;
        for (let c = 1; c < drawGridCols; c++) {
          const gx = (c * cv.width) / drawGridCols;
          g.beginPath(); g.moveTo(gx, 0); g.lineTo(gx, cv.height); g.stroke();
        }
        for (let r = 1; r < drawGridRows; r++) {
          const gy = (r * cv.height) / drawGridRows;
          g.beginPath(); g.moveTo(0, gy); g.lineTo(cv.width, gy); g.stroke();
        }
        g.restore();
      }
    };
    if (a.has_enemy_hud !== false) drawBoxTo("rawPreviewHud", a.enemy_hud_box_norm);
    if ((a.game || currentSample.game || "tos") === "tos" && a.has_board !== false) {
      drawBoxTo("rawPreviewTeam", a.team_bar_box_norm, 6, 1);
    }
    if (a.has_board !== false) drawBoxTo("rawPreviewBoard", a.board_box_norm, a.cols || 6, a.rows || 5);
  }

  function getActiveRawBoxesList() {
    if (!currentSample || currentMode !== "RAW") return [];
    const a = currentSample.annotation;
    const g = a.game || currentSample.game || "tos";
    const list = [];
    if (a.has_enemy_hud !== false) list.push({ key: "enemy_hud_box_norm", label: "敌人/敌技区 (HUD)", color: "#f59e0b" });
    if (g === "tos" && a.has_board !== false) list.push({ key: "team_bar_box_norm", label: "队伍头像栏 (6槽)", color: "#a855f7" });
    if (a.has_board !== false) list.push({ key: "board_box_norm", label: `版面区 (${a.cols || 6}×${a.rows || 5})`, color: "#38bdf8" });
    if (a.has_popup) list.push({ key: "popup_box_norm", label: "长按敌技弹窗 (OCR)", color: "#f472b6" });
    return list;
  }

  function renderMainCanvas() {
    if (!currentSample || !imgA) return;
    if (currentMode === "CROP") {
      const fitScale = Math.min(1.0, 920 / Math.max(1, imgA.width), 660 / Math.max(1, imgA.height));
      mainCanvas.width = Math.round(imgA.width * fitScale * zoom);
      mainCanvas.height = Math.round(imgA.height * fitScale * zoom);
      const activeImg = (showingFrameB && imgB) ? imgB : imgA;
      ctx.drawImage(activeImg, 0, 0, mainCanvas.width, mainCanvas.height);

      if (peekingRaw || overlayMode === "RAW") return;
      const a = currentSample.annotation;
      const b = a.viewport_box_norm || [0, 0, 1, 1];
      const rx = b[0] * mainCanvas.width;
      const ry = b[1] * mainCanvas.height;
      const rw = (b[2] - b[0]) * mainCanvas.width;
      const rh = (b[3] - b[1]) * mainCanvas.height;

      ctx.save();
      ctx.fillStyle = "rgba(2, 6, 23, 0.62)";
      ctx.fillRect(0, 0, mainCanvas.width, ry);
      ctx.fillRect(0, ry + rh, mainCanvas.width, mainCanvas.height - (ry + rh));
      ctx.fillRect(0, ry, rx, rh);
      ctx.fillRect(rx + rw, ry, mainCanvas.width - (rx + rw), rh);

      const cols = a.cols || 6;
      ctx.setLineDash([4, 4]);
      ctx.lineWidth = 1.1;
      ctx.strokeStyle = "rgba(56, 189, 248, 0.60)";
      for (let c = 1; c < cols; c++) {
        const gx = rx + (c * rw) / cols;
        ctx.beginPath(); ctx.moveTo(gx, ry + rh * 0.44); ctx.lineTo(gx, ry + rh); ctx.stroke();
      }
      ctx.setLineDash([]);
      ctx.strokeStyle = "#10b981";
      ctx.lineWidth = 2.6;
      ctx.strokeRect(rx, ry, rw, rh);

      const outW = Math.round((b[2] - b[0]) * imgA.width);
      const outH = Math.round((b[3] - b[1]) * imgA.height);
      const lbl = `✂ 游戏画面屏框 (${outW}×${outH} · ${cols}列参考)`;
      ctx.font = "bold 12px Microsoft YaHei UI, sans-serif";
      const tw = ctx.measureText(lbl).width + 12;
      const ly = ry >= 24 ? ry - 22 : ry + 4;
      ctx.fillStyle = "rgba(6, 78, 59, 0.92)";
      ctx.fillRect(rx, ly, tw, 20);
      ctx.fillStyle = "#a7f3d0";
      ctx.fillText(lbl, rx + 6, ly + 14);

      ctx.fillStyle = "#10b981";
      ctx.strokeStyle = "#022c22";
      ctx.lineWidth = 1.2;
      const handles = [
        [rx, ry], [rx + rw, ry], [rx, ry + rh], [rx + rw, ry + rh],
        [rx + rw / 2, ry], [rx + rw / 2, ry + rh], [rx, ry + rh / 2], [rx + rw, ry + rh / 2],
      ];
      handles.forEach(([hx, hy]) => {
        ctx.fillRect(hx - 5, hy - 5, 10, 10);
        ctx.strokeRect(hx - 5, hy - 5, 10, 10);
      });
      ctx.restore();
      return;
    }
    if (currentMode === "RAW") {
      const fitScale = Math.min(1.0, 680 / Math.max(1, imgA.height));
      mainCanvas.width = Math.round(imgA.width * fitScale * zoom);
      mainCanvas.height = Math.round(imgA.height * fitScale * zoom);
      const activeImg = (showingFrameB && imgB) ? imgB : imgA;
      ctx.drawImage(activeImg, 0, 0, mainCanvas.width, mainCanvas.height);

      if (showDiffHeatmap && imgB) {
        const off = document.createElement("canvas");
        off.width = 270; off.height = 480;
        const oc = off.getContext("2d");
        oc.drawImage(imgA, 0, 0, off.width, off.height);
        const dA = oc.getImageData(0, 0, off.width, off.height).data;
        oc.drawImage(imgB, 0, 0, off.width, off.height);
        const dB = oc.getImageData(0, 0, off.width, off.height);
        const p = dB.data;
        for (let i = 0; i < p.length; i += 4) {
          const df = Math.min(255, (Math.abs(dA[i] - p[i]) + Math.abs(dA[i+1] - p[i+1]) + Math.abs(dA[i+2] - p[i+2])) * 1.6);
          p[i] = df; p[i+1] = Math.round(df * 0.3); p[i+2] = 255 - df; p[i+3] = df > 20 ? 175 : 25;
        }
        oc.putImageData(dB, 0, 0);
        ctx.drawImage(off, 0, 0, mainCanvas.width, mainCanvas.height);
      }

      if (peekingRaw || overlayMode === "RAW") return;
      const a = currentSample.annotation;
      const boxes = getActiveRawBoxesList();
      boxes.forEach(({ key, label, color }) => {
        const b = a[key];
        if (!b || b.length !== 4) return;
        const rx = b[0] * mainCanvas.width;
        const ry = b[1] * mainCanvas.height;
        const rw = (b[2] - b[0]) * mainCanvas.width;
        const rh = (b[3] - b[1]) * mainCanvas.height;
        const isSel = key === activeRawBoxKey;

        ctx.save();
        ctx.strokeStyle = color;
        ctx.lineWidth = isSel ? 2.6 : 1.7;
        ctx.strokeRect(rx, ry, rw, rh);

        // Draw internal grid seams on Board & TeamBar boxes for 1px visual alignment!
        if (key === "board_box_norm") {
          const cols = a.cols || 6, rows = a.rows || 5;
          ctx.setLineDash([4, 4]);
          ctx.lineWidth = 1.1;
          ctx.strokeStyle = "rgba(56, 189, 248, 0.65)";
          for (let c = 1; c < cols; c++) {
            ctx.beginPath(); ctx.moveTo(rx + (c * rw) / cols, ry); ctx.lineTo(rx + (c * rw) / cols, ry + rh); ctx.stroke();
          }
          for (let r = 1; r < rows; r++) {
            ctx.beginPath(); ctx.moveTo(rx, ry + (r * rh) / rows); ctx.lineTo(rx + rw, ry + (r * rh) / rows); ctx.stroke();
          }
        } else if (key === "team_bar_box_norm") {
          ctx.setLineDash([3, 3]);
          ctx.lineWidth = 1.0;
          ctx.strokeStyle = "rgba(168, 85, 247, 0.65)";
          for (let c = 1; c < 6; c++) {
            ctx.beginPath(); ctx.moveTo(rx + (c * rw) / 6, ry); ctx.lineTo(rx + (c * rw) / 6, ry + rh); ctx.stroke();
          }
        }
        ctx.restore();

        ctx.font = "bold 11px Microsoft YaHei UI, sans-serif";
        const tw = ctx.measureText(label).width + 10;
        const ly = Math.max(2, ry - 18);
        ctx.fillStyle = "rgba(15, 23, 42, 0.86)";
        ctx.fillRect(rx, ly, tw, 17);
        ctx.fillStyle = color;
        ctx.fillText(label, rx + 5, ly + 12.5);

        if (isSel) {
          ctx.fillStyle = color;
          [[rx, ry], [rx + rw, ry], [rx, ry + rh], [rx + rw, ry + rh]].forEach(([hx, hy]) => {
            ctx.fillRect(hx - 4, hy - 4, 8, 8);
          });
        }
      });
      return;
    }
    if (currentMode === "BOARD") {
      const cols = currentSample.annotation.cols || 6;
      const rows = currentSample.annotation.rows || 5;
      const baseW = cols * 64;
      const baseH = rows * 64;
      mainCanvas.width = Math.round(baseW * zoom);
      mainCanvas.height = Math.round(baseH * zoom);

      const activeImg = (showingFrameB && imgB) ? imgB : imgA;
      ctx.drawImage(activeImg, 0, 0, mainCanvas.width, mainCanvas.height);

      // Optional 2*|A - B| flicker diff heatmap
      if (showDiffHeatmap && imgB) {
        const offA = document.createElement("canvas");
        offA.width = baseW; offA.height = baseH;
        const cA = offA.getContext("2d");
        cA.drawImage(imgA, 0, 0, baseW, baseH);
        const dA = cA.getImageData(0, 0, baseW, baseH).data;
        cA.drawImage(imgB, 0, 0, baseW, baseH);
        const dB = cA.getImageData(0, 0, baseW, baseH);
        const p = dB.data;
        for (let i = 0; i < p.length; i += 4) {
          const df = Math.min(255, (Math.abs(dA[i] - p[i]) + Math.abs(dA[i+1] - p[i+1]) + Math.abs(dA[i+2] - p[i+2])) * 1.4);
          p[i] = df; p[i+1] = Math.round(df * 0.35); p[i+2] = 255 - df; p[i+3] = df > 24 ? 175 : 35;
        }
        cA.putImageData(dB, 0, 0);
        ctx.drawImage(offA, 0, 0, mainCanvas.width, mainCanvas.height);
      }

      const effectiveMode = peekingRaw ? "RAW" : overlayMode;
      if (effectiveMode === "RAW") return;

      const cw = mainCanvas.width / cols;
      const ch = mainCanvas.height / rows;
      const disSet = new Set(currentSample.disagreement_indices || []);
      const cells = currentSample.annotation.cells || [];

      for (let idx = 0; idx < cells.length; idx++) {
        const r = Math.floor(idx / cols);
        const c = idx % cols;
        const x = c * cw;
        const y = r * ch;
        const cell = cells[idx];

        // Subtle thin grid line
        ctx.strokeStyle = "rgba(255,255,255,0.16)";
        ctx.lineWidth = 1;
        ctx.strokeRect(x, y, cw, ch);

        // Whole-cell IGNORE_CELL translucent border + diagonal (keeps underlying orb visible!)
        if (cell.ignore_cell) {
          ctx.fillStyle = "rgba(15, 23, 42, 0.34)";
          ctx.fillRect(x + 1, y + 1, cw - 2, ch - 2);
          ctx.strokeStyle = "rgba(245, 158, 11, 0.82)";
          ctx.lineWidth = 1.8;
          ctx.strokeRect(x + 2, y + 2, cw - 4, ch - 4);
          ctx.beginPath();
          ctx.moveTo(x + 4, y + ch - 4);
          ctx.lineTo(x + cw - 4, y + 4);
          ctx.stroke();
          if (effectiveMode === "COMPACT") {
            ctx.fillStyle = "rgba(15, 23, 42, 0.72)";
            ctx.fillRect(x + 2, y + 2, 28, 13);
            ctx.fillStyle = "#fcd34d";
            ctx.font = "bold 9.5px Microsoft YaHei UI, sans-serif";
            ctx.fillText("免算", x + 5, y + 12);
          }
          continue;
        }

        // Disagreement red dashed highlight
        if (disSet.has(idx)) {
          ctx.save();
          ctx.strokeStyle = "rgba(244, 63, 94, 0.9)";
          ctx.lineWidth = 2;
          ctx.setLineDash([5, 4]);
          ctx.strokeRect(x + 1.5, y + 1.5, cw - 3, ch - 3);
          ctx.restore();
        }

        // Cross-cell & Terrain Overlay Borders (PUZZLE / SHATTERED / STORM / BLACK_HOLE / BLOODBATH / BURNING / SCORCHING / TRAFFIC / V4_TERRAIN)
        const ovs = cell.overlays || [];
        const hzs = cell.hazards || [];
        const hasV4Terrain = hzs.some((h) => V4_TERRAIN_SET.has(h));
        if (cell.overlays_uncertain) {
          ctx.strokeStyle = "rgba(245, 158, 11, 0.72)";
          ctx.lineWidth = 1.8;
          ctx.strokeRect(x + 3, y + 3, cw - 6, ch - 6);
        } else {
          if (ovs.includes("PUZZLE")) {
            ctx.strokeStyle = "#facc15";
            ctx.lineWidth = 2.8;
            ctx.strokeRect(x + 2.5, y + 2.5, cw - 5, ch - 5);
          }
          if (ovs.includes("SHATTERED")) {
            ctx.strokeStyle = "#e2e8f0";
            ctx.lineWidth = 2.4;
            ctx.strokeRect(x + 2.5, y + 2.5, cw - 5, ch - 5);
            ctx.strokeStyle = "#38bdf8";
            ctx.lineWidth = 1.4;
            ctx.strokeRect(x + 5, y + 5, cw - 10, ch - 10);
          }
          if (ovs.includes("STORM")) {
            ctx.strokeStyle = "#7dd3fc";
            ctx.lineWidth = 2.4;
            ctx.strokeRect(x + 3, y + 3, cw - 6, ch - 6);
          }
          if (ovs.includes("BLACK_HOLE")) {
            ctx.strokeStyle = "#c084fc";
            ctx.lineWidth = 2.4;
            ctx.strokeRect(x + 3.5, y + 3.5, cw - 7, ch - 7);
          }
          if (ovs.includes("END_FORBIDDEN_BLOODBATH")) {
            ctx.strokeStyle = "#fb7185";
            ctx.lineWidth = 2.4;
            ctx.strokeRect(x + 3.5, y + 3.5, cw - 7, ch - 7);
          }
          if (ovs.includes("BURNING_TILE")) {
            ctx.strokeStyle = "#fb923c";
            ctx.lineWidth = 2.4;
            ctx.strokeRect(x + 4.5, y + 4.5, cw - 9, ch - 9);
          }
          if (ovs.includes("SCORCHING_TILE")) {
            ctx.strokeStyle = "#f43f5e";
            ctx.lineWidth = 2.4;
            ctx.strokeRect(x + 4.5, y + 4.5, cw - 9, ch - 9);
          }
          if (hasV4Terrain) {
            ctx.strokeStyle = hzs.includes("HIGANBANA_TERRAIN") ? "#f472b6" : "#2dd4bf";
            ctx.lineWidth = 2.2;
            ctx.strokeRect(x + 3.5, y + 3.5, cw - 7, ch - 7);
          }
          if (ovs.includes("TRAFFIC_LIGHT_MARKER")) {
            const tSub = cell.traffic_submode || "START_GO";
            const tCol = tSub === "END_STOP" ? "#ef4444" : (tSub === "BOTH" ? "#a855f7" : "#22c55e");
            ctx.strokeStyle = tCol;
            ctx.lineWidth = 2.2;
            ctx.strokeRect(x + 3, y + 3, cw - 6, ch - 6);
            if (effectiveMode === "COMPACT") {
              ctx.fillStyle = tSub === "END_STOP" ? "rgba(239,68,68,0.86)" : (tSub === "BOTH" ? "rgba(168,85,247,0.88)" : "rgba(34,197,94,0.86)");
              ctx.fillRect(x + cw - 26, y + ch - 13, 24, 11);
              ctx.fillStyle = tSub === "BOTH" ? "#fff" : "#000";
              ctx.font = "bold 8.5px Microsoft YaHei UI, sans-serif";
              ctx.fillText(tSub === "END_STOP" ? "终" : (tSub === "BOTH" ? "起终" : "GO"), x + cw - 23, y + ch - 4.5);
            }
          }
        }

        if (effectiveMode === "MINIMAL") continue;

        // Top-left ultra-slim translucent micro-pill (`水+·神`) — leaves TOP-RIGHT medallion 100% UNCOVERED!
        const el = cell.element || "UNKNOWN";
        const vSym = cell.variant === "ENCHANTED" ? "+" : (cell.variant === "WEAKENED" ? "-" : (cell.variant === "UNCERTAIN" ? "?" : ""));
        const rSym = (cell.race && cell.race !== "NONE") ? `·${RACE_SHORT[cell.race] || "族"}` : "";
        const topTxt = `${ELEM_SHORT[el] || "底?"}${vSym}${rSym}`;
        const topW = Math.min(cw * 0.52, topTxt.length * 8.2 + 5);
        ctx.fillStyle = "rgba(10, 14, 22, 0.56)";
        ctx.fillRect(x + 2, y + 2, topW, 13);
        ctx.fillStyle = (el === "UNKNOWN" || el === "UNCERTAIN") ? "#fcd34d" : (el === "EMPTY" ? "#e2e8f0" : (ELEM_COLORS[el] || "#fff"));
        ctx.font = "bold 9.5px Microsoft YaHei UI, sans-serif";
        ctx.fillText(topTxt, x + 3.5, y + 11.8);

        // Bottom-left ultra-slim translucent hazard/terrain/mark micro-pill
        const ovLabels = cell.overlays_uncertain
          ? ["地?"]
          : ovs.filter((o) => o !== "TRAFFIC_LIGHT_MARKER").map((o) => OVL_SHORT[o] || o.slice(0, 2));
        const hzLabels = cell.hazards_uncertain
          ? ["态?"]
          : hzs.map((h) => {
              if (h === "ICE_SEALED") return `冰${cell.freeze_turns_left || 3}`;
              if (h === "PETRIFIED" && (cell.petrify_layers || 1) > 1) return `石${cell.petrify_layers}`;
              if (h === "COAGULATED" && (cell.coag_layers || 1) > 1) return `凝${cell.coag_layers}`;
              return HAZ_SHORT[h] || h.slice(0, 1);
            });
        const mkTxt = MARK_SHORT[cell.corner_mark || "NONE"] || "";
        const botParts = [...ovLabels, ...hzLabels];
        if (mkTxt) botParts.push(mkTxt);
        const botTxt = botParts.join("·");
        if (botTxt) {
          const botW = Math.min(cw - 4, botTxt.length * 9.5 + 6);
          const isUncPill = cell.hazards_uncertain || cell.overlays_uncertain;
          const isPureTerrainPill = !isUncPill && hzLabels.length === 0 && !mkTxt && ovLabels.length > 0;
          ctx.fillStyle = isUncPill
            ? "rgba(245, 158, 11, 0.68)"
            : (isPureTerrainPill ? "rgba(14, 116, 144, 0.82)" : "rgba(244, 63, 94, 0.66)");
          ctx.fillRect(x + 2, y + ch - 13, botW, 11.5);
          ctx.fillStyle = "#fff";
          ctx.font = "bold 9px Microsoft YaHei UI, sans-serif";
          ctx.fillText(botTxt, x + 4, y + ch - 4);
        }
      }

      // Draw active drag rectangle preview
      if (isDraggingBoard && dragStartCell && dragCurrCell) {
        const r0 = Math.min(dragStartCell.r, dragCurrCell.r);
        const r1 = Math.max(dragStartCell.r, dragCurrCell.r);
        const c0 = Math.min(dragStartCell.c, dragCurrCell.c);
        const c1 = Math.max(dragStartCell.c, dragCurrCell.c);
        ctx.strokeStyle = "#38bdf8";
        ctx.lineWidth = 2.5;
        ctx.strokeRect(c0 * cw, r0 * ch, (c1 - c0 + 1) * cw, (r1 - r0 + 1) * ch);
      }
    } else if (currentMode === "STRIP") {
      const baseW = (imgA && imgA.width >= 640) ? 640 : 512;
      const baseH = (imgA && imgA.width > 0) ? Math.round((baseW * imgA.height) / imgA.width) : 360;
      mainCanvas.width = Math.round(baseW * zoom);
      mainCanvas.height = Math.round(baseH * zoom);
      ctx.drawImage(imgA, 0, 0, mainCanvas.width, mainCanvas.height);

      const effectiveMode = peekingRaw ? "RAW" : overlayMode;
      if (effectiveMode === "RAW") return;

      const boxes = currentSample.annotation.boxes || [];
      const boxRects = boxes.map((b) => ({
        x1: b.bbox_norm[0] * mainCanvas.width,
        y1: b.bbox_norm[1] * mainCanvas.height,
        x2: b.bbox_norm[2] * mainCanvas.width,
        y2: b.bbox_norm[3] * mainCanvas.height,
      }));
      const placedPills = [];

      // 1) Draw thin crisp box outlines + tiny outer-corner index badge + selected resize handles
      boxes.forEach((b, i) => {
        const br = boxRects[i];
        const rx = br.x1, ry = br.y1, rw = br.x2 - br.x1, rh = br.y2 - br.y1;
        const isSel = i === selectedBoxIdx;
        const col = b.is_ignore_region ? "#f59e0b" : (b.is_hard_negative ? "#f43f5e" : (isSel ? "#38bdf8" : "#22c55e"));

        ctx.save();
        if (b.is_ignore_region) ctx.setLineDash([5, 4]);
        ctx.strokeStyle = col;
        ctx.lineWidth = isSel ? 2.2 : 1.5;
        ctx.strokeRect(rx, ry, rw, rh);
        ctx.restore();

        // Tiny `#1` index tag placed OUTSIDE-LEFT (`rx - 17`) so stacked icons NEVER cover each other!
        const idxX = rx >= 18 ? (rx - 17) : (br.x2 + 2);
        ctx.fillStyle = "rgba(15, 23, 42, 0.78)";
        ctx.fillRect(idxX, ry, 16, 13);
        ctx.fillStyle = col;
        ctx.font = "bold 9.5px Consolas, sans-serif";
        ctx.fillText(`#${i + 1}`, idxX + 1.5, ry + 10);

        // 4 corner resize handles on selected box
        if (isSel) {
          ctx.fillStyle = "#38bdf8";
          [[br.x1, br.y1], [br.x2, br.y1], [br.x1, br.y2], [br.x2, br.y2]].forEach(([hx, hy]) => {
            ctx.fillRect(hx - 3.5, hy - 3.5, 7, 7);
          });
        }
      });

      // 2) External non-overlapping callout pills with thin leader lines (only in COMPACT mode)
      if (effectiveMode === "COMPACT") {
        ctx.font = "bold 11px Consolas, Microsoft YaHei UI, sans-serif";
        boxes.forEach((b, i) => {
          const br = boxRects[i];
          const isSel = i === selectedBoxIdx;
          const elTxt = formatBoxElemSuffix(b);
          const dTxt = b.has_digit ? (b.digit_uncertain ? " [数?]" : ` [${b.digit_op !== "NONE" ? b.digit_op : ""}${b.digit_value ?? "?"}${b.digit_unit !== "NONE" ? b.digit_unit : ""}]`) : "";
          const mTxt = `${b.is_strict ? "·严" : ""}${b.is_enchanted ? "·强" : ""}`;
          const tag = b.is_ignore_region
            ? `#${i + 1} 模糊免算`
            : (b.is_hard_negative && !b.ui_id ? `#${i + 1} 硬负样本` : `#${i + 1} ${iconZhShort(b.class_id, b)}${elTxt}${mTxt}${dTxt}`);
          const pw = Math.min(240, ctx.measureText(tag).width + 12);
          const ph = 18;

          // Place to the right of nearby overlapping column boxes (or left if near right canvas edge)
          const colPeers = boxRects.filter((o) => !(o.x2 < br.x1 - 24 || o.x1 > br.x2 + 24));
          const stackRight = Math.max(...colPeers.map((o) => o.x2));
          const stackLeft = Math.min(...colPeers.map((o) => o.x1));
          const placeRight = (stackRight + 16 + pw <= mainCanvas.width - 4) || (stackLeft < pw + 16);
          const px = placeRight
            ? Math.min(mainCanvas.width - pw - 4, stackRight + 16)
            : Math.max(4, stackLeft - pw - 16);

          let py = Math.max(4, Math.min(mainCanvas.height - ph - 4, (br.y1 + br.y2) * 0.5 - ph * 0.5));
          for (let step = 0; step < 14; step++) {
            const cand = { x1: px - 2, y1: py - 1, x2: px + pw + 2, y2: py + ph + 1 };
            const hitBox = boxRects.some((r) => rectsOverlap(cand, r));
            const hitPill = placedPills.some((r) => rectsOverlap(cand, r));
            if (!hitBox && !hitPill) break;
            py = Math.min(mainCanvas.height - ph - 4, py + ph + 3);
          }
          placedPills.push({ x1: px, y1: py, x2: px + pw, y2: py + ph });

          // Subtle leader line from box edge to external callout pill
          ctx.save();
          ctx.strokeStyle = isSel ? "rgba(56, 189, 248, 0.72)" : "rgba(134, 239, 172, 0.52)";
          ctx.lineWidth = 1.1;
          ctx.beginPath();
          ctx.moveTo(placeRight ? br.x2 : br.x1, (br.y1 + br.y2) * 0.5);
          ctx.lineTo(placeRight ? px : (px + pw), py + ph * 0.5);
          ctx.stroke();
          ctx.restore();

          ctx.fillStyle = isSel ? "rgba(15, 23, 42, 0.84)" : "rgba(15, 23, 42, 0.68)";
          ctx.fillRect(px, py, pw, ph);
          ctx.strokeStyle = isSel ? "rgba(56, 189, 248, 0.75)" : "rgba(71, 85, 105, 0.6)";
          ctx.lineWidth = 1;
          ctx.strokeRect(px, py, pw, ph);
          ctx.fillStyle = isSel ? "#7dd3fc" : "#86efac";
          ctx.fillText(tag, px + 5, py + 13);
        });
      }

      if (stripDrag && stripDrag.mode === "NEW") {
        const rx = Math.min(stripDrag.x0, stripDrag.x1) * mainCanvas.width;
        const ry = Math.min(stripDrag.y0, stripDrag.y1) * mainCanvas.height;
        const rw = Math.abs(stripDrag.x1 - stripDrag.x0) * mainCanvas.width;
        const rh = Math.abs(stripDrag.y1 - stripDrag.y0) * mainCanvas.height;
        ctx.strokeStyle = "#facc15";
        ctx.lineWidth = 2;
        ctx.strokeRect(rx, ry, rw, rh);
      }
    }
  }

  function dismissCellDisagreement(cellIdx) {
    if (!currentSample || !Array.isArray(currentSample.disagreement_indices) || cellIdx < 0) return;
    currentSample.disagreement_indices = currentSample.disagreement_indices.filter((i) => i !== cellIdx);
  }

  function applyBrushToCell(cell, isSingleCellClick = true, cellIdx = -1) {
    dismissCellDisagreement(cellIdx);
    const { kind, value } = activeBrush;
    if (kind === "IGNORE_CELL") {
      cell.ignore_cell = isSingleCellClick ? !cell.ignore_cell : true;
      return;
    }
    // Painting any concrete attribute automatically un-ignores the cell
    cell.ignore_cell = false;
    if (kind === "ELEMENT") {
      const prevEl = cell.element;
      cell.element = value;
      if (value === "EMPTY") {
        cell.variant = "NORMAL";
        cell.race = "NONE";
      } else if (activeGame === "tos" && value === "HIDDEN") {
        // Unified opaque Question/Hidden orb: keep `HIDDEN` + `QUESTION` synchronized to prevent split annotations!
        cell.hazards = cell.hazards || [];
        if (!cell.hazards.includes("QUESTION")) cell.hazards.push("QUESTION");
      } else if (activeGame === "tos" && prevEl === "HIDDEN" && value !== "HIDDEN") {
        cell.hazards = (cell.hazards || []).filter((h) => h !== "QUESTION");
      }
    } else if (kind === "VARIANT") {
      cell.variant = value;
    } else if (kind === "RACE") {
      cell.race = value;
    } else if (kind === "HAZ_UNCERTAIN") {
      cell.hazards_uncertain = isSingleCellClick ? !cell.hazards_uncertain : true;
      if (cell.hazards_uncertain) {
        cell.hazards = (cell.hazards || []).filter((h) => V4_TERRAIN_SET.has(h));
        cell.pad_flags = [];
      }
    } else if (kind === "OVL_UNCERTAIN") {
      cell.overlays_uncertain = isSingleCellClick ? !cell.overlays_uncertain : true;
      if (cell.overlays_uncertain) {
        cell.overlays = [];
        cell.puzzle_submode = "NONE";
        cell.traffic_submode = "NONE";
        cell.hazards = (cell.hazards || []).filter((h) => !V4_TERRAIN_SET.has(h));
      }
    } else if (kind === "HAZARD") {
      cell.hazards_uncertain = false;
      cell.hazards = cell.hazards || [];
      if (activeGame === "tos" && value === "FROZEN") {
        const sub = activeBoardHazardSubtype.FROZEN || "FROZEN";
        if (sub === "FROZEN") {
          const had = cell.hazards.includes("FROZEN");
          cell.hazards = cell.hazards.filter((h) => h !== "FROZEN" && h !== "ICE_SEALED");
          cell.freeze_turns_left = 0;
          if (!(had && isSingleCellClick)) cell.hazards.push("FROZEN");
        } else {
          const turns = parseInt(sub.split("_").pop(), 10) || 3;
          const hadSame = cell.hazards.includes("ICE_SEALED") && (cell.freeze_turns_left || 3) === turns;
          cell.hazards = cell.hazards.filter((h) => h !== "FROZEN" && h !== "ICE_SEALED");
          if (hadSame && isSingleCellClick) {
            cell.freeze_turns_left = 0;
          } else {
            cell.hazards.push("ICE_SEALED");
            cell.freeze_turns_left = turns;
          }
        }
      } else if (activeGame === "tos" && value === "PETRIFIED") {
        const sub = activeBoardHazardSubtype.PETRIFIED || "PETRIFY_1";
        const layers = parseInt(sub.split("_").pop(), 10) || 1;
        const hadSame = cell.hazards.includes("PETRIFIED") && (cell.petrify_layers || 1) === layers;
        if (hadSame && isSingleCellClick) {
          cell.hazards = cell.hazards.filter((h) => h !== "PETRIFIED");
          cell.petrify_layers = 0;
        } else {
          if (!cell.hazards.includes("PETRIFIED")) cell.hazards.push("PETRIFIED");
          cell.petrify_layers = layers;
        }
      } else if (activeGame === "tos" && value === "COAGULATED") {
        const sub = activeBoardHazardSubtype.COAGULATED || "COAG_1";
        const layers = parseInt(sub.split("_").pop(), 10) || 1;
        const hadSame = cell.hazards.includes("COAGULATED") && (cell.coag_layers || 1) === layers;
        if (hadSame && isSingleCellClick) {
          cell.hazards = cell.hazards.filter((h) => h !== "COAGULATED");
          cell.coag_layers = 0;
        } else {
          if (!cell.hazards.includes("COAGULATED")) cell.hazards.push("COAGULATED");
          cell.coag_layers = layers;
        }
      } else {
        const i = cell.hazards.indexOf(value);
        if (i >= 0 && isSingleCellClick) cell.hazards.splice(i, 1);
        else if (i < 0) cell.hazards.push(value);
      }
      if (activeGame !== "tos") {
        cell.pad_flags = [...cell.hazards];
      }
    } else if (kind === "V4_TERRAIN") {
      cell.overlays_uncertain = false;
      cell.hazards = cell.hazards || [];
      const i = cell.hazards.indexOf(value);
      if (i >= 0 && isSingleCellClick) cell.hazards.splice(i, 1);
      else if (i < 0) cell.hazards.push(value);
    } else if (kind === "PUZZLE_SUB") {
      cell.overlays_uncertain = false;
      cell.overlays = cell.overlays || [];
      const alreadySame = cell.overlays.includes("PUZZLE") && cell.puzzle_submode === value;
      if (alreadySame && isSingleCellClick) {
        cell.overlays = cell.overlays.filter((o) => o !== "PUZZLE");
        cell.puzzle_submode = "NONE";
      } else {
        if (!cell.overlays.includes("PUZZLE")) cell.overlays.push("PUZZLE");
        cell.puzzle_submode = value;
      }
    } else if (kind === "TRAFFIC_SUB") {
      cell.overlays_uncertain = false;
      cell.overlays = cell.overlays || [];
      const alreadySame = cell.overlays.includes("TRAFFIC_LIGHT_MARKER") && cell.traffic_submode === value;
      if (alreadySame && isSingleCellClick) {
        cell.overlays = cell.overlays.filter((o) => o !== "TRAFFIC_LIGHT_MARKER");
        cell.traffic_submode = "NONE";
      } else {
        if (!cell.overlays.includes("TRAFFIC_LIGHT_MARKER")) cell.overlays.push("TRAFFIC_LIGHT_MARKER");
        cell.traffic_submode = value;
      }
    } else if (kind === "OVERLAY") {
      cell.overlays_uncertain = false;
      cell.overlays = cell.overlays || [];
      const i = cell.overlays.indexOf(value);
      if (i >= 0 && isSingleCellClick) {
        cell.overlays.splice(i, 1);
        if (value === "SHATTERED" && cell.element === "EMPTY") {
          cell.element = "UNKNOWN";
        }
      } else if (i < 0) {
        cell.overlays.push(value);
        if (value === "SHATTERED") {
          // ToS #35 碎裂 shatters the runestone into an orb-less black cracked pit (`EMPTY`, `is_rune=0`);
          // if an orb was later dragged into the pit, user can still click 1~6 afterwards to set its color!
          cell.element = "EMPTY";
          cell.variant = "NORMAL";
          cell.race = "NONE";
        } else if (value === "STORM") {
          // ToS #36 暴风 opaque tornado mist hides any underlying cell color -> mask out element (`UNKNOWN`)
          cell.element = "UNKNOWN";
          cell.variant = "NORMAL";
          cell.race = "NONE";
        }
      }
    } else if (kind === "MARK") {
      cell.corner_mark = value;
    } else if (kind === "ERASE_STATES") {
      cell.ignore_cell = false;
      cell.hazards = [];
      cell.pad_flags = [];
      cell.hazards_uncertain = false;
      cell.overlays = [];
      cell.overlays_uncertain = false;
      cell.puzzle_submode = "NONE";
      cell.traffic_submode = "NONE";
      cell.corner_mark = "NONE";
      cell.race = "NONE";
      cell.variant = "NORMAL";
    }
  }

  function getBoardCellFromEvent(ev) {
    const rect = mainCanvas.getBoundingClientRect();
    const cols = currentSample.annotation.cols || 6;
    const rows = currentSample.annotation.rows || 5;
    const c = Math.floor(((ev.clientX - rect.left) / rect.width) * cols);
    const r = Math.floor(((ev.clientY - rect.top) / rect.height) * rows);
    if (c < 0 || c >= cols || r < 0 || r >= rows) return null;
    return { r, c, idx: r * cols + c };
  }

  mainCanvas.addEventListener("contextmenu", (e) => e.preventDefault());
  popupCanvas.addEventListener("contextmenu", (e) => e.preventDefault());

  // Smooth viewport panning with Middle-Mouse or Alt + Left-Drag when zoomed in
  function tryStartViewportPan(ev) {
    const vp = ev.target.closest(".canvas-viewport");
    if (!vp) return false;
    if (ev.button === 1 || (ev.button === 0 && ev.altKey)) {
      ev.preventDefault();
      panState = { vp, x0: ev.clientX, y0: ev.clientY, sl0: vp.scrollLeft, st0: vp.scrollTop };
      vp.classList.add("panning");
      return true;
    }
    return false;
  }

  document.getElementById("canvasViewport").addEventListener("mousedown", (ev) => {
    tryStartViewportPan(ev);
  }, true);
  const popVpEl = document.getElementById("popupCanvasViewport");
  if (popVpEl) {
    popVpEl.addEventListener("mousedown", (ev) => { tryStartViewportPan(ev); }, true);
  }

  mainCanvas.addEventListener("dblclick", (ev) => {
    if (currentMode !== "STRIP" || !currentSample) return;
    const rect = mainCanvas.getBoundingClientRect();
    const nx = Math.max(0, Math.min(1, (ev.clientX - rect.left) / rect.width));
    const ny = Math.max(0, Math.min(1, (ev.clientY - rect.top) / rect.height));
    const boxes = currentSample.annotation.boxes || [];
    let hitIdx = -1;
    let bestArea = 1e9;
    boxes.forEach((b, idx) => {
      const [bx1, by1, bx2, by2] = b.bbox_norm;
      if (nx >= bx1 && nx <= bx2 && ny >= by1 && ny <= by2) {
        const area = (bx2 - bx1) * (by2 - by1);
        if (area < bestArea) { bestArea = area; hitIdx = idx; }
      }
    });
    if (hitIdx >= 0) {
      selectedBoxIdx = hitIdx;
      syncStripInspector();
      renderMainCanvas();
      openStripQuickPopover(ev.clientX, ev.clientY);
    }
  });

  mainCanvas.addEventListener("mousedown", (ev) => {
    if (panState || ev.button === 1 || ev.altKey) return;
    if (!currentSample) return;
    if (currentMode === "CROP") {
      const rect = mainCanvas.getBoundingClientRect();
      const nx = Math.max(0, Math.min(1, (ev.clientX - rect.left) / rect.width));
      const ny = Math.max(0, Math.min(1, (ev.clientY - rect.top) / rect.height));
      const b = currentSample.annotation.viewport_box_norm || [0, 0, 1, 1];
      const tolX = 12 / Math.max(1, rect.width);
      const tolY = 12 / Math.max(1, rect.height);
      const handles = [
        ["nw", b[0], b[1]], ["ne", b[2], b[1]], ["sw", b[0], b[3]], ["se", b[2], b[3]],
        ["n", (b[0] + b[2]) / 2, b[1]], ["s", (b[0] + b[2]) / 2, b[3]],
        ["w", b[0], (b[1] + b[3]) / 2], ["e", b[2], (b[1] + b[3]) / 2],
      ];
      const hitH = handles.find(([, hx, hy]) => Math.abs(nx - hx) <= tolX && Math.abs(ny - hy) <= tolY);
      if (hitH) {
        sourceCropDrag = { mode: "RESIZE", handle: hitH[0], orig: [...b] };
        return;
      }
      if (ny >= b[1] && ny <= b[3]) {
        if (Math.abs(nx - b[0]) <= tolX) { sourceCropDrag = { mode: "RESIZE", handle: "w", orig: [...b] }; return; }
        if (Math.abs(nx - b[2]) <= tolX) { sourceCropDrag = { mode: "RESIZE", handle: "e", orig: [...b] }; return; }
      }
      if (nx >= b[0] && nx <= b[2]) {
        if (Math.abs(ny - b[1]) <= tolY) { sourceCropDrag = { mode: "RESIZE", handle: "n", orig: [...b] }; return; }
        if (Math.abs(ny - b[3]) <= tolY) { sourceCropDrag = { mode: "RESIZE", handle: "s", orig: [...b] }; return; }
      }
      if (nx >= b[0] && nx <= b[2] && ny >= b[1] && ny <= b[3]) {
        sourceCropDrag = { mode: "MOVE", x0: nx, y0: ny, orig: [...b] };
      }
      return;
    }
    if (currentMode === "RAW") {
      const rect = mainCanvas.getBoundingClientRect();
      const nx = Math.max(0, Math.min(1, (ev.clientX - rect.left) / rect.width));
      const ny = Math.max(0, Math.min(1, (ev.clientY - rect.top) / rect.height));
      const boxes = getActiveRawBoxesList();
      const tolX = 10 / Math.max(1, rect.width);
      const tolY = 10 / Math.max(1, rect.height);

      // 1) Check 4-corner resize handles on active box first
      const curB = currentSample.annotation[activeRawBoxKey];
      if (curB && curB.length === 4) {
        const corners = [["nw", curB[0], curB[1]], ["ne", curB[2], curB[1]], ["sw", curB[0], curB[3]], ["se", curB[2], curB[3]]];
        const hitC = corners.find(([, cx, cy]) => Math.abs(nx - cx) <= tolX && Math.abs(ny - cy) <= tolY);
        if (hitC) {
          rawDrag = { mode: "RESIZE", boxKey: activeRawBoxKey, corner: hitC[0], orig: [...curB] };
          return;
        }
      }
      // 2) Hit-test smallest containing region box
      let hitBox = null;
      let bestArea = 1e9;
      boxes.forEach((item) => {
        const b = currentSample.annotation[item.key];
        if (!b || b.length !== 4) return;
        if (nx >= b[0] && nx <= b[2] && ny >= b[1] && ny <= b[3]) {
          const area = (b[2] - b[0]) * (b[3] - b[1]);
          if (area < bestArea) { bestArea = area; hitBox = item; }
        }
      });
      if (hitBox) {
        activeRawBoxKey = hitBox.key;
        document.getElementById("lblRawActiveBox").textContent = `当前框: ${hitBox.label}`;
        rawDrag = { mode: "MOVE", boxKey: hitBox.key, x0: nx, y0: ny, orig: [...currentSample.annotation[hitBox.key]] };
        renderMainCanvas();
      }
      return;
    }
    if (currentMode === "BOARD") {
      const pos = getBoardCellFromEvent(ev);
      if (!pos) return;
      if (ev.button === 2) {
        // Right-click: clear hazards/overlays/pad_flags & AI disagreement hint on cell
        const cell = currentSample.annotation.cells[pos.idx];
        dismissCellDisagreement(pos.idx);
        cell.hazards = [];
        cell.pad_flags = [];
        cell.overlays = [];
        cell.puzzle_submode = "NONE";
        cell.traffic_submode = "NONE";
        cell.hazards_uncertain = false;
        cell.overlays_uncertain = false;
        updateBoardRawCellPreview(pos.idx);
        renderMainCanvas();
        setStatus(`🧹 已清除 (R${pos.r + 1}, C${pos.c + 1}) 的叠加状态与地形`);
        return;
      }
      isDraggingBoard = true;
      dragStartCell = pos;
      dragCurrCell = pos;
      renderMainCanvas();
    } else if (currentMode === "STRIP") {
      const rect = mainCanvas.getBoundingClientRect();
      const nx = Math.max(0, Math.min(1, (ev.clientX - rect.left) / rect.width));
      const ny = Math.max(0, Math.min(1, (ev.clientY - rect.top) / rect.height));
      const boxes = currentSample.annotation.boxes || [];

      // Check 4-corner resize handles on currently selected box first (`9px` tolerance)
      if (ev.button === 0 && !ev.shiftKey && selectedBoxIdx >= 0 && selectedBoxIdx < boxes.length) {
        const sb = boxes[selectedBoxIdx].bbox_norm;
        const tolX = 9 / Math.max(1, rect.width);
        const tolY = 9 / Math.max(1, rect.height);
        const corners = [
          ["nw", sb[0], sb[1]],
          ["ne", sb[2], sb[1]],
          ["sw", sb[0], sb[3]],
          ["se", sb[2], sb[3]],
        ];
        const hitCorner = corners.find(([, cx, cy]) => Math.abs(nx - cx) <= tolX && Math.abs(ny - cy) <= tolY);
        if (hitCorner) {
          stripDrag = { mode: "RESIZE", corner: hitCorner[0], orig: [...sb] };
          return;
        }
      }

      // If multiple boxes overlap, prefer smallest-area box containing cursor
      let hitIdx = -1;
      let bestArea = 1e9;
      boxes.forEach((b, idx) => {
        const [bx1, by1, bx2, by2] = b.bbox_norm;
        if (nx >= bx1 && nx <= bx2 && ny >= by1 && ny <= by2) {
          const area = (bx2 - bx1) * (by2 - by1);
          if (area < bestArea) {
            bestArea = area;
            hitIdx = idx;
          }
        }
      });

      if (ev.button === 2) {
        if (hitIdx >= 0) {
          boxes.splice(hitIdx, 1);
          selectedBoxIdx = boxes.length ? Math.min(selectedBoxIdx, boxes.length - 1) : -1;
          syncStripInspector();
          renderMainCanvas();
        }
        return;
      }
      if (hitIdx >= 0 && !ev.shiftKey) {
        selectedBoxIdx = hitIdx;
        stripDrag = { mode: "MOVE", x0: nx, y0: ny, orig: [...boxes[hitIdx].bbox_norm] };
        syncStripInspector();
        renderMainCanvas();
      } else {
        stripDrag = { mode: "NEW", x0: nx, y0: ny, x1: nx, y1: ny };
      }
    }
  });

  window.addEventListener("mousemove", (ev) => {
    if (panState) {
      panState.vp.scrollLeft = panState.sl0 - (ev.clientX - panState.x0);
      panState.vp.scrollTop = panState.st0 - (ev.clientY - panState.y0);
      return;
    }
    if (currentMode === "CROP" && sourceCropDrag && currentSample) {
      const rect = mainCanvas.getBoundingClientRect();
      const nx = Math.max(0, Math.min(1, (ev.clientX - rect.left) / rect.width));
      const ny = Math.max(0, Math.min(1, (ev.clientY - rect.top) / rect.height));
      if (sourceCropDrag.mode === "MOVE") {
        const dx = nx - sourceCropDrag.x0;
        const dy = ny - sourceCropDrag.y0;
        const [ox1, oy1, ox2, oy2] = sourceCropDrag.orig;
        const bw = ox2 - ox1, bh = oy2 - oy1;
        const nx1 = Math.max(0, Math.min(1 - bw, ox1 + dx));
        const ny1 = Math.max(0, Math.min(1 - bh, oy1 + dy));
        currentSample.annotation.viewport_box_norm = [nx1, ny1, nx1 + bw, ny1 + bh];
      } else if (sourceCropDrag.mode === "RESIZE") {
        let [x1, y1, x2, y2] = sourceCropDrag.orig;
        if (sourceCropDrag.handle.includes("w")) x1 = Math.min(x2 - 0.12, nx);
        if (sourceCropDrag.handle.includes("e")) x2 = Math.max(x1 + 0.12, nx);
        if (sourceCropDrag.handle.includes("n")) y1 = Math.min(y2 - 0.18, ny);
        if (sourceCropDrag.handle.includes("s")) y2 = Math.max(y1 + 0.18, ny);
        currentSample.annotation.viewport_box_norm = [x1, y1, x2, y2];
      }
      updateSourceCropPreviews();
      renderMainCanvas();
      return;
    }
    if (currentMode === "RAW" && rawDrag && currentSample) {
      const rect = mainCanvas.getBoundingClientRect();
      const nx = Math.max(0, Math.min(1, (ev.clientX - rect.left) / rect.width));
      const ny = Math.max(0, Math.min(1, (ev.clientY - rect.top) / rect.height));
      if (rawDrag.mode === "MOVE") {
        const dx = nx - rawDrag.x0;
        const dy = ny - rawDrag.y0;
        const [ox1, oy1, ox2, oy2] = rawDrag.orig;
        const bw = ox2 - ox1, bh = oy2 - oy1;
        const nx1 = Math.max(0, Math.min(1 - bw, ox1 + dx));
        const ny1 = Math.max(0, Math.min(1 - bh, oy1 + dy));
        currentSample.annotation[rawDrag.boxKey] = [nx1, ny1, nx1 + bw, ny1 + bh];
      } else if (rawDrag.mode === "RESIZE") {
        let [x1, y1, x2, y2] = rawDrag.orig;
        if (rawDrag.corner.includes("w")) x1 = Math.min(x2 - 0.10, nx);
        if (rawDrag.corner.includes("e")) x2 = Math.max(x1 + 0.10, nx);
        if (rawDrag.corner.includes("n")) y1 = Math.min(y2 - 0.03, ny);
        if (rawDrag.corner.includes("s")) y2 = Math.max(y1 + 0.03, ny);
        currentSample.annotation[rawDrag.boxKey] = [x1, y1, x2, y2];
      }
      updateRawCropPreviews();
      renderMainCanvas();
      return;
    }
    if (currentMode === "BOARD" && currentSample) {
      const pos = getBoardCellFromEvent(ev);
      if (pos && pos.idx !== hoverBoardCellIdx) {
        hoverBoardCellIdx = pos.idx;
        updateBoardRawCellPreview(pos.idx);
      }
      if (isDraggingBoard && pos) {
        dragCurrCell = pos;
        renderMainCanvas();
      }
    } else if (currentMode === "STRIP" && stripDrag && currentSample) {
      const rect = mainCanvas.getBoundingClientRect();
      const nx = Math.max(0, Math.min(1, (ev.clientX - rect.left) / rect.width));
      const ny = Math.max(0, Math.min(1, (ev.clientY - rect.top) / rect.height));
      if (stripDrag.mode === "NEW") {
        stripDrag.x1 = nx;
        stripDrag.y1 = ny;
        renderMainCanvas();
      } else if (stripDrag.mode === "MOVE" && selectedBoxIdx >= 0) {
        const dx = nx - stripDrag.x0;
        const dy = ny - stripDrag.y0;
        const [ox1, oy1, ox2, oy2] = stripDrag.orig;
        const bw = ox2 - ox1;
        const bh = oy2 - oy1;
        const nx1 = Math.max(0, Math.min(1 - bw, ox1 + dx));
        const ny1 = Math.max(0, Math.min(1 - bh, oy1 + dy));
        currentSample.annotation.boxes[selectedBoxIdx].bbox_norm = [nx1, ny1, nx1 + bw, ny1 + bh];
        updateStripRawCropPreview();
        renderMainCanvas();
      } else if (stripDrag.mode === "RESIZE" && selectedBoxIdx >= 0) {
        let [x1, y1, x2, y2] = stripDrag.orig;
        if (stripDrag.corner.includes("w")) x1 = Math.min(x2 - 0.015, nx);
        if (stripDrag.corner.includes("e")) x2 = Math.max(x1 + 0.015, nx);
        if (stripDrag.corner.includes("n")) y1 = Math.min(y2 - 0.02, ny);
        if (stripDrag.corner.includes("s")) y2 = Math.max(y1 + 0.02, ny);
        currentSample.annotation.boxes[selectedBoxIdx].bbox_norm = [x1, y1, x2, y2];
        updateStripRawCropPreview();
        renderMainCanvas();
      }
    }
  });

  window.addEventListener("mouseup", (ev) => {
    if (panState) {
      panState.vp.classList.remove("panning");
      panState = null;
      return;
    }
    if (currentMode === "CROP" && sourceCropDrag) {
      sourceCropDrag = null;
      return;
    }
    if (currentMode === "RAW" && rawDrag) {
      rawDrag = null;
      return;
    }
    if (currentMode === "BOARD" && isDraggingBoard && dragStartCell && dragCurrCell && currentSample) {
      const cols = currentSample.annotation.cols || 6;
      const r0 = Math.min(dragStartCell.r, dragCurrCell.r);
      const r1 = Math.max(dragStartCell.r, dragCurrCell.r);
      const c0 = Math.min(dragStartCell.c, dragCurrCell.c);
      const c1 = Math.max(dragStartCell.c, dragCurrCell.c);
      const isSingle = r0 === r1 && c0 === c1;
      if (isSingle && ev && ev.shiftKey && activeGame === "tos" && activeBrush.kind === "HAZARD" && activeBrush.value === "UNMATCHABLE") {
        // Shift + Left-Click with `禁咒/禁消(⊘)`: toggle UNMATCHABLE across ALL same-element orbs on the board in 1 click!
        const seedCell = currentSample.annotation.cells[r0 * cols + c0];
        const targetEl = seedCell && seedCell.element;
        if (targetEl && ["WATER", "FIRE", "WOOD", "LIGHT", "DARK", "HEART"].includes(targetEl)) {
          const shouldAdd = !(seedCell.hazards || []).includes("UNMATCHABLE");
          let changedCnt = 0;
          currentSample.annotation.cells.forEach((cl, ci) => {
            if (cl.element === targetEl && !cl.ignore_cell) {
              dismissCellDisagreement(ci);
              cl.hazards_uncertain = false;
              cl.hazards = cl.hazards || [];
              const hi = cl.hazards.indexOf("UNMATCHABLE");
              if (shouldAdd && hi < 0) { cl.hazards.push("UNMATCHABLE"); changedCnt++; }
              else if (!shouldAdd && hi >= 0) { cl.hazards.splice(hi, 1); changedCnt++; }
            }
          });
          isDraggingBoard = false;
          dragStartCell = null;
          dragCurrCell = null;
          updateBoardRawCellPreview(hoverBoardCellIdx);
          renderMainCanvas();
          setStatus(`⚡ 已按同属联动${shouldAdd ? "标定" : "取消"}全盘 ${changedCnt} 颗【${ELEM_SHORT[targetEl]}】禁咒/禁消(⊘)符石！`);
          return;
        }
      }
      for (let r = r0; r <= r1; r++) {
        for (let c = c0; c <= c1; c++) {
          const ci = r * cols + c;
          applyBrushToCell(currentSample.annotation.cells[ci], isSingle, ci);
        }
      }
      isDraggingBoard = false;
      dragStartCell = null;
      dragCurrCell = null;
      updateBoardRawCellPreview(hoverBoardCellIdx);
      renderMainCanvas();
      const paintedCell = currentSample.annotation.cells[r0 * cols + c0];
      const coordLbl = isSingle ? `R${r0 + 1},C${c0 + 1}` : `R${r0 + 1}..${r1 + 1},C${c0 + 1}..${c1 + 1}`;
      if (paintedCell) {
        const ovsNow = (paintedCell.overlays || []).map((o) => OVL_SHORT[o] || o).join("+");
        const hzsNow = (paintedCell.hazards || []).map((h) => HAZ_SHORT[h] || h).join("+");
        setStatus(`✓ 已更新 (${coordLbl}) → 底色:${ELEM_SHORT[paintedCell.element] || paintedCell.element}${ovsNow ? " · 地形:" + ovsNow : ""}${hzsNow ? " · 状态:" + hzsNow : ""}`);
      }
    } else if (currentMode === "STRIP" && stripDrag && currentSample) {
      if (stripDrag.mode === "NEW") {
        const x1 = Math.min(stripDrag.x0, stripDrag.x1);
        const y1 = Math.min(stripDrag.y0, stripDrag.y1);
        const x2 = Math.max(stripDrag.x0, stripDrag.x1);
        const y2 = Math.max(stripDrag.y0, stripDrag.y1);
        stripDrag = null;
        if (x2 - x1 >= 0.015 && y2 - y1 >= 0.02) {
          currentSample.annotation.is_clean_negative = false;
          currentSample.annotation.boxes = currentSample.annotation.boxes || [];
          const newBx = makeBoxFromPresetSpec(x1, y1, x2, y2, findEnemyIconSpec(activeStripPresetUiId));
          currentSample.annotation.boxes.push(newBx);
          selectedBoxIdx = currentSample.annotation.boxes.length - 1;
          syncStripInspector();
          renderMainCanvas();
          if (ev && typeof ev.clientX === "number") {
            openStripQuickPopover(ev.clientX, ev.clientY);
          }
          return;
        }
      } else {
        stripDrag = null;
        syncStripInspector();
      }
      renderMainCanvas();
    }
  });

  mainCanvas.addEventListener("wheel", (ev) => {
    ev.preventDefault();
    setZoom(zoom + (ev.deltaY < 0 ? 0.2 : -0.2));
  }, { passive: false });
  popupCanvas.addEventListener("wheel", (ev) => {
    ev.preventDefault();
    setZoom(zoom + (ev.deltaY < 0 ? 0.2 : -0.2));
  }, { passive: false });

  function syncStripInspector() {
    if (!currentSample || currentMode !== "STRIP") return;
    const boxes = currentSample.annotation.boxes || [];
    const bx = selectedBoxIdx >= 0 && selectedBoxIdx < boxes.length ? boxes[selectedBoxIdx] : null;
    const bxSpec = bx ? findEnemyIconSpec(bx.ui_id || bx.class_id, bx) : null;
    const bxEnc = (bxSpec && bxSpec.enc) ? `${bxSpec.enc} ` : "";
    document.getElementById("selBoxLabel").textContent = bx
      ? `框 #${selectedBoxIdx + 1}: ${bxEnc}${iconZhShort(bx.class_id, bx)}${formatBoxElemSuffix(bx)}`
      : "未选中框 (点图标预设画笔)";

    // Render 1-click box switcher & delete pills
    const pillsWrap = document.getElementById("stripBoxPills");
    if (pillsWrap) {
      pillsWrap.innerHTML = "";
      boxes.forEach((item, idx) => {
        const p = document.createElement("button");
        p.className = "brush-btn" + (idx === selectedBoxIdx ? " active" : "");
        p.style.fontSize = "11px";
        p.style.padding = "2px 6px";
        p.innerHTML = `#${idx + 1} ${iconZhShort(item.class_id, item)}${formatBoxElemSuffix(item)} <span data-del="${idx}" style="color:#fda4af;margin-left:3px;">×</span>`;
        p.onclick = (ev) => {
          if (ev.target && ev.target.dataset && ev.target.dataset.del !== undefined) {
            boxes.splice(idx, 1);
            selectedBoxIdx = boxes.length ? Math.min(selectedBoxIdx, boxes.length - 1) : -1;
          } else {
            selectedBoxIdx = idx;
          }
          syncStripInspector();
          renderMainCanvas();
        };
        pillsWrap.appendChild(p);
      });
    }
    updateStripRawCropPreview();
    renderIconClassList(document.getElementById("inpIconFilter").value);

    document.querySelectorAll("#stripElemButtons .brush-btn").forEach((btn, idx) => {
      btn.classList.toggle("active", !!(bx && bx.elem_mask && bx.elem_mask[idx]));
    });
    const supportsRace = bx && (bx.class_id === "ICON_RACE_SHIELD" || bx.class_id === "ICON_PUZZLE" || bx.ui_id === "UI_FORBID_RACE_ORB");
    const curRace = supportsRace ? (bx.race_shield || "NONE") : "NONE";
    document.querySelectorAll("#stripRaceRow .mini-pill-btn").forEach((btn) => {
      btn.classList.toggle("active", !!(bx && btn.dataset.race === curRace));
    });

    const subRow = document.getElementById("stripSubtypeRow");
    if (subRow) {
      const sk = (bxSpec && bxSpec.subtype_kind) || "";
      if (bx && sk && SUBTYPE_PILL_GROUPS[sk]) {
        const curSub = bx.hazard_subtype || SUBTYPE_PILL_GROUPS[sk][0].id;
        subRow.innerHTML = `<span style="font-size:11px;color:var(--text-muted);align-self:center;margin-right:2px;">子态:</span>`;
        SUBTYPE_PILL_GROUPS[sk].forEach((opt) => {
          const b = document.createElement("button");
          b.className = "mini-pill-btn" + (curSub === opt.id ? " active" : "");
          b.textContent = opt.zh;
          b.onclick = () => {
            bx.hazard_subtype = opt.id;
            syncStripInspector();
            renderMainCanvas();
          };
          subRow.appendChild(b);
        });
        subRow.classList.remove("hidden");
      } else {
        subRow.classList.add("hidden");
        subRow.innerHTML = "";
      }
    }
    document.getElementById("btnToggleStrict").classList.toggle("active", !!(bx && bx.is_strict));
    document.getElementById("btnToggleEnch").classList.toggle("active", !!(bx && bx.is_enchanted));
    document.getElementById("btnToggleIgnoreBox").classList.toggle("active", !!(bx && bx.is_ignore_region));
    document.getElementById("btnToggleHardNeg").classList.toggle("active", !!(bx && bx.is_hard_negative));
    document.getElementById("chkDigitUncertain").checked = !!(bx && bx.digit_uncertain);
    document.getElementById("chkStripExhaustive").checked = currentSample.annotation.is_exhaustive !== false;

    const curOp = bx ? (bx.digit_op || "NONE") : "NONE";
    const curVal = (bx && bx.digit_value !== null && bx.digit_value !== undefined) ? bx.digit_value : null;
    const curUnit = bx ? (bx.digit_unit || "NONE") : "NONE";
    document.querySelectorAll("#digitOpPills .mini-pill-btn").forEach((btn) => {
      btn.classList.toggle("active", !!(bx && btn.dataset.dop === curOp));
    });
    document.querySelectorAll("#digitQuickNumPills .mini-pill-btn").forEach((btn) => {
      btn.classList.toggle("active", !!(bx && curVal !== null && btn.dataset.dnum === String(curVal)));
    });
    document.querySelectorAll("#digitUnitPills .mini-pill-btn").forEach((btn) => {
      btn.classList.toggle("active", !!(bx && btn.dataset.dunit === curUnit));
    });
    document.getElementById("inpDigitVal").value = curVal !== null ? curVal : "";
  }

  function toggleSelectedBoxElem(eidx) {
    if (!currentSample || currentMode !== "STRIP" || selectedBoxIdx < 0) return;
    const bx = currentSample.annotation.boxes[selectedBoxIdx];
    bx.elem_mask[eidx] = bx.elem_mask[eidx] ? 0 : 1;
    syncStripInspector();
    renderMainCanvas();
  }

  async function approveCurrentSourceCrop(isValidApproved = true) {
    if (!currentSample || currentMode !== "CROP") return;
    const a = currentSample.annotation;
    a.is_valid_source = Boolean(isValidApproved);
    a.game = document.getElementById("selCropGame").value;
    const [cs, rs] = document.getElementById("selCropGridSpec").value.split("x").map((v) => parseInt(v, 10));
    a.cols = cs || 6;
    a.rows = rs || 5;
    a.target_pairs = Math.max(0, parseInt(document.getElementById("inpCropMaxPairs").value || "0", 10) || 0);

    setStatus(
      a.is_valid_source
        ? (a.media_type === "video"
            ? "⏳ 正在按人工精准屏框对整支视频智能抽帧并送入 ⓪ 队列（请稍候数秒）..."
            : "✂ 正在按人工精准屏框裁切并送入 ⓪ 队列...")
        : "✕ 正在剔除无效原始素材..."
    );
    const res = await apiPost(`/api/source_crop/${encodeURIComponent(currentSample.sample_id)}/approve`, {
      annotation: a,
      target_pairs: a.target_pairs,
    });
    if (!res.ok) {
      const msg = (res.errors && res.errors.length)
        ? res.errors.join("\n")
        : (res.error || "服务端未返回错误详情（若刚更新过代码，请先重启标定台后端服务后再试）");
      alert("素材截取范围校验未通过：\n" + msg);
      return;
    }
    currentSample = res.sample;
    sampleList[currentIndex].status = currentSample.status;
    sampleList[currentIndex].crop_verified = currentSample.crop_verified;
    const nSpawn = (res.spawned_raw_scenes || []).length;
    const sz = res.cropped_size ? `${res.cropped_size[0]}×${res.cropped_size[1]}` : "";
    setStatus(
      a.is_valid_source
        ? `✓ 屏框已确认 (${sz})，已精准抽帧送入 ⓪ 队列共 ${nSpawn} 组纯净双帧！`
        : `✕ 已剔除无效原始素材 ${currentSample.sample_id}`
    );
    await refreshGlobalStats();
    renderSampleSidebar();
    if (currentIndex + 1 < sampleList.length) {
      await openSampleAt(currentIndex + 1);
    } else {
      renderMainCanvas();
    }
  }

  async function approveCurrentRawScene(isClearApproved = true) {
    if (!currentSample || currentMode !== "RAW") return;
    const a = currentSample.annotation;
    a.is_clear_and_stable = Boolean(isClearApproved);
    a.has_board = document.getElementById("chkRawHasBoard").checked;
    a.has_enemy_hud = document.getElementById("chkRawHasHud").checked;
    a.has_popup = document.getElementById("chkRawHasPopup").checked;
    a.game = document.getElementById("selRawGame").value;
    const [cs, rs] = document.getElementById("selRawGridSpec").value.split("x").map((v) => parseInt(v, 10));
    a.cols = cs || 6;
    a.rows = rs || 5;

    setStatus(a.is_clear_and_stable ? "✂ 正在裁切三区纯净子样本并生成 V4 草稿预标..." : "✕ 正在将模糊/非战斗帧标记剔除...");
    const res = await apiPost(`/api/raw_scene/${encodeURIComponent(currentSample.sample_id)}/approve`, {
      annotation: a,
      run_prelabel: true,
    });
    if (!res.ok) {
      const msg = (res.errors && res.errors.length)
        ? res.errors.join("\n")
        : (res.error || "服务端未返回错误详情（若刚更新过代码，请先重启标定台后端服务后再试）");
      alert("第一阶段质检校验未通过：\n" + msg);
      return;
    }
    currentSample = res.sample;
    sampleList[currentIndex].status = currentSample.status;
    sampleList[currentIndex].crop_verified = currentSample.crop_verified;
    const spawned = (res.spawned_children || []).map((c) => c.kind).join(" + ");
    setStatus(
      a.is_clear_and_stable
        ? `✓ 已完成裁切质检并送入第二阶段队列 (${spawned || "无子区"})！请继续或切至 ①/③ 精标`
        : `✕ 已剔除无效原始帧 ${currentSample.sample_id}`
    );
    await refreshGlobalStats();
    renderSampleSidebar();
    if (currentIndex + 1 < sampleList.length) {
      await openSampleAt(currentIndex + 1);
    } else {
      renderMainCanvas();
    }
  }

  async function saveCurrentSample(advanceNext = false, overrideStatus = "REVIEWED") {
    if (!currentSample) return;
    if (currentMode === "CROP") {
      if (overrideStatus === "FLAGGED") {
        currentSample.annotation.game = document.getElementById("selCropGame").value;
        const [cs, rs] = document.getElementById("selCropGridSpec").value.split("x").map((v) => parseInt(v, 10));
        currentSample.annotation.cols = cs || 6;
        currentSample.annotation.rows = rs || 5;
      } else {
        return approveCurrentSourceCrop(overrideStatus !== "REJECTED");
      }
    }
    if (currentMode === "RAW") {
      if (overrideStatus === "FLAGGED") {
        const a = currentSample.annotation;
        a.has_board = document.getElementById("chkRawHasBoard").checked;
        a.has_enemy_hud = document.getElementById("chkRawHasHud").checked;
        a.has_popup = document.getElementById("chkRawHasPopup").checked;
        a.game = document.getElementById("selRawGame").value;
        const [cs, rs] = document.getElementById("selRawGridSpec").value.split("x").map((v) => parseInt(v, 10));
        a.cols = cs || 6;
        a.rows = rs || 5;
      } else {
        // Deterministic: Save/Enter ALWAYS approves & crops; Reject/X ALWAYS rejects!
        return approveCurrentRawScene(overrideStatus !== "REJECTED");
      }
    }
    if (currentMode === "BOARD") {
      currentSample.annotation.is_valid_board = true;
      const monoChk = document.getElementById("chkMonoBoard");
      if (monoChk) currentSample.annotation.is_monochrome_space = monoChk.checked;
      const disChk = document.getElementById("chkDisguisedBoard");
      if (disChk) currentSample.annotation.is_disguised_illusion = disChk.checked;
    } else if (currentMode === "STRIP") {
      currentSample.annotation.is_exhaustive = document.getElementById("chkStripExhaustive").checked;
      const posBoxes = (currentSample.annotation.boxes || []).filter((b) => !b.is_hard_negative && !b.is_ignore_region);
      currentSample.annotation.is_clean_negative = posBoxes.length === 0 && currentSample.annotation.is_exhaustive !== false;
    }
    const res = await apiPost(`/api/sample/${encodeURIComponent(currentSample.sample_id)}/save`, {
      annotation: currentSample.annotation,
      status: overrideStatus,
    });
    if (!res.ok) {
      alert("逻辑防呆拦截：\n" + (res.errors || []).join("\n"));
      return;
    }
    currentSample = res.sample;
    sampleList[currentIndex].status = currentSample.status;
    sampleList[currentIndex].crop_verified = currentSample.crop_verified;
    sampleList[currentIndex].label_verified = currentSample.label_verified;
    const warnTxt = (res.warnings && res.warnings.length) ? ` (提示: ${res.warnings.join("; ")})` : "";
    if (overrideStatus === "FLAGGED") {
      setStatus(`❓ 已标记为『存疑待查』并保存当前草稿 (${currentSample.sample_id}) · 随时可在左侧状态栏筛选「❓ 存疑待查」回看`);
    } else if (overrideStatus === "REJECTED") {
      setStatus(`✕ 已剔除样本 ${currentSample.sample_id}`);
    } else {
      setStatus(`🏅 已人工确认标定 (双锁就绪) ${currentSample.sample_id}${warnTxt}`);
    }
    await refreshGlobalStats();
    renderSampleSidebar();
    if (advanceNext && currentIndex + 1 < sampleList.length) {
      await openSampleAt(currentIndex + 1);
    } else {
      renderMainCanvas();
    }
  }

  // Special Calibration A: Verified-Only Cluster Thumbnail Wall
  async function loadClusterMode() {
    const group = document.getElementById("selClusterGroup").value || (activeGame === "tos" ? "RACE" : "PAD_FLAG");
    const un = document.getElementById("chkUnassignedOnly").checked ? "1" : "0";
    const cidParam = activeClusterId === "ALL" ? "ALL" : String(activeClusterId);
    const data = await apiGet(`/api/clusters?game=${activeGame}&crop_verified_only=1&group=${group}&cluster_id=${cidParam}&unassigned=${un}&limit=96`);
    clusterItems = data.items || [];
    selectedPatchIds.clear();
    updateSelectedPatchCounter();

    const listEl = document.getElementById("leftListContainer");
    listEl.innerHTML = "";
    const allDiv = document.createElement("div");
    allDiv.className = "sample-item" + (activeClusterId === "ALL" ? " selected" : "");
    allDiv.innerHTML = `<div class="sample-head"><span>已过⓪纯净切片簇</span><b>${data.total}</b></div>`;
    allDiv.onclick = () => { activeClusterId = "ALL"; loadClusterMode(); };
    listEl.appendChild(allDiv);

    (data.clusters || []).forEach((cl) => {
      const d = document.createElement("div");
      d.className = "sample-item" + (activeClusterId === cl.cluster_id ? " selected" : "");
      d.innerHTML = `
        <div class="sample-head"><span>簇 #${cl.cluster_id} · 预判 ${cl.pred_label}</span><span class="badge badge-AMBER">${cl.count}</span></div>
        <div class="sample-sub">已批刷: ${cl.done_count} / ${cl.count}</div>
      `;
      d.onclick = () => { activeClusterId = cl.cluster_id; loadClusterMode(); };
      listEl.appendChild(d);
    });

    // Build 1-click batch assign buttons with game-specific high-DPI reference artwork
    const btnWrap = document.getElementById("clusterAssignButtons");
    btnWrap.innerHTML = "";
    let targets = [];
    let fieldKind = "RACE";
    let refGrp = "RACE";
    if (group === "RACE") {
      targets = schema.races || [];
      fieldKind = "RACE";
      refGrp = "RACE";
    } else if (group === "MARK") {
      targets = schema.corner_marks || [];
      fieldKind = "CORNER_MARK";
      refGrp = "MARK";
    } else if (group === "PAD_FLAG") {
      targets = activeGame === "pad_classic" ? (schema.pad_classic_flags || []) : (schema.pad0_flags || []);
      fieldKind = "PAD_FLAG_ADD";
      refGrp = "PAD_FLAG";
    } else if (group === "PAD_ELEMENT") {
      targets = schema.pad_elements || [];
      fieldKind = "PAD_ELEMENT";
      refGrp = "PAD_ELEMENT";
    } else {
      targets = schema.tos_orb_hazards || schema.hazards || [];
      fieldKind = "HAZARD_ADD";
      refGrp = "HAZARD";
    }

    targets.forEach((t) => {
      const b = document.createElement("button");
      b.className = "btn btn-primary cluster-assign-btn";
      b.dataset.refGroup = refGrp;
      b.dataset.refId = t.id;
      b.dataset.refZh = `批量赋标: ${t.zh}`;
      b.innerHTML = `<img src="/api/ref_icon?group=${refGrp}&id=${encodeURIComponent(t.id)}&v=${REF_VER}" alt="" loading="lazy" /><span>${shortCardLabel(t.zh)}</span>`;
      b.onclick = async () => {
        if (selectedPatchIds.size === 0) return setStatus("请先拉框或点击选择至少一枚缩略图");
        const r = await apiPost("/api/clusters/assign", {
          patch_ids: Array.from(selectedPatchIds),
          field_kind: fieldKind,
          label_value: t.id,
        });
        setStatus(`⚡ 专项批刷完成：一次更新 ${r.updated_patches} 枚纯净切片并回写 ${r.updated_boards} 张原盘草稿（请回 ① 整盘确认解锁训练证书）！`);
        await refreshGlobalStats();
        await loadClusterMode();
      };
      btnWrap.appendChild(b);
    });

    if (fieldKind === "HAZARD_ADD" || fieldKind === "PAD_FLAG_ADD") {
      const clrBtn = document.createElement("button");
      clrBtn.className = "btn btn-danger cluster-assign-btn";
      clrBtn.textContent = "✕ 清除状态";
      clrBtn.onclick = async () => {
        if (selectedPatchIds.size === 0) return setStatus("请先拉框或点击选择至少一枚缩略图");
        const r = await apiPost("/api/clusters/assign", {
          patch_ids: Array.from(selectedPatchIds),
          field_kind: fieldKind === "PAD_FLAG_ADD" ? "PAD_FLAG_CLEAR" : "HAZARD_CLEAR",
          label_value: "ALL",
        });
        setStatus(`⚡ 已清除 ${r.updated_patches} 枚切片上的叠加异常状态！`);
        await loadClusterMode();
      };
      btnWrap.appendChild(clrBtn);
    }

    const grid = document.getElementById("thumbGrid");
    grid.innerHTML = "";
    if (!clusterItems.length) {
      grid.innerHTML = `<div style="grid-column:1/-1;padding:24px;color:#94a3b8;font-size:13px;">当前已过 ⓪ 的盘面中暂无此类别的待核验候选切片（可点击左侧『🔄 从已过⓪纯净盘面刷新聚类』或切换上方其他聚类目标）。</div>`;
      return;
    }
    clusterItems.forEach((it) => {
      const card = document.createElement("div");
      card.className = "thumb-card" + (it.assigned_label ? " assigned" : "");
      card.dataset.pid = it.patch_id;
      const mode = (group === "RACE" || group === "MARK") ? "TOP_RIGHT" : "FULL";
      const src = `/api/patch_crop?path=${encodeURIComponent(it.media_a_path)}&cols=${it.cols}&rows=${it.rows}&cell=${it.cell_idx}&mode=${mode}`;
      card.innerHTML = `
        <img src="${src}" loading="lazy" />
        <div class="thumb-lbl">${it.assigned_label ? "✓" + it.assigned_label : it.pred_label}</div>
      `;
      card.onclick = (ev) => {
        if (!ev.ctrlKey && !ev.shiftKey) selectedPatchIds.clear();
        if (selectedPatchIds.has(it.patch_id)) selectedPatchIds.delete(it.patch_id);
        else selectedPatchIds.add(it.patch_id);
        syncThumbSelectionVisuals();
      };
      grid.appendChild(card);
    });
  }

  function syncThumbSelectionVisuals() {
    document.querySelectorAll(".thumb-card").forEach((el) => {
      el.classList.toggle("selected", selectedPatchIds.has(el.dataset.pid));
    });
    updateSelectedPatchCounter();
  }

  function updateSelectedPatchCounter() {
    document.getElementById("selPatchCount").textContent = String(selectedPatchIds.size);
  }

  // Lasso rubber-band selection on Mode 2 Thumbnail Wall
  const thumbVpEl = document.getElementById("thumbWallViewport");
  const lassoEl = document.getElementById("lassoRect");
  thumbVpEl.addEventListener("mousedown", (ev) => {
    if (currentMode !== "CLUSTER" || ev.target.closest(".thumb-card")) return;
    lassoStart = { x: ev.clientX, y: ev.clientY };
    if (!ev.ctrlKey) { selectedPatchIds.clear(); syncThumbSelectionVisuals(); }
    lassoEl.style.display = "block";
    lassoEl.style.left = `${ev.clientX}px`;
    lassoEl.style.top = `${ev.clientY}px`;
    lassoEl.style.width = "0px";
    lassoEl.style.height = "0px";
  });
  window.addEventListener("mousemove", (ev) => {
    if (!lassoStart) return;
    const x0 = Math.min(lassoStart.x, ev.clientX);
    const y0 = Math.min(lassoStart.y, ev.clientY);
    const w = Math.abs(ev.clientX - lassoStart.x);
    const h = Math.abs(ev.clientY - lassoStart.y);
    lassoEl.style.left = `${x0}px`;
    lassoEl.style.top = `${y0}px`;
    lassoEl.style.width = `${w}px`;
    lassoEl.style.height = `${h}px`;
    document.querySelectorAll(".thumb-card").forEach((card) => {
      const r = card.getBoundingClientRect();
      const hit = !(r.right < x0 || r.left > x0 + w || r.bottom < y0 || r.top > y0 + h);
      if (hit) selectedPatchIds.add(card.dataset.pid);
    });
    syncThumbSelectionVisuals();
  });
  window.addEventListener("mouseup", () => {
    if (lassoStart) { lassoStart = null; lassoEl.style.display = "none"; }
  });

  // Special Calibration B: Auto PP-OCRv5 Popup Skill Verification Studio (Zero Manual Typing!)
  async function runAutoPopupOcr(showToast = true) {
    if (!currentSample || currentMode !== "POPUP") return;
    if (showToast) setStatus("🤖 正在调用 PP-OCRv5 Mobile (det+rec) 自动识别敌技弹窗文本行与灰字状态...");
    const res = await apiPost(`/api/popup/${encodeURIComponent(currentSample.sample_id)}/auto_ocr`, {
      tight_box_norm: currentSample.annotation.tight_box_norm,
    });
    if (res && res.ok && res.sample) {
      currentSample = res.sample;
      if (showToast) {
        setStatus(`✓ PP-OCRv5 自动识别完成：共提取 ${(currentSample.annotation.lines || []).length} 行技能文本，命中 ${(currentSample.live_parsed_chips || []).length} 个解盾胶囊！`);
      }
    }
    renderPopupStudio();
  }

  function renderPopupStudio() {
    if (!currentSample || !imgA) return;
    const maxH = 640;
    const sc = Math.min(1.0, maxH / Math.max(1, imgA.height)) * zoom;
    popupCanvas.width = Math.round(imgA.width * sc);
    popupCanvas.height = Math.round(imgA.height * sc);
    pctx.drawImage(imgA, 0, 0, popupCanvas.width, popupCanvas.height);

    const lines = currentSample.annotation.lines || [];
    if (!peekingRaw && overlayMode !== "RAW") {
      const tb = currentSample.annotation.tight_box_norm || [0.05, 0.16, 0.95, 0.82];
      pctx.strokeStyle = "#22c55e";
      pctx.lineWidth = 2;
      pctx.strokeRect(
        tb[0] * popupCanvas.width, tb[1] * popupCanvas.height,
        (tb[2] - tb[0]) * popupCanvas.width, (tb[3] - tb[1]) * popupCanvas.height
      );
      lines.forEach((ln) => {
        const b = ln.bbox_norm;
        if (!b || b.length !== 4) return;
        pctx.strokeStyle = ln.is_greyed ? "rgba(148,163,184,0.65)" : "rgba(56,189,248,0.85)";
        pctx.lineWidth = 1.4;
        pctx.strokeRect(
          b[0] * popupCanvas.width, b[1] * popupCanvas.height,
          (b[2] - b[0]) * popupCanvas.width, (b[3] - b[1]) * popupCanvas.height
        );
      });
    }

    const listWrap = document.getElementById("ocrLinesList");
    listWrap.innerHTML = "";
    if (!lines.length) {
      listWrap.innerHTML = `<div style="padding:12px;font-size:12px;color:#94a3b8;">尚未提取到文本行，请点击右上角 <b>⚡ AI 自动识字</b> 自动运行 PP-OCRv5！</div>`;
    }
    lines.forEach((ln, idx) => {
      const row = document.createElement("div");
      row.className = "ocr-line-row" + (ln.is_greyed ? " greyed" : "");
      const btnGrey = document.createElement("button");
      btnGrey.className = "btn" + (ln.is_greyed ? "" : " active");
      btnGrey.textContent = ln.is_greyed ? "⊘已无视灰字" : "✦生效白字";
      btnGrey.onclick = () => {
        ln.is_greyed = !ln.is_greyed;
        refreshPopupChipsPreview();
        renderPopupStudio();
      };
      const inp = document.createElement("input");
      inp.type = "text";
      inp.value = ln.text || "";
      inp.readOnly = true;
      inp.title = "默认只读防误触；双击可微调个别生僻字";
      inp.ondblclick = () => { inp.readOnly = false; inp.focus(); };
      inp.onblur = () => { inp.readOnly = true; };
      inp.onchange = () => { ln.text = inp.value; refreshPopupChipsPreview(); };
      const btnDel = document.createElement("button");
      btnDel.className = "btn btn-danger";
      btnDel.title = "剔除此无关UI噪点行";
      btnDel.textContent = "✕";
      btnDel.onclick = () => { lines.splice(idx, 1); refreshPopupChipsPreview(); renderPopupStudio(); };
      row.append(btnGrey, inp, btnDel);
      listWrap.appendChild(row);
    });
    renderPopupChipsDom(currentSample.live_parsed_chips || []);
  }

  async function refreshPopupChipsPreview() {
    if (!currentSample) return;
    const res = await apiPost("/api/popup/preview_chips", { lines: currentSample.annotation.lines || [] });
    currentSample.live_parsed_chips = res.chips || [];
    renderPopupChipsDom(currentSample.live_parsed_chips);
  }

  function renderPopupChipsDom(chips) {
    const w = document.getElementById("popupParsedChips");
    w.innerHTML = "";
    if (!chips.length) {
      w.innerHTML = `<span style="font-size:12px;color:var(--text-muted);">暂无匹配的盘面解盾芯片 (或全部为灰字无视技能)</span>`;
      return;
    }
    chips.forEach((c) => {
      const s = document.createElement("span");
      s.className = "badge badge-GREEN";
      s.style.padding = "4px 8px";
      s.textContent = `✦ ${c.chipId} (${c.matchedText})`;
      w.appendChild(s);
    });
  }

  // Bind Controls & Keyboard Shortcuts
  function bindEvents() {
    document.addEventListener("mouseover", (ev) => {
      const refEl = ev.target.closest("[data-ref-group]");
      if (refEl) showRefHoverCard(refEl);
    });
    document.addEventListener("mouseout", (ev) => {
      const refEl = ev.target.closest("[data-ref-group]");
      if (refEl && !refEl.contains(ev.relatedTarget)) hideRefHoverCard();
    });
    // Top-level 3-Game Switcher & Prerequisite Gate Go-To-Stage-0 Button
    document.querySelectorAll(".game-tab").forEach((btn) => {
      btn.onclick = () => { hideRefHoverCard(); switchGame(btn.dataset.game); };
    });
    document.getElementById("btnGoToStage0").onclick = () => switchMode("RAW");

    document.getElementById("btnRefreshList").onclick = async () => {
      schema = await apiGet("/api/schema");
      buildPalettes(activeGame);
      await refreshGlobalStats();
      await loadSampleQueue();
    };
    document.getElementById("selTriage").onchange = () => loadSampleQueue();
    document.getElementById("selStatus").onchange = () => loadSampleQueue();

    // Pre-Stage-0 SOURCE_CROP Inspector bindings
    document.getElementById("btnCropFullFrame").onclick = () => {
      if (!currentSample || currentMode !== "CROP") return;
      currentSample.annotation.viewport_box_norm = [0.0, 0.0, 1.0, 1.0];
      updateSourceCropPreviews();
      renderMainCanvas();
      setStatus("⤢ 已一键铺满全图 [0, 0, W, H]");
    };
    document.getElementById("btnCropAutoDetect").onclick = async () => {
      if (!currentSample || currentMode !== "CROP") return;
      setStatus("⚡ 正在运行 AI 自动屏框初定位...");
      const res = await apiPost(`/api/source_crop/${encodeURIComponent(currentSample.sample_id)}/auto_box`, {});
      if (!res.ok) return alert("自动初定位失败: " + (res.error || ""));
      currentSample.annotation.viewport_box_norm = res.viewport_box_norm || [0, 0, 1, 1];
      if (res.cols && res.rows) {
        currentSample.annotation.cols = res.cols;
        currentSample.annotation.rows = res.rows;
      }
      syncSourceCropInspector();
      updateSourceCropPreviews();
      renderMainCanvas();
      setStatus(res.detected ? "⚡ AI 自动初定位完成（请核对左右边界放大镜后再确认）" : "⚠ 未检出自动侧栏，已回退全图，请手动拖框");
    };
    ["inpCropX1", "inpCropY1", "inpCropX2", "inpCropY2"].forEach((id) => {
      document.getElementById(id).onchange = () => {
        if (!currentSample || currentMode !== "CROP" || !imgA) return;
        const w = Math.max(1, imgA.width), h = Math.max(1, imgA.height);
        let x1 = Math.max(0, Math.min(w - 8, parseInt(document.getElementById("inpCropX1").value || "0", 10) || 0));
        let y1 = Math.max(0, Math.min(h - 8, parseInt(document.getElementById("inpCropY1").value || "0", 10) || 0));
        let x2 = Math.max(x1 + 8, Math.min(w, parseInt(document.getElementById("inpCropX2").value || String(w), 10) || w));
        let y2 = Math.max(y1 + 8, Math.min(h, parseInt(document.getElementById("inpCropY2").value || String(h), 10) || h));
        currentSample.annotation.viewport_box_norm = [x1 / w, y1 / h, x2 / w, y2 / h];
        updateSourceCropPreviews();
        renderMainCanvas();
      };
    });
    document.getElementById("selCropGridSpec").onchange = (e) => {
      if (!currentSample || currentMode !== "CROP") return;
      const [cs, rs] = e.target.value.split("x").map((v) => parseInt(v, 10));
      currentSample.annotation.cols = cs || 6;
      currentSample.annotation.rows = rs || 5;
      updateSourceCropPreviews();
      renderMainCanvas();
    };
    document.getElementById("selCropGame").onchange = (e) => {
      if (!currentSample || currentMode !== "CROP") return;
      currentSample.annotation.game = e.target.value;
      syncSourceCropInspector();
    };
    document.getElementById("inpCropMaxPairs").onchange = (e) => {
      if (!currentSample || currentMode !== "CROP") return;
      currentSample.annotation.target_pairs = Math.max(0, parseInt(e.target.value || "0", 10) || 0);
    };

    // Stage-1 Raw Inspector bindings (Single action bar at top; zero duplicate checkboxes/buttons!)
    ["chkRawHasBoard", "chkRawHasHud", "chkRawHasPopup"].forEach((cid) => {
      document.getElementById(cid).onchange = () => {
        if (!currentSample || currentMode !== "RAW") return;
        currentSample.annotation.has_board = document.getElementById("chkRawHasBoard").checked;
        currentSample.annotation.has_enemy_hud = document.getElementById("chkRawHasHud").checked;
        currentSample.annotation.has_popup = document.getElementById("chkRawHasPopup").checked;
        syncRawInspector();
        updateRawCropPreviews();
        renderMainCanvas();
      };
    });
    document.getElementById("selRawGame").onchange = (e) => {
      if (!currentSample || currentMode !== "RAW") return;
      currentSample.annotation.game = e.target.value;
      syncRawInspector();
      updateRawCropPreviews();
      renderMainCanvas();
    };
    document.getElementById("selRawGridSpec").onchange = (e) => {
      if (!currentSample || currentMode !== "RAW") return;
      const [cs, rs] = e.target.value.split("x").map((v) => parseInt(v, 10));
      currentSample.annotation.cols = cs || 6;
      currentSample.annotation.rows = rs || 5;
      updateRawCropPreviews();
      renderMainCanvas();
    };
    document.getElementById("btnSnapTeamBar").onclick = () => {
      if (!currentSample || currentMode !== "RAW") return;
      const b = currentSample.annotation.board_box_norm || [0, 0.54, 1, 0.935];
      const ch = (b[3] - b[1]) / Math.max(1, currentSample.annotation.rows || 5);
      currentSample.annotation.team_bar_box_norm = [b[0], Math.max(0, b[1] - 1.5 * ch), b[2], Math.max(0.02, b[1] - 0.38 * ch)];
      updateRawCropPreviews();
      renderMainCanvas();
    };

    // TeamBar 6-slot clicker (synced 1:1 with #buoyDirectSlotPills)
    const tbCv = document.getElementById("teamBarCanvas");
    if (tbCv) {
      tbCv.onclick = (ev) => {
        if (!currentSample || currentMode !== "BOARD") return;
        const r = tbCv.getBoundingClientRect();
        const slot = Math.min(6, Math.max(1, Math.floor(((ev.clientX - r.left) / Math.max(1, r.width)) * 6) + 1));
        const cur = parseInt(currentSample.annotation.starting_buoy_col || 0, 10);
        const wasUnc = !!currentSample.annotation.buoy_uncertain;
        currentSample.annotation.buoy_uncertain = false;
        currentSample.annotation.starting_buoy_col = (!wasUnc && cur === slot) ? 0 : slot;
        renderTeamBarCanvas();
      };
    }
    document.getElementById("chkStripExhaustive").onchange = (e) => {
      if (!currentSample || currentMode !== "STRIP") return;
      currentSample.annotation.is_exhaustive = e.target.checked;
    };
    document.getElementById("selClusterGroup").onchange = () => { activeClusterId = "ALL"; loadClusterMode(); };
    document.getElementById("chkUnassignedOnly").onchange = () => loadClusterMode();
    document.getElementById("btnRebuildClusters").onclick = async () => {
      setStatus(`🔄 正在从 ${activeGame} 已通过 ⓪ (crop_verified=1) 的纯净盘面重建单格切片聚类...`);
      const rb = await apiPost("/api/clusters/rebuild", { game: activeGame });
      setStatus(`✓ 已从 ${rb.verified_boards || 0} 张已过 ⓪ 纯净盘面提取 ${rb.indexed_patches || 0} 枚候选切片！`);
      await refreshGlobalStats();
      await loadClusterMode();
    };

    document.getElementById("btnPrev").onclick = () => openSampleAt(currentIndex - 1);
    document.getElementById("btnNext").onclick = () => openSampleAt(currentIndex + 1);
    document.getElementById("btnFrameA").onclick = () => { showingFrameB = false; updateFrameBtns(); renderMainCanvas(); };
    document.getElementById("btnFrameB").onclick = () => { showingFrameB = !showingFrameB; updateFrameBtns(); renderMainCanvas(); };
    document.getElementById("btnDiffHeat").onclick = (e) => {
      showDiffHeatmap = !showDiffHeatmap;
      e.currentTarget.classList.toggle("active", showDiffHeatmap);
      renderMainCanvas();
    };
    document.getElementById("btnOverlayMode").onclick = () => cycleOverlayMode();
    updateOverlayBtnLabel();
    document.getElementById("btnZoomIn").onclick = () => setZoom(zoom + 0.25);
    document.getElementById("btnZoomOut").onclick = () => setZoom(zoom - 0.25);
    document.getElementById("btnZoomFit").onclick = () => {
      setZoom(defaultZoomForMode(currentMode));
      const vp = document.getElementById(currentMode === "POPUP" ? "popupCanvasViewport" : "canvasViewport");
      if (vp) { vp.scrollLeft = 0; vp.scrollTop = 0; }
    };

    document.getElementById("btnSaveNext").onclick = () => saveCurrentSample(true, "REVIEWED");
    document.getElementById("btnFlagDoubt").onclick = () => saveCurrentSample(true, "FLAGGED");
    document.getElementById("btnReject").onclick = () => saveCurrentSample(true, "REJECTED");
    document.getElementById("btnUndo").onclick = async () => {
      if (!currentSample) return;
      const r = await apiPost(`/api/sample/${encodeURIComponent(currentSample.sample_id)}/undo`);
      if (r.ok) { currentSample = r.sample; syncBoardGlobals(); syncStripInspector(); renderMainCanvas(); setStatus("↶ 已撤销上一步修改"); }
    };
    document.getElementById("btnRedo").onclick = async () => {
      if (!currentSample) return;
      const r = await apiPost(`/api/sample/${encodeURIComponent(currentSample.sample_id)}/redo`);
      if (r.ok) { currentSample = r.sample; syncBoardGlobals(); syncStripInspector(); renderMainCanvas(); setStatus("↷ 已重做修改"); }
    };

    document.getElementById("btnPropagateRace").onclick = triggerPropagateRace;
    document.getElementById("btnSelectAllPatches").onclick = () => {
      clusterItems.forEach((it) => selectedPatchIds.add(it.patch_id));
      syncThumbSelectionVisuals();
    };
    document.getElementById("btnClearSelPatches").onclick = () => {
      selectedPatchIds.clear();
      syncThumbSelectionVisuals();
    };

    // Strip Inspector controls (Categorized 119-Icon Picker + Floating Popover + Single-Source Digit Chips)
    document.getElementById("inpIconFilter").oninput = (e) => renderIconClassList(e.target.value);
    document.getElementById("btnClearIconFilter").onclick = () => {
      const inp = document.getElementById("inpIconFilter");
      inp.value = "";
      renderIconClassList("");
    };
    document.getElementById("btnCloseSqp").onclick = hideStripQuickPopover;
    document.getElementById("inpSqpSearch").oninput = (e) => renderSqpGrid(e.target.value);
    document.getElementById("inpSqpSearch").onkeydown = (ev) => {
      if (ev.key === "Escape") { ev.stopPropagation(); hideStripQuickPopover(); return; }
      if (ev.key === "Enter") {
        ev.preventDefault();
        ev.stopPropagation();
        const hits = filterEnemyIcons(ev.target.value, sqpActiveCat);
        if (hits.length > 0) handlePickEnemyIconSpec(hits[0], true);
      }
    };
    document.addEventListener("mousedown", (ev) => {
      const pop = document.getElementById("stripQuickPopover");
      if (pop && !pop.classList.contains("hidden") && !pop.contains(ev.target) && ev.target !== mainCanvas) {
        hideStripQuickPopover();
      }
    });

    document.getElementById("btnClearAllBoxes").onclick = () => {
      if (!currentSample || currentMode !== "STRIP") return;
      currentSample.annotation.boxes = [];
      currentSample.annotation.is_clean_negative = true;
      selectedBoxIdx = -1;
      syncStripInspector();
      renderMainCanvas();
      setStatus("🧹 已清空当前顶栏全部框；若确认无敌技图标，按顶部 Enter 即可作为纯负样本保存！");
    };
    document.getElementById("btnToggleStrict").onclick = () => {
      if (!currentSample || selectedBoxIdx < 0) return;
      const bx = currentSample.annotation.boxes[selectedBoxIdx];
      bx.is_strict = !bx.is_strict; syncStripInspector(); renderMainCanvas();
    };
    document.getElementById("btnToggleEnch").onclick = () => {
      if (!currentSample || selectedBoxIdx < 0) return;
      const bx = currentSample.annotation.boxes[selectedBoxIdx];
      bx.is_enchanted = !bx.is_enchanted; syncStripInspector(); renderMainCanvas();
    };
    document.getElementById("btnToggleIgnoreBox").onclick = () => {
      if (!currentSample || selectedBoxIdx < 0) return;
      const bx = currentSample.annotation.boxes[selectedBoxIdx];
      bx.is_ignore_region = !bx.is_ignore_region;
      if (bx.is_ignore_region) { bx.is_hard_negative = false; bx.class_id = "IGNORE_UNCERTAIN_ICON"; bx.ui_id = ""; }
      syncStripInspector(); renderMainCanvas();
    };
    document.getElementById("btnToggleHardNeg").onclick = () => {
      if (!currentSample || selectedBoxIdx < 0) return;
      const bx = currentSample.annotation.boxes[selectedBoxIdx];
      bx.is_hard_negative = !bx.is_hard_negative;
      if (bx.is_hard_negative) { bx.is_ignore_region = false; bx.class_id = "HARD_NEG_MONSTER_PART"; }
      syncStripInspector(); renderMainCanvas();
    };
    document.getElementById("chkDigitUncertain").onchange = (e) => {
      if (!currentSample || selectedBoxIdx < 0) return;
      const bx = currentSample.annotation.boxes[selectedBoxIdx];
      bx.digit_uncertain = e.target.checked;
      if (bx.digit_uncertain) { bx.has_digit = true; bx.digit_value = null; }
      syncStripInspector(); renderMainCanvas();
    };
    document.getElementById("inpDigitVal").oninput = (e) => {
      if (!currentSample || selectedBoxIdx < 0) return;
      const bx = currentSample.annotation.boxes[selectedBoxIdx];
      const v = String(e.target.value || "").trim();
      if (v === "") {
        bx.digit_value = null;
        if (!bx.digit_uncertain) bx.has_digit = false;
      } else {
        const parsed = Math.max(0, Math.min(99, parseInt(v, 10)));
        if (!Number.isNaN(parsed)) {
          bx.digit_value = parsed;
          bx.has_digit = true;
          bx.digit_uncertain = false;
        }
      }
      syncStripInspector();
      renderMainCanvas();
    };
    const btnClearElem = document.getElementById("btnClearBoxElem");
    if (btnClearElem) {
      btnClearElem.onclick = () => {
        if (!currentSample || currentMode !== "STRIP" || selectedBoxIdx < 0) return;
        currentSample.annotation.boxes[selectedBoxIdx].elem_mask = [0, 0, 0, 0, 0, 0];
        syncStripInspector();
        renderMainCanvas();
      };
    }
    document.getElementById("btnClearDigit").onclick = () => {
      if (!currentSample || selectedBoxIdx < 0) return;
      const bx = currentSample.annotation.boxes[selectedBoxIdx];
      bx.has_digit = false;
      bx.digit_uncertain = false;
      bx.digit_op = "NONE";
      bx.digit_value = null;
      bx.digit_unit = "NONE";
      syncStripInspector();
      renderMainCanvas();
    };

    document.getElementById("btnRunAutoOcr").onclick = () => runAutoPopupOcr(true);
    document.getElementById("btnAddOcrLine").onclick = () => {
      if (!currentSample || currentMode !== "POPUP") return;
      currentSample.annotation.lines = currentSample.annotation.lines || [];
      currentSample.annotation.lines.push({ bbox_norm: [0.08, 0.5, 0.92, 0.55], text: "", is_greyed: false });
      renderPopupStudio();
    };

    document.getElementById("btnHelp").onclick = showHelpModal;
    document.getElementById("btnIngestRaw").onclick = showIngestRawModal;
    document.getElementById("btnCloseModal").onclick = () => document.getElementById("infoModal").classList.remove("open");
    document.getElementById("btnExportV4").onclick = runExportVerifiedV4Dataset;

    // Global Hotkeys
    window.addEventListener("keydown", async (ev) => {
      if (["INPUT", "SELECT", "TEXTAREA"].includes(document.activeElement.tagName)) return;
      const k = ev.key.toLowerCase();
      if (ev.ctrlKey && k === "z") { ev.preventDefault(); document.getElementById("btnUndo").click(); return; }
      if (ev.ctrlKey && k === "y") { ev.preventDefault(); document.getElementById("btnRedo").click(); return; }
      if (ev.key === "Escape") { hideStripQuickPopover(); return; }

      if (ev.code === "Space") {
        ev.preventDefault();
        showingFrameB = !showingFrameB;
        updateFrameBtns();
        renderMainCanvas();
        if (currentMode === "RAW") updateRawCropPreviews();
        if (currentMode === "CROP") updateSourceCropPreviews();
        return;
      }
      if (ev.key === "Enter") { ev.preventDefault(); await saveCurrentSample(true, "REVIEWED"); return; }
      if (ev.key === "ArrowRight") { ev.preventDefault(); await openSampleAt(currentIndex + 1); return; }
      if (ev.key === "ArrowLeft") { ev.preventDefault(); await openSampleAt(currentIndex - 1); return; }
      if (k === "v" && !ev.ctrlKey && !ev.altKey) {
        if (!peekingRaw) {
          peekingRaw = true;
          updateOverlayBtnLabel();
          renderMainCanvas();
          if (currentMode === "POPUP") renderPopupStudio();
        }
        return;
      }
      if (k === "t" && !ev.ctrlKey) { cycleOverlayMode(); return; }
      if (k === "x") { await saveCurrentSample(true, "REJECTED"); return; }
      if (!ev.ctrlKey && !ev.altKey && (ev.key === "?" || ev.key === "/")) {
        ev.preventDefault();
        await saveCurrentSample(true, "FLAGGED");
        return;
      }
      if (k === "d" && currentMode === "BOARD") { document.getElementById("btnDiffHeat").click(); return; }

      if (currentMode === "BOARD") {
        const elemMap = { "1": "WATER", "2": "FIRE", "3": "WOOD", "4": "LIGHT", "5": "DARK", "6": "HEART", "q": "HIDDEN" };
        if (elemMap[k]) return selectBrush("ELEMENT", elemMap[k], ELEM_SHORT[elemMap[k]]);
        if (k === "i") return selectBrush("IGNORE_CELL", "TOGGLE", "⊘整格跳过(免算)");
        if (k === "u") return selectBrush("VARIANT", "UNCERTAIN", "⊘变体免算");
        if (k === "e") return selectBrush("VARIANT", "ENCHANTED", "强化(+)");
        if (k === "w") return selectBrush("VARIANT", "WEAKENED", "弱化(-)");
        const raceMap = { g: "GOD", m: "DEMON", h: "HUMAN", b: "BEAST", l: "DRAGON", f: "ELF", j: "MACHINA" };
        if (raceMap[k]) return selectBrush("RACE", raceMap[k], RACE_SHORT[raceMap[k]]);
        if (k === "k" && activeGame === "tos") return selectBrush("HAZARD", "BLESSED_SHIELD", "加护白盾", "BLESSED_SHIELD");
        if (k === "p" && activeGame === "tos") return selectBrush("OVERLAY", "PUZZLE", "拼图框", "PUZZLE");
      } else if (currentMode === "STRIP" && selectedBoxIdx >= 0) {
        if (ev.key === "Delete" || ev.key === "Backspace") {
          currentSample.annotation.boxes.splice(selectedBoxIdx, 1);
          selectedBoxIdx = currentSample.annotation.boxes.length ? Math.min(selectedBoxIdx, currentSample.annotation.boxes.length - 1) : -1;
          syncStripInspector();
          renderMainCanvas();
          return;
        }
        if (k >= "1" && k <= "6") return toggleSelectedBoxElem(parseInt(k, 10) - 1);
        if (k === "s") return document.getElementById("btnToggleStrict").click();
        if (k === "e") return document.getElementById("btnToggleEnch").click();
        if (k === "u") return document.getElementById("btnToggleIgnoreBox").click();
        if (k === "n") return document.getElementById("btnToggleHardNeg").click();
      }
    });

    window.addEventListener("keyup", (ev) => {
      if (ev.key && ev.key.toLowerCase() === "v" && peekingRaw) {
        peekingRaw = false;
        updateOverlayBtnLabel();
        renderMainCanvas();
        if (currentMode === "POPUP") renderPopupStudio();
      }
    });
    window.addEventListener("blur", () => {
      if (peekingRaw) {
        peekingRaw = false;
        updateOverlayBtnLabel();
        renderMainCanvas();
      }
    });
  }

  function updateFrameBtns() {
    document.getElementById("btnFrameA").classList.toggle("active", !showingFrameB);
    document.getElementById("btnFrameB").classList.toggle("active", showingFrameB);
  }

  async function triggerPropagateRace() {
    if (!currentSample || currentMode !== "BOARD") return;
    let chosenRace = activeBrush.kind === "RACE" ? activeBrush.value : "NONE";
    if (chosenRace === "NONE") {
      const found = (currentSample.annotation.cells || []).find((c) => c.race && c.race !== "NONE");
      if (found) chosenRace = found.race;
    }
    if (!chosenRace || chosenRace === "NONE") {
      return alert("请先在右侧种族画笔选定目标种族（或当前盘面至少标有一颗种族珠）！");
    }
    const r = await apiPost(`/api/sample/${encodeURIComponent(currentSample.sample_id)}/propagate_race`, { race: chosenRace });
    setStatus(`⚡ 已将种族 [${chosenRace}] 自动传播至同视频 (${r.video_id}) 的 ${r.updated_boards} 张盘面共 ${r.updated_cells} 颗候选珠！`);
  }

  function showHelpModal() {
    document.getElementById("modalTitle").textContent = "AutoDora V4 三游戏隔离 · 顺序有条件标定工作台全套指南";
    document.getElementById("modalBody").innerHTML = `
      <p><b>一、三游戏顶层物理隔离 & 顺序前置门禁 (⓪ → ① → ② + 🧩专项标定区)</b></p>
      <ul style="padding-left:18px;margin-bottom:8px;">
        <li>顶栏先选游戏：<b>神魔之塔 (tos)</b> / <b>智龙迷城 0 (pad0)</b> / <b>经典智龙迷城 (pad_classic)</b>，三游戏队列、专属棋盘规格与画笔面板 100% 物理隔离。</li>
        <li><b>硬性前置顺序</b>：必须先在 <b>⓪ 原始抽帧质检</b> 确认双帧清晰无遮挡并放行 (<code>crop_verified=1</code>)，才会解锁后续 <b>① 版面精标</b>、<b>② 敌技顶栏</b> 及右侧 <b>🧩 专项标定区</b>；未通过 ⓪ 的历史未检脏数据 100% 自动屏蔽！</li>
      </ul>
      <p><b>二、版面与队伍浮标双帧精标 (步骤 ① · 一标双训 #1 + #2)</b></p>
      <ul style="padding-left:18px;margin-bottom:8px;">
        <li><b>队伍头像栏与成员起动浮标 (#87)</b>：神魔专属首卡直接点击 1~6 号头像槽标定起动浮标，下方一键点选 6 槽角色属性或『浮标免算』。</li>
        <li><span class="kbd">V</span> <b>按住瞬时透视纯净原图</b>；<span class="kbd">T</span> 切换标记密度；<span class="kbd">Space</span> 原位闪烁对比 <b>帧A ↔ 帧B</b>；<span class="kbd">D</span> 闪烁热力图。</li>
        <li><b>纯图卡统一操作（零下拉框）</b>：拼图框(<span class="kbd">P</span>，双拼图直接标出两处即可)、绿起漩涡(GO)/红终漩涡(终)/起终同格/火焰终点(#29)/盘面浮标(#87) 全部展开为标准实图卡片，支持左键点涂或<b>按住拖拽拉框</b>，右键单击速清该格异常。</li>
        <li><span class="kbd">1~6</span> 水火木光暗心 · <span class="kbd">Q</span> 全遮问号 · <span class="kbd">E / W / U</span> 强化/弱化/变体免算 · <span class="kbd">G/M/H/B/L/F/J</span> 7大种族 · <span class="kbd">K</span> 加护白盾 · <span class="kbd">I</span> 整格跳过。</li>
      </ul>
      <p><b>三、敌技顶栏框标 (神魔步骤 ②) & 🧩 专项标定区</b></p>
      <ul style="padding-left:18px;margin-bottom:8px;">
        <li><b>② 敌技顶栏 (43类)</b>：拖动框体平移、拖四角调大小、Shift+拖拽新建框、按 <span class="kbd">1~6</span> 多选属性、<span class="kbd">S</span> 严格、<span class="kbd">E</span> 强化、<span class="kbd">N</span> 硬负样本框。</li>
        <li><b>🧩 专项A (单格聚类速刷)</b>：100% 仅抽取已过 ⓪ 的纯净盘面切片，拉框多选同款珠一键回写原盘草稿（仍须回 ① 整盘确认签发证书）。</li>
        <li><b>🧩 专项B (神魔敌技弹窗 AI 核验)</b>：由端侧同款 <code>PP-OCRv5 Mobile</code> 全自动识字与灰字判定，<b>零手打文字</b>，仅需肉眼核对解盾胶囊并按 <span class="kbd">Enter</span> 归档。</li>
      </ul>
      <p><b>通用快捷键</b>：<span class="kbd">Enter</span> 校验保存并跳下一张 · <span class="kbd">?</span> (或 <span class="kbd">/</span>) 标记『❓存疑待查』挂起并跳下一张 · <span class="kbd">← / →</span> 翻页 · <span class="kbd">X</span> 剔除废帧(若在⓪剔除将级联撤销下游子样本) · <span class="kbd">Ctrl+Z / Ctrl+Y</span> 撤销/重做。</p>
    `;
    document.getElementById("infoModal").classList.add("open");
  }

  async function runExportDataset() {
    setStatus("⚡ 正在执行防泄漏校验并导出 V3 黄金数据集与 64×64 / 48×64 显微子切片...");
    const res = await apiPost("/api/export", { include_auto_green: true, reviewed_only: false });
    if (!res.ok) return alert("导出失败: " + res.error);
    const s = res.summary;
    document.getElementById("modalTitle").textContent = "✓ V3 黄金数据集导出完成 (零视频跨集泄漏校验通过)";
    document.getElementById("modalBody").innerHTML = `
      <p>导出目录：<code>${res.export_dir}</code></p>
      <ul style="padding-left:18px;margin-top:6px;">
        <li><b>视频级零泄漏隔离</b>：训练组 <b>${s.train_distinct_videos}</b> 部独立视频/会话 vs 验证组 <b>${s.val_distinct_videos}</b> 部 (重叠 = 0)</li>
        <li><b>#1 BoardMasterV3-XL 双帧盘面</b>：6×5 共 <b>${s.boards_6x5.total}</b> 盘 (train ${s.boards_6x5.train} / val ${s.boards_6x5.val}) · 6×8 违建共 <b>${s.boards_6x8.total}</b> 盘</li>
        <li><b>#2 BadgeMicroNet-XL 原图 64×64 显微切片</b>：自动裁出 <b>${s.badge_micro_patches_count}</b> 枚</li>
        <li><b>#3 EnemyIconNetV3-XL 战中顶栏</b>：<b>${s.enemy_strips_count}</b> 条 · <b>#4 IconDigitRoIHead-XL 角标切片</b>：<b>${s.icon_digit_patches_count}</b> 枚</li>
        <li><b>#5/#6 暗色弹窗 OCR 对标集</b>：<b>${s.popup_ocr_count}</b> 张</li>
      </ul>
    `;
    document.getElementById("infoModal").classList.add("open");
    setStatus("✓ V3 黄金数据集导出成功！");
  }

  function showIngestRawModal() {
    document.getElementById("modalTitle").textContent = "📥 导入原始视频 / 截图目录至工作台";
    document.getElementById("modalBody").innerHTML = `
      <div style="display:flex;flex-direction:column;gap:10px;">
        <p style="font-size:12.5px;color:var(--text-muted);">
          输入本地视频文件（<code>.mp4</code>）、截图或目录路径（如 <code>backups/tos_user_recordings</code>）。默认先送入 <b>✂ 素材截取范围标定</b>，在未裁切原画上人工确认游戏画面边界后再按精准屏框抽帧送入 <b>⓪</b>。
        </p>
        <div class="filter-row">
          <select id="mdlIngestGame" style="max-width:210px;">
            <option value="tos">神魔之塔 (tos)</option>
            <option value="pad0">智龙迷城 0 (pad0)</option>
            <option value="pad_classic">经典智龙迷城 (pad_classic)</option>
          </select>
          <input type="text" id="mdlIngestPath" placeholder="例如: backups/tos_user_recordings/ingested_inbox" />
        </div>
        <label class="toggle-row" style="font-size:12.5px;color:#6ee7b7;padding:4px 0;">
          <span>✂ 先进入「素材截取范围标定」人工锁屏框后再抽帧（推荐 · 彻底杜绝 16:9 侧栏偏切）</span>
          <input type="checkbox" id="mdlUseSourceCrop" checked />
        </label>
        <div style="display:flex;justify-content:flex-end;gap:8px;">
          <button class="btn btn-primary" id="mdlBtnRunIngest">开始导入入列</button>
        </div>
      </div>
    `;
    document.getElementById("infoModal").classList.add("open");
    document.getElementById("mdlIngestGame").value = activeGame;
    document.getElementById("mdlBtnRunIngest").onclick = async () => {
      const p = document.getElementById("mdlIngestPath").value.trim();
      const g = document.getElementById("mdlIngestGame").value;
      const useCrop = document.getElementById("mdlUseSourceCrop").checked;
      if (!p) return alert("请输入有效的视频或目录路径");
      setStatus(useCrop ? `⏳ 正在为 ${p} 生成未裁切原画预览并入列「✂ 素材截取范围标定」...` : `⏳ 正在从 ${p} 抽取双帧并建立 ⓪ 质检队列...`);
      const res = await apiPost("/api/ingest_raw", {
        paths: [p],
        game: g,
        origin: "workbench_import",
        stage: useCrop ? "source_crop" : "raw_scene",
      });
      if (!res.ok) return alert("导入失败: " + (res.error || "未知错误"));
      document.getElementById("infoModal").classList.remove("open");
      if (useCrop) {
        setStatus(`✓ 成功导入 ${res.processed_files} 个素材，新增 ${res.enqueued_source_crops || 0} 项待定屏框素材！`);
      } else {
        setStatus(`✓ 成功处理 ${res.processed_files} 个素材，新增 ${res.enqueued_raw_scenes || 0} 组待质检原始双帧！`);
      }
      if (g !== activeGame) activeGame = g;
      await refreshGlobalStats();
      await switchMode(useCrop ? "CROP" : "RAW");
    };
  }

  async function runExportVerifiedV4Dataset() {
    setStatus("⚡ 正在执行双锁检验 (crop_verified=1 & label_verified=1) 并导出三游戏 V4 纯净训练集与训练许可证书...");
    const res = await apiPost("/api/export_v4", {});
    if (!res.ok) return alert("导出失败: " + res.error);
    const c = res.certificate;
    document.getElementById("modalTitle").textContent = "🏅 V4 双锁认证纯净训练集导出完成";
    document.getElementById("modalBody").innerHTML = `
      <p>导出目录：<code>${res.export_dir}</code></p>
      <p>训练许可证书：<code>verified_export_certificate.json</code> (SHA-256: <code>${(c.certificate_sha256 || "").slice(0, 16)}...</code>)</p>
      <ul style="padding-left:18px;margin-top:6px;">
        <li><b>双锁硬门禁核验</b>：已标定入库样本 <b>${c.total_verified_samples}</b> 条 · 未标定样本混入数 = <b>${c.unverified_samples_included}</b>（自动拦截跳过未审校样本 <b>${c.skipped_unverified_samples}</b> 条）</li>
        <li><b>神魔之塔 #1 BoardMasterV4 (68维+浮标)</b>：6×5 共 <b>${c.tos_boards_6x5.total}</b> 盘 · 6×8 共 <b>${c.tos_boards_6x8.total}</b> 盘</li>
        <li><b>神魔之塔 #2 BadgeMicroV4 (64×64单格+头像槽)</b>：<b>${c.tos_badge_micro_v4_patches}</b> 枚</li>
        <li><b>神魔之塔 #3 EnemyIconUnifiedV4 (768×448完备顶栏)</b>：<b>${c.tos_enemy_strips_v4}</b> 条 · 弹窗 OCR：<b>${c.popup_ocr_gold}</b> 张</li>
        <li><b>智龙迷城 0 / 经典 P&D 盘面集</b>：<code>${JSON.stringify(c.pad0_boards)}</code> / <code>${JSON.stringify(c.pad_classic_boards)}</code></li>
      </ul>
    `;
    document.getElementById("infoModal").classList.add("open");
    setStatus(`🏅 V4 已标定训练集导出成功（共 ${c.total_verified_samples} 条双锁认证样本，0 伪标签混入）！`);
  }

  async function init() {
    schema = await apiGet("/api/schema");
    activeGame = "tos";
    buildPalettes("tos");
    bindEvents();
    await refreshGlobalStats();
    // Always start at Stage 0 (`⓪`) when raw frames await inspection, enforcing sequential `⓪ -> ①` workflow!
    const gp = getGamePipelineStats("tos");
    await switchMode(
      gp.source_crop_pending > 0 ? "CROP" : (gp.raw_pending > 0 || gp.board_unlocked === 0 ? "RAW" : "BOARD")
    );
  }

  init();
})();
