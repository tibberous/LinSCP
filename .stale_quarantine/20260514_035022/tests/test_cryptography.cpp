#include "linscp/Cryptography.h"

#include <cassert>
#include <iostream>

using namespace linscp;

int main() {
  CryptographyInitialize();
  UnicodeString password;
  RawByteString scrambled = ScramblePassword(L"coffee");
  assert(UnscramblePassword(scrambled, password));
  assert(password == L"coffee");

  RawByteString encrypted;
  AES256EncyptWithMAC(RawByteString("payload"), L"secret", encrypted);
  RawByteString decrypted;
  assert(AES256DecryptWithMAC(encrypted, L"secret", decrypted));
  assert(decrypted == RawByteString("payload"));

  RawByteString verifier;
  AES256CreateVerifier(L"payload", verifier);
  assert(AES256Verify(L"payload", verifier));

  RawByteString key = GenerateEncryptKey();
  ValidateEncryptKey(key);
  TEncryption enc(key);
  TFileBuffer buffer;
  TMemoryStream stream;
  stream.Write("123456", 6);
  stream.Seek(0, soFromBeginning);
  buffer.LoadStream(&stream, 6, true);
  enc.Encrypt(buffer, true);
  enc.Decrypt(buffer);
  assert(std::string(buffer.Data(), buffer.Data() + buffer.Size()) == "123456");

  UnicodeString name = enc.EncryptFileName(L"file.txt");
  assert(TEncryption::IsEncryptedFileName(name));
  assert(enc.DecryptFileName(name) == L"file.txt");
  CryptographyFinalize();
  std::cout << "LinSCP Cryptography port smoke test passed\n";
  return 0;
}
