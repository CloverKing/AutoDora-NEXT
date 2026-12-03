package com.autodora.next.touch.shizuku

import android.annotation.SuppressLint
import android.content.Context
import android.os.Process
import android.os.SystemClock
import android.util.Log
import android.view.Display
import android.view.InputDevice
import android.view.InputEvent
import android.view.MotionEvent
import androidx.annotation.Keep
import java.lang.reflect.InvocationTargetException
import java.lang.reflect.Method
import java.util.concurrent.atomic.AtomicBoolean
import kotlin.system.exitProcess

/**
 * Privileged Shizuku UserService running in Shizuku's `app_process` (UID 2000 shell or UID 0 root).
 *
 * Key design features:
 *  1. Dynamically discovers the device's real physical touchscreen `deviceId` (e.g., `deviceId = 8`,
 *     `Xiaomi_Touch_Input_0` on Xiaomi 15) so injected `MotionEvent`s share the EXACT same input device
 *     as physical finger touches — completely eliminating Unity InputSystem's dual-touchscreen
 *     (`deviceId = 8` vs `deviceId = -1`) vector-magnitude conflict!
 *  2. 3-tier reflection backend covering Android 10 ~ Android 17 (API 29–37+):
 *     `InputManagerGlobal` (Android 14+) -> `InputManager` (Android 10–13) -> `IInputManager` Binder.
 *  3. Runs entire 120 Hz trajectories inside the remote process with zero per-frame Binder jitter,
 *     <= 8ms cancellation latency, and guaranteed `ACTION_UP` cleanup so touch never sticks down.
 */
@Keep
class ShizukuInputUserService : IShizukuInputService.Stub {

    @Suppress("unused")
    @Keep
    constructor() {
        initBackend()
    }

    @Suppress("unused")
    @Keep
    constructor(@Suppress("UNUSED_PARAMETER") context: Context) {
        initBackend()
    }

    private data class InjectorBackend(
        val name: String,
        val target: Any,
        val injectMethod: Method,
        val setDisplayIdMethod: Method?
    )

    private data class TouchscreenInfo(
        val deviceId: Int,
        val deviceName: String
    )

    private val cancelled = AtomicBoolean(false)
    @Volatile private var backend: InjectorBackend? = null
    @Volatile private var touchscreen: TouchscreenInfo = TouchscreenInfo(0, "default")
    @Volatile private var pointerIsDown = false
    @Volatile private var activeDownTimeMs = 0L
    @Volatile private var lastX = 0f
    @Volatile private var lastY = 0f

    private val pointerProps = arrayOf(
        MotionEvent.PointerProperties().apply {
            id = 0
            toolType = MotionEvent.TOOL_TYPE_FINGER
        }
    )
    private val pointerCoords = arrayOf(
        MotionEvent.PointerCoords().apply {
            pressure = 1.0f
            size = 0.08f
            touchMajor = 40f
            touchMinor = 40f
        }
    )

    private fun initBackend() {
        backend = resolveInjectorBackend()
        touchscreen = resolvePhysicalTouchscreen()
        Log.i(
            TAG,
            "Initialized ShizukuInputUserService uid=${Process.myUid()} " +
                "deviceId=${touchscreen.deviceId} (${touchscreen.deviceName}) " +
                "backend=${backend?.name ?: "NONE"}"
        )
    }

    override fun destroy() {
        try {
            cancelled.set(true)
            if (pointerIsDown) {
                injectSingleTouch(MotionEvent.ACTION_UP, lastX, lastY, activeDownTimeMs, SystemClock.uptimeMillis())
                pointerIsDown = false
            }
        } catch (_: Throwable) {
        }
        exitProcess(0)
    }

    override fun ping(): Int = 1

    override fun getUid(): Int = Process.myUid()

    override fun getTouchDeviceId(): Int {
        if (touchscreen.deviceId <= 0) {
            touchscreen = resolvePhysicalTouchscreen()
        }
        return touchscreen.deviceId
    }

    override fun getDeviceSummary(): String {
        val ts = touchscreen
        val bk = backend?.name ?: "unavailable"
        return "deviceId=${ts.deviceId} · ${ts.deviceName} · $bk"
    }

    override fun cancel() {
        cancelled.set(true)
    }

    override fun pointerDown(x: Float, y: Float): Int {
        cancelled.set(false)
        ensureReady()
        val now = SystemClock.uptimeMillis()
        activeDownTimeMs = now
        lastX = x
        lastY = y
        val res = injectSingleTouch(MotionEvent.ACTION_DOWN, x, y, now, now)
        if (res == ShizukuInputProtocol.RESULT_OK) {
            pointerIsDown = true
        }
        return res
    }

    override fun pointerMove(x: Float, y: Float): Int {
        if (!pointerIsDown) return pointerDown(x, y)
        ensureReady()
        lastX = x
        lastY = y
        val now = SystemClock.uptimeMillis()
        return injectSingleTouch(MotionEvent.ACTION_MOVE, x, y, activeDownTimeMs, now)
    }

    override fun pointerUp(x: Float, y: Float): Int {
        ensureReady()
        val now = SystemClock.uptimeMillis()
        val downT = if (activeDownTimeMs > 0L) activeDownTimeMs else now
        val res = injectSingleTouch(MotionEvent.ACTION_UP, x, y, downT, now)
        pointerIsDown = false
        lastX = x
        lastY = y
        return res
    }

    override fun executeTrajectory(xs: FloatArray?, ys: FloatArray?, timestampsMs: LongArray?): Int {
        if (xs == null || ys == null || timestampsMs == null) return ShizukuInputProtocol.RESULT_INVALID_ARGS
        val n = minOf(xs.size, ys.size, timestampsMs.size)
        if (n <= 0) return ShizukuInputProtocol.RESULT_INVALID_ARGS

        cancelled.set(false)
        ensureReady()
        if (backend == null) return ShizukuInputProtocol.RESULT_INJECT_FAILED

        val downTime = SystemClock.uptimeMillis()
        activeDownTimeMs = downTime
        lastX = xs[0]
        lastY = ys[0]

        val downRes = injectSingleTouch(MotionEvent.ACTION_DOWN, xs[0], ys[0], downTime, downTime)
        if (downRes != ShizukuInputProtocol.RESULT_OK) {
            pointerIsDown = false
            return downRes
        }
        pointerIsDown = true

        try {
            for (i in 1 until n) {
                if (cancelled.get()) {
                    return ShizukuInputProtocol.RESULT_CANCELLED
                }
                val targetTime = downTime + timestampsMs[i].coerceAtLeast(0L)
                if (!sleepUntilCancellable(targetTime)) {
                    return ShizukuInputProtocol.RESULT_CANCELLED
                }
                val now = SystemClock.uptimeMillis()
                lastX = xs[i]
                lastY = ys[i]
                val mvRes = injectSingleTouch(MotionEvent.ACTION_MOVE, xs[i], ys[i], downTime, now)
                if (mvRes != ShizukuInputProtocol.RESULT_OK) {
                    return mvRes
                }
            }
            return if (cancelled.get()) ShizukuInputProtocol.RESULT_CANCELLED else ShizukuInputProtocol.RESULT_OK
        } finally {
            if (pointerIsDown) {
                val upTime = SystemClock.uptimeMillis()
                injectSingleTouch(MotionEvent.ACTION_UP, lastX, lastY, downTime, upTime)
                pointerIsDown = false
            }
        }
    }

    override fun continueTrajectory(
        xs: FloatArray?,
        ys: FloatArray?,
        timestampsMs: LongArray?,
        liftAtEnd: Boolean
    ): Int {
        if (xs == null || ys == null || timestampsMs == null) return ShizukuInputProtocol.RESULT_INVALID_ARGS
        val n = minOf(xs.size, ys.size, timestampsMs.size)
        if (n <= 0) return ShizukuInputProtocol.RESULT_INVALID_ARGS

        ensureReady()
        if (backend == null) return ShizukuInputProtocol.RESULT_INJECT_FAILED

        val baseTime = SystemClock.uptimeMillis()
        if (!pointerIsDown) {
            activeDownTimeMs = baseTime
            lastX = xs[0]
            lastY = ys[0]
            val downRes = injectSingleTouch(MotionEvent.ACTION_DOWN, xs[0], ys[0], baseTime, baseTime)
            if (downRes != ShizukuInputProtocol.RESULT_OK) return downRes
            pointerIsDown = true
        }
        val downTime = activeDownTimeMs

        var shouldLift = liftAtEnd
        try {
            val startIdx = if (n > 1) 1 else 0
            for (i in startIdx until n) {
                if (cancelled.get()) {
                    shouldLift = true
                    return ShizukuInputProtocol.RESULT_CANCELLED
                }
                val targetTime = baseTime + timestampsMs[i].coerceAtLeast(0L)
                if (!sleepUntilCancellable(targetTime)) {
                    shouldLift = true
                    return ShizukuInputProtocol.RESULT_CANCELLED
                }
                val now = SystemClock.uptimeMillis()
                lastX = xs[i]
                lastY = ys[i]
                val mvRes = injectSingleTouch(MotionEvent.ACTION_MOVE, xs[i], ys[i], downTime, now)
                if (mvRes != ShizukuInputProtocol.RESULT_OK) {
                    shouldLift = true
                    return mvRes
                }
            }
            return if (cancelled.get()) {
                shouldLift = true
                ShizukuInputProtocol.RESULT_CANCELLED
            } else {
                ShizukuInputProtocol.RESULT_OK
            }
        } finally {
            if (shouldLift && pointerIsDown) {
                val upTime = SystemClock.uptimeMillis()
                injectSingleTouch(MotionEvent.ACTION_UP, lastX, lastY, downTime, upTime)
                pointerIsDown = false
            }
        }
    }

    private fun sleepUntilCancellable(targetUptimeMs: Long): Boolean {
        while (true) {
            if (cancelled.get()) return false
            val rem = targetUptimeMs - SystemClock.uptimeMillis()
            if (rem <= 0L) return true
            try {
                Thread.sleep(rem.coerceAtMost(8L))
            } catch (_: InterruptedException) {
                if (cancelled.get()) return false
            }
        }
    }

    private fun ensureReady() {
        if (backend == null) {
            backend = resolveInjectorBackend()
        }
        if (touchscreen.deviceId <= 0) {
            touchscreen = resolvePhysicalTouchscreen()
        }
    }

    @Synchronized
    private fun injectSingleTouch(
        action: Int,
        x: Float,
        y: Float,
        downTimeMs: Long,
        eventTimeMs: Long
    ): Int {
        val bk = backend ?: return ShizukuInputProtocol.RESULT_INJECT_FAILED
        val coords = pointerCoords[0]
        coords.x = x
        coords.y = y
        coords.pressure = if (action == MotionEvent.ACTION_UP || action == MotionEvent.ACTION_CANCEL) 0f else 1.0f
        coords.size = if (action == MotionEvent.ACTION_UP || action == MotionEvent.ACTION_CANCEL) 0f else 0.08f
        coords.touchMajor = if (action == MotionEvent.ACTION_UP || action == MotionEvent.ACTION_CANCEL) 0f else 40f
        coords.touchMinor = if (action == MotionEvent.ACTION_UP || action == MotionEvent.ACTION_CANCEL) 0f else 40f

        val ev = MotionEvent.obtain(
            downTimeMs,
            eventTimeMs.coerceAtLeast(downTimeMs),
            action,
            1,
            pointerProps,
            pointerCoords,
            0,
            0,
            1.0f,
            1.0f,
            touchscreen.deviceId,
            0,
            InputDevice.SOURCE_TOUCHSCREEN,
            0
        )
        try {
            bk.setDisplayIdMethod?.let { setDisp ->
                runCatching { setDisp.invoke(ev, Display.DEFAULT_DISPLAY) }
            }
            val result = bk.injectMethod.invoke(bk.target, ev, INJECT_INPUT_EVENT_MODE_ASYNC)
            return if (result == false) {
                ShizukuInputProtocol.RESULT_INJECT_FAILED
            } else {
                ShizukuInputProtocol.RESULT_OK
            }
        } catch (ite: InvocationTargetException) {
            val cause = ite.targetException ?: ite
            if (cause is SecurityException) {
                Log.w(TAG, "injectInputEvent SecurityException: ${cause.message}")
                return ShizukuInputProtocol.RESULT_SECURITY_DENIED
            }
            Log.w(TAG, "injectInputEvent failed (${bk.name})", cause)
            return ShizukuInputProtocol.RESULT_INJECT_FAILED
        } catch (se: SecurityException) {
            Log.w(TAG, "injectInputEvent SecurityException: ${se.message}")
            return ShizukuInputProtocol.RESULT_SECURITY_DENIED
        } catch (t: Throwable) {
            Log.w(TAG, "injectInputEvent unexpected failure (${bk.name})", t)
            return ShizukuInputProtocol.RESULT_INJECT_FAILED
        } finally {
            ev.recycle()
        }
    }

    @SuppressLint("PrivateApi", "DiscouragedPrivateApi")
    private fun resolveInjectorBackend(): InjectorBackend? {
        val setDisplayId = runCatching {
            InputEvent::class.java.getMethod("setDisplayId", Int::class.javaPrimitiveType)
        }.getOrNull()

        // Tier 1: Android 14 ~ 17+ (API 34+): android.hardware.input.InputManagerGlobal
        runCatching {
            val cls = Class.forName("android.hardware.input.InputManagerGlobal")
            val inst = cls.getMethod("getInstance").invoke(null)
            if (inst != null) {
                val m = cls.getMethod("injectInputEvent", InputEvent::class.java, Int::class.javaPrimitiveType)
                return InjectorBackend("InputManagerGlobal", inst, m, setDisplayId)
            }
        }

        // Tier 2: Android 10 ~ 13 (API 29–33): android.hardware.input.InputManager.getInstance()
        runCatching {
            val cls = Class.forName("android.hardware.input.InputManager")
            val inst = cls.getMethod("getInstance").invoke(null)
            if (inst != null) {
                val m = cls.getMethod("injectInputEvent", InputEvent::class.java, Int::class.javaPrimitiveType)
                return InjectorBackend("InputManager", inst, m, setDisplayId)
            }
        }

        // Tier 3: Universal Binder fallback via ServiceManager.getService("input") -> IInputManager
        runCatching {
            val smCls = Class.forName("android.os.ServiceManager")
            val binder = smCls.getMethod("getService", String::class.java).invoke(null, "input")
            if (binder != null) {
                val stubCls = Class.forName("android.hardware.input.IInputManager\$Stub")
                val im = stubCls.getMethod("asInterface", android.os.IBinder::class.java).invoke(null, binder)
                if (im != null) {
                    val m = im.javaClass.getMethod("injectInputEvent", InputEvent::class.java, Int::class.javaPrimitiveType)
                    return InjectorBackend("IInputManager", im, m, setDisplayId)
                }
            }
        }

        return null
    }

    private fun resolvePhysicalTouchscreen(): TouchscreenInfo {
        val ids = runCatching { InputDevice.getDeviceIds() }.getOrNull() ?: IntArray(0)
        var bestId = 0
        var bestName = "default"
        var bestScore = Int.MIN_VALUE

        for (id in ids) {
            if (id <= 0) continue
            val dev = runCatching { InputDevice.getDevice(id) }.getOrNull() ?: continue
            val sources = dev.sources
            val isTouch = (sources and InputDevice.SOURCE_TOUCHSCREEN) == InputDevice.SOURCE_TOUCHSCREEN
            if (!isTouch) continue

            val name = dev.name.orEmpty()
            val lower = name.lowercase()
            val hasRange = dev.getMotionRange(MotionEvent.AXIS_X, InputDevice.SOURCE_TOUCHSCREEN) != null &&
                dev.getMotionRange(MotionEvent.AXIS_Y, InputDevice.SOURCE_TOUCHSCREEN) != null

            var score = 0
            if (!dev.isVirtual) score += 100
            if (hasRange) score += 50
            if (!lower.contains("virtual") && !lower.contains("fingerprint") && !lower.contains("stylus")) {
                score += 30
            }
            if (lower.contains("touch") || lower.contains("fts") || lower.contains("goodix") ||
                lower.contains("synaptics") || lower.contains("novatek") || lower.contains("focaltech") ||
                lower.contains("sec_touch") || lower.contains("xiaomi") || lower.contains("virtio") ||
                lower.contains("qwerty")
            ) {
                score += 20
            }

            if (score > bestScore) {
                bestScore = score
                bestId = id
                bestName = name.ifBlank { "touch_$id" }
            }
        }
        return TouchscreenInfo(bestId, bestName)
    }

    companion object {
        private const val TAG = "AutoDoraShizukuSvc"
        private const val INJECT_INPUT_EVENT_MODE_ASYNC = 0
    }
}
