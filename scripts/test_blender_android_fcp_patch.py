#!/usr/bin/env python3
"""Offline tests for the pinned Blender FCP bridge patcher."""
from __future__ import annotations
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
PATCHER = ROOT / "scripts/patch_blender_android_fcp.py"

CPP = '''#include "GHOST_ISystem.hh"
#include "GHOST_SystemAndroid.hh"
namespace blender {
struct bContext;
void WM_main_loop_body(bContext *C);
}
extern "C" void android_main(struct android_app *app)
{
      if (app->destroyRequested) {
        return;
      }
      while (!app->destroyRequested) {
    if (g_context) {
      blender::WM_main_loop_body(g_context);
    }
  }
}
'''
CMAKE = '''elseif(ANDROID)
  list(APPEND SRC
    creator_android.cc
  )
'''
JAVA = '''package org.blender.blender;
import android.os.Bundle;
import android.os.Environment;
import android.provider.Settings;
public class BlenderActivity {
  private native void nativeOpenMainFile(String path);
  private String logPath = null;
  void onCreate() {
    requestAllFilesAccess();
    addContentView(inputView, new ViewGroup.LayoutParams(1, 1));
  }
  /* Scoped storage confines the app to its sandbox, but Blender opens and saves
   * .blend files and their assets anywhere by path. Send the user to the "All
   * files access" screen once; it is a no-op after they grant it. */
  private void requestAllFilesAccess() {
    if (Build.VERSION.SDK_INT < Build.VERSION_CODES.R || Environment.isExternalStorageManager()) {
      return;
    }
    try {
      Intent intent = new Intent(Settings.ACTION_MANAGE_APP_ALL_FILES_ACCESS_PERMISSION,
                                 Uri.parse("package:" + getPackageName()));
      startActivity(intent);
    }
    catch (Exception ex) {
    }
  }

  /* Device and chip names */
  /** Invisible view whose InputConnection captures IME text. */
}
'''

def fixture(root: pathlib.Path) -> tuple[pathlib.Path, pathlib.Path]:
    source = root / "upstream"
    cpp = source / "intern/ghost/intern/GHOST_AndroidMain.cc"
    java = source / "build_files/android/apk/app/src/main/java/org/blender/blender/BlenderActivity.java"
    creator = source / "source/creator"
    cpp.parent.mkdir(parents=True)
    java.parent.mkdir(parents=True)
    creator.mkdir(parents=True)
    object_editor = source / "source/blender/editors/object"
    object_editor.mkdir(parents=True)
    (object_editor / "object_ops.cc").write_text('  WM_operatortype_append(OBJECT_OT_transform_apply);\n', encoding="utf-8")
    (object_editor / "object_intern.hh").write_text('void OBJECT_OT_transform_apply(wmOperatorType *ot);\n', encoding="utf-8")
    (object_editor / "CMakeLists.txt").write_text('  object_transform.cc\n', encoding="utf-8")
    cpp.write_text(CPP, encoding="utf-8")
    java.write_text(JAVA, encoding="utf-8")
    (creator / "CMakeLists.txt").write_text(CMAKE, encoding="utf-8")
    manifest = source / "build_files/android/apk/app/src/main/AndroidManifest.xml"
    manifest.parent.mkdir(parents=True, exist_ok=True)
    manifest.write_text('''<manifest>
    <uses-permission android:name="android.permission.WRITE_EXTERNAL_STORAGE" />
    <uses-permission android:name="android.permission.READ_EXTERNAL_STORAGE" />
    <!-- Blender reads and writes .blend files and their assets by path, so it needs
         access to shared storage rather than the scoped, app-private sandbox. -->
    <uses-permission android:name="android.permission.MANAGE_EXTERNAL_STORAGE" />
</manifest>
''', encoding="utf-8")
    return source, cpp

def run(source: pathlib.Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, str(PATCHER), str(source), str(ROOT)],
                          text=True, capture_output=True)

def main() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        source, cpp = fixture(pathlib.Path(tmp))
        first = run(source)
        assert first.returncode == 0, first.stderr
        patched = cpp.read_text(encoding="utf-8")
        assert "blender::FORGE_android_bridge_drain(g_context);" in patched
        assert "blender::FORGE_android_bridge_shutdown();" in patched
        bridge = source / "source/creator/forge_android_bridge.cc"
        assert bridge.is_file()
        assert "forge_snapshot_json" in bridge.read_text(encoding="utf-8")
        assert "forge_select_object" in bridge.read_text(encoding="utf-8")
        bridge_text = bridge.read_text(encoding="utf-8")
        assert ('{' + chr(92) + '"protocolVersion') in bridge_text
        assert ('{' + chr(92) * 2 + '"protocolVersion') not in bridge_text
        assert "BKE_view_layer_base_deselect_all(*bmain, scene, view_layer)" in bridge.read_text(encoding="utf-8")
        assert "BKE_view_layer_base_select_and_set_active(view_layer, target)" in bridge.read_text(encoding="utf-8")
        assert "BASE_SELECTABLE" in bridge.read_text(encoding="utf-8")
        assert "OBJECT_NOT_SELECTABLE_OR_NOT_FOUND" in bridge.read_text(encoding="utf-8")
        assert "requested_uid > (UINT64_MAX" in bridge.read_text(encoding="utf-8")
        assert "Java_org_blender_blender_BlenderActivity_nativeSelectObject" in bridge.read_text(encoding="utf-8")
        assert "nativeSelectObject(String objectId)" in (source / "build_files/android/apk/app/src/main/java/org/blender/blender/BlenderActivity.java").read_text(encoding="utf-8")
        assert bridge_text.count("forge_set_object_transform") == 2
        assert "WM_operator_name_call" in bridge_text
        assert "forge_run_undo_redo" in bridge_text
        assert "Java_org_blender_blender_BlenderActivity_nativeUndo" in bridge_text
        assert "Java_org_blender_blender_BlenderActivity_nativeRedo" in bridge_text
        assert "Java_org_blender_blender_BlenderActivity_nativeSaveMainFile" in bridge_text
        assert "forge_save_project" in bridge_text
        assert "BKE_main_blendfile_path(bmain)" in bridge_text
        assert "forge_json_append_escaped(out, project_path)" in bridge_text
        assert "\\\"projectPath\\\":" in bridge_text
        assert "path != active_path" in bridge_text
        assert "forge_is_safe_project_path" in bridge_text
        assert "WM_OT_save_as_mainfile" in bridge_text
        assert "SAVE_FAILED_OR_UNSAFE_PATH" in bridge_text
        assert "UNDO_UNAVAILABLE_OR_CANCELLED" in bridge_text
        assert "REDO_UNAVAILABLE_OR_CANCELLED" in bridge_text
        assert "snapshotRefreshed" in bridge_text
        assert "OPERATOR_FINISHED" in bridge_text
        assert "target->id.lib != nullptr" in bridge_text
        operator_source = source / "source/blender/editors/object/forge_object_transform.cc"
        assert operator_source.is_file()
        operator_text = operator_source.read_text(encoding="utf-8")
        assert "OPTYPE_REGISTER | OPTYPE_UNDO" in operator_text
        assert '#include "ED_screen.hh"' in operator_text
        assert "RNA_property_float_get_array" in operator_text
        assert "target->rotmode = ROT_MODE_XYZ" in operator_text
        assert "DEG_id_tag_update(&target->id, ID_RECALC_TRANSFORM)" in operator_text
        assert "WM_event_add_notifier" in operator_text
        assert "WM_operatortype_append(OBJECT_OT_forge_set_transform);" in (source / "source/blender/editors/object/object_ops.cc").read_text(encoding="utf-8")
        assert "void OBJECT_OT_forge_set_transform(wmOperatorType *ot);" in (source / "source/blender/editors/object/object_intern.hh").read_text(encoding="utf-8")
        assert "forge_object_transform.cc" in (source / "source/blender/editors/object/CMakeLists.txt").read_text(encoding="utf-8")
        object_cmake_text = (source / "source/blender/editors/object/CMakeLists.txt").read_text(encoding="utf-8")
        assert object_cmake_text.count("  object_transform.cc\n") == 1
        assert object_cmake_text.count("  forge_object_transform.cc\n") == 1
        assert "nativeSetObjectTransform(String objectId, float[] location" in (source / "build_files/android/apk/app/src/main/java/org/blender/blender/BlenderActivity.java").read_text(encoding="utf-8")
        bridge_text = bridge.read_text(encoding="utf-8")
        assert "#include <cmath>" in bridge_text
        assert "std::isfinite(value)" in bridge_text
        assert "forge_json_append_float(out, object->loc[0])" in bridge_text
        assert 'out.append("null", 4);' in bridge_text
        assert "std::ostringstream" not in bridge_text
        assert "kForgeMaxOutstanding = 128" in bridge_text
        assert "Backpressure: caller must poll" in bridge_text
        assert "g_forge_outstanding" in bridge_text
        assert "g_forge_results.pop_front();" in bridge_text
        assert "kMaxResults = 16" not in bridge_text
        assert "std::lock_guard<std::mutex> queue_lock(g_forge_queue_mutex);" in bridge_text
        assert "std::lock_guard<std::mutex> results_lock(g_forge_results_mutex);" in bridge_text
        assert "if (g_forge_outstanding > 0)" in bridge_text
        assert "g_forge_results.clear();" in bridge_text
        cmake = (source / "source/creator/CMakeLists.txt").read_text(encoding="utf-8")
        assert "forge_android_bridge.cc" in cmake
        java = source / "build_files/android/apk/app/src/main/java/org/blender/blender/BlenderActivity.java"
        java_text = java.read_text(encoding="utf-8")
        assert "nativePollSceneSnapshot();" in java_text
        assert "nativeSaveMainFile(String path)" in java_text
        assert "forgeInstallOverlay();" in java_text
        assert "forgeSubmitMutation" in java_text
        assert "forgeMoveActiveObject" in java_text
        assert "forgeRunHistory(false)" in java_text
        assert "forgeRunHistory(true)" in java_text
        assert "FrameLayout.LayoutParams" in java_text
        assert "Scene sync" in java_text
        assert "MOVE +X" in java_text
        assert "ACTION_OPEN_DOCUMENT" in java_text
        assert "ACTION_OPEN_DOCUMENT_TREE" in java_text
        assert "buildChildDocumentsUriUsingTree" in java_text
        assert "FORGE_MAX_TREE_ENTRIES = 10000" in java_text
        assert "FORGE_MAX_TREE_DEPTH = 16" in java_text
        assert "FORGE_MAX_FILE_BYTES" in java_text
        assert "FORGE_MAX_PROJECT_BYTES" in java_text
        assert "multiple .blend files" in java_text
        assert "folder assets staged" in java_text
        assert "Character.isISOControl" in java_text  # preserve Unicode asset names while rejecting control characters
        assert "File.createTempFile(\"forge-import-\"" in java_text  # no collisions with user asset names
        assert "destination.getUsableSpace()" in java_text  # preflight and streaming free-space guard
        assert "temporary.length() != declaredSize" in java_text  # detect provider truncation or size drift
        assert "takePersistableUriPermission" in java_text
        assert "forgeImportBlendUri" in java_text
        assert "projectRoot = new File(directory, UUID.randomUUID().toString())" in java_text
        assert "new File(projectRoot, safeName)" in java_text
        assert "importedBytes > FORGE_MAX_FILE_BYTES" in java_text
        assert "staged.getUsableSpace()" in java_text
        assert "forgeBusy = true;" in java_text
        assert "forgeBusy = false;" in java_text
        assert "forgeStartOpenVerification" in java_text
        assert "forgeAwaitingProjectPath.equals(actualPath)" in java_text
        assert "FORGE_EXPORT_TREE_REQUEST = 7303" in java_text
        assert "ACTION_OPEN_DOCUMENT_TREE" in java_text
        assert "FLAG_GRANT_WRITE_URI_PERMISSION" in java_text
        assert "forgeExportActiveProject" in java_text
        assert "forgeCopyPrivateTreeToDocuments" in java_text
        assert "DocumentsContract.createDocument" in java_text
        assert "DocumentsContract.buildDocumentUriUsingTree(" in java_text
        assert "DocumentsContract.getTreeDocumentId(treeUri)" in java_text
        assert "DocumentsContract.deleteDocument" in java_text
        assert "FORGE_MAX_TREE_ENTRIES" in java_text
        assert "FORGE_MAX_TREE_DEPTH" in java_text
        assert "FORGE_MAX_FILE_BYTES" in java_text
        assert "FORGE_MAX_PROJECT_BYTES" in java_text
        assert 'MessageDigest.getInstance("SHA-256")' in java_text
        assert "sourceDigest.digest(), targetDigest.digest()" in java_text
        assert "Save before export" in java_text
        assert "Export verified" in java_text
        assert "forgeSaveButton.setEnabled(true)" in java_text
        assert "forgeSaveButton.setEnabled(false)" in java_text
        assert "SAVE LOCAL" in java_text
        assert "nativeSaveMainFile(forgeActiveProjectPath)" in java_text
        assert "forgeHasBlenderHeader" in java_text
        assert "linked assets are not bundled" in java_text
        assert "forgeFileExecutor.shutdownNow();" in java_text
        assert "else if (forgeAwaitingProjectPath != null)" in java_text
        assert "Float.isFinite(loc[i])" in java_text
        assert "bytesSinceSpaceCheck >= 16L * 1024L * 1024L" in java_text
        assert 'if (safeName.startsWith(".")) safeName = "project" + safeName;' in java_text
        assert "final String importedName = safeName;" in java_text
        assert "lstat(path.c_str(), &info)" in bridge_text
        assert "path.size() > 2048" in bridge_text
        assert 'kUserPrefix[] = "/data/user/"' in bridge_text
        assert "env->ExceptionClear();" in bridge_text
        assert "length <= 0 || length > 2048" in bridge_text
        assert 'forge_snapshot_json("00000000-0000-4000-8000-000000000000"' not in bridge_text
        assert "std::numeric_limits<float>::max()" in operator_text
        assert "requestAllFilesAccess" not in java_text
        assert java_text.count("import android.os.Environment;") == 1
        assert "import android.os.Environment;" in java_text  # legacy Blender helpers still use this API
        assert "requestAllFilesAccess" not in java_text
        manifest_text = (source / "build_files/android/apk/app/src/main/AndroidManifest.xml").read_text(encoding="utf-8")
        assert "MANAGE_EXTERNAL_STORAGE" not in manifest_text
        assert "READ_EXTERNAL_STORAGE" not in manifest_text
        assert "WRITE_EXTERNAL_STORAGE" not in manifest_text
        second = run(source)
        assert second.returncode == 0, second.stderr
        assert cpp.read_text(encoding="utf-8") == patched

    with tempfile.TemporaryDirectory() as tmp:
        source, cpp = fixture(pathlib.Path(tmp))
        cpp.write_text(cpp.read_text(encoding="utf-8").replace(
            '      blender::WM_main_loop_body(g_context);', '// missing anchor'), encoding="utf-8")
        result = run(source)
        assert result.returncode != 0
        assert "expected one anchor" in result.stderr

    print("Blender FCP patcher tests passed.")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
