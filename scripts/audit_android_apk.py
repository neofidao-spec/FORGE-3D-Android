#!/usr/bin/env python3
"""Structural audit for the Blender Android APK candidate.

This deliberately checks binary headers, not filename suffixes: some bundled
Python extensions have platform tags in their names that do not identify the
actual ELF target architecture.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import pathlib
import re
import struct
import subprocess
import zipfile


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("apk", type=pathlib.Path)
    parser.add_argument("--aapt", required=True, type=pathlib.Path)
    parser.add_argument("--report", required=True, type=pathlib.Path)
    args = parser.parse_args()

    apk = args.apk
    if not apk.is_file() or apk.stat().st_size == 0:
        raise SystemExit(f"APK missing or empty: {apk}")

    badging = subprocess.run(
        [str(args.aapt), "dump", "badging", str(apk)],
        check=True, capture_output=True, text=True,
    ).stdout
    package = re.search(r"^package: name='([^']+)'", badging, re.MULTILINE)
    if not package or package.group(1) != "org.blender.blender":
        raise SystemExit("Unexpected or missing Android package name")

    permission_dump = subprocess.run(
        [str(args.aapt), "dump", "permissions", str(apk)],
        check=True, capture_output=True, text=True,
    ).stdout
    has_all_files_access = "android.permission.MANAGE_EXTERNAL_STORAGE" in permission_dump

    with zipfile.ZipFile(apk) as archive:
        names = archive.namelist()
        native = sorted(
            name for name in names
            if name.startswith("lib/arm64-v8a/") and name.endswith(".so")
        )
        other_abis = sorted(
            name for name in names
            if name.startswith("lib/") and name.endswith(".so")
            and not name.startswith("lib/arm64-v8a/")
        )
        required = {
            "lib/arm64-v8a/libblender.so",
            "lib/arm64-v8a/libc++_shared.so",
            "lib/arm64-v8a/libpython3_13_bin.so",
        }
        missing = sorted(required.difference(native))
        if missing:
            raise SystemExit("Missing required native payload: " + ", ".join(missing))
        if not native:
            raise SystemExit("No arm64-v8a native libraries found")
        if other_abis:
            raise SystemExit("Unexpected non-arm64 native libraries: " + ", ".join(other_abis))

        failures = []
        darwin_named = []
        for name in native:
            with archive.open(name) as stream:
                header = stream.read(20)
            if len(header) < 20 or header[:4] != b"\x7fELF":
                failures.append(f"{name}: not ELF")
                continue
            elf_class, data_encoding = header[4], header[5]
            if elf_class != 2 or data_encoding != 1:
                failures.append(f"{name}: expected ELF64 little-endian")
                continue
            machine = struct.unpack_from("<H", header, 18)[0]
            if machine != 183:
                failures.append(f"{name}: ELF machine={machine}, expected AArch64(183)")
            if "darwin" in pathlib.PurePosixPath(name).name.lower():
                darwin_named.append(name)
        if failures:
            raise SystemExit("Native library ABI audit failed:\n" + "\n".join(failures))

        runtime_alias_count = 0
        runtime_darwin_modules = []
        runtime_name = "assets/blender_runtime.zip"
        if runtime_name not in names:
            raise SystemExit("Missing bundled Blender runtime ZIP")
        with zipfile.ZipFile(io.BytesIO(archive.read(runtime_name))) as runtime:
            runtime_names = set(runtime.namelist())
            for name in sorted(runtime_names):
                match = re.search(r"^(.*)\\.cpython-(\\d+)-darwin\\.so$", name)
                if not match:
                    continue
                runtime_darwin_modules.append(name)
                alias = (
                    f"{match.group(1)}.cpython-{match.group(2)}-aarch64-linux-android.so"
                )
                if alias not in runtime_names:
                    raise SystemExit(
                        f"Python extension is not importable on Android: missing {alias}"
                    )
                with runtime.open(alias) as stream:
                    header = stream.read(20)
                if (
                    len(header) < 20 or header[:4] != b"\\x7fELF" or
                    header[4] != 2 or header[5] != 1 or
                    struct.unpack_from("<H", header, 18)[0] != 183
                ):
                    raise SystemExit(f"Normalized Python extension is not AArch64 ELF: {alias}")
                runtime_alias_count += 1

    digest_state = hashlib.sha256()
    with apk.open("rb") as apk_stream:
        for chunk in iter(lambda: apk_stream.read(1024 * 1024), b""):
            digest_state.update(chunk)
    digest = digest_state.hexdigest()
    lines = [
        "FORGE Android runtime APK structural audit",
        f"package=org.blender.blender",
        f"apk={apk.name}",
        f"size_bytes={apk.stat().st_size}",
        f"sha256={digest}",
        "abi=arm64-v8a",
        f"native_library_count={len(native)}",
        "elf_validation=PASS (ELF64 little-endian, AArch64)",
        f"darwin_tagged_native_library_filenames={len(darwin_named)}",
        f"runtime_darwin_python_extensions={len(runtime_darwin_modules)}",
        f"runtime_android_import_aliases={runtime_alias_count}",
        f"manage_external_storage_permission={'PRESENT' if has_all_files_access else 'ABSENT'}",
        "",
        "Native libraries:",
        *native,
    ]
    if darwin_named:
        lines += ["", "Filename tags requiring semantic review (ELF headers passed):", *darwin_named]
    if has_all_files_access:
        lines += [
            "",
            "SAF follow-up: upstream APK currently requests MANAGE_EXTERNAL_STORAGE.",
            "This is recorded as a product-integration issue; this audit does not grant or endorse that permission.",
        ]
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines[:12]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
