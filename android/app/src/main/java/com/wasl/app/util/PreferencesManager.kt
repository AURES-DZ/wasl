package com.wasl.app.util

import android.content.SharedPreferences
import androidx.security.crypto.EncryptedSharedPreferences
import com.google.gson.Gson
import com.google.gson.reflect.TypeToken
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch

class PreferencesManager(private val prefs: SharedPreferences) {

    private val gson = Gson()
    private val scope = CoroutineScope(Dispatchers.IO)

    // Identity keys
    companion object {
        const val KEY_IDENTITY_PRIVATE = "identity_private_key"
        const val KEY_IDENTITY_PUBLIC = "identity_public_key"
        const val KEY_IDENTITY_FINGERPRINT = "identity_fingerprint"
        const val KEY_TRUST_LEVEL = "trust_level"
        const val KEY_PAIRED_PEERS = "paired_peers"
        const val KEY_TRANSPORT_CANDIDATE_ORDER = "transport_candidate_order"
        const val KEY_CERT_PIN = "cert_pin_sha256"
        const val KEY_RELAY_ENABLED = "relay_enabled"
        const val KEY_DISCOVERY_MDNS = "discovery_mdns"
        const val KEY_DISCOVERY_WIFI_DIRECT = "discovery_wifi_direct"
        const val KEY_ADVERTISE_INTERVAL = "advertise_interval_seconds"
        const val KEY_TELEMETRY_ENABLED = "telemetry_enabled"
        const val KEY_TELEMETRY_GATEWAY_URL = "telemetry_gateway_url"
        const val KEY_TELEMETRY_BATCH_FLUSH = "telemetry_batch_flush"
        const val KEY_SYNC_CHECKPOINT_INTERVAL = "sync_checkpoint_interval"
        const val KEY_MANIFEST_DB_PATH = "manifest_db_path"
        const val KEY_LOG_LEVEL = "log_level"
        const val KEY_SIMULATION_ENABLED = "simulation_enabled"
    }

    // Identity
    fun saveIdentity(privateKey: String, publicKey: String, fingerprint: String) {
        prefs.edit()
            .putString(KEY_IDENTITY_PRIVATE, privateKey)
            .putString(KEY_IDENTITY_PUBLIC, publicKey)
            .putString(KEY_IDENTITY_FINGERPRINT, fingerprint)
            .apply()
    }

    fun getPrivateKey(): String? = prefs.getString(KEY_IDENTITY_PRIVATE, null)
    fun getPublicKey(): String? = prefs.getString(KEY_IDENTITY_PUBLIC, null)
    fun getFingerprint(): String? = prefs.getString(KEY_IDENTITY_FINGERPRINT, null)
    fun hasIdentity(): Boolean = prefs.contains(KEY_IDENTITY_PRIVATE)

    fun clearIdentity() {
        prefs.edit()
            .remove(KEY_IDENTITY_PRIVATE)
            .remove(KEY_IDENTITY_PUBLIC)
            .remove(KEY_IDENTITY_FINGERPRINT)
            .apply()
    }

    // Trust level
    fun saveTrustLevel(level: Int) = prefs.edit().putInt(KEY_TRUST_LEVEL, level).apply()
    fun getTrustLevel(): Int = prefs.getInt(KEY_TRUST_LEVEL, 0)

    // Paired peers
    fun savePairedPeers(peers: List<PairedPeer>) {
        val json = gson.toJson(peers)
        prefs.edit().putString(KEY_PAIRED_PEERS, json).apply()
    }

    fun getPairedPeers(): List<PairedPeer> {
        val json = prefs.getString(KEY_PAIRED_PEERS, "[]") ?: "[]"
        return try {
            gson.fromJson(json, object : TypeToken<List<PairedPeer>>() {}.type)
        } catch (e: Exception) {
            emptyList()
        }
    }

    // Transport candidate order
    fun saveTransportCandidateOrder(order: List<String>) {
        val json = gson.toJson(order)
        prefs.edit().putString(KEY_TRANSPORT_CANDIDATE_ORDER, json).apply()
    }

    fun getTransportCandidateOrder(): List<String> {
        val json = prefs.getString(KEY_TRANSPORT_CANDIDATE_ORDER, null)
        return if (json != null) {
            try {
                gson.fromJson(json, object : TypeToken<List<String>>() {}.type)
            } catch (e: Exception) {
                defaultTransportOrder()
            }
        } else {
            defaultTransportOrder()
        }
    }

    private fun defaultTransportOrder() = listOf("mdns", "lan", "wifi_direct", "nearby", "bluetooth")

    // Cert pin
    fun saveCertPin(pin: String?) = prefs.edit().putString(KEY_CERT_PIN, pin).apply()
    fun getCertPin(): String? = prefs.getString(KEY_CERT_PIN, null)

    // Relay
    fun saveRelayEnabled(enabled: Boolean) = prefs.edit().putBoolean(KEY_RELAY_ENABLED, enabled).apply()
    fun isRelayEnabled(): Boolean = prefs.getBoolean(KEY_RELAY_ENABLED, false)

    // Discovery
    fun saveDiscoveryMdns(enabled: Boolean) = prefs.edit().putBoolean(KEY_DISCOVERY_MDNS, enabled).apply()
    fun isDiscoveryMdnsEnabled(): Boolean = prefs.getBoolean(KEY_DISCOVERY_MDNS, true)

    fun saveDiscoveryWifiDirect(enabled: Boolean) = prefs.edit().putBoolean(KEY_DISCOVERY_WIFI_DIRECT, enabled).apply()
    fun isDiscoveryWifiDirectEnabled(): Boolean = prefs.getBoolean(KEY_DISCOVERY_WIFI_DIRECT, true)

    // Advertise interval
    fun saveAdvertiseInterval(seconds: Int) = prefs.edit().putInt(KEY_ADVERTISE_INTERVAL, seconds).apply()
    fun getAdvertiseInterval(): Int = prefs.getInt(KEY_ADVERTISE_INTERVAL, 10)

    // Telemetry
    fun saveTelemetryEnabled(enabled: Boolean) = prefs.edit().putBoolean(KEY_TELEMETRY_ENABLED, enabled).apply()
    fun isTelemetryEnabled(): Boolean = prefs.getBoolean(KEY_TELEMETRY_ENABLED, false)

    fun saveTelemetryGatewayUrl(url: String?) = prefs.edit().putString(KEY_TELEMETRY_GATEWAY_URL, url).apply()
    fun getTelemetryGatewayUrl(): String? = prefs.getString(KEY_TELEMETRY_GATEWAY_URL, null)

    fun saveTelemetryBatchFlush(enabled: Boolean) = prefs.edit().putBoolean(KEY_TELEMETRY_BATCH_FLUSH, enabled).apply()
    fun isTelemetryBatchFlushEnabled(): Boolean = prefs.getBoolean(KEY_TELEMETRY_BATCH_FLUSH, true)

    // Sync
    fun saveSyncCheckpointInterval(seconds: Int) = prefs.edit().putInt(KEY_SYNC_CHECKPOINT_INTERVAL, seconds).apply()
    fun getSyncCheckpointInterval(): Int = prefs.getInt(KEY_SYNC_CHECKPOINT_INTERVAL, 30)

    // Manifest DB
    fun saveManifestDbPath(path: String?) = prefs.edit().putString(KEY_MANIFEST_DB_PATH, path).apply()
    fun getManifestDbPath(): String? = prefs.getString(KEY_MANIFEST_DB_PATH, null)

    // Log level
    fun saveLogLevel(level: String) = prefs.edit().putString(KEY_LOG_LEVEL, level).apply()
    fun getLogLevel(): String = prefs.getString(KEY_LOG_LEVEL, "INFO") ?: "INFO"

    // Simulation
    fun saveSimulationEnabled(enabled: Boolean) = prefs.edit().putBoolean(KEY_SIMULATION_ENABLED, enabled).apply()
    fun isSimulationEnabled(): Boolean = prefs.getBoolean(KEY_SIMULATION_ENABLED, false)

    // Async versions
    fun saveIdentityAsync(privateKey: String, publicKey: String, fingerprint: String) {
        scope.launch {
            saveIdentity(privateKey, publicKey, fingerprint)
        }
    }

    fun savePairedPeersAsync(peers: List<PairedPeer>) {
        scope.launch {
            savePairedPeers(peers)
        }
    }
}

data class PairedPeer(
    val peerId: String,
    val name: String,
    val publicKey: String,
    val fingerprint: String,
    val trustLevel: Int,
    val pairedAt: Long,
    val lastSeen: Long,
    val transports: List<String>
)