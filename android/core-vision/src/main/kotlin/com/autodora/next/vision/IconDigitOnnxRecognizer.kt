package com.autodora.next.vision

import ai.onnxruntime.OnnxTensor
import ai.onnxruntime.OrtEnvironment
import android.content.Context
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.doubleOrNull
import kotlinx.serialization.json.intOrNull
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import java.nio.FloatBuffer
import java.util.Collections
import kotlin.math.exp
import kotlin.math.floor
import kotlin.math.roundToInt

data class IconDigitMetaConfig(
    val ops: List<String> = DEFAULT_OPS,
    val units: List<String> = DEFAULT_UNITS,
    val noDigitIndex: Int = 100,
    val minValueConfidence: Float = 0.55f
) {
    companion object {
        val DEFAULT_OPS = listOf("NONE", ">=", "=", "<=")
        val DEFAULT_UNITS = listOf("NONE", "COM", "NUM", "STEP", "PCT", "CD_IGNORE")

        fun fromJson(rawJson: String): IconDigitMetaConfig {
            if (rawJson.isBlank()) return IconDigitMetaConfig()
            return runCatching {
                val obj = Json.parseToJsonElement(rawJson).jsonObject
                val ops = obj["ops"]?.jsonArray?.map { it.jsonPrimitive.content }?.takeIf { it.isNotEmpty() } ?: DEFAULT_OPS
                val units = obj["units"]?.jsonArray?.map { it.jsonPrimitive.content }?.takeIf { it.isNotEmpty() } ?: DEFAULT_UNITS
                val noIdx = obj["no_digit_index"]?.jsonPrimitive?.intOrNull ?: 100
                val minConf = obj["min_value_confidence"]?.jsonPrimitive?.doubleOrNull?.toFloat() ?: 0.55f
                IconDigitMetaConfig(ops = ops, units = units, noDigitIndex = noIdx, minValueConfidence = minConf.coerceIn(0.30f, 0.98f))
            }.getOrElse { IconDigitMetaConfig() }
        }
    }
}

data class IconDigitPrediction(
    val digitValue: Int?,
    val valueConfidence: Float,
    val op: String,
    val opConfidence: Float,
    val unit: String,
    val unitConfidence: Float
) {
    val isCdIgnore: Boolean get() = unit == "CD_IGNORE"
    val hasValidNumber: Boolean get() = !isCdIgnore && digitValue != null && digitValue in 0..99
}

/**
 * `#4 IconDigitRoIHead-XL` (`3.38M` pure `FP32` ONNX) dedicated live-battle icon numeric & unit reader:
 *  - Crops `[x1_norm, y1_norm, x2_norm, y2_norm]` directly from native `1080p` [VisionFrame] into `[B, 3, 48, 64]`
 *    (zero `Bitmap` allocation, zero wakeup of `165 MB` `PP-OCRv5_server` during battle!).
 *  - Jointly predicts `0..99` integer value (`100 = NO_DIGIT`), comparison operator (`NONE / >= / = / <=`),
 *    and unit (`NONE / COM / NUM / STEP / PCT / CD_IGNORE`), cleanly rejecting enemy `CD 1..9` turn counters.
 */
class IconDigitOnnxRecognizer(
    private val context: Context,
    private val assetModelPath: String = DEFAULT_MODEL_ASSET_PATH,
    private val assetMetaPath: String = DEFAULT_META_ASSET_PATH
) {
    private val sessionLock = Any()

    @Volatile
    private var env: OrtEnvironment? = null

    @Volatile
    private var mappedSession: MappedOrtSession? = null

    @Volatile
    private var inputName: String = "digit_rois"

    @Volatile
    private var checkedAvailability: Boolean = false

    @Volatile
    private var assetAvailable: Boolean = false

    val metaConfig: IconDigitMetaConfig by lazy {
        val raw = runCatching {
            context.assets.open(assetMetaPath).bufferedReader(Charsets.UTF_8).use { it.readText() }
        }.getOrDefault("")
        IconDigitMetaConfig.fromJson(raw)
    }

    fun hasModel(): Boolean {
        if (!checkedAvailability) {
            checkedAvailability = true
            assetAvailable = runCatching {
                context.assets.list("models")?.contains(assetModelPath.substringAfterLast('/')) == true
            }.getOrDefault(false)
        }
        return assetAvailable
    }

    private fun ensureLoaded(): Boolean = synchronized(sessionLock) {
        if (mappedSession != null) return true
        if (!hasModel()) return false
        return runCatching {
            val ortEnv = env ?: OrtEnvironment.getEnvironment().also { env = it }
            val opened = OrtSessionHelper.openAssetSessionZeroCopy(
                context = context,
                ortEnv = ortEnv,
                assetPath = assetModelPath,
                numThreads = 4,
                dynamicShapes = true
            )
            inputName = opened.session.inputNames.firstOrNull() ?: "digit_rois"
            mappedSession = opened
            true
        }.getOrElse { false }
    }

    /**
     * Recognizes a batch of strip-normalized `[x1, y1, x2, y2]` icon boxes in a single batched ONNX pass (`~1 ms`).
     */
    fun recognizeStripBoxes(
        frame: VisionFrame,
        stripBoxes: List<FloatArray>,
        iconClasses: List<String>
    ): List<IconDigitPrediction?> {
        if (stripBoxes.isEmpty() || !ensureLoaded()) return List(stripBoxes.size) { null }

        val batchSize = stripBoxes.size
        val perRoiFloats = 3 * ROI_H * ROI_W
        val batchFloats = FloatArray(batchSize * perRoiFloats)
        for (b in 0 until batchSize) {
            val sb = stripBoxes[b]
            val cls = iconClasses.getOrElse(b) { "" }
            val roiTensor = cropStripBoxToRoiNchw(frame, sb, cls)
            System.arraycopy(roiTensor, 0, batchFloats, b * perRoiFloats, perRoiFloats)
        }

        return runCatching {
            val shape = longArrayOf(batchSize.toLong(), 3L, ROI_H.toLong(), ROI_W.toLong())
            synchronized(sessionLock) {
                val sess = mappedSession?.session ?: return List(stripBoxes.size) { null }
                val ortEnv = env ?: return List(stripBoxes.size) { null }
                OnnxTensor.createTensor(ortEnv, FloatBuffer.wrap(batchFloats), shape).use { tensor ->
                    sess.run(Collections.singletonMap(inputName, tensor)).use { result ->
                        @Suppress("UNCHECKED_CAST")
                        val valLogits = result[0].value as Array<FloatArray>
                        @Suppress("UNCHECKED_CAST")
                        val opLogits = result[1].value as Array<FloatArray>
                        @Suppress("UNCHECKED_CAST")
                        val unitLogits = result[2].value as Array<FloatArray>

                        List(batchSize) { b ->
                            decodeLogits(
                                valueLogits = valLogits[b],
                                opLogits = opLogits[b],
                                unitLogits = unitLogits[b],
                                config = metaConfig
                            )
                        }
                    }
                }
            }
        }.getOrElse { List(batchSize) { null } }
    }

    fun close() = synchronized(sessionLock) {
        mappedSession?.close()
        mappedSession = null
    }

    companion object {
        const val ROI_H = 48
        const val ROI_W = 64
        const val DEFAULT_MODEL_ASSET_PATH = "models/icon_digit_v3.onnx"
        const val DEFAULT_META_ASSET_PATH = "models/icon_digit_meta.json"

        private val RIGHT_SIDE_DIGIT_CLASSES = setOf(
            "ICON_DIGITAL_COUNT",
            "ICON_MAX_ELEM_ORBS",
            "ICON_ORB_GROUP_SIZE",
            "ICON_ELEM_BURST"
        )

        /**
         * Maps `[bx1, by1, bx2, by2]` in `[0, 1]` `upper_strip` coordinates back to full-screen [VisionFrame]
         * (`xScreen in [0.04..0.96], yScreen in [0.08..0.42]`), adds a 4% context margin (matching Python
         * `crop_badge_roi_64x48`), and bilinearly samples `[3, 48, 64]` NCHW `FP32` in `[0, 1]`.
         */
        fun cropStripBoxToRoiNchw(
            frame: VisionFrame,
            stripBoxNorm: FloatArray,
            iconClass: String = "",
            padFrac: Float = 0.04f
        ): FloatArray {
            val w = frame.width.coerceAtLeast(32)
            val h = frame.height.coerceAtLeast(32)
            val bx1 = stripBoxNorm.getOrElse(0) { 0f }.coerceIn(0f, 1f)
            val by1 = stripBoxNorm.getOrElse(1) { 0f }.coerceIn(0f, 1f)
            var bx2 = stripBoxNorm.getOrElse(2) { 1f }.coerceIn(bx1 + 0.01f, 1f)
            val by2 = stripBoxNorm.getOrElse(3) { 1f }.coerceIn(by1 + 0.01f, 1f)

            val sx1Base = (0.04f + bx1 * 0.92f) * w
            var sx2Base = (0.04f + bx2 * 0.92f) * w
            val sy1Base = (0.08f + by1 * 0.34f) * h
            val sy2Base = (0.08f + by2 * 0.34f) * h

            val boxPxW = (sx2Base - sx1Base).coerceAtLeast(4f)
            val boxPxH = (sy2Base - sy1Base).coerceAtLeast(4f)
            // If a right-side badge class (`[NUM] 17`) was localized tightly around just the square icon,
            // extend the right edge so the adjacent digits are included in the 64x48 RoI.
            if (iconClass in RIGHT_SIDE_DIGIT_CLASSES && (boxPxW / boxPxH) < 1.32f) {
                sx2Base = (sx2Base + boxPxW * 0.85f).coerceAtMost(w * 0.98f)
                bx2 = ((sx2Base / w - 0.04f) / 0.92f).coerceIn(bx1 + 0.01f, 1f)
            }

            val spanX = (sx2Base - sx1Base).coerceAtLeast(4f)
            val spanY = (sy2Base - sy1Base).coerceAtLeast(4f)
            val px0 = (sx1Base - spanX * padFrac).roundToInt().coerceIn(0, w - 2)
            val py0 = (sy1Base - spanY * padFrac).roundToInt().coerceIn(0, h - 2)
            val px1 = (sx2Base + spanX * padFrac).roundToInt().coerceIn(px0 + 2, w)
            val py1 = (sy2Base + spanY * padFrac).roundToInt().coerceIn(py0 + 2, h)

            val cropW = (px1 - px0).toFloat()
            val cropH = (py1 - py0).toFloat()
            val maxX = w - 1
            val maxY = h - 1
            val plane = ROI_H * ROI_W
            val out = FloatArray(3 * plane)
            val inv255 = 1f / 255f

            for (ry in 0 until ROI_H) {
                val sy = (py0 + (ry + 0.5f) * (cropH / ROI_H) - 0.5f).coerceIn(0f, maxY.toFloat())
                val y0 = floor(sy.toDouble()).toInt().coerceIn(0, maxY)
                val y1 = (y0 + 1).coerceAtMost(maxY)
                val wy1 = sy - y0
                val wy0 = 1f - wy1
                val rowOff = ry * ROI_W

                for (rx in 0 until ROI_W) {
                    val sx = (px0 + (rx + 0.5f) * (cropW / ROI_W) - 0.5f).coerceIn(0f, maxX.toFloat())
                    val x0 = floor(sx.toDouble()).toInt().coerceIn(0, maxX)
                    val x1 = (x0 + 1).coerceAtMost(maxX)
                    val wx1 = sx - x0
                    val wx0 = 1f - wx1

                    val p00 = frame.getArgb(x0, y0)
                    val p10 = frame.getArgb(x1, y0)
                    val p01 = frame.getArgb(x0, y1)
                    val p11 = frame.getArgb(x1, y1)
                    val w00 = wx0 * wy0
                    val w10 = wx1 * wy0
                    val w01 = wx0 * wy1
                    val w11 = wx1 * wy1

                    val rr = ((p00 ushr 16) and 0xFF) * w00 + ((p10 ushr 16) and 0xFF) * w10 +
                        ((p01 ushr 16) and 0xFF) * w01 + ((p11 ushr 16) and 0xFF) * w11
                    val gg = ((p00 ushr 8) and 0xFF) * w00 + ((p10 ushr 8) and 0xFF) * w10 +
                        ((p01 ushr 8) and 0xFF) * w01 + ((p11 ushr 8) and 0xFF) * w11
                    val bb = (p00 and 0xFF) * w00 + (p10 and 0xFF) * w10 +
                        (p01 and 0xFF) * w01 + (p11 and 0xFF) * w11

                    val idx = rowOff + rx
                    out[idx] = (rr * inv255).coerceIn(0f, 1f)
                    out[plane + idx] = (gg * inv255).coerceIn(0f, 1f)
                    out[2 * plane + idx] = (bb * inv255).coerceIn(0f, 1f)
                }
            }
            return out
        }

        fun decodeLogits(
            valueLogits: FloatArray,
            opLogits: FloatArray,
            unitLogits: FloatArray,
            config: IconDigitMetaConfig = IconDigitMetaConfig()
        ): IconDigitPrediction {
            val (valIdx, valProb) = argmaxSoftmax(valueLogits)
            val (opIdx, opProb) = argmaxSoftmax(opLogits)
            val (unitIdx, unitProb) = argmaxSoftmax(unitLogits)

            val opStr = config.ops.getOrElse(opIdx) { "NONE" }
            val unitStr = config.units.getOrElse(unitIdx) { "NONE" }
            val validVal = if (
                unitStr != "CD_IGNORE" &&
                valIdx != config.noDigitIndex &&
                valIdx in 0..99 &&
                valProb >= config.minValueConfidence
            ) {
                valIdx
            } else {
                null
            }
            return IconDigitPrediction(
                digitValue = validVal,
                valueConfidence = valProb,
                op = opStr,
                opConfidence = opProb,
                unit = unitStr,
                unitConfidence = unitProb
            )
        }

        private fun argmaxSoftmax(logits: FloatArray): Pair<Int, Float> {
            if (logits.isEmpty()) return 0 to 0f
            var bestIdx = 0
            var maxL = logits[0]
            for (i in 1 until logits.size) {
                if (logits[i] > maxL) {
                    maxL = logits[i]
                    bestIdx = i
                }
            }
            var sumExp = 0.0
            for (l in logits) {
                sumExp += exp((l - maxL).toDouble())
            }
            val prob = (1.0 / sumExp.coerceAtLeast(1e-9)).toFloat()
            return bestIdx to prob
        }
    }
}
