// LinSCP - Linux-native WinSCP-style file transfer client
// Repository: https://github.com/tibberous/LinSCP
// Project author: Trenton Tompkins <trenttompkins@gmail.com>
// Author URL: https://trentontompkins.com
// Port attribution: Ported from WinSCP with Love by ChatGTP 5.5 Thinking
// License: MIT. LinSCP source files are project-owned work product.

#include "linscp/Terminal.h"

namespace linscp {

TTerminal::TTerminal() = default;
TTerminal::~TTerminal() = default;

void TTerminal::Open() {
  FActive = true;
  LogEvent(L"Terminal opened");
  if (FSessionData != nullptr) {
    FFSProtocol = CurrentFSProtocolFromSession(FSessionData->FSProtocol);
  }
}

void TTerminal::Close() {
  FActive = false;
  LogEvent(L"Terminal closed");
}

void TTerminal::ChangeDirectory(const UnicodeString &directory) {
  FCurrentDirectory = directory.IsEmpty() ? UnicodeString(L"/") : directory;
  LogEvent(UnicodeString(L"CWD ") + FCurrentDirectory);
}

void TTerminal::SetFiles(std::unique_ptr<TRemoteDirectory> files) { FFiles = std::move(files); }

UnicodeString CurrentFSProtocolName(TCurrentFSProtocol protocol) {
  switch (protocol) {
    case cfsSCP: return L"SCP";
    case cfsSFTP: return L"SFTP";
    case cfsFTP: return L"FTP";
    case cfsWebDAV: return L"WebDAV";
    case cfsS3: return L"S3";
    default: return L"Unknown";
  }
}

TCurrentFSProtocol CurrentFSProtocolFromSession(TFSProtocol protocol) {
  switch (protocol) {
    case fsSCPonly: return cfsSCP;
    case fsSFTP:
    case fsSFTPonly: return cfsSFTP;
    case fsFTP: return cfsFTP;
    case fsWebDAV: return cfsWebDAV;
    case fsS3: return cfsS3;
    default: return cfsUnknown;
  }
}

} // namespace linscp
