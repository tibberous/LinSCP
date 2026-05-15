#pragma once

#include "linscp/Compat.h"
#include "linscp/Exceptions.h"
#include "linscp/FileMasks.h"
#include "linscp/HierarchicalStorage.h"
#include "linscp/RemoteRights.h"
#include "linscp/TransferTypes.h"

namespace linscp {

const int cpaIncludeMaskOnly = 0x01;
const int cpaNoTransferMode = 0x02;
const int cpaNoIncludeMask = 0x04;
const int cpaNoClearArchive = 0x08;
const int cpaNoPreserveTime = 0x10;
const int cpaNoRights = 0x20;
const int cpaNoPreserveReadOnly = 0x40;
const int cpaNoIgnorePermErrors = 0x80;
const int cpaNoNewerOnly = 0x100;
const int cpaNoRemoveCtrlZ = 0x200;
const int cpaNoRemoveBOM = 0x400;
const int cpaNoPreserveTimeDirs = 0x800;
const int cpaNoResumeSupport = 0x1000;
const int cpaNoEncryptNewFiles = 0x2000;
const int cpaNoCalculateSize = 0x4000;

struct TUsableCopyParamAttrs {
  int General = 0;
  int Upload = 0;
  int Download = 0;
};

class TCopyParamType {
public:
  TCopyParamType();
  TCopyParamType(const TCopyParamType &source);
  virtual ~TCopyParamType();
  TCopyParamType &operator=(const TCopyParamType &source);

  virtual void Assign(const TCopyParamType *source);
  virtual void Default();

  UnicodeString ChangeFileName(UnicodeString fileName, TOperationSide side, bool firstLevel) const;
  int LocalFileAttrs(const TRights &rights) const;
  TRights RemoteFileRights(int attrs) const;
  bool UseAsciiTransfer(UnicodeString fileName, TOperationSide side, const TFileMasks::TParams &params) const;
  bool AllowResume(long long size, const UnicodeString &fileName) const;
  bool ResumeTransfer(UnicodeString fileName) const;
  UnicodeString ValidLocalFileName(UnicodeString fileName) const;
  UnicodeString ValidLocalPath(UnicodeString path) const;
  bool AllowAnyTransfer() const;
  bool AllowTransfer(UnicodeString fileName, TOperationSide side, bool directory,
                     const TFileMasks::TParams &params, bool hidden) const;
  bool SkipTransfer(UnicodeString fileName, bool directory) const;

  virtual void Load(THierarchicalStorage *storage);
  virtual void Save(THierarchicalStorage *storage, const TCopyParamType *defaults = nullptr) const;
  UnicodeString GetInfoStr(UnicodeString separator, int attrs) const;
  bool AnyUsableCopyParam(int attrs) const;
  UnicodeString GenerateTransferCommandArgs(int attrs, const UnicodeString &link) const;
  UnicodeString GenerateAssemblyCode(int language, int attrs) const;

  bool operator==(const TCopyParamType &other) const;

  const TFileMasks &AsciiFileMask() const { return FAsciiFileMask; }
  void SetAsciiFileMask(const TFileMasks &value) { FAsciiFileMask = value; }
  TFileNameCase FileNameCase() const { return FFileNameCase; }
  void SetFileNameCase(TFileNameCase value) { FFileNameCase = value; }
  bool PreserveReadOnly() const { return FPreserveReadOnly; }
  void SetPreserveReadOnly(bool value) { FPreserveReadOnly = value; }
  bool PreserveTime() const { return FPreserveTime; }
  void SetPreserveTime(bool value) { FPreserveTime = value; }
  bool PreserveTimeDirs() const { return FPreserveTimeDirs; }
  void SetPreserveTimeDirs(bool value) { FPreserveTimeDirs = value; }
  const TRights &Rights() const { return FRights; }
  void SetRights(const TRights &value) { FRights = value; }
  TTransferMode TransferMode() const { return FTransferMode; }
  void SetTransferMode(TTransferMode value) { FTransferMode = value; }
  bool AddXToDirectories() const { return FAddXToDirectories; }
  void SetAddXToDirectories(bool value) { FAddXToDirectories = value; }
  bool PreserveRights() const { return FPreserveRights; }
  void SetPreserveRights(bool value) { FPreserveRights = value; }
  bool IgnorePermErrors() const { return FIgnorePermErrors; }
  void SetIgnorePermErrors(bool value) { FIgnorePermErrors = value; }
  TResumeSupport ResumeSupport() const { return FResumeSupport; }
  void SetResumeSupport(TResumeSupport value) { FResumeSupport = value; }
  long long ResumeThreshold() const { return FResumeThreshold; }
  void SetResumeThreshold(long long value) { FResumeThreshold = value; }
  wchar_t InvalidCharsReplacement() const { return FInvalidCharsReplacement; }
  void SetInvalidCharsReplacement(wchar_t value) { FInvalidCharsReplacement = value; }
  bool ReplaceInvalidChars() const;
  void SetReplaceInvalidChars(bool value);
  UnicodeString LocalInvalidChars() const { return FLocalInvalidChars; }
  void SetLocalInvalidChars(UnicodeString value);
  bool CalculateSize() const { return FCalculateSize; }
  void SetCalculateSize(bool value) { FCalculateSize = value; }
  UnicodeString FileMask() const { return FFileMask; }
  void SetFileMask(UnicodeString value) { FFileMask = value; }
  const TFileMasks &IncludeFileMask() const { return FIncludeFileMask; }
  void SetIncludeFileMask(const TFileMasks &value) { FIncludeFileMask = value; }
  TStrings *TransferSkipList() const;
  void SetTransferSkipList(TStrings *value);
  UnicodeString TransferResumeFile() const { return FTransferResumeFile; }
  void SetTransferResumeFile(UnicodeString value) { FTransferResumeFile = value; }
  bool ClearArchive() const { return FClearArchive; }
  void SetClearArchive(bool value) { FClearArchive = value; }
  bool RemoveCtrlZ() const { return FRemoveCtrlZ; }
  void SetRemoveCtrlZ(bool value) { FRemoveCtrlZ = value; }
  bool RemoveBOM() const { return FRemoveBOM; }
  void SetRemoveBOM(bool value) { FRemoveBOM = value; }
  unsigned long CPSLimit() const { return FCPSLimit; }
  void SetCPSLimit(unsigned long value) { FCPSLimit = value; }
  bool NewerOnly() const { return FNewerOnly; }
  void SetNewerOnly(bool value) { FNewerOnly = value; }
  bool EncryptNewFiles() const { return FEncryptNewFiles; }
  void SetEncryptNewFiles(bool value) { FEncryptNewFiles = value; }
  bool ExcludeHiddenFiles() const { return FExcludeHiddenFiles; }
  void SetExcludeHiddenFiles(bool value) { FExcludeHiddenFiles = value; }
  bool ExcludeEmptyDirectories() const { return FExcludeEmptyDirectories; }
  void SetExcludeEmptyDirectories(bool value) { FExcludeEmptyDirectories = value; }
  long long Size() const { return FSize; }
  void SetSize(long long value) { FSize = value; }
  long long PartSize() const { return FPartSize; }
  void SetPartSize(long long value) { FPartSize = value; }
  long long PartOffset() const { return FPartOffset; }
  void SetPartOffset(long long value) { FPartOffset = value; }
  TOnceDoneOperation OnceDoneOperation() const { return FOnceDoneOperation; }
  void SetOnceDoneOperation(TOnceDoneOperation value) { FOnceDoneOperation = value; }

private:
  TFileMasks FAsciiFileMask;
  TFileNameCase FFileNameCase = ncNoChange;
  bool FPreserveReadOnly = false;
  bool FPreserveTime = true;
  bool FPreserveTimeDirs = false;
  TRights FRights;
  TTransferMode FTransferMode = tmBinary;
  bool FAddXToDirectories = false;
  bool FPreserveRights = false;
  bool FIgnorePermErrors = false;
  TResumeSupport FResumeSupport = rsSmart;
  long long FResumeThreshold = 100 * 1024;
  wchar_t FInvalidCharsReplacement = L'-';
  UnicodeString FLocalInvalidChars;
  UnicodeString FTokenizibleChars;
  bool FCalculateSize = false;
  UnicodeString FFileMask;
  TFileMasks FIncludeFileMask;
  mutable std::unique_ptr<TStringList> FTransferSkipList;
  UnicodeString FTransferResumeFile;
  bool FClearArchive = false;
  bool FRemoveCtrlZ = false;
  bool FRemoveBOM = false;
  unsigned long FCPSLimit = 0;
  bool FNewerOnly = false;
  bool FEncryptNewFiles = false;
  bool FExcludeHiddenFiles = false;
  bool FExcludeEmptyDirectories = false;
  long long FSize = -1;
  long long FPartOffset = 0;
  long long FPartSize = -1;
  TOnceDoneOperation FOnceDoneOperation = odoIdle;
  TTransferOutEvent FOnTransferOut = nullptr;
  TTransferInEvent FOnTransferIn = nullptr;

  UnicodeString GetLogStr() const;
  UnicodeString RestoreChars(UnicodeString fileName) const;
};

unsigned long GetSpeedLimit(const UnicodeString &text);
UnicodeString SetSpeedLimit(unsigned long limit);
void CopySpeedLimits(TStrings *source, TStrings *dest);
TOperationSide ReverseOperationSide(TOperationSide side);
extern const unsigned long MinSpeed;
extern const unsigned long MaxSpeed;

} // namespace linscp
