# Blender file compatibility test plan

## Objective
Prove that FORGE uses real Blender project data and can safely round-trip `.blend` files. Recognizing a file extension is not compatibility.

## Reference environment
Record desktop Blender exact version/build hash, Android integration revision/build, app commit SHA, device/OS, and test file SHA-256 values.

## Test corpus

| ID | Scene content | Required verification |
|---|---|---|
| B01 | Single mesh and transforms | Geometry and transforms survive open/save/reopen |
| B02 | Multiple objects and collections | Object count, names, hierarchy, visibility |
| B03 | Materials and image textures | Material assignments and asset references |
| B04 | Common modifiers | Modifier stack and evaluated result |
| B05 | Camera and lights | Types, transforms, key settings |
| B06 | Keyframed animation | Actions, keyframes, playback range |
| B07 | External/linked assets | Missing-asset behavior and path preservation |
| B08 | Unsupported/complex feature | Explicit preservation or blocked destructive save |

## Required test sequence
1. Verify source checksum.
2. Open in Android and capture errors/warnings.
3. Inspect expected objects and properties.
4. Make one supported deterministic edit.
5. Save As to a new path; never overwrite the only source copy.
6. Close and reopen the saved copy on Android.
7. Open the saved copy in desktop reference Blender.
8. Compare expected scene structure and properties.
9. Record differences and whether expected.

## Data-loss policy
Unknown or unsupported data must not be silently stripped. If safe preservation cannot be proven, disable save for that project or clearly warn and require an explicit decision. A failed save must leave the last known-good file intact. Autosave/recovery files must be distinguishable from user-authored files.

## Acceptance criteria
A test passes only when the file opens, supported edits persist, the saved file reopens, and desktop Blender confirms expected data. Report compatibility per feature and Blender version; never claim vague “100% compatible” status.
