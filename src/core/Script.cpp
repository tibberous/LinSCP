// LinSCP - Linux-native WinSCP-style file transfer client
// Repository: https://github.com/tibberous/LinSCP
// Project author: Trenton Tompkins <trenttompkins@gmail.com>
// Author URL: https://trentontompkins.com
// Port attribution: Ported from WinSCP with Love by ChatGTP 5.5 Thinking
// License: MIT. LinSCP source files are project-owned work product.

#include "linscp/Script.h"

namespace linscp {

TScript::TScript(TTerminal *terminal) : FTerminal(terminal) {}

void TScript::AddLine(const UnicodeString &line) {
  UnicodeString trimmed = line.Trim();
  if (trimmed.IsEmpty() || trimmed[1] == L'#') return;
  UnicodeString rest = trimmed;
  UnicodeString name;
  CutToken(rest, name);
  FCommands.push_back({name.LowerCase(), rest.Trim()});
}

void TScript::LoadFromStrings(TStrings *lines) { if (lines) for (const UnicodeString &line : lines->ValuesVector()) AddLine(line); }
void TScript::Clear() { FCommands.clear(); FExecuted.clear(); }

void TScript::Execute() {
  for (const TScriptCommand &cmd : FCommands) {
    UnicodeString record = cmd.Name + (cmd.Params.IsEmpty() ? L"" : UnicodeString(L" ") + cmd.Params);
    FExecuted.push_back(record);
    if (FTerminal != nullptr) {
      if (cmd.Name == L"open") FTerminal->Open();
      else if (cmd.Name == L"close") FTerminal->Close();
      else if (cmd.Name == L"cd") FTerminal->ChangeDirectory(cmd.Params);
      FTerminal->LogEvent(UnicodeString(L"script: ") + record);
    }
  }
}

} // namespace linscp
