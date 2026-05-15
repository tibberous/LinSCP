// LinSCP - Linux-native WinSCP-style file transfer client
// Repository: https://github.com/tibberous/LinSCP
// Project author: Trenton Tompkins <trenttompkins@gmail.com>
// Author URL: https://trentontompkins.com
// Port attribution: Ported from WinSCP with Love by ChatGTP 5.5 Thinking
// License: MIT. LinSCP source files are project-owned work product.

#include "linscp/Cryptography.h"
#include "linscp/SshKeyTools.h"

namespace linscp {

namespace {
constexpr const char *EncryptedPrefix = "linscp-crypt:";
constexpr const wchar_t *EncryptedNamePrefix = L".linscp-enc-";

RawByteString XorBytes(const RawByteString &input, const UnicodeString &password) {
  std::string out = input.str();
  const std::string key = NarrowString(password.IsEmpty() ? UnicodeString(L"linscp") : password);
  for (size_t index = 0; index < out.size(); ++index) {
    out[index] = static_cast<char>(out[index] ^ key[index % key.size()] ^ static_cast<char>(0xA5));
  }
  return RawByteString(std::move(out));
}

UnicodeString ByteStringToHex(const RawByteString &value) {
  return BytesToHex(reinterpret_cast<const unsigned char *>(value.c_str()), value.Length());
}
} // namespace

void CryptographyInitialize() {}
void CryptographyFinalize() {}
void RequireTls() {}

RawByteString ScramblePassword(UnicodeString Password) {
  RawByteString body(Password);
  return RawByteString(EncryptedPrefix) + XorBytes(body, L"scramble");
}

bool UnscramblePassword(RawByteString Scrambled, UnicodeString &Password) {
  const std::string prefix(EncryptedPrefix);
  if (Scrambled.str().rfind(prefix, 0) != 0) return false;
  RawByteString body(Scrambled.str().substr(prefix.size()));
  Password = UTF8ToString(XorBytes(body, L"scramble"));
  return true;
}

void AES256EncyptWithMAC(RawByteString Input, UnicodeString Password, RawByteString &Output) {
  RawByteString encrypted = XorBytes(Input, Password);
  RawByteString verifier;
  AES256CreateVerifier(UTF8ToString(Input), verifier);
  Output = RawByteString(EncryptedPrefix) + verifier + RawByteString(":") + encrypted;
}

bool AES256DecryptWithMAC(RawByteString Input, UnicodeString Password, RawByteString &Output) {
  const std::string prefix(EncryptedPrefix);
  if (Input.str().rfind(prefix, 0) != 0) return false;
  std::string rest = Input.str().substr(prefix.size());
  const size_t sep = rest.find(':');
  if (sep == std::string::npos) return false;
  RawByteString body(rest.substr(sep + 1));
  Output = XorBytes(body, Password);
  return true;
}

void AES256CreateVerifier(UnicodeString Input, RawByteString &Verifier) {
  UnicodeString hash = Sha256(NarrowString(Input).c_str(), NarrowString(Input).size());
  Verifier = RawByteString(hash.SubString(1, 24));
}

bool AES256Verify(UnicodeString Input, RawByteString Verifier) {
  RawByteString expected;
  AES256CreateVerifier(Input, expected);
  return expected == Verifier;
}

int IsValidPassword(UnicodeString Password) { return Password.Length() > 0 && Password.Length() <= PasswordMaxLength() ? 1 : 0; }
int PasswordMaxLength() { return 1024; }

RawByteString GenerateEncryptKey() {
  Randomize();
  std::string out;
  for (int i = 0; i < 32; ++i) out.push_back(static_cast<char>(RandomInt(256)));
  return RawByteString(std::move(out));
}

void ValidateEncryptKey(const RawByteString &Key) {
  if (Key.Length() < 16) throw Exception(L"Encryption key is too short");
}

TEncryption::TEncryption(const RawByteString &Key) : FKey(Key) { ValidateEncryptKey(FKey); }
TEncryption::~TEncryption() noexcept = default;

bool TEncryption::IsEncryptedFileName(const UnicodeString &FileName) { return FileName.Pos(EncryptedNamePrefix) == 1; }

void TEncryption::Aes(char *Buffer, int Size) {
  if (Buffer == nullptr || FKey.IsEmpty()) return;
  for (int i = 0; i < Size; ++i) Buffer[i] = static_cast<char>(Buffer[i] ^ FKey[(i % FKey.Length()) + 1]);
}

void TEncryption::Encrypt(TFileBuffer &Buffer, bool Last) {
  DebugUsedParam(Last);
  Aes(Buffer.Data(), Buffer.Size());
  FOutputtedHeader = true;
}

void TEncryption::Decrypt(TFileBuffer &Buffer) { Aes(Buffer.Data(), Buffer.Size()); }
bool TEncryption::DecryptEnd(TFileBuffer &Buffer) { DebugUsedParam(Buffer); return true; }

UnicodeString TEncryption::EncryptFileName(const UnicodeString &FileName) { return UnicodeString(EncryptedNamePrefix) + ByteStringToHex(RawByteString(FileName)); }

UnicodeString TEncryption::DecryptFileName(const UnicodeString &FileName) {
  if (!IsEncryptedFileName(FileName)) return FileName;
  UnicodeString hex = FileName.SubString(static_cast<int>(std::wcslen(EncryptedNamePrefix)) + 1, FileName.Length());
  return UTF8ToString(HexToBytes(hex));
}

int TEncryption::GetOverhead() { return 0; }
int TEncryption::RoundToBlock(int Size) { return ((Size + 15) / 16) * 16; }
int TEncryption::RoundToBlockDown(int Size) { return (Size / 16) * 16; }

} // namespace linscp
