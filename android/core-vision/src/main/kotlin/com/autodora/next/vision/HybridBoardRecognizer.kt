package com.autodora.next.vision

import android.content.Context
import android.graphics.Bitmap
import com.autodora.next.model.BoardGeometry
import com.autodora.next.model.BoardVisualHints
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.io.File

/**
 * Pure-ONNX FP32 XNNPACK + Rule-CV Hybrid Board Recognizer (Phase 4 V3):
 *  - Executes calibrated [CvBoardRecognizer] baseline (preserving Starting Buoy, Jordan-curve
 *    Puzzle Polygons, Traffic Light Start/End, and Storm full-column tornado tips).
 *  - Runs [BoardMasterOnnxClassifier] via 4-thread `XNNPACKExecutionProvider` pure `FP32`
 *    (supporting dynamic `6x5` and `6x8` Weijian boards + real dual-frame temporal flicker).
 *  - Merges AI predictions through confidence-gated [HybridFusionPolicy] and falls back seamlessly
 *    to pure [CvBoardRecognizer] whenever AI is disabled or unavailable.
 */
class HybridBoardRecognizer(
    private val context: Context,
    private val cvFallback: CvBoardRecognizer = CvBoardRecognizer()
) : BoardRecognizer {

    private var customModelFile: File? = null
    private val boardMasterClassifier: BoardMasterOnnxClassifier by lazy { BoardMasterOnnxClassifier(context) }

    @Volatile
    var useAiModel: Boolean = true

    @Volatile
    var activeVisualHints: BoardVisualHints = BoardVisualHints()

    override val name: String
        get() = if (useAiModel && hasAiModel()) "Hybrid-BoardMaster+CV" else cvFallback.name

    fun setCustomModelFile(file: File?) {
        customModelFile = file?.takeIf { it.exists() && it.length() > 0L && it.name.endsWith(".onnx", ignoreCase = true) }
    }

    fun hasAiModel(): Boolean = boardMasterClassifier.hasModel(customModelFile)

    fun modelDisplayStatus(): String = when {
        !hasAiModel() -> "CV Fallback (No ONNX model asset)"
        !useAiModel -> "Pure CV Mode (AI Paused)"
        customModelFile != null -> "Hybrid Custom ONNX (XNNPACK FP32) + CV Active"
        else -> "Hybrid BoardMaster ONNX (XNNPACK 4T FP32) + CV Active"
    }

    fun close() {
        boardMasterClassifier.close()
    }

    override suspend fun recognize(frames: List<Bitmap>, geometry: BoardGeometry): RecognitionResult =
        withContext(Dispatchers.Default) {
            val t0 = System.nanoTime()
            require(frames.isNotEmpty()) { "At least one frame is required for recognition" }
            val visionFrames = frames.map { DirectBitmapVisionFrame(it) }
            val hints = activeVisualHints
            val cvResult = cvFallback.recognizeFrames(visionFrames, geometry, hints)

            if (!useAiModel || !hasAiModel()) {
                return@withContext cvResult
            }

            val gain = if (cvResult.isDimmedBoard) {
                cvFallback.computeDimmedBrightnessGain(visionFrames.first(), geometry)
            } else {
                1.0f
            }

            val preds = boardMasterClassifier.classifyFrames(
                frames = frames,
                geometry = geometry,
                brightnessGain = gain,
                customModelFile = customModelFile
            ) ?: return@withContext cvResult

            val totalMs = (System.nanoTime() - t0) / 1_000_000.0
            HybridFusionPolicy.fuse(
                cvResult = cvResult,
                predictions = preds,
                totalElapsedMs = totalMs,
                config = boardMasterClassifier.fusionConfig,
                visualHints = activeVisualHints
            ).copy(engineName = name)
        }

    override suspend fun recognizeBand(
        bandBitmap: Bitmap,
        fullWidth: Int,
        fullHeight: Int,
        yOffset: Int,
        geometry: BoardGeometry
    ): RecognitionResult = withContext(Dispatchers.Default) {
        val t0 = System.nanoTime()
        val vf = DirectBitmapVisionFrame(bandBitmap, fullWidth, fullHeight, yOffset)
        val hints = activeVisualHints
        val cvResult = cvFallback.recognizeFrames(listOf(vf), geometry, hints)

        if (!useAiModel || !hasAiModel()) {
            return@withContext cvResult
        }

        val gain = if (cvResult.isDimmedBoard) {
            cvFallback.computeDimmedBrightnessGain(vf, geometry)
        } else {
            1.0f
        }
        val preds = boardMasterClassifier.classifyVisionFrames(
            frameA = vf,
            frameB = vf,
            geometry = geometry,
            brightnessGain = gain,
            customModelFile = customModelFile
        ) ?: return@withContext cvResult

        val totalMs = (System.nanoTime() - t0) / 1_000_000.0
        HybridFusionPolicy.fuse(
            cvResult = cvResult,
            predictions = preds,
            totalElapsedMs = totalMs,
            config = boardMasterClassifier.fusionConfig,
            visualHints = activeVisualHints
        ).copy(engineName = name)
    }
}
