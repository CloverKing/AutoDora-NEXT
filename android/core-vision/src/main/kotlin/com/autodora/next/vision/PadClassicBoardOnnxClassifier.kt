package com.autodora.next.vision

import ai.onnxruntime.OnnxTensor
import ai.onnxruntime.OrtEnvironment
import android.content.Context
import android.graphics.Bitmap
import com.autodora.next.model.BoardGeometry
import com.autodora.next.model.Element
import com.autodora.next.model.HazardBits
import com.autodora.next.model.TileFlagBits
import com.autodora.next.model.Variant
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.doubleOrNull
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import java.io.File
import java.nio.FloatBuffer
import java.util.Collections

/**
 * Shared Classic Puzzle & Dragons (パズル＆ドラゴンズ / 智龙迷城) 25-dim ONNX tensor schema
 * matching `ml/pad_classic_schema.py` & `PadClassicBoardNetV1`.
 *
 * Strictly isolated from Tower of Saviors (47-dim) and Puzzle & Dragons 0 (21-dim).
 */
object PadClassicOrbNetSchema {
    const val INPUT_SIZE = 64
    const val NUM_IS_BOARD = 1
    const val NUM_ELEMENTS = 12
    const val NUM_FLAGS = 12
    const val OUTPUT_DIM = NUM_IS_BOARD + NUM_ELEMENTS + NUM_FLAGS // 25

    const val OFFSET_IS_BOARD = 0
    const val OFFSET_ELEMENT = 1
    const val OFFSET_FLAGS = 13

    val ELEMENT_MAP = arrayOf(
        Element.WATER,          // 0
        Element.FIRE,           // 1
        Element.WOOD,           // 2
        Element.LIGHT,          // 3
        Element.DARK,           // 4
        Element.HEART,          // 5
        Element.JAMMER,         // 6
        Element.POISON,         // 7
        Element.MORTAL_POISON,  // 8
        Element.BOMB,           // 9
        Element.HIDDEN,         // 10
        Element.UNKNOWN         // 11
    )

    val FLAG_NAMES = arrayOf(
        "ENHANCED",     // 0
        "MINUS",        // 1
        "LOCKED",       // 2
        "BLIND",        // 3
        "SUPER_BLIND",  // 4
        "THORN",        // 5
        "NAIL",         // 6
        "COMBO_DROP",   // 7
        "UNMATCHABLE",  // 8
        "CLOUD",        // 9
        "TAPE",         // 10
        "ROULETTE"      // 11
    )

    const val FLAG_IDX_ENHANCED = 0
    const val FLAG_IDX_MINUS = 1
    const val FLAG_IDX_LOCKED = 2
    const val FLAG_IDX_BLIND = 3
    const val FLAG_IDX_SUPER_BLIND = 4
    const val FLAG_IDX_THORN = 5
    const val FLAG_IDX_NAIL = 6
    const val FLAG_IDX_COMBO_DROP = 7
    const val FLAG_IDX_UNMATCHABLE = 8
    const val FLAG_IDX_CLOUD = 9
    const val FLAG_IDX_TAPE = 10
    const val FLAG_IDX_ROULETTE = 11
}

data class PadClassicOnnxThresholds(
    val isBoardMinProb: Float = 0.50f,
    val flagThresholds: FloatArray = floatArrayOf(
        0.72f, // ENHANCED (+)
        0.74f, // MINUS (-)
        0.74f, // LOCKED
        0.72f, // BLIND
        0.72f, // SUPER_BLIND
        0.76f, // THORN
        0.76f, // NAIL
        0.76f, // COMBO_DROP
        0.76f, // UNMATCHABLE
        0.72f, // CLOUD
        0.72f, // TAPE
        0.70f  // ROULETTE
    )
) {
    fun thresholdFor(flagIdx: Int): Float =
        flagThresholds.getOrElse(flagIdx) { 0.78f }
}

data class PadClassicCellOnnxPrediction(
    val isBoardProb: Float,
    val element: Element,
    val elementConfidence: Float,
    val elementProbs: FloatArray,
    val flagProbs: FloatArray
) {
    fun toVariant(thresholds: PadClassicOnnxThresholds): Variant = when {
        flagProbs[PadClassicOrbNetSchema.FLAG_IDX_NAIL] >= thresholds.thresholdFor(PadClassicOrbNetSchema.FLAG_IDX_NAIL) ->
            Variant.NAIL
        flagProbs[PadClassicOrbNetSchema.FLAG_IDX_COMBO_DROP] >= thresholds.thresholdFor(PadClassicOrbNetSchema.FLAG_IDX_COMBO_DROP) ->
            Variant.COMBO_DROP
        flagProbs[PadClassicOrbNetSchema.FLAG_IDX_ENHANCED] >= thresholds.thresholdFor(PadClassicOrbNetSchema.FLAG_IDX_ENHANCED) ->
            Variant.ENCHANTED
        else -> Variant.NORMAL
    }

    fun isUnmatchableFlag(thresholds: PadClassicOnnxThresholds): Boolean =
        flagProbs[PadClassicOrbNetSchema.FLAG_IDX_UNMATCHABLE] >= thresholds.thresholdFor(PadClassicOrbNetSchema.FLAG_IDX_UNMATCHABLE)

    fun toHazardBits(thresholds: PadClassicOnnxThresholds): Int {
        var bits = HazardBits.NONE
        if (flagProbs[PadClassicOrbNetSchema.FLAG_IDX_MINUS] >= thresholds.thresholdFor(PadClassicOrbNetSchema.FLAG_IDX_MINUS)) {
            bits = bits or HazardBits.PAD_MINUS
        }
        if (flagProbs[PadClassicOrbNetSchema.FLAG_IDX_LOCKED] >= thresholds.thresholdFor(PadClassicOrbNetSchema.FLAG_IDX_LOCKED)) {
            bits = bits or HazardBits.PAD_LOCKED
        }
        if (flagProbs[PadClassicOrbNetSchema.FLAG_IDX_SUPER_BLIND] >= thresholds.thresholdFor(PadClassicOrbNetSchema.FLAG_IDX_SUPER_BLIND)) {
            bits = bits or HazardBits.PAD_SUPER_BLIND
        } else if (flagProbs[PadClassicOrbNetSchema.FLAG_IDX_BLIND] >= thresholds.thresholdFor(PadClassicOrbNetSchema.FLAG_IDX_BLIND)) {
            bits = bits or HazardBits.PAD_BLIND
        }
        if (flagProbs[PadClassicOrbNetSchema.FLAG_IDX_THORN] >= thresholds.thresholdFor(PadClassicOrbNetSchema.FLAG_IDX_THORN)) {
            bits = bits or HazardBits.THORN
        }
        return bits
    }

    fun toTileFlags(thresholds: PadClassicOnnxThresholds): Int {
        var bits = TileFlagBits.NONE
        if (flagProbs[PadClassicOrbNetSchema.FLAG_IDX_CLOUD] >= thresholds.thresholdFor(PadClassicOrbNetSchema.FLAG_IDX_CLOUD)) {
            bits = bits or TileFlagBits.PAD_CLOUD
        }
        if (flagProbs[PadClassicOrbNetSchema.FLAG_IDX_TAPE] >= thresholds.thresholdFor(PadClassicOrbNetSchema.FLAG_IDX_TAPE)) {
            bits = bits or TileFlagBits.PAD_TAPE
        }
        if (flagProbs[PadClassicOrbNetSchema.FLAG_IDX_ROULETTE] >= thresholds.thresholdFor(PadClassicOrbNetSchema.FLAG_IDX_ROULETTE)) {
            bits = bits or TileFlagBits.PAD_ROULETTE
        }
        return bits
    }
}

/**
 * Dedicated On-Device ONNX Runtime (`4T ARM64 NEON FP32 + mmap`) classifier for Classic Puzzle & Dragons.
 * Dynamically supports `5x4`, `6x5`, and `7x6` grids in a single pure-FP32 model
 * (`models/pad_classic_board_v1.onnx`), strictly isolated from TOS and P&D 0 models.
 */
class PadClassicBoardOnnxClassifier(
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
    private var loadedSourceKey: String? = null

    @Volatile
    private var inputName: String = "dual_board"

    @Volatile
    private var checkedAvailability: Boolean = false

    @Volatile
    private var assetAvailable: Boolean = false

    val thresholds: PadClassicOnnxThresholds by lazy {
        runCatching {
            val raw = context.assets.open(assetMetaPath).bufferedReader(Charsets.UTF_8).use { it.readText() }
            parseThresholdsJson(raw)
        }.getOrElse { PadClassicOnnxThresholds() }
    }

    fun hasModel(customModelFile: File? = null): Boolean {
        if (customModelFile != null && customModelFile.exists() && customModelFile.length() > 0L) {
            return true
        }
        if (!checkedAvailability) {
            checkedAvailability = true
            val list = runCatching { context.assets.list("models")?.toSet() ?: emptySet() }.getOrDefault(emptySet())
            val fileName = assetModelPath.substringAfterLast('/')
            assetAvailable = fileName in list
        }
        return assetAvailable
    }

    fun predictDualBoard(
        frameA: VisionFrame,
        frameB: VisionFrame,
        geometry: BoardGeometry,
        customModelFile: File? = null
    ): List<PadClassicCellOnnxPrediction>? {
        val activeSession = ensureSession(customModelFile) ?: return null
        val rows = geometry.rows.coerceIn(3, 8)
        val cols = geometry.cols.coerceIn(3, 8)
        val nCells = rows * cols
        val outH = rows * PadClassicOrbNetSchema.INPUT_SIZE
        val outW = cols * PadClassicOrbNetSchema.INPUT_SIZE

        val inputData = DualBoardPreprocessor.fillDualBoardNchw(frameA, frameB, geometry)
        val ortEnv = env ?: OrtEnvironment.getEnvironment()
        val shape = longArrayOf(1L, 6L, outH.toLong(), outW.toLong())

        return runCatching {
            OnnxTensor.createTensor(ortEnv, FloatBuffer.wrap(inputData), shape).use { tensor ->
                activeSession.session.run(Collections.singletonMap(inputName, tensor)).use { results ->
                    val raw = results[0].value
                    decodeOutput(raw, nCells)
                }
            }
        }.getOrNull()
    }

    fun predictBitmaps(
        frames: List<Bitmap>,
        geometry: BoardGeometry,
        customModelFile: File? = null
    ): List<PadClassicCellOnnxPrediction>? {
        if (frames.isEmpty()) return null
        return predictDualBoard(
            DirectBitmapVisionFrame(frames.first()),
            DirectBitmapVisionFrame(frames.last()),
            geometry,
            customModelFile
        )
    }

    fun close() {
        synchronized(sessionLock) {
            mappedSession?.close()
            mappedSession = null
            loadedSourceKey = null
        }
    }

    private fun ensureSession(customModelFile: File?): MappedOrtSession? {
        if (!hasModel(customModelFile)) return null
        val useCustom = customModelFile != null && customModelFile.exists() && customModelFile.length() > 0L
        val targetKey = if (useCustom) "file:${customModelFile!!.absolutePath}:${customModelFile.lastModified()}" else "asset:$assetModelPath"

        mappedSession?.let { existing ->
            if (loadedSourceKey == targetKey) return existing
        }

        synchronized(sessionLock) {
            mappedSession?.let { existing ->
                if (loadedSourceKey == targetKey) return existing
            }
            mappedSession?.close()
            mappedSession = null
            val ortEnv = env ?: OrtEnvironment.getEnvironment().also { env = it }
            val opened = runCatching {
                if (useCustom) {
                    OrtSessionHelper.openFileSession(ortEnv, customModelFile!!, dynamicShapes = true)
                } else {
                    OrtSessionHelper.openAssetSessionZeroCopy(context, ortEnv, assetModelPath, dynamicShapes = true)
                }
            }.getOrNull() ?: return null

            inputName = opened.session.inputNames.firstOrNull() ?: "dual_board"
            mappedSession = opened
            loadedSourceKey = targetKey
            return opened
        }
    }

    private fun decodeOutput(raw: Any?, expectedCells: Int): List<PadClassicCellOnnxPrediction>? {
        @Suppress("UNCHECKED_CAST")
        val batch = raw as? Array<Array<FloatArray>> ?: return null
        val cells = batch.firstOrNull() ?: return null
        if (cells.size != expectedCells) return null
        val out = ArrayList<PadClassicCellOnnxPrediction>(expectedCells)
        for (i in 0 until expectedCells) {
            val row = cells[i]
            if (row.size < PadClassicOrbNetSchema.OUTPUT_DIM) return null
            out.add(decodeCellVector(row))
        }
        return out
    }

    companion object {
        const val DEFAULT_MODEL_ASSET_PATH = "models/pad_classic_board_v1.onnx"
        const val DEFAULT_META_ASSET_PATH = "models/pad_classic_board_meta.json"

        fun decodeCellVector(row: FloatArray): PadClassicCellOnnxPrediction {
            val isBoard = row[PadClassicOrbNetSchema.OFFSET_IS_BOARD].coerceIn(0f, 1f)
            val elemProbs = FloatArray(PadClassicOrbNetSchema.NUM_ELEMENTS)
            var bestIdx = 0
            var bestProb = -1f
            for (k in 0 until PadClassicOrbNetSchema.NUM_ELEMENTS) {
                val p = row[PadClassicOrbNetSchema.OFFSET_ELEMENT + k].coerceIn(0f, 1f)
                elemProbs[k] = p
                if (p > bestProb) {
                    bestProb = p
                    bestIdx = k
                }
            }
            val flagProbs = FloatArray(PadClassicOrbNetSchema.NUM_FLAGS) { k ->
                row[PadClassicOrbNetSchema.OFFSET_FLAGS + k].coerceIn(0f, 1f)
            }
            return PadClassicCellOnnxPrediction(
                isBoardProb = isBoard,
                element = PadClassicOrbNetSchema.ELEMENT_MAP[bestIdx],
                elementConfidence = bestProb.coerceIn(0f, 1f),
                elementProbs = elemProbs,
                flagProbs = flagProbs
            )
        }

        fun parseThresholdsJson(rawJson: String): PadClassicOnnxThresholds {
            val base = PadClassicOnnxThresholds()
            return runCatching {
                val obj = Json.parseToJsonElement(rawJson).jsonObject
                val isBoardMin = obj["is_board_threshold"]?.jsonPrimitive?.doubleOrNull?.toFloat()
                    ?: base.isBoardMinProb
                val fObj = obj["flag_thresholds"]?.jsonObject
                val arr = base.flagThresholds.copyOf()
                if (fObj != null) {
                    PadClassicOrbNetSchema.FLAG_NAMES.forEachIndexed { idx, name ->
                        fObj[name]?.jsonPrimitive?.doubleOrNull?.let { arr[idx] = it.toFloat() }
                    }
                }
                PadClassicOnnxThresholds(isBoardMinProb = isBoardMin, flagThresholds = arr)
            }.getOrElse { base }
        }

        /**
         * Infers an attribute-level bitmask (`unmatchableElementsMask`) when >= 2 cells (and >= 50%)
         * of a basic attribute are flagged as `UNMATCHABLE` (消せないドロップ red-X overlay).
         */
        fun inferUnmatchableElementsMask(
            preds: List<PadClassicCellOnnxPrediction>,
            thresholds: PadClassicOnnxThresholds
        ): Int {
            val totalByEl = IntArray(6)
            val unmByEl = IntArray(6)
            for (p in preds) {
                if (p.element.isBasicElement) {
                    val c = p.element.code
                    totalByEl[c]++
                    if (p.isUnmatchableFlag(thresholds)) unmByEl[c]++
                }
            }
            var mask = 0
            for (c in 0 until 6) {
                if (unmByEl[c] >= 2 && unmByEl[c] * 2 >= totalByEl[c]) {
                    mask = mask or (1 shl c)
                }
            }
            return mask
        }
    }
}
