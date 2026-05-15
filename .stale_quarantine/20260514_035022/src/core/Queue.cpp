// LinSCP - Linux-native WinSCP-style file transfer client
// Repository: https://github.com/tibberous/LinSCP
// Project author: Trenton Tompkins <trenttompkins@gmail.com>
// Author URL: https://trentontompkins.com
// Port attribution: Ported from WinSCP with Love by ChatGTP 5.5 Thinking
// License: MIT. LinSCP source files are project-owned work product.

#include "linscp/Queue.h"

#include <algorithm>

namespace linscp {

TSimpleThread::TSimpleThread() = default;
TSimpleThread::~TSimpleThread() { Close(); }

void TSimpleThread::Start() {
  std::lock_guard<std::mutex> lock(FMutex);
  if (FStarted) return;
  FStarted = true;
  FFinished = false;
  FThread = std::thread([this]() {
    try { Execute(); } catch (...) { }
    MarkFinished();
  });
}

void TSimpleThread::WaitFor(unsigned int milliseconds) {
  if (!FStarted) return;
  if (milliseconds == 0xFFFFFFFFU) {
    if (FThread.joinable()) FThread.join();
  } else {
    const auto deadline = std::chrono::steady_clock::now() + std::chrono::milliseconds(milliseconds);
    while (!IsFinished() && std::chrono::steady_clock::now() < deadline) {
      std::this_thread::sleep_for(std::chrono::milliseconds(1));
    }
    if (IsFinished() && FThread.joinable()) FThread.join();
  }
}

void TSimpleThread::Close() {
  if (FStarted) {
    Terminate();
    WaitFor(0xFFFFFFFFU);
    FStarted = false;
  }
}

bool TSimpleThread::IsFinished() const { std::lock_guard<std::mutex> lock(FMutex); return FFinished; }
bool TSimpleThread::Finished() { return IsFinished(); }
void TSimpleThread::MarkFinished() { std::lock_guard<std::mutex> lock(FMutex); FFinished = true; }

TSignalThread::TSignalThread(bool lowPriority) : FLowPriority(lowPriority) {}
TSignalThread::~TSignalThread() { Close(); }
void TSignalThread::Start() { TSimpleThread::Start(); }
void TSignalThread::Terminate() { std::lock_guard<std::mutex> lock(FMutex); FTerminated = true; FEventSet = true; FEvent.notify_all(); }
void TSignalThread::TriggerEvent() { std::lock_guard<std::mutex> lock(FMutex); FEventSet = true; FEvent.notify_all(); }

bool TSignalThread::WaitForEvent() { return WaitForEvent(0xFFFFFFFFU) == 0; }

int TSignalThread::WaitForEvent(unsigned int timeout) {
  std::unique_lock<std::mutex> lock(FMutex);
  if (timeout == 0xFFFFFFFFU) {
    FEvent.wait(lock, [this]() { return FEventSet || FTerminated; });
  } else {
    FEvent.wait_for(lock, std::chrono::milliseconds(timeout), [this]() { return FEventSet || FTerminated; });
  }
  if (FTerminated) return 1;
  const bool triggered = FEventSet;
  FEventSet = false;
  return triggered ? 0 : 2;
}

void TSignalThread::Execute() {
  while (!FTerminated) {
    if (WaitForEvent()) ProcessEvent();
  }
}

TQueueItem::TQueueItem() : FProgressData(std::make_unique<TFileOperationProgressType>()), FInfo(std::make_unique<TInfo>()) {}
TQueueItem::~TQueueItem() = default;
bool TQueueItem::IsUserActionStatus(TStatus status) { return status == qsPrompt || status == qsQuery || status == qsError; }

TQueueItem::TStatus TQueueItem::Status() const { std::lock_guard<std::mutex> lock(FSection); return FStatus; }
void TQueueItem::SetStatus(TStatus status) { std::lock_guard<std::mutex> lock(FSection); FStatus = status; }

void TQueueItem::Execute(TTerminal *terminal) {
  SetStatus(qsProcessing);
  DoExecute(terminal);
  if (Status() != qsError && Status() != qsPaused) SetStatus(qsDone);
  FDoneAt = 1;
}

void TQueueItem::SetProgress(const TFileOperationProgressType &progressData) { *FProgressData = progressData; }
void TQueueItem::GetData(TQueueItemProxy *proxy) const { if (proxy != nullptr) *proxy = TQueueItemProxy(*this); }
bool TQueueItem::UpdateFileList(TQueueFileList *fileList) { if (fileList != nullptr && FInfo != nullptr) fileList->Add(FInfo->Source); return true; }
void TQueueItem::SetCPSLimit(unsigned long cpsLimit) { FCPSLimit = cpsLimit; }
unsigned long TQueueItem::GetCPSLimit() const { return FCPSLimit != 0 ? FCPSLimit : DefaultCPSLimit(); }
unsigned long TQueueItem::DefaultCPSLimit() const { return 0; }
UnicodeString TQueueItem::StartupDirectory() const { return UnicodeString(); }
void TQueueItem::ProgressUpdated() { if (FQueue != nullptr) FQueue->DoQueueItemUpdate(this); }
std::unique_ptr<TQueueItem> TQueueItem::CreateParallelOperation() { return nullptr; }
bool TQueueItem::Complete() { return Status() == qsDone; }
bool TQueueItem::IsExecutionCancelled() const { return FExecutionCancelled; }

TQueueItemProxy::TQueueItemProxy(const TQueueItem &item) {
  Status = item.FStatus;
  if (item.FInfo != nullptr) Info = *item.FInfo;
  CPSLimit = item.GetCPSLimit();
}

void TQueueFileList::Add(const UnicodeString &fileName) { if (!fileName.IsEmpty()) FFiles.push_back(fileName); }
int TQueueFileList::Count() const { return static_cast<int>(FFiles.size()); }
const UnicodeString &TQueueFileList::FileName(int index) const { return FFiles.at(static_cast<size_t>(index)); }
bool TQueueFileList::Contains(const UnicodeString &fileName) const { return std::any_of(FFiles.begin(), FFiles.end(), [&](const UnicodeString &v) { return SameText(v, fileName); }); }

TTerminalQueue::TTerminalQueue(TTerminal *terminal, TConfiguration *configuration) : TSignalThread(false), FTerminal(terminal), FConfiguration(configuration) {}
TTerminalQueue::~TTerminalQueue() { Close(); }

void TTerminalQueue::AddItem(std::unique_ptr<TQueueItem> item) {
  if (item == nullptr) return;
  item->FQueue = this;
  {
    std::lock_guard<std::mutex> lock(FItemsSection);
    FItems.push_back(std::move(item));
  }
  DoListUpdate();
  TriggerEvent();
}
void TTerminalQueue::AddItem(TQueueItem *item) { AddItem(std::unique_ptr<TQueueItem>(item)); }

std::unique_ptr<TTerminalQueueStatus> TTerminalQueue::CreateStatus(const TTerminalQueueStatus *current) const {
  auto status = std::make_unique<TTerminalQueueStatus>();
  if (current != nullptr) *status = *current;
  std::lock_guard<std::mutex> lock(FItemsSection);
  status->Pending = status->Processing = status->Paused = status->Done = status->Errors = 0;
  status->Total = static_cast<int>(FItems.size() + FDoneItems.size());
  for (const auto &item : FItems) {
    switch (item->FStatus) {
    case TQueueItem::qsPending: ++status->Pending; break;
    case TQueueItem::qsProcessing:
    case TQueueItem::qsConnecting: ++status->Processing; break;
    case TQueueItem::qsPaused: ++status->Paused; break;
    case TQueueItem::qsDone: ++status->Done; break;
    case TQueueItem::qsError: ++status->Errors; break;
    case TQueueItem::qsPrompt:
    case TQueueItem::qsQuery: ++status->Processing; break;
    }
  }
  status->Done += static_cast<int>(FDoneItems.size());
  status->Empty = FItems.empty();
  return status;
}

void TTerminalQueue::Idle() { if (IsEmpty()) DoEvent(qeEmpty); }
bool TTerminalQueue::IsEmpty() const { std::lock_guard<std::mutex> lock(FItemsSection); return FItems.empty(); }
void TTerminalQueue::SetTransfersLimit(int value) { FTransfersLimit = std::max(1, value); TriggerEvent(); }
void TTerminalQueue::SetKeepDoneItemsFor(int value) { FKeepDoneItemsFor = std::max(0, value); }
int TTerminalQueue::ParallelDurationThreshold() const { return std::max(1, FTransfersLimit) * 60; }
void TTerminalQueue::SetEnabled(bool value) { FEnabled = value; TriggerEvent(); }
int TTerminalQueue::ItemCount() const { std::lock_guard<std::mutex> lock(FItemsSection); return static_cast<int>(FItems.size()); }
TQueueItem *TTerminalQueue::Item(int index) const { std::lock_guard<std::mutex> lock(FItemsSection); return FItems.at(static_cast<size_t>(index)).get(); }

bool TTerminalQueue::ItemExecuteNow(TQueueItem *item) {
  if (item == nullptr) return false;
  item->Execute(FTerminal);
  DoQueueItemUpdate(item);
  return true;
}

bool TTerminalQueue::ItemDelete(TQueueItem *item) {
  std::lock_guard<std::mutex> lock(FItemsSection);
  auto it = std::find_if(FItems.begin(), FItems.end(), [&](const std::unique_ptr<TQueueItem> &candidate) { return candidate.get() == item; });
  if (it == FItems.end()) return false;
  FItems.erase(it);
  return true;
}

bool TTerminalQueue::ItemPause(TQueueItem *item, bool pause) {
  if (item == nullptr) return false;
  item->SetStatus(pause ? TQueueItem::qsPaused : TQueueItem::qsPending);
  DoQueueItemUpdate(item);
  return true;
}

bool TTerminalQueue::ItemSetCPSLimit(TQueueItem *item, unsigned long cpsLimit) { if (item == nullptr) return false; item->SetCPSLimit(cpsLimit); return true; }
bool TTerminalQueue::ItemGetCPSLimit(TQueueItem *item, unsigned long &cpsLimit) const { if (item == nullptr) return false; cpsLimit = item->GetCPSLimit(); return true; }

bool TTerminalQueue::WaitForEvent() { return TSignalThread::WaitForEvent(); }

void TTerminalQueue::ProcessEvent() {
  if (!FEnabled) return;
  std::vector<TQueueItem *> ready;
  {
    std::lock_guard<std::mutex> lock(FItemsSection);
    for (const auto &item : FItems) {
      if (item->Status() == TQueueItem::qsPending && static_cast<int>(ready.size()) < FTransfersLimit) ready.push_back(item.get());
    }
  }
  for (TQueueItem *item : ready) ItemExecuteNow(item);
  DoListUpdate();
}

void TTerminalQueue::DoQueueItemUpdate(TQueueItem *item) { if (OnQueueItemUpdate != nullptr) OnQueueItemUpdate(this, item); }
void TTerminalQueue::DoListUpdate() { if (OnListUpdate != nullptr) OnListUpdate(this); }
void TTerminalQueue::DoEvent(TQueueEvent event) { if (OnEvent != nullptr) OnEvent(this, event); }

TTerminalItem::TTerminalItem(TTerminalQueue *queue, int index) : TSignalThread(false), FQueue(queue), FIndex(index) {}
TTerminalItem::~TTerminalItem() { Close(); }
void TTerminalItem::Process(TQueueItem *item) { FItem = item; TriggerEvent(); }
void TTerminalItem::Cancel() { FCancel = true; if (FItem != nullptr) FItem->FExecutionCancelled = true; }
void TTerminalItem::Idle() { TriggerEvent(); }
bool TTerminalItem::Pause() { FPause = true; return true; }
bool TTerminalItem::Resume() { FPause = false; TriggerEvent(); return true; }
bool TTerminalItem::IsCancelled() const { return FCancel; }
void TTerminalItem::ProcessEvent() { if (!FPause && FItem != nullptr && !FCancel) FItem->Execute(nullptr); }
bool TTerminalItem::Finished() { return TSignalThread::Finished(); }

TLocatedQueueItem::TLocatedQueueItem(UnicodeString startupDirectory) : FStartupDirectory(std::move(startupDirectory)) {}
UnicodeString TLocatedQueueItem::StartupDirectory() const { return FStartupDirectory; }

TMockQueueItem::TMockQueueItem(UnicodeString name, UnicodeString startupDirectory) : TLocatedQueueItem(std::move(startupDirectory)), FName(std::move(name)) {
  FInfo->Source = FName;
}
void TMockQueueItem::DoExecute(TTerminal *terminal) { ++FExecuteCount; if (terminal != nullptr && !FName.IsEmpty()) terminal->LogEvent(FName); }

} // namespace linscp
