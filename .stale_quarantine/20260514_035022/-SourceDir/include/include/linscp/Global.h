#pragma once

#include "linscp/Compat.h"
#include <mutex>

namespace linscp {

#define LENOF(x) ((sizeof((x))) / (sizeof(*(x))))
#define FLAGCLEAR(SET, FLAG) (((SET) & (FLAG)) == 0)
#define FLAGMASK(ENABLE, FLAG) ((ENABLE) ? (FLAG) : 0)
#define ACCESS_VIOLATION_TEST                                                                 \
  {                                                                                            \
    (*((int *)nullptr)) = 0;                                                                   \
  }
#define DebugCheck(p) DebugAssert(p)
#define DebugAlwaysFalse(p) (p)
#define DebugNotNull(p) (p)
#define TraceInitPtr(p) (p)
#define TraceInitStr(p) (p)
#define DebugUsedArg(p) (void)(p)
#define EXCEPT noexcept(false)
#define NORETURN [[noreturn]]
#define UNREACHABLE_AFTER_NORETURN(STATEMENT)

UnicodeString NormalizeString(const UnicodeString &value);
UnicodeString DenormalizeString(const UnicodeString &value);

class TCriticalSection : public TObject {
public:
  void Enter();
  void Leave();

private:
  std::recursive_mutex mutex_;
};

class TGuard {
public:
  explicit TGuard(TCriticalSection *criticalSection);
  ~TGuard();

private:
  TCriticalSection *criticalSection_;
};

class TUnguard {
public:
  explicit TUnguard(TCriticalSection *criticalSection);
  ~TUnguard();

private:
  TCriticalSection *criticalSection_;
};

} // namespace linscp
