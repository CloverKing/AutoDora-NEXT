/* AutoDora V3 Semi-Automatic Annotator & Active-Learning Workbench Frontend */
(() => {
  const ELEM_COLORS = {
    WATER: "#38bdf8", FIRE: "#f43f5e", WOOD: "#22c55e",
    LIGHT: "#facc15", DARK: "#a855f7", HEART: "#f472b6",
    HIDDEN: "#64748b", UNKNOWN: "#94a3b8", EMPTY: "#1e293b",
  };
  const ELEM_SHORT = {
    WATER: "水", FIRE: "火", WOOD: "木", LIGHT: "光", DARK: "暗",
    HEART: "心", HIDDEN: "隐", UNKNOWN: "底?", UNCERTAIN: "底?", EMPTY: "空",
  };
  const RACE_SHORT = {
    NONE: "", GOD: "神", DEMON: "魔", HUMAN: "人",
    BEAST: "兽", DRAGON: "龙", ELF: "妖", MACHINA: "机", UNCERTAIN: "族?",
  };
  const HAZ_SHORT = {
    WEATHERED: "风", ELECTRIFIED: "电", FROZEN: "冻", ICE_SEALED: "冰",
    BLOOD_DRAIN_LOCKED: "锁", PETRIFIED: "石", BOMB: "炸", QUESTION: "?",
    BLACK_WHITE: "黑白", PURGATORY_FIRE: "狱", EVIL_ENERGY: "邪", THORN: "棘",
    COAGULATED: "凝", FOAM: "泡", LUMINOUS: "流", MAGIC_ORB: "魔", BLOOD_THORN: "刺",
  };

  let schema = null;
  let currentMode = "BOARD"; // BOARD | CLUSTER | STRIP | POPUP
  let sampleList = [];
  let currentIndex = -1;
  let currentSample = null;

  // Canvas & Dual-Frame State
  const mainCanvas = document.getElementById("mainCanvas");
  const ctx = mainCanvas.getContext("2d");
  const popupCanvas = document.getElementById("popupCanvas");
  const pctx = popupCanvas.getContext("2d");

  let imgA = null;
  let imgB = null;
  let showingFrameB = false;
  let showDiffHeatmap = false;
  let zoom = 1.5;

  // Active Board Brush State
  let activeBrush = { kind: "ELEMENT", value: "WATER" };
  let isDraggingBoard = false;
  let dragStartCell = null;
  let dragCurrCell = null;

  // Mode 3 Strip Box State
  let selectedBoxIdx = -1;
  let stripDrag = null; // { mode: 'NEW'|'MOVE', x0, y0, x1, y1, origBox }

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

  async function refreshGlobalStats() {
    const st = await apiGet("/api/stats");
    const b = (st.by_kind && st.by_kind.BOARD_PAIR) || { total: 0, RED: 0, REVIEWED: 0 };
    const s = (st.by_kind && st.by_kind.UPPER_STRIP) || { total: 0, RED: 0, REVIEWED: 0 };
    const p = (st.by_kind && st.by_kind.ENEMY_POPUP) || { total: 0 };
    document.getElementById("globalStatPill").innerHTML =
      `盘面 <b>${b.total}</b> (🔴${b.RED} · ✓${b.REVIEWED}) | 顶栏 <b>${s.total}</b> (🔴${s.RED}) | 弹窗 <b>${p.total}</b> | 切片簇 <b>${st.total_clustered_patches}</b>`;
  }

  // Items in VARIANT / HAZARD / OVERLAY that also have a 1-to-1 official enemy skill icon (`group=SKILL_SUB`)
  const HAS_PAIRED_SKILL_SUB = new Set([
    "ENCHANTED", "WEAKENED",
    "WEATHERED", "ELECTRIFIED", "FROZEN", "ICE_SEALED", "BLOOD_DRAIN_LOCKED",
    "PETRIFIED", "BOMB", "QUESTION", "BLACK_WHITE", "PURGATORY_FIRE",
    "EVIL_ENERGY", "THORN", "COAGULATED", "LUMINOUS",
    "PUZZLE", "STORM", "SHATTERED", "BURNING_TILE", "SCORCHING_TILE",
    "END_FORBIDDEN_BLOODBATH", "BLACK_HOLE", "TRAFFIC_LIGHT_MARKER",
  ]);

  // Reverse map from Mode-3 Enemy Skill Icon -> corresponding on-board runestone/terrain preview!
  const ICON_TO_BOARD_PREVIEW = {
    ICON_PUZZLE: ["OVERLAY", "PUZZLE"],
    ICON_ENCHANTED_BREAKTHROUGH: ["VARIANT", "ENCHANTED"],
    ICON_RACE_SHIELD: ["RACE", "GOD"],
    ICON_TRAFFIC_LIGHT: ["OVERLAY", "TRAFFIC_LIGHT_MARKER"],
    ICON_MONOCHROME_DISGUISE: ["HAZARD", "BLACK_WHITE"],
    ICON_LUMINOUS: ["HAZARD", "LUMINOUS"],
    ICON_WEAKENED_FORBID: ["HAZARD", "BLOOD_DRAIN_LOCKED"],
    ICON_ELECTRIFIED_HINT: ["HAZARD", "ELECTRIFIED"],
    ICON_FROZEN_PETRIFIED_HINT: ["HAZARD", "PETRIFIED"],
    ICON_WEATHERED_BOMB_HINT: ["HAZARD", "BOMB"],
    ICON_TERRAIN_HAZARD_HINT: ["OVERLAY", "BURNING_TILE"],
    ICON_BURNING_TRAIL: ["OVERLAY", "BURNING_TILE"],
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

    mainImg.src = `/api/ref_icon?group=${encodeURIComponent(grp)}&id=${encodeURIComponent(id)}`;
    if (grp === "ICON") {
      mainCap.textContent = "敌技状态栏图标";
      const bp = ICON_TO_BOARD_PREVIEW[id];
      if (bp) {
        subImg.src = `/api/ref_icon?group=${encodeURIComponent(bp[0])}&id=${encodeURIComponent(bp[1])}`;
        subCap.textContent = "版面符石/地形实貌";
        subWrap.classList.remove("hidden");
      } else {
        subWrap.classList.add("hidden");
      }
    } else {
      mainCap.textContent = (grp === "OVERLAY") ? "版面地形+符石实貌" : "版面清晰符石实貌";
      if ((grp === "HAZARD" || grp === "OVERLAY" || grp === "VARIANT") && HAS_PAIRED_SKILL_SUB.has(id)) {
        subImg.src = `/api/ref_icon?group=SKILL_SUB&id=${encodeURIComponent(id)}`;
        subCap.textContent = "对应敌技图标";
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
      card.style.right = "412px";
      const idealTop = Math.max(58, Math.min(window.innerHeight - cardH - 12, r.top - 30));
      card.style.top = `${idealTop}px`;
    }
  }

  function hideRefHoverCard() {
    const card = document.getElementById("refHoverPreview");
    if (card) card.classList.add("hidden");
  }

  function buildPalettes() {
    const makeBtns = (containerId, list, brushKind) => {
      const wrap = document.getElementById(containerId);
      wrap.innerHTML = "";
      list.forEach((item) => {
        const b = document.createElement("button");
        b.className = "brush-btn visual-card";
        b.dataset.kind = brushKind;
        b.dataset.val = item.id;
        b.dataset.refGroup = brushKind;
        b.dataset.refId = item.id;
        b.dataset.refZh = item.key ? `${item.zh} (快捷键 ${item.key})` : item.zh;

        const imgUrl = `/api/ref_icon?group=${encodeURIComponent(brushKind)}&id=${encodeURIComponent(item.id)}`;
        const showMiniSkill = (brushKind === "HAZARD" || brushKind === "OVERLAY") && HAS_PAIRED_SKILL_SUB.has(item.id);
        const miniHtml = showMiniSkill
          ? `<img class="vc-mini-skill" src="/api/ref_icon?group=SKILL_SUB&id=${encodeURIComponent(item.id)}" alt="" loading="lazy" />`
          : "";
        const kbdHtml = item.key ? `<span class="vc-kbd">${item.key}</span>` : "";

        b.innerHTML = `
          <div class="vc-thumb-wrap">
            <img class="vc-main-img" src="${imgUrl}" alt="" loading="lazy" />
            ${miniHtml}
            ${kbdHtml}
          </div>
          <span class="vc-label">${shortCardLabel(item.zh)}</span>
        `;
        b.onclick = () => selectBrush(brushKind, item.id, item.zh);
        wrap.appendChild(b);
      });
    };
    makeBtns("paletteElements", schema.elements, "ELEMENT");
    makeBtns("paletteVariants", schema.variants, "VARIANT");
    makeBtns("paletteRaces", schema.races, "RACE");
    makeBtns("paletteHazards", schema.hazards, "HAZARD");
    makeBtns("paletteOverlays", schema.overlays, "OVERLAY");
    makeBtns("paletteMarks", schema.corner_marks, "MARK");

    document.getElementById("btnClearCellStates").onclick = () =>
      selectBrush("ERASE_STATES", "ERASE", "橡皮擦(清状态)");
    document.getElementById("btnBrushIgnoreCell").onclick = () =>
      selectBrush("IGNORE_CELL", "TOGGLE", "⊘整格跳过(免算)");
    document.getElementById("btnBrushHazUncertain").onclick = () =>
      selectBrush("HAZ_UNCERTAIN", "TOGGLE", "⊘状态免算");
    document.getElementById("btnBrushOvlUncertain").onclick = () =>
      selectBrush("OVL_UNCERTAIN", "TOGGLE", "⊘地形免算");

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
      b.dataset.refZh = `${lbl}属性掩码 (键 ${i + 1})`;
      b.innerHTML = `
        <div class="vc-thumb-wrap">
          <img class="vc-main-img" src="/api/ref_icon?group=ELEMENT&id=${eid}" alt="" loading="lazy" />
          <span class="vc-kbd">${i + 1}</span>
        </div>
        <span class="vc-label">${lbl}</span>
      `;
      b.onclick = () => toggleSelectedBoxElem(i);
      se.appendChild(b);
    });
    renderIconClassList("");
    selectBrush("ELEMENT", "WATER", "水");
  }

  function renderIconClassList(filterStr) {
    const wrap = document.getElementById("iconClassList");
    wrap.innerHTML = "";
    const q = (filterStr || "").trim().toLowerCase();
    schema.enemy_icons_v3.forEach((ic) => {
      if (q && !ic.zh.toLowerCase().includes(q) && !ic.py.includes(q) && !ic.id.toLowerCase().includes(q)) {
        return;
      }
      const b = document.createElement("button");
      b.className = "brush-btn visual-row-card";
      if (currentSample && currentMode === "STRIP" && selectedBoxIdx >= 0) {
        const bx = currentSample.annotation.boxes[selectedBoxIdx];
        if (bx && bx.class_id === ic.id) b.classList.add("active");
      }
      b.dataset.refGroup = "ICON";
      b.dataset.refId = ic.id;
      b.dataset.refZh = `${ic.zh} (${ic.id})`;
      b.innerHTML = `
        <img src="/api/ref_icon?group=ICON&id=${encodeURIComponent(ic.id)}" alt="" loading="lazy" />
        <span class="vc-row-txt">${ic.zh}</span>
      `;
      b.onclick = () => {
        if (!currentSample || selectedBoxIdx < 0) return;
        const bx = currentSample.annotation.boxes[selectedBoxIdx];
        bx.class_id = ic.id;
        bx.is_hard_negative = false;
        bx.is_ignore_region = false;
        if (ic.digit && !bx.has_digit) bx.has_digit = true;
        syncStripInspector();
        renderMainCanvas();
      };
      wrap.appendChild(b);
    });
  }

  function selectBrush(kind, value, labelZh) {
    activeBrush = { kind, value };
    document.querySelectorAll("#boardPalettePane .brush-btn").forEach((el) => {
      const matchData = el.dataset.kind === kind && el.dataset.val === value;
      const matchSpecial =
        (kind === "IGNORE_CELL" && el.id === "btnBrushIgnoreCell") ||
        (kind === "HAZ_UNCERTAIN" && el.id === "btnBrushHazUncertain") ||
        (kind === "OVL_UNCERTAIN" && el.id === "btnBrushOvlUncertain") ||
        (kind === "ERASE_STATES" && el.id === "btnClearCellStates");
      el.classList.toggle("active", matchData || matchSpecial);
    });
    document.getElementById("curBrushBadge").textContent = `${labelZh || value}`;
  }

  async function switchMode(mode) {
    currentMode = mode;
    document.querySelectorAll(".mode-tab").forEach((t) =>
      t.classList.toggle("active", t.dataset.mode === mode)
    );

    const ws = document.getElementById("mainWorkspace");
    const rightPane = document.getElementById("rightInspector");
    const boardPane = document.getElementById("boardPalettePane");
    const stripPane = document.getElementById("stripInspectorPane");
    const sampleFilter = document.getElementById("sampleFilterBox");
    const clusterFilter = document.getElementById("clusterFilterBox");
    const stdToolbar = document.getElementById("standardToolbar");
    const clsToolbar = document.getElementById("clusterToolbar");
    const canvasVp = document.getElementById("canvasViewport");
    const thumbVp = document.getElementById("thumbWallViewport");
    const popupVp = document.getElementById("popupSplitViewport");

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
      boardPane.classList.toggle("hidden", mode !== "BOARD");
      stripPane.classList.toggle("hidden", mode !== "STRIP");
    }

    if (mode === "BOARD") zoom = 1.5;
    if (mode === "STRIP") zoom = 2.1;
    document.getElementById("zoomLabel").textContent = `${zoom.toFixed(1)}×`;

    if (mode === "CLUSTER") {
      await loadClusterMode();
    } else {
      await loadSampleQueue();
    }
  }

  function currentApiKind() {
    if (currentMode === "STRIP") return "UPPER_STRIP";
    if (currentMode === "POPUP") return "ENEMY_POPUP";
    return "BOARD_PAIR";
  }

  async function loadSampleQueue() {
    const kind = currentApiKind();
    const triage = document.getElementById("selTriage").value;
    const status = document.getElementById("selStatus").value;
    const mech = encodeURIComponent(document.getElementById("inpMechanic").value.trim());
    const q = encodeURIComponent(document.getElementById("inpSearch").value.trim());
    const data = await apiGet(`/api/samples?kind=${kind}&triage=${triage}&status=${status}&mechanic=${mech}&q=${q}&limit=250`);
    sampleList = data.items || [];
    renderSampleSidebar();
    if (sampleList.length > 0) {
      await openSampleAt(0);
    } else {
      currentSample = null;
      currentIndex = -1;
      ctx.clearRect(0, 0, mainCanvas.width, mainCanvas.height);
      setStatus("当前筛选条件下没有样本");
    }
  }

  function renderSampleSidebar() {
    const listEl = document.getElementById("leftListContainer");
    listEl.innerHTML = "";
    sampleList.forEach((it, idx) => {
      const div = document.createElement("div");
      div.className = "sample-item" + (idx === currentIndex ? " selected" : "");
      const stIcon = it.status === "REVIEWED" ? "✓已审" : (it.status === "REJECTED" ? "✕废帧" : it.status);
      div.innerHTML = `
        <div class="sample-head">
          <span class="badge badge-${it.triage_tier}">${it.triage_tier} · ${it.uncertainty_score.toFixed(2)}</span>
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
    [imgA, imgB] = await Promise.all([loadImage(urlA), loadImage(urlB)]);

    document.getElementById("sampleMetaInfo").textContent =
      `[${idx + 1}/${sampleList.length}] ${currentSample.video_id} (${currentSample.cols}×${currentSample.rows})`;

    if (currentMode === "BOARD") {
      syncBoardGlobals();
      renderMainCanvas();
    } else if (currentMode === "STRIP") {
      syncStripInspector();
      renderMainCanvas();
    } else if (currentMode === "POPUP") {
      renderPopupStudio();
    }
  }

  function syncBoardGlobals() {
    if (!currentSample) return;
    const a = currentSample.annotation;
    document.getElementById("chkValidBoard").checked = a.is_valid_board !== false;
    document.getElementById("chkMonoBoard").checked = !!a.is_monochrome_space;
    document.getElementById("chkDimmedBoard").checked = !!a.is_dimmed_board;
    document.getElementById("inpBuoyCol").value = a.starting_buoy_col || 0;
  }

  function renderMainCanvas() {
    if (!currentSample || !imgA) return;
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

        // Grid line
        ctx.strokeStyle = "rgba(255,255,255,0.22)";
        ctx.lineWidth = 1;
        ctx.strokeRect(x, y, cw, ch);

        // Whole-cell IGNORE_CELL hatched mask
        if (cell.ignore_cell) {
          ctx.fillStyle = "rgba(15, 23, 42, 0.72)";
          ctx.fillRect(x + 1, y + 1, cw - 2, ch - 2);
          ctx.strokeStyle = "rgba(245, 158, 11, 0.85)";
          ctx.lineWidth = 2;
          ctx.strokeRect(x + 2, y + 2, cw - 4, ch - 4);
          ctx.beginPath();
          ctx.moveTo(x + 4, y + 4);
          ctx.lineTo(x + cw - 4, y + ch - 4);
          ctx.stroke();
          ctx.fillStyle = "#fcd34d";
          ctx.font = "bold 11px Microsoft YaHei UI, sans-serif";
          ctx.fillText("⊘免算", x + cw * 0.5 - 17, y + ch * 0.5 + 4);
          continue;
        }

        // Disagreement red dashed highlight
        if (disSet.has(idx)) {
          ctx.save();
          ctx.strokeStyle = "#f43f5e";
          ctx.lineWidth = 2.5;
          ctx.setLineDash([6, 4]);
          ctx.strokeRect(x + 2, y + 2, cw - 4, ch - 4);
          ctx.restore();
        }

        // Cross-cell Overlay Borders (PUZZLE / BURNING / SHATTERED / STORM / TRAFFIC)
        const ovs = cell.overlays || [];
        if (cell.overlays_uncertain) {
          ctx.strokeStyle = "rgba(245, 158, 11, 0.75)";
          ctx.lineWidth = 2;
          ctx.strokeRect(x + 4, y + 4, cw - 8, ch - 8);
        } else {
          if (ovs.includes("PUZZLE")) {
            ctx.strokeStyle = cell.puzzle_submode === "STRICT" ? "#38bdf8" : "#facc15";
            ctx.lineWidth = 3.5;
            ctx.strokeRect(x + 3, y + 3, cw - 6, ch - 6);
          }
          if (ovs.includes("BURNING_TILE") || ovs.includes("SCORCHING_TILE")) {
            ctx.strokeStyle = "#fb7185";
            ctx.lineWidth = 3;
            ctx.strokeRect(x + 5, y + 5, cw - 10, ch - 10);
          }
          if (ovs.includes("TRAFFIC_LIGHT_MARKER")) {
            ctx.fillStyle = cell.traffic_submode === "END_STOP" ? "#ef4444" : "#22c55e";
            ctx.fillRect(x + 3, y + ch - 14, 24, 12);
            ctx.fillStyle = "#000";
            ctx.font = "bold 9px sans-serif";
            ctx.fillText(cell.traffic_submode === "END_STOP" ? "STOP" : "GO", x + 5, y + ch - 5);
          }
        }

        // Top-left Element + Variant pill (decoupled from Race!)
        const el = cell.element || "UNKNOWN";
        const vSym = cell.variant === "ENCHANTED" ? "+" : (cell.variant === "WEAKENED" ? "-" : (cell.variant === "UNCERTAIN" ? "·?" : ""));
        ctx.fillStyle = "rgba(10, 14, 22, 0.82)";
        ctx.fillRect(x + 3, y + 3, 34, 16);
        ctx.fillStyle = (el === "UNKNOWN" || el === "UNCERTAIN") ? "#fcd34d" : (ELEM_COLORS[el] || "#fff");
        ctx.font = "bold 11px Microsoft YaHei UI, sans-serif";
        ctx.fillText(`${ELEM_SHORT[el] || "底?"}${vSym}`, x + 5, y + 15);

        // Top-right Race circular medallion badge
        if (cell.race && cell.race !== "NONE") {
          const isUncRace = cell.race === "UNCERTAIN";
          ctx.beginPath();
          ctx.arc(x + cw - 12, y + 12, 9.5, 0, Math.PI * 2);
          ctx.fillStyle = isUncRace ? "#475569" : "#fef08a";
          ctx.fill();
          ctx.strokeStyle = isUncRace ? "#fcd34d" : "#854d0e";
          ctx.lineWidth = 1.5;
          ctx.stroke();
          ctx.fillStyle = isUncRace ? "#fcd34d" : "#1e1b4b";
          ctx.font = "bold 10px Microsoft YaHei UI, sans-serif";
          ctx.fillText(RACE_SHORT[cell.race] || "族", x + cw - (isUncRace ? 19.5 : 17.5), y + 15.5);
        }

        // Bottom Hazard tags
        const hzs = cell.hazards || [];
        if (cell.hazards_uncertain) {
          ctx.fillStyle = "rgba(245, 158, 11, 0.85)";
          ctx.fillRect(x + 3, y + ch - 17, 30, 14);
          ctx.fillStyle = "#000";
          ctx.font = "bold 10px Microsoft YaHei UI, sans-serif";
          ctx.fillText("态?", x + 6, y + ch - 6);
        } else if (hzs.length > 0) {
          const txt = hzs.map((h) => HAZ_SHORT[h] || h.slice(0, 2)).join("·");
          ctx.fillStyle = "rgba(244, 63, 94, 0.86)";
          ctx.fillRect(x + 3, y + ch - 17, Math.min(cw - 6, txt.length * 12 + 8), 14);
          ctx.fillStyle = "#fff";
          ctx.font = "bold 10px Microsoft YaHei UI, sans-serif";
          ctx.fillText(txt, x + 6, y + ch - 6);
        }

        // Corner mark tag
        if (cell.corner_mark && cell.corner_mark !== "NONE") {
          const isUncMk = cell.corner_mark === "UNCERTAIN";
          ctx.fillStyle = isUncMk ? "#d97706" : "#a855f7";
          ctx.fillRect(x + cw - 25, y + ch - 16, 22, 13);
          ctx.fillStyle = "#fff";
          ctx.font = "9px sans-serif";
          ctx.fillText(isUncMk ? "印?" : "印", x + cw - 21, y + ch - 6);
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
      const baseW = 512;
      const baseH = 288;
      mainCanvas.width = Math.round(baseW * zoom);
      mainCanvas.height = Math.round(baseH * zoom);
      ctx.drawImage(imgA, 0, 0, mainCanvas.width, mainCanvas.height);

      const boxes = currentSample.annotation.boxes || [];
      boxes.forEach((b, i) => {
        const [x1, y1, x2, y2] = b.bbox_norm;
        const rx = x1 * mainCanvas.width;
        const ry = y1 * mainCanvas.height;
        const rw = (x2 - x1) * mainCanvas.width;
        const rh = (y2 - y1) * mainCanvas.height;
        const isSel = i === selectedBoxIdx;
        ctx.save();
        if (b.is_ignore_region) ctx.setLineDash([6, 4]);
        ctx.strokeStyle = b.is_ignore_region ? "#f59e0b" : (b.is_hard_negative ? "#f43f5e" : (isSel ? "#38bdf8" : "#22c55e"));
        ctx.lineWidth = isSel ? 3 : 2;
        ctx.strokeRect(rx, ry, rw, rh);
        ctx.restore();

        const dTxt = b.has_digit ? (b.digit_uncertain ? " [数?]" : ` [${b.digit_op !== "NONE" ? b.digit_op : ""}${b.digit_value ?? "?"}${b.digit_unit !== "NONE" ? b.digit_unit : ""}]`) : "";
        const mTxt = `${b.is_strict ? "·严" : ""}${b.is_enchanted ? "·强" : ""}`;
        const tag = b.is_ignore_region ? `#${i + 1} ⊘模糊免算` : `#${i + 1} ${b.class_id.replace("ICON_", "")}${mTxt}${dTxt}`;
        ctx.fillStyle = "rgba(15, 23, 42, 0.88)";
        ctx.fillRect(rx, Math.max(0, ry - 18), Math.min(280, tag.length * 7.2 + 10), 18);
        ctx.fillStyle = isSel ? "#7dd3fc" : "#86efac";
        ctx.font = "bold 11px Consolas, Microsoft YaHei UI, sans-serif";
        ctx.fillText(tag, rx + 4, Math.max(13, ry - 5));
      });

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

  function applyBrushToCell(cell) {
    const { kind, value } = activeBrush;
    if (kind === "IGNORE_CELL") {
      cell.ignore_cell = !cell.ignore_cell;
      return;
    }
    // Painting any concrete attribute automatically un-ignores the cell
    cell.ignore_cell = false;
    if (kind === "ELEMENT") {
      cell.element = value;
      if (value === "EMPTY") { cell.variant = "NORMAL"; cell.race = "NONE"; }
    } else if (kind === "VARIANT") {
      cell.variant = value;
    } else if (kind === "RACE") {
      cell.race = value;
    } else if (kind === "HAZ_UNCERTAIN") {
      cell.hazards_uncertain = !cell.hazards_uncertain;
      if (cell.hazards_uncertain) cell.hazards = [];
    } else if (kind === "OVL_UNCERTAIN") {
      cell.overlays_uncertain = !cell.overlays_uncertain;
      if (cell.overlays_uncertain) cell.overlays = [];
    } else if (kind === "HAZARD") {
      cell.hazards_uncertain = false;
      cell.hazards = cell.hazards || [];
      const i = cell.hazards.indexOf(value);
      if (i >= 0) cell.hazards.splice(i, 1);
      else cell.hazards.push(value);
    } else if (kind === "OVERLAY") {
      cell.overlays_uncertain = false;
      cell.overlays = cell.overlays || [];
      if (!cell.overlays.includes(value)) cell.overlays.push(value);
      if (value === "PUZZLE") cell.puzzle_submode = document.getElementById("selPuzzleSub").value;
      if (value === "TRAFFIC_LIGHT_MARKER") cell.traffic_submode = document.getElementById("selTrafficSub").value;
    } else if (kind === "MARK") {
      cell.corner_mark = value;
    } else if (kind === "ERASE_STATES") {
      cell.ignore_cell = false;
      cell.hazards = [];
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

  mainCanvas.addEventListener("mousedown", (ev) => {
    if (!currentSample) return;
    if (currentMode === "BOARD") {
      const pos = getBoardCellFromEvent(ev);
      if (!pos) return;
      if (ev.button === 2) {
        // Right-click: clear hazards/overlays on cell
        const cell = currentSample.annotation.cells[pos.idx];
        cell.hazards = [];
        cell.overlays = [];
        renderMainCanvas();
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
      const hitIdx = boxes.findIndex((b) => nx >= b.bbox_norm[0] && nx <= b.bbox_norm[2] && ny >= b.bbox_norm[1] && ny <= b.bbox_norm[3]);
      if (ev.button === 2) {
        if (hitIdx >= 0) {
          boxes.splice(hitIdx, 1);
          selectedBoxIdx = boxes.length ? 0 : -1;
          syncStripInspector();
          renderMainCanvas();
        }
        return;
      }
      if (hitIdx >= 0 && !ev.shiftKey) {
        selectedBoxIdx = hitIdx;
        syncStripInspector();
        renderMainCanvas();
      } else {
        stripDrag = { mode: "NEW", x0: nx, y0: ny, x1: nx, y1: ny };
      }
    }
  });

  window.addEventListener("mousemove", (ev) => {
    if (currentMode === "BOARD" && isDraggingBoard && currentSample) {
      const pos = getBoardCellFromEvent(ev);
      if (pos) { dragCurrCell = pos; renderMainCanvas(); }
    } else if (currentMode === "STRIP" && stripDrag && stripDrag.mode === "NEW") {
      const rect = mainCanvas.getBoundingClientRect();
      stripDrag.x1 = Math.max(0, Math.min(1, (ev.clientX - rect.left) / rect.width));
      stripDrag.y1 = Math.max(0, Math.min(1, (ev.clientY - rect.top) / rect.height));
      renderMainCanvas();
    }
  });

  window.addEventListener("mouseup", () => {
    if (currentMode === "BOARD" && isDraggingBoard && dragStartCell && dragCurrCell && currentSample) {
      const cols = currentSample.annotation.cols || 6;
      const r0 = Math.min(dragStartCell.r, dragCurrCell.r);
      const r1 = Math.max(dragStartCell.r, dragCurrCell.r);
      const c0 = Math.min(dragStartCell.c, dragCurrCell.c);
      const c1 = Math.max(dragStartCell.c, dragCurrCell.c);
      for (let r = r0; r <= r1; r++) {
        for (let c = c0; c <= c1; c++) {
          applyBrushToCell(currentSample.annotation.cells[r * cols + c]);
        }
      }
      isDraggingBoard = false;
      dragStartCell = null;
      dragCurrCell = null;
      renderMainCanvas();
    } else if (currentMode === "STRIP" && stripDrag && stripDrag.mode === "NEW" && currentSample) {
      const x1 = Math.min(stripDrag.x0, stripDrag.x1);
      const y1 = Math.min(stripDrag.y0, stripDrag.y1);
      const x2 = Math.max(stripDrag.x0, stripDrag.x1);
      const y2 = Math.max(stripDrag.y0, stripDrag.y1);
      stripDrag = null;
      if (x2 - x1 >= 0.015 && y2 - y1 >= 0.02) {
        currentSample.annotation.is_clean_negative = false;
        currentSample.annotation.boxes = currentSample.annotation.boxes || [];
        currentSample.annotation.boxes.push({
          class_id: "ICON_MIN_COMBO",
          is_hard_negative: false,
          bbox_norm: [x1, y1, x2, y2],
          elem_mask: [0, 0, 0, 0, 0, 0],
          is_strict: false,
          is_enchanted: false,
          has_digit: true,
          digit_op: ">=",
          digit_value: 5,
          digit_unit: "COM",
        });
        selectedBoxIdx = currentSample.annotation.boxes.length - 1;
        syncStripInspector();
      }
      renderMainCanvas();
    }
  });

  mainCanvas.addEventListener("wheel", (ev) => {
    ev.preventDefault();
    zoom = Math.max(0.8, Math.min(5.0, zoom + (ev.deltaY < 0 ? 0.2 : -0.2)));
    document.getElementById("zoomLabel").textContent = `${zoom.toFixed(1)}×`;
    renderMainCanvas();
  }, { passive: false });

  function syncStripInspector() {
    if (!currentSample || currentMode !== "STRIP") return;
    const boxes = currentSample.annotation.boxes || [];
    const bx = selectedBoxIdx >= 0 && selectedBoxIdx < boxes.length ? boxes[selectedBoxIdx] : null;
    document.getElementById("selBoxLabel").textContent = bx ? `框 #${selectedBoxIdx + 1}: ${bx.class_id}` : "未选中框";
    renderIconClassList(document.getElementById("inpIconFilter").value);

    document.querySelectorAll("#stripElemButtons .brush-btn").forEach((btn, idx) => {
      btn.classList.toggle("active", !!(bx && bx.elem_mask && bx.elem_mask[idx]));
    });
    document.getElementById("btnToggleStrict").classList.toggle("active", !!(bx && bx.is_strict));
    document.getElementById("btnToggleEnch").classList.toggle("active", !!(bx && bx.is_enchanted));
    document.getElementById("btnToggleIgnoreBox").classList.toggle("active", !!(bx && bx.is_ignore_region));
    document.getElementById("btnToggleHardNeg").classList.toggle("active", !!(bx && bx.is_hard_negative));
    document.getElementById("chkDigitUncertain").checked = !!(bx && bx.digit_uncertain);
    document.getElementById("selDigitOp").value = bx ? (bx.digit_op || "NONE") : "NONE";
    document.getElementById("inpDigitVal").value = (bx && bx.digit_value !== null && bx.digit_value !== undefined) ? bx.digit_value : "";
    document.getElementById("selDigitUnit").value = bx ? (bx.digit_unit || "NONE") : "NONE";
  }

  function toggleSelectedBoxElem(eidx) {
    if (!currentSample || currentMode !== "STRIP" || selectedBoxIdx < 0) return;
    const bx = currentSample.annotation.boxes[selectedBoxIdx];
    bx.elem_mask[eidx] = bx.elem_mask[eidx] ? 0 : 1;
    syncStripInspector();
    renderMainCanvas();
  }

  async function saveCurrentSample(advanceNext = false, overrideStatus = "REVIEWED") {
    if (!currentSample) return;
    if (currentMode === "BOARD") {
      currentSample.annotation.is_valid_board = document.getElementById("chkValidBoard").checked;
      currentSample.annotation.is_monochrome_space = document.getElementById("chkMonoBoard").checked;
      currentSample.annotation.is_dimmed_board = document.getElementById("chkDimmedBoard").checked;
      currentSample.annotation.starting_buoy_col = parseInt(document.getElementById("inpBuoyCol").value || "0", 10);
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
    const warnTxt = (res.warnings && res.warnings.length) ? ` (提示: ${res.warnings.join("; ")})` : "";
    setStatus(`✓ 已保存 ${currentSample.sample_id}${warnTxt}`);
    await refreshGlobalStats();
    renderSampleSidebar();
    if (advanceNext && currentIndex + 1 < sampleList.length) {
      await openSampleAt(currentIndex + 1);
    } else {
      renderMainCanvas();
    }
  }

  // Mode 2: Cluster Thumbnail Wall
  async function loadClusterMode() {
    const group = document.getElementById("selClusterGroup").value;
    const un = document.getElementById("chkUnassignedOnly").checked ? "1" : "0";
    const cidParam = activeClusterId === "ALL" ? "ALL" : String(activeClusterId);
    const data = await apiGet(`/api/clusters?group=${group}&cluster_id=${cidParam}&unassigned=${un}&limit=96`);
    clusterItems = data.items || [];
    selectedPatchIds.clear();
    updateSelectedPatchCounter();

    const listEl = document.getElementById("leftListContainer");
    listEl.innerHTML = "";
    const allDiv = document.createElement("div");
    allDiv.className = "sample-item" + (activeClusterId === "ALL" ? " selected" : "");
    allDiv.innerHTML = `<div class="sample-head"><span>全部切片簇</span><b>${data.total}</b></div>`;
    allDiv.onclick = () => { activeClusterId = "ALL"; loadClusterMode(); };
    listEl.appendChild(allDiv);

    (data.clusters || []).forEach((cl) => {
      const d = document.createElement("div");
      d.className = "sample-item" + (activeClusterId === cl.cluster_id ? " selected" : "");
      d.innerHTML = `
        <div class="sample-head"><span>簇 #${cl.cluster_id} · 预判 ${cl.pred_label}</span><span class="badge badge-AMBER">${cl.count}</span></div>
        <div class="sample-sub">已赋标: ${cl.done_count} / ${cl.count}</div>
      `;
      d.onclick = () => { activeClusterId = cl.cluster_id; loadClusterMode(); };
      listEl.appendChild(d);
    });

    // Build 1-click batch assign buttons with standard game artwork
    const btnWrap = document.getElementById("clusterAssignButtons");
    btnWrap.innerHTML = "";
    const targets = group === "RACE" ? schema.races : schema.hazards;
    const fieldKind = group === "RACE" ? "RACE" : "HAZARD_ADD";
    const refGrp = group === "RACE" ? "RACE" : "HAZARD";
    targets.forEach((t) => {
      const b = document.createElement("button");
      b.className = "btn btn-primary cluster-assign-btn";
      b.dataset.refGroup = refGrp;
      b.dataset.refId = t.id;
      b.dataset.refZh = `批量赋标: ${t.zh}`;
      b.innerHTML = `<img src="/api/ref_icon?group=${refGrp}&id=${encodeURIComponent(t.id)}" alt="" loading="lazy" /><span>${shortCardLabel(t.zh)}</span>`;
      b.onclick = async () => {
        if (selectedPatchIds.size === 0) return setStatus("请先拉框或点击选择至少一枚缩略图");
        const r = await apiPost("/api/clusters/assign", {
          patch_ids: Array.from(selectedPatchIds),
          field_kind: fieldKind,
          label_value: t.id,
        });
        setStatus(`⚡ 批量标定完成：一次更新 ${r.updated_patches} 枚切片并回写 ${r.updated_boards} 张原盘面！`);
        await refreshGlobalStats();
        await loadClusterMode();
      };
      btnWrap.appendChild(b);
    });

    const grid = document.getElementById("thumbGrid");
    grid.innerHTML = "";
    clusterItems.forEach((it) => {
      const card = document.createElement("div");
      card.className = "thumb-card" + (it.assigned_label ? " assigned" : "");
      card.dataset.pid = it.patch_id;
      const mode = group === "RACE" ? "TOP_RIGHT" : "FULL";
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

  // Mode 4: Popup OCR Studio
  function renderPopupStudio() {
    if (!currentSample || !imgA) return;
    const maxH = 660;
    const sc = Math.min(1.0, maxH / imgA.height);
    popupCanvas.width = Math.round(imgA.width * sc);
    popupCanvas.height = Math.round(imgA.height * sc);
    pctx.drawImage(imgA, 0, 0, popupCanvas.width, popupCanvas.height);

    const tb = currentSample.annotation.tight_box_norm || [0.05, 0.36, 0.95, 0.82];
    pctx.strokeStyle = "#22c55e";
    pctx.lineWidth = 2.5;
    pctx.strokeRect(
      tb[0] * popupCanvas.width, tb[1] * popupCanvas.height,
      (tb[2] - tb[0]) * popupCanvas.width, (tb[3] - tb[1]) * popupCanvas.height
    );

    const listWrap = document.getElementById("ocrLinesList");
    listWrap.innerHTML = "";
    const lines = currentSample.annotation.lines || [];
    lines.forEach((ln, idx) => {
      const row = document.createElement("div");
      row.className = "ocr-line-row" + (ln.is_greyed ? " greyed" : "");
      const btnGrey = document.createElement("button");
      btnGrey.className = "btn" + (ln.is_greyed ? "" : " active");
      btnGrey.textContent = ln.is_greyed ? "⊘灰字" : "✦生效";
      btnGrey.onclick = () => {
        ln.is_greyed = !ln.is_greyed;
        refreshPopupChipsPreview();
        renderPopupStudio();
      };
      const inp = document.createElement("input");
      inp.type = "text";
      inp.value = ln.text || "";
      inp.onchange = () => { ln.text = inp.value; refreshPopupChipsPreview(); };
      const btnDel = document.createElement("button");
      btnDel.className = "btn btn-danger";
      btnDel.textContent = "×";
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
    document.querySelectorAll(".mode-tab").forEach((t) => {
      t.onclick = () => { hideRefHoverCard(); switchMode(t.dataset.mode); };
    });
    document.getElementById("btnRefreshList").onclick = () => loadSampleQueue();
    document.getElementById("selTriage").onchange = () => loadSampleQueue();
    document.getElementById("selStatus").onchange = () => loadSampleQueue();
    document.getElementById("selClusterGroup").onchange = () => { activeClusterId = "ALL"; loadClusterMode(); };
    document.getElementById("chkUnassignedOnly").onchange = () => loadClusterMode();

    document.getElementById("btnPrev").onclick = () => openSampleAt(currentIndex - 1);
    document.getElementById("btnNext").onclick = () => openSampleAt(currentIndex + 1);
    document.getElementById("btnFrameA").onclick = () => { showingFrameB = false; updateFrameBtns(); renderMainCanvas(); };
    document.getElementById("btnFrameB").onclick = () => { showingFrameB = !showingFrameB; updateFrameBtns(); renderMainCanvas(); };
    document.getElementById("btnDiffHeat").onclick = (e) => {
      showDiffHeatmap = !showDiffHeatmap;
      e.currentTarget.classList.toggle("active", showDiffHeatmap);
      renderMainCanvas();
    };
    document.getElementById("btnZoomIn").onclick = () => { zoom = Math.min(5.0, zoom + 0.25); document.getElementById("zoomLabel").textContent = `${zoom.toFixed(1)}×`; renderMainCanvas(); };
    document.getElementById("btnZoomOut").onclick = () => { zoom = Math.max(0.8, zoom - 0.25); document.getElementById("zoomLabel").textContent = `${zoom.toFixed(1)}×`; renderMainCanvas(); };

    document.getElementById("btnSaveNext").onclick = () => saveCurrentSample(true, "REVIEWED");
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

    // Strip Inspector controls
    document.getElementById("inpIconFilter").oninput = (e) => renderIconClassList(e.target.value);
    document.getElementById("btnMarkCleanNeg").onclick = () => {
      if (!currentSample) return;
      currentSample.annotation.is_clean_negative = true;
      currentSample.annotation.boxes = [];
      saveCurrentSample(true, "REVIEWED");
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
      if (bx.is_ignore_region) { bx.is_hard_negative = false; bx.class_id = "IGNORE_UNCERTAIN_ICON"; }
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
    document.getElementById("btnApplyQuickDigit").onclick = () => {
      if (!currentSample || selectedBoxIdx < 0) return;
      const raw = document.getElementById("inpQuickDigit").value.trim();
      const m = raw.match(/^(>=|<=|=)?\s*(\d{1,2})\s*(com|num|step|%)?$/i);
      if (!m) return setStatus("速填格式示例: >=7 或 =5 或 <=6 或 17");
      const bx = currentSample.annotation.boxes[selectedBoxIdx];
      bx.has_digit = true;
      bx.digit_op = m[1] || bx.digit_op || "NONE";
      bx.digit_value = parseInt(m[2], 10);
      if (m[3]) bx.digit_unit = m[3] === "%" ? "PCT" : m[3].toUpperCase();
      syncStripInspector(); renderMainCanvas();
    };
    ["selDigitOp", "inpDigitVal", "selDigitUnit"].forEach((id) => {
      document.getElementById(id).onchange = () => {
        if (!currentSample || selectedBoxIdx < 0) return;
        const bx = currentSample.annotation.boxes[selectedBoxIdx];
        bx.digit_op = document.getElementById("selDigitOp").value;
        const v = document.getElementById("inpDigitVal").value;
        bx.digit_value = v === "" ? null : parseInt(v, 10);
        bx.has_digit = bx.digit_value !== null;
        bx.digit_unit = document.getElementById("selDigitUnit").value;
        renderMainCanvas();
      };
    });

    document.getElementById("btnAddOcrLine").onclick = () => {
      if (!currentSample || currentMode !== "POPUP") return;
      currentSample.annotation.lines = currentSample.annotation.lines || [];
      currentSample.annotation.lines.push({ bbox_norm: [0.08, 0.5, 0.92, 0.55], text: "", is_greyed: false });
      renderPopupStudio();
    };

    document.getElementById("btnHelp").onclick = showHelpModal;
    document.getElementById("btnCloseModal").onclick = () => document.getElementById("infoModal").classList.remove("open");
    document.getElementById("btnExport").onclick = runExportDataset;

    // Global Hotkeys
    window.addEventListener("keydown", async (ev) => {
      if (["INPUT", "SELECT", "TEXTAREA"].includes(document.activeElement.tagName)) return;
      const k = ev.key.toLowerCase();
      if (ev.ctrlKey && k === "z") { ev.preventDefault(); document.getElementById("btnUndo").click(); return; }
      if (ev.ctrlKey && k === "y") { ev.preventDefault(); document.getElementById("btnRedo").click(); return; }
      if (ev.ctrlKey && ev.shiftKey && k === "r") { ev.preventDefault(); await triggerPropagateRace(); return; }

      if (ev.code === "Space") {
        ev.preventDefault();
        showingFrameB = !showingFrameB;
        updateFrameBtns();
        renderMainCanvas();
        return;
      }
      if (ev.key === "Enter") { ev.preventDefault(); await saveCurrentSample(true, "REVIEWED"); return; }
      if (ev.key === "ArrowRight") { ev.preventDefault(); await openSampleAt(currentIndex + 1); return; }
      if (ev.key === "ArrowLeft") { ev.preventDefault(); await openSampleAt(currentIndex - 1); return; }
      if (k === "x") { await saveCurrentSample(true, "REJECTED"); return; }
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
        if (k === "p") return selectBrush("OVERLAY", "PUZZLE", "拼图框");
      } else if (currentMode === "STRIP" && selectedBoxIdx >= 0) {
        if (k >= "1" && k <= "6") return toggleSelectedBoxElem(parseInt(k, 10) - 1);
        if (k === "s") return document.getElementById("btnToggleStrict").click();
        if (k === "e") return document.getElementById("btnToggleEnch").click();
        if (k === "u") return document.getElementById("btnToggleIgnoreBox").click();
        if (k === "n") return document.getElementById("btnToggleHardNeg").click();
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
    document.getElementById("modalTitle").textContent = "AutoDora V3 半自动标定台 · 全套操作与快捷键指南";
    document.getElementById("modalBody").innerHTML = `
      <p><b>一、盘面双帧精修画布 (模式 ①)</b></p>
      <ul style="padding-left:18px;margin-bottom:8px;">
        <li><span class="kbd">Space</span> 原位瞬时闪烁切换 <b>帧 A ↔ 帧 B</b>（瞬间辨识弱电击弧、冻结晶格反光、流光与漩涡）</li>
        <li><span class="kbd">D</span> 开启/关闭 <code>2×|FrameA - FrameB|</code> 跨帧闪烁热力图；<b>鼠标滚轮</b> 无级缩放 (0.8×~5.0×)</li>
        <li><b>鼠标左键点涂 / 按住拖拽拉框</b>：一次框涂整块 2×2 拼图盾或整行燃烧地形；<b>右键单击</b> 快速清除该格叠加异常</li>
        <li><span class="kbd">I</span> <b>⊘整格看不清·跳过此珠</b>：一帧内某几颗珠子看不出时直接点/框涂跳过，保留其余好珠子 100% 参与训练！</li>
        <li><b>全分类独立免算掩码</b>：珠色、变体(<span class="kbd">U</span>)、种族、状态、地形、印记各自内置 <b>⊘看不清(免算)</b>，看得清哪项标哪项，看不清的单项跳过不计误差！</li>
        <li><span class="kbd">1~6</span> 切换 水/火/木/光/暗/心 · <span class="kbd">E / W</span> 强化/弱化 · <span class="kbd">G/M/H/B/L/F/J</span> 直切 神/魔/人/兽/龙/妖/机 (与强化/弱化完全独立共存!)</li>
        <li><span class="kbd">Ctrl+Shift+R</span> 将当前确认的队伍种族一键传播至同一视频其余全部波次的候选种族格</li>
      </ul>
      <p><b>二、相似缩略图墙批标 (模式 ② · 10× 提速)</b></p>
      <ul style="padding-left:18px;margin-bottom:8px;">
        <li>在空白处 <b>按住左键拉出虚线框</b> 一次框选几十枚同类切片（按住 <span class="kbd">Ctrl</span> 点选剔除异类），点击顶部赋标按钮一键写回所有原盘面！</li>
      </ul>
      <p><b>三、敌技顶栏 3× 实框与角标台 (模式 ③)</b></p>
      <ul style="padding-left:18px;margin-bottom:8px;">
        <li><b>左键拖拽</b> 新建紧致图标框，<b>右键</b> 删除误报框；按 <span class="kbd">1~6</span> 多选元素掩码，<span class="kbd">S</span> 严格，<span class="kbd">E</span> 强化，<span class="kbd">N</span> 标为怪物躯干硬负样本框。</li>
      </ul>
      <p><b>通用快捷键</b>：<span class="kbd">Enter</span> 防呆校验保存并跳下一张 · <span class="kbd">← / →</span> 翻页 · <span class="kbd">X</span> 剔除废帧 · <span class="kbd">Ctrl+Z / Ctrl+Y</span> 多步撤销/重做。</p>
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

  async function init() {
    schema = await apiGet("/api/schema");
    buildPalettes();
    bindEvents();
    await refreshGlobalStats();
    await switchMode("BOARD");
  }

  init();
})();
