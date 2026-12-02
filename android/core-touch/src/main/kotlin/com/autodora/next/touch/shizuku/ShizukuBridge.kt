package com.autodora.next.touch.shizuku

import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.ServiceConnection
import android.content.pm.PackageManager
import android.os.IBinder
import android.util.Log
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import rikka.shizuku.Shizuku
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicReference

/**
 * App-process lifecycle bridge to Shizuku & [ShizukuInputUserService].
 * Safely handles Shizuku not being installed, service start/stop events, runtime permission grants,
 * and automatic re-binding of the hardware-deviceId input UserService.
 */
object ShizukuBridge {
    private const val TAG = "AutoDoraShizuku"
    private const val PERMISSION_REQUEST_CODE = 0x5A12

    private val initialized = AtomicBoolean(false)
    private val bindingInProgress = AtomicBoolean(false)
    private val appContextRef = AtomicReference<Context?>(null)
    private val serviceRef = AtomicReference<IShizukuInputService?>(null)

    private val _status = MutableStateFlow(ShizukuStatus())
    val status: StateFlow<ShizukuStatus> = _status.asStateFlow()

    private val _isReady = MutableStateFlow(false)
    val isReady: StateFlow<Boolean> = _isReady.asStateFlow()

    private val binderReceivedListener = Shizuku.OnBinderReceivedListener {
        Log.i(TAG, "Shizuku binder received")
        appContextRef.get()?.let { refreshStatus(it) }
    }

    private val binderDeadListener = Shizuku.OnBinderDeadListener {
        Log.w(TAG, "Shizuku binder dead")
        serviceRef.set(null)
        bindingInProgress.set(false)
        appContextRef.get()?.let { refreshStatus(it) } ?: updateStatus(
            ShizukuStatus(availability = ShizukuAvailability.SERVICE_STOPPED)
        )
    }

    private val permissionResultListener =
        Shizuku.OnRequestPermissionResultListener { requestCode, grantResult ->
            if (requestCode != PERMISSION_REQUEST_CODE) return@OnRequestPermissionResultListener
            Log.i(TAG, "Shizuku permission result: grantResult=$grantResult")
            if (grantResult == PackageManager.PERMISSION_GRANTED) {
                appContextRef.get()?.let { bindUserServiceIfNeeded(it) }
            } else {
                updateStatus(
                    ShizukuStatus(
                        availability = ShizukuAvailability.PERMISSION_REQUIRED,
                        lastError = "Permission denied"
                    )
                )
            }
        }

    private val serviceConnection = object : ServiceConnection {
        override fun onServiceConnected(name: ComponentName?, binder: IBinder?) {
            bindingInProgress.set(false)
            if (binder == null || !binder.pingBinder()) {
                Log.w(TAG, "ShizukuInputUserService connected with dead binder")
                serviceRef.set(null)
                appContextRef.get()?.let { refreshStatus(it) }
                return
            }
            val svc = IShizukuInputService.Stub.asInterface(binder)
            serviceRef.set(svc)
            val uid = runCatching { svc.uid }.getOrDefault(-1)
            val devId = runCatching { svc.touchDeviceId }.getOrDefault(-1)
            val summary = runCatching { svc.deviceSummary }.getOrDefault("")
            Log.i(TAG, "ShizukuInputUserService READY: uid=$uid $summary")
            updateStatus(
                ShizukuStatus(
                    availability = ShizukuAvailability.READY,
                    uid = uid,
                    touchDeviceId = devId,
                    deviceSummary = summary,
                    lastError = null
                )
            )
        }

        override fun onServiceDisconnected(name: ComponentName?) {
            Log.w(TAG, "ShizukuInputUserService disconnected")
            serviceRef.set(null)
            bindingInProgress.set(false)
            appContextRef.get()?.let { refreshStatus(it) } ?: updateStatus(
                ShizukuStatus(availability = ShizukuAvailability.SERVICE_STOPPED)
            )
        }
    }

    fun initialize(context: Context) {
        val appCtx = context.applicationContext
        appContextRef.set(appCtx)
        if (!initialized.compareAndSet(false, true)) {
            refreshStatus(appCtx)
            return
        }
        runCatching {
            Shizuku.addBinderReceivedListenerSticky(binderReceivedListener)
            Shizuku.addBinderDeadListener(binderDeadListener)
            Shizuku.addRequestPermissionResultListener(permissionResultListener)
        }.onFailure { t ->
            Log.w(TAG, "Failed registering Shizuku listeners", t)
        }
        refreshStatus(appCtx)
    }

    fun isShizukuInstalled(context: Context): Boolean = runCatching {
        context.packageManager.getPackageInfo(ShizukuInputProtocol.SHIZUKU_PACKAGE_NAME, 0)
        true
    }.getOrDefault(false)

    fun launchShizukuApp(context: Context): Boolean {
        val launchIntent = runCatching {
            context.packageManager.getLaunchIntentForPackage(ShizukuInputProtocol.SHIZUKU_PACKAGE_NAME)
        }.getOrNull() ?: return false
        return runCatching {
            launchIntent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            context.startActivity(launchIntent)
            true
        }.getOrDefault(false)
    }

    fun refreshStatus(context: Context? = null) {
        val resolved = context ?: appContextRef.get() ?: return
        val appCtx = resolved.applicationContext
        appContextRef.set(appCtx)

        val binderAlive = runCatching { Shizuku.pingBinder() }.getOrDefault(false)
        if (!binderAlive) {
            serviceRef.set(null)
            bindingInProgress.set(false)
            val installed = isShizukuInstalled(appCtx)
            updateStatus(
                ShizukuStatus(
                    availability = if (installed) ShizukuAvailability.SERVICE_STOPPED
                    else ShizukuAvailability.NOT_INSTALLED
                )
            )
            return
        }

        val preV11 = runCatching { Shizuku.isPreV11() }.getOrDefault(false)
        if (preV11) {
            updateStatus(
                ShizukuStatus(
                    availability = ShizukuAvailability.SERVICE_STOPPED,
                    lastError = "Shizuku < v11 unsupported"
                )
            )
            return
        }

        val granted = runCatching {
            Shizuku.checkSelfPermission() == PackageManager.PERMISSION_GRANTED
        }.getOrDefault(false)
        if (!granted) {
            serviceRef.set(null)
            bindingInProgress.set(false)
            updateStatus(ShizukuStatus(availability = ShizukuAvailability.PERMISSION_REQUIRED))
            return
        }

        // Already bound and alive?
        val existing = serviceRef.get()
        if (existing != null) {
            val alive = runCatching { existing.ping() == 1 }.getOrDefault(false)
            if (alive) {
                val uid = runCatching { existing.uid }.getOrDefault(-1)
                val devId = runCatching { existing.touchDeviceId }.getOrDefault(-1)
                val summary = runCatching { existing.deviceSummary }.getOrDefault("")
                updateStatus(
                    ShizukuStatus(
                        availability = ShizukuAvailability.READY,
                        uid = uid,
                        touchDeviceId = devId,
                        deviceSummary = summary,
                        lastError = null
                    )
                )
                return
            } else {
                serviceRef.set(null)
            }
        }

        bindUserServiceIfNeeded(appCtx)
    }

    fun requestPermission(context: Context): Boolean {
        val appCtx = context.applicationContext
        appContextRef.set(appCtx)
        val binderAlive = runCatching { Shizuku.pingBinder() }.getOrDefault(false)
        if (!binderAlive) {
            refreshStatus(appCtx)
            return false
        }
        val granted = runCatching {
            Shizuku.checkSelfPermission() == PackageManager.PERMISSION_GRANTED
        }.getOrDefault(false)
        if (granted) {
            bindUserServiceIfNeeded(appCtx)
            return true
        }
        return runCatching {
            Shizuku.requestPermission(PERMISSION_REQUEST_CODE)
            true
        }.onFailure { t ->
            Log.w(TAG, "Shizuku.requestPermission failed", t)
        }.getOrDefault(false)
    }

    fun currentService(): IShizukuInputService? {
        val svc = serviceRef.get() ?: return null
        val alive = runCatching { svc.asBinder().isBinderAlive }.getOrDefault(false)
        if (!alive) {
            serviceRef.set(null)
            appContextRef.get()?.let { refreshStatus(it) }
            return null
        }
        return svc
    }

    fun cancelActiveTouch() {
        runCatching { serviceRef.get()?.cancel() }
    }

    internal fun markInjectPermissionDenied(detail: String) {
        val cur = _status.value
        updateStatus(
            cur.copy(
                availability = ShizukuAvailability.INJECT_DENIED,
                lastError = detail
            )
        )
    }

    private fun bindUserServiceIfNeeded(appCtx: Context) {
        if (!bindingInProgress.compareAndSet(false, true)) return
        updateStatus(_status.value.copy(availability = ShizukuAvailability.CONNECTING))
        val args = Shizuku.UserServiceArgs(
            ComponentName(appCtx.packageName, ShizukuInputUserService::class.java.name)
        )
            .daemon(false)
            .processNameSuffix("shizuku_input")
            .debuggable(false)
            .version(1)

        runCatching {
            Shizuku.bindUserService(args, serviceConnection)
        }.onFailure { t ->
            bindingInProgress.set(false)
            Log.w(TAG, "Shizuku.bindUserService failed", t)
            updateStatus(
                ShizukuStatus(
                    availability = ShizukuAvailability.SERVICE_STOPPED,
                    lastError = t.message
                )
            )
        }
    }

    private fun updateStatus(next: ShizukuStatus) {
        _status.value = next
        _isReady.value = next.isReadyForTouch
    }
}
