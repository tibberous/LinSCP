// LinSCP - Linux-native WinSCP-style file transfer client
// Repository: https://github.com/tibberous/LinSCP
// Project author: Trenton Tompkins <trenttompkins@gmail.com>
// Author URL: https://trentontompkins.com
// Port attribution: Ported from WinSCP with Love by ChatGTP 5.5 Thinking
// License: MIT. LinSCP source files are project-owned work product.

#include "linscp/Interface.h"
#include "linscp/Configuration.h"

#include <atomic>

namespace linscp {

const wchar_t *TransferModeNames[] = {L"binary", L"ascii", L"automatic"};
const int TransferModeNamesCount = 3;
const wchar_t *ToggleNames[] = {L"off", L"on"};

namespace {
bool &NoGuiFlag() {
  static bool value = false;
  return value;
}

UnicodeString &ClipboardText() {
  static UnicodeString text;
  return text;
}

UnicodeString AnswerCaption(unsigned int answer) {
  switch (answer) {
  case qaYes: return L"Yes";
  case qaNo: return L"No";
  case qaOK: return L"OK";
  case qaCancel: return L"Cancel";
  case qaYesToAll: return L"Yes to All";
  case qaNoToAll: return L"No to All";
  case qaAbort: return L"Abort";
  case qaRetry: return L"Retry";
  case qaIgnore: return L"Ignore";
  case qaSkip: return L"Skip";
  case qaAll: return L"All";
  case qaHelp: return L"Help";
  case qaReport: return L"Report";
  default: return L"Unknown";
  }
}

UnicodeString AnswerName(unsigned int answer) {
  UnicodeString caption = AnswerCaption(answer);
  std::wstring out;
  for (wchar_t ch : caption.str()) {
    if (ch != L' ') {
      out.push_back(static_cast<wchar_t>(std::towlower(ch)));
    }
  }
  return UnicodeString(out);
}
} // namespace

TConfiguration *CreateConfiguration() { return new TConfiguration(); }
TOptions *GetGlobalOptions() { return nullptr; }

void ShowExtendedException(Exception *E) { DebugUsedParam(E); }

bool AppendExceptionStackTraceAndForget(TStrings *&MoreMessages) {
  delete MoreMessages;
  MoreMessages = nullptr;
  return false;
}

UnicodeString GetExceptionDebugInfo() {
  return L"exception-debug-info-unavailable";
}

UnicodeString GetCompanyRegistryKey() { return L"Software/LinSCP"; }
UnicodeString GetRegistryKey() { return L"Software/LinSCP/LinSCP"; }

void *BusyStart() {
  static std::atomic<unsigned long> counter{0};
  return reinterpret_cast<void *>(++counter);
}

void BusyEnd(void *Token) { DebugUsedParam(Token); }
void SetNoGUI() { NoGuiFlag() = true; }
bool ProcessGUI(bool Force) { return Force || !NoGuiFlag(); }
void SystemRequired() {}
UnicodeString AppNameString() { return L"LinSCP"; }
UnicodeString SshVersionString() { return L"LinSCP SSH compatibility layer"; }
void CopyToClipboard(UnicodeString Text) { ClipboardText() = Text; }

int StartThread(void *SecurityAttributes, unsigned StackSize,
                TThreadFunc ThreadFunc, void *Parameter, unsigned CreationFlags,
                TThreadID &ThreadId) {
  DebugUsedParam(SecurityAttributes);
  DebugUsedParam(StackSize);
  DebugUsedParam(CreationFlags);
  if (ThreadFunc == nullptr) {
    return 0;
  }
  std::thread worker([ThreadFunc, Parameter]() { (void)ThreadFunc(Parameter); });
  ThreadId = worker.get_id();
  worker.detach();
  return 1;
}

bool TextFromClipboard(UnicodeString &Text, bool Trim) {
  Text = Trim ? ClipboardText().Trim() : ClipboardText();
  return !Text.IsEmpty();
}

TQueryButtonAlias::TQueryButtonAlias()
    : Button(0), GroupWith(0), GrouppedShiftState(0), ElevationRequired(false), MenuButton(false) {}

TQueryButtonAlias TQueryButtonAlias::CreateYesToAllGrouppedWithYes() {
  TQueryButtonAlias alias;
  alias.Button = qaYesToAll;
  alias.GroupWith = static_cast<int>(qaYes);
  return alias;
}

TQueryButtonAlias TQueryButtonAlias::CreateNoToAllGrouppedWithNo() {
  TQueryButtonAlias alias;
  alias.Button = qaNoToAll;
  alias.GroupWith = static_cast<int>(qaNo);
  return alias;
}

TQueryButtonAlias TQueryButtonAlias::CreateAllAsYesToNewerGrouppedWithYes() {
  TQueryButtonAlias alias;
  alias.Button = qaAll;
  alias.Alias = L"newer";
  alias.GroupWith = static_cast<int>(qaYes);
  return alias;
}

TQueryButtonAlias TQueryButtonAlias::CreateIgnoreAsRenameGrouppedWithNo() {
  TQueryButtonAlias alias;
  alias.Button = qaIgnore;
  alias.Alias = L"rename";
  alias.GroupWith = static_cast<int>(qaNo);
  return alias;
}

TQueryParams::TQueryParams(unsigned int AParams, UnicodeString AHelpKeyword)
    : Aliases(nullptr), AliasesCount(0), Params(AParams), Timer(0), TimerAnswers(0),
      TimerQueryType(qtInformation), Timeout(0), TimeoutAnswer(0), TimeoutResponse(0),
      NoBatchAnswers(0), HelpKeyword(std::move(AHelpKeyword)) {}

TQueryParams::TQueryParams(const TQueryParams &Source) { Assign(Source); }

void TQueryParams::Assign(const TQueryParams &Source) {
  Aliases = Source.Aliases;
  AliasesCount = Source.AliasesCount;
  Params = Source.Params;
  Timer = Source.Timer;
  TimerEvent = Source.TimerEvent;
  TimerMessage = Source.TimerMessage;
  TimerAnswers = Source.TimerAnswers;
  TimerQueryType = Source.TimerQueryType;
  Timeout = Source.Timeout;
  TimeoutAnswer = Source.TimeoutAnswer;
  TimeoutResponse = Source.TimeoutResponse;
  NoBatchAnswers = Source.NoBatchAnswers;
  HelpKeyword = Source.HelpKeyword;
}

bool IsAuthenticationPrompt(TPromptKind Kind) {
  return Kind == pkUserName || Kind == pkPassphrase || Kind == pkTIS ||
         Kind == pkCryptoCard || Kind == pkKeybInteractive || Kind == pkPassword ||
         Kind == pkNewPassword || Kind == pkProxyAuth;
}

bool IsPasswordOrPassphrasePrompt(TPromptKind Kind, TStrings *Prompts) {
  DebugUsedParam(Prompts);
  return Kind == pkPassphrase || Kind == pkPassword || Kind == pkNewPassword || Kind == pkProxyAuth;
}

bool IsPasswordPrompt(TPromptKind Kind, TStrings *Prompts) {
  DebugUsedParam(Prompts);
  return Kind == pkPassword || Kind == pkNewPassword || Kind == pkProxyAuth;
}

void AnswerNameAndCaption(unsigned int Answer, UnicodeString &Name, UnicodeString &Caption) {
  Name = AnswerName(Answer);
  Caption = AnswerCaption(Answer);
}

TOperationVisualizer::TOperationVisualizer(bool UseBusyCursor)
    : FUseBusyCursor(UseBusyCursor), FToken(UseBusyCursor ? BusyStart() : nullptr) {}

TOperationVisualizer::~TOperationVisualizer() {
  if (FUseBusyCursor) {
    BusyEnd(FToken);
  }
}

TInstantOperationVisualizer::TInstantOperationVisualizer()
    : TOperationVisualizer(true), FStart(0.0) {}
TInstantOperationVisualizer::~TInstantOperationVisualizer() { DebugUsedParam(FStart); }

void TClipboardHandler::Copy(TObject *Sender, unsigned int &Answer) {
  DebugUsedParam(Sender);
  DebugUsedParam(Answer);
  TInstantOperationVisualizer Visualizer;
  CopyToClipboard(Text);
}

} // namespace linscp
