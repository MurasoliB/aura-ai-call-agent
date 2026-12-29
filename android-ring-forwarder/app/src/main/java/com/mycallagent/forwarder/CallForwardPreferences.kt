package com.mycallagent.forwarder

import android.content.Context
import android.content.SharedPreferences

enum class CarrierPreset(val label: String) {
    JIO("Jio"),
    AIRTEL("Airtel"),
    VI("Vi");

    fun busyForwardCode(number: String): String {
        val clean = number.replace(Regex("[^0-9+]"), "")
        return when (this) {
            JIO -> "*405*$clean"
            AIRTEL, VI -> "**67*$clean#"
        }
    }

    fun noAnswerForwardCode(number: String): String {
        val clean = number.replace(Regex("[^0-9+]"), "")
        return when (this) {
            JIO -> "*403*$clean"
            AIRTEL, VI -> "**61*$clean#"
        }
    }

    fun cancelAllCode(): String = when (this) {
        JIO -> "*413"
        AIRTEL, VI -> "##004#"
    }
}

class CallForwardPreferences(context: Context) {
    private val prefs: SharedPreferences =
        context.getSharedPreferences("swaram_forwarder_prefs", Context.MODE_PRIVATE)

    var enabled: Boolean
        get() = prefs.getBoolean(KEY_ENABLED, false)
        set(value) = prefs.edit().putBoolean(KEY_ENABLED, value).apply()

    var targetRings: Int
        get() = prefs.getInt(KEY_TARGET_RINGS, 15).coerceIn(1, 20)
        set(value) = prefs.edit().putInt(KEY_TARGET_RINGS, value.coerceIn(1, 20)).apply()

    var secondsPerRing: Float
        get() = prefs.getFloat(KEY_SECONDS_PER_RING, 4.0f).coerceIn(2.0f, 6.0f)
        set(value) = prefs.edit().putFloat(KEY_SECONDS_PER_RING, value.coerceIn(2.0f, 6.0f)).apply()

    var forwardingNumber: String
        get() = prefs.getString(KEY_FORWARD_NUMBER, "") ?: ""
        set(value) = prefs.edit().putString(KEY_FORWARD_NUMBER, value.trim()).apply()

    var carrier: CarrierPreset
        get() {
            val saved = prefs.getString(KEY_CARRIER, CarrierPreset.JIO.name)
            return runCatching { CarrierPreset.valueOf(saved ?: CarrierPreset.JIO.name) }
                .getOrDefault(CarrierPreset.JIO)
        }
        set(value) = prefs.edit().putString(KEY_CARRIER, value.name).apply()

    var lastCallReport: String
        get() = prefs.getString(KEY_LAST_REPORT, "No calls tracked yet.") ?: "No calls tracked yet."
        set(value) = prefs.edit().putString(KEY_LAST_REPORT, value).apply()

    val targetDelayMs: Long
        get() = (targetRings * secondsPerRing * 1000f).toLong()

    companion object {
        private const val KEY_ENABLED = "enabled"
        private const val KEY_TARGET_RINGS = "target_rings"
        private const val KEY_SECONDS_PER_RING = "seconds_per_ring"
        private const val KEY_FORWARD_NUMBER = "forward_number"
        private const val KEY_CARRIER = "carrier"
        private const val KEY_LAST_REPORT = "last_report"
    }
}
