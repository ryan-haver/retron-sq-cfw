################################################################################
#
# retroarch
#
# Buildroot Package Makefile Fragment specifically optimized for Hyperkin
# RetroN SQ (Rockchip RK3128 Cortex-A7 with ARM Mali-400 GPU).
# 
# Enforces raw, direct-to-hardware KMS/DRM display context initialization
# and completely strips out Wayland/Weston/X11 client libraries to prevent
# early-boot dynamic link segmentation faults and recover ~40MB of RAM.
#
# Global libretro platform variable consumed by all libretro-*.mk packages.
# Without this, the Docker container's uname detects Win32, causing -fPIC
# and shared library output (.dll vs .so) mismatches across 40+ cores.
LIBRETRO_PLATFORM = unix
#
################################################################################

RETROARCH_VERSION = 1.16.0
RETROARCH_SITE = $(call github,libretro,RetroArch,v$(RETROARCH_VERSION))
RETROARCH_LICENSE = GPL-3.0
RETROARCH_LICENSE_FILES = COPYING
RETROARCH_DEPENDENCIES = host-pkgconf

# 1. Enforce Low-Level Direct Graphics Rendering via KMS/DRM (mesa3d + libdrm)
ifeq ($(BR2_PACKAGE_MESA3D_OPENGL_EGL),y)
RETROARCH_DEPENDENCIES += mesa3d libdrm
RETROARCH_CONF_OPTS += --enable-kms --enable-egl
else
RETROARCH_CONF_OPTS += --disable-kms --disable-egl
endif

# 2. Bind directly to OpenGL ES (GLES) Hardware Drivers
ifeq ($(BR2_PACKAGE_HAS_LIBGLES),y)
RETROARCH_DEPENDENCIES += libgles
RETROARCH_CONF_OPTS += --enable-opengles
else
RETROARCH_CONF_OPTS += --disable-opengles
endif

# 3. Enable Raw udev Input Driver (Direct /dev/input/event* Access)
ifeq ($(BR2_PACKAGE_HAS_UDEV),y)
RETROARCH_DEPENDENCIES += udev
RETROARCH_CONF_OPTS += --enable-udev
else
RETROARCH_CONF_OPTS += --disable-udev
endif

# 4. Enable Native ALSA Audio (Bypasses PulseAudio/PipeWire overhead)
ifeq ($(BR2_PACKAGE_ALSA_LIB),y)
RETROARCH_DEPENDENCIES += alsa-lib
RETROARCH_CONF_OPTS += --enable-alsa
else
RETROARCH_CONF_OPTS += --disable-alsa
endif

# 5. Core Platform Security: Strictly STRIP out heavy/unstable display interfaces
# This prevents RetroArch from loading Wayland bindings that segfault on boot
RETROARCH_CONF_OPTS += \
	--disable-wayland \
	--disable-x11 \
	--disable-vulkan \
	--disable-qt \
	--disable-dbus \
	--disable-pulse \
	--disable-jack \
	--disable-sdl2

# 6. Toolchain float optimizations matching Cortex-A7 NEON-HF specs
ifeq ($(BR2_ARM_EABIHF),y)
RETROARCH_CONF_OPTS += --enable-floathard
else
RETROARCH_CONF_OPTS += --disable-floathard
endif

# 7. Configure Commands passing cross-compilation environment options
# RetroArch uses a custom 'qb' build system that doesn't inherit standard
# CFLAGS for header checks. Explicitly pass sysroot paths so EGL/GLES/DRM
# headers are discovered during cross-compilation.
define RETROARCH_CONFIGURE_CMDS
	cd $(@D) && \
	$(TARGET_MAKE_ENV) \
	$(TARGET_CONFIGURE_OPTS) \
	CROSS_COMPILE="$(GNU_TARGET_NAME)-" \
	PKG_CONFIG="$(HOST_DIR)/bin/pkg-config" \
	PKG_CONF_PATH="$(HOST_DIR)/bin/pkg-config" \
	CFLAGS="$(TARGET_CFLAGS) --sysroot=$(STAGING_DIR) -DMESA_EGL_NO_X11_HEADERS" \
	LDFLAGS="$(TARGET_LDFLAGS) --sysroot=$(STAGING_DIR)" \
	./configure \
		--prefix=/usr \
		--sysconfdir=/etc \
		--disable-cg \
		$(RETROARCH_CONF_OPTS)
endef

# 8. Build Commands compiling optimized direct-rendering binaries
define RETROARCH_BUILD_CMDS
	$(TARGET_MAKE_ENV) $(MAKE) -C $(@D)
endef

# 9. Installation to target rootfs directories
define RETROARCH_INSTALL_TARGET_CMDS
	$(TARGET_MAKE_ENV) $(MAKE) -C $(@D) DESTDIR=$(TARGET_DIR) install
endef

$(eval $(generic-package))
