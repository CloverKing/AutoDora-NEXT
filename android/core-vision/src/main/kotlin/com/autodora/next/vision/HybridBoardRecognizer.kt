package com.autodora.next.vision

import android.content.Context
import android.graphics.Bitmap
import com.autodora.next.model.BoardGeometry
import com.autodora.next.model.BoardVisualHints
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.io.File

/**
 * Pure-ONNX FP32 ARM64 NEON Two-Stage (`#1 BoardMasterGridNetV3-XL` + `#2 BadgeMicroNet-XL`) + Rule-CV
 * Hybrid Board Recognizer (Phase 4 V3-XL):
 *  - Stage 0: Executes calibrated [CvBoardRecognizer] baseline (preserving Starting Buoy, Jordan-curve
 *    Puzzle Polygons, Traffic Light Start/End, and Storm full-column tornado tips).
 *  - Stage 1: Runs `#1 BoardMasterGridNetV3-XL` (`board_master_v3.onnx`, `25.00M FP32`) via 4-thread
 *    ARM64 NEON MLAS `CPUExecutionProvider` on dynamic `6x5` / `6x8` dual-frame boards.
 *  - Stage 2: On-demand triggers `#2 BadgeMicroNet-XL` (`badge_micro_v3.onnx`, `5.39M FP32`) over
 *    `0 ~ 10` uncertain Race / Monochrome / `?` candidate cells cropped directly from the native `1080p`
 *    [VisionFrame] (`64x64` box-area anti-aliased) before final [HybridFusionPolicy] arbitration.
 */
class HybridBoardRecognizer(
    private val context: Context,
    private val cvFallback: CvBoardRecognizer = CvBoardRecognizer()
) : BoardRecognizer {

    private var customModelFile: File? = null
    private val boardMasterClassifier: BoardMasterOnnxClassifier by lazy { BoardMasterOnnxClassifier(context) }
    private val badgeMicroVerifier: BadgeMicroOnnxVerifier by lazy { BadgeMicroOnnxVerifier(context) }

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
        customModelFile != null -> "Hybrid Custom ONNX (ORT 4T FP32) + CV Active"
        boardMasterClassifier.hasV2Complement() && badgeMicroVerifier.hasModel() ->
            "Hybrid BoardMaster (V3-XL + V2-Real) + BadgeMicro + CV Active"
        badgeMicroVerifier.hasModel() -> "Hybrid BoardMasterV4 (68d+TeamBar) + BadgeMicro + CV Active"
        else -> "Hybrid BoardMaster ONNX (ORT 4T FP32) + CV Active"
    }

    fun close() {
        boardMasterClassifier.close()
        badgeMicroVerifier.close()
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

            val ensemble = boardMasterClassifier.classifyFramesEnsemble(
                frames = frames,
                geometry = geometry,
                brightnessGain = gain,
                customModelFile = customModelFile
            ) ?: return@withContext cvResult

            val refinedPreds = badgeMicroVerifier.maybeVerifyAndRefine(
                frame = visionFrames.first(),
                geometry = geometry,
                cvResult = cvResult,
                predictions = ensemble.primaryPreds,
                visualHints = hints,
                brightnessGain = gain,
                frameB = visionFrames.last()
            )
            val refinedBuoy = badgeMicroVerifier.verifyAndRefinePortraitBuoy(
                frameA = visionFrames.first(),
                frameB = visionFrames.last(),
                geometry = geometry,
                baseMemberBuoyProbs = ensemble.memberBuoyProbs,
                baseMemberAttrProbs = ensemble.memberAttrProbs,
                brightnessGain = gain
            )

            val totalMs = (System.nanoTime() - t0) / 1_000_000.0
            HybridFusionPolicy.fuse(
                cvResult = cvResult,
                predictions = refinedPreds,
                totalElapsedMs = totalMs,
                config = boardMasterClassifier.fusionConfig.copy(requireCvRaceGateOnCleanBrightOrbs = true),
                visualHints = hints,
                v2RealPredictions = ensemble.v2RealPreds,
                memberBuoyProbs = refinedBuoy.memberBuoyProbs,
                memberAttrProbs = refinedBuoy.memberAttrProbs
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
        val ensemble = boardMasterClassifier.classifyVisionFramesEnsemble(
            frameA = vf,
            frameB = vf,
            geometry = geometry,
            brightnessGain = gain,
            customModelFile = customModelFile
        ) ?: return@withContext cvResult

        val refinedPreds = badgeMicroVerifier.maybeVerifyAndRefine(
            frame = vf,
            geometry = geometry,
            cvResult = cvResult,
            predictions = ensemble.primaryPreds,
            visualHints = hints,
            brightnessGain = gain,
            frameB = vf
        )
        val refinedBuoy = badgeMicroVerifier.verifyAndRefinePortraitBuoy(
            frameA = vf,
            frameB = vf,
            geometry = geometry,
            baseMemberBuoyProbs = ensemble.memberBuoyProbs,
            baseMemberAttrProbs = ensemble.memberAttrProbs,
            brightnessGain = gain
        )

        val totalMs = (System.nanoTime() - t0) / 1_000_000.0
        HybridFusionPolicy.fuse(
            cvResult = cvResult,
            predictions = refinedPreds,
            totalElapsedMs = totalMs,
            config = boardMasterClassifier.fusionConfig.copy(requireCvRaceGateOnCleanBrightOrbs = true),
            visualHints = hints,
            v2RealPredictions = ensemble.v2RealPreds,
            memberBuoyProbs = refinedBuoy.memberBuoyProbs,
            memberAttrProbs = refinedBuoy.memberAttrProbs
        ).copy(engineName = name)
    }
}
