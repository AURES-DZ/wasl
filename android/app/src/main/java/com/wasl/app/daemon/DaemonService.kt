package com.wasl.app.daemon

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import android.os.Message
import android.os.Messenger
import android.os.RemoteException
import android.util.Log
import androidx.core.app.NotificationCompat
import com.wasl.app.R
import com.wasl.app.ipc.IpcModels
import com.wasl.app.ipc.IpcRequest
import com.wasl.app.ipc.IpcResponse
import com.wasl.app.util.SimulationManager
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.launch
import kotlinx.serialization.decodeFromString
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.atomic.AtomicLong

class DaemonService : Service() {

    companion object {
        const val MSG_REQUEST = 1
        const val MSG_EVENT = 2
        const val CHANNEL_ID_DAEMON = "wasl_daemon"
        const val CHANNEL_ID_TRANSFERS = "wasl_transfers"
        const val NOTIFICATION_ID = 1001

        fun getStartIntent(context: Context): Intent {
            return Intent(context, DaemonService::class.java).apply {
                action = "START_DAEMON"
            }
        }
    }

    private val TAG = "WaslDaemonService"
    private val json = Json { ignoreUnknownKeys = true }

    private var messenger: Messenger? = null
    private val requestHandler = RequestHandler(Looper.getMainLooper())
    private val scope = CoroutineScope(Dispatchers.IO)

    // Simulation manager
    private var simulationManager: SimulationManager? = null
    private var isSimulationMode = false

    // State
    private val startTime = System.currentTimeMillis()
    private val identityFingerprint = "sha256:sim_fingerprint_${System.currentTimeMillis()}"
    private val pairedPeers = ConcurrentHashMap<String, IpcModels.PeerInfo>()
    private val activeTransfers = ConcurrentHashMap<String, IpcModels.TransferInfo>()
    private val syncPairs = ConcurrentHashMap<String, IpcModels.SyncPairInfo>()
    private var discoveryStatus = IpcModels.DiscoveryStatus(
        isAdvertising = true,
        isDiscovering = true,
        discoveredPeerCount = 0,
        mdnsEnabled = true,
        wifiDirectEnabled = true,
        nearbyEnabled = true,
        bluetoothEnabled = true
    )
    private var transportStatus = IpcModels.TransportStatus(
        activeConnections = 0,
        candidateOrder = listOf("mdns", "lan", "wifi_direct", "nearby", "bluetooth"),
        certPinConfigured = false,
        relayEnabled = false
    )
    private var telemetryStatus = IpcModels.TelemetryStatus(
        enabled = false,
        zeroCloudMode = true,
        gatewayUrl = null,
        pendingReports = 0,
        lastFlushAt = null,
        nextFlushAt = null,
        batchSize = 0,
        maxBatchSize = 100
    )

    override fun onCreate() {
        super.onCreate()
        createNotificationChannels()
        simulationManager = SimulationManager(this)
        isSimulationMode = BuildConfig.WASL_SIMULATION || simulationManager.isSimulationEnabled

        if (isSimulationMode) {
            initializeSimulation()
        } else {
            initializeRealDaemon()
        }

        startForeground()
    }

    private fun createNotificationChannels() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val manager = getSystemService(NotificationManager::class.java)
            manager.createNotificationChannel(NotificationChannel(
                CHANNEL_ID_DAEMON,
                getString(R.string.notification_channel_daemon),
                NotificationManager.IMPORTANCE_LOW
            ))
            manager.createNotificationChannel(NotificationChannel(
                CHANNEL_ID_TRANSFERS,
                getString(R.string.notification_channel_transfers),
                NotificationManager.IMPORTANCE_DEFAULT
            ))
        }
    }

    private fun initializeSimulation() {
        Log.i(TAG, "Initializing SIMULATION mode")

        // Load synthetic peers
        val syntheticPeers = simulationManager!!.getSyntheticPeers()
        discoveryStatus = discoveryStatus.copy(discoveredPeerCount = syntheticPeers.size)

        syntheticPeers.forEach { peer ->
            val peerInfo = IpcModels.PeerInfo(
                peerId = peer.peerId,
                name = peer.name,
                fingerprint = peer.fingerprint,
                transports = peer.transports,
                capabilities = peer.capabilities,
                trustLevel = peer.trustLevel,
                lastSeen = peer.lastSeen,
                isOnline = peer.isOnline,
                isPaired = false,
                pairedAt = null
            )
            pairedPeers[peer.peerId] = peerInfo
        }

        // Start simulation event loop
        scope.launch {
            simulationManager!!.events.collect { event ->
                handleSimulationEvent(event)
            }
        }

        // Periodic peer updates
        scope.launch {
            while (true) {
                kotlinx.coroutines.delay(5000)
                updateSimulationPeers()
            }
        }
    }

    private fun initializeRealDaemon() {
        Log.i(TAG, "Initializing REAL daemon mode")
        // TODO: Connect to actual WASL daemon via JNI/IPC
        // For now, this is a placeholder
    }

    private fun handleSimulationEvent(event: SimulationManager.SimulationEvent) {
        when (event) {
            is SimulationManager.SimulationEvent.PeerDiscovered -> {
                val peerInfo = IpcModels.PeerInfo(
                    peerId = event.peer.peerId,
                    name = event.peer.name,
                    fingerprint = event.peer.fingerprint,
                    transports = event.peer.transports,
                    capabilities = event.peer.capabilities,
                    trustLevel = event.peer.trustLevel,
                    lastSeen = System.currentTimeMillis(),
                    isOnline = true,
                    isPaired = false,
                    pairedAt = null
                )
                pairedPeers[event.peer.peerId] = peerInfo
                discoveryStatus = discoveryStatus.copy(discoveredPeerCount = pairedPeers.size)
                emitEvent("peer_discovered", json.encodeToString(peerInfo))
            }
            is SimulationManager.SimulationEvent.PeerLost -> {
                pairedPeers.remove(event.peerId)
                discoveryStatus = discoveryStatus.copy(discoveredPeerCount = pairedPeers.size)
                emitEvent("peer_lost", json.encodeToString(mapOf("peerId" to event.peerId)))
            }
            is SimulationManager.SimulationEvent.TransferStarted -> {
                activeTransfers[event.transfer.transferId] = IpcModels.TransferInfo(
                    transferId = event.transfer.transferId,
                    peerId = event.transfer.peerId,
                    peerName = event.transfer.peerName,
                    files = listOf(IpcModels.TransferFileInfo(
                        name = event.transfer.fileName,
                        size = event.transfer.fileSize,
                        transferred = 0,
                        status = "in_progress",
                        error = null
                    )),
                    totalBytes = event.transfer.fileSize,
                    transferredBytes = 0,
                    status = "in_progress",
                    direction = event.transfer.direction,
                    startedAt = event.transfer.startedAt,
                    updatedAt = System.currentTimeMillis(),
                    completedAt = null,
                    error = null
                )
                emitEvent("transfer_started", json.encodeToString(activeTransfers[event.transfer.transferId]!!))
                showTransferNotification(event.transfer)
            }
            is SimulationManager.SimulationEvent.TransferProgress -> {
                activeTransfers[event.transferId]?.let { transfer ->
                    val updated = transfer.copy(
                        transferredBytes = (transfer.totalBytes * event.progress).toLong(),
                        updatedAt = System.currentTimeMillis()
                    )
                    activeTransfers[event.transferId] = updated
                    emitEvent("transfer_progress", json.encodeToString(updated))
                    updateTransferNotification(updated)
                }
            }
            is SimulationManager.SimulationEvent.TransferCompleted -> {
                activeTransfers[event.transferId]?.let { transfer ->
                    val updated = transfer.copy(
                        status = if (event.success) "completed" else "failed",
                        transferredBytes = if (event.success) transfer.totalBytes else transfer.transferredBytes,
                        completedAt = System.currentTimeMillis(),
                        error = if (event.success) null else event.message
                    )
                    activeTransfers[event.transferId] = updated
                    emitEvent("transfer_completed", json.encodeToString(updated))
                    updateTransferNotification(updated)
                }
            }
            is SimulationManager.SimulationEvent.SyncStarted -> {
                emitEvent("sync_started", json.encodeToString(mapOf("pairId" to event.pairId)))
            }
            is SimulationManager.SimulationEvent.SyncProgress -> {
                emitEvent("sync_progress", json.encodeToString(mapOf(
                    "pairId" to event.pairId,
                    "progress" to event.progress,
                    "filesProcessed" to event.filesProcessed
                )))
            }
            is SimulationManager.SimulationEvent.SyncCompleted -> {
                emitEvent("sync_completed", json.encodeToString(mapOf(
                    "pairId" to event.pairId,
                    "success" to event.success,
                    "stats" to json.encodeToString(event.stats)
                )))
            }
        }
    }

    private fun updateSimulationPeers() {
        val syntheticPeers = simulationManager!!.getSyntheticPeers()
        syntheticPeers.forEach { peer ->
            val existing = pairedPeers[peer.peerId]
            if (existing != null) {
                pairedPeers[peer.peerId] = existing.copy(
                    lastSeen = System.currentTimeMillis(),
                    isOnline = peer.isOnline
                )
            }
        }
    }

    private fun startForeground() {
        val intent = Intent(this, com.wasl.app.MainActivity::class.java)
        val pendingIntent = PendingIntent.getActivity(
            this, 0, intent, PendingIntent.FLAG_IMMUTABLE
        )

        val notification = NotificationCompat.Builder(this, CHANNEL_ID_DAEMON)
            .setContentTitle(getString(R.string.app_name))
            .setContentText(getString(R.string.notification_daemon_running))
            .setSmallIcon(R.mipmap.ic_launcher)
            .setContentIntent(pendingIntent)
            .setOngoing(true)
            .setCategory(NotificationCompat.CATEGORY_SERVICE)
            .build()

        startForeground(NOTIFICATION_ID, notification)
    }

    private fun showTransferNotification(transfer: SimulationManager.SimulatedTransfer) {
        val intent = Intent(this, com.wasl.app.MainActivity::class.java)
        val pendingIntent = PendingIntent.getActivity(
            this, 0, intent, PendingIntent.FLAG_IMMUTABLE
        )

        val notification = NotificationCompat.Builder(this, CHANNEL_ID_TRANSFERS)
            .setContentTitle(if (transfer.direction == "send") "Sending to ${transfer.peerName}" else "Receiving from ${transfer.peerName}")
            .setContentText(transfer.fileName)
            .setSmallIcon(R.mipmap.ic_launcher)
            .setContentIntent(pendingIntent)
            .setProgress(100, 0, true)
            .setCategory(NotificationCompat.CATEGORY_PROGRESS)
            .build()

        NotificationManager.from(this).notify(transfer.transferId.hashCode(), notification)
    }

    private fun updateTransferNotification(transfer: IpcModels.TransferInfo) {
        val progress = if (transfer.totalBytes > 0) {
            (transfer.transferredBytes * 100 / transfer.totalBytes).toInt()
        } else 0

        val notification = NotificationCompat.Builder(this, CHANNEL_ID_TRANSFERS)
            .setContentTitle(if (transfer.direction == "send") "Sending to ${transfer.peerName}" else "Receiving from ${transfer.peerName}")
            .setContentText("${transfer.files.firstOrNull()?.name ?: "Transfer"} - ${transfer.status}")
            .setSmallIcon(R.mipmap.ic_launcher)
            .setProgress(100, progress, transfer.status == "in_progress")
            .setCategory(NotificationCompat.CATEGORY_PROGRESS)
            .build()

        NotificationManager.from(this).notify(transfer.transferId.hashCode(), notification)

        if (transfer.status == "completed" || transfer.status == "failed") {
            NotificationManager.from(this).cancel(transfer.transferId.hashCode())
        }
    }

    private fun emitEvent(eventType: String, data: String) {
        // In a real implementation, this would send to all connected clients
        // For now, we just log
        Log.d(TAG, "Event: $eventType - $data")
    }

    override fun onBind(intent: Intent?): IBinder {
        messenger = Messenger(requestHandler)
        return messenger!!.binder
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        return START_STICKY
    }

    override fun onDestroy() {
        stopForeground(true)
        super.onDestroy()
    }

    inner class RequestHandler(looper: Looper) : Handler(looper) {
        override fun handleMessage(msg: Message) {
            val bundle = msg.data
            val requestId = bundle.getString("request_id") ?: return
            val requestType = bundle.getString("request_type") ?: return
            val payload = bundle.getString("payload") ?: "{}"
            val replyTo = msg.replyTo

            scope.launch {
                try {
                    val response = when (requestType) {
                        "Ping" -> handlePing(requestId, payload)
                        "GetStatus" -> handleGetStatus(requestId)
                        "GetPeers" -> handleGetPeers(requestId, payload)
                        "PairPeer" -> handlePairPeer(requestId, payload)
                        "UnpairPeer" -> handleUnpairPeer(requestId, payload)
                        "StartTransfer" -> handleStartTransfer(requestId, payload)
                        "CancelTransfer" -> handleCancelTransfer(requestId, payload)
                        "GetTransfers" -> handleGetTransfers(requestId, payload)
                        "CreateSyncPair" -> handleCreateSyncPair(requestId, payload)
                        "StartSync" -> handleStartSync(requestId, payload)
                        "PauseSync" -> handlePauseSync(requestId, payload)
                        "ResumeSync" -> handleResumeSync(requestId, payload)
                        "DeleteSyncPair" -> handleDeleteSyncPair(requestId, payload)
                        "GetSyncPairs" -> handleGetSyncPairs(requestId)
                        "GetSyncStatus" -> handleGetSyncStatus(requestId, payload)
                        "SendQuick" -> handleSendQuick(requestId, payload)
                        "GetIdentity" -> handleGetIdentity(requestId)
                        "RegenerateIdentity" -> handleRegenerateIdentity(requestId)
                        "ExportQrCode" -> handleExportQrCode(requestId)
                        "ImportQrCode" -> handleImportQrCode(requestId, payload)
                        "GetSettings" -> handleGetSettings(requestId)
                        "UpdateSettings" -> handleUpdateSettings(requestId, payload)
                        "GetLogs" -> handleGetLogs(requestId, payload)
                        "Shutdown" -> handleShutdown(requestId)
                        "GetVersion" -> handleGetVersion(requestId)
                        "GetTelemetryStatus" -> handleGetTelemetryStatus(requestId)
                        else -> IpcResponse.Error(requestId, "unknown_request", "Unknown request type: $requestType")
                    }
                    sendResponse(replyTo, requestId, response)
                } catch (e: Exception) {
                    Log.e(TAG, "Error handling request $requestType", e)
                    val error = IpcResponse.Error(requestId, "internal_error", e.message ?: "Internal error")
                    sendResponse(replyTo, requestId, error)
                }
            }
        }

        private fun handlePing(requestId: String, payload: String): IpcResponse {
            return IpcResponse.Ok(requestId, json.encodeToString(getStatus()))
        }

        private fun handleGetStatus(requestId: String): IpcResponse {
            return IpcResponse.Ok(requestId, json.encodeToString(getStatus()))
        }

        private fun getStatus(): IpcModels.DaemonStatus {
            return IpcModels.DaemonStatus(
                version = BuildConfig.VERSION_NAME,
                uptimeSeconds = (System.currentTimeMillis() - startTime) / 1000,
                identityFingerprint = identityFingerprint,
                isPaired = pairedPeers.values.any { it.isPaired },
                pairedPeerCount = pairedPeers.values.count { it.isPaired },
                activeTransfers = activeTransfers.values.count { it.status == "in_progress" },
                queuedTransfers = activeTransfers.values.count { it.status == "pending" },
                activeSyncPairs = syncPairs.values.count { it.status == "running" },
                discoveryStatus = discoveryStatus,
                transportStatus = transportStatus,
                telemetryStatus = telemetryStatus,
                storageStatus = IpcModels.StorageStatus(
                    manifestDbPath = "/data/user/0/com.wasl.app/files/wasl_manifest.db",
                    dbSizeBytes = 1024 * 1024,
                    freeSpaceBytes = 5L * 1024 * 1024 * 1024,
                    totalSpaceBytes = 64L * 1024 * 1024 * 1024
                )
            )
        }

        private fun handleGetPeers(requestId: String, payload: String): IpcResponse {
            val request = json.decodeFromString<IpcRequest.GetPeers>(payload)
            var peers = pairedPeers.values.toList()
            if (!request.includeOffline) {
                peers = peers.filter { it.isOnline }
            }
            return IpcResponse.Ok(requestId, json.encodeToString(peers))
        }

        private fun handlePairPeer(requestId: String, payload: String): IpcResponse {
            val request = json.decodeFromString<IpcRequest.PairPeer>(payload)
            pairedPeers[request.peerId]?.let { peer ->
                val updated = peer.copy(isPaired = true, pairedAt = System.currentTimeMillis())
                pairedPeers[request.peerId] = updated
                if (isSimulationMode) {
                    simulationManager!!.emitEvent(SimulationManager.SimulationEvent.PeerDiscovered(
                        SimulationManager.SyntheticPeer(
                            peerId = peer.peerId,
                            name = peer.name,
                            fingerprint = peer.fingerprint,
                            transports = peer.transports,
                            capabilities = peer.capabilities,
                            trustLevel = request.trustLevel,
                            lastSeen = System.currentTimeMillis(),
                            isOnline = true
                        )
                    ))
                }
            }
            return IpcResponse.Ok(requestId, "{}")
        }

        private fun handleUnpairPeer(requestId: String, payload: String): IpcResponse {
            val request = json.decodeFromString<IpcRequest.UnpairPeer>(payload)
            pairedPeers[request.peerId]?.let { peer ->
                val updated = peer.copy(isPaired = false, pairedAt = null)
                pairedPeers[request.peerId] = updated
            }
            return IpcResponse.Ok(requestId, "{}")
        }

        private fun handleStartTransfer(requestId: String, payload: String): IpcResponse {
            val request = json.decodeFromString<IpcRequest.StartTransfer>(payload)
            val transferId = "xfer_${AtomicLong(System.currentTimeMillis()).incrementAndGet()}"

            val peer = pairedPeers[request.peerId] ?: return IpcResponse.Error(requestId, "peer_not_found", "Peer not found")

            val files = request.files.map { f ->
                IpcModels.TransferFileInfo(
                    name = f.name,
                    size = f.size,
                    transferred = 0,
                    status = "pending",
                    error = null
                )
            }

            val totalBytes = request.files.sumOf { it.size }

            val transfer = IpcModels.TransferInfo(
                transferId = transferId,
                peerId = request.peerId,
                peerName = peer.name,
                files = files,
                totalBytes = totalBytes,
                transferredBytes = 0,
                status = "pending",
                direction = "send",
                startedAt = System.currentTimeMillis(),
                updatedAt = System.currentTimeMillis(),
                completedAt = null,
                error = null
            )

            activeTransfers[transferId] = transfer

            if (isSimulationMode) {
                simulationManager!!.emitEvent(SimulationManager.SimulationEvent.TransferStarted(
                    SimulationManager.SimulatedTransfer(
                        transferId = transferId,
                        peerId = request.peerId,
                        peerName = peer.name,
                        fileName = files.first().name,
                        fileSize = totalBytes,
                        direction = "send",
                        status = "in_progress",
                        progress = 0f,
                        startedAt = System.currentTimeMillis(),
                        completedAt = null,
                        error = null
                    )
                ))
            }

            return IpcResponse.Ok(requestId, json.encodeToString(TransferStartResult(transferId)))
        }

        private fun handleCancelTransfer(requestId: String, payload: String): IpcResponse {
            val request = json.decodeFromString<IpcRequest.CancelTransfer>(payload)
            activeTransfers[request.transferId]?.let { transfer ->
                val updated = transfer.copy(
                    status = "cancelled",
                    completedAt = System.currentTimeMillis()
                )
                activeTransfers[request.transferId] = updated
            }
            return IpcResponse.Ok(requestId, "{}")
        }

        private fun handleGetTransfers(requestId: String, payload: String): IpcResponse {
            val request = json.decodeFromString<IpcRequest.GetTransfers>(payload)
            var transfers = activeTransfers.values.toList()
            request.status?.let { status ->
                transfers = transfers.filter { it.status == status }
            }
            if (transfers.size > request.limit) {
                transfers = transfers.take(request.limit)
            }
            return IpcResponse.Ok(requestId, json.encodeToString(transfers))
        }

        private fun handleCreateSyncPair(requestId: String, payload: String): IpcResponse {
            val request = json.decodeFromString<IpcRequest.CreateSyncPair>(payload)
            val pairId = "sync_${AtomicLong(System.currentTimeMillis()).incrementAndGet()}"

            val peer = pairedPeers[request.destinationPeerId]
                ?: return IpcResponse.Error(requestId, "peer_not_found", "Destination peer not found")

            val pair = IpcModels.SyncPairInfo(
                pairId = pairId,
                name = request.name,
                sourcePath = request.sourcePath,
                destinationPeerId = request.destinationPeerId,
                destinationPeerName = peer.name,
                policy = request.policy,
                checkpointInterval = request.checkpointInterval,
                status = "idle",
                lastRun = null,
                nextRun = null,
                stats = null
            )

            syncPairs[pairId] = pair

            if (isSimulationMode) {
                simulationManager!!.emitEvent(SimulationManager.SimulationEvent.SyncStarted(pairId))
            }

            return IpcResponse.Ok(requestId, json.encodeToString(SyncPairCreateResult(pairId)))
        }

        private fun handleStartSync(requestId: String, payload: String): IpcResponse {
            val request = json.decodeFromString<IpcRequest.StartSync>(payload)
            syncPairs[request.pairId]?.let { pair ->
                val updated = pair.copy(status = "running")
                syncPairs[request.pairId] = updated

                if (isSimulationMode) {
                    simulationManager!!.emitEvent(SimulationManager.SimulationEvent.SyncStarted(request.pairId))
                    // Simulate progress
                    scope.launch {
                        for (i in 1..10) {
                            kotlinx.coroutines.delay(1000)
                            simulationManager!!.emitEvent(SimulationManager.SimulationEvent.SyncProgress(
                                request.pairId, i * 0.1f, i * 10
                            ))
                        }
                        simulationManager!!.emitEvent(SimulationManager.SimulationEvent.SyncCompleted(
                            request.pairId, true,
                            IpcModels.SyncStats(
                                filesTotal = 100,
                                filesSynced = 100,
                                bytesTotal = 1024 * 1024 * 100,
                                bytesSynced = 1024 * 1024 * 100,
                                conflicts = 0,
                                errors = 0
                            )
                        ))
                        syncPairs[request.pairId] = pair.copy(
                            status = "completed",
                            lastRun = System.currentTimeMillis(),
                            stats = IpcModels.SyncStats(
                                filesTotal = 100,
                                filesSynced = 100,
                                bytesTotal = 1024 * 1024 * 100,
                                bytesSynced = 1024 * 1024 * 100,
                                conflicts = 0,
                                errors = 0,
                                lastCheckpoint = System.currentTimeMillis()
                            )
                        )
                    }
                }
            }
            return IpcResponse.Ok(requestId, "{}")
        }

        private fun handlePauseSync(requestId: String, payload: String): IpcResponse {
            val request = json.decodeFromString<IpcRequest.PauseSync>(payload)
            syncPairs[request.pairId]?.let { pair ->
                val updated = pair.copy(status = "paused")
                syncPairs[request.pairId] = updated
            }
            return IpcResponse.Ok(requestId, "{}")
        }

        private fun handleResumeSync(requestId: String, payload: String): IpcResponse {
            val request = json.decodeFromString<IpcRequest.ResumeSync>(payload)
            syncPairs[request.pairId]?.let { pair ->
                val updated = pair.copy(status = "running")
                syncPairs[request.pairId] = updated
            }
            return IpcResponse.Ok(requestId, "{}")
        }

        private fun handleDeleteSyncPair(requestId: String, payload: String): IpcResponse {
            val request = json.decodeFromString<IpcRequest.DeleteSyncPair>(payload)
            syncPairs.remove(request.pairId)
            return IpcResponse.Ok(requestId, "{}")
        }

        private fun handleGetSyncPairs(requestId: String): IpcResponse {
            return IpcResponse.Ok(requestId, json.encodeToString(syncPairs.values.toList()))
        }

        private fun handleGetSyncStatus(requestId: String, payload: String): IpcResponse {
            val request = json.decodeFromString<IpcRequest.GetSyncStatus>(payload)
            syncPairs[request.pairId]?.let { pair ->
                return IpcResponse.Ok(requestId, json.encodeToString(pair))
            }
            return IpcResponse.Error(requestId, "pair_not_found", "Sync pair not found")
        }

        private fun handleSendQuick(requestId: String, payload: String): IpcResponse {
            val request = json.decodeFromString<IpcRequest.SendQuick>(payload)
            // In simulation, just emit a receive event on the other side
            if (isSimulationMode) {
                scope.launch {
                    kotlinx.coroutines.delay(500)
                    simulationManager!!.emitEvent(SimulationManager.SimulationEvent.TransferCompleted(
                        "quick_${System.currentTimeMillis()}", true, "Quick ${request.type} sent"
                    ))
                }
            }
            return IpcResponse.Ok(requestId, "{}")
        }

        private fun handleGetIdentity(requestId: String): IpcResponse {
            val identity = IpcModels.IdentityInfo(
                fingerprint = identityFingerprint,
                publicKey = "sim_public_key_${System.currentTimeMillis()}",
                qrCodeData = "wasl://pair?fp=$identityFingerprint&pk=sim_public_key"
            )
            return IpcResponse.Ok(requestId, json.encodeToString(identity))
        }

        private fun handleRegenerateIdentity(requestId: String): IpcResponse {
            // In real implementation, this would regenerate keys
            return IpcResponse.Error(requestId, "not_implemented", "Regenerate identity not implemented in simulation")
        }

        private fun handleExportQrCode(requestId: String): IpcResponse {
            val qrData = "wasl://pair?fp=$identityFingerprint&pk=sim_public_key"
            return IpcResponse.Ok(requestId, qrData)
        }

        private fun handleImportQrCode(requestId: String, payload: String): IpcResponse {
            val request = json.decodeFromString<IpcRequest.ImportQrCode>(payload)
            // Parse QR and add peer
            return IpcResponse.Ok(requestId, "{}")
        }

        private fun handleGetSettings(requestId: String): IpcResponse {
            val settings = IpcModels.SettingsInfo(
                transportCandidateOrder = transportStatus.candidateOrder,
                certPin = if (transportStatus.certPinConfigured) "sha256:****" else null,
                relayEnabled = transportStatus.relayEnabled,
                discoveryMdns = discoveryStatus.mdnsEnabled,
                discoveryWifiDirect = discoveryStatus.wifiDirectEnabled,
                advertiseInterval = 10,
                telemetryEnabled = telemetryStatus.enabled,
                telemetryGatewayUrl = telemetryStatus.gatewayUrl,
                telemetryBatchFlush = true,
                syncCheckpointInterval = 30,
                logLevel = "INFO"
            )
            return IpcResponse.Ok(requestId, json.encodeToString(settings))
        }

        private fun handleUpdateSettings(requestId: String, payload: String): IpcResponse {
            val request = json.decodeFromString<IpcRequest.UpdateSettings>(payload)
            request.transportCandidateOrder?.let { transportStatus = transportStatus.copy(candidateOrder = it) }
            request.relayEnabled?.let { transportStatus = transportStatus.copy(relayEnabled = it) }
            request.discoveryMdns?.let { discoveryStatus = discoveryStatus.copy(mdnsEnabled = it) }
            request.discoveryWifiDirect?.let { discoveryStatus = discoveryStatus.copy(wifiDirectEnabled = it) }
            request.telemetryEnabled?.let { telemetryStatus = telemetryStatus.copy(enabled = it) }
            request.telemetryGatewayUrl?.let { telemetryStatus = telemetryStatus.copy(gatewayUrl = it) }
            return IpcResponse.Ok(requestId, "{}")
        }

        private fun handleGetLogs(requestId: String, payload: String): IpcResponse {
            val request = json.decodeFromString<IpcRequest.GetLogs>(payload)
            val logs = List(request.lines) { i ->
                IpcModels.LogEntry(
                    timestamp = System.currentTimeMillis() - (request.lines - i) * 1000L,
                    level = "INFO",
                    tag = "WASL",
                    message = "Log entry $i"
                )
            }
            return IpcResponse.Ok(requestId, json.encodeToString(logs))
        }

        private fun handleShutdown(requestId: String): IpcResponse {
            stopSelf()
            return IpcResponse.Ok(requestId, "{}")
        }

        private fun handleGetVersion(requestId: String): IpcResponse {
            val version = IpcModels.VersionInfo(
                appVersion = BuildConfig.VERSION_NAME,
                daemonVersion = "0.2.0-sim",
                protocolVersion = "1",
                buildType = if (isSimulationMode) "simulation" else "release"
            )
            return IpcResponse.Ok(requestId, json.encodeToString(version))
        }

        private fun handleGetTelemetryStatus(requestId: String): IpcResponse {
            return IpcResponse.Ok(requestId, json.encodeToString(telemetryStatus))
        }

        private fun sendResponse(replyTo: Messenger, requestId: String, response: IpcResponse) {
            val msg = Message.obtain()
            val bundle = Bundle()
            bundle.putString("request_id", requestId)

            when (response) {
                is IpcResponse.Ok -> {
                    msg.what = MSG_REQUEST
                    bundle.putString("response_type", "ok")
                    response.data?.let { bundle.putString("payload", it) }
                }
                is IpcResponse.Error -> {
                    msg.what = MSG_REQUEST
                    bundle.putString("response_type", "error")
                    bundle.putString("error_code", response.code)
                    bundle.putString("error_message", response.message)
                }
                is IpcResponse.Event -> {
                    msg.what = MSG_EVENT
                    bundle.putString("event_type", response.eventType)
                    bundle.putString("payload", response.data)
                }
            }

            msg.data = bundle
            try {
                replyTo.send(msg)
            } catch (e: RemoteException) {
                Log.e(TAG, "Failed to send response", e)
            }
        }
    }
}