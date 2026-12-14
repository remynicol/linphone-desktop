cmake_minimum_required(VERSION 3.22)

if(CMAKE_SOURCE_DIR STREQUAL CMAKE_CURRENT_SOURCE_DIR)
    project(LinphoneDesktopTests LANGUAGES CXX)
    enable_testing()
endif()

add_executable(linphone-desktop-recording-settings-test recording-settings-test.cpp)
target_compile_features(linphone-desktop-recording-settings-test PRIVATE cxx_std_17)
target_include_directories(linphone-desktop-recording-settings-test PRIVATE ../Linphone)
add_test(NAME desktop-recording-settings COMMAND linphone-desktop-recording-settings-test)
