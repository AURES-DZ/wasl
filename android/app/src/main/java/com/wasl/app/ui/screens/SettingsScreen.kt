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
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.material3.icons.Icons
import androidx.compose.material3.icons.filled.ArrowUpward
import androidx.compose.material3.icons.filled.Folder
import androidx.compose.material3.icons.filled.QrCode
import androidx.compose.material3.icons.filled.Settings
import androidx.compose.material3.icons.filled.Fingerprint
import androidx.compose.material3.icons.filled.QrCodeScanner
import androidx.compose.material3.icons.filled.Refresh
import androidx.compose.material3.icons.filled.Key
import androidx.compose.material3.icons.filled.Cloud
import androidx.compose.material3.icons.filled.Sync
import androidx.compose.material3.icons.filled.Article
import androidx.compose.material3.icons.filled.Info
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
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.lifecycleScope
import com.wasl.app.R
import com.wasl.app.ipc.IpcModels
import com.wasl.app.ipc.IpcRequest
import com.wasl.app.ipc.IpcClient
import com.wasl.app.util.PreferencesManager
import com.wasl.app.util.SimulationManager
import kotlinx.coroutines.launch

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun SettingsScreen(
    onNavigateToTransfer: () -> Unit,
    onNavigateToSync: () -> Unit,
    onNavigateToPeers: () -> Unit,
    ipcClient: IpcClient?,
    preferencesManager: PreferencesManager?,
    simulationManager: SimulationManager?
) {
    val snackbarHostState = remember { SnackbarHostState() }
    val scope = rememberCoroutineScope()
    val isSimulation = simulationManager?.isSimulationEnabled == true

    var settings by remember { mutableStateOf<IpcModels.SettingsInfo?>(null) }
    var identity by remember { mutableStateOf<IpcModels.IdentityInfo?>(null) }
    var version by remember { mutableStateOf<IpcModels.VersionInfo?>(null) }
    var isLoading by remember { mutableStateOf(false) }
    var showRegenerateDialog by remember { mutableStateOf(false) }
    var showExportQrDialog by remember { mutableStateOf(false) }
    var qrCodeData by remember { mutableStateOf("") }

    LaunchedEffect(Unit) {
        loadData()
    }

    suspend fun loadData() {
        isLoading = true
        try {
            ipcClient?.let { client ->
                lifecycleScope.launch {
                    val s = client.getSettings()
                    val i = client.getIdentity()
                    val v = client.getVersion()
                    settings = s
                    identity = i
                    version = v
                }
            } else if (isSimulation) {
                settings = IpcModels.SettingsInfo(
                    transportCandidateOrder = listOf("mdns", "lan", "wifi_direct", "nearby", "bluetooth"),
                    certPin = null,
                    relayEnabled = false,
                    discoveryMdns = true,
                    discoveryWifiDirect = true,
                    advertiseInterval = 10,
                    telemetryEnabled = false,
                    telemetryGatewayUrl = null,
                    telemetryBatchFlush = true,
                    syncCheckpointInterval = 30,
                    logLevel = "INFO"
                )
                identity = IpcModels.IdentityInfo(
                    fingerprint = "sha256:sim_fingerprint_${System.currentTimeMillis()}",
                    publicKey = "sim_public_key_${System.currentTimeMillis()}",
                    qrCodeData = "wasl://pair?fp=sha256:sim_fingerprint&pk=sim_public_key"
                )
                version = IpcModels.VersionInfo(
                    appVersion = "0.2.0-sim",
                    daemonVersion = "0.2.0-sim",
                    protocolVersion = "1",
                    buildType = "simulation"
                )
            }
        } catch (e: Exception) {
            showSnackbar("Failed to load settings: ${e.message}")
        } finally {
            isLoading = false
        }
    }

    fun showSnackbar(message: String) {
        scope.launch {
            snackbarHostState.showSnackbar(message)
        }
    }

    suspend fun updateSettings(update: IpcRequest.SettingsUpdate) {
        try {
            ipcClient?.updateSettings(update)
            showSnackbar("Settings saved")
            loadData()
        } catch (e: Exception) {
            showSnackbar("Failed to save: ${e.message}")
        }
    }

    suspend fun regenerateIdentity() {
        isLoading = true
        try {
            ipcClient?.regenerateIdentity()?.let { newIdentity ->
                identity = newIdentity
                showSnackbar("Identity regenerated")
            } ?: showSnackbar("Regenerate not available in simulation")
        } catch (e: Exception) {
            showSnackbar("Failed: ${e.message}")
        } finally {
            isLoading = false
            showRegenerateDialog = false
        }
    }

    suspend fun exportQrCode() {
        try {
            ipcClient?.exportQrCode()?.let { data ->
                qrCodeData = data
                showExportQrDialog = true
            } ?: run {
                qrCodeData = identity?.qrCodeData ?: "wasl://pair?fp=sha256:sim_fingerprint&pk=sim_public_key"
                showExportQrDialog = true
            }
        } catch (e: Exception) {
            showSnackbar("Failed: ${e.message}")
        }
    }

    Scaffold(
        snackbarHost = { SnackbarHost(snackbarHostState) },
        topBar = {
            TopAppBar(
                title = { Text("Settings", fontWeight = FontWeight.Bold) },
                colors = TopAppBarDefaults.topAppBarColors(containerColor = androidx.compose.material3.MaterialTheme.colorScheme.surfaceContainer),
                actions = {
                    IconButton(onClick = onNavigateToTransfer) {
                        Icon(Icons.Default.ArrowUpward, contentDescription = "Transfer")
                    }
                    IconButton(onClick = onNavigateToSync) {
                        Icon(Icons.Default.Folder, contentDescription = "Sync")
                    }
                    IconButton(onClick = onNavigateToPeers) {
                        Icon(Icons.Default.QrCode, contentDescription = "Peers")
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

            LazyColumn(
                modifier = Modifier.fillMaxSize(),
                verticalArrangement = Arrangement.spacedBy(16.dp)
            ) {
                items(listOf("identity", "transport", "discovery", "telemetry", "sync", "logs", "about")) { section ->
                    when (section) {
                        "identity" -> IdentitySection(
                            identity = identity,
                            onRegenerateClick = { showRegenerateDialog = true },
                            onExportQrClick = { exportQrCode() },
                            isLoading = isLoading
                        )
                        "transport" -> TransportSection(
                            settings = settings,
                            onUpdate = { updateSettings(it) },
                            isLoading = isLoading
                        )
                        "discovery" -> DiscoverySection(
                            settings = settings,
                            onUpdate = { updateSettings(it) },
                            isLoading = isLoading
                        )
                        "telemetry" -> TelemetrySection(
                            settings = settings,
                            onUpdate = { updateSettings(it) },
                            isLoading = isLoading
                        )
                        "sync" -> SyncSection(
                            settings = settings,
                            onUpdate = { updateSettings(it) },
                            isLoading = isLoading
                        )
                        "logs" -> LogsSection(
                            onViewLogs = { showSnackbar("Logs viewer not implemented yet") },
                            isLoading = isLoading
                        )
                        "about" -> AboutSection(
                            version = version,
                            isLoading = isLoading
                        )
                    }
                }
            }
        }
    }

    if (showRegenerateDialog) {
        androidx.compose.material3.AlertDialog(
            onDismissRequest = { showRegenerateDialog = false },
            title = { Text("Regenerate Identity", fontWeight = FontWeight.Bold) },
            text = {
                Text(
                    "This will generate a new identity key pair. All existing pairings will be invalidated. Are you sure?",
                    modifier = Modifier.padding(16.dp)
                )
            },
            confirmButton = {
                Button(onClick = { regenerateIdentity() }, enabled = !isLoading) {
                    if (isLoading) CircularProgressIndicator(modifier = Modifier.size(20.dp), color = androidx.compose.material3.MaterialTheme.colorScheme.onPrimary)
                    else Text("Regenerate")
                }
            },
            dismissButton = {
                TextButton(onClick = { showRegenerateDialog = false }) {
                    Text("Cancel")
                }
            }
        )
    }

    if (showExportQrDialog) {
        androidx.compose.material3.AlertDialog(
            onDismissRequest = { showExportQrDialog = false },
            title = { Text("My QR Code", fontWeight = FontWeight.Bold) },
            text = {
                Column(
                    modifier = Modifier.padding(16.dp).fillMaxWidth(),
                    horizontalAlignment = Alignment.CenterHorizontally,
                    verticalArrangement = Arrangement.spacedBy(16.dp)
                ) {
                    // QR Code placeholder
                    Box(
                        modifier = Modifier.size(200.dp)
                            .background(androidx.compose.material3.MaterialTheme.colorScheme.surfaceVariant, RoundedCornerShape(16.dp))
                            .padding(16.dp)
                    ) {
                        Text(
                            "QR Code\n${qrCodeData.take(50)}...",
                            textAlign = TextAlign.Center,
                            color = androidx.compose.material3.MaterialTheme.colorScheme.onSurfaceVariant
                        )
                    }
                    Text(
                        "Scan with another WASL device to pair",
                        fontSize = 12.sp,
                        color = androidx.compose.material3.MaterialTheme.colorScheme.onSurfaceVariant
                    )
                }
            },
            dismissButton = {
                TextButton(onClick = { showExportQrDialog = false }) {
                    Text("Close")
                }
            }
        )
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun IdentitySection(
    identity: IpcModels.IdentityInfo?,
    onRegenerateClick: () -> Unit,
    onExportQrClick: () -> Unit,
    isLoading: Boolean
) {
    SettingsSection(title = "Identity", icon = Icons.Default.Fingerprint) {
        Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
            identity?.let { id ->
                SettingsRow(
                    label = "Fingerprint",
                    value = id.fingerprint,
                    copyable = true
                )
                SettingsRow(
                    label = "Public Key",
                    value = id.publicKey,
                    copyable = true
                )
            }
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(8.dp)
            ) {
                Button(onClick = onRegenerateClick, modifier = Modifier.weight(1f)) {
                    Text("Regenerate")
                }
                Button(onClick = onExportQrClick, modifier = Modifier.weight(1f)) {
                    Icon(Icons.Default.QrCode, contentDescription = "QR")
                    androidx.compose.foundation.layout.Spacer(modifier = Modifier.width(4.dp))
                    Text("Export QR")
                }
            }
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun TransportSection(
    settings: IpcModels.SettingsInfo?,
    onUpdate: (IpcRequest.SettingsUpdate) -> Unit,
    isLoading: Boolean
) {
    SettingsSection(title = "Transport", icon = Icons.Default.Key) {
        Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
            SettingsRow(
                label = "Candidate Order",
                value = settings?.transportCandidateOrder?.joinToString(" → ") ?: "mdns → lan → wifi_direct → nearby → bluetooth"
            )
            SettingsRow(
                label = "Cert Pin (SHA-256)",
                value = settings?.certPin ?: "Not configured"
            )
            SettingsRow(
                label = "Relay Enabled",
                value = if (settings?.relayEnabled == true) "Yes" else "No",
                trailing = {
                    Switch(
                        checked = settings?.relayEnabled == true,
                        onCheckedChange = { onUpdate(IpcRequest.SettingsUpdate(relayEnabled = it)) },
                        enabled = !isLoading
                    )
                }
            )
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun DiscoverySection(
    settings: IpcModels.SettingsInfo?,
    onUpdate: (IpcRequest.SettingsUpdate) -> Unit,
    isLoading: Boolean
) {
    SettingsSection(title = "Discovery", icon = Icons.Default.Refresh) {
        Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
            SettingsRow(
                label = "mDNS",
                trailing = {
                    Switch(
                        checked = settings?.discoveryMdns == true,
                        onCheckedChange = { onUpdate(IpcRequest.SettingsUpdate(discoveryMdns = it)) },
                        enabled = !isLoading
                    )
                }
            )
            SettingsRow(
                label = "Wi-Fi Direct",
                trailing = {
                    Switch(
                        checked = settings?.discoveryWifiDirect == true,
                        onCheckedChange = { onUpdate(IpcRequest.SettingsUpdate(discoveryWifiDirect = it)) },
                        enabled = !isLoading
                    )
                }
            )
            SettingsRow(
                label = "Advertise Interval",
                value = "${settings?.advertiseInterval ?: 10}s"
            )
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun TelemetrySection(
    settings: IpcModels.SettingsInfo?,
    onUpdate: (IpcRequest.SettingsUpdate) -> Unit,
    isLoading: Boolean
) {
    SettingsSection(title = "Telemetry", icon = Icons.Default.Cloud) {
        Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
            SettingsRow(
                label = "Enabled",
                trailing = {
                    Switch(
                        checked = settings?.telemetryEnabled == true,
                        onCheckedChange = { onUpdate(IpcRequest.SettingsUpdate(telemetryEnabled = it)) },
                        enabled = !isLoading
                    )
                }
            )
            SettingsRow(
                label = "Zero-Cloud Mode",
                value = if (settings?.telemetryGatewayUrl == null) "Active (no gateway)" else "Gateway configured",
                trailing = {
                    // Gateway URL input would go here
                }
            )
            SettingsRow(
                label = "Batch Flush",
                trailing = {
                    Switch(
                        checked = settings?.telemetryBatchFlush == true,
                        onCheckedChange = { onUpdate(IpcRequest.SettingsUpdate(telemetryBatchFlush = it)) },
                        enabled = !isLoading
                    )
                }
            )
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun SyncSection(
    settings: IpcModels.SettingsInfo?,
    onUpdate: (IpcRequest.SettingsUpdate) -> Unit,
    isLoading: Boolean
) {
    SettingsSection(title = "Sync", icon = Icons.Default.Sync) {
        Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
            SettingsRow(
                label = "Checkpoint Interval",
                value = "${settings?.syncCheckpointInterval ?: 30}s"
            )
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun LogsSection(
    onViewLogs: () -> Unit,
    isLoading: Boolean
) {
    SettingsSection(title = "Logs", icon = Icons.Default.Article) {
        Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
            SettingsRow(
                label = "Log Level",
                value = "INFO"
            )
            SettingsRow(
                label = "View Recent Logs",
                trailing = {
                    Button(onClick = onViewLogs) {
                        Text("View")
                    }
                }
            )
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun AboutSection(
    version: IpcModels.VersionInfo?,
    isLoading: Boolean
) {
    SettingsSection(title = "About", icon = Icons.Default.Info) {
        Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
            version?.let { v ->
                SettingsRow(label = "App Version", value = v.appVersion)
                SettingsRow(label = "Daemon Version", value = v.daemonVersion)
                SettingsRow(label = "Protocol Version", value = v.protocolVersion)
                SettingsRow(label = "Build Type", value = v.buildType)
            }
            SettingsRow(
                label = "Licenses",
                trailing = {
                    Button(onClick = { /* Open licenses */ }) {
                        Text("View")
                    }
                }
            )
        }
    }
}

@Composable
fun SettingsSection(
    title: String,
    icon: androidx.compose.material3.icons.filled.Icon,
    content: @Composable () -> Unit
) {
    Card(
        modifier = Modifier.fillMaxWidth(),
        elevation = androidx.compose.material3.CardDefaults.cardElevation(defaultElevation = 1.dp)
    ) {
        Column(
            modifier = Modifier.padding(16.dp)
        ) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically
            ) {
                Icon(icon, contentDescription = title, tint = androidx.compose.material3.MaterialTheme.colorScheme.primary)
                androidx.compose.foundation.layout.Spacer(modifier = Modifier.width(12.dp))
                Text(title, fontWeight = FontWeight.Bold, fontSize = 18.sp)
            }
            Divider(modifier = Modifier.padding(top = 8.dp, bottom = 8.dp))
            content()
        }
    }
}

@Composable
fun SettingsRow(
    label: String,
    value: String = "",
    copyable: Boolean = false,
    trailing: @Composable (() -> Unit)? = null
) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 8.dp)
            .clickable(if (copyable) { /* Copy to clipboard */ } else null),
        horizontalArrangement = androidx.compose.foundation.layout.Arrangement.SpaceBetween,
        verticalAlignment = Alignment.CenterVertically
    ) {
        Text(label, fontSize = 14.sp)
        if (value.isNotBlank()) {
            Text(value, fontSize = 14.sp, color = androidx.compose.material3.MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 1, overflow = androidx.compose.ui.text.TextOverflow.Ellipsis)
        }
        trailing?.invoke()
    }
}