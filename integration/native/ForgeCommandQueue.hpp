#pragma once

#include <cstddef>
#include <cstdint>
#include <cmath>
#include <deque>
#include <limits>
#include <mutex>
#include <string>
#include <string_view>
#include <thread>
#include <type_traits>
#include <unordered_set>
#include <utility>
#include <variant>

namespace forge::bridge {

struct Vector3 {
  double x = 0.0;
  double y = 0.0;
  double z = 0.0;
};

struct RequestSceneSnapshot {};
struct SelectObject {
  std::string object_id;
};
struct SetObjectTransform {
  std::string object_id;
  Vector3 location;
  Vector3 rotation_euler;
  Vector3 scale;
};
struct Undo {};
struct Redo {};
struct SaveProject {
  std::string document_token;
};
struct OpenProject {
  std::string document_token;
};

using Command = std::variant<RequestSceneSnapshot,
                             SelectObject,
                             SetObjectTransform,
                             Undo,
                             Redo,
                             SaveProject,
                             OpenProject>;

struct Request {
  std::string request_id;
  std::uint64_t sequence = 0;
  Command command;
};

enum class EnqueueStatus {
  Accepted,
  QueueFull,
  ShuttingDown,
  InvalidRequest,
  DuplicateRequestId,
  NonIncreasingSequence,
};

enum class DrainStatus {
  Drained,
  WrongThread,
  ShuttingDown,
};

/**
 * Bounded cross-thread command queue.
 *
 * Construct this object on Blender's owning thread. Android/JNI producers may
 * enqueue validated commands from other threads. Only the owner thread may
 * drain and execute them. The queue does not call Blender APIs itself.
 *
 * Request IDs are deduplicated within a bounded recent-ID window and accepted
 * sequence numbers must be strictly increasing in enqueue order. The JNI/session
 * layer must serialize producers so concurrent requests arrive in sequence order.
 * The monotonic sequence watermark rejects replayed old requests even after an
 * ID ages out of the bounded deduplication window.
 *
 * The caller must translate each Command into the corresponding Blender
 * operator/data API inside the drain callback and return a terminal result
 * through a separate result channel.
 */
inline bool is_valid_request_id(const std::string_view id)
{
  if (id.size() != 36) {
    return false;
  }
  for (std::size_t i = 0; i < id.size(); ++i) {
    if (i == 8 || i == 13 || i == 18 || i == 23) {
      if (id[i] != '-') {
        return false;
      }
      continue;
    }
    const char c = id[i];
    const bool hex = (c >= '0' && c <= '9') || (c >= 'a' && c <= 'f') ||
                     (c >= 'A' && c <= 'F');
    if (!hex) {
      return false;
    }
  }
  const char version = id[14];
  const char variant = id[19];
  const bool valid_version = version >= '1' && version <= '8';
  const bool valid_variant = variant == '8' || variant == '9' || variant == 'a' ||
                             variant == 'b' || variant == 'A' || variant == 'B';
  return valid_version && valid_variant;
}

inline bool is_valid_vector3(const Vector3 &v)
{
  const double max_float = static_cast<double>(std::numeric_limits<float>::max());
  return std::isfinite(v.x) && std::isfinite(v.y) && std::isfinite(v.z) &&
         std::abs(v.x) <= max_float && std::abs(v.y) <= max_float &&
         std::abs(v.z) <= max_float;
}

inline bool is_valid_command(const Command &command)
{
  return std::visit(
      [](const auto &value) {
        using T = std::decay_t<decltype(value)>;
        if constexpr (std::is_same_v<T, SelectObject>) {
          return !value.object_id.empty() && value.object_id.size() <= 128;
        }
        else if constexpr (std::is_same_v<T, SetObjectTransform>) {
          return !value.object_id.empty() && value.object_id.size() <= 128 &&
                 is_valid_vector3(value.location) && is_valid_vector3(value.rotation_euler) &&
                 is_valid_vector3(value.scale);
        }
        else if constexpr (std::is_same_v<T, SaveProject> ||
                           std::is_same_v<T, OpenProject>) {
          return !value.document_token.empty() && value.document_token.size() <= 2048;
        }
        else {
          return true;
        }
      },
      command);
}

class CommandQueue final {
 public:
  explicit CommandQueue(std::size_t capacity = 128, std::size_t recent_id_limit = 4096)
      : owner_thread_(std::this_thread::get_id()),
        capacity_(capacity == 0 ? 1 : capacity),
        recent_id_limit_(recent_id_limit == 0 ? 1 : recent_id_limit)
  {
    const std::size_t initial_buckets =
        recent_id_limit_ < 4096 ? recent_id_limit_ : 4096;
    seen_request_ids_.reserve(initial_buckets);
  }

  CommandQueue(const CommandQueue &) = delete;
  CommandQueue &operator=(const CommandQueue &) = delete;

  EnqueueStatus enqueue(Request request)
  {
    if (!is_valid_request_id(request.request_id) || request.sequence == 0 ||
        !is_valid_command(request.command)) {
      return EnqueueStatus::InvalidRequest;
    }

    std::lock_guard<std::mutex> lock(mutex_);
    if (shutting_down_) {
      return EnqueueStatus::ShuttingDown;
    }
    if (seen_request_ids_.find(request.request_id) != seen_request_ids_.end()) {
      return EnqueueStatus::DuplicateRequestId;
    }
    if (request.sequence <= last_sequence_) {
      return EnqueueStatus::NonIncreasingSequence;
    }
    if (queue_.size() >= capacity_) {
      return EnqueueStatus::QueueFull;
    }

    // Record identity/sequence only after all rejectable capacity checks pass.
    // std::deque keeps element addresses stable across push_back/pop_front, so
    // seen_request_ids_ can safely index recent_request_ids_ without duplicating strings.
    recent_request_ids_.push_back(request.request_id);
    try {
      seen_request_ids_.insert(recent_request_ids_.back());
    }
    catch (...) {
      recent_request_ids_.pop_back();
      throw;
    }
    if (recent_request_ids_.size() > recent_id_limit_) {
      seen_request_ids_.erase(recent_request_ids_.front());
      recent_request_ids_.pop_front();
    }
    last_sequence_ = request.sequence;
    queue_.push_back(std::move(request));
    return EnqueueStatus::Accepted;
  }

  template<typename Handler>
  DrainStatus drain(const std::size_t max_commands, Handler &&handler)
  {
    if (std::this_thread::get_id() != owner_thread_) {
      return DrainStatus::WrongThread;
    }

    std::size_t drained = 0;
    while (drained < max_commands) {
      Request request;
      {
        std::lock_guard<std::mutex> lock(mutex_);
        if (queue_.empty()) {
          return shutting_down_ ? DrainStatus::ShuttingDown : DrainStatus::Drained;
        }
        request = std::move(queue_.front());
        queue_.pop_front();
      }

      // Handler runs without the queue mutex held and on the owner thread.
      // It must convert exceptions into a terminal INTERNAL_ERROR result.
      handler(std::move(request));
      ++drained;
    }
    return DrainStatus::Drained;
  }

  /** Stop accepting work. Existing queued requests remain available to drain. */
  void begin_shutdown()
  {
    std::lock_guard<std::mutex> lock(mutex_);
    shutting_down_ = true;
  }

  /** Only call after the owner has resolved/cancelled outstanding requests. */
  std::size_t cancel_pending()
  {
    if (std::this_thread::get_id() != owner_thread_) {
      return 0;
    }
    std::lock_guard<std::mutex> lock(mutex_);
    const std::size_t cancelled = queue_.size();
    queue_.clear();
    return cancelled;
  }

  std::size_t size() const
  {
    std::lock_guard<std::mutex> lock(mutex_);
    return queue_.size();
  }

  std::size_t capacity() const { return capacity_; }
  std::size_t recent_id_limit() const { return recent_id_limit_; }

 private:
  const std::thread::id owner_thread_;
  const std::size_t capacity_;
  const std::size_t recent_id_limit_;
  mutable std::mutex mutex_;
  std::deque<Request> queue_;
  std::deque<std::string> recent_request_ids_;
  std::unordered_set<std::string_view> seen_request_ids_;
  std::uint64_t last_sequence_ = 0;
  bool shutting_down_ = false;
};

}  // namespace forge::bridge
