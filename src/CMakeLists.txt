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
