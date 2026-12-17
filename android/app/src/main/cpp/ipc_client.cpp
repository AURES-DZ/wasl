#include <jni.h>
#include <string>
#include <android/log.h>
#include <mutex>
#include <thread>
#include <chrono>

#define LOG_TAG "WaslIpcClient"
#define LOGI(...) __android_log_print(ANDROID_LOG_INFO, LOG_TAG, __VA_ARGS__)
#define LOGE(...) __android_log_print(ANDROID_LOG_ERROR, LOG_TAG, __VA_ARGS__)

static std::mutex g_mutex;
static bool g_connected = false;
static JavaVM* g_jvm = nullptr;

// JNI_OnLoad to cache JavaVM
JNIEXPORT jint JNICALL JNI_OnLoad(JavaVM* vm, void* reserved) {
    g_jvm = vm;
    LOGI("JNI_OnLoad: JavaVM cached");
    return JNI_VERSION_1_6;
}

// Helper to get JNIEnv for current thread
static JNIEnv* getEnv() {
    JNIEnv* env = nullptr;
    if (g_jvm->GetEnv(reinterpret_cast<void**>(&env), JNI_VERSION_1_6) != JNI_OK) {
        if (g_jvm->AttachCurrentThread(&env, nullptr) != JNI_OK) {
            return nullptr;
        }
    }
    return env;
}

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

// IPC Client implementation for communicating with the daemon service
// This provides an alternative to the Messenger-based IPC for native code

extern "C" JNIEXPORT jboolean JNICALL
Java_com_wasl_app_ipc_IpcClient_nativeConnect(JNIEnv* env, jclass clazz) {
    std::lock_guard<std::mutex> lock(g_mutex);
    g_connected = true;
    LOGI("IPC client connected");
    return JNI_TRUE;
}

extern "C" JNIEXPORT void JNICALL
Java_com_wasl_app_ipc_IpcClient_nativeDisconnect(JNIEnv* env, jclass clazz) {
    std::lock_guard<std::mutex> lock(g_mutex);
    g_connected = false;
    LOGI("IPC client disconnected");
}

extern "C" JNIEXPORT jboolean JNICALL
Java_com_wasl_app_ipc_IpcClient_nativeIsConnected(JNIEnv* env, jclass clazz) {
    std::lock_guard<std::mutex> lock(g_mutex);
    return g_connected ? JNI_TRUE : JNI_FALSE;
}

// Send request to daemon via Messenger (called from Kotlin, but can be invoked from native)
// This is a placeholder - actual implementation uses Messenger from Kotlin side
extern "C" JNIEXPORT jstring JNICALL
Java_com_wasl_app_ipc_IpcClient_nativeSendRequest(JNIEnv* env, jclass clazz, jstring requestJson) {
    std::string request = jstringToString(env, requestJson);
    LOGI("Native IPC send request: %s", request.c_str());

    // In real implementation, this would communicate with the daemon
    // For now, return a mock response
    std::string response = R"({"response_type": "ok", "payload": "{}"})";
    return stringToJstring(env, response);
}