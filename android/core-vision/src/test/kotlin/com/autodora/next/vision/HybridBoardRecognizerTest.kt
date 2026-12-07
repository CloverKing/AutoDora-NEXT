package com.autodora.next.vision

import com.autodora.next.model.*
import org.junit.Assert.*
import org.junit.Test
import java.nio.ByteBuffer
import java.nio.ByteOrder

class HybridBoardRecognizerTest {

    private fun buildPredictionRow(
        isRune: Float = 0.99f,
        element: Element = Element.WATER,
        elProb: Float = 0.96f,
        variant: Variant = Variant.NORMAL,
        varProb: Float = 0.92f,
        race: RaceType = RaceType.NONE,
        raceProb: Float = 0.90f,
        hazards: Map<Int, Float> = emptyMap(),
        overlays: Map<Int, Float> = emptyMap()
    ): CellModelPrediction {
        val raw = FloatArray(OrbNetSchema.OUTPUT_DIM)
        raw[OrbNetSchema.OFFSET_IS_RUNE] = isRune
        val elRem = (1f - elProb).coerceAtLeast(0f) / (OrbNetSchema.NUM_ELEMENTS - 1)
        for (i in 0 until OrbNetSchema.NUM_ELEMENTS) {
            raw[OrbNetSchema.OFFSET_ELEMENT + i] = if (i == element.code) elProb else elRem
        }
        val varRem = (1f - varProb).coerceAtLeast(0f) / (OrbNetSchema.NUM_VARIANTS - 1)
        for (i in 0 until OrbNetSchema.NUM_VARIANTS) {
            raw[OrbNetSchema.OFFSET_VARIANT + i] = if (i == variant.code) varProb else varRem
        }
        val rcRem = (1f - raceProb).coerceAtLeast(0f) / (OrbNetSchema.NUM_RACES - 1)
        for (i in 0 until OrbNetSchema.NUM_RACES) {
            raw[OrbNetSchema.OFFSET_RACE + i] = if (i == race.code) raceProb else rcRem
        }
        hazards.forEach { (idx, p) -> raw[OrbNetSchema.OFFSET_HAZARDS + idx] = p }
        overlays.forEach { (idx, p) -> raw[OrbNetSchema.OFFSET_TILE_OVERLAY + idx] = p }
        return CellModelPrediction.fromOutputRow(raw)
    }

    @Test
    fun `OrbNetSchema aligns 1-to-1 with 47-dim output layout and model enums`() {
        assertEquals(47, OrbNetSchema.OUTPUT_DIM)
        assertEquals(17, OrbNetSchema.HAZARD_NAMES.size)
        assertEquals(17, OrbNetSchema.HAZARD_BITS_MAP.size)
        assertEquals(8, OrbNetSchema.TILE_OVERLAY_NAMES.size)
        assertEquals(8, OrbNetSchema.TILE_OVERLAY_BITS_MAP.size)
        assertEquals(9, OrbNetSchema.NUM_ELEMENTS)
        assertEquals(4, OrbNetSchema.NUM_VARIANTS)
        assertEquals(8, OrbNetSchema.NUM_RACES)

        val pred = buildPredictionRow(
            element = Element.HEART,
            variant = Variant.WEAKENED,
            race = RaceType.MACHINA,
            hazards = mapOf(12 to 0.91f, 16 to 0.87f),
            overlays = mapOf(OrbNetSchema.IDX_OV_SCORCHING to 0.89f)
        )
        assertEquals(Element.HEART to 0.96f, pred.bestElement())
        assertEquals(Variant.WEAKENED to 0.92f, pred.bestVariant())
        assertEquals(RaceType.MACHINA to 0.90f, pred.bestRace())
        assertEquals(0.91f, pred.hazardProbs[12], 1e-5f)
        assertEquals(0.87f, pred.hazardProbs[16], 1e-5f)
        assertEquals(0.89f, pred.tileOverlayProbs[OrbNetSchema.IDX_OV_SCORCHING], 1e-5f)
    }

    @Test
    fun `HybridFusionPolicy upgrades monochrome weakened C-class hazards and 7-class race while preserving CV board flags`() {
        val cols = 6
        val rows = 5
        val total = cols * rows
        val cvCells = MutableList(total) { i ->
            when (i) {
                // Cell 0: CV misclassified monochrome Dark orb as HIDDEN + BLACK_WHITE
                0 -> CellState(Element.HIDDEN, Variant.NORMAL, HazardBits.BLACK_WHITE, confidence = 0.22f)
                // Cell 1: CV saw Heart normal without knowing it is Weakened or Dragon Race
                1 -> CellState(Element.HEART, Variant.NORMAL, HazardBits.NONE, confidence = 0.86f)
                // Cell 2: CV saw Fire normal without detecting Coagulated / Blood-Thorn
                2 -> CellState(Element.FIRE, Variant.NORMAL, HazardBits.NONE, confidence = 0.84f)
                // Cell 3: CV already high-conf Light normal orb -> low-conf disagreeing CNN must NOT override
                3 -> CellState(Element.LIGHT, Variant.ENCHANTED, HazardBits.NONE, confidence = 0.95f)
                // Cell 4: CV Storm cell -> must stay Storm
                4 -> CellState(Element.UNKNOWN, Variant.NORMAL, HazardBits.NONE, confidence = 0.88f)
                else -> CellState(Element.MATCHABLE[i % 6], Variant.NORMAL, HazardBits.NONE, confidence = 0.92f)
            }
        }
        val cvFlags = MutableList(total) { i ->
            when (i) {
                4 -> TileFlagBits.STORM
                7, 8, 9 -> TileFlagBits.PUZZLE_1
                10 -> TileFlagBits.START_ALLOWED
                12 -> TileFlagBits.END_REQUIRED
                else -> TileFlagBits.NONE
            }
        }
        val cvResult = RecognitionResult(
            board = BoardState(
                cols = cols,
                rows = rows,
                cells = cvCells,
                tileFlags = cvFlags,
                startingBuoyCol = 2,
                startingBuoyElement = Element.WOOD
            ),
            averageConfidence = 0.85f,
            lowConfidenceIndices = listOf(0),
            puzzleCellsDetected = 3,
            engineName = "CV-Rule-v2.7",
            elapsedMs = 4.2,
            questionOrbsDetected = 1,
            stormCellsDetected = 1,
            trafficLightStartCount = 1,
            trafficLightEndCount = 1,
            startingBuoyCol = 2,
            startingBuoyElement = Element.WOOD,
            isDimmedBoard = true
        )

        val preds = List(total) { i ->
            when (i) {
                // Recover Dark element + keep BLACK_WHITE
                0 -> buildPredictionRow(element = Element.DARK, elProb = 0.78f, hazards = mapOf(OrbNetSchema.IDX_HAZ_BLACK_WHITE to 0.94f))
                // Weakened Heart + Dragon Race
                1 -> buildPredictionRow(element = Element.HEART, elProb = 0.91f, variant = Variant.WEAKENED, varProb = 0.89f, race = RaceType.DRAGON, raceProb = 0.86f)
                // Coagulated + Blood-Thorn + Scorching Tile + Magic Orb
                2 -> buildPredictionRow(
                    element = Element.FIRE,
                    elProb = 0.88f,
                    hazards = mapOf(12 to 0.90f, 15 to 0.84f, 16 to 0.92f),
                    overlays = mapOf(OrbNetSchema.IDX_OV_SCORCHING to 0.88f)
                )
                // Low-conf disagreement on high-conf CV cell -> CV must win!
                3 -> buildPredictionRow(element = Element.WATER, elProb = 0.65f, race = RaceType.NONE, raceProb = 0.90f)
                // Cell 5: Black Hole overlay + God Race
                5 -> buildPredictionRow(element = Element.WOOD, elProb = 0.93f, race = RaceType.GOD, raceProb = 0.88f, overlays = mapOf(OrbNetSchema.IDX_OV_BLACK_HOLE to 0.86f))
                else -> buildPredictionRow(element = Element.MATCHABLE[i % 6], elProb = 0.93f)
            }
        }

        val fused = HybridFusionPolicy.fuse(cvResult, preds, totalElapsedMs = 11.5)
        assertEquals("Hybrid-BoardMaster+CV", fused.engineName)
        assertEquals(11.5, fused.elapsedMs, 1e-4)

        // Preserved CV board geometry flags
        assertEquals(2, fused.startingBuoyCol)
        assertEquals(Element.WOOD, fused.startingBuoyElement)
        assertTrue(fused.isDimmedBoard)
        assertEquals(3, fused.puzzleCellsDetected)
        assertTrue((fused.board.tileFlags[7] and TileFlagBits.PUZZLE_1) != 0)
        assertTrue((fused.board.tileFlags[10] and TileFlagBits.START_ALLOWED) != 0)
        assertTrue((fused.board.tileFlags[12] and TileFlagBits.END_REQUIRED) != 0)
        assertTrue((fused.board.tileFlags[4] and TileFlagBits.STORM) != 0)

        // Cell 0 recovered DARK from monochrome
        assertEquals(Element.DARK, fused.board.cells[0].element)
        assertTrue((fused.board.cells[0].hazards and HazardBits.BLACK_WHITE) != 0)
        assertEquals(0, fused.questionOrbsDetected)

        // Cell 1 got WEAKENED + RaceType.DRAGON
        assertEquals(Element.HEART, fused.board.cells[1].element)
        assertEquals(Variant.WEAKENED, fused.board.cells[1].variant)
        assertEquals(RaceType.DRAGON, fused.board.cells[1].race)

        // Cell 2 got COAGULATED + MAGIC_ORB + BLOOD_THORN + SCORCHING_TILE
        val h2 = fused.board.cells[2].hazards
        assertTrue((h2 and HazardBits.COAGULATED) != 0)
        assertTrue((h2 and HazardBits.MAGIC_ORB) != 0)
        assertTrue((h2 and HazardBits.BLOOD_THORN) != 0)
        assertTrue((fused.board.tileFlags[2] and TileFlagBits.SCORCHING_TILE) != 0)

        // Cell 3 kept high-conf CV LIGHT + ENCHANTED
        assertEquals(Element.LIGHT, fused.board.cells[3].element)
        assertEquals(Variant.ENCHANTED, fused.board.cells[3].variant)

        // Cell 5 got GOD race + BLACK_HOLE
        assertEquals(RaceType.GOD, fused.board.cells[5].race)
        assertTrue((fused.board.tileFlags[5] and TileFlagBits.BLACK_HOLE) != 0)
        assertEquals(2, fused.raceBadgesDetected)
    }

    @Test
    fun `DualBoardPreprocessor supports 6x5 and 6x8 dynamic NCHW resampling with yOffset and dimmed brightness gain`() {
        // 6x8 Weijian board band frame starting at yOffset = 600
        val cols = 6
        val rows = 8
        val cellPx = 80
        val yOffset = 600
        val bandH = rows * cellPx
        val fullW = cols * cellPx
        val fullH = yOffset + bandH
        val geom = BoardGeometry(0f, yOffset.toFloat(), fullW.toFloat(), fullH.toFloat(), cols, rows, isWeijianExpanded = true)

        val frame = object : VisionFrame {
            override val width: Int = fullW
            override val height: Int = fullH
            override val minAccessibleY: Int = yOffset
            override fun getArgb(x: Int, y: Int): Int {
                val c = (x / cellPx).coerceIn(0, cols - 1)
                val r = ((y - yOffset) / cellPx).coerceIn(0, rows - 1)
                // Darkened RGB values (e.g. ~50% scrim: R=100, G=50, B=20)
                return if (r == 0 && c == 0) 0xFF643214.toInt() else 0xFF145078.toInt()
            }
        }

        val out = DualBoardPreprocessor.fillDualBoardNchw(frame, frame, geom, brightnessGain = 2.0f)

        val outW = cols * 64
        val outH = rows * 64
        val planeSize = outW * outH
        assertEquals(6 * planeSize, out.size)

        // Cell (0,0) center pixel (py=32, px=32) should be normalized and gained x2.0 -> (200/255, 100/255, 40/255)
        val p00 = 32 * outW + 32
        assertEquals(200f / 255f, out[p00], 0.02f)
        assertEquals(100f / 255f, out[planeSize + p00], 0.02f)
        assertEquals(40f / 255f, out[2 * planeSize + p00], 0.02f)

        // Cell (7,5) center pixel (py = 7*64 + 32 = 480, px = 5*64 + 32 = 352) -> (40/255, 160/255, 240/255)
        val p47 = (7 * 64 + 32) * outW + (5 * 64 + 32)
        assertEquals(40f / 255f, out[3 * planeSize + p47], 0.02f)
        assertEquals(160f / 255f, out[4 * planeSize + p47], 0.02f)
        assertEquals(240f / 255f, out[5 * planeSize + p47], 0.02f)
    }

    @Test
    fun `visualHints hasMonochrome unlocks AI monochrome recovery even without CV BLACK_WHITE bit`() {
        val total = 30
        val cvCells = List(total) { i ->
            CellState(
                element = if (i == 0) Element.WOOD else Element.MATCHABLE[i % 6],
                variant = Variant.NORMAL,
                hazards = HazardBits.NONE,
                confidence = 0.85f
            )
        }
        val cvResult = RecognitionResult(
            board = BoardState(cols = 6, rows = 5, cells = cvCells, tileFlags = List(total) { TileFlagBits.NONE }),
            averageConfidence = 0.85f,
            lowConfidenceIndices = emptyList(),
            puzzleCellsDetected = 0,
            engineName = "CV-Rule-v2.7",
            elapsedMs = 3.0
        )
        val preds = List(total) { i ->
            if (i == 0) {
                buildPredictionRow(element = Element.LIGHT, elProb = 0.62f) // below normal override 0.88, above mono recover 0.56!
            } else {
                buildPredictionRow(element = Element.MATCHABLE[i % 6], elProb = 0.92f)
            }
        }

        val withoutHint = HybridFusionPolicy.fuse(cvResult, preds)
        assertEquals("Without monochrome hint, CV cell must remain WOOD", Element.WOOD, withoutHint.board.cells[0].element)

        val withMonoHint = HybridFusionPolicy.fuse(cvResult, preds, visualHints = BoardVisualHints(hasMonochrome = true))
        assertEquals("With hasMonochrome visual hint, AI must recover LIGHT at 0.62", Element.LIGHT, withMonoHint.board.cells[0].element)
    }

    @Test
    fun `BadgeMicroOnnxVerifier selects uncertain Race and Monochrome candidates, anti-aliases 1080p crops, and refines predictions`() {
        val total = 30
        val cvCells = List(total) { i ->
            when (i) {
                2 -> CellState(Element.WATER, Variant.RACE, HazardBits.NONE, confidence = 0.88f, race = RaceType.NONE)
                5 -> CellState(Element.HIDDEN, Variant.NORMAL, HazardBits.BLACK_WHITE, confidence = 0.30f)
                else -> CellState(Element.MATCHABLE[i % 6], Variant.NORMAL, HazardBits.NONE, confidence = 0.94f)
            }
        }
        val cvRes = RecognitionResult(
            board = BoardState(cols = 6, rows = 5, cells = cvCells, tileFlags = List(total) { TileFlagBits.NONE }),
            averageConfidence = 0.90f,
            lowConfidenceIndices = listOf(5),
            puzzleCellsDetected = 0,
            engineName = "CV-Rule-v2.7",
            elapsedMs = 2.5
        )
        val basePreds = List(total) { i ->
            when (i) {
                // Cell 2: uncertain GOD race (0.55 < acceptRaceProb 0.78)
                2 -> buildPredictionRow(element = Element.WATER, elProb = 0.95f, race = RaceType.GOD, raceProb = 0.55f)
                // Cell 5: uncertain monochrome element (FIRE 0.52 vs DARK 0.44)
                5 -> buildPredictionRow(element = Element.FIRE, elProb = 0.52f, hazards = mapOf(OrbNetSchema.IDX_HAZ_BLACK_WHITE to 0.92f))
                else -> buildPredictionRow(element = Element.MATCHABLE[i % 6], elProb = 0.96f, race = RaceType.NONE, raceProb = 0.98f)
            }
        }

        val cands = BadgeMicroOnnxVerifier.selectCandidateCellIndices(cvRes, basePreds, BoardVisualHints())
        assertTrue("Expected cells 2 and 5 in candidate list, got $cands", 2 in cands && 5 in cands)
        assertEquals("Clean high-confidence cells must not trigger micro-verification", 2, cands.size)

        val microFor2 = BadgeMicroCellOutput(
            raceProbs = floatArrayOf(0.01f, 0.96f, 0.01f, 0f, 0.01f, 0.01f, 0f, 0f), // High-conf GOD on native 1080p!
            markProbs = FloatArray(7).apply { this[0] = 1f },
            trafficProbs = FloatArray(4).apply { this[0] = 1f },
            monoElemProbs = FloatArray(6),
            auxProbs = FloatArray(3)
        )
        val microFor5 = BadgeMicroCellOutput(
            raceProbs = FloatArray(8).apply { this[0] = 1f },
            markProbs = FloatArray(7).apply { this[0] = 1f },
            trafficProbs = FloatArray(4).apply { this[0] = 1f },
            monoElemProbs = floatArrayOf(0.01f, 0.02f, 0.01f, 0.01f, 0.94f, 0.01f), // High-conf DARK relief!
            auxProbs = FloatArray(3)
        )
        val outputsInOrder = cands.map { idx -> if (idx == 2) microFor2 else microFor5 }
        val refined = BadgeMicroOnnxVerifier.refinePredictions(basePreds, cands, outputsInOrder, cvRes, BoardVisualHints(hasMonochrome = true))

        val fused = HybridFusionPolicy.fuse(cvRes, refined, visualHints = BoardVisualHints(hasMonochrome = true))
        assertEquals("BadgeMicro must boost uncertain GOD race above fusion threshold", RaceType.GOD, fused.board.cells[2].race)
        assertEquals("BadgeMicro must correct monochrome orb from FIRE to DARK", Element.DARK, fused.board.cells[5].element)

        // Verify native 1080p box-area crop (`cw = 180 > 64 * 1.2`)
        val geom1080 = BoardGeometry(0f, 900f, 1080f, 1800f, 6, 5)
        val hiResFrame = object : VisionFrame {
            override val width: Int = 1080
            override val height: Int = 2400
            override fun getArgb(x: Int, y: Int): Int = 0xFF306090.toInt()
        }
        val patch = BadgeMicroOnnxVerifier.cropCellPatch64Nchw(hiResFrame, geom1080, cellIndex = 2)
        assertEquals(3 * 64 * 64, patch.size)
        assertEquals(0x30 / 255f, patch[0], 0.01f)
        assertEquals(0x60 / 255f, patch[64 * 64], 0.01f)
        assertEquals(0x90 / 255f, patch[2 * 64 * 64], 0.01f)
    }

    @Test
    fun `HybridFusionPolicy sanitizes Storm cells, gates false races on clean bright orbs, and recovers hazard matchable element`() {
        val total = 30
        val cvCells = List(total) { i ->
            when (i) {
                // Storm cell previously leaked false BLOOD_DRAIN + THORN from swirling mist
                0 -> CellState(Element.UNKNOWN, Variant.RACE, HazardBits.BLOOD_DRAIN or HazardBits.THORN, confidence = 0.85f, race = RaceType.HUMAN)
                // Clean bright normal Water orb WITHOUT CV medallion -> moderate CNN HUMAN (0.86) must be blocked in live mode!
                1 -> CellState(Element.WATER, Variant.NORMAL, HazardBits.NONE, confidence = 0.94f, race = RaceType.NONE)
                // Electrified orb whose CV base element fell back to UNKNOWN -> CNN Fire (0.82) must recover matchable element!
                2 -> CellState(Element.UNKNOWN, Variant.NORMAL, HazardBits.ELECTRIFIED, confidence = 0.80f)
                else -> CellState(Element.MATCHABLE[i % 6], Variant.NORMAL, HazardBits.NONE, confidence = 0.94f)
            }
        }
        val cvFlags = List(total) { i -> if (i == 0) TileFlagBits.STORM else TileFlagBits.NONE }
        val cvRes = RecognitionResult(
            board = BoardState(cols = 6, rows = 5, cells = cvCells, tileFlags = cvFlags),
            averageConfidence = 0.92f,
            lowConfidenceIndices = emptyList(),
            puzzleCellsDetected = 0,
            engineName = "CV-Rule-v2.7",
            elapsedMs = 2.0,
            stormCellsDetected = 1
        )
        val preds = List(total) { i ->
            when (i) {
                0 -> buildPredictionRow(isRune = 0.95f, element = Element.DARK, elProb = 0.90f, race = RaceType.HUMAN, raceProb = 0.91f)
                1 -> buildPredictionRow(element = Element.WATER, elProb = 0.96f, variant = Variant.NORMAL, varProb = 0.92f, race = RaceType.HUMAN, raceProb = 0.86f)
                2 -> buildPredictionRow(element = Element.FIRE, elProb = 0.82f)
                else -> buildPredictionRow(element = Element.MATCHABLE[i % 6], elProb = 0.96f)
            }
        }

        val fused = HybridFusionPolicy.fuse(
            cvRes,
            preds,
            config = HybridFusionConfig(requireCvRaceGateOnCleanBrightOrbs = true)
        )
        // 1. Storm cell completely stripped of hazards/races/variants
        assertEquals(HazardBits.NONE, fused.board.cells[0].hazards)
        assertEquals(RaceType.NONE, fused.board.cells[0].race)
        assertEquals(Variant.NORMAL, fused.board.cells[0].variant)
        // 2. Clean bright orb without CV medallion rejects 0.86 CNN race hallucination
        assertEquals(RaceType.NONE, fused.board.cells[1].race)
        // 3. Electrified orb recovers underlying matchable Fire element so mustClearElectrified can match it
        assertEquals(Element.FIRE, fused.board.cells[2].element)
        assertTrue((fused.board.cells[2].hazards and HazardBits.ELECTRIFIED) != 0)
    }

    @Test
    fun `HybridFusionPolicy enforces V3 plus V2-Real consensus before overriding clean CV orbs and protects laser sticky cells`() {
        val total = 30
        val cvCells = List(total) { i ->
            when (i) {
                // Cell 0: Confident CV Fire orb (0.86), V3 synthetic-biased says Light (0.91), but V2-Real agrees with CV Fire (0.94)!
                0 -> CellState(Element.FIRE, Variant.NORMAL, HazardBits.NONE, confidence = 0.86f)
                // Cell 1: Slightly uncertain CV Light orb (0.82), BOTH V3 and V2-Real agree it is Fire (0.95 & 0.92)!
                1 -> CellState(Element.LIGHT, Variant.NORMAL, HazardBits.NONE, confidence = 0.82f)
                // Cell 2: Laser-pierced STICKY_TILE cell recovered as Dark by CV flank de-haloing -> single glare CNN must NOT flip to Light+ or Purgatory!
                2 -> CellState(Element.DARK, Variant.NORMAL, HazardBits.NONE, confidence = 0.90f)
                else -> CellState(Element.MATCHABLE[i % 6], Variant.NORMAL, HazardBits.NONE, confidence = 0.94f)
            }
        }
        val cvFlags = List(total) { i -> if (i == 2) TileFlagBits.STICKY_TILE else TileFlagBits.NONE }
        val cvRes = RecognitionResult(
            board = BoardState(cols = 6, rows = 5, cells = cvCells, tileFlags = cvFlags),
            averageConfidence = 0.91f,
            lowConfidenceIndices = emptyList(),
            puzzleCellsDetected = 0,
            engineName = "CV-Rule-v2.8",
            elapsedMs = 2.0
        )
        val v3Preds = List(total) { i ->
            when (i) {
                0 -> buildPredictionRow(element = Element.LIGHT, elProb = 0.91f)
                1 -> buildPredictionRow(element = Element.FIRE, elProb = 0.95f)
                2 -> buildPredictionRow(element = Element.LIGHT, elProb = 0.92f, variant = Variant.ENCHANTED, varProb = 0.93f, hazards = mapOf(9 to 0.96f))
                else -> buildPredictionRow(element = Element.MATCHABLE[i % 6], elProb = 0.96f)
            }
        }
        val v2RealPreds = List(total) { i ->
            when (i) {
                0 -> buildPredictionRow(element = Element.FIRE, elProb = 0.94f)
                1 -> buildPredictionRow(element = Element.FIRE, elProb = 0.92f)
                2 -> buildPredictionRow(element = Element.DARK, elProb = 0.88f, variant = Variant.NORMAL, varProb = 0.95f)
                else -> buildPredictionRow(element = Element.MATCHABLE[i % 6], elProb = 0.95f)
            }
        }

        val fused = HybridFusionPolicy.fuse(
            cvResult = cvRes,
            predictions = v3Preds,
            v2RealPredictions = v2RealPreds
        )
        // Cell 0: V2-Real + CV block V3's synthetic Light override -> stays FIRE!
        assertEquals(Element.FIRE, fused.board.cells[0].element)
        // Cell 1: V3 + V2-Real consensus cleanly upgrades uncertain CV -> FIRE!
        assertEquals(Element.FIRE, fused.board.cells[1].element)
        // Cell 2: Laser STICKY_TILE keeps CV de-haloed DARK, Variant.NORMAL, and 0 false PURGATORY_FIRE!
        assertEquals(Element.DARK, fused.board.cells[2].element)
        assertEquals(Variant.NORMAL, fused.board.cells[2].variant)
        assertEquals(0, fused.board.cells[2].hazards and HazardBits.PURGATORY_FIRE)
        assertTrue((fused.board.tileFlags[2] and TileFlagBits.STICKY_TILE) != 0)
    }

    @Test
    fun `OrbNetSchema V4 68-dim row decodes extra states corner marks and TeamBar member starting buoy`() {
        assertEquals(68, OrbNetSchema.OUTPUT_DIM_V4)
        assertEquals(14, OrbNetSchema.EXTRA_STATE_NAMES.size)
        assertEquals(14, OrbNetSchema.EXTRA_STATE_TILE_FLAG_MAP.size)
        assertEquals(14, OrbNetSchema.EXTRA_STATE_HAZARD_BIT_MAP.size)
        assertEquals(7, OrbNetSchema.CORNER_MARK_NAMES.size)

        val row68 = FloatArray(OrbNetSchema.OUTPUT_DIM_V4)
        row68[OrbNetSchema.OFFSET_IS_RUNE] = 0.99f
        row68[OrbNetSchema.OFFSET_ELEMENT + Element.LIGHT.code] = 0.97f
        row68[OrbNetSchema.OFFSET_VARIANT + Variant.NORMAL.code] = 0.95f
        row68[OrbNetSchema.OFFSET_RACE + RaceType.NONE.code] = 0.96f
        row68[OrbNetSchema.OFFSET_EXTRA_STATES + OrbNetSchema.IDX_EXTRA_BLESSED_SHIELD] = 0.91f
        row68[OrbNetSchema.OFFSET_EXTRA_STATES + OrbNetSchema.IDX_EXTRA_MIASMA] = 0.88f
        row68[OrbNetSchema.OFFSET_EXTRA_STATES + OrbNetSchema.IDX_EXTRA_LIGHT_PRISON] = 0.87f
        row68[OrbNetSchema.OFFSET_CORNER_MARKS + 6] = 0.93f // POWER_MARK

        val pred0 = CellModelPrediction.fromOutputRow(row68)
        assertEquals(0.91f, pred0.extraStateProbs[OrbNetSchema.IDX_EXTRA_BLESSED_SHIELD], 1e-5f)
        assertEquals(6 to 0.93f, pred0.bestCornerMark())

        val total = 30
        val cvCells = List(total) { i ->
            CellState(Element.MATCHABLE[i % 6], Variant.NORMAL, HazardBits.NONE, confidence = 0.93f)
        }
        val cvRes = RecognitionResult(
            board = BoardState(cols = 6, rows = 5, cells = cvCells),
            averageConfidence = 0.93f,
            lowConfidenceIndices = emptyList(),
            puzzleCellsDetected = 0,
            engineName = "CV-Rule-v2.8",
            elapsedMs = 2.0,
            isDimmedBoard = true
        )
        val preds = List(total) { i -> if (i == 0) pred0 else buildPredictionRow(element = Element.MATCHABLE[i % 6]) }
        val cfg = HybridFusionConfig(
            extraStateThresholds = FloatArray(OrbNetSchema.NUM_EXTRA_STATES) { 0.80f },
            acceptMemberBuoyProb = 0.75f
        )
        val buoyProbs = floatArrayOf(0.05f, 0.02f, 0.03f, 0.04f, 0.81f, 0.03f, 0.02f) // col 3 (index 4)
        val attrProbs = Array(6) { c ->
            if (c == 3) floatArrayOf(0.02f, 0.90f, 0.02f, 0.02f, 0.02f, 0.02f) else floatArrayOf(0f, 0f, 0f, 0f, 0f, 1f)
        }

        val fused = HybridFusionPolicy.fuse(
            cvResult = cvRes,
            predictions = preds,
            config = cfg,
            memberBuoyProbs = buoyProbs,
            memberAttrProbs = attrProbs
        )
        assertTrue((fused.board.tileFlags[0] and TileFlagBits.BLESSED_SHIELD) != 0)
        assertTrue((fused.board.tileFlags[0] and TileFlagBits.MIASMA) != 0)
        assertTrue((fused.board.cells[0].hazards and HazardBits.LIGHT_PRISON) != 0)
        assertEquals(1, fused.blessedShieldOrbsDetected)
        assertEquals(3, fused.startingBuoyCol)
        assertEquals(3, fused.board.startingBuoyCol)
        assertEquals(Element.FIRE, fused.startingBuoyElement)
        assertEquals(Element.FIRE, fused.board.startingBuoyElement)
    }

    @Test
    fun `HybridFusionPolicy vetoes CV THORN on clean or Blessed cells and enforces ICE_SEALED fail-safe and Blessed mutual exclusion`() {
        val total = 30
        val cvCells = MutableList(total) { i ->
            when (i) {
                // Cell 0: CV falsely flagged THORN on a Light Blessed-Shield orb (175415 cell 1,4 regression)
                0 -> CellState(Element.LIGHT, Variant.NORMAL, HazardBits.THORN, confidence = 0.91f)
                // Cell 1: CV falsely flagged ICE_SEALED on a Dark Blessed-Shield orb (175415 cell 4,3 regression)
                1 -> CellState(Element.DARK, Variant.NORMAL, HazardBits.ICE_SEALED, confidence = 0.90f)
                // Cell 2: CV falsely flagged THORN on a normal Light orb where neural THORN prob is 0.00
                2 -> CellState(Element.LIGHT, Variant.NORMAL, HazardBits.THORN, confidence = 0.92f)
                // Cell 3: Genuine Thorn orb where neural THORN prob is 0.999
                3 -> CellState(Element.HEART, Variant.NORMAL, HazardBits.THORN, confidence = 0.90f)
                // Cell 4: Normal Dark orb where poisoned ICE_SEALED head outputs 0.94 -> fail-safe 1.01 must block!
                4 -> CellState(Element.DARK, Variant.NORMAL, HazardBits.NONE, confidence = 0.95f)
                else -> CellState(Element.MATCHABLE[i % 6], Variant.NORMAL, HazardBits.NONE, confidence = 0.94f)
            }
        }
        val cvFlags = MutableList(total) { i ->
            if (i == 0 || i == 1) TileFlagBits.BLESSED_SHIELD else TileFlagBits.NONE
        }
        val cvRes = RecognitionResult(
            board = BoardState(cols = 6, rows = 5, cells = cvCells, tileFlags = cvFlags),
            averageConfidence = 0.92f,
            lowConfidenceIndices = emptyList(),
            puzzleCellsDetected = 0,
            engineName = "CV-Rule-v2.8",
            elapsedMs = 2.0
        )
        val preds = List(total) { i ->
            when (i) {
                0 -> buildPredictionRow(element = Element.LIGHT, elProb = 0.97f, hazards = mapOf(OrbNetSchema.IDX_HAZ_THORN to 0.00f))
                1 -> buildPredictionRow(element = Element.DARK, elProb = 0.97f, hazards = mapOf(OrbNetSchema.IDX_HAZ_ICE_SEALED to 0.12f))
                2 -> buildPredictionRow(element = Element.LIGHT, elProb = 0.97f, hazards = mapOf(OrbNetSchema.IDX_HAZ_THORN to 0.01f))
                3 -> buildPredictionRow(element = Element.HEART, elProb = 0.97f, hazards = mapOf(OrbNetSchema.IDX_HAZ_THORN to 0.999f))
                4 -> buildPredictionRow(element = Element.DARK, elProb = 0.98f, hazards = mapOf(OrbNetSchema.IDX_HAZ_ICE_SEALED to 0.94f))
                else -> buildPredictionRow(element = Element.MATCHABLE[i % 6])
            }
        }
        val hazTh = FloatArray(OrbNetSchema.NUM_HAZARDS) { 0.76f }.apply {
            this[OrbNetSchema.IDX_HAZ_ICE_SEALED] = 1.01f // fail-safe disabled
        }
        val cfg = HybridFusionConfig(hazardThresholds = hazTh)

        val fused = HybridFusionPolicy.fuse(cvRes, preds, config = cfg)
        assertEquals(0, fused.board.cells[0].hazards and HazardBits.THORN)
        assertEquals(0, fused.board.cells[1].hazards and HazardBits.ICE_SEALED)
        assertEquals(0, fused.board.cells[2].hazards and HazardBits.THORN)
        assertTrue((fused.board.cells[3].hazards and HazardBits.THORN) != 0)
        assertEquals(0, fused.board.cells[4].hazards and HazardBits.ICE_SEALED)
        assertEquals(1, fused.thornOrbsDetected)
        assertEquals(0, fused.frozenOrbsDetected)
    }

    @Test
    fun `HybridFusionPolicy maps V4 VOID_MARK corner mark to HazardBits RESERVE with visualHints prior`() {
        val total = 30
        val cvCells = List(total) { i ->
            CellState(Element.MATCHABLE[i % 6], Variant.NORMAL, HazardBits.NONE, confidence = 0.94f)
        }
        val cvRes = RecognitionResult(
            board = BoardState(cols = 6, rows = 5, cells = cvCells, tileFlags = List(total) { TileFlagBits.NONE }),
            averageConfidence = 0.94f,
            lowConfidenceIndices = emptyList(),
            puzzleCellsDetected = 0,
            engineName = "CV-Rule-v2.8",
            elapsedMs = 2.0
        )
        val preds = List(total) { i ->
            val base = buildPredictionRow(element = Element.MATCHABLE[i % 6], elProb = 0.97f)
            if (i == 2) {
                val cm = FloatArray(OrbNetSchema.NUM_CORNER_MARKS) { 0.02f }
                cm[OrbNetSchema.IDX_CORNER_VOID_MARK] = 0.80f
                base.copy(cornerMarkProbs = cm)
            } else {
                base
            }
        }
        // Without hasVoidMark prior, 0.80 < 0.88 strict unprompted threshold -> no false-positive RESERVE
        val unprompted = HybridFusionPolicy.fuse(cvRes, preds)
        assertEquals(0, unprompted.board.cells[2].hazards and HazardBits.RESERVE)

        // With hasVoidMark prior (from ICON_VOID_MARK or 【虛之印記】 OCR), 0.80 >= 0.72 -> RESERVE active!
        val prompted = HybridFusionPolicy.fuse(
            cvRes,
            preds,
            visualHints = BoardVisualHints(hasVoidMark = true)
        )
        assertTrue((prompted.board.cells[2].hazards and HazardBits.RESERVE) != 0)
    }
}
