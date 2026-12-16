"""Host unit tests. No stock binaries, network, containers or block devices required."""

import argparse
import hashlib
import io
import json
import os
import struct
import subprocess
import sys
import tempfile
import unittest
import uuid
import zlib
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts/build"))
import build_release as builder
import prepare_release as prepare
import release_image as image


class LayoutTests(unittest.TestCase):
    def test_original_and_expanded_layout(self):
        for size in (286720000, 4 * 1024**3, 512 * 1024**3):
            with self.subTest(size=size):
                first, last, parts = image.layout(size)
                sectors = size // 512
                self.assertEqual(len(first), 34 * 512)
                self.assertEqual(len(last), 33 * 512)
                self.assertEqual(first[510:512], b"\x55\xaa")
                self.assertEqual(first[450], 0xEE)
                self.assertEqual(struct.unpack_from("<II", first, 454), (1, sectors - 1))
                self.assertEqual(first[1024:], last[:-512])
                for hdr, current, other, lba in [
                    (first[512:1024], 1, sectors - 1, 2),
                    (last[-512:], sectors - 1, 1, sectors - 33),
                ]:
                    self.assertEqual(hdr[:8], b"EFI PART")
                    crc = struct.unpack_from("<I", hdr, 16)[0]
                    hdr[16:20] = bytes(4)
                    self.assertEqual(zlib.crc32(hdr[:92]), crc)
                    self.assertEqual(
                        struct.unpack_from("<QQQQ", hdr, 24), (current, other, 34, sectors - 34)
                    )
                    self.assertEqual(
                        struct.unpack_from("<QIII", hdr, 72),
                        (lba, 128, 128, zlib.crc32(last[:-512])),
                    )
                bounds = [
                    (8192, 16383),
                    (16384, 22527),
                    (22528, 38911),
                    (38912, 116735),
                    (116736, 423966),
                    (425984, sectors - 34),
                ]
                for i, (start, end) in enumerate(bounds):
                    entry = last[i * 128 : (i + 1) * 128]
                    self.assertEqual(struct.unpack_from("<QQ", entry, 32), (start, end))
                    self.assertEqual(parts[i]["offset"], 512 * start)
                    self.assertEqual(parts[i]["size"], 512 * (end + 1 - start))
                    self.assertEqual(entry[56:].decode("utf-16le").strip("\0"), parts[i]["name"])
                root = uuid.UUID(bytes_le=bytes(last[3 * 128 + 16 : 3 * 128 + 32]))
                self.assertEqual(str(root), "614e0000-0000-4b53-8000-1d28000054a9")

    def test_reject_unaligned_and_unsupported_sizes(self):
        for size in (0, image.SIZE - 512, image.SIZE + 1, 2**40):
            with self.assertRaises(ValueError):
                image.layout(size)

    def test_short_reads_never_match(self):
        with self.assertRaisesRegex(ValueError, "end of input"):
            image.hash_region(io.BytesIO(b"short"), 0, 100)

    def test_console_setup_requires_the_matching_universal_record(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "candidate.img"
            path.write_bytes(b"short")
            expected = hashlib.sha256(path.read_bytes()).hexdigest()
            meta = Path(str(path) + ".json")
            with self.assertRaisesRegex(ValueError, "Universal build record"):
                image.verify(path, expected, require_universal=True)
            record = {
                "bytes": image.SIZE,
                "sha256": expected,
                "components": {},
                "edition": "universal",
                "arm_objects": {"/usr/bin/sq-provision": "1" * 64},
            }
            for override, reason in (
                ({"edition": "standard"}, "first-boot program"),
                ({"edition": "hardware"}, "first-boot program"),
                ({"arm_objects": None}, "first-boot program"),
                ({"arm_objects": {}}, "first-boot program"),
                ({"arm_objects": {"/usr/bin/sq-provision": "1" * 63}}, "first-boot program"),
                ({"sha256": "0" * 64}, "checksum or size"),
                ({"bytes": image.SIZE + 512}, "checksum or size"),
                # Even a valid record must pass the ordinary raw image checks.
                ({}, "expected exactly"),
            ):
                with self.subTest(override=override):
                    meta.write_text(json.dumps({**record, **override}), encoding="ascii")
                    with self.assertRaisesRegex(ValueError, reason):
                        image.verify(path, expected, require_universal=True)

    def test_payload_limits_are_checked_before_output(self):
        with tempfile.TemporaryDirectory(prefix="retron-bounds-") as tmp:
            source = Path(tmp) / "input"
            dest = Path(tmp) / "output"
            for name in image.STOCK:
                for size in (0, image.capacity(name) + 1):
                    with self.subTest(name=name, size=size):
                        with source.open("wb") as file:
                            file.truncate(size)
                        # Validate this component first without needing real firmware.
                        inputs = {name: source, **dict.fromkeys(image.STOCK, source)}
                        with self.assertRaisesRegex(ValueError, name + " empty or exceeds"):
                            image.assemble(inputs, dest)
                        self.assertFalse(dest.exists())

    def test_small_or_untrusted_stock_and_bad_sidecar(self):
        with tempfile.TemporaryDirectory(prefix="retron-stock-") as tmp:
            src = Path(tmp) / "not-an-image.img"
            src.write_bytes(b"no")
            with self.assertRaisesRegex(ValueError, "end of input"):
                image.extract_stock(src, Path(tmp) / "out")
            self.assertFalse((Path(tmp) / "out").exists())
            with self.assertRaisesRegex(ValueError, "expected exactly"):
                image.verify(src, "0" * 64)
            with self.assertRaises(FileNotFoundError):
                image.verify(src)
            Path(str(src) + ".sha256").write_text("0" * 64 + "  another.img\n")
            with self.assertRaisesRegex(ValueError, "another file"):
                image.verify(src)
            with self.assertRaisesRegex(ValueError, "SHA256 digest"):
                image.verify(src, "invalid")

    def test_extraction_validates_all_regions_before_creating_output(self):
        with tempfile.TemporaryDirectory(prefix="retron-extract-") as tmp:
            src, out = Path(tmp) / "stock.fixture", Path(tmp) / "stock output"
            components = {}
            with src.open("xb") as stream:
                for name, (filename, _, _) in image.STOCK.items():
                    payload = name.encode("ascii")
                    components[name] = (filename, len(payload), hashlib.sha256(payload).hexdigest())
                    stream.seek(image.offset(name))
                    stream.write(payload)
            with patch.object(image, "STOCK", components):
                image.extract_stock(src, out)
                for name, path in image.verify_stock(out).items():
                    self.assertEqual(path.read_bytes(), name.encode("ascii"))
                prior = out / components["boot"][0]
                prior.write_bytes(b"keep my edits")
                with self.assertRaises(FileExistsError):
                    image.extract_stock(src, out)
                self.assertEqual(prior.read_bytes(), b"keep my edits")
                with src.open("r+b") as stream:
                    stream.seek(image.offset("userdata"))
                    stream.write(b"?")
                dest = Path(tmp) / "should not exist"
                with self.assertRaisesRegex(ValueError, "userdata SHA256 mismatch"):
                    image.extract_stock(src, dest)
                self.assertFalse(dest.exists())

    def test_corrupt_primary_and_backup_fail_before_payload_reads(self):
        with tempfile.TemporaryDirectory(prefix="retron-gpt-") as tmp:
            path = Path(tmp) / "damaged.fixture"
            first, last, _ = image.layout()
            for sector, expected in (
                (0, "primary"),
                (1, "primary"),
                (2, "primary"),
                (image.SECTORS - 33, "backup"),
                (image.SECTORS - 1, "backup"),
            ):
                with path.open("wb") as file:
                    file.write(first)
                    file.seek(image.SIZE - len(last))
                    file.write(last)
                    file.seek(512 * sector)
                    file.write(b"\xff")
                with self.assertRaisesRegex(ValueError, expected):
                    image.audit(path)


class BuildTests(unittest.TestCase):
    def test_merge_config_preserves_unrelated_settings(self):
        text = 'video_context_driver = "wrong"\nvideo_context_driver = "also wrong"\n'
        text += 'libretro_path = "/missing"\ninput_driver = "udev"\n'
        out = prepare.merge_config(text, 'video_context_driver = ""\n')
        self.assertEqual(out, 'input_driver = "udev"\nvideo_context_driver = ""\n')
        for invalid in ("bad setting", 'duplicate = "1"\nduplicate = "2"\n'):
            with self.assertRaises(ValueError):
                prepare.merge_config("", invalid)

    def test_existing_release_never_replaced(self):
        with tempfile.TemporaryDirectory(prefix="retron-existing-") as tmp:
            directory = Path(tmp)
            for suffix in ("", ".sha256", ".json"):
                target = directory / (builder.output_name(argparse.Namespace()) + suffix)
                target.write_bytes(b"previous good output")
                with patch.object(builder, "build") as build:
                    with self.assertRaisesRegex(ValueError, "already exists"):
                        builder.publish(argparse.Namespace(release=directory))
                    build.assert_not_called()
                self.assertEqual(target.read_bytes(), b"previous good output")
                target.unlink()

    def test_reject_unrecognized_runtime_before_creating_output(self):
        with tempfile.TemporaryDirectory(prefix="retron-runtime-") as tmp:
            runtime = Path(tmp) / "renamed-SQ-10.img"
            runtime.write_bytes(b"invalid")
            output = Path(tmp) / "out"
            with patch.object(builder, "build") as build:
                with self.assertRaisesRegex(ValueError, "pinned SQ 10"):
                    builder.publish(argparse.Namespace(release=output, runtime_image=runtime))
                build.assert_not_called()
            self.assertFalse(output.exists())

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux release staging")
    def test_failed_build_removes_only_its_private_files(self):
        with tempfile.TemporaryDirectory(prefix="retron-failure-") as tmp:
            directory = Path(tmp)
            prior = directory / "preserve"
            prior.write_bytes(b"before")

            def fail(args, work, candidate):
                (work / "generated").touch()
                candidate.write_bytes(b"partial")
                raise subprocess.CalledProcessError(4, "mksquashfs")

            with patch.object(builder, "build", fail), patch.object(
                os, "geteuid", return_value=0
            ), self.assertRaises(subprocess.CalledProcessError):
                builder.publish(argparse.Namespace(release=directory, staging=directory))
            self.assertEqual(list(directory.iterdir()), [prior])
            self.assertEqual(prior.read_bytes(), b"before")

    def test_make_failure_cannot_fall_back_to_cached_frontend(self):
        with tempfile.TemporaryDirectory(prefix="retron-make-") as tmp:
            directory = Path(tmp)
            args = argparse.Namespace(
                from_source=True,
                buildroot=REPO / "buildroot",
                out_of_tree=directory / "out",
                cores=None,
            )
            with patch.object(builder, "check_workdir"), patch.object(
                builder, "check_sdk_tools"
            ), patch.object(builder, "sdk_lock"), patch.dict(
                os.environ, FAKEROOTKEY="mock"
            ), patch.object(
                builder, "run", side_effect=subprocess.CalledProcessError(2, "make")
            ) as run:
                with self.assertRaises(subprocess.CalledProcessError):
                    builder.source_build(args, directory)
                run.assert_called_once()

    def test_sdk_preflight_lists_missing_commands(self):
        with tempfile.TemporaryDirectory(prefix="retron-empty-") as path, self.assertRaisesRegex(
            ValueError, "missing Buildroot host tools: .*cpio.*unzip"
        ):
            builder.check_sdk_tools({"PATH": path})

    @unittest.skipUnless(sys.platform.startswith("linux"), "requires Linux directory locking")
    def test_sdk_output_is_exclusive_and_frontend_is_private(self):
        def compile_fixture(tree, out, work, env):
            with self.assertRaisesRegex(ValueError, "another build"), builder.sdk_lock(out):
                self.fail("concurrent access was granted")
            binary = out / "target/usr/bin/retroarch"
            binary.parent.mkdir(parents=True)
            binary.write_bytes(b"frontend from this build")
            (work / "cores").mkdir()

        with tempfile.TemporaryDirectory(prefix="retron-lock-") as tmp:
            work = Path(tmp)
            out = work / "out"
            args = argparse.Namespace(
                from_source=True, buildroot=REPO / "buildroot", out_of_tree=out, cores=None
            )
            with patch.dict(os.environ, FAKEROOTKEY="mock"), patch.object(
                builder, "check_sdk_tools"
            ), patch.object(builder, "compile_source", compile_fixture):
                frontend, cores = builder.source_build(args, work)
            with builder.sdk_lock(out):
                (out / "target/usr/bin/retroarch").write_bytes(b"next build")
            self.assertEqual(
                (frontend / "usr/bin/retroarch").read_bytes(), b"frontend from this build"
            )
            self.assertEqual(cores, work / "cores")

    def test_sdk_output_refuses_unrelated_files_or_another_project(self):
        with tempfile.TemporaryDirectory(prefix="retron-output-") as tmp:
            folder = Path(tmp).resolve()
            tree, out = folder / "sdk", folder / "build"
            tree.mkdir()
            out.mkdir()
            config = out / ".config"
            config.write_text("unrelated work\n")
            with self.assertRaisesRegex(ValueError, "empty directory"):
                builder.prepare_sdk_output(tree, out)
            self.assertEqual(config.read_text(), "unrelated work\n")
            (out / "Makefile").write_text(f"MAKEARGS := -C {tree}\n")
            with self.assertRaisesRegex(ValueError, "empty directory"):
                builder.prepare_sdk_output(tree, out)
            config.write_text(f'BR2_DEFCONFIG="{tree}/configs/retron_sq_defconfig"\n')
            self.assertEqual(builder.prepare_sdk_output(tree, out), out)
            for path in (folder, tree, tree / "subdir"):
                with self.assertRaisesRegex(ValueError, "out-of-tree"):
                    builder.prepare_sdk_output(tree, path)

    def test_compiler_environment_excludes_fakeroot_and_windows_path_entries(self):
        original = {
            "FAKEROOTKEY": "mock",
            "FAKED_MODE": "test",
            "LD_PRELOAD": "libfakeroot-sysv.so:/lib/other.so",
            "PATH": os.pathsep.join(["/usr/bin", "/mnt/c/Program Files/tools", "/bin"]),
        }
        with patch.dict(os.environ, original, clear=True):
            child = builder.compiler_environment(REPO, REPO / "unused")
            self.assertNotIn("FAKEROOTKEY", child)
            self.assertNotIn("FAKED_MODE", child)
            self.assertEqual(child["LD_PRELOAD"], "/lib/other.so")
            self.assertEqual(child["PATH"], os.pathsep.join(["/usr/bin", "/bin"]))
            self.assertEqual(child["BR2_DL_DIR"], str(REPO / "unused/dl"))
            self.assertEqual(dict(os.environ), original)

    def test_frontend_features_must_match_the_target(self):
        enabled = [
            "ALSA",
            "DRM",
            "DYNAMIC",
            "EGL",
            "FLOATHARD",
            "GBM",
            "KMS",
            "MENU",
            "OPENGLES",
            "THREADS",
            "UDEV",
        ]
        config = "".join(f"HAVE_{key} = 1\n" for key in enabled)
        config += "HAVE_WAYLAND = 0\nHAVE_X11 = 0\nHAVE_VULKAN = 0\n"
        with tempfile.TemporaryDirectory(prefix="retron-qb-") as tmp:
            path = Path(tmp) / "config.mk"
            path.write_text(config)
            builder.check_frontend_config(path)
            for bad in (
                config.replace("HAVE_KMS = 1", "HAVE_KMS = 0"),
                config.replace("HAVE_WAYLAND = 0", "HAVE_WAYLAND = 1"),
                config.replace("HAVE_ALSA", "HAVE_TINYALSA"),
                config + "HAVE_EGL = 1\n",
            ):
                path.write_text(bad)
                with self.assertRaisesRegex(ValueError, "frontend setting"):
                    builder.check_frontend_config(path)

    def test_device_sources_match_and_use_lf(self):
        self.assertEqual(
            (REPO / "scripts/device/S50retroarch").read_bytes(),
            (prepare.OVERLAY / "etc/init.d/S50retroarch").read_bytes(),
        )
        for path in (prepare.OVERLAY / "etc/init.d").iterdir():
            self.assertNotIn(b"\r", path.read_bytes(), str(path))
        board = REPO / "buildroot/board/rockchip/rk3128/fs-overlay"
        for path in (
            prepare.OVERLAY / "etc/init.d/S05expand",
            REPO / "scripts/device/S99expand.sh",
            board / "etc/init.d/S20firstboot",
            board / "usr/local/bin/first-boot-setup.sh",
            board / "etc/init.d/S15swap",
            prepare.OVERLAY / "etc/init.d/S21mountall.sh",
            prepare.OVERLAY / "etc/init.d/S10udev",
        ):
            self.assertNotRegex(path.read_text(), r"\b(mkfs|sfdisk|resize2fs|fsck|e2fsck|mkswap)\b")

    @unittest.skipUnless(sys.platform.startswith("linux"), "needs POSIX shell")
    def test_autoconfig_validation(self):
        script = REPO / "scripts/verify/validate_autoconfigs.sh"
        valid = 'input_driver = "udev"\ninput_device = "Pad #1"\ninput_vendor_id = 123\ninput_product_id = 0\n'
        cases = [
            (None, False),
            ("", False),
            (valid, True),
            (valid.replace("\n", "\r\n"), False),
            (valid + "input_product_id = 1\n", False),
            (valid.replace("123", "65536"), False),
            (valid.replace("123", '""'), False),
            (valid.replace("123", "0x7B"), False),
        ]
        with tempfile.TemporaryDirectory(prefix="retron-profiles-") as tmp:
            for content, ok in cases:
                with self.subTest(content=content):
                    if content is not None:
                        (Path(tmp) / "game pad.cfg").write_bytes(content.encode())
                    result = subprocess.run(["sh", script, tmp], capture_output=True, check=False)
                    self.assertEqual(result.returncode == 0, ok, result.stderr)


if __name__ == "__main__":
    unittest.main()
