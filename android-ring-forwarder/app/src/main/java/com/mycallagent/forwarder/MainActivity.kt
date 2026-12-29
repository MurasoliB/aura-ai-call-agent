package com.mycallagent.forwarder

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.widget.ArrayAdapter
import android.widget.Button
import android.widget.EditText
import android.widget.Spinner
import android.widget.Switch
import android.widget.TextView
import android.widget.Toast
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.core.content.ContextCompat
import java.util.Locale

class MainActivity : AppCompatActivity() {

    private lateinit var prefs: CallForwardPreferences

    private val permissionLauncher = registerForActivityResult(
        ActivityResultContracts.RequestMultiplePermissions()
    ) { results ->
        val denied = results.filterValues { !it }.keys
        if (denied.isNotEmpty()) {
            Toast.makeText(
                this,
                "Grant phone permissions so the app can count rings and decline to forward.",
                Toast.LENGTH_LONG
            ).show()
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_main)
        prefs = CallForwardPreferences(this)

        val switchEnabled = findViewById<Switch>(R.id.switchEnabled)
        val editTargetRings = findViewById<EditText>(R.id.editTargetRings)
        val editSecondsPerRing = findViewById<EditText>(R.id.editSecondsPerRing)
        val editForwardNumber = findViewById<EditText>(R.id.editForwardNumber)
        val spinnerCarrier = findViewById<Spinner>(R.id.spinnerCarrier)
        val txtComputedDelay = findViewById<TextView>(R.id.txtComputedDelay)
        val txtLastReport = findViewById<TextView>(R.id.txtLastReport)

        val carriers = CarrierPreset.entries
        spinnerCarrier.adapter = ArrayAdapter(
            this,
            android.R.layout.simple_spinner_dropdown_item,
            carriers.map { it.label }
        )

        switchEnabled.isChecked = prefs.enabled
        editTargetRings.setText(prefs.targetRings.toString())
        editSecondsPerRing.setText(String.format(Locale.US, "%.1f", prefs.secondsPerRing))
        editForwardNumber.setText(prefs.forwardingNumber)
        spinnerCarrier.setSelection(carriers.indexOf(prefs.carrier).coerceAtLeast(0))
        txtLastReport.text = prefs.lastCallReport

        fun updateDelaySummary() {
            val sec = prefs.targetDelayMs / 1000.0
            txtComputedDelay.text = String.format(
                Locale.US,
                "Current trigger: %d rings x %.1fs = %.1fs.\n" +
                    "Note: Jio/Airtel/Vi often stop unanswered calls at ~25-45s (6-10 rings). " +
                    "Check the last call report below to see your SIM's real timeout.",
                prefs.targetRings,
                prefs.secondsPerRing,
                sec
            )
        }
        updateDelaySummary()

        findViewById<Button>(R.id.btnSave).setOnClickListener {
            ensurePermissions()
            prefs.enabled = switchEnabled.isChecked
            prefs.targetRings = editTargetRings.text.toString().toIntOrNull() ?: 15
            prefs.secondsPerRing = editSecondsPerRing.text.toString().toFloatOrNull() ?: 4.0f
            prefs.forwardingNumber = editForwardNumber.text.toString().trim()
            prefs.carrier = carriers[spinnerCarrier.selectedItemPosition]
            updateDelaySummary()
            Toast.makeText(this, "Settings saved.", Toast.LENGTH_SHORT).show()
        }

        findViewById<Button>(R.id.btnDialBusy).setOnClickListener {
            val num = editForwardNumber.text.toString().trim()
            if (num.isEmpty()) {
                Toast.makeText(this, "Enter your Swaram virtual number first.", Toast.LENGTH_SHORT).show()
                return@setOnClickListener
            }
            val carrier = carriers[spinnerCarrier.selectedItemPosition]
            openDialerWithCode(carrier.busyForwardCode(num))
        }

        findViewById<Button>(R.id.btnDialNoAnswer).setOnClickListener {
            val num = editForwardNumber.text.toString().trim()
            if (num.isEmpty()) {
                Toast.makeText(this, "Enter your Swaram virtual number first.", Toast.LENGTH_SHORT).show()
                return@setOnClickListener
            }
            val carrier = carriers[spinnerCarrier.selectedItemPosition]
            openDialerWithCode(carrier.noAnswerForwardCode(num))
        }

        findViewById<Button>(R.id.btnCancelForward).setOnClickListener {
            val carrier = carriers[spinnerCarrier.selectedItemPosition]
            openDialerWithCode(carrier.cancelAllCode())
        }

        ensurePermissions()
    }

    override fun onResume() {
        super.onResume()
        findViewById<TextView>(R.id.txtLastReport).text = prefs.lastCallReport
    }

    private fun openDialerWithCode(mmiCode: String) {
        val encoded = Uri.encode(mmiCode)
        startActivity(Intent(Intent.ACTION_DIAL, Uri.parse("tel:$encoded")))
    }

    private fun ensurePermissions() {
        val needed = mutableListOf(
            Manifest.permission.READ_PHONE_STATE,
            Manifest.permission.ANSWER_PHONE_CALLS
        )
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            needed.add(Manifest.permission.POST_NOTIFICATIONS)
        }
        val missing = needed.filter {
            ContextCompat.checkSelfPermission(this, it) != PackageManager.PERMISSION_GRANTED
        }
        if (missing.isNotEmpty()) {
            permissionLauncher.launch(missing.toTypedArray())
        }
    }
}
