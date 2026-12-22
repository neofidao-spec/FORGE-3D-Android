#!/usr/bin/env python3
"""Apply the small, reviewable FORGE packaging patch to the pinned Blender checkout."""
from __future__ import annotations

import argparse
import pathlib
import sys

ANCHOR = '( cd "$PAYLOAD" && zip -qr -X "$ASSETS/blender_runtime.zip" . )'
INJECTION = (
    'python3 "$FORGE_ANDROID_REPO_ROOT/scripts/fix_android_python_extension_suffixes.py" "$SITE"\n'
)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("blender_source", type=pathlib.Path)
    args = parser.parse_args()
    source = args.blender_source.resolve()
    package = source / "build_files/android/apk/package.sh"
    if not package.is_file():
        raise SystemExit(f"Not a Blender Android source checkout: {source}")
    text = package.read_text(encoding="utf-8")
    if text.count(ANCHOR) != 1:
        raise SystemExit("Expected exactly one runtime ZIP packaging anchor; refusing ambiguous patch")
    if INJECTION.strip() in text:
        print("FORGE Android packaging patch already applied.")
        return 0
    patched = text.replace(ANCHOR, INJECTION + ANCHOR)
    package.write_text(patched, encoding="utf-8")
    check = package.read_text(encoding="utf-8")
    if check.count(INJECTION.strip()) != 1:
        raise SystemExit("Packaging patch verification failed")
    print(f"Applied FORGE Android Python extension suffix fix to {package}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
