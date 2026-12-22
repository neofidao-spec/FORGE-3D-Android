# FCP v0 — Blender main-loop integration plan

Status: read-only snapshot bridge source is integrated and has compiled in the pinned Android lite build; Android runtime execution and device acceptance are still unverified. This document remains a build/runtime gate, not a claim of a working editor.

Pinned upstream source: simfeo/blender, branch android, commit
ee5957e36dc9330f84fa0b8569748f98b05233d9.

## Verified lifecycle and thread ownership

The pinned intern/ghost/intern/GHOST_AndroidMain.cc establishes the following:

1. Android's native app glue invokes android_main(android_app *).
2. on_app_cmd() handles APP_CMD_INIT_WINDOW and calls
   blender::GHOST_android_launch() once.
3. Blender initialization publishes its context through
   blender::GHOST_androidfinalize(bContext *), assigning g_context.
4. The same android_main loop then calls
   blender::WM_main_loop_body(g_context) once per frame.
5. JNI entry points may be called from Android's UI thread. They must only
   validate/copy bounded input and enqueue work; they must never access
   bContext, Main, Scene, ViewLayer, or Object directly.

**Safe execution point:** after g_context becomes non-null and immediately
before each WM_main_loop_body(g_context) call. The FCP queue must be
constructed on this same loop thread so its owner-thread invariant matches
Blender's data ownership.

## Required queue lifecycle

- Create the queue only after Blender initialization has completed and before
  the first frame body is dispatched.
- JNI producers must synchronize access to the queue handle and copy all
  request data into owned native values. Never retain JNI local references,
  Java strings, or pointers into temporary buffers.
- Drain a bounded number of requests per frame, before
  WM_main_loop_body, to prevent a large command burst from starving input
  and drawing.
- Execute each command on the owner thread. Do not hold the queue mutex while
  invoking Blender APIs.
- Publish a terminal result for every accepted request. Queue acceptance is
  not command success.
- During shutdown, stop new producers first, mark the queue as shutting down,
  resolve or cancel pending IDs, and only then destroy the queue.
- A queue pointer must not be read concurrently with destruction. Use a
  lifetime gate around JNI access, not an unsynchronized global raw pointer.

## Blender API boundary confirmed in pinned headers

The pinned source/blender/windowmanager/WM_api.hh exposes:

- WM_operator_name_call(...) for invoking registered operators.
- WM_file_read(...) and WM_file_read_project(...) for project loading.

These declarations confirm available entry points, but do not by themselves
prove that every operator polls successfully in the Android startup context.
Each command needs a context/poll test and a real scene-state assertion.

## Command implementation gates

| FCP command | Required implementation proof |
|---|---|
| RequestSceneSnapshot | Iterate the active scene/view layer on the Blender thread; return bounded object summaries and a monotonically increasing scene revision. |
| SelectObject | Resolve a session-scoped opaque ID; reject stale IDs; update selection and active-object state through Blender-supported APIs; verify the resulting context. |
| SetObjectTransform | Validate finite float-representable values; apply location, Euler rotation (radians), and scale; tag dependency-graph updates; create a real undoable step; read back exact state. |
| Undo / Redo | Invoke Blender's undo/redo path in a valid window context; return success only after a new snapshot confirms the expected state. |
| SaveProject | Save to an authorized staged filesystem path; confirm write completion and non-empty output before success. |
| OpenProject | Open only an authorized readable target; confirm new active project and a snapshot after load. |

The transform path must not be implemented as raw property assignment until its
undo semantics are proven. A direct assignment that changes the viewport but
cannot be undone is not an acceptable FCP implementation.

## Android document-provider constraint

The upstream APK currently requests MANAGE_EXTERNAL_STORAGE. FORGE's target
file workflow is Android Storage Access Framework (SAF), using granted
content:// URIs and persisted URI permissions.

Blender's file APIs take filesystem paths. Therefore the bridge needs a
staging/commit layer with explicit rules for:
- copying an input document and all required linked resources into a controlled
  project workspace;
- preserving relative paths where possible;
- saving to a temporary output and committing it back through the granted URI;
- surfacing unsupported linked-library or external-resource cases rather than
  silently breaking them.

A plain cache copy is not sufficient to claim .blend fidelity.

## Integration acceptance tests

1. Queue creation occurs on the Blender owner thread after context publication.
2. JNI enqueue from a different thread is race-safe under repeated lifecycle
   transitions.
3. A queue burst never blocks the UI thread or starves frame processing.
4. Snapshot returns the default scene and stable session IDs.
5. Select -> snapshot verifies selection and active object.
6. Transform -> snapshot -> undo -> snapshot -> redo -> snapshot verifies all
   three states and exact numeric values within the chosen tolerance.
7. Invalid and stale IDs return stable errors and do not mutate the scene.
8. Save -> process restart -> open -> snapshot round-trips a real .blend.
9. A project with an external image texture retains that resource after
   save/reopen using the SAF workflow.
10. Shutdown resolves every accepted request ID without use-after-free.

## Non-goals for this integration stage

- Arbitrary Python execution from Android.
- Calling Blender data APIs on the Android UI thread.
- Treating JNI enqueue or an operator return code alone as proof of success.
- Declaring .blend compatibility from a successful APK build.
- Claiming Redmi Note 13 compatibility before installing and exercising the
  candidate on the exact device variant.


## First implementation slice — read-only scene snapshot

Implementation status (2026-12-22): the repository now contains
`scripts/patch_blender_android_fcp.py`, which applies a narrow patch to the
pinned Android source during the reproducible build. The patch:

- Copies the tested bounded `ForgeCommandQueue.hpp` into Blender's `source/creator`
  module and compiles `forge_android_bridge.cc` into the Android `libblender.so` target.
- Keeps the GHOST platform layer free of Blender-kernel dependencies: the Android
  loop calls narrow bridge hooks, and the creator-side bridge constructs the queue
  on that same owner thread after `g_context` is available.
- Exposes two JNI methods on `BlenderActivity`: enqueue a typed
  `RequestSceneSnapshot`, and poll for its terminal JSON result.
- Drains at most four commands before each `WM_main_loop_body` call.
- Reads the active `Scene` and `ViewLayer` only on the Blender owner thread.
- Returns at most 500 objects with session-scoped opaque IDs, names, type,
  selected/active state, location, Euler rotation (radians), and scale.
- Escapes UTF-8 object names into ASCII JSON before returning through JNI.
- Retries startup enqueue while Blender is initializing and stops Android
  polling after a bounded interval.
- Marks pending requests as cancelled during Activity shutdown.

The Java-side probe currently writes the returned snapshot to Android logcat
with the `[FORGE-FCP]` tag. It is deliberately a diagnostic probe, not the
final workspace UI. No overlay or Vulkan touch-routing assumption is made.

### Acceptance status for this slice

- **Passed:** pinned Android lite build #16 and #17 completed successfully, including the patched creator-side C++ bridge, Java declarations, CMake integration, APK verification, and artifact upload.
- **Passed:** native queue contract tests and offline patcher regression tests pass in CI.
- **Not yet proven:** the APK has not been launched on a physical Android device and no `[FORGE-FCP]` runtime snapshot log has been captured. Successful compilation is not proof that JNI symbol resolution, Activity startup, queue draining, or snapshot delivery works at runtime.
- **Not yet proven:** repeated pause/resume, window loss/recreation, and shutdown under real Android lifecycle transitions.
- Object IDs are valid only within the current Blender session; they must not be persisted across project reloads.

Build evidence: [Android lite build #17](https://github.com/neofidao-spec/FORGE-3D-Android/actions/runs/51096709248). This build produces a Blender Android runtime candidate, not a complete FORGE mobile editor.

Only `RequestSceneSnapshot` is currently accepted from Android. Selection,
transform, undo/redo, save/open, SAF integration, the custom mobile workspace,
and target-device performance remain unimplemented.
