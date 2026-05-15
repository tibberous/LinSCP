#pragma once

#include "linscp/Compat.h"
#include "linscp/TerminalFwd.h"

#include <memory>
#include <thread>
#include <typeinfo>

namespace linscp {

#define HELP_NONE ""
#define SCRIPT_SWITCH "script"
#define COMMAND_SWITCH L"Command"
#define SESSIONNAME_SWICH L"SessionName"
#define NEWPASSWORD_SWITCH L"newpassword"
#define INI_NUL L"nul"
#define PRESERVETIME_SWITCH L"preservetime"
#define PRESERVETIMEDIRS_SWITCH_VALUE L"all"
#define NOPRESERVETIME_SWITCH L"nopreservetime"
#define PERMISSIONS_SWITCH L"permissions"
#define NOPERMISSIONS_SWITCH L"nopermissions"
#define SPEED_SWITCH L"speed"
#define TRANSFER_SWITCH L"transfer"
#define FILEMASK_SWITCH L"filemask"
#define RESUMESUPPORT_SWITCH L"resumesupport"
#define NEWERONLY_SWICH L"neweronly"
#define NONEWERONLY_SWICH L"noneweronly"
#define DELETE_SWITCH L"delete"
#define REFRESH_SWITCH L"refresh"
#define RAWTRANSFERSETTINGS_SWITCH L"rawtransfersettings"
#define USERNAME_SWITCH L"username"
#define PASSWORD_SWITCH L"password"
#define PRIVATEKEY_SWITCH L"privatekey"
#define PASSWORDSFROMFILES_SWITCH L"passwordsfromfiles"

extern const wchar_t *TransferModeNames[];
extern const int TransferModeNamesCount;
extern const wchar_t *ToggleNames[];

enum TToggle { ToggleOff, ToggleOn };

class TConfiguration;
class TOptions;

using TThreadFunc = int (*)(void *);
using TThreadID = std::thread::id;
using TShiftState = unsigned int;

TConfiguration *CreateConfiguration();
TOptions *GetGlobalOptions();

void ShowExtendedException(Exception *E);
bool AppendExceptionStackTraceAndForget(TStrings *&MoreMessages);
void IgnoreException(const std::type_info &ExceptionType);
UnicodeString GetExceptionDebugInfo();

UnicodeString GetCompanyRegistryKey();
UnicodeString GetRegistryKey();
void *BusyStart();
void BusyEnd(void *Token);
const unsigned int GUIUpdateInterval = 100;
void SetNoGUI();
bool ProcessGUI(bool Force = false);
void SystemRequired();
UnicodeString AppNameString();
UnicodeString SshVersionString();
void CopyToClipboard(UnicodeString Text);
int StartThread(void *SecurityAttributes, unsigned StackSize,
                TThreadFunc ThreadFunc, void *Parameter, unsigned CreationFlags,
                TThreadID &ThreadId);
bool TextFromClipboard(UnicodeString &Text, bool Trim);

const unsigned int qaYes = 0x00000001;
const unsigned int qaNo = 0x00000004;
const unsigned int qaOK = 0x00000008;
const unsigned int qaCancel = 0x00000010;
const unsigned int qaYesToAll = 0x00000020;
const unsigned int qaNoToAll = 0x00000040;
const unsigned int qaAbort = 0x00000080;
const unsigned int qaRetry = 0x00000100;
const unsigned int qaIgnore = 0x00000200;
const unsigned int qaSkip = 0x00000400;
const unsigned int qaAll = 0x00000800;
const unsigned int qaHelp = 0x00001000;
const unsigned int qaReport = 0x00002000;
const unsigned int qaFirst = qaYes;
const unsigned int qaLast = qaReport;
const unsigned int qaNeverAskAgain = 0x00010000;

const int qpFatalAbort = 0x01;
const int qpNeverAskAgainCheck = 0x02;
const int qpAllowContinueOnError = 0x04;
const int qpIgnoreAbort = 0x08;
const int qpWaitInBatch = 0x10;

using TButtonSubmitEvent = void (*)(TObject *, unsigned int &);

struct TQueryButtonAlias {
  TQueryButtonAlias();

  unsigned int Button;
  UnicodeString Alias;
  TButtonSubmitEvent OnSubmit;
  int GroupWith;
  TShiftState GrouppedShiftState;
  bool ElevationRequired;
  bool MenuButton;
  UnicodeString ActionAlias;

  static TQueryButtonAlias CreateYesToAllGrouppedWithYes();
  static TQueryButtonAlias CreateNoToAllGrouppedWithNo();
  static TQueryButtonAlias CreateAllAsYesToNewerGrouppedWithYes();
  static TQueryButtonAlias CreateIgnoreAsRenameGrouppedWithNo();
};

using TQueryParamsTimerEvent = void (*)(unsigned int &);
enum TQueryType { qtConfirmation, qtWarning, qtError, qtInformation };

struct TQueryParams {
  explicit TQueryParams(unsigned int AParams = 0, UnicodeString AHelpKeyword = HELP_NONE);
  TQueryParams(const TQueryParams &Source);
  void Assign(const TQueryParams &Source);

  const TQueryButtonAlias *Aliases;
  unsigned int AliasesCount;
  unsigned int Params;
  unsigned int Timer;
  TQueryParamsTimerEvent TimerEvent;
  UnicodeString TimerMessage;
  unsigned int TimerAnswers;
  TQueryType TimerQueryType;
  unsigned int Timeout;
  unsigned int TimeoutAnswer;
  unsigned int TimeoutResponse;
  unsigned int NoBatchAnswers;
  UnicodeString HelpKeyword;
};

enum TPromptKind {
  pkPrompt,
  pkFileName,
  pkUserName,
  pkPassphrase,
  pkTIS,
  pkCryptoCard,
  pkKeybInteractive,
  pkPassword,
  pkNewPassword,
  pkProxyAuth
};

enum TPromptUserParam { pupEcho = 0x01, pupRemember = 0x02 };

bool IsAuthenticationPrompt(TPromptKind Kind);
bool IsPasswordOrPassphrasePrompt(TPromptKind Kind, TStrings *Prompts);
bool IsPasswordPrompt(TPromptKind Kind, TStrings *Prompts);
void AnswerNameAndCaption(unsigned int Answer, UnicodeString &Name, UnicodeString &Caption);

class TRemoteFile;
using TFileFoundEvent = void (*)(TTerminal *, const UnicodeString, const TRemoteFile *, bool &);
using TFindingFileEvent = void (*)(TTerminal *, const UnicodeString, bool &);

class TOperationVisualizer {
public:
  explicit TOperationVisualizer(bool UseBusyCursor = true);
  ~TOperationVisualizer();

private:
  bool FUseBusyCursor;
  void *FToken;
};

class TInstantOperationVisualizer : public TOperationVisualizer {
public:
  TInstantOperationVisualizer();
  ~TInstantOperationVisualizer();

private:
  TDateTime FStart;
};

struct TClipboardHandler {
  UnicodeString Text;
  void Copy(TObject *Sender, unsigned int &Answer);
};

} // namespace linscp
