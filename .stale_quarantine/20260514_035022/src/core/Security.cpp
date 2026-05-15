// LinSCP - Linux-native WinSCP-style file transfer client
// Repository: https://github.com/tibberous/LinSCP
// Project author: Trenton Tompkins <trenttompkins@gmail.com>
// Author URL: https://trentontompkins.com
// Port attribution: Ported from WinSCP with Love by ChatGTP 5.5 Thinking
// License: MIT. LinSCP source files are project-owned work product.

#include "linscp/Security.h"

#include <limits>

namespace linscp {

constexpr int PWALG_SIMPLE_INTERNAL = 0x00;
constexpr int PWALG_SIMPLE_EXTERNAL = 0x01;
constexpr int PWALG_SIMPLE_INTERNAL2 = 0x02;
static RawByteString PWALG_SIMPLE_STRING("0123456789ABCDEF");

static RawByteString SimpleEncryptChar(unsigned char ch) {
  ch = static_cast<unsigned char>((~ch) ^ PWALG_SIMPLE_MAGIC);
  RawByteString result("..");
  result[1] = PWALG_SIMPLE_STRING[((ch & 0xF0U) >> 4U) + 1];
  result[2] = PWALG_SIMPLE_STRING[((ch & 0x0FU) >> 0U) + 1];
  return result;
}

static unsigned char SimpleDecryptNextChar(RawByteString &str) {
  if (str.Length() >= 2) {
    const int high = PWALG_SIMPLE_STRING.Pos(str.c_str()[0]) - 1;
    const int low = PWALG_SIMPLE_STRING.Pos(str.c_str()[1]) - 1;
    const unsigned char result = static_cast<unsigned char>(~(((high << 4) + low) ^ PWALG_SIMPLE_MAGIC));
    str.Delete(1, 2);
    return result;
  }
  return 0x00;
}

RawByteString EncryptPassword(UnicodeString unicodePassword, UnicodeString unicodeKey, Integer /*algorithm*/) {
  UTF8String password(unicodePassword);
  UTF8String key(unicodeKey);

  RawByteString result;

  if (RandomSeedValue() == 0) {
    Randomize();
  }
  password = key + password;
  result += SimpleEncryptChar(static_cast<unsigned char>(PWALG_SIMPLE_FLAG));
  const int len = password.Length();
  if (len > std::numeric_limits<unsigned char>::max()) {
    result += SimpleEncryptChar(static_cast<unsigned char>(PWALG_SIMPLE_INTERNAL2));
    result += SimpleEncryptChar(static_cast<unsigned char>(len >> 8));
    result += SimpleEncryptChar(static_cast<unsigned char>(len & 0xFF));
  } else {
    result += SimpleEncryptChar(static_cast<unsigned char>(PWALG_SIMPLE_INTERNAL));
    result += SimpleEncryptChar(static_cast<unsigned char>(len));
  }
  const int dataLen = (result.Length() / 2) + 1 + password.Length();
  const int shift = (dataLen < PWALG_SIMPLE_MAXLEN) ? RandomInt(PWALG_SIMPLE_MAXLEN - dataLen) : 0;
  result += SimpleEncryptChar(static_cast<unsigned char>(shift));
  for (int index = 0; index < shift; ++index) {
    result += SimpleEncryptChar(static_cast<unsigned char>(RandomInt(256)));
  }
  for (int index = 0; index < password.Length(); ++index) {
    result += SimpleEncryptChar(static_cast<unsigned char>(password.c_str()[index]));
  }
  while (result.Length() < PWALG_SIMPLE_MAXLEN * 2) {
    result += SimpleEncryptChar(static_cast<unsigned char>(RandomInt(256)));
  }
  return result;
}

UnicodeString DecryptPassword(RawByteString password, UnicodeString unicodeKey, Integer /*algorithm*/) {
  int length = 0;
  const unsigned char flag = SimpleDecryptNextChar(password);
  if (flag == PWALG_SIMPLE_FLAG) {
    const unsigned char version = SimpleDecryptNextChar(password);
    if (version == PWALG_SIMPLE_INTERNAL) {
      length = SimpleDecryptNextChar(password);
    } else if (version == PWALG_SIMPLE_INTERNAL2) {
      length = (static_cast<int>(SimpleDecryptNextChar(password)) << 8) + SimpleDecryptNextChar(password);
    } else {
      length = -1;
    }
  } else {
    length = flag;
  }

  UTF8String result;
  if (length >= 0) {
    password.Delete(1, static_cast<Integer>(SimpleDecryptNextChar(password)) * 2);
    for (int index = 0; index < length; ++index) {
      result += static_cast<char>(SimpleDecryptNextChar(password));
    }
    if (flag == PWALG_SIMPLE_FLAG) {
      UTF8String key(unicodeKey);
      if (result.SubString(1, key.Length()) != key) {
        result = UTF8String();
      } else {
        result.Delete(1, key.Length());
      }
    }
  }
  return UTF8ToString(result);
}

RawByteString SetExternalEncryptedPassword(RawByteString password) {
  RawByteString result;
  result += SimpleEncryptChar(static_cast<unsigned char>(PWALG_SIMPLE_FLAG));
  result += SimpleEncryptChar(static_cast<unsigned char>(PWALG_SIMPLE_EXTERNAL));
  result += UTF8String(BytesToHex(reinterpret_cast<const unsigned char *>(password.c_str()), password.Length()));
  return result;
}

bool GetExternalEncryptedPassword(RawByteString encrypted, RawByteString &password) {
  const bool result =
      (SimpleDecryptNextChar(encrypted) == PWALG_SIMPLE_FLAG) &&
      (SimpleDecryptNextChar(encrypted) == PWALG_SIMPLE_EXTERNAL);
  if (result) {
    password = HexToBytes(UTF8ToString(encrypted));
  }
  return result;
}

bool WindowsValidateCertificate(const unsigned char *certificate, size_t len, UnicodeString &error) {
  (void)certificate;
  (void)len;
  error = L"Windows certificate-chain validation is not implemented on Linux yet; replace with OpenSSL trust-store validation in a later pass";
  return false;
}

} // namespace linscp
