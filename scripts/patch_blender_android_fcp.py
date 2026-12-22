#!/usr/bin/env python3
"""Apply the read-only FCP scene-snapshot bridge to the pinned Blender Android source.

The patch intentionally implements only RequestSceneSnapshot. Mutating commands remain
queued but are not accepted from Java until their Blender-side semantics are proven.
"""
from __future__ import annotations

import argparse
import pathlib
import shutil
import tempfile

BRIDGE_INCLUDES = r'''#include "BKE_context.hh"
#include "BKE_layer.hh"
#include "BKE_lib_id.hh"
#include "DNA_layer_types.h"
#include "DNA_object_types.h"
#include "DNA_scene_types.h"
#include "ForgeCommandQueue.hpp"

#include <jni.h>
#include <algorithm>
#include <cstdint>
#include <cmath>
#include <cstdio>
#include <deque>
#include <exception>
#include <iomanip>
#include <memory>
#include <mutex>
#include <sstream>
#include <string>
#include <variant>
'''
CPP_BRIDGE = r'''
/* FORGE FCP v0 read-only bridge. All Blender data access stays on this loop thread. */
static std::mutex g_forge_queue_mutex;
static std::shared_ptr<forge::bridge::CommandQueue> g_forge_queue;
static std::uint64_t g_forge_sequence = 0;
static std::mutex g_forge_results_mutex;
static std::deque<std::string> g_forge_results;
/* Guarded by g_forge_queue_mutex: accepted requests without a polled result. */
static std::size_t g_forge_outstanding = 0;
static constexpr std::size_t kForgeMaxOutstanding = 128;
static std::uint64_t g_forge_snapshot_revision = 0;

static void forge_ensure_queue()
{
  std::lock_guard<std::mutex> lock(g_forge_queue_mutex);
  if (!g_forge_queue) {
    /*
     * A newly created Blender runtime is a new FCP session. Discard terminal
     * results left by a destroyed Activity and release their reservations.
     * Lock order is always queue -> results; poll uses the same order.
     */
    {
      std::lock_guard<std::mutex> results_lock(g_forge_results_mutex);
      g_forge_results.clear();
      g_forge_outstanding = 0;
      g_forge_sequence = 0;
      g_forge_snapshot_revision = 0;
    }
    /* Constructed here, on the thread that owns bContext and Blender data. */
    g_forge_queue = std::make_shared<forge::bridge::CommandQueue>(128, 4096);
  }
}

static void forge_publish_result(std::string result)
{
  std::lock_guard<std::mutex> lock(g_forge_results_mutex);
  /* Every accepted request reserves one slot until Java polls its result. */
  g_forge_results.push_back(std::move(result));
}

/* Emit ASCII-only JSON so JNI NewStringUTF never receives raw 4-byte UTF-8. */
static void forge_json_append_unicode(std::ostringstream &out, std::uint32_t cp)
{
  auto hex4 = [&out](std::uint16_t value) {
    static constexpr char digits[] = "0123456789abcdef";
    out << "\\u" << digits[(value >> 12) & 0xf] << digits[(value >> 8) & 0xf]
        << digits[(value >> 4) & 0xf] << digits[value & 0xf];
  };
  if (cp <= 0xffff) {
    hex4(static_cast<std::uint16_t>(cp));
  }
  else {
    cp -= 0x10000;
    hex4(static_cast<std::uint16_t>(0xd800 + (cp >> 10)));
    hex4(static_cast<std::uint16_t>(0xdc00 + (cp & 0x3ff)));
  }
}

static std::string forge_json_float(float value)
{
  if (!std::isfinite(value)) {
    return "null";
  }
  std::ostringstream out;
  out << std::setprecision(7) << value;
  return out.str();
}
static std::string forge_json_escape(const char *text)
{
  std::ostringstream out;
  const auto *bytes = reinterpret_cast<const unsigned char *>(text ? text : "");
  std::size_t i = 0;
  while (bytes[i] != 0) {
    const unsigned char c = bytes[i];
    if (c == '"' || c == '\\') {
      out << '\\' << static_cast<char>(c);
      ++i;
    }
    else if (c < 0x20) {
      static constexpr char digits[] = "0123456789abcdef";
      out << "\\u00" << digits[c >> 4] << digits[c & 0xf];
      ++i;
    }
    else if (c < 0x80) {
      out << static_cast<char>(c);
      ++i;
    }
    else {
      std::uint32_t cp = 0xfffd;
      std::size_t count = 0;
      if ((c & 0xe0) == 0xc0) { cp = c & 0x1f; count = 2; }
      else if ((c & 0xf0) == 0xe0) { cp = c & 0x0f; count = 3; }
      else if ((c & 0xf8) == 0xf0) { cp = c & 0x07; count = 4; }
      bool valid = count != 0;
      for (std::size_t j = 1; valid && j < count; ++j) {
        if (bytes[i + j] == 0 || (bytes[i + j] & 0xc0) != 0x80) {
          valid = false;
        }
        else {
          cp = (cp << 6) | (bytes[i + j] & 0x3f);
        }
      }
      if (valid && ((count == 2 && cp < 0x80) || (count == 3 && cp < 0x800) ||
                    (count == 4 && cp < 0x10000) || cp > 0x10ffff ||
                    (cp >= 0xd800 && cp <= 0xdfff))) {
        valid = false;
      }
      forge_json_append_unicode(out, valid ? cp : 0xfffd);
      i += valid ? count : 1;
    }
  }
  return out.str();
}

static std::string forge_snapshot_json(const std::string &request_id, blender::bContext *context)
{
  if (context == nullptr) {
    return "{\"protocolVersion\":0,\"requestId\":\"" + request_id +
           "\",\"status\":\"FAILED\",\"error\":\"CONTEXT_UNAVAILABLE\"}";
  }

  blender::ViewLayer *view_layer = blender::CTX_data_view_layer(context);
  blender::Scene *scene = blender::CTX_data_scene(context);
  if (view_layer == nullptr || scene == nullptr) {
    return "{\"protocolVersion\":0,\"requestId\":\"" + request_id +
           "\",\"status\":\"FAILED\",\"error\":\"SCENE_UNAVAILABLE\"}";
  }

  constexpr std::size_t kMaxObjects = 500;
  const auto bases = view_layer->object_bases_array();
  const std::size_t total = bases.size();
  const std::size_t count = std::min(total, kMaxObjects);
  blender::Base *active_base = view_layer->basact;
  blender::Object *active_object = active_base ? active_base->object : nullptr;
  if (active_object != nullptr) {
    blender::BKE_lib_libblock_session_uid_ensure(&active_object->id);
  }

  const std::uint64_t revision = ++g_forge_snapshot_revision;
  std::ostringstream out;
  out << std::setprecision(7);
  out << "{\"protocolVersion\":0,\"status\":\"SUCCEEDED\",\"requestId\":\""
      << request_id << "\",\"snapshotRevision\":" << revision
      << ",\"scene\":\"" << forge_json_escape(scene->id.name + 2) << "\""
      << ",\"totalObjectCount\":" << total
      << ",\"objectCount\":" << count
      << ",\"truncated\":" << (total > count ? "true" : "false")
      << ",\"activeObjectId\":";
  if (active_object != nullptr) {
    out << "\"ob:" << active_object->id.session_uid << "\"";
  }
  else {
    out << "null";
  }
  out << ",\"objects\":[";
  bool first = true;
  for (std::size_t i = 0; i < count; ++i) {
    blender::Base *base = bases[i];
    blender::Object *object = base ? base->object : nullptr;
    if (object == nullptr) {
      continue;
    }
    blender::BKE_lib_libblock_session_uid_ensure(&object->id);
    if (!first) {
      out << ',';
    }
    first = false;
    out << "{\"id\":\"ob:" << object->id.session_uid
        << "\",\"name\":\"" << forge_json_escape(object->id.name + 2)
        << "\",\"type\":" << static_cast<int>(object->type)
        << ",\"selected\":" << ((base->flag & blender::BASE_SELECTED) ? "true" : "false")
        << ",\"active\":" << (object == active_object ? "true" : "false")
        << ",\"location\":[" << forge_json_float(object->loc[0]) << ','
        << forge_json_float(object->loc[1]) << ',' << forge_json_float(object->loc[2])
        << "],\"rotationEuler\":[" << forge_json_float(object->rot[0]) << ','
        << forge_json_float(object->rot[1]) << ',' << forge_json_float(object->rot[2])
        << "],\"scale\":[" << forge_json_float(object->scale[0]) << ','
        << forge_json_float(object->scale[1]) << ',' << forge_json_float(object->scale[2]) << "]}";
  }
  out << "]}";
  return out.str();
}

static void forge_drain_commands(blender::bContext *context)
{
  std::shared_ptr<forge::bridge::CommandQueue> queue;
  {
    std::lock_guard<std::mutex> lock(g_forge_queue_mutex);
    queue = g_forge_queue;
  }
  if (!queue) {
    return;
  }

  queue->drain(4, [context](forge::bridge::Request request) {
    try {
      if (std::holds_alternative<forge::bridge::RequestSceneSnapshot>(request.command)) {
        forge_publish_result(forge_snapshot_json(request.request_id, context));
      }
      else {
        forge_publish_result(
            "{\"protocolVersion\":0,\"requestId\":\"" + request.request_id +
            "\",\"status\":\"FAILED\",\"error\":\"COMMAND_NOT_IMPLEMENTED\"}");
      }
    }
    catch (const std::exception &) {
      forge_publish_result(
          "{\"protocolVersion\":0,\"requestId\":\"" + request.request_id +
          "\",\"status\":\"FAILED\",\"error\":\"INTERNAL_ERROR\"}");
    }
  });
}

static void forge_shutdown_queue()
{
  std::lock_guard<std::mutex> lock(g_forge_queue_mutex);
  if (g_forge_queue) {
    g_forge_queue->begin_shutdown();
    /* Every accepted request gets a terminal result, even during Activity teardown. */
    g_forge_queue->drain(128, [](forge::bridge::Request request) {
      forge_publish_result(
          "{\"protocolVersion\":0,\"requestId\":\"" + request.request_id +
          "\",\"status\":\"CANCELLED\",\"error\":\"APP_SHUTDOWN\"}");
    });
    g_forge_queue->cancel_pending();
    g_forge_queue.reset();
  }
}

extern "C" JNIEXPORT jint JNICALL
Java_org_blender_blender_BlenderActivity_nativeRequestSceneSnapshot(JNIEnv * /*env*/,
                                                                    jobject /*thiz*/)
{
  std::lock_guard<std::mutex> lock(g_forge_queue_mutex);
  if (!g_forge_queue) {
    return 0; /* Blender startup has not published its context yet. */
  }
  if (g_forge_outstanding >= kForgeMaxOutstanding) {
    return -8; /* Backpressure: never accept work without result capacity. */
  }
  /* UUID v4 has 48 bits available here; refuse rather than truncate/collide. */
  if (g_forge_sequence >= 0xFFFFFFFFFFFFULL) {
    return -7;
  }
  const std::uint64_t sequence = ++g_forge_sequence;
  char request_id[37];
  std::snprintf(request_id,
                sizeof(request_id),
                "00000000-0000-4000-8000-%012llx",
                static_cast<unsigned long long>(sequence));
  forge::bridge::Request request;
  request.request_id = request_id;
  request.sequence = sequence;
  request.command = forge::bridge::RequestSceneSnapshot{};
  const forge::bridge::EnqueueStatus status = g_forge_queue->enqueue(std::move(request));
  if (status == forge::bridge::EnqueueStatus::Accepted) {
    ++g_forge_outstanding;
    return 1;
  }
  return -static_cast<jint>(status) - 1;
}

extern "C" JNIEXPORT jstring JNICALL
Java_org_blender_blender_BlenderActivity_nativePollSceneSnapshot(JNIEnv *env,
                                                                 jobject /*thiz*/)
{
  std::string result;
  {
    /*
     * Keep dequeue and reservation release atomic with respect to session
     * reset. Never acquire queue_mutex while already holding results_mutex.
     */
    std::lock_guard<std::mutex> queue_lock(g_forge_queue_mutex);
    std::lock_guard<std::mutex> results_lock(g_forge_results_mutex);
    if (g_forge_results.empty()) {
      return nullptr;
    }
    result = std::move(g_forge_results.front());
    g_forge_results.pop_front();
    if (g_forge_outstanding > 0) {
      --g_forge_outstanding;
    }
  }
  return env->NewStringUTF(result.c_str());
}
'''
JAVA_IMPORTS = "import android.os.Handler;\nimport android.os.Looper;\n"
JAVA_FIELDS = r'''
  /* Temporary bridge diagnostics: exercise JNI -> owner-thread queue -> Blender snapshot. */
  private final Handler forgeHandler = new Handler(Looper.getMainLooper());
  private int forgeRequestAttempts = 0;
  private int forgePollAttempts = 0;

  private final Runnable forgePollResult = new Runnable() {
    @Override
    public void run() {
      String result = nativePollSceneSnapshot();
      if (result != null) {
        Log.i(TAG, "[FORGE-FCP] " + result);
        return;
      }
      if (++forgePollAttempts < 100) {
        forgeHandler.postDelayed(this, 100);
      }
      else {
        Log.w(TAG, "[FORGE-FCP] snapshot result timed out");
      }
    }
  };

  private final Runnable forgeRequestSnapshot = new Runnable() {
    @Override
    public void run() {
      int status = nativeRequestSceneSnapshot();
      if (status == 1) {
        Log.i(TAG, "[FORGE-FCP] snapshot request accepted");
        forgePollAttempts = 0;
        forgeHandler.postDelayed(forgePollResult, 100);
      }
      else if (status == 0 && ++forgeRequestAttempts < 80) {
        forgeHandler.postDelayed(this, 250);
      }
      else {
        Log.w(TAG, "[FORGE-FCP] snapshot request rejected, status=" + status);
      }
    }
  };
'''
JAVA_START = "    addContentView(inputView, new ViewGroup.LayoutParams(1, 1));\n"
JAVA_DESTROY = r'''  @Override
  protected void onDestroy() {
    forgeHandler.removeCallbacks(forgeRequestSnapshot);
    forgeHandler.removeCallbacks(forgePollResult);
    super.onDestroy();
  }

'''
def replace_once(path: pathlib.Path, anchor: str, insertion: str, label: str, *, replace: bool = False) -> None:
    source = path.read_text(encoding="utf-8")
    if insertion.strip() in source:
        return
    occurrences = source.count(anchor)
    if occurrences != 1:
        raise SystemExit(f"{label}: expected one anchor, found {occurrences}")
    updated = source.replace(anchor, insertion if replace else insertion + anchor, 1)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as tmp:
        tmp.write(updated)
        temporary = pathlib.Path(tmp.name)
    temporary.replace(path)

BRIDGE_WRAPPERS = "\n\nnamespace blender {\nvoid FORGE_android_bridge_ensure(bContext * /*context*/)\n{\n  forge_ensure_queue();\n}\n\nvoid FORGE_android_bridge_drain(bContext *context)\n{\n  forge_drain_commands(context);\n}\n\nvoid FORGE_android_bridge_shutdown()\n{\n  forge_shutdown_queue();\n}\n}\n"
FORWARD_DECLARATIONS = "void FORGE_android_bridge_ensure(bContext *C);\nvoid FORGE_android_bridge_drain(bContext *C);\nvoid FORGE_android_bridge_shutdown();\n"

def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("blender_source", type=pathlib.Path)
    parser.add_argument("forge_repo_root", type=pathlib.Path)
    args = parser.parse_args()
    source = args.blender_source.resolve()
    repo = args.forge_repo_root.resolve()

    cpp = source / "intern/ghost/intern/GHOST_AndroidMain.cc"
    java = source / "build_files/android/apk/app/src/main/java/org/blender/blender/BlenderActivity.java"
    cmake = source / "source/creator/CMakeLists.txt"
    bridge_source = source / "source/creator/forge_android_bridge.cc"
    queue_source = repo / "integration/native/ForgeCommandQueue.hpp"
    queue_target = source / "source/creator/ForgeCommandQueue.hpp"
    if not cpp.is_file() or not java.is_file() or not cmake.is_file() or not queue_source.is_file():
        raise SystemExit("Pinned Blender Android source or FORGE queue header is missing")

    expected_header = queue_source.read_bytes()
    if queue_target.exists() and queue_target.read_bytes() != expected_header:
        raise SystemExit("Refusing to overwrite a different ForgeCommandQueue.hpp in creator source")
    if not queue_target.exists():
        queue_target.write_bytes(expected_header)

    bridge_text = BRIDGE_INCLUDES + CPP_BRIDGE + BRIDGE_WRAPPERS
    if bridge_source.exists():
        if bridge_source.read_text(encoding="utf-8") != bridge_text:
            raise SystemExit("Refusing to overwrite a different forge_android_bridge.cc")
    else:
        bridge_source.write_text(bridge_text, encoding="utf-8")

    replace_once(cpp, 'void WM_main_loop_body(bContext *C);\n',
                 FORWARD_DECLARATIONS, "GHOST bridge declarations")
    replace_once(cpp, '      blender::WM_main_loop_body(g_context);\n',
                 '      blender::FORGE_android_bridge_ensure(g_context);\n'
                 '      blender::FORGE_android_bridge_drain(g_context);\n',
                 "Blender main-loop bridge")
    replace_once(cpp, '      if (app->destroyRequested) {\n        return;\n      }\n',
                 '      if (app->destroyRequested) {\n'
                 '        blender::FORGE_android_bridge_shutdown();\n'
                 '        return;\n'
                 '      }\n',
                 "early shutdown", replace=True)
    cpp_text = cpp.read_text(encoding="utf-8")
    trimmed_cpp = cpp_text.rstrip("\r\n")
    unpatched_tail = "  }\n}"
    patched_tail = "  }\n  blender::FORGE_android_bridge_shutdown();\n}"
    if trimmed_cpp.endswith(unpatched_tail):
        patched_cpp = trimmed_cpp[:-len(unpatched_tail)] + patched_tail + "\n"
        cpp.write_text(patched_cpp, encoding="utf-8")
    elif not trimmed_cpp.endswith(patched_tail):
        raise SystemExit(
            "C++ main-loop tail: expected pinned Android loop terminator; got "
            + repr(trimmed_cpp[-80:])
        )

    replace_once(cmake, '    creator_android.cc\n',
                 '    creator_android.cc\n    forge_android_bridge.cc\n',
                 "creator CMake source")
    replace_once(java, 'import android.os.Bundle;\n', JAVA_IMPORTS, "Java imports")
    replace_once(java, '  private native void nativeOpenMainFile(String path);\n',
                 '  private native int nativeRequestSceneSnapshot();\n'
                 '  private native String nativePollSceneSnapshot();\n',
                 "Java native declarations")
    replace_once(java, '  private String logPath = null;\n', JAVA_FIELDS,
                 "Java diagnostic fields")
    replace_once(java, JAVA_START,
                 '    forgeHandler.postDelayed(forgeRequestSnapshot, 1500);\n',
                 "Java startup request")
    replace_once(java, '  /** Invisible view whose InputConnection captures IME text. */\n',
                 JAVA_DESTROY, "Java lifecycle cleanup")

    # Verify the bridge is compiled into creator, not layered into GHOST.
    cpp_text = cpp.read_text(encoding="utf-8")
    java_text = java.read_text(encoding="utf-8")
    bridge_check = bridge_source.read_text(encoding="utf-8")
    cmake_text = cmake.read_text(encoding="utf-8")
    checks = [
        (cpp_text, "blender::FORGE_android_bridge_ensure(g_context);", 1),
        (cpp_text, "blender::FORGE_android_bridge_drain(g_context);", 1),
        (cpp_text, "blender::FORGE_android_bridge_shutdown();", 2),
        (bridge_check, "Java_org_blender_blender_BlenderActivity_nativeRequestSceneSnapshot", 1),
        (bridge_check, "Java_org_blender_blender_BlenderActivity_nativePollSceneSnapshot", 1),
        (cmake_text, "    forge_android_bridge.cc", 1),
        (java_text, "nativeRequestSceneSnapshot();", 2),
        (java_text, "nativePollSceneSnapshot();", 2),
        (java_text, "forgeHandler.postDelayed(forgeRequestSnapshot, 1500);", 1),
    ]
    for content, needle, expected in checks:
        if content.count(needle) != expected:
            raise SystemExit(f"Post-patch verification failed for {needle!r}")
    print("Applied/verified FORGE read-only scene snapshot bridge patch.")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
