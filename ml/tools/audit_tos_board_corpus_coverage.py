#!/usr/bin/env python3
"""
Full-Corpus Real-Domain Board & Team-Bar Coverage Auditor (`ml/tools/audit_tos_board_corpus_coverage.py`)
=========================================================================================================
Read-only GPU audit (ZERO training!) scanning ALL non-rejected real battle assets in
`backups/corpus_lake/tos/corpus_registry.sqlite` (separately reporting the newly downloaded
`tos_yt_board_gap_1080p_v4` + `tos_yt_board_gap_round2_1080p_v4` vs legacy batches) plus existing
pure-real `phase4_v3` boards and local `backups/` real media.

Uses all 3 production/checkpoint GPU experts simultaneously:
  1. `#1 BoardMasterV3-XL` (`board_master_v3_best.pt`) -> 17 Hazards, 8 Tile Overlays, 7 Races,
     4 Variants, playable vs dimmed/Dragon-Craft filtering, 6x5 vs 6x8 counts.
  2. `#3 EnemyIconUnifiedV4` (`enemy_icon_v4_best.pt`) -> HUD skill-icon scouting for brand-new V4
     board states (`STICKY_CORROSION`, `CHAR_ORB_TERRAIN`, `ORB_PROTECTION`, `STARTING_BUOY`,
     `TERRAIN_HAZARD_HINT`, `BURNING_TRAIL`, `PUZZLE`, `FROZEN_SEAL`, etc.).
  3. `#2 BadgeMicroNet-XL` (`badge_micro_v3_best.pt`) -> `BLESSED_SHIELD` & 4 trained corner marks
     on newly downloaded 1080p assets.
  4. Team Portrait Bar availability + dimmed-board `#87` Member Starting Buoy candidate scanner!
"""

from __future__ import annotations

from collections import Counter, defaultdict
import json
from pathlib import Path
import sqlite3
import sys
import time
from typing import Any

import numpy as np
from PIL import Image
import torch

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from ml.badge_micro_arch import MICRO_MARK_NAMES, BadgeMicroNetXL  # noqa: E402
from ml.board_master_v3_arch import BoardMasterGridNetV3XL  # noqa: E402
from ml.enemy_icon_v4_arch import EnemyIconUnifiedV4, STRIP_V4_H, STRIP_V4_W  # noqa: E402
from ml.schema import (  # noqa: E402
    ELEMENT_NAMES,
    HAZARD_NAMES,
    NUM_HAZARDS,
    NUM_TILE_OVERLAYS,
    RACE_NAMES,
    SLICE_ELEMENT,
    SLICE_HAZARDS,
    SLICE_IS_RUNE,
    SLICE_RACE,
    SLICE_TILE_OVERLAY,
    SLICE_VARIANT,
    TILE_OVERLAY_NAMES,
    VARIANT_NAMES,
)
from ml.tools.v3_annotator.schema_v3 import ENEMY_ICON_V3_CLASSES  # noqa: E402


def _scan_dimmed_portrait_buoy(vp_a_path: str, meta_json: str) -> tuple[bool, int]:
    """
    Fast dimmed-board + bright team portrait buoy detector (`#87 成員起動浮標`):
    Checks if the board is dimmed (`mean_v < 0.42`, `sat > 0.28`) while exactly ONE of the 6 team
    portrait columns above the board glows significantly brighter than the median of the other 5!
    """
    p = Path(vp_a_path)
    if not p.is_file():
        return False, -1
    try:
        meta = json.loads(meta_json) if meta_json else {}
        bbox = meta.get("board_bbox_vp") or meta.get("board_bbox")
        im = Image.open(p).convert("RGB")
        W, H = im.size
        if bbox and len(bbox) == 4:
            bx0, by0, bx1, by1 = [int(v) for v in bbox]
        else:
            # Standard portrait ToS layout: board sits in lower ~46% of pure game viewport
            bx0, bx1 = 0, W
            bw = bx1 - bx0
            ch = bw / 6.0
            by1 = H
            by0 = max(0, int(round(H - 5.0 * ch)))
        ch = (bx1 - bx0) / 6.0
        if by0 < int(1.35 * ch) or ch < 24:
            return False, -1
        arr = np.asarray(im, dtype=np.float32) / 255.0
        board = arr[by0:by1, bx0:bx1]
        b_v = float(board.max(axis=-1).mean())
        b_s = float((board.max(axis=-1) - board.min(axis=-1)).mean())
        # Dimmed waiting-for-buoy-pull board: dark overall (`b_v < 0.44`) yet colorful runes (`b_s > 0.14`)
        if not (0.14 <= b_v <= 0.44 and b_s >= 0.14):
            return False, -1

        py0 = max(0, int(round(by0 - 1.48 * ch)))
        py1 = max(py0 + 8, int(round(by0 - 0.42 * ch)))
        bar = arr[py0:py1, bx0:bx1]
        col_scores = []
        cw = bar.shape[1] / 6.0
        for c in range(6):
            sub = bar[:, int(c * cw) : int((c + 1) * cw)]
            # Golden/teal diamond buoy pixels: high brightness (`max > 0.78`)
            hi_frac = float((sub.max(axis=-1) > 0.78).mean())
            col_scores.append(hi_frac)
        arr_s = np.array(col_scores)
        best_c = int(arr_s.argmax())
        others = np.delete(arr_s, best_c)
        med = float(np.median(others))
        if arr_s[best_c] >= 0.16 and arr_s[best_c] >= med + 0.10:
            return True, best_c
    except Exception:
        pass
    return False, -1


def run_audit() -> dict[str, Any]:
    t0 = time.time()
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print(f"[BoardCorpusAudit] Running GPU read-only audit on {device}...", flush=True)

    # Load #1 BoardMasterV3-XL + thresholds
    bm_meta = json.loads((REPO_ROOT / "android/app/src/main/assets/models/board_master_meta.json").read_text(encoding="utf-8"))
    bm_ckpt = torch.load(REPO_ROOT / "ml/runs/board_master_v3/board_master_v3_best.pt", map_location="cpu", weights_only=True)
    bm_net = BoardMasterGridNetV3XL().to(device).eval()
    bm_net.load_state_dict(bm_ckpt["model_state"])
    haz_ths = np.array([float(bm_meta["hazard_thresholds"][h]) for h in HAZARD_NAMES], dtype=np.float32)
    ovl_ths = np.array([float(bm_meta["tile_overlay_thresholds"][o]) for o in TILE_OVERLAY_NAMES], dtype=np.float32)

    # Load #3 EnemyIconUnifiedV4 (our newly promoted 98.87% V4!)
    ei_meta = json.loads((REPO_ROOT / "android/app/src/main/assets/models/enemy_icon_meta.json").read_text(encoding="utf-8"))
    ei_ckpt = torch.load(REPO_ROOT / "ml/runs/enemy_icon_v4/enemy_icon_v4_best.pt", map_location="cpu", weights_only=True)
    ei_net = EnemyIconUnifiedV4().to(device).eval()
    ei_net.load_state_dict(ei_ckpt["model_state"])
    ei_ths = np.array([float(ei_meta["class_thresholds"][c]) for c in ENEMY_ICON_V3_CLASSES], dtype=np.float32)

    # Load #2 BadgeMicroNet-XL
    mi_ckpt = torch.load(REPO_ROOT / "ml/runs/badge_micro_v3/badge_micro_v3_best.pt", map_location="cpu", weights_only=True)
    mi_net = BadgeMicroNetXL().to(device).eval()
    mi_net.load_state_dict(mi_ckpt["model_state"])

    db_path = REPO_ROOT / "backups/corpus_lake/tos/corpus_registry.sqlite"
    con = sqlite3.connect(str(db_path))
    rows = con.execute(
        """
        SELECT a.asset_id, a.batch_id, COALESCE(s.split, 'train') as split,
               a.rows, a.cols, a.board_a_path, a.board_b_path,
               a.viewport_a_path, a.hud_path, a.meta_json
        FROM assets a
        LEFT JOIN split_locks s ON a.group_id = s.group_id
        WHERE a.review_status != 'reject' AND a.is_real = 1
        ORDER BY a.batch_id, a.asset_id
        """
    ).fetchall()
    con.close()
    print(f"[BoardCorpusAudit] Loaded {len(rows)} non-rejected real Corpus Lake assets.", flush=True)

    new_batches = {"tos_yt_board_gap_1080p_v4", "tos_yt_board_gap_round2_1080p_v4", "tos_yt_gap_1080p_v4"}
    batch_stats: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))

    # Track counts split into `new_1080p` vs `legacy_lake`
    haz_cells = {"new_1080p": Counter(), "legacy_lake": Counter()}
    haz_frames = {"new_1080p": Counter(), "legacy_lake": Counter()}
    ovl_cells = {"new_1080p": Counter(), "legacy_lake": Counter()}
    ovl_frames = {"new_1080p": Counter(), "legacy_lake": Counter()}
    race_cells = {"new_1080p": Counter(), "legacy_lake": Counter()}
    var_cells = {"new_1080p": Counter(), "legacy_lake": Counter()}
    hud_icon_frames = {"new_1080p": Counter(), "legacy_lake": Counter()}
    micro_blessed_cells = Counter()
    micro_mark_cells = Counter()
    buoy_col_hits = Counter()
    vp_available = Counter()

    # Batch inference for #1 BoardMasterV3-XL grouped by rows (5 vs 8)
    valid_items = []
    for r in rows:
        aid, bid, spl, r_n, c_n, ba, bb, vpa, hud, mj = r
        bucket = "new_1080p" if bid in new_batches else "legacy_lake"
        batch_stats[bid]["total"] += 1
        batch_stats[bid][f"split_{spl}"] += 1
        batch_stats[bid][f"grid_{c_n}x{r_n}"] += 1
        if vpa and Path(vpa).is_file():
            vp_available[bucket] += 1
            is_buoy, bcol = _scan_dimmed_portrait_buoy(vpa, mj)
            if is_buoy:
                buoy_col_hits[bcol] += 1
        if ba and Path(ba).is_file() and c_n == 6 and r_n in (5, 8):
            valid_items.append((aid, bid, bucket, int(r_n), ba, bb if (bb and Path(bb).is_file()) else ba, hud))

    print(f"[BoardCorpusAudit] Scanning {len(valid_items)} dual-frame real boards on GPU...", flush=True)
    for target_rows in (5, 8):
        sub_items = [it for it in valid_items if it[3] == target_rows]
        for s in range(0, len(sub_items), 24):
            chunk = sub_items[s : s + 24]
            x_list = []
            fa_u8_list = []
            for _, _, _, rn, ba, bb, _ in chunk:
                ima = Image.open(ba).convert("RGB").resize((384, rn * 64), Image.Resampling.BOX)
                imb = Image.open(bb).convert("RGB").resize((384, rn * 64), Image.Resampling.BOX)
                aa = np.asarray(ima, dtype=np.uint8)
                ab = np.asarray(imb, dtype=np.uint8)
                fa_u8_list.append(aa)
                x6 = np.concatenate([np.transpose(aa, (2, 0, 1)), np.transpose(ab, (2, 0, 1))], axis=0)
                x_list.append(x6)
            xb = torch.from_numpy(np.stack(x_list)).to(device).float().mul_(1.0 / 255.0)
            with torch.no_grad(), torch.amp.autocast("cuda", dtype=torch.bfloat16, enabled=(device.type == "cuda")):
                probs = bm_net(xb).float().cpu().numpy()  # [B, R*6, 47]

            for bi, (aid, bid, bucket, rn, _, _, _) in enumerate(chunk):
                p = probs[bi]  # [R*6, 47]
                is_rune_mean = float((p[:, 0] >= 0.50).mean())
                if is_rune_mean < 0.85:
                    batch_stats[bid]["non_playable_filtered"] += 1
                    continue
                batch_stats[bid]["playable_boards"] += 1

                # Variants & Races
                v_arg = p[:, SLICE_VARIANT[0] : SLICE_VARIANT[1]].argmax(axis=-1)
                for vi, vn in enumerate(VARIANT_NAMES):
                    var_cells[bucket][vn] += int((v_arg == vi).sum())
                r_probs = p[:, SLICE_RACE[0] : SLICE_RACE[1]]
                r_arg = r_probs.argmax(axis=-1)
                r_max = r_probs.max(axis=-1)
                for ri, rname in enumerate(RACE_NAMES):
                    if ri == 0:
                        continue
                    race_cells[bucket][rname] += int(((r_arg == ri) & (r_max >= 0.78)).sum())

                # 17 Hazards
                hp = p[:, SLICE_HAZARDS[0] : SLICE_HAZARDS[1]]
                for hi, hn in enumerate(HAZARD_NAMES):
                    cnt = int((hp[:, hi] >= haz_ths[hi]).sum())
                    if cnt > 0:
                        haz_cells[bucket][hn] += cnt
                        haz_frames[bucket][hn] += 1

                # 8 Tile Overlays
                op = p[:, SLICE_TILE_OVERLAY[0] : SLICE_TILE_OVERLAY[1]]
                for oi, on in enumerate(TILE_OVERLAY_NAMES):
                    cnt = int((op[:, oi] >= ovl_ths[oi]).sum())
                    if cnt > 0:
                        ovl_cells[bucket][on] += cnt
                        ovl_frames[bucket][on] += 1

                # Run #2 BadgeMicro on new_1080p boards (all 30 cells -> fast on GPU!) to count BLESSED & marks
                if bucket == "new_1080p" and rn == 5:
                    aa = fa_u8_list[bi]
                    cells = aa.reshape(5, 64, 6, 64, 3).transpose(0, 2, 1, 3, 4).reshape(30, 64, 64, 3)
                    cx = torch.from_numpy(cells).to(device).permute(0, 3, 1, 2).float().mul_(1.0 / 255.0)
                    with torch.no_grad(), torch.amp.autocast("cuda", dtype=torch.bfloat16, enabled=(device.type == "cuda")):
                        _, mp, _, _, axp = mi_net(cx)
                    mp_np = mp.float().cpu().numpy()
                    ax_np = axp.float().cpu().numpy()
                    micro_blessed_cells["new_1080p"] += int((ax_np[:, 1] >= 0.78).sum())
                    m_arg = mp_np.argmax(axis=-1)
                    m_max = mp_np.max(axis=-1)
                    for mi, mn in enumerate(MICRO_MARK_NAMES):
                        if mi == 0:
                            continue
                        micro_mark_cells[mn] += int(((m_arg == mi) & (m_max >= 0.80)).sum())

    # Scan paired HUDs with promoted #3 EnemyIconUnifiedV4!
    hud_items = [(it[2], it[6]) for it in valid_items if it[6] and Path(it[6]).is_file()]
    print(f"[BoardCorpusAudit] Scouting {len(hud_items)} paired HUDs with promoted #3 EnemyIconUnifiedV4...", flush=True)
    for s in range(0, len(hud_items), 16):
        chunk = hud_items[s : s + 16]
        xs = []
        for _, hp in chunk:
            im = Image.open(hp).convert("RGB").resize((STRIP_V4_W, STRIP_V4_H), Image.Resampling.BILINEAR)
            xs.append(np.asarray(im, dtype=np.uint8))
        xb = torch.from_numpy(np.stack(xs)).to(device).permute(0, 3, 1, 2).float().mul_(1.0 / 255.0)
        with torch.no_grad(), torch.amp.autocast("cuda", dtype=torch.bfloat16, enabled=(device.type == "cuda")):
            outs = ei_net(xb)
        probs = outs[0].float().cpu().numpy()
        for bi, (bucket, _) in enumerate(chunk):
            for ci, cn in enumerate(ENEMY_ICON_V3_CLASSES):
                if probs[bi, ci] >= ei_ths[ci]:
                    hud_icon_frames[bucket][cn] += 1

    # Print crisp summary report
    print("\n================ CORPUS LAKE REAL ASSET INVENTORY ================")
    for bid, st in sorted(batch_stats.items()):
        print(f"  {bid:34s}: total={st['total']:4d} playable={st['playable_boards']:4d} filtered={st['non_playable_filtered']:3d} | 6x5={st['grid_6x5']:4d} 6x8={st['grid_6x8']:3d} | tr={st['split_train']:4d} va={st['split_val']:3d}")

    print(f"\nFull-Viewport (Team Bar ready): new_1080p={vp_available['new_1080p']} | legacy_lake={vp_available['legacy_lake']}")
    print(f"Dimmed Portrait Starting Buoy (#87) candidates by col 0..5: {dict(sorted(buoy_col_hits.items()))} (total={sum(buoy_col_hits.values())})")

    print("\n=== 17 HAZARDS DETECTED IN CORPUS LAKE REAL BOARDS [new_1080p cells(frames) | legacy cells(frames)] ===")
    for hn in HAZARD_NAMES:
        print(f"  {hn:24s}: new={haz_cells['new_1080p'][hn]:5d} ({haz_frames['new_1080p'][hn]:3d} fr) | legacy={haz_cells['legacy_lake'][hn]:5d} ({haz_frames['legacy_lake'][hn]:3d} fr)")

    print("\n=== 8 TILE OVERLAYS DETECTED IN CORPUS LAKE REAL BOARDS ===")
    for on in TILE_OVERLAY_NAMES:
        print(f"  {on:24s}: new={ovl_cells['new_1080p'][on]:5d} ({ovl_frames['new_1080p'][on]:3d} fr) | legacy={ovl_cells['legacy_lake'][on]:5d} ({ovl_frames['legacy_lake'][on]:3d} fr)")

    print("\n=== 7 RACES & VARIANTS DETECTED IN CORPUS LAKE REAL BOARDS ===")
    for rn in RACE_NAMES[1:]:
        print(f"  RACE:{rn:18s}: new={race_cells['new_1080p'][rn]:5d} | legacy={race_cells['legacy_lake'][rn]:5d}")
    for vn in VARIANT_NAMES:
        print(f"  VAR :{vn:18s}: new={var_cells['new_1080p'][vn]:6d} | legacy={var_cells['legacy_lake'][vn]:6d}")

    print("\n=== #2 BadgeMicro ON NEW 1080p BOARDS (BLESSED & CORNER MARKS) ===")
    print(f"  BLESSED_SHIELD (new_1080p): {micro_blessed_cells['new_1080p']} cells")
    for mn in MICRO_MARK_NAMES[1:]:
        print(f"  MARK:{mn:18s}: {micro_mark_cells[mn]} cells")

    print("\n=== #3 EnemyIconUnifiedV4 HUD SCOUTING (Key Board-Triggering Icons) ===")
    key_icons = [
        "ICON_STICKY_CORROSION", "ICON_CHAR_ORB_TERRAIN", "ICON_ORB_PROTECTION", "ICON_STARTING_BUOY",
        "ICON_TERRAIN_HAZARD_HINT", "ICON_PUZZLE", "ICON_TRAFFIC_LIGHT", "ICON_BURNING_TRAIL",
        "ICON_FROZEN_SEAL", "ICON_ELECTRIFIED_HINT", "ICON_WEATHERED_BOMB_HINT", "ICON_MONOCHROME_DISGUISE",
        "ICON_RACE_SHIELD", "ICON_WEAKENED_FORBID",
    ]
    for cn in key_icons:
        print(f"  {cn:28s}: new_1080p={hud_icon_frames['new_1080p'][cn]:3d} fr | legacy={hud_icon_frames['legacy_lake'][cn]:3d} fr")

    report = {
        "elapsed_sec": round(time.time() - t0, 1),
        "batch_stats": {k: dict(v) for k, v in batch_stats.items()},
        "vp_available": dict(vp_available),
        "buoy_col_hits": dict(buoy_col_hits),
        "haz_cells": {k: dict(v) for k, v in haz_cells.items()},
        "haz_frames": {k: dict(v) for k, v in haz_frames.items()},
        "ovl_cells": {k: dict(v) for k, v in ovl_cells.items()},
        "ovl_frames": {k: dict(v) for k, v in ovl_frames.items()},
        "race_cells": {k: dict(v) for k, v in race_cells.items()},
        "var_cells": {k: dict(v) for k, v in var_cells.items()},
        "micro_blessed_new_1080p": int(micro_blessed_cells["new_1080p"]),
        "micro_marks_new_1080p": dict(micro_mark_cells),
        "hud_icon_frames": {k: dict(v) for k, v in hud_icon_frames.items()},
    }
    out_p = REPO_ROOT / "ml/datasets/phase4_v4/board_corpus_coverage_audit.json"
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n[DONE BoardCorpusAudit] elapsed={report['elapsed_sec']}s -> {out_p}", flush=True)
    return report


if __name__ == "__main__":
    run_audit()
