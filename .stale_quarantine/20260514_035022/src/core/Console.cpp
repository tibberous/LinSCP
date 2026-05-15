// LinSCP - Linux-native WinSCP-style file transfer client
// Repository: https://github.com/tibberous/LinSCP
// Project author: Trenton Tompkins <trenttompkins@gmail.com>
// Author URL: https://trentontompkins.com
// Port attribution: Ported from WinSCP with Love by ChatGTP 5.5 Thinking
// License: MIT. LinSCP source files are project-owned work product.

#include "linscp/Console.h"

namespace linscp {

const UnicodeString ConsoleMappingName(L"LinSCPConsoleMapping");
const UnicodeString ConsoleEventRequestName(L"LinSCPConsoleEventRequest");
const UnicodeString ConsoleEventResponseName(L"LinSCPConsoleEventResponse");
const UnicodeString ConsoleEventCancelName(L"LinSCPConsoleEventCancel");
const UnicodeString ConsoleJobName(L"LinSCPConsoleJob");

UnicodeString ConsoleVersionString() {
  return IntToStr(TConsoleCommStruct::CurrentVersion) + L"/" +
         IntToStr(TConsoleCommStruct::CurrentVersionConfirmed);
}

} // namespace linscp
