package com.wasl.app.ipc

import android.content.Context
import android.content.Intent
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.os.Messenger
import android.os.Message
import android.os.RemoteException
import android.util.Log
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.channels.ReceiveChannel
import kotlinx.coroutines.launch
import kotlinx.serialization.decodeFromString
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.atomic.AtomicInteger

class IpcClient(private val context: Context) {

    private val TAG = "WaslIpcClient"
    private val json = Json { ignoreUnknownKeys = true }

    private var serviceMessenger: Messenger? = null
    private val replyMessenger = Messenger(ReplyHandler(Looper.getMainLooper()))
    private val requestCounter = AtomicInteger(0)
    private val pendingRequests = ConcurrentHashMap<Int, Channel<IpcResponse>>()
    private val eventChannel = Channel<IpcResponse.Event>(capacity = 128)
    private var isBound = false

    private val scope = CoroutineScope(Dispatchers.IO)

    val events: ReceiveChannel<IpcResponse.Event> = eventChannel

    fun connect(): Boolean {
        if (isBound) return true

        val intent = Intent(context, DaemonService::class.java)
        val connection = object : android.content.ServiceConnection {
            override fun onServiceConnected(name: android.content.ComponentName?, binder: android.os.IBinder?) {
                serviceMessenger = Messenger(binder!!)
                isBound = true
                Log.d(TAG, "Connected to daemon service")
            }

            override fun onServiceDisconnected(name: android.content.ComponentName?) {
                serviceMessenger = null
                isBound = false
                Log.d(TAG, "Disconnected from daemon service")
                // Fail all pending requests
                pendingRequests.values.forEach { channel ->
                    channel.close(Exception("Service disconnected"))
                }
                pendingRequests.clear()
            }
        }

        return try {
            context.bindService(intent, connection, Context.BIND_AUTO_CREATE)
        } catch (e: Exception) {
            Log.e(TAG, "Failed to bind service", e)
            false
        }
    }

    fun disconnect() {
        if (isBound) {
            context.unbindService(object : android.content.ServiceConnection {
                override fun onServiceConnected(name: android.content.ComponentName?, binder: android.os.IBinder?) {}
                override fun onServiceDisconnected(name: android.content.ComponentName?) {}
            })
            isBound = false
            serviceMessenger = null
        }
    }

    suspend fun sendRequest(request: IpcRequest): IpcResponse {
        val requestId = requestCounter.incrementAndGet().toString()
        val channel = Channel<IpcResponse>(capacity = 1)
        pendingRequests[requestId.hashCode()] = channel

        val msg = Message.obtain()
        msg.what = DaemonService.MSG_REQUEST
        msg.replyTo = replyMessenger
        val bundle = Bundle()
        bundle.putString("request_id", requestId)
        bundle.putString("request_type", request.javaClass.simpleName)
        bundle.putString("payload", json.encodeToString(request))
        msg.data = bundle

        try {
            serviceMessenger?.send(msg)
        } catch (e: RemoteException) {
            pendingRequests.remove(requestId.hashCode())
            channel.close(e)
            throw IpcException("Failed to send request: ${e.message}")
        }

        return channel.receive()
    }

    // Convenience methods
    suspend fun ping(): DaemonStatus? {
        val response = sendRequest(IpcRequest.Ping(nonce = java.util.UUID.randomUUID().toString()))
        return handleResponse(response) { json.decodeFromString<DaemonStatus>(it.data!!) }
    }

    suspend fun getStatus(): DaemonStatus? {
        val response = sendRequest(IpcRequest.GetStatus())
        return handleResponse(response) { json.decodeFromString<DaemonStatus>(it.data!!) }
    }

    suspend fun getPeers(format: String = "table", includeOffline: Boolean = false): List<PeerInfo> {
        val response = sendRequest(IpcRequest.GetPeers(format, includeOffline))
        return handleResponse(response) { json.decodeFromString<List<PeerInfo>>(it.data!!) }
    }

    suspend fun pairPeer(peerId: String, fingerprint: String, trustLevel: Int = 1): Boolean {
        val response = sendRequest(IpcRequest.PairPeer(peerId, fingerprint, trustLevel))
        return handleResponse(response) { true }
    }

    suspend fun unpairPeer(peerId: String): Boolean {
        val response = sendRequest(IpcRequest.UnpairPeer(peerId))
        return handleResponse(response) { true }
    }

    suspend fun startTransfer(peerId: String, files: List<IpcRequest.TransferFile>, priority: Int = 0): String? {
        val response = sendRequest(IpcRequest.StartTransfer(peerId, files, priority))
        return handleResponse(response) { json.decodeFromString<TransferStartResult>(it.data!!).transferId }
    }

    suspend fun cancelTransfer(transferId: String): Boolean {
        val response = sendRequest(IpcRequest.CancelTransfer(transferId))
        return handleResponse(response) { true }
    }

    suspend fun getTransfers(status: String? = null, limit: Int = 50): List<TransferInfo> {
        val response = sendRequest(IpcRequest.GetTransfers(status, limit))
        return handleResponse(response) { json.decodeFromString<List<TransferInfo>>(it.data!!) }
    }

    suspend fun createSyncPair(
        name: String,
        sourcePath: String,
        destinationPeerId: String,
        policy: String = "keep_both",
        checkpointInterval: Int = 30
    ): String? {
        val response = sendRequest(IpcRequest.CreateSyncPair(name, sourcePath, destinationPeerId, policy, checkpointInterval))
        return handleResponse(response) { json.decodeFromString<SyncPairCreateResult>(it.data!!).pairId }
    }

    suspend fun startSync(pairId: String): Boolean {
        val response = sendRequest(IpcRequest.StartSync(pairId))
        return handleResponse(response) { true }
    }

    suspend fun pauseSync(pairId: String): Boolean {
        val response = sendRequest(IpcRequest.PauseSync(pairId))
        return handleResponse(response) { true }
    }

    suspend fun resumeSync(pairId: String): Boolean {
        val response = sendRequest(IpcRequest.ResumeSync(pairId))
        return handleResponse(response) { true }
    }

    suspend fun deleteSyncPair(pairId: String): Boolean {
        val response = sendRequest(IpcRequest.DeleteSyncPair(pairId))
        return handleResponse(response) { true }
    }

    suspend fun getSyncPairs(): List<SyncPairInfo> {
        val response = sendRequest(IpcRequest.GetSyncPairs())
        return handleResponse(response) { json.decodeFromString<List<SyncPairInfo>>(it.data!!) }
    }

    suspend fun getSyncStatus(pairId: String): SyncPairInfo? {
        val response = sendRequest(IpcRequest.GetSyncStatus(pairId))
        return handleResponse(response) { json.decodeFromString<SyncPairInfo>(it.data!!) }
    }

    suspend fun sendQuick(peerId: String, content: String, type: String): Boolean {
        val response = sendRequest(IpcRequest.SendQuick(peerId, content, type))
        return handleResponse(response) { true }
    }

    suspend fun getIdentity(): IdentityInfo? {
        val response = sendRequest(IpcRequest.GetIdentity())
        return handleResponse(response) { json.decodeFromString<IdentityInfo>(it.data!!) }
    }

    suspend fun regenerateIdentity(): IdentityInfo? {
        val response = sendRequest(IpcRequest.RegenerateIdentity())
        return handleResponse(response) { json.decodeFromString<IdentityInfo>(it.data!!) }
    }

    suspend fun exportQrCode(): String? {
        val response = sendRequest(IpcRequest.ExportQrCode())
        return handleResponse(response) { it.data }
    }

    suspend fun importQrCode(qrData: String): Boolean {
        val response = sendRequest(IpcRequest.ImportQrCode(qrData))
        return handleResponse(response) { true }
    }

    suspend fun getSettings(): SettingsInfo? {
        val response = sendRequest(IpcRequest.GetSettings())
        return handleResponse(response) { json.decodeFromString<SettingsInfo>(it.data!!) }
    }

    suspend fun updateSettings(settings: IpcRequest.SettingsUpdate): Boolean {
        val response = sendRequest(IpcRequest.UpdateSettings(settings))
        return handleResponse(response) { true }
    }

    suspend fun getLogs(lines: Int = 100, level: String? = null): List<LogEntry> {
        val response = sendRequest(IpcRequest.GetLogs(lines, level))
        return handleResponse(response) { json.decodeFromString<List<LogEntry>>(it.data!!) }
    }

    suspend fun shutdown(): Boolean {
        val response = sendRequest(IpcRequest.Shutdown())
        return handleResponse(response) { true }
    }

    suspend fun getVersion(): VersionInfo? {
        val response = sendRequest(IpcRequest.GetVersion())
        return handleResponse(response) { json.decodeFromString<VersionInfo>(it.data!!) }
    }

    suspend fun getTelemetryStatus(): TelemetryStatus? {
        val response = sendRequest(IpcRequest.GetTelemetryStatus())
        return handleResponse(response) { json.decodeFromString<TelemetryStatus>(it.data!!) }
    }

    private suspend fun <T> handleResponse(response: IpcResponse, extract: (IpcResponse.Ok) -> T): T? {
        return when (response) {
            is IpcResponse.Ok -> extract(response)
            is IpcResponse.Error -> {
                Log.e(TAG, "Request failed: ${response.code} - ${response.message}")
                null
            }
            else -> {
                Log.e(TAG, "Unexpected response type: ${response.javaClass.simpleName}")
                null
            }
        }
    }

    inner class ReplyHandler(looper: Looper) : Handler(looper) {
        override fun handleMessage(msg: Message) {
            val bundle = msg.data
            val requestId = bundle.getString("request_id") ?: return
            val responseType = bundle.getString("response_type") ?: return
            val payload = bundle.getString("payload")

            val channel = pendingRequests.remove(requestId.hashCode())
                ?: return

            scope.launch {
                when (responseType) {
                    "ok" -> {
                        val ok = IpcResponse.Ok(requestId, payload)
                        channel.send(ok)
                    }
                    "error" -> {
                        val code = bundle.getString("error_code") ?: "unknown"
                        val message = bundle.getString("error_message") ?: "Unknown error"
                        val error = IpcResponse.Error(requestId, code, message)
                        channel.send(error)
                    }
                    "event" -> {
                        val eventType = bundle.getString("event_type") ?: "unknown"
                        val event = IpcResponse.Event(eventType, payload ?: "{}")
                        eventChannel.trySend(event)
                        // Events don't close the request channel
                    }
                }
            }
        }
    }

    class IpcException(message: String) : Exception(message)
}

// Result data classes
@kotlinx.serialization.Serializable
data class TransferStartResult(val transferId: String)

@kotlinx.serialization.Serializable
data class SyncPairCreateResult(val pairId: String)