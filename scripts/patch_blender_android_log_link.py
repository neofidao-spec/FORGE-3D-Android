#!/usr/bin/env python3
"""Link Android's log library directly to Blender's shared runtime target."""
from pathlib import Path
import sys


def main() -> int:
    if len(sys.argv) != 2:
        raise SystemExit("usage: patch_blender_android_log_link.py BLENDER_SOURCE")
    path = Path(sys.argv[1]).resolve() / "source/creator/CMakeLists.txt"
    if not path.is_file():
        raise SystemExit(f"Blender creator CMake file missing: {path}")

    source = path.read_text(encoding="utf-8")
    block = "if(ANDROID)\n  # GHOST, GPU, draw, and creator call Android logcat APIs.\n  target_link_libraries(blender PRIVATE log)\nendif()\n"
    if source.count("target_link_libraries(blender PRIVATE log)") > 1:
        raise SystemExit("Android log target link appears more than once; refusing ambiguous configuration")
    if block in source:
        print("Android log library is already linked directly to the Blender target.")
        return 0

    anchor = "target_link_libraries(blender PRIVATE ${LIB})\n"
    if source.count(anchor) != 1:
        raise SystemExit("Expected exactly one Blender target library anchor; refusing ambiguous patch")

    updated = source.replace(anchor, anchor + block, 1)
    path.write_text(updated, encoding="utf-8")
    check = path.read_text(encoding="utf-8")
    if check.count("target_link_libraries(blender PRIVATE log)") != 1:
        raise SystemExit("Post-patch verification failed: expected one direct Android log link")
    print("Patched Blender creator target: Android log library linked directly.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
