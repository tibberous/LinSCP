#pragma once

#include "linscp/Compat.h"

#include <array>

namespace linscp {

extern const UnicodeString ConsoleMappingName;
extern const UnicodeString ConsoleEventRequestName;
extern const UnicodeString ConsoleEventResponseName;
extern const UnicodeString ConsoleEventCancelName;
extern const UnicodeString ConsoleJobName;

struct TConsoleCommStruct {
  enum TVersion {
    CurrentVersion = 0x000A,
    CurrentVersionConfirmed = 0x010A
  };

  struct TInitEvent {
    unsigned int InputType = 0;
    unsigned int OutputType = 0;
    bool WantsProgress = false;
    bool UseStdErr = false;
    enum STDINOUT { OFF, BINARY, CHUNKED };
    STDINOUT OutputFormat = OFF;
    STDINOUT InputFormat = OFF;
  };

  struct TPrintEvent {
    std::array<wchar_t, 10240> Message{};
    bool FromBeginning = false;
    bool Error = false;
  };

  struct TInputEvent {
    bool Echo = true;
    bool Result = false;
    std::array<wchar_t, 10240> Str{};
    unsigned int Timer = 0;
  };

  struct TChoiceEvent {
    std::array<wchar_t, 64> Options{};
    int Cancel = 0;
    int Break = 0;
    int Result = 0;
    int Timeouted = 0;
    unsigned int Timer = 0;
    bool Timeouting = false;
    int Continue = 0;
    std::array<wchar_t, 5120> Message{};
  };

  struct TTitleEvent {
    std::array<wchar_t, 10240> Title{};
  };

  struct TProgressEvent {
    enum { COPY } Operation = COPY;
    enum { LOCAL, REMOTE } Side = LOCAL;
    std::array<wchar_t, 1024> FileName{};
    std::array<wchar_t, 1024> Directory{};
    unsigned int OverallProgress = 0;
    unsigned int FileProgress = 0;
    unsigned int CPS = 0;
    bool Cancel = false;
  };

  struct TTransferEvent {
    std::array<unsigned char, 20480> Data{};
    unsigned int Len = 0;
  };
};

UnicodeString ConsoleVersionString();

} // namespace linscp
