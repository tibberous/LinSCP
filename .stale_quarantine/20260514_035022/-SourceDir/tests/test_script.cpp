#include "linscp/Script.h"
#include <cassert>

using namespace linscp;

int main() {
  TTerminal terminal;
  TScript script(&terminal);
  script.AddLine(L"# ignored");
  script.AddLine(L"open sftp://example");
  script.AddLine(L"cd /pub");
  script.AddLine(L"close");
  assert(script.Count() == 3);
  assert(script.Command(1).Name == L"cd");
  script.Execute();
  assert(script.Executed().size() == 3);
  assert(terminal.CurrentDirectory() == L"/pub");
  assert(!terminal.Active());
  assert(terminal.LogMessages().size() >= 3);
  return 0;
}
