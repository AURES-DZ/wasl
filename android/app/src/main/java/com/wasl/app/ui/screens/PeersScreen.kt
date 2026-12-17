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
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Badge
import androidx.compose.material3.BadgeBox
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Divider
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.material3.icons.Icons
import androidx.compose.material3.icons.filled.ArrowUpward
import androidx.compose.material3.icons.filled.Folder
import androidx.compose.material3.icons.filled.Settings
import androidx.compose.material3.icons.filled.QrCode
import androidx.compose.material3.icons.filled.Refresh
import androidx.compose.material3.icons.filled.Info
import androidx.compose.material3.icons.filled.PersonAdd
import androidx.compose.material3.icons.filled.PersonRemove
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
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
fun PeersScreen(
    onNavigateToTransfer: () -> Unit,
    onNavigateToSync: () -> Unit,
    onNavigateToSettings: () -> Unit,
    ipcClient: IpcClient?,
    simulationManager: SimulationManager?
) {
    val snackbarHostState = remember { SnackbarHostState() }
    val scope = rememberCoroutineScope()
    val isSimulation = simulationManager?.isSimulationEnabled == true

    var peers by remember { mutableStateOf<List<IpcModels.PeerInfo>>(emptyList()) }
    var isLoading by remember { mutableStateOf(false) }
    var showPairDialog by remember { mutableStateOf(false) }
    var selectedPeer by remember { mutableStateOf<IpcModels.PeerInfo?>(null) }
    var format by remember { mutableStateOf("table") }
    var includeOffline by remember { mutableStateOf(false) }

    LaunchedEffect(Unit) {
        loadData()
        while (true) {
            kotlinx.coroutines.delay(5000)
            loadData()
        }
    }

    suspend fun loadData() {
        isLoading = true
        try {
            ipcClient?.let { client ->
                lifecycleScope.launch {
                    val p = client.getPeers(format, includeOffline)
                    peers = p ?: emptyList()
                }
            } else if (isSimulation) {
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
                if (!includeOffline) {
                    peers = peers.filter { it.isOnline }
                }
            }
        } catch (e: Exception) {
            showSnackbar("Failed to load peers: ${e.message}")
        } finally {
            isLoading = false
        }
    }

    fun showSnackbar(message: String) {
        scope.launch {
            snackbarHostState.showSnackbar(message)
        }
    }

    suspend fun pairPeer(peer: IpcModels.PeerInfo) {
        isLoading = true
        try {
            ipcClient?.let { client ->
                client.pairPeer(peer.peerId, peer.fingerprint)
                showSnackbar("Peer paired: ${peer.name}")
            } else if (isSimulation) {
                showSnackbar("Simulation: Peer paired: ${peer.name}")
            }
            showPairDialog = false
        } catch (e: Exception) {
            showSnackbar("Failed to pair: ${e.message}")
        } finally {
            isLoading = false
        }
    }

    suspend fun unpairPeer(peer: IpcModels.PeerInfo) {
        try {
            ipcClient?.unpairPeer(peer.peerId)
            showSnackbar("Peer unpaired: ${peer.name}")
        } catch (e: Exception) {
            showSnackbar("Failed to unpair: ${e.message}")
        }
    }

    Scaffold(
        snackbarHost = { SnackbarHost(snackbarHostState) },
        topBar = {
            TopAppBar(
                title = { Text("Peers", fontWeight = FontWeight.Bold) },
                colors = TopAppBarDefaults.topAppBarColors(containerColor = androidx.compose.material3.MaterialTheme.colorScheme.surfaceContainer),
                actions = {
                    IconButton(onClick = onNavigateToTransfer) {
                        Icon(Icons.Default.ArrowUpward, contentDescription = "Transfer")
                    }
                    IconButton(onClick = onNavigateToSync) {
                        Icon(Icons.Default.Folder, contentDescription = "Sync")
                    }
                    IconButton(onClick = onNavigateToSettings) {
                        Icon(Icons.Default.Settings, contentDescription = "Settings")
                    }
                }
            )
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

                // Format controls
                Card(
                    modifier = Modifier.fillMaxWidth(),
                    elevation = androidx.compose.material3.CardDefaults.cardElevation(defaultElevation = 1.dp)
                ) {
                    Row(
                        modifier = Modifier.padding(16.dp),
                        horizontalArrangement = Arrangement.spacedBy(16.dp),
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        Text("Format:", fontWeight = FontWeight.Medium)
                        androidx.compose.material3.SegmentedButton(
                            selected = { format == "table" },
                            onClick = { format = "table"; loadData() }
                        ) {
                            Text("Table")
                        }
                        androidx.compose.material3.SegmentedButton(
                            selected = { format == "json" },
                            onClick = { format = "json"; loadData() }
                        ) {
                            Text("JSON")
                        }
                        androidx.compose.material3.SegmentedButton(
                            selected = { format == "quiet" },
                            onClick = { format = "quiet"; loadData() }
                        ) {
                            Text("Quiet")
                        }
                        androidx.compose.foundation.layout.Spacer(modifier = Modifier.weight(1f))
                        androidx.compose.material3.Switch(
                            checked = includeOffline,
                            onCheckedChange = { includeOffline = it; loadData() },
                            colors = androidx.compose.material3.SwitchDefaults.colors(
                                checkedTrackColor = androidx.compose.material3.MaterialTheme.colorScheme.primary,
                                checkedThumbColor = androidx.compose.material3.MaterialTheme.colorScheme.onPrimary
                            )
                        )
                        Text("Show Offline")
                    }
                }

                if (isLoading && peers.isEmpty()) {
                    Box(
                        modifier = Modifier.fillMaxSize(),
                        contentAlignment = Alignment.Center
                    ) {
                        CircularProgressIndicator()
                    }
                } else if (peers.isEmpty()) {
                    Box(
                        modifier = Modifier.fillMaxSize(),
                        contentAlignment = Alignment.Center
                    ) {
                        Column(
                            horizontalAlignment = Alignment.CenterHorizontally
                        ) {
                            Icon(
                                Icons.Default.QrCode,
                                contentDescription = "No peers",
                                tint = androidx.compose.material3.MaterialTheme.colorScheme.onSurfaceVariant.copy(alpha = 0.5f),
                                modifier = Modifier.size(64.dp)
                            )
                            androidx.compose.foundation.layout.Spacer(modifier = Modifier.height(16.dp))
                            Text(
                                "No peers discovered",
                                color = androidx.compose.material3.MaterialTheme.colorScheme.onSurfaceVariant
                            )
                            Text(
                                "Pull to refresh or check discovery settings",
                                color = androidx.compose.material3.MaterialTheme.colorScheme.onSurfaceVariant.copy(alpha = 0.7f),
                                fontSize = 14.sp
                            )
                        }
                    }
                } else {
                    LazyColumn(
                        modifier = Modifier.fillMaxSize(),
                        verticalArrangement = Arrangement.spacedBy(8.dp)
                    ) {
                        itemsIndexed(peers) { index, peer ->
                            PeerCard(
                                peer = peer,
                                index = index,
                                onPair = { pairPeer(peer) },
                                onUnpair = { unpairPeer(peer) },
                                onInfo = { selectedPeer = peer; showPairDialog = true }
                            )
                        }
                    }
                }
            }
        }
    }

    if (showPairDialog && selectedPeer != null) {
        PeerInfoDialog(
            onDismiss = { showPairDialog = false; selectedPeer = null },
            peer = selectedPeer!!,
            onPair = { pairPeer(selectedPeer!!) },
            onUnpair = { unpairPeer(selectedPeer!!) },
            isPaired = selectedPeer!!.isPaired
        )
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun PeerCard(
    peer: IpcModels.PeerInfo,
    index: Int,
    onPair: () -> Unit,
    onUnpair: () -> Unit,
    onInfo: () -> Unit
) {
    val isOnline = peer.isOnline
    val isPaired = peer.isPaired

    Card(
        modifier = Modifier.fillMaxWidth(),
        elevation = androidx.compose.material3.CardDefaults.cardElevation(defaultElevation = 2.dp),
        colors = androidx.compose.material3.CardDefaults.cardColors(
            containerColor = if (!isOnline) androidx.compose.material3.MaterialTheme.colorScheme.surfaceVariant.copy(alpha = 0.5f) else androidx.compose.material3.MaterialTheme.colorScheme.surface
        )
    ) {
        Column(modifier = Modifier.padding(16.dp)) {
            // Header
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = androidx.compose.foundation.layout.Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically
            ) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Box(
                        modifier = Modifier.size(40.dp),
                        contentAlignment = Alignment.Center
                    ) {
                        androidx.compose.foundation.Canvas(modifier = Modifier.size(40.dp)) {
                            val color = if (isOnline) androidx.compose.material3.MaterialTheme.colorScheme.tertiary else androidx.compose.material3.MaterialTheme.colorScheme.onSurfaceVariant.copy(alpha = 0.4f)
                            drawCircle(color, radius = 8.dp.toPx(), center = androidx.compose.ui.geometry.Offset(20.dp.toPx(), 20.dp.toPx()))
                        }
                        if (isPaired) {
                            Icon(
                                Icons.Default.PersonAdd,
                                contentDescription = "Paired",
                                tint = androidx.compose.material3.MaterialTheme.colorScheme.primary,
                                modifier = Modifier.size(20.dp).align(Alignment.BottomEnd)
                            )
                        }
                    }
                    androidx.compose.foundation.layout.Spacer(modifier = Modifier.width(12.dp))
                    Column(crossAxisAlignment = Alignment.Start) {
                        Text(
                            peer.name,
                            fontWeight = FontWeight.Bold,
                            fontSize = 16.sp,
                            color = if (isOnline) androidx.compose.material3.MaterialTheme.colorScheme.onSurface else androidx.compose.material3.MaterialTheme.colorScheme.onSurfaceVariant
                        )
                        Text(
                            peer.fingerprint.take(20) + "...",
                            fontSize = 12.sp,
                            color = androidx.compose.material3.MaterialTheme.colorScheme.onSurfaceVariant
                        )
                    }
                }

                BadgeBox(
                    badge = {
                        Badge(
                            backgroundColor = if (isOnline) androidx.compose.material3.MaterialTheme.colorScheme.tertiaryContainer else androidx.compose.material3.MaterialTheme.colorScheme.surfaceVariant,
                            badgeContent = {
                                Text(
                                    if (isOnline) "ONLINE" else "OFFLINE",
                                    fontSize = 10.sp,
                                    fontWeight = FontWeight.Bold,
                                    color = if (isOnline) androidx.compose.material3.MaterialTheme.colorScheme.onTertiaryContainer else androidx.compose.material3.MaterialTheme.colorScheme.onSurfaceVariant
                                )
                            }
                        ) {}
                    }
                ) {}
            }

            // Details
            androidx.compose.foundation.layout.Spacer(modifier = Modifier.height(12.dp))
            Divider()
            androidx.compose.foundation.layout.Spacer(modifier = Modifier.height(8.dp))

            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(16.dp)
            ) {
                DetailItem("Transports", peer.transports.joinToString(", "))
                DetailItem("Trust", "Level ${peer.trustLevel}")
            }

            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(16.dp)
            ) {
                DetailItem("Capabilities", peer.capabilities.joinToString(", "))
                DetailItem("Last Seen", formatRelativeTime(peer.lastSeen))
            }

            // Actions
            androidx.compose.foundation.layout.Spacer(modifier = Modifier.height(12.dp))
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(8.dp)
            ) {
                if (!isPaired) {
                    Button(onClick = onPair, modifier = Modifier.weight(1f)) {
                        Icon(Icons.Default.PersonAdd, contentDescription = "Pair")
                        androidx.compose.foundation.layout.Spacer(modifier = Modifier.width(4.dp))
                        Text("Pair")
                    }
                } else {
                    Button(
                        onClick = onUnpair,
                        modifier = Modifier.weight(1f),
                        colors = androidx.compose.material3.ButtonDefaults.buttonColors(
                            containerColor = androidx.compose.material3.MaterialTheme.colorScheme.errorContainer,
                            contentColor = androidx.compose.material3.MaterialTheme.colorScheme.onErrorContainer
                        )
                    ) {
                        Icon(Icons.Default.PersonRemove, contentDescription = "Unpair")
                        androidx.compose.foundation.layout.Spacer(modifier = Modifier.width(4.dp))
                        Text("Unpair")
                    }
                }
                Button(onClick = onInfo, modifier = Modifier.weight(1f)) {
                    Icon(Icons.Default.Info, contentDescription = "Info")
                    androidx.compose.foundation.layout.Spacer(modifier = Modifier.width(4.dp))
                    Text("Info")
                }
            }
        }
    }
}

@Composable
fun DetailItem(label: String, value: String) {
    Column(
        modifier = Modifier.weight(1f).fillMaxWidth(),
        crossAxisAlignment = Alignment.Start
    ) {
        Text(label, fontSize = 11.sp, color = androidx.compose.material3.MaterialTheme.colorScheme.onSurfaceVariant)
        Text(value, fontSize = 13.sp, fontWeight = FontWeight.Medium, maxLines = 1, overflow = androidx.compose.ui.text.TextOverflow.Ellipsis)
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun PeerInfoDialog(
    onDismiss: () -> Unit,
    peer: IpcModels.PeerInfo,
    onPair: () -> Unit,
    onUnpair: () -> Unit,
    isPaired: Boolean
) {
    androidx.compose.material3.AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(peer.name, fontWeight = FontWeight.Bold) },
        text = {
            Column(
                modifier = Modifier.padding(16.dp).fillMaxWidth(),
                verticalArrangement = Arrangement.spacedBy(12.dp)
            ) {
                InfoRow("Fingerprint", peer.fingerprint)
                InfoRow("Peer ID", peer.peerId)
                InfoRow("Transports", peer.transports.joinToString(", "))
                InfoRow("Capabilities", peer.capabilities.joinToString(", "))
                InfoRow("Trust Level", "Level ${peer.trustLevel}")
                InfoRow("Status", if (peer.isOnline) "Online" else "Offline")
                InfoRow("Last Seen", formatRelativeTime(peer.lastSeen))
                peer.pairedAt?.let { pairedAt ->
                    InfoRow("Paired At", formatRelativeTime(pairedAt))
                }
            }
        },
        confirmButton = {
            if (isPaired) {
                Button(
                    onClick = { onUnpair(); onDismiss() },
                    colors = androidx.compose.material3.ButtonDefaults.buttonColors(
                        containerColor = androidx.compose.material3.MaterialTheme.colorScheme.errorContainer,
                        contentColor = androidx.compose.material3.MaterialTheme.colorScheme.onErrorContainer
                    )
                ) {
                    Text("Unpair")
                }
            } else {
                Button(onClick = { onPair(); onDismiss() }) {
                    Text("Pair")
                }
            }
        },
        dismissButton = {
            TextButton(onClick = onDismiss) {
                Text("Close")
            }
        }
    )
}

@Composable
fun InfoRow(label: String, value: String) {
    Row(
        modifier = Modifier.fillMaxWidth(),
        horizontalArrangement = androidx.compose.foundation.layout.Arrangement.SpaceBetween
    ) {
        Text(label, color = androidx.compose.material3.MaterialTheme.colorScheme.onSurfaceVariant)
        Text(value, fontWeight = FontWeight.Medium, maxLines = 1, overflow = androidx.compose.ui.text.TextOverflow.Ellipsis)
    }
}

fun formatRelativeTime(timestamp: Long): String {
    val now = System.currentTimeMillis()
    val diff = (now - timestamp) / 1000
    return when {
        diff < 60 -> "${diff}s ago"
        diff < 3600 -> "${diff / 60}m ago"
        diff < 86400 -> "${diff / 3600}h ago"
        else -> "${diff / 86400}d ago"
    }
}