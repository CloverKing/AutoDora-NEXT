"""
Cumulative Per-Game Supplement Loader with Automatic Total Share Cap (<= 15%)
=============================================================================

Ensures every historical real-device bugfix supplement stays permanently active in
future training rounds while mathematically capping the combined effective training
weight of ALL supplements to `<= max_supplement_share` (default 15%), preventing new
supplements from ever overwhelming the full-spectrum historical training distribution.

Strictly isolated directory layout (all gitignored under `ml/datasets/`):
  - TOS (`tos`):
      `ml/datasets/phase4_v3/supplements/<pack_id>/`
        - `boards_6x5*.npz` / `boards_6x8*.npz`    (#1 BoardMasterGridNetV3-XL)
        - `badge_micro*_train.npz` / `*_val.npz`   (#2 BadgeMicroNet-XL)
        - `enemy_icon*/strips*.json` + `sprites/`  (#3 EnemyIconNetV3-XL)
      (Also auto-discovers legacy `ml/datasets/phase4_v3/supplement_*` packs!)
  - P&D 0 (`pad0`):
      `ml/datasets/pad0_v1/supplements/<pack_id>/`
        - `boards_6x5*.npz`                        (Pad0BoardNetV1)
  - Classic P&D (`pad_classic`):
      `ml/datasets/pad_classic_v1/supplements/<pack_id>/`
        - `boards_6x5*.npz`                        (PadClassicBoardNetV1)
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[1]

DEFAULT_MAX_SUPPLEMENT_SHARE = 0.15

GAME_DATASET_DIRS: dict[str, Path] = {
    "tos": REPO_ROOT / "ml" / "datasets" / "phase4_v3",
    "pad0": REPO_ROOT / "ml" / "datasets" / "pad0_v1",
    "pad_classic": REPO_ROOT / "ml" / "datasets" / "pad_classic_v1",
}


@dataclass(frozen=True)
class SupplementWeightCapResult:
    weights: np.ndarray
    base_weight_sum: float
    raw_supp_weight_sum: float
    capped_supp_weight_sum: float
    raw_share: float
    capped_share: float
    scale_factor: float
    was_capped: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "base_weight_sum": round(self.base_weight_sum, 4),
            "raw_supp_weight_sum": round(self.raw_supp_weight_sum, 4),
            "capped_supp_weight_sum": round(self.capped_supp_weight_sum, 4),
            "raw_share": round(self.raw_share, 4),
            "capped_share": round(self.capped_share, 4),
            "scale_factor": round(self.scale_factor, 6),
            "was_capped": self.was_capped,
        }


def cap_supplement_weights(
    base_weights: np.ndarray,
    supp_weights: np.ndarray,
    max_share: float = DEFAULT_MAX_SUPPLEMENT_SHARE,
) -> SupplementWeightCapResult:
    """
    Scales `supp_weights` uniformly when their combined share of total effective weight
    exceeds `max_share` (default 0.15), preserving relative weights across historical packs.
    """
    if not (0.0 < max_share < 1.0):
        raise ValueError(f"max_share must lie in (0, 1), got {max_share}")

    base_sum = float(np.asarray(base_weights, dtype=np.float64).sum())
    sw = np.asarray(supp_weights, dtype=np.float64).copy()
    raw_sum = float(sw.sum())

    if len(sw) == 0 or raw_sum <= 0.0:
        return SupplementWeightCapResult(
            weights=sw.astype(np.float32),
            base_weight_sum=base_sum,
            raw_supp_weight_sum=0.0,
            capped_supp_weight_sum=0.0,
            raw_share=0.0,
            capped_share=0.0,
            scale_factor=1.0,
            was_capped=False,
        )

    if base_sum <= 0.0:
        return SupplementWeightCapResult(
            weights=sw.astype(np.float32),
            base_weight_sum=0.0,
            raw_supp_weight_sum=raw_sum,
            capped_supp_weight_sum=raw_sum,
            raw_share=1.0,
            capped_share=1.0,
            scale_factor=1.0,
            was_capped=False,
        )

    raw_share = raw_sum / (base_sum + raw_sum)
    if raw_share <= max_share:
        return SupplementWeightCapResult(
            weights=sw.astype(np.float32),
            base_weight_sum=base_sum,
            raw_supp_weight_sum=raw_sum,
            capped_supp_weight_sum=raw_sum,
            raw_share=raw_share,
            capped_share=raw_share,
            scale_factor=1.0,
            was_capped=False,
        )

    target_supp_sum = (max_share / (1.0 - max_share)) * base_sum
    scale = target_supp_sum / raw_sum
    sw *= scale
    capped_sum = float(sw.sum())
    capped_share = capped_sum / (base_sum + capped_sum)
    return SupplementWeightCapResult(
        weights=sw.astype(np.float32),
        base_weight_sum=base_sum,
        raw_supp_weight_sum=raw_sum,
        capped_supp_weight_sum=capped_sum,
        raw_share=raw_share,
        capped_share=capped_share,
        scale_factor=scale,
        was_capped=True,
    )


def discover_supplement_pack_dirs(data_dir: Path) -> list[Path]:
    """
    Returns all supplement pack directories under `<data_dir>/supplements/*/` in sorted
    chronological order, plus any legacy `<data_dir>/supplement_*` directories that have
    not already been migrated (deduplicated by canonical pack suffix so migrating a pack
    never double-counts it!).
    """
    packs_by_key: dict[str, Path] = {}
    supps_root = data_dir / "supplements"
    if supps_root.is_dir():
        for child in sorted(supps_root.iterdir()):
            if child.is_dir() and not child.name.startswith("."):
                packs_by_key[child.name] = child

    if data_dir.is_dir():
        for child in sorted(data_dir.glob("supplement_*")):
            if not child.is_dir():
                continue
            suffix = child.name[len("supplement_") :]
            if suffix not in packs_by_key and child.name not in packs_by_key:
                packs_by_key[suffix or child.name] = child

    return [packs_by_key[k] for k in sorted(packs_by_key.keys())]


def load_cumulative_tos_board_supplements(
    data_dir: Path,
    base_weights: np.ndarray,
    rows: int = 5,
    cols: int = 6,
    default_extra_weight: float = 2.0,
    real_domain_boost: float = 1.0,
    max_share: float = DEFAULT_MAX_SUPPLEMENT_SHARE,
) -> tuple[dict[str, np.ndarray] | None, dict[str, Any]]:
    """Loads ALL TOS board supplement `.npz` packs for `(cols x rows)` and caps combined share."""
    pattern = f"boards_{cols}x{rows}*.npz"
    pack_dirs = discover_supplement_pack_dirs(data_dir)
    fa_l, fb_l, tg_l, mk_l, wt_l = [], [], [], [], []
    loaded_files: list[str] = []

    for pdir in pack_dirs:
        for npz in sorted(pdir.glob(pattern)):
            with np.load(npz, allow_pickle=False) as ed:
                if "frame_a" not in ed or len(ed["frame_a"]) == 0:
                    continue
                n = len(ed["frame_a"])
                fa_l.append(ed["frame_a"])
                fb_l.append(ed["frame_b"])
                tg_l.append(ed["targets"].astype(np.float32))
                mk_l.append(ed["masks"].astype(np.float32))
                if "weights" in ed:
                    ew = ed["weights"].astype(np.float32) * float(real_domain_boost)
                else:
                    ew = np.full((n,), float(default_extra_weight) * float(real_domain_boost), dtype=np.float32)
                wt_l.append(ew)
                loaded_files.append(f"{pdir.name}/{npz.name} ({n})")

    if not fa_l:
        return None, {
            "packs_loaded": [],
            "total_supp_samples": 0,
            "cap_info": cap_supplement_weights(base_weights, np.zeros((0,), dtype=np.float32), max_share).to_dict(),
        }

    raw_w = np.concatenate(wt_l, axis=0)
    cap = cap_supplement_weights(base_weights, raw_w, max_share=max_share)
    bundle = {
        "frame_a": np.concatenate(fa_l, axis=0),
        "frame_b": np.concatenate(fb_l, axis=0),
        "targets": np.concatenate(tg_l, axis=0),
        "masks": np.concatenate(mk_l, axis=0),
        "weights": cap.weights,
        "is_real": np.ones((len(cap.weights),), dtype=bool),
    }
    audit = {
        "packs_loaded": loaded_files,
        "total_supp_samples": int(len(cap.weights)),
        "cap_info": cap.to_dict(),
    }
    return bundle, audit


def load_cumulative_badge_micro_supplements(
    data_dir: Path,
    split: str,
    base_count: int,
    max_share: float = DEFAULT_MAX_SUPPLEMENT_SHARE,
) -> tuple[dict[str, np.ndarray] | None, dict[str, Any]]:
    """
    Loads ALL TOS BadgeMicro supplement `.npz` packs for `split` (`train` or `val`).
    For `train`, computes sample weights capped to `<= max_share` of total training weight.
    """
    assert split in ("train", "val")
    pattern = f"badge_micro*_{split}.npz"
    pack_dirs = discover_supplement_pack_dirs(data_dir)
    keys = ("images", "race_idx", "mark_idx", "traffic_idx", "mono_elem_idx", "is_question", "is_blessed", "is_music")
    cols_buf: dict[str, list[np.ndarray]] = {k: [] for k in keys}
    loaded_files: list[str] = []

    for pdir in pack_dirs:
        for npz in sorted(pdir.glob(pattern)):
            with np.load(npz, allow_pickle=False) as sd:
                img_key = "images" if "images" in sd else ("patches" if "patches" in sd else None)
                if img_key is None or len(sd[img_key]) == 0:
                    continue
                n = len(sd[img_key])
                cols_buf["images"].append(sd[img_key])
                for k in keys[1:]:
                    cols_buf[k].append(sd[k])
                loaded_files.append(f"{pdir.name}/{npz.name} ({n})")

    if not cols_buf["images"]:
        return None, {
            "packs_loaded": [],
            "total_supp_samples": 0,
            "cap_info": cap_supplement_weights(
                np.ones((base_count,), dtype=np.float32),
                np.zeros((0,), dtype=np.float32),
                max_share,
            ).to_dict(),
        }

    bundle = {k: np.concatenate(cols_buf[k], axis=0) for k in keys}
    n_supp = len(bundle["images"])
    base_w = np.ones((max(0, base_count),), dtype=np.float32)
    supp_w = np.ones((n_supp,), dtype=np.float32)
    cap = cap_supplement_weights(base_w, supp_w, max_share=max_share)
    bundle["sample_weights"] = cap.weights
    audit = {
        "packs_loaded": loaded_files,
        "total_supp_samples": int(n_supp),
        "cap_info": cap.to_dict(),
    }
    return bundle, audit


def load_cumulative_enemy_icon_supplements(
    data_dir: Path,
    base_train_count: int,
    max_share: float = DEFAULT_MAX_SUPPLEMENT_SHARE,
    max_repeat_per_strip: int = 12,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    """
    Loads ALL TOS EnemyIcon supplement packs (`enemy_icon*/strips*.json` and optional
    `sprites.json` / `real_orb_protection_icon.png`).
    Automatically caps total repeated supplement training strips so their share of
    `(base_train_count + supp_train_copies)` never exceeds `max_share` (default 15%).
    """
    pack_dirs = discover_supplement_pack_dirs(data_dir)
    raw_train_recs: list[dict[str, Any]] = []
    val_neg_recs: list[dict[str, Any]] = []
    extra_sprites: list[dict[str, Any]] = []
    loaded_packs: list[str] = []

    for pdir in pack_dirs:
        ei_dirs = sorted(d for d in pdir.glob("enemy_icon*") if d.is_dir())
        for ei_dir in ei_dirs:
            pack_strips = 0
            for sj in sorted(ei_dir.glob("strips*.json")):
                recs = json.loads(sj.read_text(encoding="utf-8"))
                for sr in recs:
                    if sr.get("split", "train") == "train":
                        raw_train_recs.append(sr)
                        pack_strips += 1
                    if sr.get("is_clean_negative"):
                        val_neg_recs.append({**sr, "split": "val"})

            # Legacy single-sprite file conventions + extensible sprites_manifest.json
            for legacy_name in ("real_cyan_orb_protection.png", "real_orb_protection_icon.png"):
                legacy_prot = ei_dir / legacy_name
                if legacy_prot.is_file():
                    extra_sprites.append(
                        {
                            "path": str(legacy_prot),
                            "class_id": "ICON_ORB_PROTECTION",
                            "elem_mask": [0, 0, 0, 0, 0, 0],
                            "is_strict": False,
                            "is_enchanted": False,
                            "has_digit": False,
                        }
                    )
            sp_manifest = ei_dir / "sprites_manifest.json"
            if sp_manifest.is_file():
                for sp in json.loads(sp_manifest.read_text(encoding="utf-8")):
                    sp_path = Path(sp["path"])
                    if not sp_path.is_absolute():
                        sp_path = ei_dir / sp_path
                    if sp_path.is_file():
                        extra_sprites.append({**sp, "path": str(sp_path)})
            if pack_strips > 0 or extra_sprites:
                loaded_packs.append(f"{pdir.name}/{ei_dir.name} ({pack_strips} strips)")

    n_unique = len(raw_train_recs)
    if n_unique == 0:
        return [], val_neg_recs, extra_sprites, {
            "packs_loaded": loaded_packs,
            "unique_train_strips": 0,
            "repeated_train_strips": 0,
            "repeat_factor": 0,
            "effective_share": 0.0,
            "was_capped": False,
        }

    # Compute repeat factor so repeated_count / (base_train_count + repeated_count) <= max_share
    max_allowed_copies = int(np.floor((max_share / (1.0 - max_share)) * max(1, base_train_count)))
    desired_copies = n_unique * max_repeat_per_strip
    if desired_copies <= max_allowed_copies:
        repeat_factor = max_repeat_per_strip
        repeated_recs = [sr for sr in raw_train_recs for _ in range(repeat_factor)]
        was_capped = False
    else:
        repeat_factor = max(1, max_allowed_copies // n_unique)
        repeated_recs = [sr for sr in raw_train_recs for _ in range(repeat_factor)]
        if len(repeated_recs) > max_allowed_copies > 0:
            repeated_recs = repeated_recs[:max_allowed_copies]
        was_capped = True

    eff_share = len(repeated_recs) / max(1, base_train_count + len(repeated_recs))
    audit = {
        "packs_loaded": loaded_packs,
        "unique_train_strips": n_unique,
        "repeated_train_strips": len(repeated_recs),
        "repeat_factor": repeat_factor,
        "effective_share": round(eff_share, 4),
        "was_capped": was_capped,
        "val_neg_strips_added": len(val_neg_recs),
        "extra_sprites_loaded": len(extra_sprites),
    }
    return repeated_recs, val_neg_recs, extra_sprites, audit


def load_cumulative_pad_board_supplements(
    data_dir: Path,
    base_weights: np.ndarray,
    rows: int = 5,
    cols: int = 6,
    default_extra_weight: float = 3.0,
    max_share: float = DEFAULT_MAX_SUPPLEMENT_SHARE,
) -> tuple[dict[str, np.ndarray] | None, dict[str, Any]]:
    """
    Loads ALL P&D 0 or Classic P&D board supplement `.npz` packs under
    `<data_dir>/supplements/*/` matching `boards_{cols}x{rows}*.npz`, enforcing the
    `<= max_share` (default 15%) combined weight cap.
    """
    pattern = f"boards_{cols}x{rows}*.npz"
    pack_dirs = discover_supplement_pack_dirs(data_dir)
    ia_l, ib_l, tg_l, mk_l, wt_l, ir_l = [], [], [], [], [], []
    loaded_files: list[str] = []

    for pdir in pack_dirs:
        for npz in sorted(pdir.glob(pattern)):
            with np.load(npz, allow_pickle=False) as ed:
                key_a = "images_a" if "images_a" in ed else ("frame_a" if "frame_a" in ed else None)
                key_b = "images_b" if "images_b" in ed else ("frame_b" if "frame_b" in ed else None)
                if key_a is None or key_b is None or len(ed[key_a]) == 0:
                    continue
                n = len(ed[key_a])
                ia_l.append(ed[key_a])
                ib_l.append(ed[key_b])
                tg_l.append(ed["targets"].astype(np.float32))
                mk_l.append(ed["masks"].astype(np.float32))
                if "weights" in ed:
                    ew = ed["weights"].astype(np.float32)
                else:
                    ew = np.full((n,), float(default_extra_weight), dtype=np.float32)
                wt_l.append(ew)
                if "is_real" in ed:
                    ir_l.append(ed["is_real"].astype(np.uint8))
                else:
                    ir_l.append(np.ones((n,), dtype=np.uint8))
                loaded_files.append(f"{pdir.name}/{npz.name} ({n})")

    if not ia_l:
        return None, {
            "packs_loaded": [],
            "total_supp_samples": 0,
            "cap_info": cap_supplement_weights(base_weights, np.zeros((0,), dtype=np.float32), max_share).to_dict(),
        }

    raw_w = np.concatenate(wt_l, axis=0)
    cap = cap_supplement_weights(base_weights, raw_w, max_share=max_share)
    bundle = {
        "images_a": np.concatenate(ia_l, axis=0),
        "images_b": np.concatenate(ib_l, axis=0),
        "targets": np.concatenate(tg_l, axis=0),
        "masks": np.concatenate(mk_l, axis=0),
        "weights": cap.weights,
        "is_real": np.concatenate(ir_l, axis=0),
    }
    audit = {
        "packs_loaded": loaded_files,
        "total_supp_samples": int(len(cap.weights)),
        "cap_info": cap.to_dict(),
    }
    return bundle, audit
