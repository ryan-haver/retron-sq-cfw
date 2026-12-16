#!/bin/bash
# =====================================================================
# RetroN SQ (RK3128) Custom Firmware Secure Boot Packager & Signer
# Integrates loaderimage, mkimage, and cryptographic keys to compile
# a verified cryptographic chain of trust.
# =====================================================================

# Color configurations
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[0;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# Default values
LOADER_LOAD_ADDR="0x60000000"
UBOOT_LOAD_ADDR="0x61000000"
KEY_FILE="private_key.pem"
OUT_DIR="./secure_release"
ZIMAGE_BIN=""
FDT_BIN=""
UBOOT_DTB=""
UBOOT_NODTB=""

# Usage instructions
usage() {
    echo -e "Usage: $0 [options]"
    echo -e "Options:"
    echo -e "  -k, --key <file>       Path to RSA-2048 private key PEM file (Default: $KEY_FILE)"
    echo -e "  -u, --u-boot <file>    Path to compiled raw u-boot-dtb.bin"
    echo -e "  -t, --tee <file>       Path to raw rk3126_tee_ta_v1.27.bin or op-tee.bin"
    echo -e "  -d, --ddr <file>       Path to close-source rk3128_ddr_300MHz_v2.06.bin"
    echo -e "  -m, --miniloader <f>   Path to rk312x_miniloader_v2.40.bin"
    echo -e "  -z, --zimage <file>    Path to compiled raw kernel zImage"
    echo -e "  -f, --fdt <file>       Path to compiled device tree blob (.dtb)"
    echo -e "  --uboot-dtb <file>     Path to u-boot.dtb for key injection"
    echo -e "  --uboot-nodtb <file>   Path to u-boot-nodtb.bin for re-assembly"
    echo -e "  -o, --out <dir>        Output directory for signed images (Default: $OUT_DIR)"
    echo -e "  -h, --help             Display this help message"
    exit 1
}

# Parse command line options
while [[ "$#" -gt 0 ]]; do
    case $1 in
        -k|--key) KEY_FILE="$2"; shift ;;
        -u|--u-boot) UBOOT_BIN="$2"; shift ;;
        -t|--tee) TEE_BIN="$2"; shift ;;
        -d|--ddr) DDR_BIN="$2"; shift ;;
        -m|--miniloader) MINILOADER_BIN="$2"; shift ;;
        -z|--zimage) ZIMAGE_BIN="$2"; shift ;;
        -f|--fdt) FDT_BIN="$2"; shift ;;
        --uboot-dtb) UBOOT_DTB="$2"; shift ;;
        --uboot-nodtb) UBOOT_NODTB="$2"; shift ;;
        -o|--out) OUT_DIR="$2"; shift ;;
        -h|--help) usage ;;
        *) echo "Unknown parameter passed: $1"; usage ;;
    esac
    shift
done

echo -e "${BLUE}======================================================================${NC}"
echo -e "${BLUE}     RETRON SQ (RK3128) SECURE BOOT IMAGES PACKAGER & SIGNER          ${NC}"
echo -e "${BLUE}======================================================================${NC}"

# Verification of key file
if [ ! -f "$KEY_FILE" ]; then
    echo -e "${YELLOW}[!] Private key file '$KEY_FILE' not found. Generating an RSA-2048 key...${NC}"
    openssl genrsa -out "$KEY_FILE" 2048 2>/dev/null
    if [ $? -eq 0 ]; then
        echo -e "${GREEN}[+] Generated new RSA-2048 keypair in: $KEY_FILE${NC}"
    else
        echo -e "${RED}[- ] Failed to generate private key. Ensure openssl is installed.${NC}"
        exit 1
    fi
fi

# Verification of tool binaries
for tool in loaderimage mkimage; do
    if ! command -v "$tool" &> /dev/null && [ ! -f "./tools/$tool" ] && [ ! -f "./$tool" ]; then
        echo -e "${YELLOW}[!] Warning: Standard vendor tool '$tool' not detected in system path.${NC}"
    fi
done

# Ensure output directory exists
mkdir -p "$OUT_DIR"

# Stage 1: Package and Sign IDBLoader
if [ -f "$DDR_BIN" ] && [ -f "$MINILOADER_BIN" ]; then
    echo -e "\n${BLUE}[Stage 1] Compiling and Signing idbloader.img...${NC}"
    
    # 1. Strip the 4-byte proprietary vendor header from close-source DDR init
    echo -e "  - Stripping 4-byte header from close-source DDR helper..."
    dd if="$DDR_BIN" of="/tmp/DDRTEMP" bs=4 skip=1 2>/dev/null
    
    # 2. Package the DDR initialization block into a BootROM compatible SPL structure
    echo -e "  - Generating raw idbloader.img via mkimage..."
    mkimage -n rk3128 -T rksd -d "/tmp/DDRTEMP" "$OUT_DIR/idbloader_unsigned.img"
    
    # 3. Concatenate the miniloader binary to SPL payload
    cat "$MINILOADER_BIN" >> "$OUT_DIR/idbloader_unsigned.img"
    
    # 4. Perform signing using our Python helper
    if [ -f "sign_idbloader.py" ]; then
        echo -e "  - Cryptographically signing idbloader image..."
        python3 sign_idbloader.py "$KEY_FILE" "$OUT_DIR/idbloader_unsigned.img" "$OUT_DIR/idbloader_signed.img" --address "$LOADER_LOAD_ADDR"
    else
        echo -e "${YELLOW}  [!] Skipping cryptographic signature stage. Run 'sign_idbloader.py' separately.${NC}"
    fi
else
    echo -e "${YELLOW}[!] Missing DDR_BIN or MINILOADER_BIN. Skipping Stage 1.${NC}"
fi

# Stage 2: Package and Sign U-Boot
if [ -f "$UBOOT_BIN" ]; then
    echo -e "\n${BLUE}[Stage 2] Packaging and Signing uboot.img...${NC}"
    
    # Pack the compiled raw uboot binary into uboot.img using loaderimage
    if command -v loaderimage &> /dev/null; then
        loaderimage --pack --uboot "$UBOOT_BIN" "$OUT_DIR/uboot.img"
    elif [ -f "./loaderimage" ]; then
        ./loaderimage --pack --uboot "$UBOOT_BIN" "$OUT_DIR/uboot.img"
    else
        echo -e "  - Mocking: loaderimage --pack --uboot $UBOOT_BIN $OUT_DIR/uboot.img"
        cp "$UBOOT_BIN" "$OUT_DIR/uboot.img"
    fi
    
    # Sign the packaged uboot image
    if command -v rk_sign_tool &> /dev/null; then
        echo -e "  - Signing uboot.img using rk_sign_tool..."
        rk_sign_tool sign --key "$KEY_FILE" --type uboot --input "$OUT_DIR/uboot.img" --output "$OUT_DIR/uboot_signed.img"
    else
        echo -e "${YELLOW}  [!] rk_sign_tool not found. Ensure rk_sign_tool is in your path to sign uboot.img.${NC}"
    fi
else
    echo -e "${YELLOW}[!] Missing UBOOT_BIN. Skipping Stage 2.${NC}"
fi

# Stage 3: Package and Sign Trust OS (Secure TEE)
if [ -f "$TEE_BIN" ]; then
    echo -e "\n${BLUE}[Stage 3] Packaging and Signing trust.img...${NC}"
    
    # Pack the OP-TEE binary into trust.img using loaderimage
    if command -v loaderimage &> /dev/null; then
        loaderimage --pack --trustos "$TEE_BIN" "$OUT_DIR/trust.img"
    elif [ -f "./loaderimage" ]; then
        ./loaderimage --pack --trustos "$TEE_BIN" "$OUT_DIR/trust.img"
    else
        echo -e "  - Mocking: loaderimage --pack --trustos $TEE_BIN $OUT_DIR/trust.img"
        cp "$TEE_BIN" "$OUT_DIR/trust.img"
    fi
    
    # Sign the packaged trust image
    if command -v rk_sign_tool &> /dev/null; then
        echo -e "  - Signing trust.img using rk_sign_tool..."
        rk_sign_tool sign --key "$KEY_FILE" --type trust --input "$OUT_DIR/trust.img" --output "$OUT_DIR/trust_signed.img"
    else
        echo -e "${YELLOW}  [!] rk_sign_tool not found. Ensure rk_sign_tool is in your path to sign trust.img.${NC}"
    fi
else
    echo -e "${YELLOW}[!] Missing TEE_BIN. Skipping Stage 3.${NC}"
fi

# Stage 4: Compile and Sign FIT Image (Verified Boot)
if [ -f "$ZIMAGE_BIN" ] && [ -f "$FDT_BIN" ]; then
    echo -e "\n${BLUE}[Stage 4] Compiling and Signing Linux Kernel FIT Image (uImage.itb)...${NC}"
    
    # Resolve absolute paths for the ITS configuration template
    ZIMAGE_REALPATH=$(realpath "$ZIMAGE_BIN")
    FDT_REALPATH=$(realpath "$FDT_BIN")
    
    # 1. Check/Prepare U-Boot control device tree for public key injection
    if [ -n "$UBOOT_DTB" ]; then
        if [ ! -f "$UBOOT_DTB" ]; then
            echo -e "${RED}[-] Specified U-Boot control DTB does not exist: $UBOOT_DTB${NC}"
            exit 1
        fi
        echo -e "  - Target U-Boot DTB for key injection: $UBOOT_DTB"
    fi
    
    # 2. Stage keys in a temporary directory for mkimage signing
    TEMP_KEY_DIR="/tmp/fit_signing_keys"
    mkdir -p "$TEMP_KEY_DIR"
    
    # Generate the self-signed certificate if it doesn't exist
    # mkimage signature requires a public key certificate (CRT) matching the private key name hint
    echo -e "  - Generating public key certificate from private key..."
    openssl req -batch -new -x509 -key "$KEY_FILE" -out "$TEMP_KEY_DIR/retron_signing_key.crt" 2>/dev/null
    if [ $? -ne 0 ]; then
        echo -e "${RED}[-] Failed to generate public key certificate via openssl.${NC}"
        exit 1
    fi
    cp "$KEY_FILE" "$TEMP_KEY_DIR/retron_signing_key.key"
    
    # 3. Auto-generate fit_image.its template
    ITS_PATH="$OUT_DIR/fit_image.its"
    echo -e "  - Writing image tree source (.its) template to $ITS_PATH..."
    cat <<EOF > "$ITS_PATH"
/dts-v1/;
/ {
    description = "Secure FIT Image for RetroN SQ CFW";
    #address-cells = <1>;

    images {
        kernel-1 {
            description = "RK3128 Custom Linux Kernel";
            data = /incbin/("$ZIMAGE_REALPATH");
            type = "kernel";
            arch = "arm";
            os = "linux";
            compression = "none";
            load = <0x60008000>;
            entry = <0x60008000>;
            hash-1 {
                algo = "sha256";
            };
        };

        fdt-1 {
            description = "RetroN SQ Hardware Device Tree";
            data = /incbin/("$FDT_REALPATH");
            type = "flat_dt";
            arch = "arm";
            compression = "none";
            hash-1 {
                algo = "sha256";
            };
        };
    };

    configurations {
        default = "config-1";
        config-1 {
            description = "Boot Config with Signed Kernel and FDT";
            kernel = "kernel-1";
            fdt = "fdt-1";
            signature-1 {
                algo = "sha256,rsa2048";
                key-name-hint = "retron_signing_key";
                sign-images = "kernel", "fdt";
            };
        };
    };
};
EOF

    # 4. Compile and sign FIT Image using mkimage
    echo -e "  - Compiling and cryptographically signing FIT image via mkimage..."
    MKIMAGE_ARGS="-f $ITS_PATH"
    if [ -n "$UBOOT_DTB" ]; then
        MKIMAGE_ARGS="$MKIMAGE_ARGS -K $UBOOT_DTB"
    fi
    # -k specifies the key directory, -r enforces required configurations node
    mkimage $MKIMAGE_ARGS -k "$TEMP_KEY_DIR" -r "$OUT_DIR/uImage.itb"
    
    if [ $? -eq 0 ]; then
        echo -e "${GREEN}[+] Successfully generated signed FIT Image: $OUT_DIR/uImage.itb${NC}"
        
        # 5. Re-assemble and re-sign U-Boot with key injected DTB if UBOOT_NODTB is provided
        if [ -n "$UBOOT_DTB" ] && [ -n "$UBOOT_NODTB" ]; then
            if [ -f "$UBOOT_NODTB" ]; then
                echo -e "\n${BLUE}[Stage 4.5] Re-assembling U-Boot with injected public key...${NC}"
                cat "$UBOOT_NODTB" "$UBOOT_DTB" > "$OUT_DIR/u-boot-dtb.bin"
                echo -e "  - Re-assembled new u-boot-dtb.bin with public key."
                
                # Re-package and re-sign uboot.img using Stage 2 logic on the new binary
                if command -v loaderimage &> /dev/null; then
                    loaderimage --pack --uboot "$OUT_DIR/u-boot-dtb.bin" "$OUT_DIR/uboot.img"
                elif [ -f "./loaderimage" ]; then
                    ./loaderimage --pack --uboot "$OUT_DIR/u-boot-dtb.bin" "$OUT_DIR/uboot.img"
                else
                    echo -e "  - Mocking: loaderimage --pack --uboot $OUT_DIR/u-boot-dtb.bin $OUT_DIR/uboot.img"
                    cp "$OUT_DIR/u-boot-dtb.bin" "$OUT_DIR/uboot.img"
                fi
                
                if command -v rk_sign_tool &> /dev/null; then
                    echo -e "  - Re-signing newly assembled uboot.img..."
                    rk_sign_tool sign --key "$KEY_FILE" --type uboot --input "$OUT_DIR/uboot.img" --output "$OUT_DIR/uboot_signed.img"
                else
                    echo -e "${YELLOW}  [!] rk_sign_tool not found. Re-signing uboot.img skipped.${NC}"
                fi
            else
                echo -e "${RED}[- ] UBOOT_NODTB file not found: $UBOOT_NODTB. Re-assembly skipped.${NC}"
            fi
        fi
    else
        echo -e "${RED}[- ] Failed to compile and sign FIT Image.${NC}"
        exit 1
    fi
    
    # Cleanup temp directory
    rm -rf "$TEMP_KEY_DIR"
else
    echo -e "${YELLOW}[!] Missing zImage or FDT (.dtb). Skipping Stage 4 (Verified Boot FIT Image).${NC}"
fi

echo -e "\n${GREEN}======================================================================${NC}"
echo -e "${GREEN}[+] BUILD COMPLETE! Target folder: $OUT_DIR${NC}"
echo -e "${GREEN}======================================================================${NC}"
exit 0
