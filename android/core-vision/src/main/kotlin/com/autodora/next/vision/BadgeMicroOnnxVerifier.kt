package com.autodora.next.vision

import ai.onnxruntime.OnnxTensor
import ai.onnxruntime.OrtEnvironment
import android.content.Context
import com.autodora.next.model.BoardGeometry
import com.autodora.next.model.BoardVisualHints
import com.autodora.next.model.HazardBits
import com.autodora.next.model.RaceType
import com.autodora.next.model.TileFlagBits
import com.autodora.next.model.Variant
import java.nio.FloatBuffer
import java.util.Collections
import kotlin.math.floor

data class BadgeMicroCellOutput(
    val raceProbs: FloatArray,      // [8] NONE..MACHINA
    val markProbs: FloatArray,      // [7] NONE, CHASE, GAZE, SCORCH_MARK, WEATHER_OMEN, VOID_MARK, POWER_MARK
    val trafficProbs: FloatArray,   // [4] NONE, START_GO, END_STOP, BOTH
    val monoElemProbs: FloatArray,  // [6] WATER..HEART
    val auxProbs: FloatArray        // [3] is_question, is_blessed_shield, is_music_orb
)

/**
 * `#2 BadgeMicroNet-XL` (`5.39M` pure `FP32` ONNX) Two-Stage Native-1080p Cell Micro-Verifier:
 *  - Triggered on-demand (`0 ~ 10` candidate cells per board) when `#1 BoardMasterGridNetV3-XL` or
 *    `CvBoardRecognizer` sees an uncertain Race medallion (`p_race in [0.16..0.92]`), uncertain
 *    `BLACK_WHITE` monochrome relief (`p_elem < 0.90`), or borderline `?` Question orb.
 *  - Crops `[B, 3, 64, 64]` directly from the un-downsampled native `1080p` [VisionFrame] using
 *    box-area anti-aliasing and refines `CellModelPrediction` probabilities in a single batched pass.
 */
class BadgeMicroOnnxVerifier(
    private val context: Context,
    private val assetModelPath: String = DEFAULT_MODEL_ASSET_PATH
) {
    private val sessionLock = Any()

    @Volatile
    private var env: OrtEnvironment? = null

    @Volatile
    private var mappedSession: MappedOrtSession? = null

    @Volatile
    private var inputName: String = "micro_patches"

    @Volatile
    private var checkedAvailability: Boolean = false

    @Volatile
    private var assetAvailable: Boolean = false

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
            inputName = opened.session.inputNames.firstOrNull() ?: "micro_patches"
            mappedSession = opened
            true
        }.getOrElse { false }
    }

    fun maybeVerifyAndRefine(
        frame: VisionFrame,
        geometry: BoardGeometry,
        cvResult: RecognitionResult,
        predictions: List<CellModelPrediction>,
        visualHints: BoardVisualHints,
        brightnessGain: Float = 1.0f
    ): List<CellModelPrediction> {
        if (predictions.isEmpty() || !hasModel()) return predictions
        val candidates = selectCandidateCellIndices(cvResult, predictions, visualHints)
        if (candidates.isEmpty() || !ensureLoaded()) return predictions

        val batchSize = candidates.size
        val perCellFloats = 3 * PATCH_SIZE * PATCH_SIZE
        val batchBuf = FloatArray(batchSize * perCellFloats)

        for (b in 0 until batchSize) {
            val patch = cropCellPatch64Nchw(frame, geometry, candidates[b], brightnessGain)
            System.arraycopy(patch, 0, batchBuf, b * perCellFloats, perCellFloats)
        }

        val outputs = runCatching {
            val shape = longArrayOf(batchSize.toLong(), 3L, PATCH_SIZE.toLong(), PATCH_SIZE.toLong())
            synchronized(sessionLock) {
                val sess = mappedSession?.session ?: return predictions
                val ortEnv = env ?: return predictions
                OnnxTensor.createTensor(ortEnv, FloatBuffer.wrap(batchBuf), shape).use { tensor ->
                    sess.run(Collections.singletonMap(inputName, tensor)).use { res ->
                        @Suppress("UNCHECKED_CAST")
                        val rOut = res[0].value as Array<FloatArray>
                        @Suppress("UNCHECKED_CAST")
                        val mOut = res[1].value as Array<FloatArray>
                        @Suppress("UNCHECKED_CAST")
                        val tOut = res[2].value as Array<FloatArray>
                        @Suppress("UNCHECKED_CAST")
                        val moOut = res[3].value as Array<FloatArray>
                        @Suppress("UNCHECKED_CAST")
                        val axOut = res[4].value as Array<FloatArray>

                        List(batchSize) { b ->
                            BadgeMicroCellOutput(
                                raceProbs = rOut[b],
                                markProbs = mOut[b],
                                trafficProbs = tOut[b],
                                monoElemProbs = moOut[b],
                                auxProbs = axOut[b]
                            )
                        }
                    }
                }
            }
        }.getOrNull() ?: return predictions

        return refinePredictions(predictions, candidates, outputs, cvResult, visualHints)
    }

    fun close() = synchronized(sessionLock) {
        mappedSession?.close()
        mappedSession = null
    }

    companion object {
        const val PATCH_SIZE = 64
        const val MAX_MICRO_CANDIDATES = 10
        const val DEFAULT_MODEL_ASSET_PATH = "models/badge_micro_v3.onnx"

        /**
         * Selects up to [maxCandidates] cells whose Race medallion, Monochrome relief, or `?` state
         * falls in the uncertain verification band (`[0.16..0.92]`), ranked by uncertainty score.
         */
        fun selectCandidateCellIndices(
            cvResult: RecognitionResult,
            predictions: List<CellModelPrediction>,
            visualHints: BoardVisualHints,
            maxCandidates: Int = MAX_MICRO_CANDIDATES
        ): List<Int> {
            val cells = cvResult.board.cells
            val flags = cvResult.board.tileFlags
            val total = minOf(cells.size, predictions.size)
            val scored = ArrayList<Pair<Int, Float>>()

            for (idx in 0 until total) {
                val fl = flags.getOrElse(idx) { 0 }
                if ((fl and (TileFlagBits.STORM or TileFlagBits.SHATTERED)) != 0) continue
                val pred = predictions[idx]
                if (pred.isRune < 0.35f) continue
                val cvCell = cells[idx]

                // 1) Non-NONE race probability in uncertain band [0.22..0.94] or CV/CNN race disagreement
                var maxNonNoneRace = 0f
                for (r in 1 until OrbNetSchema.NUM_RACES) {
                    if (pred.raceProbs[r] > maxNonNoneRace) maxNonNoneRace = pred.raceProbs[r]
                }
                val cvSeesRace = cvCell.variant == Variant.RACE || cvCell.race != RaceType.NONE
                val raceUncertain = (maxNonNoneRace in 0.22f..0.94f) || (cvSeesRace && maxNonNoneRace < 0.88f)

                // 2) Monochrome cell with matchable element confidence < 0.90
                val bwProb = pred.hazardProbs.getOrElse(OrbNetSchema.IDX_HAZ_BLACK_WHITE) { 0f }
                val isMono = visualHints.hasMonochrome || bwProb >= 0.45f || (cvCell.hazards and HazardBits.BLACK_WHITE) != 0
                val (_, matchProb) = pred.bestMatchableElement()
                val monoUncertain = isMono && matchProb < 0.90f

                // 3) Borderline Question `?` orb
                val qProb = pred.hazardProbs.getOrElse(OrbNetSchema.IDX_HAZ_QUESTION) { 0f }
                val qUncertain = qProb in 0.22f..0.88f

                if (raceUncertain || monoUncertain || qUncertain) {
                    val priority = (if (monoUncertain) 1.2f - matchProb else 0f) +
                        (if (raceUncertain) 1.0f - kotlin.math.abs(maxNonNoneRace - 0.50f) else 0f) +
                        (if (qUncertain) 0.6f else 0f)
                    scored.add(idx to priority)
                }
            }

            if (scored.isEmpty()) return emptyList()
            scored.sortByDescending { it.second }
            return scored.take(maxCandidates).map { it.first }
        }

        /**
         * Blends native-1080p `#2 BadgeMicroNet-XL` predictions (`65%` micro weight on Race & Monochrome)
         * into `#1 BoardMasterGridNetV3-XL` cell predictions.
         */
        fun refinePredictions(
            basePredictions: List<CellModelPrediction>,
            candidateIndices: List<Int>,
            microOutputs: List<BadgeMicroCellOutput>,
            cvResult: RecognitionResult,
            visualHints: BoardVisualHints
        ): List<CellModelPrediction> {
            if (candidateIndices.isEmpty() || candidateIndices.size != microOutputs.size) return basePredictions
            val mutable = basePredictions.toMutableList()
            val cells = cvResult.board.cells

            for (k in candidateIndices.indices) {
                val cellIdx = candidateIndices[k]
                if (cellIdx !in mutable.indices) continue
                val base = mutable[cellIdx]
                val micro = microOutputs[k]

                // 1) Refine 8-class Race probabilities (`0.65 * micro + 0.35 * grid`)
                val newRace = FloatArray(OrbNetSchema.NUM_RACES)
                var rSum = 0f
                for (r in 0 until OrbNetSchema.NUM_RACES) {
                    val v = 0.65f * micro.raceProbs.getOrElse(r) { 0f } + 0.35f * base.raceProbs[r]
                    newRace[r] = v
                    rSum += v
                }
                if (rSum > 1e-5f) {
                    for (r in 0 until OrbNetSchema.NUM_RACES) newRace[r] /= rSum
                }

                // 2) Refine 6-color Monochrome element probabilities when cell is monochrome
                val newElem = base.elementProbs.copyOf()
                val bwProb = base.hazardProbs.getOrElse(OrbNetSchema.IDX_HAZ_BLACK_WHITE) { 0f }
                val cvCell = cells.getOrNull(cellIdx)
                val isMono = visualHints.hasMonochrome || bwProb >= 0.45f ||
                    (cvCell != null && (cvCell.hazards and HazardBits.BLACK_WHITE) != 0)
                if (isMono && micro.monoElemProbs.size >= 6) {
                    var sixBudget = 0f
                    for (e in 0 until 6) sixBudget += newElem[e]
                    val targetBudget = sixBudget.coerceAtLeast(0.92f)
                    var mSum = 0f
                    for (e in 0 until 6) {
                        val blended = 0.62f * micro.monoElemProbs[e] + 0.38f * newElem[e]
                        newElem[e] = blended
                        mSum += blended
                    }
                    if (mSum > 1e-5f) {
                        val scale = targetBudget / mSum
                        for (e in 0 until 6) newElem[e] *= scale
                    }
                }

                // 3) Refine Question `?` probability + V4 Blessed Shield / Music Orb extra states
                val newHaz = base.hazardProbs.copyOf()
                if (micro.auxProbs.isNotEmpty()) {
                    newHaz[OrbNetSchema.IDX_HAZ_QUESTION] =
                        0.55f * micro.auxProbs[0] + 0.45f * base.hazardProbs[OrbNetSchema.IDX_HAZ_QUESTION]
                }
                val newExtra = base.extraStateProbs.copyOf()
                if (micro.auxProbs.size >= 2 && newExtra.size > OrbNetSchema.IDX_EXTRA_BLESSED_SHIELD) {
                    newExtra[OrbNetSchema.IDX_EXTRA_BLESSED_SHIELD] =
                        0.55f * micro.auxProbs[1] + 0.45f * newExtra[OrbNetSchema.IDX_EXTRA_BLESSED_SHIELD]
                }
                if (micro.auxProbs.size >= 3 && newExtra.size > OrbNetSchema.IDX_EXTRA_MUSIC_ORB) {
                    newExtra[OrbNetSchema.IDX_EXTRA_MUSIC_ORB] =
                        0.55f * micro.auxProbs[2] + 0.45f * newExtra[OrbNetSchema.IDX_EXTRA_MUSIC_ORB]
                }

                mutable[cellIdx] = base.copy(
                    elementProbs = newElem,
                    raceProbs = newRace,
                    hazardProbs = newHaz,
                    extraStateProbs = newExtra
                )
            }
            return mutable
        }

        /**
         * Crops cell `(r, c)` from [frame] into `[3, 64, 64]` NCHW `FP32` `[0, 1]` using box-area
         * anti-aliasing on high-res (`1080p`) frames and bilinear interpolation on smaller test frames.
         */
        fun cropCellPatch64Nchw(
            frame: VisionFrame,
            geometry: BoardGeometry,
            cellIndex: Int,
            brightnessGain: Float = 1.0f
        ): FloatArray {
            val cols = geometry.cols.coerceIn(3, 8)
            val rIdx = cellIndex / cols
            val cIdx = cellIndex % cols
            val cw = geometry.cellWidth.coerceAtLeast(8f)
            val ch = geometry.cellHeight.coerceAtLeast(8f)
            val xStart = geometry.leftPx + cIdx * cw
            val yStart = geometry.topPx + rIdx * ch

            val w = frame.width.coerceAtLeast(16)
            val h = frame.height.coerceAtLeast(16)
            val maxX = w - 1
            val maxY = h - 1
            val plane = PATCH_SIZE * PATCH_SIZE
            val dst = FloatArray(3 * plane)
            val gain = brightnessGain.coerceIn(1.0f, 2.10f)
            val inv255 = 1f / 255f

            val stepX = cw / PATCH_SIZE
            val stepY = ch / PATCH_SIZE

            if (stepX <= 1.20f && stepY <= 1.20f) {
                for (py in 0 until PATCH_SIZE) {
                    val sy = (yStart + (py + 0.5f) * stepY - 0.5f).coerceIn(0f, maxY.toFloat())
                    val y0 = floor(sy.toDouble()).toInt().coerceIn(0, maxY)
                    val y1 = (y0 + 1).coerceAtMost(maxY)
                    val wy1 = sy - y0
                    val wy0 = 1f - wy1
                    val rowOff = py * PATCH_SIZE

                    for (px in 0 until PATCH_SIZE) {
                        val sx = (xStart + (px + 0.5f) * stepX - 0.5f).coerceIn(0f, maxX.toFloat())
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

                        val idx = rowOff + px
                        dst[idx] = (rr * inv255 * gain).coerceIn(0f, 1f)
                        dst[plane + idx] = (gg * inv255 * gain).coerceIn(0f, 1f)
                        dst[2 * plane + idx] = (bb * inv255 * gain).coerceIn(0f, 1f)
                    }
                }
                return dst
            }

            // Box-area averaging for native 1080p cells (`cw ~ 168px` -> `2.6x` detail preservation!)
            for (py in 0 until PATCH_SIZE) {
                val fy0 = (yStart + py * stepY).coerceIn(0f, maxY.toFloat())
                val fy1 = (yStart + (py + 1) * stepY).coerceIn(fy0 + 0.5f, h.toFloat())
                val iy0 = fy0.toInt().coerceIn(0, maxY)
                val iy1 = (fy1 - 1e-4f).toInt().coerceIn(iy0, maxY)
                val rowOff = py * PATCH_SIZE

                for (px in 0 until PATCH_SIZE) {
                    val fx0 = (xStart + px * stepX).coerceIn(0f, maxX.toFloat())
                    val fx1 = (xStart + (px + 1) * stepX).coerceIn(fx0 + 0.5f, w.toFloat())
                    val ix0 = fx0.toInt().coerceIn(0, maxX)
                    val ix1 = (fx1 - 1e-4f).toInt().coerceIn(ix0, maxX)

                    var rSum = 0f
                    var gSum = 0f
                    var bSum = 0f
                    var wSum = 0f
                    var sy = iy0
                    while (sy <= iy1) {
                        val wy = minOf(fy1, (sy + 1).toFloat()) - maxOf(fy0, sy.toFloat())
                        if (wy > 1e-4f) {
                            var sx = ix0
                            while (sx <= ix1) {
                                val wx = minOf(fx1, (sx + 1).toFloat()) - maxOf(fx0, sx.toFloat())
                                if (wx > 1e-4f) {
                                    val ww = wx * wy
                                    val argb = frame.getArgb(sx, sy)
                                    rSum += ((argb ushr 16) and 0xFF) * ww
                                    gSum += ((argb ushr 8) and 0xFF) * ww
                                    bSum += (argb and 0xFF) * ww
                                    wSum += ww
                                }
                                sx++
                            }
                        }
                        sy++
                    }
                    val idx = rowOff + px
                    if (wSum > 1e-5f) {
                        val inv = (inv255 * gain) / wSum
                        dst[idx] = (rSum * inv).coerceIn(0f, 1f)
                        dst[plane + idx] = (gSum * inv).coerceIn(0f, 1f)
                        dst[2 * plane + idx] = (bSum * inv).coerceIn(0f, 1f)
                    }
                }
            }
            return dst
        }
    }
}
