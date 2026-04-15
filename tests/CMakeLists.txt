# panja-bridge tests

# ---------------------------------------------------------------------------
# Unit-test executable (no root required)
# ---------------------------------------------------------------------------
add_executable(panja-bridge-tests
    unit/test_version.cpp
    unit/test_packet_structs.cpp
    unit/test_ipx_socket.cpp
    unit/test_device_registry.cpp
    unit/test_ipx_port.cpp
    unit/test_protocol.cpp
    unit/test_tcp_server.cpp
    unit/test_panja_bridge.cpp
)

target_link_libraries(panja-bridge-tests
    PRIVATE
        panja-bridge-lib
        panja_warnings
        GTest::gtest_main
)

# Automatically register test cases found by GoogleTest
gtest_discover_tests(panja-bridge-tests)

# ---------------------------------------------------------------------------
# Simulator library (test-only, depends on panja-bridge-lib for IpxSocket)
# ---------------------------------------------------------------------------
add_library(panja-simulator STATIC
    simulator/panja_simulator.cpp
)

target_include_directories(panja-simulator
    PUBLIC
        ${CMAKE_CURRENT_SOURCE_DIR}  # so tests include "simulator/panja_simulator.h"
)

target_link_libraries(panja-simulator
    PUBLIC
        panja-bridge-lib
    PRIVATE
        panja_warnings
)

# ---------------------------------------------------------------------------
# Integration-test executable (requires root / CAP_NET_RAW at runtime)
# ---------------------------------------------------------------------------
add_executable(panja-bridge-integration-tests
    integration/test_simulator_integration.cpp
)

target_link_libraries(panja-bridge-integration-tests
    PRIVATE
        panja-simulator      # transitively brings in panja-bridge-lib
        panja_warnings
        GTest::gtest_main
)

# Register integration tests — they GTEST_SKIP themselves when not root.
gtest_discover_tests(panja-bridge-integration-tests)
