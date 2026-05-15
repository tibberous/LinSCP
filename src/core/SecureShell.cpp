// LinSCP - Linux-native WinSCP-style file transfer client
// Repository: https://github.com/tibberous/LinSCP
// Project author: Trenton Tompkins <trenttompkins@gmail.com>
// Author URL: https://trentontompkins.com
// Port attribution: Ported from WinSCP with Love by ChatGTP 5.5 Thinking
// License: MIT. LinSCP source files are project-owned work product.

#include "linscp/SecureShell.h"
#include "linscp/Exceptions.h"
#include "linscp/SshKeyTools.h"

namespace linscp {

TSecureShell::TSecureShell(TSessionUI *UI, TSessionData *SessionData, TSessionLog *Log, TConfiguration *Configuration)
    : FUI(UI), FSessionData(SessionData), FLog(Log), FConfiguration(Configuration) {
  DebugUsedParam2(FUI, FLog);
  DebugUsedParam(FConfiguration);
  if (FSessionData != nullptr) FUserName = FSessionData->UserName;
}

TSecureShell::~TSecureShell() { Close(); }

void TSecureShell::Open() {
  if (FSessionData == nullptr) throw Exception(L"Cannot open secure shell without session data");
  FActive = true;
  FOpened = true;
  FClosed = false;
  FLastDataSent = SecToDateTime(0);
  FSessionInfo.ProtocolBaseName = FSessionData->ProtocolName();
  FSessionInfo.ProtocolName = FSessionData->ProtocolName();
  FSessionInfo.SshImplementation = L"LinSCP SSH backend facade";
  FSshImplementation = sshiOpenSSH;
}

void TSecureShell::Close() { FActive = false; FClosed = true; }
void TSecureShell::KeepAlive() { if (FActive) FOutputBuffer += L"\0"; }
int TSecureShell::Receive(unsigned char *Buf, int Len) {
  if (Buf == nullptr || Len <= 0) return 0;
  const std::string out = NarrowString(FOutputBuffer);
  const int count = std::min(Len, static_cast<int>(out.size()));
  std::memcpy(Buf, out.data(), static_cast<size_t>(count));
  FOutputBuffer.Delete(1, count);
  return count;
}

bool TSecureShell::Peek(unsigned char *&Buf, int Len) {
  DebugUsedParam(Len);
  Buf = nullptr;
  return !FOutputBuffer.IsEmpty();
}

UnicodeString TSecureShell::ReceiveLine() {
  UnicodeString line = CutToChar(FOutputBuffer, L'\n', false);
  return line.TrimRight();
}

void TSecureShell::Send(const unsigned char *Buf, int Len) {
  if (Buf != nullptr && Len > 0) FOutputBuffer += UTF8ToString(RawByteString(std::string(reinterpret_cast<const char *>(Buf), static_cast<size_t>(Len))));
}

void TSecureShell::SendSpecial(int Code) { FOutputBuffer += L"<special:" + IntToStr(Code) + L">"; }
void TSecureShell::Idle(unsigned int MSec) { DebugUsedParam(MSec); }
void TSecureShell::SendLine(const UnicodeString &Line) { FOutputBuffer += Line + L"\n"; }
void TSecureShell::SendNull() { FOutputBuffer += L"\0"; }
const TSessionInfo &TSecureShell::GetSessionInfo() { return FSessionInfo; }
void TSecureShell::GetHostKeyFingerprint(UnicodeString &SHA256, UnicodeString &MD5) { SHA256 = L"SHA256:linux-placeholder"; MD5 = L"MD5:linux-placeholder"; }
bool TSecureShell::SshFallbackCmd() const { return false; }
unsigned long TSecureShell::MaxPacketSize() { return 32768; }
void TSecureShell::ClearStdError() { FStdError = L""; }
bool TSecureShell::GetStoredCredentialsTried() { return false; }
void TSecureShell::CollectUsage() {}
bool TSecureShell::CanChangePassword() { return false; }
void TSecureShell::RegisterReceiveHandler(void (*Handler)(TObject *)) { DebugUsedParam(Handler); }
void TSecureShell::UnregisterReceiveHandler(void (*Handler)(TObject *)) { DebugUsedParam(Handler); }
void TSecureShell::UpdateSocket(SOCKET value, bool Enable) { if (Enable) FPortFwdSockets.insert(value); else FPortFwdSockets.erase(value); }
void TSecureShell::UpdatePortFwdSocket(SOCKET value, bool Enable) { UpdateSocket(value, Enable); }
void TSecureShell::SshBackendFatalError(UnicodeString Error) { FLastTunnelError = Error; throw Exception(Error); }

bool TSecureShell::PromptUser(bool ToServer, UnicodeString AName, bool NameRequired, UnicodeString Instructions,
                              bool InstructionsRequired, TStrings *Prompts, TStrings *Results) {
  DebugUsedParam2(ToServer, NameRequired);
  DebugUsedParam2(AName, InstructionsRequired);
  DebugUsedParam(Instructions);
  if (Prompts != nullptr && Results != nullptr) {
    while (Results->Count() < Prompts->Count()) Results->Add(L"");
  }
  return true;
}

void TSecureShell::FromBackend(const unsigned char *Data, size_t Length) { Send(Data, static_cast<int>(Length)); }
void TSecureShell::CWrite(const char *Data, size_t Length) { if (Data != nullptr) FOutputBuffer += UTF8ToString(RawByteString(std::string(Data, Length))); }
void TSecureShell::AddStdError(const char *Data, size_t Length) { if (Data != nullptr) FStdError += UTF8ToString(RawByteString(std::string(Data, Length))); }
const UnicodeString &TSecureShell::GetStdError() { return FStdError; }

void TSecureShell::VerifyHostKey(const UnicodeString &Host, int Port, const UnicodeString &KeyType, const UnicodeString &KeyStr,
                                 const UnicodeString &FingerprintSHA256, const UnicodeString &FingerprintMD5,
                                 bool IsCertificate, int CACount, bool AlreadyVerified) {
  DebugUsedParam2(KeyStr, FingerprintMD5);
  DebugUsedParam2(IsCertificate, CACount);
  if (!AlreadyVerified && FingerprintSHA256.IsEmpty()) throw Exception(L"Host key missing for " + Host + L":" + IntToStr(Port) + L" " + KeyType);
}

bool TSecureShell::HaveHostKey(UnicodeString Host, int Port, const UnicodeString KeyType) { DebugUsedParam2(Host, Port); return !KeyType.IsEmpty(); }
void TSecureShell::AskAlg(const UnicodeString &AlgType, const UnicodeString &AlgName, int WeakCryptoReason) { DebugUsedParam(WeakCryptoReason); FOutputBuffer += L"algorithm:" + AlgType + L":" + AlgName + L"\n"; }
void TSecureShell::DisplayBanner(const UnicodeString &Banner) { FOutputBuffer += Banner + L"\n"; }
void TSecureShell::SshBackendLogEvent(const char *Str) { if (Str != nullptr) FOutputBuffer += UnicodeString(Str) + L"\n"; }
UnicodeString TSecureShell::ConvertFromSshBackend(const char *Str, int Length) { return Str == nullptr ? UnicodeString() : UTF8ToString(RawByteString(std::string(Str, static_cast<size_t>(std::max(0, Length))))); }
callback_set *TSecureShell::GetCallbackSet() { return &FCallbackSet; }

} // namespace linscp
