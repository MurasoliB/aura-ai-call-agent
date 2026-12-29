package com.mycallagent.forwarder

import android.Manifest
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import android.os.SystemClock
import android.telecom.TelecomManager
import androidx.core.app.NotificationCompat
import androidx.core.content.ContextCompat
import java.util.Locale

class RingTimerService : Service() {

    private val handler = Handler(Looper.getMainLooper())
    private lateinit var prefs: CallForwardPreferences
    private var ringStartElapsedMs: Long = 0L
    private var isTiming: Boolean = false

    private val forwardRunnable = Runnable {
        if (!isTiming) return@Runnable
        val elapsedSec = (SystemClock.elapsedRealtime() - ringStartElapsedMs) / 1000.0
        val declined = declineIncomingCall()
        prefs.lastCallReport = if (declined) {
            String.format(
                Locale.US,
                "Declined at %.1fs (~%d rings) to trigger carrier forwarding to Swaram.",
                elapsedSec,
                prefs.targetRings
            )
        } else {
            String.format(
                Locale.US,
                "Reached %.1fs (~%d rings) but Android could not decline call (check ANSWER_PHONE_CALLS permission).",
                elapsedSec,
                prefs.targetRings
            )
        }
        stopTimingAndSelf()
    }

    override fun onCreate() {
        super.onCreate()
        prefs = CallForwardPreferences(this)
        createNotificationChannel()
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        when (intent?.action) {
            ACTION_RINGING -> startRingCountdown()
            ACTION_OFFHOOK -> finishWithReport("Call answered on phone")
            ACTION_IDLE -> finishWithReport("Call ended / carrier timeout")
        }
        return START_NOT_STICKY
    }

    private fun startRingCountdown() {
        if (isTiming) return
        isTiming = true
        isRunning = true
        ringStartElapsedMs = SystemClock.elapsedRealtime()
        val delayMs = prefs.targetDelayMs
        val targetSec = delayMs / 1000.0

        val notification = buildNotification(
            String.format(
                Locale.US,
                "Waiting %d rings (%.0fs) before forwarding to Swaram...",
                prefs.targetRings,
                targetSec
            )
        )
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
            startForeground(
                NOTIFICATION_ID,
                notification,
                ServiceInfo.FOREGROUND_SERVICE_TYPE_SHORT_SERVICE
            )
        } else {
            startForeground(NOTIFICATION_ID, notification)
        }

        handler.postDelayed(forwardRunnable, delayMs)
    }

    private fun finishWithReport(reason: String) {
        if (isTiming) {
            val elapsedSec = (SystemClock.elapsedRealtime() - ringStartElapsedMs) / 1000.0
            val estimatedRings = (elapsedSec / prefs.secondsPerRing).toInt()
            prefs.lastCallReport = String.format(
                Locale.US,
                "%s at %.1fs (~%d rings).",
                reason,
                elapsedSec,
                estimatedRings
            )
        }
        stopTimingAndSelf()
    }

    private fun declineIncomingCall(): Boolean {
        val hasPermission = ContextCompat.checkSelfPermission(
            this,
            Manifest.permission.ANSWER_PHONE_CALLS
        ) == PackageManager.PERMISSION_GRANTED
        if (!hasPermission) return false

        val telecom = getSystemService(Context.TELECOM_SERVICE) as? TelecomManager ?: return false
        return try {
            @Suppress("DEPRECATION")
            telecom.endCall()
        } catch (_: SecurityException) {
            false
        }
    }

    private fun stopTimingAndSelf() {
        isTiming = false
        isRunning = false
        handler.removeCallbacks(forwardRunnable)
        stopForeground(STOP_FOREGROUND_REMOVE)
        stopSelf()
    }

    private fun createNotificationChannel() {
        val channel = NotificationChannel(
            CHANNEL_ID,
            "Swaram Ring Forwarder",
            NotificationManager.IMPORTANCE_LOW
        )
        val manager = getSystemService(NotificationManager::class.java)
        manager.createNotificationChannel(channel)
    }

    private fun buildNotification(text: String): Notification {
        return NotificationCompat.Builder(this, CHANNEL_ID)
            .setSmallIcon(android.R.drawable.sym_call_incoming)
            .setContentTitle("Swaram Ring Timer Active")
            .setContentText(text)
            .setOngoing(true)
            .build()
    }

    override fun onDestroy() {
        isRunning = false
        handler.removeCallbacks(forwardRunnable)
        super.onDestroy()
    }

    override fun onBind(intent: Intent?): IBinder? = null

    companion object {
        @Volatile
        var isRunning: Boolean = false
            private set
        const val ACTION_RINGING = "com.mycallagent.forwarder.ACTION_RINGING"
        const val ACTION_OFFHOOK = "com.mycallagent.forwarder.ACTION_OFFHOOK"
        const val ACTION_IDLE = "com.mycallagent.forwarder.ACTION_IDLE"
        private const val CHANNEL_ID = "swaram_ring_timer"
        private const val NOTIFICATION_ID = 4001
    }
}
