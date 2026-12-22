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

MSGFMT_ANCHOR = 'MSGFMT="$BUILD_BASE/build_host_tools_$CONFIG/bin/msgfmt"\n'
MSGFMT_REPLACEMENT = (
    'MSGFMT="$BUILD/host_tools/bin/msgfmt"\n'
    '[ -x "$MSGFMT" ] || MSGFMT="$BUILD_BASE/build_host_tools_$CONFIG/bin/msgfmt"\n'
)

HOST_TOOLS_ANCHOR = 'if [ ! -x "$HOST/bin/makesdna" ]; then\n'
HOST_TOOLS_REPLACEMENT = (
    'if [ "${FORGE_SKIP_LEGACY_HOST_TOOLS:-1}" = "1" ]; then\n'
    '  echo "[build_apk] skipping redundant outer host_tools build '
    '(host_tools.cmake builds matching tools inside $BUILD/host_tools)"\n'
    'elif [ ! -x "$HOST/bin/makesdna" ]; then\n'
)

TARGET_CMAKE_ANCHOR = (
    'cmake -S . -B "$BUILD" -G Ninja \\\n'
    '  -DCMAKE_TOOLCHAIN_FILE="$ANDROID_TOOLCHAIN_FILE" \\\n'
)
TARGET_CMAKE_REPLACEMENT = (
    'TARGET_FEATURES_ARGS=()\n'
    'if [ "${FORGE_APPLY_TARGET_FEATURES:-1}" = "1" ]; then\n'
    '  echo "[build_apk] target features: $FEATURES"\n'
    '  TARGET_FEATURES_ARGS=(-C "$FEATURES")\n'
    'fi\n'
    'cmake -S . -B "$BUILD" -G Ninja "${TARGET_FEATURES_ARGS[@]}" \\\n'
    '  -DCMAKE_TOOLCHAIN_FILE="$ANDROID_TOOLCHAIN_FILE" \\\n'
)


def apply_patch(
    path: pathlib.Path,
    anchor: str,
    replacement: str,
    label: str,
    *,
    already_marker: str | None = None,
) -> bool:
    text = path.read_text(encoding="utf-8")
    marker = already_marker if already_marker is not None else replacement.strip()
    if marker in text:
        return False
    occurrences = text.count(anchor)
    if occurrences != 1:
        raise SystemExit(
            f"{label}: expected exactly one anchor in {path.name}, found {occurrences}; "
            "refusing ambiguous patch"
        )
    updated = text.replace(anchor, replacement, 1)
    path.write_text(updated, encoding="utf-8")
    check = path.read_text(encoding="utf-8")
    if check.count(marker) != 1:
        raise SystemExit(f"{label}: patch verification failed for {path.name}")
    return True


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("blender_source", type=pathlib.Path)
    args = parser.parse_args()
    source = args.blender_source.resolve()
    package = source / "build_files/android/apk/package.sh"
    build_apk = source / "build_files/android/build_apk.sh"
    if not package.is_file() or not build_apk.is_file():
        raise SystemExit(f"Not a Blender Android source checkout: {source}")

    changed = []
    if apply_patch(
        package,
        ANCHOR,
        INJECTION + ANCHOR,
        "Python extension suffix fix",
        already_marker=INJECTION.strip(),
    ):
        changed.append("python-extension-suffixes")
    if apply_patch(
        package,
        MSGFMT_ANCHOR,
        MSGFMT_REPLACEMENT,
        "package.sh msgfmt nested host_tools path",
        already_marker='MSGFMT="$BUILD/host_tools/bin/msgfmt"',
    ):
        changed.append("package-msgfmt-fallback")
    if apply_patch(
        build_apk,
        HOST_TOOLS_ANCHOR,
        HOST_TOOLS_REPLACEMENT,
        "skip redundant outer host_tools build",
        already_marker='FORGE_SKIP_LEGACY_HOST_TOOLS:-1',
    ):
        changed.append("skip-legacy-host-tools")
    if apply_patch(
        build_apk,
        TARGET_CMAKE_ANCHOR,
        TARGET_CMAKE_REPLACEMENT,
        "apply target feature profile to Android CMake configure",
        already_marker='FORGE_APPLY_TARGET_FEATURES:-1',
    ):
        changed.append("apply-target-features")

    if changed:
        print(f"Applied FORGE Android build/packaging patches: {', '.join(changed)}")
    else:
        print("FORGE Android build/packaging patches already applied.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
