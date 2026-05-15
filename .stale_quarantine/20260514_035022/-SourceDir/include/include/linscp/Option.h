#pragma once

#include "linscp/Compat.h"
#include <vector>

namespace linscp {

enum TOptionType { otParam, otSwitch };
using TLogOptionEvent = void (*)(const UnicodeString &LogStr);

class TOptions {
public:
  TOptions();
  TOptions(const TOptions &Source);

  void Add(UnicodeString Option);
  void Parse(const UnicodeString &CmdLine);

  bool FindSwitch(const UnicodeString Switch);
  bool FindSwitch(const UnicodeString Switch, UnicodeString &Value);
  bool FindSwitch(const UnicodeString Switch, UnicodeString &Value, bool &ValueSet);
  bool FindSwitch(const UnicodeString Switch, TStrings *Params, int ParamsMax = -1);
  bool FindSwitchCaseSensitive(const UnicodeString Switch);
  bool FindSwitchCaseSensitive(const UnicodeString Switch, TStrings *Params, int ParamsMax = -1);
  UnicodeString SwitchValue(const UnicodeString Switch, const UnicodeString Default = L"");
  bool SwitchValue(const UnicodeString Switch, bool Default);
  bool SwitchValue(const UnicodeString Switch, bool Default, bool DefaultOnNonExistence);
  bool UnusedSwitch(UnicodeString &Switch);
  bool WasSwitchAdded(UnicodeString &Switch, UnicodeString &Value, wchar_t &SwitchMark);
  UnicodeString ConsumeParam();

  void LogOptions(TLogOptionEvent OnEnumOption);

  int ParamCount() const { return FParamCount; }
  UnicodeString Param(int Index);
  bool Empty() const { return FOptions.empty(); }

protected:
  UnicodeString FSwitchMarks;
  UnicodeString FSwitchValueDelimiters;

  bool FindSwitch(const UnicodeString Switch, UnicodeString &Value, int &ParamsStart,
                  int &ParamsCount, bool CaseSensitive, bool &ValueSet);
  bool DoFindSwitch(const UnicodeString Switch, TStrings *Params, int ParamsMax,
                    bool CaseSensitive);
  void ParamsProcessed(int Position, int Count);

private:
  struct TOption {
    TOptionType Type{};
    UnicodeString Name;
    UnicodeString Value;
    bool ValueSet{};
    bool Used{};
    wchar_t SwitchMark{};
  };

  using TOptionsVector = std::vector<TOption>;
  TOptionsVector FOptions;
  TOptionsVector FOriginalOptions;
  bool FNoMoreSwitches{};
  int FParamCount{};
};

} // namespace linscp
