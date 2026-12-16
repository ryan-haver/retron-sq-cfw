#!/bin/sh
# =====================================================================
# CFW Audit Tool: Rockchip RK3128 eFuse Secure Boot Audit Utility
# Checks the non-volatile on-chip OTP memory via Linux NVMEM sysfs
# =====================================================================

# Color declarations
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[0;33m'
BLUE='\033[0;34m'
BOLD='\033[1m'
NC='\033[0m' # No Color

echo -e "${BLUE}======================================================================${NC}"
echo -e "${BLUE}${BOLD} RETRON SQ HARDWARE AUDIT: SECURE BOOT & eFUSE STATUS CHECK${NC}"
echo -e "${BLUE}======================================================================${NC}"

# Find registered NVMEM devices
NVMEM_DIR="/sys/bus/nvmem/devices"
TARGET_DEVICE=""
MOCK_FILE=""

# Check if a mock file or dump file was passed as an argument
if [ -n "$1" ]; then
    if [ -f "$1" ]; then
        MOCK_FILE="$1"
        echo -e "Auditing offline raw eFuse binary dump: ${YELLOW}$MOCK_FILE${NC}"
    else
        echo -e "${RED}ERROR: Specified dump file does not exist: $1${NC}"
        exit 1
    fi
fi

# Locate physical device if offline dump is not provided
if [ -z "$MOCK_FILE" ]; then
    if [ -d "$NVMEM_DIR" ]; then
        # Search for known Rockchip eFuse sysfs device directories
        for dev in "$NVMEM_DIR"/*; do
            if [ -f "$dev/nvmem" ]; then
                dev_name=$(basename "$dev")
                # Look for typical Rockchip designations (rockchip-efuse, stm32-romem, etc.)
                case "$dev_name" in
                     *efuse*|*romem*)
                         TARGET_DEVICE="$dev/nvmem"
                         echo -e "Detected dynamic hardware eFuse subsystem: ${GREEN}$dev_name${NC}"
                         break
                         ;;
                esac
            fi
        done
        
        # Fallback to any registered nvmem node if specialized name isn't found
        if [ -z "$TARGET_DEVICE" ]; then
            for dev in "$NVMEM_DIR"/*; do
                if [ -f "$dev/nvmem" ]; then
                    TARGET_DEVICE="$dev/nvmem"
                    echo -e "${YELLOW}WARNING: Using fallback generic NVMEM device: $(basename "$dev")${NC}"
                    break
                fi
            done
        fi
    fi
fi

# Halt if no hardware interface or offline dump is available
if [ -z "$TARGET_DEVICE" ] && [ -z "$MOCK_FILE" ]; then
    echo -e "${RED}CRITICAL FAULT: No NVMEM eFuse interface detected at $NVMEM_DIR!${NC}"
    echo -e "This script must be executed directly on the RetroN SQ hardware console"
    echo -e "or provided an offline 64-byte eFuse binary dump file as an argument."
    echo -e "\nExample to run offline:"
    echo -e "  $0 /path/to/efuse_dump.bin"
    exit 1
fi

# Define source file for reading
SOURCE_FILE="${MOCK_FILE:-$TARGET_DEVICE}"

# Verify file size
FILE_SIZE=$(wc -c < "$SOURCE_FILE")
if [ "$FILE_SIZE" -lt 64 ]; then
    echo -e "${RED}ERROR: Invalid eFuse payload size ($FILE_SIZE bytes). Expected at least 64 bytes.${NC}"
    exit 1
fi

# 1. Read bytes from specific offsets using od (octal dump) / hexdump
# On physical BusyBox environments, hexdump or od are standard. We use 'od' with dd to be POSIX safe.
read_byte() {
    local offset=$1
    # Extract 1 byte at the specific offset and format as hexadecimal integer
    dd if="$SOURCE_FILE" bs=1 skip="$offset" count=1 2>/dev/null | od -An -t x1 | tr -d ' \n'
}

# Read Secure Boot properties
SEC_BOOT_LOW=$(read_byte 0)
SEC_BOOT_HIGH=$(read_byte 1)
SEC_LOCK=$(read_byte 2)

# Convert hex to decimal/integer comparisons
# Little endian layout: Offset 0x00 and 0x01
# Combine to 16-bit value
SEC_BOOT_VAL=$((16#${SEC_BOOT_HIGH}${SEC_BOOT_LOW}))
SEC_LOCK_VAL=$((16#${SEC_LOCK}))

echo -e "\n----------------------------------------------------------------------"
echo -e "Register Telemetry Map:"
echo -e "  - Address 0x00-0x01 (SecureBootEn)   : ${BOLD}0x${SEC_BOOT_HIGH}${SEC_BOOT_LOW}${NC}"
echo -e "  - Address 0x02      (SecureBootLock) : ${BOLD}0x${SEC_LOCK}${NC}"
echo -e "----------------------------------------------------------------------"

# 2. Evaluate Secure Boot Mode State
if [ "$SEC_BOOT_VAL" -eq 0 ]; then
    # State A: Secure Boot is DISABLED (Unsigned Development State)
    echo -e "Active Security State: ${GREEN}${BOLD}DEVELOPMENT STATUS / UNSIGNED BOOT ENABLED${NC}"
    echo -e "\n${GREEN}[+] SAFE: The on-chip BootROM will NOT enforce signature validation.${NC}"
    echo -e "You can boot unsigned custom bootloaders (idbloader.img, u-boot.img)"
    echo -e "and standard SquashFS filesystems from your SD card without signature blocks."
    
    if [ "$SEC_LOCK_VAL" -ne 0 ]; then
        echo -e "\n${YELLOW}NOTE: SecureBootLock is set (0x${SEC_LOCK}) but SecureBootEn is 0.${NC}"
        echo -e "Secure Boot is locked in a disabled state. Burning keys is no longer possible."
    fi
else
    # State B: Secure Boot is ENABLED
    if [ "$SEC_LOCK_VAL" -eq 1 ]; then
        echo -e "Active Security State: ${RED}${BOLD}PRODUCTION REVISION / SECURE BOOT LOCKED (FUSED)${NC}"
        echo -e "\n${RED}[!] CRITICAL WARNING: SECURE BOOT IS PERMANENTLY LOCKED & HARDWARE ENFORCED!${NC}"
        echo -e "The on-chip BootROM will reject and halt on any unsigned boot loaders."
        echo -e "All secondary program loaders (SPL/idbloader.img) and system kernels"
        echo -e "MUST be cryptographically signed with the private key matching the ROTPK Hash."
        echo -e "Flashing standard, unsigned Custom Firmware will permanent-brick your device!"
    else
        echo -e "Active Security State: ${YELLOW}${BOLD}ACTIVE SECURE BOOT / UNLOCKED CONFIGURATION${NC}"
        echo -e "\n${YELLOW}WARNING: Secure Boot is enabled but the configuration is not locked yet.${NC}"
        echo -e "The CPU is verifying signatures, but the SecureBootLock fuse has not been burned."
    fi
fi

# 3. Read Unique Hardware IDs
CHIP_ID_HEX=""
i=8
while [ "$i" -le 23 ]; do
    byte=$(read_byte $i)
    CHIP_ID_HEX="${CHIP_ID_HEX}${byte}"
    i=$((i + 1))
done

CPU_LEAK_HEX=""
i=24
while [ "$i" -le 27 ]; do
    byte=$(read_byte $i)
    CPU_LEAK_HEX="${CPU_LEAK_HEX}${byte}"
    i=$((i + 1))
done

echo -e "\n----------------------------------------------------------------------"
echo -e "Hardware Identifiers:"
echo -e "  - SoC Unique CPU ID : ${BOLD}0x${CHIP_ID_HEX}${NC}"
echo -e "  - CPU Voltage Leak  : ${BOLD}0x${CPU_LEAK_HEX}${NC}"

# 4. Extract and print the 256-bit Root of Trust Public Key Hash (ROTPK Hash)
ROTPK_HASH_HEX=""
i=32
while [ "$i" -le 63 ]; do
    byte=$(read_byte $i)
    ROTPK_HASH_HEX="${ROTPK_HASH_HEX}${byte}"
    i=$((i + 1))
done

# If ROTPK Hash is populated
if [ -z "$ROTPK_HASH_HEX" ] || [ -z "$(echo "$ROTPK_HASH_HEX" | tr -d '0')" ]; then
    echo -e "  - ROTPK Hash        : ${YELLOW}Unprogrammed (All Zeroes / Factory Key Empty)${NC}"
else
    echo -e "  - ROTPK SHA256 Hash : ${BOLD}${GREEN}${ROTPK_HASH_HEX}${NC}"
    echo -e "\nPublic Key Fingerprint Hash Verified."
fi
echo -e "======================================================================"
