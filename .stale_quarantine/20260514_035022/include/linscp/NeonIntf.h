#pragma once

#include "linscp/Compat.h"
#include "linscp/SessionData.h"
#include "linscp/SessionInfo.h"
#include "linscp/TerminalFwd.h"

namespace linscp {

struct ne_uri {
  UnicodeString scheme;
  UnicodeString host;
  UnicodeString path;
  int port = 0;
};

struct ne_session {
  ne_uri uri;
  UnicodeString error;
  UnicodeString redirectUrl;
  TProxyMethod proxyMethod = pmNone;
  UnicodeString proxyHost;
  int proxyPort = 0;
  TTerminal *terminal = nullptr;
};

struct ssl_st {};
struct ne_ssl_certificate { AnsiString ascii; };
using ne_ssl_verify_fn = int (*)(void *, int, const ne_ssl_certificate *);
using TNeonTlsInit = void (*)(ssl_st *Ssl, ne_session *Session);

struct TNeonCertificateData {
  UnicodeString Subject;
  UnicodeString Issuer;
  TDateTime ValidFrom = 0;
  TDateTime ValidUntil = 0;
  UnicodeString FingerprintSHA1;
  UnicodeString FingerprintSHA256;
  AnsiString AsciiCert;
  int Failures = 0;
};

void NeonParseUrl(const UnicodeString &Url, ne_uri &uri);
bool IsTlsUri(const ne_uri &uri);
ne_session *CreateNeonSession(const ne_uri &uri);
void InitNeonSession(ne_session *Session, TProxyMethod ProxyMethod, const UnicodeString &ProxyHost, int ProxyPort, const UnicodeString &ProxyUsername, const UnicodeString &ProxyPassword, TTerminal *Terminal);
void DestroyNeonSession(ne_session *Session);
UnicodeString GetNeonError(ne_session *Session);
void CheckNeonStatus(ne_session *Session, int NeonStatus, const UnicodeString &HostName, const UnicodeString &CustomError = L"");
UnicodeString GetNeonRedirectUrl(ne_session *Session);
void CheckRedirectLoop(const UnicodeString &RedirectUrl, TStrings *AttemptedUrls);
void SetNeonTlsInit(ne_session *Session, TNeonTlsInit OnNeonTlsInit, TTerminal *Terminal);
void InitNeonTls(ne_session *Session, TNeonTlsInit OnNeonTlsInit, ne_ssl_verify_fn VerifyCallback, void *VerifyContext, TTerminal *Terminal);
AnsiString NeonExportCertificate(const ne_ssl_certificate *Certificate);
bool NeonWindowsValidateCertificate(int &Failures, const AnsiString &AsciiCert, UnicodeString &Error);
bool NeonWindowsValidateCertificateWithMessage(TNeonCertificateData &Data, UnicodeString &Message);
UnicodeString NeonCertificateFailuresErrorStr(int Failures, const UnicodeString &HostName);
void UpdateNeonDebugMask();
void RegisterForNeonDebug(TTerminal *Terminal);
void UnregisterFromNeonDebug(TTerminal *Terminal);
void NeonInitialize();
void NeonFinalize();
void RequireNeon(TTerminal *Terminal);
void RetrieveNeonCertificateData(int Failures, const ne_ssl_certificate *Certificate, TNeonCertificateData &Data);
UnicodeString CertificateVerificationMessage(const TNeonCertificateData &Data);
UnicodeString CertificateSummary(const TNeonCertificateData &Data, const UnicodeString &HostName);
UnicodeString NeonTlsSessionInfo(ne_session *Session, TSessionInfo &FSessionInfo, UnicodeString &TlsVersionStr);
void SetupSsl(ssl_st *Ssl, TTlsVersion MinTlsVersion, TTlsVersion MaxTlsVersion);

} // namespace linscp
