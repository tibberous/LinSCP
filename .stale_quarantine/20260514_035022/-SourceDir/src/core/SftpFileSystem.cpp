// LinSCP - Linux-native WinSCP-style file transfer client
// Repository: https://github.com/tibberous/LinSCP
// Project author: Trenton Tompkins <trenttompkins@gmail.com>
// Author URL: https://trentontompkins.com
// Port attribution: Ported from WinSCP with Love by ChatGTP 5.5 Thinking
// License: MIT. LinSCP source files are project-owned work product.

#include "linscp/SftpFileSystem.h"

#include "linscp/Exceptions.h"
#include "linscp/DebugLog.h"
#include "linscp/SshBackendIntf.h"
#include "linscp/TerminalFwd.h"

namespace linscp {

namespace {
void AddRemoteEntry(TRemoteFileList &list, const TOpenSshRemoteEntry &entry) {
  auto *file = new TRemoteFile();
  file->SetFileName(entry.Name);
  file->SetDisplayName(entry.Name);
  file->SetSize(entry.Size);
  file->SetListingStr(entry.RawListing);
  if (entry.Symlink) {
    file->SetType(FileTypeSymlink);
    file->SetLinkTo(entry.LinkTarget);
  } else {
    file->SetType(entry.Directory ? FileTypeDirectory : FileTypeDefault);
  }
  file->SetModificationFmt(mfFull);
  file->Complete();
  list.AddFile(file);
}
} // namespace

TSFTPFileSystem::TSFTPFileSystem(TTerminal *terminal)
  : TProtocolFileSystemFacade(terminal, L"SFTP", cfsSFTP) {}

bool TSFTPFileSystem::SupportsAnyCommand() const { return true; }
bool TSFTPFileSystem::SupportsRemoteCopy() const { return true; }
bool TSFTPFileSystem::SupportsChecksum() const { return true; }

void TSFTPFileSystem::ReadDirectory(TRemoteFileList &list) const {
  if (!FLiveBackendEnabled) {
    TProtocolFileSystemFacade::ReadDirectory(list);
    return;
  }

  list.Reset();
  list.SetDirectory(FCurrentDirectory);
  if (FTerminal == nullptr || FTerminal->SessionData() == nullptr) {
    throw Exception(L"Live SFTP listing requested without terminal session data.");
  }

  const TOpenSshListResult live = ListOpenSshSftpDirectory(*FTerminal->SessionData(), FCurrentDirectory);
  for (const UnicodeString &line : live.LogLines) {
    Log(line);
    DebugLogLine(L"TRACE", L"sftp-live-list", line);
  }
  if (!live.Success) {
    UnicodeString error = live.Error.IsEmpty() ? UnicodeString(L"OpenSSH SFTP listing failed.") : live.Error;
    DebugLogLine(L"ERROR", L"sftp-live-list-failed", error);
    throw Exception(L"Live SFTP listing failed: " + error);
  }

  list.SetDirectory(live.Directory);
  for (const TOpenSshRemoteEntry &entry : live.Entries) {
    AddRemoteEntry(list, entry);
  }
  Log(L"SFTP live directory read " + list.Directory() + L" entries=" + IntToStr(list.Count()));
}


void TSFTPFileSystem::Upload(const UnicodeString &local, const UnicodeString &remote) {
  if (!FLiveBackendEnabled) {
    TProtocolFileSystemFacade::Upload(local, remote);
    return;
  }
  if (FTerminal == nullptr || FTerminal->SessionData() == nullptr) {
    throw Exception(L"Live SFTP upload requested without terminal session data.");
  }
  const UnicodeString remoteAbsolute = AbsolutePath(remote);
  const TOpenSshTransferResult live = TransferOpenSshSftpFile(*FTerminal->SessionData(), L"upload", local, remoteAbsolute, FRecursiveTransferEnabled, FResumeTransferEnabled, FPreserveTimesEnabled, FConflictPolicy, FSpeedLimitKbps);
  for (const UnicodeString &line : live.LogLines) {
    Log(line);
  }
  if (!live.Success) {
    UnicodeString error = live.Error.IsEmpty() ? UnicodeString(L"OpenSSH SFTP upload failed.") : live.Error;
    throw Exception(L"Live SFTP upload failed: " + error);
  }
  if (live.Skipped) {
    Record(L"SFTP skipped upload existing target " + local + L" -> " + remoteAbsolute);
    return;
  }
  Record(L"SFTP live upload " + local + L" -> " + remoteAbsolute);
}

void TSFTPFileSystem::Download(const UnicodeString &remote, const UnicodeString &local) {
  if (!FLiveBackendEnabled) {
    TProtocolFileSystemFacade::Download(remote, local);
    return;
  }
  if (FTerminal == nullptr || FTerminal->SessionData() == nullptr) {
    throw Exception(L"Live SFTP download requested without terminal session data.");
  }
  const UnicodeString remoteAbsolute = AbsolutePath(remote);
  const TOpenSshTransferResult live = TransferOpenSshSftpFile(*FTerminal->SessionData(), L"download", local, remoteAbsolute, FRecursiveTransferEnabled, FResumeTransferEnabled, FPreserveTimesEnabled, FConflictPolicy, FSpeedLimitKbps);
  for (const UnicodeString &line : live.LogLines) {
    Log(line);
  }
  if (!live.Success) {
    UnicodeString error = live.Error.IsEmpty() ? UnicodeString(L"OpenSSH SFTP download failed.") : live.Error;
    throw Exception(L"Live SFTP download failed: " + error);
  }
  if (live.Skipped) {
    Record(L"SFTP skipped download existing target " + remoteAbsolute + L" -> " + local);
    return;
  }
  Record(L"SFTP live download " + remoteAbsolute + L" -> " + local);
}


void TSFTPFileSystem::RunLiveRemoteCommand(const UnicodeString &action, const UnicodeString &path, const UnicodeString &newPath) {
  if (FTerminal == nullptr || FTerminal->SessionData() == nullptr) {
    throw Exception(L"Live SFTP remote command requested without terminal session data.");
  }
  const UnicodeString absolutePath = AbsolutePath(path);
  const UnicodeString absoluteNewPath = newPath.IsEmpty() ? UnicodeString() : AbsolutePath(newPath);
  const TOpenSshRemoteCommandResult live = RunOpenSshSftpRemoteCommand(*FTerminal->SessionData(), action, absolutePath, absoluteNewPath);
  for (const UnicodeString &line : live.LogLines) {
    Log(line);
  }
  if (!live.Success) {
    UnicodeString error = live.Error.IsEmpty() ? UnicodeString(L"OpenSSH SFTP remote command failed.") : live.Error;
    throw Exception(L"Live SFTP remote command failed: " + error);
  }
}

void TSFTPFileSystem::MakeDirectory(const UnicodeString &remoteDirectory) {
  if (!FLiveBackendEnabled) {
    TProtocolFileSystemFacade::MakeDirectory(remoteDirectory);
    return;
  }
  const UnicodeString remoteAbsolute = AbsolutePath(remoteDirectory);
  RunLiveRemoteCommand(L"mkdir", remoteAbsolute);
  Record(L"SFTP live mkdir " + remoteAbsolute);
}

void TSFTPFileSystem::DeleteFile(const UnicodeString &remotePath) {
  if (!FLiveBackendEnabled) {
    TProtocolFileSystemFacade::DeleteFile(remotePath);
    return;
  }
  const UnicodeString remoteAbsolute = AbsolutePath(remotePath);
  RunLiveRemoteCommand(L"rm", remoteAbsolute);
  Record(L"SFTP live rm " + remoteAbsolute);
}

void TSFTPFileSystem::DeleteDirectory(const UnicodeString &remoteDirectory) {
  const UnicodeString remoteAbsolute = AbsolutePath(remoteDirectory);
  if (!FLiveBackendEnabled) {
    Record(L"SFTP recursive rm " + remoteAbsolute);
    return;
  }
  RunLiveRemoteCommand(L"rmdir", remoteAbsolute);
  Record(L"SFTP live rmdir " + remoteAbsolute);
}

void TSFTPFileSystem::DeleteDirectoryRecursive(const UnicodeString &remoteDirectory) {
  const UnicodeString remoteAbsolute = AbsolutePath(remoteDirectory);
  if (!FLiveBackendEnabled) {
    Record(L"SFTP recursive rm " + remoteAbsolute);
    return;
  }
  RunLiveRemoteCommand(L"rm-r", remoteAbsolute);
  Record(L"SFTP live recursive rm " + remoteAbsolute);
}

void TSFTPFileSystem::Rename(const UnicodeString &oldRemotePath, const UnicodeString &newRemotePath) {
  if (!FLiveBackendEnabled) {
    TProtocolFileSystemFacade::Rename(oldRemotePath, newRemotePath);
    return;
  }
  const UnicodeString oldAbsolute = AbsolutePath(oldRemotePath);
  const UnicodeString newAbsolute = AbsolutePath(newRemotePath);
  RunLiveRemoteCommand(L"rename", oldAbsolute, newAbsolute);
  Record(L"SFTP live rename " + oldAbsolute + L" -> " + newAbsolute);
}

void TSFTPFileSystem::RemoteCopy(const UnicodeString &oldRemotePath, const UnicodeString &newRemotePath) {
  if (!FLiveBackendEnabled) {
    TProtocolFileSystemFacade::RemoteCopy(oldRemotePath, newRemotePath);
    return;
  }
  const UnicodeString oldAbsolute = AbsolutePath(oldRemotePath);
  const UnicodeString newAbsolute = AbsolutePath(newRemotePath);
  RunLiveRemoteCommand(L"copy", oldAbsolute, newAbsolute);
  Record(L"SFTP live copy " + oldAbsolute + L" -> " + newAbsolute);
}

void TSFTPFileSystem::Symlink(const UnicodeString &targetRemotePath, const UnicodeString &linkRemotePath) {
  if (!FLiveBackendEnabled) {
    TProtocolFileSystemFacade::Symlink(targetRemotePath, linkRemotePath);
    return;
  }
  const UnicodeString targetAbsolute = AbsolutePath(targetRemotePath);
  const UnicodeString linkAbsolute = AbsolutePath(linkRemotePath);
  RunLiveRemoteCommand(L"symlink", targetAbsolute, linkAbsolute);
  Record(L"SFTP live symlink " + targetAbsolute + L" -> " + linkAbsolute);
}

void TSFTPFileSystem::Chmod(const UnicodeString &remotePath, const UnicodeString &mode, bool recursive) {
  if (!FLiveBackendEnabled) {
    TProtocolFileSystemFacade::Chmod(remotePath, mode, recursive);
    return;
  }
  const UnicodeString remoteAbsolute = AbsolutePath(remotePath);
  RunLiveRemoteCommand(recursive ? UnicodeString(L"chmod-r") : UnicodeString(L"chmod"), remoteAbsolute, mode);
  Record(L"SFTP live chmod " + mode + (recursive ? UnicodeString(L" -R ") : UnicodeString(L" ")) + remoteAbsolute);
}

UnicodeString TSFTPFileSystem::FormatFeatureSummary() const {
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
