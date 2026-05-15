#pragma once

#include "linscp/ProtocolFacade.h"
#include "linscp/SshBackendIntf.h"

namespace linscp {

class TSCPFileSystem : public TProtocolFileSystemFacade {
public:
  explicit TSCPFileSystem(TTerminal *terminal = nullptr);
  TFSProtocol SessionProtocol() const { return fsSCPonly; }
  bool SupportsAnyCommand() const;
  bool SupportsRemoteCopy() const;
  bool SupportsChecksum() const;
  void SetLiveBackendEnabled(bool value) { FLiveBackendEnabled = value; }
  bool LiveBackendEnabled() const { return FLiveBackendEnabled; }
  void SetRecursiveTransferEnabled(bool value) { FRecursiveTransferEnabled = value; }
  bool RecursiveTransferEnabled() const { return FRecursiveTransferEnabled; }
  void SetPreserveTimesEnabled(bool value) { FPreserveTimesEnabled = value; }
  bool PreserveTimesEnabled() const { return FPreserveTimesEnabled; }
  void SetConflictPolicy(TTransferConflictPolicy value) { FConflictPolicy = value; }
  TTransferConflictPolicy ConflictPolicy() const { return FConflictPolicy; }
  void SetSpeedLimitKbps(long long value) { FSpeedLimitKbps = value > 0 ? value : 0; }
  long long SpeedLimitKbps() const { return FSpeedLimitKbps; }
  void Upload(const UnicodeString &local, const UnicodeString &remote) override;
  void Download(const UnicodeString &remote, const UnicodeString &local) override;
  UnicodeString FormatFeatureSummary() const;

private:
  bool FLiveBackendEnabled = false;
  bool FRecursiveTransferEnabled = false;
  bool FPreserveTimesEnabled = false;
  TTransferConflictPolicy FConflictPolicy = TTransferConflictPolicy::Overwrite;
  long long FSpeedLimitKbps = 0;
};

} // namespace linscp
