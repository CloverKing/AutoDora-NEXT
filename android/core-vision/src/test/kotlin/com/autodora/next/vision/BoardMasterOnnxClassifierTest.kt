package com.autodora.next.vision

import com.autodora.next.model.BoardGeometry
import org.junit.Assert.*
import org.junit.Test

class BoardMasterOnnxClassifierTest {

    private class SolidPairFrame(
        override val width: Int,
        override val height: Int,
        private val argb: Int
    ) : VisionFrame {
        override fun getArgb(x: Int, y: Int): Int = argb
    }

    @Test
    fun `fillDualBoardNchw packs dynamic 6x5 and 6x8 NCHW tensors with brightness gain and ordering`() {
        val geom6x5 = BoardGeometry(
            leftPx = 0f,
            topPx = 0f,
            rightPx = 360f,
            bottomPx = 300f,
            cols = 6,
            rows = 5
        )
        // Frame A = pure red (100, 0, 0), Frame B = pure blue (0, 0, 128), gain = 2.0f -> red becomes 200/255
        val fA = SolidPairFrame(400, 400, 0xFF640000.toInt())
        val fB = SolidPairFrame(400, 400, 0xFF000080.toInt())

        val arr5 = DualBoardPreprocessor.fillDualBoardNchw(fA, fB, geom6x5, brightnessGain = 2.0f)
        val plane5 = 5 * 64 * 6 * 64
        assertEquals(6 * plane5, arr5.size)
        // Channel 0 (R_a) ~ 200/255, Channel 1 (G_a) = 0, Channel 5 (B_b) = clamp(256/255) = 1.0f
        assertEquals(200f / 255f, arr5[0], 0.01f)
        assertEquals(0f, arr5[plane5 + 100], 0.001f)
        assertEquals(1.0f, arr5[5 * plane5 + 500], 0.001f)

        val geom6x8 = geom6x5.copy(rows = 8, bottomPx = 480f)
        val f8A = SolidPairFrame(400, 600, 0xFF336699.toInt())
        val arr8 = DualBoardPreprocessor.fillDualBoardNchw(f8A, f8A, geom6x8, brightnessGain = 1.0f)
        val plane8 = 8 * 64 * 6 * 64
        assertEquals(6 * plane8, arr8.size)
        assertEquals(0x33 / 255f, arr8[0], 0.01f)
        assertEquals(0x66 / 255f, arr8[plane8], 0.01f)
        assertEquals(0x99 / 255f, arr8[2 * plane8], 0.01f)
    }

    @Test
    fun `parseFusionConfigJson safely loads calibrated hazard overlay extra-state and buoy thresholds`() {
        val sampleJson = """
            {
              "hazard_thresholds": { "BLACK_WHITE": 0.65, "ICE_SEALED": 0.72 },
              "tile_overlay_thresholds": { "TRAFFIC_LIGHT_MARKER": 0.75, "STORM": 0.88 },
              "extra_state_thresholds": { "BLESSED_SHIELD": 0.74, "MIASMA": 0.81, "LIGHT_PRISON": 0.79 },
              "member_buoy_threshold": 0.72
            }
        """.trimIndent()
        val cfg = DualBoardPreprocessor.parseFusionConfigJson(sampleJson)
        assertEquals(0.65f, cfg.hazardThresholds[OrbNetSchema.IDX_HAZ_BLACK_WHITE], 0.001f)
        assertEquals(0.72f, cfg.hazardThresholds[OrbNetSchema.IDX_HAZ_ICE_SEALED], 0.001f)
        assertEquals(0.88f, cfg.overlayThresholds[OrbNetSchema.IDX_OV_STORM], 0.001f)
        assertEquals(0.74f, cfg.extraStateThresholds[OrbNetSchema.IDX_EXTRA_BLESSED_SHIELD], 0.001f)
        assertEquals(0.81f, cfg.extraStateThresholds[OrbNetSchema.IDX_EXTRA_MIASMA], 0.001f)
        assertEquals(0.79f, cfg.extraStateThresholds[OrbNetSchema.IDX_EXTRA_LIGHT_PRISON], 0.001f)
        assertEquals(1.01f, cfg.extraStateThresholds[OrbNetSchema.IDX_EXTRA_MUSIC_ORB], 0.001f)
        assertEquals(0.72f, cfg.acceptMemberBuoyProb, 0.001f)
    }

    @Test
    fun `fillTeamBarNchw extracts 6x72x384 dual portrait strip and returns null when out of frame`() {
        val geomFull = BoardGeometry(
            leftPx = 0f,
            topPx = 400f,
            rightPx = 360f,
            bottomPx = 700f,
            cols = 6,
            rows = 5
        )
        val fA = SolidPairFrame(400, 800, 0xFF804020.toInt())
        val fB = SolidPairFrame(400, 800, 0xFF204080.toInt())
        val tb = DualBoardPreprocessor.fillTeamBarNchw(fA, fB, geomFull, brightnessGain = 1.0f)
        assertNotNull(tb)
        val plane = OrbNetSchema.TEAM_BAR_HEIGHT * OrbNetSchema.TEAM_BAR_WIDTH
        assertEquals(6 * plane, tb!!.size)
        assertEquals(0x80 / 255f, tb[0], 0.01f)
        assertEquals(0x20 / 255f, tb[3 * plane], 0.01f)
        assertEquals(0x80 / 255f, tb[5 * plane], 0.01f)

        // When topPx=0, portrait bar lies strictly above frame -> safely returns null
        val geomBoardOnly = geomFull.copy(topPx = 0f, bottomPx = 300f)
        assertNull(DualBoardPreprocessor.fillTeamBarNchw(fA, fB, geomBoardOnly))
    }

    @Test
    fun `badgeMicroV4 dual 96x96 seam crops and out-of-board portrait buoy fusion work accurately`() {
        val geomFull = BoardGeometry(
            leftPx = 0f,
            topPx = 400f,
            rightPx = 360f,
            bottomPx = 700f,
            cols = 6,
            rows = 5
        )
        val fA = SolidPairFrame(400, 800, 0xFF904824.toInt())
        val fB = SolidPairFrame(400, 800, 0xFF244890.toInt())

        val cellPatch = BadgeMicroOnnxVerifier.cropDualCellPatch96Nchw(fA, fB, geomFull, cellIndex = 0)
        val slotPatch = BadgeMicroOnnxVerifier.cropDualPortraitSlot96Nchw(fA, fB, geomFull, slotCol = 2)
        val plane = BadgeMicroOnnxVerifier.V4_PATCH_SIZE * BadgeMicroOnnxVerifier.V4_PATCH_SIZE
        assertEquals(6 * plane, cellPatch.size)
        assertEquals(6 * plane, slotPatch.size)
        assertEquals(0x90 / 255f, cellPatch[0], 0.01f)
        assertEquals(0x90 / 255f, slotPatch[5 * plane], 0.01f)

        // Fuse `#1` weak buoy signal on col 2 with strong `#2` single-slot FIRE buoy on col 2
        val baseBuoy = floatArrayOf(0.55f, 0.02f, 0.02f, 0.35f, 0.02f, 0.02f, 0.02f)
        val slotProbs = List(6) { c ->
            if (c == 2) floatArrayOf(0.04f, 0.02f, 0.90f, 0.01f, 0.01f, 0.01f, 0.01f)
            else floatArrayOf(0.98f, 0.005f, 0.005f, 0.002f, 0.002f, 0.003f, 0.003f)
        }
        val refined = BadgeMicroOnnxVerifier.fusePortraitBuoyPredictions(baseBuoy, null, slotProbs)
        assertNotNull(refined.memberBuoyProbs)
        assertNotNull(refined.memberAttrProbs)
        // Col 2 (`index 3`) should win over NONE (`index 0`) after `#2` confirmation, with FIRE (`attr 1`) highest
        assertTrue(refined.memberBuoyProbs!![3] > refined.memberBuoyProbs!![0])
        assertTrue(refined.memberAttrProbs!![2][1] > 0.50f)
    }
}
