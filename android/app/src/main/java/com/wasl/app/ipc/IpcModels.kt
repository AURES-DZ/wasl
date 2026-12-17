package com.wasl.app.ipc

import kotlinx.serialization.Serializable

@Serializable
sealed class IpcRequest {
    @Serializable
    data class Ping(val nonce: String) : IpcRequest()

    @Serializable
    data class GetStatus() : IpcRequest()

    @Serializable
    data class GetPeers(
        val format: String = "table",
        val includeOffline: Boolean = false
    ) : IpcRequest()

    @Serializable
    data class PairPeer(
        val peerId: String,
        val fingerprint: String,
        val trustLevel: Int = 1
    ) : IpcRequest()

    @Serializable
    data class UnpairPeer(val peerId: String) : IpcRequest()

    @Serializable
    data class StartTransfer(
        val peerId: String,
        val files: List<TransferFile>,
        val priority: Int = 0
    ) : IpcRequest()

    @Serializable
    data class TransferFile(
        val path: String,
        val name: String,
        val size: Long
    )

    @Serializable
    data class CancelTransfer(val transferId: String) : IpcRequest()

    @Serializable
    data class GetTransfers(
        val status: String? = null,
        val limit: Int = 50
    ) : IpcRequest()

    @Serializable
    data class CreateSyncPair(
        val name: String,
        val sourcePath: String,
        val destinationPeerId: String,
        val policy: String = "keep_both",
        val checkpointInterval: Int = 30
    ) : IpcRequest()

    @Serializable
    data class StartSync(val pairId: String) : IpcRequest()

    @Serializable
    data class PauseSync(val pairId: String) : IpcRequest()

    @Serializable
    data class ResumeSync(val pairId: String) : IpcRequest()

    @Serializable
    data class DeleteSyncPair(val pairId: String) : IpcRequest()

    @Serializable
    data class GetSyncPairs() : IpcRequest()

    @Serializable
    data class GetSyncStatus(val pairId: String) : IpcRequest()

    @Serializable
    data class SendQuick(
        val peerId: String,
        val content: String,
        val type: String // "text" | "link" | "json"
    ) : IpcRequest()

    @Serializable
    data class GetIdentity() : IpcRequest()

    @Serializable
    data class RegenerateIdentity() : IpcRequest()

    @Serializable
    data class ExportQrCode() : IpcRequest()

    @Serializable
    data class ImportQrCode(val qrData: String) : IpcRequest()

    @Serializable
    data class GetSettings() : IpcRequest()

    @Serializable
    data class UpdateSettings(val settings: SettingsUpdate) : IpcRequest()

    @Serializable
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
    )

    @Serializable
    data class GetLogs(val lines: Int = 100, val level: String? = null) : IpcRequest()

    @Serializable
    data class Shutdown() : IpcRequest()

    @Serializable
    data class GetVersion() : IpcRequest()

    @Serializable
    data class GetTelemetryStatus() : IpcRequest()
}

@Serializable
sealed class IpcResponse {
    @Serializable
    data class Ok(
        val requestId: String,
        val data: String? // JSON payload
    ) : IpcResponse()

    @Serializable
    data class Error(
        val requestId: String,
        val code: String,
        val message: String
    ) : IpcResponse()

    @Serializable
    data class Event(
        val eventType: String,
        val data: String // JSON payload
    ) : IpcResponse()
}

@Serializable
data class DaemonStatus(
    val version: String,
    val uptimeSeconds: Long,
    val identityFingerprint: String,
    val isPaired: Boolean,
    val pairedPeerCount: Int,
    val activeTransfers: Int,
    val queuedTransfers: Int,
    val activeSyncPairs: Int,
    val discoveryStatus: DiscoveryStatus,
    val transportStatus: TransportStatus,
    val telemetryStatus: TelemetryStatus,
    val storageStatus: StorageStatus
)

@Serializable
data class DiscoveryStatus(
    val isAdvertising: Boolean,
    val isDiscovering: Boolean,
    val discoveredPeerCount: Int,
    val mdnsEnabled: Boolean,
    val wifiDirectEnabled: Boolean,
    val nearbyEnabled: Boolean,
    val bluetoothEnabled: Boolean
)

@Serializable
data class TransportStatus(
    val activeConnections: Int,
    val candidateOrder: List<String>,
    val certPinConfigured: Boolean,
    val relayEnabled: Boolean
)

@Serializable
data class TelemetryStatus(
    val enabled: Boolean,
    val gatewayUrl: String?,
    val pendingReports: Int,
    val lastFlush: Long?,
    val zeroCloudMode: Boolean
)

@Serializable
data class StorageStatus(
    val manifestDbPath: String,
    val dbSizeBytes: Long,
    val freeSpaceBytes: Long,
    val totalSpaceBytes: Long
)

@Serializable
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
)

@Serializable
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
)

@Serializable
data class TransferFileInfo(
    val name: String,
    val size: Long,
    val transferred: Long,
    val status: String,
    val error: String?
)

@Serializable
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
)

@Serializable
data class SyncStats(
    val filesTotal: Int,
    val filesSynced: Int,
    val bytesTotal: Long,
    val bytesSynced: Long,
    val conflicts: Int,
    val errors: Int,
    val lastCheckpoint: Long?
)

@Serializable
data class IdentityInfo(
    val fingerprint: String,
    val publicKey: String,
    val qrCodeData: String
)

@Serializable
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
)

@Serializable
data class LogEntry(
    val timestamp: Long,
    val level: String,
    val tag: String,
    val message: String
)

@Serializable
data class VersionInfo(
    val appVersion: String,
    val daemonVersion: String,
    val protocolVersion: String,
    val buildType: String
)

@Serializable
data class TelemetryStatus(
    val enabled: Boolean,
    val zeroCloudMode: Boolean,
    val gatewayUrl: String?,
    val pendingReports: Int,
    val lastFlushAt: Long?,
    val nextFlushAt: Long?,
    val batchSize: Int,
    val maxBatchSize: Int
)

@Serializable
data class QuickReceiveInfo(
    val content: String,
    val type: String,
    val fromPeerId: String,
    val fromPeerName: String,
    val receivedAt: Long
)