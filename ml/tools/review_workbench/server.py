"""
Local Browser Supervised Review Workbench Server (`ml/tools/review_workbench/server.py`)
========================================================================================
Pure-stdlib `127.0.0.1` HTTP server (zero external web framework, zero data upload) serving
a fast keyboard-driven Human-in-the-Loop Active Learning Judge UI across ALL 3 games:
  - `Space` : PASS (whole board & icons correct, ~0.5s/frame)
  - Click wrong cell -> pick true element/flag -> `Enter` : FIX (save human correction!)
  - `X`     : REJECT (dirty/occluded/non-battle frame -> feeds back to corpus registry)
  - `S`     : Toggle ★ Pin to Golden (permanently locks `golden_holdout` & syncs to Golden Suite)
"""

from __future__ import annotations

from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from ml.tools.corpus_registry import CorpusRegistry
from ml.tools.review_workbench.feedback import (
    build_blind_audit_report,
    export_review_supplements,
    sync_pinned_golden_cases,
)
from ml.tools.review_workbench.sampler import MultiGameModelPredictor, build_review_queue

_UI_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>AutoDora-NEXT 三游戏人机协同监督评判台</title>
<style>
  :root { --bg:#10141c; --card:#181e2a; --border:#2b354a; --fg:#e8eefc; --muted:#8fa0bf; --ok:#2ecc71; --warn:#f39c12; --err:#e74c3c; --accent:#4e8df5; }
  * { box-sizing:border-box; }
  body { margin:0; font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif; background:var(--bg); color:var(--fg); }
  header { display:flex; align-items:center; justify-content:space-between; padding:12px 18px; background:var(--card); border-bottom:1px solid var(--border); gap:12px; flex-wrap:wrap; }
  .badge { padding:4px 10px; border-radius:999px; font-size:12px; font-weight:700; background:#23314d; color:#9ec5ff; }
  .toolbar { display:flex; gap:8px; flex-wrap:wrap; align-items:center; }
  button { background:#243047; color:var(--fg); border:1px solid var(--border); padding:7px 12px; border-radius:8px; cursor:pointer; font-weight:600; font-size:13px; }
  button:hover { border-color:var(--accent); }
  button.ok { background:#184a2f; border-color:#2ecc71; }
  button.fix { background:#593d12; border-color:#f39c12; }
  button.err { background:#541b1b; border-color:#e74c3c; }
  button.star.on { background:#5e490d; border-color:#f1c40f; color:#ffe680; }
  main { display:grid; grid-template-columns: minmax(320px, 1fr) minmax(380px, 1.15fr); gap:16px; padding:16px; max-width:1460px; margin:0 auto; }
  .panel { background:var(--card); border:1px solid var(--border); border-radius:12px; padding:14px; }
  .img-box { text-align:center; background:#0b0e14; border-radius:8px; padding:8px; margin-bottom:10px; }
  .img-box img { max-width:100%; max-height:460px; border-radius:6px; image-rendering:auto; }
  .grid { display:grid; gap:4px; margin-top:8px; }
  .cell { border:2px solid #2b354a; border-radius:8px; padding:6px 4px; text-align:center; cursor:pointer; background:#141a26; user-select:none; min-height:58px; display:flex; flex-direction:column; justify-content:center; align-items:center; }
  .cell.uncertain { border-color:var(--warn); box-shadow:0 0 0 1px var(--warn) inset; }
  .cell.edited { border-color:#5dade2; background:#192c44; }
  .cell .el { font-size:13px; font-weight:800; }
  .cell .sub { font-size:10px; color:var(--muted); margin-top:2px; word-break:break-all; }
  .actions { display:flex; gap:10px; margin-top:12px; flex-wrap:wrap; align-items:center; }
  .meta { font-size:12px; color:var(--muted); margin-bottom:8px; display:flex; gap:12px; flex-wrap:wrap; }
  .editor-bar { margin-top:10px; padding:10px; border-radius:8px; background:#121824; border:1px solid var(--border); display:none; }
  .editor-bar.open { display:block; }
  .pill-row { display:flex; flex-wrap:wrap; gap:6px; margin-top:6px; }
  .pill { padding:4px 8px; border-radius:6px; font-size:12px; background:#202b40; border:1px solid #32415f; cursor:pointer; }
  .pill.active { background:var(--accent); color:#fff; border-color:#8cb8ff; }
  input[type=text] { background:#0f141e; border:1px solid var(--border); color:var(--fg); border-radius:6px; padding:6px 8px; width:240px; }
  .status-msg { font-size:12px; color:#8ef0b5; margin-left:auto; }
</style>
</head>
<body>
<header>
  <div style="display:flex;align-items:center;gap:10px;">
    <strong>AutoDora-NEXT 监督评判台</strong>
    <span class="badge" id="gameBadge">-</span>
    <span class="badge" id="modeBadge">-</span>
    <span id="progText" style="font-size:13px;color:var(--muted)">0 / 0</span>
    <span id="passRateText" style="font-size:13px;color:#8ef0b5"></span>
  </div>
  <div class="toolbar">
    <button onclick="exportSupplements()">导出纠错补丁 (LoRA)</button>
    <button onclick="syncGolden()">同步 ★ 到黄金库</button>
    <button onclick="refreshReport()">查看盲测报表</button>
  </div>
</header>
<main>
  <div class="panel">
    <div class="meta" id="assetMeta">载入中...</div>
    <div class="img-box"><img id="boardImg" alt="board" /></div>
    <div class="img-box" id="hudWrap" style="display:none;"><div style="font-size:11px;color:var(--muted);margin-bottom:4px;">上方敌区 HUD / 敌技图标</div><img id="hudImg" alt="hud" /></div>
    <div id="iconsList" style="font-size:12px;color:var(--muted);"></div>
  </div>
  <div class="panel">
    <div style="display:flex;justify-content:space-between;align-items:center;">
      <strong>模型预测叠层（点击任意错格修正，黄框=低置信度提醒）</strong>
      <button id="starBtn" class="star" onclick="toggleStar()">☆ 收入黄金库 [S]</button>
    </div>
    <div class="grid" id="cellGrid"></div>
    <div class="editor-bar" id="cellEditor">
      <div style="font-size:12px;font-weight:700;" id="editorTitle">修正格</div>
      <div class="pill-row" id="elemPills"></div>
      <div class="pill-row" id="flagPills"></div>
    </div>
    <div class="actions">
      <button class="ok" onclick="submitVerdict('pass')">✓ 全对通过 [Space]</button>
      <button class="fix" onclick="submitVerdict('fix')">✎ 修正入库 [Enter]</button>
      <button class="err" onclick="submitVerdict('reject')">✗ 脏图/遮挡剔除 [X]</button>
      <input type="text" id="notesInput" placeholder="可选备注（错因/副本名）" />
      <button onclick="stepIdx(-1)">←</button>
      <button onclick="stepIdx(1)">→</button>
      <span class="status-msg" id="statusMsg"></span>
    </div>
  </div>
</main>
<script>
const EL_COLOR = { WATER:'#3fa9f5', FIRE:'#ff5b5b', WOOD:'#4cd964', LIGHT:'#ffd740', DARK:'#b388ff', HEART:'#ff7eb6', JAMMER:'#95a5a6', POISON:'#ba68c8', MORTAL_POISON:'#ab47bc', BOMB:'#ff9800', HIDDEN:'#7f8c8d', EMPTY:'#444' };
let STATE = { queue:[], schema:{}, idx:0, selectedCell:-1, pinGolden:false, edited:{}, game:'', mode:'' };

async function boot() {
  const res = await fetch('/api/queue');
  const data = await res.json();
  STATE.queue = data.queue || [];
  STATE.schema = data.schema || {};
  STATE.game = data.game;
  STATE.mode = data.mode;
  document.getElementById('gameBadge').textContent = data.game.toUpperCase();
  document.getElementById('modeBadge').textContent = data.mode === 'uncertain' ? 'Active Learning 难例优先' : 'Random 随机盲抽';
  renderCurrent();
  refreshReport(true);
}

function renderCurrent() {
  const n = STATE.queue.length;
  document.getElementById('progText').textContent = n ? `${STATE.idx + 1} / ${n}` : '0 / 0 (暂无待审素材)';
  if (!n) return;
  const item = STATE.queue[STATE.idx];
  const a = item.asset, p = item.prediction;
  STATE.selectedCell = -1;
  STATE.pinGolden = !!a.pinned_golden;
  STATE.edited = {};
  document.getElementById('notesInput').value = '';
  document.getElementById('cellEditor').classList.remove('open');
  updateStarBtn();

  document.getElementById('assetMeta').textContent =
    `ID: ${a.asset_id} | ${a.cols}x${a.rows} | layout=${a.layout} | split=${a.split} | unc=${p.uncertainty} | model=${p.model_version}`;
  document.getElementById('boardImg').src = `/api/image?path=${encodeURIComponent(a.board_a_path)}`;

  const hudWrap = document.getElementById('hudWrap');
  if (a.hud_path) {
    hudWrap.style.display = 'block';
    document.getElementById('hudImg').src = `/api/image?path=${encodeURIComponent(a.hud_path)}`;
  } else {
    hudWrap.style.display = 'none';
  }
  const icons = p.icons || [];
  document.getElementById('iconsList').textContent = icons.length
    ? '检出敌技: ' + icons.map(ic => `${ic.class_id}(${ic.score})`).join(' · ')
    : '';

  const grid = document.getElementById('cellGrid');
  grid.style.gridTemplateColumns = `repeat(${p.cols}, 1fr)`;
  grid.innerHTML = '';
  (p.cells || []).forEach(c => {
    const div = document.createElement('div');
    div.className = 'cell' + (c.uncertain ? ' uncertain' : '');
    div.id = `cell_${c.idx}`;
    div.onclick = () => selectCell(c.idx);
    renderCellInner(div, c);
    grid.appendChild(div);
  });
}

function effectiveCell(idx) {
  const base = STATE.queue[STATE.idx].prediction.cells[idx];
  return STATE.edited[idx] ? { ...base, ...STATE.edited[idx] } : base;
}

function renderCellInner(div, c) {
  const col = EL_COLOR[c.element] || '#dce6ff';
  const tags = [...(c.flags || [])];
  if (c.race && c.race !== 'NONE') tags.push(c.race);
  div.innerHTML = `<div class="el" style="color:${col}">${c.element}</div><div class="sub">${c.element_conf} ${tags.join(',')}</div>`;
}

function selectCell(idx) {
  STATE.selectedCell = idx;
  const c = effectiveCell(idx);
  const ed = document.getElementById('cellEditor');
  ed.classList.add('open');
  document.getElementById('editorTitle').textContent = `修正第 #${idx} 格（当前: ${c.element}）`;

  const elBox = document.getElementById('elemPills');
  elBox.innerHTML = '';
  (STATE.schema.elements || []).forEach(el => {
    const sp = document.createElement('span');
    sp.className = 'pill' + (c.element === el ? ' active' : '');
    sp.textContent = el;
    sp.onclick = () => {
      STATE.edited[idx] = { ...effectiveCell(idx), element: el };
      const cellDiv = document.getElementById(`cell_${idx}`);
      cellDiv.classList.add('edited');
      renderCellInner(cellDiv, effectiveCell(idx));
      selectCell(idx);
    };
    elBox.appendChild(sp);
  });

  const flBox = document.getElementById('flagPills');
  flBox.innerHTML = '';
  (STATE.schema.flags || []).slice(0, 18).forEach(fl => {
    const curFlags = new Set(c.flags || []);
    const sp = document.createElement('span');
    sp.className = 'pill' + (curFlags.has(fl) ? ' active' : '');
    sp.textContent = fl;
    sp.onclick = () => {
      const next = new Set(effectiveCell(idx).flags || []);
      if (next.has(fl)) next.delete(fl); else next.add(fl);
      STATE.edited[idx] = { ...effectiveCell(idx), flags: Array.from(next) };
      const cellDiv = document.getElementById(`cell_${idx}`);
      cellDiv.classList.add('edited');
      renderCellInner(cellDiv, effectiveCell(idx));
      selectCell(idx);
    };
    flBox.appendChild(sp);
  });
}

function updateStarBtn() {
  const b = document.getElementById('starBtn');
  b.classList.toggle('on', STATE.pinGolden);
  b.textContent = STATE.pinGolden ? '★ 已星标黄金库 [S]' : '☆ 收入黄金库 [S]';
}
function toggleStar() { STATE.pinGolden = !STATE.pinGolden; updateStarBtn(); }
function stepIdx(d) {
  if (!STATE.queue.length) return;
  STATE.idx = (STATE.idx + d + STATE.queue.length) % STATE.queue.length;
  renderCurrent();
}

async function submitVerdict(verdict) {
  if (!STATE.queue.length) return;
  const item = STATE.queue[STATE.idx];
  const baseCells = item.prediction.cells || [];
  const finalCells = baseCells.map(c => effectiveCell(c.idx));
  const editedCells = Object.keys(STATE.edited).map(k => {
    const i = parseInt(k, 10);
    return { idx: i, pred_element: baseCells[i].element, true_element: finalCells[i].element, true_flags: finalCells[i].flags };
  });
  const res = await fetch('/api/review', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      asset_id: item.asset.asset_id,
      verdict,
      model_version: item.prediction.model_version,
      notes: document.getElementById('notesInput').value,
      pin_golden: STATE.pinGolden,
      correction: { cells: finalCells, edited_cells: editedCells }
    })
  });
  const out = await res.json();
  document.getElementById('statusMsg').textContent = `已保存: ${verdict.toUpperCase()} (${out.asset_id})`;
  if (STATE.idx + 1 < STATE.queue.length) { STATE.idx++; renderCurrent(); }
  refreshReport(true);
}

async function exportSupplements() {
  const res = await fetch('/api/export_supplements', { method: 'POST' });
  const out = await res.json();
  alert(`已导出 ${out.exported_count} 条人工纠错补丁至:\n${out.manifest_path}`);
}
async function syncGolden() {
  const res = await fetch('/api/sync_golden', { method: 'POST' });
  const out = await res.json();
  alert(`已新增 ${out.added_golden} 条黄金真机用例 (总计 ${out.total_golden_for_model}):\n${out.manifest_path}`);
}
async function refreshReport(silent = false) {
  const res = await fetch('/api/report');
  const rep = await res.json();
  const pr = rep.full_board_pass_rate !== null ? `盲测整盘全对率: ${(rep.full_board_pass_rate * 100).toFixed(1)}% (${rep.counts.pass}/${rep.counts.valid_judged})` : '';
  document.getElementById('passRateText').textContent = pr;
  if (!silent) alert(JSON.stringify(rep, null, 2));
}

document.addEventListener('keydown', e => {
  if (document.activeElement.tagName === 'INPUT') return;
  if (e.code === 'Space') { e.preventDefault(); submitVerdict('pass'); }
  else if (e.code === 'Enter') { e.preventDefault(); submitVerdict('fix'); }
  else if (e.key === 'x' || e.key === 'X') { submitVerdict('reject'); }
  else if (e.key === 's' || e.key === 'S') { toggleStar(); }
  else if (e.code === 'ArrowRight') { stepIdx(1); }
  else if (e.code === 'ArrowLeft') { stepIdx(-1); }
});
boot();
</script>
</body>
</html>
"""


class ReviewWorkbenchServer:
    """Testable wrapper around ThreadingHTTPServer for the 3-game Active Review Workbench."""

    def __init__(
        self,
        game: str,
        mode: str = "random",
        limit: int = 30,
        batch_id: str | None = None,
        seed: int = 42,
        model_onnx: Path | None = None,
        lake_root: Path | None = None,
        datasets_root_override: Path | None = None,
        golden_root_override: Path | None = None,
        host: str = "127.0.0.1",
        port: int = 8765,
    ) -> None:
        self.game = game
        self.mode = mode
        self.lake_root = lake_root
        self.datasets_root_override = datasets_root_override
        self.golden_root_override = golden_root_override
        self.predictor = MultiGameModelPredictor(game=game, model_onnx=model_onnx)
        self.schema = self.predictor.schema_info()

        with CorpusRegistry(game, lake_root=lake_root) as reg:
            self.queue = build_review_queue(
                registry=reg,
                predictor=self.predictor,
                mode=mode,
                limit=limit,
                batch_id=batch_id,
                seed=seed,
            )

        wb = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:
                return  # Keep console clean

            def _send_json(self, obj: Any, status: int = 200) -> None:
                raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self) -> None:
                parsed = urlparse(self.path)
                if parsed.path == "/" or parsed.path == "/index.html":
                    body = _UI_HTML.encode("utf-8")
                    self.send_response(HTTPStatus.OK)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return

                if parsed.path == "/api/queue":
                    self._send_json(
                        {
                            "game": wb.game,
                            "mode": wb.mode,
                            "schema": wb.schema,
                            "queue": wb.queue,
                        }
                    )
                    return

                if parsed.path == "/api/report":
                    with CorpusRegistry(wb.game, lake_root=wb.lake_root) as reg:
                        self._send_json(build_blind_audit_report(reg))
                    return

                if parsed.path == "/api/image":
                    qs = parse_qs(parsed.query)
                    raw_path = (qs.get("path") or [""])[0]
                    p = Path(raw_path)
                    if not raw_path or not p.is_file():
                        self._send_json({"error": "Image not found"}, status=404)
                        return
                    data = p.read_bytes()
                    ext = p.suffix.lower()
                    ctype = "image/webp" if ext == ".webp" else ("image/png" if ext == ".png" else "image/jpeg")
                    self.send_response(HTTPStatus.OK)
                    self.send_header("Content-Type", ctype)
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                    return

                self._send_json({"error": "Not found"}, status=404)

            def do_POST(self) -> None:
                parsed = urlparse(self.path)
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(length) if length > 0 else b"{}"
                payload = json.loads(raw.decode("utf-8") or "{}")

                if parsed.path == "/api/review":
                    with CorpusRegistry(wb.game, lake_root=wb.lake_root) as reg:
                        res = reg.record_review(
                            asset_id=str(payload["asset_id"]),
                            verdict=str(payload["verdict"]),
                            model_version=str(payload.get("model_version", "")),
                            notes=str(payload.get("notes", "")),
                            correction=payload.get("correction") or {},
                            pin_golden=bool(payload.get("pin_golden", False)),
                        )
                    self._send_json(res)
                    return

                if parsed.path == "/api/export_supplements":
                    with CorpusRegistry(wb.game, lake_root=wb.lake_root) as reg:
                        res = export_review_supplements(
                            reg,
                            tag=payload.get("tag"),
                            datasets_root_override=wb.datasets_root_override,
                        )
                    self._send_json(res)
                    return

                if parsed.path == "/api/sync_golden":
                    with CorpusRegistry(wb.game, lake_root=wb.lake_root) as reg:
                        res = sync_pinned_golden_cases(
                            reg,
                            golden_root_override=wb.golden_root_override,
                        )
                    self._send_json(res)
                    return

                self._send_json({"error": "Not found"}, status=404)

        self.httpd = ThreadingHTTPServer((host, port), Handler)
        self.port = self.httpd.server_address[1]
        self.url = f"http://{host}:{self.port}/"

    def serve_forever(self) -> None:
        self.httpd.serve_forever()

    def close(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
