package com.autodora.next.vision

import com.autodora.next.model.Element
import com.autodora.next.model.RaceType
import org.junit.Assert.*
import org.junit.Test

class EnemyIconOnnxClassifierTest {

    private class GradientFrame(
        override val width: Int = 1080,
        override val height: Int = 2400
    ) : VisionFrame {
        override fun getArgb(x: Int, y: Int): Int {
            return if (y < height / 2) 0xFF2080C0.toInt() else 0xFFFFFFFF.toInt()
        }
    }

    @Test
    fun `fillStripNchw crops upper battle band to 1x3x288x512 in NCHW planar RGB`() {
        val nchw = EnemyIconStripPreprocessor.fillStripNchw(GradientFrame())
        val planeSize = EnemyIconStripPreprocessor.STRIP_H * EnemyIconStripPreprocessor.STRIP_W
        assertEquals(288, EnemyIconStripPreprocessor.STRIP_H)
        assertEquals(512, EnemyIconStripPreprocessor.STRIP_W)
        assertEquals(3 * planeSize, nchw.size)
        // Upper battle band lies strictly in y in [0.08..0.42] -> purely top half (0x20, 0x80, 0xC0)
        assertEquals(0x20 / 255f, nchw[0], 0.01f)
        assertEquals(0x80 / 255f, nchw[planeSize], 0.01f)
        assertEquals(0xC0 / 255f, nchw[2 * planeSize], 0.01f)
    }

    @Test
    fun `EnemyIconChipMapper maps non-parameterized safe shields and skips ambiguous numeric icons`() {
        assertEquals(43, EnemyIconMetaConfig.DEFAULT_CLASSES.size)
        val thMap = EnemyIconMetaConfig.DEFAULT_CLASSES.associateWith { 0.80f }.toMutableMap()
        thMap["ICON_FIVE_ELEMENTS"] = 1.01f
        val cfg = EnemyIconMetaConfig(
            classes = EnemyIconMetaConfig.DEFAULT_CLASSES,
            thresholds = thMap
        )
        val probs = FloatArray(EnemyIconMetaConfig.DEFAULT_CLASSES.size) { 0.10f }
        // Activate ICON_CROSS_SHIELD, ICON_EXACT_COMBO (ambiguous numeric without digit pred -> must skip!),
        // ICON_MONOCHROME_DISGUISE, and verify fail-safe 1.01f suppresses even 0.999f on ICON_FIVE_ELEMENTS.
        probs[EnemyIconMetaConfig.DEFAULT_CLASSES.indexOf("ICON_CROSS_SHIELD")] = 0.92f
        probs[EnemyIconMetaConfig.DEFAULT_CLASSES.indexOf("ICON_EXACT_COMBO")] = 0.99f
        probs[EnemyIconMetaConfig.DEFAULT_CLASSES.indexOf("ICON_FIVE_ELEMENTS")] = 0.999f
        probs[EnemyIconMetaConfig.DEFAULT_CLASSES.indexOf("ICON_MONOCHROME_DISGUISE")] = 0.88f

        val res = EnemyIconChipMapper.mapDetections(probs, cfg)
        assertEquals(listOf("ICON_EXACT_COMBO", "ICON_CROSS_SHIELD", "ICON_MONOCHROME_DISGUISE"), res.detectedClasses)
        assertEquals(listOf("cross_shield"), res.chips.map { it.id })
        assertTrue(res.hints.hasMonochrome)
        assertFalse(res.hints.hasElectrified)
        assertFalse(res.hints.hasFrozenOrPetrified)
    }

    @Test
    fun `fillStripNchw masks out overlapping floating UI excludeRect and rejects peaks inside excludeRect`() {
        val brightTopFrame = object : VisionFrame {
            override val width: Int = 576
            override val height: Int = 1280
            override fun getArgb(x: Int, y: Int): Int = 0xFFF0D040.toInt()
        }
        val exRect = intArrayOf(0, 0, 576, 600)
        val nchw = EnemyIconStripPreprocessor.fillStripNchw(brightTopFrame, exRect)
        assertEquals(18f / 255f, nchw[0], 0.01f)

        val thMap = EnemyIconMetaConfig.DEFAULT_CLASSES.associateWith { 0.75f }
        val cfg = EnemyIconMetaConfig(EnemyIconMetaConfig.DEFAULT_CLASSES, thMap)
        val probs = FloatArray(EnemyIconMetaConfig.DEFAULT_CLASSES.size) { 0.1f }
        val tIdx = EnemyIconMetaConfig.DEFAULT_CLASSES.indexOf("ICON_T_SHAPE")
        probs[tIdx] = 0.95f
        val peaks = Array(EnemyIconMetaConfig.DEFAULT_CLASSES.size) { floatArrayOf(4f, 2f) }
        val res = EnemyIconChipMapper.mapDetections(probs, cfg, peaks, brightTopFrame, exRect)
        assertTrue("Peak inside floating toolbar excludeRect must be suppressed!", res.chips.isEmpty())
    }

    @Test
    fun `mapV3Instances fuses composite attributes, multi-enemy masks, new V3 classes, and IconDigitRoIHead predictions`() {
        val classes = EnemyIconMetaConfig.DEFAULT_CLASSES
        val cfg = EnemyIconMetaConfig(classes, classes.associateWith { 0.70f })
        val probs = FloatArray(classes.size) { 0.05f }
        for (cid in listOf("ICON_PUZZLE", "ICON_ANTI_FIRST_WAVE", "ICON_MIN_COMBO", "ICON_STEP_LIMIT", "ICON_ORB_PROTECTION", "ICON_FORBID_CROSS")) {
            probs[classes.indexOf(cid)] = 0.94f
        }

        val instances = listOf(
            // 1) Water + Strict + Enchanted Puzzle Shield -> packed = 1 (strict) | 2 (ench) | ((0+1) << 2) = 7
            EnemyIconDetectedInstance(
                classId = "ICON_PUZZLE",
                score = 0.95f,
                stripBoxNorm = floatArrayOf(0.12f, 0.14f, 0.18f, 0.24f),
                elemMask = 1 shl 0, // WATER
                isStrict = true,
                isEnchanted = true,
                hasDigit = false
            ),
            // 2a) Enemy 1: Anti-First-Wave WATER
            EnemyIconDetectedInstance(
                classId = "ICON_ANTI_FIRST_WAVE",
                score = 0.91f,
                stripBoxNorm = floatArrayOf(0.24f, 0.14f, 0.30f, 0.24f),
                elemMask = 1 shl 0,
                isStrict = false,
                isEnchanted = false,
                hasDigit = false
            ),
            // 2b) Enemy 2: Anti-First-Wave FIRE -> must union with WATER into mask = 0b000011 (3)!
            EnemyIconDetectedInstance(
                classId = "ICON_ANTI_FIRST_WAVE",
                score = 0.89f,
                stripBoxNorm = floatArrayOf(0.54f, 0.14f, 0.60f, 0.24f),
                elemMask = 1 shl 1,
                isStrict = false,
                isEnchanted = false,
                hasDigit = false
            ),
            // 3) >= 8 COM from #4 IconDigitRoIHead-XL
            EnemyIconDetectedInstance(
                classId = "ICON_MIN_COMBO",
                score = 0.93f,
                stripBoxNorm = floatArrayOf(0.34f, 0.14f, 0.41f, 0.24f),
                elemMask = 0,
                isStrict = false,
                isEnchanted = false,
                hasDigit = true,
                digitPrediction = IconDigitPrediction(8, 0.98f, ">=", 0.97f, "COM", 0.99f)
            ),
            // 4) Exact `= 14 步` from #4 IconDigitRoIHead-XL -> `exact_steps(14)`
            EnemyIconDetectedInstance(
                classId = "ICON_STEP_LIMIT",
                score = 0.90f,
                stripBoxNorm = floatArrayOf(0.44f, 0.14f, 0.51f, 0.24f),
                elemMask = 0,
                isStrict = false,
                isEnchanted = false,
                hasDigit = true,
                digitPrediction = IconDigitPrediction(14, 0.96f, "=", 0.94f, "STEP", 0.98f)
            ),
            // 5) Enemy `CD 2` turn-counter distractor flagged as `CD_IGNORE` -> must be dropped!
            EnemyIconDetectedInstance(
                classId = "ICON_DIGITAL_COUNT",
                score = 0.92f,
                stripBoxNorm = floatArrayOf(0.64f, 0.14f, 0.72f, 0.24f),
                elemMask = 0,
                isStrict = false,
                isEnchanted = false,
                hasDigit = true,
                digitPrediction = IconDigitPrediction(null, 0.95f, "NONE", 0.99f, "CD_IGNORE", 0.99f)
            ),
            // 6) New V3 classes: Orb Protection (`keep_element_at_least_one`) & Forbid Cross (`forbid_cross`)
            EnemyIconDetectedInstance(
                classId = "ICON_ORB_PROTECTION",
                score = 0.92f,
                stripBoxNorm = floatArrayOf(0.74f, 0.14f, 0.80f, 0.24f),
                elemMask = 1 shl 3, // LIGHT
                isStrict = false,
                isEnchanted = false,
                hasDigit = false
            ),
            EnemyIconDetectedInstance(
                classId = "ICON_FORBID_CROSS",
                score = 0.91f,
                stripBoxNorm = floatArrayOf(0.82f, 0.14f, 0.88f, 0.24f),
                elemMask = 1 shl 4, // DARK
                isStrict = false,
                isEnchanted = false,
                hasDigit = false
            )
        )
        probs[classes.indexOf("ICON_DIGITAL_COUNT")] = 0.92f

        val res = EnemyIconChipMapper.mapV3Instances(probs, cfg, instances, usedDedicatedDigitModel = true)
        assertTrue(res.usedDedicatedDigitModel)
        assertFalse("CD_IGNORE distractor must be rejected!", "ICON_DIGITAL_COUNT" in res.detectedClasses)

        val byId = res.chips.associateBy { it.id }
        assertEquals(7, byId.getValue("puzzle_shield").paramInt)
        assertEquals(0b000011, byId.getValue("anti_first_wave").paramElementMask)
        assertEquals("反首消水火(图标)", byId.getValue("anti_first_wave").label)
        assertEquals(8, byId.getValue("min_combo").paramInt)
        assertEquals(14, byId.getValue("exact_steps").paramInt)
        assertEquals(1 shl 3, byId.getValue("keep_element_at_least_one").paramElementMask)
        assertEquals(1 shl 4, byId.getValue("forbid_cross").paramElementMask)
    }

    @Test
    fun `IconDigitOnnxRecognizer decodeLogits handles valid numbers, CD_IGNORE, and cropStripBoxToRoiNchw`() {
        val vLog = FloatArray(101) { -5f }
        vLog[17] = 9f
        val oLog = floatArrayOf(8f, -2f, -2f, -2f)
        val uLog = floatArrayOf(-3f, -3f, 9f, -3f, -3f, -3f) // NUM
        val pred = IconDigitOnnxRecognizer.decodeLogits(vLog, oLog, uLog)
        assertTrue(pred.hasValidNumber)
        assertEquals(17, pred.digitValue)
        assertEquals("NONE", pred.op)
        assertEquals("NUM", pred.unit)

        // CD_IGNORE unit must null out digitValue even if a raw digit slot had high logit
        val cdUnitLog = floatArrayOf(-3f, -3f, -3f, -3f, -3f, 10f)
        val cdPred = IconDigitOnnxRecognizer.decodeLogits(vLog, oLog, cdUnitLog)
        assertTrue(cdPred.isCdIgnore)
        assertNull(cdPred.digitValue)

        val roi = IconDigitOnnxRecognizer.cropStripBoxToRoiNchw(
            GradientFrame(),
            floatArrayOf(0.20f, 0.15f, 0.26f, 0.25f),
            iconClass = "ICON_DIGITAL_COUNT"
        )
        assertEquals(3 * 48 * 64, roi.size)
        assertEquals(0x20 / 255f, roi[0], 0.01f)
    }

    @Test
    fun `V4 unified Stage-2 supports explicit BACKGROUND veto, 7-Race shield readout, and in-graph digit probs`() {
        val classes = EnemyIconMetaConfig.DEFAULT_CLASSES
        val cfg = EnemyIconMetaConfig(classes, classes.associateWith { 0.70f }, stripH = 448, stripW = 768)
        val probs = FloatArray(classes.size) { 0.05f }
        probs[classes.indexOf("ICON_RACE_SHIELD")] = 0.96f
        probs[classes.indexOf("ICON_CROSS_SHIELD")] = 0.92f

        val instances = listOf(
            // Enemy 1: GOD race shield (`raceIdx = 1 -> RaceType.GOD.bitMask = 1`)
            EnemyIconDetectedInstance(
                classId = "ICON_RACE_SHIELD",
                score = 0.95f,
                stripBoxNorm = floatArrayOf(0.18f, 0.14f, 0.25f, 0.25f),
                elemMask = 0,
                isStrict = false,
                isEnchanted = false,
                hasDigit = false,
                bgProb = 0.02f,
                raceIdx = 1,
                raceProb = 0.94f
            ),
            // Enemy 2: DRAGON race shield (`raceIdx = 5 -> RaceType.DRAGON.bitMask = 16`)
            EnemyIconDetectedInstance(
                classId = "ICON_RACE_SHIELD",
                score = 0.93f,
                stripBoxNorm = floatArrayOf(0.55f, 0.14f, 0.62f, 0.25f),
                elemMask = 0,
                isStrict = false,
                isEnchanted = false,
                hasDigit = false,
                bgProb = 0.03f,
                raceIdx = 5,
                raceProb = 0.91f
            ),
            // Stage-2 explicit BACKGROUND veto (`bgProb = 0.78f >= 0.45f`) -> must suppress false Cross Shield!
            EnemyIconDetectedInstance(
                classId = "ICON_CROSS_SHIELD",
                score = 0.88f,
                stripBoxNorm = floatArrayOf(0.75f, 0.14f, 0.82f, 0.25f),
                elemMask = 0,
                isStrict = false,
                isEnchanted = false,
                hasDigit = false,
                bgProb = 0.78f
            )
        )

        val res = EnemyIconChipMapper.mapV3Instances(probs, cfg, instances, usedDedicatedDigitModel = true)
        assertFalse("Stage-2 BACKGROUND veto must reject false Cross Shield!", "ICON_CROSS_SHIELD" in res.detectedClasses)
        val raceChip = res.chips.first { it.id == "race_orb_shield" }
        assertEquals((1 shl 0) or (1 shl 4), raceChip.paramInt) // GOD | DRAGON
        assertEquals("神龙族符石盾(图标)", raceChip.label)

        // Verify V4 probability-space digit decoding
        val vP = FloatArray(101) { 0.001f }.apply { this[9] = 0.92f }
        val oP = floatArrayOf(0.02f, 0.95f, 0.02f, 0.01f) // >=
        val uP = floatArrayOf(0.01f, 0.96f, 0.01f, 0.01f, 0.005f, 0.005f) // COM
        val dp = EnemyIconChipMapper.decodeV4DigitProbs(vP, oP, uP)
        assertEquals(9, dp.digitValue)
        assertEquals(">=", dp.op)
        assertEquals("COM", dp.unit)
        assertFalse(dp.isCdIgnore)
    }

    @Test
    fun `neutral ICON_ORB_PROTECTION with empty elemMask emits chip and 20-to-9 stacked lower icons stay unclipped`() {
        val classes = EnemyIconMetaConfig.DEFAULT_CLASSES
        val cfg = EnemyIconMetaConfig(classes, classes.associateWith { 0.65f }, stripH = 448, stripW = 768)
        val probs = FloatArray(classes.size) { 0.02f }
        probs[classes.indexOf("ICON_ORB_PROTECTION")] = 0.97f
        probs[classes.indexOf("ICON_ANTI_FIRST_WAVE")] = 0.91f

        val instances = listOf(
            // Neutral cyan-white Orb Protection shield (elemMask = 0, real Xiaomi 15 175415 behavior)
            EnemyIconDetectedInstance(
                classId = "ICON_ORB_PROTECTION",
                score = 0.97f,
                stripBoxNorm = floatArrayOf(0.19f, 0.485f, 0.24f, 0.565f),
                elemMask = 0,
                isStrict = false,
                isEnchanted = false,
                hasDigit = false,
                bgProb = 0.001f
            ),
            // Lower vertically stacked icon at stripY = 0.84 -> screenY = 0.08 + 0.84*0.34 = 0.3656 (<= 0.385)
            EnemyIconDetectedInstance(
                classId = "ICON_ANTI_FIRST_WAVE",
                score = 0.91f,
                stripBoxNorm = floatArrayOf(0.19f, 0.80f, 0.24f, 0.88f),
                elemMask = 1 shl 4, // DARK
                isStrict = false,
                isEnchanted = false,
                hasDigit = false,
                bgProb = 0.01f
            )
        )

        val res = EnemyIconChipMapper.mapV3Instances(probs, cfg, instances, usedDedicatedDigitModel = true)
        val byId = res.chips.associateBy { it.id }
        assertTrue(res.hints.hasOrbProtection)
        assertEquals("符石加护(图标)", byId.getValue("keep_element_at_least_one").label)
        assertEquals(0, byId.getValue("keep_element_at_least_one").paramElementMask)
        assertEquals(1 shl 4, byId.getValue("anti_first_wave").paramElementMask)
    }

    @Test
    fun `ICON_VOID_MARK maps elemental Void Mark to forbid_all chip and sets hasVoidMark visual hint`() {
        val classes = EnemyIconMetaConfig.DEFAULT_CLASSES
        val cfg = EnemyIconMetaConfig(classes, classes.associateWith { 0.65f }, stripH = 448, stripW = 768)
        val probs = FloatArray(classes.size) { 0.01f }
        probs[classes.indexOf("ICON_VOID_MARK")] = 0.96f

        val instances = listOf(
            EnemyIconDetectedInstance(
                classId = "ICON_VOID_MARK",
                score = 0.95f,
                stripBoxNorm = floatArrayOf(0.22f, 0.16f, 0.28f, 0.26f),
                elemMask = 1 shl 1, // FIRE (【虛之印記 - 火】 on Skuld)
                isStrict = false,
                isEnchanted = false,
                hasDigit = false,
                bgProb = 0.01f
            )
        )

        val res = EnemyIconChipMapper.mapV3Instances(probs, cfg, instances, usedDedicatedDigitModel = true)
        assertTrue(res.hints.hasVoidMark)
        assertTrue(res.hints.hasSpecialMarkOrFruit)
        val chip = res.chips.single()
        assertEquals("forbid_all", chip.id)
        assertEquals(1 shl 1, chip.paramElementMask)
        assertEquals("避消火·虚之印记(图标)", chip.label)
    }

    @Test
    fun `Phase 2 fixes all 6 EnemyIconChipMapper bugs across Enchanted, ThreeElem, MinFirstCombo, AvoidRace, PuzzleRace, SecondWave, MaxElemOrbs`() {
        val classes = EnemyIconMetaConfig.DEFAULT_CLASSES
        val cfg = EnemyIconMetaConfig(classes, classes.associateWith { 0.60f }, stripH = 448, stripW = 768)
        val probs = FloatArray(classes.size) { 0.01f }
        listOf(
            "ICON_ENCHANTED_BREAKTHROUGH",
            "ICON_ORB_GROUP_SIZE",
            "ICON_THREE_ELEMENTS",
            "ICON_MIN_COMBO",
            "ICON_FORBID_ALL",
            "ICON_PUZZLE",
            "ICON_COLUMN_CLEAR",
            "ICON_MAX_ELEM_ORBS"
        ).forEach { probs[classes.indexOf(it)] = 0.95f }

        val instances = listOf(
            // Bug 1: ICON_ENCHANTED_BREAKTHROUGH with elemMask must emit require_enchanted_elements (NOT dead specific_enchanted_shield!)
            EnemyIconDetectedInstance("ICON_ENCHANTED_BREAKTHROUGH", 0.95f, floatArrayOf(0.10f, 0.14f, 0.16f, 0.24f), elemMask = Element.LIGHT.bitMask, isStrict = false, isEnchanted = true, hasDigit = false),
            // Bug 2: ICON_ORB_GROUP_SIZE must NOT emit dead min_orb_group_size
            EnemyIconDetectedInstance("ICON_ORB_GROUP_SIZE", 0.94f, floatArrayOf(0.18f, 0.14f, 0.24f, 0.24f), elemMask = 0, isStrict = false, isEnchanted = false, hasDigit = true, digitPrediction = IconDigitPrediction(2, 0.95f, ">=", 0.9f, "NUM", 0.9f)),
            // Bug 3: ICON_THREE_ELEMENTS with explicit elemMask & enchanted must emit require_elements preserving mask+enchanted
            EnemyIconDetectedInstance("ICON_THREE_ELEMENTS", 0.95f, floatArrayOf(0.26f, 0.14f, 0.32f, 0.24f), elemMask = Element.WATER.bitMask or Element.DARK.bitMask, isStrict = false, isEnchanted = true, hasDigit = false),
            // Bug 4: ICON_MIN_COMBO with isStrict=true must emit min_first_combo
            EnemyIconDetectedInstance("ICON_MIN_COMBO", 0.95f, floatArrayOf(0.34f, 0.14f, 0.40f, 0.24f), elemMask = 0, isStrict = true, isEnchanted = false, hasDigit = true, digitPrediction = IconDigitPrediction(7, 0.96f, ">=", 0.95f, "COM", 0.95f)),
            // Bug 5a: ICON_FORBID_ALL with raceIdx=2 (DEMON) must emit forbid_race_orb_shield
            EnemyIconDetectedInstance("ICON_FORBID_ALL", 0.96f, floatArrayOf(0.42f, 0.14f, 0.48f, 0.24f), elemMask = 0, isStrict = false, isEnchanted = false, hasDigit = false, raceIdx = RaceType.DEMON.code, raceProb = 0.92f),
            // Bug 5b: ICON_PUZZLE with raceIdx=5 (DRAGON) must pass Dragon bitMask in paramElementMask
            EnemyIconDetectedInstance("ICON_PUZZLE", 0.95f, floatArrayOf(0.50f, 0.14f, 0.56f, 0.24f), elemMask = Element.FIRE.bitMask, isStrict = true, isEnchanted = false, hasDigit = false, raceIdx = RaceType.DRAGON.code, raceProb = 0.91f),
            // Bug 5c: ICON_COLUMN_CLEAR (#88 次批消除盾) with =2 must emit second_wave_combo (2 | 0x100)
            EnemyIconDetectedInstance("ICON_COLUMN_CLEAR", 0.94f, floatArrayOf(0.58f, 0.14f, 0.64f, 0.24f), elemMask = 0, isStrict = false, isEnchanted = false, hasDigit = true, digitPrediction = IconDigitPrediction(2, 0.95f, "=", 0.92f, "COM", 0.92f)),
            // Bug 6: Two ICON_MAX_ELEM_ORBS for same element must merge using minOf (max_element_orbs, NOT typo max_elem_orbs)
            EnemyIconDetectedInstance("ICON_MAX_ELEM_ORBS", 0.94f, floatArrayOf(0.66f, 0.14f, 0.72f, 0.24f), elemMask = Element.WOOD.bitMask, isStrict = false, isEnchanted = false, hasDigit = true, digitPrediction = IconDigitPrediction(6, 0.95f, "<=", 0.92f, "NUM", 0.92f)),
            EnemyIconDetectedInstance("ICON_MAX_ELEM_ORBS", 0.94f, floatArrayOf(0.74f, 0.14f, 0.80f, 0.24f), elemMask = Element.WOOD.bitMask, isStrict = false, isEnchanted = false, hasDigit = true, digitPrediction = IconDigitPrediction(4, 0.95f, "<=", 0.92f, "NUM", 0.92f))
        )

        val res = EnemyIconChipMapper.mapV3Instances(probs, cfg, instances, usedDedicatedDigitModel = true)
        val byId = res.chips.associateBy { it.id }

        assertTrue("require_enchanted_elements" in byId)
        assertFalse("specific_enchanted_shield" in byId)
        assertFalse("min_orb_group_size" in byId)

        val reqElem = byId.getValue("require_elements")
        val wdMask = Element.WATER.bitMask or Element.DARK.bitMask
        assertEquals(wdMask or (wdMask shl 8), reqElem.paramElementMask)

        assertEquals(7, byId.getValue("min_first_combo").paramInt)
        assertEquals(RaceType.DEMON.bitMask, byId.getValue("forbid_race_orb_shield").paramInt)
        assertEquals(RaceType.DRAGON.bitMask, byId.getValue("puzzle_shield").paramElementMask)
        assertEquals(2 or 0x100, byId.getValue("second_wave_combo").paramInt)
        assertEquals(4, byId.getValue("max_element_orbs").paramInt)
    }
}
