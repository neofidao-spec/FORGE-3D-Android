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
  return 0;
}
