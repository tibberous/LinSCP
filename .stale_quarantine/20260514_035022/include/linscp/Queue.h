#pragma once

#include "linscp/Compat.h"
#include "linscp/Configuration.h"
#include "linscp/FileOperationProgress.h"
#include "linscp/SessionData.h"
#include "linscp/TerminalFwd.h"

#include <condition_variable>
#include <memory>
#include <mutex>
#include <thread>
#include <vector>

namespace linscp {

class TQueueItem;
class TTerminalQueue;
class TQueueItemProxy;
class TTerminalQueueStatus;
class TQueueFileList;
class TTerminalItem;

using TQueueListUpdate = void (*)(TTerminalQueue *queue);
using TQueueItemUpdateEvent = void (*)(TTerminalQueue *queue, TQueueItem *item);
enum TQueueEvent { qeEmpty, qeEmptyButMonitored, qePendingUserAction };
using TQueueEventEvent = void (*)(TTerminalQueue *queue, TQueueEvent event);

class TSimpleThread {
public:
  TSimpleThread();
  virtual ~TSimpleThread();
  virtual void Start();
  void WaitFor(unsigned int milliseconds = 0xFFFFFFFFU);
  virtual void Terminate() = 0;
  void Close();
  bool IsFinished() const;

protected:
  virtual void Execute() = 0;
  virtual bool Finished();
  void MarkFinished();

  std::thread FThread;
  mutable std::mutex FMutex;
  bool FFinished = false;
  bool FStarted = false;
};

class TSignalThread : public TSimpleThread {
public:
  explicit TSignalThread(bool lowPriority = false);
  ~TSignalThread() override;
  void Start() override;
  void Terminate() override;
  void TriggerEvent();

protected:
  bool FTerminated = false;
  bool FLowPriority = false;
  std::condition_variable FEvent;
  bool FEventSet = false;

  virtual bool WaitForEvent();
  int WaitForEvent(unsigned int timeout);
  void Execute() override;
  virtual void ProcessEvent() = 0;
};

class TQueueItem {
  friend class TTerminalQueue;
  friend class TTerminalItem;
  friend class TQueueItemProxy;

public:
  enum TStatus { qsPending, qsConnecting, qsProcessing, qsPrompt, qsQuery, qsError, qsPaused, qsDone };
  struct TInfo {
    TFileOperation Operation = foNone;
    TOperationSide Side = osCurrent;
    UnicodeString Source;
    UnicodeString Destination;
    UnicodeString ModifiedLocal;
    UnicodeString ModifiedRemote;
    bool SingleFile = false;
    bool Primary = true;
    void *GroupToken = nullptr;
  };

  static bool IsUserActionStatus(TStatus status);
  virtual ~TQueueItem();

  TStatus Status() const;
  void SetStatus(TStatus status);
  void Execute(TTerminal *terminal = nullptr);
  void SetProgress(const TFileOperationProgressType &progressData);
  void GetData(TQueueItemProxy *proxy) const;
  virtual bool UpdateFileList(TQueueFileList *fileList);
  void SetCPSLimit(unsigned long cpsLimit);
  unsigned long GetCPSLimit() const;
  virtual unsigned long DefaultCPSLimit() const;
  virtual UnicodeString StartupDirectory() const;
  virtual void ProgressUpdated();
  virtual std::unique_ptr<TQueueItem> CreateParallelOperation();
  virtual bool Complete();
  bool IsExecutionCancelled() const;
  TInfo *Info() const { return FInfo.get(); }

protected:
  TQueueItem();
  virtual void DoExecute(TTerminal *terminal) = 0;

  mutable std::mutex FSection;
  TStatus FStatus = qsPending;
  std::unique_ptr<TFileOperationProgressType> FProgressData;
  std::unique_ptr<TInfo> FInfo;
  TTerminalQueue *FQueue = nullptr;
  unsigned long FCPSLimit = 0;
  TDateTime FDoneAt = 0;
  bool FExecutionCancelled = false;
};

class TQueueItemProxy {
public:
  TQueueItemProxy() = default;
  explicit TQueueItemProxy(const TQueueItem &item);

  TQueueItem::TStatus Status = TQueueItem::qsPending;
  TQueueItem::TInfo Info;
  unsigned long CPSLimit = 0;
};

class TQueueFileList {
public:
  void Add(const UnicodeString &fileName);
  int Count() const;
  const UnicodeString &FileName(int index) const;
  bool Contains(const UnicodeString &fileName) const;

private:
  std::vector<UnicodeString> FFiles;
};

class TTerminalQueueStatus {
public:
  int Pending = 0;
  int Processing = 0;
  int Paused = 0;
  int Done = 0;
  int Errors = 0;
  int Total = 0;
  bool Empty = true;
};

class TTerminalQueue : public TSignalThread {
  friend class TQueueItem;
public:
  TTerminalQueue(TTerminal *terminal = nullptr, TConfiguration *configuration = nullptr);
  ~TTerminalQueue() override;

  void AddItem(std::unique_ptr<TQueueItem> item);
  void AddItem(TQueueItem *item);
  std::unique_ptr<TTerminalQueueStatus> CreateStatus(const TTerminalQueueStatus *current = nullptr) const;
  void Idle();
  bool IsEmpty() const;
  int TransfersLimit() const { return FTransfersLimit; }
  void SetTransfersLimit(int value);
  int KeepDoneItemsFor() const { return FKeepDoneItemsFor; }
  void SetKeepDoneItemsFor(int value);
  int ParallelDurationThreshold() const;
  bool Enabled() const { return FEnabled; }
  void SetEnabled(bool value);
  int ItemCount() const;
  TQueueItem *Item(int index) const;
  bool ItemExecuteNow(TQueueItem *item);
  bool ItemDelete(TQueueItem *item);
  bool ItemPause(TQueueItem *item, bool pause);
  bool ItemSetCPSLimit(TQueueItem *item, unsigned long cpsLimit);
  bool ItemGetCPSLimit(TQueueItem *item, unsigned long &cpsLimit) const;

  TQueueListUpdate OnListUpdate = nullptr;
  TQueueItemUpdateEvent OnQueueItemUpdate = nullptr;
  TQueueEventEvent OnEvent = nullptr;

protected:
  bool WaitForEvent() override;
  void ProcessEvent() override;
  void DoQueueItemUpdate(TQueueItem *item);
  void DoListUpdate();
  void DoEvent(TQueueEvent event);

private:
  TTerminal *FTerminal = nullptr;
  [[maybe_unused]] TConfiguration *FConfiguration = nullptr;
  mutable std::mutex FItemsSection;
  std::vector<std::unique_ptr<TQueueItem>> FItems;
  std::vector<std::unique_ptr<TQueueItem>> FDoneItems;
  int FTransfersLimit = 2;
  int FKeepDoneItemsFor = 15;
  bool FEnabled = true;
};

class TTerminalItem : public TSignalThread {
public:
  TTerminalItem(TTerminalQueue *queue, int index);
  ~TTerminalItem() override;
  void Process(TQueueItem *item);
  void Cancel();
  void Idle();
  bool Pause();
  bool Resume();
  bool IsCancelled() const;

protected:
  void ProcessEvent() override;
  bool Finished() override;

private:
  [[maybe_unused]] TTerminalQueue *FQueue = nullptr;
  TQueueItem *FItem = nullptr;
  [[maybe_unused]] int FIndex = 0;
  bool FCancel = false;
  bool FPause = false;
};

class TLocatedQueueItem : public TQueueItem {
public:
  explicit TLocatedQueueItem(UnicodeString startupDirectory = UnicodeString());
  UnicodeString StartupDirectory() const override;

protected:
  UnicodeString FStartupDirectory;
};

class TMockQueueItem : public TLocatedQueueItem {
public:
  explicit TMockQueueItem(UnicodeString name = UnicodeString(), UnicodeString startupDirectory = UnicodeString());
  int ExecuteCount() const { return FExecuteCount; }

protected:
  void DoExecute(TTerminal *terminal) override;

private:
  UnicodeString FName;
  int FExecuteCount = 0;
};

} // namespace linscp
