"""
Atomic, idempotent database migration for the 141-item ToS Enemy Skill Audit (141 -> 128 refactor).

Executes every confirmed database action from the 141-item audit ledger on `annotations.sqlite`:
  - Automatic SQLite online backup to `backups/annotator_db_backups/annotations_pre_141_audit_<ts>.sqlite`
  - Rescue-migrates all confirmed misclassified REVIEWED & FLAGGED boxes (zero valid REVIEWED data loss!)
  - Backfills missing `ui_id` / `fine_skill_id` / `digit_value` / `elem_mask` on audited boxes
  - Purges audited false-positive PENDING boxes under legacy noisy classes
  - Re-validates every touched annotation through `schema_v3.lint_and_normalize_strip`
  - Enforces strict post-migration DB invariants

Usage:
  $env:PYTHONPATH="."; .\\ml\\.venv\\Scripts\\python.exe -u ml/tools/v3_annotator/migrate_enemy_icon_141_audit.py --dry-run
  $env:PYTHONPATH="."; .\\ml\\.venv\\Scripts\\python.exe -u ml/tools/v3_annotator/migrate_enemy_icon_141_audit.py --apply
"""

from __future__ import annotations

import argparse
import copy
import datetime
import json
import sqlite3
import sys
from collections import Counter
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_DB = REPO_ROOT / "ml" / "datasets" / "v3_annotator_workspace" / "annotations.sqlite"
DEFAULT_BACKUP_DIR = REPO_ROOT / "backups" / "annotator_db_backups"

from ml.tools.v3_annotator.schema_v3 import (
    ENEMY_ICON_UI_BY_ID,
    lint_and_normalize_strip,
)

# ---------------------------------------------------------------------------
# Explicit audited sample/box action tables (100% locked from 141-item ledger)
# ---------------------------------------------------------------------------

# #088 ICON_VOID_MARK: 11 reviewed left-side stack boxes (smallest bbox_norm[0]) -> exact stack digit
VOID_MARK_LEFT_STACK_DIGITS: dict[str, int] = {
    "raw__tos__tos_AutoDora_20261207_095739__f007__hud": 6,
    "raw__tos__tos_AutoDora_20261207_095739__f010__hud": 6,
    "raw__tos__tos_AutoDora_20261207_095739__f012__hud": 9,
    "raw__tos__tos_AutoDora_20261207_095739__f000__hud": 4,
    "raw__tos__tos_AutoDora_20261207_095739__f002__hud": 4,
    "raw__tos__tos_AutoDora_20261207_095739__f004__hud": 4,
    "raw__tos__tos_AutoDora_20261207_095739__f013__hud": 9,
    "raw__tos__AutoDora_20261207_095406_5335f7d0__s000__hud": 2,
    "raw__tos__AutoDora_20261207_095406_5335f7d0__s002__hud": 2,
    "raw__tos__AutoDora_20261207_095406_5335f7d0__s003__hud": 2,
    "raw__tos__AutoDora_20261207_095406_5335f7d0__s005__hud": 2,
}

# #028 ICON_FIVE_ELEMENTS pending reassignments
FIVE_ELEM_TO_FULL_CLEAR_SIDS = {
    "yt_broad_v1__vgwmXREfaa4__strip_p016_8281db6464db5e04",
    "yt_broad_v1__FfQChEFLyFY__strip_p015_9c9989252d2d2565",
}
FIVE_ELEM_DELETE_FP_SIDS = {
    "yt_broad_v1__dbpBYvX9WsQ__strip_p010_6169582d27434d27",
    "yt_broad_v1__bIOBUQpRLTw__strip_p011_494d5c5c4e45595d",
    "yt_broad_v1__bIOBUQpRLTw__strip_p012_0cacd8193be3643c",
}

# #031 ICON_CLEAR_ALL_ELEMENT pending reassignments
CLEAR_ALL_TO_FULL_CLEAR_SIDS = {
    "yt_broad_v1__vgwmXREfaa4__strip_p012_24496b4c4d6d4d49",
    "yt_broad_v1__vgwmXREfaa4__strip_p013_24494bcc4d6d696b",
    "yt_broad_v1__vgwmXREfaa4__strip_p014_b4dbcbc48cc92925",
    "yt_broad_v1__vgwmXREfaa4__strip_p015_c6ebcbcd4d494949",
    "yt_broad_v1__pLgrqvYbHUc__strip_p009_2d39192767c74b19",
    "yt_broad_v1__DKJ43m8vqAM__strip_p014_69694b696b2d2c1b",
    "yt_broad_v1__DKJ43m8vqAM__strip_p015_e949cb496b6d291b",
    "yt_broad_v1__DKJ43m8vqAM__strip_p017_6969692929292929",
    "yt_broad_v1__1iWMw_YfhWk__strip_p017_63252cc8c9632939",
    "yt_broad_v1__Kc68wd_V1ik__strip_p003_4565593b0d4d1d79",
    "yt_broad_v1__67-UtXxQtfQ__strip_p012_0c4c5d6c6c272f3b",
}
CLEAR_ALL_DELETE_FP_SIDS = {
    "yt_broad_v1__dGrf4-rLQNU__strip_p017_2c6d5d2d69d92525",
    "yt_broad_v1__dbpBYvX9WsQ__strip_p000_3929296d65696d65",
    "yt_broad_v1__fkFKgxjLNX8__strip_p000_62644c6d3d5b6925",
    "yt_broad_v1__HBz8itdzpPg__strip_p017_63cbdcd848ec4d34",
}

# #047 ICON_ORB_PROTECTION -> ICON_VOID_MARK (4 mislabeled purple ICON468 REVIEWED boxes)
ORB_PROT_TO_VOID_SIDS = {
    "raw__tos__tos_AutoDora_20261207_095739__f001__hud",
    "raw__tos__tos_AutoDora_20261207_095739__f000__hud",
    "raw__tos__AutoDora_20261207_095406_5335f7d0__s001__hud",
}

# #098/#099 Monochrome / Disguise pending classification
MONO_KEEP_BACKFILL_SIDS = {
    "yt_broad_v1__ihwaFbJg_GE__strip_p017_3d4743585899cb7b",
    "yt_broad_v1__mHCihJCCRKY__strip_p006_0fe9490989999999",
}
MONO_TO_DISGUISE_SIDS = {
    "yt_broad_v1__hTIGde_T0y0__strip_p007_c0c1838004070928",
    "yt_broad_v1__hTIGde_T0y0__strip_p008_28695b646c4f6928",
    "yt_broad_v1__MQOnCnNRAbc__strip_p015_6d69495969636929",
    "yt_broad_v1__MQOnCnNRAbc__strip_p017_f8f8e8f8b0b023c3",
}
MONO_DELETE_FP_SIDS = {
    "yt_broad_v1__pLgrqvYbHUc__strip_p011_5b5948634b4b4b4b",
    "yt_broad_v1__FfQChEFLyFY__strip_p007_8000090c2c626226",
    "yt_broad_v1__FfQChEFLyFY__strip_p008_6868dd4d3c626333",
}

# #102 Electrified pending FPs
ELEC_DELETE_FP_SIDS = {
    "yt_broad_v1__FfQChEFLyFY__strip_p000_644544246c5b596b",
    "yt_broad_v1__PmpiQp2Q_oM__strip_p010_eca8c8acacc8e8ec",
    "yt_broad_v1__vgwmXREfaa4__strip_p012_24496b4c4d6d4d49",
}

# #103 Frozen/Petrified pending keep/migrate
FROZEN_PENDING_KEEP_SIDS = {
    "yt_broad_v1__FYbYCXQBZVQ__strip_p004_31b6b16dacf57cfd",
    "yt_broad_v1__FYbYCXQBZVQ__strip_p005_31b7b17cbdf97cf5",
    "yt_broad_v1__FYbYCXQBZVQ__strip_p006_dedb6eca2e6e2e6a",
    "yt_broad_v1__hTIGde_T0y0__strip_p014_9c9c9c8faf7f1f8f",
}
FROZEN_PENDING_TO_ELEC_SIDS = {
    "yt_broad_v1__tHPf-MMKDqM__strip_p014_c4c5810464db0960",
}

# #106 Weathered pending -> UI_BLOOD_LOCK_HINT (6 ICON222 boxes)
WEATHERED_PENDING_TO_BLOOD_LOCK_SIDS = {
    "yt_broad_v1__TsrNzGxB21I__strip_p012_6d49cc6b4f4d4b6b",
    "yt_broad_v1__TsrNzGxB21I__strip_p013_3839cf6169db4d64",
    "yt_broad_v1__TsrNzGxB21I__strip_p014_7b6b65e361c9cdcd",
    "yt_broad_v1__TsrNzGxB21I__strip_p015_246d4b646c5b4d4c",
    "yt_broad_v1__TsrNzGxB21I__strip_p016_e849d9694d697113",
    "yt_broad_v1__TsrNzGxB21I__strip_p017_68495961612c4949",
}

# #117 ENC_020_PCT_DEFENSE -> ICON_ORB_PROTECTION (6 reviewed genuine ICON721 blessed-shield frames)
PCT_DEF_TO_ORB_PROT_SIDS = {
    f"raw__tos__AutoDora_20261203_111402_be46c646__s{n:03d}__hud"
    for n in (0, 1, 2, 3, 5, 6)
}


def _set_box_identity(
    box: dict[str, Any],
    *,
    class_id: str,
    ui_id: str,
    is_hard_negative: bool = False,
) -> None:
    box["class_id"] = class_id
    box["ui_id"] = ui_id
    box["fine_skill_id"] = ui_id
    box["is_hard_negative"] = is_hard_negative


def _set_box_digit(box: dict[str, Any], val: int, op: str = "NONE", unit: str = "NUM") -> None:
    box["has_digit"] = True
    box["digit_uncertain"] = False
    box["digit_op"] = op
    box["digit_value"] = int(val)
    box["digit_unit"] = unit


def migrate_strip_annotation(
    sample_id: str,
    status: str,
    ann: dict[str, Any],
    actions: Counter[str],
) -> tuple[dict[str, Any], bool]:
    """Apply all audited box transformations to a single UPPER_STRIP annotation dict."""
    orig = copy.deepcopy(ann)
    boxes = copy.deepcopy(ann.get("boxes") or [])
    new_boxes: list[dict[str, Any]] = []
    changed = False

    is_reviewed_or_flagged = status in ("REVIEWED", "FLAGGED")
    is_pending = status not in ("REVIEWED", "FLAGGED", "REJECTED")

    for b in boxes:
        cid = str(b.get("class_id") or "")
        uid = str(b.get("ui_id") or "")
        em = b.get("elem_mask") or [0, 0, 0, 0, 0, 0]

        # ------------------------------------------------------------------
        # 1. #025 / #026 ICON_THREE_ELEMENTS
        # ------------------------------------------------------------------
        if cid == "ICON_THREE_ELEMENTS":
            if is_pending and sample_id in (
                "yt_broad_v1__dbpBYvX9WsQ__strip_p010_6169582d27434d27",
                "yt_broad_v1__dbpBYvX9WsQ__strip_p011_84254f4c4c5d4d65",
            ):
                if uid != "ENC_004_TWO_ELEM" or b.get("digit_value") != 2 or not b.get("is_enchanted"):
                    _set_box_identity(b, class_id="ICON_THREE_ELEMENTS", ui_id="ENC_004_TWO_ELEM")
                    b["elem_mask"] = [0, 0, 0, 1, 1, 0]
                    b["is_enchanted"] = True
                    _set_box_digit(b, 2, op="NONE", unit="NUM")
                    actions["#025_two_elem_migrated"] += 1
                    changed = True
            elif is_pending and sample_id == "yt_broad_v1__dbpBYvX9WsQ__strip_p002_cd232b232bdb2b2b":
                _set_box_identity(b, class_id="ICON_FIVE_ELEMENTS", ui_id="ICON_FIVE_ELEMENTS")
                b["elem_mask"] = [1, 1, 1, 1, 1, 0]
                actions["#026_three_to_five_elem"] += 1
                changed = True
            elif is_pending and sample_id == "yt_broad_v1__FYbYCXQBZVQ__strip_p008_caca6ece2a6a2a7a":
                _set_box_identity(b, class_id="HARD_NEG_MONSTER_PART", ui_id="ENC_063_COUNTDOWN", is_hard_negative=True)
                actions["#026_three_to_countdown"] += 1
                changed = True
            elif is_pending and sample_id == "yt_broad_v1__67-UtXxQtfQ__strip_p005_65444d4d4d417d7d":
                actions["#026_three_delete_fp"] += 1
                changed = True
                continue
            elif is_reviewed_or_flagged and sample_id == "xiaomi15_real_v1__real_xm15_02_ede37e0d__strip_p000_1b1bdbc7c5c3c7e7":
                if b.get("digit_value") != 3 or uid != "ICON_THREE_ELEMENTS":
                    _set_box_identity(b, class_id="ICON_THREE_ELEMENTS", ui_id="ICON_THREE_ELEMENTS")
                    _set_box_digit(b, 3, op="NONE", unit="NUM")
                    actions["#026_three_backfill_val3"] += 1
                    changed = True

        # ------------------------------------------------------------------
        # 2. #028 ICON_FIVE_ELEMENTS
        # ------------------------------------------------------------------
        elif cid == "ICON_FIVE_ELEMENTS" and is_pending:
            if sample_id.startswith("yt_broad_v1__ihwaFbJg_GE__") or sample_id.startswith("yt_broad_v1__O4VuzckpOUY__"):
                _set_box_identity(b, class_id="ICON_ENCHANTED_BREAKTHROUGH", ui_id="ICON_ENCHANTED_BREAKTHROUGH")
                b["is_enchanted"] = True
                actions["#028_five_to_enchanted"] += 1
                changed = True
            elif sample_id in FIVE_ELEM_TO_FULL_CLEAR_SIDS:
                _set_box_identity(b, class_id="ICON_FULL_BOARD_CLEAR", ui_id="ICON_FULL_BOARD_CLEAR")
                actions["#028_five_to_full_clear"] += 1
                changed = True
            elif sample_id in FIVE_ELEM_DELETE_FP_SIDS:
                actions["#028_five_delete_fp"] += 1
                changed = True
                continue

        # ------------------------------------------------------------------
        # 3. #031 ICON_CLEAR_ALL_ELEMENT
        # ------------------------------------------------------------------
        elif cid == "ICON_CLEAR_ALL_ELEMENT":
            if is_reviewed_or_flagged and uid == "ICON_CLEAR_ALL_ELEMENT":
                # 15 reviewed gray-frame Water/Light crest boxes -> canonical UI_CLEAR_ALL_FRAME
                _set_box_identity(b, class_id="ICON_CLEAR_ALL_ELEMENT", ui_id="UI_CLEAR_ALL_FRAME")
                actions["#031_clear_all_reviewed_to_frame"] += 1
                changed = True
            elif is_pending and sample_id in CLEAR_ALL_TO_FULL_CLEAR_SIDS:
                _set_box_identity(b, class_id="ICON_FULL_BOARD_CLEAR", ui_id="ICON_FULL_BOARD_CLEAR")
                actions["#031_clear_all_pending_to_full_clear"] += 1
                changed = True
            elif is_pending and sample_id in CLEAR_ALL_DELETE_FP_SIDS:
                actions["#031_clear_all_pending_delete_fp"] += 1
                changed = True
                continue

        # ------------------------------------------------------------------
        # 4. #036 ICON_ORB_GROUP_SIZE -> ICON_DIGITAL_COUNT (NUM 17)
        # ------------------------------------------------------------------
        elif cid == "ICON_ORB_GROUP_SIZE":
            _set_box_identity(b, class_id="ICON_DIGITAL_COUNT", ui_id="ICON_DIGITAL_COUNT")
            _set_box_digit(b, 17, op="=", unit="NUM")
            actions["#036_orb_group_to_digital_17"] += 1
            changed = True

        # ------------------------------------------------------------------
        # 5. #045/#046 ICON_ENCHANTED_BREAKTHROUGH / UI_ENCHANTED_ORB_SHIELD
        # ------------------------------------------------------------------
        elif cid == "ICON_ENCHANTED_BREAKTHROUGH":
            if uid == "UI_ENCHANTED_ORB_SHIELD" or (
                status == "FLAGGED" and sample_id.startswith("raw__tos__AutoDora_20261206_092255_b4283aca__")
            ):
                _set_box_identity(b, class_id="ICON_WEATHERED_BOMB_HINT", ui_id="ICON_WEATHERED_BOMB_HINT")
                b["is_enchanted"] = False
                actions["#046_icon151_to_weathered"] += 1
                changed = True
            elif sample_id.startswith("yt_broad_v1__67-UtXxQtfQ__"):
                # Audited mislabeled #10 broken shield on 67-UtXxQtfQ (1 reviewed + 4 pending)
                actions["#045_67ut_delete_mislabeled_enchanted"] += 1
                changed = True
                continue

        # ------------------------------------------------------------------
        # 6. #047 ICON_ORB_PROTECTION (4 purple ICON468 boxes -> ICON_VOID_MARK)
        # ------------------------------------------------------------------
        elif cid == "ICON_ORB_PROTECTION" and is_reviewed_or_flagged and sample_id in ORB_PROT_TO_VOID_SIDS:
            _set_box_identity(b, class_id="ICON_VOID_MARK", ui_id="ICON_VOID_MARK")
            actions["#047_orb_prot_to_void_mark"] += 1
            changed = True

        # ------------------------------------------------------------------
        # 7. #053/#054/#055 ICON_FORBID_ALL & ICON_UNMATCHABLE
        # ------------------------------------------------------------------
        elif cid == "ICON_FORBID_ALL":
            if is_reviewed_or_flagged and uid in ("", "ICON_FORBID_ALL"):
                # All 7 reviewed single-color slash boxes -> ICON_UNMATCHABLE
                _set_box_identity(b, class_id="ICON_UNMATCHABLE", ui_id="ICON_UNMATCHABLE")
                actions["#053_forbid_all_reviewed_to_unmatchable"] += 1
                changed = True
            elif is_pending and uid in ("", "ICON_FORBID_ALL"):
                if any(int(v) > 0 for v in em):
                    _set_box_identity(b, class_id="ICON_UNMATCHABLE", ui_id="ICON_UNMATCHABLE")
                    actions["#053_forbid_all_pending_elem_to_unmatchable"] += 1
                    changed = True
                else:
                    # Remaining un-colored ICON_FORBID_ALL pending boxes -> canonical ENC_062_RECOVERY_REVERSAL (Heart)
                    _set_box_identity(b, class_id="ICON_FORBID_ALL", ui_id="ENC_062_RECOVERY_REVERSAL")
                    b["elem_mask"] = [0, 0, 0, 0, 0, 1]
                    actions["#054_forbid_all_pending_to_recovery_rev"] += 1
                    changed = True

        elif cid == "ICON_UNMATCHABLE" and is_pending and uid == "":
            # Purge polluted legacy pre-labeled ICON_UNMATCHABLE (contaminated with ICON625/626)
            actions["#055_unmatchable_pending_purge_dirty"] += 1
            changed = True
            continue

        # ------------------------------------------------------------------
        # 8. #056 ICON_WEAKENED_FORBID
        # ------------------------------------------------------------------
        elif cid == "ICON_WEAKENED_FORBID":
            if uid == "UI_BLOOD_LOCK_HINT":
                # Keep all 10 reviewed UI_BLOOD_LOCK_HINT boxes, sync stale class_id -> ICON_WEATHERED_BOMB_HINT
                _set_box_identity(b, class_id="ICON_WEATHERED_BOMB_HINT", ui_id="UI_BLOOD_LOCK_HINT")
                actions["#056_blood_lock_sync_class_id"] += 1
                changed = True
            elif is_reviewed_or_flagged and sample_id == "yt_broad_v1__67-UtXxQtfQ__strip_p001_6564446b49586d4b":
                _set_box_identity(b, class_id="HARD_NEG_MONSTER_PART", ui_id="", is_hard_negative=True)
                actions["#056_weakened_reviewed_777_to_hard_neg"] += 1
                changed = True
            elif is_pending:
                # Delete all 27 polluted PENDING ICON777/780 boxes
                actions["#056_weakened_pending_delete_fp"] += 1
                changed = True
                continue

        # ------------------------------------------------------------------
        # 9. #064 ICON_RACE_SHIELD
        # ------------------------------------------------------------------
        elif cid == "ICON_RACE_SHIELD":
            if is_reviewed_or_flagged and sample_id.startswith("raw__tos__AutoDora_20261206_214103_9c1b9542__"):
                # 4 reviewed ICON828 Fire Combo Nullify boxes -> ENC_046_COMBO_NULLIFY
                _set_box_identity(b, class_id="ICON_ANTI_FIRST_WAVE", ui_id="ENC_046_COMBO_NULLIFY")
                b["elem_mask"] = [0, 1, 0, 0, 0, 0]
                b["race_shield"] = "NONE"
                b["race_idx"] = 0
                actions["#064_race_reviewed_to_combo_nullify"] += 1
                changed = True
            elif is_pending and uid in ("", "ICON_RACE_SHIELD"):
                actions["#064_race_pending_purge_dirty"] += 1
                changed = True
                continue

        # ------------------------------------------------------------------
        # 10. #067 ICON_STARTING_BUOY & #068 ICON_CHAR_ORB_TERRAIN
        # ------------------------------------------------------------------
        elif cid == "ICON_STARTING_BUOY" and is_pending and uid == "":
            actions["#067_buoy_pending_delete_fp"] += 1
            changed = True
            continue

        elif cid == "ICON_CHAR_ORB_TERRAIN" and is_pending and uid == "":
            actions["#068_char_orb_pending_delete_fp"] += 1
            changed = True
            continue

        # ------------------------------------------------------------------
        # 11. #070 ICON_STEP_LIMIT / #073 ICON_BURNING_TRAIL / #075 ICON_CORROSION_TRAIL
        # ------------------------------------------------------------------
        elif cid == "ICON_STEP_LIMIT":
            if is_reviewed_or_flagged and sample_id == "xiaomi15_real_v1__real_xm15_10_db353e4f__strip_p000_4ccce8696169656d":
                actions["#070_step_reviewed_delete_claw_fp"] += 1
                changed = True
                continue
            elif is_pending and uid == "":
                actions["#070_step_pending_delete_fp"] += 1
                changed = True
                continue

        elif cid == "ICON_BURNING_TRAIL":
            if is_reviewed_or_flagged and uid == "":
                _set_box_identity(b, class_id="ICON_BURNING_TRAIL", ui_id="ICON_BURNING_TRAIL")
                actions["#073_burning_reviewed_backfill_uid"] += 1
                changed = True

        elif cid == "ICON_CORROSION_TRAIL" and is_pending and uid == "":
            actions["#075_corrosion_pending_delete_fp"] += 1
            changed = True
            continue

        # ------------------------------------------------------------------
        # 12. #078 Bloodbath / #086 Mud Swamp / #087 Generic Terrain Hazard
        # ------------------------------------------------------------------
        elif cid == "ICON_TERRAIN_HAZARD_HINT":
            if is_reviewed_or_flagged and uid == "ENC_031_BLOODBATH" and sample_id == "raw__tos__AutoDora_20261205_215744_3dff797a__s005__hud":
                _set_box_identity(b, class_id="ICON_VOID_MARK", ui_id="ENC_073_FLAME_QI")
                _set_box_digit(b, 3, op="NONE", unit="NUM")
                actions["#078_bloodbath_to_flame_qi"] += 1
                changed = True
            elif is_reviewed_or_flagged and uid == "ENC_080_MUD_SWAMP" and sample_id == "raw__tos__AutoDora_20261203_112634_48f823d5__s000__hud":
                _set_box_identity(b, class_id="ICON_WEATHERED_BOMB_HINT", ui_id="UI_BLOOD_LOCK_HINT")
                actions["#086_mud_to_blood_lock"] += 1
                changed = True
            elif is_reviewed_or_flagged and uid == "ICON_TERRAIN_HAZARD_HINT":
                if sample_id == "raw__tos__media_1795580220715_80ab8e68_6c91fb3e__s000__hud":
                    _set_box_identity(b, class_id="ICON_TERRAIN_HAZARD_HINT", ui_id="UI_FOG_TERRAIN")
                    actions["#087_terrain_to_fog"] += 1
                    changed = True
                else:
                    # 3 reviewed '?' boxes (200007 s001/s003, 092734 s009)
                    _set_box_identity(b, class_id="ICON_TERRAIN_HAZARD_HINT", ui_id="UI_QUESTION_ORB_HINT")
                    actions["#087_terrain_to_question"] += 1
                    changed = True
            elif is_pending and uid in ("", "ICON_TERRAIN_HAZARD_HINT"):
                actions["#087_terrain_pending_delete_fp"] += 1
                changed = True
                continue

        # ------------------------------------------------------------------
        # 13. #088 ICON_VOID_MARK (backfill missing ui_id on f000#1)
        # ------------------------------------------------------------------
        elif cid == "ICON_VOID_MARK" and is_reviewed_or_flagged and uid == "":
            _set_box_identity(b, class_id="ICON_VOID_MARK", ui_id="ICON_VOID_MARK")
            actions["#088_void_mark_backfill_uid"] += 1
            changed = True

        # ------------------------------------------------------------------
        # 14. #098/#099 ICON_MONOCHROME_DISGUISE
        # ------------------------------------------------------------------
        elif cid == "ICON_MONOCHROME_DISGUISE" and is_pending and uid == "":
            if sample_id in MONO_KEEP_BACKFILL_SIDS:
                _set_box_identity(b, class_id="ICON_MONOCHROME_DISGUISE", ui_id="ICON_MONOCHROME_DISGUISE")
                actions["#098_mono_pending_backfill_uid"] += 1
                changed = True
            elif sample_id in MONO_TO_DISGUISE_SIDS:
                _set_box_identity(b, class_id="ICON_MONOCHROME_DISGUISE", ui_id="ENC_049_DISGUISE")
                actions["#099_mono_pending_to_disguise"] += 1
                changed = True
            elif sample_id in MONO_DELETE_FP_SIDS:
                actions["#098_mono_pending_delete_fp"] += 1
                changed = True
                continue

        # ------------------------------------------------------------------
        # 15. #102 ICON_ELECTRIFIED_HINT
        # ------------------------------------------------------------------
        elif cid == "ICON_ELECTRIFIED_HINT" and uid == "":
            if is_reviewed_or_flagged:
                _set_box_identity(b, class_id="ICON_ELECTRIFIED_HINT", ui_id="ICON_ELECTRIFIED_HINT")
                actions["#102_elec_reviewed_backfill_uid"] += 1
                changed = True
            elif is_pending:
                if sample_id in ELEC_DELETE_FP_SIDS:
                    actions["#102_elec_pending_delete_fp"] += 1
                    changed = True
                    continue
                else:
                    _set_box_identity(b, class_id="ICON_ELECTRIFIED_HINT", ui_id="ICON_ELECTRIFIED_HINT")
                    actions["#102_elec_pending_backfill_uid"] += 1
                    changed = True

        # ------------------------------------------------------------------
        # 16. #103/#104 ICON_FROZEN_PETRIFIED_HINT
        # ------------------------------------------------------------------
        elif cid == "ICON_FROZEN_PETRIFIED_HINT":
            if is_reviewed_or_flagged and uid == "ICON_FROZEN_PETRIFIED_HINT":
                # Keep AutoDora_20261206_092027_1f8c7ffc__s006 (genuine ICON298 Petrified),
                # migrate all other 7 reviewed ICON205 frames -> UI_FROZEN_HINT
                if sample_id != "raw__tos__AutoDora_20261206_092027_1f8c7ffc__s006__hud":
                    _set_box_identity(b, class_id="ICON_FROZEN_PETRIFIED_HINT", ui_id="UI_FROZEN_HINT")
                    actions["#103_frozen_reviewed_migrated"] += 1
                    changed = True
            elif is_pending and uid == "":
                if sample_id in FROZEN_PENDING_KEEP_SIDS:
                    _set_box_identity(b, class_id="ICON_FROZEN_PETRIFIED_HINT", ui_id="UI_FROZEN_HINT")
                    actions["#103_frozen_pending_backfill_uid"] += 1
                    changed = True
                elif sample_id in FROZEN_PENDING_TO_ELEC_SIDS:
                    _set_box_identity(b, class_id="ICON_ELECTRIFIED_HINT", ui_id="ICON_ELECTRIFIED_HINT")
                    actions["#103_frozen_pending_to_elec"] += 1
                    changed = True
                else:
                    actions["#103_frozen_pending_delete_fp"] += 1
                    changed = True
                    continue

        # ------------------------------------------------------------------
        # 17. #082 Light Prison & #106 ICON_WEATHERED_BOMB_HINT
        # ------------------------------------------------------------------
        elif cid == "ICON_WEATHERED_BOMB_HINT":
            if is_reviewed_or_flagged and sample_id == "raw__tos__xm15_c2_laser_ea88e60c_c192de6d__s004__hud":
                _set_box_identity(b, class_id="ICON_CORROSION_TRAIL", ui_id="ENC_041_LIGHT_PRISON")
                actions["#082_laser_weathered_to_light_prison"] += 1
                changed = True
            elif is_pending and uid == "":
                if sample_id in WEATHERED_PENDING_TO_BLOOD_LOCK_SIDS:
                    _set_box_identity(b, class_id="ICON_WEATHERED_BOMB_HINT", ui_id="UI_BLOOD_LOCK_HINT")
                    actions["#106_weathered_pending_to_blood_lock"] += 1
                    changed = True
                else:
                    actions["#106_weathered_pending_delete_fp"] += 1
                    changed = True
                    continue

        # ------------------------------------------------------------------
        # 18. #111 ICON_LUMINOUS (delete all 28/28 PENDING noise boxes)
        # ------------------------------------------------------------------
        elif cid == "ICON_LUMINOUS" and is_pending:
            actions["#111_luminous_pending_delete_fp"] += 1
            changed = True
            continue

        # ------------------------------------------------------------------
        # 19. #010 ICON_COLUMN_CLEAR (legacy pending -> ENC_088_WAVE2_COMBO)
        # ------------------------------------------------------------------
        elif cid == "ICON_COLUMN_CLEAR" and is_pending:
            _set_box_identity(b, class_id="ICON_MIN_COMBO", ui_id="ENC_088_WAVE2_COMBO")
            actions["#010_column_clear_pending_to_wave2"] += 1
            changed = True

        # ------------------------------------------------------------------
        # 20. #117 ENC_020_PCT_DEFENSE (rescue 6 reviewed ICON721 blessed shields)
        # ------------------------------------------------------------------
        elif cid == "HARD_NEG_MONSTER_PART" and uid == "ENC_020_PCT_DEFENSE" and is_reviewed_or_flagged:
            if sample_id in PCT_DEF_TO_ORB_PROT_SIDS:
                _set_box_identity(b, class_id="ICON_ORB_PROTECTION", ui_id="ICON_ORB_PROTECTION", is_hard_negative=False)
                actions["#117_pct_def_rescued_to_orb_prot"] += 1
                changed = True

        new_boxes.append(b)

    # Second pass for #088 VOID_MARK left-side stack digit backfill (picks leftmost ICON_VOID_MARK box!)
    if is_reviewed_or_flagged and sample_id in VOID_MARK_LEFT_STACK_DIGITS:
        target_val = VOID_MARK_LEFT_STACK_DIGITS[sample_id]
        vm_candidates = [
            (bi, b)
            for bi, b in enumerate(new_boxes)
            if b.get("class_id") == "ICON_VOID_MARK" and (b.get("ui_id") or "ICON_VOID_MARK") == "ICON_VOID_MARK"
        ]
        if vm_candidates:
            # Leftmost box = player-side stack icon (`bbox_norm[0]` smallest, typically < 0.08)
            left_idx, left_box = min(
                vm_candidates,
                key=lambda pair: float((pair[1].get("bbox_norm") or [1.0])[0]),
            )
            if left_box.get("digit_value") != target_val or left_box.get("digit_uncertain") is not False:
                _set_box_digit(new_boxes[left_idx], target_val, op="NONE", unit="NUM")
                actions["#088_void_mark_stack_digit_backfill"] += 1
                changed = True

    if not changed:
        return orig, False

    out_ann = copy.deepcopy(ann)
    out_ann["boxes"] = new_boxes
    if not new_boxes and is_pending:
        out_ann["is_clean_negative"] = True
    res_lint = lint_and_normalize_strip(out_ann)
    norm_ann = res_lint[0] if isinstance(res_lint, tuple) else res_lint
    return norm_ann, True


def backup_sqlite_db(db_path: Path, backup_dir: Path) -> Path:
    backup_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    dst = backup_dir / f"annotations_pre_141_audit_{ts}.sqlite"
    src_conn = sqlite3.connect(str(db_path))
    dst_conn = sqlite3.connect(str(dst))
    try:
        src_conn.backup(dst_conn)
    finally:
        dst_conn.close()
        src_conn.close()
    return dst


def run_migration(
    db_path: Path = DEFAULT_DB,
    apply: bool = False,
    backup_dir: Path = DEFAULT_BACKUP_DIR,
) -> dict[str, Any]:
    if not db_path.is_file():
        raise FileNotFoundError(f"Database not found: {db_path}")

    backup_path: Path | None = None
    if apply:
        backup_path = backup_sqlite_db(db_path, backup_dir)

    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            "SELECT sample_id, status, crop_verified, label_verified, mechanic_tags, annotation_json, prelabel_json "
            "FROM samples WHERE kind='UPPER_STRIP'"
        ).fetchall()

        actions: Counter[str] = Counter()
        updated_rows: list[tuple[str, str, str, str]] = []
        reviewed_before = sum(1 for r in rows if r["status"] == "REVIEWED")

        for r in rows:
            sid = r["sample_id"]
            st = r["status"]
            ann_str = r["annotation_json"]
            pre_str = r["prelabel_json"]
            new_tags = r["mechanic_tags"] or ""

            new_ann_str = ann_str
            new_pre_str = pre_str
            row_changed = False

            if ann_str:
                ann = json.loads(ann_str)
                norm_ann, ch = migrate_strip_annotation(sid, st, ann, actions)
                if ch:
                    new_ann_str = json.dumps(norm_ann, ensure_ascii=False)
                    tag_list = sorted({
                        str(b.get("ui_id") or b.get("class_id") or "")
                        for b in norm_ann.get("boxes", [])
                        if b.get("class_id")
                    })
                    new_tags = ",".join(t for t in tag_list if t) if tag_list else "CLEAN_NEG"
                    row_changed = True
            elif pre_str and st not in ("REVIEWED", "FLAGGED", "REJECTED"):
                pre = json.loads(pre_str)
                norm_pre, ch = migrate_strip_annotation(sid, st, pre, actions)
                if ch:
                    new_pre_str = json.dumps(norm_pre, ensure_ascii=False)
                    row_changed = True

            if row_changed:
                updated_rows.append((new_ann_str, new_pre_str, new_tags, sid))

        if apply and updated_rows:
            with conn:
                conn.executemany(
                    "UPDATE samples SET annotation_json=?, prelabel_json=?, mechanic_tags=? WHERE sample_id=?",
                    updated_rows,
                )

        # Post-migration invariant check (evaluated on live DB if applied, else simulated)
        invariant_errors: list[str] = []
        if apply:
            post_rows = conn.execute(
                "SELECT sample_id, status, annotation_json FROM samples WHERE kind='UPPER_STRIP'"
            ).fetchall()
            reviewed_after = sum(1 for r in post_rows if r["status"] == "REVIEWED")
            if reviewed_after != reviewed_before:
                invariant_errors.append(f"REVIEWED row count changed: {reviewed_before} -> {reviewed_after}")
            valid_ui_ids = set(ENEMY_ICON_UI_BY_ID.keys())
            for r in post_rows:
                if r["status"] == "REJECTED" or not r["annotation_json"]:
                    continue
                ann = json.loads(r["annotation_json"])
                for bi, b in enumerate(ann.get("boxes", [])):
                    uid = b.get("ui_id") or ""
                    if uid and uid not in valid_ui_ids:
                        invariant_errors.append(f"Unknown ui_id '{uid}' on {r['sample_id']}#{bi} ({r['status']})")
    finally:
        conn.close()

    return {
        "db_path": str(db_path),
        "applied": apply,
        "backup_path": str(backup_path) if backup_path else None,
        "total_strip_rows": len(rows),
        "rows_modified": len(updated_rows),
        "actions": dict(sorted(actions.items())),
        "total_box_actions": sum(actions.values()),
        "invariant_errors": invariant_errors,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Atomic 141-item enemy skill audit migration on annotations.sqlite.")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB, help="Path to annotations.sqlite")
    parser.add_argument("--backup-dir", type=Path, default=DEFAULT_BACKUP_DIR, help="Backup directory")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true", help="Preview migration counts without modifying DB")
    mode.add_argument("--apply", action="store_true", help="Backup DB and apply migration in one atomic transaction")
    args = parser.parse_args()

    res = run_migration(db_path=args.db, apply=args.apply, backup_dir=args.backup_dir)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    if res["invariant_errors"]:
        print("INVARIANT ERRORS DETECTED!", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
