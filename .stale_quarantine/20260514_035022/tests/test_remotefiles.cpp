#include "linscp/RemoteFiles.h"

#include <cassert>
#include <iostream>

using namespace linscp;

int main() {
  TRemoteDirectory directory;
  directory.SetDirectory(L"/var/www");
  assert(directory.Directory() == L"/var/www/");
  assert(!directory.IsRoot());

  auto *file = new TRemoteFile();
  file->SetFileName(L"index.txt");
  file->SetSize(120);
  file->SetModificationFmt(mfFull);
  file->SetModification(2.0);
  file->SetRights(TRights(0644));
  directory.AddFile(file);

  assert(directory.Count() == 1);
  assert(directory.FindFile(L"INDEX.TXT") == file);
  assert(file->FullFileName() == L"/var/www/index.txt");
  assert(file->RightsStr() == L"rw-r--r--");
  assert(file->TypeName() == L"Text file");
  assert(directory.TotalSize() == 120);
  assert(!file->IsHidden());

  auto duplicate = file->Duplicate();
  assert(duplicate->FileName() == file->FileName());
  assert(duplicate->Size() == 120);
  assert(duplicate->Directory() == nullptr);

  auto *hidden = new TRemoteFile();
  hidden->SetFileName(L".env");
  hidden->SetSize(50);
  directory.AddFile(hidden);
  assert(hidden->IsHidden());

  auto *link = new TRemoteFile();
  link->SetFileName(L"current");
  link->SetLinkTo(L"index.txt");
  directory.AddFile(link);
  assert(link->IsSymLink());
  assert(link->BrokenLink());
  link->SetLinkedFile(file);
  assert(!link->BrokenLink());
  assert(link->Resolve() == file);

  TRemoteFileList copy;
  directory.DuplicateTo(&copy);
  assert(copy.Count() == directory.Count());
  assert(copy.FindFile(L"index.txt") != nullptr);

  auto *item = new TSynchronizeChecklist::TItem();
  item->Action = TSynchronizeChecklist::saDownloadNew;
  item->Remote.FileName = L"index.txt";
  item->Remote.Directory = L"/var/www";
  item->Remote.Size = 120;
  TSynchronizeChecklist checklist;
  checklist.Add(item);
  assert(checklist.Count() == 1);
  assert(checklist.CheckedCount() == 1);
  assert(item->GetRemotePath() == L"/var/www/index.txt");
  assert(item->GetSize() == 120);
  TSynchronizeProgress progress(&checklist);
  assert(progress.Progress(nullptr) == 0);
  progress.ItemProcessed(item);
  assert(progress.Progress(nullptr) == 100);

  std::cout << "LinSCP RemoteFiles port smoke test passed\n";
  return 0;
}
