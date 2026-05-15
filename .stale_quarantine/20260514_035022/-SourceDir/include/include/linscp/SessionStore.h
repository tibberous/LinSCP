#pragma once

#include "linscp/Compat.h"
#include "linscp/SessionData.h"

#include <filesystem>
#include <vector>

namespace linscp {

struct TStoredSetting {
  UnicodeString Key;
  UnicodeString Value;
  UnicodeString Source;
  UnicodeString CreatedIso;
  UnicodeString ModifiedIso;
  long long CreatedEpoch = 0;
  long long ModifiedEpoch = 0;
};

struct TStoredBookmark {
  UnicodeString Name;
  UnicodeString LocalDirectory;
  UnicodeString RemoteDirectory;
  UnicodeString Node;
  int Shortcut = 0;
  UnicodeString Source;
  UnicodeString ModifiedIso;
  long long ModifiedEpoch = 0;
};


struct TStoredTransferQueueItem {
  long long Id = 0;
  UnicodeString Direction;
  UnicodeString Url;
  UnicodeString LocalPath;
  UnicodeString RemotePath;
  bool Recursive = false;
  bool Resume = false;
  bool PreserveTimes = false;
  UnicodeString ConflictPolicy;
  UnicodeString IdentityFile;
  UnicodeString HostKeyPolicy;
  UnicodeString KnownHostsFile;
  UnicodeString RuntimePasswordFile;
  UnicodeString RuntimePasswordEnv;
  UnicodeString S3Region;
  UnicodeString S3Endpoint;
  long long SpeedLimitKbps = 0;
  bool VerifyChecksum = false;
  bool AtomicUpload = false;
  UnicodeString AtomicUploadSuffix;
  UnicodeString State;
  long long Priority = 0;
  long long SortOrder = 0;
  UnicodeString Source;
  UnicodeString CreatedIso;
  UnicodeString ModifiedIso;
  long long CreatedEpoch = 0;
  long long ModifiedEpoch = 0;
};

struct TStoredSession {
  UnicodeString Name;
  UnicodeString Url;
  UnicodeString Protocol;
  UnicodeString HostName;
  UnicodeString UserName;
  UnicodeString RemoteDirectory;
  UnicodeString IdentityFile;
  UnicodeString PasswordHash;
  UnicodeString PlainPassword;
  UnicodeString Source;
  UnicodeString CreatedIso;
  UnicodeString ModifiedIso;
  long long CreatedEpoch = 0;
  long long ModifiedEpoch = 0;
};

class TSessionStore : public TObject {
public:
  explicit TSessionStore(std::filesystem::path databasePath = DefaultDatabasePath());

  static std::filesystem::path DefaultDatabasePath();
  static std::filesystem::path DefaultUserConfigPath();
  static std::filesystem::path DefaultSystemConfigPath();
  static std::filesystem::path DefaultSystemDatabasePath();
  static UnicodeString CurrentIsoTimestamp();
  static long long CurrentEpoch();
  static long long FileModifiedEpoch(const std::filesystem::path &path);
  static UnicodeString Argon2BackendStatus();

  const std::filesystem::path &DatabasePath() const { return FDatabasePath; }

  void EnsureSchema();
  void SaveSession(const TStoredSession &session);
  void SaveSession(const UnicodeString &name, const TSessionData &session, const UnicodeString &source = L"database");
  void SaveSessionWithPlainPassword(const UnicodeString &name, const TSessionData &session, const UnicodeString &plainPassword, const UnicodeString &source = L"database");
  bool LoadSession(const UnicodeString &name, TStoredSession &session);
  UnicodeString ResolveRuntimeSessionUrl(const UnicodeString &name, const UnicodeString &storedUrl);
  bool DeleteSession(const UnicodeString &name);
  bool RenameSession(const UnicodeString &oldName, const UnicodeString &newName);
  std::vector<TStoredSession> ListSessions();
  std::vector<UnicodeString> ImportConfigFile(const std::filesystem::path &configPath, bool exportAfter = true);
  void SaveSetting(const UnicodeString &key, const UnicodeString &value, const UnicodeString &source = L"database", long long modifiedEpoch = 0, long long createdEpoch = 0);
  bool LoadSetting(const UnicodeString &key, TStoredSetting &setting);
  bool DeleteSetting(const UnicodeString &key);
  std::vector<TStoredSetting> ListSettings();
  void SaveBookmark(const TStoredBookmark &bookmark);
  bool LoadBookmark(const UnicodeString &name, TStoredBookmark &bookmark);
  bool DeleteBookmark(const UnicodeString &name);
  std::vector<TStoredBookmark> ListBookmarks();

  long long AddTransferQueueItem(const TStoredTransferQueueItem &item);
  bool LoadTransferQueueItem(long long id, TStoredTransferQueueItem &item);
  std::vector<TStoredTransferQueueItem> ListTransferQueueItems();
  bool UpdateTransferQueueState(long long id, const UnicodeString &state);
  bool UpdateTransferQueueItem(const TStoredTransferQueueItem &item);
  bool UpdateTransferQueueSortOrder(long long id, long long sortOrder);
  bool DeleteTransferQueueItem(long long id);
  int ClearTransferQueue(bool finishedOnly = false);
  std::vector<UnicodeString> SyncWithConfigFiles();
  void ExportSessionsToConfig(const std::filesystem::path &configPath, const UnicodeString &plainPasswordSessionName = UnicodeString(), const UnicodeString &plainPassword = UnicodeString());
  void LogEvent(const UnicodeString &level, const UnicodeString &message, const UnicodeString &context = UnicodeString());
  std::vector<UnicodeString> RecentLogLines(int limit = 25);

private:
  std::filesystem::path FDatabasePath;

  static UnicodeString WidenPath(const std::filesystem::path &path);
  static UnicodeString SectionNameForSession(const UnicodeString &name);
  static bool ExtractSessionName(const UnicodeString &section, UnicodeString &name);
  static UnicodeString SanitizeSessionUrl(const TSessionData &session);
  static UnicodeString SessionConfigUrl(const TStoredSession &session, const UnicodeString &plainPassword = UnicodeString());
  static UnicodeString HashPasswordForStorage(const UnicodeString &password, const UnicodeString &sessionName);
  static TStoredSession SessionFromUrl(const UnicodeString &name, const UnicodeString &url, const UnicodeString &identity, const UnicodeString &source, long long modifiedEpoch);
};

} // namespace linscp
