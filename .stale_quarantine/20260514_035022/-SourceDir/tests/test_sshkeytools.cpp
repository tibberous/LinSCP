#include "linscp/SshKeyTools.h"
#include "linscp/FileBuffer.h"

#include <cassert>
#include <cstdio>
#include <fstream>
#include <iostream>

using namespace linscp;

int main() {
  const char *path = "build/linscp-test-key.pub";
  {
    std::ofstream out(path);
    out << "ssh-ed25519 AAAATEST comment@example\n";
  }

  assert(KeyType(L"build/linscp-test-key.pub") == ktSSH2PublicOpenSSH);
  UnicodeString algorithm;
  UnicodeString comment;
  bool hasCertificate = true;
  RawByteString key = LoadPublicKey(L"build/linscp-test-key.pub", algorithm, comment, hasCertificate);
  assert(algorithm == L"ssh-ed25519");
  assert(key == RawByteString("AAAATEST"));
  assert(!hasCertificate);
  assert(comment == L"comment@example");

  UnicodeString fingerprint = L" SHA256:ABCDEF ";
  UnicodeString keyName;
  NormalizeFingerprint(fingerprint, keyName);
  assert(fingerprint == L"sha256:abcdef");
  assert(keyName == L"ssh-rsa");

  std::unique_ptr<TStrings> ciphers(SshCipherList());
  assert(ciphers->Count() >= 3);

  RawByteString bytes("abcdef");
  TMemoryStream stream;
  stream.Write(bytes.c_str(), bytes.Length());
  stream.Seek(0, soFromBeginning);
  assert(!CalculateFileChecksum(&stream, L"fnv").IsEmpty());

  std::remove(path);
  std::cout << "LinSCP SshKeyTools port smoke test passed\n";
  return 0;
}
