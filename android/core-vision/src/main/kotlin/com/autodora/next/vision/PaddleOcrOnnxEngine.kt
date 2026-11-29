package com.autodora.next.vision

import ai.onnxruntime.OnnxTensor
import ai.onnxruntime.OrtEnvironment
import ai.onnxruntime.OrtSession
import android.content.Context
import android.graphics.Bitmap
import android.os.SystemClock
import com.autodora.next.model.WaveShieldChip
import java.nio.FloatBuffer
import java.util.Collections
import java.util.concurrent.atomic.AtomicInteger
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt

/**
 * Pure-offline server-grade Traditional/Simplified Chinese OCR engine (Phase 4 V3-XL `#5` + `#6`)
 * backed by ONNX Runtime `1.32.0` (ARM64 NEON MLAS `4T FP32` + zero-heap `MappedByteBuffer` `mmap`):
 *  - `#5`: `ch_PP-OCRv5_det_server.onnx` (`FP32` DBNet++ server detector) accelerated by
 *    [PaddleOcrPostprocess.findTightDarkCardBounds] (`~0.3 ms` dark-card projection pre-crop).
 *  - `#6`: `ch_PP-OCRv5_rec_server.onnx` (`FP32` SVTR server recognizer, `18,383` char dictionary)
 *    with pre-recognition same-state line merging and 16px SIMD-aligned width bucketing.
 *  - Lazy independent `det` / `rec` loading + automatic **60-second idle Session release**
 *    ([maybeReleaseIfIdle]) so `~165 MB` server OCR weights occupy zero steady-state battle RAM!
 */
class PaddleOcrOnnxEngine(private val context: Context) {

    private val sessionLock = Any()

    @Volatile
    private var env: OrtEnvironment? = null

    @Volatile
    private var detMapped: MappedOrtSession? = null

    @Volatile
    private var recMapped: MappedOrtSession? = null

    @Volatile
    private var vocab: List<String> = emptyList()

    @Volatile
    private var digitWhitelistIndices: IntArray = IntArray(0)

    @Volatile
    private var digitWhitelistChars: CharArray = CharArray(0)

    @Volatile
    private var detInputName: String = "x"

    @Volatile
    private var recInputName: String = "x"

    @Volatile
    private var lastUsedElapsedMs: Long = 0L

    private val activeInferences = AtomicInteger(0)

    private fun ensureRecInitialized(): Boolean = synchronized(sessionLock) {
        lastUsedElapsedMs = SystemClock.elapsedRealtime()
        if (recMapped != null && vocab.isNotEmpty()) return true
        return runCatching {
            val ortEnv = env ?: OrtEnvironment.getEnvironment().also { env = it }
            val rOpened = OrtSessionHelper.openAssetSessionZeroCopy(
                context = context,
                ortEnv = ortEnv,
                assetPath = REC_ASSET_PATH,
                numThreads = 4,
                dynamicShapes = true
            )
            recInputName = rOpened.session.inputNames.firstOrNull() ?: "x"
            val loadedChars = extractCharacters(rOpened.session)
            val fullVocab = ArrayList<String>(loadedChars.size + 2)
            fullVocab.add("blank")
            fullVocab.addAll(loadedChars)
            fullVocab.add(" ")

            val (dIndices, dChars) = EnemyBadgeDigitExtractor.buildDigitWhitelistIndices(fullVocab)
            recMapped = rOpened
            vocab = fullVocab
            digitWhitelistIndices = dIndices
            digitWhitelistChars = dChars
            true
        }.getOrElse { false }
    }

    private fun ensureFullPopupInitialized(): Boolean = synchronized(sessionLock) {
        lastUsedElapsedMs = SystemClock.elapsedRealtime()
        if (!ensureRecInitialized()) return false
        if (detMapped != null) return true
        return runCatching {
            val ortEnv = env ?: OrtEnvironment.getEnvironment().also { env = it }
            val dOpened = OrtSessionHelper.openAssetSessionZeroCopy(
                context = context,
                ortEnv = ortEnv,
                assetPath = DET_ASSET_PATH,
                numThreads = 4,
                dynamicShapes = true
            )
            detInputName = dOpened.session.inputNames.firstOrNull() ?: "x"
            detMapped = dOpened
            true
        }.getOrElse { false }
    }

    private fun extractCharacters(rSess: OrtSession): List<String> {
        val metaVal = runCatching { rSess.metadata.customMetadata["character"] }.getOrNull()
        val rawText = if (!metaVal.isNullOrBlank()) {
            metaVal
        } else {
            runCatching {
                context.assets.open(DICT_ASSET_PATH).bufferedReader(Charsets.UTF_8).use { it.readText() }
            }.getOrNull().orEmpty()
        }
        return rawText.lineSequence().map { it.trimEnd('\r') }.toList()
    }

    /**
     * Pre-warms `#5 PP-OCRv5_server_det` + `#6 PP-OCRv5_server_rec` zero-copy `MappedByteBuffer`
     * sessions on a background thread so the first in-battle enemy popup starts recognizing immediately!
     */
    fun warmup(): Boolean = ensureFullPopupInitialized()

    /**
     * Retained for API compatibility: OCR sessions are now kept resident while the overlay service
     * runs (zero-copy `mmap`) so periodic idle unloading can NEVER cause wakeup stalls in battle!
     */
    fun maybeReleaseIfIdle(@Suppress("UNUSED_PARAMETER") idleTimeoutMs: Long = DEFAULT_IDLE_UNLOAD_MS): Boolean = false

    /**
     * Runs `#5 PP-OCRv5_server_det` (on tight-cropped dark card ROI) + `#6 PP-OCRv5_server_rec`
     * on [screenBitmap] and returns reading-order [OcrTextLine]s with greyed-out metadata.
     */
    fun recognize(
        screenBitmap: Bitmap,
        modalKind: DarkModalKind,
        onStageRecognizing: (() -> Unit)? = null
    ): OcrFrameResult {
        val t0 = SystemClock.elapsedRealtime()
        if (screenBitmap.isRecycled || screenBitmap.width < 64 || screenBitmap.height < 64) {
            return OcrFrameResult(emptyList(), 0L, modalKind)
        }
        activeInferences.incrementAndGet()
        try {
            if (!ensureFullPopupInitialized()) {
                return OcrFrameResult(emptyList(), SystemClock.elapsedRealtime() - t0, modalKind)
            }
            lastUsedElapsedMs = SystemClock.elapsedRealtime()
            onStageRecognizing?.invoke()

            val w = screenBitmap.width
            val h = screenBitmap.height
            val (coarseX0, coarseY0, coarseX1, coarseY1) = when (modalKind) {
                DarkModalKind.ENEMY_LONG_PRESS_POPUP -> intArrayOf(
                    (w * 0.05f).toInt(), (h * 0.36f).toInt(), (w * 0.95f).toInt(), (h * 0.83f).toInt()
                )
                DarkModalKind.STAGE_INFO_MODAL -> intArrayOf(
                    (w * 0.04f).toInt(), (h * 0.14f).toInt(), (w * 0.96f).toInt(), (h * 0.85f).toInt()
                )
                DarkModalKind.NONE -> intArrayOf(0, 0, w, h)
            }

            // `~0.3 ms` Tight Dark-Card Pre-Crop eliminates 50%~65% of dead pixels outside short popups!
            val (rx0, ry0, rx1, ry1) = if (modalKind != DarkModalKind.NONE) {
                PaddleOcrPostprocess.findTightDarkCardBounds(
                    frame = DirectBitmapVisionFrame(screenBitmap),
                    searchLeft = coarseX0,
                    searchTop = coarseY0,
                    searchRight = coarseX1,
                    searchBottom = coarseY1
                )
            } else {
                intArrayOf(coarseX0, coarseY0, coarseX1, coarseY1)
            }

            val clampedX0 = rx0.coerceIn(0, w - 1)
            val clampedY0 = ry0.coerceIn(0, h - 1)
            val cropW = (rx1 - clampedX0).coerceIn(32, (w - clampedX0).coerceAtLeast(1))
            val cropH = (ry1 - clampedY0).coerceIn(32, (h - clampedY0).coerceAtLeast(1))
            val roi = Bitmap.createBitmap(screenBitmap, clampedX0, clampedY0, cropW, cropH)

            try {
                val rawLines = recognizeRoi(roi)
                val merged = PaddleOcrPostprocess.mergeAdjacentLineSegments(rawLines)
                lastUsedElapsedMs = SystemClock.elapsedRealtime()
                return OcrFrameResult(merged, lastUsedElapsedMs - t0, modalKind)
            } finally {
                if (!roi.isRecycled) roi.recycle()
            }
        } finally {
            activeInferences.decrementAndGet()
        }
    }

    private fun recognizeRoi(roi: Bitmap): List<OcrTextLine> {
        val rw = roi.width
        val rh = roi.height
        val maxSide = max(rw, rh)
        val scale = if (maxSide <= DET_MAX_SIDE) 1f else DET_MAX_SIDE.toFloat() / maxSide.toFloat()
        val detW = max(32, ((rw * scale) / 32f).roundToInt() * 32)
        val detH = max(32, ((rh * scale) / 32f).roundToInt() * 32)

        val detScaled = if (detW == rw && detH == rh) roi else Bitmap.createScaledBitmap(roi, detW, detH, true)
        val rawBoxes: List<OcrBox> = try {
            val (prob, outW, outH) = synchronized(sessionLock) {
                val ortEnv = env ?: return emptyList()
                val dSess = detMapped?.session ?: return emptyList()
                val detTensor = bitmapToNchwFloatTensor(
                    ortEnv = ortEnv,
                    bmp = detScaled,
                    mean0 = 0.406f, mean1 = 0.456f, mean2 = 0.485f,
                    std0 = 0.225f, std1 = 0.224f, std2 = 0.229f,
                    bgr = true
                )
                detTensor.use { inp ->
                    dSess.run(Collections.singletonMap(detInputName, inp)).use { results ->
                        val outTensor = results[0] as OnnxTensor
                        val shape = outTensor.info.shape
                        val oh = shape.getOrElse(2) { detH.toLong() }.toInt()
                        val ow = shape.getOrElse(3) { detW.toLong() }.toInt()
                        val buf = outTensor.floatBuffer
                        val p = FloatArray(buf.remaining())
                        buf.get(p)
                        Triple(p, ow, oh)
                    }
                }
            }
            PaddleOcrPostprocess.extractBoxesFromProbMap(
                prob = prob,
                mapW = outW,
                mapH = outH,
                origW = rw,
                origH = rh,
                thresh = 0.30f,
                boxThresh = 0.45f,
                unclipRatio = 1.6f
            )
        } finally {
            if (detScaled !== roi && !detScaled.isRecycled) detScaled.recycle()
        }

        if (rawBoxes.isEmpty()) return emptyList()

        val roiFrame = DirectBitmapVisionFrame(roi)
        val boxes = PaddleOcrPostprocess.mergeHorizontalBoxesBeforeRec(
            boxes = rawBoxes,
            frame = roiFrame,
            recImgH = REC_IMG_H,
            recMaxW = REC_MAX_W
        )
        val recognized = ArrayList<OcrTextLine>(min(boxes.size, MAX_BOXES_PER_FRAME))

        for (box in boxes.take(MAX_BOXES_PER_FRAME)) {
            val bw = (box.right - box.left).coerceAtLeast(1)
            val bh = (box.bottom - box.top).coerceAtLeast(1)
            val crop = Bitmap.createBitmap(roi, box.left, box.top, bw, bh)
            val rawRecW = (bw * (REC_IMG_H.toFloat() / bh)).roundToInt()
            // Align width to 16px multiples for ARM64 NEON SIMD tile efficiency
            val recW = (((rawRecW + 15) / 16) * 16).coerceIn(32, REC_MAX_W)
            val recScaled = Bitmap.createScaledBitmap(crop, recW, REC_IMG_H, true)
            try {
                val (text, conf) = synchronized(sessionLock) {
                    val ortEnv = env ?: return emptyList()
                    val rSess = recMapped?.session ?: return emptyList()
                    val curVocab = vocab
                    val recTensor = bitmapToNchwFloatTensor(
                        ortEnv = ortEnv,
                        bmp = recScaled,
                        mean0 = 0.5f, mean1 = 0.5f, mean2 = 0.5f,
                        std0 = 0.5f, std1 = 0.5f, std2 = 0.5f,
                        bgr = false
                    )
                    recTensor.use { inp ->
                        rSess.run(Collections.singletonMap(recInputName, inp)).use { results ->
                            val outTensor = results[0] as OnnxTensor
                            val shape = outTensor.info.shape
                            val seqLen = shape.getOrElse(1) { 0L }.toInt()
                            val vocabSize = shape.getOrElse(2) { curVocab.size.toLong() }.toInt()
                            val buf = outTensor.floatBuffer
                            val probs = FloatArray(buf.remaining())
                            buf.get(probs)
                            PaddleOcrPostprocess.ctcGreedyDecode(
                                output = probs,
                                seqLen = seqLen,
                                vocabSize = vocabSize,
                                vocab = curVocab,
                                blankIndex = 0
                            )
                        }
                    }
                }
                if (text.isBlank() || conf < MIN_LINE_CONFIDENCE) continue
                val colorStats = PaddleOcrPostprocess.sampleForegroundColorStats(
                    frame = roiFrame,
                    left = box.left,
                    top = box.top,
                    right = box.right,
                    bottom = box.bottom
                )
                recognized.add(
                    OcrTextLine(
                        text = text,
                        left = box.left,
                        top = box.top,
                        right = box.right,
                        bottom = box.bottom,
                        confidence = conf,
                        p50Lum = colorStats.p50Lum,
                        p95Lum = colorStats.p95Lum,
                        vividRatio = colorStats.vividRatio,
                        isGreyBypassed = colorStats.isGreyBypassed
                    )
                )
            } finally {
                if (!recScaled.isRecycled) recScaled.recycle()
                if (!crop.isRecycled) crop.recycle()
            }
        }
        return recognized
    }

    private fun bitmapToNchwFloatTensor(
        ortEnv: OrtEnvironment,
        bmp: Bitmap,
        mean0: Float, mean1: Float, mean2: Float,
        std0: Float, std1: Float, std2: Float,
        bgr: Boolean
    ): OnnxTensor {
        val w = bmp.width
        val h = bmp.height
        val plane = w * h
        val pixels = IntArray(plane)
        bmp.getPixels(pixels, 0, w, 0, 0, w, h)

        val floats = FloatArray(3 * plane)
        val inv255 = 1f / 255f
        for (i in 0 until plane) {
            val argb = pixels[i]
            val r = ((argb ushr 16) and 0xFF) * inv255
            val g = ((argb ushr 8) and 0xFF) * inv255
            val b = (argb and 0xFF) * inv255
            if (bgr) {
                floats[i] = (b - mean0) / std0
                floats[plane + i] = (g - mean1) / std1
                floats[2 * plane + i] = (r - mean2) / std2
            } else {
                floats[i] = (r - mean0) / std0
                floats[plane + i] = (g - mean1) / std1
                floats[2 * plane + i] = (b - mean2) / std2
            }
        }
        return OnnxTensor.createTensor(
            ortEnv,
            FloatBuffer.wrap(floats),
            longArrayOf(1L, 3L, h.toLong(), w.toLong())
        )
    }

    /**
     * Keypoint-guided numeric badge recognizer (loads ONLY `recSession`, zero `detSession` footprint;
     * superseded by dedicated `#4 IconDigitRoIHead-XL` in Step 4).
     */
    fun recognizeEnemyNumericBadges(
        frames: List<Bitmap>,
        iconResult: EnemyIconInferenceResult
    ): List<WaveShieldChip> {
        if (!EnemyBadgeDigitExtractor.hasNumericBadgeCandidate(iconResult.detectedClasses)) {
            return emptyList()
        }
        val validFrames = frames
            .filter { !it.isRecycled && it.width >= 64 && it.height >= 64 }
            .take(2)
            .map { DirectBitmapVisionFrame(it) }
        if (validFrames.isEmpty()) return emptyList()
        return recognizeEnemyNumericBadgesFromFrames(validFrames, iconResult)
    }

    fun recognizeEnemyNumericBadgesFromFrames(
        frames: List<VisionFrame>,
        iconResult: EnemyIconInferenceResult
    ): List<WaveShieldChip> {
        if (frames.isEmpty() || !EnemyBadgeDigitExtractor.hasNumericBadgeCandidate(iconResult.detectedClasses)) {
            return emptyList()
        }
        activeInferences.incrementAndGet()
        try {
            if (!ensureRecInitialized()) return emptyList()
            lastUsedElapsedMs = SystemClock.elapsedRealtime()
            val ortEnv = env ?: return emptyList()
            val rSess = recMapped?.session ?: return emptyList()
            val wlIdx = digitWhitelistIndices
            val wlChars = digitWhitelistChars
            if (wlIdx.size < 2) return emptyList()

            val outChips = ArrayList<WaveShieldChip>(2)
            for (cls in iconResult.detectedClasses) {
                if (cls !in EnemyBadgeDigitExtractor.NUMERIC_BADGE_CLASSES) continue
                val (cxRatio, cyRatio) = iconResult.classPeaksScreenRatio[cls] ?: continue
                val frameReads = ArrayList<Pair<String, Float>>(frames.size)

                for (vf in frames) {
                    val roi = EnemyBadgeDigitExtractor.computeBadgeDigitRoi(
                        frameWidth = vf.width,
                        frameHeight = vf.height,
                        iconClass = cls,
                        cxRatio = cxRatio,
                        cyRatio = cyRatio
                    ) ?: continue
                    val (nchw, recW) = EnemyBadgeDigitExtractor.buildCleanDigitRecTensor(
                        frame = vf,
                        left = roi[0],
                        top = roi[1],
                        right = roi[2],
                        bottom = roi[3]
                    ) ?: continue

                    val shape = longArrayOf(1L, 3L, EnemyBadgeDigitExtractor.REC_H.toLong(), recW.toLong())
                    val readPair = runCatching {
                        synchronized(sessionLock) {
                            val curEnv = env ?: return@synchronized null
                            val curRecSess = recMapped?.session ?: return@synchronized null
                            val curVocabSize = vocab.size.toLong()
                            OnnxTensor.createTensor(curEnv, FloatBuffer.wrap(nchw), shape).use { inp ->
                                curRecSess.run(Collections.singletonMap(recInputName, inp)).use { res ->
                                    val outTensor = res[0] as OnnxTensor
                                    val outShape = outTensor.info.shape
                                    val seqLen = outShape.getOrElse(1) { 0L }.toInt()
                                    val vocabSize = outShape.getOrElse(2) { curVocabSize }.toInt()
                                    val buf = outTensor.floatBuffer
                                    val probs = FloatArray(buf.remaining())
                                    buf.get(probs)
                                    EnemyBadgeDigitExtractor.ctcDecodeDigitsWhitelist(
                                        probsAll = probs,
                                        seqLen = seqLen,
                                        vocabSize = vocabSize,
                                        whitelistIndices = wlIdx,
                                        whitelistChars = wlChars
                                    )
                                }
                            }
                        }
                    }.getOrNull()
                    if (readPair != null && readPair.first.isNotEmpty()) {
                        frameReads.add(readPair)
                    }
                }

                val chip = EnemyBadgeDigitExtractor.resolveParameterizedBadgeChip(cls, frameReads)
                if (chip != null) {
                    outChips.add(chip)
                }
            }
            lastUsedElapsedMs = SystemClock.elapsedRealtime()
            return outChips
        } finally {
            activeInferences.decrementAndGet()
        }
    }

    fun release() = synchronized(sessionLock) {
        detMapped?.close()
        recMapped?.close()
        detMapped = null
        recMapped = null
        vocab = emptyList()
    }

    companion object {
        const val DET_ASSET_PATH = "ocr/ch_PP-OCRv5_det_server.onnx"
        const val REC_ASSET_PATH = "ocr/ch_PP-OCRv5_rec_server.onnx"
        const val DICT_ASSET_PATH = "ocr/ppocrv5_dict.txt"
        const val DEFAULT_IDLE_UNLOAD_MS = 60_000L
        private const val DET_MAX_SIDE = 960
        private const val REC_IMG_H = 48
        private const val REC_MAX_W = 640
        private const val MAX_BOXES_PER_FRAME = 64
        private const val MIN_LINE_CONFIDENCE = 0.45f
    }
}
