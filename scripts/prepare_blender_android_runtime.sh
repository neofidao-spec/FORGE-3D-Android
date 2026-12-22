#!/usr/bin/env bash
# Prepare the exact pinned Blender Android source and its build inputs.
# Usage:
#   scripts/prepare_blender_android_runtime.sh
#   scripts/prepare_blender_android_runtime.sh --build
#   scripts/prepare_blender_android_runtime.sh --build --install --run
#
# The script never modifies the FORGE source tree. Runtime sources and build
# outputs live outside this repository unless FORGE_BLENDER_SOURCE_DIR is set.

set -Eeuo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LOCK="$ROOT/upstream/blender-android.lock.json"
BUILD_BASE="${FORGE_BLENDER_BUILD_BASE:-$ROOT/.cache/blender_build_android}"
SOURCE_DIR="${FORGE_BLENDER_SOURCE_DIR:-$ROOT/.cache/blender-android-source}"
BUILD=0
INSTALL=0
RUN=0
INCREMENTAL=0

usage() {
  cat <<'USAGE'
Usage: prepare_blender_android_runtime.sh [--build] [--incremental] [--install] [--run]
  --build        Build the pinned Blender Android lite APK (long, resource-heavy).
  --incremental  Reuse existing host/target build trees when --build is set (local iteration).
  --install      Install the APK to an adb-connected Android device (requires --build).
  --run          Launch the installed Blender app (requires --build and --install).

Environment:
  FORGE_DISABLE_CCACHE=1  Disable automatic ccache compiler launcher detection.

Required host: Linux x86_64, JDK 17, Android SDK, pinned NDK, CMake >= 3.26,
Ninja, Git LFS, and Blender's documented native build prerequisites.
USAGE
}

while (($#)); do
  case "$1" in
    --build) BUILD=1 ;;
    --incremental) INCREMENTAL=1 ;;
    --install) INSTALL=1 ;;
    --run) RUN=1 ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown argument: $1" >&2; usage >&2; exit 2 ;;
  esac
  shift
done

if (( INSTALL && ! BUILD )); then
  echo "--install requires --build" >&2; exit 2
fi
if (( RUN && ! INSTALL )); then
  echo "--run requires --install" >&2; exit 2
fi

command -v python3 >/dev/null || { echo "python3 is required" >&2; exit 1; }
read_lock() {
  python3 - "$LOCK" "$1" <<'PY'
import json, sys
from pathlib import Path
lock = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
value = lock
for part in sys.argv[2].split("."):
    value = value[part]
print(value)
PY
}

BLENDER_REPO="$(read_lock runtime.repository)"
BLENDER_COMMIT="$(read_lock runtime.commit)"
HOST_LIB="$(read_lock sourceCompleteness.hostSubmodule.path)"
HOST_COMMIT="$(read_lock sourceCompleteness.hostSubmodule.commit)"
HOST_REMOTE="$(read_lock sourceCompleteness.hostSubmodule.remote)"
ANDROID_LIB="$(read_lock sourceCompleteness.androidSubmodule.path)"
ANDROID_COMMIT="$(read_lock sourceCompleteness.androidSubmodule.commit)"
ANDROID_REMOTE="$(read_lock sourceCompleteness.androidSubmodule.remote)"
VULKAN_REPO="$(read_lock android.vulkanHeadersRepository)"
VULKAN_COMMIT="$(read_lock android.vulkanHeadersCommit)"
VULKAN_VERSION="$(read_lock android.vulkanHeadersVersion)"
NDK_VERSION="$(read_lock android.ndk)"

if [[ "$(uname -s)" != "Linux" || "$(uname -m)" != "x86_64" ]]; then
  echo "This first reproducible build path is pinned to Linux x86_64." >&2
  echo "Use a Linux x86_64 host; macOS support can be added as a separately pinned profile." >&2
  exit 1
fi

for tool in git cmake ninja java javac zip unzip patchelf pkg-config; do
  command -v "$tool" >/dev/null || { echo "Missing required tool: $tool" >&2; exit 1; }
done
git lfs version >/dev/null 2>&1 || {
  echo "Git LFS is required. Install git-lfs before preparing Blender." >&2; exit 1;
}

mkdir -p "$(dirname "$SOURCE_DIR")" "$BUILD_BASE"
if [[ ! -d "$SOURCE_DIR/.git" ]]; then
  if [[ -e "$SOURCE_DIR" ]]; then
    echo "Source path exists but is not a Git checkout: $SOURCE_DIR" >&2
    exit 1
  fi
  git clone --no-checkout --filter=blob:none "$BLENDER_REPO" "$SOURCE_DIR" || \
    git clone --no-checkout "$BLENDER_REPO" "$SOURCE_DIR"
fi

ORIGIN="$(git -C "$SOURCE_DIR" remote get-url origin)"
if [[ "$ORIGIN" != "$BLENDER_REPO" ]]; then
  echo "Unexpected Blender origin: $ORIGIN" >&2
  echo "Expected: $BLENDER_REPO" >&2
  exit 1
fi

git -C "$SOURCE_DIR" fetch --depth 1 --no-tags origin "$BLENDER_COMMIT" || \
  git -C "$SOURCE_DIR" fetch --no-tags origin "$BLENDER_COMMIT"
git -C "$SOURCE_DIR" checkout --detach "$BLENDER_COMMIT"
ACTUAL_COMMIT="$(git -C "$SOURCE_DIR" rev-parse HEAD)"
[[ "$ACTUAL_COMMIT" == "$BLENDER_COMMIT" ]] || {
  echo "Blender commit mismatch: $ACTUAL_COMMIT != $BLENDER_COMMIT" >&2; exit 1;
}

# Keep anonymous LFS credentials scoped to projects.blender.org. Never install
# an empty credential helper globally: that can break authenticated GitHub use.
git -C "$SOURCE_DIR" config lfs.url "https://projects.blender.org/blender/blender.git/info/lfs"
git -C "$SOURCE_DIR" config credential.https://projects.blender.org.helper \
  '!f() { echo username=; echo password=; }; f'
git -C "$SOURCE_DIR" lfs install --local
git -C "$SOURCE_DIR" lfs pull
git -C "$SOURCE_DIR" lfs fsck

# The host code generators need the matching Linux dependency submodule.
CONFIGURED_HOST_REMOTE="$(git -C "$SOURCE_DIR" config -f .gitmodules --get "submodule.$HOST_LIB.url")"
CONFIGURED_ANDROID_REMOTE="$(git -C "$SOURCE_DIR" config -f .gitmodules --get "submodule.$ANDROID_LIB.url")"
[[ "$CONFIGURED_HOST_REMOTE" == "$HOST_REMOTE" ]] || {
  echo "Unexpected host submodule URL: $CONFIGURED_HOST_REMOTE" >&2; exit 1;
}
[[ "$CONFIGURED_ANDROID_REMOTE" == "$ANDROID_REMOTE" ]] || {
  echo "Unexpected Android submodule URL: $CONFIGURED_ANDROID_REMOTE" >&2; exit 1;
}
git -C "$SOURCE_DIR" -c "submodule.$HOST_LIB.update=checkout" submodule update --init --depth 1 "$HOST_LIB" || \
  git -C "$SOURCE_DIR" -c "submodule.$HOST_LIB.update=checkout" submodule update --init "$HOST_LIB"
ACTUAL_HOST_REMOTE="$(git -C "$SOURCE_DIR/$HOST_LIB" remote get-url origin)"
[[ "$ACTUAL_HOST_REMOTE" == "$HOST_REMOTE" ]] || {
  echo "Host submodule remote mismatch: $ACTUAL_HOST_REMOTE" >&2; exit 1;
}
ACTUAL_HOST_COMMIT="$(git -C "$SOURCE_DIR/$HOST_LIB" rev-parse HEAD)"
[[ "$ACTUAL_HOST_COMMIT" == "$HOST_COMMIT" ]] || {
  echo "Host dependency commit mismatch: $ACTUAL_HOST_COMMIT != $HOST_COMMIT" >&2; exit 1;
}

# Android prebuilt libraries are pinned independently from the source mirror.
git -C "$SOURCE_DIR" submodule update --init --depth 1 "$ANDROID_LIB" || \
  git -C "$SOURCE_DIR" submodule update --init "$ANDROID_LIB"
ACTUAL_ANDROID_REMOTE="$(git -C "$SOURCE_DIR/$ANDROID_LIB" remote get-url origin)"
[[ "$ACTUAL_ANDROID_REMOTE" == "$ANDROID_REMOTE" ]] || {
  echo "Android submodule remote mismatch: $ACTUAL_ANDROID_REMOTE" >&2; exit 1;
}
ACTUAL_ANDROID_COMMIT="$(git -C "$SOURCE_DIR/$ANDROID_LIB" rev-parse HEAD)"
[[ "$ACTUAL_ANDROID_COMMIT" == "$ANDROID_COMMIT" ]] || {
  echo "Android dependency commit mismatch: $ACTUAL_ANDROID_COMMIT != $ANDROID_COMMIT" >&2; exit 1;
}

# Vulkan headers are also pinned to an immutable commit, not a moving tag.
VULKAN_SOURCE="$BUILD_BASE/src/Vulkan-Headers"
if [[ ! -d "$VULKAN_SOURCE/.git" ]]; then
  git clone --no-checkout --filter=blob:none "$VULKAN_REPO" "$VULKAN_SOURCE" || \
    git clone --no-checkout "$VULKAN_REPO" "$VULKAN_SOURCE"
fi
git -C "$VULKAN_SOURCE" fetch --depth 1 --no-tags origin "$VULKAN_COMMIT" || \
  git -C "$VULKAN_SOURCE" fetch --no-tags origin "$VULKAN_COMMIT"
git -C "$VULKAN_SOURCE" checkout --detach "$VULKAN_COMMIT"
[[ "$(git -C "$VULKAN_SOURCE" rev-parse HEAD)" == "$VULKAN_COMMIT" ]] || {
  echo "Vulkan-Headers commit verification failed" >&2; exit 1;
}
VULKAN_DEST="$BUILD_BASE/lib/vulkan_headers"
mkdir -p "$VULKAN_DEST"
rm -rf "$VULKAN_DEST/include"
cp -a "$VULKAN_SOURCE/include" "$VULKAN_DEST/include"

echo
echo "Pinned source inputs verified:"
echo "  Blender:       $BLENDER_COMMIT"
echo "  Host libs:     $HOST_COMMIT"
echo "  Android libs:  $ANDROID_COMMIT"
echo "  Vulkan headers v$VULKAN_VERSION: $VULKAN_COMMIT"
echo "  Source path:   $SOURCE_DIR"
echo "  Build base:    $BUILD_BASE"

if (( ! BUILD )); then
  echo "Preparation complete. Run with --build to compile the lite APK."
  exit 0
fi

# Apply FORGE-specific packaging fixes only after the upstream source commit and
# submodule pins have been verified. The patcher is idempotent and checks its anchor.
export FORGE_ANDROID_REPO_ROOT="$ROOT"
# Ensure Android logcat symbols are linked even when the lite profile disables FFmpeg.
python3 "$ROOT/scripts/patch_blender_android_log_link.py" "$SOURCE_DIR"
python3 "$ROOT/scripts/patch_blender_android_fcp.py" "$SOURCE_DIR" "$ROOT"
python3 "$ROOT/scripts/patch_blender_android_packaging.py" "$SOURCE_DIR"

# env.sh owns the toolchain paths. Source it in a child shell, then verify the
# exact NDK before invoking Blender's canonical build wrapper.
(
  set -Eeuo pipefail
  # Match build_apk.sh exactly: it clears SDK/NDK overrides before sourcing
  # env.sh, so validate the same resolved toolchain rather than a custom path
  # that the canonical build entry point would later ignore.
  unset ANDROID_HOME ANDROID_NDK_ROOT ANDROID_NDK_HOME
  source "$SOURCE_DIR/build_files/android/env.sh" >/dev/null
  [[ "$ANDROID_NDK_VERSION" == "$NDK_VERSION" ]] || {
    echo "NDK mismatch: $ANDROID_NDK_VERSION != $NDK_VERSION" >&2; exit 1;
  }
  [[ -x "$ANDROID_NDK_ROOT/toolchains/llvm/prebuilt/linux-x86_64/bin/clang" ]] || {
    echo "Pinned Android NDK is missing/incomplete: $ANDROID_NDK_ROOT" >&2; exit 1;
  }
  [[ -f "$ANDROID_HOME/platforms/android-35/android.jar" ]] || {
    echo "Android platform android-35 is missing from $ANDROID_HOME" >&2; exit 1;
  }
  CMAKE_VERSION="$(cmake --version | head -n1 | awk '{print $3}')"
  python3 - "$CMAKE_VERSION" <<'PY'
import sys
parts = tuple(int(x) for x in sys.argv[1].split(".")[:2])
if parts < (3, 26):
    raise SystemExit(f"CMake >= 3.26 required, found {sys.argv[1]}")
PY
  HOST_CC_KIND="$("$ANDROID_HOST_CC" --version | head -n1)"
  HOST_CC_VERSION="$("$ANDROID_HOST_CC" -dumpfullversion -dumpversion)"
  python3 - "$HOST_CC_KIND" "$HOST_CC_VERSION" <<'PY'
import re, sys
kind = sys.argv[1].lower()
match = re.match(r"(\d+)", sys.argv[2])
if not match:
    raise SystemExit(f"Cannot identify Blender host compiler version: {sys.argv[1]} {sys.argv[2]}")
version = int(match.group(1))
minimum = 17 if "clang" in kind else 14
if version < minimum:
    raise SystemExit(
        f"Host compiler too old ({sys.argv[1]} {sys.argv[2]}): "
        "need GCC >= 14 or Clang >= 17"
    )
PY
  java -version 2>&1 | grep -q '17\.' || {
    echo "JDK 17 is required by the pinned packaging setup." >&2; exit 1;
  }

  # build.py hard-codes its output directory from the Blender checkout path.
  # Invoke the canonical build_apk.sh directly so BUILD_BASE remains explicit.
  if (( ! INCREMENTAL )); then
    rm -rf "$BUILD_BASE/build_android_lite" \
           "$BUILD_BASE/build_host_tools_lite" \
           "$BUILD_BASE/android_apk_stage_lite"
  else
    echo "Incremental build enabled: reusing existing build directories under $BUILD_BASE"
  fi
  if [[ "${FORGE_DISABLE_CCACHE:-0}" != "1" ]] && command -v ccache >/dev/null 2>&1; then
    export CMAKE_C_COMPILER_LAUNCHER="${CMAKE_C_COMPILER_LAUNCHER:-ccache}"
    export CMAKE_CXX_COMPILER_LAUNCHER="${CMAKE_CXX_COMPILER_LAUNCHER:-ccache}"
    echo "Compiler cache enabled: CMAKE_C_COMPILER_LAUNCHER=$CMAKE_C_COMPILER_LAUNCHER"
  fi
  BUILD_BASE="$BUILD_BASE" "$SOURCE_DIR/build_files/android/build_apk.sh" lite
  APK="$BUILD_BASE/android_apk_stage_lite/blender-lite.apk"
  [[ -s "$APK" ]] || { echo "Build completed without expected APK: $APK" >&2; exit 1; }
  "$ANDROID_HOME/build-tools/35.0.1/apksigner" verify "$APK"
  echo "Verified APK: $APK"

  if (( INSTALL )); then
    command -v adb >/dev/null || { echo "adb is required for --install" >&2; exit 1; }
    adb get-state >/dev/null
    adb install -r "$APK"
  fi
  if (( RUN )); then
    adb shell am force-stop org.blender.blender
    adb shell am start -n org.blender.blender/.BlenderActivity
  fi
)
