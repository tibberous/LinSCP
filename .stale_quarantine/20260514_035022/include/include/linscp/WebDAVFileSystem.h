#pragma once

#include "linscp/ProtocolFacade.h"

namespace linscp {

class TWebDAVFileSystem : public TProtocolFileSystemFacade {
public:
  explicit TWebDAVFileSystem(TTerminal *terminal = nullptr);
  TFSProtocol SessionProtocol() const { return fsWebDAV; }
  bool SupportsAnyCommand() const;
  bool SupportsRemoteCopy() const;
  bool SupportsChecksum() const;
  void SetLiveBackendEnabled(bool value) { FLiveBackendEnabled = value; }
  bool LiveBackendEnabled() const { return FLiveBackendEnabled; }
  void SetSpeedLimitKbps(long long value) { FSpeedLimitKbps = value > 0 ? value : 0; }
  long long SpeedLimitKbps() const { return FSpeedLimitKbps; }
  void ReadDirectory(TRemoteFileList &list) const override;
  void Upload(const UnicodeString &local, const UnicodeString &remote) override;
  void Download(const UnicodeString &remote, const UnicodeString &local) override;
  void MakeDirectory(const UnicodeString &remoteDirectory) override;
  void DeleteFile(const UnicodeString &remotePath) override;
  void DeleteDirectory(const UnicodeString &remoteDirectory) override;
  void Rename(const UnicodeString &oldRemotePath, const UnicodeString &newRemotePath) override;
  void RemoteCopy(const UnicodeString &oldRemotePath, const UnicodeString &newRemotePath) override;
  UnicodeString FormatFeatureSummary() const;

private:
  bool FLiveBackendEnabled = false;
  long long FSpeedLimitKbps = 0;
};

} // namespace linscp
