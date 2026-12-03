package com.autodora.next.vision

import com.autodora.next.model.GameProfile

/**
 * Clean 3-game vision router guaranteeing complete isolation between:
 *  - Tower of Saviors (`HybridBoardRecognizer` + TOS ONNX)
 *  - Puzzle & Dragons 0 (`Pad0BoardRecognizer` + `Pad0BoardNetV1` 21-dim ONNX)
 *  - Classic Puzzle & Dragons (`PadClassicBoardRecognizer` + `PadClassicBoardNetV1` 25-dim ONNX)
 */
class GameRecognizerRouter(
    val tosRecognizer: BoardRecognizer,
    val pad0Recognizer: Pad0BoardRecognizer = Pad0BoardRecognizer(),
    val padClassicRecognizer: PadClassicBoardRecognizer = PadClassicBoardRecognizer()
) {
    fun forGame(profile: GameProfile): BoardRecognizer = when (profile) {
        GameProfile.TOS -> tosRecognizer
        GameProfile.PAD0 -> pad0Recognizer
        GameProfile.PAD_CLASSIC -> padClassicRecognizer
    }
}
