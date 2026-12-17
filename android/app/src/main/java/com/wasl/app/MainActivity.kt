package com.wasl.app

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.material3.Surface
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.lifecycle.lifecycleScope
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.rememberNavController
import com.wasl.app.ui.theme.WaslTheme
import com.wasl.app.ui.screens.TransferScreen
import com.wasl.app.ui.screens.SyncScreen
import com.wasl.app.ui.screens.PeersScreen
import com.wasl.app.ui.screens.SettingsScreen
import kotlinx.coroutines.launch

class MainActivity : ComponentActivity() {

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        setContent {
            WaslTheme {
                Surface(
                    modifier = androidx.compose.ui.Modifier.fillMaxSize(),
                    color = androidx.compose.material3.MaterialTheme.colorScheme.background
                ) {
                    WaslNavHost()
                }
            }
        }
    }
}

@androidx.compose.runtime.Composable
fun WaslNavHost() {
    val navController = rememberNavController()
    val (application) = androidx.compose.ui.platform.LocalContext.current.getApplicationContext() as? WaslApplication

    NavHost(navController, startDestination = "transfer") {
        composable("transfer") {
            TransferScreen(
                onNavigateToPeers = { navController.navigate("peers") },
                onNavigateToSync = { navController.navigate("sync") },
                onNavigateToSettings = { navController.navigate("settings") },
                ipcClient = application?.ipcClient,
                simulationManager = application?.simulationManager
            )
        }
        composable("sync") {
            SyncScreen(
                onNavigateToTransfer = { navController.navigate("transfer") },
                onNavigateToPeers = { navController.navigate("peers") },
                onNavigateToSettings = { navController.navigate("settings") },
                ipcClient = application?.ipcClient,
                simulationManager = application?.simulationManager
            )
        }
        composable("peers") {
            PeersScreen(
                onNavigateToTransfer = { navController.navigate("transfer") },
                onNavigateToSync = { navController.navigate("sync") },
                onNavigateToSettings = { navController.navigate("settings") },
                ipcClient = application?.ipcClient,
                simulationManager = application?.simulationManager
            )
        }
        composable("settings") {
            SettingsScreen(
                onNavigateToTransfer = { navController.navigate("transfer") },
                onNavigateToSync = { navController.navigate("sync") },
                onNavigateToPeers = { navController.navigate("peers") },
                ipcClient = application?.ipcClient,
                preferencesManager = application?.preferencesManager,
                simulationManager = application?.simulationManager
            )
        }
    }
}