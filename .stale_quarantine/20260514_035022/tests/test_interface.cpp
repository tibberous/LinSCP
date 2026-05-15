#include "linscp/Interface.h"

#include <chrono>
#include <iostream>
#include <thread>

using namespace linscp;

namespace {
int Worker(void *arg) {
  auto *value = static_cast<int *>(arg);
  *value += 1;
  return 0;
}
}

int main() {
  if (AppNameString() != L"LinSCP") {
    return 1;
  }

  CopyToClipboard(L"  copied text  ");
  UnicodeString text;
  if (!TextFromClipboard(text, true) || text != L"copied text") {
    return 2;
  }

  UnicodeString name;
  UnicodeString caption;
  AnswerNameAndCaption(qaYesToAll, name, caption);
  if (name != L"yestoall" || caption != L"Yes to All") {
    return 3;
  }

  TQueryParams params(qpFatalAbort, L"help-topic");
  TQueryParams copy(params);
  if (copy.Params != qpFatalAbort || copy.HelpKeyword != L"help-topic") {
    return 4;
  }

  if (!IsAuthenticationPrompt(pkPassword) || !IsPasswordPrompt(pkProxyAuth, nullptr)) {
    return 5;
  }

  TClipboardHandler handler;
  handler.Text = L"handler text";
  unsigned int answer = qaOK;
  handler.Copy(nullptr, answer);
  if (!TextFromClipboard(text, false) || text != L"handler text") {
    return 6;
  }

  int value = 41;
  TThreadID threadId;
  if (StartThread(nullptr, 0, Worker, &value, 0, threadId) == 0) {
    return 7;
  }
  for (int i = 0; i < 50 && value != 42; ++i) {
    std::this_thread::sleep_for(std::chrono::milliseconds(5));
  }
  if (value != 42) {
    return 8;
  }

  std::cout << "LinSCP Interface port smoke test passed\n";
  return 0;
}
