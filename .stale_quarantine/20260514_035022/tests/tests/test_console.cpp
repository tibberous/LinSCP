#include "linscp/Console.h"

#include <cassert>

using namespace linscp;

int main() {
  TConsoleCommStruct::TInitEvent init;
  init.WantsProgress = true;
  init.OutputFormat = TConsoleCommStruct::TInitEvent::CHUNKED;
  assert(TConsoleCommStruct::CurrentVersion == 0x000A);
  assert(TConsoleCommStruct::CurrentVersionConfirmed == 0x010A);
  assert(init.WantsProgress);
  assert(init.OutputFormat == TConsoleCommStruct::TInitEvent::CHUNKED);
  assert(ConsoleMappingName == L"LinSCPConsoleMapping");
  return 0;
}
