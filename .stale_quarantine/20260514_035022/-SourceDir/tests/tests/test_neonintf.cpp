#include "linscp/NeonIntf.h"

#include <cassert>
#include <iostream>
#include <memory>

using namespace linscp;

int main() {
  ne_uri uri;
  NeonParseUrl(L"https://example.com:8443/path", uri);
  assert(uri.scheme == L"https");
  assert(uri.host == L"example.com");
  assert(uri.port == 8443);
  assert(IsTlsUri(uri));

  std::unique_ptr<ne_session, void(*)(ne_session*)> session(CreateNeonSession(uri), DestroyNeonSession);
  TTerminal terminal;
  InitNeonSession(session.get(), pmHTTP, L"proxy", 8080, L"user", L"pass", &terminal);
  assert(session->proxyHost == L"proxy");
  assert(terminal.LogMessages().size() == 1);

  TStrings redirects;
  CheckRedirectLoop(L"https://one", &redirects);
  bool threw = false;
  try { CheckRedirectLoop(L"https://one", &redirects); } catch (const Exception &) { threw = true; }
  assert(threw);

  TNeonCertificateData data;
  ne_ssl_certificate cert{AnsiString("CERT")};
  RetrieveNeonCertificateData(0, &cert, data);
  assert(data.AsciiCert == AnsiString("CERT"));
  assert(CertificateVerificationMessage(data) == L"Certificate verified");

  std::cout << "LinSCP NeonIntf port smoke test passed\n";
  return 0;
}
