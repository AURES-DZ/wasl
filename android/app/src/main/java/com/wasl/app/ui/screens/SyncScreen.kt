package com.wasl.app.ui.screens

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Badge
import androidx.compose.material3.BadgeBox
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Divider
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FloatingActionButton
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.material3.icons.Icons
import androidx.compose.material3.icons.filled.Add
import androidx.compose.material3.icons.filled.Folder
import androidx.compose.material3.icons.filled.Settings
import androidx.compose.material3.icons.filled.QrCode
import androidx.compose.material3.icons.filled.PlayArrow
import androidx.compose.material3.icons.filled.Pause
import androidx.compose.material3.icons.filled.Delete
import androidx.compose.material3.icons.filled.Edit
import androidx.compose.material3.icons.filled.Info
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.lifecycleScope
import com.wasl.app.R
import com.wasl.app.ipc.IpcModels
import com.wasl.app.ipc.IpcRequest
import com.wasl.app.ipc.IpcClient
import com.wasl.app.util.SimulationManager
import kotlinx.coroutines.launch

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun SyncScreen(
    onNavigateToTransfer: () -> Unit,
    onNavigateToPeers: () -> Unit,
    onNavigateToSettings: () -> Unit,
    ipcClient: IpcClient?,
    simulationManager: SimulationManager?
) {
    val snackbarHostState = remember { SnackbarHostState() }
    val scope = rememberCoroutineScope()
    val isSimulation = simulationManager?.isSimulationEnabled == true

    var syncPairs by remember { mutableStateOf<List<IpcModels.SyncPairInfo>>(emptyList()) }
    var peers by remember { mutableStateOf<List<IpcModels.PeerInfo>>(emptyList()) }
    var isLoading by remember { mutableStateOf(false) }
    var showCreateDialog by remember { mutableStateOf(false) }
    var editingPair by remember { mutableStateOf<IpcModels.SyncPairInfo?>(null) }

    LaunchedEffect(Unit) {
        loadData()
        while (true) {
            kotlinx.coroutines.delay(3000)
            loadData()
        }
    }

    suspend fun loadData() {
        isLoading = true
        try {
            ipcClient?.let { client ->
                lifecycleScope.launch {
                    val pairs = client.getSyncPairs()
                    val p = client.getPeers()
                    syncPairs = pairs ?: emptyList()
                    peers = p ?: emptyList()
                }
            } else if (isSimulation) {
                val simPairs = simulationManager?.getSimulatedSyncPairs() ?: emptyList()
                syncPairs = simPairs.map { sim ->
                    IpcModels.SyncPairInfo(
                        pairId = sim.pairId,
                        name = sim.name,
                        sourcePath = sim.sourcePath,
                        destinationPeerId = sim.destinationPeerId,
                        destinationPeerName = peers.find { it.peerId == sim.destinationPeerId }?.name ?: "Unknown",
                        policy = sim.policy,
                        checkpointInterval = 30,
                        status = sim.status,
                        lastRun = sim.lastRun,
                        nextRun = sim.nextRun,
                        stats = sim.stats
                    )
                }
                val simPeers = simulationManager?.getSyntheticPeers() ?: emptyList()
                peers = simPeers.map { sim ->
                    IpcModels.PeerInfo(
                        peerId = sim.peerId,
                        name = sim.name,
                        fingerprint = sim.fingerprint,
                        transports = sim.transports,
                        capabilities = sim.capabilities,
                        trustLevel = sim.trustLevel,
                        lastSeen = sim.lastSeen,
                        isOnline = sim.isOnline,
                        isPaired = false,
                        pairedAt = null
                    )
                }
            }
        } catch (e: Exception) {
            showSnackbar("Failed to load data: ${e.message}")
        } finally {
            isLoading = false
        }
    }

    fun showSnackbar(message: String) {
        scope.launch {
            snackbarHostState.showSnackbar(message)
        }
    }

    suspend fun startSync(pair: IpcModels.SyncPairInfo) {
        isLoading = true
        try {
            ipcClient?.let { client ->
                client.startSync(pair.pairId)
                showSnackbar("Sync started")
            } else if (isSimulation) {
                showSnackbar("Simulation sync started")
            }
        } catch (e: Exception) {
            showSnackbar("Failed to start sync: ${e.message}")
        } finally {
            isLoading = false
        }
    }

    suspend fun pauseSync(pair: IpcModels.SyncPairInfo) {
        try {
            ipcClient?.pauseSync(pair.pairId)
            showSnackbar("Sync paused")
        } catch (e: Exception) {
            showSnackbar("Failed to pause: ${e.message}")
        }
    }

    suspend fun resumeSync(pair: IpcModels.SyncPairInfo) {
        try {
            ipcClient?.resumeSync(pair.pairId)
            showSnackbar("Sync resumed")
        } catch (e: Exception) {
            showSnackbar("Failed to resume: ${e.message}")
        }
    }

    suspend fun deleteSyncPair(pair: IpcModels.SyncPairInfo) {
        try {
            ipcClient?.deleteSyncPair(pair.pairId)
            showSnackbar("Sync pair deleted")
        } catch (e: Exception) {
            showSnackbar("Failed to delete: ${e.message}")
        }
    }

    Scaffold(
        snackbarHost = { SnackbarHost(snackbarHostState) },
        topBar = {
            TopAppBar(
                title = { Text("Sync", fontWeight = FontWeight.Bold) },
                colors = TopAppBarDefaults.topAppBarColors(containerColor = androidx.compose.material3.MaterialTheme.colorScheme.surfaceContainer),
                actions = {
                    IconButton(onClick = onNavigateToTransfer) {
                        Icon(Icons.Default.ArrowUpward, contentDescription = "Transfer")
                    }
                    IconButton(onClick = onNavigateToPeers) {
                        Icon(Icons.Default.QrCode, contentDescription = "Peers")
                    }
                    IconButton(onClick = onNavigateToSettings) {
                        Icon(Icons.Default.Settings, contentDescription = "Settings")
                    }
                }
            )
        },
        floatingActionButton = {
            FloatingActionButton(
                onClick = { showCreateDialog = true },
                containerColor = androidx.compose.material3.MaterialTheme.colorScheme.primary
            ) {
                Icon(Icons.Default.Add, contentDescription = "Create Sync Pair")
            }
        }
    ) { padding ->
        Box(
            modifier = Modifier
                .fillMaxSize()
                .padding(padding)
        ) {
            Column(
                modifier = Modifier.fillMaxSize(),
                verticalArrangement = Arrangement.spacedBy(16.dp)
            ) {
                if (isSimulation) {
                    Card(
                        modifier = Modifier.fillMaxWidth(),
                        colors = androidx.compose.material3.CardDefaults.cardColors(
                            containerColor = androidx.compose.material3.MaterialTheme.colorScheme.primaryContainer
                        )
                    ) {
                        Row(
                            modifier = Modifier.padding(16.dp),
                            verticalAlignment = Alignment.CenterVertically
                        ) {
                            Icon(
                                Icons.Default.Info,
                                contentDescription = "Simulation",
                                tint = androidx.compose.material3.MaterialTheme.colorScheme.onPrimaryContainer
                            )
                            androidx.compose.foundation.layout.Spacer(modifier = Modifier.width(8.dp))
                            Text(
                                "SIMULATION MODE — No daemon, synthetic peers",
                                color = androidx.compose.material3.MaterialTheme.colorScheme.onPrimaryContainer,
                                fontWeight = FontWeight.Medium
                            )
                        }
                    }
                }

                if (isLoading && syncPairs.isEmpty()) {
                    Box(
                        modifier = Modifier.fillMaxSize(),
                        contentAlignment = Alignment.Center
                    ) {
                        CircularProgressIndicator()
                    }
                } else if (syncPairs.isEmpty()) {
                    Box(
                        modifier = Modifier.fillMaxSize(),
                        contentAlignment = Alignment.Center
                    ) {
                        Column(
                            horizontalAlignment = Alignment.CenterHorizontally
                        ) {
                            Icon(
                                Icons.Default.Folder,
                                contentDescription = "No sync pairs",
                                tint = androidx.compose.material3.MaterialTheme.colorScheme.onSurfaceVariant.copy(alpha = 0.5f),
                                modifier = Modifier.size(64.dp)
                            )
                            androidx.compose.foundation.layout.Spacer(modifier = Modifier.height(16.dp))
                            Text(
                                "No sync pairs configured",
                                color = androidx.compose.material3.MaterialTheme.colorScheme.onSurfaceVariant
                            )
                            Text(
                                "Tap + to create a folder sync pair",
                                color = androidx.compose.material3.MaterialTheme.colorScheme.onSurfaceVariant.copy(alpha = 0.7f),
                                fontSize = 14.sp
                            )
                        }
                    }
                } else {
                    LazyColumn(
                        modifier = Modifier.fillMaxSize(),
                        verticalArrangement = Arrangement.spacedBy(12.dp)
                    ) {
                        items(syncPairs) { pair ->
                            SyncPairCard(
                                pair = pair,
                                onStart = { startSync(pair) },
                                onPause = { pauseSync(pair) },
                                onResume = { resumeSync(pair) },
                                onDelete = { deleteSyncPair(pair) },
                                onEdit = { editingPair = pair }
                            )
                        }
                    }
                }
            }
        }
    }

    if (showCreateDialog || editingPair != null) {
        SyncPairDialog(
            onDismiss = {
                showCreateDialog = false
                editingPair = null
            },
            onSave = { name, sourcePath, destinationPeerId, policy, checkpointInterval ->
                // Save logic would go here
                showCreateDialog = false
                editingPair = null
                showSnackbar("Sync pair ${if (editingPair != null) "updated" else "created"}")
            },
            peers = peers,
            initialPair = editingPair,
            isEditing = editingPair != null
        )
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun SyncPairCard(
    pair: IpcModels.SyncPairInfo,
    onStart: () -> Unit,
    onPause: () -> Unit,
    onResume: () -> Unit,
    onDelete: () -> Unit,
    onEdit: () -> Unit
) {
    val isRunning = pair.status == "running"
    val isPaused = pair.status == "paused"
    val isCompleted = pair.status == "completed"
    val isIdle = pair.status == "idle"
    val hasError = pair.status == "error"

    Card(
        modifier = Modifier.fillMaxWidth(),
        elevation = androidx.compose.material3.CardDefaults.cardElevation(defaultElevation = 4.dp)
    ) {
        Column(modifier = Modifier.padding(16.dp)) {
            // Header
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = androidx.compose.foundation.layout.Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically
            ) {
                Column {
                    Text(pair.name, fontWeight = FontWeight.Bold, fontSize = 16.sp)
                    Text(
                        "→ ${pair.destinationPeerName}",
                        color = androidx.compose.material3.MaterialTheme.colorScheme.onSurfaceVariant,
                        fontSize = 12.sp
                    )
                }

                BadgeBox(
                    badge = {
                        Badge(
                            backgroundColor = when {
                                isRunning -> androidx.compose.material3.MaterialTheme.colorScheme.primaryContainer
                                isPaused -> androidx.compose.material3.MaterialTheme.colorScheme.secondaryContainer
                                isCompleted -> androidx.compose.material3.MaterialTheme.colorScheme.tertiaryContainer
                                hasError -> androidx.compose.material3.MaterialTheme.colorScheme.errorContainer
                                else -> androidx.compose.material3.MaterialTheme.colorScheme.surfaceVariant
                            },
                            badgeContent = {
                                Text(
                                    pair.status.uppercase(),
                                    fontSize = 10.sp,
                                    fontWeight = FontWeight.Bold,
                                    color = when {
                                        isRunning -> androidx.compose.material3.MaterialTheme.colorScheme.onPrimaryContainer
                                        isPaused -> androidx.compose.material3.MaterialTheme.colorScheme.onSecondaryContainer
                                        isCompleted -> androidx.compose.material3.MaterialTheme.colorScheme.onTertiaryContainer
                                        hasError -> androidx.compose.material3.MaterialTheme.colorScheme.onErrorContainer
                                        else -> androidx.compose.material3.MaterialTheme.colorScheme.onSurfaceVariant
                                    }
                                )
                            }
                        ) {}
                    }
                ) {}
            }

            // Source path
            androidx.compose.foundation.layout.Spacer(modifier = Modifier.height(8.dp))
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = androidx.compose.foundation.layout.Arrangement.SpaceBetween
            ) {
                Text(
                    "Source: ${pair.sourcePath}",
                    fontSize = 13.sp,
                    color = androidx.compose.material3.MaterialTheme.colorScheme.onSurfaceVariant,
                    maxLines = 1,
                    overflow = androidx.compose.ui.text.TextOverflow.Ellipsis
                )
                Text(
                    "Policy: ${pair.policy}",
                    fontSize = 12.sp,
                    color = androidx.compose.material3.MaterialTheme.colorScheme.onSurfaceVariant
                )
            }

            // Stats
            pair.stats?.let { stats ->
                androidx.compose.foundation.layout.Spacer(modifier = Modifier.height(8.dp))
                Divider()
                androidx.compose.foundation.layout.Spacer(modifier = Modifier.height(8.dp))
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = androidx.compose.foundation.layout.Arrangement.SpaceAround
                ) {
                    StatItem("Files", "${stats.filesSynced}/${stats.filesTotal}")
                    StatItem("Bytes", "${formatBytes(stats.bytesSynced)}/${formatBytes(stats.bytesTotal)}")
                    if (stats.conflicts > 0) {
                        StatItem("Conflicts", stats.conflicts.toString(), androidx.compose.material3.MaterialTheme.colorScheme.error)
                    }
                    if (stats.errors > 0) {
                        StatItem("Errors", stats.errors.toString(), androidx.compose.material3.MaterialTheme.colorScheme.error)
                    }
                }
            }

            // Progress bar for running
            if (isRunning) {
                androidx.compose.foundation.layout.Spacer(modifier = Modifier.height(12.dp))
                androidx.compose.material3.LinearProgressIndicator(
                    progress = 0.5f, // Would come from real progress
                    modifier = Modifier.fillMaxWidth(),
                    color = androidx.compose.material3.MaterialTheme.colorScheme.primary
                )
            }

            // Actions
            androidx.compose.foundation.layout.Spacer(modifier = Modifier.height(12.dp))
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = androidx.compose.foundation.layout.Arrangement.End
            ) {
                if (isRunning) {
                    Button(onClick = onPause) {
                        Icon(Icons.Default.Pause, contentDescription = "Pause")
                        androidx.compose.foundation.layout.Spacer(modifier = Modifier.width(4.dp))
                        Text("Pause")
                    }
                } else if (isPaused) {
                    Button(onClick = onResume) {
                        Icon(Icons.Default.PlayArrow, contentDescription = "Resume")
                        androidx.compose.foundation.layout.Spacer(modifier = Modifier.width(4.dp))
                        Text("Resume")
                    }
                    androidx.compose.foundation.layout.Spacer(modifier = Modifier.width(8.dp))
                    Button(
                        onClick = onDelete,
                        colors = androidx.compose.material3.ButtonDefaults.buttonColors(
                            containerColor = androidx.compose.material3.MaterialTheme.colorScheme.errorContainer,
                            contentColor = androidx.compose.material3.MaterialTheme.colorScheme.onErrorContainer
                        )
                    ) {
                        Text("Delete")
                    }
                } else if (isIdle || isCompleted || hasError) {
                    Button(onClick = onStart) {
                        Icon(Icons.Default.PlayArrow, contentDescription = "Start")
                        androidx.compose.foundation.layout.Spacer(modifier = Modifier.width(4.dp))
                        Text(if (isCompleted) "Run Again" else "Start")
                    }
                    androidx.compose.foundation.layout.Spacer(modifier = Modifier.width(8.dp))
                    Button(onClick = onEdit) {
                        Icon(Icons.Default.Edit, contentDescription = "Edit")
                        androidx.compose.foundation.layout.Spacer(modifier = Modifier.width(4.dp))
                        Text("Edit")
                    }
                    androidx.compose.foundation.layout.Spacer(modifier = Modifier.width(8.dp))
                    Button(
                        onClick = onDelete,
                        colors = androidx.compose.material3.ButtonDefaults.buttonColors(
                            containerColor = androidx.compose.material3.MaterialTheme.colorScheme.errorContainer,
                            contentColor = androidx.compose.material3.MaterialTheme.colorScheme.onErrorContainer
                        )
                    ) {
                        Text("Delete")
                    }
                }
            }
        }
    }
}

@Composable
fun StatItem(label: String, value: String, valueColor: androidx.compose.ui.graphics.Color = androidx.compose.material3.MaterialTheme.colorScheme.onSurface) {
    Column(horizontalAlignment = Alignment.CenterHorizontally) {
        Text(label, fontSize = 11.sp, color = androidx.compose.material3.MaterialTheme.colorScheme.onSurfaceVariant)
        Text(value, fontSize = 13.sp, fontWeight = FontWeight.Medium, color = valueColor)
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun SyncPairDialog(
    onDismiss: () -> Unit,
    onSave: (String, String, String, String, Int) -> Unit,
    peers: List<IpcModels.PeerInfo>,
    initialPair: IpcModels.SyncPairInfo?,
    isEditing: Boolean
) {
    var name by remember { mutableStateOf(initialPair?.name ?: "") }
    var sourcePath by remember { mutableStateOf(initialPair?.sourcePath ?: "") }
    var destinationPeerId by remember { mutableStateOf(initialPair?.destinationPeerId ?: "") }
    var policy by remember { mutableStateOf(initialPair?.policy ?: "keep_both") }
    var checkpointInterval by remember { mutableStateOf(initialPair?.checkpointInterval ?: 30) }

    val onlinePeers = peers.filter { it.isOnline }

    androidx.compose.material3.AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(if (isEditing) "Edit Sync Pair" else "Create Sync Pair", fontWeight = FontWeight.Bold) },
        text = {
            Column(
                modifier = Modifier.padding(16.dp).fillMaxWidth(),
                verticalArrangement = Arrangement.spacedBy(16.dp)
            ) {
                androidx.compose.material3.TextField(
                    value = name,
                    onValueChange = { name = it },
                    label = { Text("Name") },
                    modifier = Modifier.fillMaxWidth()
                )

                androidx.compose.material3.TextField(
                    value = sourcePath,
                    onValueChange = { sourcePath = it },
                    label = { Text("Source Path") },
                    modifier = Modifier.fillMaxWidth()
                )

                Text("Destination Peer", fontWeight = FontWeight.Medium)
                if (onlinePeers.isEmpty()) {
                    Text("No online peers available", color = androidx.compose.material3.MaterialTheme.colorScheme.onSurfaceVariant)
                } else {
                    androidx.compose.material3.DropdownMenu(
                        expanded = true,
                        onDismissRequest = {},
                        content = {
                            onlinePeers.forEach { peer ->
                                androidx.compose.material3.DropdownMenuItem(
                                    text = { Text(peer.name) },
                                    onClick = { destinationPeerId = peer.peerId }
                                )
                            }
                        }
                    ) {
                        Text(
                            onlinePeers.find { it.peerId == destinationPeerId }?.name ?: "Select peer",
                            modifier = Modifier.fillMaxWidth().padding(16.dp)
                        )
                    }
                }

                Text("Conflict Policy", fontWeight = FontWeight.Medium)
                androidx.compose.material3.DropdownMenu(
                    expanded = true,
                    onDismissRequest = {},
                    content = {
                        listOf("keep_both", "overwrite", "rename").forEach { p ->
                            androidx.compose.material3.DropdownMenuItem(
                                text = { Text(p) },
                                onClick = { policy = p }
                            )
                        }
                    }
                ) {
                    Text(policy, modifier = Modifier.fillMaxWidth().padding(16.dp))
                }

                androidx.compose.material3.TextField(
                    value = checkpointInterval.toString(),
                    onValueChange = { checkpointInterval = it.toIntOrNull() ?: 30 },
                    label = { Text("Checkpoint Interval (seconds)") },
                    keyboardOptions = androidx.compose.ui.text.input.KeyboardOptions(keyboardType = androidx.compose.ui.text.input.KeyboardType.Number),
                    modifier = Modifier.fillMaxWidth()
                )
            }
        },
        confirmButton = {
            Button(
                onClick = { onSave(name, sourcePath, destinationPeerId, policy, checkpointInterval) },
                enabled = name.isNotBlank() && sourcePath.isNotBlank() && destinationPeerId.isNotBlank()
            ) {
                Text(if (isEditing) "Save" else "Create")
            }
        },
        dismissButton = {
            TextButton(onClick = onDismiss) {
                Text("Cancel")
            }
        }
    )
}

fun formatBytes(bytes: Long): String {
    return when {
        bytes >= 1024L * 1024 * 1024 -> String.format("%.1f GB", bytes / (1024.0 * 1024 * 1024))
        bytes >= 1024L * 1024 -> String.format("%.1f MB", bytes / (1024.0 * 1024))
        bytes >= 1024L -> String.format("%.1f KB", bytes / 1024.0)
        else -> "$bytes B"
    }
}