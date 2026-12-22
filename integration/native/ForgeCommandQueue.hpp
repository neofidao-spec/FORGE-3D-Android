#pragma once

#include <cstddef>
#include <cstdint>
#include <deque>
#include <functional>
#include <mutex>
#include <string>
#include <thread>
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
 * The caller must translate each Command into the corresponding Blender
 * operator/data API inside the drain callback and return a terminal result
 * through a separate result channel.
 */
class CommandQueue final {
 public:
  explicit CommandQueue(std::size_t capacity = 128)
      : owner_thread_(std::this_thread::get_id()),
        capacity_(capacity == 0 ? 1 : capacity) {}

  CommandQueue(const CommandQueue &) = delete;
  CommandQueue &operator=(const CommandQueue &) = delete;

  EnqueueStatus enqueue(Request request)
  {
    if (request.request_id.empty() || request.sequence == 0) {
      return EnqueueStatus::InvalidRequest;
    }

    std::lock_guard<std::mutex> lock(mutex_);
    if (shutting_down_) {
      return EnqueueStatus::ShuttingDown;
    }
    if (queue_.size() >= capacity_) {
      return EnqueueStatus::QueueFull;
    }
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
      std::forward<Handler>(handler)(std::move(request));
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

 private:
  const std::thread::id owner_thread_;
  const std::size_t capacity_;
  mutable std::mutex mutex_;
  std::deque<Request> queue_;
  bool shutting_down_ = false;
};

}  // namespace forge::bridge
