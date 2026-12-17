package com.wasl.app.ui.screens

import android.net.Uri
import androidx.activity.result.contract.ActivityResultContracts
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
import androidx.compose.material3.icons.filled.ArrowUpward
import androidx.compose.material3.icons.filled.ArrowDownward
import androidx.compose.material3.icons.filled.QrCodeScanner
import androidx.compose.material3.icons.filled.QrCode
import androidx.compose.material3.icons.filled.Refresh
import androidx.compose.material3.icons.filled.Settings
import androidx.compose.material3.icons.filled.Folder
import androidx.compose.material3.icons.filled.InsertDriveFile
import androidx.compose.material3.icons.filled.Info
import androidx.compose.material3.icons.filled.Close
import androidx.compose.material3.icons.filled.Pause
import androidx.compose.material3.icons.filled.PlayArrow
import androidx.compose.material3.icons.filled.Delete
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ColorFilter
import androidx.compose.ui.graphics.tint
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.unit.dp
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
fun TransferScreen(
    onNavigateToPeers: () -> Unit,
    onNavigateToSync: () -> Unit,
    onNavigateToSettings: () -> Unit,
    ipcClient: IpcClient?,
    simulationManager: SimulationManager?
) {
    val snackbarHostState = remember { SnackbarHostState() }
    val scope = rememberCoroutineScope()
    val isSimulation = simulationManager?.isSimulationEnabled == true

    // State
    var transfers by remember { mutableStateOf<List<IpcModels.TransferInfo>>(emptyList()) }
    var peers by remember { mutableStateOf<List<IpcModels.PeerInfo>>(emptyList()) }
    var isLoading by remember { mutableStateOf(false) }
    var showSendDialog by remember { mutableStateOf(false) }
    var selectedPeer by remember { mutableStateOf<IpcModels.PeerInfo?>(null) }
    var selectedFiles by remember { mutableStateOf<List<Uri>>(emptyList()) }

    // Load data
    LaunchedEffect(Unit) {
        loadData()
        // Poll for updates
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
                    val t = client.getTransfers()
                    val p = client.getPeers()
                    transfers = t ?: emptyList()
                    peers = p ?: emptyList()
                }
            } else if (isSimulation) {
                // Use simulation data
                val simTransfers = simulationManager?.getSimulatedTransfers() ?: emptyList()
                transfers = simTransfers.map { sim ->
                    IpcModels.TransferInfo(
                        transferId = sim.transferId,
                        peerId = sim.peerId,
                        peerName = sim.peerName,
                        files = listOf(IpcModels.TransferFileInfo(
                            name = sim.fileName,
                            size = sim.fileSize,
                            transferred = (sim.fileSize * sim.progress).toLong(),
                            status = sim.status,
                            error = sim.error
                        )),
                        totalBytes = sim.fileSize,
                        transferredBytes = (sim.fileSize * sim.progress).toLong(),
                        status = sim.status,
                        direction = sim.direction,
                        startedAt = sim.startedAt,
                        updatedAt = System.currentTimeMillis(),
                        completedAt = sim.completedAt,
                        error = sim.error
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

    suspend fun startTransfer() {
        selectedPeer?.let { peer ->
            if (selectedFiles.isNotEmpty()) {
                isLoading = true
                try {
                    ipcClient?.let { client ->
                        val files = selectedFiles.map { uri ->
                            IpcRequest.TransferFile(
                                path = uri.toString(),
                                name = uri.lastPathSegment ?: "unknown",
                                size = 1024 * 1024 // placeholder
                            )
                        }
                        val transferId = client.startTransfer(peer.peerId, files)
                        showSnackbar("Transfer started: ${transferId ?: "unknown"}")
                    } else if (isSimulation) {
                        val transferId = "sim_xfer_${System.currentTimeMillis()}"
                        val simTransfer = SimulationManager.SimulatedTransfer(
                            transferId = transferId,
                            peerId = peer.peerId,
                            peerName = peer.name,
                            fileName = selectedFiles.first().lastPathSegment ?: "file",
                            fileSize = 1024 * 1024,
                            direction = "send",
                            status = "in_progress",
                            progress = 0f,
                            startedAt = System.currentTimeMillis(),
                            completedAt = null,
                            error = null
                        )
                        simulationManager?.addSimulatedTransfer(simTransfer)
                        showSnackbar("Simulation transfer started")
                    }
                    showSendDialog = false
                    selectedFiles.clear()
                } catch (e: Exception) {
                    showSnackbar("Failed to start transfer: ${e.message}")
                } finally {
                    isLoading = false
                }
            }
        }
    }

    Scaffold(
        snackbarHost = { SnackbarHost(snackbarHostState) },
        topBar = {
            TopAppBar(
                title = { Text("Transfer", fontWeight = FontWeight.Bold) },
                colors = TopAppBarDefaults.topAppBarColors(containerColor = androidx.compose.material3.MaterialTheme.colorScheme.surfaceContainer),
                actions = {
                    IconButton(onClick = onNavigateToPeers) {
                        Icon(Icons.Default.QrCode, contentDescription = "Peers")
                    }
                    IconButton(onClick = onNavigateToSync) {
                        Icon(Icons.Default.Folder, contentDescription = "Sync")
                    }
                    IconButton(onClick = onNavigateToSettings) {
                        Icon(Icons.Default.Settings, contentDescription = "Settings")
                    }
                }
            )
        },
        floatingActionButton = {
            FloatingActionButton(
                onClick = { showSendDialog = true },
                containerColor = androidx.compose.material3.MaterialTheme.colorScheme.primary
            ) {
                Icon(Icons.Default.Add, contentDescription = "Send")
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
                // Simulation banner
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

                // Transfer list
                if (isLoading && transfers.isEmpty()) {
                    Box(
                        modifier = Modifier.fillMaxSize(),
                        contentAlignment = Alignment.Center
                    ) {
                        CircularProgressIndicator()
                    }
                } else if (transfers.isEmpty()) {
                    Box(
                        modifier = Modifier.fillMaxSize(),
                        contentAlignment = Alignment.Center
                    ) {
                        Column(
                            horizontalAlignment = Alignment.CenterHorizontally
                        ) {
                            Icon(
                                Icons.Default.ArrowUpward,
                                contentDescription = "No transfers",
                                tint = androidx.compose.material3.MaterialTheme.colorScheme.onSurfaceVariant.copy(alpha = 0.5f),
                                modifier = Modifier.size(64.dp)
                            )
                            androidx.compose.foundation.layout.Spacer(modifier = Modifier.height(16.dp))
                            Text(
                                "No active transfers",
                                color = androidx.compose.material3.MaterialTheme.colorScheme.onSurfaceVariant
                            )
                            Text(
                                "Tap + to send files",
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
                        items(transfers) { transfer ->
                            TransferCard(
                                transfer = transfer,
                                onCancel = {
                                    lifecycleScope.launch {
                                        try {
                                            ipcClient?.cancelTransfer(transfer.transferId)
                                            showSnackbar("Transfer cancelled")
                                        } catch (e: Exception) {
                                            showSnackbar("Failed to cancel: ${e.message}")
                                        }
                                    }
                                },
                                onRetry = {
                                    // Retry logic
                                }
                            )
                        }
                    }
                }
            }
        }
    }

    // Send Dialog
    if (showSendDialog) {
        SendDialog(
            onDismiss = { showSendDialog = false },
            onPeerSelected = { peer -> selectedPeer = peer },
            onFilesSelected = { uris -> selectedFiles = uris },
            peers = peers,
            selectedPeer = selectedPeer,
            selectedFiles = selectedFiles,
            onSend = { startTransfer() },
            isLoading = isLoading
        )
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun TransferCard(
    transfer: IpcModels.TransferInfo,
    onCancel: () -> Unit,
    onRetry: () -> Unit
) {
    val progress = if (transfer.totalBytes > 0) {
        transfer.transferredBytes.toFloat() / transfer.totalBytes
    } else 0f

    val isActive = transfer.status == "in_progress"
    val isCompleted = transfer.status == "completed"
    val isFailed = transfer.status == "failed"
    val isPending = transfer.status == "pending"
    val isCancelled = transfer.status == "cancelled"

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
                    Text(
                        transfer.peerName,
                        fontWeight = FontWeight.Bold,
                        fontSize = 16.sp
                    )
                    Text(
                        "${transfer.files.size} file(s) · ${formatBytes(transfer.totalBytes)}",
                        color = androidx.compose.material3.MaterialTheme.colorScheme.onSurfaceVariant,
                        fontSize = 12.sp
                    )
                }

                // Status badge
                BadgeBox(
                    badge = {
                        Badge(
                            backgroundColor = when {
                                isActive -> androidx.compose.material3.MaterialTheme.colorScheme.primaryContainer
                                isCompleted -> androidx.compose.material3.MaterialTheme.colorScheme.tertiaryContainer
                                isFailed -> androidx.compose.material3.MaterialTheme.colorScheme.errorContainer
                                isCancelled -> androidx.compose.material3.MaterialTheme.colorScheme.surfaceVariant
                                else -> androidx.compose.material3.MaterialTheme.colorScheme.secondaryContainer
                            },
                            badgeContent = {
                                Text(
                                    transfer.status.uppercase(),
                                    fontSize = 10.sp,
                                    fontWeight = FontWeight.Bold,
                                    color = when {
                                        isActive -> androidx.compose.material3.MaterialTheme.colorScheme.onPrimaryContainer
                                        isCompleted -> androidx.compose.material3.MaterialTheme.colorScheme.onTertiaryContainer
                                        isFailed -> androidx.compose.material3.MaterialTheme.colorScheme.onErrorContainer
                                        isCancelled -> androidx.compose.material3.MaterialTheme.colorScheme.onSurfaceVariant
                                        else -> androidx.compose.material3.MaterialTheme.colorScheme.onSecondaryContainer
                                    }
                                )
                            }
                        ) {}
                    }
                ) {}
            }

            // Progress bar
            if (isActive || isPending) {
                androidx.compose.foundation.layout.Spacer(modifier = Modifier.height(8.dp))
                Column(
                    modifier = Modifier.fillMaxWidth()
                ) {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = androidx.compose.foundation.layout.Arrangement.SpaceBetween
                    ) {
                        Text(
                            "${(progress * 100).toInt()}%",
                            fontSize = 12.sp,
                            color = androidx.compose.material3.MaterialTheme.colorScheme.onSurfaceVariant
                        )
                        Text(
                            "${formatBytes(transfer.transferredBytes)} / ${formatBytes(transfer.totalBytes)}",
                            fontSize = 12.sp,
                            color = androidx.compose.material3.MaterialTheme.colorScheme.onSurfaceVariant
                        )
                    }
                    androidx.compose.foundation.layout.Spacer(modifier = Modifier.height(4.dp))
                    androidx.compose.material3.LinearProgressIndicator(
                        progress = progress,
                        modifier = Modifier.fillMaxWidth(),
                        color = androidx.compose.material3.MaterialTheme.colorScheme.primary,
                        trackColor = androidx.compose.material3.MaterialTheme.colorScheme.surfaceVariant
                    )
                }
            }

            // File list
            if (transfer.files.isNotEmpty()) {
                androidx.compose.foundation.layout.Spacer(modifier = Modifier.height(12.dp))
                Divider()
                androidx.compose.foundation.layout.Spacer(modifier = Modifier.height(8.dp))
                Column(
                    modifier = Modifier.fillMaxWidth(),
                    verticalArrangement = Arrangement.spacedBy(8.dp)
                ) {
                    transfer.files.forEach { file ->
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = androidx.compose.foundation.layout.Arrangement.SpaceBetween,
                            verticalAlignment = Alignment.CenterVertically
                        ) {
                            Column {
                                Text(file.name, fontSize = 14.sp)
                                Text(
                                    "${formatBytes(file.transferred)} / ${formatBytes(file.size)}",
                                    fontSize = 12.sp,
                                    color = androidx.compose.material3.MaterialTheme.colorScheme.onSurfaceVariant
                                )
                            }
                            if (file.status == "in_progress") {
                                CircularProgressIndicator(
                                    modifier = Modifier.size(20.dp),
                                    strokeWidth = 2.dp
                                )
                            } else if (file.status == "completed") {
                                Icon(
                                    Icons.Default.Close,
                                    contentDescription = "Done",
                                    tint = androidx.compose.material3.MaterialTheme.colorScheme.tertiary,
                                    modifier = Modifier.size(20.dp)
                                )
                            } else if (file.status == "failed") {
                                Icon(
                                    Icons.Default.Info,
                                    contentDescription = "Error",
                                    tint = androidx.compose.material3.MaterialTheme.colorScheme.error,
                                    modifier = Modifier.size(20.dp)
                                )
                            }
                        }
                    }
                }
            }

            // Actions
            if (isActive || isPending) {
                androidx.compose.foundation.layout.Spacer(modifier = Modifier.height(12.dp))
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = androidx.compose.foundation.layout.Arrangement.End
                ) {
                    Button(
                        onClick = onCancel,
                        colors = androidx.compose.material3.ButtonDefaults.buttonColors(
                            containerColor = androidx.compose.material3.MaterialTheme.colorScheme.errorContainer,
                            contentColor = androidx.compose.material3.MaterialTheme.colorScheme.onErrorContainer
                        )
                    ) {
                        Text("Cancel")
                    }
                }
            } else if (isFailed) {
                androidx.compose.foundation.layout.Spacer(modifier = Modifier.height(12.dp))
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = androidx.compose.foundation.layout.Arrangement.End
                ) {
                    Button(onClick = onRetry) {
                        Text("Retry")
                    }
                    androidx.compose.foundation.layout.Spacer(modifier = Modifier.width(8.dp))
                    Button(
                        onClick = onCancel,
                        colors = androidx.compose.material3.ButtonDefaults.buttonColors(
                            containerColor = androidx.compose.material3.MaterialTheme.colorScheme.surfaceVariant
                        )
                    ) {
                        Text("Dismiss")
                    }
                }
            }
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun SendDialog(
    onDismiss: () -> Unit,
    onPeerSelected: (IpcModels.PeerInfo) -> Unit,
    onFilesSelected: (List<Uri>) -> Unit,
    peers: List<IpcModels.PeerInfo>,
    selectedPeer: IpcModels.PeerInfo?,
    selectedFiles: List<Uri>,
    onSend: () -> Unit,
    isLoading: Boolean
) {
    val onlinePeers = peers.filter { it.isOnline }

    androidx.compose.material3.AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Send Files", fontWeight = FontWeight.Bold) },
        text = {
            Column(
                modifier = Modifier.padding(16.dp).fillMaxWidth(),
                verticalArrangement = Arrangement.spacedBy(16.dp)
            ) {
                // Peer selection
                Text("Select Peer", fontWeight = FontWeight.Medium)
                if (onlinePeers.isEmpty()) {
                    Text("No online peers available", color = androidx.compose.material3.MaterialTheme.colorScheme.onSurfaceVariant)
                } else {
                    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                        onlinePeers.forEach { peer ->
                            Row(
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .padding(12.dp)
                                    .background(
                                        color = if (selectedPeer?.peerId == peer.peerId)
                                            androidx.compose.material3.MaterialTheme.colorScheme.primaryContainer
                                        else
                                            androidx.compose.material3.MaterialTheme.colorScheme.surfaceVariant,
                                        shape = RoundedCornerShape(12.dp)
                                    )
                                    .clickable { onPeerSelected(peer) }
                            ) {
                                Icon(
                                    Icons.Default.QrCode,
                                    contentDescription = "Peer",
                                    tint = if (selectedPeer?.peerId == peer.peerId)
                                        androidx.compose.material3.MaterialTheme.colorScheme.onPrimaryContainer
                                    else
                                        androidx.compose.material3.MaterialTheme.colorScheme.onSurfaceVariant
                                )
                                androidx.compose.foundation.layout.Spacer(modifier = Modifier.width(12.dp))
                                Column {
                                    Text(
                                        peer.name,
                                        color = if (selectedPeer?.peerId == peer.peerId)
                                            androidx.compose.material3.MaterialTheme.colorScheme.onPrimaryContainer
                                        else
                                            androidx.compose.material3.MaterialTheme.colorScheme.onSurface
                                    )
                                    Text(
                                        peer.fingerprint.take(20) + "...",
                                        fontSize = 12.sp,
                                        color = if (selectedPeer?.peerId == peer.peerId)
                                            androidx.compose.material3.MaterialTheme.colorScheme.onPrimaryContainer.copy(alpha = 0.7f)
                                        else
                                            androidx.compose.material3.MaterialTheme.colorScheme.onSurfaceVariant
                                    )
                                }
                            }
                        }
                    }
                }

                // File selection (placeholder)
                Divider()
                Text("Files", fontWeight = FontWeight.Medium)
                if (selectedFiles.isEmpty()) {
                    Text(
                        "Tap to select files (file picker integration needed)",
                        color = androidx.compose.material3.MaterialTheme.colorScheme.onSurfaceVariant,
                        fontSize = 14.sp
                    )
                } else {
                    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                        selectedFiles.forEach { uri ->
                            Text(uri.lastPathSegment ?: uri.toString(), fontSize = 14.sp)
                        }
                    }
                }
            }
        },
        confirmButton = {
            Button(
                onClick = { if (selectedPeer != null && selectedFiles.isNotEmpty()) onSend() },
                enabled = selectedPeer != null && selectedFiles.isNotEmpty() && !isLoading
            ) {
                if (isLoading) {
                    CircularProgressIndicator(modifier = Modifier.size(20.dp), color = androidx.compose.material3.MaterialTheme.colorScheme.onPrimary)
                } else {
                    Text("Send")
                }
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