# Upstream Android Runtime Audit

Status: source-level integration audit; no Blender APK or Redmi device test has
been performed by this repository yet.

## Candidate runtime and provenance

The current engineering candidate is the Android port in
`simfeo/blender`, branch `android`, pinned at:

- Commit: `ee5957e36dc9330f84fa0b8569748f98b05233d9`
- Source tree: Blender 5.3.0 Android port
- License in the source tree: GPL-2.0-or-later
- Intended target: arm64-v8a, Android 12+ (min API 31)
- Graphics: Vulkan

This is a third-party Android port, not an official Blender release and not a
FORGE-owned or device-certified runtime. Its Android README reports a test on a
Viewedge Tab 11 with MediaTek Helio G99 / MT6789 and Mali-G57 MC2, which is a
useful SoC/GPU-family match for the target phone. It is not a Redmi Note 13 Pro
4G test and is not a compatibility guarantee. The full upstream revision must
remain pinned; do not silently track a moving branch.

## Findings confirmed from source

### Runtime lifecycle

- `GHOST_AndroidMain.cc` enters through Android NativeActivity glue.
- Android owns the event/frame loop. Blender initialization runs once, then
  `WM_main_loop_body(context)` is called from the native app loop after the
  window exists.
- Input and Activity callbacks feed GHOST events; Java IME callbacks are queued
  and drained from Blender's event-processing thread.
- The native loop processes app commands before advancing Blender, and handles
  surface init, resize, termination, focus, and app destruction.
- `GHOST_SystemAndroid::createWindow()` permits one native window and rejects
  a second window. This is a real architectural constraint for dialogs and
  multiple editor windows.

### Graphics and touch

- `GHOST_WindowAndroid` owns an `ANativeWindow` reference and creates a
  `GHOST_ContextVK` Vulkan context.
- The window replaces its native window and rebuilds the Vulkan surface when
  Android recreates or resizes the surface.
- The Android backend translates touch, mouse, keyboard, stylus, and gestures
  into Blender GHOST events. The event queue is designed around Blender's
  main-thread event processing.
- The upstream Activity adds a 1x1 input view for IME support. It does **not**
  prove that a full-screen FORGE overlay can be layered over the Vulkan
  viewport, receive pointer input, and reliably pass viewport gestures through.
  This must be proven with a dedicated overlay/input POC before UI architecture
  is committed.

### File access and .blend compatibility

- The Activity accepts Android file intents and resolves several content/file
  URI forms to filesystem paths.
- The upstream implementation requests all-files access because Blender and
  linked assets are path-oriented. It also has fallback copying behavior for
  providers that cannot expose a usable path.
- Copying a .blend file to cache can break relative texture, image, and linked
  library references. FORGE must not report a successful native open/save merely
  because a URI was copied. The file adapter must preserve the real target or
  clearly report a limitation.
- The acceptance test must include a .blend containing relative external
  textures and a linked library, then save, close, reopen, and verify those
  references. Basic file open alone is insufficient.

### Build and dependency reproducibility

The candidate's `build_files/android/BUILDING.md` identifies these constraints:

- arm64-v8a, min API 31, SDK/build-tools 35/35.0.1, JDK 17, CMake >= 3.26,
  Ninja, and NDK `30.0.14904198-beta1`.
- Host code-generation tools must use the same feature profile as the Android
  target; mixing lite/full caches can produce generated RNA/DNA mismatches.
- The source mirror on GitHub does not contain the required LFS and dependency
  submodule content. The repository's `.lfsconfig` points to
  `projects.blender.org/blender/blender.git/info/lfs`, and `.gitmodules`
  defines `lib/android_arm64` from
  `projects.blender.org/blender/lib-android_arm64.git`. The build guide
  initializes those inputs explicitly.
- The lite profile retains modeling, sculpting, animation, EEVEE, Workbench,
  Python, and add-ons while omitting heavy optional systems. It does not make
  the runtime payload tiny.

The candidate has a packaging path that uses `build_files/android/apk/package.sh`
and Android SDK build-tools directly, explicitly documented as “no gradle”.
Therefore the Gradle `ndkVersion` value of `28.2.13676358` is not used by the
canonical `build_apk.sh` path. It is still inconsistent with `env.sh`'s NDK
r30 pin and must be reconciled before anyone uses the Gradle project as a
native build/packaging entry point. FORGE's build wrapper must use one source
of truth for the NDK version.

## FORGE integration decisions

1. Keep Blender as a separately pinned upstream source dependency; do not copy
   a partial Blender tree into this application repository.
2. Fetch and verify the exact commit plus every required LFS/submodule input.
   A GitHub mirror checkout alone is not a reproducible build.
3. Start from the lite feature profile for the first device POC. Do not remove
   modeling, sculpting, animation, EEVEE, Workbench, or Python merely to shrink
   the APK without a product decision.
4. Keep Blender's Vulkan surface and event loop as the engine owner. The FORGE
   layer must not create a second engine loop or call Blender APIs from Android
   UI callbacks.
5. Test a native overlay on top of the existing NativeActivity surface. If
   overlay Z-order or gesture routing is unreliable, move the FORGE workspace
   into a Blender-native workspace/UI integration rather than using a second
   Activity or a second Vulkan window.
6. Keep FCP requests bounded and typed. JNI copies/validates payloads, then
   queues commands for execution on Blender's owning thread.
7. Use Android Storage Access Framework grants as the long-term user-facing
   file-selection path. If Blender requires a real filesystem path, use an
   explicit, tracked materialization strategy and test relative asset paths;
   never silently downgrade to cache-copy semantics.

## Required POC gates before product implementation

- [ ] Fetch pinned source and required LFS/submodules in a clean build worker.
- [ ] Build the upstream lite APK from a clean cache with a recorded toolchain.
- [ ] Install and launch on the exact Redmi Note 13 Pro 4G.
- [ ] Confirm Vulkan surface creation, stable frame loop, suspend/resume,
      rotation, and repeated surface recreation.
- [ ] Prove overlay Z-order, hit testing, pointer capture, and gesture pass-through.
- [ ] Prove touch, mouse, keyboard, and stylus behavior without stuck buttons.
- [ ] Round-trip a .blend with relative textures and a linked library.
- [ ] Soak test memory, thermal behavior, and frame pacing for at least 10 minutes.

No item above is marked passed by this source audit.
