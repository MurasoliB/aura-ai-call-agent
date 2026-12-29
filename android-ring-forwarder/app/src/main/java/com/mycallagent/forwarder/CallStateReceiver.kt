package com.mycallagent.forwarder

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.telephony.TelephonyManager
import androidx.core.content.ContextCompat

class CallStateReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action != TelephonyManager.ACTION_PHONE_STATE_CHANGED) return
        val prefs = CallForwardPreferences(context)
        val state = intent.getStringExtra(TelephonyManager.EXTRA_STATE) ?: return

        val serviceIntent = Intent(context, RingTimerService::class.java).apply {
            action = when (state) {
                TelephonyManager.EXTRA_STATE_RINGING -> RingTimerService.ACTION_RINGING
                TelephonyManager.EXTRA_STATE_OFFHOOK -> RingTimerService.ACTION_OFFHOOK
                else -> RingTimerService.ACTION_IDLE
            }
        }

        if (state == TelephonyManager.EXTRA_STATE_RINGING && prefs.enabled) {
            ContextCompat.startForegroundService(context, serviceIntent)
        } else if (RingTimerService.isRunning) {
            runCatching { context.startService(serviceIntent) }
        }
    }
}
