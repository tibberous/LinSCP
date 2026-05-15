#pragma once

#include "linscp/TerminalFwd.h"
#include "linscp/RemoteFiles.h"
#include "linscp/SessionData.h"

namespace linscp {

const unsigned int folNone = 0x00;
const unsigned int folAllowSkip = 0x01;
const unsigned int folRetryOnFatal = 0x02;
const int cpDelete = 0x01;
const int cpTemporary = 0x04;
const int cpNoConfirmation = 0x08;
const int cpAppend = 0x20;
const int cpResume = 0x40;
const int cpNoRecurse = 0x80;

UnicodeString CurrentFSProtocolName(TCurrentFSProtocol protocol);
TCurrentFSProtocol CurrentFSProtocolFromSession(TFSProtocol protocol);

} // namespace linscp
