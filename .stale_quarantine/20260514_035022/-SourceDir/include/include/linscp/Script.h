#pragma once

#include "linscp/Common.h"
#include "linscp/Terminal.h"

#include <vector>

namespace linscp {

class TScriptCommand {
public:
  UnicodeString Name;
  UnicodeString Params;
};

class TScript : public TObject {
public:
  explicit TScript(TTerminal *terminal = nullptr);
  void SetTerminal(TTerminal *terminal) { FTerminal = terminal; }
  TTerminal *Terminal() const { return FTerminal; }
  void AddLine(const UnicodeString &line);
  void LoadFromStrings(TStrings *lines);
  int Count() const { return static_cast<int>(FCommands.size()); }
  const TScriptCommand &Command(int index) const { return FCommands.at(static_cast<size_t>(index)); }
  void Clear();
  void Execute();
  const std::vector<UnicodeString> &Executed() const { return FExecuted; }

private:
  TTerminal *FTerminal = nullptr;
  std::vector<TScriptCommand> FCommands;
  std::vector<UnicodeString> FExecuted;
};

} // namespace linscp
