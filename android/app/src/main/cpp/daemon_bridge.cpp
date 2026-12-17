#include <jni.h>
#include <string>
#include <android/log.h>
#include <mutex>

#define LOG_TAG "WaslDaemonBridge"
#define LOGI(...) __android_log_print(ANDROID_LOG_INFO, LOG_TAG, __VA_ARGS__)
#define LOGE(...) __android_log_print(ANDROID_LOG_ERROR, LOG_TAG, __VA_ARGS__)

static std::mutex g_mutex;
static bool g_daemonRunning = false;
static std::string g_dataDir;
static std::string g_identityDir;

// Helper to convert jstring to std::string
static std::string jstringToString(JNIEnv* env, jstring jstr) {
    if (!jstr) return "";
    const char* chars = env->GetStringUTFChars(jstr, nullptr);
    std::string result(chars);
    env->ReleaseStringUTFChars(jstr, chars);
    return result;
}

// Helper to convert std::string to jstring
static jstring stringToJstring(JNIEnv* env, const std::string& str) {
    return env->NewStringUTF(str.c_str());
}

// Daemon lifecycle
extern "C" JNIEXPORT jboolean JNICALL
Java_com_wasl_app_daemon_DaemonBridge_nativeStart(JNIEnv* env, jclass clazz, jstring configJson) {
    std::lock_guard<std::mutex> lock(g_mutex);

    std::string config = jstringToString(env, configJson);
    LOGI("Starting daemon with config: %s", config.c_str());

    // Parse config (simplified - in real implementation use JSON parser)
    // For now, just mark as running
    g_daemonRunning = true;

    // TODO: Actually start the WASL daemon core
    // This would involve:
    // 1. Initialize identity store (Android Keystore)
    // 2. Start discovery (mDNS, Wi-Fi Direct, Nearby)
    // 3. Start transport listeners
    // 4. Start sync engine
    // 5. Start telemetry sender

    LOGI("Daemon started successfully (simulation)");
    return JNI_TRUE;
}

extern "C" JNIEXPORT jboolean JNICALL
Java_com_wasl_app_daemon_DaemonBridge_nativeStop(JNIEnv* env, jclass clazz) {
    std::lock_guard<std::mutex> lock(g_mutex);

    if (!g_daemonRunning) {
        return JNI_TRUE;
    }

    LOGI("Stopping daemon");
    g_daemonRunning = false;

    // TODO: Actually stop the WASL daemon core
    // 1. Stop all transfers
    // 2. Stop sync engine
    // 3. Stop discovery
    // 4. Stop transport listeners
    // 5. Flush telemetry

    LOGI("Daemon stopped");
    return JNI_TRUE;
}

extern "C" JNIEXPORT jstring JNICALL
Java_com_wasl_app_daemon_DaemonBridge_nativeGetStatus(JNIEnv* env, jclass clazz) {
    std::lock_guard<std::mutex> lock(g_mutex);

    // Return JSON status
    std::string status = R"({
        "version": "0.2.0-sim",
        "uptimeSeconds": 3600,
        "identityFingerprint": "sha256:sim_fingerprint_1234567890",
        "isPaired": true,
        "pairedPeerCount": 2,
        "activeTransfers": 0,
        "queuedTransfers": 0,
        "activeSyncPairs": 1
    })";

    return stringToJstring(env, status);
}

// Identity
extern "C" JNIEXPORT jstring JNICALL
Java_com_wasl_app_daemon_DaemonBridge_nativeGetIdentity(JNIEnv* env, jclass clazz) {
    std::string identity = R"({
        "fingerprint": "sha256:sim_fingerprint_1234567890",
        "publicKey": "sim_public_key_1234567890",
        "qrCodeData": "wasl://pair?fp=sha256:sim_fingerprint_1234567890&pk=sim_public_key_1234567890"
    })";
    return stringToJstring(env, identity);
}

extern "C" JNIEXPORT jstring JNICALL
Java_com_wasl_app_daemon_DaemonBridge_nativeRegenerateIdentity(JNIEnv* env, jclass clazz) {
    LOGE("Regenerate identity not implemented");
    return stringToJstring(env, R"({"error": "not_implemented"})");
}

extern "C" JNIEXPORT jstring JNICALL
Java_com_wasl_app_daemon_DaemonBridge_nativeExportQrCode(JNIEnv* env, jclass clazz) {
    return stringToJstring(env, "wasl://pair?fp=sha256:sim_fingerprint_1234567890&pk=sim_public_key_1234567890");
}

extern "C" JNIEXPORT jboolean JNICALL
Java_com_wasl_app_daemon_DaemonBridge_nativeImportQrCode(JNIEnv* env, jclass clazz, jstring qrData) {
    std::string data = jstringToString(env, qrData);
    LOGI("Import QR code: %s", data.c_str());
    // TODO: Parse QR and add peer
    return JNI_TRUE;
}

// Peers
extern "C" JNIEXPORT jstring JNICALL
Java_com_wasl_app_daemon_DaemonBridge_nativeGetPeers(JNIEnv* env, jclass clazz, jstring format, jboolean includeOffline) {
    std::string fmt = jstringToString(env, format);
    bool offline = includeOffline;

    std::string peers = R"([
        {
            "peerId": "sim-peer-1",
            "name": "Simulation Peer Alpha",
            "fingerprint": "sha256:a1b2c3d4e5f6789012345678901234567890abcdef1234567890abcdef123456",
            "transports": ["simulation"],
            "capabilities": ["transfer", "sync", "quick"],
            "trustLevel": 2,
            "lastSeen": 1234567890000,
            "isOnline": true,
            "isPaired": false,
            "pairedAt": null
        },
        {
            "peerId": "sim-peer-2",
            "name": "Simulation Peer Beta",
            "fingerprint": "sha256:b2c3d4e5f6789012345678901234567890abcdef1234567890abcdef1234567",
            "transports": ["simulation"],
            "capabilities": ["transfer", "sync"],
            "trustLevel": 1,
            "lastSeen": 1234567890000,
            "isOnline": true,
            "isPaired": false,
            "pairedAt": null
        }
    ])";

    return stringToJstring(env, peers);
}

extern "C" JNIEXPORT jboolean JNICALL
Java_com_wasl_app_daemon_DaemonBridge_nativePairPeer(JNIEnv* env, jclass clazz, jstring peerId, jstring fingerprint, jint trustLevel) {
    std::string pid = jstringToString(env, peerId);
    std::string fp = jstringToString(env, fingerprint);
    LOGI("Pair peer: %s, fp: %s, trust: %d", pid.c_str(), fp.c_str(), trustLevel);
    return JNI_TRUE;
}

extern "C" JNIEXPORT jboolean JNICALL
Java_com_wasl_app_daemon_DaemonBridge_nativeUnpairPeer(JNIEnv* env, jclass clazz, jstring peerId) {
    std::string pid = jstringToString(env, peerId);
    LOGI("Unpair peer: %s", pid.c_str());
    return JNI_TRUE;
}

// Transfers
extern "C" JNIEXPORT jstring JNICALL
Java_com_wasl_app_daemon_DaemonBridge_nativeStartTransfer(JNIEnv* env, jclass clazz, jstring peerId, jstring filesJson, jint priority) {
    std::string pid = jstringToString(env, peerId);
    std::string files = jstringToString(env, filesJson);
    LOGI("Start transfer to %s, files: %s, priority: %d", pid.c_str(), files.c_str(), priority);

    std::string transferId = "xfer_" + std::to_string(time(nullptr));
    std::string result = "{\"transferId\": \"" + transferId + "\"}";
    return stringToJstring(env, result);
}

extern "C" JNIEXPORT jboolean JNICALL
Java_com_wasl_app_daemon_DaemonBridge_nativeCancelTransfer(JNIEnv* env, jclass clazz, jstring transferId) {
    std::string tid = jstringToString(env, transferId);
    LOGI("Cancel transfer: %s", tid.c_str());
    return JNI_TRUE;
}

extern "C" JNIEXPORT jstring JNICALL
Java_com_wasl_app_daemon_DaemonBridge_nativeGetTransfers(JNIEnv* env, jclass clazz, jstring status, jint limit) {
    std::string transfers = R"([])";
    return stringToJstring(env, transfers);
}

// Sync
extern "C" JNIEXPORT jstring JNICALL
Java_com_wasl_app_daemon_DaemonBridge_nativeCreateSyncPair(JNIEnv* env, jclass clazz, jstring name, jstring sourcePath, jstring destinationPeerId, jstring policy, jint checkpointInterval) {
    std::string pairId = "sync_" + std::to_string(time(nullptr));
    std::string result = "{\"pairId\": \"" + pairId + "\"}";
    return stringToJstring(env, result);
}

extern "C" JNIEXPORT jboolean JNICALL
Java_com_wasl_app_daemon_DaemonBridge_nativeStartSync(JNIEnv* env, jclass clazz, jstring pairId) {
    std::string pid = jstringToString(env, pairId);
    LOGI("Start sync: %s", pid.c_str());
    return JNI_TRUE;
}

extern "C" JNIEXPORT jboolean JNICALL
Java_com_wasl_app_daemon_DaemonBridge_nativePauseSync(JNIEnv* env, jclass clazz, jstring pairId) {
    return JNI_TRUE;
}

extern "C" JNIEXPORT jboolean JNICALL
Java_com_wasl_app_daemon_DaemonBridge_nativeResumeSync(JNIEnv* env, jclass clazz, jstring pairId) {
    return JNI_TRUE;
}

extern "C" JNIEXPORT jboolean JNICALL
Java_com_wasl_app_daemon_DaemonBridge_nativeDeleteSyncPair(JNIEnv* env, jclass clazz, jstring pairId) {
    return JNI_TRUE;
}

extern "C" JNIEXPORT jstring JNICALL
Java_com_wasl_app_daemon_DaemonBridge_nativeGetSyncPairs(JNIEnv* env, jclass clazz) {
    return stringToJstring(env, R"([])");
}

extern "C" JNIEXPORT jstring JNICALL
Java_com_wasl_app_daemon_DaemonBridge_nativeGetSyncStatus(JNIEnv* env, jclass clazz, jstring pairId) {
    return stringToJstring(env, R"({"error": "not_found"})");
}

// Quick
extern "C" JNIEXPORT jboolean JNICALL
Java_com_wasl_app_daemon_DaemonBridge_nativeSendQuick(JNIEnv* env, jclass clazz, jstring peerId, jstring content, jstring type) {
    return JNI_TRUE;
}

// Settings
extern "C" JNIEXPORT jstring JNICALL
Java_com_wasl_app_daemon_DaemonBridge_nativeGetSettings(JNIEnv* env, jclass clazz) {
    std::string settings = R"({
        "transportCandidateOrder": ["mdns", "lan", "wifi_direct", "nearby", "bluetooth"],
        "certPin": null,
        "relayEnabled": false,
        "discoveryMdns": true,
        "discoveryWifiDirect": true,
        "advertiseInterval": 10,
        "telemetryEnabled": false,
        "telemetryGatewayUrl": null,
        "telemetryBatchFlush": true,
        "syncCheckpointInterval": 30,
        "logLevel": "INFO"
    })";
    return stringToJstring(env, settings);
}

extern "C" JNIEXPORT jboolean JNICALL
Java_com_wasl_app_daemon_DaemonBridge_nativeUpdateSettings(JNIEnv* env, jclass clazz, jstring settingsJson) {
    return JNI_TRUE;
}

// Telemetry
extern "C" JNIEXPORT jstring JNICALL
Java_com_wasl_app_daemon_DaemonBridge_nativeGetTelemetryStatus(JNIEnv* env, jclass clazz) {
    std::string status = R"({
        "enabled": false,
        "zeroCloudMode": true,
        "gatewayUrl": null,
        "pendingReports": 0,
        "lastFlushAt": null,
        "nextFlushAt": null,
        "batchSize": 0,
        "maxBatchSize": 100
    })";
    return stringToJstring(env, status);
}

// Logs
extern "C" JNIEXPORT jstring JNICALL
Java_com_wasl_app_daemon_DaemonBridge_nativeGetLogs(JNIEnv* env, jclass clazz, jint lines, jstring level) {
    return stringToJstring(env, R"([])");
}

// Version
extern "C" JNIEXPORT jstring JNICALL
Java_com_wasl_app_daemon_DaemonBridge_nativeGetVersion(JNIEnv* env, jclass clazz) {
    std::string version = R"({
        "appVersion": "0.2.0-sim",
        "daemonVersion": "0.2.0-sim",
        "protocolVersion": "1",
        "buildType": "simulation"
    })";
    return stringToJstring(env, version);
}