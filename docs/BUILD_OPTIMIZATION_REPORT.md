# Build & Bridge Optimization Report

Baseline evidence: GitHub Actions run [51096709248](https://github.com/neofidao-spec/FORGE-3D-Android/actions/runs/51096709248) (`Blender Android lite runtime build`, `ubuntu-24.04`, 4 vCPU, 15 GiB RAM, 83 GiB free disk).

## Measured baseline breakdown (`64m 21s` / `3860.7s`)

| Phase | Time | Notes |
| --- | ---: | --- |
| Host prerequisites + NDK r30-beta1 + SDK install | `0m 40s` | Downloaded NDK zip and SDK packages from scratch every run |
| Clone `simfeo/blender` (un-shallow) | `1m 17s` | Full git history fetched |
| Git LFS pull + fsck | `2m 18s` | Uncached LFS pull from `projects.blender.org` |
| Submodules (`lib/linux_x64`, `lib/android_arm64`) | `2m 19s` | `1m 34s` + `0m 45s`, un-shallow |
| Clone `Vulkan-Headers` | `0m 10s` | Full git history fetched |
| `build_host_tools_lite` (345 targets) | `3m 16s` | Built with `lite` flags (`WITH_CYCLES=OFF`, `WITH_USD=OFF`, etc.) |
| Configure `build_android_lite` | `0m 13s` | **See upstream finding #1 below** |
| Nested `build_android_lite/host_tools` (346 targets) | `6m 06s` | **Duplicate host_tools build** — see upstream finding #2 below |
| Shader/icon/datafile generation (224 → 3000) | `0m 18s` | Codegen |
| Cross-compile 3000 → 7317 targets (no `ccache`) | `45m 56s` | All C/C++ translation units recompiled from scratch |
| Package `blender-lite.apk` (303 MiB) | `1m 29s` | 150 `.so` libs (609 MiB uncompressed), 111 MiB runtime ZIP |
| Verify + audit + upload artifact | `0m 12s` | `apksigner`, `audit_android_apk.py`, upload |

## Optimizations applied in this branch

1. **CI compiler caching (`ccache`)** in `.github/workflows/blender-android-lite-build.yml` and `scripts/prepare_blender_android_runtime.sh`:
   - Automatically exports `CMAKE_C_COMPILER_LAUNCHER=ccache` and `CMAKE_CXX_COMPILER_LAUNCHER=ccache` (unless `FORGE_DISABLE_CCACHE=1`), which CMake natively propagates to both the target build and nested `ExternalProject` sub-builds.
   - Configures `CCACHE_COMPILERCHECK=content`, `CCACHE_NOHASHDIR=1`, `CCACHE_BASEDIR`, `CCACHE_COMPRESS=1`, `CCACHE_MAXSIZE=2G`, and `CCACHE_SLOPPINESS=pch_defines,include_file_mtime,include_file_ctime`.
   - Restores/saves cache with `actions/cache/restore@v4` and `actions/cache/save@v4` (skipped on exact cache hit) and prints `ccache --show-stats` before and after the build.
2. **Android NDK/SDK & Kotlin compiler caching**:
   - Caches pinned NDK `30.0.14904198-beta1`, `platforms;android-35`, and `build-tools;35.0.1` in `blender-android-lite-build.yml`.
   - Caches pinned Kotlin `2.2.20` compiler in `native-bridge-tests.yml` (SHA-256 still verified on download).
3. **CI trigger consistency**:
   - Added `scripts/patch_blender_android_fcp.py` and `scripts/test_blender_android_fcp_patch.py` to `pull_request.paths` in `blender-android-lite-build.yml` to match `push.paths`.
4. **Shallow source fetches + `--incremental` local mode**:
   - `scripts/prepare_blender_android_runtime.sh` uses `--filter=blob:none` / `--depth 1 --no-tags` with automatic fallback to full fetches if a remote rejects shallow commit fetching.
   - Added `--incremental` for local iteration while keeping clean builds as the default for CI reproducibility.
5. **Native bridge runtime allocations**:
   - `integration/native/ForgeCommandQueue.hpp`: stores each request ID string once in `std::deque<std::string> recent_request_ids_` and indexes it via `std::unordered_set<std::string_view> seen_request_ids_` with capped bucket pre-reservation (`<= 4096`) and rollback on insert exception.
   - `scripts/patch_blender_android_fcp.py`: replaced per-float and per-string `std::ostringstream` allocations in `forge_snapshot_json` (up to ~9,000+ allocations per 500-object snapshot) with a single pre-reserved `std::string`, span-based ASCII escaping, and stack-buffered `std::snprintf("%.7g", ...)`. Removed unused `<iomanip>` and `<sstream>` headers.
6. **Packaging script I/O**:
   - `scripts/fix_android_python_extension_suffixes.py`: streams SHA-256 hashes in 1 MiB chunks and uses `shutil.copy2` instead of calling `read_bytes()` multiple times per `.so`.

## High-impact upstream findings (not yet patched — requires dedicated CI verification)

Both findings were verified against pinned `simfeo/blender` commit `ee5957e36dc9330f84fa0b8569748f98b05233d9` and run `51096709248`:

1. **`android_features_lite.cmake` is ignored for the target Android build.**
   - Upstream `CMakeLists.txt` never includes `build_files/cmake/platform/platform_android.cmake` (which is the file that loads `android_features_${BLENDER_ANDROID_CONFIG}.cmake`), and `build_apk.sh` does not pass `-C "$FEATURES"` to the target `cmake` configure step.
   - As a result, `build_android_lite` actually configured and compiled **with `WITH_CYCLES=ON`, `WITH_USD=ON`, `WITH_MATERIALX=ON`, `WITH_OPENVDB=ON`, `WITH_ALEMBIC=ON`, `WITH_CODEC_FFMPEG=ON`, `WITH_MOD_FLUID=ON`, `WITH_MOD_OCEANSIM=ON`, `WITH_AUDASPACE=ON`, and `WITH_OPENAL=ON`**, even though `build_host_tools_lite` used `lite` (`OFF`) flags and `package.sh` skips bundling the Cycles add-on because `android_features_lite.cmake` sets `WITH_CYCLES OFF`.
   - **Expected impact if fixed safely:** major reduction in compile time (target count drops substantially), APK size (currently 303 MiB / 609 MiB uncompressed native libs), and RAM/storage footprint on Redmi Note 13 Pro 4G — plus RNA/DNA parity between host codegen and target build.
2. **Duplicate `host_tools` compilation (`9m 22s` combined).**
   - `build_apk.sh` builds `build_host_tools_lite` (`3m 16s`, 345 targets, `lite` flags).
   - `build_files/cmake/host_tools.cmake` then unconditionally runs `ExternalProject_Add(host_tools ...)` inside `build_android_lite/host_tools` (`6m 06s`, 346 targets, full/default flags).
   - Reusing the already-built host tools (or skipping the outer step in `build_apk.sh` once feature flags match) saves 3–6 minutes on every cold build and eliminates duplicate tool compilation.

> **Important:** Fixing upstream finding #1 must be tested on a dedicated CI build (and checked against `package.sh` expectations, `.blend` compatibility, and Darwin-tagged Python extension checks) before enabling it on the main candidate build.
