package com.autodora.next.vision

import ai.onnxruntime.OnnxTensor
import ai.onnxruntime.OrtEnvironment
import android.content.Context
import android.graphics.Bitmap
import com.autodora.next.model.BoardVisualHints
import com.autodora.next.model.RaceType
import com.autodora.next.model.ShieldCategory
import com.autodora.next.model.WaveShieldChip
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.doubleOrNull
import kotlinx.serialization.json.intOrNull
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import java.nio.FloatBuffer
import java.util.Collections
import kotlin.math.floor

data class EnemyIconMetaConfig(
    val classes: List<String>,
    val thresholds: Map<String, Float>,
    val stripH: Int = EnemyIconStripPreprocessor.STRIP_H,
    val stripW: Int = EnemyIconStripPreprocessor.STRIP_W
) {
    companion object {
        val DEFAULT_CLASSES = listOf(
            "ICON_PUZZLE",
            "ICON_EXACT_COMBO",
            "ICON_MIN_COMBO",
            "ICON_MAX_COMBO",
            "ICON_EQUAL_COMBO",
            "ICON_NO_CASCADE",
            "ICON_ANTI_FIRST_WAVE",
            "ICON_FORBID_ALL",
            "ICON_FIVE_ELEMENTS",
            "ICON_THREE_ELEMENTS",
            "ICON_ENCHANTED_BREAKTHROUGH",
            "ICON_CROSS_SHIELD",
            "ICON_FORBID_CROSS",
            "ICON_L_SHAPE",
            "ICON_T_SHAPE",
            "ICON_SQUARE_2X2",
            "ICON_SQUARE_3X3",
            "ICON_DIGITAL_COUNT",
            "ICON_MAX_ELEM_ORBS",
            "ICON_FULL_BOARD_CLEAR",
            "ICON_CLEAR_ALL_ELEMENT",
            "ICON_ORB_PROTECTION",
            "ICON_RACE_SHIELD",
            "ICON_UNMATCHABLE",
            "ICON_STEP_LIMIT",
            "ICON_TRAFFIC_LIGHT",
            "ICON_CHAR_ORB_TERRAIN",
            "ICON_STARTING_BUOY",
            "ICON_BURNING_TRAIL",
            "ICON_CORROSION_TRAIL",
            "ICON_MONOCHROME_DISGUISE",
            "ICON_COLUMN_CLEAR",
            "ICON_LUMINOUS",
            "ICON_WEAKENED_FORBID",
            "ICON_ORB_GROUP_SIZE",
            "ICON_WAVE1_KIND",
            "ICON_ELEM_BURST",
            "ICON_ODD_EVEN_COMBO",
            "ICON_ELECTRIFIED_HINT",
            "ICON_FROZEN_PETRIFIED_HINT",
            "ICON_WEATHERED_BOMB_HINT",
            "ICON_TERRAIN_HAZARD_HINT",
            "ICON_VOID_MARK"
        )

        fun fromJson(rawJson: String): EnemyIconMetaConfig {
            val defaultMap = DEFAULT_CLASSES.associateWith { 1.01f }
            if (rawJson.isBlank()) return EnemyIconMetaConfig(DEFAULT_CLASSES, defaultMap)
            return runCatching {
                val obj = Json.parseToJsonElement(rawJson).jsonObject
                val clsArr = obj["classes"]?.jsonArray
                val clsList = if (clsArr != null && clsArr.isNotEmpty()) {
                    clsArr.map { it.jsonPrimitive.content }
                } else {
                    DEFAULT_CLASSES
                }
                val sArr = obj["strip_size"]?.jsonArray
                val sh = sArr?.getOrNull(0)?.jsonPrimitive?.intOrNull ?: EnemyIconStripPreprocessor.STRIP_H
                val sw = sArr?.getOrNull(1)?.jsonPrimitive?.intOrNull ?: EnemyIconStripPreprocessor.STRIP_W

                val thObj = obj["class_thresholds"]?.jsonObject
                val thMap = HashMap<String, Float>(clsList.size)
                for (c in clsList) {
                    val v = thObj?.get(c)?.jsonPrimitive?.doubleOrNull?.toFloat() ?: 1.01f
                    thMap[c] = v.coerceIn(0.45f, 1.05f)
                }
                EnemyIconMetaConfig(clsList, thMap, stripH = sh, stripW = sw)
            }.getOrElse {
                EnemyIconMetaConfig(DEFAULT_CLASSES, defaultMap)
            }
        }
    }
}

data class EnemyIconDetectedInstance(
    val classId: String,
    val score: Float,
    val stripBoxNorm: FloatArray,
    val elemMask: Int,
    val isStrict: Boolean,
    val isEnchanted: Boolean,
    val hasDigit: Boolean,
    val digitPrediction: IconDigitPrediction? = null,
    val bgProb: Float = 0f,
    val raceIdx: Int = 0,
    val raceProb: Float = 0f
)

data class EnemyIconInferenceResult(
    val detectedClasses: List<String>,
    val chips: List<WaveShieldChip>,
    val hints: BoardVisualHints,
    val elapsedMs: Double,
    val classPeaksScreenRatio: Map<String, Pair<Float, Float>> = emptyMap(),
    val instances: List<EnemyIconDetectedInstance> = emptyList(),
    val usedDedicatedDigitModel: Boolean = false
)

/**
 * Pure Kotlin upper-battle viewport preprocessor for `#3 EnemyIconNetV3-XL`:
 * crops `x in [0.04..0.96], y in [0.08..0.42]` and resamples to `[1, 3, 288, 512]` NCHW Float32 `[0, 1]`
 * using exact box-area averaging (matching Python `PIL.Image.resize(BOX)` 1:1) while masking out
 * any overlapping AutoDora floating overlay rectangle (`excludeRect`).
 */
object EnemyIconStripPreprocessor {
    const val STRIP_H = 288
    const val STRIP_W = 512
    private const val MASK_R = 18f
    private const val MASK_G = 20f
    private const val MASK_B = 26f

    fun fillStripNchw(
        frame: VisionFrame,
        excludeRect: IntArray? = null,
        stripH: Int = STRIP_H,
        stripW: Int = STRIP_W
    ): FloatArray {
        val planeSize = stripH * stripW
        val dst = FloatArray(3 * planeSize)
        val w = frame.width.coerceAtLeast(32)
        val h = frame.height.coerceAtLeast(32)
        val xStart = w * 0.04f
        val xSpan = w * 0.92f
        val yStart = h * 0.08f
        val ySpan = h * 0.34f
        val maxX = w - 1
        val maxY = h - 1
        val inv255 = 1f / 255f

        val exL = excludeRect?.getOrNull(0) ?: -1
        val exT = excludeRect?.getOrNull(1) ?: -1
        val exR = excludeRect?.getOrNull(2) ?: -1
        val exB = excludeRect?.getOrNull(3) ?: -1
        val hasEx = exR > exL && exB > exT

        val gOff = planeSize
        val bOff = 2 * planeSize

        val stepX = xSpan / stripW
        val stepY = ySpan / stripH

        if (stepX <= 1.15f && stepY <= 1.15f) {
            for (py in 0 until stripH) {
                val sy = (yStart + (py + 0.5f) * stepY - 0.5f).coerceIn(0f, maxY.toFloat())
                val y0 = floor(sy.toDouble()).toInt().coerceIn(0, maxY)
                val y1 = (y0 + 1).coerceAtMost(maxY)
                val wy1 = sy - y0
                val wy0 = 1f - wy1
                val rowBase = py * stripW
                for (px in 0 until stripW) {
                    val sx = (xStart + (px + 0.5f) * stepX - 0.5f).coerceIn(0f, maxX.toFloat())
                    val x0 = floor(sx.toDouble()).toInt().coerceIn(0, maxX)
                    val x1 = (x0 + 1).coerceAtMost(maxX)
                    val idx = rowBase + px
                    if (hasEx && x0 in exL until exR && y0 in exT until exB) {
                        dst[idx] = MASK_R * inv255
                        dst[gOff + idx] = MASK_G * inv255
                        dst[bOff + idx] = MASK_B * inv255
                        continue
                    }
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
                    dst[idx] = (rr * inv255).coerceIn(0f, 1f)
                    dst[gOff + idx] = (gg * inv255).coerceIn(0f, 1f)
                    dst[bOff + idx] = (bb * inv255).coerceIn(0f, 1f)
                }
            }
            return dst
        }

        for (py in 0 until stripH) {
            val fy0 = (yStart + py * stepY).coerceIn(0f, maxY.toFloat())
            val fy1 = (yStart + (py + 1) * stepY).coerceIn(fy0 + 0.5f, h.toFloat())
            val iy0 = fy0.toInt().coerceIn(0, maxY)
            val iy1 = (fy1 - 1e-4f).toInt().coerceIn(iy0, maxY)
            val rowBase = py * stripW

            for (px in 0 until stripW) {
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
                        val rowInExY = hasEx && sy in exT until exB
                        var sx = ix0
                        while (sx <= ix1) {
                            val wx = minOf(fx1, (sx + 1).toFloat()) - maxOf(fx0, sx.toFloat())
                            if (wx > 1e-4f) {
                                val ww = wx * wy
                                if (rowInExY && sx in exL until exR) {
                                    rSum += MASK_R * ww
                                    gSum += MASK_G * ww
                                    bSum += MASK_B * ww
                                } else {
                                    val argb = frame.getArgb(sx, sy)
                                    rSum += ((argb ushr 16) and 0xFF) * ww
                                    gSum += ((argb ushr 8) and 0xFF) * ww
                                    bSum += (argb and 0xFF) * ww
                                }
                                wSum += ww
                            }
                            sx++
                        }
                    }
                    sy++
                }

                val idx = rowBase + px
                if (wSum > 1e-5f) {
                    val inv = inv255 / wSum
                    dst[idx] = (rSum * inv).coerceIn(0f, 1f)
                    dst[gOff + idx] = (gSum * inv).coerceIn(0f, 1f)
                    dst[bOff + idx] = (bSum * inv).coerceIn(0f, 1f)
                }
            }
        }
        return dst
    }
}

/**
 * Maps threshold-passing `EnemyIconNetV3-XL` instances + `#4 IconDigitRoIHead-XL` numeric predictions
 * into validated composite solver chips & `BoardVisualHints`, merging multi-enemy element masks!
 */
object EnemyIconChipMapper {

    val NUMERIC_ELIGIBLE_V3_CLASSES = setOf(
        "ICON_MIN_COMBO",
        "ICON_MAX_COMBO",
        "ICON_EXACT_COMBO",
        "ICON_DIGITAL_COUNT",
        "ICON_MAX_ELEM_ORBS",
        "ICON_STEP_LIMIT",
        "ICON_THREE_ELEMENTS",
        "ICON_ORB_GROUP_SIZE",
        "ICON_ELEM_BURST",
        "ICON_WAVE1_KIND",
        "ICON_COLUMN_CLEAR"
    )

    private val MERGEABLE_MASK_CHIP_IDS = setOf(
        "anti_first_wave",
        "forbid_all",
        "clear_all_element",
        "keep_element_at_least_one",
        "unmatchable_elements",
        "require_enchanted_elements",
        "start_element_shield",
        "forbid_cross",
        "cross_shield",
        "l_shape",
        "t_shape",
        "square_2x2",
        "square_3x3"
    )

    fun formatMaskCn(mask: Int): String {
        val sb = StringBuilder(6)
        for (e in 0..5) {
            if (((mask ushr e) and 1) != 0) {
                sb.append(EnemyBadgeDigitExtractor.elementCodeNameCn(e))
            }
        }
        return sb.toString()
    }

    fun formatRaceMaskCn(raceMask: Int): String {
        val sb = StringBuilder(7)
        for (r in RaceType.ALL_RACES) {
            if ((raceMask and r.bitMask) != 0) {
                sb.append(
                    when (r) {
                        RaceType.GOD -> "神"
                        RaceType.DEMON -> "魔"
                        RaceType.HUMAN -> "人"
                        RaceType.BEAST -> "兽"
                        RaceType.DRAGON -> "龙"
                        RaceType.ELF -> "妖"
                        RaceType.MACHINA -> "机"
                        RaceType.NONE -> ""
                    }
                )
            }
        }
        return sb.toString()
    }

    /**
     * Decodes already-softmaxed V4 in-graph `IconRoIVerifierXL` digit/op/unit probability vectors
     * into an [IconDigitPrediction] (`0..99`, `100=NO_DIGIT`, `NONE/>=/=/<=`, `NONE/COM/NUM/STEP/PCT/CD_IGNORE`).
     */
    fun decodeV4DigitProbs(
        valProbs: FloatArray,
        opProbs: FloatArray,
        unitProbs: FloatArray,
        ops: List<String> = IconDigitMetaConfig.DEFAULT_OPS,
        units: List<String> = IconDigitMetaConfig.DEFAULT_UNITS,
        minValueConfidence: Float = 0.50f
    ): IconDigitPrediction {
        var bestValIdx = 100
        var bestValProb = -1f
        for (i in valProbs.indices) {
            if (valProbs[i] > bestValProb) {
                bestValProb = valProbs[i]
                bestValIdx = i
            }
        }
        var bestOpIdx = 0
        var bestOpProb = -1f
        for (i in opProbs.indices) {
            if (opProbs[i] > bestOpProb) {
                bestOpProb = opProbs[i]
                bestOpIdx = i
            }
        }
        var bestUnitIdx = 0
        var bestUnitProb = -1f
        for (i in unitProbs.indices) {
            if (unitProbs[i] > bestUnitProb) {
                bestUnitProb = unitProbs[i]
                bestUnitIdx = i
            }
        }
        val opStr = ops.getOrElse(bestOpIdx) { "NONE" }
        val unitStr = units.getOrElse(bestUnitIdx) { "NONE" }
        val isCd = unitStr == "CD_IGNORE" && bestUnitProb >= 0.50f
        val numVal = if (!isCd && bestValIdx in 0..99 && bestValProb >= minValueConfidence) bestValIdx else null
        return IconDigitPrediction(
            digitValue = numVal,
            valueConfidence = bestValProb.coerceIn(0f, 1f),
            op = opStr,
            opConfidence = bestOpProb.coerceIn(0f, 1f),
            unit = if (isCd) "CD_IGNORE" else unitStr,
            unitConfidence = bestUnitProb.coerceIn(0f, 1f)
        )
    }

    private fun lowestBitIndex(mask: Int): Int {
        for (e in 0..5) {
            if (((mask ushr e) and 1) != 0) return e
        }
        return -1
    }

    fun stripRatioToScreenRatio(cxNorm: Float, cyNorm: Float): Pair<Float, Float> {
        val sx = (0.04f + cxNorm.coerceIn(0f, 1f) * 0.92f).coerceIn(0.04f, 0.96f)
        val sy = (0.08f + cyNorm.coerceIn(0f, 1f) * 0.34f).coerceIn(0.08f, 0.42f)
        return sx to sy
    }

    /**
     * V3-XL Multi-Instance + 13-dim Attribute + `#4 IconDigitRoIHead-XL` Mapper.
     */
    fun mapV3Instances(
        iconProbs: FloatArray,
        config: EnemyIconMetaConfig,
        rawInstances: List<EnemyIconDetectedInstance>,
        frame: VisionFrame? = null,
        excludeRect: IntArray? = null,
        usedDedicatedDigitModel: Boolean = false
    ): EnemyIconInferenceResult {
        val detectedSet = LinkedHashSet<String>()
        val validInstances = ArrayList<EnemyIconDetectedInstance>()
        val rawChips = ArrayList<WaveShieldChip>()
        val peakMap = LinkedHashMap<String, Pair<Float, Float>>()

        var hasMonochrome = false
        var hasBurning = false
        var hasSticky = false
        var hasOrbProtection = false
        var hasVoidMark = false

        val clsIndexMap = HashMap<String, Int>(config.classes.size)
        for (i in config.classes.indices) {
            clsIndexMap[config.classes[i]] = i
        }

        for (inst in rawInstances) {
            val cIdx = clsIndexMap[inst.classId] ?: continue
            val th = config.thresholds[inst.classId] ?: 1.01f
            // Both global class probability and instance peak score must pass the calibrated 0-FP threshold
            val clsProb = iconProbs.getOrElse(cIdx) { 0f }
            if (clsProb < th || inst.score < (th - 0.04f).coerceAtLeast(0.45f)) continue

            val cxNorm = 0.5f * (inst.stripBoxNorm[0] + inst.stripBoxNorm[2])
            val cyNorm = 0.5f * (inst.stripBoxNorm[1] + inst.stripBoxNorm[3])
            val screenRatio = stripRatioToScreenRatio(cxNorm, cyNorm)

            // Suppress team-portrait zone (`yScreen > 0.385`, safe on both 16:9 and 20:9 stacked columns)
            // and floating UI `excludeRect` (plus bottom-right pause/gauge button).
            if (screenRatio.second > 0.385f || (screenRatio.first > 0.86f && screenRatio.second > 0.27f)) {
                continue
            }
            if (frame != null && excludeRect != null && excludeRect.size >= 4) {
                val px = (screenRatio.first * frame.width).toInt()
                val py = (screenRatio.second * frame.height).toInt()
                if (px in excludeRect[0] until excludeRect[2] && py in excludeRect[1] until excludeRect[3]) {
                    continue
                }
            }
            // Reject Stage-2 V4 explicit `BACKGROUND` hard-negative veto OR enemy `CD 1..9` turn counters
            if (inst.bgProb >= 0.45f || inst.digitPrediction?.isCdIgnore == true) {
                continue
            }

            detectedSet.add(inst.classId)
            validInstances.add(inst)
            if (inst.classId !in peakMap) {
                peakMap[inst.classId] = screenRatio
            }

            // Prefer neural 6-bit element mask; fall back to local HSV extractor when unambiguous
            var mask = inst.elemMask and 0x3F
            if (mask == 0 && frame != null) {
                val hsvEl = EnemyBadgeDigitExtractor.extractSingleElementFromIcon(
                    frame = frame,
                    iconClass = inst.classId,
                    cxRatio = screenRatio.first,
                    cyRatio = screenRatio.second,
                    excludeRect = excludeRect
                )
                if (hsvEl in 0..5) mask = 1 shl hsvEl
            }

            val dp = inst.digitPrediction
            val numVal = dp?.digitValue

            when (inst.classId) {
                "ICON_PUZZLE" -> {
                    val el = lowestBitIndex(mask)
                    val raceType = if (inst.raceIdx in 1..7 && inst.raceProb >= 0.58f) {
                        RaceType.fromCode(inst.raceIdx)
                    } else {
                        RaceType.NONE
                    }
                    val raceMask = raceType.bitMask
                    val packed = (if (inst.isStrict) 1 else 0) or
                        (if (inst.isEnchanted) 2 else 0) or
                        (if (el in 0..5) ((el + 1) shl 2) else 0)
                    val parts = ArrayList<String>(4)
                    parts.add(if (inst.isStrict) "严格拼图盾" else "拼图盾")
                    if (inst.isEnchanted) parts.add("强化")
                    if (el in 0..5) parts.add(EnemyBadgeDigitExtractor.elementCodeNameCn(el))
                    if (raceMask != 0) parts.add("${formatRaceMaskCn(raceMask)}族")
                    rawChips.add(
                        WaveShieldChip(
                            id = "puzzle_shield",
                            label = "${parts.joinToString("·")}(图标)",
                            category = ShieldCategory.SHAPE_AND_PUZZLE,
                            autoDetected = true,
                            paramInt = packed,
                            paramElementMask = raceMask
                        )
                    )
                }
                "ICON_MIN_COMBO" -> {
                    if (numVal != null && numVal in 2..19) {
                        if (inst.isStrict) {
                            rawChips.add(WaveShieldChip("min_first_combo", "首消 ≥ ${numVal}C(图标)", ShieldCategory.COMBO, autoDetected = true, paramInt = numVal))
                        } else {
                            rawChips.add(WaveShieldChip("min_combo", "≥ ${numVal}C(图标)", ShieldCategory.COMBO, autoDetected = true, paramInt = numVal))
                        }
                    }
                }
                "ICON_MAX_COMBO" -> {
                    if (numVal != null && numVal in 1..15) {
                        rawChips.add(WaveShieldChip("max_combo", "≤ ${numVal}C(图标)", ShieldCategory.COMBO, autoDetected = true, paramInt = numVal))
                    }
                }
                "ICON_EXACT_COMBO" -> {
                    if (numVal != null && numVal in 1..19) {
                        rawChips.add(WaveShieldChip("exact_first_combo", "首消 ${numVal}C(图标)", ShieldCategory.COMBO, autoDetected = true, paramInt = numVal))
                    }
                }
                "ICON_EQUAL_COMBO" -> {
                    var eqMask = mask
                    if (Integer.bitCount(eqMask) < 2 && frame != null) {
                        eqMask = EnemyBadgeDigitExtractor.extractEqualComboMask(frame, screenRatio.first, screenRatio.second, excludeRect)
                    }
                    if (Integer.bitCount(eqMask) >= 2) {
                        rawChips.add(WaveShieldChip("equal_pair_light_dark", "${formatMaskCn(eqMask)}同C盾(图标)", ShieldCategory.COMBO, autoDetected = true, paramElementMask = 0x100 or eqMask))
                    }
                }
                "ICON_NO_CASCADE" -> rawChips.add(WaveShieldChip("no_cascade", "禁天降(图标)", ShieldCategory.COMBO, autoDetected = true))
                "ICON_ANTI_FIRST_WAVE" -> {
                    if (mask != 0) {
                        rawChips.add(WaveShieldChip("anti_first_wave", "反首消${formatMaskCn(mask)}(图标)", ShieldCategory.COUNT_AND_ELEMENT, autoDetected = true, paramElementMask = mask))
                    }
                }
                "ICON_FORBID_ALL" -> {
                    val avoidRace = if (inst.raceIdx in 1..7 && inst.raceProb >= 0.58f) {
                        RaceType.fromCode(inst.raceIdx)
                    } else {
                        RaceType.NONE
                    }
                    if (avoidRace != RaceType.NONE) {
                        val rMask = avoidRace.bitMask
                        rawChips.add(
                            WaveShieldChip(
                                id = "forbid_race_orb_shield",
                                label = "避消${formatRaceMaskCn(rMask)}族符石(图标)",
                                category = ShieldCategory.COUNT_AND_ELEMENT,
                                autoDetected = true,
                                paramInt = rMask
                            )
                        )
                    } else if (mask != 0) {
                        rawChips.add(WaveShieldChip("forbid_all", "禁消${formatMaskCn(mask)}(图标)", ShieldCategory.COUNT_AND_ELEMENT, autoDetected = true, paramElementMask = mask))
                    }
                }
                "ICON_FIVE_ELEMENTS" -> {
                    if (inst.isEnchanted) {
                        rawChips.add(WaveShieldChip("five_elements_enchanted", "五属强化盾(图标)", ShieldCategory.COUNT_AND_ELEMENT, autoDetected = true))
                    } else {
                        rawChips.add(WaveShieldChip("five_elements", "五属盾(图标)", ShieldCategory.COUNT_AND_ELEMENT, autoDetected = true))
                    }
                }
                "ICON_THREE_ELEMENTS" -> {
                    if (mask != 0) {
                        val enchBits = if (inst.isEnchanted) (mask shl 8) else 0
                        val enchSuffix = if (inst.isEnchanted) "强化" else ""
                        rawChips.add(
                            WaveShieldChip(
                                id = "require_elements",
                                label = "${formatMaskCn(mask)}${enchSuffix}盾(图标)",
                                category = ShieldCategory.COUNT_AND_ELEMENT,
                                autoDetected = true,
                                paramInt = if (inst.isEnchanted) 1 else 0,
                                paramElementMask = mask or enchBits
                            )
                        )
                    } else {
                        val k = if (numVal != null && numVal in 2..5) numVal else 3
                        if (k == 5) {
                            val cid = if (inst.isEnchanted) "five_elements_enchanted" else "five_elements"
                            val lbl = if (inst.isEnchanted) "五属强化盾(图标)" else "五属盾(图标)"
                            rawChips.add(WaveShieldChip(cid, lbl, ShieldCategory.COUNT_AND_ELEMENT, autoDetected = true))
                        } else {
                            rawChips.add(WaveShieldChip("min_distinct_elements", "≥${k}属同消盾(图标)", ShieldCategory.COUNT_AND_ELEMENT, autoDetected = true, paramInt = k))
                        }
                    }
                }
                "ICON_ENCHANTED_BREAKTHROUGH" -> {
                    if (mask != 0) {
                        rawChips.add(WaveShieldChip("require_enchanted_elements", "${formatMaskCn(mask)}强化盾(图标)", ShieldCategory.COUNT_AND_ELEMENT, autoDetected = true, paramElementMask = mask))
                    } else {
                        rawChips.add(WaveShieldChip("any_enchanted_orb_shield", "强化突破(图标)", ShieldCategory.COUNT_AND_ELEMENT, autoDetected = true))
                    }
                }
                "ICON_CROSS_SHIELD" -> {
                    val cnt = if (numVal != null && numVal in 1..3) numVal else 1
                    val nm = if (mask != 0) "${formatMaskCn(mask)}十字盾(图标)" else "十字限盾(图标)"
                    rawChips.add(WaveShieldChip("cross_shield", nm, ShieldCategory.SHAPE_AND_PUZZLE, autoDetected = true, paramInt = cnt, paramElementMask = mask))
                }
                "ICON_FORBID_CROSS" -> {
                    val m = if (mask != 0) mask else 0x3F
                    val nm = if (mask != 0) "禁消${formatMaskCn(mask)}十字(图标)" else "十之诅咒(图标)"
                    rawChips.add(WaveShieldChip("forbid_cross", nm, ShieldCategory.SHAPE_AND_PUZZLE, autoDetected = true, paramElementMask = m))
                }
                "ICON_L_SHAPE" -> {
                    val cnt = if (numVal != null && numVal in 1..3) numVal else 1
                    val suffix = if (cnt >= 2) "×$cnt" else ""
                    val nm = if (mask != 0) "${formatMaskCn(mask)}L字盾$suffix(图标)" else "L字限盾$suffix(图标)"
                    rawChips.add(WaveShieldChip("l_shape", nm, ShieldCategory.SHAPE_AND_PUZZLE, autoDetected = true, paramInt = cnt, paramElementMask = mask))
                }
                "ICON_T_SHAPE" -> {
                    val cnt = if (numVal != null && numVal in 1..3) numVal else 1
                    val suffix = if (cnt >= 2) "×$cnt" else ""
                    val nm = if (mask != 0) "${formatMaskCn(mask)}T字盾$suffix(图标)" else "T字限盾$suffix(图标)"
                    rawChips.add(WaveShieldChip("t_shape", nm, ShieldCategory.SHAPE_AND_PUZZLE, autoDetected = true, paramInt = cnt, paramElementMask = mask))
                }
                "ICON_SQUARE_2X2" -> {
                    val cnt = if (numVal != null && numVal in 1..3) numVal else 1
                    val suffix = if (cnt >= 2) "×$cnt" else ""
                    val nm = if (mask != 0) "${formatMaskCn(mask)}田字盾$suffix(图标)" else "田字盾$suffix(图标)"
                    rawChips.add(WaveShieldChip("square_2x2", nm, ShieldCategory.SHAPE_AND_PUZZLE, autoDetected = true, paramInt = cnt, paramElementMask = mask))
                }
                "ICON_SQUARE_3X3" -> {
                    val cnt = if (numVal != null && numVal in 1..2) numVal else 1
                    val suffix = if (cnt >= 2) "×$cnt" else ""
                    val nm = if (mask != 0) "${formatMaskCn(mask)}正方3×3$suffix(图标)" else "正方 3×3 盾$suffix(图标)"
                    rawChips.add(WaveShieldChip("square_3x3", nm, ShieldCategory.SHAPE_AND_PUZZLE, autoDetected = true, paramInt = cnt, paramElementMask = mask))
                }
                "ICON_DIGITAL_COUNT" -> {
                    if (numVal != null && numVal in 3..36) {
                        rawChips.add(WaveShieldChip("digital_orb_count", "首消 $numVal 粒(图标)", ShieldCategory.COUNT_AND_ELEMENT, autoDetected = true, paramInt = numVal, paramElementMask = mask))
                    }
                }
                "ICON_MAX_ELEM_ORBS" -> {
                    if (numVal != null && numVal in 0..30 && mask != 0) {
                        rawChips.add(WaveShieldChip("max_element_orbs", "${formatMaskCn(mask)}≤${numVal}粒(图标)", ShieldCategory.COUNT_AND_ELEMENT, autoDetected = true, paramInt = numVal, paramElementMask = mask))
                    }
                }
                "ICON_FULL_BOARD_CLEAR" -> {
                    rawChips.add(WaveShieldChip("first_wave_full_clear", "首消全版(图标)", ShieldCategory.COUNT_AND_ELEMENT, autoDetected = true))
                }
                "ICON_CLEAR_ALL_ELEMENT", "ICON_FULL_CLEAR" -> {
                    if (mask != 0) {
                        rawChips.add(WaveShieldChip("clear_all_element", "首消全${formatMaskCn(mask)}(图标)", ShieldCategory.COUNT_AND_ELEMENT, autoDetected = true, paramElementMask = mask))
                    } else if (inst.classId == "ICON_FULL_CLEAR") {
                        rawChips.add(WaveShieldChip("first_wave_full_clear", "首消全版(图标)", ShieldCategory.COUNT_AND_ELEMENT, autoDetected = true))
                    }
                }
                "ICON_ORB_PROTECTION" -> {
                    hasOrbProtection = true
                    val lbl = if (mask != 0) "留底${formatMaskCn(mask)}≥1(图标)" else "符石加护(图标)"
                    rawChips.add(
                        WaveShieldChip(
                            id = "keep_element_at_least_one",
                            label = lbl,
                            category = ShieldCategory.COUNT_AND_ELEMENT,
                            autoDetected = true,
                            paramElementMask = mask
                        )
                    )
                }
                "ICON_RACE_SHIELD" -> {
                    val raceType = if (inst.raceIdx in 1..7 && inst.raceProb >= 0.58f) {
                        RaceType.fromCode(inst.raceIdx)
                    } else {
                        RaceType.NONE
                    }
                    val raceMask = raceType.bitMask
                    val lbl = if (raceMask != 0) {
                        "${formatRaceMaskCn(raceMask)}族符石盾(图标)"
                    } else {
                        "种族符石盾(图标)"
                    }
                    rawChips.add(
                        WaveShieldChip(
                            id = "race_orb_shield",
                            label = lbl,
                            category = ShieldCategory.COUNT_AND_ELEMENT,
                            autoDetected = true,
                            paramInt = raceMask,
                            paramElementMask = mask
                        )
                    )
                }
                "ICON_UNMATCHABLE" -> {
                    if (mask != 0) {
                        rawChips.add(WaveShieldChip("unmatchable_elements", "${formatMaskCn(mask)}禁咒(图标)", ShieldCategory.COUNT_AND_ELEMENT, autoDetected = true, paramElementMask = mask))
                    }
                }
                "ICON_STEP_LIMIT" -> {
                    if (numVal != null && numVal in 3..99) {
                        if (dp?.op == "=") {
                            rawChips.add(WaveShieldChip("exact_steps", "= $numVal 步(图标)", ShieldCategory.HAZARD_AND_PATH, autoDetected = true, paramInt = numVal))
                        } else {
                            rawChips.add(WaveShieldChip("step_limit", "≤ $numVal 步(图标)", ShieldCategory.HAZARD_AND_PATH, autoDetected = true, paramInt = numVal))
                        }
                    }
                }
                "ICON_TRAFFIC_LIGHT" -> rawChips.add(WaveShieldChip("traffic_light", "起结有序(图标)", ShieldCategory.HAZARD_AND_PATH, autoDetected = true))
                "ICON_CHAR_ORB_TERRAIN" -> rawChips.add(WaveShieldChip("char_orb_terrain", "角色地形(图标)", ShieldCategory.HAZARD_AND_PATH, autoDetected = true))
                "ICON_STARTING_BUOY" -> rawChips.add(WaveShieldChip("starting_buoy_shield", "起动浮标(图标)", ShieldCategory.COUNT_AND_ELEMENT, autoDetected = true))
                "ICON_BURNING_TRAIL" -> {
                    rawChips.add(WaveShieldChip("zero_trail_burning", "燃烧地形(图标)", ShieldCategory.HAZARD_AND_PATH, autoDetected = true))
                    hasBurning = true
                }
                "ICON_CORROSION_TRAIL" -> {
                    rawChips.add(WaveShieldChip("trail_corrosion", "轨迹/黏腐(图标)", ShieldCategory.HAZARD_AND_PATH, autoDetected = true, paramInt = 15))
                    hasSticky = true
                }
                "ICON_MONOCHROME_DISGUISE" -> hasMonochrome = true
                "ICON_COLUMN_CLEAR" -> {
                    // Audited V4 slot for #88 次批消除盾 (Wave-2 cascade >=N or exact =N)
                    val w2Val = if (numVal != null && numVal in 1..6) numVal else 1
                    val exactBit = if (dp?.op == "=") 0x100 else 0
                    val sym = if (exactBit != 0) "=" else "≥"
                    rawChips.add(
                        WaveShieldChip(
                            id = "second_wave_combo",
                            label = "次批 $sym${w2Val}C(图标)",
                            category = ShieldCategory.COMBO,
                            autoDetected = true,
                            paramInt = w2Val or exactBit,
                            paramElementMask = mask
                        )
                    )
                }
                "ICON_LUMINOUS" -> rawChips.add(WaveShieldChip("luminous_orb_shield", "流光符石盾(图标)", ShieldCategory.HAZARD_AND_PATH, autoDetected = true))
                "ICON_WEAKENED_FORBID" -> rawChips.add(WaveShieldChip("forbid_weakened_orb", "禁消弱化珠(图标)", ShieldCategory.HAZARD_AND_PATH, autoDetected = true))
                "ICON_ORB_GROUP_SIZE" -> {
                    // Audited: retired player-side 2-match team buff indicator; never emit dead enemy chip
                }
                "ICON_ELEM_BURST" -> {
                    if (numVal != null && numVal in 3..30 && mask != 0) {
                        rawChips.add(WaveShieldChip("elem_burst_shield", "${formatMaskCn(mask)}暴劫$numVal(图标)", ShieldCategory.COUNT_AND_ELEMENT, autoDetected = true, paramInt = numVal, paramElementMask = mask))
                    }
                }
                "ICON_VOID_MARK" -> {
                    hasVoidMark = true
                    if (mask != 0) {
                        rawChips.add(
                            WaveShieldChip(
                                id = "forbid_all",
                                label = "避消${formatMaskCn(mask)}·虚之印记(图标)",
                                category = ShieldCategory.COUNT_AND_ELEMENT,
                                autoDetected = true,
                                paramElementMask = mask
                            )
                        )
                    }
                }
            }
        }

        val mergedChips = mergeIconChips(rawChips)
        val hints = BoardVisualHints(
            hasMonochrome = hasMonochrome,
            hasBurning = hasBurning,
            hasSticky = hasSticky,
            hasOrbProtection = hasOrbProtection,
            hasSpecialMarkOrFruit = hasVoidMark,
            hasVoidMark = hasVoidMark
        )
        return EnemyIconInferenceResult(
            detectedClasses = detectedSet.toList(),
            chips = mergedChips,
            hints = hints,
            elapsedMs = 0.0,
            classPeaksScreenRatio = peakMap,
            instances = validInstances,
            usedDedicatedDigitModel = usedDedicatedDigitModel
        )
    }

    /**
     * Merges multiple instances of the same shield ID across multiple enemies (e.g., `反首消水` + `反首消火` -> `反首消水火`).
     */
    fun mergeIconChips(chips: List<WaveShieldChip>): List<WaveShieldChip> {
        if (chips.size <= 1) return chips
        val merged = LinkedHashMap<String, WaveShieldChip>(chips.size)
        for (c in chips) {
            val prev = merged[c.id]
            if (prev == null) {
                merged[c.id] = c
            } else if (c.id in MERGEABLE_MASK_CHIP_IDS) {
                val unionMask = (prev.paramElementMask or c.paramElementMask) and 0x3F
                val newLabel = when (c.id) {
                    "anti_first_wave" -> "反首消${formatMaskCn(unionMask)}(图标)"
                    "forbid_all" -> "禁消${formatMaskCn(unionMask)}(图标)"
                    "clear_all_element" -> "首消全${formatMaskCn(unionMask)}(图标)"
                    "keep_element_at_least_one" -> if (unionMask != 0) "留底${formatMaskCn(unionMask)}≥1(图标)" else "符石加护(图标)"
                    "unmatchable_elements" -> "${formatMaskCn(unionMask)}禁咒(图标)"
                    "require_enchanted_elements" -> "${formatMaskCn(unionMask)}强化盾(图标)"
                    "start_element_shield" -> "${formatMaskCn(unionMask)}起手盾(图标)"
                    "forbid_cross" -> "禁消${formatMaskCn(unionMask)}十字(图标)"
                    else -> c.label
                }
                merged[c.id] = prev.copy(
                    label = newLabel,
                    paramInt = maxOf(prev.paramInt, c.paramInt),
                    paramElementMask = unionMask
                )
            } else if (c.id == "require_elements") {
                val reqMask = (prev.paramElementMask and 0x3F) or (c.paramElementMask and 0x3F)
                val enchMask = ((prev.paramElementMask ushr 8) and 0x3F) or ((c.paramElementMask ushr 8) and 0x3F)
                val enchSuffix = if (enchMask != 0) "强化" else ""
                merged[c.id] = prev.copy(
                    label = "${formatMaskCn(reqMask)}${enchSuffix}盾(图标)",
                    paramInt = if (enchMask == reqMask && reqMask != 0) 1 else 0,
                    paramElementMask = reqMask or ((enchMask and 0x3F) shl 8)
                )
            } else if (c.id == "race_orb_shield" || c.id == "forbid_race_orb_shield") {
                val unionRace = (prev.paramInt or c.paramInt) and 0x7F
                val unionElem = (prev.paramElementMask or c.paramElementMask) and 0x3F
                val rLbl = if (c.id == "forbid_race_orb_shield") {
                    if (unionRace != 0) "避消${formatRaceMaskCn(unionRace)}族符石(图标)" else "避消种族符石(图标)"
                } else {
                    if (unionRace != 0) "${formatRaceMaskCn(unionRace)}族符石盾(图标)" else "种族符石盾(图标)"
                }
                merged[c.id] = prev.copy(
                    label = rLbl,
                    paramInt = unionRace,
                    paramElementMask = unionElem
                )
            } else if (c.id == "puzzle_shield") {
                val base = if (c.paramInt > prev.paramInt) c else prev
                merged[c.id] = base.copy(paramElementMask = (prev.paramElementMask and 0xFF) or (c.paramElementMask and 0xFF))
            } else if (c.id == "min_combo" || c.id == "min_first_combo") {
                val best = maxOf(prev.paramInt, c.paramInt)
                val lbl = if (c.id == "min_first_combo") "首消 ≥${best}C(图标)" else "≥${best}C(图标)"
                merged[c.id] = prev.copy(label = lbl, paramInt = best)
            } else if (c.id == "max_combo") {
                val best = if (prev.paramInt > 0 && c.paramInt > 0) minOf(prev.paramInt, c.paramInt) else maxOf(prev.paramInt, c.paramInt)
                merged[c.id] = prev.copy(label = "≤${best}C(图标)", paramInt = best)
            } else if (c.id == "step_limit") {
                val best = if (prev.paramInt > 0 && c.paramInt > 0) minOf(prev.paramInt, c.paramInt) else maxOf(prev.paramInt, c.paramInt)
                merged[c.id] = prev.copy(label = "限${best}步(图标)", paramInt = best)
            } else if (c.id == "max_element_orbs" && prev.paramElementMask == c.paramElementMask) {
                val best = if (prev.paramInt > 0 && c.paramInt > 0) minOf(prev.paramInt, c.paramInt) else maxOf(prev.paramInt, c.paramInt)
                merged[c.id] = prev.copy(paramInt = best)
            }
        }
        return merged.values.toList()
    }

    /**
     * Backwards-compatible legacy mapper for `[C]` class probabilities + optional `[C, 2]` `(gx, gy)` peaks.
     */
    fun mapDetections(
        probs: FloatArray,
        config: EnemyIconMetaConfig,
        peaksGrid: Array<FloatArray>? = null,
        frame: VisionFrame? = null,
        excludeRect: IntArray? = null
    ): EnemyIconInferenceResult {
        val synthInstances = ArrayList<EnemyIconDetectedInstance>()
        val count = minOf(probs.size, config.classes.size)
        for (i in 0 until count) {
            val cls = config.classes[i]
            val th = config.thresholds[cls] ?: 1.01f
            if (probs[i] < th) continue
            val pk = peaksGrid?.getOrNull(i)
            val (cxNorm, cyNorm) = if (pk != null && pk.size >= 2) {
                ((pk[0] + 0.5f) / 32f).coerceIn(0f, 1f) to ((pk[1] + 0.5f) / 20f).coerceIn(0f, 1f)
            } else {
                0.5f to 0.25f
            }
            val box = floatArrayOf(
                (cxNorm - 0.03f).coerceAtLeast(0f),
                (cyNorm - 0.04f).coerceAtLeast(0f),
                (cxNorm + 0.03f).coerceAtMost(1f),
                (cyNorm + 0.04f).coerceAtMost(1f)
            )
            synthInstances.add(
                EnemyIconDetectedInstance(
                    classId = cls,
                    score = probs[i],
                    stripBoxNorm = box,
                    elemMask = 0,
                    isStrict = false,
                    isEnchanted = false,
                    hasDigit = cls in NUMERIC_ELIGIBLE_V3_CLASSES
                )
            )
        }
        return mapV3Instances(
            iconProbs = probs,
            config = config,
            rawInstances = synthInstances,
            frame = frame,
            excludeRect = excludeRect,
            usedDedicatedDigitModel = false
        )
    }
}

/**
 * On-device unified `#3 EnemyIconUnifiedV4` (`9.79M FP32`, in-graph two-stage `448x768` 12-slot proposal +
 * `48x64` `GridSample` Dual-Path 2D+1D all-icon verifier + 7-Race & `0..99` digit reader) with graceful legacy
 * fallback to `#3 EnemyIconNetV3-XL` + `#4 IconDigitRoIHead-XL` (`ORT NEON 4T FP32`, `mmap`).
 */
class EnemyIconOnnxClassifier(
    private val context: Context,
    private val assetModelPath: String = DEFAULT_MODEL_ASSET_PATH,
    private val assetMetaPath: String = DEFAULT_META_ASSET_PATH,
    val iconDigitRecognizer: IconDigitOnnxRecognizer = IconDigitOnnxRecognizer(context)
) {
    private val sessionLock = Any()

    @Volatile
    private var env: OrtEnvironment? = null

    @Volatile
    private var mappedSession: MappedOrtSession? = null

    @Volatile
    private var inputName: String = "upper_strip"

    @Volatile
    private var checkedAvailability: Boolean = false

    @Volatile
    private var resolvedModelPath: String? = null

    val metaConfig: EnemyIconMetaConfig by lazy {
        val raw = runCatching {
            context.assets.open(assetMetaPath).bufferedReader(Charsets.UTF_8).use { it.readText() }
        }.getOrDefault("")
        EnemyIconMetaConfig.fromJson(raw)
    }

    fun hasModel(): Boolean {
        if (!checkedAvailability) {
            checkedAvailability = true
            val list = runCatching { context.assets.list("models")?.toSet() ?: emptySet() }.getOrDefault(emptySet())
            val primary = assetModelPath.substringAfterLast('/')
            resolvedModelPath = when {
                primary in list -> assetModelPath
                "enemy_icon_v4.onnx" in list -> "models/enemy_icon_v4.onnx"
                "enemy_icon_v3.onnx" in list -> "models/enemy_icon_v3.onnx"
                "enemy_icon_v1.onnx" in list -> "models/enemy_icon_v1.onnx"
                else -> null
            }
        }
        return resolvedModelPath != null
    }

    fun hasDigitModel(): Boolean {
        hasModel()
        return resolvedModelPath?.endsWith("enemy_icon_v4.onnx") == true || iconDigitRecognizer.hasModel()
    }

    private fun ensureLoaded(): Boolean = synchronized(sessionLock) {
        if (mappedSession != null) return true
        if (!hasModel()) return false
        val path = resolvedModelPath ?: return false
        return runCatching {
            val ortEnv = env ?: OrtEnvironment.getEnvironment().also { env = it }
            val opened = OrtSessionHelper.openAssetSessionZeroCopy(
                context = context,
                ortEnv = ortEnv,
                assetPath = path,
                numThreads = 4,
                dynamicShapes = false
            )
            inputName = opened.session.inputNames.firstOrNull() ?: "upper_strip"
            mappedSession = opened
            true
        }.getOrElse { false }
    }

    fun classifyBitmap(bitmap: Bitmap, excludeRect: IntArray? = null): EnemyIconInferenceResult? {
        if (bitmap.isRecycled || bitmap.width < 64 || bitmap.height < 64) return null
        return classifyVisionFrame(DirectBitmapVisionFrame(bitmap), excludeRect)
    }

    fun classifyVisionFrame(frame: VisionFrame, excludeRect: IntArray? = null): EnemyIconInferenceResult? {
        if (!ensureLoaded()) return null
        val t0 = System.nanoTime()

        return runCatching {
            val cfg = metaConfig
            val sh = cfg.stripH
            val sw = cfg.stripW
            val nchw = EnemyIconStripPreprocessor.fillStripNchw(frame, excludeRect, stripH = sh, stripW = sw)
            val shape = longArrayOf(1L, 3L, sh.toLong(), sw.toLong())

            data class RawIconRun(
                val probs: FloatArray,
                val v3Boxes: Array<FloatArray>?,
                val v3Scores: FloatArray?,
                val v3ClsIds: LongArray?,
                val v3Attrs: Array<FloatArray>?,
                val v4BgProbs: FloatArray? = null,
                val v4RaceProbs: Array<FloatArray>? = null,
                val v4DigitVal: Array<FloatArray>? = null,
                val v4DigitOp: Array<FloatArray>? = null,
                val v4DigitUnit: Array<FloatArray>? = null,
                val legacyPeaks: Array<FloatArray>? = null
            )

            val runOut = synchronized(sessionLock) {
                val sess = mappedSession?.session ?: return null
                val ortEnv = env ?: return null
                OnnxTensor.createTensor(ortEnv, FloatBuffer.wrap(nchw), shape).use { tensor ->
                    sess.run(Collections.singletonMap(inputName, tensor)).use { result ->
                        @Suppress("UNCHECKED_CAST")
                        val probs = (result[0].value as Array<FloatArray>).firstOrNull() ?: return null
                        if (result.size() >= 10) {
                            @Suppress("UNCHECKED_CAST")
                            val boxes = (result[1].value as Array<Array<FloatArray>>)[0]
                            @Suppress("UNCHECKED_CAST")
                            val scores = (result[2].value as Array<FloatArray>)[0]
                            @Suppress("UNCHECKED_CAST")
                            val clsIds = (result[3].value as Array<LongArray>)[0]
                            @Suppress("UNCHECKED_CAST")
                            val attrs = (result[4].value as Array<Array<FloatArray>>)[0]
                            @Suppress("UNCHECKED_CAST")
                            val bgProbs = (result[5].value as Array<FloatArray>)[0]
                            @Suppress("UNCHECKED_CAST")
                            val raceProbs = (result[6].value as Array<Array<FloatArray>>)[0]
                            @Suppress("UNCHECKED_CAST")
                            val digVal = (result[7].value as Array<Array<FloatArray>>)[0]
                            @Suppress("UNCHECKED_CAST")
                            val digOp = (result[8].value as Array<Array<FloatArray>>)[0]
                            @Suppress("UNCHECKED_CAST")
                            val digUnit = (result[9].value as Array<Array<FloatArray>>)[0]
                            RawIconRun(probs, boxes, scores, clsIds, attrs, bgProbs, raceProbs, digVal, digOp, digUnit, null)
                        } else if (result.size() >= 5) {
                            @Suppress("UNCHECKED_CAST")
                            val boxes = (result[1].value as Array<Array<FloatArray>>)[0]
                            @Suppress("UNCHECKED_CAST")
                            val scores = (result[2].value as Array<FloatArray>)[0]
                            @Suppress("UNCHECKED_CAST")
                            val clsIds = (result[3].value as Array<LongArray>)[0]
                            @Suppress("UNCHECKED_CAST")
                            val attrs = (result[4].value as Array<Array<FloatArray>>)[0]
                            RawIconRun(probs, boxes, scores, clsIds, attrs)
                        } else {
                            @Suppress("UNCHECKED_CAST")
                            val rawPeaks = if (result.size() >= 2) {
                                runCatching { (result[1].value as? Array<Array<FloatArray>>)?.firstOrNull() }.getOrNull()
                            } else null
                            RawIconRun(probs, null, null, null, null, legacyPeaks = rawPeaks)
                        }
                    }
                }
            }

            val probs = runOut.probs
            val boxes = runOut.v3Boxes
            if (boxes != null && runOut.v3Scores != null && runOut.v3ClsIds != null && runOut.v3Attrs != null) {
                val scores = runOut.v3Scores
                val clsIds = runOut.v3ClsIds
                val attrs = runOut.v3Attrs
                val isUnifiedV4 = runOut.v4BgProbs != null &&
                    runOut.v4RaceProbs != null &&
                    runOut.v4DigitVal != null &&
                    runOut.v4DigitOp != null &&
                    runOut.v4DigitUnit != null

                val rawCandidates = ArrayList<EnemyIconDetectedInstance>(boxes.size)
                val digitRoiBoxes = ArrayList<FloatArray>()
                val digitRoiClasses = ArrayList<String>()
                val digitSlotIndices = ArrayList<Int>()

                for (k in boxes.indices) {
                    val cIdx = clsIds[k].toInt()
                    val clsName = cfg.classes.getOrNull(cIdx) ?: continue
                    val th = cfg.thresholds[clsName] ?: 1.01f
                    if (probs.getOrElse(cIdx) { 0f } < th || scores[k] < (th - 0.04f).coerceAtLeast(0.45f)) {
                        continue
                    }
                    val bgProb = if (isUnifiedV4) runOut.v4BgProbs!!.getOrElse(k) { 0f } else 0f
                    if (bgProb >= 0.45f) continue

                    val at = attrs[k]
                    var eMask = 0
                    for (bit in 0..5) {
                        if (at.getOrElse(bit) { 0f } >= 0.48f) {
                            eMask = eMask or (1 shl bit)
                        }
                    }
                    val strict = at.getOrElse(6) { 0f } >= 0.50f
                    val ench = at.getOrElse(7) { 0f } >= 0.50f
                    val hasDig = at.getOrElse(8) { 0f } >= 0.38f || clsName in EnemyIconChipMapper.NUMERIC_ELIGIBLE_V3_CLASSES

                    var raceIdx = 0
                    var raceProb = 0f
                    var embeddedDigit: IconDigitPrediction? = null
                    if (isUnifiedV4) {
                        val rp = runOut.v4RaceProbs!![k]
                        for (ri in 1 until minOf(8, rp.size)) {
                            if (rp[ri] > raceProb) {
                                raceProb = rp[ri]
                                raceIdx = ri
                            }
                        }
                        embeddedDigit = EnemyIconChipMapper.decodeV4DigitProbs(
                            valProbs = runOut.v4DigitVal!![k],
                            opProbs = runOut.v4DigitOp!![k],
                            unitProbs = runOut.v4DigitUnit!![k]
                        )
                    }

                    val instIdx = rawCandidates.size
                    rawCandidates.add(
                        EnemyIconDetectedInstance(
                            classId = clsName,
                            score = scores[k],
                            stripBoxNorm = boxes[k],
                            elemMask = eMask,
                            isStrict = strict,
                            isEnchanted = ench,
                            hasDigit = hasDig,
                            digitPrediction = embeddedDigit,
                            bgProb = bgProb,
                            raceIdx = raceIdx,
                            raceProb = raceProb
                        )
                    )
                    if (!isUnifiedV4 && hasDig) {
                        digitSlotIndices.add(instIdx)
                        digitRoiBoxes.add(boxes[k])
                        digitRoiClasses.add(clsName)
                    }
                }

                var usedDigitHead = isUnifiedV4
                if (!isUnifiedV4 && digitRoiBoxes.isNotEmpty() && iconDigitRecognizer.hasModel()) {
                    val preds = iconDigitRecognizer.recognizeStripBoxes(frame, digitRoiBoxes, digitRoiClasses)
                    usedDigitHead = true
                    for (j in digitSlotIndices.indices) {
                        val slot = digitSlotIndices[j]
                        val dp = preds.getOrNull(j)
                        if (dp != null) {
                            rawCandidates[slot] = rawCandidates[slot].copy(digitPrediction = dp)
                        }
                    }
                }

                val mapped = EnemyIconChipMapper.mapV3Instances(
                    iconProbs = probs,
                    config = cfg,
                    rawInstances = rawCandidates,
                    frame = frame,
                    excludeRect = excludeRect,
                    usedDedicatedDigitModel = usedDigitHead
                )
                return mapped.copy(elapsedMs = (System.nanoTime() - t0) / 1_000_000.0)
            }

            val mapped = EnemyIconChipMapper.mapDetections(probs, cfg, runOut.legacyPeaks, frame, excludeRect)
            mapped.copy(elapsedMs = (System.nanoTime() - t0) / 1_000_000.0)
        }.getOrNull()
    }

    fun close() = synchronized(sessionLock) {
        mappedSession?.close()
        mappedSession = null
        iconDigitRecognizer.close()
    }

    companion object {
        const val DEFAULT_MODEL_ASSET_PATH = "models/enemy_icon_v4.onnx"
        const val DEFAULT_META_ASSET_PATH = "models/enemy_icon_meta.json"
    }
}
