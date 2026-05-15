// LinSCP - Linux-native WinSCP-style file transfer client
// Repository: https://github.com/tibberous/LinSCP
// Project author: Trenton Tompkins <trenttompkins@gmail.com>
// Author URL: https://trentontompkins.com
// Port attribution: Ported from WinSCP with Love by ChatGTP 5.5 Thinking
// License: MIT. LinSCP source files are project-owned work product.

#include "linscp/RemoteFiles.h"

#include <algorithm>
#include <cmath>
#include <iomanip>
#include <sstream>

namespace linscp {

namespace {
constexpr double SecondsPerDay = 24.0 * 60.0 * 60.0;

UnicodeString FormatSimpleDate(TDateTime value, TModificationFmt precision) {
  if (value <= 0 || precision == mfNone) {
    return UnicodeString();
  }
  const std::time_t seconds = static_cast<std::time_t>(value * SecondsPerDay);
  std::tm tm{};
#if defined(_WIN32)
  localtime_s(&tm, &seconds);
#else
  localtime_r(&seconds, &tm);
#endif
  char buffer[64] = {};
  switch (precision) {
  case mfMDHM:
    std::strftime(buffer, sizeof(buffer), "%m-%d %H:%M", &tm);
    break;
  case mfYMDHM:
    std::strftime(buffer, sizeof(buffer), "%Y-%m-%d %H:%M", &tm);
    break;
  case mfMDY:
    std::strftime(buffer, sizeof(buffer), "%m-%d-%Y", &tm);
    break;
  case mfFull:
    std::strftime(buffer, sizeof(buffer), "%Y-%m-%d %H:%M:%S", &tm);
    break;
  case mfNone:
    buffer[0] = '\0';
    break;
  }
  return UTF8ToString(ByteString(buffer));
}

UnicodeString FileKindFromExtension(const UnicodeString &fileName) {
  const UnicodeString ext = UnixExtractFileExt(fileName).LowerCase();
  if (ext.IsEmpty()) return UnicodeString(L"File");
  if (ext == L".txt" || ext == L".log" || ext == L".md") return UnicodeString(L"Text file");
  if (ext == L".sh" || ext == L".py" || ext == L".pl") return UnicodeString(L"Script");
  if (ext == L".zip" || ext == L".gz" || ext == L".tar") return UnicodeString(L"Archive");
  return ext.SubString(2, ext.Length() - 1).UpperCase() + L" file";
}
} // namespace

TRemoteFile::TRemoteFile(TRemoteFile *linkedByFile)
    : FLinkedByFile(linkedByFile), FRights(std::make_unique<TRights>()) {}

TRemoteFile::TRemoteFile(const TRemoteFile &other) { CopyFrom(other, true); }

TRemoteFile &TRemoteFile::operator=(const TRemoteFile &other) {
  if (this != &other) {
    CopyFrom(other, true);
  }
  return *this;
}

TRemoteFile::~TRemoteFile() = default;

void TRemoteFile::CopyFrom(const TRemoteFile &other, bool standalone) {
  FDirectory = standalone ? nullptr : other.FDirectory;
  FOwner = other.FOwner;
  FModificationFmt = other.FModificationFmt;
  FSize = other.FSize;
  FCalculatedSize = other.FCalculatedSize;
  FFileName = other.FFileName;
  FDisplayName = other.FDisplayName;
  FINodeBlocks = other.FINodeBlocks;
  FModification = other.FModification;
  FLastAccess = other.FLastAccess;
  FGroup = other.FGroup;
  FIconIndex = other.FIconIndex;
  FIsSymLink = other.FIsSymLink;
  FLinkedFile = standalone ? nullptr : other.FLinkedFile;
  FLinkedByFile = standalone ? nullptr : other.FLinkedByFile;
  FLinkTo = other.FLinkTo;
  FRights = std::make_unique<TRights>(*other.FRights);
  FHumanRights = other.FHumanRights;
  FTerminal = standalone ? nullptr : other.FTerminal;
  FType = other.FType;
  FTags = other.FTags;
  FCyclicLink = other.FCyclicLink;
  FFullFileName = other.FFullFileName;
  FIsHidden = other.FIsHidden;
  FTypeName = other.FTypeName;
  FIsEncrypted = other.FIsEncrypted;
}

std::unique_ptr<TRemoteFile> TRemoteFile::Duplicate(bool standalone) const {
  auto copy = std::make_unique<TRemoteFile>();
  copy->CopyFrom(*this, standalone);
  return copy;
}

bool TRemoteFile::IsTimeShiftingApplicable(TModificationFmt modificationFmt) {
  return modificationFmt == mfFull || modificationFmt == mfYMDHM || modificationFmt == mfMDHM;
}

bool TRemoteFile::IsTimeShiftingApplicable() const { return IsTimeShiftingApplicable(FModificationFmt); }

void TRemoteFile::ShiftTimeInSeconds(TDateTime &dateTime, TModificationFmt modificationFmt, std::int64_t seconds) {
  if (dateTime > 0 && IsTimeShiftingApplicable(modificationFmt)) {
    dateTime += static_cast<double>(seconds) / SecondsPerDay;
  }
}

void TRemoteFile::ShiftTimeInSeconds(std::int64_t seconds) { ShiftTimeInSeconds(FModification, FModificationFmt, seconds); }

void TRemoteFile::Complete() {
  if (FDisplayName.IsEmpty()) {
    FDisplayName = FFileName;
  }
  if (FType == FileTypeDefault && IsDirectory()) {
    FType = FileTypeDirectory;
  }
  if (FIsHidden < 0) {
    FIsHidden = IsUnixHiddenFile(FFileName) ? 1 : 0;
  }
}

void TRemoteFile::SetEncrypted() { FIsEncrypted = true; }

const TRemoteFile *TRemoteFile::Resolve() const {
  const TRemoteFile *current = this;
  for (int guard = 0; current != nullptr && current->FLinkedFile != nullptr && guard < 32; ++guard) {
    current = current->FLinkedFile;
  }
  return current;
}

void TRemoteFile::SetRights(const TRights &rights) { FRights = std::make_unique<TRights>(rights); }
void TRemoteFile::SetRights(std::unique_ptr<TRights> rights) { FRights = std::move(rights); }
void TRemoteFile::SetType(wchar_t type) { FType = type; FIsSymLink = type == FileTypeSymlink || !FLinkTo.IsEmpty(); }
void TRemoteFile::SetModification(TDateTime value) { FModification = ReduceDateTimePrecision(value, FModificationFmt); }
void TRemoteFile::SetListingStr(const UnicodeString &value) { FHumanRights = value; }

int TRemoteFile::Attr() const { return IsDirectory() ? 0040000 : 0100000; }
bool TRemoteFile::BrokenLink() const { return FIsSymLink && FLinkedFile == nullptr && !FLinkTo.IsEmpty(); }
bool TRemoteFile::IsDirectory() const { return FType == FileTypeDirectory; }
bool TRemoteFile::IsParentDirectory() const { return FFileName == ParentDirectory; }
bool TRemoteFile::IsThisDirectory() const { return FFileName == ThisDirectory; }
bool TRemoteFile::IsInaccessibleDirectory() const { return IsDirectory() && FSize < 0; }
bool TRemoteFile::IsHidden() const { return FIsHidden >= 0 ? FIsHidden != 0 : IsUnixHiddenFile(FFileName); }
bool TRemoteFile::HaveFullFileName() const { return !FFullFileName.IsEmpty(); }
wchar_t TRemoteFile::Type() const { return FType; }
std::int64_t TRemoteFile::Size() const { return FCalculatedSize > 0 ? FCalculatedSize : FSize; }
UnicodeString TRemoteFile::RightsStr() const { return FRights ? FRights->Text() : UnicodeString(); }
UnicodeString TRemoteFile::ListingStr() const { return FHumanRights.IsEmpty() ? RightsStr() : FHumanRights; }
UnicodeString TRemoteFile::Extension() const { return UnixExtractFileExt(FFileName); }
UnicodeString TRemoteFile::ModificationStr() const { return linscp::ModificationStr(FModification, FModificationFmt); }
UnicodeString TRemoteFile::UserModificationStr() const { return linscp::UserModificationStr(FModification, FModificationFmt); }
const TRemoteFile *TRemoteFile::LinkedFile() const { return FLinkedFile; }

UnicodeString TRemoteFile::FullFileName() const {
  if (!FFullFileName.IsEmpty()) return FFullFileName;
  if (FDirectory != nullptr) return UnixCombinePaths(FDirectory->Directory(), FFileName);
  return FFileName;
}

void TRemoteFile::LoadTypeInfo(UnicodeString *typeName, int *iconIndex) const {
  if (IsDirectory()) {
    if (typeName != nullptr) *typeName = UnicodeString(L"Directory");
    if (iconIndex != nullptr) *iconIndex = 1;
  } else if (FIsSymLink) {
    if (typeName != nullptr) *typeName = UnicodeString(L"Symbolic link");
    if (iconIndex != nullptr) *iconIndex = 2;
  } else {
    if (typeName != nullptr) *typeName = FileKindFromExtension(FFileName);
    if (iconIndex != nullptr) *iconIndex = FakeFileImageIndex(FFileName, static_cast<unsigned long>(Attr()), typeName);
  }
}

UnicodeString TRemoteFile::TypeName() const {
  if (FTypeName.IsEmpty()) {
    LoadTypeInfo(&FTypeName, &FIconIndex);
  }
  return FTypeName;
}

int TRemoteFile::IconIndex() const {
  if (FIconIndex < 0) {
    UnicodeString ignored;
    LoadTypeInfo(&ignored, &FIconIndex);
  }
  return FIconIndex;
}

TRemoteDirectoryFile::TRemoteDirectoryFile() : TRemoteFile() { SetType(FileTypeDirectory); }

TRemoteParentDirectory::TRemoteParentDirectory(TTerminal *terminal) : TRemoteDirectoryFile() {
  SetFileName(ParentDirectory);
  SetDisplayName(ParentDirectory);
  SetTerminal(terminal);
}

TRemoteFileList::TRemoteFileList() { SetDirectory(RootDirectory); }

void TRemoteFileList::Reset() { Clear(); FTimestamp = 0; }

TRemoteFile *TRemoteFileList::FindFile(const UnicodeString &fileName) const {
  for (int index = 0; index < Count(); ++index) {
    TRemoteFile *file = Files(index);
    if (file != nullptr && SameText(file->FileName(), fileName)) return file;
  }
  return nullptr;
}

void TRemoteFileList::DuplicateTo(TRemoteFileList *copy) const {
  if (copy == nullptr) return;
  copy->Reset();
  copy->SetDirectory(FDirectory);
  copy->SetTimestamp(FTimestamp);
  for (int index = 0; index < Count(); ++index) {
    copy->AddFile(Files(index)->Duplicate(true).release());
  }
}

void TRemoteFileList::AddFile(TRemoteFile *file) {
  if (file == nullptr) return;
  file->SetDirectory(this);
  Add(file);
}

void TRemoteFileList::ExtractFile(TRemoteFile *file) {
  if (file == nullptr) return;
  const int found = IndexOf(file);
  if (found >= 0) {
    items_.erase(items_.begin() + found);
    file->SetDirectory(nullptr);
  }
}

std::unique_ptr<TStrings> TRemoteFileList::CloneStrings(TStrings *list) {
  auto clone = std::make_unique<TStringList>();
  clone->AddStrings(list);
  return clone;
}

bool TRemoteFileList::AnyDirectory(TStrings *list) {
  if (list == nullptr) return false;
  for (const UnicodeString &value : list->ValuesVector()) {
    if (EndsStr(L'/', value) || value == linscp::ParentDirectory || value == linscp::ThisDirectory) return true;
  }
  return false;
}

void TRemoteFileList::SetDirectory(const UnicodeString &value) { FDirectory = UnixIncludeTrailingBackslash(value.IsEmpty() ? RootDirectory : value); }
UnicodeString TRemoteFileList::FullDirectory() const { return FDirectory; }
bool TRemoteFileList::IsRoot() const { return IsUnixRootPath(FDirectory); }
UnicodeString TRemoteFileList::ParentPath() const { return UnixExtractFileDir(UnixExcludeTrailingBackslash(FDirectory)); }
TRemoteFile *TRemoteFileList::ParentDirectoryFile() const { return FindFile(linscp::ParentDirectory); }

std::int64_t TRemoteFileList::TotalSize() const {
  std::int64_t total = 0;
  for (int index = 0; index < Count(); ++index) {
    TRemoteFile *file = Files(index);
    if (file != nullptr && !file->IsDirectory()) total += file->Size();
  }
  return total;
}

TRemoteFile *TRemoteFileList::Files(int index) const { return dynamic_cast<TRemoteFile *>(At(index)); }

TRemoteDirectory::TRemoteDirectory(TTerminal *terminal, TRemoteDirectory *templ) : FTerminal(terminal) {
  if (templ != nullptr) {
    templ->DuplicateTo(this);
    FLoaded = templ->FLoaded;
    FIncludeParentDirectory = templ->FIncludeParentDirectory;
    FIncludeThisDirectory = templ->FIncludeThisDirectory;
  }
}

TRemoteDirectory::~TRemoteDirectory() { ReleaseRelativeDirectories(); }

void TRemoteDirectory::ReleaseRelativeDirectories() {
  FParentDirectory = nullptr;
  FThisDirectory = nullptr;
}

void TRemoteDirectory::Reset() {
  ReleaseRelativeDirectories();
  TRemoteFileList::Reset();
  FLoaded = false;
}

void TRemoteDirectory::SetDirectory(const UnicodeString &value) { TRemoteFileList::SetDirectory(value); }

void TRemoteDirectory::AddFile(TRemoteFile *file) {
  TRemoteFileList::AddFile(file);
  if (file != nullptr) {
    if (file->IsParentDirectory()) FParentDirectory = file;
    if (file->IsThisDirectory()) FThisDirectory = file;
  }
  FLoaded = true;
}

void TRemoteDirectory::DuplicateTo(TRemoteFileList *copy) const {
  TRemoteFileList::DuplicateTo(copy);
  if (auto *directory = dynamic_cast<TRemoteDirectory *>(copy)) {
    directory->FLoaded = FLoaded;
    directory->FIncludeParentDirectory = FIncludeParentDirectory;
    directory->FIncludeThisDirectory = FIncludeThisDirectory;
  }
}

void TRemoteDirectory::SetIncludeParentDirectory(bool value) {
  FIncludeParentDirectory = value;
  if (value && FParentDirectory == nullptr && !IsRoot()) AddFile(new TRemoteParentDirectory(FTerminal));
}

void TRemoteDirectory::SetIncludeThisDirectory(bool value) {
  FIncludeThisDirectory = value;
  if (value && FThisDirectory == nullptr) {
    auto *file = new TRemoteDirectoryFile();
    file->SetFileName(ThisDirectory);
    file->SetDisplayName(ThisDirectory);
    AddFile(file);
  }
}

const UnicodeString &TSynchronizeChecklist::TItem::GetFileName() const {
  return IsRemoteOnly() ? Remote.FileName : Local.FileName;
}

bool TSynchronizeChecklist::TItem::IsRemoteOnly() const { return Action == saDownloadNew || Action == saDeleteRemote; }
bool TSynchronizeChecklist::TItem::IsLocalOnly() const { return Action == saUploadNew || Action == saDeleteLocal; }
bool TSynchronizeChecklist::TItem::HasSize() const { return !IsDirectory || DirectoryHasSize; }
std::int64_t TSynchronizeChecklist::TItem::GetBaseSize() const { return IsRemoteOnly() ? Remote.Size : Local.Size; }
std::int64_t TSynchronizeChecklist::TItem::GetSize() const { return GetSize(Action); }

std::int64_t TSynchronizeChecklist::TItem::GetSize(TAction action) const {
  if (IsItemSizeIrrelevant(action) || !HasSize()) return 0;
  return action == saDownloadNew || action == saDownloadUpdate || action == saDeleteRemote ? Remote.Size : Local.Size;
}

UnicodeString TSynchronizeChecklist::TItem::GetLocalPath() const { return UnixCombinePaths(Local.Directory, Local.FileName); }
UnicodeString TSynchronizeChecklist::TItem::GetRemotePath() const { return UnixCombinePaths(Remote.Directory, Remote.FileName); }
UnicodeString TSynchronizeChecklist::TItem::GetLocalTarget() const { return Local.Directory; }
UnicodeString TSynchronizeChecklist::TItem::GetRemoteTarget() const { return Remote.Directory; }

std::unique_ptr<TStrings> TSynchronizeChecklist::TItem::GetFileList() const {
  auto list = std::make_unique<TStringList>();
  list->Add(GetFileName());
  return list;
}

TSynchronizeChecklist::~TSynchronizeChecklist() {
  for (TItem *item : FList) delete item;
}

void TSynchronizeChecklist::Update(const TItem *item, bool check, TAction action) {
  auto *mutableItem = const_cast<TItem *>(item);
  if (mutableItem != nullptr) {
    mutableItem->Checked = check;
    mutableItem->Action = action;
  }
}

void TSynchronizeChecklist::UpdateDirectorySize(const TItem *item, std::int64_t size) {
  auto *mutableItem = const_cast<TItem *>(item);
  if (mutableItem != nullptr) {
    mutableItem->DirectoryHasSize = true;
    mutableItem->Local.Size = size;
    mutableItem->Remote.Size = size;
  }
}

void TSynchronizeChecklist::Delete(const TItem *item) {
  auto it = std::find(FList.begin(), FList.end(), item);
  if (it != FList.end()) {
    delete *it;
    FList.erase(it);
  }
}

TSynchronizeChecklist::TAction TSynchronizeChecklist::Reverse(TAction action) {
  switch (action) {
  case saUploadNew: return saDownloadNew;
  case saDownloadNew: return saUploadNew;
  case saUploadUpdate: return saDownloadUpdate;
  case saDownloadUpdate: return saUploadUpdate;
  case saDeleteLocal: return saDeleteRemote;
  case saDeleteRemote: return saDeleteLocal;
  case saCustomCommandLocal: return saCustomCommandRemote;
  case saCustomCommandRemote: return saCustomCommandLocal;
  case saNone: return saNone;
  }
  return saNone;
}

bool TSynchronizeChecklist::IsItemSizeIrrelevant(TAction action) { return action == saNone || action == saDeleteLocal || action == saDeleteRemote; }

bool TSynchronizeChecklist::GetNextChecked(int &index, const TItem *&item) const {
  for (int i = index + 1; i < Count(); ++i) {
    if (FList[static_cast<size_t>(i)]->Checked) {
      index = i;
      item = FList[static_cast<size_t>(i)];
      return true;
    }
  }
  return false;
}

void TSynchronizeChecklist::Sort() {
  std::sort(FList.begin(), FList.end(), [](const TItem *left, const TItem *right) { return Compare(left, right) < 0; });
}

void TSynchronizeChecklist::Add(TItem *item) { if (item != nullptr) FList.push_back(item); }
int TSynchronizeChecklist::Count() const { return static_cast<int>(FList.size()); }
int TSynchronizeChecklist::CheckedCount() const { return static_cast<int>(std::count_if(FList.begin(), FList.end(), [](const TItem *item) { return item->Checked; })); }
const TSynchronizeChecklist::TItem *TSynchronizeChecklist::Item(int index) const { return FList.at(static_cast<size_t>(index)); }

int TSynchronizeChecklist::Compare(const TItem *item1, const TItem *item2) {
  if (item1 == item2) return 0;
  if (item1 == nullptr) return -1;
  if (item2 == nullptr) return 1;
  const int directoryCompare = item1->GetFileName().CompareIC(item2->GetFileName());
  if (directoryCompare != 0) return directoryCompare;
  return CompareValue(static_cast<int>(item1->Action), static_cast<int>(item2->Action));
}

TSynchronizeProgress::TSynchronizeProgress(const TSynchronizeChecklist *checklist) : FChecklist(checklist) {}

void TSynchronizeProgress::ItemProcessed(const TSynchronizeChecklist::TItem *checklistItem) { FProcessedSize += ItemSize(checklistItem); }

std::int64_t TSynchronizeProgress::ItemSize(const TSynchronizeChecklist::TItem *checklistItem) const { return checklistItem != nullptr ? checklistItem->GetSize() : 0; }

std::int64_t TSynchronizeProgress::GetProcessed(const TFileOperationProgressType *currentItemOperationProgress) const {
  std::int64_t processed = FProcessedSize;
  if (currentItemOperationProgress != nullptr) {
    processed += currentItemOperationProgress->OperationTransferred();
  }
  return processed;
}

int TSynchronizeProgress::Progress(const TFileOperationProgressType *currentItemOperationProgress) const {
  if (FChecklist == nullptr) return 0;
  if (FTotalSize < 0) {
    FTotalSize = 0;
    for (int index = 0; index < FChecklist->Count(); ++index) FTotalSize += ItemSize(FChecklist->Item(index));
  }
  if (FTotalSize <= 0) return 100;
  return static_cast<int>(std::min<std::int64_t>(100, GetProcessed(currentItemOperationProgress) * 100 / FTotalSize));
}

TDateTime TSynchronizeProgress::TimeLeft(const TFileOperationProgressType *currentItemOperationProgress) const {
  const int progress = Progress(currentItemOperationProgress);
  if (progress <= 0) return 0;
  return static_cast<TDateTime>(100 - progress) / static_cast<TDateTime>(progress);
}

TDateTime ReduceDateTimePrecision(TDateTime dateTime, TModificationFmt precision) {
  if (dateTime <= 0) return dateTime;
  double factor = SecondsPerDay;
  switch (precision) {
  case mfMDHM:
  case mfYMDHM:
    factor = 24.0 * 60.0;
    break;
  case mfMDY:
    factor = 1.0;
    break;
  case mfFull:
    factor = SecondsPerDay;
    break;
  case mfNone:
    return 0;
  }
  return std::floor(dateTime * factor) / factor;
}

TModificationFmt LessDateTimePrecision(TModificationFmt precision1, TModificationFmt precision2) {
  return static_cast<int>(precision1) < static_cast<int>(precision2) ? precision1 : precision2;
}

UnicodeString UserModificationStr(TDateTime dateTime, TModificationFmt precision) { return FormatSimpleDate(dateTime, precision); }
UnicodeString ModificationStr(TDateTime dateTime, TModificationFmt precision) { return FormatSimpleDate(dateTime, precision); }

int FakeFileImageIndex(UnicodeString fileName, unsigned long attrs, UnicodeString *typeName) {
  if ((attrs & 0040000U) != 0U || EndsStr(L'/', fileName)) {
    if (typeName != nullptr) *typeName = UnicodeString(L"Directory");
    return 1;
  }
  if (typeName != nullptr) *typeName = FileKindFromExtension(fileName);
  return 0;
}

UnicodeString FormatMultiFilesToOneConfirmation(const UnicodeString &target, bool unix) {
  const UnicodeString separator = unix ? UnicodeString(L"/") : UnicodeString(L"\\");
  return UnicodeString(L"Multiple files will be placed into ") + UnixIncludeTrailingBackslash(target) + separator;
}

} // namespace linscp
