"""Exercise the experimental build safeguards with tiny temporary files."""

import hashlib
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts/build"))
import build_kernel as kernel


class KernelTests(unittest.TestCase):
    def setUp(self):
        staging = tempfile.TemporaryDirectory(prefix="retron-kernel-check-")
        self.addCleanup(staging.cleanup)
        self.root = Path(staging.name).resolve()
        self.tree = self.root / "tree"
        self.repo = self.root / "repo"
        (self.repo / "kernel").mkdir(parents=True)
        self.tree.mkdir()

    def test_snapshot_edits_are_limited_to_tracked_paths_in_the_private_copy(self):
        original = self.repo / "kernel/Makefile"
        original.write_bytes(b"new\r\n")
        staged = self.tree / "Makefile"
        staged.write_text("original")
        (self.repo / "kernel/generated.o").write_bytes(b"old")
        (self.tree / "removed.c").write_bytes(b"stale")
        kernel.overlay_edits(self.repo, self.tree, ["kernel/Makefile", "kernel/removed.c"])
        self.assertEqual(staged.read_bytes(), b"new\n")
        self.assertEqual(original.read_bytes(), b"new\r\n")
        self.assertFalse((self.tree / "generated.o").exists())
        self.assertFalse((self.tree / "removed.c").exists())
        for invalid in ("../kernel/Makefile", "kernel/../elsewhere", "unrelated/file", "kernel"):
            with self.subTest(path=invalid), self.assertRaises(ValueError):
                kernel.overlay_edits(self.repo, self.tree, [invalid])

    def test_boot_header_and_both_payloads(self):
        zimage = self.tree / "arch/arm/boot/zImage"
        zimage.parent.mkdir(parents=True)
        zimage.write_bytes(b"z" * 36 + b"\x18\x28\x6f\x01" + b"z" * 2460)
        board = zimage.parent / "dts/rk3128-brk01.dtb"
        board.parent.mkdir()
        dtb = b"\xd0\x0d\xfe\xedrockchip,rk3128-gamesim\0"
        dtb += f"root=PARTUUID={kernel.ROOT_GUID} rootwait".encode()
        board.write_bytes(dtb)
        resources = self.tree / "resource.img"
        index = bytearray(1536)
        struct.pack_into("<4sHHBBBxI", index, 0, b"RSCE", 0, 0, 1, 1, 1, 1)
        struct.pack_into("<4s256sII", index, 512, b"ENTR", b"rk-kernel.dtb", 2, len(dtb))
        index[1024 : 1024 + len(dtb)] = dtb
        resources.write_bytes(index)
        img = self.tree / "zboot.img"
        blob = bytearray(8192)
        struct.pack_into("<8s8I", blob, 0, b"ANDROID!", 2500, 0, 0, 0, len(index), 0, 0, 2048)
        blob[2048:4548] = zimage.read_bytes()
        blob[6144:7680] = resources.read_bytes()
        blob[576:596] = hashlib.sha1(
            zimage.read_bytes()
            + struct.pack("<II", 2500, 0)
            + index
            + struct.pack("<I", len(index))
        ).digest()
        img.write_bytes(blob)
        kernel.check_image(img, self.tree)
        for offset in (0, 8, 16, 24, 36, 576, 2500, 6151, 7700):
            with self.subTest(offset=offset):
                corrupt = blob.copy()
                corrupt[offset] ^= 1
                img.write_bytes(corrupt)
                with self.assertRaises(ValueError):
                    kernel.check_image(img, self.tree)
        img.write_bytes(blob[:-1])
        with self.assertRaises(ValueError):
            kernel.check_image(img, self.tree)
        for offset in (0, 12, 512, 516, 772, 776, 1030):
            with self.subTest(resource_offset=offset), self.assertRaises(ValueError):
                corrupt = index.copy()
                corrupt[offset] ^= 1
                kernel.check_resources(corrupt, dtb)

    def test_publish_preserves_previous_image_and_checksum(self):
        candidate = self.tree / "zboot.img"
        candidate.write_bytes(b"candidate")
        final = self.root / kernel.NAME
        checksum = self.root / (kernel.NAME + ".sha256")
        final.write_bytes(b"keep")
        with self.assertRaises(FileExistsError):
            kernel.publish(candidate, self.root)
        self.assertFalse(checksum.exists())
        checksum.write_bytes(b"keep this too")
        with self.assertRaises(FileExistsError):
            kernel.publish(candidate, self.root)
        self.assertEqual(final.read_bytes(), b"keep")
        self.assertEqual(checksum.read_bytes(), b"keep this too")

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux configuration validator")
    def test_built_in_storage_requirements(self):
        options = (
            "ARM ARCH_ROCKCHIP BINFMT_ELF EFI_PARTITION MMC_BLOCK MMC_DW_ROCKCHIP "
            "DEVTMPFS DEVTMPFS_MOUNT SYSFS PROC_FS UEVENT_HELPER SQUASHFS SQUASHFS_ZLIB "
            "PROC_SYSCTL TMPFS NLS_CODEPAGE_437 NLS_ISO8859_1 BLK_DEV_SD MSDOS_PARTITION "
            "VFAT_FS DRM_ROCKCHIP ROCKCHIP_INNO_HDMI MALI400 SND_SOC_ROCKCHIP_I2S "
            "KEYBOARD_GPIO INPUT_EVDEV HID_GENERIC USB_STORAGE EXT4_FS EXT4_USE_FOR_EXT2"
        )
        config = self.root / ".config"
        baseline = "\n".join("CONFIG_" + key + "=y" for key in options.split()) + "\n"
        for key in (None, "SQUASHFS_ZLIB", "EXT4_USE_FOR_EXT2", "MMC_BLOCK", "DEVTMPFS_MOUNT"):
            data = baseline.replace(f"CONFIG_{key}=y", f"CONFIG_{key}=m")
            config.write_text(data)
            check = subprocess.run(
                ["bash", REPO / "scripts/verify/check_kernel_config.sh", config],
                check=False,
                capture_output=True,
                timeout=10,
            )
            self.assertEqual(check.returncode, int(key is not None), check.stderr)


if __name__ == "__main__":
    unittest.main()
