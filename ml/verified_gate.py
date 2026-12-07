"""
Hard Verified-Only Dataset Gate (`ml/verified_gate.py`)
=======================================================
Enforces the mandatory AutoDora-NEXT training policy:
  - Every future model training run MUST consume human-verified crops (`crop_verified == 1`)
    AND human-verified labels (`label_verified == 1`, `status == 'REVIEWED'`) exported with a
    valid `verified_export_certificate.json`.
  - Unverified pseudo-labeled or raw auto-extracted datasets are strictly blocked by default.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

CERT_FILENAME = "verified_export_certificate.json"
EXPECTED_CERT_TYPE = "AUTODORA_VERIFIED_TRAINING_DATASET_V4"


class VerifiedDatasetGateError(RuntimeError):
    """Raised when a training script is invoked on a dataset lacking dual-lock human verification."""


def add_verified_gate_cli_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--allow-unverified",
        action="store_true",
        default=False,
        help=(
            "EMERGENCY / LEGACY DEBUG ONLY: bypass the mandatory crop_verified + label_verified "
            "dataset certificate gate. Forbidden for production model promotion."
        ),
    )


def verify_dataset_certificate(
    dataset_dir: Path,
    *,
    game: str | None = None,
    required_kind: str | None = None,
) -> dict[str, Any]:
    ds_dir = Path(dataset_dir)
    cert_path = ds_dir / CERT_FILENAME
    if not cert_path.is_file():
        raise VerifiedDatasetGateError(
            f"[VERIFIED-GATE BLOCKED] Missing '{CERT_FILENAME}' in dataset directory: {ds_dir}\n"
            "Per AGENTS.md policy, training on unverified / pseudo-labeled media is strictly forbidden.\n"
            "Required workflow:\n"
            "  1) Launch workbench: powershell -ExecutionPolicy Bypass -File ml\\start-annotator.ps1 -OpenBrowser\n"
            "  2) Complete Stage 1 crop & stability QA (⓪) and Stage 2 label annotation (①/③)\n"
            "  3) Export verified dataset: ml\\.venv\\Scripts\\python.exe -m ml.tools.v3_annotator export-v4 --out ml/datasets/verified_v4\n"
            "  4) Pass --data-dir ml/datasets/verified_v4 to the trainer."
        )

    try:
        cert = json.loads(cert_path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise VerifiedDatasetGateError(
            f"[VERIFIED-GATE BLOCKED] Corrupted certificate JSON at {cert_path}: {exc}"
        ) from exc

    if cert.get("certificate_type") != EXPECTED_CERT_TYPE:
        raise VerifiedDatasetGateError(
            f"[VERIFIED-GATE BLOCKED] Invalid certificate_type={cert.get('certificate_type')!r} in {cert_path}"
        )
    if (
        cert.get("verified_only") is not True
        or cert.get("crop_verified_required") is not True
        or cert.get("label_verified_required") is not True
    ):
        raise VerifiedDatasetGateError(
            f"[VERIFIED-GATE BLOCKED] Certificate at {cert_path} does not enforce dual-lock verification."
        )
    if int(cert.get("unverified_samples_included", 1)) != 0:
        raise VerifiedDatasetGateError(
            f"[VERIFIED-GATE BLOCKED] Certificate reports unverified_samples_included="
            f"{cert.get('unverified_samples_included')} (must be 0)."
        )
    if int(cert.get("total_verified_samples", 0)) <= 0:
        raise VerifiedDatasetGateError(
            f"[VERIFIED-GATE BLOCKED] Certificate at {cert_path} has total_verified_samples=0. "
            "Please review and save samples in the Workbench before exporting."
        )
    if not str(cert.get("certificate_sha256", "")).strip():
        raise VerifiedDatasetGateError(
            f"[VERIFIED-GATE BLOCKED] Certificate at {cert_path} is missing certificate_sha256."
        )

    if game and required_kind:
        key = f"{game}:{required_kind}"
        cnt = int((cert.get("verified_counts_by_game_and_kind") or {}).get(key, 0))
        if cnt <= 0:
            raise VerifiedDatasetGateError(
                f"[VERIFIED-GATE BLOCKED] Certificate at {cert_path} contains 0 verified samples for '{key}'."
            )

    return cert


def require_verified_dataset_gate(
    dataset_dir: Path,
    *,
    game: str,
    required_kind: str,
    allow_unverified: bool = False,
) -> dict[str, Any]:
    if allow_unverified:
        return {
            "verified_only": False,
            "bypassed_gate": True,
            "dataset_dir": str(dataset_dir),
        }
    return verify_dataset_certificate(dataset_dir, game=game, required_kind=required_kind)
