# Blender Android runtime artifact audit

Audit date: 2026-12-23  
Status: **static artifact verification passed; device/runtime integration not yet proven**

## Artifact provenance

- GitHub Actions run: [51266108112](https://github.com/neofidao-spec/FORGE-3D-Android/actions/runs/51266108112)
- Run result: success
- Build-definition commit: `9c897ef4e3d177a242d0aae750c32d50e441f1bd`
- Current integration branch at audit: `9f274211fd94df12ba6a9e5f284d11e5c78d458b`
- The comparison from the build commit to the current branch contains only workflow, README, and Kotlin contract-test changes. The Blender patcher and native queue inputs used by the artifact are unchanged.
- Pinned Blender source: `ee5957e36dc9330f84fa0b8569748f98b05233d9` (Blender 5.3.0 Android candidate)
- Profile: lite
- ABI: `arm64-v8a`
- Artifact ID: `17635530462`
- APK size: 207,672,338 bytes
- APK SHA-256: `6897af819b2e34efa0b9e05d2459bbeeff29fb0d9812802b0967ac0a712947cd9`

## Checks confirmed

| Check | Result | Evidence |
|---|---|---|
| Workflow build | PASS | GitHub Actions run completed successfully |
| APK signature | PASS | Build workflow runs `apksigner verify` |
| ABI | PASS | APK contains `lib/arm64-v8a` |
| Native ELF format | PASS | 143 native libraries audited as ELF64 little-endian AArch64 |
| Blender runtime library | PASS | `lib/arm64-v8a/libblender.so` present |
| FCP snapshot JNI | PASS | Exported symbol found |
| FCP object selection JNI | PASS | Exported symbol found |
| FCP object transform JNI | PASS | Exported symbol found |
| FCP Undo JNI | PASS | Exported symbol found |
| FCP Redo JNI | PASS | Exported symbol found |
| FCP result polling JNI | PASS | Exported symbol found |

The six JNI symbols verified in `libblender.so` are:

- `Java_org_blender_blender_BlenderActivity_nativeRequestSceneSnapshot`
- `Java_org_blender_blender_BlenderActivity_nativeSelectObject`
- `Java_org_blender_blender_BlenderActivity_nativeSetObjectTransform`
- `Java_org_blender_blender_BlenderActivity_nativeUndo`
- `Java_org_blender_blender_BlenderActivity_nativeRedo`
- `Java_org_blender_blender_BlenderActivity_nativePollSceneSnapshot`

## Findings requiring remediation

1. **Broad storage permission remains.** The APK manifest requests `MANAGE_EXTERNAL_STORAGE`. This is not acceptable as the default storage model for the FORGE product. SAF integration must preserve project assets and relative paths before removing the legacy permission.
2. **Python extension filename aliases remain.** Nine extension modules carry `darwin` in their filenames even though the ELF files are AArch64 Android binaries. Packaging includes alias fixes, but actual import and add-on startup still require an on-device runtime test.
3. **The current app shell is a separate Android application.** Its application ID is `app.forge3d`, while the Blender candidate is `org.blender.blender`. The shell APK cannot simply load the candidate APK as a native library. The intended product must converge on one application and one Blender-owned native rendering surface. The first integration should patch the upstream `BlenderActivity` with a minimal FORGE control overlay; a separate Activity or app handoff is not an acceptable editor architecture.
4. **Save/Open are not implemented in the native FCP dispatcher.** The command queue types exist, but the Blender-side dispatcher currently returns `COMMAND_NOT_IMPLEMENTED` for those commands. Do not expose these actions as functional until their Blender file APIs and SAF document staging are implemented and tested.

## Current follow-up

A minimal FORGE control overlay has since been added to the pinned Blender
Activity patch. It exposes scene sync, object selection, a small X translation,
Undo, and Redo through the existing JNI queue. Patcher regression tests pass.
The full Blender build for that change is pending; this artifact audit does not
claim the new overlay has compiled or run.

## Explicitly not proven

- Installation or launch on a physical Redmi Note 13.
- Vulkan viewport stability, frame pacing, thermal behavior, or memory pressure.
- Native overlay Z-order and touch routing over the Blender surface.
- Runtime Python extension imports.
- Actual object selection, transform, Undo, and Redo in a running Blender session.
- Saving, terminating, reopening, and verifying a real `.blend` project.
- Preservation of linked textures, libraries, fonts, and other external assets.

## Integration decision

Treat this artifact as a verified **native runtime candidate**, not as a FORGE release APK. Keep the Android shell PR separate and draft until its UI is migrated into the Blender-owned Activity and the POC gates in [NATIVE_INTEGRATION_POC_GATE.md](NATIVE_INTEGRATION_POC_GATE.md) pass.
