// LinSCP - Linux-native WinSCP-style file transfer client
// Repository: https://github.com/tibberous/LinSCP
// Project author: Trenton Tompkins <trenttompkins@gmail.com>
// Author URL: https://trentontompkins.com
// Port attribution: Ported from WinSCP with Love by ChatGTP 5.5 Thinking
// License: MIT. LinSCP source files are project-owned work product.

#include "linscp/Usage.h"
#include "linscp/Configuration.h"

namespace linscp {

const UnicodeString LastInternalExceptionCounter(L"LastInternalException2");
const UnicodeString LastUpdateExceptionCounter(L"LastUpdateException");

TUsage::TUsage(TConfiguration *Configuration) : FConfiguration(Configuration) {
  FValues.Delimiter = L'&';
  FValues.StrictDelimiter = true;
  Default();
}

void TUsage::Default() {
  std::lock_guard<std::recursive_mutex> guard(FMutex);
  FPeriodCounters.clear();
  FLifetimeCounters.clear();
  FValues.Clear();
  if (Collect()) {
    Set(L"FirstUse", StandardTimestamp());
    Set(L"FirstVersion", FConfiguration != nullptr ? FConfiguration->CompoundVersion : 0);
    UpdateLastReport();
  }
}

void TUsage::Load(THierarchicalStorage *Storage) {
  std::lock_guard<std::recursive_mutex> guard(FMutex);
  Default();
  if (Storage == nullptr) {
    return;
  }

  if (Storage->OpenSubKey(L"Values", false)) {
    TStringList names;
    Storage->GetValueNames(&names);
    for (int index = 0; index < names.Count(); ++index) {
      const UnicodeString name = names[index];
      Set(name, Storage->ReadString(name, L""));
    }
    Storage->CloseSubKey();
  }

  Load(Storage, L"PeriodCounters", FPeriodCounters);
  Load(Storage, L"LifetimeCounters", FLifetimeCounters);
}

void TUsage::Load(THierarchicalStorage *Storage, const UnicodeString &Name, TCounters &Counters) {
  if (Storage != nullptr && Storage->OpenSubKey(Name, false)) {
    TStringList names;
    Storage->GetValueNames(&names);
    for (int index = 0; index < names.Count(); ++index) {
      const UnicodeString name = names[index];
      Counters[name] = Storage->ReadInteger(name, 0);
    }
    Storage->CloseSubKey();
  }
}

void TUsage::Save(THierarchicalStorage *Storage) const {
  std::lock_guard<std::recursive_mutex> guard(FMutex);
  if (Storage == nullptr) {
    return;
  }
  if (Storage->OpenSubKey(L"Values", true)) {
    Storage->ClearValues();
    Storage->WriteValues(const_cast<TStringList *>(&FValues), true);
    Storage->CloseSubKey();
  }
  Save(Storage, L"PeriodCounters", FPeriodCounters);
  Save(Storage, L"LifetimeCounters", FLifetimeCounters);
}

void TUsage::Save(THierarchicalStorage *Storage, const UnicodeString &Name, const TCounters &Counters) const {
  if (Storage != nullptr && Storage->OpenSubKey(Name, true)) {
    Storage->ClearValues();
    for (const auto &entry : Counters) {
      Storage->WriteInteger(entry.first, entry.second);
    }
    Storage->CloseSubKey();
  }
}

void TUsage::Set(const UnicodeString &Key, const UnicodeString &Value) {
  if (Collect()) {
    std::lock_guard<std::recursive_mutex> guard(FMutex);
    FValues.SetValue(Key, Value);
  }
}

void TUsage::Set(const UnicodeString &Key, const wchar_t *Value) { Set(Key, UnicodeString(Value)); }
void TUsage::Set(const UnicodeString &Key, int Value) { Set(Key, IntToStr(Value)); }
void TUsage::Set(const UnicodeString &Key, bool Value) { Set(Key, Value ? 1 : 0); }

UnicodeString TUsage::Get(const UnicodeString &Key) const {
  std::lock_guard<std::recursive_mutex> guard(FMutex);
  return FValues.GetValue(Key);
}

void TUsage::UpdateLastReport() { Set(L"LastReport", StandardTimestamp()); }

void TUsage::Reset() {
  std::lock_guard<std::recursive_mutex> guard(FMutex);
  UpdateLastReport();
  FPeriodCounters.clear();
  ResetLastExceptions();
}

void TUsage::UpdateCurrentVersion() {
  std::lock_guard<std::recursive_mutex> guard(FMutex);
  const int compoundVersion = FConfiguration != nullptr ? FConfiguration->CompoundVersion : 0;
  const int previousVersion = ZeroBuildNumber(StrToIntDef(Get(L"CurrentVersion"), 0));
  if (previousVersion != compoundVersion) {
    Set(L"Installed", StandardTimestamp());
  }
  if (previousVersion != 0) {
    if (previousVersion < compoundVersion) {
      Inc(L"Upgrades");
    } else if (previousVersion > compoundVersion) {
      Inc(L"Downgrades");
    }
    if (previousVersion != compoundVersion) {
      ResetLastExceptions();
    }
  }
  Set(L"CurrentVersion", compoundVersion);
}

void TUsage::ResetValue(const UnicodeString &Key) { FValues.DeleteName(Key); }

void TUsage::ResetLastExceptions() {
  ResetValue(LastInternalExceptionCounter);
  ResetValue(LastUpdateExceptionCounter);
}

int TUsage::Inc(const UnicodeString &Key, int Increment) {
  if (!Collect()) {
    return -1;
  }
  std::lock_guard<std::recursive_mutex> guard(FMutex);
  Inc(Key, FPeriodCounters, Increment);
  return Inc(Key, FLifetimeCounters, Increment);
}

int TUsage::Inc(const UnicodeString &Key, TCounters &Counters, int Increment) {
  int &value = Counters[Key];
  value += Increment;
  return value;
}

void TUsage::SetMax(const UnicodeString &Key, int Value) {
  if (Collect()) {
    std::lock_guard<std::recursive_mutex> guard(FMutex);
    SetMax(Key, Value, FPeriodCounters);
    SetMax(Key, Value, FLifetimeCounters);
  }
}

void TUsage::IncAndSetMax(const UnicodeString &IncKey, const UnicodeString &MaxKey, int Value) {
  Inc(IncKey, Value);
  SetMax(MaxKey, Value);
}

void TUsage::SetMax(const UnicodeString &Key, int Value, TCounters &Counters) {
  auto found = Counters.find(Key);
  if (found == Counters.end() || Value > found->second) {
    Counters[Key] = Value;
  }
}

void TUsage::SetCollect(bool value) {
  std::lock_guard<std::recursive_mutex> guard(FMutex);
  if (FCollect != value) {
    FCollect = value;
    if (!FCollect) {
      FPeriodCounters.clear();
      FLifetimeCounters.clear();
      FValues.Clear();
    } else {
      Default();
    }
  }
}

UnicodeString TUsage::Serialize(const UnicodeString &Delimiter, const UnicodeString &Filter) const {
  std::lock_guard<std::recursive_mutex> guard(FMutex);
  UnicodeString result;
  const UnicodeString filterUpper = Filter.UpperCase();
  for (int index = 0; index < FValues.Count(); ++index) {
    Serialize(result, FValues.NameAt(index), FValues.ValueFromIndex(index), Delimiter, filterUpper);
  }
  Serialize(result, L"Period", FPeriodCounters, Delimiter, filterUpper);
  Serialize(result, L"Lifetime", FLifetimeCounters, Delimiter, filterUpper);
  return result;
}

void TUsage::Serialize(UnicodeString &List, const UnicodeString &Name, const TCounters &Counters,
                       const UnicodeString &Delimiter, const UnicodeString &FilterUpper) const {
  for (const auto &entry : Counters) {
    Serialize(List, Name + entry.first, IntToStr(entry.second), Delimiter, FilterUpper);
  }
}

void TUsage::Serialize(UnicodeString &List, const UnicodeString &Name, const UnicodeString &Value,
                       const UnicodeString &Delimiter, const UnicodeString &FilterUpper) const {
  if (FilterUpper.IsEmpty() || Name.UpperCase().Pos(FilterUpper) > 0 || Value.UpperCase().Pos(FilterUpper) > 0) {
    AddToList(List, Name + L"=" + Value, Delimiter);
  }
}

int TUsage::CalculateCounterSize(long long Size) {
  const int sizeCounterFactor = 10240;
  return (Size <= 0) ? 0 : (Size < sizeCounterFactor ? 1 : static_cast<int>(Size / sizeCounterFactor));
}

} // namespace linscp
