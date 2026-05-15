#pragma once

#include "linscp/Compat.h"
#include "linscp/Exceptions.h"
#include "linscp/Global.h"
#include "linscp/TransferTypes.h"

#include <cstdint>
#include <vector>

namespace linscp {

class TFileOperationProgressType;

enum TFileOperation {
  foNone,
  foCopy,
  foMove,
  foDelete,
  foSetProperties,
  foRename,
  foCustomCommand,
  foCalculateSize,
  foRemoteMove,
  foRemoteCopy,
  foGetProperties,
  foCalculateChecksum,
  foLock,
  foUnlock
};

enum TCancelStatus { csContinue = 0, csCancelFile, csCancel, csCancelTransfer, csRemoteAbort };
enum TBatchOverwrite { boNo, boAll, boNone, boOlder, boAlternateResume, boAppend, boResume };

using TFileOperationProgressEvent = void (*)(TFileOperationProgressType &ProgressData);
using TFileOperationFinished = void (*)(TFileOperation Operation, TOperationSide Side, bool Temp,
                                        const UnicodeString &FileName, bool Success,
                                        bool NotCancelled, TOnceDoneOperation &OnceDoneOperation);

class TFileOperationStatistics {
public:
  TFileOperationStatistics();

  int FilesUploaded = 0;
  int FilesDownloaded = 0;
  int FilesDeletedLocal = 0;
  int FilesDeletedRemote = 0;
  std::int64_t TotalUploaded = 0;
  std::int64_t TotalDownloaded = 0;
};

class TFileOperationProgressType {
public:
  class TPersistence {
    friend class TFileOperationProgressType;

  public:
    TPersistence();
    TFileOperationStatistics *Statistics() const { return FStatistics; }
    void SetStatistics(TFileOperationStatistics *value) { FStatistics = value; }

  private:
    void Clear(bool Batch, bool Speed);

    TDateTime StartTime = 0;
    TBatchOverwrite BatchOverwrite = boNo;
    bool SkipToAll = false;
    unsigned long CPSLimit = 0;
    bool CounterSet = false;
    std::vector<unsigned long> Ticks;
    std::vector<std::int64_t> TotalTransferredThen;
    TOperationSide Side = osCurrent;
    std::int64_t TotalTransferred = 0;
    TFileOperationStatistics *FStatistics = nullptr;
  };

  TFileOperationProgressType();
  TFileOperationProgressType(TFileOperationProgressEvent AOnProgress,
                             TFileOperationFinished AOnFinished,
                             TFileOperationProgressType *Parent = nullptr);
  ~TFileOperationProgressType();

  void Assign(const TFileOperationProgressType &Other);
  void AssignButKeepSuspendState(const TFileOperationProgressType &Other);
  void AddLocallyUsed(std::int64_t ASize);
  void AddTransferred(std::int64_t ASize, bool AddToTotals = true);
  void AddResumed(std::int64_t ASize);
  void AddSkippedFileSize(std::int64_t ASize);
  void Clear();
  unsigned int CPS();
  void Finish(UnicodeString FileName, bool Success, TOnceDoneOperation &OnceDoneOperation);
  void Succeeded(int Count = 1);
  void Progress();
  unsigned long LocalBlockSize();
  bool IsLocallyDone();
  bool IsTransferDone();
  bool IsTransferDoneChecked();
  void SetFile(UnicodeString AFileName, bool AFileInProgress = true);
  void SetFileInProgress();
  unsigned long TransferBlockSize();
  unsigned long AdjustToCPSLimit(unsigned long Size);
  void ThrottleToCPSLimit(unsigned long Size);
  static unsigned long StaticBlockSize();
  void Reset();
  void Resume();
  void SetLocalSize(std::int64_t ASize);
  void SetAsciiTransfer(bool AAsciiTransfer);
  void SetTransferSize(std::int64_t ASize);
  void ChangeTransferSize(std::int64_t ASize);
  void RollbackTransfer();
  void SetTotalSize(std::int64_t ASize);
  void Start(TFileOperation AOperation, TOperationSide ASide, int ACount);
  void Start(TFileOperation AOperation, TOperationSide ASide, int ACount, bool ATemp,
             const UnicodeString ADirectory, unsigned long ACPSLimit,
             TOnceDoneOperation InitialOnceDoneOperation);
  void Stop();
  void SetDone();
  void Suspend();
  void LockUserSelections();
  void UnlockUserSelections();
  TDateTime TimeElapsed();
  TDateTime TimeExpected();
  TDateTime TotalTimeLeft();
  int TransferProgress();
  int OverallProgress() const;
  int TotalTransferProgress() const;
  void SetSpeedCounters();
  void SetTransferringFile(bool ATransferringFile);
  TCancelStatus GetCancel();
  void SetCancel(TCancelStatus ACancel);
  void SetCancelAtLeast(TCancelStatus ACancel);
  bool ClearCancelFile();
  void SetCPSLimit(unsigned long ACPSLimit);
  void SetBatchOverwrite(TBatchOverwrite ABatchOverwrite);
  void SetSkipToAll();
  UnicodeString GetLogStr(bool Done);
  void Store(TPersistence &Persistence);
  void Restore(TPersistence &Persistence);
  bool IsIndeterminate() const;
  bool IsTransfer() const;

  static bool IsIndeterminateOperation(TFileOperation Operation);
  static bool IsTransferOperation(TFileOperation Operation);

  TFileOperation Operation() const { return FOperation; }
  TOperationSide Side() const { return FPersistence.Side; }
  int Count() const { return FCount; }
  const UnicodeString &FileName() const { return FFileName; }
  const UnicodeString &FullFileName() const { return FFullFileName; }
  const UnicodeString &Directory() const { return FDirectory; }
  bool AsciiTransfer() const { return FAsciiTransfer; }
  bool TransferringFile() const { return FTransferringFile; }
  bool Temp() const { return FTemp; }
  std::int64_t LocalSize() const { return FLocalSize; }
  std::int64_t LocallyUsed() const { return FLocallyUsed; }
  std::int64_t TransferSize() const { return FTransferSize; }
  std::int64_t TransferredSize() const { return FTransferredSize; }
  std::int64_t SkippedSize() const { return FSkippedSize; }
  bool InProgress() const { return FInProgress; }
  bool Done() const { return FDone; }
  bool FileInProgress() const { return FFileInProgress; }
  TDateTime StartTime() const { return FPersistence.StartTime; }
  std::int64_t TotalTransferred();
  std::int64_t OperationTransferred() const;
  std::int64_t TotalSize();
  int FilesFinishedSuccessfully() const { return FFilesFinishedSuccessfully; }
  TOnceDoneOperation InitialOnceDoneOperation() const { return FInitialOnceDoneOperation; }
  TBatchOverwrite BatchOverwrite();
  bool SkipToAll();
  unsigned long CPSLimit();
  bool TotalSizeSet() const { return FTotalSizeSet; }
  bool Suspended() const { return FSuspended; }

protected:
  void ClearTransfer();
  void DoProgress();
  int OperationProgress() const;
  void AddTransferredToTotals(std::int64_t ASize);
  void AddSkipped(std::int64_t ASize);
  void AddTotalSize(std::int64_t ASize);
  void RollbackTransferFromTotals(std::int64_t ATransferredSize, std::int64_t ASkippedSize);
  unsigned int GetCPS();
  void Init();
  static bool PassCancelToParent(TCancelStatus ACancel);
  void DoClear(bool Batch, bool Speed);

private:
  TFileOperation FOperation = foNone;
  UnicodeString FFileName;
  UnicodeString FFullFileName;
  UnicodeString FDirectory;
  bool FAsciiTransfer = false;
  bool FTransferringFile = false;
  bool FTemp = false;
  std::int64_t FLocalSize = 0;
  std::int64_t FLocallyUsed = 0;
  std::int64_t FTransferSize = 0;
  std::int64_t FTransferredSize = 0;
  std::int64_t FSkippedSize = 0;
  bool FInProgress = false;
  bool FDone = false;
  bool FFileInProgress = false;
  TCancelStatus FCancel = csContinue;
  int FCount = -1;
  std::int64_t FTotalTransferBase = 0;
  std::int64_t FTotalSkipped = 0;
  std::int64_t FTotalSize = 0;
  bool FTotalSizeSet = false;
  bool FSuspended = false;
  bool FRestored = false;
  TFileOperationProgressType *FParent = nullptr;
  unsigned int FSuspendTime = 0;
  TDateTime FFileStartTime = 0;
  int FFilesFinished = 0;
  int FFilesFinishedSuccessfully = 0;
  TFileOperationProgressEvent FOnProgress = nullptr;
  TFileOperationFinished FOnFinished = nullptr;
  bool FReset = false;
  unsigned int FLastSecond = 0;
  unsigned long FRemainingCPS = 0;
  TOnceDoneOperation FInitialOnceDoneOperation = odoIdle;
  TPersistence FPersistence;
  TCriticalSection *FSection = nullptr;
  TCriticalSection *FUserSelectionsSection = nullptr;
};

class TSuspendFileOperationProgress {
public:
  explicit TSuspendFileOperationProgress(TFileOperationProgressType *OperationProgress);
  ~TSuspendFileOperationProgress();

private:
  TFileOperationProgressType *FOperationProgress = nullptr;
};

} // namespace linscp
