package com.wasl.app.util

import android.content.Context
import android.content.SharedPreferences
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.launch

class SimulationManager(private val context: Context) {

    private val prefs: SharedPreferences = context.getSharedPreferences("wasl_simulation", Context.MODE_PRIVATE)
    private val scope = CoroutineScope(Dispatchers.IO)

    companion object {
        const val KEY_ENABLED = "simulation_enabled"
        const val KEY_SYNTHETIC_PEERS = "synthetic_peers"
        const val KEY_SIMULATED_TRANSFERS = "simulated_transfers"
        const val KEY_SIMULATED_SYNC_PAIRS = "simulated_sync_pairs"
        const val KEY_SIMULATION_SEED = "simulation_seed"
    }

    val isSimulationEnabled: Boolean
        get() = prefs.getBoolean(KEY_ENABLED, false) || BuildConfig.WASL_SIMULATION

    fun setSimulationEnabled(enabled: Boolean) {
        prefs.edit().putBoolean(KEY_ENABLED, enabled).apply()
    }

    // Synthetic peers for simulation
    fun getSyntheticPeers(): List<SyntheticPeer> {
        val json = prefs.getString(KEY_SYNTHETIC_PEERS, "[]") ?: "[]"
        return try {
            com.google.gson.Gson().fromJson(json, object : com.google.gson.reflect.TypeToken<List<SyntheticPeer>>() {}.type)
        } catch (e: Exception) {
            generateDefaultSyntheticPeers()
        }
    }

    fun saveSyntheticPeers(peers: List<SyntheticPeer>) {
        val json = com.google.gson.Gson().toJson(peers)
        prefs.edit().putString(KEY_SYNTHETIC_PEERS, json).apply()
    }

    private fun generateDefaultSyntheticPeers(): List<SyntheticPeer> {
        return listOf(
            SyntheticPeer(
                peerId = "sim-peer-1",
                name = "Simulation Peer Alpha",
                fingerprint = "sha256:a1b2c3d4e5f6789012345678901234567890abcdef1234567890abcdef123456",
                transports = listOf("simulation"),
                capabilities = listOf("transfer", "sync", "quick"),
                trustLevel = 2,
                lastSeen = System.currentTimeMillis(),
                isOnline = true
            ),
            SyntheticPeer(
                peerId = "sim-peer-2",
                name = "Simulation Peer Beta",
                fingerprint = "sha256:b2c3d4e5f6789012345678901234567890abcdef1234567890abcdef1234567",
                transports = listOf("simulation"),
                capabilities = listOf("transfer", "sync"),
                trustLevel = 1,
                lastSeen = System.currentTimeMillis() - 300000,
                isOnline = true
            ),
            SyntheticPeer(
                peerId = "sim-peer-3",
                name = "Simulation Peer Gamma",
                fingerprint = "sha256:c3d4e5f6789012345678901234567890abcdef1234567890abcdef12345678",
                transports = listOf("simulation"),
                capabilities = listOf("transfer", "sync", "quick", "telemetry"),
                trustLevel = 3,
                lastSeen = System.currentTimeMillis() - 600000,
                isOnline = false
            )
        )
    }

    // Simulated transfers
    fun getSimulatedTransfers(): List<SimulatedTransfer> {
        val json = prefs.getString(KEY_SIMULATED_TRANSFERS, "[]") ?: "[]"
        return try {
            com.google.gson.Gson().fromJson(json, object : com.google.gson.reflect.TypeToken<List<SimulatedTransfer>>() {}.type)
        } catch (e: Exception) {
            emptyList()
        }
    }

    fun saveSimulatedTransfers(transfers: List<SimulatedTransfer>) {
        val json = com.google.gson.Gson().toJson(transfers)
        prefs.edit().putString(KEY_SIMULATED_TRANSFERS, json).apply()
    }

    fun addSimulatedTransfer(transfer: SimulatedTransfer) {
        val transfers = getSimulatedTransfers().toMutableList()
        transfers.add(0, transfer)
        if (transfers.size > 100) transfers.removeLast()
        saveSimulatedTransfers(transfers)
    }

    // Simulated sync pairs
    fun getSimulatedSyncPairs(): List<SimulatedSyncPair> {
        val json = prefs.getString(KEY_SIMULATED_SYNC_PAIRS, "[]") ?: "[]"
        return try {
            com.google.gson.Gson().fromJson(json, object : com.google.gson.reflect.TypeToken<List<SimulatedSyncPair>>() {}.type)
        } catch (e: Exception) {
            emptyList()
        }
    }

    fun saveSimulatedSyncPairs(pairs: List<SimulatedSyncPair>) {
        val json = com.google.gson.Gson().toJson(pairs)
        prefs.edit().putString(KEY_SIMULATED_SYNC_PAIRS, json).apply()
    }

    fun addSimulatedSyncPair(pair: SimulatedSyncPair) {
        val pairs = getSimulatedSyncPairs().toMutableList()
        pairs.add(pair)
        saveSimulatedSyncPairs(pairs)
    }

    // Simulation seed for reproducible results
    fun getSimulationSeed(): Long = prefs.getLong(KEY_SIMULATION_SEED, System.currentTimeMillis())
    fun setSimulationSeed(seed: Long) = prefs.edit().putLong(KEY_SIMULATION_SEED, seed).apply()

    // Simulation event channel for UI updates
    private val eventChannel = Channel<SimulationEvent>(capacity = 64)

    val events = eventChannel.receiveAsFlow()

    fun emitEvent(event: SimulationEvent) {
        scope.launch {
            eventChannel.send(event)
        }
    }

    sealed class SimulationEvent {
        data class PeerDiscovered(val peer: SyntheticPeer) : SimulationEvent()
        data class PeerLost(val peerId: String) : SimulationEvent()
        data class TransferStarted(val transfer: SimulatedTransfer) : SimulationEvent()
        data class TransferProgress(val transferId: String, val progress: Float) : SimulationEvent()
        data class TransferCompleted(val transferId: String, val success: Boolean, val message: String) : SimulationEvent()
        data class SyncStarted(val pairId: String) : SimulationEvent()
        data class SyncProgress(val pairId: String, val progress: Float, val filesProcessed: Int) : SimulationEvent()
        data class SyncCompleted(val pairId: String, val success: Boolean, val stats: SyncStats) : SimulationEvent()
    }

    data class SyntheticPeer(
        val peerId: String,
        val name: String,
        val fingerprint: String,
        val transports: List<String>,
        val capabilities: List<String>,
        val trustLevel: Int,
        val lastSeen: Long,
        val isOnline: Boolean
    )

    data class SimulatedTransfer(
        val transferId: String,
        val peerId: String,
        val peerName: String,
        val fileName: String,
        val fileSize: Long,
        val direction: String, // "send" | "receive"
        val status: String, // "pending" | "in_progress" | "completed" | "failed"
        val progress: Float,
        val startedAt: Long,
        val completedAt: Long?,
        val error: String?
    )

    data class SimulatedSyncPair(
        val pairId: String,
        val name: String,
        val sourcePath: String,
        val destinationPeerId: String,
        val policy: String,
        val status: String,
        val lastRun: Long?,
        val nextRun: Long?,
        val stats: SyncStats?
    )

    data class SyncStats(
        val filesTotal: Int,
        val filesSynced: Int,
        val bytesTotal: Long,
        val bytesSynced: Long,
        val conflicts: Int,
        val errors: Int
    )
}