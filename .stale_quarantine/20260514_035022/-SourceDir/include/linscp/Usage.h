#pragma once

#include "linscp/Compat.h"
#include "linscp/HierarchicalStorage.h"
#include "linscp/FileInfo.h"

#include <map>
#include <mutex>

namespace linscp {

class TConfiguration;

class TUsage : public TObject {
public:
  explicit TUsage(TConfiguration *Configuration);
  ~TUsage() override = default;

  void Set(const UnicodeString &Key, const UnicodeString &Value);
  void Set(const UnicodeString &Key, const wchar_t *Value);
  void Set(const UnicodeString &Key, int Value);
  void Set(const UnicodeString &Key, bool Value);
  int Inc(const UnicodeString &Key, int Increment = 1);
  void SetMax(const UnicodeString &Key, int Value);
  void IncAndSetMax(const UnicodeString &IncKey, const UnicodeString &MaxKey, int Value);
  UnicodeString Get(const UnicodeString &Key) const;

  void UpdateCurrentVersion();
  void Reset();

  void Default();
  void Load(THierarchicalStorage *Storage);
  void Save(THierarchicalStorage *Storage) const;
  UnicodeString Serialize(const UnicodeString &Delimiter = L"&", const UnicodeString &Filter = L"") const;

  static int CalculateCounterSize(long long Size);

  bool Collect() const { return FCollect; }
  void SetCollect(bool value);

private:
  using TCounters = std::map<UnicodeString, int>;

  mutable std::recursive_mutex FMutex;
  TConfiguration *FConfiguration;
  TCounters FPeriodCounters;
  TCounters FLifetimeCounters;
  TStringList FValues;
  bool FCollect = true;

  void UpdateLastReport();
  void Load(THierarchicalStorage *Storage, const UnicodeString &Name, TCounters &Counters);
  void Save(THierarchicalStorage *Storage, const UnicodeString &Name, const TCounters &Counters) const;
  int Inc(const UnicodeString &Key, TCounters &Counters, int Increment);
  void SetMax(const UnicodeString &Key, int Value, TCounters &Counters);
  void Serialize(UnicodeString &List, const UnicodeString &Name, const TCounters &Counters,
                 const UnicodeString &Delimiter, const UnicodeString &FilterUpper) const;
  void Serialize(UnicodeString &List, const UnicodeString &Name, const UnicodeString &Value,
                 const UnicodeString &Delimiter, const UnicodeString &FilterUpper) const;
  void ResetLastExceptions();
  void ResetValue(const UnicodeString &Key);
};

extern const UnicodeString LastInternalExceptionCounter;
extern const UnicodeString LastUpdateExceptionCounter;

} // namespace linscp
