#include "linscp/Security.h"
#include <iostream>
#include <stdexcept>

using namespace linscp;

static void require(bool ok, const char *message) {
  if (!ok) {
    throw std::runtime_error(message);
  }
}

int main() {
  const UnicodeString password = L"secret-password";
  const UnicodeString key = L"session-key";

  RawByteString encrypted = EncryptPassword(password, key);
  require(encrypted.Length() >= PWALG_SIMPLE_MAXLEN * 2, "encrypted password should have padded simple-algorithm length");
  require(DecryptPassword(encrypted, key) == password, "password should decrypt with matching key");
  require(DecryptPassword(encrypted, L"wrong-key").IsEmpty(), "password should not decrypt with wrong key");

  UnicodeString longPassword;
  for (int i = 0; i < 300; ++i) {
    longPassword += L'x';
  }
  RawByteString longEncrypted = EncryptPassword(longPassword, key);
  require(DecryptPassword(longEncrypted, key) == longPassword, "long password should use extended simple format and round-trip");

  RawByteString external("plain-external-secret");
  RawByteString wrapped = SetExternalEncryptedPassword(external);
  RawByteString recovered;
  require(GetExternalEncryptedPassword(wrapped, recovered), "external encrypted password should be detected");
  require(recovered == external, "external encrypted password should round-trip");

  UnicodeString certError;
  require(!WindowsValidateCertificate(nullptr, 0, certError), "Linux certificate stub should currently report false");
  require(!certError.IsEmpty(), "Linux certificate stub should explain missing implementation");

  std::cout << "LinSCP Security port smoke test passed" << std::endl;
  return 0;
}
