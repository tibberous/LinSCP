#include "linscp/Queue.h"

#include <cassert>
#include <iostream>

using namespace linscp;

static int listUpdates = 0;
static int itemUpdates = 0;
static int queueEvents = 0;

void OnList(TTerminalQueue *) { ++listUpdates; }
void OnItem(TTerminalQueue *, TQueueItem *) { ++itemUpdates; }
void OnEvent(TTerminalQueue *, TQueueEvent) { ++queueEvents; }

int main() {
  TTerminal terminal;
  TTerminalQueue queue(&terminal, nullptr);
  queue.OnListUpdate = OnList;
  queue.OnQueueItemUpdate = OnItem;
  queue.OnEvent = OnEvent;
  queue.SetTransfersLimit(1);

  auto *item = new TMockQueueItem(L"upload.txt", L"/tmp");
  queue.AddItem(item);
  assert(queue.ItemCount() == 1);
  assert(!queue.IsEmpty());
  assert(listUpdates >= 1);

  unsigned long cps = 0;
  assert(queue.ItemSetCPSLimit(item, 4096));
  assert(queue.ItemGetCPSLimit(item, cps));
  assert(cps == 4096);

  TQueueItemProxy proxy(*item);
  assert(proxy.Info.Source == L"upload.txt");
  assert(proxy.CPSLimit == 4096);

  TQueueFileList files;
  assert(item->UpdateFileList(&files));
  assert(files.Count() == 1);
  assert(files.Contains(L"UPLOAD.TXT"));

  assert(queue.ItemPause(item, true));
  assert(item->Status() == TQueueItem::qsPaused);
  assert(queue.ItemPause(item, false));
  assert(item->Status() == TQueueItem::qsPending);

  assert(queue.ItemExecuteNow(item));
  assert(item->Status() == TQueueItem::qsDone);
  assert(item->Complete());
  assert(!terminal.LogMessages().empty());
  assert(itemUpdates >= 2);

  auto status = queue.CreateStatus();
  assert(status->Total == 1);
  queue.Idle();
  assert(queue.ItemDelete(item));
  assert(queue.IsEmpty());
  queue.Idle();
  assert(queueEvents >= 1);

  std::cout << "LinSCP Queue port smoke test passed\n";
  return 0;
}
