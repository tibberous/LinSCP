// LinSCP - Linux-native WinSCP-style file transfer client
// Repository: https://github.com/tibberous/LinSCP
// Project author: Trenton Tompkins <trenttompkins@gmail.com>
// Author URL: https://trentontompkins.com
// Port attribution: Ported from WinSCP with Love by ChatGTP 5.5 Thinking
// License: MIT. LinSCP source files are project-owned work product.

#include "linscp/Http.h"

namespace linscp {

const int BasicHttpResponseLimit = 102400;

THttp::THttp() : FResponseHeaders(std::make_unique<TStringList>()) {}

THttp::~THttp() = default;

bool THttp::IsMockUrl() const {
  return FURL.SubString(1, 7) == L"mock://";
}

void THttp::ResetResponse() {
  FResponse = RawByteString();
  FCertificateError = UnicodeString();
  FException.reset();
  if (FResponseHeaders) {
    FResponseHeaders->Clear();
  }
}

void THttp::SendRequest(const char *Method, const UnicodeString &Request) {
  ResetResponse();
  if (IsMockUrl()) {
    MockSendRequest(Method, Request);
    return;
  }

  if (FOnError != nullptr) {
    FOnError(this, 0, L"HTTP transport is not linked in the current Linux/GCC port pass");
  }
  throw Exception(L"HTTP transport is not linked in the current Linux/GCC port pass");
}

void THttp::MockSendRequest(const char *Method, const UnicodeString &Request) {
  FHostName = L"mock";
  FResponseHeaders->SetValue(L"X-LinSCP-Mock", L"1");
  FResponseHeaders->SetValue(L"X-LinSCP-Method", UnicodeString(Method));

  RawByteString body;
  if (Request.IsEmpty()) {
    body = RawByteString(FURL.SubString(8, FURL.Length()).LowerCase());
  } else {
    body = UTF8String(Request);
  }

  if (NeonBodyReader(this, body.c_str(), static_cast<size_t>(body.Length())) != 0) {
    if (dynamic_cast<EAbort *>(FException.get()) != nullptr) {
      throw EAbort(FException->Message());
    }
    if (FException != nullptr) {
      throw ExtException(FException.get());
    }
    throw EAbort(L"HTTP transfer cancelled");
  }
}

void THttp::Get() { SendRequest("GET", UnicodeString()); }
void THttp::Post(const UnicodeString &Request) { SendRequest("POST", Request); }
void THttp::Put(const UnicodeString &Request) { SendRequest("PUT", Request); }

UnicodeString THttp::Response() const { return UTF8ToString(FResponse); }

std::int64_t THttp::ResponseLength() const { return FResponse.Length(); }

bool THttp::IsCertificateError() const { return !FCertificateError.IsEmpty(); }

int THttp::NeonBodyReader(void *UserData, const char *Buf, size_t Len) {
  auto *Http = static_cast<THttp *>(UserData);
  return Http->NeonBodyReaderImpl(Buf, Len);
}

int THttp::NeonBodyReaderImpl(const char *Buf, size_t Len) {
  bool ok = true;
  if (FResponseLimit < 0 || ResponseLength() + static_cast<std::int64_t>(Len) <= FResponseLimit) {
    FResponse += RawByteString(std::string(Buf, Len));

    if (FOnDownload != nullptr) {
      bool cancel = false;
      try {
        FOnDownload(this, ResponseLength(), cancel);
      } catch (Exception &E) {
        FException = std::make_unique<ExtException>(&E);
        ok = false;
      }

      if (cancel) {
        FException = std::make_unique<EAbort>(L"HTTP transfer cancelled");
        ok = false;
      }
    }
  }
  return ok ? 0 : 1;
}

} // namespace linscp
