"""
Shared Puzzle & Dragons 0 (智龙迷城 0) multi-head ONNX tensor schema matching Kotlin
`BoardModel.kt` and `Pad0BoardOnnxClassifier.kt`.

Strictly isolated from Tower of Saviors (`ml/schema.py` / 47-dim TOS schema).

Input:  `dual_board` [B, 6, rows * 64, cols * 64] Float32 RGB in [0, 1] (`[R_a, G_a, B_a, R_b, G_b, B_b]`)
Output: `cell_probs` [B, rows * cols, 21] Float32 probabilities:
  - [0]     is_board (1, Sigmoid): valid P&D 0 orb grid cell vs menu/transition/popup
  - [1..13] element  (12, Softmax):
      0=WATER, 1=FIRE, 2=WOOD, 3=LIGHT, 4=DARK, 5=HEART,
      6=JAMMER, 7=POISON, 8=MORTAL_POISON, 9=BOMB, 10=HIDDEN, 11=UNKNOWN
  - [13..21] flags   (8, Sigmoid multi-label):
      0=ENHANCED (+), 1=MINUS (-), 2=LOCKED, 3=BLIND,
      4=THORN, 5=CLOUD, 6=TAPE, 7=ROULETTE
"""

from __future__ import annotations

PAD0_SCHEMA_VERSION = 1
PAD0_INPUT_SIZE = 64

PAD0_ELEMENT_NAMES = [
    "WATER",          # 0 -> Element.WATER (code 0)
    "FIRE",           # 1 -> Element.FIRE (code 1)
    "WOOD",           # 2 -> Element.WOOD (code 2)
    "LIGHT",          # 3 -> Element.LIGHT (code 3)
    "DARK",           # 4 -> Element.DARK (code 4)
    "HEART",          # 5 -> Element.HEART (code 5)
    "JAMMER",         # 6 -> Element.JAMMER (code 9)
    "POISON",         # 7 -> Element.POISON (code 10)
    "MORTAL_POISON",  # 8 -> Element.MORTAL_POISON (code 11)
    "BOMB",           # 9 -> Element.BOMB (code 12)
    "HIDDEN",         # 10 -> Element.HIDDEN (code 6)
    "UNKNOWN",        # 11 -> Element.UNKNOWN (code 7)
]

PAD0_FLAG_NAMES = [
    "ENHANCED",  # 0 -> Variant.ENCHANTED (+)
    "MINUS",     # 1 -> HazardBits.PAD_MINUS (-)
    "LOCKED",    # 2 -> HazardBits.PAD_LOCKED
    "BLIND",     # 3 -> HazardBits.PAD_BLIND
    "THORN",     # 4 -> HazardBits.THORN
    "CLOUD",     # 5 -> TileFlagBits.PAD_CLOUD
    "TAPE",      # 6 -> TileFlagBits.PAD_TAPE
    "ROULETTE",  # 7 -> TileFlagBits.PAD_ROULETTE
]

PAD0_NUM_IS_BOARD = 1
PAD0_NUM_ELEMENTS = len(PAD0_ELEMENT_NAMES)  # 12
PAD0_NUM_FLAGS = len(PAD0_FLAG_NAMES)        # 8

PAD0_SLICE_IS_BOARD = (0, 1)
PAD0_SLICE_ELEMENT = (1, 1 + PAD0_NUM_ELEMENTS)                          # (1, 13)
PAD0_SLICE_FLAGS = (1 + PAD0_NUM_ELEMENTS, 1 + PAD0_NUM_ELEMENTS + PAD0_NUM_FLAGS)  # (13, 21)

PAD0_OUTPUT_DIM = PAD0_NUM_IS_BOARD + PAD0_NUM_ELEMENTS + PAD0_NUM_FLAGS  # 21
assert PAD0_OUTPUT_DIM == 21

PAD0_ELEMENT_TO_IDX = {name: i for i, name in enumerate(PAD0_ELEMENT_NAMES)}
PAD0_FLAG_TO_IDX = {name: i for i, name in enumerate(PAD0_FLAG_NAMES)}

# Mapping from Kotlin Element.code -> PAD0_ELEMENT_NAMES index
KOTLIN_ELEMENT_CODE_TO_PAD0_IDX = {
    0: 0,   # WATER
    1: 1,   # FIRE
    2: 2,   # WOOD
    3: 3,   # LIGHT
    4: 4,   # DARK
    5: 5,   # HEART
    6: 10,  # HIDDEN
    7: 11,  # UNKNOWN
    8: 11,  # EMPTY -> UNKNOWN
    9: 6,   # JAMMER
    10: 7,  # POISON
    11: 8,  # MORTAL_POISON
    12: 9,  # BOMB
}
