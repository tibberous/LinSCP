#pragma once

#include "linscp/ProtocolFacade.h"
#include "linscp/SshBackendIntf.h"

namespace linscp {

class TSFTPFileSystem : public TProtocolFileSystemFacade {
public:
  explicit TSFTPFileSystem(TTerminal *terminal = nullptr);
  TFSProtocol SessionProtocol() const { return fsSFTP; }
  bool SupportsAnyCommand() const;
  bool SupportsRemoteCopy() const;
  bool SupportsChecksum() const;
  void SetLiveBackendEnabled(bool value) { FLiveBackendEnabled = value; }
  bool LiveBackendEnabled() const { return FLiveBackendEnabled; }
  void SetRecursiveTransferEnabled(bool value) { FRecursiveTransferEnabled = value; }
  bool RecursiveTransferEnabled() const { return FRecursiveTransferEnabled; }
  void SetResumeTransferEnabled(bool value) { FResumeTransferEnabled = value; }
  bool ResumeTransferEnabled() const { return FResumeTransferEnabled; }
  void SetPreserveTimesEnabled(bool value) { FPreserveTimesEnabled = value; }
  bool PreserveTimesEnabled() const { return FPreserveTimesEnabled; }
  void SetConflictPolicy(TTransferConflictPolicy value) { FConflictPolicy = value; }
  TTransferConflictPolicy ConflictPolicy() const { return FConflictPolicy; }
  void SetSpeedLimitKbps(long long value) { FSpeedLimitKbps = value > 0 ? value : 0; }
  long long SpeedLimitKbps() const { return FSpeedLimitKbps; }
  void ReadDirectory(TRemoteFileList &list) const override;
  void Upload(const UnicodeString &local, const UnicodeString &remote) override;
  void Download(const UnicodeString &remote, const UnicodeString &local) override;
  void MakeDirectory(const UnicodeString &remoteDirectory) override;
  void DeleteFile(const UnicodeString &remotePath) override;
  void DeleteDirectory(const UnicodeString &remoteDirectory) override;
  void DeleteDirectoryRecursive(const UnicodeString &remoteDirectory);
  void Rename(const UnicodeString &oldRemotePath, const UnicodeString &newRemotePath) override;
  void RemoteCopy(const UnicodeString &oldRemotePath, const UnicodeString &newRemotePath) override;
  void Symlink(const UnicodeString &targetRemotePath, const UnicodeString &linkRemotePath) override;
  void Chmod(const UnicodeString &remotePath, const UnicodeString &mode, bool recursive = false) override;
  UnicodeString FormatFeatureSummary() const;

private:
  void RunLiveRemoteCommand(const UnicodeString &action, const UnicodeString &path, const UnicodeString &newPath = UnicodeString());

private:

  bool FLiveBackendEnabled = false;
  bool FRecursiveTransferEnabled = false;
  bool FResumeTransferEnabled = false;
  bool FPreserveTimesEnabled = false;
  TTransferConflictPolicy FConflictPolicy = TTransferConflictPolicy::Overwrite;
  long long FSpeedLimitKbps = 0;
};

} // namespace linscp
