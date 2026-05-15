#pragma once

#include "linscp/Compat.h"
#include <cstddef>

namespace linscp {

constexpr int PWALG_SIMPLE = 1;
constexpr int PWALG_SIMPLE_MAGIC = 0xA3;
constexpr int PWALG_SIMPLE_MAXLEN = 50;
constexpr int PWALG_SIMPLE_FLAG = 0xFF;

RawByteString EncryptPassword(UnicodeString password, UnicodeString key, Integer algorithm = PWALG_SIMPLE);
UnicodeString DecryptPassword(RawByteString password, UnicodeString key, Integer algorithm = PWALG_SIMPLE);
RawByteString SetExternalEncryptedPassword(RawByteString password);
bool GetExternalEncryptedPassword(RawByteString encrypted, RawByteString &password);
bool WindowsValidateCertificate(const unsigned char *certificate, size_t len, UnicodeString &error);

} // namespace linscp
