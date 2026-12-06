package com.autodora.next.vision

import ai.onnxruntime.OnnxTensor
import ai.onnxruntime.OrtEnvironment
import android.content.Context
import android.graphics.Bitmap
import com.autodora.next.model.BoardGeometry
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.doubleOrNull
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import java.io.File
import java.nio.FloatBuffer
import java.util.Collections
import kotlin.math.floor

/**
 * Pure Kotlin dual-frame NCHW preprocessor for Stage 2A `BoardMasterGridNet`:
 * bilinearly resamples `(frameA, frameB)` across any dynamic `(cols, rows)` board geometry
 * into `[1, 6, rows * 64, cols * 64]` Float32 `[0, 1]` in exact NCHW planar layout
 * `[R_a, G_a, B_a, R_b, G_b, B_b]`.
 */
object DualBoardPreprocessor {

    fun fillDualBoardNchw(
        frameA: VisionFrame,
        frameB: VisionFrame,
        geometry: BoardGeometry,
        brightnessGain: Float = 1.0f
    ): FloatArray {
        val cols = geometry.cols.coerceIn(3, 8)
        val rows = geometry.rows.coerceIn(3, 8)
        val cellPx = OrbNetSchema.INPUT_SIZE
        val outH = rows * cellPx
        val outW = cols * cellPx
        val planeSize = outH * outW
        val buf = FloatArray(6 * planeSize)

        val cw = geometry.cellWidth
        val ch = geometry.cellHeight
        val gain = brightnessGain.coerceIn(1.0f, 2.10f)
        val inv255 = 1f / 255f

        writeRectRgbPlanes(
            frameA, geometry.leftPx, geometry.topPx, cw * cols, ch * rows,
            outH, outW, gain, inv255, buf, planeOffset = 0, planeSize = planeSize
        )
        writeRectRgbPlanes(
            frameB, geometry.leftPx, geometry.topPx, cw * cols, ch * rows,
            outH, outW, gain, inv255, buf, planeOffset = 3 * planeSize, planeSize = planeSize
        )
        return buf
    }

    /**
     * Crops and resamples the 6-member Team Portrait Bar `[leftPx..rightPx] x [topPx - 1.50*ch .. topPx - 0.38*ch]`
     * into `[1, 6, 72, 384]` NCHW Float32 `[0, 1]` for `#87` Member Starting Buoy detection.
     * Returns `null` when `cols != 6` or the portrait strip lies outside the accessible frame band.
     */
    fun fillTeamBarNchw(
        frameA: VisionFrame,
        frameB: VisionFrame,
        geometry: BoardGeometry,
        brightnessGain: Float = 1.0f
    ): FloatArray? {
        if (geometry.cols != 6) return null
        val ch = geometry.cellHeight
        val cw = geometry.cellWidth
        val topY = geometry.topPx - OrbNetSchema.TEAM_BAR_TOP_CELL_RATIO * ch
        val botY = geometry.topPx - OrbNetSchema.TEAM_BAR_BOTTOM_CELL_RATIO * ch
        if (botY <= frameA.minAccessibleY.toFloat() + 8f || topY >= frameA.height - 8f) return null
        if (botY - topY < 8f) return null

        val outH = OrbNetSchema.TEAM_BAR_HEIGHT
        val outW = OrbNetSchema.TEAM_BAR_WIDTH
        val planeSize = outH * outW
        val buf = FloatArray(6 * planeSize)
        val gain = brightnessGain.coerceIn(1.0f, 1.50f)
        val inv255 = 1f / 255f
        val rectW = cw * 6f
        val rectH = botY - topY

        writeRectRgbPlanes(frameA, geometry.leftPx, topY, rectW, rectH, outH, outW, gain, inv255, buf, 0, planeSize)
        writeRectRgbPlanes(frameB, geometry.leftPx, topY, rectW, rectH, outH, outW, gain, inv255, buf, 3 * planeSize, planeSize)
        return buf
    }

    private fun writeRectRgbPlanes(
        frame: VisionFrame,
        rectLeft: Float,
        rectTop: Float,
        rectW: Float,
        rectH: Float,
        outH: Int,
        outW: Int,
        gain: Float,
        inv255: Float,
        dst: FloatArray,
        planeOffset: Int,
        planeSize: Int
    ) {
        val maxX = frame.width - 1
        val maxY = frame.height - 1

        val rOff = planeOffset
        val gOff = planeOffset + planeSize
        val bOff = planeOffset + 2 * planeSize
        val stepX = rectW / outW
        val stepY = rectH / outH

        if (stepX > 1.35f && stepY > 1.35f) {
            // 2x2 sub-cell box-area anti-aliased downsampling for 1080p/1200p/1440p screens (~3x decimation),
            // eliminating specular Moire aliasing that otherwise mimics corner medallions on normal orbs!
            val qx = stepX * 0.25f
            val qy = stepY * 0.25f
            val inv4 = 0.25f * inv255 * gain
            for (py in 0 until outH) {
                val cy = rectTop + (py + 0.5f) * stepY - 0.5f
                val ya = (cy - qy).toInt().coerceIn(0, maxY)
                val yb = (cy + qy).toInt().coerceIn(0, maxY)
                val rowBase = py * outW
                for (px in 0 until outW) {
                    val cx = rectLeft + (px + 0.5f) * stepX - 0.5f
                    val xa = (cx - qx).toInt().coerceIn(0, maxX)
                    val xb = (cx + qx).toInt().coerceIn(0, maxX)
                    val p00 = frame.getArgb(xa, ya)
                    val p10 = frame.getArgb(xb, ya)
                    val p01 = frame.getArgb(xa, yb)
                    val p11 = frame.getArgb(xb, yb)
                    val rr = ((p00 ushr 16) and 0xFF) + ((p10 ushr 16) and 0xFF) + ((p01 ushr 16) and 0xFF) + ((p11 ushr 16) and 0xFF)
                    val gg = ((p00 ushr 8) and 0xFF) + ((p10 ushr 8) and 0xFF) + ((p01 ushr 8) and 0xFF) + ((p11 ushr 8) and 0xFF)
                    val bb = (p00 and 0xFF) + (p10 and 0xFF) + (p01 and 0xFF) + (p11 and 0xFF)
                    val pixIdx = rowBase + px
                    dst[rOff + pixIdx] = (rr * inv4).coerceIn(0f, 1f)
                    dst[gOff + pixIdx] = (gg * inv4).coerceIn(0f, 1f)
                    dst[bOff + pixIdx] = (bb * inv4).coerceIn(0f, 1f)
                }
            }
            return
        }

        for (py in 0 until outH) {
            val sy = (rectTop + ((py + 0.5f) / outH) * rectH - 0.5f).coerceIn(0f, maxY.toFloat())
            val y0 = floor(sy.toDouble()).toInt().coerceIn(0, maxY)
            val y1 = (y0 + 1).coerceAtMost(maxY)
            val wy1 = sy - y0
            val wy0 = 1f - wy1
            val rowBase = py * outW

            for (px in 0 until outW) {
                val sx = (rectLeft + ((px + 0.5f) / outW) * rectW - 0.5f).coerceIn(0f, maxX.toFloat())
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

                val rr = ((p00 ushr 16) and 0xFF) * w00 +
                    ((p10 ushr 16) and 0xFF) * w10 +
                    ((p01 ushr 16) and 0xFF) * w01 +
                    ((p11 ushr 16) and 0xFF) * w11
                val gg = ((p00 ushr 8) and 0xFF) * w00 +
                    ((p10 ushr 8) and 0xFF) * w10 +
                    ((p01 ushr 8) and 0xFF) * w01 +
                    ((p11 ushr 8) and 0xFF) * w11
                val bb = (p00 and 0xFF) * w00 +
                    (p10 and 0xFF) * w10 +
                    (p01 and 0xFF) * w01 +
                    (p11 and 0xFF) * w11

                val pixIdx = rowBase + px
                dst[rOff + pixIdx] = (rr * inv255 * gain).coerceIn(0f, 1f)
                dst[gOff + pixIdx] = (gg * inv255 * gain).coerceIn(0f, 1f)
                dst[bOff + pixIdx] = (bb * inv255 * gain).coerceIn(0f, 1f)
            }
        }
    }

    fun parseFusionConfigJson(rawJson: String): HybridFusionConfig {
        val base = HybridFusionConfig()
        return runCatching {
            val obj = Json.parseToJsonElement(rawJson).jsonObject
            val hObj = obj["hazard_thresholds"]?.jsonObject
            val oObj = obj["tile_overlay_thresholds"]?.jsonObject
            val eObj = obj["extra_state_thresholds"]?.jsonObject
            val buoyTh = obj["member_buoy_threshold"]?.jsonPrimitive?.doubleOrNull?.toFloat()
                ?: base.acceptMemberBuoyProb
            val hArr = base.hazardThresholds.copyOf()
            val oArr = base.overlayThresholds.copyOf()
            val eArr = base.extraStateThresholds.copyOf()
            if (hObj != null) {
                OrbNetSchema.HAZARD_NAMES.forEachIndexed { idx, name ->
                    hObj[name]?.jsonPrimitive?.doubleOrNull?.let { hArr[idx] = it.toFloat() }
                }
            }
            if (oObj != null) {
                OrbNetSchema.TILE_OVERLAY_NAMES.forEachIndexed { idx, name ->
                    oObj[name]?.jsonPrimitive?.doubleOrNull?.let { oArr[idx] = it.toFloat() }
                }
            }
            if (eObj != null) {
                OrbNetSchema.EXTRA_STATE_NAMES.forEachIndexed { idx, name ->
                    eObj[name]?.jsonPrimitive?.doubleOrNull?.let { eArr[idx] = it.toFloat() }
                }
            }
            base.copy(
                acceptMemberBuoyProb = buoyTh,
                hazardThresholds = hArr,
                overlayThresholds = oArr,
                extraStateThresholds = eArr
            )
        }.getOrElse { base }
    }
}

data class BoardMasterEnsembleOutput(
    val primaryPreds: List<CellModelPrediction>,
    val v2RealPreds: List<CellModelPrediction>? = null,
    val memberBuoyProbs: FloatArray? = null,
    val memberAttrProbs: Array<FloatArray>? = null
)

/**
 * On-device ONNX Runtime (ARM64 NEON MLAS 4T FP32) dual-head full-board inference engine:
 *  - Preferred V4 (`board_master_v4.onnx`, `10.67M` FP32): single shared backbone outputting BOTH
 *    `cell_probs` (`Head-A Full-Spectrum`) AND `cell_probs_real` (`Head-B Pure-Real Conservative`)
 *    in ONE forward pass (`~4.7x` faster, zero second ONNX session!).
 *  - Legacy fallback: `#1A BoardMasterGridNetV3-XL` (`board_master_v3.onnx`) + `#1B BoardMasterV2-Real`
 *    (`board_master_v2.onnx`).
 * Dynamically supports both `6x5` (30 cells) and `6x8` Weijian (48 cells) boards.
 */
class BoardMasterOnnxClassifier(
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
    private var mappedV2Session: MappedOrtSession? = null

    @Volatile
    private var loadedSourceKey: String? = null

    @Volatile
    private var inputName: String = "dual_board"

    @Volatile
    private var hasTeamBarInput: Boolean = false

    @Volatile
    private var hasMemberBuoyOutput: Boolean = false

    @Volatile
    private var hasEmbeddedRealHead: Boolean = false

    @Volatile
    private var v2InputName: String = "dual_board"

    @Volatile
    private var checkedAvailability: Boolean = false

    @Volatile
    private var assetAvailable: Boolean = false

    @Volatile
    private var v2ComplementAvailable: Boolean = false

    @Volatile
    private var resolvedAssetPath: String? = null

    val fusionConfig: HybridFusionConfig by lazy {
        runCatching {
            val raw = context.assets.open(assetMetaPath).bufferedReader(Charsets.UTF_8).use { it.readText() }
            DualBoardPreprocessor.parseFusionConfigJson(raw)
        }.getOrElse { HybridFusionConfig() }
    }

    fun hasModel(customModelFile: File? = null): Boolean {
        if (customModelFile != null && customModelFile.exists() && customModelFile.length() > 0L) {
            return true
        }
        if (!checkedAvailability) {
            checkedAvailability = true
            val list = runCatching { context.assets.list("models")?.toSet() ?: emptySet() }.getOrDefault(emptySet())
            val primary = assetModelPath.substringAfterLast('/')
            resolvedAssetPath = when {
                primary in list -> assetModelPath
                "board_master_v4.onnx" in list -> "models/board_master_v4.onnx"
                "board_master_v3.onnx" in list -> "models/board_master_v3.onnx"
                "board_master_v2.onnx" in list -> "models/board_master_v2.onnx"
                else -> null
            }
            val isEmbeddedDualHead = resolvedAssetPath?.endsWith("board_master_v4.onnx") == true
            v2ComplementAvailable = !isEmbeddedDualHead &&
                "board_master_v2.onnx" in list &&
                resolvedAssetPath != "models/board_master_v2.onnx"
            assetAvailable = resolvedAssetPath != null
        }
        return assetAvailable
    }

    fun hasV2Complement(customModelFile: File? = null): Boolean {
        if (customModelFile != null && customModelFile.exists() && customModelFile.length() > 0L) return false
        hasModel(null)
        return v2ComplementAvailable
    }

    private fun ensureLoaded(customModelFile: File? = null): Boolean = synchronized(sessionLock) {
        val validCustom = customModelFile?.takeIf { it.exists() && it.length() > 0L }
        val activeAsset = resolvedAssetPath ?: assetModelPath
        val targetKey = validCustom?.absolutePath ?: "asset:$activeAsset"
        if (mappedSession != null && loadedSourceKey == targetKey) return true
        if (!hasModel(validCustom)) return false
        val finalAsset = resolvedAssetPath ?: assetModelPath
        close()
        return runCatching {
            val ortEnv = env ?: OrtEnvironment.getEnvironment().also { env = it }
            val opened = if (validCustom != null) {
                OrtSessionHelper.openFileSession(ortEnv, validCustom, numThreads = 4, dynamicShapes = true)
            } else {
                OrtSessionHelper.openAssetSessionZeroCopy(context, ortEnv, finalAsset, numThreads = 4, dynamicShapes = true)
            }
            inputName = opened.session.inputNames.firstOrNull() ?: "dual_board"
            hasTeamBarInput = "team_bar" in opened.session.inputNames
            hasMemberBuoyOutput = "member_buoy_probs" in opened.session.outputNames
            hasEmbeddedRealHead = "cell_probs_real" in opened.session.outputNames
            mappedSession = opened
            if (validCustom == null && v2ComplementAvailable) {
                runCatching {
                    val openedV2 = OrtSessionHelper.openAssetSessionZeroCopy(
                        context, ortEnv, V2_COMPLEMENT_ASSET_PATH, numThreads = 4, dynamicShapes = true
                    )
                    v2InputName = openedV2.session.inputNames.firstOrNull() ?: "dual_board"
                    mappedV2Session = openedV2
                }
            }
            loadedSourceKey = targetKey
            true
        }.getOrElse { false }
    }

    fun classifyFramesEnsemble(
        frames: List<Bitmap>,
        geometry: BoardGeometry,
        brightnessGain: Float = 1.0f,
        customModelFile: File? = null
    ): BoardMasterEnsembleOutput? {
        if (frames.isEmpty()) return null
        val bmpA = frames.first()
        val bmpB = frames.last()
        val vfA = DirectBitmapVisionFrame(bmpA)
        val vfB = if (bmpB === bmpA) vfA else DirectBitmapVisionFrame(bmpB)
        return classifyVisionFramesEnsemble(vfA, vfB, geometry, brightnessGain, customModelFile)
    }

    fun classifyVisionFramesEnsemble(
        frameA: VisionFrame,
        frameB: VisionFrame,
        geometry: BoardGeometry,
        brightnessGain: Float = 1.0f,
        customModelFile: File? = null
    ): BoardMasterEnsembleOutput? {
        if (!ensureLoaded(customModelFile)) return null
        val cols = geometry.cols.coerceIn(3, 8)
        val rows = geometry.rows.coerceIn(3, 8)
        val outH = rows * OrbNetSchema.INPUT_SIZE
        val outW = cols * OrbNetSchema.INPUT_SIZE
        val totalCells = cols * rows

        return runCatching {
            val nchw = DualBoardPreprocessor.fillDualBoardNchw(frameA, frameB, geometry, brightnessGain)
            val shape = longArrayOf(1L, 6L, outH.toLong(), outW.toLong())
            val teamBarNchw = if (hasTeamBarInput) {
                DualBoardPreprocessor.fillTeamBarNchw(frameA, frameB, geometry, brightnessGain)
            } else null
            val hasValidTeamBar = teamBarNchw != null
            val teamBarBuf = teamBarNchw ?: if (hasTeamBarInput) {
                FloatArray(6 * OrbNetSchema.TEAM_BAR_HEIGHT * OrbNetSchema.TEAM_BAR_WIDTH)
            } else null
            val teamBarShape = longArrayOf(
                1L, 6L, OrbNetSchema.TEAM_BAR_HEIGHT.toLong(), OrbNetSchema.TEAM_BAR_WIDTH.toLong()
            )
            synchronized(sessionLock) {
                val sess = mappedSession?.session ?: return null
                val ortEnv = env ?: return null
                OnnxTensor.createTensor(ortEnv, FloatBuffer.wrap(nchw), shape).use { boardTensor ->
                    val tbTensor = if (teamBarBuf != null) {
                        OnnxTensor.createTensor(ortEnv, FloatBuffer.wrap(teamBarBuf), teamBarShape)
                    } else null
                    try {
                        val feed = if (tbTensor != null) {
                            mapOf(inputName to boardTensor, "team_bar" to tbTensor)
                        } else {
                            Collections.singletonMap(inputName, boardTensor)
                        }
                        var embeddedRealPreds: List<CellModelPrediction>? = null
                        var buoyProbs: FloatArray? = null
                        var attrProbs: Array<FloatArray>? = null
                        val primaryPreds = sess.run(feed).use { result ->
                            @Suppress("UNCHECKED_CAST")
                            val rawOut = result[0].value as Array<Array<FloatArray>>
                            val gridRows = rawOut.firstOrNull() ?: return null
                            if (gridRows.size != totalCells) return null
                            val mainList = List(totalCells) { idx -> CellModelPrediction.fromOutputRow(gridRows[idx]) }
                            if (hasMemberBuoyOutput && result.size() >= 3 && hasValidTeamBar) {
                                runCatching {
                                    @Suppress("UNCHECKED_CAST")
                                    val rawBuoy = result[1].value as Array<FloatArray>
                                    @Suppress("UNCHECKED_CAST")
                                    val rawAttr = result[2].value as Array<Array<FloatArray>>
                                    buoyProbs = rawBuoy.firstOrNull()?.copyOf()
                                    attrProbs = rawAttr.firstOrNull()?.map { it.copyOf() }?.toTypedArray()
                                }
                            } else if (hasEmbeddedRealHead && result.size() >= 2) {
                                embeddedRealPreds = runCatching {
                                    @Suppress("UNCHECKED_CAST")
                                    val rawReal = result[1].value as Array<Array<FloatArray>>
                                    val rowsReal = rawReal.firstOrNull()
                                    if (rowsReal != null && rowsReal.size == totalCells) {
                                        List(totalCells) { idx -> CellModelPrediction.fromOutputRow(rowsReal[idx]) }
                                    } else null
                                }.getOrNull()
                            }
                            mainList
                        }
                        val v2Sess = mappedV2Session?.session
                        val v2Preds = embeddedRealPreds ?: if (v2Sess != null && customModelFile == null) {
                            runCatching {
                                v2Sess.run(Collections.singletonMap(v2InputName, boardTensor)).use { v2Res ->
                                    @Suppress("UNCHECKED_CAST")
                                    val rawV2 = v2Res[0].value as Array<Array<FloatArray>>
                                    val rowsV2 = rawV2.firstOrNull()
                                    if (rowsV2 != null && rowsV2.size == totalCells) {
                                        List(totalCells) { idx -> CellModelPrediction.fromOutputRow(rowsV2[idx]) }
                                    } else null
                                }
                            }.getOrNull()
                        } else null
                        BoardMasterEnsembleOutput(
                            primaryPreds = primaryPreds,
                            v2RealPreds = v2Preds,
                            memberBuoyProbs = buoyProbs,
                            memberAttrProbs = attrProbs
                        )
                    } finally {
                        tbTensor?.close()
                    }
                }
            }
        }.getOrNull()
    }

    fun classifyFrames(
        frames: List<Bitmap>,
        geometry: BoardGeometry,
        brightnessGain: Float = 1.0f,
        customModelFile: File? = null
    ): List<CellModelPrediction>? {
        if (frames.isEmpty()) return null
        val bmpA = frames.first()
        val bmpB = frames.last()
        val vfA = DirectBitmapVisionFrame(bmpA)
        val vfB = if (bmpB === bmpA) vfA else DirectBitmapVisionFrame(bmpB)
        return classifyVisionFrames(vfA, vfB, geometry, brightnessGain, customModelFile)
    }

    fun classifyVisionFrames(
        frameA: VisionFrame,
        frameB: VisionFrame,
        geometry: BoardGeometry,
        brightnessGain: Float = 1.0f,
        customModelFile: File? = null
    ): List<CellModelPrediction>? =
        classifyVisionFramesEnsemble(frameA, frameB, geometry, brightnessGain, customModelFile)?.primaryPreds

    fun close() = synchronized(sessionLock) {
        mappedSession?.close()
        mappedV2Session?.close()
        mappedSession = null
        mappedV2Session = null
        loadedSourceKey = null
    }

    companion object {
        const val DEFAULT_MODEL_ASSET_PATH = "models/board_master_v4.onnx"
        const val V2_COMPLEMENT_ASSET_PATH = "models/board_master_v2.onnx"
        const val DEFAULT_META_ASSET_PATH = "models/board_master_meta.json"
    }
}
