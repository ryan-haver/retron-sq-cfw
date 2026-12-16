# Retron SQ CFW Build Environment
# Based on Ubuntu 20.04 LTS for Buildroot compatibility
#
# Default SDK with Ethernet tools: docker build -t retron-sq-build ./docker
# Standard --no-usb-ethernet repack only: docker build --target packaging -t retron-sq-build:packaging ./docker
#
FROM ubuntu:20.04 AS packaging

# Prevent interactive prompts during package installation
ENV DEBIAN_FRONTEND=noninteractive
ENV TZ=UTC

# Minimal packaging tools for the Standard comparison build.
RUN apt-get update && apt-get install -y --no-install-recommends \
    bash binutils coreutils e2fsprogs fakeroot gdisk grep mawk python3 squashfs-tools \
    && apt-get clean && rm -rf /var/lib/apt/lists/*
WORKDIR /workspace
RUN useradd -m -s /bin/bash builder && \
    mkdir -p /tmp/buildroot-build && \
    chown builder:builder /workspace /tmp/buildroot-build
USER builder
CMD ["/bin/bash"]

FROM packaging AS sdk
USER root
ENV LANG=en_US.UTF-8
ENV LANGUAGE=en_US:en
ENV LC_ALL=en_US.UTF-8

# Install build dependencies for Rockchip Buildroot
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates \
    locales \
    # Core build tools
    build-essential \
    gcc \
    g++ \
    make \
    cmake \
    automake \
    autoconf \
    libtool \
    pkg-config \
    # Cross-compilation
    gcc-arm-linux-gnueabihf \
    g++-arm-linux-gnueabihf \
    # Kernel/bootloader tools
    bc \
    bison \
    flex \
    libssl-dev \
    libncurses5-dev \
    libncursesw5-dev \
    device-tree-compiler \
    u-boot-tools \
    lzop \
    # Filesystem tools
    dosfstools \
    mtools \
    parted \
    kpartx \
    # Python (for Buildroot/scripts)
    python3-pip \
    python-is-python3 \
    # Version control
    git \
    subversion \
    # Compression
    zip \
    unzip \
    gzip \
    bzip2 \
    xz-utils \
    lzma \
    cpio \
    # Network tools (for downloads)
    wget \
    curl \
    rsync \
    # Misc utilities
    file \
    patch \
    texinfo \
    gettext \
    libglib2.0-dev \
    libpixman-1-dev \
    dos2unix \
    # Additional libraries for Buildroot packages
    libfdt-dev \
    libelf-dev \
    libmpc-dev \
    libgmp-dev \
    libmpfr-dev \
    zlib1g-dev \
    # For host tools
    graphviz \
    python3-matplotlib \
    # Cleanup
    && locale-gen en_US.UTF-8 && apt-get clean \
    && rm -rf /var/lib/apt/lists/*

USER builder

# Default command
CMD ["/bin/bash"]
