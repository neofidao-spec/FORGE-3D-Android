# Blender Android candidate — source audit

**Audit date:** 2026-12-22  
**Candidate:** simfeo/blender, branch android  
**Reviewed revision:** ee5957e36dc9330f84fa0b8569748f98b05233d9  
**Decision:** suitable as a technical proof-of-concept base, not suitable as the finished FORGE product without substantial UX and Android integration work.

## 1. Why this candidate

The branch provides an actual Blender 5.3.0 Android runtime, not a custom file parser. It builds Blender as an Android native shared library and packages the Blender runtime and Python environment into an APK. It therefore offers the shortest credible path to genuine Blender data and .blend handling.

The candidate README records a test on a Viewedge Tab 11 with MediaTek Helio G99 / MT6789, Mali-G57 MC2, ARM driver r32p1, Vulkan 1.1. This is a useful hardware match to the target Redmi Note 13 Pro 4G's Mali-G57 MC2 and Helio G99 family, but it is not a test on the Redmi itself. Driver, firmware, thermals, memory configuration, and display load may differ.

## 2. Source provenance and reproducibility

- The GitHub repository is a mirror/fork of Blender source, not the authoritative upstream Blender host.
- The build guide explicitly says GitHub mirror content does not include the required LFS/submodule data; it directs builders to projects.blender.org.
- The build requires the lib/android_arm64 prebuilt dependency submodule and a host library prefix (lib/linux_x64 for Linux).
- The build guide describes an unauthenticated public LFS fetch that prompts for empty credentials interactively. In CI, it must be configured with a host-scoped empty credential helper to avoid a silent wait. Do not apply that helper globally; it can break pushes to other remotes.
- The exact source commit and every submodule/LFS object must be pinned or recorded. A moving branch name is not a reproducible dependency.

**Risk:** a workflow that simply checks out the GitHub mirror and runs the build will fail or stall because the large source assets are not all in the mirror.

## 3. Build toolchain discovered

The reviewed build guide specifies:
- Linux or Apple Silicon macOS host workflow;
- Android ABI arm64-v8a;
- minimum Android API 31 / Android 12;
- target SDK 34 in the documented environment;
- Android SDK platform/build-tools 35 / 35.0.1;
- NDK 30.0.14904198-beta1 for the prebuilt dependency set;
- CMake 3.26 or newer;
- Ninja;
- JDK 17;
- GCC 14+ or Clang 17+ for host code generators;
- Vulkan-Headers matching the version declared by Blender's build environment.

The NDK requirement is not cosmetic: the guide warns that the prebuilt native libraries reference a libc++ symbol absent from NDK r28, potentially allowing an APK to install but then fail while loading native libraries.

Host code generators must be built with the same feature configuration as the Android target. Mismatched flags can cause generated RNA/DNA inconsistencies. Existing CMake caches must not be reused after changing compiler identity; the documented host-tools sub-build may need to be removed and reconfigured.

## 4. Feature profile decision

Start with **lite**, not full.

Lite retains the functions most relevant to the first mobile creation workflow:
- modeling;
- sculpting;
- animation;
- EEVEE and Workbench;
- Python and bundled add-ons;
- image/color/font support and subdivision.

It disables heavy subsystems including Cycles, FFmpeg, USD, MaterialX, OpenVDB, Alembic, LLVM, and several simulation/export components. Lite shares much of the runtime payload with full, so do not assume the APK or installed footprint becomes tiny.

Full can be reconsidered only after device memory, thermal, and file-workflow tests justify it. Do not advertise Cycles as available in the first FORGE build if lite is the selected profile.

## 5. Android runtime and current UX limitations

Source inspection found:
- BlenderActivity extends Android NativeActivity and loads libblender.so.
- The current activity requests sensor landscape orientation; portrait is excluded.
- Runtime Python/scripts/data assets are extracted before super.onCreate(). The source comments acknowledge first launch can take long enough to trigger Android's “not responding” dialog; there is no extraction progress UI in the reviewed implementation.
- The app requests MANAGE_EXTERNAL_STORAGE / all-files access because Blender expects filesystem paths. This requires a deliberate storage design and policy review before any Play Store distribution.
- The manifest uses a single-task activity to avoid starting multiple Blender native loops.
- The existing experience is still Blender's own editor UI with Android-specific adaptations, not a purpose-designed FORGE phone interface.
- The source README describes touch adaptations and device-specific rendering/memory workarounds. These are useful baseline patches, not a substitute for FORGE's own gesture model and information architecture.
- The community release notes list layout problems after device rotation/window resizing.

## 6. Upstream Android work is not a finished phone product

The official Blender Android platform PR is explicitly marked WIP. The tracking issue says the demo branch's touch and tablet changes are experimental and not representative of a final maintainable product. The tablet roadmap also identifies high-end tablets as the initial target, with broader touch/pen work later.

Therefore:
- reuse the Blender runtime and proven platform/build work where licensing and technical review permit;
- do not inherit the stock editor layout as FORGE's final UX;
- do not assume the demo's touch gestures are stable product APIs;
- keep our FORGE interaction layer independent from the upstream UI implementation.

## 7. Proposed FORGE integration direction

**Preferred proof-of-concept:** run Blender as the native rendering/data runtime, reduce its visible workspace to a controlled 3D viewport, and prototype a separate Android-native FORGE control layer. The control layer must communicate through a narrow, queued, main-thread-safe command bridge; it must not mutate Blender data from arbitrary Android UI callbacks.

Before committing to a full overlay architecture, prove:
1. a native Android control view can reliably layer over the Blender native rendering surface;
2. touch input can be routed without stealing or duplicating viewport gestures;
3. commands can be queued and executed on Blender's safe execution thread;
4. viewport resize, lifecycle, and rotation do not corrupt the native surface;
5. a custom control can select and transform a real Blender object, then undo/redo correctly.

If the overlay approach fails, evaluate a Blender-native custom workspace/panel implementation or a deeper GHOST/window-manager adaptation. Do not build the entire product around an untested assumption.

## 8. Current verdict

| Area | Assessment | Next proof |
|---|---|---|
| Real Blender runtime | Promising | Build from pinned source and verify version/hash |
| Mali-G57 family | Promising | Install and stress test on Redmi Note 13 Pro 4G |
| Build reproducibility | High risk | Clean Linux runner with LFS/submodule handling |
| Phone-first UX | Not solved | Custom FORGE shell prototype |
| Portrait support | Not solved | Native surface and interaction prototype |
| File access | Needs redesign | SAF/URI and asset-path round-trip tests |
| Startup experience | Needs improvement | Runtime extraction progress and ANR test |
| Feature scope | Lite recommended | Verify core modeling/edit/save workflow |

## References

- Candidate source: https://github.com/simfeo/blender/tree/android
- Candidate Android README: https://github.com/simfeo/blender/blob/android/build_files/android/README.md
- Candidate build guide: https://github.com/simfeo/blender/blob/android/build_files/android/BUILDING.md
- Official Android platform PR: https://projects.blender.org/blender/blender/pulls/164188
- Official tracking issue: https://projects.blender.org/blender/blender/issues/164191
- Blender tablet roadmap: https://code.blender.org/2026/11/tablet-path-to-release/
- Community port and device notes: https://blenderandroid.github.io/
