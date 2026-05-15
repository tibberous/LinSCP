// LinSCP - Linux-native WinSCP-style file transfer client
// Repository: https://github.com/tibberous/LinSCP
// Project author: Trenton Tompkins <trenttompkins@gmail.com>
// Author URL: https://trentontompkins.com
// Port attribution: Ported from WinSCP with Love by ChatGTP 5.5 Thinking
// License: MIT. LinSCP source files are project-owned work product.

#include "linscp/SessionInfo.h"
#include "linscp/Configuration.h"

#include <algorithm>

namespace linscp {
namespace {

UnicodeString LongLongToStr(long long value) { return UnicodeString(std::to_wstring(value)); }

UnicodeString DateTimeToText(TDateTime value) {
  if (value == 0.0) {
    return StandardTimestamp();
  }
  return UnicodeString(std::to_wstring(value));
}

const wchar_t *ActionName(TLogAction action) {
  switch (action) {
  case laUpload: return L"upload";
  case laDownload: return L"download";
  case laTouch: return L"touch";
  case laChmod: return L"chmod";
  case laMkdir: return L"mkdir";
  case laRm: return L"rm";
  case laMv: return L"mv";
  case laCp: return L"cp";
  case laCall: return L"call";
  case laLs: return L"ls";
  case laStat: return L"stat";
  case laChecksum: return L"checksum";
  case laCwd: return L"cwd";
  case laDifference: return L"difference";
  }
  return L"action";
}

UnicodeString LinePrefix(TLogLineType type) {
  switch (type) {
  case llOutput: return L"output";
  case llInput: return L"input";
  case llStdError: return L"stderr";
  case llMessage: return L"message";
  case llException: return L"exception";
  }
  return L"line";
}

} // namespace

UnicodeString DoXmlEscape(UnicodeString str, bool newLine) {
  for (int index = 1; index <= str.Length(); ++index) {
    UnicodeString repl;
    const wchar_t ch = str[index];
    switch (ch) {
    case L'\0': case L'\x01': case L'\x02': case L'\x03': case L'\x04':
    case L'\x05': case L'\x06': case L'\x07': case L'\x08': case L'\x0B':
    case L'\x0C': case L'\x0E': case L'\x0F': case L'\x10': case L'\x11':
    case L'\x12': case L'\x13': case L'\x14': case L'\x15': case L'\x16':
    case L'\x17': case L'\x18': case L'\x19': case L'\x1A': case L'\x1B':
    case L'\x1C': case L'\x1D': case L'\x1E': case L'\x1F':
      repl = L"#x" + ByteToHex(static_cast<unsigned char>(ch)) + L";";
      break;
    case L'\xFFFE': case L'\xFFFF':
      repl = L"#x" + CharToHex(ch) + L";";
      break;
    case L'&': repl = L"amp;"; break;
    case L'>': repl = L"gt;"; break;
    case L'<': repl = L"lt;"; break;
    case L'\"': repl = L"quot;"; break;
    case L'\n':
      if (newLine) { repl = L"#10;"; }
      break;
    case L'\r':
      str.Delete(index, 1);
      --index;
      break;
    default:
      break;
    }
    if (!repl.IsEmpty()) {
      str[index] = L'&';
      str.Insert(repl, index + 1);
      index += repl.Length();
    }
  }
  return str;
}

UnicodeString XmlEscape(UnicodeString Str) { return DoXmlEscape(Str, false); }
UnicodeString XmlAttributeEscape(UnicodeString Str) { return DoXmlEscape(Str, true); }

TSessionInfo::TSessionInfo()
    : LoginTime(0.0), CertificateVerifiedManually(false) {}

TFileSystemInfo::TFileSystemInfo() {
  std::fill(std::begin(IsCapable), std::end(IsCapable), false);
}

class TSessionActionRecord {
public:
  enum TState { Opened, Committed, RolledBack, Cancelled };

  TSessionActionRecord(TActionLog *log, TLogAction action)
      : FLog(log), FAction(action), FState(Opened), FRecursive(false) {
    FLog->AddPendingAction(this);
  }

  void Restart() {
    FState = Opened;
    FRecursive = false;
    FNames.clear();
    FValues.clear();
    FErrorMessages.reset();
  }

  bool Record() {
    if (FState == Opened) {
      return false;
    }
    if (FState == Cancelled) {
      delete this;
      return true;
    }
    UnicodeString attrs;
    if (FRecursive) {
      attrs = L" recursive=\"true\"";
    }
    FLog->AddIndented(L"<" + UnicodeString(ActionName(FAction)) + attrs + L">");
    for (size_t i = 0; i < FNames.size(); ++i) {
      if (FValues[i].IsEmpty()) {
        FLog->AddIndented(L"  <" + FNames[i] + L" />");
      } else {
        FLog->AddIndented(L"  <" + FNames[i] + L" value=\"" + XmlAttributeEscape(FValues[i]) + L"\" />");
      }
    }
    if (FState == RolledBack) {
      if (FErrorMessages && FErrorMessages->Count() > 0) {
        FLog->AddIndented(L"  <result success=\"false\">");
        FLog->AddMessages(L"    ", FErrorMessages.get());
        FLog->AddIndented(L"  </result>");
      } else {
        FLog->AddIndented(L"  <result success=\"false\" />");
      }
    } else {
      FLog->AddIndented(L"  <result success=\"true\" />");
    }
    FLog->AddIndented(L"</" + UnicodeString(ActionName(FAction)) + L">");
    delete this;
    return true;
  }

  void Commit() { Close(Committed); }
  void Rollback(Exception *E) {
    FErrorMessages.reset(ExceptionToMoreMessages(E));
    Close(RolledBack);
  }
  void Cancel() { Close(Cancelled); }
  void FileName(const UnicodeString &value) { Parameter(L"filename", value); }
  void Destination(const UnicodeString &value) { Parameter(L"destination", value); }
  void Size(long long value) { Parameter(L"size", LongLongToStr(value)); }
  void Rights(const TRights &rights) { Parameter(L"permissions", rights.Text); }
  void Modification(const TDateTime &dateTime) { Parameter(L"modification", DateTimeToText(dateTime)); }
  void Recursive() { FRecursive = true; }
  void Command(const UnicodeString &command) { Parameter(L"command", command); }
  void AddOutput(const UnicodeString &output, bool stdError) { Parameter(stdError ? L"erroroutput" : L"output", output); }
  void ExitCode(int exitCode) { Parameter(L"exitcode", IntToStr(exitCode)); }
  void Checksum(const UnicodeString &alg, const UnicodeString &checksum) {
    Parameter(L"algorithm", alg);
    Parameter(L"checksum", checksum);
  }
  void Cwd(const UnicodeString &path) { Parameter(L"destination", path); }
  void FileList(TRemoteFileList *fileList) {
    DebugUsedParam(fileList);
    Parameter(L"files", L"deferred");
  }
  void File(TRemoteFile *file) {
    DebugUsedParam(file);
    Parameter(L"file", L"deferred");
  }
  void Difference(const TSynchronizeChecklist::TItem *item) {
    if (item != nullptr) {
      Parameter(L"local", item->Local);
      Parameter(L"remote", item->Remote);
      Parameter(L"action", item->Action);
    }
  }

private:
  void Close(TState state) {
    FState = state;
    FLog->RecordPendingActions();
  }

  void Parameter(const UnicodeString &name, const UnicodeString &value) {
    for (size_t i = 0; i < FNames.size(); ++i) {
      if (FNames[i] == name) {
        FValues[i] = value;
        return;
      }
    }
    FNames.push_back(name);
    FValues.push_back(value);
  }

  TActionLog *FLog;
  TLogAction FAction;
  TState FState;
  bool FRecursive;
  std::unique_ptr<TStrings> FErrorMessages;
  std::vector<UnicodeString> FNames;
  std::vector<UnicodeString> FValues;
};

TSessionAction::TSessionAction(TActionLog *Log, TLogAction Action)
    : FRecord(nullptr), FCancelled(false) {
  if (Log != nullptr && Log->FLogging) {
    FRecord = new TSessionActionRecord(Log, Action);
  }
}

TSessionAction::~TSessionAction() {
  if (FRecord != nullptr) {
    TSessionActionRecord *record = FRecord;
    FRecord = nullptr;
    record->Commit();
  }
}

void TSessionAction::Restart() { if (FRecord != nullptr) { FRecord->Restart(); } }
void TSessionAction::Rollback(Exception *E) {
  if (FRecord != nullptr) {
    TSessionActionRecord *record = FRecord;
    FRecord = nullptr;
    record->Rollback(E);
  }
}
void TSessionAction::Cancel() {
  if (FRecord != nullptr) {
    TSessionActionRecord *record = FRecord;
    FRecord = nullptr;
    FCancelled = true;
    record->Cancel();
  }
}
bool TSessionAction::IsValid() { return !FCancelled; }

TFileSessionAction::TFileSessionAction(TActionLog *Log, TLogAction Action) : TSessionAction(Log, Action) {}
TFileSessionAction::TFileSessionAction(TActionLog *Log, TLogAction Action, const UnicodeString &FileName)
    : TSessionAction(Log, Action) { this->FileName(FileName); }
void TFileSessionAction::FileName(const UnicodeString &FileNameValue) { if (FRecord != nullptr) { FRecord->FileName(FileNameValue); } }

TFileLocationSessionAction::TFileLocationSessionAction(TActionLog *Log, TLogAction Action)
    : TFileSessionAction(Log, Action) {}
TFileLocationSessionAction::TFileLocationSessionAction(TActionLog *Log, TLogAction Action, const UnicodeString &FileName)
    : TFileSessionAction(Log, Action, FileName) {}
void TFileLocationSessionAction::Destination(const UnicodeString &DestinationValue) { if (FRecord != nullptr) { FRecord->Destination(DestinationValue); } }

TTransferSessionAction::TTransferSessionAction(TActionLog *Log, TLogAction Action) : TFileLocationSessionAction(Log, Action) {}
void TTransferSessionAction::Size(long long SizeValue) { if (FRecord != nullptr) { FRecord->Size(SizeValue); } }
TUploadSessionAction::TUploadSessionAction(TActionLog *Log) : TTransferSessionAction(Log, laUpload) {}
TDownloadSessionAction::TDownloadSessionAction(TActionLog *Log) : TTransferSessionAction(Log, laDownload) {}

TChmodSessionAction::TChmodSessionAction(TActionLog *Log, const UnicodeString &FileName) : TFileSessionAction(Log, laChmod, FileName) {}
TChmodSessionAction::TChmodSessionAction(TActionLog *Log, const UnicodeString &FileName, const TRights &RightsValue)
    : TFileSessionAction(Log, laChmod, FileName) { Rights(RightsValue); }
void TChmodSessionAction::Rights(const TRights &RightsValue) { if (FRecord != nullptr) { FRecord->Rights(RightsValue); } }
void TChmodSessionAction::Recursive() { if (FRecord != nullptr) { FRecord->Recursive(); } }

TTouchSessionAction::TTouchSessionAction(TActionLog *Log, const UnicodeString &FileName, const TDateTime &Modification)
    : TFileSessionAction(Log, laTouch, FileName) { if (FRecord != nullptr) { FRecord->Modification(Modification); } }
TMkdirSessionAction::TMkdirSessionAction(TActionLog *Log, const UnicodeString &FileName) : TFileSessionAction(Log, laMkdir, FileName) {}
TRmSessionAction::TRmSessionAction(TActionLog *Log, const UnicodeString &FileName) : TFileSessionAction(Log, laRm, FileName) {}
void TRmSessionAction::Recursive() { if (FRecord != nullptr) { FRecord->Recursive(); } }
TMvSessionAction::TMvSessionAction(TActionLog *Log, const UnicodeString &FileName, const UnicodeString &DestinationValue)
    : TFileLocationSessionAction(Log, laMv, FileName) { Destination(DestinationValue); }
TCpSessionAction::TCpSessionAction(TActionLog *Log, const UnicodeString &FileName, const UnicodeString &DestinationValue)
    : TFileLocationSessionAction(Log, laCp, FileName) { Destination(DestinationValue); }

TCallSessionAction::TCallSessionAction(TActionLog *Log, const UnicodeString &Command, const UnicodeString &Destination)
    : TSessionAction(Log, laCall) { if (FRecord != nullptr) { FRecord->Command(Command); FRecord->Destination(Destination); } }
void TCallSessionAction::AddOutput(const UnicodeString &Output, bool StdError) { if (FRecord != nullptr) { FRecord->AddOutput(Output, StdError); } }
void TCallSessionAction::ExitCode(int ExitCode) { if (FRecord != nullptr) { FRecord->ExitCode(ExitCode); } }

TLsSessionAction::TLsSessionAction(TActionLog *Log, const UnicodeString &Destination) : TSessionAction(Log, laLs) { if (FRecord != nullptr) { FRecord->Destination(Destination); } }
void TLsSessionAction::FileList(TRemoteFileList *FileList) { if (FRecord != nullptr) { FRecord->FileList(FileList); } }
TStatSessionAction::TStatSessionAction(TActionLog *Log, const UnicodeString &FileName) : TFileSessionAction(Log, laStat, FileName) {}
void TStatSessionAction::File(TRemoteFile *FileValue) { if (FRecord != nullptr) { FRecord->File(FileValue); } }
TChecksumSessionAction::TChecksumSessionAction(TActionLog *Log) : TFileSessionAction(Log, laChecksum) {}
void TChecksumSessionAction::Checksum(const UnicodeString &Alg, const UnicodeString &ChecksumValue) { if (FRecord != nullptr) { FRecord->Checksum(Alg, ChecksumValue); } }
TCwdSessionAction::TCwdSessionAction(TActionLog *Log, const UnicodeString &Path) : TSessionAction(Log, laCwd) { if (FRecord != nullptr) { FRecord->Cwd(Path); } }
TDifferenceSessionAction::TDifferenceSessionAction(TActionLog *Log, const TSynchronizeChecklist::TItem *Item) : TSessionAction(Log, laDifference) { if (FRecord != nullptr) { FRecord->Difference(Item); } }

TSessionLog::TSessionLog(TSessionUI *UI, TDateTime Started, TSessionData *SessionData, TConfiguration *Configuration)
    : FConfiguration(Configuration), FParent(nullptr), FLogging(false), FUI(UI), FSessionData(SessionData), FStarted(Started), FClosed(false) {
  ReflectSettings();
}
TSessionLog::~TSessionLog() { FClosed = true; ReflectSettings(); }
void TSessionLog::SetParent(TSessionLog *Parent, const UnicodeString &NameValue) { FParent = Parent; FName = NameValue; }
void TSessionLog::DoAddToParent(TLogLineType Type, const UnicodeString &Line) { if (FParent != nullptr) { FParent->Add(Type, Line); } }
void TSessionLog::DoAddToSelf(TLogLineType Type, const UnicodeString &Line) { FLines.push_back(LinePrefix(Type) + L": " + Line); }
void TSessionLog::DoAdd(TLogLineType Type, UnicodeString Line) {
  if (Type == llException) { Line = XmlEscape(Line); }
  DoAddToSelf(Type, Line);
  DoAddToParent(Type, Line);
}
void TSessionLog::Add(TLogLineType Type, const UnicodeString &Line) { if (FLogging) { DoAdd(Type, LogSensitive(Line)); } }
void TSessionLog::AddSystemInfo() { Add(llMessage, L"LinSCP portable system info unavailable in this pass"); }
void TSessionLog::AddStartupInfo() { Add(llMessage, L"LinSCP session log started " + DateTimeToText(FStarted)); }
void TSessionLog::AddException(Exception *E) { Add(llException, E != nullptr ? E->Message() : UnicodeString(L"unknown exception")); }
UnicodeString TSessionLog::GetSeparator() { return L"----------------------------------------"; }
void TSessionLog::AddSeparator() { Add(llMessage, GetSeparator()); }
void TSessionLog::ReflectSettings() { FLogging = !FClosed; }
bool TSessionLog::LogToFile() { return false; }
void TSessionLog::CloseLogFile() {}
void TSessionLog::DoAddStartupInfo(TAddLogEntryEvent AddLogEntry, TConfiguration *AConfiguration, bool DoNotMaskPaswords) {
  DebugUsedParam(AConfiguration);
  DebugUsedParam(DoNotMaskPaswords);
  if (AddLogEntry != nullptr) { AddLogEntry(L"LinSCP startup info"); }
}
UnicodeString TSessionLog::LogSensitive(const UnicodeString &Str) { return Str; }

TActionLog::TActionLog(TSessionUI *UI, TDateTime Started, TSessionData *SessionData, TConfiguration *Configuration) { Init(UI, Started, SessionData, Configuration); }
TActionLog::TActionLog(TDateTime Started, TConfiguration *Configuration) { Init(nullptr, Started, nullptr, Configuration); ReflectSettings(); }
TActionLog::~TActionLog() {
  FClosed = true;
  ReflectSettings();
  while (!FPendingActions.empty()) {
    TSessionActionRecord *record = FPendingActions.front();
    FPendingActions.erase(FPendingActions.begin());
    delete record;
  }
}
void TActionLog::Init(TSessionUI *UI, TDateTime Started, TSessionData *SessionData, TConfiguration *Configuration) {
  FConfiguration = Configuration;
  FLogging = false;
  FCurrentFileName = L"";
  FUI = UI;
  FSessionData = SessionData;
  FStarted = Started;
  FFailed = false;
  FClosed = false;
  FInGroup = false;
  FIndent = L"  ";
  FEnabled = true;
}
void TActionLog::ReflectSettings() {
  const bool shouldLog = !FClosed && FEnabled;
  if (shouldLog && !FLogging) {
    FLogging = true;
    Add(L"<?xml version=\"1.0\" encoding=\"UTF-8\"?>");
    Add(L"<session xmlns=\"http://linscp.net/schema/session/1.0\" name=\"nosession\" start=\"" + StandardTimestamp() + L"\">");
  } else if (!shouldLog && FLogging) {
    if (FInGroup) { EndGroup(); }
    Add(L"</session>");
    FLogging = false;
  }
}
void TActionLog::CloseLogFile() {}
void TActionLog::AddPendingAction(TSessionActionRecord *Action) { FPendingActions.push_back(Action); }
void TActionLog::RecordPendingActions() {
  while (!FPendingActions.empty()) {
    TSessionActionRecord *record = FPendingActions.front();
    if (!record->Record()) { break; }
    FPendingActions.erase(FPendingActions.begin());
  }
}
void TActionLog::Add(const UnicodeString &Line) { if (FLogging || Line.Pos(L"<?xml") == 1 || Line.Pos(L"<session") == 1 || Line == L"</session>") { FLines.push_back(Line); } }
void TActionLog::AddIndented(const UnicodeString &Line) { Add(FIndent + Line); }
void TActionLog::AddMessages(UnicodeString Indent, TStrings *Messages) {
  if (Messages == nullptr) { return; }
  for (int index = 0; index < Messages->Count(); ++index) {
    AddIndented(Indent + L"<message>" + XmlEscape((*Messages)[index]) + L"</message>");
  }
}
void TActionLog::AddFailure(TStrings *Messages) { AddIndented(L"<failure>"); AddMessages(L"  ", Messages); AddIndented(L"</failure>"); }
void TActionLog::AddFailure(Exception *E) { std::unique_ptr<TStrings> messages(ExceptionToMoreMessages(E)); AddFailure(messages.get()); }
void TActionLog::BeginGroup(UnicodeString Name) {
  DebugAssert(!FInGroup);
  FInGroup = true;
  AddIndented(L"<group name=\"" + XmlAttributeEscape(Name) + L"\" start=\"" + StandardTimestamp() + L"\">");
  FIndent = L"    ";
}
void TActionLog::EndGroup() {
  DebugAssert(FInGroup);
  FIndent = L"  ";
  AddIndented(L"</group>");
  FInGroup = false;
}
void TActionLog::SetEnabled(bool value) { if (FEnabled != value) { FEnabled = value; ReflectSettings(); } }

TApplicationLog::TApplicationLog() : FLogging(false), FLastMemoryCheck(0.0), FPeekReservedMemory(0), FPeekCommittedMemory(0) {}
TApplicationLog::~TApplicationLog() { FLogging = false; }
void TApplicationLog::Enable(const UnicodeString &PathValue) { FPath = PathValue; FLogging = true; }
void TApplicationLog::AddStartupInfo() { if (FLogging) { Log(L"LinSCP application log startup"); } }
void TApplicationLog::Log(const UnicodeString &S) { if (FLogging) { FLines.push_back(StandardTimestamp() + L" " + S); } }

} // namespace linscp
