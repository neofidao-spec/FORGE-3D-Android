#include "ForgeCommandQueue.hpp"

#include <cassert>
#include <limits>
#include <string>
#include <thread>

static std::string id(const unsigned value)
{
  const std::string suffix = std::to_string(value);
  return "00000000-0000-4000-8000-" + std::string(12 - suffix.size(), '0') + suffix;
}

int main()
{
  using namespace forge::bridge;
  CommandQueue queue(2);

  assert(queue.enqueue(Request{id(1), 1, RequestSceneSnapshot{}}) ==
         EnqueueStatus::Accepted);
  assert(queue.enqueue(Request{id(2), 2, Undo{}}) == EnqueueStatus::Accepted);

  // Identity and ordering violations must be rejected without changing state.
  assert(queue.enqueue(Request{id(1), 3, Redo{}}) ==
         EnqueueStatus::DuplicateRequestId);
  assert(queue.enqueue(Request{id(3), 2, Redo{}}) ==
         EnqueueStatus::NonIncreasingSequence);
  assert(queue.enqueue(Request{id(3), 3, Redo{}}) == EnqueueStatus::QueueFull);
  assert(queue.size() == 2);

  // Invalid requests must not consume the next valid sequence.
  assert(queue.enqueue(Request{"", 3, Redo{}}) == EnqueueStatus::InvalidRequest);
  assert(queue.enqueue(Request{"not-a-uuid", 3, Redo{}}) ==
         EnqueueStatus::InvalidRequest);
  assert(queue.enqueue(Request{id(90), 3, SelectObject{""}}) ==
         EnqueueStatus::InvalidRequest);
  assert(queue.enqueue(Request{id(91),
                               3,
                               SetObjectTransform{"cube",
                                                  Vector3{std::numeric_limits<double>::infinity(),
                                                          0.0,
                                                          0.0},
                                                  Vector3{},
                                                  Vector3{1.0, 1.0, 1.0}}}) ==
         EnqueueStatus::InvalidRequest);
  assert(queue.enqueue(Request{id(92),
                               3,
                               SetObjectTransform{"cube",
                                                  Vector3{0.0, 0.0, 0.0},
                                                  Vector3{},
                                                  Vector3{static_cast<double>(
                                                              std::numeric_limits<float>::max()) *
                                                          2.0,
                                                          1.0,
                                                          1.0}}}) ==
         EnqueueStatus::InvalidRequest);
  assert(queue.enqueue(Request{id(93), 3, SaveProject{""}}) ==
         EnqueueStatus::InvalidRequest);

  DrainStatus worker_status = DrainStatus::Drained;
  std::thread worker([&] {
    worker_status = queue.drain(1, [](Request) {});
  });
  worker.join();
  assert(worker_status == DrainStatus::WrongThread);

  std::size_t handled = 0;
  assert(queue.drain(1, [&](Request) { ++handled; }) == DrainStatus::Drained);
  assert(handled == 1);
  assert(queue.size() == 1);

  // Sequence 3 is now available because the rejected full-queue request
  // did not advance the accepted sequence watermark.
  assert(queue.enqueue(Request{id(3), 3, Redo{}}) == EnqueueStatus::Accepted);
  assert(queue.size() == 2);

  queue.begin_shutdown();
  assert(queue.enqueue(Request{id(4), 4, Redo{}}) == EnqueueStatus::ShuttingDown);

  assert(queue.drain(8, [&](Request) { ++handled; }) == DrainStatus::ShuttingDown);
  assert(handled == 3);
  assert(queue.size() == 0);
  assert(queue.cancel_pending() == 0);

  // Deduplication storage is bounded while the monotonic sequence watermark
  // still prevents stale sequence replay.
  CommandQueue bounded_ids(2, 2);
  assert(bounded_ids.recent_id_limit() == 2);
  assert(bounded_ids.enqueue(Request{id(10), 1, Undo{}}) == EnqueueStatus::Accepted);
  assert(bounded_ids.drain(1, [](Request) {}) == DrainStatus::Drained);
  assert(bounded_ids.enqueue(Request{id(11), 2, Undo{}}) == EnqueueStatus::Accepted);
  assert(bounded_ids.drain(1, [](Request) {}) == DrainStatus::Drained);
  assert(bounded_ids.enqueue(Request{id(12), 3, Undo{}}) == EnqueueStatus::Accepted);
  assert(bounded_ids.drain(1, [](Request) {}) == DrainStatus::Drained);
  assert(bounded_ids.enqueue(Request{id(12), 4, Undo{}}) ==
         EnqueueStatus::DuplicateRequestId);
  assert(bounded_ids.enqueue(Request{id(10), 4, Undo{}}) == EnqueueStatus::Accepted);
  assert(bounded_ids.enqueue(Request{id(13), 3, Undo{}}) ==
         EnqueueStatus::NonIncreasingSequence);

  // Rotate well past recent_id_limit across multiple std::deque chunks to
  // exercise string_view lifetime safety under ASan/UBSan.
  CommandQueue rotating(4, 16);
  for (unsigned seq = 1; seq <= 256; ++seq) {
    assert(rotating.enqueue(Request{id(1000 + seq), seq, RequestSceneSnapshot{}}) ==
           EnqueueStatus::Accepted);
    if (seq > 1) {
      assert(rotating.enqueue(Request{id(1000 + seq), seq + 1, Undo{}}) ==
             EnqueueStatus::DuplicateRequestId);
    }
    assert(rotating.drain(1, [](Request) {}) == DrainStatus::Drained);
  }
  assert(rotating.enqueue(Request{id(1001), 257, Undo{}}) == EnqueueStatus::Accepted);
  return 0;
}
