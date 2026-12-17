# WASL ProGuard Rules for Release Build

# Keep JNI bridge classes and native methods
-keep class com.wasl.app.daemon.** { *; }
-keep class com.wasl.app.ipc.** { *; }

# Keep UI classes for Compose
-keep class com.wasl.app.ui.** { *; }

# Keep Application and Activity
-keep class com.wasl.app.WaslApplication { *; }
-keep class com.wasl.app.MainActivity { *; }

# Keep Service and Receiver
-keep class com.wasl.app.daemon.DaemonService { *; }
-keep class com.wasl.app.daemon.BootReceiver { *; }

# Keep IPC models
-keep class com.wasl.app.ipc.IpcModels.** { *; }
-keep class com.wasl.app.ipc.IpcRequest { *; }
-keep class com.wasl.app.ipc.IpcResponse { *; }

# Keep utility classes
-keep class com.wasl.app.util.** { *; }

# Kotlinx Coroutines
-dontwarn kotlinx.coroutines.**
-keep class kotlinx.coroutines.** { *; }

# Kotlinx Serialization
-dontwarn kotlinx.serialization.**
-keep class kotlinx.serialization.** { *; }

# ZXing
-dontwarn com.google.zxing.**
-dontwarn com.journeyapps.**
-keep class com.google.zxing.** { *; }
-keep class com.journeyapps.** { *; }

# Compose
-dontwarn androidx.compose.**
-keep class androidx.compose.** { *; }

# Security Crypto
-dontwarn androidx.security.crypto.**
-keep class androidx.security.crypto.** { *; }

# Native library loading
-keep class java.lang.System { *; }