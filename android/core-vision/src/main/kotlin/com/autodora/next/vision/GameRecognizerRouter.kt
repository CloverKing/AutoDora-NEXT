package com.autodora.next.vision

import com.autodora.next.model.GameProfile

/**
 * Clean dual-game vision router guaranteeing complete isolation between
 * Tower of Saviors (HybridBoardRecognizer + TOS ONNX) and
 * Puzzle & Dragons 0 (Pad0BoardRecognizer dedicated CV).
 */
class GameRecognizerRouter(
    val tosRecognizer: BoardRecognizer,
    val pad0Recognizer: Pad0BoardRecognizer = Pad0BoardRecognizer()
) {
    fun forGame(profile: GameProfile): BoardRecognizer = when (profile) {
        GameProfile.TOS -> tosRecognizer
        GameProfile.PAD0 -> pad0Recognizer
    }
}
