"""
AutoDora-NEXT Unified Two-Level Multi-LoRA Engine (`ml/lora.py`)
================================================================
Shared across ALL 3 games (`tos`, `pad0`, `pad_classic`) and ALL self-trained PyTorch -> ONNX
vision models (`BoardMaster`, `BadgeMicro`, `EnemyIcon`, `Pad0Board`, `PadClassicBoard`).

Two-Level Organization:
  - Level 1 (Per-Model Isolation): `ml/loras/<model_key>/`
  - Level 2 (Per-Model Multi-Topic Adapters): `lora_<topic>.pt` (1~3 MB each) + `merge_recipe.json`

Key Engineering Guarantees:
  1. Strict Frozen Base Integrity: Base checkpoint weights are locked (`requires_grad=False`)
     and fingerprinted via deterministic SHA-256 over sorted parameter tensors. Loading or
     merging an adapter onto a mismatched base raises `ValueError` unless explicitly bypassed.
  2. Frozen BatchNorm Protection (`set_lora_train_mode`): During LoRA fine-tuning on small
     real-device supplements, base `BatchNorm2d`/`BatchNorm1d` layers remain in `.eval()` mode
     so running mean/variance statistics of the frozen base are NEVER corrupted by narrow batches.
  3. Broad Architecture Coverage: Supports BOTH `nn.Linear` (Transformer QKV/Proj/MLP & heads)
     AND `1x1 nn.Conv2d` (`groups=1`, MBConv pointwise projections, BiFPN, and detection heads).
  4. Multi-Adapter Fusion (`weighted` & canonical `ties` merge): Supports heterogeneous ranks
     (`r=4 + r=8 + r=16`), per-adapter scalar weights, and TIES-Merging (Trim -> Elect Sign ->
     Disjoint Mean) to minimize destructive interference when combining multiple topic LoRAs.
  5. Zero-Overhead ONNX Export (`merge_and_unload`): Folds merged LoRA deltas back into vanilla
     `nn.Linear` / `nn.Conv2d` weights prior to `torch.onnx.export` -> ZERO extra ONNX ops,
     ZERO runtime latency/memory overhead, ZERO Android Kotlin code changes!
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
from typing import Any, Callable, Iterable

import torch
import torch.nn as nn
import torch.nn.functional as F

LORA_FORMAT_VERSION = "autodora_lora_v1"
BASE_FORMAT_VERSION = "autodora_frozen_base_v1"

REPO_ROOT = Path(__file__).resolve().parents[1]
BASE_CHECKPOINTS_DIR = REPO_ROOT / "ml" / "base_checkpoints"
LORAS_ROOT_DIR = REPO_ROOT / "ml" / "loras"


@dataclass
class LoRAInjectionReport:
    injected_layers: list[str]
    linear_count: int
    conv1x1_count: int
    total_params: int
    trainable_params: int
    trainable_ratio: float
    rank: int
    alpha: float


class LoRALinear(nn.Module):
    """Drop-in Low-Rank Adaptation wrapper for `nn.Linear`."""

    def __init__(
        self,
        base: nn.Linear,
        rank: int = 8,
        alpha: float = 16.0,
        dropout: float = 0.05,
    ) -> None:
        super().__init__()
        if not isinstance(base, nn.Linear):
            raise TypeError(f"Expected nn.Linear, got {type(base)}")
        self.base = base
        self.in_features = base.in_features
        self.out_features = base.out_features
        self.rank = max(1, min(int(rank), self.in_features, self.out_features))
        self.alpha = float(alpha)
        self.scaling = self.alpha / float(self.rank)
        self.lora_dropout = nn.Dropout(p=float(dropout)) if dropout > 0.0 else nn.Identity()

        device = base.weight.device
        dtype = base.weight.dtype
        self.lora_A = nn.Parameter(torch.empty((self.rank, self.in_features), device=device, dtype=dtype))
        self.lora_B = nn.Parameter(torch.zeros((self.out_features, self.rank), device=device, dtype=dtype))
        nn.init.kaiming_uniform_(self.lora_A, a=math.sqrt(5))

        for p in self.base.parameters():
            p.requires_grad = False

    def delta_weight(self) -> torch.Tensor:
        return (self.lora_B @ self.lora_A) * self.scaling

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        out = self.base(x)
        lora_x = self.lora_dropout(x)
        delta = F.linear(F.linear(lora_x, self.lora_A), self.lora_B) * self.scaling
        return out + delta

    def merge_to_base(self) -> nn.Linear:
        merged = nn.Linear(
            self.in_features,
            self.out_features,
            bias=self.base.bias is not None,
            device=self.base.weight.device,
            dtype=self.base.weight.dtype,
        )
        with torch.no_grad():
            merged.weight.copy_(self.base.weight + self.delta_weight().to(self.base.weight.dtype))
            if self.base.bias is not None and merged.bias is not None:
                merged.bias.copy_(self.base.bias)
        return merged


class LoRAConv1x1(nn.Module):
    """Drop-in Low-Rank Adaptation wrapper for pointwise `1x1` `nn.Conv2d` (`groups == 1`)."""

    def __init__(
        self,
        base: nn.Conv2d,
        rank: int = 8,
        alpha: float = 16.0,
        dropout: float = 0.05,
    ) -> None:
        super().__init__()
        if not isinstance(base, nn.Conv2d) or base.kernel_size != (1, 1) or base.groups != 1:
            raise TypeError(
                f"LoRAConv1x1 requires 1x1 Conv2d with groups=1, got "
                f"type={type(base)}, kernel={getattr(base, 'kernel_size', None)}, "
                f"groups={getattr(base, 'groups', None)}"
            )
        self.base = base
        self.in_channels = base.in_channels
        self.out_channels = base.out_channels
        self.rank = max(1, min(int(rank), self.in_channels, self.out_channels))
        self.alpha = float(alpha)
        self.scaling = self.alpha / float(self.rank)
        self.lora_dropout = nn.Dropout2d(p=float(dropout)) if dropout > 0.0 else nn.Identity()

        device = base.weight.device
        dtype = base.weight.dtype
        self.lora_A = nn.Parameter(torch.empty((self.rank, self.in_channels), device=device, dtype=dtype))
        self.lora_B = nn.Parameter(torch.zeros((self.out_channels, self.rank), device=device, dtype=dtype))
        nn.init.kaiming_uniform_(self.lora_A, a=math.sqrt(5))

        for p in self.base.parameters():
            p.requires_grad = False

    def delta_weight(self) -> torch.Tensor:
        return (self.lora_B @ self.lora_A).view(self.out_channels, self.in_channels, 1, 1) * self.scaling

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        out = self.base(x)
        lora_x = self.lora_dropout(x)
        w_a = self.lora_A.view(self.rank, self.in_channels, 1, 1)
        w_b = self.lora_B.view(self.out_channels, self.rank, 1, 1)
        h = F.conv2d(
            lora_x,
            w_a,
            bias=None,
            stride=self.base.stride,
            padding=self.base.padding,
            dilation=self.base.dilation,
            groups=1,
        )
        delta = F.conv2d(h, w_b, bias=None) * self.scaling
        return out + delta

    def merge_to_base(self) -> nn.Conv2d:
        merged = nn.Conv2d(
            self.in_channels,
            self.out_channels,
            kernel_size=1,
            stride=self.base.stride,
            padding=self.base.padding,
            dilation=self.base.dilation,
            groups=1,
            bias=self.base.bias is not None,
            padding_mode=self.base.padding_mode,
            device=self.base.weight.device,
            dtype=self.base.weight.dtype,
        )
        with torch.no_grad():
            merged.weight.copy_(self.base.weight + self.delta_weight().to(self.base.weight.dtype))
            if self.base.bias is not None and merged.bias is not None:
                merged.bias.copy_(self.base.bias)
        return merged


def compute_state_dict_sha256(state_dict: dict[str, torch.Tensor]) -> str:
    """Deterministic SHA-256 fingerprint over all tensors in a model state dict."""
    h = hashlib.sha256()
    for key in sorted(state_dict.keys()):
        val = state_dict[key]
        h.update(key.encode("utf-8"))
        h.update(b"\x00")
        if isinstance(val, torch.Tensor):
            t = val.detach().cpu().contiguous()
            h.update(str(tuple(t.shape)).encode("utf-8"))
            h.update(str(t.dtype).encode("utf-8"))
            h.update(t.numpy().tobytes())
        else:
            h.update(repr(val).encode("utf-8"))
        h.update(b"\n")
    return h.hexdigest()


def compute_file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def load_base_state_dict(base_ckpt_path: Path) -> tuple[dict[str, torch.Tensor], str, dict[str, Any]]:
    """Loads a frozen base checkpoint (or standard trainer checkpoint) and returns `(state_dict, sha256, meta)`."""
    raw = torch.load(base_ckpt_path, map_location="cpu", weights_only=False)
    if isinstance(raw, dict) and "model_state" in raw:
        state = raw["model_state"]
        stored_sha = raw.get("base_sha256")
        meta = {k: v for k, v in raw.items() if k != "model_state"}
    elif isinstance(raw, dict):
        state = raw
        stored_sha = None
        meta = {}
    else:
        raise ValueError(f"Unsupported checkpoint payload in {base_ckpt_path}: {type(raw)}")

    actual_sha = compute_state_dict_sha256(state)
    if stored_sha and stored_sha != actual_sha:
        raise ValueError(
            f"Frozen base checkpoint integrity failure for {base_ckpt_path}: "
            f"stored sha256={stored_sha[:12]} != actual={actual_sha[:12]}"
        )
    return state, actual_sha, meta


def save_frozen_base_checkpoint(
    out_path: Path,
    model_key: str,
    game: str,
    arch: str,
    model_state: dict[str, torch.Tensor],
    extra_meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Saves an immutable SHA-256 locked base checkpoint for LoRA training & merging."""
    clean_state = {k: v.detach().cpu().clone() if isinstance(v, torch.Tensor) else v for k, v in model_state.items()}
    base_sha = compute_state_dict_sha256(clean_state)
    payload: dict[str, Any] = {
        "format": BASE_FORMAT_VERSION,
        "model_key": model_key,
        "game": game,
        "arch": arch,
        "base_sha256": base_sha,
        "frozen_at": datetime.now(timezone.utc).isoformat(),
        "num_tensors": len(clean_state),
        "total_params": int(sum(t.numel() for t in clean_state.values() if isinstance(t, torch.Tensor))),
        "model_state": clean_state,
    }
    if extra_meta:
        payload["extra_meta"] = extra_meta
    out_path.parent.mkdir(parents=True, exist_ok=True)
    torch.save(payload, out_path)
    return {k: v for k, v in payload.items() if k != "model_state"}


def _set_submodule(root: nn.Module, dotted_name: str, new_module: nn.Module) -> None:
    parts = dotted_name.split(".")
    parent = root
    for p in parts[:-1]:
        parent = getattr(parent, p)
    setattr(parent, parts[-1], new_module)


def inject_lora(
    model: nn.Module,
    rank: int = 8,
    alpha: float = 16.0,
    dropout: float = 0.05,
    include_linear: bool = True,
    include_conv1x1: bool = True,
    target_filter: Callable[[str, nn.Module], bool] | None = None,
    exclude_filter: Callable[[str, nn.Module], bool] | None = None,
    freeze_base: bool = True,
) -> LoRAInjectionReport:
    """
    Replaces eligible `nn.Linear` and `1x1 nn.Conv2d (groups=1)` submodules in-place with
    `LoRALinear` / `LoRAConv1x1` and freezes all non-LoRA parameters.
    """
    if freeze_base:
        for p in model.parameters():
            p.requires_grad = False

    targets: list[tuple[str, nn.Module]] = []
    for name, mod in list(model.named_modules()):
        if not name:
            continue
        if isinstance(mod, (LoRALinear, LoRAConv1x1)):
            continue
        eligible = (include_linear and isinstance(mod, nn.Linear)) or (
            include_conv1x1
            and isinstance(mod, nn.Conv2d)
            and mod.kernel_size == (1, 1)
            and mod.groups == 1
        )
        if not eligible:
            continue
        if target_filter is not None and not target_filter(name, mod):
            continue
        if exclude_filter is not None and exclude_filter(name, mod):
            continue
        targets.append((name, mod))

    injected_names: list[str] = []
    linear_cnt = 0
    conv_cnt = 0
    for name, mod in targets:
        if isinstance(mod, nn.Linear):
            wrapped: nn.Module = LoRALinear(mod, rank=rank, alpha=alpha, dropout=dropout)
            linear_cnt += 1
        else:
            assert isinstance(mod, nn.Conv2d)
            wrapped = LoRAConv1x1(mod, rank=rank, alpha=alpha, dropout=dropout)
            conv_cnt += 1
        _set_submodule(model, name, wrapped)
        injected_names.append(name)

    total_params = sum(p.numel() for p in model.parameters())
    trainable_params = sum(p.numel() for p in model.parameters() if p.requires_grad)
    ratio = float(trainable_params) / float(max(1, total_params))
    return LoRAInjectionReport(
        injected_layers=injected_names,
        linear_count=linear_cnt,
        conv1x1_count=conv_cnt,
        total_params=total_params,
        trainable_params=trainable_params,
        trainable_ratio=round(ratio, 6),
        rank=int(rank),
        alpha=float(alpha),
    )


def lora_parameters(model: nn.Module) -> list[nn.Parameter]:
    """Returns only trainable LoRA parameters (`lora_A`, `lora_B`)."""
    params: list[nn.Parameter] = []
    for mod in model.modules():
        if isinstance(mod, (LoRALinear, LoRAConv1x1)):
            params.append(mod.lora_A)
            params.append(mod.lora_B)
    return params


def set_lora_train_mode(model: nn.Module, freeze_bn_stats: bool = True) -> None:
    """
    Puts model in training mode while keeping ALL frozen `BatchNorm*` layers in `.eval()` mode
    so running mean/variance of the frozen base are never skewed by small targeted LoRA batches.
    """
    model.train()
    if freeze_bn_stats:
        for mod in model.modules():
            if isinstance(mod, (nn.BatchNorm1d, nn.BatchNorm2d, nn.BatchNorm3d, nn.SyncBatchNorm)):
                mod.eval()


def merge_and_unload(model: nn.Module) -> nn.Module:
    """
    Folds every `LoRALinear` and `LoRAConv1x1` back into vanilla `nn.Linear` / `nn.Conv2d`
    in-place so exported ONNX graphs have ZERO extra operators and 100% vanilla structure.
    """
    to_replace: list[tuple[str, LoRALinear | LoRAConv1x1]] = []
    for name, mod in list(model.named_modules()):
        if isinstance(mod, (LoRALinear, LoRAConv1x1)):
            to_replace.append((name, mod))
    for name, mod in to_replace:
        _set_submodule(model, name, mod.merge_to_base())
    return model


def extract_lora_layers(model: nn.Module) -> dict[str, dict[str, Any]]:
    layers: dict[str, dict[str, Any]] = {}
    for name, mod in model.named_modules():
        if isinstance(mod, LoRALinear):
            layers[name] = {
                "kind": "linear",
                "rank": int(mod.rank),
                "alpha": float(mod.alpha),
                "A": mod.lora_A.detach().cpu().float().clone(),
                "B": mod.lora_B.detach().cpu().float().clone(),
            }
        elif isinstance(mod, LoRAConv1x1):
            layers[name] = {
                "kind": "conv1x1",
                "rank": int(mod.rank),
                "alpha": float(mod.alpha),
                "A": mod.lora_A.detach().cpu().float().clone(),
                "B": mod.lora_B.detach().cpu().float().clone(),
            }
    return layers


def save_lora_adapter(
    model: nn.Module,
    out_path: Path,
    model_key: str,
    lora_name: str,
    base_sha256: str,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Saves ONLY the lightweight LoRA adapter tensors (typically 0.5–3.5 MB) with base SHA-256 lock."""
    layers = extract_lora_layers(model)
    if not layers:
        raise ValueError("No LoRALinear or LoRAConv1x1 modules found in model to save.")
    ranks = sorted({int(v["rank"]) for v in layers.values()})
    alphas = sorted({float(v["alpha"]) for v in layers.values()})
    total_lora_params = sum(int(v["A"].numel() + v["B"].numel()) for v in layers.values())
    payload = {
        "format": LORA_FORMAT_VERSION,
        "model_key": model_key,
        "lora_name": lora_name,
        "base_sha256": base_sha256,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "num_layers": len(layers),
        "ranks": ranks,
        "alphas": alphas,
        "total_lora_params": total_lora_params,
        "layers": layers,
        "metadata": metadata or {},
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    torch.save(payload, out_path)
    return {k: v for k, v in payload.items() if k != "layers"}


def load_lora_adapter(
    adapter_path: Path,
    expected_model_key: str | None = None,
    expected_base_sha256: str | None = None,
    strict_base_hash: bool = True,
) -> dict[str, Any]:
    payload = torch.load(adapter_path, map_location="cpu", weights_only=False)
    if not isinstance(payload, dict) or payload.get("format") != LORA_FORMAT_VERSION:
        raise ValueError(f"Invalid LoRA adapter file format: {adapter_path}")
    if expected_model_key and payload.get("model_key") != expected_model_key:
        raise ValueError(
            f"LoRA model_key mismatch for {adapter_path}: "
            f"adapter={payload.get('model_key')} != expected={expected_model_key}"
        )
    if strict_base_hash and expected_base_sha256:
        ad_sha = payload.get("base_sha256")
        if ad_sha != expected_base_sha256:
            raise ValueError(
                f"LoRA base_sha256 mismatch for {adapter_path}: "
                f"adapter={str(ad_sha)[:12]} != base={expected_base_sha256[:12]}. "
                f"Never merge an adapter trained on a different frozen base checkpoint!"
            )
    return payload


def load_lora_into_injected_model(
    model: nn.Module,
    adapter_payload: dict[str, Any],
) -> int:
    """Loads saved LoRA A/B weights into an already-injected model (e.g. for resuming LoRA training)."""
    layers = adapter_payload["layers"]
    loaded = 0
    for name, mod in model.named_modules():
        if name in layers and isinstance(mod, (LoRALinear, LoRAConv1x1)):
            entry = layers[name]
            with torch.no_grad():
                mod.lora_A.copy_(entry["A"].to(device=mod.lora_A.device, dtype=mod.lora_A.dtype))
                mod.lora_B.copy_(entry["B"].to(device=mod.lora_B.device, dtype=mod.lora_B.dtype))
            loaded += 1
    return loaded


def _trim_tensor_by_density(tensor: torch.Tensor, density: float) -> torch.Tensor:
    """Keeps top-`density` fraction of entries by absolute magnitude; zeroes the rest."""
    d = float(density)
    if d >= 1.0:
        return tensor
    if d <= 0.0:
        return torch.zeros_like(tensor)
    flat_abs = tensor.abs().reshape(-1)
    numel = flat_abs.numel()
    k = max(1, min(numel, int(round(numel * d))))
    if k >= numel:
        return tensor
    # Threshold at the k-th largest magnitude
    topk_vals = torch.topk(flat_abs, k=k, largest=True, sorted=False).values
    thresh = topk_vals.min()
    mask = tensor.abs() >= thresh
    return tensor * mask.to(tensor.dtype)


def ties_merge_deltas(deltas: list[torch.Tensor], density: float = 0.25) -> torch.Tensor:
    """
    Canonical TIES-Merging (Yadav et al., NeurIPS 2023):
      1. Trim each task delta to top-`density` magnitude entries (drops noise).
      2. Elect aggregate sign per coordinate by total signed mass: `sign(sum(trimmed))`.
      3. Disjoint Mean: average ONLY non-zero entries agreeing with the elected sign,
         preserving exact single-adapter amplitude on non-overlapping coordinates while
         smoothly reconciling overlapping coordinates.
    """
    if not deltas:
        raise ValueError("ties_merge_deltas requires at least one delta tensor")
    if len(deltas) == 1:
        # Single adapter: zero-loss exact passthrough
        return deltas[0].clone()

    trimmed = [_trim_tensor_by_density(d.float(), density=density) for d in deltas]
    stacked = torch.stack(trimmed, dim=0)  # [M, ...]
    elected_sign = torch.sign(stacked.sum(dim=0))  # {-1, 0, +1}
    aligned_mask = (torch.sign(stacked) == elected_sign.unsqueeze(0)) & (stacked != 0)
    aligned_sum = (stacked * aligned_mask.to(stacked.dtype)).sum(dim=0)
    aligned_cnt = aligned_mask.sum(dim=0).clamp_min(1).to(stacked.dtype)
    return aligned_sum / aligned_cnt


def merge_lora_adapters_into_state_dict(
    base_state_dict: dict[str, torch.Tensor],
    adapters: Iterable[tuple[dict[str, Any], float]],
    method: str = "ties",
    ties_density: float = 0.25,
    expected_model_key: str | None = None,
    strict_base_hash: bool = True,
) -> tuple[dict[str, torch.Tensor], dict[str, Any]]:
    """
    Merges 0..M LoRA adapters into a copy of `base_state_dict` using either:
      - `method="weighted"`: exact weighted sum `base + sum(w_k * delta_k)`
      - `method="ties"`:     TIES-Merge (`Trim -> Elect Sign -> Disjoint Mean`)

    Returns `(merged_state_dict, merge_summary)`.
    """
    if method not in ("weighted", "ties"):
        raise ValueError(f"Unsupported merge method: {method}. Expected 'weighted' or 'ties'.")

    base_sha = compute_state_dict_sha256(base_state_dict)
    merged: dict[str, torch.Tensor] = {
        k: (v.detach().cpu().clone() if isinstance(v, torch.Tensor) else v)
        for k, v in base_state_dict.items()
    }

    adapter_list = list(adapters)
    per_layer_deltas: dict[str, list[torch.Tensor]] = {}
    used_adapters: list[dict[str, Any]] = []

    for payload, weight in adapter_list:
        w = float(weight)
        if w == 0.0:
            continue
        if expected_model_key and payload.get("model_key") != expected_model_key:
            raise ValueError(
                f"Adapter model_key={payload.get('model_key')} != expected={expected_model_key}"
            )
        if strict_base_hash and payload.get("base_sha256") != base_sha:
            raise ValueError(
                f"Adapter '{payload.get('lora_name')}' base_sha256="
                f"{str(payload.get('base_sha256'))[:12]} != base={base_sha[:12]}"
            )
        used_adapters.append(
            {
                "lora_name": payload.get("lora_name", "unnamed"),
                "weight": w,
                "num_layers": len(payload.get("layers", {})),
                "ranks": payload.get("ranks", []),
            }
        )
        for layer_name, entry in payload["layers"].items():
            w_key = f"{layer_name}.weight"
            if w_key not in merged:
                raise KeyError(f"LoRA target weight '{w_key}' not found in base state_dict")
            base_w = merged[w_key]
            scaling = float(entry["alpha"]) / float(entry["rank"])
            raw_delta = (entry["B"].float() @ entry["A"].float()) * (scaling * w)
            if entry["kind"] == "conv1x1":
                raw_delta = raw_delta.view(base_w.shape)
            elif tuple(raw_delta.shape) != tuple(base_w.shape):
                raise ValueError(
                    f"Shape mismatch on {w_key}: delta={tuple(raw_delta.shape)} vs base={tuple(base_w.shape)}"
                )
            per_layer_deltas.setdefault(w_key, []).append(raw_delta)

    max_abs_delta = 0.0
    l2_delta_sum = 0.0
    for w_key, deltas in per_layer_deltas.items():
        if method == "weighted":
            combined = torch.stack(deltas, dim=0).sum(dim=0)
        else:
            combined = ties_merge_deltas(deltas, density=ties_density)
        max_abs_delta = max(max_abs_delta, float(combined.abs().max().item()))
        l2_delta_sum += float((combined ** 2).sum().item())
        base_w = merged[w_key]
        merged[w_key] = (base_w.float() + combined).to(base_w.dtype)

    summary = {
        "method": method,
        "ties_density": float(ties_density) if method == "ties" else None,
        "base_sha256": base_sha,
        "merged_sha256": compute_state_dict_sha256(merged),
        "adapters_merged": used_adapters,
        "layers_modified": len(per_layer_deltas),
        "max_abs_weight_delta": round(max_abs_delta, 6),
        "l2_weight_delta": round(math.sqrt(l2_delta_sum), 6),
    }
    return merged, summary


def default_recipe_path(model_key: str) -> Path:
    return LORAS_ROOT_DIR / model_key / "merge_recipe.json"


def default_base_checkpoint_path(model_key: str, version: str = "v1") -> Path:
    return BASE_CHECKPOINTS_DIR / f"{model_key}_base_{version}.pt"


def write_merge_recipe(
    recipe_path: Path,
    model_key: str,
    game: str,
    base_checkpoint: str,
    base_sha256: str,
    merge_method: str = "ties",
    ties_density: float = 0.25,
    adapters: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    recipe = {
        "schema_version": 1,
        "model_key": model_key,
        "game": game,
        "base_checkpoint": base_checkpoint,
        "base_sha256": base_sha256,
        "merge_method": merge_method,
        "ties_density": float(ties_density),
        "adapters": adapters or [],
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    recipe_path.parent.mkdir(parents=True, exist_ok=True)
    recipe_path.write_text(json.dumps(recipe, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return recipe


def add_lora_cli_args(parser: Any) -> None:
    """Adds uniform Multi-LoRA CLI flags to any training script across all 3 games."""
    grp = parser.add_argument_group("Two-Level Multi-LoRA Fine-Tuning (Frozen Base)")
    grp.add_argument(
        "--base-ckpt",
        type=Path,
        default=None,
        help="Path to frozen base checkpoint (`ml/base_checkpoints/<model_key>_base_vX.pt`).",
    )
    grp.add_argument(
        "--lora-name",
        type=str,
        default="",
        help="If set, freezes base weights, injects LoRA adapters, and saves `ml/loras/<model_key>/lora_<name>.pt`.",
    )
    grp.add_argument("--lora-rank", type=int, default=8, help="LoRA rank r (default: 8).")
    grp.add_argument("--lora-alpha", type=float, default=16.0, help="LoRA scaling alpha (default: 16.0).")
    grp.add_argument("--lora-dropout", type=float, default=0.05, help="LoRA branch dropout (default: 0.05).")
    grp.add_argument(
        "--lora-resume",
        type=Path,
        default=None,
        help="Optional existing LoRA adapter `.pt` to initialize from when continuing topic tuning.",
    )
    grp.add_argument(
        "--lora-out",
        type=Path,
        default=None,
        help="Optional explicit output path for saved LoRA `.pt` (defaults to `ml/loras/<model_key>/lora_<name>.pt`).",
    )


def report_to_dict(report: LoRAInjectionReport) -> dict[str, Any]:
    return asdict(report)


@dataclass
class LoraTrainSession:
    """Encapsulates active LoRA training state shared cleanly across all 3-game trainers."""

    model_key: str
    lora_name: str
    base_ckpt_path: Path
    base_sha256: str
    adapter_out_path: Path
    report: LoRAInjectionReport

    def save_best(self, eval_net: nn.Module, epoch: int, metrics: dict[str, Any] | None = None) -> dict[str, Any]:
        return save_lora_adapter(
            model=eval_net,
            out_path=self.adapter_out_path,
            model_key=self.model_key,
            lora_name=self.lora_name,
            base_sha256=self.base_sha256,
            metadata={"best_epoch": int(epoch), "metrics": metrics or {}, "injection": report_to_dict(self.report)},
        )

    def build_merged_export_model(
        self,
        builder: Callable[[], nn.Module],
        device: torch.device | str = "cpu",
    ) -> tuple[nn.Module, dict[str, Any]]:
        base_state, actual_sha, _ = load_base_state_dict(self.base_ckpt_path)
        if actual_sha != self.base_sha256:
            raise ValueError(f"Base checkpoint mutated during training: {actual_sha[:12]} != {self.base_sha256[:12]}")
        adapter = load_lora_adapter(
            self.adapter_out_path,
            expected_model_key=self.model_key,
            expected_base_sha256=self.base_sha256,
            strict_base_hash=True,
        )
        merged_state, summary = merge_lora_adapters_into_state_dict(
            base_state_dict=base_state,
            adapters=[(adapter, 1.0)],
            method="weighted",
            expected_model_key=self.model_key,
            strict_base_hash=True,
        )
        net = builder().to(device)
        net.load_state_dict(merged_state, strict=True)
        net.eval()
        return net, summary


def maybe_init_lora_session(
    model: nn.Module,
    model_key: str,
    lora_name: str = "",
    base_ckpt: Path | None = None,
    lora_rank: int = 8,
    lora_alpha: float = 16.0,
    lora_dropout: float = 0.05,
    lora_resume: Path | None = None,
    lora_out: Path | None = None,
    fallback_ckpt: Path | None = None,
) -> LoraTrainSession | None:
    """
    If `lora_name` is non-empty, loads the frozen base checkpoint, injects LoRA adapters into
    `model` in-place (freezing all base weights), optionally loads `lora_resume`, and returns
    a `LoraTrainSession`. Otherwise returns `None` (normal full-parameter training).
    """
    clean_name = (lora_name or "").strip()
    if not clean_name:
        return None

    chosen_base = base_ckpt or default_base_checkpoint_path(model_key, version="v1")
    if not chosen_base.is_file() and fallback_ckpt is not None and fallback_ckpt.is_file():
        chosen_base = fallback_ckpt
    if not chosen_base.is_file():
        raise FileNotFoundError(
            f"[{model_key}] LoRA training requires a frozen base checkpoint; not found: {chosen_base}. "
            f"Run `python ml/tools/freeze_base_checkpoints.py --model {model_key}` first."
        )

    base_state, base_sha, _ = load_base_state_dict(chosen_base)
    model.load_state_dict(base_state, strict=True)
    report = inject_lora(
        model,
        rank=lora_rank,
        alpha=lora_alpha,
        dropout=lora_dropout,
        include_linear=True,
        include_conv1x1=True,
        freeze_base=True,
    )
    if lora_resume is not None and lora_resume.is_file():
        ad_payload = load_lora_adapter(
            lora_resume,
            expected_model_key=model_key,
            expected_base_sha256=base_sha,
            strict_base_hash=True,
        )
        loaded = load_lora_into_injected_model(model, ad_payload)
        print(f"[{model_key} | LoRA:{clean_name}] Resumed {loaded} adapter layers from {lora_resume}", flush=True)

    safe_tag = clean_name if clean_name.startswith("lora_") else f"lora_{clean_name}"
    out_path = lora_out or (LORAS_ROOT_DIR / model_key / f"{safe_tag}.pt")
    print(
        f"[{model_key} | LoRA:{clean_name}] Frozen base={chosen_base.name} (sha={base_sha[:12]}) | "
        f"injected={len(report.injected_layers)} layers ({report.linear_count} Linear + {report.conv1x1_count} Conv1x1) | "
        f"trainable={report.trainable_params:,}/{report.total_params:,} ({report.trainable_ratio*100:.2f}%) | "
        f"out={out_path}",
        flush=True,
    )
    return LoraTrainSession(
        model_key=model_key,
        lora_name=clean_name,
        base_ckpt_path=chosen_base,
        base_sha256=base_sha,
        adapter_out_path=out_path,
        report=report,
    )

