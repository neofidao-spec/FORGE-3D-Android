# Android SAF Project Workspace

Status: implementation contract; not an implementation.

## Decision

FORGE must not ask users to grant `MANAGE_EXTERNAL_STORAGE`. Use Android's Storage Access Framework (SAF) and a private, real-filesystem workspace for Blender.

Blender's current Android port expects ordinary filesystem paths. Passing a `content://` URI as a path, or copying only the selected `.blend` file into cache, is not a valid integration: Blender resolves relative textures, linked libraries, caches, fonts, and other assets relative to project paths.

## User-facing flows

### Open project folder (primary)

1. Launch `ACTION_OPEN_DOCUMENT_TREE`.
2. Take persistable read and write URI permission from the returned grant; store the URI and granted flags in app-private metadata.
3. Mirror the selected tree into a dedicated app-private workspace while preserving relative paths and directory names.
4. Reject path traversal, ambiguous duplicate names, unsupported document types, and entries that escape the selected tree. Never trust provider display names as filesystem paths without sanitization.
5. Build a project index and identify candidate `.blend` files. The user chooses the startup file when there is more than one.
6. Open the staged local path in Blender. Keep all linked assets in the same relative layout.

### Import one .blend file (secondary)

Use `ACTION_OPEN_DOCUMENT` with a persistable read grant. Copy the file into a new private project folder and clearly label it as a single-file import.

Do not imply that external dependencies were imported. Offer a dependency-folder selection step or warn that missing relative/absolute assets may need relinking. Do not silently search the entire device.

### Save / Save As

1. Save to a temporary file inside the private workspace.
2. Flush and validate the resulting file before replacing the workspace's last-known-good project file.
3. Preserve Blender's normal backup behavior (`.blend1`) within the workspace.
4. Sync changed files back to the selected SAF tree using `DocumentsContract` / `ContentResolver`, preserving relative paths and updating existing document IDs when supported.
5. Use a small transaction journal so an interrupted sync can be resumed or rolled back. Never delete the destination's last-known-good file before the replacement is fully written.
6. Report partial sync failures by path; do not display “Saved” until all required project files are committed.

For Save As, request a destination folder with `ACTION_OPEN_DOCUMENT_TREE` rather than using a single-document destination picker: Blender projects may require companion assets and directory structure.

## Workspace and storage rules

- Keep staging under app-private persistent storage, not cache; cache may be evicted.
- Store source tree URI, persisted grant flags, last sync state, relative paths, file sizes, and content hashes in a versioned project manifest.
- Never store credentials or arbitrary executable commands in the manifest.
- Do not follow symlinks from imported content. Reject traversal segments (`..`) and canonical paths outside the workspace root.
- Apply configurable import limits and check free space before mirroring; show progress, cancellation, and recoverable errors.
- Preserve filenames and case where the provider supports them. Detect case-fold collisions before writing to a filesystem that cannot represent both names.
- Treat SAF providers as unreliable: operations may be slow, non-seekable, return null descriptors, or fail mid-write. Stream with bounded buffers and verify byte counts / hashes.
- A provider may not support rename or atomic replace. Use create-write-verify-then-delete-old only when safe; otherwise keep both versions and ask the user to resolve the conflict.
- Persist URI permissions only after a successful grant; handle revoked permissions by prompting for relink, never by silently switching to broad storage access.

## Blender integration boundary

- Blender receives only canonical local paths under the private workspace.
- Java/Kotlin owns SAF UI, URI grants, provider traversal, mirroring, sync, and progress reporting.
- Native FCP must not accept arbitrary filesystem paths or raw content URIs.
- File-open/save commands remain disabled until the SAF adapter reports a ready workspace and its root is validated.
- The native layer receives an opaque workspace/session token, not a URI. Resolve that token in the Android layer under explicit policy.
- Do not call Blender APIs from SAF worker threads. Filesystem I/O may run on workers; Blender document open/save orchestration must be dispatched onto the Blender owner thread.

## Required tests before enabling the flow

### Unit / instrumentation
- Persisted grants survive process death and app restart.
- Revoked grants produce a relink flow.
- Nested folders, Unicode names, spaces, long names, hidden files, and duplicate/case-colliding names.
- Large files copied with bounded memory use and progress/cancellation.
- Provider returning null descriptor, non-seekable stream, partial read/write, delayed response, or mid-write failure.
- Path traversal, symlink, duplicate IDs, and malicious display-name rejection.
- Save interruption at every transaction phase; recovery never loses the last-known-good project.
- Conflict when source tree changes externally while FORGE is open.
- Insufficient disk space and app process killed during mirror/sync.

### Real Blender acceptance
- Open a project folder containing a .blend plus relative image textures and linked libraries.
- Save changes, close, relaunch, and reopen from the SAF tree.
- Verify the reopened scene and every referenced asset.
- Verify `.blend1` backup and Save As to a second tree.
- Run a multi-file project round-trip and compare hashes for unchanged assets.
- Test at least two distinct document providers; provider behavior is not uniform.

## Release gate

Do not remove `MANAGE_EXTERNAL_STORAGE` until the SAF flows above pass on a physical Android device. Do not claim project-folder compatibility based only on opening a copied .blend file. The first supported release may explicitly limit itself to folder-based projects if that is the only workflow proven reliable.
