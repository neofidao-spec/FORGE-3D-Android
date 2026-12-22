#!/usr/bin/env python3
"""Ensure Android logcat symbols are linked in every Blender Android build profile."""
from pathlib import Path
import sys

def main() -> int:
    if len(sys.argv) != 2:
        raise SystemExit('usage: patch_blender_android_log_link.py BLENDER_SOURCE')
    path = Path(sys.argv[1]).resolve() / 'build_files/cmake/platform/platform_android.cmake'
    if not path.is_file():
        raise SystemExit(f'Android platform CMake file missing: {path}')
    source = path.read_text(encoding='utf-8')
    line = 'list(APPEND PLATFORM_LINKLIBS -llog)'
    if source.count(line) > 1:
        raise SystemExit('Android log library link appears more than once; refusing ambiguous configuration')
    if source.count(line) == 1:
        print('Android log library link already present exactly once.')
        return 0
    anchor = 'include(${CMAKE_SOURCE_DIR}/build_files/android/android_features_${BLENDER_ANDROID_CONFIG}.cmake)\n'
    if source.count(anchor) != 1:
        raise SystemExit('Expected exactly one Android feature-profile anchor; refusing ambiguous patch')
    updated = source.replace(anchor, anchor + '\n# Android logging is used by GHOST, GPU, draw, and creator in every profile.\n' + line + '\n', 1)
    path.write_text(updated, encoding='utf-8')
    check = path.read_text(encoding='utf-8')
    if check.count(line) != 1:
        raise SystemExit('Post-patch verification failed: expected one unconditional -llog entry')
    print('Patched Android platform link libraries: -llog is unconditional.')
    return 0

if __name__ == '__main__':
    raise SystemExit(main())
