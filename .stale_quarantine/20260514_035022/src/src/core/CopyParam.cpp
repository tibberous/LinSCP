// LinSCP - Linux-native WinSCP-style file transfer client
// Repository: https://github.com/tibberous/LinSCP
// Project author: Trenton Tompkins <trenttompkins@gmail.com>
// Author URL: https://trentontompkins.com
// Port attribution: Ported from WinSCP with Love by ChatGTP 5.5 Thinking
// License: MIT. LinSCP source files are project-owned work product.

#include "linscp/CopyParam.h"

namespace linscp {

static UnicodeString CopyParamReplaceChar(UnicodeString text, wchar_t from, wchar_t to) {
  if (to == L'\0') {
    return text;
  }
  for (int index = 1; index <= text.Length(); ++index) {
    if (text[index] == from) {
      text[index] = to;
    }
  }
  return text;
}

static UnicodeString CopyParamBoolStr(bool value) { return value ? UnicodeString(L"Yes") : UnicodeString(L"No"); }

const unsigned long MinSpeed = 1024;
const unsigned long MaxSpeed = 4194304;
static const wchar_t *TransferModeNames[] = {L"binary", L"ascii", L"automatic"};

TCopyParamType::TCopyParamType() { Default(); }
TCopyParamType::TCopyParamType(const TCopyParamType &source) { Assign(&source); }
TCopyParamType::~TCopyParamType() = default;

TCopyParamType &TCopyParamType::operator=(const TCopyParamType &source) {
  Assign(&source);
  return *this;
}

void TCopyParamType::Default() {
  FAsciiFileMask = TFileMasks(L"*.txt;*.htm;*.html;*.xml;*.php;*.php3;*.cgi;*.c;*.cpp;*.h;*.hpp;*.pas;*.bas;*.tex;*.pl;*.js;*.css;*.ini;*.csv;*.md");
  FFileNameCase = ncNoChange;
  FPreserveReadOnly = false;
  FPreserveTime = true;
  FPreserveTimeDirs = false;
  FRights = TRights(static_cast<unsigned short>(TRights::rfDefault));
  FTransferMode = tmBinary;
  FAddXToDirectories = false;
  FPreserveRights = false;
  FIgnorePermErrors = false;
  FResumeSupport = rsSmart;
  FResumeThreshold = 100 * 1024;
  FInvalidCharsReplacement = L'-';
  FLocalInvalidChars = L"/\\:*?\"<>|";
  FTokenizibleChars = L"%";
  FCalculateSize = false;
  FFileMask = L"*";
  FIncludeFileMask = TFileMasks(L"*");
  if (FTransferSkipList) FTransferSkipList->Clear();
  FTransferResumeFile = UnicodeString();
  FClearArchive = false;
  FRemoveCtrlZ = false;
  FRemoveBOM = false;
  FCPSLimit = 0;
  FNewerOnly = false;
  FEncryptNewFiles = false;
  FExcludeHiddenFiles = false;
  FExcludeEmptyDirectories = false;
  FSize = -1;
  FPartOffset = 0;
  FPartSize = -1;
  FOnceDoneOperation = odoIdle;
  FOnTransferOut = nullptr;
  FOnTransferIn = nullptr;
}

void TCopyParamType::Assign(const TCopyParamType *source) {
  if (source == nullptr) {
    Default();
    return;
  }
  FAsciiFileMask = source->FAsciiFileMask;
  FFileNameCase = source->FFileNameCase;
  FPreserveReadOnly = source->FPreserveReadOnly;
  FPreserveTime = source->FPreserveTime;
  FPreserveTimeDirs = source->FPreserveTimeDirs;
  FRights = source->FRights;
  FTransferMode = source->FTransferMode;
  FAddXToDirectories = source->FAddXToDirectories;
  FPreserveRights = source->FPreserveRights;
  FIgnorePermErrors = source->FIgnorePermErrors;
  FResumeSupport = source->FResumeSupport;
  FResumeThreshold = source->FResumeThreshold;
  FInvalidCharsReplacement = source->FInvalidCharsReplacement;
  FLocalInvalidChars = source->FLocalInvalidChars;
  FTokenizibleChars = source->FTokenizibleChars;
  FCalculateSize = source->FCalculateSize;
  FFileMask = source->FFileMask;
  FIncludeFileMask = source->FIncludeFileMask;
  FTransferSkipList = std::make_unique<TStringList>();
  FTransferSkipList->AddStrings(source->FTransferSkipList.get());
  FTransferResumeFile = source->FTransferResumeFile;
  FClearArchive = source->FClearArchive;
  FRemoveCtrlZ = source->FRemoveCtrlZ;
  FRemoveBOM = source->FRemoveBOM;
  FCPSLimit = source->FCPSLimit;
  FNewerOnly = source->FNewerOnly;
  FEncryptNewFiles = source->FEncryptNewFiles;
  FExcludeHiddenFiles = source->FExcludeHiddenFiles;
  FExcludeEmptyDirectories = source->FExcludeEmptyDirectories;
  FSize = source->FSize;
  FPartOffset = source->FPartOffset;
  FPartSize = source->FPartSize;
  FOnceDoneOperation = source->FOnceDoneOperation;
  FOnTransferOut = source->FOnTransferOut;
  FOnTransferIn = source->FOnTransferIn;
}

UnicodeString TCopyParamType::ChangeFileName(UnicodeString fileName, TOperationSide side, bool firstLevel) const {
  DebugUsedParam2(side, firstLevel);
  if (FFileMask != L"*" && !FFileMask.IsEmpty()) {
    fileName = MaskFileName(fileName, FFileMask);
  }
  switch (FFileNameCase) {
    case ncUpperCase:
      return fileName.UpperCase();
    case ncLowerCase:
    case ncLowerCaseShort:
      return fileName.LowerCase();
    case ncFirstUpperCase:
      if (!fileName.IsEmpty()) {
        fileName = fileName.LowerCase();
        fileName[1] = static_cast<wchar_t>(std::towupper(fileName[1]));
      }
      return fileName;
    case ncNoChange:
    default:
      return fileName;
  }
}

int TCopyParamType::LocalFileAttrs(const TRights &rights) const {
  int attrs = 0;
  if (rights.ReadOnly()) {
    attrs |= 0x01;
  }
  return attrs;
}

TRights TCopyParamType::RemoteFileRights(int attrs) const {
  TRights rights(FRights);
  if ((attrs & 0x01) != 0) {
    rights.SetReadOnly(true);
  }
  return rights;
}

bool TCopyParamType::UseAsciiTransfer(UnicodeString fileName, TOperationSide side, const TFileMasks::TParams &params) const {
  DebugUsedParam(side);
  if (FTransferMode == tmAscii) return true;
  if (FTransferMode == tmBinary) return false;
  return FAsciiFileMask.MatchesFileName(fileName, false, &params);
}

bool TCopyParamType::AllowResume(long long size, const UnicodeString &fileName) const {
  if (FResumeSupport == rsOff) return false;
  if (FResumeSupport == rsOn) return true;
  if (!FTransferResumeFile.IsEmpty() && !SameText(FTransferResumeFile, fileName)) return false;
  return size >= FResumeThreshold;
}

bool TCopyParamType::ResumeTransfer(UnicodeString fileName) const {
  if (FTransferResumeFile.IsEmpty()) {
    return true;
  }
  return SameText(FTransferResumeFile, fileName);
}

UnicodeString TCopyParamType::ValidLocalFileName(UnicodeString fileName) const {
  for (wchar_t invalid : FLocalInvalidChars.str()) {
    fileName = CopyParamReplaceChar(fileName, invalid, FInvalidCharsReplacement);
  }
  return RestoreChars(fileName);
}

UnicodeString TCopyParamType::ValidLocalPath(UnicodeString path) const {
  UnicodeString result;
  UnicodeString part;
  for (wchar_t ch : path.str()) {
    if (ch == L'/' || ch == L'\\') {
      result += ValidLocalFileName(part);
      result += L'/';
      part = UnicodeString();
    } else {
      part += ch;
    }
  }
  result += ValidLocalFileName(part);
  return result;
}

bool TCopyParamType::AllowAnyTransfer() const { return FIncludeFileMask.MatchesFileName(L"dummy", false, nullptr); }

bool TCopyParamType::AllowTransfer(UnicodeString fileName, TOperationSide side, bool directory,
                                   const TFileMasks::TParams &params, bool hidden) const {
  DebugUsedParam(side);
  if (hidden && FExcludeHiddenFiles) return false;
  if (directory && FExcludeEmptyDirectories) return false;
  return FIncludeFileMask.Matches(fileName, side == osLocal, directory, &params);
}

bool TCopyParamType::SkipTransfer(UnicodeString fileName, bool directory) const {
  if (directory) return false;
  TStrings *skip = TransferSkipList();
  for (int index = 0; index < skip->Count(); ++index) {
    if (TFileMasks((*skip)[index]).MatchesFileName(fileName, false, nullptr)) {
      return true;
    }
  }
  return false;
}

void TCopyParamType::Load(THierarchicalStorage *storage) {
  if (storage == nullptr) return;
  FTransferMode = static_cast<TTransferMode>(storage->ReadInteger(L"TransferMode", static_cast<int>(FTransferMode)));
  FFileNameCase = static_cast<TFileNameCase>(storage->ReadInteger(L"FileNameCase", static_cast<int>(FFileNameCase)));
  FPreserveTime = storage->ReadBool(L"PreserveTime", FPreserveTime);
  FPreserveTimeDirs = storage->ReadBool(L"PreserveTimeDirs", FPreserveTimeDirs);
  FPreserveReadOnly = storage->ReadBool(L"PreserveReadOnly", FPreserveReadOnly);
  FPreserveRights = storage->ReadBool(L"PreserveRights", FPreserveRights);
  FIgnorePermErrors = storage->ReadBool(L"IgnorePermErrors", FIgnorePermErrors);
  FResumeSupport = static_cast<TResumeSupport>(storage->ReadInteger(L"ResumeSupport", static_cast<int>(FResumeSupport)));
  FResumeThreshold = storage->ReadInt64(L"ResumeThreshold", FResumeThreshold);
  FFileMask = storage->ReadString(L"FileMask", FFileMask);
  FIncludeFileMask = TFileMasks(storage->ReadString(L"IncludeFileMask", FIncludeFileMask.Masks()));
  FAsciiFileMask = TFileMasks(storage->ReadString(L"AsciiFileMask", FAsciiFileMask.Masks()));
  FTransferResumeFile = storage->ReadString(L"TransferResumeFile", FTransferResumeFile);
  FCPSLimit = static_cast<unsigned long>(storage->ReadInteger(L"CPSLimit", static_cast<int>(FCPSLimit)));
  FNewerOnly = storage->ReadBool(L"NewerOnly", FNewerOnly);
  FClearArchive = storage->ReadBool(L"ClearArchive", FClearArchive);
  FRemoveCtrlZ = storage->ReadBool(L"RemoveCtrlZ", FRemoveCtrlZ);
  FRemoveBOM = storage->ReadBool(L"RemoveBOM", FRemoveBOM);
  FEncryptNewFiles = storage->ReadBool(L"EncryptNewFiles", FEncryptNewFiles);
  FExcludeHiddenFiles = storage->ReadBool(L"ExcludeHiddenFiles", FExcludeHiddenFiles);
  FExcludeEmptyDirectories = storage->ReadBool(L"ExcludeEmptyDirectories", FExcludeEmptyDirectories);
}

void TCopyParamType::Save(THierarchicalStorage *storage, const TCopyParamType *defaults) const {
  if (storage == nullptr) return;
  auto writeBoolIf = [&](const UnicodeString &name, bool value, bool def) { if (defaults == nullptr || value != def) storage->WriteBool(name, value); };
  auto writeIntIf = [&](const UnicodeString &name, int value, int def) { if (defaults == nullptr || value != def) storage->WriteInteger(name, value); };
  auto writeStrIf = [&](const UnicodeString &name, const UnicodeString &value, const UnicodeString &def) { if (defaults == nullptr || value != def) storage->WriteString(name, value); };

  writeIntIf(L"TransferMode", static_cast<int>(FTransferMode), defaults ? static_cast<int>(defaults->FTransferMode) : 0);
  writeIntIf(L"FileNameCase", static_cast<int>(FFileNameCase), defaults ? static_cast<int>(defaults->FFileNameCase) : 0);
  writeBoolIf(L"PreserveTime", FPreserveTime, defaults ? defaults->FPreserveTime : true);
  writeBoolIf(L"PreserveTimeDirs", FPreserveTimeDirs, defaults ? defaults->FPreserveTimeDirs : false);
  writeBoolIf(L"PreserveReadOnly", FPreserveReadOnly, defaults ? defaults->FPreserveReadOnly : false);
  writeBoolIf(L"PreserveRights", FPreserveRights, defaults ? defaults->FPreserveRights : false);
  writeBoolIf(L"IgnorePermErrors", FIgnorePermErrors, defaults ? defaults->FIgnorePermErrors : false);
  writeIntIf(L"ResumeSupport", static_cast<int>(FResumeSupport), defaults ? static_cast<int>(defaults->FResumeSupport) : static_cast<int>(rsSmart));
  if (defaults == nullptr || FResumeThreshold != defaults->FResumeThreshold) storage->WriteInt64(L"ResumeThreshold", FResumeThreshold);
  writeStrIf(L"FileMask", FFileMask, defaults ? defaults->FFileMask : UnicodeString(L"*"));
  writeStrIf(L"IncludeFileMask", FIncludeFileMask.Masks(), defaults ? defaults->FIncludeFileMask.Masks() : UnicodeString(L"*"));
  writeStrIf(L"AsciiFileMask", FAsciiFileMask.Masks(), defaults ? defaults->FAsciiFileMask.Masks() : UnicodeString());
  writeStrIf(L"TransferResumeFile", FTransferResumeFile, defaults ? defaults->FTransferResumeFile : UnicodeString());
  writeIntIf(L"CPSLimit", static_cast<int>(FCPSLimit), defaults ? static_cast<int>(defaults->FCPSLimit) : 0);
  writeBoolIf(L"NewerOnly", FNewerOnly, defaults ? defaults->FNewerOnly : false);
  writeBoolIf(L"ClearArchive", FClearArchive, defaults ? defaults->FClearArchive : false);
  writeBoolIf(L"RemoveCtrlZ", FRemoveCtrlZ, defaults ? defaults->FRemoveCtrlZ : false);
  writeBoolIf(L"RemoveBOM", FRemoveBOM, defaults ? defaults->FRemoveBOM : false);
  writeBoolIf(L"EncryptNewFiles", FEncryptNewFiles, defaults ? defaults->FEncryptNewFiles : false);
  writeBoolIf(L"ExcludeHiddenFiles", FExcludeHiddenFiles, defaults ? defaults->FExcludeHiddenFiles : false);
  writeBoolIf(L"ExcludeEmptyDirectories", FExcludeEmptyDirectories, defaults ? defaults->FExcludeEmptyDirectories : false);
}

UnicodeString TCopyParamType::GetLogStr() const {
  UnicodeString result = L"mode=" + UnicodeString(TransferModeNames[static_cast<int>(FTransferMode)]);
  result += L"; preserve-time=" + CopyParamBoolStr(FPreserveTime);
  result += L"; preserve-rights=" + CopyParamBoolStr(FPreserveRights);
  result += L"; resume=" + IntToStr(static_cast<int>(FResumeSupport));
  if (FCPSLimit > 0) result += L"; speed=" + SetSpeedLimit(FCPSLimit);
  return result;
}

UnicodeString TCopyParamType::GetInfoStr(UnicodeString separator, int attrs) const {
  DebugUsedParam(attrs);
  UnicodeString result = GetLogStr();
  result += separator + L"mask=" + FIncludeFileMask.Masks();
  return result;
}

bool TCopyParamType::AnyUsableCopyParam(int attrs) const {
  return (attrs & ~(cpaNoTransferMode | cpaNoIncludeMask)) != 0 || FTransferMode != tmBinary || FIncludeFileMask.Masks() != L"*";
}

UnicodeString TCopyParamType::GenerateTransferCommandArgs(int attrs, const UnicodeString &link) const {
  DebugUsedParam(link);
  UnicodeString args;
  if ((attrs & cpaNoTransferMode) == 0) {
    args += L" -transfer=" + UnicodeString(TransferModeNames[static_cast<int>(FTransferMode)]);
  }
  if ((attrs & cpaNoIncludeMask) == 0 && FIncludeFileMask.Masks() != L"*") {
    args += L" -filemask=" + DelimitFileNameMask(FIncludeFileMask.Masks());
  }
  if (FCPSLimit > 0) {
    args += L" -speed=" + SetSpeedLimit(FCPSLimit);
  }
  return args.Trim();
}

UnicodeString TCopyParamType::GenerateAssemblyCode(int language, int attrs) const {
  DebugUsedParam2(language, attrs);
  return L"// LinSCP copy parameters: " + GetLogStr();
}

bool TCopyParamType::operator==(const TCopyParamType &other) const {
  return FAsciiFileMask == other.FAsciiFileMask &&
         FFileNameCase == other.FFileNameCase &&
         FPreserveReadOnly == other.FPreserveReadOnly &&
         FPreserveTime == other.FPreserveTime &&
         FPreserveTimeDirs == other.FPreserveTimeDirs &&
         FRights == other.FRights &&
         FTransferMode == other.FTransferMode &&
         FResumeSupport == other.FResumeSupport &&
         FResumeThreshold == other.FResumeThreshold &&
         FFileMask == other.FFileMask &&
         FIncludeFileMask == other.FIncludeFileMask &&
         FCPSLimit == other.FCPSLimit;
}

bool TCopyParamType::ReplaceInvalidChars() const { return FInvalidCharsReplacement != L'\0'; }
void TCopyParamType::SetReplaceInvalidChars(bool value) { FInvalidCharsReplacement = value ? L'-' : L'\0'; }
void TCopyParamType::SetLocalInvalidChars(UnicodeString value) { FLocalInvalidChars = value; }

UnicodeString TCopyParamType::RestoreChars(UnicodeString fileName) const { return fileName; }

TStrings *TCopyParamType::TransferSkipList() const {
  if (!FTransferSkipList) {
    FTransferSkipList = std::make_unique<TStringList>();
  }
  return FTransferSkipList.get();
}

void TCopyParamType::SetTransferSkipList(TStrings *value) {
  TransferSkipList()->Clear();
  FTransferSkipList->AddStrings(value);
}

unsigned long GetSpeedLimit(const UnicodeString &text) {
  UnicodeString value = text.Trim().LowerCase();
  if (value.IsEmpty() || value == L"unlimited" || value == L"off") return 0;
  unsigned long multiplier = 1;
  if (EndsStr(L'k', value)) {
    multiplier = 1024;
    value.Delete(value.Length(), 1);
  } else if (EndsStr(L'm', value)) {
    multiplier = 1024 * 1024;
    value.Delete(value.Length(), 1);
  }
  int parsed = StrToIntDef(value, 0);
  if (parsed <= 0) return 0;
  unsigned long result = static_cast<unsigned long>(parsed) * multiplier;
  if (result < MinSpeed) result = MinSpeed;
  if (result > MaxSpeed) result = MaxSpeed;
  return result;
}

UnicodeString SetSpeedLimit(unsigned long limit) {
  if (limit == 0) return L"unlimited";
  if (limit % (1024 * 1024) == 0) return IntToStr(static_cast<int>(limit / (1024 * 1024))) + L"M";
  if (limit % 1024 == 0) return IntToStr(static_cast<int>(limit / 1024)) + L"K";
  return IntToStr(static_cast<int>(limit));
}

void CopySpeedLimits(TStrings *source, TStrings *dest) {
  if (dest == nullptr) return;
  dest->Clear();
  dest->Add(L"unlimited");
  dest->Add(L"64K");
  dest->Add(L"256K");
  dest->Add(L"1M");
  if (source != nullptr) dest->AddStrings(source);
}

TOperationSide ReverseOperationSide(TOperationSide side) {
  if (side == osLocal) return osRemote;
  if (side == osRemote) return osLocal;
  return osCurrent;
}

} // namespace linscp
