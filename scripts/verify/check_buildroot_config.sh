#!/bin/bash
# Audit the generated .config. A defconfig fragment alone cannot prove that
# Kconfig kept the requested options or selected the expected providers.
set -euo pipefail
[[ $# == 1 && -s $1 && -f $1 ]] || { echo "Usage: $0 GENERATED_CONFIG" >&2; exit 2; }
required=(
    BR2_arm BR2_cortex_a7 BR2_ARM_EABIHF BR2_ARM_FPU_NEON_VFPV4
    BR2_TOOLCHAIN_BUILDROOT_GLIBC BR2_KERNEL_HEADERS_4_4 BR2_GCC_VERSION_6_X
    BR2_TOOLCHAIN_BUILDROOT_CXX BR2_INSTALL_LIBSTDCPP
    BR2_PACKAGE_LIBDRM BR2_PACKAGE_MESA3D BR2_PACKAGE_MESA3D_OPENGL_EGL
    BR2_PACKAGE_MESA3D_OPENGL_ES BR2_PACKAGE_HAS_LIBGLES
    BR2_PACKAGE_EUDEV BR2_PACKAGE_HAS_UDEV BR2_PACKAGE_ALSA_LIB
    BR2_PACKAGE_RETROARCH BR2_PACKAGE_LIBRETRO_GPSP BR2_PACKAGE_LIBRETRO_GAMBATTE
    BR2_PACKAGE_LIBRETRO_FCEUMM BR2_PACKAGE_LIBRETRO_SNES9X2005
    BR2_TARGET_ROOTFS_SQUASHFS BR2_TARGET_ROOTFS_SQUASHFS4_GZIP
)
awk -v options="${required[*]}" '
    BEGIN {
        n=split(options, keys, " ")
        for (i=1; i<=n; i++) expected[keys[i]]="y"
    }
    /^BR2_[a-zA-Z0-9_]+=/ {
        k=substr($0, 1, index($0, "=")-1)
        if (k in expected) {
            count[k]++
            values[k]=substr($0,length(k)+2)
        }
    }
    END {
        for (i=1; i<=n; i++) {
            k=keys[i]
            if (count[k]!=1 || values[k]!=expected[k]) {
                print "Missing, conflicting or disabled setting: " k > "/dev/stderr"
                failed=1
            }
        }
        if (failed) exit 1
        print "Verified " n " SDK settings for ARM hard-float, graphics, input, audio and cores."
    }' "$1"
