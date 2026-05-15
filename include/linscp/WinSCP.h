#pragma once

#include "linscp/Compat.h"
#include "linscp/Registry.h"
#include "linscp/SessionData.h"
#include "linscp/SessionStore.h"

#include <filesystem>
#include <vector>

namespace linscp {

struct TWinSCPSession {
  UnicodeString Name;
  UnicodeString HostName;
  UnicodeString UserName;
  UnicodeString RemoteDirectory;
  UnicodeString IdentityFile;
  UnicodeString EncryptedPassword;
  UnicodeString PlainPassword;
  UnicodeString Protocol;
  int PortNumber = 0;
  int FSProtocol = -1;
  bool HasPassword = false;
  bool PasswordDecrypted = false;
  bool IsWorkspace = false;
};

struct TWinSCPImportReport {
  int CandidateCount = 0;
  int PasswordCandidateCount = 0;
  int ImportedCount = 0;
  int SkippedExistingCount = 0;
  int PasswordImportedCount = 0;
  int FailedCount = 0;
  std::vector<UnicodeString> Lines;
};

class TWinSCP : public TObject {
public:
  bool Discover();
  const std::filesystem::path &Path() const { return FPath; }
  const std::filesystem::path &RegistryExportPath() const { return FRegistryExportPath; }

  static UnicodeString DecryptSavedPassword(const UnicodeString &hexPassword, const UnicodeString &hostName, const UnicodeString &userName);
  static std::vector<TWinSCPSession> SessionsFromRegExport(const std::filesystem::path &path, bool decryptPasswords);
  static TWinSCPImportReport ImportSessionsFromRegExport(TSessionStore &store, const std::filesystem::path &path, bool includePasswords, bool dryRun);
  static TWinSCPImportReport ImportSessionsFromNativeRegistry(TSessionStore &store, bool includePasswords, bool dryRun);
  static UnicodeString SessionUrl(const TWinSCPSession &session, bool includePassword);

private:
  std::filesystem::path FPath;
  std::filesystem::path FRegistryExportPath;

  static std::vector<std::filesystem::path> DiscoverExecutableCandidates();
  static std::vector<std::filesystem::path> DiscoverRegistryExportCandidates();
  static std::vector<TWinSCPSession> SessionsFromNativeRegistry(bool decryptPasswords);
};

} // namespace linscp
