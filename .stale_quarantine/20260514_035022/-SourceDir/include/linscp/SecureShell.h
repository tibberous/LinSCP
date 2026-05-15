#pragma once

#include "linscp/Compat.h"
#include "linscp/Configuration.h"
#include "linscp/SshBackendIntf.h"
#include "linscp/SessionData.h"
#include "linscp/SessionInfo.h"
#include "linscp/TerminalFwd.h"

#include <set>

namespace linscp {

using SOCKET = unsigned long long;
using TSockets = std::set<SOCKET>;
enum TSshImplementation { sshiUnknown, sshiOpenSSH, sshiProFTPD, sshiBitvise, sshiTitan, sshiOpenVMS, sshiCerberus };
enum TSecureShellMode { ssmNone, ssmUploading, ssmDownloading };

class TSecureShell : public TObject {
public:
  TSecureShell(TSessionUI *UI, TSessionData *SessionData, TSessionLog *Log, TConfiguration *Configuration);
  ~TSecureShell() override;

  void Open();
  void Close();
  void KeepAlive();
  int Receive(unsigned char *Buf, int Len);
  bool Peek(unsigned char *&Buf, int Len);
  UnicodeString ReceiveLine();
  void Send(const unsigned char *Buf, int Len);
  void SendSpecial(int Code);
  void Idle(unsigned int MSec = 0);
  void SendLine(const UnicodeString &Line);
  void SendNull();

  const TSessionInfo &GetSessionInfo();
  void GetHostKeyFingerprint(UnicodeString &SHA256, UnicodeString &MD5);
  bool SshFallbackCmd() const;
  unsigned long MaxPacketSize();
  void ClearStdError();
  bool GetStoredCredentialsTried();
  void CollectUsage();
  bool CanChangePassword();
  void RegisterReceiveHandler(void (*Handler)(TObject *));
  void UnregisterReceiveHandler(void (*Handler)(TObject *));
  void UpdateSocket(SOCKET value, bool Enable);
  void UpdatePortFwdSocket(SOCKET value, bool Enable);
  void SshBackendFatalError(UnicodeString Error);
  bool PromptUser(bool ToServer, UnicodeString AName, bool NameRequired, UnicodeString Instructions,
                  bool InstructionsRequired, TStrings *Prompts, TStrings *Results);
  void FromBackend(const unsigned char *Data, size_t Length);
  void CWrite(const char *Data, size_t Length);
  void AddStdError(const char *Data, size_t Length);
  const UnicodeString &GetStdError();
  void VerifyHostKey(const UnicodeString &Host, int Port, const UnicodeString &KeyType, const UnicodeString &KeyStr,
                     const UnicodeString &FingerprintSHA256, const UnicodeString &FingerprintMD5,
                     bool IsCertificate, int CACount, bool AlreadyVerified);
  bool HaveHostKey(UnicodeString Host, int Port, const UnicodeString KeyType);
  void AskAlg(const UnicodeString &AlgType, const UnicodeString &AlgName, int WeakCryptoReason);
  void DisplayBanner(const UnicodeString &Banner);
  void SshBackendLogEvent(const char *Str);
  UnicodeString ConvertFromSshBackend(const char *Str, int Length);
  callback_set *GetCallbackSet();

  bool Active() const { return FActive; }
  bool Ready() const { return FActive && FOpened && !FClosed; }
  TDateTime LastDataSent() const { return FLastDataSent; }
  UnicodeString LastTunnelError() const { return FLastTunnelError; }
  UnicodeString UserName() const { return FUserName; }
  bool Simple() const { return FSimple; }
  void SetSimple(bool value) { FSimple = value; }
  TSshImplementation SshImplementation() const { return FSshImplementation; }
  bool UtfStrings() const { return FUtfStrings; }
  void SetUtfStrings(bool value) { FUtfStrings = value; }
  const UnicodeString &OutputBuffer() const { return FOutputBuffer; }

  TSecureShellMode Mode = ssmNone;

private:
  TSessionUI *FUI = nullptr;
  TSessionData *FSessionData = nullptr;
  TSessionLog *FLog = nullptr;
  TConfiguration *FConfiguration = nullptr;
  bool FActive = false;
  bool FOpened = false;
  bool FClosed = true;
  bool FSimple = false;
  bool FUtfStrings = true;
  TDateTime FLastDataSent = 0;
  UnicodeString FLastTunnelError;
  UnicodeString FUserName;
  UnicodeString FStdError;
  UnicodeString FOutputBuffer;
  TSessionInfo FSessionInfo;
  TSockets FPortFwdSockets;
  callback_set FCallbackSet;
  TSshImplementation FSshImplementation = sshiUnknown;
};

} // namespace linscp
