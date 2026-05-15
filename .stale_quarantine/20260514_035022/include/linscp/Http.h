#pragma once

#include "linscp/Compat.h"
#include "linscp/Exceptions.h"

#include <memory>

namespace linscp {

class THttp;
using THttpDownloadEvent = void (*)(THttp *Sender, std::int64_t Size, bool &Cancel);
using THttpErrorEvent = void (*)(THttp *Sender, int Status, const UnicodeString &Message);

extern const int BasicHttpResponseLimit;

class THttp {
public:
  THttp();
  ~THttp();

  void Get();
  void Post(const UnicodeString &Request);
  void Put(const UnicodeString &Request);
  bool IsCertificateError() const;

  const UnicodeString &URL() const { return FURL; }
  void SetURL(const UnicodeString &value) { FURL = value; }
  const UnicodeString &ProxyHost() const { return FProxyHost; }
  void SetProxyHost(const UnicodeString &value) { FProxyHost = value; }
  int ProxyPort() const { return FProxyPort; }
  void SetProxyPort(int value) { FProxyPort = value; }
  TStrings *RequestHeaders() const { return FRequestHeaders; }
  void SetRequestHeaders(TStrings *value) { FRequestHeaders = value; }
  UnicodeString Response() const;
  RawByteString ResponseRaw() const { return FResponse; }
  TStrings *ResponseHeaders() const { return FResponseHeaders.get(); }
  std::int64_t ResponseLength() const;
  std::int64_t ResponseLimit() const { return FResponseLimit; }
  void SetResponseLimit(std::int64_t value) { FResponseLimit = value; }
  void SetOnDownload(THttpDownloadEvent value) { FOnDownload = value; }
  void SetOnError(THttpErrorEvent value) { FOnError = value; }
  const UnicodeString &Certificate() const { return FCertificate; }
  void SetCertificate(const UnicodeString &value) { FCertificate = value; }
  int ConnectTimeout() const { return FConnectTimeout; }
  void SetConnectTimeout(int value) { FConnectTimeout = value; }

private:
  static int NeonBodyReader(void *UserData, const char *Buf, size_t Len);
  int NeonBodyReaderImpl(const char *Buf, size_t Len);
  void SendRequest(const char *Method, const UnicodeString &Request);
  void ResetResponse();
  bool IsMockUrl() const;
  void MockSendRequest(const char *Method, const UnicodeString &Request);

  UnicodeString FURL;
  UnicodeString FProxyHost;
  int FProxyPort = 0;
  RawByteString FResponse;
  std::int64_t FResponseLimit = -1;
  std::unique_ptr<Exception> FException;
  THttpDownloadEvent FOnDownload = nullptr;
  THttpErrorEvent FOnError = nullptr;
  UnicodeString FHostName;
  UnicodeString FCertificateError;
  TStrings *FRequestHeaders = nullptr;
  std::unique_ptr<TStringList> FResponseHeaders;
  UnicodeString FCertificate;
  int FConnectTimeout = 0;
};

} // namespace linscp
