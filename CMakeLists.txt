cmake_minimum_required(VERSION 3.25)

project(panja-bridge VERSION 0.1.0 LANGUAGES CXX)

# ---------------------------------------------------------------------------
# C++ standard
# ---------------------------------------------------------------------------
set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

# ---------------------------------------------------------------------------
# Default build type
# ---------------------------------------------------------------------------
if(NOT CMAKE_BUILD_TYPE)
    set(CMAKE_BUILD_TYPE Debug CACHE STRING "Build type" FORCE)
endif()

# ---------------------------------------------------------------------------
# Output directories
# ---------------------------------------------------------------------------
set(CMAKE_RUNTIME_OUTPUT_DIRECTORY ${CMAKE_BINARY_DIR}/bin)
set(CMAKE_LIBRARY_OUTPUT_DIRECTORY ${CMAKE_BINARY_DIR}/lib)
set(CMAKE_ARCHIVE_OUTPUT_DIRECTORY ${CMAKE_BINARY_DIR}/lib)

# ---------------------------------------------------------------------------
# Options
# ---------------------------------------------------------------------------
option(BUILD_TESTING "Build tests" ON)

# ---------------------------------------------------------------------------
# External dependencies via FetchContent
# ---------------------------------------------------------------------------
include(FetchContent)

# Fetch nlohmann/json v3.11.3 (used by panja-sim --config).
FetchContent_Declare(
    nlohmann_json
    GIT_REPOSITORY https://github.com/nlohmann/json.git
    GIT_TAG        v3.11.3
    SYSTEM
)
set(JSON_BuildTests OFF CACHE BOOL "" FORCE)
set(JSON_Install    OFF CACHE BOOL "" FORCE)
FetchContent_MakeAvailable(nlohmann_json)

if(BUILD_TESTING)
    # Fetch GoogleTest v1.14.0 for reproducible, self-contained builds.
    FetchContent_Declare(
        googletest
        GIT_REPOSITORY https://github.com/google/googletest.git
        GIT_TAG        v1.14.0
        OVERRIDE_FIND_PACKAGE
        SYSTEM
    )
    set(gtest_force_shared_crt ON CACHE BOOL "" FORCE)
    set(INSTALL_GTEST OFF CACHE BOOL "" FORCE)
    FetchContent_MakeAvailable(googletest)

    # macOS ships an older system GTest in /usr/local/include.  On Apple
    # platforms, AppleClang adds /usr/local/include to the implicit system
    # search path even when FetchContent GTest is requested via -isystem,
    # causing the system GTest headers to be included transitively.  Those
    # older headers contain a char8_t→char32_t implicit cast that triggers
    # -Wcharacter-conversion under C++20.
    #
    # Suppress that warning on the GTest targets themselves (third-party
    # code only) so the build remains clean.
    if(CMAKE_CXX_COMPILER_ID MATCHES "AppleClang|Clang|GNU")
        foreach(_t gtest gtest_main gmock gmock_main)
            if(TARGET ${_t})
                target_compile_options(${_t} PRIVATE -Wno-character-conversion)
            endif()
        endforeach()
    endif()

    enable_testing()
    include(GoogleTest)
endif()

# ---------------------------------------------------------------------------
# Compiler warnings — applied only to our own targets via an INTERFACE lib.
# We deliberately do NOT use add_compile_options() so that FetchContent
# dependencies (e.g. GoogleTest) are not compiled with -Werror.
#
# NOTE: -Wno-character-conversion is added to suppress a false-positive
# triggered by the system-installed GTest headers on macOS under C++20.
# Our own code never performs unsafe char8_t ↔ char32_t casts.
# ---------------------------------------------------------------------------
add_library(panja_warnings INTERFACE)

if(MSVC)
    target_compile_options(panja_warnings INTERFACE /W4 /WX)
else()
    target_compile_options(panja_warnings INTERFACE
        -Wall -Wextra -Wpedantic -Werror
        $<$<CXX_COMPILER_ID:AppleClang>:-Wno-character-conversion>
    )
    if(CMAKE_BUILD_TYPE STREQUAL "Debug")
        target_compile_options(panja_warnings INTERFACE
            -fsanitize=address -fsanitize=undefined
        )
        target_link_options(panja_warnings INTERFACE
            -fsanitize=address -fsanitize=undefined
        )
    endif()
endif()

# ---------------------------------------------------------------------------
# Subdirectories
# ---------------------------------------------------------------------------
add_subdirectory(src)

if(BUILD_TESTING)
    add_subdirectory(tests)
endif()
