package com.autodora.next.touch.shizuku;

/**
 * Privileged Shizuku UserService AIDL running under shell (UID 2000) or root (UID 0).
 * Injects 120 Hz hardware-source MotionEvents using the device's real physical touchscreen deviceId,
 * eliminating Android AccessibilityService's virtual deviceId=-1 dual-touchscreen conflict in Unity InputSystem.
 */
interface IShizukuInputService {
    /** Shizuku standard destroy transaction code so the remote UserService process exits cleanly. */
    void destroy() = 16777114;

    /** Liveness check returning 1 when alive. */
    int ping() = 1;

    /** Returns Process UID (2000 = ADB shell, 0 = root). */
    int getUid() = 2;

    /** Returns the resolved physical touchscreen deviceId (e.g., 8 for Xiaomi_Touch_Input_0), or 0 fallback. */
    int getTouchDeviceId() = 3;

    /** Returns human-readable backend & touchscreen summary (e.g., "deviceId=8 · Xiaomi_Touch_Input_0 · InputManagerGlobal"). */
    String getDeviceSummary() = 4;

    /**
     * Executes a complete ACTION_DOWN -> 120 Hz ACTION_MOVE -> ACTION_UP trajectory in one zero-jitter IPC call.
     * Returns ShizukuInputProtocol.RESULT_* code.
     */
    int executeTrajectory(in float[] xs, in float[] ys, in long[] timestampsMs) = 5;

    /**
     * Continues an already-held touch stream (from pointerDown) along a 120 Hz trajectory.
     * Always lifts finger if liftAtEnd is true or cancel() is invoked.
     */
    int continueTrajectory(in float[] xs, in float[] ys, in long[] timestampsMs, boolean liftAtEnd) = 6;

    /** Presses and holds finger down at (x, y) using the physical touchscreen deviceId. */
    int pointerDown(float x, float y) = 7;

    /** Moves already-held finger to (x, y). */
    int pointerMove(float x, float y) = 8;

    /** Releases currently held finger at (x, y). */
    int pointerUp(float x, float y) = 9;

    /** Requests immediate cancellation (<= 8ms latency) and guarantees clean ACTION_UP release. */
    void cancel() = 10;
}
