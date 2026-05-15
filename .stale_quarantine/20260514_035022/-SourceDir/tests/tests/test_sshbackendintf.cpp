#include "linscp/SshBackendIntf.h"

#include <cassert>
#include <iostream>

using namespace linscp;

int main() {
  assert(!SshBackendInitialized());
  SshBackendInitialize();
  assert(SshBackendInitialized());
  assert(SshBackendShouldSaveRandomSeed());
  DontSaveRandomSeed();
  assert(!SshBackendShouldSaveRandomSeed());
  ssh_cipher cipher{"aes256-ctr"};
  assert(GetCipherName(&cipher) == L"aes256-ctr");
  assert(GetCipherGroup(&cipher) == 1);
  SshBackendFinalize();
  assert(!SshBackendInitialized());
  std::cout << "LinSCP SshBackendIntf port smoke test passed\n";
  return 0;
}
