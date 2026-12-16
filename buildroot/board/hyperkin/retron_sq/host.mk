# This SDK predates C23 and C++17. Use language versions understood by
# its host utilities. Capture C++ flags before adding C-only options since
# Buildroot 2018 normally defines HOST_CXXFLAGS in terms of HOST_CFLAGS.
HOST_CXXFLAGS := $(HOST_CXXFLAGS) -std=gnu++14
HOST_CFLAGS += -std=gnu11 -fcommon
# The top-level Makefile assigns HOSTCFLAGS from CFLAGS_FOR_BUILD after
# this include. Restore the kernel's gnu89 mode for scripts/unifdef.c.
CFLAGS_FOR_BUILD += -O2 -std=gnu89 -fcommon

# The vendored gpSP Makefile otherwise infers the emulated CPU backend
# from uname on the x86 build host. Use its 32-bit ARM implementation.
LIBRETRO_GPSP_MAKE_OPTS += CPU_ARCH=arm HAVE_DYNAREC=1
LIBRETRO_GPSP_EXTRA_CFLAGS += -fno-strict-aliasing
