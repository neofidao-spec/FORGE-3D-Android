#!/usr/bin/env python3
"""Normalize mislabeled Android CPython extension suffixes in Blender's runtime payload.

The upstream Android Python build can contain AArch64 ELF extensions whose
filename still carries the macOS 'darwin' platform tag. CPython's FileFinder
does not glob arbitrary suffixes, so imports such as 'from .PyMaterialXCore
import *' cannot discover those files. Keep original filenames (their SONAMEs
and DT_NEEDED entries refer to them) and add Android-tagged aliases beside them.
"""
from __future__ import annotations

import argparse
import hashlib
import pathlib
import re
import shutil
import struct


DARWIN_SUFFIX = re.compile(r"^(?P<stem>.+)\.cpython-(?P<version>\d+)-darwin\.so$")


def file_sha256(path: pathlib.Path) -> bytes:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.digest()


def is_android_aarch64_elf(path: pathlib.Path) -> bool:
    with path.open("rb") as stream:
        header = stream.read(20)
    return (
        len(header) >= 20
        and header[:4] == b"\x7fELF"
        and header[4] == 2
        and header[5] == 1
        and struct.unpack_from("<H", header, 18)[0] == 183
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("site_packages", type=pathlib.Path)
    args = parser.parse_args()
    root = args.site_packages.resolve()
    if not root.is_dir():
        raise SystemExit(f"Python site-packages directory does not exist: {root}")

    candidates = sorted(root.rglob("*.cpython-*-darwin.so"))
    if not candidates:
        print("No Darwin-tagged CPython extension modules found; nothing to normalize.")
        return 0

    created = 0
    for source in candidates:
        if not is_android_aarch64_elf(source):
            raise SystemExit(f"Refusing to alias non-Android/AArch64 ELF: {source}")
        match = DARWIN_SUFFIX.fullmatch(source.name)
        if match is None:
            raise SystemExit(f"Unsupported extension suffix: {source.name}")
        target = source.with_name(
            f"{match.group('stem')}.cpython-{match.group('version')}-aarch64-linux-android.so"
        )
        if target.exists():
            if file_sha256(target) != file_sha256(source):
                raise SystemExit(f"Conflicting Android extension already exists: {target}")
            continue
        shutil.copy2(source, target)
        if not is_android_aarch64_elf(target):
            target.unlink(missing_ok=True)
            raise SystemExit(f"Generated alias failed ELF validation: {target}")
        created += 1

    print(f"Validated {len(candidates)} Android ELF extension(s); created {created} importable Android suffix alias(es).")
    for source in candidates:
        target = source.with_name(source.name.replace("-darwin.so", "-aarch64-linux-android.so"))
        if not target.is_file():
            raise SystemExit(f"Missing normalized extension alias: {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
