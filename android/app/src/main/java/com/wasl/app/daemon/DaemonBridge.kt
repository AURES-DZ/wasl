package com.wasl.app.daemon

import android.util.Log

/**
 * JNI bridge for WASL native daemon.
 * This provides the interface for calling native daemon functions from Kotlin.
 * The actual native implementation is in daemon_bridge.cpp.
 */
class DaemonBridge {

    companion object {
        private const val TAG = "WaslDaemonBridge"
        private var isLoaded = false

        init {
            try {
                System.loadLibrary("wasl_daemon")
                isLoaded = true
                Log.i(TAG, "Native library loaded successfully")
            } catch (e: UnsatisfiedLinkError) {
                Log.w(TAG, "Native library not available: ${e.message}")
                isLoaded = false
            }
        }

        fun isAvailable(): Boolean = isLoaded

        // Daemon lifecycle
        @JvmStatic
        external fun nativeStart(configJson: String): Boolean

        @JvmStatic
        external fun nativeStop(): Boolean

        @JvmStatic
        external fun nativeGetStatus(): String

        // Identity
        @JvmStatic
        external fun nativeGetIdentity(): String

        @JvmStatic
        external fun nativeRegenerateIdentity(): String

        @JvmStatic
        external fun nativeExportQrCode(): String

        @JvmStatic
        external fun nativeImportQrCode(qrData: String): Boolean

        // Peers
        @JvmStatic
        external fun nativeGetPeers(format: String, includeOffline: Boolean): String

        @JvmStatic
        external fun nativePairPeer(peerId: String, fingerprint: String, trustLevel: Int): Boolean

        @JvmStatic
        external fun nativeUnpairPeer(peerId: String): Boolean

        // Transfers
        @JvmStatic
        external fun nativeStartTransfer(peerId: String, filesJson: String, priority: Int): String

        @JvmStatic
        external fun nativeCancelTransfer(transferId: String): Boolean

        @JvmStatic
        external fun nativeGetTransfers(status: String?, limit: Int): String

        // Sync
        @JvmStatic
        external fun nativeCreateSyncPair(name: String, sourcePath: String, destinationPeerId: String, policy: String, checkpointInterval: Int): String

        @JvmStatic
        external fun nativeStartSync(pairId: String): Boolean

        @JvmStatic
        external fun nativePauseSync(pairId: String): Boolean

        @JvmStatic
        external fun nativeResumeSync(pairId: String): Boolean

        @JvmStatic
        external fun nativeDeleteSyncPair(pairId: String): Boolean

        @JvmStatic
        external fun nativeGetSyncPairs(): String

        @JvmStatic
        external fun nativeGetSyncStatus(pairId: String): String

        // Quick
        @JvmStatic
        external fun nativeSendQuick(peerId: String, content: String, type: String): Boolean

        // Settings
        @JvmStatic
        external fun nativeGetSettings(): String

        @JvmStatic
        external fun nativeUpdateSettings(settingsJson: String): Boolean

        // Telemetry
        @JvmStatic
        external fun nativeGetTelemetryStatus(): String

        // Logs
        @JvmStatic
        external fun nativeGetLogs(lines: Int, level: String?): String

        // Version
        @JvmStatic
        external fun nativeGetVersion(): String
    }

    // Kotlin wrapper methods that handle JSON serialization
    fun start(config: DaemonConfig): Boolean {
        return try {
            nativeStart(config.toJson())
        } catch (e: Exception) {
            Log.e(TAG, "Failed to start daemon", e)
            false
        }
    }

    fun stop(): Boolean {
        return try {
            nativeStop()
        } catch (e: Exception) {
            Log.e(TAG, "Failed to stop daemon", e)
            false
        }
    }

    fun getStatus(): DaemonStatus? {
        return try {
            val json = nativeGetStatus()
            DaemonStatus.fromJson(json)
        } catch (e: Exception) {
            Log.e(TAG, "Failed to get status", e)
            null
        }
    }

    fun getIdentity(): IdentityInfo? {
        return try {
            val json = nativeGetIdentity()
            IdentityInfo.fromJson(json)
        } catch (e: Exception) {
            Log.e(TAG, "Failed to get identity", e)
            null
        }
    }

    fun regenerateIdentity(): IdentityInfo? {
        return try {
            val json = nativeRegenerateIdentity()
            IdentityInfo.fromJson(json)
        } catch (e: Exception) {
            Log.e(TAG, "Failed to regenerate identity", e)
            null
        }
    }

    fun exportQrCode(): String? {
        return try {
            nativeExportQrCode()
        } catch (e: Exception) {
            Log.e(TAG, "Failed to export QR code", e)
            null
        }
    }

    fun importQrCode(qrData: String): Boolean {
        return try {
            nativeImportQrCode(qrData)
        } catch (e: Exception) {
            Log.e(TAG, "Failed to import QR code", e)
            false
        }
    }

    fun getPeers(format: String = "table", includeOffline: Boolean = false): List<PeerInfo> {
        return try {
            val json = nativeGetPeers(format, includeOffline)
            PeerInfo.listFromJson(json)
        } catch (e: Exception) {
            Log.e(TAG, "Failed to get peers", e)
            emptyList()
        }
    }

    fun pairPeer(peerId: String, fingerprint: String, trustLevel: Int = 1): Boolean {
        return try {
            nativePairPeer(peerId, fingerprint, trustLevel)
        } catch (e: Exception) {
            Log.e(TAG, "Failed to pair peer", e)
            false
        }
    }

    fun unpairPeer(peerId: String): Boolean {
        return try {
            nativeUnpairPeer(peerId)
        } catch (e: Exception) {
            Log.e(TAG, "Failed to unpair peer", e)
            false
        }
    }

    fun startTransfer(peerId: String, files: List<TransferFile>, priority: Int = 0): String? {
        return try {
            val json = com.google.gson.Gson().toJson(files.map { it.toJsonMap() })
            nativeStartTransfer(peerId, json, priority)
        } catch (e: Exception) {
            Log.e(TAG, "Failed to start transfer", e)
            null
        }
    }

    fun cancelTransfer(transferId: String): Boolean {
        return try {
            nativeCancelTransfer(transferId)
        } catch (e: Exception) {
            Log.e(TAG, "Failed to cancel transfer", e)
            false
        }
    }

    fun getTransfers(status: String? = null, limit: Int = 50): List<TransferInfo> {
        return try {
            val json = nativeGetTransfers(status, limit)
            TransferInfo.listFromJson(json)
        } catch (e: Exception) {
            Log.e(TAG, "Failed to get transfers", e)
            emptyList()
        }
    }

    fun createSyncPair(name: String, sourcePath: String, destinationPeerId: String, policy: String = "keep_both", checkpointInterval: Int = 30): String? {
        return try {
            nativeCreateSyncPair(name, sourcePath, destinationPeerId, policy, checkpointInterval)
        } catch (e: Exception) {
            Log.e(TAG, "Failed to create sync pair", e)
            null
        }
    }

    fun startSync(pairId: String): Boolean {
        return try {
            nativeStartSync(pairId)
        } catch (e: Exception) {
            Log.e(TAG, "Failed to start sync", e)
            false
        }
    }

    fun pauseSync(pairId: String): Boolean {
        return try {
            nativePauseSync(pairId)
        } catch (e: Exception) {
            Log.e(TAG, "Failed to pause sync", e)
            false
        }
    }

    fun resumeSync(pairId: String): Boolean {
        return try {
            nativeResumeSync(pairId)
        } catch (e: Exception) {
            Log.e(TAG, "Failed to resume sync", e)
            false
        }
    }

    fun deleteSyncPair(pairId: String): Boolean {
        return try {
            nativeDeleteSyncPair(pairId)
        } catch (e: Exception) {
            Log.e(TAG, "Failed to delete sync pair", e)
            false
        }
    }

    fun getSyncPairs(): List<SyncPairInfo> {
        return try {
            val json = nativeGetSyncPairs()
            SyncPairInfo.listFromJson(json)
        } catch (e: Exception) {
            Log.e(TAG, "Failed to get sync pairs", e)
            emptyList()
        }
    }

    fun getSyncStatus(pairId: String): SyncPairInfo? {
        return try {
            val json = nativeGetSyncStatus(pairId)
            SyncPairInfo.fromJson(json)
        } catch (e: Exception) {
            Log.e(TAG, "Failed to get sync status", e)
            null
        }
    }

    fun sendQuick(peerId: String, content: String, type: String): Boolean {
        return try {
            nativeSendQuick(peerId, content, type)
        } catch (e: Exception) {
            Log.e(TAG, "Failed to send quick", e)
            false
        }
    }

    fun getSettings(): SettingsInfo? {
        return try {
            val json = nativeGetSettings()
            SettingsInfo.fromJson(json)
        } catch (e: Exception) {
            Log.e(TAG, "Failed to get settings", e)
            null
        }
    }

    fun updateSettings(settings: SettingsUpdate): Boolean {
        return try {
            nativeUpdateSettings(settings.toJson())
        } catch (e: Exception) {
            Log.e(TAG, "Failed to update settings", e)
            false
        }
    }

    fun getTelemetryStatus(): TelemetryStatus? {
        return try {
            val json = nativeGetTelemetryStatus()
            TelemetryStatus.fromJson(json)
        } catch (e: Exception) {
            Log.e(TAG, "Failed to get telemetry status", e)
            null
        }
    }

    fun getLogs(lines: Int = 100, level: String? = null): List<LogEntry> {
        return try {
            val json = nativeGetLogs(lines, level)
            LogEntry.listFromJson(json)
        } catch (e: Exception) {
            Log.e(TAG, "Failed to get logs", e)
            emptyList()
        }
    }

    fun getVersion(): VersionInfo? {
        return try {
            val json = nativeGetVersion()
            VersionInfo.fromJson(json)
        } catch (e: Exception) {
            Log.e(TAG, "Failed to get version", e)
            null
        }
    }

    // Data classes matching the native side
    data class DaemonConfig(
        val dataDir: String,
        val identityDir: String,
        val certPin: String?,
        val relayEnabled: Boolean,
        val candidateOrder: List<String>,
        val discoveryMdns: Boolean,
        val discoveryWifiDirect: Boolean,
        val advertiseIntervalSeconds: Int,
        val telemetryEnabled: Boolean,
        val telemetryGatewayUrl: String?,
        val logLevel: String
    ) {
        fun toJson(): String = com.google.gson.Gson().toJson(this)
    }

    data class DaemonStatus(
        val version: String,
        val uptimeSeconds: Long,
        val identityFingerprint: String,
        val isPaired: Boolean,
        val pairedPeerCount: Int,
        val activeTransfers: Int,
        val queuedTransfers: Int,
        val activeSyncPairs: Int
    ) {
        companion object {
            fun fromJson(json: String): DaemonStatus = com.google.gson.Gson().fromJson(json, DaemonStatus::class.java)
        }
    }

    data class IdentityInfo(
        val fingerprint: String,
        val publicKey: String,
        val qrCodeData: String
    ) {
        companion object {
            fun fromJson(json: String): IdentityInfo = com.google.gson.Gson().fromJson(json, IdentityInfo::class.java)
        }
    }

    data class PeerInfo(
        val peerId: String,
        val name: String,
        val fingerprint: String,
        val transports: List<String>,
        val capabilities: List<String>,
        val trustLevel: Int,
        val lastSeen: Long,
        val isOnline: Boolean,
        val isPaired: Boolean,
        val pairedAt: Long?
    ) {
        companion object {
            fun listFromJson(json: String): List<PeerInfo> = com.google.gson.Gson().fromJson(json, object : com.google.gson.reflect.TypeToken<List<PeerInfo>>() {}.type)
        }
    }

    data class TransferFile(
        val path: String,
        val name: String,
        val size: Long
    ) {
        fun toJsonMap() = mapOf(
            "path" to path,
            "name" to name,
            "size" to size
        )
    }

    data class TransferInfo(
        val transferId: String,
        val peerId: String,
        val peerName: String,
        val files: List<TransferFileInfo>,
        val totalBytes: Long,
        val transferredBytes: Long,
        val status: String,
        val direction: String,
        val startedAt: Long,
        val updatedAt: Long,
        val completedAt: Long?,
        val error: String?
    ) {
        companion object {
            fun listFromJson(json: String): List<TransferInfo> = com.google.gson.Gson().fromJson(json, object : com.google.gson.reflect.TypeToken<List<TransferInfo>>() {}.type)
        }
    }

    data class TransferFileInfo(
        val name: String,
        val size: Long,
        val transferred: Long,
        val status: String,
        val error: String?
    )

    data class SyncPairInfo(
        val pairId: String,
        val name: String,
        val sourcePath: String,
        val destinationPeerId: String,
        val destinationPeerName: String,
        val policy: String,
        val checkpointInterval: Int,
        val status: String,
        val lastRun: Long?,
        val nextRun: Long?,
        val stats: SyncStats?
    ) {
        companion object {
            fun listFromJson(json: String): List<SyncPairInfo> = com.google.gson.Gson().fromJson(json, object : com.google.gson.reflect.TypeToken<List<SyncPairInfo>>() {}.type)
            fun fromJson(json: String): SyncPairInfo = com.google.gson.Gson().fromJson(json, SyncPairInfo::class.java)
        }
    }

    data class SyncStats(
        val filesTotal: Int,
        val filesSynced: Int,
        val bytesTotal: Long,
        val bytesSynced: Long,
        val conflicts: Int,
        val errors: Int,
        val lastCheckpoint: Long?
    )

    data class SettingsInfo(
        val transportCandidateOrder: List<String>,
        val certPin: String?,
        val relayEnabled: Boolean,
        val discoveryMdns: Boolean,
        val discoveryWifiDirect: Boolean,
        val advertiseInterval: Int,
        val telemetryEnabled: Boolean,
        val telemetryGatewayUrl: String?,
        val telemetryBatchFlush: Boolean,
        val syncCheckpointInterval: Int,
        val logLevel: String
    ) {
        companion object {
            fun fromJson(json: String): SettingsInfo = com.google.gson.Gson().fromJson(json, SettingsInfo::class.java)
        }
    }

    data class SettingsUpdate(
        val transportCandidateOrder: List<String>? = null,
        val certPin: String? = null,
        val relayEnabled: Boolean? = null,
        val discoveryMdns: Boolean? = null,
        val discoveryWifiDirect: Boolean? = null,
        val advertiseInterval: Int? = null,
        val telemetryEnabled: Boolean? = null,
        val telemetryGatewayUrl: String? = null,
        val telemetryBatchFlush: Boolean? = null,
        val syncCheckpointInterval: Int? = null,
        val logLevel: String? = null
    ) {
        fun toJson(): String = com.google.gson.Gson().toJson(this)
    }

    data class TelemetryStatus(
        val enabled: Boolean,
        val zeroCloudMode: Boolean,
        val gatewayUrl: String?,
        val pendingReports: Int,
        val lastFlushAt: Long?,
        val nextFlushAt: Long?,
        val batchSize: Int,
        val maxBatchSize: Int
    ) {
        companion object {
            fun fromJson(json: String): TelemetryStatus = com.google.gson.Gson().fromJson(json, TelemetryStatus::class.java)
        }
    }

    data class LogEntry(
        val timestamp: Long,
        val level: String,
        val tag: String,
        val message: String
    ) {
        companion object {
            fun listFromJson(json: String): List<LogEntry> = com.google.gson.Gson().fromJson(json, object : com.google.gson.reflect.TypeToken<List<LogEntry>>() {}.type)
        }
    }

    data class VersionInfo(
        val appVersion: String,
        val daemonVersion: String,
        val protocolVersion: String,
        val buildType: String
    ) {
        companion object {
            fun fromJson(json: String): VersionInfo = com.google.gson.Gson().fromJson(json, VersionInfo::class.java)
        }
    }
}