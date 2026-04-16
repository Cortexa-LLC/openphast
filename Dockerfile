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
        clang \
        clang-tidy \
        git \
        ca-certificates \
        curl \
        gpg \
    && rm -rf /var/lib/apt/lists/*

# Ubuntu 22.04 ships cmake 3.22; project requires 3.25+. Install from Kitware APT.
RUN curl -fsSL https://apt.kitware.com/keys/kitware-archive-latest.asc \
        | gpg --dearmor -o /usr/share/keyrings/kitware-archive-keyring.gpg \
    && echo 'deb [signed-by=/usr/share/keyrings/kitware-archive-keyring.gpg] https://apt.kitware.com/ubuntu/ jammy main' \
        > /etc/apt/sources.list.d/kitware.list \
    && apt-get update \
    && apt-get install -y --no-install-recommends cmake \
    && rm -rf /var/lib/apt/lists/*

# Use clang as the default C/C++ compiler
ENV CC=clang
ENV CXX=clang++

WORKDIR /src

# Copy CMake configuration and source
COPY CMakeLists.txt ./
COPY src/ ./src/
# Simulator sources needed by panja-sim even when BUILD_TESTING=OFF
# (src/CMakeLists.txt compiles them directly into the binary in that case)
COPY tests/simulator/ ./tests/simulator/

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
# Stage 2: runtime — panja-bridge daemon only
# ---------------------------------------------------------------------------
FROM ubuntu:22.04 AS runtime

RUN apt-get update && apt-get install -y --no-install-recommends \
        libstdc++6 \
        libgcc-s1 \
        iproute2 \
    && rm -rf /var/lib/apt/lists/*

COPY --from=builder /src/build/bin/panja-bridge /usr/local/bin/panja-bridge

EXPOSE 4196

ENTRYPOINT ["/usr/local/bin/panja-bridge"]
CMD ["lo", "02:00:00:00:00:01", "0.0.0.0", "4196"]

# ---------------------------------------------------------------------------
# Stage 3: runtime-sim — panja-sim simulator binary only
# ---------------------------------------------------------------------------
FROM ubuntu:22.04 AS runtime-sim

RUN apt-get update && apt-get install -y --no-install-recommends \
        libstdc++6 \
        libgcc-s1 \
        iproute2 \
    && rm -rf /var/lib/apt/lists/*

COPY --from=builder /src/build/bin/panja-sim /usr/local/bin/panja-sim

ENTRYPOINT ["/usr/local/bin/panja-sim"]
CMD ["--iface", "lo", "--devices", "RL8:1:1,IMS:1:2,AS16:1:3"]
