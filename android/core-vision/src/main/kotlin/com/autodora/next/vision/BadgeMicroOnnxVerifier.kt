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
    val raceProbs: FloatArray,               // [8] NONE..MACHINA
    val markProbs: FloatArray,               // [7] NONE, CHASE, GAZE, SCORCH_MARK, WEATHER_OMEN, VOID_MARK, POWER_MARK
    val trafficProbs: FloatArray,            // [4] NONE, START_GO, END_STOP, BOTH
    val monoElemProbs: FloatArray,           // [6] WATER..HEART (color-blind relief in V4!)
    val auxProbs: FloatArray,                // [3] is_question, is_blessed_shield, is_music_orb
    val fullCellPred: CellModelPrediction? = null, // V4 68-dim full local cell prediction (1:1 aligned with #1!)
    val portraitBuoyProbs: FloatArray? = null      // V4 [7] NO_BUOY, BUOY_W..BUOY_H (`#87` Portrait Bar slot)
)

data class RefinedPortraitBuoy(
    val memberBuoyProbs: FloatArray?,          // [7] NONE, COL_0..COL_5
    val memberAttrProbs: Array<FloatArray>?    // [6][6] per-slot member attributes
)

/**
 * `#2 BadgeMicroV4` (`~7.64M` / `~29.2 MiB` pure `FP32` ONNX, backwards-compatible with V3 `64x64`):
 *  - Architecturally heterogeneous local microscope (zero global Transformer bias) running on
 *    dual-frame `96x96` `1.20x` seam-aware native crops (`[B, 6, 96, 96]`).
 *  - Verifies & refines uncertain board cells across ALL local 68-dim states (element, variant,
 *    race, 17 hazards, local overlays, V4 extra states, 7 corner marks, 4 traffic sub-modes, and
 *    color-blind high-pass monochrome relief), while keeping cross-cell topology (`PUZZLE`, `STORM`,
 *    `BARRIER_TERRAIN`, `LIGHT_PRISON`) led by `#1 BoardMasterV4`.
 *  - Independently verifies out-of-board `#87` Team Portrait Bar Member Starting Buoy across all
 *    6 portrait slots (`col 0..5`) in a single batch of 6 (`portrait_buoy_probs [6, 7]`).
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
    private var inputName: String = "micro_dual_patches"

    @Volatile
    private var isV4DualMode: Boolean = false

    @Volatile
    private var resolvedAssetPath: String? = null

    @Volatile
    private var checkedAvailability: Boolean = false

    @Volatile
    private var assetAvailable: Boolean = false

    fun hasModel(): Boolean {
        if (!checkedAvailability) {
            checkedAvailability = true
            val files = runCatching { context.assets.list("models")?.toSet() ?: emptySet() }.getOrDefault(emptySet())
            val primaryName = assetModelPath.substringAfterLast('/')
            val fallbackName = LEGACY_V3_ASSET_PATH.substringAfterLast('/')
            resolvedAssetPath = when {
                primaryName in files -> assetModelPath
                fallbackName in files -> LEGACY_V3_ASSET_PATH
                else -> null
            }
            assetAvailable = resolvedAssetPath != null
        }
        return assetAvailable
    }

    fun isV4DualModel(): Boolean {
        if (mappedSession != null) return isV4DualMode
        if (!hasModel()) return false
        return resolvedAssetPath?.contains("v4", ignoreCase = true) == true
    }

    private fun ensureLoaded(): Boolean = synchronized(sessionLock) {
        if (mappedSession != null) return true
        if (!hasModel()) return false
        val path = resolvedAssetPath ?: return false
        return runCatching {
            val ortEnv = env ?: OrtEnvironment.getEnvironment().also { env = it }
            val opened = OrtSessionHelper.openAssetSessionZeroCopy(
                context = context,
                ortEnv = ortEnv,
                assetPath = path,
                numThreads = 4,
                dynamicShapes = true
            )
            inputName = opened.session.inputNames.firstOrNull() ?: "micro_patches"
            val outNames = opened.session.outputNames
            isV4DualMode = (inputName == "micro_dual_patches") || ("portrait_buoy_probs" in outNames) || (outNames.size == 4)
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
        brightnessGain: Float = 1.0f,
        frameB: VisionFrame = frame
    ): List<CellModelPrediction> {
        if (predictions.isEmpty() || !hasModel()) return predictions
        val candidates = selectCandidateCellIndices(cvResult, predictions, visualHints)
        if (candidates.isEmpty() || !ensureLoaded()) return predictions

        val batchSize = candidates.size
        val outputs = if (isV4DualMode) {
            val perCellFloats = 6 * V4_PATCH_SIZE * V4_PATCH_SIZE
            val batchBuf = FloatArray(batchSize * perCellFloats)
            for (b in 0 until batchSize) {
                val patch = cropDualCellPatch96Nchw(frame, frameB, geometry, candidates[b], brightnessGain)
                System.arraycopy(patch, 0, batchBuf, b * perCellFloats, perCellFloats)
            }
            runV4Batch(batchBuf, batchSize) ?: return predictions
        } else {
            val perCellFloats = 3 * PATCH_SIZE * PATCH_SIZE
            val batchBuf = FloatArray(batchSize * perCellFloats)
            for (b in 0 until batchSize) {
                val patch = cropCellPatch64Nchw(frame, geometry, candidates[b], brightnessGain)
                System.arraycopy(patch, 0, batchBuf, b * perCellFloats, perCellFloats)
            }
            runV3Batch(batchBuf, batchSize) ?: return predictions
        }

        return refinePredictions(predictions, candidates, outputs, cvResult, visualHints)
    }

    /**
     * Independently verifies out-of-board `#87` Team Portrait Bar Member Starting Buoy across all
     * 6 portrait slots (`col 0..5`) when `#2 BadgeMicroV4` is active, fusing its single-slot local
     * predictions with `#1 BoardMasterV4`'s bar-wide `memberBuoyProbs` & `memberAttrProbs`.
     */
    fun verifyAndRefinePortraitBuoy(
        frameA: VisionFrame,
        frameB: VisionFrame,
        geometry: BoardGeometry,
        baseMemberBuoyProbs: FloatArray?,
        baseMemberAttrProbs: Array<FloatArray>?,
        brightnessGain: Float = 1.0f
    ): RefinedPortraitBuoy {
        if (geometry.cols != 6 || !hasModel() || !isV4DualModel() || !ensureLoaded() || !isV4DualMode) {
            return RefinedPortraitBuoy(baseMemberBuoyProbs, baseMemberAttrProbs)
        }
        val ch = geometry.cellHeight
        val topY = geometry.topPx - OrbNetSchema.TEAM_BAR_TOP_CELL_RATIO * ch
        val botY = geometry.topPx - OrbNetSchema.TEAM_BAR_BOTTOM_CELL_RATIO * ch
        if (botY <= frameA.minAccessibleY.toFloat() + 8f || topY >= frameA.height - 8f || botY - topY < 8f) {
            return RefinedPortraitBuoy(baseMemberBuoyProbs, baseMemberAttrProbs)
        }

        val perSlot = 6 * V4_PATCH_SIZE * V4_PATCH_SIZE
        val batchBuf = FloatArray(6 * perSlot)
        for (slot in 0 until 6) {
            val patch = cropDualPortraitSlot96Nchw(frameA, frameB, geometry, slot, brightnessGain)
            System.arraycopy(patch, 0, batchBuf, slot * perSlot, perSlot)
        }
        val outputs = runV4Batch(batchBuf, 6) ?: return RefinedPortraitBuoy(baseMemberBuoyProbs, baseMemberAttrProbs)
        val slotBuoyList = outputs.mapNotNull { it.portraitBuoyProbs }
        if (slotBuoyList.size != 6) return RefinedPortraitBuoy(baseMemberBuoyProbs, baseMemberAttrProbs)
        return fusePortraitBuoyPredictions(baseMemberBuoyProbs, baseMemberAttrProbs, slotBuoyList)
    }

    private fun runV4Batch(batchBuf: FloatArray, batchSize: Int): List<BadgeMicroCellOutput>? = runCatching {
        val shape = longArrayOf(batchSize.toLong(), 6L, V4_PATCH_SIZE.toLong(), V4_PATCH_SIZE.toLong())
        synchronized(sessionLock) {
            val sess = mappedSession?.session ?: return null
            val ortEnv = env ?: return null
            OnnxTensor.createTensor(ortEnv, FloatBuffer.wrap(batchBuf), shape).use { tensor ->
                sess.run(Collections.singletonMap(inputName, tensor)).use { res ->
                    @Suppress("UNCHECKED_CAST")
                    val cellOut = res[0].value as Array<FloatArray>
                    @Suppress("UNCHECKED_CAST")
                    val trafOut = res[1].value as Array<FloatArray>
                    @Suppress("UNCHECKED_CAST")
                    val monoOut = res[2].value as Array<FloatArray>
                    @Suppress("UNCHECKED_CAST")
                    val buoyOut = res[3].value as Array<FloatArray>

                    List(batchSize) { b ->
                        val pred = CellModelPrediction.fromOutputRow(cellOut[b])
                        val aux3 = floatArrayOf(
                            pred.hazardProbs.getOrElse(OrbNetSchema.IDX_HAZ_QUESTION) { 0f },
                            pred.extraStateProbs.getOrElse(OrbNetSchema.IDX_EXTRA_BLESSED_SHIELD) { 0f },
                            pred.extraStateProbs.getOrElse(OrbNetSchema.IDX_EXTRA_MUSIC_ORB) { 0f }
                        )
                        BadgeMicroCellOutput(
                            raceProbs = pred.raceProbs,
                            markProbs = pred.cornerMarkProbs,
                            trafficProbs = trafOut[b],
                            monoElemProbs = monoOut[b],
                            auxProbs = aux3,
                            fullCellPred = pred,
                            portraitBuoyProbs = buoyOut[b]
                        )
                    }
                }
            }
        }
    }.getOrNull()

    private fun runV3Batch(batchBuf: FloatArray, batchSize: Int): List<BadgeMicroCellOutput>? = runCatching {
        val shape = longArrayOf(batchSize.toLong(), 3L, PATCH_SIZE.toLong(), PATCH_SIZE.toLong())
        synchronized(sessionLock) {
            val sess = mappedSession?.session ?: return null
            val ortEnv = env ?: return null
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
    }.getOrNull()

    fun close() = synchronized(sessionLock) {
        mappedSession?.close()
        mappedSession = null
    }

    companion object {
        const val PATCH_SIZE = 64
        const val V4_PATCH_SIZE = 96
        const val V4_CONTEXT_SCALE = 1.20f
        const val MAX_MICRO_CANDIDATES = 12
        const val DEFAULT_MODEL_ASSET_PATH = "models/badge_micro_v4.onnx"
        const val LEGACY_V3_ASSET_PATH = "models/badge_micro_v3.onnx"

        // Cross-cell topology indices kept dominated by `#1 BoardMasterV4` global Transformer
        private val CROSS_CELL_OVERLAY_INDICES = setOf(0, OrbNetSchema.IDX_OV_STORM) // PUZZLE, STORM
        private val CROSS_CELL_EXTRA_INDICES = setOf(5, 6) // LIGHT_PRISON, BARRIER_TERRAIN

        /**
         * Selects up to [maxCandidates] cells whose Race medallion, Monochrome relief, `?`,
         * or local V4 special states (`BLESSED_SHIELD`, `MUSIC_ORB`, `BLOOD_DRAIN`, `TRAFFIC_LIGHT`,
         * `CORNER_MARKS`, `WEAKENED`, `WITHERED_VINE`, `SLEEP`, etc.) fall in the uncertain band.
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

                // 2) Monochrome or dark/low-confidence matchable element (< 0.90)
                val bwProb = pred.hazardProbs.getOrElse(OrbNetSchema.IDX_HAZ_BLACK_WHITE) { 0f }
                val isMono = visualHints.hasMonochrome || bwProb >= 0.45f || (cvCell.hazards and HazardBits.BLACK_WHITE) != 0
                val (_, matchProb) = pred.bestMatchableElement()
                val monoUncertain = isMono && matchProb < 0.90f
                val elemUncertain = matchProb < 0.80f

                // 3) Borderline Question `?`, Blessed Shield, Music Orb, Blood Drain, Traffic Light, or Corner Mark
                val qProb = pred.hazardProbs.getOrElse(OrbNetSchema.IDX_HAZ_QUESTION) { 0f }
                val qUncertain = qProb in 0.22f..0.88f
                val bsProb = pred.extraStateProbs.getOrElse(OrbNetSchema.IDX_EXTRA_BLESSED_SHIELD) { 0f }
                val muProb = pred.extraStateProbs.getOrElse(OrbNetSchema.IDX_EXTRA_MUSIC_ORB) { 0f }
                val bdProb = pred.hazardProbs.getOrElse(4) { 0f } // BLOOD_DRAIN_LOCKED
                val tlProb = pred.tileOverlayProbs.getOrElse(7) { 0f } // TRAFFIC_LIGHT_MARKER
                var maxCornerMark = 0f
                for (m in 1 until pred.cornerMarkProbs.size) {
                    if (pred.cornerMarkProbs[m] > maxCornerMark) maxCornerMark = pred.cornerMarkProbs[m]
                }
                val specialUncertain = (bsProb in 0.25f..0.97f) ||
                    (muProb in 0.25f..0.92f) ||
                    (bdProb in 0.25f..0.88f) ||
                    (tlProb in 0.30f..0.99f) ||
                    (maxCornerMark in 0.25f..0.90f)

                if (raceUncertain || monoUncertain || elemUncertain || qUncertain || specialUncertain) {
                    val priority = (if (monoUncertain) 1.3f - matchProb else 0f) +
                        (if (elemUncertain) 1.0f - matchProb else 0f) +
                        (if (raceUncertain) 1.0f - kotlin.math.abs(maxNonNoneRace - 0.50f) else 0f) +
                        (if (specialUncertain) 0.75f else 0f) +
                        (if (qUncertain) 0.6f else 0f)
                    scored.add(idx to priority)
                }
            }

            if (scored.isEmpty()) return emptyList()
            scored.sortByDescending { it.second }
            return scored.take(maxCandidates).map { it.first }
        }

        /**
         * Fuses heterogeneous `#2 BadgeMicroV4` (or legacy `#2 V3`) local single-cell microscope
         * predictions into `#1 BoardMasterV4` predictions:
         *  - Local cell features (Race, Monochrome relief, Corner Marks, local Hazards & Extra States,
         *    Variant, uncertain Element) receive strong `#2` microscope weight.
         *  - Cross-cell topologies (`PUZZLE`, `STORM`, `BARRIER_TERRAIN`, `LIGHT_PRISON`) stay led
         *    by `#1 BoardMasterV4`'s global 2D Transformer (`80% #1 + 20% #2`).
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
                val v4Full = micro.fullCellPred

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

                // 2) Refine Element probabilities (monochrome uses color-blind relief head; V4 also refines dark/uncertain orbs)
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
                        val blended = 0.65f * micro.monoElemProbs[e] + 0.35f * newElem[e]
                        newElem[e] = blended
                        mSum += blended
                    }
                    if (mSum > 1e-5f) {
                        val scale = targetBudget / mSum
                        for (e in 0 until 6) newElem[e] *= scale
                    }
                } else if (v4Full != null) {
                    var eSum = 0f
                    for (e in 0 until minOf(newElem.size, v4Full.elementProbs.size)) {
                        newElem[e] = 0.45f * v4Full.elementProbs[e] + 0.55f * newElem[e]
                        eSum += newElem[e]
                    }
                    if (eSum > 1e-5f) {
                        for (e in newElem.indices) newElem[e] /= eSum
                    }
                }

                // 3) Refine Variant (`NORMAL / ENCHANTED / RACE / WEAKENED`) when V4 full head is present
                val newVar = base.variantProbs.copyOf()
                if (v4Full != null) {
                    var vSum = 0f
                    for (v in 0 until minOf(newVar.size, v4Full.variantProbs.size)) {
                        newVar[v] = 0.50f * v4Full.variantProbs[v] + 0.50f * newVar[v]
                        vSum += newVar[v]
                    }
                    if (vSum > 1e-5f) {
                        for (v in newVar.indices) newVar[v] /= vSum
                    }
                }

                // 4) Refine Hazards, Overlays, V4 Extra States & Corner Marks
                val newHaz = base.hazardProbs.copyOf()
                val newOvl = base.tileOverlayProbs.copyOf()
                val newExtra = base.extraStateProbs.copyOf()
                val newMarks = base.cornerMarkProbs.copyOf()

                if (v4Full != null) {
                    for (h in 0 until minOf(newHaz.size, v4Full.hazardProbs.size)) {
                        newHaz[h] = 0.50f * v4Full.hazardProbs[h] + 0.50f * newHaz[h]
                    }
                    for (o in 0 until minOf(newOvl.size, v4Full.tileOverlayProbs.size)) {
                        val wMicro = if (o in CROSS_CELL_OVERLAY_INDICES) 0.20f else 0.50f
                        newOvl[o] = wMicro * v4Full.tileOverlayProbs[o] + (1f - wMicro) * newOvl[o]
                    }
                    for (x in 0 until minOf(newExtra.size, v4Full.extraStateProbs.size)) {
                        val wMicro = if (x in CROSS_CELL_EXTRA_INDICES) 0.20f else 0.55f
                        newExtra[x] = wMicro * v4Full.extraStateProbs[x] + (1f - wMicro) * newExtra[x]
                    }
                    var mkSum = 0f
                    for (m in 0 until minOf(newMarks.size, v4Full.cornerMarkProbs.size)) {
                        newMarks[m] = 0.60f * v4Full.cornerMarkProbs[m] + 0.40f * newMarks[m]
                        mkSum += newMarks[m]
                    }
                    if (mkSum > 1e-5f) {
                        for (m in newMarks.indices) newMarks[m] /= mkSum
                    }
                } else {
                    if (micro.auxProbs.isNotEmpty()) {
                        newHaz[OrbNetSchema.IDX_HAZ_QUESTION] =
                            0.55f * micro.auxProbs[0] + 0.45f * base.hazardProbs[OrbNetSchema.IDX_HAZ_QUESTION]
                    }
                    if (micro.auxProbs.size >= 2 && newExtra.size > OrbNetSchema.IDX_EXTRA_BLESSED_SHIELD) {
                        newExtra[OrbNetSchema.IDX_EXTRA_BLESSED_SHIELD] =
                            0.55f * micro.auxProbs[1] + 0.45f * newExtra[OrbNetSchema.IDX_EXTRA_BLESSED_SHIELD]
                    }
                    if (micro.auxProbs.size >= 3 && newExtra.size > OrbNetSchema.IDX_EXTRA_MUSIC_ORB) {
                        newExtra[OrbNetSchema.IDX_EXTRA_MUSIC_ORB] =
                            0.55f * micro.auxProbs[2] + 0.45f * newExtra[OrbNetSchema.IDX_EXTRA_MUSIC_ORB]
                    }
                }

                mutable[cellIdx] = base.copy(
                    elementProbs = newElem,
                    variantProbs = newVar,
                    raceProbs = newRace,
                    hazardProbs = newHaz,
                    tileOverlayProbs = newOvl,
                    extraStateProbs = newExtra,
                    cornerMarkProbs = newMarks
                )
            }
            return mutable
        }

        /**
         * Fuses `#2 BadgeMicroV4`'s 6 per-slot `portraitBuoyProbs [7]` (`NO_BUOY, BUOY_W..BUOY_H`)
         * with `#1 BoardMasterV4`'s bar-wide `memberBuoyProbs [7]` (`NONE, COL_0..COL_5`) and
         * `memberAttrProbs [36]` (`6x6`).
         */
        fun fusePortraitBuoyPredictions(
            baseMemberBuoyProbs: FloatArray?,
            baseMemberAttrProbs: Array<FloatArray>?,
            slotPortraitProbs: List<FloatArray>
        ): RefinedPortraitBuoy {
            if (slotPortraitProbs.size != 6) return RefinedPortraitBuoy(baseMemberBuoyProbs, baseMemberAttrProbs)

            // Convert 6 per-slot `[7]` distributions into a unified `[7]` (`NONE, COL_0..COL_5`) buoy distribution
            val microBar = FloatArray(OrbNetSchema.TEAM_BAR_BUOY_CLASSES)
            val slotActive = FloatArray(6) { c ->
                val p = slotPortraitProbs[c]
                if (p.size >= 7) (1f - p[0]).coerceIn(0f, 1f) else 0f
            }
            var maxAct = 0f
            var sumAct = 0f
            for (c in 0 until 6) {
                if (slotActive[c] > maxAct) maxAct = slotActive[c]
                sumAct += slotActive[c]
            }
            microBar[0] = (1f - maxAct).coerceIn(0f, 1f)
            if (sumAct > 1e-5f) {
                val activeMass = maxAct
                for (c in 0 until 6) {
                    microBar[1 + c] = activeMass * (slotActive[c] / sumAct)
                }
            }

            val fusedBuoy = FloatArray(OrbNetSchema.TEAM_BAR_BUOY_CLASSES)
            if (baseMemberBuoyProbs != null && baseMemberBuoyProbs.size == OrbNetSchema.TEAM_BAR_BUOY_CLASSES) {
                var s = 0f
                for (i in fusedBuoy.indices) {
                    fusedBuoy[i] = 0.55f * baseMemberBuoyProbs[i] + 0.45f * microBar[i]
                    s += fusedBuoy[i]
                }
                if (s > 1e-5f) for (i in fusedBuoy.indices) fusedBuoy[i] /= s
            } else {
                System.arraycopy(microBar, 0, fusedBuoy, 0, fusedBuoy.size)
            }

            // Refine [6][6] attribute matrix when `#2` detects a strong buoy attribute (`1..5 = W..D`)
            val fusedAttr = Array(6) { c ->
                val baseRow = baseMemberAttrProbs?.getOrNull(c)
                if (baseRow != null && baseRow.size == OrbNetSchema.TEAM_BAR_ATTR_CLASSES) {
                    baseRow.copyOf()
                } else {
                    FloatArray(OrbNetSchema.TEAM_BAR_ATTR_CLASSES) { a -> if (a == 5) 1f else 0f }
                }
            }
            for (c in 0 until 6) {
                val p = slotPortraitProbs[c]
                if (p.size >= 7 && slotActive[c] >= 0.40f) {
                    var aSum = 0f
                    val microAttr = FloatArray(OrbNetSchema.TEAM_BAR_ATTR_CLASSES)
                    for (a in 0 until 5) {
                        microAttr[a] = p[1 + a]
                        aSum += p[1 + a]
                    }
                    microAttr[5] = p[6]
                    aSum += p[6]
                    if (aSum > 1e-5f) {
                        val row = fusedAttr[c]
                        var bSum = 0f
                        for (a in 0 until OrbNetSchema.TEAM_BAR_ATTR_CLASSES) {
                            row[a] = 0.45f * row[a] + 0.55f * (microAttr[a] / aSum)
                            bSum += row[a]
                        }
                        if (bSum > 1e-5f) for (a in 0 until OrbNetSchema.TEAM_BAR_ATTR_CLASSES) row[a] /= bSum
                    }
                }
            }
            return RefinedPortraitBuoy(fusedBuoy, fusedAttr)
        }

        /**
         * Crops dual-frame `(frameA, frameB)` around `[rectLeft, rectTop, rectLeft+rectW, rectTop+rectH]`
         * expanded by [contextScale] (`1.20x` = `+10%` seam context on every side) into `[6, 96, 96]`
         * NCHW `FP32` `[0, 1]` using edge-clamped box-area anti-aliasing. Matches Python `crop_seam_aware_box_u8` 1:1.
         */
        fun cropDualRect96Nchw(
            frameA: VisionFrame,
            frameB: VisionFrame,
            rectLeft: Float,
            rectTop: Float,
            rectW: Float,
            rectH: Float,
            contextScale: Float = V4_CONTEXT_SCALE,
            brightnessGain: Float = 1.0f
        ): FloatArray {
            val plane = V4_PATCH_SIZE * V4_PATCH_SIZE
            val dst = FloatArray(6 * plane)
            val cx = rectLeft + 0.5f * rectW
            val cy = rectTop + 0.5f * rectH
            val outW = rectW.coerceAtLeast(8f) * contextScale
            val outH = rectH.coerceAtLeast(8f) * contextScale
            val x0 = cx - 0.5f * outW
            val y0 = cy - 0.5f * outH
            writeSingleRectNchw(frameA, x0, y0, outW, outH, V4_PATCH_SIZE, brightnessGain, dst, 0)
            writeSingleRectNchw(frameB, x0, y0, outW, outH, V4_PATCH_SIZE, brightnessGain, dst, 3 * plane)
            return dst
        }

        fun cropDualCellPatch96Nchw(
            frameA: VisionFrame,
            frameB: VisionFrame,
            geometry: BoardGeometry,
            cellIndex: Int,
            brightnessGain: Float = 1.0f
        ): FloatArray {
            val cols = geometry.cols.coerceIn(3, 8)
            val rIdx = cellIndex / cols
            val cIdx = cellIndex % cols
            val cw = geometry.cellWidth.coerceAtLeast(8f)
            val ch = geometry.cellHeight.coerceAtLeast(8f)
            return cropDualRect96Nchw(
                frameA,
                frameB,
                geometry.leftPx + cIdx * cw,
                geometry.topPx + rIdx * ch,
                cw,
                ch,
                V4_CONTEXT_SCALE,
                brightnessGain
            )
        }

        fun cropDualPortraitSlot96Nchw(
            frameA: VisionFrame,
            frameB: VisionFrame,
            geometry: BoardGeometry,
            slotCol: Int,
            brightnessGain: Float = 1.0f
        ): FloatArray {
            val cw = geometry.cellWidth.coerceAtLeast(8f)
            val ch = geometry.cellHeight.coerceAtLeast(8f)
            val topY = geometry.topPx - OrbNetSchema.TEAM_BAR_TOP_CELL_RATIO * ch
            val botY = geometry.topPx - OrbNetSchema.TEAM_BAR_BOTTOM_CELL_RATIO * ch
            return cropDualRect96Nchw(
                frameA,
                frameB,
                geometry.leftPx + slotCol.coerceIn(0, 5) * cw,
                topY,
                cw,
                (botY - topY).coerceAtLeast(8f),
                V4_CONTEXT_SCALE,
                brightnessGain
            )
        }

        /** Legacy V3 `64x64` single-frame cropper retained for 100% backwards compatibility. */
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
            val dst = FloatArray(3 * PATCH_SIZE * PATCH_SIZE)
            writeSingleRectNchw(
                frame,
                geometry.leftPx + cIdx * cw,
                geometry.topPx + rIdx * ch,
                cw,
                ch,
                PATCH_SIZE,
                brightnessGain,
                dst,
                0
            )
            return dst
        }

        private fun writeSingleRectNchw(
            frame: VisionFrame,
            xStart: Float,
            yStart: Float,
            rectW: Float,
            rectH: Float,
            outSize: Int,
            brightnessGain: Float,
            dst: FloatArray,
            channelBaseOffset: Int
        ) {
            val w = frame.width.coerceAtLeast(16)
            val h = frame.height.coerceAtLeast(16)
            val maxX = w - 1
            val maxY = h - 1
            val plane = outSize * outSize
            val gain = brightnessGain.coerceIn(1.0f, 2.10f)
            val inv255 = 1f / 255f
            val stepX = rectW / outSize
            val stepY = rectH / outSize

            if (stepX <= 1.20f && stepY <= 1.20f) {
                for (py in 0 until outSize) {
                    val sy = (yStart + (py + 0.5f) * stepY - 0.5f).coerceIn(0f, maxY.toFloat())
                    val y0 = floor(sy.toDouble()).toInt().coerceIn(0, maxY)
                    val y1 = (y0 + 1).coerceAtMost(maxY)
                    val wy1 = sy - y0
                    val wy0 = 1f - wy1
                    val rowOff = py * outSize

                    for (px in 0 until outSize) {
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
                        dst[channelBaseOffset + idx] = (rr * inv255 * gain).coerceIn(0f, 1f)
                        dst[channelBaseOffset + plane + idx] = (gg * inv255 * gain).coerceIn(0f, 1f)
                        dst[channelBaseOffset + 2 * plane + idx] = (bb * inv255 * gain).coerceIn(0f, 1f)
                    }
                }
                return
            }

            // Box-area averaging for native 1080p cells (`cw ~ 168px` -> razor-sharp anti-aliased 96x96!)
            for (py in 0 until outSize) {
                val fy0 = (yStart + py * stepY).coerceIn(0f, maxY.toFloat())
                val fy1 = (yStart + (py + 1) * stepY).coerceIn(fy0 + 0.5f, h.toFloat())
                val iy0 = fy0.toInt().coerceIn(0, maxY)
                val iy1 = (fy1 - 1e-4f).toInt().coerceIn(iy0, maxY)
                val rowOff = py * outSize

                for (px in 0 until outSize) {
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
                        dst[channelBaseOffset + idx] = (rSum * inv).coerceIn(0f, 1f)
                        dst[channelBaseOffset + plane + idx] = (gSum * inv).coerceIn(0f, 1f)
                        dst[channelBaseOffset + 2 * plane + idx] = (bSum * inv).coerceIn(0f, 1f)
                    }
                }
            }
        }
    }
}
