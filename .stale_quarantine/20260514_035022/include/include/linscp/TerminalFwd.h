#pragma once

#include "linscp/Compat.h"

#include <memory>

namespace linscp {

class TSessionData;
class TRemoteDirectory;
class TRemoteFileList;

enum TCurrentFSProtocol { cfsUnknown, cfsSCP, cfsSFTP, cfsFTP, cfsWebDAV, cfsS3 };

class TTerminal : public TObject {
public:
  TTerminal();
  ~TTerminal() override;

  virtual void LogEvent(const UnicodeString &message) { log_.push_back(message); }
  const std::vector<UnicodeString> &LogMessages() const { return log_; }
  void ClearLogMessages() { log_.clear(); }

  void Open();
  void Close();
  bool Active() const { return FActive; }
  void ChangeDirectory(const UnicodeString &directory);
  const UnicodeString &CurrentDirectory() const { return FCurrentDirectory; }
  void SetSessionData(TSessionData *data) { FSessionData = data; }
  TSessionData *SessionData() const { return FSessionData; }
  void SetFSProtocol(TCurrentFSProtocol protocol) { FFSProtocol = protocol; }
  TCurrentFSProtocol FSProtocol() const { return FFSProtocol; }
  TRemoteDirectory *Files() const { return FFiles.get(); }
  void SetFiles(std::unique_ptr<TRemoteDirectory> files);
  void RememberPassword(const RawByteString &password) { FRememberedPassword = password; }
  const RawByteString &RememberedPassword() const { return FRememberedPassword; }

private:
  std::vector<UnicodeString> log_;
  bool FActive = false;
  UnicodeString FCurrentDirectory = L"/";
  TSessionData *FSessionData = nullptr;
  TCurrentFSProtocol FFSProtocol = cfsUnknown;
  std::unique_ptr<TRemoteDirectory> FFiles;
  RawByteString FRememberedPassword;
};

} // namespace linscp
