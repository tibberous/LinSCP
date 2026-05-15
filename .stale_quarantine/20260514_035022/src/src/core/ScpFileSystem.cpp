// LinSCP - Linux-native WinSCP-style file transfer client
// Repository: https://github.com/tibberous/LinSCP
// Project author: Trenton Tompkins <trenttompkins@gmail.com>
// Author URL: https://trentontompkins.com
// Port attribution: Ported from WinSCP with Love by ChatGTP 5.5 Thinking
// License: MIT. LinSCP source files are project-owned work product.

#include "linscp/ScpFileSystem.h"

#include "linscp/Exceptions.h"
#include "linscp/TerminalFwd.h"

namespace linscp {

TSCPFileSystem::TSCPFileSystem(TTerminal *terminal)
  : TProtocolFileSystemFacade(terminal, L"SCP", cfsSCP) {}

bool TSCPFileSystem::SupportsAnyCommand() const { return true; }
bool TSCPFileSystem::SupportsRemoteCopy() const { return false; }
bool TSCPFileSystem::SupportsChecksum() const { return false; }

void TSCPFileSystem::Upload(const UnicodeString &local, const UnicodeString &remote) {
  if (!FLiveBackendEnabled) {
    TProtocolFileSystemFacade::Upload(local, remote);
    return;
  }
  if (FTerminal == nullptr || FTerminal->SessionData() == nullptr) {
    throw Exception(L"Live SCP upload requested without terminal session data.");
  }
  const UnicodeString remoteAbsolute = AbsolutePath(remote);
  const TOpenSshTransferResult live = TransferOpenSshScpFile(*FTerminal->SessionData(), L"upload", local, remoteAbsolute, FRecursiveTransferEnabled, FPreserveTimesEnabled, FConflictPolicy, FSpeedLimitKbps);
  for (const UnicodeString &line : live.LogLines) {
    Log(line);
  }
  if (!live.Success) {
    UnicodeString error = live.Error.IsEmpty() ? UnicodeString(L"OpenSSH SCP upload failed.") : live.Error;
    throw Exception(L"Live SCP upload failed: " + error);
  }
  if (live.Skipped) {
    Record(L"SCP skipped upload existing target " + local + L" -> " + remoteAbsolute);
    return;
  }
  Record(L"SCP live upload " + local + L" -> " + remoteAbsolute);
}

void TSCPFileSystem::Download(const UnicodeString &remote, const UnicodeString &local) {
  if (!FLiveBackendEnabled) {
    TProtocolFileSystemFacade::Download(remote, local);
    return;
  }
  if (FTerminal == nullptr || FTerminal->SessionData() == nullptr) {
    throw Exception(L"Live SCP download requested without terminal session data.");
  }
  const UnicodeString remoteAbsolute = AbsolutePath(remote);
  const TOpenSshTransferResult live = TransferOpenSshScpFile(*FTerminal->SessionData(), L"download", local, remoteAbsolute, FRecursiveTransferEnabled, FPreserveTimesEnabled, FConflictPolicy, FSpeedLimitKbps);
  for (const UnicodeString &line : live.LogLines) {
    Log(line);
  }
  if (!live.Success) {
    UnicodeString error = live.Error.IsEmpty() ? UnicodeString(L"OpenSSH SCP download failed.") : live.Error;
    throw Exception(L"Live SCP download failed: " + error);
  }
  if (live.Skipped) {
    Record(L"SCP skipped download existing target " + remoteAbsolute + L" -> " + local);
    return;
  }
  Record(L"SCP live download " + remoteAbsolute + L" -> " + local);
}

UnicodeString TSCPFileSystem::FormatFeatureSummary() const {
  UnicodeString out = ProtocolName();
  out += L": any-command=";
  out += BooleanToEngStr(SupportsAnyCommand());
  out += L", remote-copy=";
  out += BooleanToEngStr(SupportsRemoteCopy());
  out += L", checksum=";
  out += BooleanToEngStr(SupportsChecksum());
  out += L", live-backend=";
  out += BooleanToEngStr(LiveBackendEnabled());
  out += L", recursive-transfer=";
  out += BooleanToEngStr(RecursiveTransferEnabled());
  out += L", conflict-policy=";
  out += TransferConflictPolicyName(ConflictPolicy());
  return out;
}

} // namespace linscp
