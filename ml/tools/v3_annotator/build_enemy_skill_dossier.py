"""
Generator for the Tower of Saviors Full Enemy Skill Dossier (128 active + 20 retired/merged).

Generates 3 synchronized artifacts from the single source of truth `enemy_skill_dossier_data.py`:
  1. `docs/TOS_ENEMY_SKILL_DOSSIER.md` — Git-committed structured Markdown encyclopedia (ZERO copyrighted game artwork).
  2. `backups/tos_enemy_skill_dossier/index.html` — Local gitignored self-contained interactive rich-media HTML dossier
     embedding lossless APK enemy icons, variant sprite strips, and board/terrain previews (served at `/dossier`).
  3. `backups/tos_enemy_skill_dossier/tos_enemy_skill_dossier.json` — Local gitignored structured JSON for ML/App validation.

Usage:
  $env:PYTHONPATH="."; .\\ml\\.venv\\Scripts\\python.exe -u ml/tools/v3_annotator/build_enemy_skill_dossier.py
"""

from __future__ import annotations

import argparse
import base64
import datetime
import html
import io
import json
import sys
from pathlib import Path
from typing import Any

from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[3]

from ml.tools.v3_annotator.enemy_skill_dossier_data import (
    CATEGORY_META,
    COVERAGE_LABELS,
    build_dossier_records,
    validate_dossier_integrity,
)
from ml.tools.v3_annotator.ref_atlas import ReferenceIconAtlas


def _img_to_b64_webp(img: Image.Image, max_size: int = 112, quality: int = 88) -> str:
    rgba = img.convert("RGBA")
    if max(rgba.size) > max_size:
        rgba.thumbnail((max_size, max_size), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    rgba.save(buf, format="WEBP", quality=quality, method=4)
    return "data:image/webp;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def _bytes_to_b64_webp(raw: bytes) -> str:
    return "data:image/webp;base64," + base64.b64encode(raw).decode("ascii")


def _render_markdown_dossier(bundle: dict[str, Any], generated_at: str) -> str:
    items = bundle["items"]
    retired = bundle["retired_or_merged"]
    cat_counts = bundle["counts_by_cat"]
    cov_counts = bundle["counts_by_coverage"]

    lines: list[str] = [
        "# 神魔之塔全量敌技档案（AutoDora-NEXT 128 项权威百科 & 求解器/App 全链路映射）",
        "",
        f"> **自动生成自单一事实源** [`enemy_skill_dossier_data.py`](../ml/tools/v3_annotator/enemy_skill_dossier_data.py)（更新日期：`{generated_at}`）。  ",
        "> **零版权图入库声明**：本入库 Markdown 仅包含纯文本结构化规则与代码符号映射；完整图文版（内嵌全部无损 APK 敌技小图标、同族多色变体阵列与官方实机版面/地形实貌图）本地自动生成于 gitignored 的 `backups/tos_enemy_skill_dossier/index.html`，可在标定台顶栏点击 **`📖 敌技全档案`**（`http://127.0.0.1:7870/dossier`）一键离线检索查阅。",
        "",
        "## 1. 全景统计总览",
        "",
        f"- **正式生效敌技总计**：**`{bundle['total_active']}` 项**（其中 **`{bundle['total_board_relevant']}` 项转珠相关敌技** + **`{bundle['total_non_board']}` 项非转珠硬负样本**）",
        f"- **具版面珠/地形视觉预览**：**`{bundle['total_with_board_preview']}` 项**（其余 `3` 项纯 HUD 数值项 + `26` 项非转珠项明确无版面外观变化）",
        f"- **141 → 128 审查删并溯源记录**：**`{bundle['total_retired_or_merged']}` 项**（`100%` 保持底层 43 类 V4 视觉模型槽位零破坏兼容）",
        "",
        "### 按标定台 6 大分类统计",
        "",
        "| 分类代码 | 中文分类名 | 条目数 | 求解器领域 |",
        "|---|---|---:|---|",
    ]
    for cat_key, cmeta in CATEGORY_META.items():
        lines.append(f"| `{cat_key}` | {cmeta['zh']} | **{cat_counts.get(cat_key, 0)}** | {cmeta['solver_domain']} |")

    lines += [
        "",
        "### 按求解器与 App 闭环覆盖分级统计",
        "",
        "| 覆盖分级 | 项数 | 说明 |",
        "|---|---:|---|",
    ]
    for cov_key, cov_info in COVERAGE_LABELS.items():
        lines.append(f"| {cov_info['badge']} | **{cov_counts.get(cov_key, 0)}** | `{cov_key}` |")

    lines += [
        "",
        "---",
        "",
        "## 2. 分类全量敌技详解（128 项）",
        "",
    ]

    for cat_key, cmeta in CATEGORY_META.items():
        cat_items = [x for x in items if x["cat"] == cat_key]
        lines += [
            f"### 2.{cmeta['order']} {cmeta['zh']}（`{cat_key}` · 共 {len(cat_items)} 项）",
            "",
            "| # | `ui_id` / 百科号 | 敌技名称 | 无损图标族 / SKI | 底层 V4 类 & C++20 求解器符号 | App 解盾芯片 / 画笔 | 覆盖状态 |",
            "|---:|---|---|---|---|---|---|",
        ]
        for it in cat_items:
            enc_s = f" `{it['enc']}`" if it["enc"] else ""
            srcs_preview = ", ".join(it["icon_sources"][:5]) + ("..." if len(it["icon_sources"]) > 5 else "")
            cpp_s = ", ".join(f"`{s}`" for s in it["cpp_symbols"][:4]) if it["cpp_symbols"] else "—"
            if len(it["cpp_symbols"]) > 4:
                cpp_s += f" (+{len(it['cpp_symbols']) - 4})"
            chips_brushes = [f"`{c}`" for c in it["app_chips"]] + [f"🖌️{b}" for b in it["editor_brushes"]]
            app_s = " / ".join(chips_brushes) if chips_brushes else "—"
            lines.append(
                f"| {it['index']:03d} | `{it['ui_id']}`{enc_s} | **{it['zh']}** | `{srcs_preview}` | `{it['class_id']}` → {cpp_s} | {app_s} | {it['coverage_short']} |"
            )
        lines.append("")

        # Detailed physics & audit cards per item in category
        for it in cat_items:
            ph = it["physics"]
            mods = []
            spec = it["annotator_spec"]
            if spec["elem"]:
                mods.append("属性多选(`elem`)")
            if spec["digit"]:
                mods.append(f"数字(`{spec['preset_op'] or ''}{spec['preset_unit'] or 'NUM'}`)")
            if spec["race"]:
                mods.append("7族选择(`race`)")
            if spec["subtype_kind"]:
                mods.append(f"扩展胶囊(`{spec['subtype_kind']}`)")
            if it["is_non_board_neg"]:
                mods.append("非转珠负样本")
            mod_str = " · ".join(mods) if mods else "无额外修饰器"
            lines += [
                f"#### `{it['index']:03d}` {it['zh']} (`{it['ui_id']}`)",
                f"- **图标与编号**：{it['ski_codes']}｜无损图池：`{', '.join(it['icon_sources'])}`",
                f"- **易混避坑**：{it['confusables']}",
                f"- **权威规则说明**：{it['official_text_zh']}",
                f"- **版面实貌**：{it['board_desc']}",
                f"- **转珠物理规则**：起手={ph['start_rule']}｜穿越/触碰={ph['touch_pass']}｜停手={ph['stop_rule']}｜消除/解除={ph['match_clear']}｜波次={ph['wave_timing']}｜解层={ph['layer_rule']}",
                f"- **解算与 App 入口**：分类=`{it['solver_group']}`｜入口={it['ui_entry']}｜覆盖={it['coverage_badge']}（{it['coverage_note']}）",
                f"- **标定台规范**：{mod_str}",
                f"- **141项审查勘误**：{it['audit_note']}",
                "",
            ]

    lines += [
        "---",
        "",
        "## 3. Phase 2 解算器物理勘误与新约束闭环清单",
        "",
        "| # | `ui_id` | 敌技名称 | 核心升级与修复说明 |",
        "|---:|---|---|---|",
    ]
    for it in items:
        if it["coverage"] == "SOLVER_GAP_FIXED":
            lines.append(f"| {it['index']:03d} | `{it['ui_id']}` | **{it['zh']}** | {it['coverage_note']} |")

    lines += [
        "",
        "---",
        "",
        "## 4. 附录：141 → 128 审查删并退役溯源表（20 项）",
        "",
        "| 原编号 | 原 `ui_id` | 原名称 | 处理动作 | 归并/去向 | 底层兼容策略 | 审查依据 |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in retired:
        lines.append(
            f"| {r['old_idx']} | `{r['ui_id']}` | {r['old_zh']} | **{r['action']}** | `{r['replacement_ui_id']}` | {r['backend_compat']} | {r['reason']} |"
        )
    lines.append("")
    return "\n".join(lines)


def _render_html_dossier(
    bundle: dict[str, Any],
    atlas: ReferenceIconAtlas,
    generated_at: str,
) -> str:
    """Render self-contained offline interactive HTML5 dossier with embedded WebP sprites."""
    enriched_items: list[dict[str, Any]] = []
    for it in bundle["items"]:
        uid = it["ui_id"]
        main_b64 = _bytes_to_b64_webp(atlas.get_icon_webp("ICON", uid))
        board_b64 = ""
        if it["has_board_preview"]:
            board_b64 = _bytes_to_b64_webp(atlas.get_icon_webp("ICON_BOARD", uid))

        # Up to 8 lossless variant sprites from _PREFERRED_ENEMY_ICON_SOURCES
        variants: list[dict[str, str]] = []
        for tok in it["icon_sources"][:10]:
            if tok.startswith("SYNTH_"):
                continue
            sp = atlas._load_single_enemy_source(tok)
            if sp is not None:
                variants.append({"token": tok, "b64": _img_to_b64_webp(sp, max_size=64, quality=85)})

        row = dict(it)
        row["main_icon_b64"] = main_b64
        row["board_preview_b64"] = board_b64
        row["variant_sprites"] = variants
        enriched_items.append(row)

    payload_json = json.dumps(
        {
            "generated_at": generated_at,
            "summary": {
                "total_active": bundle["total_active"],
                "total_board_relevant": bundle["total_board_relevant"],
                "total_non_board": bundle["total_non_board"],
                "total_with_board_preview": bundle["total_with_board_preview"],
                "total_retired_or_merged": bundle["total_retired_or_merged"],
                "counts_by_cat": bundle["counts_by_cat"],
                "counts_by_coverage": bundle["counts_by_coverage"],
            },
            "categories": CATEGORY_META,
            "coverage_labels": COVERAGE_LABELS,
            "items": enriched_items,
            "retired_or_merged": bundle["retired_or_merged"],
        },
        ensure_ascii=False,
    ).replace("</", "<\\/")

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>神魔之塔全量敌技图文档案 (128 项 + 20 项溯源) — AutoDora-NEXT</title>
<style>
  :root {{
    --bg: #0b1120;
    --panel: #111827;
    --card: #162033;
    --border: #26344d;
    --text: #e2e8f0;
    --muted: #94a3b8;
    --accent: #38bdf8;
    --gold: #fbbf24;
    --green: #10b981;
    --amber: #f59e0b;
    --red: #f87171;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    background: var(--bg);
    color: var(--text);
    font-family: "Segoe UI", "Microsoft YaHei", system-ui, -apple-system, sans-serif;
    line-height: 1.5;
  }}
  header {{
    position: sticky;
    top: 0;
    z-index: 30;
    background: rgba(11, 17, 32, 0.94);
    backdrop-filter: blur(10px);
    border-bottom: 1px solid var(--border);
    padding: 12px 20px;
  }}
  .top-row {{
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
  }}
  h1 {{
    margin: 0;
    font-size: 18px;
    font-weight: 700;
    color: #f8fafc;
  }}
  .sub-meta {{
    font-size: 12px;
    color: var(--muted);
  }}
  .controls {{
    margin-top: 10px;
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    align-items: center;
  }}
  input[type="search"] {{
    flex: 1 1 280px;
    max-width: 440px;
    background: #0f172a;
    color: var(--text);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 7px 12px;
    font-size: 13px;
    outline: none;
  }}
  input[type="search"]:focus {{ border-color: var(--accent); }}
  .pill-bar {{
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
  }}
  .pill {{
    background: #1e293b;
    color: #cbd5e1;
    border: 1px solid var(--border);
    border-radius: 999px;
    padding: 4px 11px;
    font-size: 12px;
    cursor: pointer;
    transition: all 0.15s ease;
  }}
  .pill:hover {{ border-color: var(--accent); color: #fff; }}
  .pill.active {{ background: #0284c7; border-color: #38bdf8; color: #fff; font-weight: 600; }}
  .pill.cov-active {{ background: #0f766e; border-color: #2dd4bf; color: #fff; font-weight: 600; }}
  main {{
    max-width: 1580px;
    margin: 0 auto;
    padding: 16px 20px 60px;
  }}
  .stats-strip {{
    display: flex;
    flex-wrap: wrap;
    gap: 10px;
    margin-bottom: 14px;
    font-size: 12px;
    color: var(--muted);
  }}
  .stat-box {{
    background: var(--panel);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 6px 12px;
  }}
  .stat-box strong {{ color: #f8fafc; }}
  .grid {{
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(460px, 1fr));
    gap: 14px;
  }}
  .card {{
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 14px;
    display: flex;
    flex-direction: column;
    gap: 10px;
  }}
  .card-head {{
    display: flex;
    gap: 12px;
    align-items: flex-start;
  }}
  .visual-pair {{
    display: flex;
    gap: 8px;
    flex-shrink: 0;
  }}
  .icon-frame {{
    width: 80px;
    height: 80px;
    border-radius: 10px;
    background: #0b1120;
    border: 1px solid #334155;
    display: flex;
    align-items: center;
    justify-content: center;
    overflow: hidden;
    cursor: zoom-in;
    position: relative;
  }}
  .icon-frame img {{
    width: 100%;
    height: 100%;
    object-fit: contain;
  }}
  .icon-frame .tag {{
    position: absolute;
    bottom: 2px;
    right: 3px;
    font-size: 9px;
    background: rgba(15, 23, 42, 0.85);
    color: #cbd5e1;
    padding: 0 4px;
    border-radius: 4px;
  }}
  .no-board-box {{
    width: 80px;
    height: 80px;
    border-radius: 10px;
    background: rgba(15, 23, 42, 0.6);
    border: 1px dashed #334155;
    display: flex;
    align-items: center;
    justify-content: center;
    text-align: center;
    font-size: 11px;
    color: #64748b;
    padding: 6px;
  }}
  .title-block {{
    flex: 1;
    min-width: 0;
  }}
  .title-line {{
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 6px;
  }}
  .idx-badge {{
    font-family: ui-monospace, monospace;
    font-size: 11px;
    background: #1e293b;
    color: var(--accent);
    padding: 1px 6px;
    border-radius: 5px;
    border: 1px solid #334155;
  }}
  .enc-badge {{
    font-size: 11px;
    background: rgba(251, 191, 36, 0.16);
    color: var(--gold);
    border: 1px solid rgba(251, 191, 36, 0.45);
    padding: 1px 6px;
    border-radius: 5px;
    font-weight: 600;
  }}
  .cov-badge {{
    font-size: 11px;
    padding: 1px 7px;
    border-radius: 5px;
    font-weight: 600;
    border: 1px solid currentColor;
  }}
  .card-title {{
    margin: 4px 0 2px;
    font-size: 15px;
    font-weight: 700;
    color: #f8fafc;
  }}
  .id-meta {{
    font-family: ui-monospace, monospace;
    font-size: 11px;
    color: var(--muted);
    word-break: break-all;
  }}
  .variants-row {{
    display: flex;
    flex-wrap: wrap;
    gap: 5px;
    align-items: center;
    padding: 6px 8px;
    background: rgba(15, 23, 42, 0.55);
    border-radius: 8px;
    border: 1px solid #1e293b;
  }}
  .var-chip {{
    display: flex;
    align-items: center;
    gap: 4px;
    background: #0f172a;
    border: 1px solid #334155;
    border-radius: 6px;
    padding: 2px 6px 2px 3px;
    font-size: 10px;
    font-family: ui-monospace, monospace;
    color: #cbd5e1;
  }}
  .var-chip img {{
    width: 24px;
    height: 24px;
    object-fit: contain;
  }}
  .tip-text {{
    font-size: 12.5px;
    color: #dbeafe;
    background: rgba(15, 23, 42, 0.65);
    border-left: 3px solid var(--accent);
    padding: 7px 10px;
    border-radius: 0 6px 6px 0;
  }}
  .kv-grid {{
    display: grid;
    grid-template-columns: 78px 1fr;
    gap: 4px 8px;
    font-size: 12px;
  }}
  .kv-k {{ color: var(--muted); font-weight: 600; }}
  .kv-v {{ color: #e2e8f0; }}
  .code-pill {{
    display: inline-block;
    font-family: ui-monospace, monospace;
    font-size: 11px;
    background: #0f172a;
    border: 1px solid #334155;
    color: #7dd3fc;
    padding: 0 5px;
    border-radius: 4px;
    margin: 1px 3px 1px 0;
  }}
  .chip-pill {{
    display: inline-block;
    font-family: ui-monospace, monospace;
    font-size: 11px;
    background: rgba(16, 185, 129, 0.14);
    border: 1px solid rgba(16, 185, 129, 0.4);
    color: #6ee7b7;
    padding: 0 5px;
    border-radius: 4px;
    margin: 1px 3px 1px 0;
  }}
  .pitfall {{
    font-size: 11.5px;
    color: #fde68a;
    background: rgba(245, 158, 11, 0.1);
    border: 1px solid rgba(245, 158, 11, 0.3);
    border-radius: 6px;
    padding: 5px 8px;
  }}
  .audit-line {{
    font-size: 11px;
    color: #94a3b8;
    border-top: 1px solid #1e293b;
    padding-top: 6px;
  }}
  section.retired {{
    margin-top: 32px;
    background: var(--panel);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 16px;
  }}
  table {{
    width: 100%;
    border-collapse: collapse;
    font-size: 12px;
  }}
  th, td {{
    border-bottom: 1px solid #1e293b;
    padding: 7px 8px;
    text-align: left;
    vertical-align: top;
  }}
  th {{ color: #94a3b8; background: #0f172a; }}
  .modal {{
    position: fixed;
    inset: 0;
    background: rgba(2, 6, 23, 0.85);
    display: none;
    align-items: center;
    justify-content: center;
    z-index: 90;
    padding: 20px;
  }}
  .modal.open {{ display: flex; }}
  .modal-box {{
    background: #0f172a;
    border: 1px solid #38bdf8;
    border-radius: 14px;
    padding: 18px;
    max-width: 520px;
    text-align: center;
  }}
  .modal-box img {{
    width: 240px;
    height: 240px;
    object-fit: contain;
    image-rendering: auto;
    background: #020617;
    border-radius: 10px;
  }}
  .btn-back {{
    text-decoration: none;
    background: #1e293b;
    color: #e2e8f0;
    border: 1px solid #334155;
    padding: 5px 12px;
    border-radius: 8px;
    font-size: 12px;
  }}
  .btn-back:hover {{ border-color: var(--accent); }}
</style>
</head>
<body>
<header>
  <div class="top-row">
    <div>
      <h1>📖 神魔之塔全量敌技图文档案（128 项正式生效 + 20 项删并溯源）</h1>
      <div class="sub-meta" id="subMeta">AutoDora-NEXT 单一事实源生成 · 更新于 {html.escape(generated_at)}</div>
    </div>
    <a class="btn-back" href="/">← 返回标定台</a>
  </div>
  <div class="controls">
    <input id="q" type="search" placeholder="搜中文 / 拼音 / #百科号 / ICON编号 / ui_id / C++符号 / Chip ID..." />
    <div class="pill-bar" id="catBar"></div>
    <div class="pill-bar" id="covBar"></div>
  </div>
</header>
<main>
  <div class="stats-strip" id="statsStrip"></div>
  <div class="grid" id="grid"></div>
  <section class="retired">
    <h2 style="margin-top:0;font-size:15px;">🗂️ 附录：141 → 128 审查删并退役溯源（20 项）</h2>
    <table>
      <thead>
        <tr><th>原序号</th><th>原 ui_id</th><th>原名称</th><th>动作</th><th>归并去向</th><th>底层兼容</th><th>审查依据</th></tr>
      </thead>
      <tbody id="retiredBody"></tbody>
    </table>
  </section>
</main>
<div class="modal" id="imgModal" onclick="this.classList.remove('open')">
  <div class="modal-box" onclick="event.stopPropagation()">
    <img id="modalImg" src="" alt="" />
    <div id="modalCap" style="margin-top:10px;font-size:13px;color:#e2e8f0;"></div>
  </div>
</div>
<script>
const DOSSIER = {payload_json};
let activeCat = "ALL";
let activeCov = "ALL";

function esc(s) {{
  return String(s ?? "").replace(/[&<>"]/g, c => ({{"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}}[c]));
}}
function openZoom(src, cap) {{
  document.getElementById("modalImg").src = src;
  document.getElementById("modalCap").textContent = cap;
  document.getElementById("imgModal").classList.add("open");
}}
function renderBars() {{
  const catBar = document.getElementById("catBar");
  const cats = [["ALL", `全部(${{DOSSIER.summary.total_active}})`], ...Object.entries(DOSSIER.categories).map(([k, v]) => [k, `${{v.zh}}(${{DOSSIER.summary.counts_by_cat[k] || 0}})`])];
  catBar.innerHTML = cats.map(([k, label]) => `<button class="pill ${{activeCat===k?'active':''}}" data-cat="${{k}}">${{esc(label)}}</button>`).join("");
  catBar.querySelectorAll("button").forEach(b => b.onclick = () => {{ activeCat = b.dataset.cat; renderBars(); renderGrid(); }});

  const covBar = document.getElementById("covBar");
  const covs = [["ALL", "全部覆盖态"], ...Object.entries(DOSSIER.coverage_labels).map(([k, v]) => [k, `${{v.short}}(${{DOSSIER.summary.counts_by_coverage[k] || 0}})`])];
  covBar.innerHTML = covs.map(([k, label]) => `<button class="pill ${{activeCov===k?'cov-active':''}}" data-cov="${{k}}">${{esc(label)}}</button>`).join("");
  covBar.querySelectorAll("button").forEach(b => b.onclick = () => {{ activeCov = b.dataset.cov; renderBars(); renderGrid(); }});
}}
function matchesQuery(it, q) {{
  if (!q) return true;
  const hay = [
    it.index, it.ui_id, it.class_id, it.zh, it.enc, it.py, it.ski_codes,
    it.official_text_zh, it.confusables, it.board_desc, it.solver_group,
    it.ui_entry, it.audit_note, ...(it.icon_sources || []),
    ...(it.cpp_symbols || []), ...(it.app_chips || []), ...(it.editor_brushes || [])
  ].join(" ").toLowerCase();
  return q.split(/\\s+/).every(tok => !tok || hay.includes(tok));
}}
function renderGrid() {{
  const q = document.getElementById("q").value.trim().toLowerCase();
  const filtered = DOSSIER.items.filter(it => (activeCat === "ALL" || it.cat === activeCat) && (activeCov === "ALL" || it.coverage === activeCov) && matchesQuery(it, q));
  document.getElementById("statsStrip").innerHTML = `
    <div class="stat-box">当前命中：<strong>${{filtered.length}}</strong> / ${{DOSSIER.summary.total_active}}</div>
    <div class="stat-box">转珠敌技：<strong>${{DOSSIER.summary.total_board_relevant}}</strong></div>
    <div class="stat-box">非转珠硬负：<strong>${{DOSSIER.summary.total_non_board}}</strong></div>
    <div class="stat-box">含版面实貌预览：<strong>${{DOSSIER.summary.total_with_board_preview}}</strong></div>
    <div class="stat-box">141→128 删并溯源：<strong>${{DOSSIER.summary.total_retired_or_merged}}</strong></div>
  `;
  const grid = document.getElementById("grid");
  grid.innerHTML = filtered.map(it => {{
    const ph = it.physics || {{}};
    const varsHtml = (it.variant_sprites || []).length > 0
      ? `<div class="variants-row"><span style="font-size:11px;color:#94a3b8;margin-right:4px;">无损图族(${{it.icon_sources.length}}):</span>` +
        it.variant_sprites.map(v => `<span class="var-chip"><img src="${{v.b64}}" alt="${{esc(v.token)}}"/>${{esc(v.token)}}</span>`).join("") +
        (it.icon_sources.length > it.variant_sprites.length ? `<span style="font-size:11px;color:#64748b;">+${{it.icon_sources.length - it.variant_sprites.length}}</span>` : "") +
        `</div>`
      : "";
    const boardBox = it.board_preview_b64
      ? `<div class="icon-frame" onclick="openZoom(this.querySelector('img').src, '${{esc(it.zh)}} — 版面/地形实貌')"><img src="${{it.board_preview_b64}}" alt="board"/><span class="tag">版面实貌</span></div>`
      : `<div class="no-board-box">无版面<br/>视觉变化</div>`;
    const cppPills = (it.cpp_symbols || []).map(s => `<span class="code-pill">${{esc(s)}}</span>`).join("") || `<span style="color:#64748b;">—</span>`;
    const appPills = [...(it.app_chips || []).map(c => `<span class="chip-pill">${{esc(c)}}</span>`), ...(it.editor_brushes || []).map(b => `<span class="code-pill" style="color:#fcd34d;">🖌️${{esc(b)}}</span>`)].join("") || `<span style="color:#64748b;">—</span>`;
    return `<article class="card">
      <div class="card-head">
        <div class="visual-pair">
          <div class="icon-frame" onclick="openZoom(this.querySelector('img').src, '${{esc(it.zh)}} — 敌技图标 (${{esc(it.primary_icon)}})')"><img src="${{it.main_icon_b64}}" alt="icon"/><span class="tag">敌技图标</span></div>
          ${{boardBox}}
        </div>
        <div class="title-block">
          <div class="title-line">
            <span class="idx-badge">#${{String(it.index).padStart(3, "0")}}</span>
            ${{it.enc ? `<span class="enc-badge">${{esc(it.enc)}}</span>` : ""}}
            <span class="cov-badge" style="color:${{it.coverage_color}}">${{esc(it.coverage_badge)}}</span>
          </div>
          <div class="card-title">${{esc(it.zh)}}</div>
          <div class="id-meta">ui_id: ${{esc(it.ui_id)}} · class: ${{esc(it.class_id)}} · ${{esc(it.cat_zh)}}</div>
          <div class="id-meta" style="color:#cbd5e1;">${{esc(it.ski_codes)}}</div>
        </div>
      </div>
      ${{varsHtml}}
      <div class="tip-text">${{esc(it.official_text_zh)}}</div>
      <div class="pitfall">⚠️ <strong>易混避坑：</strong>${{esc(it.confusables)}}</div>
      <div class="kv-grid">
        <div class="kv-k">版面实貌</div><div class="kv-v">${{esc(it.board_desc)}}</div>
        <div class="kv-k">转珠物理</div><div class="kv-v">起手: ${{esc(ph.start_rule)}} ｜ 穿越: ${{esc(ph.touch_pass)}} ｜ 停手: ${{esc(ph.stop_rule)}} ｜ 消除: ${{esc(ph.match_clear)}} ｜ 波次: ${{esc(ph.wave_timing)}} ${{ph.layer_rule && ph.layer_rule !== "无多层解层" ? "｜ 解层: " + esc(ph.layer_rule) : ""}}</div>
        <div class="kv-k">求解器符号</div><div class="kv-v">${{cppPills}}</div>
        <div class="kv-k">App 入口</div><div class="kv-v">${{appPills}}<div style="font-size:11px;color:#94a3b8;margin-top:2px;">${{esc(it.ui_entry)}} — ${{esc(it.coverage_note)}}</div></div>
      </div>
      <div class="audit-line">📝 <strong>141项审查记录：</strong>${{esc(it.audit_note)}}</div>
    </article>`;
  }}).join("");
}}
function renderRetired() {{
  document.getElementById("retiredBody").innerHTML = DOSSIER.retired_or_merged.map(r => `
    <tr>
      <td>${{esc(r.old_idx)}}</td>
      <td><code>${{esc(r.ui_id)}}</code></td>
      <td>${{esc(r.old_zh)}}</td>
      <td><strong>${{esc(r.action)}}</strong></td>
      <td><code>${{esc(r.replacement_ui_id)}}</code></td>
      <td>${{esc(r.backend_compat)}}</td>
      <td>${{esc(r.reason)}}</td>
    </tr>
  `).join("");
}}
document.getElementById("q").addEventListener("input", renderGrid);
renderBars();
renderGrid();
renderRetired();
</script>
</body>
</html>
"""


def build_all_dossier_artifacts(
    repo_root: Path = REPO_ROOT,
    verify_code_symbols: bool = False,
) -> dict[str, Path]:
    errors = validate_dossier_integrity(repo_root=repo_root, verify_code_symbols=verify_code_symbols)
    if errors:
        raise ValueError("Dossier integrity check failed:\n  - " + "\n  - ".join(errors))

    bundle = build_dossier_records()
    generated_at = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")

    cache_dir = repo_root / "ml" / "datasets" / "v3_annotator_workspace" / "ref_icons"
    atlas = ReferenceIconAtlas(repo_root=repo_root, cache_dir=cache_dir)

    md_path = repo_root / "docs" / "TOS_ENEMY_SKILL_DOSSIER.md"
    out_dir = repo_root / "backups" / "tos_enemy_skill_dossier"
    out_dir.mkdir(parents=True, exist_ok=True)
    html_path = out_dir / "index.html"
    json_path = out_dir / "tos_enemy_skill_dossier.json"

    md_text = _render_markdown_dossier(bundle, generated_at)
    md_path.write_text(md_text, encoding="utf-8")

    html_text = _render_html_dossier(bundle, atlas, generated_at)
    html_path.write_text(html_text, encoding="utf-8")

    json_payload = dict(bundle)
    json_payload["generated_at"] = generated_at
    json_path.write_text(json.dumps(json_payload, ensure_ascii=False, indent=2), encoding="utf-8")

    return {"markdown": md_path, "html": html_path, "json": json_path}


def main() -> int:
    parser = argparse.ArgumentParser(description="Build Tower of Saviors Full Enemy Skill Dossier (MD + HTML + JSON).")
    parser.add_argument(
        "--verify-symbols",
        action="store_true",
        help="Verify every referenced C++20 solver symbol and Android WaveShieldChip exists in code.",
    )
    args = parser.parse_args()
    out = build_all_dossier_artifacts(repo_root=REPO_ROOT, verify_code_symbols=args.verify_symbols)
    print(f"[dossier] Markdown : {out['markdown']} ({out['markdown'].stat().st_size:,} bytes)")
    print(f"[dossier] HTML     : {out['html']} ({out['html'].stat().st_size:,} bytes)")
    print(f"[dossier] JSON     : {out['json']} ({out['json'].stat().st_size:,} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
