#include "linscp/SecureShell.h"

#include <cassert>
#include <iostream>

using namespace linscp;

int main() {
  TSessionData data;
  data.ParseUrl(L"sftp://trenton@example.com:22/");
  TConfiguration config;
  TSecureShell shell(nullptr, &data, nullptr, &config);
  shell.Open();
  assert(shell.Active());
  assert(shell.Ready());
  assert(shell.UserName() == L"trenton");
  shell.SendLine(L"hello");
  assert(shell.ReceiveLine() == L"hello");
  shell.AddStdError("err", 3);
  assert(shell.GetStdError() == L"err");
  shell.UpdatePortFwdSocket(22, true);
  UnicodeString sha;
  UnicodeString md5;
  shell.GetHostKeyFingerprint(sha, md5);
  assert(!sha.IsEmpty());
  shell.Close();
  assert(!shell.Active());
  std::cout << "LinSCP SecureShell port smoke test passed\n";
  return 0;
}
