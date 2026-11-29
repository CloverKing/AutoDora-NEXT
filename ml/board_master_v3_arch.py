"""
#1 BoardMasterGridNetV3-XL (~24.86M FP32) — 9-Channel Flicker + 3-Stream + 6L Grid Transformer
==============================================================================================
Phase 4 V3-XL primary full-board multi-head recognition backbone:
  - Input:  `dual_board: float32[B, 6, rows * 64, cols * 64]` (`[RGB_a, RGB_b]` in `[0, 1]`)
  - Output: `cell_probs: float32[B, rows * cols, 47]` (100% drop-in compatible with `OrbNetSchema`!)
  - Single exported ONNX graph dynamically supports `6x5` (30 cells) AND `6x8` Weijian (48 cells)!

Architectural highlights:
  1. In-graph 9-channel temporal flicker entry: `[RGB_a, RGB_b, 2.0 * |RGB_a - RGB_b|]`.
  2. Three spatially decoupled cell streams fused (`1536d -> 512d`):
     - Stream A (`1024d` + `256d` `q_top_right` skip): `4x4` sub-cell quadrant features + dedicated
       un-blurred top-right `[y: 0..8, x: 8..16]` medallion skip directly into `head_race`!
     - Stream B (`192d` `seam_feat` skip): `5x5` cross-cell boundary convolution stream capturing
       golden Puzzle frames, horizontal Burning rows, and Shattered cracks directly into `head_tile_overlay`!
     - Stream C (`320d` `core_feat` skip): `/8` wide-receptive-field `k=5` MBConv stream augmented with
       fixed+learned Sobel/Laplacian high-pass relief filters for `BLACK_WHITE` monochrome element recovery!
  3. 6-layer 8-head 2D Grid Transformer (`d = 512`, `ffn = 2048`, `DropPath`, `LayerScale`) with
     dynamic sliced 2D `(row, col)` embeddings calibrating dimmed boards & relative monochrome contrast.
  4. 5 decoupled multi-layer MLP heads (`512 (+ skip) -> 384 -> C`).
"""

from __future__ import annotations

import torch
import torch.nn as nn
import torch.nn.functional as F

from ml.schema import (
    NUM_ELEMENTS,
    NUM_HAZARDS,
    NUM_IS_RUNE,
    NUM_RACES,
    NUM_TILE_OVERLAYS,
    NUM_VARIANTS,
    OUTPUT_DIM,
)


def _drop_path(x: torch.Tensor, drop_prob: float = 0.0, training: bool = False) -> torch.Tensor:
    if drop_prob <= 0.0 or not training:
        return x
    keep_prob = 1.0 - drop_prob
    shape = (x.shape[0],) + (1,) * (x.ndim - 1)
    rnd = x.new_empty(shape).bernoulli_(keep_prob)
    return x.div(keep_prob) * rnd


class _BoardMBConv(nn.Module):
    def __init__(self, channels: int, expand_ratio: float = 2.5, kernel_size: int = 3) -> None:
        super().__init__()
        hidden = int(round(channels * expand_ratio))
        pad = kernel_size // 2
        self.pw1 = nn.Conv2d(channels, hidden, kernel_size=1, bias=False)
        self.bn1 = nn.BatchNorm2d(hidden)
        self.dw = nn.Conv2d(hidden, hidden, kernel_size=kernel_size, padding=pad, groups=hidden, bias=False)
        self.bn2 = nn.BatchNorm2d(hidden)
        self.pw2 = nn.Conv2d(hidden, channels, kernel_size=1, bias=False)
        self.bn3 = nn.BatchNorm2d(channels)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        h = F.gelu(self.bn1(self.pw1(x)))
        h = F.gelu(self.bn2(self.dw(h)))
        return x + self.bn3(self.pw2(h))


class _HighPassReliefBranch(nn.Module):
    """Fixed + learnable high-pass Sobel/Laplacian filter bank for dual-tone monochrome relief."""

    def __init__(self, in_ch: int = 6, out_ch: int = 64) -> None:
        super().__init__()
        kx = torch.tensor([[-1.0, 0.0, 1.0], [-2.0, 0.0, 2.0], [-1.0, 0.0, 1.0]]) / 4.0
        ky = torch.tensor([[-1.0, -2.0, -1.0], [0.0, 0.0, 0.0], [1.0, 2.0, 1.0]]) / 4.0
        kl = torch.tensor([[0.0, -1.0, 0.0], [-1.0, 4.0, -1.0], [0.0, -1.0, 0.0]]) / 4.0
        # Apply across both Frame A and Frame B channels
        base = torch.stack([kx, ky, kl], dim=0)  # [3, 3, 3]
        w = torch.zeros((in_ch * 3, 1, 3, 3), dtype=torch.float32)
        for c in range(in_ch):
            w[c * 3 : (c + 1) * 3, 0] = base
        self.register_buffer("hp_kernels", w, persistent=False)
        self.in_ch = in_ch
        self.proj = nn.Sequential(
            nn.Conv2d(in_ch * 3, out_ch, kernel_size=3, stride=4, padding=1, bias=False),
            nn.BatchNorm2d(out_ch),
            nn.GELU(),
            nn.Conv2d(out_ch, out_ch, kernel_size=3, stride=2, padding=1, bias=False),
            nn.BatchNorm2d(out_ch),
            nn.GELU(),
        )

    def forward(self, dual_board: torch.Tensor) -> torch.Tensor:
        edges = F.conv2d(dual_board, self.hp_kernels, stride=1, padding=1, groups=self.in_ch)
        return self.proj(edges)  # [B, out_ch, rows*8, cols*8]


class _GridTransformerBlockV3(nn.Module):
    """Dynamic-grid Transformer block (`d=512, heads=8, ffn=2048`) with LayerScale & DropPath."""

    def __init__(
        self,
        dim: int = 512,
        num_heads: int = 8,
        ffn_dim: int = 2048,
        drop_path: float = 0.0,
        layer_scale_init: float = 1e-3,
    ) -> None:
        super().__init__()
        self.dim = dim
        self.num_heads = num_heads
        self.head_dim = dim // num_heads
        self.scale = self.head_dim ** -0.5
        self.drop_path = drop_path

        self.norm1 = nn.LayerNorm(dim)
        self.qkv = nn.Linear(dim, dim * 3, bias=True)
        self.proj = nn.Linear(dim, dim, bias=True)
        self.gamma1 = nn.Parameter(torch.full((dim,), layer_scale_init))

        self.norm2 = nn.LayerNorm(dim)
        self.fc1 = nn.Linear(dim, ffn_dim, bias=True)
        self.fc2 = nn.Linear(ffn_dim, dim, bias=True)
        self.gamma2 = nn.Parameter(torch.full((dim,), layer_scale_init))

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        bsz, seq_len, dim = x.shape
        h = self.norm1(x)
        qkv = self.qkv(h).reshape(bsz, seq_len, 3, self.num_heads, self.head_dim).permute(2, 0, 3, 1, 4)
        q, k, v = qkv[0], qkv[1], qkv[2]
        if torch.onnx.is_in_onnx_export():
            attn = torch.softmax(torch.matmul(q * self.scale, k.transpose(-2, -1)), dim=-1)
            out = torch.matmul(attn, v).transpose(1, 2).reshape(bsz, seq_len, dim)
        else:
            out = F.scaled_dot_product_attention(q, k, v).transpose(1, 2).reshape(bsz, seq_len, dim)
        x = x + _drop_path(self.gamma1 * self.proj(out), self.drop_path, self.training)

        m = self.fc2(F.gelu(self.fc1(self.norm2(x))))
        x = x + _drop_path(self.gamma2 * m, self.drop_path, self.training)
        return x


def _make_decoupled_head(in_dim: int, hidden_dim: int, out_dim: int) -> nn.Sequential:
    return nn.Sequential(
        nn.LayerNorm(in_dim),
        nn.Linear(in_dim, hidden_dim),
        nn.GELU(),
        nn.Linear(hidden_dim, hidden_dim // 2),
        nn.GELU(),
        nn.Linear(hidden_dim // 2, out_dim),
    )


class BoardMasterGridNetV3XL(nn.Module):
    """`~24.86M` FP32 Full-Board Multi-Modal 3-Stream + 6-Layer Grid Transformer (`6x5` & `6x8`)."""

    def __init__(
        self,
        embed_dim: int = 512,
        n_heads: int = 8,
        n_layers: int = 6,
        drop_path_rate: float = 0.16,
    ) -> None:
        super().__init__()
        self.embed_dim = embed_dim

        # Stage 1 (/2 · 64ch) & Stage 2 (/4 · 128ch · 16x16 per cell)
        self.stage1 = nn.Sequential(
            nn.Conv2d(9, 64, kernel_size=3, stride=2, padding=1, bias=False),
            nn.BatchNorm2d(64),
            nn.GELU(),
            _BoardMBConv(64, expand_ratio=2.0, kernel_size=3),
        )
        self.stage2 = nn.Sequential(
            nn.Conv2d(64, 128, kernel_size=3, stride=2, padding=1, bias=False),
            nn.BatchNorm2d(128),
            nn.GELU(),
            _BoardMBConv(128, expand_ratio=2.5, kernel_size=3),
            _BoardMBConv(128, expand_ratio=2.5, kernel_size=3),
        )

        # Stream A: 4x4 Quadrant Stream (1024d) + Dedicated Top-Right [0:8, 8:16] Medallion Skip (256d)
        self.q_sub = nn.Sequential(
            nn.Conv2d(128, 64, kernel_size=4, stride=4, bias=False),  # [B, 64, rows*4, cols*4]
            nn.BatchNorm2d(64),
            nn.GELU(),
        )
        self.q_cell_pack = nn.Sequential(
            nn.Conv2d(64, 1024, kernel_size=4, stride=4, groups=64, bias=False),  # [B, 1024, rows, cols]
            nn.BatchNorm2d(1024),
            nn.GELU(),
        )
        self.tr_medallion_conv = nn.Sequential(
            nn.Conv2d(128, 256, kernel_size=8, stride=16, bias=False),  # Applied on `s2[:, :, :, 8:]` -> [B, 256, rows, cols]
            nn.BatchNorm2d(256),
            nn.GELU(),
        )

        # Stream B: 5x5 Cross-Cell Seam Stream (192d)
        self.seam_stream = nn.Sequential(
            nn.Conv2d(128, 192, kernel_size=3, stride=2, padding=1, bias=False),  # /8: rows*8 x cols*8
            nn.BatchNorm2d(192),
            nn.GELU(),
            nn.Conv2d(192, 192, kernel_size=5, stride=1, padding=2, bias=False),  # crosses cell borders!
            nn.BatchNorm2d(192),
            nn.GELU(),
            _BoardMBConv(192, expand_ratio=2.0, kernel_size=5),
            nn.Conv2d(192, 192, kernel_size=8, stride=8, groups=192, bias=False),  # [B, 192, rows, cols]
            nn.BatchNorm2d(192),
            nn.GELU(),
        )

        # Stream C: /8 Core Orb & High-Pass Relief Stream (320d)
        self.relief_branch = _HighPassReliefBranch(in_ch=6, out_ch=64)
        self.s3_down = nn.Sequential(
            nn.Conv2d(128, 256, kernel_size=3, stride=2, padding=1, bias=False),  # /8: rows*8 x cols*8
            nn.BatchNorm2d(256),
            nn.GELU(),
        )
        # 256 + 64 relief = 320ch!
        self.stage3 = nn.Sequential(
            _BoardMBConv(320, expand_ratio=1.9, kernel_size=5),
            _BoardMBConv(320, expand_ratio=1.9, kernel_size=5),
            _BoardMBConv(320, expand_ratio=1.9, kernel_size=5),
            _BoardMBConv(320, expand_ratio=1.9, kernel_size=3),
        )
        self.core_pool = nn.Sequential(
            nn.Conv2d(320, 320, kernel_size=8, stride=8, groups=320, bias=False),
            nn.BatchNorm2d(320),
        )

        # Multi-scale 3-stream projection (1024 + 192 + 320 = 1536 -> 512)
        self.fuse_proj = nn.Sequential(
            nn.Conv2d(1024 + 192 + 320, embed_dim, kernel_size=1, bias=False),
            nn.BatchNorm2d(embed_dim),
            nn.GELU(),
        )

        # Dynamic 2D Grid Positional Embeddings supporting up to 10x10 boards
        self.row_embed = nn.Parameter(torch.zeros(1, embed_dim, 10, 1))
        self.col_embed = nn.Parameter(torch.zeros(1, embed_dim, 1, 10))
        nn.init.trunc_normal_(self.row_embed, std=0.02)
        nn.init.trunc_normal_(self.col_embed, std=0.02)

        dpr = [x.item() for x in torch.linspace(0.0, drop_path_rate, n_layers)]
        self.grid_transformer = nn.ModuleList([
            _GridTransformerBlockV3(
                dim=embed_dim,
                num_heads=n_heads,
                ffn_dim=int(embed_dim * 3.25),
                drop_path=dpr[i],
                layer_scale_init=1e-3,
            )
            for i in range(n_layers)
        ])
        self.ctx_norm = nn.LayerNorm(embed_dim)

        # 5+1 Decoupled 3-Layer MLP Heads with Stream Skip Connections
        self.head_is_rune = _make_decoupled_head(embed_dim, 256, NUM_IS_RUNE)
        self.head_element = _make_decoupled_head(embed_dim + 320, 384, NUM_ELEMENTS)
        self.head_variant = _make_decoupled_head(embed_dim, 320, NUM_VARIANTS)
        self.head_race = _make_decoupled_head(embed_dim + 256, 384, NUM_RACES)
        self.head_hazards = _make_decoupled_head(embed_dim + 320, 384, NUM_HAZARDS)
        self.head_tile_overlay = _make_decoupled_head(embed_dim + 192, 320, NUM_TILE_OVERLAYS)

    def forward_logits(self, dual_board: torch.Tensor) -> dict[str, torch.Tensor]:
        rgb_a = dual_board[:, :3]
        rgb_b = dual_board[:, 3:]
        flicker = torch.abs(rgb_a - rgb_b) * 2.0
        x9 = torch.cat([rgb_a, rgb_b, flicker], dim=1)  # [B, 9, H, W]

        s1 = self.stage1(x9)
        s2 = self.stage2(s1)  # [B, 128, rows*16, cols*16]

        # Stream A: 4x4 Quadrants + Top-Right [0:8, 8:16] Medallion Skip
        q_all = self.q_cell_pack(self.q_sub(s2))             # [B, 1024, rows, cols]
        q_tr = self.tr_medallion_conv(s2[:, :, :, 8:])       # [B, 256, rows, cols]

        # Stream B: 5x5 Cross-Cell Seam Stream
        seam = self.seam_stream(s2)                          # [B, 192, rows, cols]

        # Stream C: /8 Core + High-Pass Relief Stream
        s3_in = torch.cat([self.s3_down(s2), self.relief_branch(dual_board)], dim=1)  # [B, 320, rows*8, cols*8]
        s3 = self.stage3(s3_in)
        core = F.gelu(self.core_pool(s3) + F.avg_pool2d(s3, kernel_size=8, stride=8))  # [B, 320, rows, cols]

        # Fuse & Add Dynamic 2D Grid Positional Embeddings
        fused_2d = self.fuse_proj(torch.cat([q_all, seam, core], dim=1))  # [B, 512, rows, cols]
        r_cells = fused_2d.shape[2]
        c_cells = fused_2d.shape[3]
        fused_2d = fused_2d + self.row_embed[:, :, :r_cells, :] + self.col_embed[:, :, :, :c_cells]

        tokens = fused_2d.flatten(2).transpose(1, 2)        # [B, R*C, 512]
        for blk in self.grid_transformer:
            tokens = blk(tokens)
        ctx = self.ctx_norm(tokens)                          # [B, R*C, 512]

        q_tr_tok = q_tr.flatten(2).transpose(1, 2)           # [B, R*C, 256]
        seam_tok = seam.flatten(2).transpose(1, 2)           # [B, R*C, 192]
        core_tok = core.flatten(2).transpose(1, 2)           # [B, R*C, 320]

        ctx_core = torch.cat([ctx, core_tok], dim=-1)
        ctx_race = torch.cat([ctx, q_tr_tok], dim=-1)
        ctx_seam = torch.cat([ctx, seam_tok], dim=-1)

        return {
            "is_rune": self.head_is_rune(ctx),
            "element": self.head_element(ctx_core),
            "variant": self.head_variant(ctx),
            "race": self.head_race(ctx_race),
            "hazards": self.head_hazards(ctx_core),
            "tile_overlay": self.head_tile_overlay(ctx_seam),
        }

    def forward(self, dual_board: torch.Tensor) -> torch.Tensor:
        logits = self.forward_logits(dual_board)
        return torch.cat(
            [
                torch.sigmoid(logits["is_rune"]),
                torch.softmax(logits["element"], dim=-1),
                torch.softmax(logits["variant"], dim=-1),
                torch.softmax(logits["race"], dim=-1),
                torch.sigmoid(logits["hazards"]),
                torch.sigmoid(logits["tile_overlay"]),
            ],
            dim=-1,
        )


assert OUTPUT_DIM == (
    NUM_IS_RUNE + NUM_ELEMENTS + NUM_VARIANTS + NUM_RACES + NUM_HAZARDS + NUM_TILE_OVERLAYS
)
