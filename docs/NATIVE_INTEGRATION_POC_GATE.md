# Native Integration POC Gate

Status: **open acknowledgement and guarded Save Local compile in a verified candidate; SAF export source added, latest CI and all physical-device/live-runtime gates remain open**  
Source audited: `simfeo/blender` branch `android`, commit
`ee5957e36dc9330f84fa0b8569748f98b05233d9`.

This document records source-level facts and the proof required before FORGE
ships an Android shell around Blender. A compiled candidate APK exists, but this is not a claim that the editor has passed live runtime or device testing.

## 1. Confirmed source facts

### Blender owns a NativeActivity surface

- The Android launcher class extends `android.app.NativeActivity`.
- The native entry point is `GHOST_AndroidMain.cc`; Android's app glue owns
  the lifecycle/frame loop and Blender is advanced through
  `WM_main_loop_body`.
- `GHOST_SystemAndroid::createWindow()` creates exactly one
  `GHOST_WindowAndroid`. It returns failure if a second window is requested.
- `GHOST_WindowAndroid` owns an `ANativeWindow` and a Vulkan context.
- The Java activity currently calls `addContentView()` only for a 1x1
  `InputView`, used for soft-keyboard input. This is not evidence that a
  full-screen Compose/View overlay will layer correctly over the Vulkan
  surface or receive touch events without stealing viewport input.

**Consequence:** do not start by assuming a normal Android overlay will work.
The overlay is an experiment with explicit pass/fail criteria. A separate
Android Activity is not an acceptable shortcut because it would interrupt the
editing surface and complicate state/lifecycle.

### Input is already translated in GHOST

- Android key and motion events enter `GHOST_SystemAndroid`.
- Touch gestures are translated into GHOST mouse, wheel, and trackpad-style
  events; stylus pressure/tilt is represented.
- Java currently bridges keyboard text and file-open intents through JNI.
- The GHOST system dispatches events on Blender's native loop.

**Consequence:** FORGE controls must not mutate Blender data from arbitrary
Android UI callbacks. The bridge must enqueue typed commands and execute them
on Blender's owning thread, then publish read-only state back to Android.

### File handling and permission constraints

- The current Activity resolves `.blend` file intents and routes an already
  running instance through a native open-file event.
- The pinned upstream baseline manifest requests `MANAGE_EXTERNAL_STORAGE`
  and the Activity opens Android's all-files-access settings page. The FORGE
  patcher now removes that request and the legacy read/write storage
  permissions, and removes the settings redirect.
- Two SAF import paths are patched into the native overlay. Single-file import uses
  `ACTION_OPEN_DOCUMENT`, stages the selected `.blend` in app-private storage,
  and validates its Blender header. Folder import uses
  `ACTION_OPEN_DOCUMENT_TREE`, persists the read grant when available, copies
  the complete bounded folder tree into an app-private UUID workspace, retains
  relative subfolders and Unicode filenames, and requires exactly one `.blend`
  file in the selected tree. The recursive copy enforces entry, depth, per-file,
  total-project, free-space, and declared-versus-actual size limits.
- Folder import is now included in the successfully built candidate at FORGE
  commit `edaa40c8b9867ae8a0c3ef82eeb6f1bb2276c6cd`. Static audit confirms
  `MANAGE_EXTERNAL_STORAGE` is absent. The project tree is staged locally. Blender-native SaveProject now compiles and the UI waits for an active-mainfile snapshot before enabling Save. A recursive SAF export implementation with SHA-256 read-back verification has been added on the integration branch; its latest CI and real provider round-trip remain pending.

**Consequence:** the import path can stage linked project files while preserving
relative layout, but that alone does not prove Blender resolves every external
asset correctly. A tested save-back/export flow and a real open/edit/save/reopen
round trip are still required. Do not claim asset fidelity before a live test.
The FORGE-patched manifest must remain free of all-files access unless a
separate product and policy review establishes a necessary exception.

## 2. Build configuration discrepancy to resolve

The audited branch's `env.sh` pins NDK
`30.0.14904198-beta1` and explains that the prebuilt Android libraries need
its libc++ symbols. The Gradle packaging module's `app/build.gradle` still
declares `ndkVersion '28.2.13676358'`.

The documented build path uses `package.sh` and SDK build tools directly,
so the Gradle NDK declaration may not be exercised in the standard path.
Nevertheless, it is a real source inconsistency. Before choosing Gradle as
FORGE's build entry point, verify the exact toolchain selected by every
invoked task and remove this mismatch in the integration branch. Never
silently substitute NDK r28.

## 3. UI integration options

| Option | Strength | Main risk | Decision |
|---|---|---|---|
| Native Android overlay above the Blender surface | Native widgets, custom touch UX, independent design system | Surface Z-order, focus, touch routing, resize and lifecycle | **First experiment** |
| Blender-native workspace/editor customization | One window and one event system; fewer surface issues | Deep Blender UI work, Python/editor limits, hard to achieve Android-native feel | Fallback if overlay fails |
| Separate Activity / external viewer | Easy to prototype visually | Breaks live editing, state sync and input continuity | Rejected |

The first experiment must use a minimal native View overlay (not a complete
Compose app) to isolate Android surface behavior. Compose can be evaluated
after the platform proof passes.

## 4. Required POC tests

A POC is **not passed** until all tests below are demonstrated on an Android
device, with logs and a reproducible build record.

1. Launch Blender and render a live Vulkan viewport.
2. Display a transparent custom FORGE top bar and bottom tool dock above the
   viewport without a black/blank surface, flicker, or incorrect Z-order.
3. Tap a FORGE control and confirm the native overlay receives the tap.
4. Tap/drag in the uncovered viewport and confirm Blender receives the
   original pointer sequence with correct coordinates.
5. Switch focus between overlay and viewport repeatedly; no stuck touch,
   stuck modifier, or lost pointer-up event.
6. Rotate/resize and background/foreground the app; no black surface, stale
   viewport geometry, or permanently misplaced controls.
7. Select the default cube, move it using a typed bridge command, undo, redo,
   and confirm the Blender scene state.
8. Save a real `.blend`, terminate the process, reopen the same file, and
   verify object identity and transforms.
9. Open a project containing an external texture; verify the texture remains
   linked after open/save/reopen.
10. Run a 10-minute interaction soak test and record crashes, ANRs, memory
    pressure, and frame pacing.

## 5. Typed bridge contract

The first bridge must be intentionally small:

- Commands: `SelectObject`, `SetTransform`, `Undo`, `Redo`,
  `SaveProject`, `OpenProject`, `RequestSceneSnapshot`.
- Every command has a request ID and explicit result status/error.
- Commands are queued and drained on Blender's owning thread. No direct
  `bpy` or Blender data access from Android's UI thread.
- Scene snapshots are immutable DTOs containing only the fields needed by the
  current UI. Do not serialize Blender's entire internal data model per frame.
- UI state must distinguish pending, succeeded, rejected, and failed commands.
- Save success is reported only after Blender confirms the save operation.

No arbitrary Python execution endpoint is included in the initial bridge.

## 6. Performance policy for the target phone

The target has been reported as a Xiaomi Redmi Note 13, but its exact
variant, SoC, GPU, RAM, and Android build have not been confirmed. Do not infer
that it is a Pro, 4G, or 5G variant from the family name. Record the exact
device properties from the phone before selecting performance assumptions.
The FORGE POC must be measured on the actual handset.

Initial mobile profile:
- arm64-v8a only.
- Vulkan vendor driver first; no forced Turnip dependency.
- Lite Blender feature profile.
- Conservative texture limits and render scale, configurable after profiling.
- Avoid background scene scans and per-frame full-scene serialization.
- Keep viewport interaction responsive before enabling expensive effects.

Do not promise a frame rate, memory ceiling, or APK size until measured.

## 7. Build and release gates

- Pin source commit and toolchain versions.
- Validate required Git LFS and submodules before expensive compilation.
- Run a cheap preflight first; never make a pull-request workflow compile the
  full Blender tree.
- Build only from an explicit manual dispatch until the dependency footprint,
  runner disk/time requirements, and cache behavior are known.
- Verify APK signature, ABI, native library dependencies, manifest, and
  installability before publishing an artifact.
- Keep build logs and artifact checksums with each test build.
- Do not call an APK production-ready until the device tests in section 4 pass.

## 8. Immediate implementation order

1. Resolve the upstream source and toolchain discrepancies in a dedicated
   integration plan; do not fork the entire Blender tree into FORGE yet.
2. Build a tiny overlay experiment against the pinned Android Blender build.
3. Prove viewport/overlay layering and touch routing.
4. Bounded SAF folder import compiles and passes static APK audit; next prove the staged project opens and resolves relative assets in a live Blender runtime.
5. Blender-native SaveProject compiles on the Blender owning thread, with a private-workspace path allowlist, active-mainfile path match, and verified output file. The Android UI waits for a matching active-mainfile snapshot before enabling Save; this acknowledgement must still be exercised in a live session.
6. The integration branch now includes recursive SAF project export after a verified local save, collision-safe folder creation, path/size limits, and SHA-256 read-back checks. Latest export CI and a real document-provider round-trip are still pending; then prove save/reopen and external-asset fidelity.
7. Only then expand the custom workspace into project browser, inspector,
   object hierarchy, and contextual tool sheets.

**Latest verified runtime candidate (2026-12-26):** Blender Lite build [51959804749](https://github.com/neofidao-spec/FORGE-3D-Android/actions/runs/51959804749) and native bridge tests [51959812081](https://github.com/neofidao-spec/FORGE-3D-Android/actions/runs/51959812081) passed at FORGE commit `a81bccd112ce56c39acfdd7a0d3264fd8d2e508b`. Artifact [17917216119](https://github.com/neofidao-spec/FORGE-3D-Android/actions/runs/51959804749/artifacts/17917216119) contains the signed arm64-v8a APK (207,692,818 bytes; SHA-256 `0900fbec5da3c5b9e78f09757824f61049a759d5ea1a1b687e7d014002575622`). Static audit confirms 143 AArch64 ELF libraries, all seven FCP JNI symbols including `nativeSaveMainFile`, and no `MANAGE_EXTERNAL_STORAGE`. This build includes the open acknowledgement polling and guarded `SAVE LOCAL` UI, but not the later SAF export source. It is not a release APK.

**Current SAF export source (CI pending):** the integration branch adds an `EXPORT FOLDER` action that saves first, creates a new folder in a user-selected write-granted SAF tree, recursively preserves the app-private project tree, enforces path/size/depth/entry limits, re-reads exported files, and compares SHA-256 digests. Failed exports attempt reverse-order cleanup. The current branch's latest build and native patcher tests must pass before this code is considered build-verified; a physical SAF provider round-trip is still required.

**Earlier folder-import result (2026-12-26):** the folder-import candidate built successfully from FORGE commit `edaa40c8b9867ae8a0c3ef82eeb6f1bb2276c6cd` against pinned Blender source `ee5957e36dc9330f84fa0b8569748f98b05233d9`. Blender Lite build [51717184563](https://github.com/neofidao-spec/FORGE-3D-Android/actions/runs/51717184563) and native bridge tests [51717190047](https://github.com/neofidao-spec/FORGE-3D-Android/actions/runs/51717190047) passed. Artifact [17822445992](https://github.com/neofidao-spec/FORGE-3D-Android/actions/runs/51717184563/artifacts/17822445992) contains the signed arm64-v8a APK (207,680,530 bytes; SHA-256 `e943a21b208432eafea6b341ee4d6cb3da66d7bc2a214093491adbcca808c865`). Static audit confirms 143 AArch64 ELF libraries, all six FCP JNI symbols, and no `MANAGE_EXTERNAL_STORAGE` permission. Folder import is still import-only; Blender-native save, SAF export, live asset resolution, overlay/touch behavior, Python extension imports, and Redmi Note 13 performance remain untested. The candidate is not a release APK.
