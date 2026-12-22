#!/usr/bin/env python3
"""Offline regression tests for the FORGE Android packaging patches."""
from __future__ import annotations

import pathlib
import struct
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


class AndroidPackagingPatchTests(unittest.TestCase):
    def run_script(self, script: str, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(ROOT / "scripts" / script), *args],
            text=True, capture_output=True, check=False,
        )

    @staticmethod
    def fake_aarch64_elf() -> bytes:
        header = bytearray(64)
        header[:4] = b"\x7fELF"
        header[4] = 2  # ELF64
        header[5] = 1  # little-endian
        struct.pack_into("<H", header, 18, 183)  # EM_AARCH64
        return bytes(header) + b"FORGE_TEST_PAYLOAD"

    def test_suffix_normalization_and_idempotence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            package = pathlib.Path(tmp) / "site-packages" / "MaterialX"
            package.mkdir(parents=True)
            source = package / "PyMaterialXCore.cpython-313-darwin.so"
            source.write_bytes(self.fake_aarch64_elf())

            first = self.run_script("fix_android_python_extension_suffixes.py", str(package))
            self.assertEqual(first.returncode, 0, first.stderr)
            target = package / "PyMaterialXCore.cpython-313-aarch64-linux-android.so"
            self.assertTrue(target.is_file())
            self.assertEqual(source.read_bytes(), target.read_bytes())

            second = self.run_script("fix_android_python_extension_suffixes.py", str(package))
            self.assertEqual(second.returncode, 0, second.stderr)
            self.assertIn("created 0", second.stdout)

    def test_rejects_non_aarch64_or_non_elf_module(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            package = pathlib.Path(tmp) / "site-packages"
            package.mkdir()
            (package / "bad.cpython-313-darwin.so").write_bytes(b"not-an-elf")
            result = self.run_script("fix_android_python_extension_suffixes.py", str(package))
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("Refusing to alias", result.stderr)

    def test_upstream_patch_is_idempotent_and_refuses_ambiguous_anchor(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            source = pathlib.Path(tmp)
            package = source / "build_files/android/apk/package.sh"
            build_apk = source / "build_files/android/build_apk.sh"
            package.parent.mkdir(parents=True)
            anchor = '( cd "$PAYLOAD" && zip -qr -X "$ASSETS/blender_runtime.zip" . )'
            package.write_text(
                "#!/usr/bin/env bash\n"
                "SITE=/tmp/site\n"
                'MSGFMT="$BUILD_BASE/build_host_tools_$CONFIG/bin/msgfmt"\n'
                + anchor + "\n",
                encoding="utf-8",
            )
            build_apk.write_text(
                "#!/usr/bin/env bash\n"
                'echo "=== [$CONFIG] host codegen tools ==="\n'
                'if [ ! -x "$HOST/bin/makesdna" ]; then\n'
                '  echo "building legacy host tools"\n'
                'fi\n'
                'cmake -S . -B "$BUILD" -G Ninja \\\n'
                '  -DCMAKE_TOOLCHAIN_FILE="$ANDROID_TOOLCHAIN_FILE" \\\n'
                '  -DANDROID_ABI="$ANDROID_ABI"\n',
                encoding="utf-8",
            )
            first = self.run_script("patch_blender_android_packaging.py", str(source))
            self.assertEqual(first.returncode, 0, first.stderr)
            patched_pkg = package.read_text(encoding="utf-8")
            patched_build = build_apk.read_text(encoding="utf-8")
            self.assertEqual(patched_pkg.count("fix_android_python_extension_suffixes.py"), 1)
            self.assertEqual(patched_pkg.count('MSGFMT="$BUILD/host_tools/bin/msgfmt"'), 1)
            self.assertEqual(patched_build.count("FORGE_SKIP_LEGACY_HOST_TOOLS:-1"), 1)
            self.assertEqual(patched_build.count('TARGET_FEATURES_ARGS=(-C "$FEATURES")'), 1)

            for script in (package, build_apk):
                syntax = subprocess.run(["bash", "-n", str(script)], text=True, capture_output=True)
                self.assertEqual(syntax.returncode, 0, syntax.stderr)

            second = self.run_script("patch_blender_android_packaging.py", str(source))
            self.assertEqual(second.returncode, 0, second.stderr)
            self.assertEqual(package.read_text(encoding="utf-8"), patched_pkg)
            self.assertEqual(build_apk.read_text(encoding="utf-8"), patched_build)

            package.write_text(
                "#!/usr/bin/env bash\n"
                'MSGFMT="$BUILD_BASE/build_host_tools_$CONFIG/bin/msgfmt"\n'
                + anchor + "\n" + anchor + "\n",
                encoding="utf-8",
            )
            bad = self.run_script("patch_blender_android_packaging.py", str(source))
            self.assertNotEqual(bad.returncode, 0)
            self.assertIn("exactly one", bad.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
