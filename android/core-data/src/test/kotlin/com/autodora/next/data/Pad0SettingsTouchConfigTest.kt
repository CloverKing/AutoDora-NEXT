package com.autodora.next.data

import com.autodora.next.model.GameProfile
import com.autodora.next.touch.Pad0TouchMode
import com.autodora.next.touch.TouchEngineMode
import org.junit.Assert.*
import org.junit.Test

class Pad0SettingsTouchConfigTest {

    @Test
    fun pad0MaxStepsIsIsolatedFromTosMaxSteps() {
        val base = AppSettings(maxSteps = 120, pad0MaxSteps = 52)
        assertEquals(120, base.maxStepsFor(GameProfile.TOS))
        assertEquals(52, base.maxStepsFor(GameProfile.PAD0))

        val updatedPad0 = base.withMaxStepsFor(GameProfile.PAD0, 40)
        assertEquals(120, updatedPad0.maxSteps)
        assertEquals(40, updatedPad0.pad0MaxSteps)

        val updatedTos = updatedPad0.withMaxStepsFor(GameProfile.TOS, 80)
        assertEquals(80, updatedTos.maxSteps)
        assertEquals(40, updatedTos.pad0MaxSteps)
    }

    @Test
    fun toSwipeConfigForPad0MapsAllThreeTouchModesAndHyperOsEdgeGuard() {
        val chained = AppSettings(
            stepDurationMs = 24L, // TOS speed must NEVER bleed into P&D 0!
            pad0StepDurationMs = 82L,
            pad0TouchMode = Pad0TouchMode.CHAINED_SMOOTH
        ).toSwipeConfigFor(GameProfile.PAD0, screenWidthPx = 1200, screenHeightPx = 2670)
        assertEquals(82L, chained.stepDurationMs)
        assertFalse(chained.singleAtomicStroke)
        assertTrue(chained.primeStartTapBeforeSwipe)
        assertEquals(8f, chained.startHoldLeadPx, 0.01f)
        assertEquals(18, chained.maxStepsPerSegment)
        assertTrue("Edge guard must exceed 68px GestureStub", chained.safeEdgeMarginPx > 68f)
        assertTrue("Bottom guard must keep y < 2576px Delay region", 2670f - chained.safeBottomInsetPx < 2576f)

        val atomic = AppSettings(pad0StepDurationMs = 24L, pad0TouchMode = Pad0TouchMode.SINGLE_ATOMIC_SMOOTH)
            .toSwipeConfigFor(GameProfile.PAD0, screenWidthPx = 1200, screenHeightPx = 2670)
        assertEquals(48L, atomic.stepDurationMs)
        assertTrue(atomic.singleAtomicStroke)
        assertTrue(atomic.primeStartTapBeforeSwipe)

        val direct = AppSettings(pad0StepDurationMs = 68L, pad0TouchMode = Pad0TouchMode.DIRECT_NO_PRIME)
            .toSwipeConfigFor(GameProfile.PAD0, screenWidthPx = 1200, screenHeightPx = 2670)
        assertEquals(70L, direct.stepDurationMs)
        assertFalse(direct.singleAtomicStroke)
        assertFalse(direct.primeStartTapBeforeSwipe)

        // TOS remains completely unaffected
        val tos = AppSettings(stepDurationMs = 24L, pad0StepDurationMs = 95L).toSwipeConfigFor(GameProfile.TOS, 1200, 2670)
        assertEquals(24L, tos.stepDurationMs)
        assertFalse(tos.singleAtomicStroke)
        assertFalse(tos.primeStartTapBeforeSwipe)
        assertFalse(tos.parkPointerBottomLeftAfterSwipe)
        assertEquals(0.5f, tos.startHoldLeadPx, 0.01f)
        assertEquals(0f, tos.safeEdgeMarginPx, 0.01f)
    }

    @Test
    fun dualEngineDefaultsAndPad0AutoParkFlagMapCleanly() {
        val defaults = AppSettings()
        assertEquals(TouchEngineMode.AUTO_PREFER_SHIZUKU, defaults.touchEngineMode)
        assertTrue(defaults.pad0AutoParkBottomLeft)

        val pad0ParkOn = defaults.toSwipeConfigFor(GameProfile.PAD0, 1200, 2670)
        assertTrue(pad0ParkOn.parkPointerBottomLeftAfterSwipe)

        val pad0ParkOff = defaults.copy(pad0AutoParkBottomLeft = false)
            .toSwipeConfigFor(GameProfile.PAD0, 1200, 2670)
        assertFalse(pad0ParkOff.parkPointerBottomLeftAfterSwipe)

        val pad0NoScreen = defaults.toSwipeConfigFor(GameProfile.PAD0, 0, 0)
        assertFalse(pad0NoScreen.parkPointerBottomLeftAfterSwipe)
    }
}
