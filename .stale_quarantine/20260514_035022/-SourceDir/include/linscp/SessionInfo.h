#pragma once

#include "linscp/Compat.h"
#include "linscp/Exceptions.h"
#include "linscp/Interface.h"

#include <memory>
#include <vector>

namespace linscp {

class TConfiguration;
class TSessionActionRecord;
class TActionLog;
class TSessionData;
class TTerminal;
class TRemoteFile;
class TRemoteFileList;

struct TRights {
  UnicodeString Text;
  TRights() = default;
  explicit TRights(UnicodeString value) : Text(std::move(value)) {}
};

struct TSynchronizeChecklist {
  struct TItem {
    UnicodeString Local;
    UnicodeString Remote;
    UnicodeString Action;
  };
};

enum TSessionStatus { ssClosed, ssOpening, ssOpened };

struct TSessionInfo {
  TSessionInfo();

  TDateTime LoginTime;
  UnicodeString ProtocolBaseName;
  UnicodeString ProtocolName;
  UnicodeString SecurityProtocolName;
  UnicodeString CSCipher;
  UnicodeString CSCompression;
  UnicodeString SCCipher;
  UnicodeString SCCompression;
  UnicodeString SshVersionString;
  UnicodeString SshImplementation;
  UnicodeString HostKeyFingerprintSHA256;
  UnicodeString HostKeyFingerprintMD5;
  UnicodeString CertificateFingerprintSHA1;
  UnicodeString CertificateFingerprintSHA256;
  UnicodeString Certificate;
  bool CertificateVerifiedManually;
};

enum TFSCapability {
  fcUserGroupListing, fcModeChanging, fcAclChangingFiles, fcGroupChanging,
  fcOwnerChanging, fcGroupOwnerChangingByID, fcAnyCommand, fcHardLink,
  fcSymbolicLink, fcResolveSymlink, fcTextMode, fcRename, fcNativeTextMode,
  fcNewerOnlyUpload, fcRemoteCopy, fcTimestampChanging, fcRemoteMove,
  fcLoadingAdditionalProperties, fcCheckingSpaceAvailable, fcIgnorePermErrors,
  fcCalculatingChecksum, fcModeChangingUpload, fcPreservingTimestampUpload,
  fcShellAnyCommand, fcSecondaryShell, fcRemoveCtrlZUpload, fcRemoveBOMUpload,
  fcMoveToQueue, fcLocking, fcPreservingTimestampDirs, fcResumeSupport,
  fcChangePassword, fcSkipTransfer, fcParallelTransfers, fcParallelFileTransfers,
  fcBackgroundTransfers, fcTransferOut, fcTransferIn, fcMoveOverExistingFile,
  fcTags, fcCount
};

struct TFileSystemInfo {
  TFileSystemInfo();

  UnicodeString ProtocolBaseName;
  UnicodeString ProtocolName;
  UnicodeString RemoteSystem;
  UnicodeString AdditionalInfo;
  bool IsCapable[fcCount];
};

class TSessionUI {
public:
  virtual ~TSessionUI() = default;
  virtual void Information(const UnicodeString &Str) = 0;
  virtual unsigned int QueryUser(const UnicodeString Query, TStrings *MoreMessages,
                                 unsigned int Answers, const TQueryParams *Params,
                                 TQueryType QueryType = qtConfirmation) = 0;
  virtual unsigned int QueryUserException(const UnicodeString Query, Exception *E,
                                          unsigned int Answers, const TQueryParams *Params,
                                          TQueryType QueryType = qtConfirmation) = 0;
  virtual bool PromptUser(TSessionData *Data, TPromptKind Kind, UnicodeString Name,
                          UnicodeString Instructions, TStrings *Prompts, TStrings *Results) = 0;
  virtual void DisplayBanner(const UnicodeString &Banner) = 0;
  virtual void FatalError(Exception *E, UnicodeString Msg, UnicodeString HelpKeyword = L"") = 0;
  virtual void HandleExtendedException(Exception *E) = 0;
  virtual void Closed() = 0;
  virtual void ProcessGUI() = 0;
};

enum TLogLineType { llOutput, llInput, llStdError, llMessage, llException };
enum TLogAction {
  laUpload, laDownload, laTouch, laChmod, laMkdir, laRm, laMv, laCp, laCall, laLs,
  laStat, laChecksum, laCwd, laDifference
};
enum TCaptureOutputType { cotOutput, cotError, cotExitCode };

using TCaptureOutputEvent = void (*)(const UnicodeString &Str, TCaptureOutputType OutputType);
using TCalculatedChecksumEvent = void (*)(const UnicodeString &FileName,
                                          const UnicodeString &Alg,
                                          const UnicodeString &Hash);

class TSessionAction {
public:
  TSessionAction(TActionLog *Log, TLogAction Action);
  virtual ~TSessionAction();

  void Restart();
  void Rollback(Exception *E = nullptr);
  void Cancel();
  bool IsValid();

protected:
  TSessionActionRecord *FRecord;
  bool FCancelled;
};

class TFileSessionAction : public TSessionAction {
public:
  TFileSessionAction(TActionLog *Log, TLogAction Action);
  TFileSessionAction(TActionLog *Log, TLogAction Action, const UnicodeString &FileName);
  void FileName(const UnicodeString &FileName);
};

class TFileLocationSessionAction : public TFileSessionAction {
public:
  TFileLocationSessionAction(TActionLog *Log, TLogAction Action);
  TFileLocationSessionAction(TActionLog *Log, TLogAction Action, const UnicodeString &FileName);
  void Destination(const UnicodeString &Destination);
};

class TTransferSessionAction : public TFileLocationSessionAction {
public:
  TTransferSessionAction(TActionLog *Log, TLogAction Action);
  void Size(long long Size);
};

class TUploadSessionAction : public TTransferSessionAction {
public:
  explicit TUploadSessionAction(TActionLog *Log);
};

class TDownloadSessionAction : public TTransferSessionAction {
public:
  explicit TDownloadSessionAction(TActionLog *Log);
};

class TChmodSessionAction : public TFileSessionAction {
public:
  TChmodSessionAction(TActionLog *Log, const UnicodeString &FileName);
  TChmodSessionAction(TActionLog *Log, const UnicodeString &FileName, const TRights &Rights);
  void Rights(const TRights &Rights);
  void Recursive();
};

class TTouchSessionAction : public TFileSessionAction {
public:
  TTouchSessionAction(TActionLog *Log, const UnicodeString &FileName, const TDateTime &Modification);
};

class TMkdirSessionAction : public TFileSessionAction {
public:
  TMkdirSessionAction(TActionLog *Log, const UnicodeString &FileName);
};

class TRmSessionAction : public TFileSessionAction {
public:
  TRmSessionAction(TActionLog *Log, const UnicodeString &FileName);
  void Recursive();
};

class TMvSessionAction : public TFileLocationSessionAction {
public:
  TMvSessionAction(TActionLog *Log, const UnicodeString &FileName, const UnicodeString &Destination);
};

class TCpSessionAction : public TFileLocationSessionAction {
public:
  TCpSessionAction(TActionLog *Log, const UnicodeString &FileName, const UnicodeString &Destination);
};

class TCallSessionAction : public TSessionAction {
public:
  TCallSessionAction(TActionLog *Log, const UnicodeString &Command, const UnicodeString &Destination);
  void AddOutput(const UnicodeString &Output, bool StdError);
  void ExitCode(int ExitCode);
};

class TLsSessionAction : public TSessionAction {
public:
  TLsSessionAction(TActionLog *Log, const UnicodeString &Destination);
  void FileList(TRemoteFileList *FileList);
};

class TStatSessionAction : public TFileSessionAction {
public:
  TStatSessionAction(TActionLog *Log, const UnicodeString &FileName);
  void File(TRemoteFile *File);
};

class TChecksumSessionAction : public TFileSessionAction {
public:
  explicit TChecksumSessionAction(TActionLog *Log);
  void Checksum(const UnicodeString &Alg, const UnicodeString &Checksum);
};

class TCwdSessionAction : public TSessionAction {
public:
  TCwdSessionAction(TActionLog *Log, const UnicodeString &Path);
};

class TDifferenceSessionAction : public TSessionAction {
public:
  TDifferenceSessionAction(TActionLog *Log, const TSynchronizeChecklist::TItem *Item);
};

using TAddLogEntryEvent = void (*)(const UnicodeString &S);

class TSessionLog {
  friend class TApplicationLog;

public:
  TSessionLog(TSessionUI *UI, TDateTime Started, TSessionData *SessionData,
              TConfiguration *Configuration);
  ~TSessionLog();

  void SetParent(TSessionLog *Parent, const UnicodeString &Name);
  void Add(TLogLineType Type, const UnicodeString &Line);
  void AddSystemInfo();
  void AddStartupInfo();
  void AddException(Exception *E);
  static UnicodeString GetSeparator();
  void AddSeparator();
  void ReflectSettings();

  bool Logging() const { return FLogging; }
  UnicodeString Name() const { return FName; }
  const std::vector<UnicodeString> &Lines() const { return FLines; }

protected:
  void CloseLogFile();
  bool LogToFile();
  static void DoAddStartupInfo(TAddLogEntryEvent AddLogEntry,
                               TConfiguration *AConfiguration,
                               bool DoNotMaskPaswords);

private:
  [[maybe_unused]] TConfiguration *FConfiguration;
  TSessionLog *FParent;
  bool FLogging;
  [[maybe_unused]] TSessionUI *FUI;
  [[maybe_unused]] TSessionData *FSessionData;
  TDateTime FStarted;
  UnicodeString FName;
  bool FClosed;
  std::vector<UnicodeString> FLines;

  void DoAddToParent(TLogLineType Type, const UnicodeString &Line);
  void DoAddToSelf(TLogLineType Type, const UnicodeString &Line);
  void DoAdd(TLogLineType Type, UnicodeString Line);
  UnicodeString LogSensitive(const UnicodeString &Str);
};

class TActionLog {
  friend class TSessionAction;
  friend class TSessionActionRecord;

public:
  TActionLog(TSessionUI *UI, TDateTime Started, TSessionData *SessionData,
             TConfiguration *Configuration);
  TActionLog(TDateTime Started, TConfiguration *Configuration);
  ~TActionLog();

  void ReflectSettings();
  void AddFailure(Exception *E);
  void AddFailure(TStrings *Messages);
  void BeginGroup(UnicodeString Name);
  void EndGroup();
  UnicodeString CurrentFileName() const { return FCurrentFileName; }
  bool Enabled() const { return FEnabled; }
  void SetEnabled(bool value);
  const std::vector<UnicodeString> &Lines() const { return FLines; }

protected:
  void CloseLogFile();
  void AddPendingAction(TSessionActionRecord *Action);
  void RecordPendingActions();
  void Add(const UnicodeString &Line);
  void AddIndented(const UnicodeString &Line);
  void AddMessages(UnicodeString Indent, TStrings *Messages);
  void Init(TSessionUI *UI, TDateTime Started, TSessionData *SessionData,
            TConfiguration *Configuration);

private:
  [[maybe_unused]] TConfiguration *FConfiguration;
  bool FLogging;
  UnicodeString FCurrentFileName;
  [[maybe_unused]] TSessionUI *FUI;
  [[maybe_unused]] TSessionData *FSessionData;
  TDateTime FStarted;
  std::vector<TSessionActionRecord *> FPendingActions;
  bool FFailed;
  bool FClosed;
  bool FInGroup;
  UnicodeString FIndent;
  bool FEnabled;
  std::vector<UnicodeString> FLines;
};

class TApplicationLog {
public:
  TApplicationLog();
  ~TApplicationLog();
  void Enable(const UnicodeString &Path);
  void AddStartupInfo();
  void Log(const UnicodeString &S);
  bool Logging() const { return FLogging; }
  UnicodeString Path() const { return FPath; }
  const std::vector<UnicodeString> &Lines() const { return FLines; }

private:
  UnicodeString FPath;
  bool FLogging;
  [[maybe_unused]] TDateTime FLastMemoryCheck;
  [[maybe_unused]] size_t FPeekReservedMemory;
  [[maybe_unused]] size_t FPeekCommittedMemory;
  std::vector<UnicodeString> FLines;
};

UnicodeString XmlEscape(UnicodeString Str);
UnicodeString XmlAttributeEscape(UnicodeString Str);

} // namespace linscp
