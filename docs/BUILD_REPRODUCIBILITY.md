# Android build reproducibility plan

**Status:** Pinned source-preparation script and toolchain preflight are implemented. No full Blender Android build or device test has been executed by FORGE CI yet.

## 1. Pin the inputs

The build must record and pin:
- Blender fork URL and exact commit SHA;
- source LFS object IDs and submodule commits;
- Android SDK platform and build-tools revisions;
- NDK revision;
- CMake and Ninja versions;
- JDK and host compiler versions;
- Vulkan-Headers version;
- build profile (lite or full);
- host OS/image revision.

A branch name such as android is not a sufficient pin.

## 2. Runner strategy

Use a Linux x86_64 GitHub-hosted runner for the first experiment. Do not begin with a matrix of operating systems or ABIs. Build only arm64-v8a.

The first workflow must be manually dispatched and should have a strict concurrency group. A full Blender build can be resource-intensive; do not trigger it on every documentation commit.

## 3. Source acquisition

The build guide requires source LFS and submodule content from projects.blender.org, not only the GitHub mirror.

Required sequence:
1. clone/checkout the exact candidate revision;
2. configure Git LFS for the Blender Projects host;
3. set a host-scoped empty credential helper for the public LFS fetch in non-interactive CI;
4. fetch LFS objects;
5. initialize the Linux host library prefix and Android ARM64 dependency submodule;
6. verify every expected submodule is initialized and no LFS pointer remains where a real object is required.

Never install a global empty credential helper. It could interfere with authenticated pushes to the user's own GitHub repositories.

## 4. Toolchain validation before expensive build

Run a cheap preflight that prints and checks:
- Java version;
- CMake version;
- Ninja version;
- GCC/Clang version;
- SDK platform/build-tools;
- exact NDK directory and version;
- required Vulkan-Headers version;
- disk space and memory;
- source commit and submodule status.

Fail fast with a specific diagnostic when any prerequisite is missing. Do not allow a default system compiler or NDK to be selected silently.

## 5. Build sequence

Start with lite:
1. clean source and dependency acquisition;
2. build host code generators with the lite feature file;
3. configure Android cross-build with the pinned NDK;
4. build Blender and explicitly required bridge targets;
5. package the APK;
6. inspect APK metadata and native library ABI;
7. compute SHA-256 and upload the APK as a CI artifact.

The full profile is a separate later experiment. Do not build both profiles in the first workflow.

## 6. Verification

A successful Gradle/package command is not enough. Validate:
- APK exists and is non-empty;
- package name, version, min SDK, target SDK;
- exactly the intended ABI is packaged;
- required native libraries and runtime payload exist;
- APK signature is valid;
- APK checksum is recorded;
- install and launch on a connected physical device;
- open, edit, save-as, close, and reopen a .blend file.

CI can verify packaging and static metadata. It cannot claim device compatibility without a real device test.

## 7. Cache policy

Do not cache mutable CMake build directories as the only build source. If caching is used later, key it by source SHA, submodule/LFS IDs, feature profile, host image, compiler, CMake, NDK, SDK, and Vulkan-Headers revision.

A cache miss must still be able to build from clean sources.

## 8. Cost and quota controls

- Keep the expensive build manually dispatched until its runtime and reliability are measured.
- Avoid redundant full builds for documentation-only changes.
- Cancel superseded runs.
- Keep artifacts only as long as needed for validation.
- Do not add paid cloud services or paid build products.
- GitHub-hosted runner availability and free usage limits must be treated as quotas, not unlimited capacity.

## 9. Definition of reproducible

A build is reproducible enough for the next milestone only after two clean runs from the same pinned inputs complete successfully and produce installable APKs with matching package metadata. Binary byte-for-byte identity is desirable but is not assumed until signing, timestamps, and archive ordering are normalized.


## 10. Current pinned preparation implementation

The runtime manifest is `upstream/blender-android.lock.json`. In addition to
the Blender source commit, it records the Linux host dependency submodule,
Android ARM64 prebuilt dependency submodule, NDK, SDK, and Vulkan-Headers
commit. The preparation script checks out and verifies each revision before
any expensive build is attempted.

On a Linux x86_64 machine with the documented prerequisites:

```bash
scripts/prepare_blender_android_runtime.sh
```

This prepares the pinned source/dependencies and does not compile Blender.
Only after the preparation succeeds, run:

```bash
scripts/prepare_blender_android_runtime.sh --build
```

Optional `--install --run` flags install and launch the resulting upstream
Blender candidate on an adb-connected device. This is a runtime validation
step, not FORGE UI integration. The script deliberately does not claim that
the APK is FORGE 3D or that the target Redmi device is certified.

The source directory defaults to `.cache/blender-android-source` and build
outputs to `.cache/blender_build_android`; both are ignored by Git. They can
be relocated with `FORGE_BLENDER_SOURCE_DIR` and
`FORGE_BLENDER_BUILD_BASE`. Never point either path at the user's working
Blender project or at a directory containing irreplaceable files.
