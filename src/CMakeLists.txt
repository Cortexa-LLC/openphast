# panja-bridge source
# ---------------------------------------------------------------------------
# Library — core logic (will grow as protocol code is added)
# ---------------------------------------------------------------------------
add_library(panja-bridge-lib STATIC
    panja/version.cpp
    panja/ipx_socket.cpp
    panja/device_registry.cpp
    panja/ipx_port.cpp
    panja/protocol.cpp
    panja/tcp_server.cpp
    panja/panja_bridge.cpp
)

target_include_directories(panja-bridge-lib
    PUBLIC
        ${CMAKE_SOURCE_DIR}/src
)

target_link_libraries(panja-bridge-lib
    PUBLIC
        panja_warnings
)

# ---------------------------------------------------------------------------
# Executable
# ---------------------------------------------------------------------------
add_executable(panja-bridge
    main.cpp
)

target_link_libraries(panja-bridge
    PRIVATE
        panja-bridge-lib
)

# ---------------------------------------------------------------------------
# panja-sim — standalone simulator binary
# Reuses the PanjaSimulator library from tests/simulator/ so the same code
# is exercised by unit/integration tests and by the binary.
# ---------------------------------------------------------------------------
add_executable(panja-sim
    simulator/main.cpp
    simulator/sim_config.cpp
)

target_include_directories(panja-sim
    PRIVATE
        ${CMAKE_SOURCE_DIR}/src       # panja/... headers
        ${CMAKE_SOURCE_DIR}/tests     # simulator/panja_simulator.h
)

# panja-sim depends on panja-simulator (built in tests/) — only when
# BUILD_TESTING is ON.  If testing is off we compile the simulator sources
# directly into the binary so the simulator remains usable standalone.
if(BUILD_TESTING)
    target_link_libraries(panja-sim
        PRIVATE
            panja-simulator          # provides libpanja-simulator.a
            panja-bridge-lib         # transitive via panja-simulator, but explicit
            panja_warnings
            nlohmann_json::nlohmann_json
    )
else()
    # Compile simulator sources directly when tests are disabled.
    target_sources(panja-sim PRIVATE
        ${CMAKE_SOURCE_DIR}/tests/simulator/panja_simulator.cpp
    )
    target_link_libraries(panja-sim
        PRIVATE
            panja-bridge-lib
            panja_warnings
            nlohmann_json::nlohmann_json
    )
endif()

