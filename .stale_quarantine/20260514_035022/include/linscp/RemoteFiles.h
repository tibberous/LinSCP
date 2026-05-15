#pragma once

#include "linscp/Compat.h"
#include "linscp/FileOperationProgress.h"
#include "linscp/RemotePaths.h"
#include "linscp/RemoteRights.h"
#include "linscp/RemoteTokens.h"
#include "linscp/TerminalFwd.h"

#include <cstdint>
#include <memory>
#include <vector>

namespace linscp {

enum TModificationFmt { mfNone, mfMDHM, mfYMDHM, mfMDY, mfFull };

class TRemoteFileList;
class THierarchicalStorage;

class TRemoteFile : public TPersistent {
public:
  explicit TRemoteFile(TRemoteFile *linkedByFile = nullptr);
  TRemoteFile(const TRemoteFile &other);
  TRemoteFile &operator=(const TRemoteFile &other);
  ~TRemoteFile() override;

  std::unique_ptr<TRemoteFile> Duplicate(bool standalone = true) const;
  void ShiftTimeInSeconds(std::int64_t seconds);
  bool IsTimeShiftingApplicable() const;
  void Complete();
  void SetEncrypted();
  const TRemoteFile *Resolve() const;
  void SetRights(const TRights &rights);
  void SetRights(std::unique_ptr<TRights> rights);
  void SetType(wchar_t type);
  void SetModification(TDateTime value);
  void SetListingStr(const UnicodeString &value);
  void SetTerminal(TTerminal *terminal) { FTerminal = terminal; }
  void SetDirectory(TRemoteFileList *directory) { FDirectory = directory; }
  void SetIsHidden(bool value) { FIsHidden = value ? 1 : 0; }
  void SetLinkedFile(TRemoteFile *file) { FLinkedFile = file; }
  void SetLinkTo(const UnicodeString &value) { FLinkTo = value; FIsSymLink = !value.IsEmpty(); }
  void SetFullFileName(const UnicodeString &value) { FFullFileName = value; }

  static bool IsTimeShiftingApplicable(TModificationFmt modificationFmt);
  static void ShiftTimeInSeconds(TDateTime &dateTime, TModificationFmt modificationFmt, std::int64_t seconds);

  int Attr() const;
  bool BrokenLink() const;
  bool IsDirectory() const;
  bool IsParentDirectory() const;
  bool IsThisDirectory() const;
  bool IsInaccessibleDirectory() const;
  bool IsHidden() const;
  bool HaveFullFileName() const;
  bool IsEncrypted() const { return FIsEncrypted; }
  wchar_t Type() const;
  std::int64_t Size() const;
  UnicodeString RightsStr() const;
  UnicodeString ListingStr() const;
  UnicodeString FullFileName() const;
  UnicodeString Extension() const;
  UnicodeString TypeName() const;
  UnicodeString ModificationStr() const;
  UnicodeString UserModificationStr() const;
  int IconIndex() const;
  const TRemoteFile *LinkedFile() const;

  TRemoteFileList *Directory() const { return FDirectory; }
  const TRemoteToken &Owner() const { return FOwner; }
  void SetOwner(const TRemoteToken &value) { FOwner = value; }
  const TRemoteToken &Group() const { return FGroup; }
  void SetGroup(const TRemoteToken &value) { FGroup = value; }
  TModificationFmt ModificationFmt() const { return FModificationFmt; }
  void SetModificationFmt(TModificationFmt value) { FModificationFmt = value; }
  void SetSize(std::int64_t value) { FSize = value; }
  std::int64_t CalculatedSize() const { return FCalculatedSize; }
  void SetCalculatedSize(std::int64_t value) { FCalculatedSize = value; }
  const UnicodeString &FileName() const { return FFileName; }
  void SetFileName(const UnicodeString &value) { FFileName = value; }
  const UnicodeString &DisplayName() const { return FDisplayName; }
  void SetDisplayName(const UnicodeString &value) { FDisplayName = value; }
  int INodeBlocks() const { return FINodeBlocks; }
  void SetINodeBlocks(int value) { FINodeBlocks = value; }
  TDateTime Modification() const { return FModification; }
  TDateTime LastAccess() const { return FLastAccess; }
  void SetLastAccess(TDateTime value) { FLastAccess = value; }
  bool IsSymLink() const { return FIsSymLink; }
  const UnicodeString &LinkTo() const { return FLinkTo; }
  TRights *Rights() const { return FRights.get(); }
  const UnicodeString &HumanRights() const { return FHumanRights; }
  void SetHumanRights(const UnicodeString &value) { FHumanRights = value; }
  TTerminal *Terminal() const { return FTerminal; }
  const UnicodeString &Tags() const { return FTags; }
  void SetTags(const UnicodeString &value) { FTags = value; }

private:
  void CopyFrom(const TRemoteFile &other, bool standalone);
  void LoadTypeInfo(UnicodeString *typeName, int *iconIndex) const;

  TRemoteFileList *FDirectory = nullptr;
  TRemoteToken FOwner;
  TModificationFmt FModificationFmt = mfNone;
  std::int64_t FSize = 0;
  std::int64_t FCalculatedSize = 0;
  UnicodeString FFileName;
  UnicodeString FDisplayName;
  int FINodeBlocks = 0;
  TDateTime FModification = 0;
  TDateTime FLastAccess = 0;
  TRemoteToken FGroup;
  mutable int FIconIndex = -1;
  bool FIsSymLink = false;
  TRemoteFile *FLinkedFile = nullptr;
  TRemoteFile *FLinkedByFile = nullptr;
  UnicodeString FLinkTo;
  std::unique_ptr<TRights> FRights;
  UnicodeString FHumanRights;
  TTerminal *FTerminal = nullptr;
  wchar_t FType = FileTypeDefault;
  UnicodeString FTags;
  bool FCyclicLink = false;
  UnicodeString FFullFileName;
  int FIsHidden = -1;
  mutable UnicodeString FTypeName;
  bool FIsEncrypted = false;
};

class TRemoteDirectoryFile : public TRemoteFile {
public:
  TRemoteDirectoryFile();
};

class TRemoteParentDirectory : public TRemoteDirectoryFile {
public:
  explicit TRemoteParentDirectory(TTerminal *terminal = nullptr);
};

class TRemoteFileList : public TObjectList {
public:
  TRemoteFileList();
  ~TRemoteFileList() override = default;

  void Reset();
  TRemoteFile *FindFile(const UnicodeString &fileName) const;
  virtual void DuplicateTo(TRemoteFileList *copy) const;
  virtual void AddFile(TRemoteFile *file);
  virtual void ExtractFile(TRemoteFile *file);

  static std::unique_ptr<TStrings> CloneStrings(TStrings *list);
  static bool AnyDirectory(TStrings *list);

  void SetDirectory(const UnicodeString &value);
  const UnicodeString &Directory() const { return FDirectory; }
  UnicodeString FullDirectory() const;
  bool IsRoot() const;
  UnicodeString ParentPath() const;
  std::int64_t TotalSize() const;
  TRemoteFile *ParentDirectoryFile() const;
  TRemoteFile *Files(int index) const;
  TDateTime Timestamp() const { return FTimestamp; }
  void SetTimestamp(TDateTime value) { FTimestamp = value; }

protected:
  UnicodeString FDirectory;
  TDateTime FTimestamp = 0;
};

class TRemoteDirectory : public TRemoteFileList {
public:
  TRemoteDirectory(TTerminal *terminal = nullptr, TRemoteDirectory *templ = nullptr);
  ~TRemoteDirectory() override;

  void Reset();
  void SetDirectory(const UnicodeString &value);
  void AddFile(TRemoteFile *file) override;
  void DuplicateTo(TRemoteFileList *copy) const override;
  void ReleaseRelativeDirectories();
  bool Loaded() const { return FLoaded; }
  void SetIncludeParentDirectory(bool value);
  void SetIncludeThisDirectory(bool value);
  bool IncludeParentDirectory() const { return FIncludeParentDirectory; }
  bool IncludeThisDirectory() const { return FIncludeThisDirectory; }

private:
  TTerminal *FTerminal = nullptr;
  bool FLoaded = false;
  bool FIncludeParentDirectory = true;
  bool FIncludeThisDirectory = false;
  TRemoteFile *FParentDirectory = nullptr;
  TRemoteFile *FThisDirectory = nullptr;
};

class TSynchronizeChecklist {
public:
  enum TAction {
    saNone,
    saUploadNew,
    saDownloadNew,
    saUploadUpdate,
    saDownloadUpdate,
    saDeleteLocal,
    saDeleteRemote,
    saCustomCommandLocal,
    saCustomCommandRemote
  };

  struct TItem {
    struct TFileInfo {
      UnicodeString FileName;
      UnicodeString Directory;
      TDateTime Modification = 0;
      TModificationFmt ModificationFmt = mfNone;
      std::int64_t Size = 0;
    };

    TAction Action = saNone;
    bool IsDirectory = false;
    TFileInfo Local;
    TFileInfo Remote;
    int ImageIndex = -1;
    bool Checked = true;
    TRemoteFile *RemoteFile = nullptr;
    bool DirectoryHasSize = false;

    const UnicodeString &GetFileName() const;
    bool IsRemoteOnly() const;
    bool IsLocalOnly() const;
    bool HasSize() const;
    std::int64_t GetBaseSize() const;
    std::int64_t GetSize() const;
    std::int64_t GetSize(TAction action) const;
    UnicodeString GetLocalPath() const;
    UnicodeString GetRemotePath() const;
    UnicodeString GetLocalTarget() const;
    UnicodeString GetRemoteTarget() const;
    std::unique_ptr<TStrings> GetFileList() const;
  };

  ~TSynchronizeChecklist();
  void Update(const TItem *item, bool check, TAction action);
  void UpdateDirectorySize(const TItem *item, std::int64_t size);
  void Delete(const TItem *item);
  static TAction Reverse(TAction action);
  static bool IsItemSizeIrrelevant(TAction action);
  bool GetNextChecked(int &index, const TItem *&item) const;
  void Sort();
  void Add(TItem *item);
  int Count() const;
  int CheckedCount() const;
  const TItem *Item(int index) const;
  static int Compare(const TItem *item1, const TItem *item2);

private:
  std::vector<TItem *> FList;
};

class TSynchronizeProgress {
public:
  explicit TSynchronizeProgress(const TSynchronizeChecklist *checklist);
  void ItemProcessed(const TSynchronizeChecklist::TItem *checklistItem);
  int Progress(const TFileOperationProgressType *currentItemOperationProgress) const;
  TDateTime TimeLeft(const TFileOperationProgressType *currentItemOperationProgress) const;

private:
  const TSynchronizeChecklist *FChecklist = nullptr;
  mutable std::int64_t FTotalSize = -1;
  std::int64_t FProcessedSize = 0;

  std::int64_t ItemSize(const TSynchronizeChecklist::TItem *checklistItem) const;
  std::int64_t GetProcessed(const TFileOperationProgressType *currentItemOperationProgress) const;
};

TDateTime ReduceDateTimePrecision(TDateTime dateTime, TModificationFmt precision);
TModificationFmt LessDateTimePrecision(TModificationFmt precision1, TModificationFmt precision2);
UnicodeString UserModificationStr(TDateTime dateTime, TModificationFmt precision);
UnicodeString ModificationStr(TDateTime dateTime, TModificationFmt precision);
int FakeFileImageIndex(UnicodeString fileName, unsigned long attrs = 0, UnicodeString *typeName = nullptr);
UnicodeString FormatMultiFilesToOneConfirmation(const UnicodeString &target, bool unix);

} // namespace linscp
