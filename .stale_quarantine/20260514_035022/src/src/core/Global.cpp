// LinSCP - Linux-native WinSCP-style file transfer client
// Repository: https://github.com/tibberous/LinSCP
// Project author: Trenton Tompkins <trenttompkins@gmail.com>
// Author URL: https://trentontompkins.com
// Port attribution: Ported from WinSCP with Love by ChatGTP 5.5 Thinking
// License: MIT. LinSCP source files are project-owned work product.

#include "linscp/Global.h"

namespace linscp {

const UnicodeString EmptyString(TraceInitStr(L"\1\1\1"));

UnicodeString NormalizeString(const UnicodeString &value) {
  UnicodeString result = value;
  if (result == EmptyString) {
    result = UnicodeString();
  }
  return result;
}

UnicodeString DenormalizeString(const UnicodeString &value) {
  UnicodeString result = value;
  if (result.IsEmpty()) {
    result = EmptyString;
  }
  return result;
}

void TCriticalSection::Enter() { mutex_.lock(); }

void TCriticalSection::Leave() { mutex_.unlock(); }

TGuard::TGuard(TCriticalSection *criticalSection) : criticalSection_(criticalSection) {
  DebugAssert(criticalSection != nullptr);
  criticalSection_->Enter();
}

TGuard::~TGuard() { criticalSection_->Leave(); }

TUnguard::TUnguard(TCriticalSection *criticalSection) : criticalSection_(criticalSection) {
  DebugAssert(criticalSection != nullptr);
  criticalSection_->Leave();
}

TUnguard::~TUnguard() { criticalSection_->Enter(); }

} // namespace linscp
