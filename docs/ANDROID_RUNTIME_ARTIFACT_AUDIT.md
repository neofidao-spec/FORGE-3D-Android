# Blender Android runtime artifact audit

Audit date: 2026-12-25  
Status: **SaveProject native backend compiles and passes static APK audit; device/runtime integration and save UX remain unproven**

## Latest build: Blender-native SaveProject backend candidate (2026-12-26)

- GitHub Actions Blender Lite build: [51934641693](https://github.com/neofidao-spec/FORGE-3D-Android/actions/runs/51934641693) — **success**.
- GitHub Actions native bridge contract tests: [51934647587](https://github.com/neofidao-spec/FORGE-3D-Android/actions/runs/51934647587) — **success** (C++ queue tests with ASan/UBSan, protocol integrity, patcher regressions, Kotlin model compilation).
- FORGE source commit: `67a584278ebf03f12c1882f61286dacc6c8c8f4f`; pinned Blender source: `ee5957e36dc9330f84fa0b8569748f98b05233d9`.
- Artifact ID: `17907426400`; package `org.blender.blender`; ABI `arm64-v8a`.
- APK size: `207688722` bytes; SHA-256: `3bf8dcef3207780c4af259b7d47f3d3b344e430a8e54d5b99e152f26bac49147`.
- Static audit: 143 ELF64 little-endian AArch64 libraries; APK signature verified by build workflow; `MANAGE_EXTERNAL_STORAGE` absent; seven FCP JNI symbols present, including `nativeSaveMainFile`.
- SaveProject dispatcher invokes Blender's `WM_OT_save_as_mainfile` on the Blender owner thread, restricts output to the app-private UUID project workspace, requires the requested path to match Blender's active mainfile path, and verifies the saved file header and size before returning success.
- **Important limit:** this is compile/static verification only. The UI still exposes no Save action, because SAF open does not yet provide a proven acknowledgement that Blender has loaded the staged project. SAF write-back/export, real save/reopen round-trip, linked-asset fidelity, and Redmi Note 13 testing remain open. This artifact is not a release APK.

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

1. **Project-folder preservation remains incomplete.** The latest SAF path removes broad storage permissions and imports a single `.blend` file into app-private storage. It explicitly does not bundle relative textures, linked libraries, or external caches. A bounded folder import and verified write-back workflow are still required.
2. **Python extension filename aliases remain.** Nine extension modules carry `darwin` in their filenames even though the ELF files are AArch64 Android binaries. Packaging includes alias fixes, but actual import and add-on startup still require an on-device runtime test.
3. **The current app shell is a separate Android application.** Its application ID is `app.forge3d`, while the Blender candidate is `org.blender.blender`. The shell APK cannot simply load the candidate APK as a native library. The intended product must converge on one application and one Blender-owned native rendering surface. The first integration should patch the upstream `BlenderActivity` with a minimal FORGE control overlay; a separate Activity or app handoff is not an acceptable editor architecture.
4. **Save/Open are not implemented in the native FCP dispatcher.** The command queue types exist, but the Blender-side dispatcher currently returns `COMMAND_NOT_IMPLEMENTED` for those commands. Do not expose these actions as functional until their Blender file APIs and SAF document staging are implemented and tested.

## Latest build: SAF folder-import native overlay candidate

- GitHub Actions Blender Lite build: [51717184563](https://github.com/neofidao-spec/FORGE-3D-Android/actions/runs/51717184563) — **success** (pinned Blender source build, Java compilation, APK signature verification, structural audit, JNI symbol audit, artifact upload).
- GitHub Actions native bridge contract tests: [51717190047](https://github.com/neofidao-spec/FORGE-3D-Android/actions/runs/51717190047) — **success**.
- FORGE source commit: `edaa40c8b9867ae8a0c3ef82eeb6f1bb2276c6cd`.
- Pinned Blender source: `ee5957e36dc9330f84fa0b8569748f98b05233d9`.
- Artifact ID: `17822445992` (`blender-android-lite-candidate`); package `org.blender.blender`; ABI `arm64-v8a`.
- APK size: `207680530` bytes; SHA-256: `e943a21b208432eafea6b341ee4d6cb3da66d7bc2a214093491adbcca808c865`.
- Static audit: 143 ELF64 little-endian AArch64 native libraries; APK signature verified; all six FCP JNI symbols present; `MANAGE_EXTERNAL_STORAGE` absent.
- SAF folder import stages a bounded project tree into app-private storage, preserves relative subfolders and Unicode filenames, enforces entry/depth/file/project size limits, and requires exactly one `.blend` file in the selected folder. This is import-only: no save-back/export to the original SAF tree yet.
- This candidate supersedes earlier single-file-only candidates for source/build validation, but is still not device-certified.

## Latest build: SAF-enabled native overlay candidate

- GitHub Actions native bridge contract run: [51509653802](https://github.com/neofidao-spec/FORGE-3D-Android/actions/runs/51509653802) — **success** (C++ queue tests with ASan/UBSan, protocol integrity, patcher regressions, Kotlin model compilation).
- GitHub Actions Blender Lite build: [51509653795](https://github.com/neofidao-spec/FORGE-3D-Android/actions/runs/51509653795) — **success** (pinned Blender source build, APK structural audit, artifact upload).
- FORGE source commit: `8d399b12b9e2a33209f04874a31f4ff028da049b`.
- Pinned Blender source: `ee5957e36dc9330f84fa0b8569748f98b05233d9`.
- Artifact ID: `17738055491` (`blender-android-lite-candidate`); APK ABI `arm64-v8a`; package `org.blender.blender`.
- APK size: `207680530` bytes; SHA-256: `2bf6b7646d2ec11a56b2a65bd41ab5370369cfd39a4cd8fb5eea1a0290ae3cde`.
- Static audit: 143 ELF64 little-endian AArch64 native libraries; all six FCP JNI symbols present; `MANAGE_EXTERNAL_STORAGE` absent.
- The nine Darwin-tagged extension filenames remain a packaging/runtime risk: ELF architecture passes, and Android import aliases are included, but actual Python extension import and add-on startup are not proven on-device.

## Follow-up build: native overlay candidate

- GitHub Actions run: [51370546295](https://github.com/neofidao-spec/FORGE-3D-Android/actions/runs/51370546295) — **success**
- Source commit: `e56dbdf57ed3b82d5bef4100ff44e1d2e5635e3e`
- Artifact ID: `17679049417` (`blender-android-lite-candidate`)
- Artifact ZIP size: 205,447,138 bytes
- APK SHA-256 from build manifest: `edd4310b9d4ea751790f2352794cbc63ea34d036c99fdd7d13d308408eb422b3`
- ABI: `arm64-v8a`; min API 31; target API 34
- The workflow compiled `BlenderActivity`, signed and verified the APK, ran the structural APK audit, and verified all six FCP JNI symbols listed above. This earlier candidate predates the SAF permission migration and is superseded by the latest build above.
- The source patch includes the minimal native FORGE overlay: scene sync, select active object, +X move, Undo, and Redo.

This confirms a successful **build and static artifact checks** for the overlay candidate. It does not prove the overlay renders above the Vulkan surface, receives touch correctly, or that the commands work in a live Blender session. Device tests remain open.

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
