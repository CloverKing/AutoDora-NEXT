package com.autodora.next.touch.shizuku

object ShizukuInputProtocol {
    const val SHIZUKU_PACKAGE_NAME = "moe.shizuku.privileged.api"

    const val RESULT_OK = 0
    const val RESULT_CANCELLED = 1
    const val RESULT_SECURITY_DENIED = 2
    const val RESULT_INJECT_FAILED = 3
    const val RESULT_INVALID_ARGS = 4

    /** Sentinel prefix returned in TouchExecutionResult.Failed when INJECT_EVENTS is denied by OS/HyperOS. */
    const val SECURITY_DENIED_PREFIX = "SHIZUKU_INJECT_DENIED:"
}

enum class ShizukuAvailability {
    /** Shizuku app not installed and Shizuku binder is not active. */
    NOT_INSTALLED,
    /** Shizuku app installed, but privileged service has not been started yet. */
    SERVICE_STOPPED,
    /** Shizuku service is running, waiting for user authorization for AutoDora-NEXT. */
    PERMISSION_REQUIRED,
    /** Permission granted; binding ShizukuInputUserService. */
    CONNECTING,
    /** ShizukuInputUserService bound and ready for 120 Hz hardware-deviceId touch injection. */
    READY,
    /** Bound, but OS rejected INJECT_EVENTS (e.g., Xiaomi HyperOS "USB debugging (Security settings)" OFF). */
    INJECT_DENIED
}

data class ShizukuStatus(
    val availability: ShizukuAvailability = ShizukuAvailability.NOT_INSTALLED,
    val uid: Int = -1,
    val touchDeviceId: Int = -1,
    val deviceSummary: String = "",
    val lastError: String? = null
) {
    val isReadyForTouch: Boolean
        get() = availability == ShizukuAvailability.READY
}
