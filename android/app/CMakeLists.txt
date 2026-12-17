cmake_minimum_required(VERSION 3.22)
project("wasl_daemon" LANGUAGES CXX)

# JNI bridge sources
add_library(wasl_daemon SHARED
    ../daemon/jni/daemon_bridge.cpp
    ../daemon/jni/ipc_client.cpp
)

# Find log library
find_library(log_lib log)
find_library(android_lib android)

target_link_libraries(wasl_daemon
    ${log_lib}
    ${android_lib}
)

# Include directories
target_include_directories(wasl_daemon PRIVATE
    ${CMAKE_SOURCE_DIR}/../daemon/jni
)

# C++ standard
set_target_properties(wasl_daemon PROPERTIES
    CXX_STANDARD 17
    CXX_STANDARD_REQUIRED ON
    ANDROID_STL c++_shared
)