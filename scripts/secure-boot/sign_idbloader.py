#!/usr/bin/env python3
"""
Rockchip RK3128 Secure Boot Code Signing Utility
Signs raw bootloader payloads (e.g. idbloader.img or u-boot.bin) by constructing
a standard 2048-byte 'second_loader_hdr' containing the RSA-2048 public key,
payload hash, payload CRC32, and RSA PKCS#1 v1.5 digital signature.
"""

import sys
import os
import struct
import zlib
import hashlib
import argparse
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.primitives import hashes

# Structure Offsets & Magic Consts
HEADER_SIZE = 2048
SIGN_TAG = 0x4E474953  # "SIGN" in ASCII little-endian

def crc32_unsigned(data):
    """Calculates CRC32 of a byte string as an unsigned 32-bit integer."""
    return zlib.crc32(data) & 0xFFFFFFFF

def sign_payload(private_key_path, payload_path, output_path, load_addr=0x60000000):
    print("[*] Loading RSA Private Key...")
    with open(private_key_path, "rb") as key_file:
        private_key = serialization.load_pem_private_key(
            key_file.read(),
            password=None
        )
    
    # Verify key size is 2048 bits
    key_size = private_key.key_size
    if key_size != 2048:
        raise ValueError(f"Unsupported key size: {key_size} bits. Rockchip secure boot requires a 2048-bit RSA key.")

    # Extract Public Key parameters
    public_key = private_key.public_key()
    pub_numbers = public_key.public_numbers()
    n = pub_numbers.n
    e = pub_numbers.e

    # Convert Modulus (N) and Exponent (E) to little-endian byte arrays (256 bytes each)
    n_bytes = n.to_bytes(256, byteorder='little')
    e_bytes = e.to_bytes(256, byteorder='little')

    print("[*] Reading raw bootloader payload...")
    with open(payload_path, "rb") as f:
        payload = f.read()

    payload_size = len(payload)
    print(f"    - Payload Size: {payload_size} bytes")
    print(f"    - Target Load Address: 0x{load_addr:08X}")

    # Calculate payload metadata
    payload_hash = hashlib.sha256(payload).digest()
    payload_crc = crc32_unsigned(payload)

    # Perform RSA PKCS#1 v1.5 signing over the payload hash
    # Note: Rockchip BootROM verifies the signature of the payload hash
    print("[*] Generating cryptographic digital signature...")
    signature = private_key.sign(
        payload_hash,
        padding.PKCS1v15(),
        hashes.SHA256()
    )

    # Rockchip hardware engines process large integers in little-endian format,
    # so we store the signature bytes reversed (little-endian)
    signature_le = signature[::-1]

    # Initialize a 2048-byte header block
    header = bytearray(HEADER_SIZE)

    # Pack the standard fields into the first block (0x00 - 0x1FF)
    # Header format:
    # 0x00 - 0x07: Magic ("LOADER  ")
    # 0x08 - 0x0B: Loader Load Address
    # 0x0C - 0x0F: Loader Load Size
    # 0x10 - 0x13: CRC32 of payload
    # 0x14 - 0x17: Hash Length (32 for SHA256)
    # 0x18 - 0x37: Payload Hash
    # 0x38 - 0x1FF: Padding / Reserved
    magic = b"LOADER  "
    struct.pack_into("<8sIIII32s", header, 0, 
                     magic, 
                     load_addr, 
                     payload_size, 
                     payload_crc, 
                     32, 
                     payload_hash)

    # Embed Public Key at offset 0x200 (512 bytes)
    # Offset 0x200 - 0x2FF: Modulus N (256 bytes)
    # Offset 0x300 - 0x3FF: Exponent E (256 bytes)
    header[512:512+256] = n_bytes
    header[768:768+256] = e_bytes

    # Embed Sign Metadata and Digital Signature at offset 0x400 (1024 bytes)
    # Offset 0x400 - 0x403: SignTag (0x4E474953, "SIGN")
    # Offset 0x404 - 0x407: SignLen (256)
    # Offset 0x408 - 0x507: RSA Digital Signature (256 bytes)
    # Offset 0x508 - 0x7FF: Reserved2 (760 bytes)
    struct.pack_into("<II", header, 1024, SIGN_TAG, 256)
    header[1032:1032+256] = signature_le

    # Combine the constructed header with the raw payload
    print("[*] Assembly completed. Writing signed image to target...")
    with open(output_path, "wb") as out_file:
        out_file.write(header)
        out_file.write(payload)

    print(f"[+] SUCCESS: Signed binary compiled successfully!")
    print(f"    - Output: {output_path}")
    print(f"    - Total Image Size: {len(header) + len(payload)} bytes")

def main():
    parser = argparse.ArgumentParser(
        description="Constructs signed Rockchip bootloader images for Secure Boot validation."
    )
    parser.add_argument("private_key", help="Path to RSA-2048 Private Key (PEM format)")
    parser.add_argument("payload", help="Path to raw, unsigned bootloader binary (e.g. idbloader.img)")
    parser.add_argument("output", help="Destination path for the signed bootloader image")
    parser.add_argument("--address", type=lambda x: int(x, 16), default=0x60000000,
                        help="Physical DDR RAM target execution load address (Default: 0x60000000)")

    args = parser.parse_args()

    try:
        sign_payload(args.private_key, args.payload, args.output, args.address)
    except Exception as e:
        print(f"[-] ERROR: {e}", file=sys.stderr)
        sys.exit(1)

if __name__ == "__main__":
    main()
