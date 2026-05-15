#pragma once

#include "linscp/Compat.h"

namespace linscp {

enum TOperationSide { osLocal, osRemote, osCurrent };
enum TFileNameCase { ncNoChange, ncUpperCase, ncLowerCase, ncFirstUpperCase, ncLowerCaseShort };
enum TTransferMode { tmBinary, tmAscii, tmAutomatic };
enum TResumeSupport { rsOn, rsSmart, rsOff };

using TTransferOutEvent = void (*)(const UnicodeString &source, const UnicodeString &destination);
using TTransferInEvent = void (*)(const UnicodeString &source, const UnicodeString &destination);

} // namespace linscp
