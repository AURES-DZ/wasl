package com.wasl.app

import android.app.Application
import androidx.security.crypto.EncryptedSharedPreferences
import androidx.security.crypto.MasterKeys
import com.wasl.app.daemon.DaemonService
import com.wasl.app.ipc.IpcClient
import com.wasl.app.util.PreferencesManager
import com.wasl.app.util.SimulationManager

class WaslApplication : Application() {

    private var _preferencesManager: PreferencesManager? = null
    private var _ipcClient: IpcClient? = null
    private var _simulationManager: SimulationManager? = null

    override fun onCreate() {
        super.onCreate()

        // Initialize encrypted preferences
        val masterKeyAlias = MasterKeys.getOrCreate(MasterKeys.AES256_GCM_SPEC)
        val encryptedSharedPreferences = EncryptedSharedPreferences.create(
            "wasl_prefs",
            masterKeyAlias,
            this,
            EncryptedSharedPreferences.PrefKeyEncryptionScheme.AES256_SIV,
            EncryptedSharedPreferences.PrefValueEncryptionScheme.AES256_GCM
        )
        _preferencesManager = PreferencesManager(encryptedSharedPreferences)

        // Initialize simulation manager
        _simulationManager = SimulationManager(this)

        // Start daemon service if not in simulation mode
        if (!isSimulationMode) {
            startForegroundService(DaemonService.getStartIntent(this))
        }
    }

    val preferencesManager: PreferencesManager
        get() = _preferencesManager!!

    val ipcClient: IpcClient
        get() {
            if (_ipcClient == null) {
                _ipcClient = IpcClient(this)
            }
            return _ipcClient!!
        }

    val simulationManager: SimulationManager
        get() = _simulationManager!!

    val isSimulationMode: Boolean
        get() = BuildConfig.WASL_SIMULATION || simulationManager.isSimulationEnabled
}