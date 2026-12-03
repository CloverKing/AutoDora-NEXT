package com.autodora.next

import android.app.Application
import com.autodora.next.touch.shizuku.ShizukuBridge
import dagger.hilt.android.HiltAndroidApp

@HiltAndroidApp
class AutoDoraApplication : Application() {
    override fun onCreate() {
        super.onCreate()
        ShizukuBridge.initialize(this)
    }
}
