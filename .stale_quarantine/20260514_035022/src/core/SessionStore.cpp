// LinSCP - Linux-native WinSCP-style file transfer client
// Repository: https://github.com/tibberous/LinSCP
// Project author: Trenton Tompkins <trenttompkins@gmail.com>
// Author URL: https://trentontompkins.com
// Port attribution: Ported from WinSCP with Love by ChatGTP 5.5 Thinking
// License: MIT. LinSCP source files are project-owned work product.

#include "linscp/SessionStore.h"

#include "linscp/Common.h"
#include "linscp/IniFile.h"
#include "linscp/DebugLog.h"

#include <algorithm>
#include <array>
#include <cstdlib>
#include <cstdint>
#include <ctime>
#include <dlfcn.h>
#include <iomanip>
#include <memory>
#include <random>
#include <set>
#include <sstream>
#include <sqlite3.h>
#include <stdexcept>

namespace linscp {
namespace {

struct SqliteCloser {
  void operator()(sqlite3 *db) const {
    if (db != nullptr) {
      sqlite3_close(db);
    }
  }
};

struct StatementCloser {
  void operator()(sqlite3_stmt *stmt) const {
    if (stmt != nullptr) {
      sqlite3_finalize(stmt);
    }
  }
};

using DbPtr = std::unique_ptr<sqlite3, SqliteCloser>;
using StmtPtr = std::unique_ptr<sqlite3_stmt, StatementCloser>;

UnicodeString DebugPathText(const std::filesystem::path &path) { return UTF8ToString(ByteString(path.generic_string())); }

void CheckSqlite(int code, sqlite3 *db, const char *context) {
  if (code != SQLITE_OK && code != SQLITE_DONE && code != SQLITE_ROW) {
    const char *msg = db == nullptr ? "sqlite error" : sqlite3_errmsg(db);
    DebugLogLine(L"ERROR", L"sqlite-check-failed", UnicodeString(context) + L" rc=" + IntToStr(code) + L" msg=" + UnicodeString(msg));
    throw Exception(UnicodeString(context) + L": " + UnicodeString(msg));
  }
}

DbPtr OpenDatabase(const std::filesystem::path &path) {
  DebugLogLine(L"INFO", L"db-open-start", DebugPathText(path));
  if (path.has_parent_path()) {
    DebugLogLine(L"TRACE", L"db-open-create-parent", DebugPathText(path.parent_path()));
    std::filesystem::create_directories(path.parent_path());
  }
  sqlite3 *raw = nullptr;
  const int rc = sqlite3_open(path.string().c_str(), &raw);
  DbPtr db(raw);
  if (rc != SQLITE_OK) {
    DebugLogLine(L"ERROR", L"db-open-failed", DebugPathText(path) + L" rc=" + IntToStr(rc) + L" msg=" + UnicodeString(raw == nullptr ? "sqlite error" : sqlite3_errmsg(raw)));
  }
  CheckSqlite(rc, db.get(), "sqlite3_open");
  sqlite3_busy_timeout(db.get(), 15000);
  char *pragmaError = nullptr;
  const int pragmaRc = sqlite3_exec(db.get(), "PRAGMA busy_timeout=15000;", nullptr, nullptr, &pragmaError);
  if (pragmaRc != SQLITE_OK) {
    DebugLogLine(L"WARN", L"db-busy-timeout-pragma-failed", UnicodeString(pragmaError == nullptr ? "unknown" : pragmaError));
  } else {
    DebugLogLine(L"TRACE", L"db-busy-timeout-set", DebugPathText(path));
  }
  if (pragmaError != nullptr) sqlite3_free(pragmaError);
  DebugLogLine(L"INFO", L"db-open-ok", DebugPathText(path));
  return db;
}

void Exec(sqlite3 *db, const char *sql) {
  DebugLogLine(L"TRACE", L"sqlite-exec-start", UTF8ToString(ByteString(sql == nullptr ? "(null)" : sql)));
  char *error = nullptr;
  int rc = SQLITE_OK;
  for (int attempt = 0; attempt < 8; ++attempt) {
    if (error != nullptr) { sqlite3_free(error); error = nullptr; }
    rc = sqlite3_exec(db, sql, nullptr, nullptr, &error);
    if (rc != SQLITE_BUSY && rc != SQLITE_LOCKED) break;
    DebugLogLine(L"WARN", L"sqlite-busy-retry", UTF8ToString(ByteString(sql)) + L" attempt=" + IntToStr(attempt + 1));
    sqlite3_sleep(125 * (attempt + 1));
  }
  if (rc != SQLITE_OK) {
    const std::string message = error == nullptr ? sqlite3_errmsg(db) : error;
    DebugLogLine(L"ERROR", L"sqlite-exec-failed", UTF8ToString(ByteString(sql == nullptr ? "(null)" : sql)) + L" rc=" + IntToStr(rc) + L" msg=" + UTF8ToString(ByteString(message)));
    sqlite3_free(error);
    throw Exception(UnicodeString(L"sqlite3_exec: ") + UnicodeString(message));
  }
  DebugLogLine(L"TRACE", L"sqlite-exec-ok", UTF8ToString(ByteString(sql == nullptr ? "(null)" : sql)));
}

StmtPtr Prepare(sqlite3 *db, const char *sql) {
  DebugLogLine(L"TRACE", L"sqlite-prepare-start", UTF8ToString(ByteString(sql == nullptr ? "(null)" : sql)));
  sqlite3_stmt *raw = nullptr;
  CheckSqlite(sqlite3_prepare_v2(db, sql, -1, &raw, nullptr), db, "sqlite3_prepare_v2");
  DebugLogLine(L"TRACE", L"sqlite-prepare-ok", UTF8ToString(ByteString(sql == nullptr ? "(null)" : sql)));
  return StmtPtr(raw);
}

void BindText(sqlite3_stmt *stmt, int index, const UnicodeString &value) {
  const std::string narrowed = ByteString(value).str();
  CheckSqlite(sqlite3_bind_text(stmt, index, narrowed.c_str(), -1, SQLITE_TRANSIENT), sqlite3_db_handle(stmt), "sqlite3_bind_text");
}

void BindInt64(sqlite3_stmt *stmt, int index, long long value) {
  CheckSqlite(sqlite3_bind_int64(stmt, index, static_cast<sqlite3_int64>(value)), sqlite3_db_handle(stmt), "sqlite3_bind_int64");
}

UnicodeString ColumnText(sqlite3_stmt *stmt, int column) {
  const auto *text = reinterpret_cast<const char *>(sqlite3_column_text(stmt, column));
  return text == nullptr ? UnicodeString() : UTF8ToString(ByteString(text));
}

long long ColumnInt64(sqlite3_stmt *stmt, int column) {
  return static_cast<long long>(sqlite3_column_int64(stmt, column));
}


std::filesystem::path PathFromEnv(const char *name) {
  const char *value = std::getenv(name);
  return value == nullptr || *value == '\0' ? std::filesystem::path() : std::filesystem::path(value);
}

std::filesystem::path ConfiguredDatabasePathFromIni() {
  // System config is intentionally consulted first for installed Linux builds.
  // This keeps the DB location controlled by /etc/linscp/config.ini while still
  // allowing local/dev configs to override when no system config exists.
  std::vector<std::filesystem::path> paths;
  const std::filesystem::path system = TSessionStore::DefaultSystemConfigPath();
  if (!system.empty()) paths.push_back(system);
  const std::filesystem::path explicitConfig = PathFromEnv("LINSCP_CONFIG_PATH");
  if (!explicitConfig.empty()) paths.push_back(explicitConfig);
  const std::filesystem::path xdg = PathFromEnv("XDG_CONFIG_HOME");
  if (!xdg.empty()) paths.push_back(xdg / "linscp" / "config.ini");
  const std::filesystem::path home = PathFromEnv("HOME");
  if (!home.empty()) paths.push_back(home / ".config" / "linscp" / "config.ini");

  std::set<std::filesystem::path> seen;
  for (const auto &path : paths) {
    if (path.empty() || seen.find(path) != seen.end()) continue;
    seen.insert(path);
    std::error_code ec;
    if (!std::filesystem::exists(path, ec) || ec) continue;
    TIniFile ini(path);
    ini.Load();
    UnicodeString configured = ini.ReadString(L"LinSCP", L"SessionDatabase", UnicodeString());
    if (configured.IsEmpty()) configured = ini.ReadString(L"LinSCP", L"DatabasePath", UnicodeString());
    if (configured.IsEmpty()) configured = ini.ReadString(L"Storage", L"SessionDatabase", UnicodeString());
    if (!configured.IsEmpty()) return std::filesystem::path(ByteString(configured).str());
  }
  return std::filesystem::path();
}

bool ColumnExists(sqlite3 *db, const char *table, const char *column) {
  std::string sql = std::string("PRAGMA table_info(") + table + ");";
  StmtPtr stmt = Prepare(db, sql.c_str());
  while (true) {
    const int rc = sqlite3_step(stmt.get());
    if (rc == SQLITE_DONE) break;
    CheckSqlite(rc, db, "pragma table_info");
    if (ColumnText(stmt.get(), 1).LowerCase() == UnicodeString(column).LowerCase()) return true;
  }
  return false;
}

UnicodeString Argon2DependencyMessage() {
  return L"Argon2 backend unavailable. Fedora: sudo dnf install -y libargon2 libargon2-devel argon2. Debian/Ubuntu: sudo apt-get install -y libargon2-1 libargon2-dev argon2.";
}

std::array<unsigned char, 16> RandomSalt(const UnicodeString &sessionName) {
  std::array<unsigned char, 16> salt{};
  try {
    std::random_device rd;
    for (auto &byte : salt) byte = static_cast<unsigned char>(rd() & 0xFFu);
  } catch (...) {
    const std::string seed = ByteString(sessionName).str() + ":" + std::to_string(TSessionStore::CurrentEpoch());
    std::hash<std::string> hasher;
    size_t value = hasher(seed);
    for (size_t i = 0; i < salt.size(); ++i) {
      salt[i] = static_cast<unsigned char>((value >> ((i % sizeof(size_t)) * 8)) & 0xFFu);
      if ((i % sizeof(size_t)) == sizeof(size_t) - 1) value = hasher(seed + std::to_string(i));
    }
  }
  return salt;
}

using Argon2HashEncodedFn = int (*)(uint32_t, uint32_t, uint32_t, const void *, size_t, const void *, size_t, size_t, char *, size_t);
using Argon2ErrorMessageFn = const char *(*)(int);

struct Argon2Runtime {
  void *Handle = nullptr;
  Argon2HashEncodedFn HashEncoded = nullptr;
  Argon2ErrorMessageFn ErrorMessage = nullptr;
  UnicodeString Error;

  ~Argon2Runtime() {
    if (Handle != nullptr) dlclose(Handle);
  }

  bool Load() {
    if (HashEncoded != nullptr) return true;
    const char *libraries[] = {"libargon2.so.1", "libargon2.so", nullptr};
    for (const char **name = libraries; *name != nullptr; ++name) {
      Handle = dlopen(*name, RTLD_NOW | RTLD_LOCAL);
      if (Handle != nullptr) break;
    }
    if (Handle == nullptr) {
      Error = Argon2DependencyMessage();
      return false;
    }
    HashEncoded = reinterpret_cast<Argon2HashEncodedFn>(dlsym(Handle, "argon2id_hash_encoded"));
    ErrorMessage = reinterpret_cast<Argon2ErrorMessageFn>(dlsym(Handle, "argon2_error_message"));
    if (HashEncoded == nullptr) {
      Error = L"libargon2 is present but argon2id_hash_encoded was not found.";
      return false;
    }
    return true;
  }

  UnicodeString MessageFor(int code) const {
    if (ErrorMessage == nullptr) return UnicodeString(L"argon2 error code ") + IntToStr(code);
    const char *msg = ErrorMessage(code);
    return msg == nullptr ? UnicodeString(L"argon2 error") : UTF8ToString(ByteString(msg));
  }
};

UnicodeString HashPasswordArgon2id(const UnicodeString &password, const UnicodeString &sessionName) {
  Argon2Runtime runtime;
  if (!runtime.Load()) throw Exception(runtime.Error);
  const std::string pwd = ByteString(password).str();
  const std::array<unsigned char, 16> salt = RandomSalt(sessionName);
  char encoded[512] = {};
  // Interactive-ish defaults: Argon2id, 3 iterations, 64 MiB, one lane, 32-byte hash.
  const int rc = runtime.HashEncoded(3, 65536, 1, pwd.data(), pwd.size(), salt.data(), salt.size(), 32, encoded, sizeof(encoded));
  if (rc != 0) {
    throw Exception(UnicodeString(L"argon2id hash failed: ") + runtime.MessageFor(rc));
  }
  return UTF8ToString(ByteString(encoded));
}

bool ParsedUrlHasPassword(const UnicodeString &url) {
  TSessionData parsed;
  return parsed.ParseUrl(url, pufAllowStoredSiteWithProtocol) && parsed.HasPassword();
}

bool ParsedUrlsDescribeSameSite(const UnicodeString &left, const UnicodeString &right) {
  TSessionData a;
  TSessionData b;
  if (!a.ParseUrl(left, pufAllowStoredSiteWithProtocol) || !b.ParseUrl(right, pufAllowStoredSiteWithProtocol)) return false;
  return a.ProtocolName().LowerCase() == b.ProtocolName().LowerCase() &&
         a.HostName.LowerCase() == b.HostName.LowerCase() &&
         a.UserName == b.UserName &&
         a.RemoteDirectory == b.RemoteDirectory;
}

UnicodeString SectionNameForBookmark(const UnicodeString &name) {
  return UnicodeString(L"Bookmark:") + name;
}

bool ExtractBookmarkName(const UnicodeString &section, UnicodeString &name) {
  if (section.Pos(L"Bookmark:") == 1) {
    name = section.SubString(10, section.Length()).Trim();
    return !name.IsEmpty();
  }
  if (section.Pos(L"Bookmark/") == 1) {
    name = section.SubString(10, section.Length()).Trim();
    return !name.IsEmpty();
  }
  if (section.Pos(L"Bookmarks/") == 1) {
    name = section.SubString(11, section.Length()).Trim();
    return !name.IsEmpty();
  }
  return false;
}

UnicodeString ReadFirstIniString(const TIniFile &ini, const UnicodeString &section, std::initializer_list<const wchar_t *> names) {
  for (const wchar_t *name : names) {
    const UnicodeString value = ini.ReadString(section, UnicodeString(name), UnicodeString()).Trim();
    if (!value.IsEmpty()) return value;
  }
  return UnicodeString();
}

UnicodeString UrlProtocolFromImportedProtocol(UnicodeString protocol) {
  protocol = protocol.Trim().LowerCase();
  if (protocol.IsEmpty()) return L"sftp";
  if (protocol == L"sftp" || protocol == L"scp" || protocol == L"ftp" || protocol == L"ftps" || protocol == L"s3") return protocol;
  if (protocol == L"webdav" || protocol == L"webdavs" || protocol == L"dav" || protocol == L"davs") return protocol == L"webdavs" ? UnicodeString(L"davs") : UnicodeString(L"dav");
  // Common WinSCP INI enum values: SFTP=0, SCP=1, FTP=5, WebDAV=6, S3=7/8 in newer builds.
  if (protocol == L"0") return L"sftp";
  if (protocol == L"1") return L"scp";
  if (protocol == L"5") return L"ftp";
  if (protocol == L"6") return L"dav";
  if (protocol == L"7" || protocol == L"8") return L"s3";
  return L"sftp";
}

UnicodeString BuildImportedSessionUrl(const TIniFile &ini, const UnicodeString &section) {
  const UnicodeString host = ReadFirstIniString(ini, section, {L"HostName", L"Host", L"Address", L"Server"});
  if (host.IsEmpty()) return UnicodeString();
  const UnicodeString protocol = UrlProtocolFromImportedProtocol(ReadFirstIniString(ini, section, {L"Protocol", L"FSProtocol", L"FileProtocol"}));
  const UnicodeString user = ReadFirstIniString(ini, section, {L"UserName", L"Username", L"User", L"Login"});
  const UnicodeString port = ReadFirstIniString(ini, section, {L"PortNumber", L"Port"});
  UnicodeString remote = ReadFirstIniString(ini, section, {L"RemoteDirectory", L"RemotePath", L"RemoteDir", L"InitialRemoteDirectory"});
  if (remote.IsEmpty()) remote = L"/";
  if (remote[1] != L'/') remote = UnicodeString(L"/") + remote;
  UnicodeString url = protocol + L"://";
  if (!user.IsEmpty()) url += user + L"@";
  url += host;
  if (!port.IsEmpty() && port != L"0") url += L":" + port;
  url += remote;
  return url;
}

bool ImportableSessionSectionName(const UnicodeString &section, UnicodeString &name) {
  if (section.Pos(L"Session:") == 1 || section.Pos(L"Session/") == 1 || section.Pos(L"Session\\") == 1) {
    name = section.SubString(9, section.Length()).Trim();
    return !name.IsEmpty();
  }
  if (section.Pos(L"Sessions/") == 1 || section.Pos(L"Sessions\\") == 1) {
    name = section.SubString(10, section.Length()).Trim();
    return !name.IsEmpty();
  }
  return false;
}


} // namespace

TSessionStore::TSessionStore(std::filesystem::path databasePath) : FDatabasePath(std::move(databasePath)) {}

std::filesystem::path TSessionStore::DefaultSystemConfigPath() {
  const std::filesystem::path explicitPath = PathFromEnv("LINSCP_SYSTEM_CONFIG_PATH");
  if (!explicitPath.empty()) return explicitPath;
  return std::filesystem::path("/etc/linscp/config.ini");
}

std::filesystem::path TSessionStore::DefaultSystemDatabasePath() {
  const std::filesystem::path explicitPath = PathFromEnv("LINSCP_SYSTEM_DB_PATH");
  if (!explicitPath.empty()) return explicitPath;
  return std::filesystem::path("/var/lib/linscp/linscp.sqlite3");
}

std::filesystem::path TSessionStore::DefaultUserConfigPath() {
  const std::filesystem::path explicitPath = PathFromEnv("LINSCP_CONFIG_PATH");
  if (!explicitPath.empty()) return explicitPath;
  const std::filesystem::path xdg = PathFromEnv("XDG_CONFIG_HOME");
  if (!xdg.empty()) return xdg / "linscp" / "config.ini";
  const std::filesystem::path home = PathFromEnv("HOME");
  if (!home.empty()) return home / ".config" / "linscp" / "config.ini";
  return std::filesystem::path("config.ini");
}

std::filesystem::path TSessionStore::DefaultDatabasePath() {
  const std::filesystem::path explicitPath = PathFromEnv("LINSCP_DB_PATH");
  if (!explicitPath.empty()) return explicitPath;
  const std::filesystem::path configured = ConfiguredDatabasePathFromIni();
  if (!configured.empty()) return configured;
  const std::filesystem::path xdg = PathFromEnv("XDG_CONFIG_HOME");
  if (!xdg.empty()) return xdg / "linscp" / "linscp.sqlite3";
  const std::filesystem::path home = PathFromEnv("HOME");
  if (!home.empty()) return home / ".config" / "linscp" / "linscp.sqlite3";
  return std::filesystem::path("dist/state/linscp.sqlite3");
}

UnicodeString TSessionStore::CurrentIsoTimestamp() {
  const std::time_t now = static_cast<std::time_t>(CurrentEpoch());
  std::tm tm{};
#if defined(_WIN32)
  localtime_s(&tm, &now);
#else
  localtime_r(&now, &tm);
#endif
  char buffer[32] = {};
  std::strftime(buffer, sizeof(buffer), "%Y-%m-%d %H:%M:%S", &tm);
  return UTF8ToString(ByteString(buffer));
}

long long TSessionStore::CurrentEpoch() { return static_cast<long long>(std::time(nullptr)); }

long long TSessionStore::FileModifiedEpoch(const std::filesystem::path &path) {
  std::error_code ec;
  if (!std::filesystem::exists(path, ec)) return 0;
  const auto ftime = std::filesystem::last_write_time(path, ec);
  if (ec) return 0;
  const auto sctp = std::chrono::time_point_cast<std::chrono::system_clock::duration>(ftime - std::filesystem::file_time_type::clock::now() + std::chrono::system_clock::now());
  return static_cast<long long>(std::chrono::system_clock::to_time_t(sctp));
}

UnicodeString TSessionStore::Argon2BackendStatus() {
  Argon2Runtime runtime;
  return runtime.Load() ? UnicodeString(L"argon2id=libargon2-runtime-ready") : UnicodeString(L"argon2id=missing ") + runtime.Error;
}

UnicodeString TSessionStore::SanitizeSessionUrl(const TSessionData &session) {
  return session.SessionUrl(sufUserName);
}

UnicodeString TSessionStore::SessionConfigUrl(const TStoredSession &session, const UnicodeString &plainPassword) {
  TSessionData parsed;
  if (!parsed.ParseUrl(session.Url, pufAllowStoredSiteWithProtocol)) return session.Url;
  if (!plainPassword.IsEmpty()) parsed.Password = plainPassword;
  return parsed.SessionUrl(plainPassword.IsEmpty() ? sufUserName : (sufUserName | sufPassword));
}

namespace {
bool TruthyStorageValue(const UnicodeString &value) {
  const UnicodeString text = value.Trim().LowerCase();
  return text == L"1" || text == L"true" || text == L"yes" || text == L"on";
}

long long MaxStorageEpoch(long long a, long long b, long long c = 0) {
  return std::max(a, std::max(b, c));
}
}

UnicodeString TSessionStore::HashPasswordForStorage(const UnicodeString &password, const UnicodeString &sessionName) {
  if (password.IsEmpty()) return UnicodeString();
  return HashPasswordArgon2id(password, sessionName);
}

UnicodeString TSessionStore::WidenPath(const std::filesystem::path &path) { return UTF8ToString(ByteString(path.generic_string())); }
UnicodeString TSessionStore::SectionNameForSession(const UnicodeString &name) { return UnicodeString(L"Session:") + name; }

bool TSessionStore::ExtractSessionName(const UnicodeString &section, UnicodeString &name) {
  if (section.Pos(L"Session:") == 1) {
    name = section.SubString(9, section.Length()).Trim();
    return !name.IsEmpty();
  }
  if (section.Pos(L"Session/") == 1 || section.Pos(L"Session\\") == 1) {
    name = section.SubString(9, section.Length()).Trim();
    return !name.IsEmpty();
  }
  if (section.Pos(L"Sessions/") == 1 || section.Pos(L"Sessions\\") == 1) {
    name = section.SubString(10, section.Length()).Trim();
    return !name.IsEmpty();
  }
  return false;
}

TStoredSession TSessionStore::SessionFromUrl(const UnicodeString &name, const UnicodeString &url, const UnicodeString &identity, const UnicodeString &source, long long modifiedEpoch) {
  TSessionData parsed;
  if (!parsed.ParseUrl(url, pufAllowStoredSiteWithProtocol)) {
    throw Exception(UnicodeString(L"Could not parse session URL for saved session: ") + name);
  }
  if (!identity.IsEmpty()) parsed.PrivateKeyFile = identity;
  TStoredSession stored;
  stored.Name = name;
  stored.Url = SanitizeSessionUrl(parsed);
  stored.PasswordHash = parsed.HasPassword() ? HashPasswordForStorage(parsed.Password, name) : UnicodeString();
  stored.PlainPassword = parsed.HasPassword() ? parsed.Password : UnicodeString();
  stored.Protocol = parsed.ProtocolName();
  stored.HostName = parsed.HostName;
  stored.UserName = parsed.UserName;
  stored.RemoteDirectory = parsed.RemoteDirectory;
  stored.IdentityFile = parsed.PrivateKeyFile;
  stored.Source = source;
  stored.CreatedEpoch = modifiedEpoch > 0 ? modifiedEpoch : CurrentEpoch();
  stored.ModifiedEpoch = stored.CreatedEpoch;
  stored.CreatedIso = CurrentIsoTimestamp();
  stored.ModifiedIso = stored.CreatedIso;
  return stored;
}

void TSessionStore::EnsureSchema() {
  DbPtr db = OpenDatabase(FDatabasePath);
  Exec(db.get(), "PRAGMA journal_mode=WAL;");
  Exec(db.get(), "CREATE TABLE IF NOT EXISTS schema_metadata (key TEXT PRIMARY KEY,value TEXT NOT NULL,modified_epoch INTEGER NOT NULL,modified_iso TEXT NOT NULL);");
  Exec(db.get(), "CREATE TABLE IF NOT EXISTS sessions (name TEXT PRIMARY KEY,url TEXT NOT NULL,protocol TEXT NOT NULL,host TEXT NOT NULL,username TEXT,remote_directory TEXT,identity_file TEXT,password_hash TEXT,password_plaintext TEXT,source TEXT,created_epoch INTEGER NOT NULL DEFAULT 0,created_iso TEXT,modified_epoch INTEGER NOT NULL,modified_iso TEXT NOT NULL);");
  if (!ColumnExists(db.get(), "sessions", "password_hash")) Exec(db.get(), "ALTER TABLE sessions ADD COLUMN password_hash TEXT;");
  if (!ColumnExists(db.get(), "sessions", "password_plaintext")) Exec(db.get(), "ALTER TABLE sessions ADD COLUMN password_plaintext TEXT;");
  if (!ColumnExists(db.get(), "sessions", "created_epoch")) Exec(db.get(), "ALTER TABLE sessions ADD COLUMN created_epoch INTEGER NOT NULL DEFAULT 0;");
  if (!ColumnExists(db.get(), "sessions", "created_iso")) Exec(db.get(), "ALTER TABLE sessions ADD COLUMN created_iso TEXT;");
  Exec(db.get(), "UPDATE sessions SET created_epoch=modified_epoch WHERE created_epoch IS NULL OR created_epoch=0;");
  Exec(db.get(), "UPDATE sessions SET created_iso=modified_iso WHERE created_iso IS NULL OR created_iso='';");
  Exec(db.get(), "CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY,value TEXT,created_epoch INTEGER NOT NULL DEFAULT 0,created_iso TEXT,modified_epoch INTEGER NOT NULL,modified_iso TEXT,source TEXT);");
  if (!ColumnExists(db.get(), "settings", "created_epoch")) Exec(db.get(), "ALTER TABLE settings ADD COLUMN created_epoch INTEGER NOT NULL DEFAULT 0;");
  if (!ColumnExists(db.get(), "settings", "created_iso")) Exec(db.get(), "ALTER TABLE settings ADD COLUMN created_iso TEXT;");
  if (!ColumnExists(db.get(), "settings", "modified_iso")) Exec(db.get(), "ALTER TABLE settings ADD COLUMN modified_iso TEXT;");
  Exec(db.get(), "UPDATE settings SET created_epoch=modified_epoch WHERE created_epoch IS NULL OR created_epoch=0;");
  Exec(db.get(), "UPDATE settings SET created_iso=datetime(created_epoch, 'unixepoch', 'localtime') WHERE created_iso IS NULL OR created_iso='';");
  Exec(db.get(), "UPDATE settings SET modified_iso=datetime(modified_epoch, 'unixepoch', 'localtime') WHERE modified_iso IS NULL OR modified_iso='';");
  Exec(db.get(), "CREATE TABLE IF NOT EXISTS bookmarks (name TEXT PRIMARY KEY,local_directory TEXT,remote_directory TEXT,node TEXT,shortcut INTEGER,source TEXT,modified_epoch INTEGER NOT NULL,modified_iso TEXT NOT NULL);");
  Exec(db.get(), "CREATE TABLE IF NOT EXISTS transfer_queue (id INTEGER PRIMARY KEY AUTOINCREMENT,direction TEXT NOT NULL,url TEXT NOT NULL,local_path TEXT,remote_path TEXT,recursive INTEGER NOT NULL DEFAULT 0,resume INTEGER NOT NULL DEFAULT 0,preserve_times INTEGER NOT NULL DEFAULT 0,conflict_policy TEXT,identity_file TEXT,host_key_policy TEXT,known_hosts_file TEXT,password_file TEXT,password_env TEXT,s3_region TEXT,s3_endpoint TEXT,speed_limit_kbps INTEGER NOT NULL DEFAULT 0,verify_checksum INTEGER NOT NULL DEFAULT 0,atomic_upload INTEGER NOT NULL DEFAULT 0,atomic_upload_suffix TEXT,state TEXT NOT NULL,priority INTEGER NOT NULL DEFAULT 0,sort_order INTEGER NOT NULL DEFAULT 0,source TEXT,created_epoch INTEGER NOT NULL,created_iso TEXT NOT NULL,modified_epoch INTEGER NOT NULL,modified_iso TEXT NOT NULL);");
  if (!ColumnExists(db.get(), "transfer_queue", "speed_limit_kbps")) Exec(db.get(), "ALTER TABLE transfer_queue ADD COLUMN speed_limit_kbps INTEGER NOT NULL DEFAULT 0;");
  if (!ColumnExists(db.get(), "transfer_queue", "verify_checksum")) Exec(db.get(), "ALTER TABLE transfer_queue ADD COLUMN verify_checksum INTEGER NOT NULL DEFAULT 0;");
  if (!ColumnExists(db.get(), "transfer_queue", "atomic_upload")) Exec(db.get(), "ALTER TABLE transfer_queue ADD COLUMN atomic_upload INTEGER NOT NULL DEFAULT 0;");
  if (!ColumnExists(db.get(), "transfer_queue", "atomic_upload_suffix")) Exec(db.get(), "ALTER TABLE transfer_queue ADD COLUMN atomic_upload_suffix TEXT;");
  if (!ColumnExists(db.get(), "transfer_queue", "priority")) Exec(db.get(), "ALTER TABLE transfer_queue ADD COLUMN priority INTEGER NOT NULL DEFAULT 0;");
  if (!ColumnExists(db.get(), "transfer_queue", "sort_order")) Exec(db.get(), "ALTER TABLE transfer_queue ADD COLUMN sort_order INTEGER NOT NULL DEFAULT 0;");
  Exec(db.get(), "UPDATE transfer_queue SET sort_order=id WHERE sort_order IS NULL OR sort_order=0;");
  Exec(db.get(), "CREATE TABLE IF NOT EXISTS event_logs (id INTEGER PRIMARY KEY AUTOINCREMENT,created_epoch INTEGER NOT NULL,created_iso TEXT NOT NULL,level TEXT NOT NULL,message TEXT NOT NULL,context TEXT);");
  Exec(db.get(), "PRAGMA user_version=217;");
  const long long now = CurrentEpoch();
  const UnicodeString iso = CurrentIsoTimestamp();
  StmtPtr stmt = Prepare(db.get(), "INSERT INTO schema_metadata(key,value,modified_epoch,modified_iso) VALUES('schema_version','217',?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value,modified_epoch=excluded.modified_epoch,modified_iso=excluded.modified_iso;");
  BindInt64(stmt.get(), 1, now);
  BindText(stmt.get(), 2, iso);
  CheckSqlite(sqlite3_step(stmt.get()), db.get(), "store schema metadata");
}

void TSessionStore::SaveSession(const TStoredSession &session) {
  EnsureSchema();
  DbPtr db = OpenDatabase(FDatabasePath);
  StmtPtr stmt = Prepare(db.get(), "INSERT INTO sessions(name,url,protocol,host,username,remote_directory,identity_file,password_hash,password_plaintext,source,created_epoch,created_iso,modified_epoch,modified_iso) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(name) DO UPDATE SET url=excluded.url,protocol=excluded.protocol,host=excluded.host,username=excluded.username,remote_directory=excluded.remote_directory,identity_file=excluded.identity_file,password_hash=CASE WHEN excluded.password_hash IS NOT NULL AND excluded.password_hash <> '' THEN excluded.password_hash ELSE sessions.password_hash END,password_plaintext=CASE WHEN excluded.password_plaintext IS NOT NULL AND excluded.password_plaintext <> '' THEN excluded.password_plaintext ELSE sessions.password_plaintext END,source=excluded.source,modified_epoch=excluded.modified_epoch,modified_iso=excluded.modified_iso;");
  TSessionData parsed;
  TStoredSession safe = session;
  if (parsed.ParseUrl(safe.Url, pufAllowStoredSiteWithProtocol)) {
    if (safe.PasswordHash.IsEmpty() && parsed.HasPassword()) safe.PasswordHash = HashPasswordForStorage(parsed.Password, safe.Name);
    safe.Url = SanitizeSessionUrl(parsed);
  }
  const long long now = CurrentEpoch();
  if (safe.CreatedEpoch <= 0) safe.CreatedEpoch = safe.ModifiedEpoch > 0 ? safe.ModifiedEpoch : now;
  if (safe.ModifiedEpoch <= 0) safe.ModifiedEpoch = now;
  if (safe.CreatedIso.IsEmpty()) safe.CreatedIso = CurrentIsoTimestamp();
  if (safe.ModifiedIso.IsEmpty()) safe.ModifiedIso = CurrentIsoTimestamp();
  BindText(stmt.get(), 1, safe.Name);
  BindText(stmt.get(), 2, safe.Url);
  BindText(stmt.get(), 3, safe.Protocol);
  BindText(stmt.get(), 4, safe.HostName);
  BindText(stmt.get(), 5, safe.UserName);
  BindText(stmt.get(), 6, safe.RemoteDirectory);
  BindText(stmt.get(), 7, safe.IdentityFile);
  BindText(stmt.get(), 8, safe.PasswordHash);
  BindText(stmt.get(), 9, safe.PlainPassword);
  BindText(stmt.get(), 10, safe.Source);
  BindInt64(stmt.get(), 11, safe.CreatedEpoch);
  BindText(stmt.get(), 12, safe.CreatedIso);
  BindInt64(stmt.get(), 13, safe.ModifiedEpoch);
  BindText(stmt.get(), 14, safe.ModifiedIso);
  CheckSqlite(sqlite3_step(stmt.get()), db.get(), "save session");
  DebugLogLine(L"INFO", L"session-save", L"name=" + safe.Name + L" host=" + safe.HostName + L" source=" + safe.Source + L" db=" + WidenPath(FDatabasePath));
}

void TSessionStore::SaveSession(const UnicodeString &name, const TSessionData &session, const UnicodeString &source) {
  TStoredSession stored;
  stored.Name = name;
  stored.Url = SanitizeSessionUrl(session);
  stored.PasswordHash = session.HasPassword() ? HashPasswordForStorage(session.Password, name) : UnicodeString();
  stored.Protocol = session.ProtocolName();
  stored.HostName = session.HostName;
  stored.UserName = session.UserName;
  stored.RemoteDirectory = session.RemoteDirectory;
  stored.IdentityFile = session.PrivateKeyFile;
  stored.Source = source;
  stored.CreatedEpoch = CurrentEpoch();
  stored.ModifiedEpoch = stored.CreatedEpoch;
  stored.CreatedIso = CurrentIsoTimestamp();
  stored.ModifiedIso = stored.CreatedIso;
  SaveSession(stored);
}

void TSessionStore::SaveSessionWithPlainPassword(const UnicodeString &name, const TSessionData &session, const UnicodeString &plainPassword, const UnicodeString &source) {
  TSessionData safe = session;
  if (!plainPassword.IsEmpty()) safe.Password = plainPassword;
  TStoredSession stored;
  stored.Name = name;
  stored.Url = SanitizeSessionUrl(safe);
  stored.PasswordHash = safe.HasPassword() ? HashPasswordForStorage(safe.Password, name) : UnicodeString();
  stored.PlainPassword = plainPassword;
  stored.Protocol = safe.ProtocolName();
  stored.HostName = safe.HostName;
  stored.UserName = safe.UserName;
  stored.RemoteDirectory = safe.RemoteDirectory;
  stored.IdentityFile = safe.PrivateKeyFile;
  stored.Source = source;
  stored.CreatedEpoch = CurrentEpoch();
  stored.ModifiedEpoch = stored.CreatedEpoch;
  stored.CreatedIso = CurrentIsoTimestamp();
  stored.ModifiedIso = stored.CreatedIso;
  SaveSession(stored);
  ExportSessionsToConfig(DefaultUserConfigPath(), name, plainPassword);
}

bool TSessionStore::LoadSession(const UnicodeString &name, TStoredSession &session) {
  DebugLogLine(L"INFO", L"session-load-start", L"name=" + name + L" db=" + WidenPath(FDatabasePath));
  EnsureSchema();
  DbPtr db = OpenDatabase(FDatabasePath);
  StmtPtr stmt = Prepare(db.get(), "SELECT name,url,protocol,host,username,remote_directory,identity_file,password_hash,password_plaintext,source,created_epoch,created_iso,modified_epoch,modified_iso FROM sessions WHERE name=?;");
  BindText(stmt.get(), 1, name);
  const int rc = sqlite3_step(stmt.get());
  if (rc == SQLITE_DONE) { DebugLogLine(L"INFO", L"session-load-miss", L"name=" + name); return false; }
  CheckSqlite(rc, db.get(), "load session");
  session.Name = ColumnText(stmt.get(), 0);
  session.Url = ColumnText(stmt.get(), 1);
  session.Protocol = ColumnText(stmt.get(), 2);
  session.HostName = ColumnText(stmt.get(), 3);
  session.UserName = ColumnText(stmt.get(), 4);
  session.RemoteDirectory = ColumnText(stmt.get(), 5);
  session.IdentityFile = ColumnText(stmt.get(), 6);
  session.PasswordHash = ColumnText(stmt.get(), 7);
  session.PlainPassword = ColumnText(stmt.get(), 8);
  session.Source = ColumnText(stmt.get(), 9);
  session.CreatedEpoch = ColumnInt64(stmt.get(), 10);
  session.CreatedIso = ColumnText(stmt.get(), 11);
  session.ModifiedEpoch = ColumnInt64(stmt.get(), 12);
  session.ModifiedIso = ColumnText(stmt.get(), 13);
  DebugLogLine(L"INFO", L"session-load-ok", L"name=" + session.Name + L" host=" + session.HostName + L" source=" + session.Source + L" created=" + IntToStr(static_cast<int>(session.CreatedEpoch)) + L" modified=" + IntToStr(static_cast<int>(session.ModifiedEpoch)));
  return true;
}


UnicodeString TSessionStore::ResolveRuntimeSessionUrl(const UnicodeString &name, const UnicodeString &storedUrl) {
  std::vector<std::filesystem::path> paths = TIniFile::DefaultSearchPaths();
  const std::filesystem::path userConfig = DefaultUserConfigPath();
  if (std::find(paths.begin(), paths.end(), userConfig) == paths.end()) paths.insert(paths.begin(), userConfig);
  for (const auto &path : paths) {
    const long long fileEpoch = FileModifiedEpoch(path);
    if (fileEpoch <= 0) continue;
    TIniFile ini(path);
    ini.Load();
    for (const auto &section : ini.Data()) {
      UnicodeString sectionName;
      if (!ExtractSessionName(section.first, sectionName) || sectionName != name) continue;
      const UnicodeString url = ini.ReadString(section.first, L"Url", UnicodeString());
      if (!ParsedUrlHasPassword(url)) continue;
      if (storedUrl.IsEmpty() || ParsedUrlsDescribeSameSite(url, storedUrl)) {
        return url;
      }
    }
  }
  return storedUrl;
}

bool TSessionStore::DeleteSession(const UnicodeString &name) {
  EnsureSchema();
  DbPtr db = OpenDatabase(FDatabasePath);
  StmtPtr stmt = Prepare(db.get(), "DELETE FROM sessions WHERE name=?;");
  BindText(stmt.get(), 1, name);
  CheckSqlite(sqlite3_step(stmt.get()), db.get(), "delete session");
  return sqlite3_changes(db.get()) > 0;
}

bool TSessionStore::RenameSession(const UnicodeString &oldName, const UnicodeString &newName) {
  if (oldName.Trim().IsEmpty() || newName.Trim().IsEmpty()) {
    throw Exception(L"Saved session names cannot be empty.");
  }
  if (SameText(oldName.Trim(), newName.Trim())) return true;
  TStoredSession existingNew;
  if (LoadSession(newName, existingNew)) {
    throw Exception(UnicodeString(L"Saved session already exists: ") + newName);
  }
  TStoredSession session;
  if (!LoadSession(oldName, session)) return false;
  if (!DeleteSession(oldName)) return false;
  session.Name = newName;
  session.ModifiedEpoch = CurrentEpoch();
  session.ModifiedIso = CurrentIsoTimestamp();
  session.Source = UnicodeString(L"rename:") + oldName;
  SaveSession(session);
  return true;
}

std::vector<TStoredSession> TSessionStore::ListSessions() {
  DebugLogLine(L"INFO", L"session-list-start", L"db=" + WidenPath(FDatabasePath));
  EnsureSchema();
  DbPtr db = OpenDatabase(FDatabasePath);
  StmtPtr stmt = Prepare(db.get(), "SELECT name,url,protocol,host,username,remote_directory,identity_file,password_hash,password_plaintext,source,created_epoch,created_iso,modified_epoch,modified_iso FROM sessions ORDER BY lower(name);");
  std::vector<TStoredSession> sessions;
  while (true) {
    const int rc = sqlite3_step(stmt.get());
    if (rc == SQLITE_DONE) break;
    CheckSqlite(rc, db.get(), "list sessions");
    TStoredSession session;
    session.Name = ColumnText(stmt.get(), 0);
    session.Url = ColumnText(stmt.get(), 1);
    session.Protocol = ColumnText(stmt.get(), 2);
    session.HostName = ColumnText(stmt.get(), 3);
    session.UserName = ColumnText(stmt.get(), 4);
    session.RemoteDirectory = ColumnText(stmt.get(), 5);
    session.IdentityFile = ColumnText(stmt.get(), 6);
    session.PasswordHash = ColumnText(stmt.get(), 7);
    session.PlainPassword = ColumnText(stmt.get(), 8);
    session.Source = ColumnText(stmt.get(), 9);
    session.CreatedEpoch = ColumnInt64(stmt.get(), 10);
    session.CreatedIso = ColumnText(stmt.get(), 11);
    session.ModifiedEpoch = ColumnInt64(stmt.get(), 12);
    session.ModifiedIso = ColumnText(stmt.get(), 13);
    DebugLogLine(L"TRACE", L"session-list-row", L"name=" + session.Name + L" host=" + session.HostName + L" protocol=" + session.Protocol + L" source=" + session.Source);
    sessions.push_back(session);
  }
  DebugLogLine(L"INFO", L"session-list-done", L"count=" + IntToStr(static_cast<int>(sessions.size())));
  return sessions;
}

std::vector<UnicodeString> TSessionStore::ImportConfigFile(const std::filesystem::path &configPath, bool exportAfter) {
  EnsureSchema();
  std::vector<UnicodeString> report;
  const long long fileEpoch = FileModifiedEpoch(configPath);
  if (fileEpoch <= 0) {
    throw Exception(UnicodeString(L"Config import file was not found: ") + WidenPath(configPath));
  }
  TIniFile ini(configPath);
  ini.Load();
  int imported = 0;
  int skipped = 0;
  int settingsImported = 0;
  int bookmarksImported = 0;
  for (const auto &section : ini.Data()) {
    UnicodeString name;
    if (!ImportableSessionSectionName(section.first, name)) continue;
    UnicodeString url = ReadFirstIniString(ini, section.first, {L"Url", L"URL"});
    if (url.IsEmpty()) url = BuildImportedSessionUrl(ini, section.first);
    if (url.IsEmpty()) {
      ++skipped;
      continue;
    }
    const UnicodeString identity = ReadFirstIniString(ini, section.first, {L"IdentityFile", L"PrivateKeyFile", L"PublicKeyFile"});
    const long long created = ini.ReadInt64(section.first, L"CreatedEpoch", fileEpoch);
    const long long modified = ini.ReadInt64(section.first, L"ModifiedEpoch", created);
    const long long configEpoch = MaxStorageEpoch(fileEpoch, created, modified);
    TStoredSession existing;
    if (LoadSession(name, existing) && MaxStorageEpoch(existing.CreatedEpoch, existing.ModifiedEpoch) > configEpoch) {
      ++skipped;
      continue;
    }
    try {
      SaveSession(SessionFromUrl(name, url, identity, UnicodeString(L"import:") + WidenPath(configPath), modified));
      ++imported;
    } catch (const Exception &e) {
      ++skipped;
      report.push_back(UnicodeString(L"site-import-skip=") + name + L"|error=" + e.Message());
    }
  }

  auto settings = ini.Data().find(L"Settings");
  if (settings != ini.Data().end()) {
    for (const auto &entry : settings->second) {
      if (entry.first.Trim().IsEmpty()) continue;
      const long long created = ini.ReadInt64(L"SettingsCreated", entry.first, fileEpoch);
      const long long modified = ini.ReadInt64(L"SettingsModified", entry.first, created);
      const long long configEpoch = MaxStorageEpoch(fileEpoch, created, modified);
      TStoredSetting existing;
      if (!LoadSetting(entry.first, existing) || configEpoch >= MaxStorageEpoch(existing.CreatedEpoch, existing.ModifiedEpoch)) {
        SaveSetting(entry.first, entry.second, UnicodeString(L"import:") + WidenPath(configPath), modified, created);
        ++settingsImported;
      }
    }
  }

  for (const auto &section : ini.Data()) {
    UnicodeString bookmarkName;
    if (!ExtractBookmarkName(section.first, bookmarkName)) continue;
    const long long modified = ini.ReadInt64(section.first, L"ModifiedEpoch", fileEpoch);
    TStoredBookmark existing;
    if (LoadBookmark(bookmarkName, existing) && existing.ModifiedEpoch > modified) continue;
    TStoredBookmark bookmark;
    bookmark.Name = bookmarkName;
    bookmark.LocalDirectory = ini.ReadString(section.first, L"LocalDirectory", ini.ReadString(section.first, L"Local", UnicodeString()));
    bookmark.RemoteDirectory = ini.ReadString(section.first, L"RemoteDirectory", ini.ReadString(section.first, L"Remote", UnicodeString()));
    bookmark.Node = ini.ReadString(section.first, L"Node", UnicodeString());
    bookmark.Shortcut = ini.ReadInteger(section.first, L"Shortcut", 0);
    bookmark.Source = UnicodeString(L"import:") + WidenPath(configPath);
    bookmark.ModifiedEpoch = modified;
    bookmark.ModifiedIso = CurrentIsoTimestamp();
    SaveBookmark(bookmark);
    ++bookmarksImported;
  }

  if (exportAfter) ExportSessionsToConfig(DefaultUserConfigPath());
  report.push_back(UnicodeString(L"site-import-file=") + WidenPath(configPath));
  report.push_back(UnicodeString(L"site-imported=") + IntToStr(imported));
  report.push_back(UnicodeString(L"site-skipped=") + IntToStr(skipped));
  report.push_back(UnicodeString(L"settings-imported=") + IntToStr(settingsImported));
  report.push_back(UnicodeString(L"bookmarks-imported=") + IntToStr(bookmarksImported));
  if (exportAfter) report.push_back(UnicodeString(L"config-export=") + WidenPath(DefaultUserConfigPath()));
  report.push_back(UnicodeString(L"database=") + WidenPath(FDatabasePath));
  return report;
}

std::vector<UnicodeString> TSessionStore::SyncWithConfigFiles() {
  DebugLogLine(L"INFO", L"config-sync-start", L"db=" + WidenPath(FDatabasePath));
  EnsureSchema();
  std::vector<UnicodeString> report;
  std::vector<std::filesystem::path> paths = TIniFile::DefaultSearchPaths();
  const std::filesystem::path userConfig = DefaultUserConfigPath();
  if (std::find(paths.begin(), paths.end(), userConfig) == paths.end()) paths.insert(paths.begin(), userConfig);
  for (const auto &path : paths) {
    const long long fileEpoch = FileModifiedEpoch(path);
    if (fileEpoch <= 0) continue;
    TIniFile ini(path);
    ini.Load();
    int imported = 0;
    int settingsImported = 0;
    for (const auto &section : ini.Data()) {
      UnicodeString name;
      if (!ExtractSessionName(section.first, name)) continue;
      UnicodeString url = ReadFirstIniString(ini, section.first, {L"Url", L"URL"});
      if (url.IsEmpty()) url = BuildImportedSessionUrl(ini, section.first);
      if (url.IsEmpty()) continue;
      const UnicodeString identity = ReadFirstIniString(ini, section.first, {L"IdentityFile", L"PrivateKeyFile", L"PublicKeyFile"});
      const long long created = ini.ReadInt64(section.first, L"CreatedEpoch", fileEpoch);
      const long long modified = ini.ReadInt64(section.first, L"ModifiedEpoch", created);
      const long long configEpoch = MaxStorageEpoch(fileEpoch, created, modified);
      TStoredSession existing;
      if (!LoadSession(name, existing) || configEpoch >= MaxStorageEpoch(existing.CreatedEpoch, existing.ModifiedEpoch)) {
        try {
          SaveSession(SessionFromUrl(name, url, identity, UnicodeString(L"config:") + DebugPathText(path), modified));
          ++imported;
        } catch (const Exception &) {
          // Ignore stale/foreign sections that are not real LinSCP/WinSCP saved sessions.
        }
      }
    }
    auto settings = ini.Data().find(L"Settings");
    if (settings != ini.Data().end()) {
      for (const auto &entry : settings->second) {
        if (entry.first.Trim().IsEmpty()) continue;
        const long long created = ini.ReadInt64(L"SettingsCreated", entry.first, fileEpoch);
        const long long modified = ini.ReadInt64(L"SettingsModified", entry.first, created);
        const long long configEpoch = MaxStorageEpoch(fileEpoch, created, modified);
        TStoredSetting existing;
        if (!LoadSetting(entry.first, existing) || configEpoch >= MaxStorageEpoch(existing.CreatedEpoch, existing.ModifiedEpoch)) {
          SaveSetting(entry.first, entry.second, UnicodeString(L"config:") + DebugPathText(path), modified, created);
          ++settingsImported;
        }
      }
    }
    int bookmarksImported = 0;
    for (const auto &section : ini.Data()) {
      UnicodeString bookmarkName;
      if (!ExtractBookmarkName(section.first, bookmarkName)) continue;
      const long long modified = ini.ReadInt64(section.first, L"ModifiedEpoch", fileEpoch);
      TStoredBookmark existing;
      if (!LoadBookmark(bookmarkName, existing) || modified >= existing.ModifiedEpoch) {
        TStoredBookmark bookmark;
        bookmark.Name = bookmarkName;
        bookmark.LocalDirectory = ini.ReadString(section.first, L"LocalDirectory", ini.ReadString(section.first, L"Local", UnicodeString()));
        bookmark.RemoteDirectory = ini.ReadString(section.first, L"RemoteDirectory", ini.ReadString(section.first, L"Remote", UnicodeString()));
        bookmark.Node = ini.ReadString(section.first, L"Node", UnicodeString());
        bookmark.Shortcut = ini.ReadInteger(section.first, L"Shortcut", 0);
        bookmark.Source = UnicodeString(L"config:") + DebugPathText(path);
        bookmark.ModifiedEpoch = modified;
        bookmark.ModifiedIso = CurrentIsoTimestamp();
        SaveBookmark(bookmark);
        ++bookmarksImported;
      }
    }
    report.push_back(UnicodeString(L"config-scan=") + DebugPathText(path) + L" imported=" + IntToStr(imported) + L" settings=" + IntToStr(settingsImported) + L" bookmarks=" + IntToStr(bookmarksImported));
  }
  ExportSessionsToConfig(userConfig);
  report.push_back(UnicodeString(L"config-export=") + WidenPath(userConfig));
  report.push_back(UnicodeString(L"database=") + WidenPath(FDatabasePath));
  DebugLogLine(L"INFO", L"config-sync-done", L"report-lines=" + IntToStr(static_cast<int>(report.size())) + L" user-config=" + WidenPath(userConfig));
  return report;
}

void TSessionStore::ExportSessionsToConfig(const std::filesystem::path &configPath, const UnicodeString &plainPasswordSessionName, const UnicodeString &plainPassword) {
  DebugLogLine(L"INFO", L"config-export-start", WidenPath(configPath));
  TIniFile ini(configPath);
  ini.Load();
  std::set<UnicodeString> liveSections;
  const std::vector<TStoredSession> sessions = ListSessions();
  for (const TStoredSession &session : sessions) {
    liveSections.insert(SectionNameForSession(session.Name));
  }
  std::vector<UnicodeString> staleSections;
  for (const auto &section : ini.Data()) {
    UnicodeString ignored;
    if (ExtractSessionName(section.first, ignored) && liveSections.find(section.first) == liveSections.end()) {
      staleSections.push_back(section.first);
    }
  }
  for (const UnicodeString &section : staleSections) {
    ini.DeleteSection(section);
  }
  std::set<UnicodeString> liveBookmarkSections;
  const std::vector<TStoredBookmark> bookmarks = ListBookmarks();
  for (const TStoredBookmark &bookmark : bookmarks) {
    liveBookmarkSections.insert(SectionNameForBookmark(bookmark.Name));
  }
  std::vector<UnicodeString> staleBookmarkSections;
  for (const auto &section : ini.Data()) {
    UnicodeString ignored;
    if (ExtractBookmarkName(section.first, ignored) && liveBookmarkSections.find(section.first) == liveBookmarkSections.end()) {
      staleBookmarkSections.push_back(section.first);
    }
  }
  for (const UnicodeString &section : staleBookmarkSections) {
    ini.DeleteSection(section);
  }
  std::set<UnicodeString> liveSettingKeys;
  const std::vector<TStoredSetting> settings = ListSettings();
  for (const TStoredSetting &setting : settings) {
    liveSettingKeys.insert(setting.Key);
  }
  for (const UnicodeString &sectionName : {UnicodeString(L"Settings"), UnicodeString(L"SettingsCreated"), UnicodeString(L"SettingsCreatedIso"), UnicodeString(L"SettingsModified"), UnicodeString(L"SettingsModifiedIso"), UnicodeString(L"SettingsSource")}) {
    auto foundSection = ini.Data().find(sectionName);
    if (foundSection == ini.Data().end()) continue;
    std::vector<UnicodeString> staleSettingKeys;
    for (const auto &entry : foundSection->second) {
      if (liveSettingKeys.find(entry.first) == liveSettingKeys.end()) staleSettingKeys.push_back(entry.first);
    }
    for (const UnicodeString &key : staleSettingKeys) ini.DeleteValue(sectionName, key);
  }
  ini.WriteString(L"LinSCP", L"StorageBackend", L"sqlite+ini-layered");
  ini.WriteString(L"LinSCP", L"SessionDatabase", WidenPath(FDatabasePath));
  bool allowPlaintextPasswords = false;
  for (const TStoredSetting &setting : settings) {
    ini.WriteString(L"Settings", setting.Key, setting.Value);
    ini.WriteInt64(L"SettingsCreated", setting.Key, setting.CreatedEpoch > 0 ? setting.CreatedEpoch : setting.ModifiedEpoch);
    ini.WriteString(L"SettingsCreatedIso", setting.Key, setting.CreatedIso.IsEmpty() ? setting.ModifiedIso : setting.CreatedIso);
    ini.WriteInt64(L"SettingsModified", setting.Key, setting.ModifiedEpoch);
    ini.WriteString(L"SettingsModifiedIso", setting.Key, setting.ModifiedIso);
    ini.WriteString(L"SettingsSource", setting.Key, setting.Source);
    if (setting.Key == L"security.save_plaintext_passwords") allowPlaintextPasswords = TruthyStorageValue(setting.Value);
  }
  for (const TStoredBookmark &bookmark : bookmarks) {
    const UnicodeString section = SectionNameForBookmark(bookmark.Name);
    ini.WriteString(section, L"LocalDirectory", bookmark.LocalDirectory);
    ini.WriteString(section, L"RemoteDirectory", bookmark.RemoteDirectory);
    ini.WriteString(section, L"Node", bookmark.Node);
    ini.WriteInteger(section, L"Shortcut", bookmark.Shortcut);
    ini.WriteInt64(section, L"ModifiedEpoch", bookmark.ModifiedEpoch);
    ini.WriteString(section, L"Modified", bookmark.ModifiedIso);
    ini.WriteString(section, L"Source", bookmark.Source);
  }
  for (const TStoredSession &session : sessions) {
    const UnicodeString section = SectionNameForSession(session.Name);
    const UnicodeString existingUrl = ini.ReadString(section, L"Url", UnicodeString());
    const UnicodeString savedPlainPassword = (!plainPassword.IsEmpty() && session.Name == plainPasswordSessionName) ? plainPassword : session.PlainPassword;
    const bool writeCurrentPlainPassword = allowPlaintextPasswords && !savedPlainPassword.IsEmpty();
    const bool preserveIniPassword = allowPlaintextPasswords && !writeCurrentPlainPassword && ParsedUrlHasPassword(existingUrl);
    const UnicodeString configUrl = writeCurrentPlainPassword ? SessionConfigUrl(session, savedPlainPassword) : (preserveIniPassword ? existingUrl : session.Url);
    ini.WriteString(section, L"Url", configUrl);
    ini.WriteString(section, L"Protocol", session.Protocol);
    ini.WriteString(section, L"Host", session.HostName);
    ini.WriteString(section, L"UserName", session.UserName);
    ini.WriteString(section, L"RemoteDirectory", session.RemoteDirectory);
    ini.WriteString(section, L"IdentityFile", session.IdentityFile);
    ini.WriteString(section, L"PasswordStorage", session.PasswordHash.IsEmpty() ? UnicodeString(L"none") : ((writeCurrentPlainPassword || preserveIniPassword) ? UnicodeString(L"ini-plaintext-preserved-db-argon2id-hash") : UnicodeString(L"db-argon2id-hash")));
    ini.WriteInt64(section, L"CreatedEpoch", session.CreatedEpoch > 0 ? session.CreatedEpoch : session.ModifiedEpoch);
    ini.WriteString(section, L"Created", session.CreatedIso.IsEmpty() ? session.ModifiedIso : session.CreatedIso);
    ini.WriteInt64(section, L"ModifiedEpoch", session.ModifiedEpoch);
    ini.WriteString(section, L"Modified", session.ModifiedIso);
    ini.WriteString(section, L"Source", session.Source);
  }
  ini.Save();
  DebugLogLine(L"INFO", L"config-export-done", L"path=" + WidenPath(configPath) + L" sessions=" + IntToStr(static_cast<int>(sessions.size())) + L" settings=" + IntToStr(static_cast<int>(settings.size())));
}


void TSessionStore::SaveSetting(const UnicodeString &key, const UnicodeString &value, const UnicodeString &source, long long modifiedEpoch, long long createdEpoch) {
  const UnicodeString cleanKey = key.Trim();
  if (cleanKey.IsEmpty()) throw Exception(L"Setting key cannot be empty.");
  EnsureSchema();
  DbPtr db = OpenDatabase(FDatabasePath);
  const long long now = CurrentEpoch();
  const long long created = createdEpoch > 0 ? createdEpoch : (modifiedEpoch > 0 ? modifiedEpoch : now);
  const long long modified = modifiedEpoch > 0 ? modifiedEpoch : now;
  const UnicodeString iso = CurrentIsoTimestamp();
  StmtPtr stmt = Prepare(db.get(), "INSERT INTO settings(key,value,created_epoch,created_iso,modified_epoch,modified_iso,source) VALUES(?,?,?,?,?,?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value,modified_epoch=excluded.modified_epoch,modified_iso=excluded.modified_iso,source=excluded.source;");
  BindText(stmt.get(), 1, cleanKey);
  BindText(stmt.get(), 2, value);
  BindInt64(stmt.get(), 3, created);
  BindText(stmt.get(), 4, iso);
  BindInt64(stmt.get(), 5, modified);
  BindText(stmt.get(), 6, iso);
  BindText(stmt.get(), 7, source);
  CheckSqlite(sqlite3_step(stmt.get()), db.get(), "save setting");
}

bool TSessionStore::LoadSetting(const UnicodeString &key, TStoredSetting &setting) {
  EnsureSchema();
  DbPtr db = OpenDatabase(FDatabasePath);
  StmtPtr stmt = Prepare(db.get(), "SELECT key,value,created_epoch,created_iso,modified_epoch,modified_iso,source FROM settings WHERE key=?;");
  BindText(stmt.get(), 1, key.Trim());
  const int rc = sqlite3_step(stmt.get());
  if (rc == SQLITE_DONE) return false;
  CheckSqlite(rc, db.get(), "load setting");
  setting.Key = ColumnText(stmt.get(), 0);
  setting.Value = ColumnText(stmt.get(), 1);
  setting.CreatedEpoch = ColumnInt64(stmt.get(), 2);
  setting.CreatedIso = ColumnText(stmt.get(), 3);
  setting.ModifiedEpoch = ColumnInt64(stmt.get(), 4);
  setting.ModifiedIso = ColumnText(stmt.get(), 5);
  setting.Source = ColumnText(stmt.get(), 6);
  return true;
}

bool TSessionStore::DeleteSetting(const UnicodeString &key) {
  EnsureSchema();
  DbPtr db = OpenDatabase(FDatabasePath);
  StmtPtr stmt = Prepare(db.get(), "DELETE FROM settings WHERE key=?;");
  BindText(stmt.get(), 1, key.Trim());
  CheckSqlite(sqlite3_step(stmt.get()), db.get(), "delete setting");
  return sqlite3_changes(db.get()) > 0;
}

std::vector<TStoredSetting> TSessionStore::ListSettings() {
  EnsureSchema();
  DbPtr db = OpenDatabase(FDatabasePath);
  StmtPtr stmt = Prepare(db.get(), "SELECT key,value,created_epoch,created_iso,modified_epoch,modified_iso,source FROM settings ORDER BY lower(key);");
  std::vector<TStoredSetting> settings;
  while (true) {
    const int rc = sqlite3_step(stmt.get());
    if (rc == SQLITE_DONE) break;
    CheckSqlite(rc, db.get(), "list settings");
    TStoredSetting setting;
    setting.Key = ColumnText(stmt.get(), 0);
    setting.Value = ColumnText(stmt.get(), 1);
    setting.CreatedEpoch = ColumnInt64(stmt.get(), 2);
    setting.CreatedIso = ColumnText(stmt.get(), 3);
    setting.ModifiedEpoch = ColumnInt64(stmt.get(), 4);
    setting.ModifiedIso = ColumnText(stmt.get(), 5);
    setting.Source = ColumnText(stmt.get(), 6);
    settings.push_back(setting);
  }
  return settings;
}


void TSessionStore::SaveBookmark(const TStoredBookmark &bookmark) {
  const UnicodeString cleanName = bookmark.Name.Trim();
  if (cleanName.IsEmpty()) throw Exception(L"Bookmark name cannot be empty.");
  EnsureSchema();
  DbPtr db = OpenDatabase(FDatabasePath);
  StmtPtr stmt = Prepare(db.get(), "INSERT INTO bookmarks(name,local_directory,remote_directory,node,shortcut,source,modified_epoch,modified_iso) VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(name) DO UPDATE SET local_directory=excluded.local_directory,remote_directory=excluded.remote_directory,node=excluded.node,shortcut=excluded.shortcut,source=excluded.source,modified_epoch=excluded.modified_epoch,modified_iso=excluded.modified_iso;");
  BindText(stmt.get(), 1, cleanName);
  BindText(stmt.get(), 2, bookmark.LocalDirectory);
  BindText(stmt.get(), 3, bookmark.RemoteDirectory);
  BindText(stmt.get(), 4, bookmark.Node);
  BindInt64(stmt.get(), 5, bookmark.Shortcut);
  BindText(stmt.get(), 6, bookmark.Source.IsEmpty() ? UnicodeString(L"database") : bookmark.Source);
  BindInt64(stmt.get(), 7, bookmark.ModifiedEpoch > 0 ? bookmark.ModifiedEpoch : CurrentEpoch());
  BindText(stmt.get(), 8, bookmark.ModifiedIso.IsEmpty() ? CurrentIsoTimestamp() : bookmark.ModifiedIso);
  CheckSqlite(sqlite3_step(stmt.get()), db.get(), "save bookmark");
}

bool TSessionStore::LoadBookmark(const UnicodeString &name, TStoredBookmark &bookmark) {
  EnsureSchema();
  DbPtr db = OpenDatabase(FDatabasePath);
  StmtPtr stmt = Prepare(db.get(), "SELECT name,local_directory,remote_directory,node,shortcut,source,modified_epoch,modified_iso FROM bookmarks WHERE name=?;");
  BindText(stmt.get(), 1, name.Trim());
  const int rc = sqlite3_step(stmt.get());
  if (rc == SQLITE_DONE) return false;
  CheckSqlite(rc, db.get(), "load bookmark");
  bookmark.Name = ColumnText(stmt.get(), 0);
  bookmark.LocalDirectory = ColumnText(stmt.get(), 1);
  bookmark.RemoteDirectory = ColumnText(stmt.get(), 2);
  bookmark.Node = ColumnText(stmt.get(), 3);
  bookmark.Shortcut = static_cast<int>(ColumnInt64(stmt.get(), 4));
  bookmark.Source = ColumnText(stmt.get(), 5);
  bookmark.ModifiedEpoch = ColumnInt64(stmt.get(), 6);
  bookmark.ModifiedIso = ColumnText(stmt.get(), 7);
  return true;
}

bool TSessionStore::DeleteBookmark(const UnicodeString &name) {
  EnsureSchema();
  DbPtr db = OpenDatabase(FDatabasePath);
  StmtPtr stmt = Prepare(db.get(), "DELETE FROM bookmarks WHERE name=?;");
  BindText(stmt.get(), 1, name.Trim());
  CheckSqlite(sqlite3_step(stmt.get()), db.get(), "delete bookmark");
  return sqlite3_changes(db.get()) > 0;
}

std::vector<TStoredBookmark> TSessionStore::ListBookmarks() {
  EnsureSchema();
  DbPtr db = OpenDatabase(FDatabasePath);
  StmtPtr stmt = Prepare(db.get(), "SELECT name,local_directory,remote_directory,node,shortcut,source,modified_epoch,modified_iso FROM bookmarks ORDER BY lower(node), lower(name);");
  std::vector<TStoredBookmark> bookmarks;
  while (true) {
    const int rc = sqlite3_step(stmt.get());
    if (rc == SQLITE_DONE) break;
    CheckSqlite(rc, db.get(), "list bookmarks");
    TStoredBookmark bookmark;
    bookmark.Name = ColumnText(stmt.get(), 0);
    bookmark.LocalDirectory = ColumnText(stmt.get(), 1);
    bookmark.RemoteDirectory = ColumnText(stmt.get(), 2);
    bookmark.Node = ColumnText(stmt.get(), 3);
    bookmark.Shortcut = static_cast<int>(ColumnInt64(stmt.get(), 4));
    bookmark.Source = ColumnText(stmt.get(), 5);
    bookmark.ModifiedEpoch = ColumnInt64(stmt.get(), 6);
    bookmark.ModifiedIso = ColumnText(stmt.get(), 7);
    bookmarks.push_back(bookmark);
  }
  return bookmarks;
}


long long TSessionStore::AddTransferQueueItem(const TStoredTransferQueueItem &item) {
  UnicodeString direction = item.Direction.LowerCase().Trim();
  if (direction != L"upload" && direction != L"download") throw Exception(L"Transfer queue direction must be upload or download.");
  if (item.Url.Trim().IsEmpty()) throw Exception(L"Transfer queue URL cannot be empty.");
  if (item.LocalPath.Trim().IsEmpty() || item.RemotePath.Trim().IsEmpty()) throw Exception(L"Transfer queue local and remote paths cannot be empty.");
  TStoredTransferQueueItem safe = item;
  safe.Direction = direction;
  TSessionData parsed;
  if (parsed.ParseUrl(safe.Url, pufAllowStoredSiteWithProtocol)) {
    safe.Url = SanitizeSessionUrl(parsed);
  }
  if (safe.ConflictPolicy.Trim().IsEmpty()) safe.ConflictPolicy = L"overwrite";
  if (safe.State.Trim().IsEmpty()) safe.State = L"queued";
  if (safe.Source.Trim().IsEmpty()) safe.Source = L"database";
  if (safe.CreatedEpoch <= 0) safe.CreatedEpoch = CurrentEpoch();
  if (safe.ModifiedEpoch <= 0) safe.ModifiedEpoch = safe.CreatedEpoch;
  if (safe.CreatedIso.Trim().IsEmpty()) safe.CreatedIso = CurrentIsoTimestamp();
  if (safe.ModifiedIso.Trim().IsEmpty()) safe.ModifiedIso = safe.CreatedIso;
  EnsureSchema();
  DbPtr db = OpenDatabase(FDatabasePath);
  if (safe.SortOrder <= 0) {
    StmtPtr orderStmt = Prepare(db.get(), "SELECT COALESCE(MAX(sort_order),0)+1 FROM transfer_queue;");
    CheckSqlite(sqlite3_step(orderStmt.get()), db.get(), "next transfer queue sort order");
    safe.SortOrder = ColumnInt64(orderStmt.get(), 0);
    if (safe.SortOrder <= 0) safe.SortOrder = 1;
  }
  StmtPtr stmt = Prepare(db.get(), "INSERT INTO transfer_queue(direction,url,local_path,remote_path,recursive,resume,preserve_times,conflict_policy,identity_file,host_key_policy,known_hosts_file,password_file,password_env,s3_region,s3_endpoint,speed_limit_kbps,verify_checksum,atomic_upload,atomic_upload_suffix,state,priority,sort_order,source,created_epoch,created_iso,modified_epoch,modified_iso) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?);");
  BindText(stmt.get(), 1, safe.Direction);
  BindText(stmt.get(), 2, safe.Url);
  BindText(stmt.get(), 3, safe.LocalPath);
  BindText(stmt.get(), 4, safe.RemotePath);
  BindInt64(stmt.get(), 5, safe.Recursive ? 1 : 0);
  BindInt64(stmt.get(), 6, safe.Resume ? 1 : 0);
  BindInt64(stmt.get(), 7, safe.PreserveTimes ? 1 : 0);
  BindText(stmt.get(), 8, safe.ConflictPolicy);
  BindText(stmt.get(), 9, safe.IdentityFile);
  BindText(stmt.get(), 10, safe.HostKeyPolicy);
  BindText(stmt.get(), 11, safe.KnownHostsFile);
  BindText(stmt.get(), 12, safe.RuntimePasswordFile);
  BindText(stmt.get(), 13, safe.RuntimePasswordEnv);
  BindText(stmt.get(), 14, safe.S3Region);
  BindText(stmt.get(), 15, safe.S3Endpoint);
  BindInt64(stmt.get(), 16, safe.SpeedLimitKbps);
  BindInt64(stmt.get(), 17, safe.VerifyChecksum ? 1 : 0);
  BindInt64(stmt.get(), 18, safe.AtomicUpload ? 1 : 0);
  BindText(stmt.get(), 19, safe.AtomicUploadSuffix);
  BindText(stmt.get(), 20, safe.State);
  BindInt64(stmt.get(), 21, safe.Priority);
  BindInt64(stmt.get(), 22, safe.SortOrder);
  BindText(stmt.get(), 23, safe.Source);
  BindInt64(stmt.get(), 24, safe.CreatedEpoch);
  BindText(stmt.get(), 25, safe.CreatedIso);
  BindInt64(stmt.get(), 26, safe.ModifiedEpoch);
  BindText(stmt.get(), 27, safe.ModifiedIso);
  CheckSqlite(sqlite3_step(stmt.get()), db.get(), "add transfer queue item");
  const long long id = static_cast<long long>(sqlite3_last_insert_rowid(db.get()));
  DebugLogLine(L"INFO", L"transfer-queue-add", L"id=" + IntToStr(id) + L" direction=" + safe.Direction + L" local=" + safe.LocalPath + L" remote=" + safe.RemotePath + L" source=" + safe.Source);
  return id;
}

bool TSessionStore::LoadTransferQueueItem(long long id, TStoredTransferQueueItem &item) {
  EnsureSchema();
  DbPtr db = OpenDatabase(FDatabasePath);
  StmtPtr stmt = Prepare(db.get(), "SELECT id,direction,url,local_path,remote_path,recursive,resume,preserve_times,conflict_policy,identity_file,host_key_policy,known_hosts_file,password_file,password_env,s3_region,s3_endpoint,speed_limit_kbps,verify_checksum,atomic_upload,atomic_upload_suffix,state,priority,sort_order,source,created_epoch,created_iso,modified_epoch,modified_iso FROM transfer_queue WHERE id=?;");
  BindInt64(stmt.get(), 1, id);
  const int rc = sqlite3_step(stmt.get());
  if (rc == SQLITE_DONE) return false;
  CheckSqlite(rc, db.get(), "load transfer queue item");
  item.Id = ColumnInt64(stmt.get(), 0);
  item.Direction = ColumnText(stmt.get(), 1);
  item.Url = ColumnText(stmt.get(), 2);
  item.LocalPath = ColumnText(stmt.get(), 3);
  item.RemotePath = ColumnText(stmt.get(), 4);
  item.Recursive = ColumnInt64(stmt.get(), 5) != 0;
  item.Resume = ColumnInt64(stmt.get(), 6) != 0;
  item.PreserveTimes = ColumnInt64(stmt.get(), 7) != 0;
  item.ConflictPolicy = ColumnText(stmt.get(), 8);
  item.IdentityFile = ColumnText(stmt.get(), 9);
  item.HostKeyPolicy = ColumnText(stmt.get(), 10);
  item.KnownHostsFile = ColumnText(stmt.get(), 11);
  item.RuntimePasswordFile = ColumnText(stmt.get(), 12);
  item.RuntimePasswordEnv = ColumnText(stmt.get(), 13);
  item.S3Region = ColumnText(stmt.get(), 14);
  item.S3Endpoint = ColumnText(stmt.get(), 15);
  item.SpeedLimitKbps = ColumnInt64(stmt.get(), 16);
  item.VerifyChecksum = ColumnInt64(stmt.get(), 17) != 0;
  item.AtomicUpload = ColumnInt64(stmt.get(), 18) != 0;
  item.AtomicUploadSuffix = ColumnText(stmt.get(), 19);
  item.State = ColumnText(stmt.get(), 20);
  item.Priority = ColumnInt64(stmt.get(), 21);
  item.SortOrder = ColumnInt64(stmt.get(), 22);
  item.Source = ColumnText(stmt.get(), 23);
  item.CreatedEpoch = ColumnInt64(stmt.get(), 24);
  item.CreatedIso = ColumnText(stmt.get(), 25);
  item.ModifiedEpoch = ColumnInt64(stmt.get(), 26);
  item.ModifiedIso = ColumnText(stmt.get(), 27);
  return true;
}

std::vector<TStoredTransferQueueItem> TSessionStore::ListTransferQueueItems() {
  EnsureSchema();
  DbPtr db = OpenDatabase(FDatabasePath);
  StmtPtr stmt = Prepare(db.get(), "SELECT id,direction,url,local_path,remote_path,recursive,resume,preserve_times,conflict_policy,identity_file,host_key_policy,known_hosts_file,password_file,password_env,s3_region,s3_endpoint,speed_limit_kbps,verify_checksum,atomic_upload,atomic_upload_suffix,state,priority,sort_order,source,created_epoch,created_iso,modified_epoch,modified_iso FROM transfer_queue ORDER BY priority DESC,sort_order ASC,id ASC;");
  std::vector<TStoredTransferQueueItem> items;
  while (true) {
    const int rc = sqlite3_step(stmt.get());
    if (rc == SQLITE_DONE) break;
    CheckSqlite(rc, db.get(), "list transfer queue items");
    TStoredTransferQueueItem item;
    item.Id = ColumnInt64(stmt.get(), 0);
    item.Direction = ColumnText(stmt.get(), 1);
    item.Url = ColumnText(stmt.get(), 2);
    item.LocalPath = ColumnText(stmt.get(), 3);
    item.RemotePath = ColumnText(stmt.get(), 4);
    item.Recursive = ColumnInt64(stmt.get(), 5) != 0;
    item.Resume = ColumnInt64(stmt.get(), 6) != 0;
    item.PreserveTimes = ColumnInt64(stmt.get(), 7) != 0;
    item.ConflictPolicy = ColumnText(stmt.get(), 8);
    item.IdentityFile = ColumnText(stmt.get(), 9);
    item.HostKeyPolicy = ColumnText(stmt.get(), 10);
    item.KnownHostsFile = ColumnText(stmt.get(), 11);
    item.RuntimePasswordFile = ColumnText(stmt.get(), 12);
    item.RuntimePasswordEnv = ColumnText(stmt.get(), 13);
    item.S3Region = ColumnText(stmt.get(), 14);
    item.S3Endpoint = ColumnText(stmt.get(), 15);
    item.SpeedLimitKbps = ColumnInt64(stmt.get(), 16);
    item.VerifyChecksum = ColumnInt64(stmt.get(), 17) != 0;
    item.AtomicUpload = ColumnInt64(stmt.get(), 18) != 0;
    item.AtomicUploadSuffix = ColumnText(stmt.get(), 19);
    item.State = ColumnText(stmt.get(), 20);
    item.Priority = ColumnInt64(stmt.get(), 21);
    item.SortOrder = ColumnInt64(stmt.get(), 22);
    item.Source = ColumnText(stmt.get(), 23);
    item.CreatedEpoch = ColumnInt64(stmt.get(), 24);
    item.CreatedIso = ColumnText(stmt.get(), 25);
    item.ModifiedEpoch = ColumnInt64(stmt.get(), 26);
    item.ModifiedIso = ColumnText(stmt.get(), 27);
    items.push_back(item);
  }
  return items;
}

bool TSessionStore::UpdateTransferQueueState(long long id, const UnicodeString &state) {
  EnsureSchema();
  DbPtr db = OpenDatabase(FDatabasePath);
  StmtPtr stmt = Prepare(db.get(), "UPDATE transfer_queue SET state=?,modified_epoch=?,modified_iso=? WHERE id=?;");
  BindText(stmt.get(), 1, state.Trim().IsEmpty() ? UnicodeString(L"queued") : state.Trim());
  BindInt64(stmt.get(), 2, CurrentEpoch());
  BindText(stmt.get(), 3, CurrentIsoTimestamp());
  BindInt64(stmt.get(), 4, id);
  CheckSqlite(sqlite3_step(stmt.get()), db.get(), "update transfer queue state");
  const bool changed = sqlite3_changes(db.get()) > 0;
  DebugLogLine(changed ? L"INFO" : L"WARN", L"transfer-queue-state", L"id=" + IntToStr(id) + L" state=" + state + L" changed=" + UnicodeString(changed ? L"Yes" : L"No"));
  return changed;
}

bool TSessionStore::UpdateTransferQueueItem(const TStoredTransferQueueItem &item) {
  if (item.Id <= 0) return false;
  TStoredTransferQueueItem safe = item;
  safe.Direction = safe.Direction.LowerCase().Trim();
  if (safe.Direction != L"upload" && safe.Direction != L"download") throw Exception(L"Transfer queue direction must be upload or download.");
  if (safe.Url.Trim().IsEmpty()) throw Exception(L"Transfer queue URL cannot be empty.");
  if (safe.LocalPath.Trim().IsEmpty() || safe.RemotePath.Trim().IsEmpty()) throw Exception(L"Transfer queue local and remote paths cannot be empty.");
  TSessionData parsed;
  if (parsed.ParseUrl(safe.Url, pufAllowStoredSiteWithProtocol)) {
    safe.Url = SanitizeSessionUrl(parsed);
  }
  if (safe.ConflictPolicy.Trim().IsEmpty()) safe.ConflictPolicy = L"overwrite";
  if (safe.State.Trim().IsEmpty()) safe.State = L"queued";
  if (safe.Source.Trim().IsEmpty()) safe.Source = L"queue-edit";
  safe.ModifiedEpoch = CurrentEpoch();
  safe.ModifiedIso = CurrentIsoTimestamp();
  EnsureSchema();
  DbPtr db = OpenDatabase(FDatabasePath);
  StmtPtr stmt = Prepare(db.get(), "UPDATE transfer_queue SET direction=?,url=?,local_path=?,remote_path=?,recursive=?,resume=?,preserve_times=?,conflict_policy=?,identity_file=?,host_key_policy=?,known_hosts_file=?,password_file=?,password_env=?,s3_region=?,s3_endpoint=?,speed_limit_kbps=?,verify_checksum=?,atomic_upload=?,atomic_upload_suffix=?,state=?,priority=?,sort_order=?,source=?,created_epoch=?,created_iso=?,modified_epoch=?,modified_iso=? WHERE id=?;");
  BindText(stmt.get(), 1, safe.Direction);
  BindText(stmt.get(), 2, safe.Url);
  BindText(stmt.get(), 3, safe.LocalPath);
  BindText(stmt.get(), 4, safe.RemotePath);
  BindInt64(stmt.get(), 5, safe.Recursive ? 1 : 0);
  BindInt64(stmt.get(), 6, safe.Resume ? 1 : 0);
  BindInt64(stmt.get(), 7, safe.PreserveTimes ? 1 : 0);
  BindText(stmt.get(), 8, safe.ConflictPolicy);
  BindText(stmt.get(), 9, safe.IdentityFile);
  BindText(stmt.get(), 10, safe.HostKeyPolicy);
  BindText(stmt.get(), 11, safe.KnownHostsFile);
  BindText(stmt.get(), 12, safe.RuntimePasswordFile);
  BindText(stmt.get(), 13, safe.RuntimePasswordEnv);
  BindText(stmt.get(), 14, safe.S3Region);
  BindText(stmt.get(), 15, safe.S3Endpoint);
  BindInt64(stmt.get(), 16, safe.SpeedLimitKbps);
  BindInt64(stmt.get(), 17, safe.VerifyChecksum ? 1 : 0);
  BindInt64(stmt.get(), 18, safe.AtomicUpload ? 1 : 0);
  BindText(stmt.get(), 19, safe.AtomicUploadSuffix);
  BindText(stmt.get(), 20, safe.State);
  BindInt64(stmt.get(), 21, safe.Priority);
  BindInt64(stmt.get(), 22, safe.SortOrder);
  BindText(stmt.get(), 23, safe.Source);
  BindInt64(stmt.get(), 24, safe.CreatedEpoch);
  BindText(stmt.get(), 25, safe.CreatedIso);
  BindInt64(stmt.get(), 26, safe.ModifiedEpoch);
  BindText(stmt.get(), 27, safe.ModifiedIso);
  BindInt64(stmt.get(), 28, safe.Id);
  CheckSqlite(sqlite3_step(stmt.get()), db.get(), "update transfer queue item");
  const bool changed = sqlite3_changes(db.get()) > 0;
  DebugLogLine(changed ? L"INFO" : L"WARN", L"transfer-queue-update", L"id=" + IntToStr(safe.Id) + L" direction=" + safe.Direction + L" state=" + safe.State + L" changed=" + UnicodeString(changed ? L"Yes" : L"No"));
  return changed;
}

bool TSessionStore::UpdateTransferQueueSortOrder(long long id, long long sortOrder) {
  if (id <= 0) return false;
  if (sortOrder <= 0) sortOrder = id;
  EnsureSchema();
  DbPtr db = OpenDatabase(FDatabasePath);
  StmtPtr stmt = Prepare(db.get(), "UPDATE transfer_queue SET sort_order=?,modified_epoch=?,modified_iso=? WHERE id=?;");
  BindInt64(stmt.get(), 1, sortOrder);
  BindInt64(stmt.get(), 2, CurrentEpoch());
  BindText(stmt.get(), 3, CurrentIsoTimestamp());
  BindInt64(stmt.get(), 4, id);
  CheckSqlite(sqlite3_step(stmt.get()), db.get(), "update transfer queue sort order");
  return sqlite3_changes(db.get()) > 0;
}

bool TSessionStore::DeleteTransferQueueItem(long long id) {
  EnsureSchema();
  DbPtr db = OpenDatabase(FDatabasePath);
  StmtPtr stmt = Prepare(db.get(), "DELETE FROM transfer_queue WHERE id=?;");
  BindInt64(stmt.get(), 1, id);
  CheckSqlite(sqlite3_step(stmt.get()), db.get(), "delete transfer queue item");
  const bool changed = sqlite3_changes(db.get()) > 0;
  DebugLogLine(changed ? L"INFO" : L"WARN", L"transfer-queue-delete", L"id=" + IntToStr(id) + L" changed=" + UnicodeString(changed ? L"Yes" : L"No"));
  return changed;
}

int TSessionStore::ClearTransferQueue(bool finishedOnly) {
  EnsureSchema();
  DbPtr db = OpenDatabase(FDatabasePath);
  const char *sql = finishedOnly
    ? "DELETE FROM transfer_queue WHERE lower(state) IN ('done','failed','skipped','skipped-existing-transfer','cancelled');"
    : "DELETE FROM transfer_queue;";
  Exec(db.get(), sql);
  const int removed = sqlite3_changes(db.get());
  DebugLogLine(L"INFO", L"transfer-queue-clear", L"finishedOnly=" + UnicodeString(finishedOnly ? L"Yes" : L"No") + L" removed=" + IntToStr(removed));
  return removed;
}

void TSessionStore::LogEvent(const UnicodeString &level, const UnicodeString &message, const UnicodeString &context) {
  EnsureSchema();
  DbPtr db = OpenDatabase(FDatabasePath);
  StmtPtr stmt = Prepare(db.get(), "INSERT INTO event_logs(created_epoch,created_iso,level,message,context) VALUES(?,?,?,?,?);");
  BindInt64(stmt.get(), 1, CurrentEpoch());
  BindText(stmt.get(), 2, CurrentIsoTimestamp());
  BindText(stmt.get(), 3, level);
  BindText(stmt.get(), 4, message);
  BindText(stmt.get(), 5, context);
  CheckSqlite(sqlite3_step(stmt.get()), db.get(), "log event");
  DebugLogLine(level, message, context);
}

std::vector<UnicodeString> TSessionStore::RecentLogLines(int limit) {
  EnsureSchema();
  DbPtr db = OpenDatabase(FDatabasePath);
  StmtPtr stmt = Prepare(db.get(), "SELECT created_iso,level,message,context FROM event_logs ORDER BY id DESC LIMIT ?;");
  BindInt64(stmt.get(), 1, limit <= 0 ? 25 : limit);
  std::vector<UnicodeString> lines;
  while (true) {
    const int rc = sqlite3_step(stmt.get());
    if (rc == SQLITE_DONE) break;
    CheckSqlite(rc, db.get(), "recent logs");
    UnicodeString line = ColumnText(stmt.get(), 0) + L"|" + ColumnText(stmt.get(), 1) + L"|" + ColumnText(stmt.get(), 2);
    const UnicodeString context = ColumnText(stmt.get(), 3);
    if (!context.IsEmpty()) line += L"|" + context;
    lines.push_back(line);
  }
  std::reverse(lines.begin(), lines.end());
  return lines;
}

} // namespace linscp
