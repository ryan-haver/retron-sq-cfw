"""Check the SQ frontend patches and compile DRM discovery against an SQ fixture."""

import hashlib
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/build"))
from build_release import output_name, verify_sq_frontend
from sq_field import HISTORY_RUNTIME_SHA, LEGACY_RUNTIME_SHA, RUNTIME_SHA

ARCHIVE = ROOT / "buildroot/dl/retroarch-1.16.0.tar.gz"
PATCH = (
    ROOT
    / "buildroot/board/hyperkin/retron_sq/patches/retroarch/0001-select-compatible-sq-hdmi-controller.patch"
)
RETRY = PATCH.with_name("0003-retry-transient-sq-hdmi-mode-loss.patch")
SCANOUT = PATCH.with_name("0004-release-sq-scanout-buffers.patch")
SOURCE = Path("gfx/common/drm_common.c")
DRIVER = Path("gfx/drivers_context/drm_ctx.c")


class SqFrontend(unittest.TestCase):
    def test_source_revision_is_separate_from_pinned_runtime(self):
        for universal, flavor in ((False, "Hardware"), (True, "Universal")):
            args = SimpleNamespace(universal=universal, library_image=Path("library.img"),
                                   usb_ethernet=False, runtime_sha256=LEGACY_RUNTIME_SHA)
            self.assertEqual(output_name(args), f"RetroN-SQ-{flavor}-05.img")
            args.usb_ethernet = True
            self.assertEqual(output_name(args), f"RetroN-SQ-{flavor}-05-Ethernet.img")
            args.runtime_sha256 = HISTORY_RUNTIME_SHA
            self.assertEqual(output_name(args), f"RetroN-SQ-{flavor}-09-Ethernet.img")
            args.usb_ethernet = False
            self.assertEqual(output_name(args), f"RetroN-SQ-{flavor}-09.img")
            args.runtime_sha256 = RUNTIME_SHA
            self.assertEqual(output_name(args), f"RetroN-SQ-{flavor}-11.img")
            args.usb_ethernet = True
            self.assertEqual(output_name(args), f"RetroN-SQ-{flavor}-11-Ethernet.img")
            args.usb_ethernet = False
            args.runtime_sha256 = None
            args.from_source = True
            self.assertEqual(output_name(args), f"RetroN-SQ-{flavor}-12.img")
            args.from_source = False
            args.buildroot = Path("alternate")
            args.usb_ethernet = True
            self.assertEqual(output_name(args), f"RetroN-SQ-{flavor}-12-Ethernet.img")

    def test_history_patch_required_for_source_builds(self):
        with tempfile.TemporaryDirectory() as folder:
            binary = Path(folder) / "retroarch"
            hdmi = b"[DRM]: SQ HDMI route:\x00"
            menu = b"[Menu]: SQ playlist Quick Menu queued.\n"
            binary.write_bytes(hdmi)
            verify_sq_frontend(binary)
            with self.assertRaisesRegex(ValueError, "missing the SQ History fix"):
                verify_sq_frontend(binary, require_history=True)
            binary.write_bytes(menu)
            with self.assertRaisesRegex(ValueError, "missing the SQ HDMI fix"):
                verify_sq_frontend(binary, require_history=True)
            binary.write_bytes(hdmi + menu)
            verify_sq_frontend(binary, require_history=True)
            with self.assertRaisesRegex(ValueError, "missing the SQ HDMI retry"):
                verify_sq_frontend(binary, require_retry=True)
            binary.write_bytes(hdmi + menu + b"[DRM]: SQ HDMI retry: ready after %u waits.\n")
            verify_sq_frontend(binary, require_retry=True)
            with self.assertRaisesRegex(ValueError, "missing the SQ display buffer fix"):
                verify_sq_frontend(binary, require_scanout=True)
            binary.write_bytes(binary.read_bytes() + b"[KMS]: SQ front buffers released.\n")
            verify_sq_frontend(binary, require_scanout=True)


@unittest.skipUnless(
    sys.platform.startswith("linux")
    and ARCHIVE.is_file()
    and shutil.which("cc")
    and shutil.which("patch"),
    "requires local RetroArch 1.16 source, patch and cc",
)
class SqDisplay(unittest.TestCase):
    def extract_driver(self, tmp):
        self.assertEqual(
            hashlib.sha256(ARCHIVE.read_bytes()).hexdigest(),
            "36d5abbbcb4a3c6ff387ee1a336b6bb310a42d3968bdf00a88e207d85f663abd",
        )
        with tarfile.open(ARCHIVE, "r:gz") as stream:
            for path in SOURCE, DRIVER:
                file = stream.extractfile("RetroArch-1.16.0/" + path.as_posix())
                (tmp / path).parent.mkdir(parents=True, exist_ok=True)
                (tmp / path).write_bytes(file.read())

    @staticmethod
    def apply_patch(tmp, patch):
        subprocess.run(["patch", "--batch", "--fuzz=0", "-p1", "-i", patch],
                       cwd=tmp, capture_output=True, check=True)

    def test_return_scanout_before_egl_teardown(self):
        with tempfile.TemporaryDirectory(prefix="sq-scanout-") as folder:
            tmp = Path(folder)
            self.extract_driver(tmp)

            def build_case():
                # Compile the exact release functions against tracked buffer loans.
                text = (tmp / DRIVER).read_text()
                start = text.index("static bool gfx_ctx_drm_wait_flip(")
                end = text.index("static void gfx_ctx_drm_get_video_size(", start)
                free = text.index("static void free_drm_resources(", end)
                init = text.index("static void *gfx_ctx_drm_init(", free)
                (tmp / "sq_scanout.inc").write_text(text[start:end] + text[free:init])
                args = ["-std=c99", "-Wall", "-Wextra", "-Werror", "-I", tmp,
                        ROOT / "tests/arm/sq_scanout_test.c", "-o", tmp / "case"]
                subprocess.run(["cc", *args], check=True)
                return args

            self.apply_patch(tmp, PATCH)
            self.apply_patch(tmp, RETRY)
            build_case()
            before = subprocess.run([tmp / "case"], capture_output=True, timeout=10)
            self.assertEqual(before.returncode, 44, before.stderr)
            self.apply_patch(tmp, SCANOUT)
            args = build_case()
            subprocess.run([tmp / "case"], check=True, timeout=10)
            if shutil.which("arm-linux-gnueabihf-gcc") and shutil.which("qemu-arm"):
                subprocess.run(["arm-linux-gnueabihf-gcc", "-static", "-mcpu=cortex-a7",
                                *args], check=True)
                subprocess.run(["qemu-arm", "-cpu", "cortex-a7", tmp / "case"],
                               check=True, timeout=15)

    def test_refuse_stale_frontend(self):
        with tempfile.TemporaryDirectory() as folder:
            binary = Path(folder) / "retroarch"
            binary.write_bytes(b"[DRM]: Couldn't find DRM encoder.")
            with self.assertRaisesRegex(ValueError, "missing the SQ HDMI fix"):
                verify_sq_frontend(binary)

    def test_unassigned_hdmi_encoder(self):
        with tempfile.TemporaryDirectory(prefix="sq-drm-") as folder:
            tmp = Path(folder)
            self.extract_driver(tmp)
            for stub in (
                "compat/strl.h",
                "retro_miscellaneous.h",
                "verbosity.h",
                "gfx/common/drm_common.h",
            ):
                (tmp / stub).parent.mkdir(parents=True, exist_ok=True)
                (tmp / stub).touch()
            command = [
                "cc",
                "-std=c99",
                "-Wall",
                "-Wextra",
                "-Werror",
                "-I",
                tmp,
                ROOT / "tests/arm/sq_drm_test.c",
                "-o",
                tmp / "case",
            ]
            subprocess.run(command, check=True)
            # Verify that the same fixture catches the blank screen first.
            failed = subprocess.run([tmp / "case"], capture_output=True)
            self.assertEqual(failed.returncode, 42, failed.stderr)
            self.apply_patch(tmp, PATCH)
            subprocess.run(command, check=True)
            failed = subprocess.run([tmp / "case"], capture_output=True)
            self.assertEqual(failed.returncode, 43, failed.stderr)
            self.apply_patch(tmp, RETRY)
            self.apply_patch(tmp, SCANOUT)
            subprocess.run(command, check=True)
            subprocess.run([tmp / "case"], check=True)
            if shutil.which("arm-linux-gnueabihf-gcc") and shutil.which("qemu-arm"):
                subprocess.run(
                    [
                        "arm-linux-gnueabihf-gcc",
                        "-static",
                        "-mcpu=cortex-a7",
                        *command[1:],
                    ],
                    check=True,
                )
                subprocess.run(
                    ["qemu-arm", "-cpu", "cortex-a7", tmp / "case"], check=True
                )


if __name__ == "__main__":
    unittest.main()
