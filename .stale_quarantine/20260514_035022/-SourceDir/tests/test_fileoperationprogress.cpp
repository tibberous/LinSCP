#include "linscp/FileOperationProgress.h"

#include <cassert>
#include <iostream>

using namespace linscp;

namespace {
int progressCalls = 0;
int finishCalls = 0;
UnicodeString lastFinished;
bool lastNotCancelled = false;

void OnProgress(TFileOperationProgressType &progress) {
  ++progressCalls;
  (void)progress;
}

void OnFinished(TFileOperation operation, TOperationSide side, bool temp, const UnicodeString &fileName,
                bool success, bool notCancelled, TOnceDoneOperation &onceDone) {
  ++finishCalls;
  assert(operation == foCopy);
  assert(side == osRemote);
  assert(!temp);
  assert(success);
  lastFinished = fileName;
  lastNotCancelled = notCancelled;
  onceDone = odoSuspend;
}
} // namespace

int main() {
  progressCalls = 0;
  finishCalls = 0;

  TFileOperationStatistics statistics;
  TFileOperationProgressType::TPersistence persistence;
  persistence.SetStatistics(&statistics);

  TFileOperationProgressType progress(OnProgress, OnFinished);
  progress.Restore(persistence);
  progress.Start(foCopy, osRemote, 2, false, L"/remote", 0, odoIdle);
  assert(progress.InProgress());
  assert(progress.Operation() == foCopy);
  assert(progress.Side() == osRemote);
  assert(progress.Count() == 2);
  assert(progress.Directory() == L"/remote");
  assert(progress.IsTransfer());

  progress.SetTotalSize(200);
  progress.SetFile(L"/remote/path/example.txt");
  assert(progress.FileName() == L"example.txt");
  assert(progress.FullFileName() == L"/remote/path/example.txt");
  assert(progress.FileInProgress());

  progress.SetTransferSize(100);
  progress.AddTransferred(25);
  assert(progress.TransferProgress() == 25);
  assert(progress.TotalTransferProgress() == 12);
  progress.AddResumed(10);
  assert(progress.SkippedSize() == 10);
  assert(progress.LocallyUsed() == 10);
  assert(progress.TransferredSize() == 35);

  progress.SetLocalSize(64);
  progress.AddLocallyUsed(32);
  assert(!progress.IsLocallyDone());
  progress.AddLocallyUsed(32);
  assert(progress.IsLocallyDone());

  progress.SetCancelAtLeast(csCancelFile);
  assert(progress.GetCancel() == csCancelFile);
  assert(progress.ClearCancelFile());
  assert(progress.GetCancel() == csContinue);

  progress.SetBatchOverwrite(boAll);
  progress.SetSkipToAll();
  progress.SetCPSLimit(1024);
  assert(progress.BatchOverwrite() == boAll);
  assert(progress.SkipToAll());
  assert(progress.CPSLimit() == 1024);
  assert(TFileOperationProgressType::StaticBlockSize() == 32768);

  {
    TSuspendFileOperationProgress suspend(&progress);
    assert(progress.Suspended());
  }
  assert(!progress.Suspended());

  TOnceDoneOperation onceDone = odoIdle;
  progress.Finish(L"example.txt", true, onceDone);
  assert(finishCalls == 1);
  assert(lastFinished == L"example.txt");
  assert(lastNotCancelled);
  assert(onceDone == odoSuspend);
  assert(progress.FilesFinishedSuccessfully() == 1);

  progress.Succeeded();
  progress.Store(persistence);
  assert(statistics.FilesDownloaded == 1);
  assert(statistics.TotalDownloaded == 25);

  UnicodeString log = progress.GetLogStr(false);
  assert(log.Pos(L"Transferred:") > 0);

  progress.Stop();
  assert(!progress.InProgress());
  progress.SetDone();
  assert(progress.Done());
  assert(progressCalls > 0);

  TFileOperationProgressType child(nullptr, nullptr, &progress);
  progress.SetCancel(csContinue);
  child.SetCancel(csCancel);
  assert(progress.GetCancel() == csCancel);

  std::cout << "LinSCP FileOperationProgress port smoke test passed" << std::endl;
  return 0;
}
