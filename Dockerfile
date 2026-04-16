# =============================================================================
# Dockerfile — panja-bridge daemon (multi-stage)
#
# Stage 1 (builder): Compiles panja-bridge from source using clang/cmake.
# Stage 2 (runtime): Minimal Ubuntu image containing only the binary.
#
# The runtime container requires CAP_NET_RAW (AF_PACKET raw sockets).
# Grant it via docker-compose.yml cap_add or --cap-add=NET_RAW at runtime.
# =============================================================================

# ---------------------------------------------------------------------------
# Stage 1: builder
# ---------------------------------------------------------------------------
FROM ubuntu:22.04 AS builder

# Avoid interactive prompts during apt-get
ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential \
        cmake \
        clang \
        clang-tidy \
        git \
        ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# Use clang as the default C/C++ compiler
ENV CC=clang
ENV CXX=clang++

WORKDIR /src

# Copy CMake configuration and source
COPY CMakeLists.txt ./
COPY src/ ./src/

# Configure — tests disabled to keep build fast and avoid GoogleTest network fetch
RUN cmake -B build \
        -DCMAKE_BUILD_TYPE=Release \
        -DCMAKE_C_COMPILER=clang \
        -DCMAKE_CXX_COMPILER=clang++ \
        -DBUILD_TESTING=OFF \
        -DCMAKE_RUNTIME_OUTPUT_DIRECTORY=/src/build/bin

# Compile
RUN cmake --build build --config Release -- -j"$(nproc)"

# ---------------------------------------------------------------------------
# Stage 2: runtime
# ---------------------------------------------------------------------------
FROM ubuntu:22.04 AS runtime

# Minimal runtime dependencies (libstdc++ is covered by g++ base libs)
RUN apt-get update && apt-get install -y --no-install-recommends \
        libstdc++6 \
        libgcc-s1 \
        iproute2 \
    && rm -rf /var/lib/apt/lists/*

COPY --from=builder /src/build/bin/panja-bridge /usr/local/bin/panja-bridge

# Expose default TCP port used by the bridge (HA connects here)
EXPOSE 4196

# Default entrypoint; override CMD arguments in docker-compose or at runtime.
# Usage: panja-bridge <interface> <host-mac> [<tcp-addr> [<tcp-port>]]
ENTRYPOINT ["/usr/local/bin/panja-bridge"]
CMD ["eth0", "00:00:00:00:00:00", "0.0.0.0", "4196"]
