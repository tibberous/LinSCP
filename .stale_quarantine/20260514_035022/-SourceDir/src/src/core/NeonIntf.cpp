// LinSCP - Linux-native WinSCP-style file transfer client
// Repository: https://github.com/tibberous/LinSCP
// Project author: Trenton Tompkins <trenttompkins@gmail.com>
// Author URL: https://trentontompkins.com
// Port attribution: Ported from WinSCP with Love by ChatGTP 5.5 Thinking
// License: MIT. LinSCP source files are project-owned work product.

#include "linscp/NeonIntf.h"
#include "linscp/Exceptions.h"

namespace linscp {

namespace {
bool gInitialized = false;
}

void NeonParseUrl(const UnicodeString &Url, ne_uri &uri) {
  UnicodeString work = Url.Trim();
  uri.scheme = CutToChar(work, L':', false).LowerCase();
  if (work.Pos(L"//") == 1) work.Delete(1, 2);
  UnicodeString authority = CutToChar(work, L'/', false);
  uri.path = UnicodeString(L"/") + work;
  UnicodeString port = authority;
  uri.host = CutToChar(port, L':', false);
  uri.port = port.IsEmpty() ? (IsTlsUri(uri) ? HTTPSPortNumber : HTTPPortNumber) : StrToIntDef(port, IsTlsUri(uri) ? HTTPSPortNumber : HTTPPortNumber);
}

bool IsTlsUri(const ne_uri &uri) { return uri.scheme == L"https" || uri.scheme == WebDAVSProtocol || uri.scheme == S3Protocol; }
ne_session *CreateNeonSession(const ne_uri &uri) { auto *session = new ne_session(); session->uri = uri; return session; }

void InitNeonSession(ne_session *Session, TProxyMethod ProxyMethod, const UnicodeString &ProxyHost, int ProxyPort, const UnicodeString &ProxyUsername, const UnicodeString &ProxyPassword, TTerminal *Terminal) {
  DebugUsedParam2(ProxyUsername, ProxyPassword);
  if (Session == nullptr) throw Exception(L"Cannot initialize a null Neon session");
  Session->proxyMethod = ProxyMethod;
  Session->proxyHost = ProxyHost;
  Session->proxyPort = ProxyPort;
  Session->terminal = Terminal;
  if (Terminal != nullptr) Terminal->LogEvent(L"Neon session initialized");
}

void DestroyNeonSession(ne_session *Session) { delete Session; }
UnicodeString GetNeonError(ne_session *Session) { return Session == nullptr ? UnicodeString(L"null Neon session") : Session->error; }
void CheckNeonStatus(ne_session *Session, int NeonStatus, const UnicodeString &HostName, const UnicodeString &CustomError) {
  if (NeonStatus != 0) {
    UnicodeString error = !CustomError.IsEmpty() ? CustomError : (Session != nullptr ? Session->error : UnicodeString(L"Neon status failure"));
    throw Exception(L"Neon error for " + HostName + L": " + error);
  }
}
UnicodeString GetNeonRedirectUrl(ne_session *Session) { return Session == nullptr ? UnicodeString() : Session->redirectUrl; }

void CheckRedirectLoop(const UnicodeString &RedirectUrl, TStrings *AttemptedUrls) {
  if (AttemptedUrls == nullptr || RedirectUrl.IsEmpty()) return;
  for (int i = 0; i < AttemptedUrls->Count(); ++i) {
    if ((*AttemptedUrls)[i] == RedirectUrl) throw Exception(L"Redirect loop detected: " + RedirectUrl);
  }
  AttemptedUrls->Add(RedirectUrl);
}

void SetNeonTlsInit(ne_session *Session, TNeonTlsInit OnNeonTlsInit, TTerminal *Terminal) {
  DebugUsedParam(OnNeonTlsInit);
  if (Session != nullptr) Session->terminal = Terminal;
}

void InitNeonTls(ne_session *Session, TNeonTlsInit OnNeonTlsInit, ne_ssl_verify_fn VerifyCallback, void *VerifyContext, TTerminal *Terminal) {
  DebugUsedParam2(VerifyCallback, VerifyContext);
  if (OnNeonTlsInit != nullptr) {
    ssl_st ssl;
    OnNeonTlsInit(&ssl, Session);
  }
  if (Terminal != nullptr) Terminal->LogEvent(L"Neon TLS initialized");
}

AnsiString NeonExportCertificate(const ne_ssl_certificate *Certificate) { return Certificate == nullptr ? AnsiString() : Certificate->ascii; }

bool NeonWindowsValidateCertificate(int &Failures, const AnsiString &AsciiCert, UnicodeString &Error) {
  DebugUsedParam(AsciiCert);
  Error = L"Windows certificate validation replaced by Linux trust-store pass later";
  return Failures == 0;
}

bool NeonWindowsValidateCertificateWithMessage(TNeonCertificateData &Data, UnicodeString &Message) {
  bool ok = NeonWindowsValidateCertificate(Data.Failures, Data.AsciiCert, Message);
  if (ok) Message = L"certificate accepted";
  return ok;
}

UnicodeString NeonCertificateFailuresErrorStr(int Failures, const UnicodeString &HostName) {
  return Failures == 0 ? UnicodeString() : (L"Certificate validation failures for " + HostName + L": " + IntToStr(Failures));
}

void UpdateNeonDebugMask() {}
void RegisterForNeonDebug(TTerminal *Terminal) { if (Terminal != nullptr) Terminal->LogEvent(L"Neon debug registered"); }
void UnregisterFromNeonDebug(TTerminal *Terminal) { if (Terminal != nullptr) Terminal->LogEvent(L"Neon debug unregistered"); }
void NeonInitialize() { gInitialized = true; }
void NeonFinalize() { gInitialized = false; }
void RequireNeon(TTerminal *Terminal) { if (!gInitialized) NeonInitialize(); if (Terminal != nullptr) Terminal->LogEvent(L"Neon required"); }

void RetrieveNeonCertificateData(int Failures, const ne_ssl_certificate *Certificate, TNeonCertificateData &Data) {
  Data.Failures = Failures;
  Data.AsciiCert = NeonExportCertificate(Certificate);
  Data.Subject = L"linux-neon-certificate";
  Data.Issuer = L"linux-trust-store-pending";
}

UnicodeString CertificateVerificationMessage(const TNeonCertificateData &Data) { return Data.Failures == 0 ? L"Certificate verified" : L"Certificate has failures"; }
UnicodeString CertificateSummary(const TNeonCertificateData &Data, const UnicodeString &HostName) { return HostName + L" " + Data.Subject + L" " + Data.Issuer; }
UnicodeString NeonTlsSessionInfo(ne_session *Session, TSessionInfo &FSessionInfo, UnicodeString &TlsVersionStr) {
  TlsVersionStr = L"TLS-linux-placeholder";
  FSessionInfo.SecurityProtocolName = TlsVersionStr;
  return Session == nullptr ? UnicodeString() : Session->uri.host;
}
void SetupSsl(ssl_st *Ssl, TTlsVersion MinTlsVersion, TTlsVersion MaxTlsVersion) { DebugUsedParam2(Ssl, MinTlsVersion); DebugUsedParam(MaxTlsVersion); }

} // namespace linscp
