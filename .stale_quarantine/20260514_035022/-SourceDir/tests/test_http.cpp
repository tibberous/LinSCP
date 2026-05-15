#include "linscp/Http.h"

#include <iostream>
#include <stdexcept>

using namespace linscp;

namespace {
int DownloadCalls = 0;
std::int64_t LastSize = 0;
bool CancelDownload = false;

void OnDownload(THttp *, std::int64_t Size, bool &Cancel) {
  ++DownloadCalls;
  LastSize = Size;
  Cancel = CancelDownload;
}

int ErrorStatus = -1;
UnicodeString ErrorMessage;
void OnError(THttp *, int Status, const UnicodeString &Message) {
  ErrorStatus = Status;
  ErrorMessage = Message;
}

void Require(bool value, const char *message) {
  if (!value) {
    throw std::runtime_error(message);
  }
}
} // namespace

int main() {
  THttp http;
  http.SetURL(L"mock://HelloWorld");
  http.SetOnDownload(OnDownload);
  http.Get();
  Require(http.Response() == L"helloworld", "mock GET response mismatch");
  Require(http.ResponseLength() == 10, "response length mismatch");
  Require(http.ResponseHeaders()->GetValue(L"X-LinSCP-Mock") == L"1", "mock header missing");
  Require(http.ResponseHeaders()->GetValue(L"X-LinSCP-Method") == L"GET", "method header mismatch");
  Require(DownloadCalls == 1 && LastSize == 10, "download callback mismatch");

  http.SetResponseLimit(4);
  http.Get();
  Require(http.ResponseLength() == 0, "response should not be appended when limit is exceeded");

  http.SetResponseLimit(-1);
  http.Post(L"Posted Body");
  Require(http.Response() == L"Posted Body", "mock POST response mismatch");
  Require(http.ResponseHeaders()->GetValue(L"X-LinSCP-Method") == L"POST", "POST method header mismatch");

  CancelDownload = true;
  bool cancelled = false;
  try {
    http.Put(L"Cancel Me");
  } catch (const EAbort &) {
    cancelled = true;
  }
  Require(cancelled, "cancelled transfer should throw EAbort");
  CancelDownload = false;

  THttp real;
  real.SetURL(L"https://example.invalid/");
  real.SetOnError(OnError);
  bool failed = false;
  try {
    real.Get();
  } catch (const Exception &) {
    failed = true;
  }
  Require(failed, "non-mock HTTP should fail until Linux transport is linked");
  Require(ErrorStatus == 0 && !ErrorMessage.IsEmpty(), "error callback should run for unlinked transport");

  std::cout << "LinSCP Http port smoke test passed" << std::endl;
  return 0;
}
