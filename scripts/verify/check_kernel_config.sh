#!/bin/bash
# Validate the built-in drivers used by this board and the SD boot path.
# The 4.4 SDK calls the gzip decoder SQUASHFS_ZLIB. Root is a real GPT
# partition and is mounted before any loadable modules become available.
set -euo pipefail
[[ $# == 1 && -s $1 && -f $1 ]] || { echo "Usage: $0 GENERATED_KERNEL_CONFIG" >&2; exit 2; }
required=(
    ARM ARCH_ROCKCHIP BINFMT_ELF EFI_PARTITION MMC_BLOCK MMC_DW_ROCKCHIP
    DEVTMPFS DEVTMPFS_MOUNT SYSFS PROC_FS PROC_SYSCTL UEVENT_HELPER TMPFS
    SQUASHFS SQUASHFS_ZLIB VFAT_FS NLS_CODEPAGE_437 NLS_ISO8859_1
    BLK_DEV_SD MSDOS_PARTITION
    DRM_ROCKCHIP ROCKCHIP_INNO_HDMI MALI400 SND_SOC_ROCKCHIP_I2S
    KEYBOARD_GPIO INPUT_EVDEV HID_GENERIC USB_STORAGE
)
failed=0
for key in "${required[@]}"; do
    if ! grep -qx "CONFIG_${key}=y" "$1"; then
        echo "Missing built-in driver CONFIG_$key" >&2
        failed=1
    fi
done
if ! grep -qx 'CONFIG_EXT2_FS=y' "$1" &&
    ! { grep -qx 'CONFIG_EXT4_FS=y' "$1" && grep -qx 'CONFIG_EXT4_USE_FOR_EXT2=y' "$1"; }; then
    echo 'Missing built-in ext2 userdata support' >&2
    failed=1
fi
(( failed == 0 )) || exit 1
echo "Checked built-in storage, display, audio and input settings for RetroN SQ."
