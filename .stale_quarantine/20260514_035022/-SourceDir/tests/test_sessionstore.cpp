#include "linscp/SessionStore.h"
#include "linscp/Security.h"
#include "linscp/WinSCP.h"

#include <cassert>
#include <filesystem>
#include <fstream>
#include <iterator>
#include <cstdlib>

using namespace linscp;

int main() {
  const std::filesystem::path db = std::filesystem::temp_directory_path() / "linscp-sessionstore-test.sqlite3";
  const std::filesystem::path cfg = std::filesystem::temp_directory_path() / "linscp-sessionstore-test.ini";
  std::filesystem::remove(db);
  std::filesystem::remove(cfg);
  setenv("LINSCP_CONFIG_PATH", cfg.string().c_str(), 1);
  const std::filesystem::path syscfg = std::filesystem::temp_directory_path() / "linscp-system-config-test.ini";
  const std::filesystem::path sysdb = std::filesystem::temp_directory_path() / "linscp-system-config-test.sqlite3";
  {
    std::ofstream out(syscfg);
    out << "[LinSCP]\n";
    out << "SessionDatabase=" << sysdb.string() << "\n";
  }
  setenv("LINSCP_SYSTEM_CONFIG_PATH", syscfg.string().c_str(), 1);
  assert(TSessionStore::DefaultSystemConfigPath() == syscfg);
  assert(TSessionStore::DefaultDatabasePath() == sysdb);
  unsetenv("LINSCP_SYSTEM_CONFIG_PATH");
  std::filesystem::remove(syscfg);
  std::filesystem::remove(sysdb);

  TSessionStore store(db);
  store.EnsureSchema();
  TSessionData session;
  assert(session.ParseUrl(L"sftp://alice@example.com/var/www", pufAllowStoredSiteWithProtocol));
  session.PrivateKeyFile = L"/home/alice/.ssh/id_ed25519";
  store.SaveSession(L"Prod", session, L"test");
  TStoredSession loaded;
  assert(store.LoadSession(L"Prod", loaded));
  assert(loaded.Name == L"Prod");
  assert(loaded.Protocol == L"sftp");
  assert(loaded.HostName == L"example.com");
  assert(loaded.UserName == L"alice");
  assert(loaded.RemoteDirectory == L"/var/www");
  assert(loaded.IdentityFile == L"/home/alice/.ssh/id_ed25519");
  assert(loaded.PasswordHash.IsEmpty());
  assert(store.ListSessions().size() == 1);

  TSessionData passwordSession;
  assert(passwordSession.ParseUrl(L"sftp://bob:secret-pass@example.com/private", pufAllowStoredSiteWithProtocol));
  store.SaveSession(L"PasswordIni", passwordSession, L"test");
  assert(store.LoadSession(L"PasswordIni", loaded));
  assert(loaded.Url == L"sftp://bob@example.com/private");
  assert(loaded.Url.Pos(L"secret-pass") == 0);
  assert(loaded.PasswordHash.Pos(L"$argon2id$") == 1);

  store.ExportSessionsToConfig(cfg);
  std::ifstream in(cfg);
  std::string exported((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>());
  assert(exported.find("secret-pass") == std::string::npos);

  {
    std::ofstream out(cfg);
    out << "[Session:PasswordIni]\n";
    out << "Url=sftp://bob:ini-secret@example.com/private\n";
  }
  store.ExportSessionsToConfig(cfg);
  std::ifstream in2a(cfg);
  std::string notPreserved((std::istreambuf_iterator<char>(in2a)), std::istreambuf_iterator<char>());
  assert(notPreserved.find("ini-secret") == std::string::npos);
  store.SaveSetting(L"security.save_plaintext_passwords", L"1", L"test", 150);
  {
    std::ofstream out(cfg);
    out << "[Session:PasswordIni]\n";
    out << "Url=sftp://bob:ini-secret@example.com/private\n";
  }
  store.ExportSessionsToConfig(cfg);
  std::ifstream in2(cfg);
  std::string preserved((std::istreambuf_iterator<char>(in2)), std::istreambuf_iterator<char>());
  assert(preserved.find("ini-secret") != std::string::npos);
  assert(preserved.find("PasswordStorage=ini-plaintext-preserved-db-argon2id-hash") != std::string::npos);
  UnicodeString runtimeUrl = store.ResolveRuntimeSessionUrl(L"PasswordIni", loaded.Url);
  assert(runtimeUrl.Pos(L"ini-secret") > 0);

  assert(store.RenameSession(L"Prod", L"Sites/Prod"));
  assert(!store.LoadSession(L"Prod", loaded));
  assert(store.LoadSession(L"Sites/Prod", loaded));
  store.ExportSessionsToConfig(cfg);
  std::ifstream in3(cfg);
  std::string renamedExport((std::istreambuf_iterator<char>(in3)), std::istreambuf_iterator<char>());
  assert(renamedExport.find("[Session:Prod]") == std::string::npos);
  assert(renamedExport.find("[Session:Sites/Prod]") != std::string::npos);

  store.SaveSetting(L"ui.theme", L"system", L"test", 100);
  TStoredSetting setting;
  assert(store.LoadSetting(L"ui.theme", setting));
  assert(setting.Key == L"ui.theme");
  assert(setting.Value == L"system");
  assert(setting.ModifiedEpoch == 100);
  assert(setting.CreatedEpoch == 100);
  assert(!setting.CreatedIso.IsEmpty());
  assert(!store.ListSettings().empty());
  store.ExportSessionsToConfig(cfg);
  std::ifstream inSettings(cfg);
  std::string settingsExport((std::istreambuf_iterator<char>(inSettings)), std::istreambuf_iterator<char>());
  assert(settingsExport.find("[Settings]") != std::string::npos);
  assert(settingsExport.find("ui.theme=system") != std::string::npos);
  assert(settingsExport.find("[SettingsCreated]") != std::string::npos);
  {
    std::ofstream out(cfg);
    out << "[Settings]\n";
    out << "ui.theme=dark\n";
    out << "[SettingsCreated]\n";
    out << "ui.theme=190\n";
    out << "[SettingsModified]\n";
    out << "ui.theme=200\n";
  }
  for (const UnicodeString &ignored : store.SyncWithConfigFiles()) { (void)ignored; }
  assert(store.LoadSetting(L"ui.theme", setting));
  assert(setting.Value == L"dark");
  assert(setting.ModifiedEpoch == 200);
  assert(store.DeleteSetting(L"ui.theme"));

  const std::filesystem::path importCfg = std::filesystem::temp_directory_path() / "linscp-import-sites-test.ini";
  {
    std::ofstream out(importCfg);
    out << "[Sessions\\ImportedProd]\n";
    out << "Protocol=0\n";
    out << "HostName=import.example.com\n";
    out << "UserName=deployer\n";
    out << "PortNumber=2222\n";
    out << "RemoteDirectory=/srv/www\n";
    out << "PublicKeyFile=/home/deployer/.ssh/id_ed25519\n";
    out << "ModifiedEpoch=400\n";
  }
  std::vector<UnicodeString> importReport = store.ImportConfigFile(importCfg, false);
  bool sawImportedCount = false;
  for (const UnicodeString &line : importReport) sawImportedCount = sawImportedCount || line == L"site-imported=1";
  assert(sawImportedCount);
  assert(store.LoadSession(L"ImportedProd", loaded));
  assert(loaded.Url == L"sftp://deployer@import.example.com:2222/srv/www");
  assert(loaded.IdentityFile == L"/home/deployer/.ssh/id_ed25519");
  assert(loaded.ModifiedEpoch == 400);
  std::filesystem::remove(importCfg);

  const RawByteString encryptedWinSCP = EncryptPassword(L"winscp-secret", L"alicewinscp.example.com");
  assert(TWinSCP::DecryptSavedPassword(UTF8ToString(encryptedWinSCP), L"winscp.example.com", L"alice") == L"winscp-secret");
  const std::filesystem::path winscpReg = std::filesystem::temp_directory_path() / "linscp-winscp-import-test.reg";
  {
    std::ofstream out(winscpReg);
    out << "Windows Registry Editor Version 5.00\n\n";
    out << "[HKEY_CURRENT_USER\\SOFTWARE\\Martin Prikryl\\WinSCP 2\\Sessions\\Imported%20WinSCP]\n";
    out << "\"HostName\"=\"winscp.example.com\"\n";
    out << "\"UserName\"=\"alice\"\n";
    out << "\"FSProtocol\"=dword:00000002\n";
    out << "\"PortNumber\"=dword:00000016\n";
    out << "\"RemoteDirectory\"=\"/home/alice\"\n";
    out << "\"Password\"=\"" << encryptedWinSCP.str() << "\"\n";
  }
  TWinSCPImportReport winscpPreview = TWinSCP::ImportSessionsFromRegExport(store, winscpReg, false, true);
  assert(winscpPreview.CandidateCount == 1);
  assert(winscpPreview.PasswordCandidateCount == 1);
  assert(winscpPreview.ImportedCount == 0);
  TWinSCPImportReport winscpImport = TWinSCP::ImportSessionsFromRegExport(store, winscpReg, false, false);
  assert(winscpImport.ImportedCount == 1);
  assert(store.LoadSession(L"Imported WinSCP", loaded));
  assert(loaded.HostName == L"winscp.example.com");
  assert(loaded.UserName == L"alice");
  assert(loaded.RemoteDirectory == L"/home/alice");
  assert(loaded.PlainPassword.IsEmpty());
  TWinSCPImportReport winscpPasswordImport = TWinSCP::ImportSessionsFromRegExport(store, winscpReg, true, false);
  assert(winscpPasswordImport.SkippedExistingCount == 1);
  assert(winscpPasswordImport.PasswordImportedCount == 1);
  assert(store.LoadSession(L"Imported WinSCP", loaded));
  assert(loaded.PlainPassword == L"winscp-secret");
  std::filesystem::remove(winscpReg);


  TStoredBookmark bookmark;
  bookmark.Name = L"ProjectRoot";
  bookmark.LocalDirectory = L"/home/alice/project";
  bookmark.RemoteDirectory = L"/var/www/project";
  bookmark.Node = L"Sites";
  bookmark.Shortcut = 501;
  bookmark.Source = L"test";
  bookmark.ModifiedEpoch = 300;
  bookmark.ModifiedIso = TSessionStore::CurrentIsoTimestamp();
  store.SaveBookmark(bookmark);
  TStoredBookmark loadedBookmark;
  assert(store.LoadBookmark(L"ProjectRoot", loadedBookmark));
  assert(loadedBookmark.LocalDirectory == L"/home/alice/project");
  assert(loadedBookmark.RemoteDirectory == L"/var/www/project");
  assert(loadedBookmark.Node == L"Sites");
  assert(loadedBookmark.Shortcut == 501);
  assert(!store.ListBookmarks().empty());
  store.ExportSessionsToConfig(cfg);
  std::ifstream inBookmarks(cfg);
  std::string bookmarksExport((std::istreambuf_iterator<char>(inBookmarks)), std::istreambuf_iterator<char>());
  assert(bookmarksExport.find("[Bookmark:ProjectRoot]") != std::string::npos);
  assert(bookmarksExport.find("RemoteDirectory=/var/www/project") != std::string::npos);
  assert(store.DeleteBookmark(L"ProjectRoot"));


  TStoredTransferQueueItem queued;
  queued.Direction = L"upload";
  queued.Url = L"sftp://queue-secret:secret@example.com/tmp";
  queued.LocalPath = L"config.ini";
  queued.RemotePath = L"config.ini";
  queued.Recursive = true;
  queued.Resume = true;
  queued.PreserveTimes = true;
  queued.VerifyChecksum = true;
  queued.ConflictPolicy = L"skip-existing";
  queued.State = L"queued";
  queued.Source = L"test";
  const long long queuedId = store.AddTransferQueueItem(queued);
  assert(queuedId > 0);
  TStoredTransferQueueItem loadedQueue;
  assert(store.LoadTransferQueueItem(queuedId, loadedQueue));
  assert(loadedQueue.Url == L"sftp://queue-secret@example.com/tmp");
  assert(loadedQueue.Url.Pos(L"secret") > 0);
  assert(loadedQueue.Url.Pos(L":secret@") == 0);
  assert(loadedQueue.Recursive);
  assert(loadedQueue.Resume);
  assert(loadedQueue.PreserveTimes);
  assert(loadedQueue.VerifyChecksum);
  assert(loadedQueue.ConflictPolicy == L"skip-existing");
  assert(!store.ListTransferQueueItems().empty());
  assert(store.UpdateTransferQueueState(queuedId, L"paused"));
  assert(store.LoadTransferQueueItem(queuedId, loadedQueue));
  assert(loadedQueue.State == L"paused");
  assert(store.UpdateTransferQueueState(queuedId, L"queued"));
  assert(store.LoadTransferQueueItem(queuedId, loadedQueue));
  assert(loadedQueue.State == L"queued");
  assert(store.UpdateTransferQueueState(queuedId, L"done"));
  assert(store.LoadTransferQueueItem(queuedId, loadedQueue));
  assert(loadedQueue.State == L"done");
  assert(store.ClearTransferQueue(true) >= 1);
  assert(!store.LoadTransferQueueItem(queuedId, loadedQueue));

  store.LogEvent(L"INFO", L"sessionstore smoke", L"test");
  assert(!store.RecentLogLines(5).empty());
  assert(store.DeleteSession(L"Sites/Prod"));
  assert(store.DeleteSession(L"PasswordIni"));
  store.ExportSessionsToConfig(cfg);
  std::ifstream in4(cfg);
  std::string deletedExport((std::istreambuf_iterator<char>(in4)), std::istreambuf_iterator<char>());
  assert(deletedExport.find("[Session:Sites/Prod]") == std::string::npos);
  assert(deletedExport.find("[Session:PasswordIni]") == std::string::npos);
  assert(!store.LoadSession(L"Prod", loaded));
  std::filesystem::remove(db);
  std::filesystem::remove(cfg);
  unsetenv("LINSCP_CONFIG_PATH");
  unsetenv("LINSCP_DB_PATH");
  unsetenv("LINSCP_SYSTEM_DB_PATH");
  return 0;
}
