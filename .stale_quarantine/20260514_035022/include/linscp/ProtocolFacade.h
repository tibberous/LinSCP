#pragma once

#include "linscp/Common.h"
#include "linscp/RemoteFiles.h"
#include "linscp/SessionData.h"
#include "linscp/Terminal.h"

#include <memory>

namespace linscp {

class TProtocolFileSystemFacade : public TObject {
public:
  TProtocolFileSystemFacade(TTerminal *terminal, UnicodeString protocolName, TCurrentFSProtocol protocol);
  ~TProtocolFileSystemFacade() override = default;

  virtual void Open();
  virtual void Close();
  bool Active() const { return FActive; }
  UnicodeString ProtocolName() const { return FProtocolName; }
  UnicodeString CurrentDirectory() const { return FCurrentDirectory; }
  virtual void ChangeDirectory(const UnicodeString &directory);
  virtual UnicodeString AbsolutePath(const UnicodeString &path) const;
  virtual void ReadDirectory(TRemoteFileList &list) const;
  virtual void Upload(const UnicodeString &local, const UnicodeString &remote);
  virtual void Download(const UnicodeString &remote, const UnicodeString &local);
  virtual void MakeDirectory(const UnicodeString &remoteDirectory);
  virtual void DeleteFile(const UnicodeString &remotePath);
  virtual void DeleteDirectory(const UnicodeString &remoteDirectory);
  virtual void Rename(const UnicodeString &oldRemotePath, const UnicodeString &newRemotePath);
  virtual void RemoteCopy(const UnicodeString &oldRemotePath, const UnicodeString &newRemotePath);
  virtual void Symlink(const UnicodeString &targetRemotePath, const UnicodeString &linkRemotePath);
  virtual void Chmod(const UnicodeString &remotePath, const UnicodeString &mode, bool recursive = false);
  const std::vector<UnicodeString> &Operations() const { return FOperations; }

protected:
  void Log(const UnicodeString &message) const;
  void Record(const UnicodeString &message);

  TTerminal *FTerminal = nullptr;
  UnicodeString FProtocolName;
  TCurrentFSProtocol FProtocol = cfsUnknown;
  bool FActive = false;
  UnicodeString FCurrentDirectory = L"/";
  std::vector<UnicodeString> FOperations;
};

} // namespace linscp
