#pragma once

#include "linscp/Compat.h"
#include "linscp/FileBuffer.h"

namespace linscp {

void CryptographyInitialize();
void CryptographyFinalize();
void RequireTls();
RawByteString ScramblePassword(UnicodeString Password);
bool UnscramblePassword(RawByteString Scrambled, UnicodeString &Password);
void AES256EncyptWithMAC(RawByteString Input, UnicodeString Password, RawByteString &Output);
bool AES256DecryptWithMAC(RawByteString Input, UnicodeString Password, RawByteString &Output);
void AES256CreateVerifier(UnicodeString Input, RawByteString &Verifier);
bool AES256Verify(UnicodeString Input, RawByteString Verifier);
int IsValidPassword(UnicodeString Password);
int PasswordMaxLength();
RawByteString GenerateEncryptKey();
void ValidateEncryptKey(const RawByteString &Key);

using AESContext = void;

class TEncryption {
public:
  explicit TEncryption(const RawByteString &Key);
  ~TEncryption() noexcept;

  static bool IsEncryptedFileName(const UnicodeString &FileName);
  void Encrypt(TFileBuffer &Buffer, bool Last);
  void Decrypt(TFileBuffer &Buffer);
  bool DecryptEnd(TFileBuffer &Buffer);
  UnicodeString EncryptFileName(const UnicodeString &FileName);
  UnicodeString DecryptFileName(const UnicodeString &FileName);
  static int GetOverhead();
  static int RoundToBlock(int Size);
  static int RoundToBlockDown(int Size);

private:
  RawByteString FKey;
  bool FOutputtedHeader = false;
  void Aes(char *Buffer, int Size);
};

} // namespace linscp
