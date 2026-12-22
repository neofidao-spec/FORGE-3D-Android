#include "ForgeCommandQueue.hpp"

#include <cassert>
#include <thread>

int main()
{
  using namespace forge::bridge;
  CommandQueue queue(2);

  assert(queue.enqueue(Request{"r1", 1, RequestSceneSnapshot{}}) ==
         EnqueueStatus::Accepted);
  assert(queue.enqueue(Request{"r2", 2, Undo{}}) == EnqueueStatus::Accepted);

  // Identity and ordering violations must be rejected without changing state.
  assert(queue.enqueue(Request{"r1", 3, Redo{}}) ==
         EnqueueStatus::DuplicateRequestId);
  assert(queue.enqueue(Request{"r3", 2, Redo{}}) ==
         EnqueueStatus::NonIncreasingSequence);
  assert(queue.enqueue(Request{"r3", 3, Redo{}}) == EnqueueStatus::QueueFull);
  assert(queue.size() == 2);

  // Invalid requests must not consume the next valid sequence.
  assert(queue.enqueue(Request{"", 3, Redo{}}) == EnqueueStatus::InvalidRequest);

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
  assert(queue.enqueue(Request{"r3", 3, Redo{}}) == EnqueueStatus::Accepted);
  assert(queue.size() == 2);

  queue.begin_shutdown();
  assert(queue.enqueue(Request{"r4", 4, Redo{}}) == EnqueueStatus::ShuttingDown);

  assert(queue.drain(8, [&](Request) { ++handled; }) == DrainStatus::ShuttingDown);
  assert(handled == 3);
  assert(queue.size() == 0);
  assert(queue.cancel_pending() == 0);

  // Deduplication storage is bounded while the monotonic sequence watermark
  // still prevents stale sequence replay.
  CommandQueue bounded_ids(2, 2);
  assert(bounded_ids.recent_id_limit() == 2);
  assert(bounded_ids.enqueue(Request{"old", 1, Undo{}}) == EnqueueStatus::Accepted);
  assert(bounded_ids.drain(1, [](Request) {}) == DrainStatus::Drained);
  assert(bounded_ids.enqueue(Request{"middle", 2, Undo{}}) == EnqueueStatus::Accepted);
  assert(bounded_ids.drain(1, [](Request) {}) == DrainStatus::Drained);
  assert(bounded_ids.enqueue(Request{"new", 3, Undo{}}) == EnqueueStatus::Accepted);
  assert(bounded_ids.drain(1, [](Request) {}) == DrainStatus::Drained);
  assert(bounded_ids.enqueue(Request{"new", 4, Undo{}}) ==
         EnqueueStatus::DuplicateRequestId);
  assert(bounded_ids.enqueue(Request{"old", 4, Undo{}}) == EnqueueStatus::Accepted);
  assert(bounded_ids.enqueue(Request{"replay", 3, Undo{}}) ==
         EnqueueStatus::NonIncreasingSequence);
  return 0;
}
