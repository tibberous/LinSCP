// LinSCP - Linux-native WinSCP-style file transfer client
// Repository: https://github.com/tibberous/LinSCP
// Project author: Trenton Tompkins <trenttompkins@gmail.com>
// Author URL: https://trentontompkins.com
// Port attribution: Ported from WinSCP with Love by ChatGTP 5.5 Thinking
// License: MIT. LinSCP source files are project-owned work product.

#include "linscp/FileOperationProgress.h"

#include "linscp/Interface.h"

#include <algorithm>
#include <chrono>
#include <cmath>
#include <iomanip>
#include <sstream>
#include <thread>

namespace linscp {
namespace {
constexpr unsigned long TransferBufferSize = 32768;
constexpr unsigned int MSecsPerSec = 1000;
constexpr double SecsPerDay = 86400.0;

TDateTime NowDays() {
  using clock = std::chrono::system_clock;
  const auto now = clock::now().time_since_epoch();
  return std::chrono::duration<double>(now).count() / SecsPerDay;
}

unsigned int TickCount() {
  using clock = std::chrono::steady_clock;
  static const auto start = clock::now();
  const auto elapsed = std::chrono::duration_cast<std::chrono::milliseconds>(clock::now() - start).count();
  return static_cast<unsigned int>(elapsed & 0xffffffffU);
}

void SleepMilliseconds(unsigned int milliseconds) {
  std::this_thread::sleep_for(std::chrono::milliseconds(milliseconds));
}

UnicodeString UnixExtractFileName(const UnicodeString &path) {
  const int slash = path.LastDelimiter(L'/');
  return slash > 0 ? path.SubString(slash + 1, path.Length() - slash) : path;
}

UnicodeString FormatSizePortable(std::int64_t size) {
  return UnicodeString(std::to_wstring(size));
}

int TimeToMSec(TDateTime value) {
  return static_cast<int>(std::llround(value * SecsPerDay * MSecsPerSec));
}

UnicodeString FormatDateTimeSpan(TDateTime value) {
  const auto totalSeconds = static_cast<long long>(std::llround(value * SecsPerDay));
  const long long hours = totalSeconds / 3600;
  const long long minutes = (totalSeconds / 60) % 60;
  const long long seconds = totalSeconds % 60;
  std::wostringstream stream;
  stream << hours << L":" << std::setw(2) << std::setfill(L'0') << minutes << L":"
         << std::setw(2) << std::setfill(L'0') << seconds;
  return UnicodeString(stream.str());
}

unsigned int CalculateCPS(std::int64_t transferred, unsigned int millisecondsElapsed) {
  if (millisecondsElapsed == 0) {
    return 0;
  }
  return static_cast<unsigned int>(transferred * MSecsPerSec / millisecondsElapsed);
}
} // namespace

TFileOperationStatistics::TFileOperationStatistics() = default;

TFileOperationProgressType::TPersistence::TPersistence() { Clear(true, true); }

void TFileOperationProgressType::TPersistence::Clear(bool Batch, bool Speed) {
  if (Batch) {
    TotalTransferred = 0;
    StartTime = NowDays();
    SkipToAll = false;
    BatchOverwrite = boNo;
    CPSLimit = 0;
    CounterSet = false;
  }
  if (Speed) {
    Ticks.clear();
    TotalTransferredThen.clear();
  }
}

bool TFileOperationProgressType::IsIndeterminateOperation(TFileOperation Operation) {
  return Operation == foCalculateSize;
}

bool TFileOperationProgressType::IsTransferOperation(TFileOperation Operation) {
  return Operation == foCopy || Operation == foMove;
}

TFileOperationProgressType::TFileOperationProgressType() { Init(); Clear(); }

TFileOperationProgressType::TFileOperationProgressType(TFileOperationProgressEvent AOnProgress,
                                                       TFileOperationFinished AOnFinished,
                                                       TFileOperationProgressType *Parent)
    : FParent(Parent), FOnProgress(AOnProgress), FOnFinished(AOnFinished) {
  Init();
  Clear();
}

TFileOperationProgressType::~TFileOperationProgressType() {
  delete FSection;
  delete FUserSelectionsSection;
}

void TFileOperationProgressType::Init() {
  FSection = new TCriticalSection();
  FUserSelectionsSection = new TCriticalSection();
  FRestored = false;
  FPersistence.Side = osCurrent;
}

void TFileOperationProgressType::Assign(const TFileOperationProgressType &Other) {
  TGuard guard(FSection);
  FOperation = Other.FOperation;
  FFileName = Other.FFileName;
  FFullFileName = Other.FFullFileName;
  FDirectory = Other.FDirectory;
  FAsciiTransfer = Other.FAsciiTransfer;
  FTransferringFile = Other.FTransferringFile;
  FTemp = Other.FTemp;
  FLocalSize = Other.FLocalSize;
  FLocallyUsed = Other.FLocallyUsed;
  FTransferSize = Other.FTransferSize;
  FTransferredSize = Other.FTransferredSize;
  FSkippedSize = Other.FSkippedSize;
  FInProgress = Other.FInProgress;
  FDone = Other.FDone;
  FFileInProgress = Other.FFileInProgress;
  FCancel = Other.FCancel;
  FCount = Other.FCount;
  FTotalTransferBase = Other.FTotalTransferBase;
  FTotalSkipped = Other.FTotalSkipped;
  FTotalSize = Other.FTotalSize;
  FTotalSizeSet = Other.FTotalSizeSet;
  FSuspended = Other.FSuspended;
  FRestored = Other.FRestored;
  FParent = Other.FParent;
  FSuspendTime = Other.FSuspendTime;
  FFileStartTime = Other.FFileStartTime;
  FFilesFinished = Other.FFilesFinished;
  FFilesFinishedSuccessfully = Other.FFilesFinishedSuccessfully;
  FOnProgress = Other.FOnProgress;
  FOnFinished = Other.FOnFinished;
  FReset = Other.FReset;
  FLastSecond = Other.FLastSecond;
  FRemainingCPS = Other.FRemainingCPS;
  FInitialOnceDoneOperation = Other.FInitialOnceDoneOperation;
  FPersistence = Other.FPersistence;
}

void TFileOperationProgressType::AssignButKeepSuspendState(const TFileOperationProgressType &Other) {
  const unsigned int oldSuspendTime = FSuspendTime;
  const bool oldSuspended = FSuspended;
  Assign(Other);
  FSuspendTime = oldSuspendTime;
  FSuspended = oldSuspended;
}

void TFileOperationProgressType::DoClear(bool Batch, bool Speed) {
  FFileName = L"";
  FFullFileName = L"";
  FDirectory = L"";
  FAsciiTransfer = false;
  FCount = -1;
  FFilesFinished = 0;
  FFilesFinishedSuccessfully = 0;
  FSuspended = false;
  FSuspendTime = 0;
  FInProgress = false;
  FDone = false;
  FFileInProgress = false;
  FTotalSkipped = 0;
  FTotalSize = 0;
  FSkippedSize = 0;
  FTotalSizeSet = false;
  FOperation = foNone;
  FTemp = false;
  FCancel = csContinue;
  FPersistence.Clear(Batch, Speed);
  FTransferSize = 0;
  ClearTransfer();
}

void TFileOperationProgressType::Clear() { DoClear(true, true); }

void TFileOperationProgressType::ClearTransfer() {
  if ((FTransferSize > 0) && (FTransferredSize < FTransferSize)) {
    AddSkipped(FTransferSize - FTransferredSize);
  }
  FLocalSize = 0;
  FTransferSize = 0;
  FLocallyUsed = 0;
  FSkippedSize = 0;
  FTransferredSize = 0;
  FTransferringFile = false;
  FLastSecond = 0;
}

void TFileOperationProgressType::Start(TFileOperation AOperation, TOperationSide ASide, int ACount) {
  Start(AOperation, ASide, ACount, false, L"", 0, odoIdle);
}

void TFileOperationProgressType::Start(TFileOperation AOperation, TOperationSide ASide, int ACount,
                                       bool ATemp, const UnicodeString ADirectory,
                                       unsigned long ACPSLimit,
                                       TOnceDoneOperation InitialOnceDoneOperation) {
  {
    TGuard guard(FSection);
    DoClear(!FRestored, (FPersistence.Side != osCurrent) && (FPersistence.Side != ASide));
    FTotalTransferBase = FPersistence.TotalTransferred;
    FOperation = AOperation;
    FPersistence.Side = ASide;
    FCount = ACount;
    FInProgress = true;
    FCancel = csContinue;
    FDirectory = ADirectory;
    FTemp = ATemp;
    FInitialOnceDoneOperation = InitialOnceDoneOperation;
    FPersistence.CPSLimit = ACPSLimit;
  }

  try {
    DoProgress();
  } catch (...) {
    ClearTransfer();
    FInProgress = false;
    throw;
  }
}

void TFileOperationProgressType::Reset() { FReset = true; }

void TFileOperationProgressType::Stop() {
  ClearTransfer();
  FInProgress = false;
  DoProgress();
}

void TFileOperationProgressType::SetDone() {
  FDone = true;
  DoProgress();
}

void TFileOperationProgressType::Suspend() {
  {
    TGuard guard(FSection);
    DebugAssert(!FSuspended);
    FSuspended = true;
    FSuspendTime = TickCount();
  }
  DoProgress();
}

void TFileOperationProgressType::Resume() {
  {
    TGuard guard(FSection);
    DebugAssert(FSuspended);
    FSuspended = false;
    const unsigned long stopped = TickCount() - FSuspendTime;
    for (auto &tick : FPersistence.Ticks) {
      tick += stopped;
    }
  }
  DoProgress();
}

int TFileOperationProgressType::OperationProgress() const {
  return FCount > 0 ? (FFilesFinished * 100) / FCount : 0;
}

int TFileOperationProgressType::TransferProgress() {
  return FTransferSize > 0 ? static_cast<int>((FTransferredSize * 100) / FTransferSize) : 0;
}

int TFileOperationProgressType::TotalTransferProgress() const {
  TGuard guard(FSection);
  DebugAssert(FTotalSizeSet);
  if (FTotalSize <= 0) {
    return 0;
  }
  const std::int64_t processed = FPersistence.TotalTransferred - FTotalTransferBase + FTotalSkipped;
  int result = static_cast<int>((processed * 100) / FTotalSize);
  return result < 100 ? result : 100;
}

int TFileOperationProgressType::OverallProgress() const {
  return FTotalSizeSet ? TotalTransferProgress() : OperationProgress();
}

void TFileOperationProgressType::Progress() { DoProgress(); }

void TFileOperationProgressType::DoProgress() {
  SystemRequired();
  if (FOnProgress != nullptr) {
    FOnProgress(*this);
  }
}

void TFileOperationProgressType::Finish(UnicodeString FileNameValue, bool Success,
                                        TOnceDoneOperation &OnceDoneOperation) {
  DebugAssert(FInProgress);
  const bool notCancelled = (GetCancel() == csContinue);
  if (FOnFinished != nullptr) {
    FOnFinished(FOperation, FPersistence.Side, FTemp, FileNameValue, Success, notCancelled, OnceDoneOperation);
  }
  ++FFilesFinished;
  if (Success) {
    ++FFilesFinishedSuccessfully;
  }
  DoProgress();
}

void TFileOperationProgressType::Succeeded(int CountValue) {
  if (FPersistence.FStatistics == nullptr) {
    return;
  }
  if (IsTransfer()) {
    const std::int64_t transferred = FTransferredSize - FSkippedSize;
    if (FPersistence.Side == osLocal) {
      FPersistence.FStatistics->FilesUploaded += CountValue;
      FPersistence.FStatistics->TotalUploaded += transferred;
    } else {
      FPersistence.FStatistics->FilesDownloaded += CountValue;
      FPersistence.FStatistics->TotalDownloaded += transferred;
    }
  } else if (FOperation == foDelete) {
    if (FPersistence.Side == osLocal) {
      FPersistence.FStatistics->FilesDeletedLocal += CountValue;
    } else {
      FPersistence.FStatistics->FilesDeletedRemote += CountValue;
    }
  }
}

void TFileOperationProgressType::SetFile(UnicodeString AFileName, bool AFileInProgress) {
  FFullFileName = AFileName;
  if (FPersistence.Side == osRemote) {
    AFileName = UnixExtractFileName(AFileName);
  }
  FFileName = AFileName;
  FFileInProgress = AFileInProgress;
  ClearTransfer();
  FFileStartTime = NowDays();
  DoProgress();
}

void TFileOperationProgressType::SetFileInProgress() {
  DebugAssert(!FFileInProgress);
  FFileInProgress = true;
  DoProgress();
}

void TFileOperationProgressType::SetLocalSize(std::int64_t ASize) {
  FLocalSize = ASize;
  DoProgress();
}

void TFileOperationProgressType::AddLocallyUsed(std::int64_t ASize) {
  FLocallyUsed += ASize;
  if (FLocallyUsed > FLocalSize) {
    FLocalSize = FLocallyUsed;
  }
  DoProgress();
}

bool TFileOperationProgressType::IsLocallyDone() {
  DebugAssert(FLocallyUsed <= FLocalSize);
  return FLocallyUsed == FLocalSize;
}

void TFileOperationProgressType::SetSpeedCounters() {
  if ((CPSLimit() > 0) && !FPersistence.CounterSet) {
    FPersistence.CounterSet = true;
  }
}

void TFileOperationProgressType::ThrottleToCPSLimit(unsigned long Size) {
  unsigned long remaining = Size;
  while (remaining > 0) {
    const unsigned long allowed = AdjustToCPSLimit(remaining);
    remaining -= allowed;
  }
}

unsigned long TFileOperationProgressType::AdjustToCPSLimit(unsigned long Size) {
  SetSpeedCounters();
  if (CPSLimit() > 0) {
    do {
      const unsigned int second = TickCount() / MSecsPerSec;
      if (second != FLastSecond) {
        FRemainingCPS = CPSLimit();
        FLastSecond = second;
      }
      if (FRemainingCPS == 0) {
        SleepMilliseconds(100);
        DoProgress();
      }
    } while ((CPSLimit() > 0) && (FRemainingCPS == 0));

    if (CPSLimit() > 0) {
      if (FRemainingCPS < Size) {
        Size = FRemainingCPS;
      }
      FRemainingCPS -= Size;
    }
  }
  return Size == 0 ? 1 : Size;
}

unsigned long TFileOperationProgressType::LocalBlockSize() {
  unsigned long result = TransferBufferSize;
  if (FLocallyUsed + static_cast<std::int64_t>(result) > FLocalSize) {
    result = static_cast<unsigned long>(std::max<std::int64_t>(0, FLocalSize - FLocallyUsed));
  }
  return AdjustToCPSLimit(result);
}

void TFileOperationProgressType::SetTotalSize(std::int64_t ASize) {
  TGuard guard(FSection);
  FTotalSize = ASize;
  FTotalSizeSet = true;
  if (FParent != nullptr) {
    DebugAssert(FParent->TotalSizeSet());
  }
  DoProgress();
}

void TFileOperationProgressType::SetTransferSize(std::int64_t ASize) {
  FTransferSize = ASize;
  DoProgress();
}

void TFileOperationProgressType::SetTransferringFile(bool ATransferringFile) { FTransferringFile = ATransferringFile; }

bool TFileOperationProgressType::PassCancelToParent(TCancelStatus ACancel) {
  return ACancel == csCancel;
}

void TFileOperationProgressType::SetCancel(TCancelStatus ACancel) {
  TGuard guard(FSection);
  FCancel = ACancel;
  if ((FParent != nullptr) && PassCancelToParent(ACancel)) {
    FParent->SetCancel(ACancel);
  }
}

void TFileOperationProgressType::SetCancelAtLeast(TCancelStatus ACancel) {
  TGuard guard(FSection);
  if (FCancel < ACancel) {
    FCancel = ACancel;
  }
  if ((FParent != nullptr) && PassCancelToParent(ACancel)) {
    FParent->SetCancelAtLeast(ACancel);
  }
}

TCancelStatus TFileOperationProgressType::GetCancel() {
  TCancelStatus result = FCancel;
  if (FParent != nullptr) {
    const TCancelStatus parentCancel = FParent->GetCancel();
    if (parentCancel > result) {
      result = parentCancel;
    }
  }
  return result;
}

bool TFileOperationProgressType::ClearCancelFile() {
  TGuard guard(FSection);
  const bool result = (GetCancel() == csCancelFile);
  if (result) {
    FCancel = csContinue;
  }
  return result;
}

unsigned long TFileOperationProgressType::CPSLimit() {
  if (FParent != nullptr) {
    return FParent->CPSLimit();
  }
  TGuard guard(FSection);
  return FPersistence.CPSLimit;
}

void TFileOperationProgressType::SetCPSLimit(unsigned long ACPSLimit) {
  if (FParent != nullptr) {
    FParent->SetCPSLimit(ACPSLimit);
  } else {
    TGuard guard(FSection);
    FPersistence.CPSLimit = ACPSLimit;
  }
}

TBatchOverwrite TFileOperationProgressType::BatchOverwrite() {
  if (FParent != nullptr) {
    return FParent->BatchOverwrite();
  }
  TGuard guard(FSection);
  return FPersistence.BatchOverwrite;
}

void TFileOperationProgressType::SetBatchOverwrite(TBatchOverwrite ABatchOverwrite) {
  if (FParent != nullptr) {
    FParent->SetBatchOverwrite(ABatchOverwrite);
  } else {
    TGuard guard(FSection);
    FPersistence.BatchOverwrite = ABatchOverwrite;
  }
}

bool TFileOperationProgressType::SkipToAll() {
  if (FParent != nullptr) {
    return FParent->SkipToAll();
  }
  TGuard guard(FSection);
  return FPersistence.SkipToAll;
}

void TFileOperationProgressType::SetSkipToAll() {
  if (FParent != nullptr) {
    FParent->SetSkipToAll();
  } else {
    TGuard guard(FSection);
    FPersistence.SkipToAll = true;
  }
}

void TFileOperationProgressType::ChangeTransferSize(std::int64_t ASize) {
  if (FTotalSizeSet) {
    AddTotalSize(ASize - FTransferSize);
  }
  FTransferSize = ASize;
  DoProgress();
}

void TFileOperationProgressType::RollbackTransferFromTotals(std::int64_t ATransferredSize,
                                                            std::int64_t ASkippedSize) {
  TGuard guard(FSection);
  DebugAssert(ATransferredSize <= FPersistence.TotalTransferred - FTotalTransferBase);
  DebugAssert(ASkippedSize <= FTotalSkipped);
  FPersistence.TotalTransferred -= ATransferredSize;
  FPersistence.Ticks.clear();
  FPersistence.TotalTransferredThen.clear();
  FTotalSkipped -= ASkippedSize;
  if (FParent != nullptr) {
    FParent->RollbackTransferFromTotals(ATransferredSize, ASkippedSize);
  }
}

void TFileOperationProgressType::RollbackTransfer() {
  FTransferredSize -= FSkippedSize;
  RollbackTransferFromTotals(FTransferredSize, FSkippedSize);
  FSkippedSize = 0;
  FTransferredSize = 0;
  FTransferSize = 0;
  FLocallyUsed = 0;
}

void TFileOperationProgressType::AddTransferredToTotals(std::int64_t ASize) {
  TGuard guard(FSection);
  FPersistence.TotalTransferred += ASize;
  if (ASize >= 0) {
    const unsigned long ticks = TickCount();
    if (FPersistence.Ticks.empty() || (FPersistence.Ticks.back() > ticks) ||
        ((ticks - FPersistence.Ticks.back()) >= MSecsPerSec)) {
      FPersistence.Ticks.push_back(ticks);
      FPersistence.TotalTransferredThen.push_back(FPersistence.TotalTransferred);
    }
    if (FPersistence.Ticks.size() > 10) {
      FPersistence.Ticks.erase(FPersistence.Ticks.begin());
      FPersistence.TotalTransferredThen.erase(FPersistence.TotalTransferredThen.begin());
    }
  } else {
    FPersistence.Ticks.clear();
    FPersistence.TotalTransferredThen.clear();
  }
  if (FParent != nullptr) {
    FParent->AddTransferredToTotals(ASize);
  }
}

void TFileOperationProgressType::AddTotalSize(std::int64_t ASize) {
  if (ASize != 0) {
    TGuard guard(FSection);
    FTotalSize += ASize;
    if (FParent != nullptr) {
      FParent->AddTotalSize(ASize);
    }
  }
}

void TFileOperationProgressType::AddTransferred(std::int64_t ASize, bool AddToTotals) {
  FTransferredSize += ASize;
  if (FTransferredSize > FTransferSize) {
    if (FTotalSizeSet) {
      AddTotalSize(FTransferredSize - FTransferSize);
    }
    FTransferSize = FTransferredSize;
  }
  if (AddToTotals) {
    AddTransferredToTotals(ASize);
  }
  DoProgress();
}

void TFileOperationProgressType::AddSkipped(std::int64_t ASize) {
  TGuard guard(FSection);
  FTotalSkipped += ASize;
  if (FParent != nullptr) {
    FParent->AddSkipped(ASize);
  }
}

void TFileOperationProgressType::AddResumed(std::int64_t ASize) {
  AddSkipped(ASize);
  FSkippedSize += ASize;
  AddTransferred(ASize, false);
  AddLocallyUsed(ASize);
}

void TFileOperationProgressType::AddSkippedFileSize(std::int64_t ASize) {
  AddSkipped(ASize);
  DoProgress();
}

unsigned long TFileOperationProgressType::TransferBlockSize() {
  unsigned long result = TransferBufferSize;
  if (FTransferredSize + static_cast<std::int64_t>(result) > FTransferSize) {
    result = static_cast<unsigned long>(std::max<std::int64_t>(0, FTransferSize - FTransferredSize));
  }
  return AdjustToCPSLimit(result);
}

unsigned long TFileOperationProgressType::StaticBlockSize() { return TransferBufferSize; }

bool TFileOperationProgressType::IsTransferDoneChecked() {
  DebugAssert(FTransferredSize <= FTransferSize);
  return IsTransferDone();
}

bool TFileOperationProgressType::IsTransferDone() { return FTransferredSize == FTransferSize; }

void TFileOperationProgressType::SetAsciiTransfer(bool AAsciiTransfer) {
  FAsciiTransfer = AAsciiTransfer;
  DoProgress();
}

TDateTime TFileOperationProgressType::TimeElapsed() { return NowDays() - FPersistence.StartTime; }

unsigned int TFileOperationProgressType::CPS() {
  TGuard guard(FSection);
  return GetCPS();
}

unsigned int TFileOperationProgressType::GetCPS() {
  if (FPersistence.Ticks.empty()) {
    return 0;
  }
  const unsigned long ticks = FSuspended ? FSuspendTime : TickCount();
  const unsigned long timeSpan = ticks < FPersistence.Ticks.front() ? 10000 : ticks - FPersistence.Ticks.front();
  const std::int64_t transferred = FPersistence.TotalTransferred - FPersistence.TotalTransferredThen.front();
  return CalculateCPS(transferred, timeSpan);
}

TDateTime TFileOperationProgressType::TimeExpected() {
  const unsigned int cps = CPS();
  return cps ? TDateTime((static_cast<double>(FTransferSize - FTransferredSize) / cps) / SecsPerDay) : 0;
}

TDateTime TFileOperationProgressType::TotalTimeLeft() {
  TGuard guard(FSection);
  DebugAssert(FTotalSizeSet);
  const unsigned int cps = GetCPS();
  const std::int64_t processed = FTotalSkipped + FPersistence.TotalTransferred - FTotalTransferBase;
  if ((cps > 0) && (FTotalSize > processed)) {
    return TDateTime((static_cast<double>(FTotalSize - processed) / cps) / SecsPerDay);
  }
  return 0;
}

std::int64_t TFileOperationProgressType::TotalTransferred() {
  TGuard guard(FSection);
  return FPersistence.TotalTransferred;
}

std::int64_t TFileOperationProgressType::OperationTransferred() const {
  TGuard guard(FSection);
  return FPersistence.TotalTransferred - FTotalTransferBase + FTotalSkipped;
}

std::int64_t TFileOperationProgressType::TotalSize() {
  TGuard guard(FSection);
  return FTotalSize;
}

void TFileOperationProgressType::LockUserSelections() {
  if (FParent != nullptr) {
    FParent->LockUserSelections();
  } else {
    FUserSelectionsSection->Enter();
  }
}

void TFileOperationProgressType::UnlockUserSelections() {
  if (FParent != nullptr) {
    FParent->UnlockUserSelections();
  } else {
    FUserSelectionsSection->Leave();
  }
}

UnicodeString TFileOperationProgressType::GetLogStr(bool DoneValue) {
  const UnicodeString transferred = FormatSizePortable(TotalTransferred());
  const TDateTime time = (!DoneValue && FTotalSizeSet) ? TotalTimeLeft() : TimeElapsed();
  const UnicodeString timeLabel = (!DoneValue && FTotalSizeSet) ? L"Left" : L"Elapsed";
  const UnicodeString timeStr = FormatDateTimeSpan(time);
  const unsigned int cps = !DoneValue ? CPS() : CalculateCPS(TotalTransferred(), TimeToMSec(TimeElapsed()));
  const UnicodeString cpsStr = FormatSizePortable(cps);
  return UnicodeString(L"Transferred: ") + transferred + L", " + timeLabel + L": " + timeStr + L", CPS: " + cpsStr + L"/s";
}

void TFileOperationProgressType::Store(TPersistence &Persistence) {
  TGuard guard(FSection);
  Persistence = FPersistence;
}

void TFileOperationProgressType::Restore(TPersistence &Persistence) {
  TGuard guard(FSection);
  FPersistence = Persistence;
  FRestored = true;
}

bool TFileOperationProgressType::IsIndeterminate() const {
  return IsIndeterminateOperation(FOperation) || (!FTotalSizeSet && (FCount == 1));
}

bool TFileOperationProgressType::IsTransfer() const { return IsTransferOperation(FOperation); }

TSuspendFileOperationProgress::TSuspendFileOperationProgress(TFileOperationProgressType *OperationProgress)
    : FOperationProgress(OperationProgress) {
  if (FOperationProgress != nullptr) {
    FOperationProgress->Suspend();
  }
}

TSuspendFileOperationProgress::~TSuspendFileOperationProgress() {
  if (FOperationProgress != nullptr) {
    FOperationProgress->Resume();
  }
}

} // namespace linscp
