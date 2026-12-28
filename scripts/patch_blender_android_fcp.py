#!/usr/bin/env python3
"""Apply the FCP bridge to the pinned Blender Android source.

Scene snapshot, object selection, and local object transform commands are implemented.
Other mutating commands remain unavailable until their Blender-side semantics are proven.
"""
from __future__ import annotations

import argparse
import pathlib
import shutil
import tempfile

BRIDGE_INCLUDES = r'''#include "BKE_context.hh"
#include "BKE_layer.hh"
#include "BKE_lib_id.hh"
#include "BKE_main.hh"
#include "DNA_layer_types.h"
#include "DNA_action_types.h"
#include "DEG_depsgraph.hh"
#include "DNA_object_types.h"
#include "DNA_scene_types.h"
#include "RNA_access.hh"
#include "WM_api.hh"
#include "WM_types.hh"
#include "ForgeCommandQueue.hpp"

#include <jni.h>
#include <algorithm>
#include <cstdint>
#include <cmath>
#include <cstdio>
#include <deque>
#include <exception>
#include <fstream>
#include <sys/stat.h>
#include <memory>
#include <mutex>
#include <string>
#include <variant>
'''
CPP_BRIDGE = r'''
/* FORGE FCP v0 read-only bridge. All Blender data access stays on this loop thread. */
static std::mutex g_forge_queue_mutex;
static std::shared_ptr<forge::bridge::CommandQueue> g_forge_queue;
static std::uint64_t g_forge_sequence = 0;
static std::size_t g_forge_outstanding = 0;
static constexpr std::size_t kForgeMaxOutstanding = 128;
static std::mutex g_forge_results_mutex;
static std::deque<std::string> g_forge_results;
static std::uint64_t g_forge_snapshot_revision = 0;

static void forge_ensure_queue()
{
  std::lock_guard<std::mutex> lock(g_forge_queue_mutex);
  if (!g_forge_queue) {
    /* A new Blender runtime session starts with a clean result/reservation epoch. */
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
  /* Accepted requests are reserved until their result is polled. The 128-result
   * bound therefore matches the JNI outstanding-request cap; never evict results. */
  g_forge_results.push_back(std::move(result));
}

/* Emit ASCII-only JSON so JNI NewStringUTF never receives raw 4-byte UTF-8. */
static void forge_json_append_unicode(std::string &out, std::uint32_t cp)
{
  auto hex4 = [&out](std::uint16_t value) {
    static constexpr char digits[] = "0123456789abcdef";
    const char buf[6] = {
        '\\',
        'u',
        digits[(value >> 12) & 0xf],
        digits[(value >> 8) & 0xf],
        digits[(value >> 4) & 0xf],
        digits[value & 0xf],
    };
    out.append(buf, sizeof(buf));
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

static void forge_json_append_uint(std::string &out, std::uint64_t value)
{
  char buf[24];
  const int written = std::snprintf(buf, sizeof(buf), "%llu", static_cast<unsigned long long>(value));
  if (written > 0) {
    out.append(buf, static_cast<std::size_t>(written));
  }
}

static void forge_json_append_float(std::string &out, float value)
{
  if (!std::isfinite(value)) {
    out.append("null", 4);
    return;
  }
  char buf[32];
  const int written = std::snprintf(buf, sizeof(buf), "%.7g", static_cast<double>(value));
  if (written > 0) {
    out.append(buf, static_cast<std::size_t>(written));
  }
  else {
    out.append("null", 4);
  }
}

static void forge_json_append_escaped(std::string &out, const char *text)
{
  const auto *bytes = reinterpret_cast<const unsigned char *>(text ? text : "");
  std::size_t i = 0;
  std::size_t run_start = 0;
  while (bytes[i] != 0) {
    const unsigned char c = bytes[i];
    if (c >= 0x20 && c < 0x80 && c != '"' && c != '\\') {
      ++i;
      continue;
    }
    if (i > run_start) {
      out.append(reinterpret_cast<const char *>(bytes + run_start), i - run_start);
    }
    if (c == '"' || c == '\\') {
      const char escaped[2] = {'\\', static_cast<char>(c)};
      out.append(escaped, sizeof(escaped));
      ++i;
    }
    else if (c < 0x20) {
      static constexpr char digits[] = "0123456789abcdef";
      const char escaped[6] = {'\\', 'u', '0', '0', digits[c >> 4], digits[c & 0xf]};
      out.append(escaped, sizeof(escaped));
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
    run_start = i;
  }
  if (i > run_start) {
    out.append(reinterpret_cast<const char *>(bytes + run_start), i - run_start);
  }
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

  blender::Main *bmain = blender::CTX_data_main(context);
  const char *project_path = bmain ? blender::BKE_main_blendfile_path(bmain) : "";
  const std::uint64_t revision = ++g_forge_snapshot_revision;
  std::string out;
  out.reserve(256 + count * 224);
  out += "{\"protocolVersion\":0,\"status\":\"SUCCEEDED\",\"requestId\":\"";
  out += request_id;
  out += "\",\"snapshotRevision\":";
  forge_json_append_uint(out, revision);
  out += ",\"projectPath\":\"";
  forge_json_append_escaped(out, project_path);
  out += "\",\"scene\":\"";
  forge_json_append_escaped(out, scene->id.name + 2);
  out += "\",\"totalObjectCount\":";
  forge_json_append_uint(out, static_cast<std::uint64_t>(total));
  out += ",\"objectCount\":";
  forge_json_append_uint(out, static_cast<std::uint64_t>(count));
  out += ",\"truncated\":";
  out += (total > count ? "true" : "false");
  out += ",\"activeObjectId\":";
  if (active_object != nullptr) {
    out += "\"ob:";
    forge_json_append_uint(out, static_cast<std::uint64_t>(active_object->id.session_uid));
    out.push_back('"');
  }
  else {
    out += "null";
  }
  out += ",\"objects\":[";
  bool first = true;
  for (std::size_t i = 0; i < count; ++i) {
    blender::Base *base = bases[i];
    blender::Object *object = base ? base->object : nullptr;
    if (object == nullptr) {
      continue;
    }
    blender::BKE_lib_libblock_session_uid_ensure(&object->id);
    if (!first) {
      out.push_back(',');
    }
    first = false;
    out += "{\"id\":\"ob:";
    forge_json_append_uint(out, static_cast<std::uint64_t>(object->id.session_uid));
    out += "\",\"name\":\"";
    forge_json_append_escaped(out, object->id.name + 2);
    out += "\",\"type\":";
    char type_buf[16];
    const int type_len = std::snprintf(type_buf, sizeof(type_buf), "%d", static_cast<int>(object->type));
    if (type_len > 0) {
      out.append(type_buf, static_cast<std::size_t>(type_len));
    }
    out += ",\"selected\":";
    out += ((base->flag & blender::BASE_SELECTED) ? "true" : "false");
    out += ",\"active\":";
    out += (object == active_object ? "true" : "false");
    out += ",\"location\":[";
    forge_json_append_float(out, object->loc[0]);
    out.push_back(',');
    forge_json_append_float(out, object->loc[1]);
    out.push_back(',');
    forge_json_append_float(out, object->loc[2]);
    out += "],\"rotationEuler\":[";
    forge_json_append_float(out, object->rot[0]);
    out.push_back(',');
    forge_json_append_float(out, object->rot[1]);
    out.push_back(',');
    forge_json_append_float(out, object->rot[2]);
    out += "],\"scale\":[";
    forge_json_append_float(out, object->scale[0]);
    out.push_back(',');
    forge_json_append_float(out, object->scale[1]);
    out.push_back(',');
    forge_json_append_float(out, object->scale[2]);
    out += "]}";
  }
  out += "]}";
  return out;
}

static bool forge_select_object(blender::bContext *context, const std::string &object_id)
{
  if (context == nullptr || object_id.size() < 4 || object_id.compare(0, 3, "ob:") != 0) return false;
  std::uint64_t requested_uid = 0;
  for (std::size_t i = 3; i < object_id.size(); ++i) {
    const char c = object_id[i];
    if (c < '0' || c > '9' ||
        requested_uid > (UINT64_MAX - static_cast<std::uint64_t>(c - '0')) / 10) return false;
    requested_uid = requested_uid * 10 + static_cast<std::uint64_t>(c - '0');
  }
  if (requested_uid == 0) return false;
  blender::Main *bmain = blender::CTX_data_main(context);
  blender::Scene *scene = blender::CTX_data_scene(context);
  blender::ViewLayer *view_layer = blender::CTX_data_view_layer(context);
  if (bmain == nullptr || scene == nullptr || view_layer == nullptr) return false;
  blender::Base *target = nullptr;
  const auto bases = view_layer->object_bases_array();
  for (blender::Base *base : bases) {
    blender::Object *object = base ? base->object : nullptr;
    if (object == nullptr) continue;
    blender::BKE_lib_libblock_session_uid_ensure(&object->id);
    if (static_cast<std::uint64_t>(object->id.session_uid) == requested_uid) {
      target = base;
      break;
    }
  }
  if (target == nullptr || (target->flag & blender::BASE_SELECTABLE) == 0) return false;
  blender::BKE_view_layer_base_deselect_all(*bmain, scene, view_layer);
  blender::BKE_view_layer_base_select_and_set_active(view_layer, target);
  return (target->flag & blender::BASE_SELECTED) != 0 && view_layer->basact == target;
}

static bool forge_set_object_transform(blender::bContext *context,
                                       const forge::bridge::SetObjectTransform &transform)
{
  if (context == nullptr || transform.object_id.size() < 4 ||
      transform.object_id.compare(0, 3, "ob:") != 0) return false;
  std::uint64_t requested_uid = 0;
  for (std::size_t i = 3; i < transform.object_id.size(); ++i) {
    const char c = transform.object_id[i];
    if (c < '0' || c > '9' ||
        requested_uid > (UINT64_MAX - static_cast<std::uint64_t>(c - '0')) / 10) return false;
    requested_uid = requested_uid * 10 + static_cast<std::uint64_t>(c - '0');
  }
  if (requested_uid == 0) return false;
  blender::ViewLayer *view_layer = blender::CTX_data_view_layer(context);
  if (view_layer == nullptr) return false;
  blender::Object *target = nullptr;
  for (blender::Base *base : view_layer->object_bases_array()) {
    blender::Object *object = base ? base->object : nullptr;
    if (object == nullptr) continue;
    blender::BKE_lib_libblock_session_uid_ensure(&object->id);
    if (static_cast<std::uint64_t>(object->id.session_uid) == requested_uid) {
      target = object;
      break;
    }
  }
  if (target == nullptr || target->id.lib != nullptr) return false;

  /* Blender Window Manager owns the OPTYPE_UNDO transaction boundary. */
  blender::PointerRNA properties =
      blender::WM_operator_properties_create("OBJECT_OT_forge_set_transform");
  blender::PropertyRNA *id_prop = blender::RNA_struct_find_property(&properties, "object_id");
  blender::PropertyRNA *loc_prop = blender::RNA_struct_find_property(&properties, "location");
  blender::PropertyRNA *rot_prop = blender::RNA_struct_find_property(&properties, "rotation_euler");
  blender::PropertyRNA *scale_prop = blender::RNA_struct_find_property(&properties, "scale");
  if (id_prop == nullptr || loc_prop == nullptr || rot_prop == nullptr || scale_prop == nullptr) {
    blender::WM_operator_properties_free(&properties);
    return false;
  }
  const float location[3] = {float(transform.location.x), float(transform.location.y), float(transform.location.z)};
  const float rotation[3] = {float(transform.rotation_euler.x), float(transform.rotation_euler.y), float(transform.rotation_euler.z)};
  const float scale[3] = {float(transform.scale.x), float(transform.scale.y), float(transform.scale.z)};
  blender::RNA_property_string_set(&properties, id_prop, transform.object_id.c_str());
  blender::RNA_property_float_set_array(&properties, loc_prop, location);
  blender::RNA_property_float_set_array(&properties, rot_prop, rotation);
  blender::RNA_property_float_set_array(&properties, scale_prop, scale);
  const blender::wmOperatorStatus status = blender::WM_operator_name_call(
      context, "OBJECT_OT_forge_set_transform", blender::wm::OpCallContext::ExecDefault,
      &properties, nullptr);
  blender::WM_operator_properties_free(&properties);
  if (status != blender::OPERATOR_FINISHED) return false;

  constexpr double kTolerance = 1.0e-5;
  for (int i = 0; i < 3; ++i) {
    if (std::abs(double(target->loc[i]) - location[i]) > kTolerance ||
        std::abs(double(target->rot[i]) - rotation[i]) > kTolerance ||
        std::abs(double(target->scale[i]) - scale[i]) > kTolerance) return false;
  }
  return target->rotmode == blender::ROT_MODE_XYZ;
}

static bool forge_run_undo_redo(blender::bContext *context, const bool redo)
{
  if (context == nullptr || blender::CTX_wm_manager(context) == nullptr ||
      blender::CTX_wm_window(context) == nullptr ||
      blender::CTX_wm_screen(context) == nullptr) return false;
  const char *operator_id = redo ? "ED_OT_redo" : "ED_OT_undo";
  const blender::wmOperatorStatus status = blender::WM_operator_name_call(
      context, operator_id, blender::wm::OpCallContext::ExecDefault, nullptr, nullptr);
  if (status != blender::OPERATOR_FINISHED) return false;
  const std::string snapshot = forge_snapshot_json("00000000-0000-4000-8000-000000000000", context);
  return snapshot.find("\"status\":\"SUCCEEDED\"") != std::string::npos;
}


static bool forge_is_safe_project_path(const std::string &path)
{
  static constexpr const char *prefixes[] = {
      "/data/user/0/org.blender.blender/files/forge-projects/",
      "/data/data/org.blender.blender/files/forge-projects/",
  };
  if (path.empty() || path.size() > 4096 || path.size() < 42 ||
      path.compare(path.size() - 6, 6, ".blend") != 0 ||
      path.find('\\') != std::string::npos) return false;
  std::size_t prefix_size = 0;
  for (const char *prefix : prefixes) {
    const std::size_t size = std::char_traits<char>::length(prefix);
    if (path.compare(0, size, prefix) == 0) { prefix_size = size; break; }
  }
  if (prefix_size == 0) return false;
  const std::string relative = path.substr(prefix_size);
  const std::size_t first_end = relative.find('/');
  const std::string first = relative.substr(0, first_end);
  const std::size_t uuid_length = first.size() >= 36 ? 36 : 0;
  if (uuid_length != 36 || first[8] != '-' || first[13] != '-' ||
      first[18] != '-' || first[23] != '-') return false;
  for (std::size_t i = 0; i < uuid_length; ++i) {
    if (i == 8 || i == 13 || i == 18 || i == 23) continue;
    const char ch = first[i];
    if (!((ch >= '0' && ch <= '9') || (ch >= 'a' && ch <= 'f') ||
          (ch >= 'A' && ch <= 'F'))) return false;
  }
  if (first_end == std::string::npos) {
    if (first.size() != 42 || first.compare(36, 6, ".blend") != 0) return false;
  }
  else if (first.size() != 36) {
    return false;
  }
  std::size_t start = 0;
  while (start < relative.size()) {
    const std::size_t end = relative.find('/', start);
    const std::string part = relative.substr(start, end == std::string::npos ?
                                                       std::string::npos : end - start);
    if (part.empty() || part == "." || part == "..") return false;
    for (unsigned char ch : part) {
      if (ch < 0x20 || ch == 0x7f || ch == '\\') return false;
    }
    if (end == std::string::npos) break;
    start = end + 1;
  }
  return true;
}

static bool forge_save_project(blender::bContext *context, const std::string &path,
                               std::uint64_t *saved_bytes)
{
  if (context == nullptr || !forge_is_safe_project_path(path)) return false;
  blender::Main *bmain = blender::CTX_data_main(context);
  if (bmain == nullptr) return false;
  const char *active_path = blender::BKE_main_blendfile_path(bmain);
  /* Never let a delayed save request overwrite a different scene after an
   * asynchronous OPEN event. The path must match the actually loaded project. */
  if (active_path == nullptr || path != active_path) return false;
  blender::PointerRNA properties =
      blender::WM_operator_properties_create("WM_OT_save_as_mainfile");
  blender::PropertyRNA *filepath = blender::RNA_struct_find_property(&properties, "filepath");
  blender::PropertyRNA *relative_remap =
      blender::RNA_struct_find_property(&properties, "relative_remap");
  blender::PropertyRNA *copy = blender::RNA_struct_find_property(&properties, "copy");
  if (filepath == nullptr || relative_remap == nullptr || copy == nullptr) {
    blender::WM_operator_properties_free(&properties);
    return false;
  }
  blender::RNA_property_string_set(&properties, filepath, path.c_str());
  blender::RNA_property_boolean_set(&properties, relative_remap, false);
  blender::RNA_property_boolean_set(&properties, copy, false);
  const blender::wmOperatorStatus status = blender::WM_operator_name_call(
      context, "WM_OT_save_as_mainfile", blender::wm::OpCallContext::ExecDefault,
      &properties, nullptr);
  blender::WM_operator_properties_free(&properties);
  if (status != blender::OPERATOR_FINISHED) return false;

  struct stat info;
  if (stat(path.c_str(), &info) != 0 || !S_ISREG(info.st_mode) || info.st_size < 12) return false;
  std::ifstream input(path, std::ios::binary);
  char header[12] = {};
  input.read(header, sizeof(header));
  if (input.gcount() != static_cast<std::streamsize>(sizeof(header)) ||
      std::string(header, 7) != "BLENDER" ||
      (header[7] != '_' && header[7] != '-') ||
      (header[8] != 'v' && header[8] != 'V') ||
      header[9] < '0' || header[9] > '9' ||
      header[10] < '0' || header[10] > '9' ||
      header[11] < '0' || header[11] > '9') return false;
  if (saved_bytes != nullptr) *saved_bytes = static_cast<std::uint64_t>(info.st_size);
  return true;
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
      else if (const auto *select = std::get_if<forge::bridge::SelectObject>(&request.command)) {
        const bool selected = forge_select_object(context, select->object_id);
        forge_publish_result(
            "{\"protocolVersion\":0,\"requestId\":\"" + request.request_id +
            "\",\"status\":\"" + (selected ? "SUCCEEDED" : "FAILED") +
            "\",\"error\":" +
            (selected ? "null" : "\"OBJECT_NOT_SELECTABLE_OR_NOT_FOUND\"") + "}");
      }
      else if (const auto *transform = std::get_if<forge::bridge::SetObjectTransform>(&request.command)) {
        const bool applied = forge_set_object_transform(context, *transform);
        forge_publish_result(
            "{\"protocolVersion\":0,\"requestId\":\"" + request.request_id +
            "\",\"status\":\"" + (applied ? "SUCCEEDED" : "FAILED") +
            "\",\"error\":" +
            (applied ? "null" : "\"STALE_OR_READ_ONLY_OBJECT\"") + "}");
      }
      else if (std::holds_alternative<forge::bridge::Undo>(request.command) ||
               std::holds_alternative<forge::bridge::Redo>(request.command)) {
        const bool redo = std::holds_alternative<forge::bridge::Redo>(request.command);
        const bool completed = forge_run_undo_redo(context, redo);
        forge_publish_result(
            "{\"protocolVersion\":0,\"requestId\":\"" + request.request_id +
            "\",\"status\":\"" + (completed ? "SUCCEEDED" : "FAILED") +
            "\",\"error\":" +
            (completed ? "null" : (redo ? "\"REDO_UNAVAILABLE_OR_CANCELLED\""
                                        : "\"UNDO_UNAVAILABLE_OR_CANCELLED\"")) +
            ",\"snapshotRefreshed\":" + (completed ? "true" : "false") + "}");
      }
      else if (const auto *save = std::get_if<forge::bridge::SaveProject>(&request.command)) {
        std::uint64_t saved_bytes = 0;
        const bool saved = forge_save_project(context, save->document_token, &saved_bytes);
        std::string result =
            "{\"protocolVersion\":0,\"requestId\":\"" + request.request_id +
            "\",\"status\":\"" + (saved ? "SUCCEEDED" : "FAILED") +
            "\",\"error\":" + (saved ? "null" : "\"SAVE_FAILED_OR_UNSAFE_PATH\"");
        if (saved) {
          result += ",\"savedBytes\":";
          forge_json_append_uint(result, saved_bytes);
        }
        result += "}";
        forge_publish_result(std::move(result));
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
  /* UUID v4 has 48 bits available here; refuse rather than truncate/collide. */
  if (g_forge_outstanding >= kForgeMaxOutstanding) {
    return -8; /* Backpressure: caller must poll before submitting more work. */
  }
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

extern "C" JNIEXPORT jint JNICALL
Java_org_blender_blender_BlenderActivity_nativeSelectObject(JNIEnv *env,
                                                            jobject /*thiz*/,
                                                            jstring object_id)
{
  if (object_id == nullptr) return -1;
  const char *chars = env->GetStringUTFChars(object_id, nullptr);
  if (chars == nullptr) return -2;
  const std::string id(chars);
  env->ReleaseStringUTFChars(object_id, chars);
  std::lock_guard<std::mutex> lock(g_forge_queue_mutex);
  if (!g_forge_queue) return 0;
  if (g_forge_outstanding >= kForgeMaxOutstanding) return -8;
  if (g_forge_sequence >= 0xFFFFFFFFFFFFULL) return -7;
  forge::bridge::Request request;
  request.sequence = ++g_forge_sequence;
  char request_id[37];
  std::snprintf(request_id, sizeof(request_id), "00000000-0000-4000-8000-%012llx",
                static_cast<unsigned long long>(request.sequence));
  request.request_id = request_id;
  request.command = forge::bridge::SelectObject{id};
  const auto status = g_forge_queue->enqueue(std::move(request));
  if (status == forge::bridge::EnqueueStatus::Accepted) {
    ++g_forge_outstanding;
    return 1;
  }
  return -static_cast<jint>(status) - 1;
}

extern "C" JNIEXPORT jint JNICALL
Java_org_blender_blender_BlenderActivity_nativeSetObjectTransform(JNIEnv *env,
                                                                  jobject /*thiz*/,
                                                                  jstring object_id,
                                                                  jfloatArray location,
                                                                  jfloatArray rotation_euler,
                                                                  jfloatArray scale)
{
  if (object_id == nullptr || location == nullptr || rotation_euler == nullptr || scale == nullptr) return -1;
  if (env->GetArrayLength(location) != 3 || env->GetArrayLength(rotation_euler) != 3 ||
      env->GetArrayLength(scale) != 3) return -2;
  const char *chars = env->GetStringUTFChars(object_id, nullptr);
  if (chars == nullptr) return -3;
  const std::string id(chars);
  env->ReleaseStringUTFChars(object_id, chars);
  jfloat loc[3], rot[3], scl[3];
  env->GetFloatArrayRegion(location, 0, 3, loc);
  env->GetFloatArrayRegion(rotation_euler, 0, 3, rot);
  env->GetFloatArrayRegion(scale, 0, 3, scl);
  if (env->ExceptionCheck()) return -4;

  forge::bridge::SetObjectTransform transform;
  transform.object_id = id;
  transform.location = {loc[0], loc[1], loc[2]};
  transform.rotation_euler = {rot[0], rot[1], rot[2]};
  transform.scale = {scl[0], scl[1], scl[2]};
  if (!forge::bridge::is_valid_command(forge::bridge::Command{transform})) return -5;

  std::lock_guard<std::mutex> lock(g_forge_queue_mutex);
  if (!g_forge_queue) return 0;
  if (g_forge_outstanding >= kForgeMaxOutstanding) return -8;
  if (g_forge_sequence >= 0xFFFFFFFFFFFFULL) return -7;
  forge::bridge::Request request;
  request.sequence = ++g_forge_sequence;
  char request_id[37];
  std::snprintf(request_id, sizeof(request_id), "00000000-0000-4000-8000-%012llx",
                static_cast<unsigned long long>(request.sequence));
  request.request_id = request_id;
  request.command = std::move(transform);
  const auto status = g_forge_queue->enqueue(std::move(request));
  if (status == forge::bridge::EnqueueStatus::Accepted) {
    ++g_forge_outstanding;
    return 1;
  }
  return -static_cast<jint>(status) - 1;
}

static jint forge_enqueue_command(forge::bridge::Command command)
{
  std::lock_guard<std::mutex> lock(g_forge_queue_mutex);
  if (!g_forge_queue) return 0;
  if (g_forge_outstanding >= kForgeMaxOutstanding) return -8;
  if (g_forge_sequence >= 0xFFFFFFFFFFFFULL) return -7;
  forge::bridge::Request request;
  request.sequence = ++g_forge_sequence;
  char request_id[37];
  std::snprintf(request_id, sizeof(request_id), "00000000-0000-4000-8000-%012llx",
                static_cast<unsigned long long>(request.sequence));
  request.request_id = request_id;
  request.command = std::move(command);
  const auto status = g_forge_queue->enqueue(std::move(request));
  if (status == forge::bridge::EnqueueStatus::Accepted) {
    ++g_forge_outstanding;
    return 1;
  }
  return -static_cast<jint>(status) - 1;
}

extern "C" JNIEXPORT jint JNICALL
Java_org_blender_blender_BlenderActivity_nativeUndo(JNIEnv * /*env*/, jobject /*thiz*/)
{
  return forge_enqueue_command(forge::bridge::Undo{});
}

extern "C" JNIEXPORT jint JNICALL
Java_org_blender_blender_BlenderActivity_nativeRedo(JNIEnv * /*env*/, jobject /*thiz*/)
{
  return forge_enqueue_command(forge::bridge::Redo{});
}

static std::string forge_jstring_to_utf8(JNIEnv *env, jstring value)
{
  std::string out;
  if (env == nullptr || value == nullptr) return out;
  const jsize length = env->GetStringLength(value);
  const jchar *chars = env->GetStringChars(value, nullptr);
  if (chars == nullptr) return out;
  out.reserve(static_cast<std::size_t>(length) * 3);
  for (jsize i = 0; i < length; ++i) {
    std::uint32_t cp = chars[i];
    if (cp >= 0xd800 && cp <= 0xdbff && i + 1 < length &&
        chars[i + 1] >= 0xdc00 && chars[i + 1] <= 0xdfff) {
      cp = 0x10000 + ((cp - 0xd800) << 10) + (chars[++i] - 0xdc00);
    }
    else if (cp >= 0xd800 && cp <= 0xdfff) {
      cp = 0xfffd;
    }
    if (cp <= 0x7f) out.push_back(static_cast<char>(cp));
    else if (cp <= 0x7ff) {
      out.push_back(static_cast<char>(0xc0 | (cp >> 6)));
      out.push_back(static_cast<char>(0x80 | (cp & 0x3f)));
    }
    else if (cp <= 0xffff) {
      out.push_back(static_cast<char>(0xe0 | (cp >> 12)));
      out.push_back(static_cast<char>(0x80 | ((cp >> 6) & 0x3f)));
      out.push_back(static_cast<char>(0x80 | (cp & 0x3f)));
    }
    else {
      out.push_back(static_cast<char>(0xf0 | (cp >> 18)));
      out.push_back(static_cast<char>(0x80 | ((cp >> 12) & 0x3f)));
      out.push_back(static_cast<char>(0x80 | ((cp >> 6) & 0x3f)));
      out.push_back(static_cast<char>(0x80 | (cp & 0x3f)));
    }
  }
  env->ReleaseStringChars(value, chars);
  return out;
}

extern "C" JNIEXPORT jint JNICALL
Java_org_blender_blender_BlenderActivity_nativeSaveMainFile(JNIEnv *env,
                                                            jobject /*thiz*/,
                                                            jstring path)
{
  if (path == nullptr) return -1;
  const std::string project_path = forge_jstring_to_utf8(env, path);
  if (project_path.empty()) return -2;
  if (!forge_is_safe_project_path(project_path)) return -6;
  return forge_enqueue_command(forge::bridge::SaveProject{project_path});
}

extern "C" JNIEXPORT jstring JNICALL
Java_org_blender_blender_BlenderActivity_nativePollSceneSnapshot(JNIEnv *env,
                                                                 jobject /*thiz*/)
{
  std::string result;
  {
    /* Keep queue -> results lock order consistent with session reset. */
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
JAVA_IMPORTS = (
    "import android.os.Handler;\nimport android.os.Looper;\nimport android.provider.DocumentsContract;\n"
    "import java.io.FileInputStream;\nimport java.util.ArrayList;\nimport java.util.UUID;\n"
    "import java.util.concurrent.ExecutorService;\nimport java.util.concurrent.Executors;\n"
    "import android.graphics.Color;\nimport android.graphics.drawable.GradientDrawable;\n"
    "import android.view.Gravity;\nimport android.widget.Button;\n"
    "import android.widget.FrameLayout;\nimport android.widget.LinearLayout;\n"
    "import android.widget.TextView;\nimport org.json.JSONArray;\nimport org.json.JSONObject;\n"
)
JAVA_FIELDS = r'''
  /* Minimal POC controls. This stays inside BlenderActivity so the native
   * Blender surface remains the single rendering owner. */
  private final Handler forgeHandler = new Handler(Looper.getMainLooper());
  private int forgeRequestAttempts = 0;
  private int forgePollAttempts = 0;
  private int forgePendingResults = 0;
  private boolean forgeBusy = false;
  private String forgePendingLabel = "";
  private String forgePendingError = "";
  private long forgePendingSavedBytes = 0L;
  private String forgeActiveProjectPath = "";
  private String forgeAwaitingProjectPath = null;
  private int forgeOpenPollAttempts = 0;
  private Button forgeSaveButton;
  private Button forgeExportButton;
  private Uri forgePendingExportTreeUri = null;
  private JSONObject forgeLatestSnapshot = null;
  private LinearLayout forgePanel;
  private TextView forgeStatus;

  private static final int FORGE_OPEN_DOCUMENT_REQUEST = 7301;
  private static final int FORGE_OPEN_TREE_REQUEST = 7302;
  private static final int FORGE_EXPORT_TREE_REQUEST = 7303;
  private static final int FORGE_MAX_TREE_ENTRIES = 10000;
  private static final int FORGE_MAX_TREE_DEPTH = 16;
  private static final long FORGE_MAX_FILE_BYTES = 512L * 1024L * 1024L;
  private static final long FORGE_MAX_PROJECT_BYTES = 1024L * 1024L * 1024L;
  private final ExecutorService forgeFileExecutor = Executors.newSingleThreadExecutor();

  private void forgeOpenDocumentPicker() {
    if (forgeBusy) return;
    Intent intent = new Intent(Intent.ACTION_OPEN_DOCUMENT);
    intent.addCategory(Intent.CATEGORY_OPENABLE);
    intent.setType("*/*");
    intent.putExtra(Intent.EXTRA_MIME_TYPES,
        new String[] {"application/octet-stream", "application/x-blender"});
    try {
      startActivityForResult(intent, FORGE_OPEN_DOCUMENT_REQUEST);
    }
    catch (Exception ex) {
      forgeSetStatus("File picker unavailable: " + ex.getClass().getSimpleName());
    }
  }

  private void forgeOpenProjectFolderPicker() {
    if (forgeBusy) return;
    Intent intent = new Intent(Intent.ACTION_OPEN_DOCUMENT_TREE);
    intent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION |
        Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION);
    try {
      startActivityForResult(intent, FORGE_OPEN_TREE_REQUEST);
    }
    catch (Exception ex) {
      forgeSetStatus("Folder picker unavailable: " + ex.getClass().getSimpleName());
    }
  }

  private void forgeOpenExportFolderPicker() {
    if (forgeBusy || forgeActiveProjectPath.isEmpty()) {
      forgeSetStatus("Open and confirm a project before exporting");
      return;
    }
    Intent intent = new Intent(Intent.ACTION_OPEN_DOCUMENT_TREE);
    intent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION |
        Intent.FLAG_GRANT_WRITE_URI_PERMISSION | Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION);
    try {
      startActivityForResult(intent, FORGE_EXPORT_TREE_REQUEST);
    }
    catch (Exception ex) {
      forgeSetStatus("Export folder picker unavailable: " + ex.getClass().getSimpleName());
    }
  }

  private void forgeExportActiveProject(Uri treeUri) {
    if (forgeBusy || forgeActiveProjectPath.isEmpty()) return;
    forgePendingExportTreeUri = treeUri;
    int status = nativeSaveMainFile(forgeActiveProjectPath);
    if (status != 1) {
      forgePendingExportTreeUri = null;
      forgeSetStatus("Export cancelled: local save request rejected (" + status + ")");
      return;
    }
    forgeBeginPolling("Save before export", status, 1);
    forgeSetStatus("Saving current Blender project before export…");
  }

  private void forgeCopyPrivateTreeToDocuments(File source, Uri parentUri, File projectRoot,
      int depth, int[] entries, long[] copiedBytes, ArrayList<Uri> created)
      throws java.io.IOException {
    if (depth > FORGE_MAX_TREE_DEPTH) throw new java.io.IOException("Project nesting exceeds export limit");
    File canonicalRoot = projectRoot.getCanonicalFile();
    File[] children = source.listFiles();
    if (children == null) throw new java.io.IOException("Cannot enumerate local project folder");
    java.util.Arrays.sort(children, (left, right) -> left.getName().compareTo(right.getName()));
    for (File child : children) {
      if (++entries[0] > FORGE_MAX_TREE_ENTRIES) throw new java.io.IOException("Project contains too many entries");
      String name = child.getName();
      if (name.isEmpty() || ".".equals(name) || "..".equals(name) ||
          name.indexOf('/') >= 0 || name.indexOf('\\') >= 0) {
        throw new java.io.IOException("Unsafe project filename during export");
      }
      String canonical = child.getCanonicalPath();
      if (!canonical.startsWith(canonicalRoot.getPath() + File.separator)) {
        throw new java.io.IOException("Project contains a path outside its workspace");
      }
      if (child.isDirectory()) {
        Uri directory = DocumentsContract.createDocument(getContentResolver(), parentUri,
            DocumentsContract.Document.MIME_TYPE_DIR, name);
        if (directory == null) throw new java.io.IOException("Provider refused folder: " + name);
        created.add(directory);
        forgeCopyPrivateTreeToDocuments(child, directory, projectRoot, depth + 1,
            entries, copiedBytes, created);
        continue;
      }
      if (!child.isFile()) throw new java.io.IOException("Unsupported project entry: " + name);
      long length = child.length();
      if (length < 0 || length > FORGE_MAX_FILE_BYTES ||
          length > FORGE_MAX_PROJECT_BYTES - copiedBytes[0]) {
        throw new java.io.IOException("Project export exceeds file or total size limit: " + name);
      }
      String mime = name.toLowerCase(java.util.Locale.ROOT).endsWith(".blend")
          ? "application/x-blender" : "application/octet-stream";
      Uri target = DocumentsContract.createDocument(getContentResolver(), parentUri, mime, name);
      if (target == null) throw new java.io.IOException("Provider refused file: " + name);
      created.add(target);
      long written = 0L;
      java.security.MessageDigest sourceDigest;
      try { sourceDigest = java.security.MessageDigest.getInstance("SHA-256"); }
      catch (java.security.NoSuchAlgorithmException ex) { throw new java.io.IOException("SHA-256 unavailable", ex); }
      try (FileInputStream input = new FileInputStream(child);
           java.io.OutputStream output = getContentResolver().openOutputStream(target, "w")) {
        if (output == null) throw new java.io.IOException("Cannot write exported file: " + name);
        byte[] buffer = new byte[64 * 1024];
        int count;
        while ((count = input.read(buffer)) != -1) {
          written += count;
          sourceDigest.update(buffer, 0, count);
          if (written > length || written > FORGE_MAX_FILE_BYTES) {
            throw new java.io.IOException("Source file changed during export: " + name);
          }
          output.write(buffer, 0, count);
        }
        output.flush();
      }
      if (written != length) throw new java.io.IOException("Export byte count mismatch: " + name);
      long verified = 0L;
      java.security.MessageDigest targetDigest;
      try { targetDigest = java.security.MessageDigest.getInstance("SHA-256"); }
      catch (java.security.NoSuchAlgorithmException ex) { throw new java.io.IOException("SHA-256 unavailable", ex); }
      try (java.io.InputStream input = getContentResolver().openInputStream(target)) {
        if (input == null) throw new java.io.IOException("Cannot verify exported file: " + name);
        byte[] buffer = new byte[64 * 1024];
        int count;
        while ((count = input.read(buffer)) != -1) {
          verified += count;
          targetDigest.update(buffer, 0, count);
          if (verified > length) throw new java.io.IOException("Export verification size mismatch: " + name);
        }
      }
      if (verified != length || !java.util.Arrays.equals(sourceDigest.digest(), targetDigest.digest()))
        throw new java.io.IOException("Export size or SHA-256 verification failed: " + name);
      if (name.toLowerCase(java.util.Locale.ROOT).endsWith(".blend") &&
          (length < 12 || !forgeHasBlenderHeader(child))) {
        throw new java.io.IOException("Invalid Blender project in export: " + name);
      }
      copiedBytes[0] += verified;
    }
  }

  private void forgeExportProjectTree(Uri treeUri, String activeProjectPath) {
    forgeBusy = true;
    forgeSetStatus("Exporting project and linked assets to selected folder…");
    forgeFileExecutor.execute(() -> {
      ArrayList<Uri> created = new ArrayList<>();
      try {
        File projectFile = new File(activeProjectPath).getCanonicalFile();
        File projectRoot = projectFile.getParentFile();
        File projectsRoot = new File(getFilesDir(), "forge-projects").getCanonicalFile();
        if (projectRoot == null || !projectRoot.getParentFile().equals(projectsRoot) ||
            !projectRoot.getName().matches("(?i)[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}") ||
            !projectFile.isFile() || projectFile.length() < 12 || !forgeHasBlenderHeader(projectFile)) {
          throw new java.io.IOException("Active project is outside the managed workspace");
        }
        String exportName = "FORGE-Project-" + UUID.randomUUID().toString().substring(0, 8);
        Uri selectedFolder = DocumentsContract.buildDocumentUriUsingTree(
            treeUri, DocumentsContract.getTreeDocumentId(treeUri));
        Uri exportRoot = DocumentsContract.createDocument(getContentResolver(), selectedFolder,
            DocumentsContract.Document.MIME_TYPE_DIR, exportName);
        if (exportRoot == null) throw new java.io.IOException("Selected provider cannot create export folder");
        created.add(exportRoot);
        int[] entries = {0};
        long[] bytes = {0L};
        forgeCopyPrivateTreeToDocuments(projectRoot, exportRoot, projectRoot, 0, entries, bytes, created);
        final int exportedEntries = entries[0];
        final long exportedBytes = bytes[0];
        forgeHandler.post(() -> {
          forgeBusy = false;
          forgeSetStatus("Export verified · " + exportedEntries +
              " entries · " + exportedBytes + " bytes · " + exportName);
        });
      }
      catch (Exception ex) {
        for (int i = created.size() - 1; i >= 0; --i) {
          try { DocumentsContract.deleteDocument(getContentResolver(), created.get(i)); }
          catch (Exception ignored) { /* Provider may not support rollback. */ }
        }
        String message = ex.getMessage() == null ? ex.getClass().getSimpleName() : ex.getMessage();
        forgeHandler.post(() -> {
          forgeBusy = false;
          forgeSetStatus("Export failed; partial output cleanup attempted: " + message);
        });
      }
    });
  }

  private void forgeImportProjectTree(Uri treeUri) {
    if (forgeBusy) return;
    forgeBusy = true;
    forgeSetStatus("Importing project folder and linked assets…");
    forgeFileExecutor.execute(() -> {
      File projectRoot = null;
      try {
        File projects = new File(getFilesDir(), "forge-projects");
        if (!projects.isDirectory() && !projects.mkdirs()) {
          throw new IllegalStateException("Cannot create private project directory");
        }
        projectRoot = new File(projects, UUID.randomUUID().toString());
        if (!projectRoot.mkdirs()) throw new IllegalStateException("Cannot stage project folder");
        int[] entries = {0};
        long[] copiedBytes = {0L};
        ArrayList<File> blendFiles = new ArrayList<>();
        Uri rootUri = DocumentsContract.buildDocumentUriUsingTree(
            treeUri, DocumentsContract.getTreeDocumentId(treeUri));
        forgeCopyProjectTree(treeUri, rootUri, projectRoot, 0, entries, copiedBytes, blendFiles);
        if (blendFiles.size() != 1) {
          throw new IllegalArgumentException(blendFiles.isEmpty()
              ? "Folder must contain exactly one .blend file"
              : "Folder contains multiple .blend files; select a folder with one project file");
        }
        final String projectPath = blendFiles.get(0).getAbsolutePath();
        final String projectName = blendFiles.get(0).getName();
        forgeHandler.post(() -> {
          forgeBusy = false;
          forgeStartOpenVerification(projectPath,
              projectName + " · folder assets staged");
        });
      }
      catch (Exception ex) {
        if (projectRoot != null) forgeDeleteProjectTree(projectRoot);
        String message = ex.getMessage() == null
            ? ex.getClass().getSimpleName() : ex.getMessage();
        forgeHandler.post(() -> {
          forgeBusy = false;
          forgeSetStatus("Folder import failed: " + message);
        });
      }
    });
  }

  private void forgeCopyProjectTree(Uri treeUri, Uri parentUri, File destination,
      int depth, int[] entries, long[] copiedBytes, ArrayList<File> blendFiles)
      throws java.io.IOException {
    if (depth > FORGE_MAX_TREE_DEPTH) {
      throw new java.io.IOException("Project folder nesting exceeds safety limit");
    }
    String parentId = DocumentsContract.getDocumentId(parentUri);
    Uri childrenUri = DocumentsContract.buildChildDocumentsUriUsingTree(treeUri, parentId);
    String[] projection = {
        DocumentsContract.Document.COLUMN_DOCUMENT_ID,
        DocumentsContract.Document.COLUMN_DISPLAY_NAME,
        DocumentsContract.Document.COLUMN_MIME_TYPE,
        DocumentsContract.Document.COLUMN_SIZE
    };
    try (Cursor cursor = getContentResolver().query(childrenUri, projection, null, null, null)) {
      if (cursor == null) throw new java.io.IOException("Cannot enumerate project folder");
      int idColumn = cursor.getColumnIndexOrThrow(DocumentsContract.Document.COLUMN_DOCUMENT_ID);
      int nameColumn = cursor.getColumnIndexOrThrow(DocumentsContract.Document.COLUMN_DISPLAY_NAME);
      int mimeColumn = cursor.getColumnIndexOrThrow(DocumentsContract.Document.COLUMN_MIME_TYPE);
      int sizeColumn = cursor.getColumnIndex(DocumentsContract.Document.COLUMN_SIZE);
      while (cursor.moveToNext()) {
        if (++entries[0] > FORGE_MAX_TREE_ENTRIES) {
          throw new java.io.IOException("Project contains too many files and folders");
        }
        String documentId = cursor.getString(idColumn);
        String rawName = cursor.getString(nameColumn);
        String name = rawName == null ? "" : rawName.trim();
        boolean hasControlCharacter = false;
        for (int i = 0; i < name.length(); i++) {
          if (Character.isISOControl(name.charAt(i))) {
            hasControlCharacter = true;
            break;
          }
        }
        if (name.isEmpty() || ".".equals(name) || "..".equals(name) ||
            name.indexOf('/') >= 0 || name.indexOf('\\') >= 0 || hasControlCharacter) {
          throw new java.io.IOException("Project contains an unsafe filename");
        }
        File child = new File(destination, name);
        if (child.exists()) throw new java.io.IOException("Duplicate project filename: " + name);
        Uri childUri = DocumentsContract.buildDocumentUriUsingTree(treeUri, documentId);
        String mime = cursor.getString(mimeColumn);
        if (DocumentsContract.Document.MIME_TYPE_DIR.equals(mime)) {
          if (depth >= FORGE_MAX_TREE_DEPTH) {
            throw new java.io.IOException("Project folder nesting exceeds safety limit");
          }
          if (!child.mkdirs()) throw new java.io.IOException("Cannot create folder: " + name);
          forgeCopyProjectTree(treeUri, childUri, child, depth + 1,
              entries, copiedBytes, blendFiles);
          continue;
        }
        long declaredSize = sizeColumn >= 0 && !cursor.isNull(sizeColumn)
            ? cursor.getLong(sizeColumn) : -1L;
        if (declaredSize > FORGE_MAX_FILE_BYTES) {
          throw new java.io.IOException("Project file exceeds 512 MiB limit: " + name);
        }
        long availableBytes = destination.getUsableSpace();
        if (declaredSize > 0 &&
            (declaredSize > FORGE_MAX_PROJECT_BYTES - copiedBytes[0] ||
             (availableBytes > 0 &&
              availableBytes < declaredSize + 128L * 1024L * 1024L))) {
          throw new java.io.IOException("Insufficient storage for project folder");
        }
        File temporary = File.createTempFile("forge-import-", ".part", destination);
        try (InputStream input = getContentResolver().openInputStream(childUri);
             FileOutputStream output = new FileOutputStream(temporary)) {
          if (input == null) throw new java.io.IOException("Cannot read project file: " + name);
          byte[] buffer = new byte[64 * 1024];
          int count;
          long fileBytes = 0L;
          while ((count = input.read(buffer)) != -1) {
            fileBytes += count;
            copiedBytes[0] += count;
            long freeBytes = destination.getUsableSpace();
            if (fileBytes > FORGE_MAX_FILE_BYTES ||
                copiedBytes[0] > FORGE_MAX_PROJECT_BYTES ||
                (freeBytes > 0 && freeBytes < count + 128L * 1024L * 1024L)) {
              throw new java.io.IOException("Project exceeds import limits or available storage");
            }
            output.write(buffer, 0, count);
          }
          output.getFD().sync();
        }
        if (declaredSize >= 0 && temporary.length() != declaredSize) {
          temporary.delete();
          throw new java.io.IOException("Project file size changed during import: " + name);
        }
        if (!temporary.renameTo(child)) {
          temporary.delete();
          throw new java.io.IOException("Cannot commit project file: " + name);
        }
        if (name.toLowerCase(java.util.Locale.ROOT).endsWith(".blend")) {
          if (child.length() < 12 || !forgeHasBlenderHeader(child)) {
            throw new java.io.IOException("Invalid Blender project file: " + name);
          }
          blendFiles.add(child);
        }
      }
    }
  }

  private void forgeDeleteProjectTree(File target) {
    if (target == null || !target.exists()) return;
    if (target.isDirectory()) {
      File[] children = target.listFiles();
      if (children != null) {
        for (File child : children) forgeDeleteProjectTree(child);
      }
    }
    target.delete();
  }

  private String forgeDocumentDisplayName(Uri uri) {
    Cursor cursor = null;
    try {
      cursor = getContentResolver().query(uri,
          new String[] {OpenableColumns.DISPLAY_NAME}, null, null, null);
      if (cursor != null && cursor.moveToFirst()) {
        int column = cursor.getColumnIndex(OpenableColumns.DISPLAY_NAME);
        if (column >= 0) return cursor.getString(column);
      }
    }
    catch (Exception ignored) {
      // Fall back to a neutral project name; never use a provider path as a filename.
    }
    finally {
      if (cursor != null) cursor.close();
    }
    return "project.blend";
  }

  private boolean forgeHasBlenderHeader(File file) {
    byte[] header = new byte[12];
    try (FileInputStream input = new FileInputStream(file)) {
      int offset = 0;
      while (offset < header.length) {
        int read = input.read(header, offset, header.length - offset);
        if (read < 0) return false;
        offset += read;
      }
    }
    catch (Exception ex) {
      return false;
    }
    return header[0] == 'B' && header[1] == 'L' && header[2] == 'E' &&
        header[3] == 'N' && header[4] == 'D' && header[5] == 'E' &&
        header[6] == 'R' && (header[7] == '_' || header[7] == '-') &&
        (header[8] == 'v' || header[8] == 'V') &&
        header[9] >= '0' && header[9] <= '9' &&
        header[10] >= '0' && header[10] <= '9' &&
        header[11] >= '0' && header[11] <= '9';
  }

  private void forgeImportBlendUri(Uri uri) {
    if (forgeBusy) return;
    forgeBusy = true;
    forgeSetStatus("Importing .blend into private workspace…");
    forgeFileExecutor.execute(() -> {
      File staged = null;
      File projectRoot = null;
      try {
        String displayName = forgeDocumentDisplayName(uri);
        String safeName = displayName.replaceAll("[^A-Za-z0-9._-]", "_");
        if (!safeName.toLowerCase(java.util.Locale.ROOT).endsWith(".blend")) {
          throw new IllegalArgumentException("Selected file is not a .blend file");
        }
        File directory = new File(getFilesDir(), "forge-projects");
        if (!directory.isDirectory() && !directory.mkdirs()) {
          throw new IllegalStateException("Cannot create private project directory");
        }
        projectRoot = new File(directory, UUID.randomUUID().toString());
        if (!projectRoot.mkdirs()) throw new IllegalStateException("Cannot stage project folder");
        staged = File.createTempFile("forge-import-", ".part", projectRoot);
        if (staged.getUsableSpace() < 128L * 1024L * 1024L) {
          throw new IllegalStateException("Insufficient free storage for safe import");
        }
        long importedBytes = 0L;
        try (InputStream input = getContentResolver().openInputStream(uri);
             FileOutputStream output = new FileOutputStream(staged)) {
          if (input == null) throw new IllegalStateException("Provider returned no file stream");
          byte[] buffer = new byte[64 * 1024];
          int count;
          while ((count = input.read(buffer)) != -1) {
            importedBytes += count;
            if (importedBytes > FORGE_MAX_FILE_BYTES ||
                staged.getUsableSpace() < count + 128L * 1024L * 1024L) {
              throw new IllegalStateException("Import exceeds file or free-space safety limit");
            }
            output.write(buffer, 0, count);
          }
          output.getFD().sync();
        }
        if (staged.length() < 12 || !forgeHasBlenderHeader(staged)) {
          throw new IllegalArgumentException("Invalid Blender file header");
        }
        File destination = new File(projectRoot, safeName);
        if (!staged.renameTo(destination)) {
          throw new IllegalStateException("Cannot commit imported project");
        }
        staged = null;
        final String importedPath = destination.getAbsolutePath();
        forgeHandler.post(() -> {
          forgeBusy = false;
          forgeStartOpenVerification(importedPath,
              safeName + " · single-file import; linked assets are not bundled");
        });
      }
      catch (Exception ex) {
        if (staged != null) staged.delete();
        if (projectRoot != null) forgeDeleteProjectTree(projectRoot);
        String message = ex.getMessage() == null ?
            ex.getClass().getSimpleName() : ex.getMessage();
        forgeHandler.post(() -> {
          forgeBusy = false;
          forgeSetStatus("Open failed: " + message);
        });
      }
    });
  }

  @Override
  protected void onActivityResult(int requestCode, int resultCode, Intent data) {
    super.onActivityResult(requestCode, resultCode, data);
    if (requestCode == FORGE_EXPORT_TREE_REQUEST) {
      if (resultCode != RESULT_OK || data == null || data.getData() == null) {
        forgeSetStatus("Export cancelled");
        return;
      }
      Uri exportUri = data.getData();
      try {
        int flags = data.getFlags() &
            (Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_GRANT_WRITE_URI_PERMISSION);
        if (flags != 0) getContentResolver().takePersistableUriPermission(exportUri, flags);
      }
      catch (SecurityException ignored) {
        // Export still proceeds while the picker grant remains active.
      }
      forgeExportActiveProject(exportUri);
      return;
    }
    if (requestCode != FORGE_OPEN_DOCUMENT_REQUEST &&
        requestCode != FORGE_OPEN_TREE_REQUEST) return;
    if (resultCode != RESULT_OK || data == null || data.getData() == null) {
      forgeSetStatus("Open cancelled");
      return;
    }
    Uri uri = data.getData();
    try {
      int flags = data.getFlags() & Intent.FLAG_GRANT_READ_URI_PERMISSION;
      if (flags != 0) getContentResolver().takePersistableUriPermission(uri, flags);
    }
    catch (SecurityException ignored) {
      // The private staged copy remains usable if a provider grant is transient.
    }
    if (requestCode == FORGE_OPEN_TREE_REQUEST) forgeImportProjectTree(uri);
    else forgeImportBlendUri(uri);
  }

  private void forgeSetStatus(String text) {
    if (forgeStatus != null) {
      forgeStatus.setText(text);
    }
    Log.i(TAG, "[FORGE-FCP] " + text);
  }

  private Button forgeButton(String label, View.OnClickListener listener) {
    Button button = new Button(this);
    button.setText(label);
    button.setAllCaps(false);
    button.setTextSize(11);
    button.setMinWidth(0);
    button.setMinimumWidth(0);
    button.setPadding(10, 4, 10, 4);
    button.setOnClickListener(listener);
    LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(
        ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
    params.setMargins(3, 0, 3, 0);
    button.setLayoutParams(params);
    return button;
  }

  private void forgeInstallOverlay() {
    forgePanel = new LinearLayout(this);
    forgePanel.setOrientation(LinearLayout.VERTICAL);
    forgePanel.setPadding(10, 6, 10, 6);
    GradientDrawable panelBackground = new GradientDrawable();
    panelBackground.setColor(Color.argb(224, 17, 23, 34));
    panelBackground.setCornerRadius(16.0f);
    forgePanel.setBackground(panelBackground);
    forgePanel.setElevation(14.0f);

    LinearLayout actions = new LinearLayout(this);
    actions.setOrientation(LinearLayout.HORIZONTAL);
    actions.addView(forgeButton("SYNC", view -> forgeRequestSnapshot.run()));
    actions.addView(forgeButton("SELECT", view -> forgeSelectActiveObject()));
    actions.addView(forgeButton("MOVE +X", view -> forgeMoveActiveObject()));
    actions.addView(forgeButton("UNDO", view -> forgeRunHistory(false)));
    actions.addView(forgeButton("REDO", view -> forgeRunHistory(true)));
    forgePanel.addView(actions);

    LinearLayout fileActions = new LinearLayout(this);
    fileActions.setOrientation(LinearLayout.HORIZONTAL);
    fileActions.addView(forgeButton("OPEN .BLEND", view -> forgeOpenDocumentPicker()));
    fileActions.addView(forgeButton("OPEN FOLDER", view -> forgeOpenProjectFolderPicker()));
    forgeExportButton = forgeButton("EXPORT FOLDER", view -> forgeOpenExportFolderPicker());
    forgeExportButton.setEnabled(false);
    fileActions.addView(forgeExportButton);
    forgeSaveButton = forgeButton("SAVE LOCAL", view -> forgeSaveActiveProject());
    forgeSaveButton.setEnabled(false);
    fileActions.addView(forgeSaveButton);
    forgePanel.addView(fileActions);

    forgeStatus = new TextView(this);
    forgeStatus.setTextColor(Color.WHITE);
    forgeStatus.setTextSize(11);
    forgeStatus.setText("Blender runtime ready · bridge idle");
    forgeStatus.setPadding(8, 3, 8, 0);
    forgePanel.addView(forgeStatus);

    FrameLayout.LayoutParams params = new FrameLayout.LayoutParams(
        ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT,
        Gravity.TOP | Gravity.CENTER_HORIZONTAL);
    params.setMargins(8, 8, 8, 0);
    addContentView(forgePanel, params);
  }

  private void forgeBeginPolling(String label, int acceptedStatus, int expectedResults) {
    if (acceptedStatus != 1) {
      forgeBusy = false;
      forgeSetStatus(label + " rejected (" + acceptedStatus + ")");
      return;
    }
    forgeBusy = true;
    forgePendingLabel = label;
    forgePendingResults = expectedResults;
    forgePendingError = "";
    forgePendingSavedBytes = 0L;
    forgePollAttempts = 0;
    forgeHandler.removeCallbacks(forgePollResult);
    forgeHandler.postDelayed(forgePollResult, 80);
  }

  private final Runnable forgePollResult = new Runnable() {
    @Override
    public void run() {
      String raw = nativePollSceneSnapshot();
      if (raw != null) {
        try {
          JSONObject result = new JSONObject(raw);
          String status = result.optString("status", "FAILED");
          if (!"SUCCEEDED".equals(status) && forgePendingError.isEmpty()) {
            forgePendingError = result.optString("error", "COMMAND_FAILED");
          }
          if (result.has("objects")) {
            forgeLatestSnapshot = result;
          }
          if (result.has("savedBytes")) {
            forgePendingSavedBytes = result.optLong("savedBytes", 0L);
          }
        }
        catch (Exception ex) {
          if (forgePendingError.isEmpty()) {
            forgePendingError = "INVALID_BRIDGE_RESPONSE";
          }
        }
        forgePendingResults--;
        if (forgePendingResults > 0) {
          forgePollAttempts = 0;
          forgeHandler.postDelayed(this, 80);
          return;
        }
        forgeBusy = false;
        if (forgeAwaitingProjectPath != null) {
          String actualPath = forgeLatestSnapshot == null ? ""
              : forgeLatestSnapshot.optString("projectPath", "");
          if (forgeAwaitingProjectPath.equals(actualPath)) {
            forgeActiveProjectPath = actualPath;
            forgeAwaitingProjectPath = null;
            if (forgeSaveButton != null) forgeSaveButton.setEnabled(true);
            if (forgeExportButton != null) forgeExportButton.setEnabled(true);
            forgeSetStatus("Project loaded · " + new File(actualPath).getName() + " · Save and export enabled");
            return;
          }
          if (++forgeOpenPollAttempts < 60) {
            forgeSetStatus("Waiting for Blender to confirm project open…");
            forgeHandler.postDelayed(forgeRequestSnapshot, 250);
            return;
          }
          forgeAwaitingProjectPath = null;
          forgeActiveProjectPath = "";
          if (forgeSaveButton != null) forgeSaveButton.setEnabled(false);
          if (forgeExportButton != null) forgeExportButton.setEnabled(false);
          forgeSetStatus("Project open not confirmed · Save and export remain disabled");
          return;
        }
        if (!forgePendingError.isEmpty()) {
          if ("Save before export".equals(forgePendingLabel)) forgePendingExportTreeUri = null;
          forgeSetStatus(forgePendingLabel + " failed: " + forgePendingError);
        }
        else if (("Save project".equals(forgePendingLabel) ||
                  "Save before export".equals(forgePendingLabel)) && forgePendingSavedBytes > 0L) {
          forgeSetStatus("Saved locally · " + forgePendingSavedBytes + " bytes verified");
          if ("Save before export".equals(forgePendingLabel) && forgePendingExportTreeUri != null) {
            Uri exportUri = forgePendingExportTreeUri;
            forgePendingExportTreeUri = null;
            forgeExportProjectTree(exportUri, forgeActiveProjectPath);
          }
        }
        else if ("Save before export".equals(forgePendingLabel) && forgePendingExportTreeUri != null) {
          forgePendingExportTreeUri = null;
          forgeSetStatus("Export stopped: local save was not verified");
        }
        else if (forgeLatestSnapshot != null && !"Save project".equals(forgePendingLabel)) {
          forgeSetStatus(forgePendingLabel + " · snapshot received");
        }
        else {
          forgeSetStatus(forgePendingLabel + " completed");
        }
        return;
      }
      if (++forgePollAttempts < 120) {
        forgeHandler.postDelayed(this, 80);
      }
      else {
        forgeBusy = false;
        if (forgeAwaitingProjectPath != null && ++forgeOpenPollAttempts < 60) {
          forgeHandler.postDelayed(forgeRequestSnapshot, 250);
        }
        else {
          forgeAwaitingProjectPath = null;
          forgeActiveProjectPath = "";
          if (forgeSaveButton != null) forgeSaveButton.setEnabled(false);
          if ("Save before export".equals(forgePendingLabel)) forgePendingExportTreeUri = null;
          forgeSetStatus(forgePendingLabel + " timed out · project open not confirmed");
        }
      }
    }
  };

  private final Runnable forgeRequestSnapshot = new Runnable() {
    @Override
    public void run() {
      if (forgeBusy) {
        return;
      }
      int status = nativeRequestSceneSnapshot();
      if (status == 1) {
        forgeRequestAttempts = 0;
        forgeBeginPolling("Scene sync", status, 1);
      }
      else if (status == 0 && ++forgeRequestAttempts < 80) {
        forgeHandler.postDelayed(this, 250);
      }
      else {
        forgeSetStatus("Scene sync unavailable (" + status + ")");
      }
    }
  };

  private void forgeStartOpenVerification(String path, String projectName) {
    forgeActiveProjectPath = "";
    forgeAwaitingProjectPath = path;
    forgeOpenPollAttempts = 0;
    if (forgeSaveButton != null) forgeSaveButton.setEnabled(false);
    if (forgeExportButton != null) forgeExportButton.setEnabled(false);
    nativeOpenMainFile(path);
    forgeSetStatus("Opening " + projectName + " · waiting for Blender confirmation");
    forgeHandler.postDelayed(forgeRequestSnapshot, 350);
  }

  private void forgeSaveActiveProject() {
    if (forgeBusy || forgeActiveProjectPath.isEmpty()) return;
    int status = nativeSaveMainFile(forgeActiveProjectPath);
    if (status != 1) {
      forgeSetStatus("Save request rejected (" + status + ")");
      return;
    }
    forgeBeginPolling("Save project", status, 1);
  }

  private JSONObject forgeFindActiveObject() {
    if (forgeLatestSnapshot == null) {
      return null;
    }
    JSONArray objects = forgeLatestSnapshot.optJSONArray("objects");
    if (objects == null || objects.length() == 0) {
      return null;
    }
    String activeId = forgeLatestSnapshot.optString("activeObjectId", "");
    for (int i = 0; i < objects.length(); i++) {
      JSONObject object = objects.optJSONObject(i);
      if (object != null && activeId.equals(object.optString("id", ""))) {
        return object;
      }
    }
    return objects.optJSONObject(0);
  }

  private void forgeSubmitMutation(String label, int commandStatus) {
    if (commandStatus != 1) {
      forgeSetStatus(label + " rejected (" + commandStatus + ")");
      return;
    }
    int snapshotStatus = nativeRequestSceneSnapshot();
    forgeBeginPolling(label, commandStatus, snapshotStatus == 1 ? 2 : 1);
    if (snapshotStatus != 1) {
      forgePendingError = "SNAPSHOT_REQUEST_REJECTED";
    }
  }

  private void forgeSelectActiveObject() {
    if (forgeBusy) return;
    JSONObject object = forgeFindActiveObject();
    if (object == null) {
      forgeSetStatus("Sync the scene before selecting");
      return;
    }
    String objectId = object.optString("id", "");
    if (objectId.isEmpty()) {
      forgeSetStatus("Selected object has no stable ID");
      return;
    }
    forgeSubmitMutation("Select object", nativeSelectObject(objectId));
  }

  private void forgeMoveActiveObject() {
    if (forgeBusy) return;
    JSONObject object = forgeFindActiveObject();
    if (object == null) {
      forgeSetStatus("Sync the scene before transforming");
      return;
    }
    String objectId = object.optString("id", "");
    JSONArray location = object.optJSONArray("location");
    JSONArray rotation = object.optJSONArray("rotationEuler");
    JSONArray scale = object.optJSONArray("scale");
    if (objectId.isEmpty() || location == null || rotation == null || scale == null ||
        location.length() != 3 || rotation.length() != 3 || scale.length() != 3) {
      forgeSetStatus("Active object transform is unavailable");
      return;
    }
    float[] loc = new float[] {
        (float)location.optDouble(0, 0.0) + 0.25f,
        (float)location.optDouble(1, 0.0),
        (float)location.optDouble(2, 0.0)};
    float[] rot = new float[] {
        (float)rotation.optDouble(0, 0.0),
        (float)rotation.optDouble(1, 0.0),
        (float)rotation.optDouble(2, 0.0)};
    float[] scl = new float[] {
        (float)scale.optDouble(0, 1.0),
        (float)scale.optDouble(1, 1.0),
        (float)scale.optDouble(2, 1.0)};
    forgeSubmitMutation("Move object +0.25 X",
        nativeSetObjectTransform(objectId, loc, rot, scl));
  }

  private void forgeRunHistory(boolean redo) {
    if (forgeBusy) return;
    forgeSubmitMutation(redo ? "Redo" : "Undo", redo ? nativeRedo() : nativeUndo());
  }
'''
JAVA_START = "    addContentView(inputView, new ViewGroup.LayoutParams(1, 1));\n"
JAVA_DESTROY = r'''  @Override
  protected void onDestroy() {
    forgeHandler.removeCallbacks(forgeRequestSnapshot);
    forgeHandler.removeCallbacks(forgePollResult);
    forgeFileExecutor.shutdownNow();
    super.onDestroy();
  }

'''
JAVA_CRASH_REPORT = r'''  /* Export the previous run's evidence to Downloads. Runs before native startup,
   * so the report survives even when this launch crashes too. No permission needed. */
  private void forgeExportCrashReport() {
    final File javaCrash = new File(getFilesDir(), "forge-java-crash.txt");
    final Thread.UncaughtExceptionHandler previous = Thread.getDefaultUncaughtExceptionHandler();
    Thread.setDefaultUncaughtExceptionHandler((thread, error) -> {
      try (java.io.PrintWriter out = new java.io.PrintWriter(javaCrash, "UTF-8")) {
        error.printStackTrace(out);
      }
      catch (Exception ignored) {
      }
      if (previous != null) previous.uncaughtException(thread, error);
    });
    try {
      android.app.ActivityManager manager =
          (android.app.ActivityManager)getSystemService(Context.ACTIVITY_SERVICE);
      java.util.List<android.app.ApplicationExitInfo> exits =
          manager.getHistoricalProcessExitReasons(null, 0, 5);
      if (exits.isEmpty() && !javaCrash.isFile()) return;

      StringBuilder report = new StringBuilder();
      report.append("device=").append(Build.MANUFACTURER).append(' ').append(Build.MODEL)
          .append(" sdk=").append(Build.VERSION.SDK_INT).append('\n');
      byte[] trace = null;
      for (android.app.ApplicationExitInfo exit : exits) {
        report.append("exit time=").append(exit.getTimestamp())
            .append(" reason=").append(exit.getReason())
            .append(" status=").append(exit.getStatus())
            .append(" pssKb=").append(exit.getPss())
            .append(" rssKb=").append(exit.getRss())
            .append(" description=").append(exit.getDescription()).append('\n');
        if (trace == null) {
          try (InputStream in = exit.getTraceInputStream()) {
            if (in != null) trace = forgeReadTail(in);
          }
          catch (Exception ignored) {
          }
        }
      }
      report.append("\n--- java crash ---\n").append(forgeReadTail(javaCrash));
      File external = getExternalFilesDir(null);
      report.append("\n--- blender-startup.log ---\n")
          .append(forgeReadTail(external == null ? null : new File(external, "blender-startup.log")));

      final String name = "forge-crash-" + System.currentTimeMillis();
      forgeWriteDownload(name + ".txt", "text/plain", report.toString().getBytes("UTF-8"));
      if (trace != null) {
        forgeWriteDownload(name + "-trace.bin", "application/octet-stream", trace);
      }
      javaCrash.delete();
      Toast.makeText(this, "Laporan crash: Download/" + name + ".txt", Toast.LENGTH_LONG).show();
    }
    catch (Exception ex) {
      Log.w(TAG, "crash report export failed", ex);
    }
  }

  private static byte[] forgeReadTail(InputStream in) throws java.io.IOException {
    final int limit = 512 * 1024;
    java.io.ByteArrayOutputStream kept = new java.io.ByteArrayOutputStream();
    byte[] buffer = new byte[65536];
    int count;
    while ((count = in.read(buffer)) > 0) {
      kept.write(buffer, 0, count);
      if (kept.size() > limit * 2) {
        byte[] all = kept.toByteArray();
        kept.reset();
        kept.write(all, all.length - limit, limit);
      }
    }
    byte[] all = kept.toByteArray();
    return all.length <= limit ? all
        : java.util.Arrays.copyOfRange(all, all.length - limit, all.length);
  }

  private static String forgeReadTail(File file) {
    if (file == null || !file.isFile()) return "(tidak ada)";
    try (InputStream in = new java.io.FileInputStream(file)) {
      return new String(forgeReadTail(in), "UTF-8");
    }
    catch (Exception ex) {
      return "(gagal dibaca: " + ex.getClass().getSimpleName() + ")";
    }
  }

  private void forgeWriteDownload(String name, String mime, byte[] data) throws Exception {
    android.content.ContentValues values = new android.content.ContentValues();
    values.put(MediaStore.MediaColumns.DISPLAY_NAME, name);
    values.put(MediaStore.MediaColumns.MIME_TYPE, mime);
    values.put(MediaStore.MediaColumns.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS);
    Uri uri = getContentResolver().insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, values);
    if (uri == null) throw new java.io.IOException("MediaStore insert failed");
    try (OutputStream out = getContentResolver().openOutputStream(uri)) {
      out.write(data);
    }
  }

'''
JAVA_DIAGNOSA = r'''  /* Runs in its own process and never touches an outer static member, so opening it
   * does not load libblender. */
  public static class Diagnosa extends android.app.Activity {
    private TextView output;

    @Override
    protected void onCreate(Bundle state) {
      super.onCreate(state);
      LinearLayout root = new LinearLayout(this);
      root.setOrientation(LinearLayout.VERTICAL);
      root.setPadding(32, 64, 32, 32);
      addButton(root, "1. TES MUAT LIBRARY", view -> testLibrary());
      addButton(root, "2. BUKA BLENDER",
          view -> startActivity(new Intent(this, BlenderActivity.class)));
      addButton(root, "3. LIHAT RIWAYAT CRASH", view -> showHistory());
      output = new TextView(this);
      output.setTextIsSelectable(true);
      android.widget.ScrollView scroll = new android.widget.ScrollView(this);
      scroll.addView(output);
      root.addView(scroll);
      setContentView(root);
      showHistory();
    }

    private void addButton(LinearLayout root, String label, View.OnClickListener action) {
      Button button = new Button(this);
      button.setText(label);
      button.setOnClickListener(action);
      root.addView(button);
    }

    private String deviceLine() {
      return Build.MANUFACTURER + " " + Build.MODEL + " sdk=" + Build.VERSION.SDK_INT
          + " vulkan1.1=" + getPackageManager().hasSystemFeature(
              "android.hardware.vulkan.version", 0x401000) + "\\n";
    }

    private void testLibrary() {
      try {
        System.loadLibrary("blender");
        output.setText(deviceLine() + "Library OK. Lanjut tombol 2.");
      }
      catch (Throwable error) {
        output.setText(deviceLine() + "GAGAL: " + Log.getStackTraceString(error) + "\\n" + error);
      }
    }

    private void showHistory() {
      StringBuilder text = new StringBuilder(deviceLine());
      try {
        android.app.ActivityManager manager =
            (android.app.ActivityManager)getSystemService(Context.ACTIVITY_SERVICE);
        for (android.app.ApplicationExitInfo exit :
             manager.getHistoricalProcessExitReasons(null, 0, 5)) {
          text.append("\\nproses=").append(exit.getProcessName())
              .append(" reason=").append(exit.getReason())
              .append(" status=").append(exit.getStatus())
              .append("\\n").append(exit.getDescription()).append('\\n');
        }
      }
      catch (Exception ex) {
        text.append(ex);
      }
      output.setText(text);
    }
  }

'''
LAUNCHER_FILTER = (
    '            <intent-filter>\n'
    '                <action android:name="android.intent.action.MAIN" />\n'
    '                <category android:name="android.intent.category.LAUNCHER" />\n'
    '            </intent-filter>\n'
)
DIAGNOSA_ACTIVITY = (
    '        <activity\n'
    '            android:name="org.blender.blender.BlenderActivity$Diagnosa"\n'
    '            android:label="Diagnosa"\n'
    '            android:process=":diagnosa"\n'
    '            android:taskAffinity="org.blender.blender.diagnosa"\n'
    '            android:exported="true">\n'
    + LAUNCHER_FILTER +
    '        </activity>\n'
)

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

FORGE_OPERATOR_SOURCE = r'''/* SPDX-License-Identifier: GPL-2.0-or-later */
/** FORGE atomic, undoable local-transform operator. */
#include <cmath>
#include <cstdint>
#include <string>
#include "DNA_object_types.h"
#include "BKE_context.hh"
#include "BKE_layer.hh"
#include "BKE_lib_id.hh"
#include "DEG_depsgraph.hh"
#include "ED_object.hh"
#include "ED_screen.hh"
#include "RNA_access.hh"
#include "RNA_define.hh"
#include "WM_api.hh"
#include "WM_types.hh"
#include "object_intern.hh"

namespace blender::ed::object {
static wmOperatorStatus forge_set_transform_exec(bContext *C, wmOperator *op)
{
  Main *bmain = CTX_data_main(C);
  ViewLayer *view_layer = CTX_data_view_layer(C);
  if (bmain == nullptr || view_layer == nullptr) return OPERATOR_CANCELLED;
  const std::string object_id =
      RNA_property_string_get(op->ptr, RNA_struct_find_property(op->ptr, "object_id"));
  if (object_id.size() < 4 || object_id.compare(0, 3, "ob:") != 0) return OPERATOR_CANCELLED;
  std::uint64_t uid = 0;
  for (std::size_t i = 3; i < object_id.size(); ++i) {
    const char c = object_id[i];
    if (c < '0' || c > '9' || uid > (UINT64_MAX - std::uint64_t(c - '0')) / 10)
      return OPERATOR_CANCELLED;
    uid = uid * 10 + std::uint64_t(c - '0');
  }
  if (uid == 0) return OPERATOR_CANCELLED;
  Object *target = nullptr;
  for (Base *base : view_layer->object_bases_array()) {
    Object *object = base ? base->object : nullptr;
    if (!object) continue;
    BKE_lib_libblock_session_uid_ensure(&object->id);
    if (std::uint64_t(object->id.session_uid) == uid) { target = object; break; }
  }
  if (!target || target->id.lib) return OPERATOR_CANCELLED;
  float loc[3], rot[3], scale[3];
  RNA_property_float_get_array(op->ptr, RNA_struct_find_property(op->ptr, "location"), loc);
  RNA_property_float_get_array(op->ptr, RNA_struct_find_property(op->ptr, "rotation_euler"), rot);
  RNA_property_float_get_array(op->ptr, RNA_struct_find_property(op->ptr, "scale"), scale);
  for (int i = 0; i < 3; ++i)
    if (!std::isfinite(loc[i]) || !std::isfinite(rot[i]) || !std::isfinite(scale[i]))
      return OPERATOR_CANCELLED;

  /* FCP v0 mutates local channels only; rotation is XYZ Euler radians.
   * Parent/constraint evaluation may alter world-space appearance. */
  target->loc[0] = loc[0]; target->loc[1] = loc[1]; target->loc[2] = loc[2];
  target->rotmode = ROT_MODE_XYZ;
  target->rot[0] = rot[0]; target->rot[1] = rot[1]; target->rot[2] = rot[2];
  target->scale[0] = scale[0]; target->scale[1] = scale[1]; target->scale[2] = scale[2];
  DEG_id_tag_update(&target->id, ID_RECALC_TRANSFORM);
  WM_event_add_notifier(C, NC_OBJECT | ND_TRANSFORM, target);
  return OPERATOR_FINISHED;
}

void OBJECT_OT_forge_set_transform(wmOperatorType *ot)
{
  ot->name = "FORGE Set Object Transform";
  ot->description = "Set local object transform as one undoable transaction";
  ot->idname = "OBJECT_OT_forge_set_transform";
  ot->exec = forge_set_transform_exec;
  ot->poll = ED_operator_scene_editable;
  ot->flag = OPTYPE_REGISTER | OPTYPE_UNDO;
  ot->prop = RNA_def_string(ot->srna, "object_id", "", 129, "Object ID",
                            "FORGE session-scoped object identifier");
  const float zero[3] = {0.0f, 0.0f, 0.0f};
  RNA_def_float_array(ot->srna, "location", 3, zero, -1.0e20f, 1.0e20f,
                      "Location", "Local location", -1000.0f, 1000.0f);
  RNA_def_float_array(ot->srna, "rotation_euler", 3, zero, -1.0e20f, 1.0e20f,
                      "Rotation", "Local XYZ Euler radians", -6.2831853f, 6.2831853f);
  const float one[3] = {1.0f, 1.0f, 1.0f};
  RNA_def_float_array(ot->srna, "scale", 3, one, -1.0e20f, 1.0e20f,
                      "Scale", "Local scale", -1000.0f, 1000.0f);
}
}  // namespace blender::ed::object
'''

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
    manifest = source / "build_files/android/apk/app/src/main/AndroidManifest.xml"
    cmake = source / "source/creator/CMakeLists.txt"
    bridge_source = source / "source/creator/forge_android_bridge.cc"
    operator_source = source / "source/blender/editors/object/forge_object_transform.cc"
    queue_source = repo / "integration/native/ForgeCommandQueue.hpp"
    queue_target = source / "source/creator/ForgeCommandQueue.hpp"
    if not cpp.is_file() or not java.is_file() or not manifest.is_file() or not cmake.is_file() or not queue_source.is_file():
        raise SystemExit("Pinned Blender Android source or FORGE queue header is missing")

    object_ops = source / "source/blender/editors/object/object_ops.cc"
    object_intern = source / "source/blender/editors/object/object_intern.hh"
    object_cmake = source / "source/blender/editors/object/CMakeLists.txt"
    if not object_ops.is_file() or not object_intern.is_file() or not object_cmake.is_file():
        raise SystemExit("Pinned Blender object editor sources are missing")
    if operator_source.exists():
        if operator_source.read_text(encoding="utf-8") != FORGE_OPERATOR_SOURCE:
            raise SystemExit("Refusing to overwrite a different forge_object_transform.cc")
    else:
        operator_source.write_text(FORGE_OPERATOR_SOURCE, encoding="utf-8")
    replace_once(object_ops, '  WM_operatortype_append(OBJECT_OT_transform_apply);\n',
                 '  WM_operatortype_append(OBJECT_OT_transform_apply);\n'
                 '  WM_operatortype_append(OBJECT_OT_forge_set_transform);\n',
                 "FORGE transform operator registration")
    replace_once(object_intern, 'void OBJECT_OT_transform_apply(wmOperatorType *ot);\n',
                 'void OBJECT_OT_transform_apply(wmOperatorType *ot);\n'
                 'void OBJECT_OT_forge_set_transform(wmOperatorType *ot);\n',
                 "FORGE transform operator declaration")
    replace_once(object_cmake, '  object_transform.cc\n',
                 '  forge_object_transform.cc\n',
                 "FORGE transform editor target")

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
    # SAF is the only storage entry point; remove the upstream all-files-access flow.
    java_source = java.read_text(encoding="utf-8")
    java_source = java_source.replace("    requestAllFilesAccess();\n",
                                      "    // SAF document picker; broad storage access is not required.\n")
    method_start = java_source.find("  /* Scoped storage confines the app to its sandbox")
    if method_start >= 0:
        method_end = java_source.find("  /* Device and chip names", method_start)
        if method_end < 0:
            raise SystemExit("All-files-access method anchor changed; refusing unsafe partial removal")
        java_source = java_source[:method_start] + java_source[method_end:]
    elif "  /* Device and chip names" not in java_source:
        raise SystemExit("All-files-access method is neither present nor already removed")
    # Keep Environment imported: legacy Blender file-browser helpers still reference it.
    # This does not restore broad storage permissions; SAF remains the only new import path.
    java_source = java_source.replace("import android.provider.Settings;\n", "")
    java.write_text(java_source, encoding="utf-8")

    manifest_source = manifest.read_text(encoding="utf-8")
    for permission in (
        '    <uses-permission android:name="android.permission.WRITE_EXTERNAL_STORAGE" />\n',
        '    <uses-permission android:name="android.permission.READ_EXTERNAL_STORAGE" />\n',
        '    <!-- Blender reads and writes .blend files and their assets by path, so it needs\n         access to shared storage rather than the scoped, app-private sandbox. -->\n    <uses-permission android:name="android.permission.MANAGE_EXTERNAL_STORAGE" />\n',
    ):
        manifest_source = manifest_source.replace(permission, "")
    if "MANAGE_EXTERNAL_STORAGE" in manifest_source:
        raise SystemExit("MANAGE_EXTERNAL_STORAGE remains in the Blender manifest")
    manifest.write_text(manifest_source, encoding="utf-8")
    # A second launcher icon; Blender keeps its own.
    replace_once(manifest, '    </application>\n', DIAGNOSA_ACTIVITY, "diagnostic activity")
    replace_once(java, '  private native void nativeOpenMainFile(String path);\n',
                 '  private native int nativeRequestSceneSnapshot();\n'
                 '  private native int nativeSelectObject(String objectId);\n  private native int nativeSetObjectTransform(String objectId, float[] location, float[] rotationEuler, float[] scale);\n'
                 '  private native int nativeUndo();\n  private native int nativeRedo();\n  private native int nativeSaveMainFile(String path);\n  private native String nativePollSceneSnapshot();\n',
                 "Java native declarations")
    replace_once(java, '  private String logPath = null;\n', JAVA_FIELDS,
                 "Java diagnostic fields")
    replace_once(java, JAVA_START,
                 '    addContentView(inputView, new ViewGroup.LayoutParams(1, 1));\n'
                 '    forgeInstallOverlay();\n'
                 '    forgeHandler.postDelayed(forgeRequestSnapshot, 1500);\n',
                 "Java startup overlay", replace=True)
    replace_once(java, '  /** Invisible view whose InputConnection captures IME text. */\n',
                 JAVA_DESTROY, "Java lifecycle cleanup")
    startup_anchor = "    /* Runtime files must exist before native Blender init reads them. */\n"
    replace_once(java, startup_anchor, "    forgeExportCrashReport();\n",
                 "Java crash report call")
    replace_once(java, '  /** Invisible view whose InputConnection captures IME text. */\n',
                 JAVA_CRASH_REPORT, "Java crash report")
    replace_once(java, '  /** Invisible view whose InputConnection captures IME text. */\n',
                 JAVA_DIAGNOSA, "Java diagnostic screen")

    # Verify the bridge is compiled into creator, not layered into GHOST.
    cpp_text = cpp.read_text(encoding="utf-8")
    java_text = java.read_text(encoding="utf-8")
    manifest_text = manifest.read_text(encoding="utf-8")
    bridge_check = bridge_source.read_text(encoding="utf-8")
    cmake_text = cmake.read_text(encoding="utf-8")
    object_sources = object_cmake.read_text(encoding="utf-8")
    if object_sources.count("  object_transform.cc\n") != 1 or object_sources.count("  forge_object_transform.cc\n") != 1:
        raise SystemExit("FORGE object editor CMake sources must contain each transform source exactly once")
    checks = [
        (cpp_text, "blender::FORGE_android_bridge_ensure(g_context);", 1),
        (cpp_text, "blender::FORGE_android_bridge_drain(g_context);", 1),
        (cpp_text, "blender::FORGE_android_bridge_shutdown();", 2),
        (bridge_check, "Java_org_blender_blender_BlenderActivity_nativeRequestSceneSnapshot", 1),
        (bridge_check, "Java_org_blender_blender_BlenderActivity_nativePollSceneSnapshot", 1),
        (bridge_check, "forge_set_object_transform", 2),
        (bridge_check, "WM_operator_name_call", 3),
        (operator_source.read_text(encoding="utf-8"), "OPTYPE_REGISTER | OPTYPE_UNDO", 1),
        (object_ops.read_text(encoding="utf-8"), "WM_operatortype_append(OBJECT_OT_forge_set_transform);", 1),
        (object_cmake.read_text(encoding="utf-8"), "  forge_object_transform.cc", 1),
        (bridge_check, "Java_org_blender_blender_BlenderActivity_nativeSetObjectTransform", 1),
        (bridge_check, "Java_org_blender_blender_BlenderActivity_nativeUndo", 1),
        (bridge_check, "Java_org_blender_blender_BlenderActivity_nativeRedo", 1),
        (bridge_check, "ED_OT_undo", 1),
        (bridge_check, "ED_OT_redo", 1),
        (bridge_check, "snapshotRefreshed", 1),
        (bridge_check, "WM_OT_save_as_mainfile", 2),
        (bridge_check, "forge_is_safe_project_path", 3),
        (bridge_check, "forge_jstring_to_utf8", 2),
        (bridge_check, "Java_org_blender_blender_BlenderActivity_nativeSaveMainFile", 1),
        (cmake_text, "    forge_android_bridge.cc", 1),
        (java_text, "nativeRequestSceneSnapshot();", 3),
        (java_text, "nativePollSceneSnapshot();", 2),
        (java_text, "nativeSaveMainFile(String path)", 1),
        (java_text, "forgeInstallOverlay();", 1),
        (java_text, "new Intent(Intent.ACTION_OPEN_DOCUMENT);", 1),
        (java_text, "new Intent(Intent.ACTION_OPEN_DOCUMENT_TREE);", 2),
        (java_text, "buildChildDocumentsUriUsingTree", 1),
        (java_text, "FORGE_MAX_TREE_ENTRIES = 10000", 1),
        (java_text, "FORGE_MAX_TREE_DEPTH = 16", 1),
        (java_text, "FORGE_MAX_FILE_BYTES", 6),
        (java_text, "FORGE_MAX_PROJECT_BYTES", 4),
        (java_text, "takePersistableUriPermission", 2),
        (java_text, "forgeImportBlendUri", 2),
        (java_text, "linked assets are not bundled", 1),
        (java_text, "forgeFileExecutor.shutdownNow();", 1),
        (java_text, "requestAllFilesAccess", 0),
        (java_text, "import android.os.Environment;", 1),
        (manifest_text, "MANAGE_EXTERNAL_STORAGE", 0),
        (manifest_text, "READ_EXTERNAL_STORAGE", 0),
        (manifest_text, "WRITE_EXTERNAL_STORAGE", 0),
        (java_text, "forgeHandler.postDelayed(forgeRequestSnapshot, 1500);", 1),
    ]
    for content, needle, expected in checks:
        if content.count(needle) != expected:
            raise SystemExit(f"Post-patch verification failed for {needle!r}")
    print("Applied/verified FORGE bridge and undoable transform operator patch.")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
