# Android Lite Candidate — Build Verification Record

Date: 2026-12-22  
Workflow: [Blender Android lite runtime build](https://github.com/neofidao-spec/FORGE-3D-Android/actions/runs/51061344953)  
Source branch: `integration/forge-command-protocol`  
Build commit: `a132f6c1849117bb71ab0ecfdbb5dde248ac79cf`  
Pinned Blender source: `ee5957e36dc9330f84fa0b8569748f98b05233d9`

## Result

**Build and structural verification passed.** This artifact is an upstream Blender Android Lite runtime candidate, not yet the FORGE 3D integrated application.

| Check | Result |
|---|---|
| GitHub Actions build job | PASS |
| APK assembly and signature verification | PASS |
| Package ID | `org.blender.blender` |
| ABI | `arm64-v8a` |
| Native libraries inspected | 150 |
| ELF format | All 150 are ELF64 little-endian AArch64 |
| Embedded runtime archive | Present |
| CPython extensions with upstream Darwin filename tags | 9 |
| Android import aliases in embedded runtime | 9 / 9 present |
| Alias byte identity | All 9 aliases match their original library bytes |
| APK SHA-256 | `cef79203f4bf5d5e95a9685e5a3aaba07512ad2d72c10236d0d22caf4411a038` |
| APK size | 317,621,967 bytes |
| Storage permission | `MANAGE_EXTERNAL_STORAGE` is still present |

The artifact manifest and APK structural audit were downloaded from the completed workflow and checked independently. The APK's SHA-256 matches the build manifest. Every native library under `lib/arm64-v8a` passed the ELF class, endianness, and AArch64 machine checks.

The nine Python extension aliases were checked inside `assets/blender_runtime.zip`. Each Android-tagged alias exists beside its original Darwin-tagged filename and has identical SHA-256 bytes. Original filenames were retained to avoid breaking native SONAME dependencies.

## What this proves — and what it does not

This proves that the pinned upstream source can be compiled into a signed ARM64 Android APK in the configured GitHub runner and that the known Python extension filename packaging defect is corrected structurally.

It does **not** prove:
- successful installation or launch on the user's Redmi Note 13;
- Vulkan rendering or stable viewport interaction on that exact device variant;
- successful runtime imports of all optional Python extensions on Android;
- FORGE's custom overlay, touch controls, FCP JNI bridge, or scene editing;
- reliable SAF document-provider handling or linked-texture preservation;
- a real `.blend` save/close/reopen round trip.

The upstream package still requests `MANAGE_EXTERNAL_STORAGE`. This is a known integration issue, not an approved FORGE permission decision.

## Next engineering gate

1. Integrate a minimal JNI producer and owner-thread FCP consumer into the pinned Android main loop.
2. Implement read-only `RequestSceneSnapshot` first; expose bounded object summaries and explicit terminal results.
3. Compile the patched upstream source and run native contract tests.
4. Prove snapshot correctness, lifecycle safety, and touch/UI layering on the actual phone before implementing mutations.
5. Implement selection and transform only after undo/redo semantics are verified; then tackle SAF and real `.blend` round trips.

Do not label this runtime artifact as a FORGE release or merge the integration PR on the strength of this build alone.
