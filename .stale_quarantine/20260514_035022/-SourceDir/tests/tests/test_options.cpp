#include "linscp/Option.h"
#include <iostream>
#include <stdexcept>

using namespace linscp;

static void require(bool value, const char *message) {
  if (!value) {
    throw std::runtime_error(message);
  }
}

int main() {
  TOptions options;
  options.Parse(L"/log=trace.txt --batch on local.txt \"remote folder/file.txt\"");

  UnicodeString value;
  require(options.FindSwitch(L"log", value), "expected /log switch");
  require(value == L"trace.txt", "expected /log value");
  require(options.FindSwitch(L"-batch"), "expected --batch switch using compatibility long-switch spelling");
  require(options.SwitchValue(L"missing", true, false) == false, "missing bool default-on-nonexistence failed");
  require(options.ParamCount() == 3, "expected three params after two switches");
  require(options.Param(1) == L"on", "expected first param to be on");
  require(options.Param(2) == L"local.txt", "expected second param to be local.txt");
  require(options.Param(3) == L"remote folder/file.txt", "expected quoted param to survive");

  TStrings captured;
  TOptions withParams;
  withParams.Parse(L"/open:2 alpha beta gamma");
  require(withParams.FindSwitch(L"open", &captured), "expected /open switch");
  require(captured.Count() == 2, "expected /open:2 to capture two params");
  require(captured[0] == L"alpha", "expected first captured param");
  require(captured[1] == L"beta", "expected second captured param");

  std::wcout << L"LinSCP Option port smoke test passed\n";
  return 0;
}
