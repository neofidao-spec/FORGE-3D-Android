# Feasibility and release gates

**Status:** Open. No technical feasibility claim is approved yet.

## Gate 0 — Source and license audit
Identify candidate Blender Android ports/build paths. Verify source origin, maintenance, exact commit/tag, build instructions, license, bundled dependencies, and redistribution conditions. Confirm the path uses Blender's real runtime and serialization. Reject undocumented binary-only dependencies and unpinned downloads.

**Pass evidence:** reviewed source references, pinned revisions, dependency/license inventory, reproducible build instructions.

## Gate 1 — Clean build
Build from a clean checkout on a documented runner. Pin Android SDK/NDK, JDK, Gradle, CMake, Python, Blender source/toolchain versions as required. Caches must not be the only reason a build succeeds.

**Pass evidence:** successful clean CI run and debug APK artifact with recorded commit SHA.

## Gate 2 — Target-device launch
On the physical Xiaomi Redmi Note 13 Pro 4G, record exact model identifier, Android version/security patch, RAM configuration, available memory, GPU/driver details, launch time, crashes/ANRs, and thermal observations. Test cold/warm start, background/foreground, rotation, low-memory recovery, and force-stop/relaunch.

**Pass evidence:** repeatable device test record. Emulator-only success is insufficient.

## Gate 3 — Blender file round trip
Use desktop-Blender-authored files covering a simple mesh, multiple objects/collections, materials/textures, modifiers, cameras/lights, animation, external assets, and a deliberately unsupported feature. Open, inspect, make a supported edit, Save As, close, reopen on Android, then reopen in desktop Blender and compare expected properties.

**Pass evidence:** round-trip results and known limitations. Unsupported data must be preserved or destructive save must be blocked with a clear warning.

## Gate 4 — Usability and performance
Measure viewport frame-time distribution (median/p95), memory footprint and peak during file operations, open/save duration, thermal throttling, touch latency, and gesture conflict rate. Set numeric release thresholds only after baseline measurements. Maintain light, medium, and stress scenes.

## Gate 5 — Release readiness
Verify critical flows, save integrity/recovery, privacy/offline behavior, license notices/source obligations, accessibility, and reproducible release builds from a tagged commit.

A failed gate blocks dependent work. Do not hide failures by weakening tests.


## Current research snapshot — 2026-12-22

This snapshot is a starting point for validation, not an endorsement of a specific build.

### Upstream Blender Android work
- Blender's official Android platform-support work exists as an in-progress development branch/PR. The initial scope is platform/build support; touch and tablet UX are separate workstreams. See https://projects.blender.org/blender/blender/pulls/164188 and https://projects.blender.org/blender/blender/issues/164191.
- Blender's November 2026 tablet roadmap says the initial platform milestone is aimed at high-end Android tablets and that full touch/pen workflows are subsequent work. Do not assume the upstream build is a polished phone app. See https://code.blender.org/2026/11/tablet-path-to-release/.

### Community build candidate
- A community-maintained Blender 5.3.0 Android build is available from the simfeo/blender line and is explicitly unofficial. Its published requirements are ARM64, Android 12/API 31+, and a Vulkan-capable GPU. The project lists Mali among supported GPU families and says the wide-support build was tested on selected Adreno, PowerVR, and tablet devices. It does **not** list the Redmi Note 13 Pro 4G as a tested device. See https://blenderandroid.github.io/.
- The same project publishes a source repository and release history. Review the exact tag, source changes, dependency submodules, and license before adopting it. See https://github.com/simfeo/blender and https://blenderandroid.github.io/updates/2026-11-29-main-v5-3-0-android-20261129/.
- Community APKs are not Blender Foundation releases. Treat them as feasibility candidates only, not a production dependency until we can build from pinned source and verify provenance.

### Target-device implications
Xiaomi's official specification for the Redmi Note 13 Pro 4G lists Helio G99-Ultra and Mali-G57 MC2. This makes the device part of the Mali family mentioned by the community build, but GPU family alone does not prove Vulkan feature/driver compatibility or runtime stability. The exact device OS, Vulkan version/extensions, and driver must be captured on the phone. See https://www.mi.co.id/id/product/redmi-note-13-pro/specs/.

### Decision
**Do not start a large native app implementation yet.** First inspect the community source and its build instructions, pin a candidate revision, produce a reproducible APK, and test it on the Redmi Note 13 Pro 4G. If the candidate cannot be built or its architecture prevents a clean custom mobile experience, reassess before investing in a wrapper or UI shell. No device compatibility claim is approved at this stage.


### Build-system risks found in the candidate source
Inspection of the published Android build guide reveals several constraints that must shape our CI plan:
- The GitHub repository is a mirror and the guide warns that LFS/submodule content must be fetched from projects.blender.org; it describes an interactive empty-credential workaround for public LFS content. This must be proven in a non-interactive clean runner before we promise CI reproducibility.
- The Android build depends on a precompiled ARM64 dependency submodule, a specific NDK 30 beta revision, CMake 3.26+, and GCC 14+/Clang 17+ host tools. A mismatched NDK can produce an APK that installs but fails at native library loading.
- The documented full configuration is very large; the lite configuration still includes modeling, sculpting, animation, EEVEE, Workbench, Python, and add-ons. We must evaluate lite first for the phone target and must not assume it is a small build.
- The upstream build guide describes a native BlenderActivity/NativeActivity and a full Blender runtime payload. This is not yet a custom FORGE UI architecture. We need a deliberate integration design that preserves Blender data/file handling while replacing or adapting the phone-facing experience; a WebView wrapper or merely renaming the APK is not acceptable.

Reference: https://github.com/simfeo/blender/blob/android/build_files/android/BUILDING.md (reviewed 2026-12-22).


## Hardware match refinement — 2026-12-22
The candidate Android source README records a successful run on a Viewedge Tab 11 using MediaTek Helio G99 / MT6789 and Mali-G57 MC2 (ARM driver r32p1, Vulkan 1.1). This materially improves confidence that the target GPU family is viable. The Redmi Note 13 Pro 4G itself remains untested; driver version, firmware, thermals, memory and display resolution can change the result. The correct next step is a device test, not a blanket compatibility claim. See docs/ANDROID_PORT_AUDIT.md.

## Exact candidate revision
Use simfeo/blender branch android at commit ee5957e36dc9330f84fa0b8569748f98b05233d9 as the initial source audit reference. Do not build from the moving branch head. The source is a fork/mirror; verify its upstream sync and required Blender Projects LFS/submodule inputs before pinning it as a build dependency.
