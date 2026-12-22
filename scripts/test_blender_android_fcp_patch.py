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
public class BlenderActivity {
  private native void nativeOpenMainFile(String path);
  private String logPath = null;
  void onCreate() {
    addContentView(inputView, new ViewGroup.LayoutParams(1, 1));
  }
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
    cpp.write_text(CPP, encoding="utf-8")
    java.write_text(JAVA, encoding="utf-8")
    (creator / "CMakeLists.txt").write_text(CMAKE, encoding="utf-8")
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
        bridge_text = bridge.read_text(encoding="utf-8")
        assert "#include <cmath>" in bridge_text
        assert "std::isfinite(value)" in bridge_text
        # Backpressure must be checked before consuming a sequence number, and
        # reservations are created only after the queue confirms acceptance.
        request_start = bridge_text.index("Java_org_blender_blender_BlenderActivity_nativeRequestSceneSnapshot")
        request_end = bridge_text.index("Java_org_blender_blender_BlenderActivity_nativePollSceneSnapshot", request_start)
        request_body = bridge_text[request_start:request_end]
        assert request_body.index("g_forge_outstanding >= kForgeMaxOutstanding") < request_body.index("++g_forge_sequence")
        assert request_body.index("g_forge_queue->enqueue") < request_body.index("++g_forge_outstanding")
        assert "if (status == forge::bridge::EnqueueStatus::Accepted)" in request_body
        assert "return -8;" in request_body
        assert "g_forge_outstanding >= kForgeMaxOutstanding" in bridge_text
        assert "++g_forge_outstanding" in bridge_text
        assert "--g_forge_outstanding" in bridge_text
        assert "g_forge_results.clear();" in bridge_text
        assert "g_forge_snapshot_revision = 0;" in bridge_text
        assert "std::lock_guard<std::mutex> queue_lock(g_forge_queue_mutex);" in bridge_text
        assert "std::lock_guard<std::mutex> results_lock(g_forge_results_mutex);" in bridge_text
        poll_start = bridge_text.index("Java_org_blender_blender_BlenderActivity_nativePollSceneSnapshot")
        assert bridge_text.index("queue_lock(g_forge_queue_mutex)", poll_start) < bridge_text.index("results_lock(g_forge_results_mutex)", poll_start)
        assert "kMaxResults = 16" not in bridge_text
        assert "g_forge_results.size() == kMaxResults" not in bridge_text
        assert "forge_json_float(object->loc[0])" in bridge_text
        assert 'return "null";' in bridge_text
        cmake = (source / "source/creator/CMakeLists.txt").read_text(encoding="utf-8")
        assert "forge_android_bridge.cc" in cmake
        java = source / "build_files/android/apk/app/src/main/java/org/blender/blender/BlenderActivity.java"
        assert "nativePollSceneSnapshot();" in java.read_text(encoding="utf-8")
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
