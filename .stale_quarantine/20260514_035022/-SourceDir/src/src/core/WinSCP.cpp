// LinSCP - Linux-native WinSCP-style file transfer client
#include "linscp/WinSCP.h"

#include "linscp/DebugLog.h"
#include "linscp/Security.h"

#include <algorithm>
#include <cctype>
#include <cstdlib>
#include <sstream>
#include <set>

namespace linscp {
namespace {

std::filesystem::path EnvPath(const char *name) {
  const char *value = std::getenv(name);
  if (value == nullptr || *value == '\0') {
    DebugLogLine(L"TRACE", L"winscp-env", UTF8ToString(ByteString(name == nullptr ? "(null)" : name)) + L"=(empty)");
    return std::filesystem::path();
  }
  DebugLogLine(L"TRACE", L"winscp-env", UTF8ToString(ByteString(name)) + L"=" + UTF8ToString(ByteString(value)));
  return std::filesystem::path(value);
}

std::vector<std::filesystem::path> SplitPathList(const char *value) {
  std::vector<std::filesystem::path> paths;
  if (value == nullptr) return paths;
  std::string text(value);
  const char separator = ':';
  size_t start = 0;
  while (start <= text.size()) {
    const size_t pos = text.find(separator, start);
    const std::string token = text.substr(start, pos == std::string::npos ? std::string::npos : pos - start);
    if (!token.empty()) paths.emplace_back(token);
    if (pos == std::string::npos) break;
    start = pos + 1;
  }
  return paths;
}

bool FileExistsExecutable(const std::filesystem::path &path) {
  std::error_code ec;
  return !path.empty() && std::filesystem::exists(path, ec) && !std::filesystem::is_directory(path, ec);
}

void AddIfUnique(std::vector<std::filesystem::path> &paths, const std::filesystem::path &path) {
  if (path.empty()) return;
  for (const auto &existing : paths) {
    if (existing == path) return;
  }
  paths.push_back(path);
}

void AddMatchingFiles(std::vector<std::filesystem::path> &paths, const std::filesystem::path &dir, const std::string &mustContain, const std::string &extension) {
  std::error_code ec;
  DebugLogLine(L"TRACE", L"winscp-registry-export-scan-dir", UTF8ToString(ByteString(dir.generic_string())));
  if (dir.empty() || !std::filesystem::exists(dir, ec) || !std::filesystem::is_directory(dir, ec)) {
    DebugLogLine(L"TRACE", L"winscp-registry-export-scan-dir-skip", UTF8ToString(ByteString(dir.generic_string())) + L" exists=" + UnicodeString(!ec ? L"No" : L"error"));
    return;
  }
  for (const auto &entry : std::filesystem::directory_iterator(dir, ec)) {
    if (ec) break;
    if (!entry.is_regular_file(ec)) continue;
    const std::filesystem::path path = entry.path();
    std::string lower = path.filename().generic_string();
    std::transform(lower.begin(), lower.end(), lower.begin(), [](unsigned char ch) { return static_cast<char>(std::tolower(ch)); });
    DebugLogLine(L"TRACE", L"winscp-registry-export-scan-file", UTF8ToString(ByteString(path.generic_string())));
    if (lower.find(mustContain) != std::string::npos && path.extension() == extension) {
      DebugLogLine(L"INFO", L"winscp-registry-export-scan-match", UTF8ToString(ByteString(path.generic_string())));
      AddIfUnique(paths, path);
    }
  }
}

[[maybe_unused]] UnicodeString NativeRegValue(const TRegistry &registry, const UnicodeString &path, const UnicodeString &name, const UnicodeString &fallback = UnicodeString()) {
  UnicodeString value;
  const bool ok = registry.GetKey(path, name, value);
  DebugLogLine(ok ? L"TRACE" : L"WARN", ok ? L"winscp-native-registry-value" : L"winscp-native-registry-value-missing", path + L"::" + name + L" value=" + (name.LowerCase().Pos(L"password") > 0 ? UnicodeString(L"<secret-or-present>") : value));
  return ok ? value : fallback;
}

UnicodeString PercentDecode(UnicodeString text) {
  std::wstring out;
  for (int index = 1; index <= text.Length(); ++index) {
    wchar_t ch = text[index];
    if (ch == L'%' && index + 2 <= text.Length()) {
      const int high = HexValue(static_cast<char>(text[index + 1]));
      const int low = HexValue(static_cast<char>(text[index + 2]));
      if (high >= 0 && low >= 0) {
        out.push_back(static_cast<wchar_t>((high << 4) | low));
        index += 2;
        continue;
      }
    }
    out.push_back(ch);
  }
  return UnicodeString(out);
}

std::string UrlEncodeComponent(const UnicodeString &value) {
  const std::string bytes = ByteString(value).str();
  static const char *digits = "0123456789ABCDEF";
  std::string out;
  for (unsigned char ch : bytes) {
    const bool safe = (ch >= 'A' && ch <= 'Z') || (ch >= 'a' && ch <= 'z') || (ch >= '0' && ch <= '9') || ch == '-' || ch == '_' || ch == '.' || ch == '~';
    if (safe) out.push_back(static_cast<char>(ch));
    else {
      out.push_back('%');
      out.push_back(digits[(ch >> 4) & 0x0F]);
      out.push_back(digits[ch & 0x0F]);
    }
  }
  return out;
}

UnicodeString MakeProtocol(int fsProtocol) {
  switch (fsProtocol) {
    case 0: return L"scp";
    case 5: return L"ftp";
    case 6: return L"dav";
    case 7: return L"s3";
    case 1:
    case 2:
    default: return L"sftp";
  }
}

int DefaultPortForProtocol(const UnicodeString &protocol) {
  if (protocol == L"ftp") return 21;
  if (protocol == L"dav") return 80;
  if (protocol == L"s3") return 443;
  return 22;
}

bool TruthyRegValue(const UnicodeString &value) {
  const UnicodeString v = value.Trim().LowerCase();
  return v == L"1" || v == L"true" || v == L"yes" || v == L"on";
}

UnicodeString ReadRegValue(const TRegistry::SectionMap &sections, const UnicodeString &path, const UnicodeString &name, const UnicodeString &fallback = UnicodeString()) {
  UnicodeString value;
  const bool ok = TRegistry::GetExportValue(sections, path, name, value);
  DebugLogLine(ok ? L"TRACE" : L"WARN", ok ? L"winscp-export-registry-value" : L"winscp-export-registry-value-missing", path + L"::" + name + L" value=" + (name.LowerCase().Pos(L"password") > 0 ? UnicodeString(L"<secret-or-present>") : value));
  return ok ? value : fallback;
}

TWinSCPSession SessionFromRegistryValues(const UnicodeString &rawName, const UnicodeString &host, const UnicodeString &user, const UnicodeString &remoteDirectory, const UnicodeString &identityFile, const UnicodeString &encryptedPassword, const UnicodeString &fsProtocol, const UnicodeString &portNumber, const UnicodeString &isWorkspace, bool decryptPasswords) {
  TWinSCPSession session;
  session.Name = PercentDecode(rawName);
  session.HostName = host;
  session.UserName = user;
  session.RemoteDirectory = remoteDirectory.IsEmpty() ? UnicodeString(L"/") : remoteDirectory;
  session.IdentityFile = identityFile;
  session.EncryptedPassword = encryptedPassword;
  session.HasPassword = !session.EncryptedPassword.IsEmpty();
  session.FSProtocol = StrToIntDef(fsProtocol.IsEmpty() ? UnicodeString(L"2") : fsProtocol, 2);
  session.Protocol = MakeProtocol(session.FSProtocol);
  session.PortNumber = StrToIntDef(portNumber.IsEmpty() ? IntToStr(DefaultPortForProtocol(session.Protocol)) : portNumber, DefaultPortForProtocol(session.Protocol));
  session.IsWorkspace = TruthyRegValue(isWorkspace);
  if (decryptPasswords && session.HasPassword) {
    DebugLogLine(L"INFO", L"winscp-session-password-decrypt-start", L"name=" + session.Name + L" host=" + session.HostName + L" user=" + session.UserName);
    session.PlainPassword = TWinSCP::DecryptSavedPassword(session.EncryptedPassword, session.HostName, session.UserName);
    session.PasswordDecrypted = !session.PlainPassword.IsEmpty();
    DebugLogLine(session.PasswordDecrypted ? L"INFO" : L"WARN", session.PasswordDecrypted ? L"winscp-session-password-decrypt-ok" : L"winscp-session-password-decrypt-failed", L"name=" + session.Name + L" host=" + session.HostName);
  }
  DebugLogLine(L"INFO", L"winscp-session-from-registry-values", L"name=" + session.Name + L" host=" + session.HostName + L" user=" + session.UserName + L" remote=" + session.RemoteDirectory + L" protocol=" + session.Protocol + L" port=" + IntToStr(session.PortNumber) + L" workspace=" + UnicodeString(session.IsWorkspace ? L"Yes" : L"No") + L" has-password=" + UnicodeString(session.HasPassword ? L"Yes" : L"No"));
  return session;
}

std::vector<unsigned char> HexToByteVector(UnicodeString hex) {
  std::vector<unsigned char> bytes;
  std::wstring clean;
  for (wchar_t ch : hex.str()) {
    if ((ch >= L'0' && ch <= L'9') || (ch >= L'a' && ch <= L'f') || (ch >= L'A' && ch <= L'F')) clean.push_back(ch);
  }
  for (size_t index = 0; index + 1 < clean.size(); index += 2) {
    const int high = HexValue(static_cast<char>(clean[index]));
    const int low = HexValue(static_cast<char>(clean[index + 1]));
    if (high >= 0 && low >= 0) bytes.push_back(static_cast<unsigned char>((high << 4) | low));
  }
  return bytes;
}

UnicodeString PythonCompatibleDecryptFallback(const UnicodeString &hexPassword, const UnicodeString &hostName, const UnicodeString &userName) {
  const std::vector<unsigned char> bytes = HexToByteVector(hexPassword);
  if (bytes.empty()) return UnicodeString();
  auto decrypt = [](unsigned char b) -> unsigned char { return static_cast<unsigned char>(~(b ^ 0xA3U)); };
  size_t start = 0;
  if (decrypt(bytes[0]) == 0xFFU) start = 1;
  const size_t lengthIndex = start + 1 < bytes.size() ? start + 1 : start;
  const int length = lengthIndex < bytes.size() ? static_cast<int>(decrypt(bytes[lengthIndex])) : 0;
  const int offset = start + 2 < bytes.size() ? static_cast<int>(decrypt(bytes[start + 2])) : 0;
  size_t dataStart = start + 3 + static_cast<size_t>(std::max(offset, 0));
  std::string out;
  for (size_t index = dataStart; index < bytes.size() && static_cast<int>(out.size()) < length; ++index) out.push_back(static_cast<char>(decrypt(bytes[index])));
  UnicodeString result = UTF8ToString(ByteString(out));
  UnicodeString prefix = (userName + hostName).LowerCase();
  UnicodeString lower = result.LowerCase();
  if (!prefix.IsEmpty() && lower.Pos(prefix) == 1) result.Delete(1, prefix.Length());
  return result;
}

} // namespace

std::vector<std::filesystem::path> TWinSCP::DiscoverExecutableCandidates() {
  std::vector<std::filesystem::path> candidates;
  const std::filesystem::path explicitPath = EnvPath("LINSCP_WINSCP_PATH");
  if (!explicitPath.empty()) candidates.push_back(explicitPath);
  for (const auto &dir : SplitPathList(std::getenv("PATH"))) {
    candidates.push_back(dir / "WinSCP.exe");
    candidates.push_back(dir / "winscp.exe");
    candidates.push_back(dir / "winscp");
  }
  const std::filesystem::path home = EnvPath("HOME");
  if (!home.empty()) {
    candidates.push_back(home / ".wine" / "drive_c" / "Program Files" / "WinSCP" / "WinSCP.exe");
    candidates.push_back(home / ".wine" / "drive_c" / "Program Files (x86)" / "WinSCP" / "WinSCP.exe");
  }
  candidates.push_back("/mnt/c/Program Files/WinSCP/WinSCP.exe");
  candidates.push_back("/mnt/c/Program Files (x86)/WinSCP/WinSCP.exe");
  candidates.push_back("/usr/bin/winscp");
  candidates.push_back("/usr/local/bin/winscp");
  return candidates;
}

std::vector<std::filesystem::path> TWinSCP::DiscoverRegistryExportCandidates() {
  std::vector<std::filesystem::path> candidates;
  const std::filesystem::path explicitPath = EnvPath("LINSCP_WINSCP_REG_EXPORT");
  if (!explicitPath.empty()) AddIfUnique(candidates, explicitPath);
  AddIfUnique(candidates, "winscp.reg");
  AddIfUnique(candidates, "WinSCP.reg");
  AddIfUnique(candidates, "winscp-sessions.reg");
  AddIfUnique(candidates, "winscp_sessions.reg");
  AddMatchingFiles(candidates, std::filesystem::current_path(), "winscp", ".reg");
  const std::filesystem::path home = EnvPath("HOME");
  if (!home.empty()) {
    AddIfUnique(candidates, home / "winscp.reg");
    AddIfUnique(candidates, home / "Downloads" / "winscp.reg");
    AddIfUnique(candidates, home / "Desktop" / "winscp.reg");
    AddMatchingFiles(candidates, home, "winscp", ".reg");
    AddMatchingFiles(candidates, home / "Downloads", "winscp", ".reg");
    AddMatchingFiles(candidates, home / "Desktop", "winscp", ".reg");
    AddMatchingFiles(candidates, home / "Documents", "winscp", ".reg");
    AddIfUnique(candidates, home / ".wine" / "user.reg");
    AddIfUnique(candidates, home / ".wine" / "system.reg");
  }
  // WSL/dual-boot convenience: users often keep exported .reg files on the
  // mounted Windows profile instead of inside the extracted LinSCP folder.
  const std::filesystem::path mntC("/mnt/c/Users");
  std::error_code ec;
  if (std::filesystem::exists(mntC, ec) && std::filesystem::is_directory(mntC, ec)) {
    for (const auto &userDir : std::filesystem::directory_iterator(mntC, ec)) {
      if (ec) break;
      if (!userDir.is_directory(ec)) continue;
      AddMatchingFiles(candidates, userDir.path() / "Downloads", "winscp", ".reg");
      AddMatchingFiles(candidates, userDir.path() / "Desktop", "winscp", ".reg");
      AddMatchingFiles(candidates, userDir.path() / "Documents", "winscp", ".reg");
    }
  }
  DebugLogLine(L"INFO", L"winscp-registry-export-candidates", L"count=" + IntToStr(static_cast<int>(candidates.size())));
  return candidates;
}

bool TWinSCP::Discover() {
  FPath.clear();
  FRegistryExportPath.clear();
  DebugLogLine(L"INFO", L"winscp-discover-start");
  const auto executableCandidates = DiscoverExecutableCandidates();
  DebugLogLine(L"INFO", L"winscp-executable-search", L"candidate-count=" + IntToStr(static_cast<int>(executableCandidates.size())));
  for (const auto &candidate : executableCandidates) {
    const bool exists = FileExistsExecutable(candidate);
    DebugLogLine(L"TRACE", L"winscp-executable-candidate", UTF8ToString(ByteString(candidate.generic_string())) + L" exists=" + UnicodeString(exists ? L"Yes" : L"No"));
    if (exists) { FPath = candidate; DebugLogLine(L"INFO", L"winscp-executable-found", UTF8ToString(ByteString(candidate.generic_string()))); break; }
  }
#ifdef _WIN32
  if (FPath.empty()) {
    TRegistry registry;
    UnicodeString value;
    if (registry.GetKey(L"HKEY_CLASSES_ROOT\\dav\\DefaultIcon", L"@", value)) {
      std::wstring raw = value.str();
      const size_t firstQuote = raw.find(L'"');
      const size_t secondQuote = firstQuote == std::wstring::npos ? std::wstring::npos : raw.find(L'"', firstQuote + 1);
      if (firstQuote != std::wstring::npos && secondQuote != std::wstring::npos && secondQuote > firstQuote + 1) FPath = std::filesystem::path(raw.substr(firstQuote + 1, secondQuote - firstQuote - 1));
    }
  }
#endif
  for (const auto &candidate : DiscoverRegistryExportCandidates()) {
    std::error_code ec;
    const bool exists = !candidate.empty() && std::filesystem::exists(candidate, ec) && !ec;
    DebugLogLine(L"TRACE", L"winscp-registry-export-candidate", UTF8ToString(ByteString(candidate.generic_string())) + L" exists=" + UnicodeString(exists ? L"Yes" : L"No"));
    if (exists) { FRegistryExportPath = candidate; DebugLogLine(L"INFO", L"winscp-registry-export-found", UTF8ToString(ByteString(candidate.generic_string()))); break; }
  }
  DebugLogLine(L"INFO", L"winscp-discover-done", L"path=" + (FPath.empty() ? UnicodeString(L"(none)") : UTF8ToString(ByteString(FPath.generic_string()))) + L" registry-export=" + (FRegistryExportPath.empty() ? UnicodeString(L"(none)") : UTF8ToString(ByteString(FRegistryExportPath.generic_string()))));
  return !FPath.empty() || !FRegistryExportPath.empty();
}

UnicodeString TWinSCP::DecryptSavedPassword(const UnicodeString &hexPassword, const UnicodeString &hostName, const UnicodeString &userName) {
  if (hexPassword.Trim().IsEmpty()) return UnicodeString();
  const RawByteString encrypted(ByteString(hexPassword.Trim()).str());
  const UnicodeString key = userName + hostName;
  UnicodeString password = DecryptPassword(encrypted, key);
  if (!password.IsEmpty()) return password;
  return PythonCompatibleDecryptFallback(hexPassword, hostName, userName);
}

std::vector<TWinSCPSession> TWinSCP::SessionsFromRegExport(const std::filesystem::path &path, bool decryptPasswords) {
  const TRegistry::SectionMap sections = TRegistry::LoadRegExport(path);
  const std::vector<UnicodeString> bases = {
    L"HKEY_CURRENT_USER\\SOFTWARE\\Martin Prikryl\\WinSCP 2\\Sessions",
    L"HKEY_CURRENT_USER\\Software\\Martin Prikryl\\WinSCP 2\\Sessions",
    L"SOFTWARE\\Martin Prikryl\\WinSCP 2\\Sessions",
    L"Software\\Martin Prikryl\\WinSCP 2\\Sessions"
  };
  std::vector<TWinSCPSession> sessions;
  std::set<UnicodeString> seenNames;
  for (const UnicodeString &base : bases) {
    const std::vector<UnicodeString> subKeys = TRegistry::SubKeys(sections, base);
    DebugLogLine(L"INFO", L"winscp-registry-export-session-scan", base + L" count=" + IntToStr(static_cast<int>(subKeys.size())));
    for (const UnicodeString &rawName : subKeys) {
      const UnicodeString sectionPath = base + L"\\" + rawName;
      DebugLogLine(L"INFO", L"winscp-registry-export-session-key", sectionPath);
      DebugLogLine(L"TRACE", L"winscp-registry-session-section", sectionPath);
      const UnicodeString identity = ReadRegValue(sections, sectionPath, L"PublicKeyFile", ReadRegValue(sections, sectionPath, L"PrivateKeyFile"));
      TWinSCPSession session = SessionFromRegistryValues(
        rawName,
        ReadRegValue(sections, sectionPath, L"HostName"),
        ReadRegValue(sections, sectionPath, L"UserName"),
        ReadRegValue(sections, sectionPath, L"RemoteDirectory", L"/"),
        identity,
        ReadRegValue(sections, sectionPath, L"Password"),
        ReadRegValue(sections, sectionPath, L"FSProtocol", L"2"),
        ReadRegValue(sections, sectionPath, L"PortNumber", UnicodeString()),
        ReadRegValue(sections, sectionPath, L"IsWorkspace"),
        decryptPasswords);
      if (session.HostName.Trim().IsEmpty()) { DebugLogLine(L"WARN", L"winscp-registry-export-session-skip", L"name=" + session.Name + L" reason=missing-host section=" + sectionPath); continue; }
      if (session.Name == L"Default Settings") { DebugLogLine(L"INFO", L"winscp-registry-export-session-skip", L"name=" + session.Name + L" reason=default-settings"); continue; }
      if (session.IsWorkspace) { DebugLogLine(L"INFO", L"winscp-registry-export-session-skip", L"name=" + session.Name + L" reason=workspace"); continue; }
      if (seenNames.find(session.Name) != seenNames.end()) { DebugLogLine(L"INFO", L"winscp-registry-export-session-skip", L"name=" + session.Name + L" reason=duplicate"); continue; }
      seenNames.insert(session.Name);
      sessions.push_back(session);
      DebugLogLine(L"INFO", L"winscp-registry-export-session-accepted", L"name=" + session.Name + L" host=" + session.HostName + L" user=" + session.UserName + L" remote=" + session.RemoteDirectory);
    }
  }
  DebugLogLine(L"INFO", L"winscp-registry-export-sessions-found", UTF8ToString(ByteString(path.generic_string())) + L" count=" + IntToStr(static_cast<int>(sessions.size())));
  return sessions;
}

std::vector<TWinSCPSession> TWinSCP::SessionsFromNativeRegistry(bool decryptPasswords) {
  std::vector<TWinSCPSession> sessions;
  (void)decryptPasswords;
  DebugLogLine(L"INFO", L"winscp-native-registry-session-scan-start");
#ifdef _WIN32
  const UnicodeString base = L"HKEY_CURRENT_USER\\SOFTWARE\\Martin Prikryl\\WinSCP 2\\Sessions";
  TRegistry registry;
  for (const UnicodeString &rawName : TRegistry::SubKeys(base)) {
    const UnicodeString sectionPath = base + L"\\" + rawName;
    DebugLogLine(L"INFO", L"winscp-native-registry-session-key", sectionPath);
    DebugLogLine(L"TRACE", L"winscp-registry-session-section", sectionPath);
    const UnicodeString identity = NativeRegValue(registry, sectionPath, L"PublicKeyFile", NativeRegValue(registry, sectionPath, L"PrivateKeyFile"));
    TWinSCPSession session = SessionFromRegistryValues(
      rawName,
      NativeRegValue(registry, sectionPath, L"HostName"),
      NativeRegValue(registry, sectionPath, L"UserName"),
      NativeRegValue(registry, sectionPath, L"RemoteDirectory", L"/"),
      identity,
      NativeRegValue(registry, sectionPath, L"Password"),
      NativeRegValue(registry, sectionPath, L"FSProtocol", L"2"),
      NativeRegValue(registry, sectionPath, L"PortNumber", UnicodeString()),
      NativeRegValue(registry, sectionPath, L"IsWorkspace"),
      decryptPasswords);
    if (session.HostName.Trim().IsEmpty()) { DebugLogLine(L"WARN", L"winscp-native-registry-session-skip", L"name=" + session.Name + L" reason=missing-host section=" + sectionPath); continue; }
    if (session.Name == L"Default Settings") { DebugLogLine(L"INFO", L"winscp-native-registry-session-skip", L"name=" + session.Name + L" reason=default-settings"); continue; }
    if (session.IsWorkspace) { DebugLogLine(L"INFO", L"winscp-native-registry-session-skip", L"name=" + session.Name + L" reason=workspace"); continue; }
    sessions.push_back(session);
    DebugLogLine(L"INFO", L"winscp-native-registry-session-accepted", L"name=" + session.Name + L" host=" + session.HostName + L" user=" + session.UserName + L" remote=" + session.RemoteDirectory);
  }
#else
  DebugLogLine(L"INFO", L"winscp-native-registry-session-scan-skipped", L"native Windows registry APIs are unavailable on this Linux build");
#endif
  DebugLogLine(L"INFO", L"winscp-native-registry-session-scan-done", L"count=" + IntToStr(static_cast<int>(sessions.size())));
  return sessions;
}

UnicodeString TWinSCP::SessionUrl(const TWinSCPSession &session, bool includePassword) {
  std::ostringstream out;
  out << ByteString(session.Protocol).str() << "://";
  if (!session.UserName.IsEmpty()) {
    out << UrlEncodeComponent(session.UserName);
    if (includePassword && !session.PlainPassword.IsEmpty()) out << ':' << UrlEncodeComponent(session.PlainPassword);
    out << '@';
  }
  out << ByteString(session.HostName).str();
  const int defaultPort = DefaultPortForProtocol(session.Protocol);
  if (session.PortNumber > 0 && session.PortNumber != defaultPort) out << ':' << session.PortNumber;
  std::string remote = ByteString(session.RemoteDirectory.IsEmpty() ? UnicodeString(L"/") : session.RemoteDirectory).str();
  if (remote.empty() || remote[0] != '/') out << '/';
  out << remote;
  return UTF8ToString(ByteString(out.str()));
}


TWinSCPImportReport TWinSCP::ImportSessionsFromNativeRegistry(TSessionStore &store, bool includePasswords, bool dryRun) {
  TWinSCPImportReport report;
  const std::vector<TWinSCPSession> sessions = SessionsFromNativeRegistry(includePasswords);
  report.CandidateCount = static_cast<int>(sessions.size());
  for (const TWinSCPSession &winscpSession : sessions) {
    DebugLogLine(L"INFO", L"winscp-native-import-session-start", L"name=" + winscpSession.Name + L" host=" + winscpSession.HostName + L" dryRun=" + UnicodeString(dryRun ? L"Yes" : L"No") + L" includePasswords=" + UnicodeString(includePasswords ? L"Yes" : L"No"));
    if (winscpSession.HasPassword) ++report.PasswordCandidateCount;
    TStoredSession existing;
    if (store.LoadSession(winscpSession.Name, existing)) {
      ++report.SkippedExistingCount;
      if (includePasswords && winscpSession.PasswordDecrypted && !dryRun) {
        TSessionData existingSession;
        if (existingSession.ParseUrl(existing.Url, pufAllowStoredSiteWithProtocol)) {
          existingSession.PrivateKeyFile = existing.IdentityFile;
          DebugLogLine(L"INFO", L"winscp-import-session-save", L"name=" + winscpSession.Name + L" source=native-registry existing=Yes password=consented");
          store.SaveSessionWithPlainPassword(winscpSession.Name, existingSession, winscpSession.PlainPassword, L"winscp-native-registry-import:password-consented-existing-session");
          ++report.PasswordImportedCount;
          report.Lines.push_back(L"winscp-import-session=" + winscpSession.Name + L"|state=updated-existing-password|host=" + winscpSession.HostName + L"|source=native-registry|password=imported-with-consent");
        } else {
          ++report.FailedCount;
          report.Lines.push_back(L"winscp-import-session=" + winscpSession.Name + L"|state=failed|reason=existing-url-parse|source=native-registry");
        }
      } else {
        report.Lines.push_back(L"winscp-import-session=" + winscpSession.Name + L"|state=skip-existing|host=" + winscpSession.HostName + L"|source=native-registry|password=" + (winscpSession.HasPassword ? L"present-not-imported" : L"none"));
      }
      continue;
    }
    const UnicodeString url = SessionUrl(winscpSession, includePasswords && winscpSession.PasswordDecrypted);
    TSessionData session;
    if (!session.ParseUrl(url, pufAllowStoredSiteWithProtocol)) {
      ++report.FailedCount;
      report.Lines.push_back(L"winscp-import-session=" + winscpSession.Name + L"|state=failed|reason=url-parse|source=native-registry");
      continue;
    }
    session.PrivateKeyFile = winscpSession.IdentityFile;
    if (dryRun) {
      report.Lines.push_back(L"winscp-import-session=" + winscpSession.Name + L"|state=dry-run|source=native-registry|url=" + SessionUrl(winscpSession, false) + L"|password=" + (winscpSession.PasswordDecrypted ? L"consented-decryptable" : (winscpSession.HasPassword ? L"present-not-imported" : L"none")));
      continue;
    }
    if (includePasswords && winscpSession.PasswordDecrypted) {
      DebugLogLine(L"INFO", L"winscp-import-session-save", L"name=" + winscpSession.Name + L" source=native-registry existing=No password=consented");
      store.SaveSessionWithPlainPassword(winscpSession.Name, session, winscpSession.PlainPassword, L"winscp-native-registry-import:password-consented");
      ++report.PasswordImportedCount;
    } else {
      session.Password = UnicodeString();
      DebugLogLine(L"INFO", L"winscp-import-session-save", L"name=" + winscpSession.Name + L" source=native-registry existing=No password=not-imported");
      store.SaveSession(winscpSession.Name, session, L"winscp-native-registry-import:no-passwords");
    }
    ++report.ImportedCount;
    report.Lines.push_back(L"winscp-import-session=" + winscpSession.Name + L"|state=saved|host=" + winscpSession.HostName + L"|source=native-registry|password=" + (includePasswords && winscpSession.PasswordDecrypted ? L"imported-with-consent" : L"not-imported"));
  }
  if (!dryRun) store.ExportSessionsToConfig(TSessionStore::DefaultUserConfigPath());
  DebugLogLine(L"INFO", L"winscp-native-registry-import-done", L"candidates=" + IntToStr(report.CandidateCount) + L" imported=" + IntToStr(report.ImportedCount) + L" skipped=" + IntToStr(report.SkippedExistingCount));
  return report;
}

TWinSCPImportReport TWinSCP::ImportSessionsFromRegExport(TSessionStore &store, const std::filesystem::path &path, bool includePasswords, bool dryRun) {
  TWinSCPImportReport report;
  const std::vector<TWinSCPSession> sessions = SessionsFromRegExport(path, includePasswords);
  report.CandidateCount = static_cast<int>(sessions.size());
  for (const TWinSCPSession &winscpSession : sessions) {
    DebugLogLine(L"INFO", L"winscp-export-import-session-start", L"name=" + winscpSession.Name + L" host=" + winscpSession.HostName + L" dryRun=" + UnicodeString(dryRun ? L"Yes" : L"No") + L" includePasswords=" + UnicodeString(includePasswords ? L"Yes" : L"No"));
    if (winscpSession.HasPassword) ++report.PasswordCandidateCount;
    TStoredSession existing;
    if (store.LoadSession(winscpSession.Name, existing)) {
      ++report.SkippedExistingCount;
      if (includePasswords && winscpSession.PasswordDecrypted && !dryRun) {
        TSessionData existingSession;
        if (existingSession.ParseUrl(existing.Url, pufAllowStoredSiteWithProtocol)) {
          existingSession.PrivateKeyFile = existing.IdentityFile;
          DebugLogLine(L"INFO", L"winscp-import-session-save", L"name=" + winscpSession.Name + L" source=reg-export existing=Yes password=consented");
          store.SaveSessionWithPlainPassword(winscpSession.Name, existingSession, winscpSession.PlainPassword, L"winscp-registry-import:password-consented-existing-session");
          ++report.PasswordImportedCount;
          report.Lines.push_back(L"winscp-import-session=" + winscpSession.Name + L"|state=updated-existing-password|host=" + winscpSession.HostName + L"|password=imported-with-consent");
        } else {
          ++report.FailedCount;
          report.Lines.push_back(L"winscp-import-session=" + winscpSession.Name + L"|state=failed|reason=existing-url-parse");
        }
      } else {
        report.Lines.push_back(L"winscp-import-session=" + winscpSession.Name + L"|state=skip-existing|host=" + winscpSession.HostName + L"|password=" + (winscpSession.HasPassword ? L"present-not-imported" : L"none"));
      }
      continue;
    }
    const UnicodeString url = SessionUrl(winscpSession, includePasswords && winscpSession.PasswordDecrypted);
    TSessionData session;
    if (!session.ParseUrl(url, pufAllowStoredSiteWithProtocol)) {
      ++report.FailedCount;
      report.Lines.push_back(L"winscp-import-session=" + winscpSession.Name + L"|state=failed|reason=url-parse");
      continue;
    }
    session.PrivateKeyFile = winscpSession.IdentityFile;
    if (dryRun) {
      report.Lines.push_back(L"winscp-import-session=" + winscpSession.Name + L"|state=dry-run|url=" + SessionUrl(winscpSession, false) + L"|password=" + (winscpSession.PasswordDecrypted ? L"consented-decryptable" : (winscpSession.HasPassword ? L"present-not-imported" : L"none")));
      continue;
    }
    if (includePasswords && winscpSession.PasswordDecrypted) {
      DebugLogLine(L"INFO", L"winscp-import-session-save", L"name=" + winscpSession.Name + L" source=reg-export existing=No password=consented");
      store.SaveSessionWithPlainPassword(winscpSession.Name, session, winscpSession.PlainPassword, L"winscp-registry-import:password-consented");
      ++report.PasswordImportedCount;
    } else {
      session.Password = UnicodeString();
      DebugLogLine(L"INFO", L"winscp-import-session-save", L"name=" + winscpSession.Name + L" source=reg-export existing=No password=not-imported");
      store.SaveSession(winscpSession.Name, session, L"winscp-registry-import:no-passwords");
    }
    ++report.ImportedCount;
    report.Lines.push_back(L"winscp-import-session=" + winscpSession.Name + L"|state=saved|host=" + winscpSession.HostName + L"|password=" + (includePasswords && winscpSession.PasswordDecrypted ? L"imported-with-consent" : L"not-imported"));
  }
  if (!dryRun) store.ExportSessionsToConfig(TSessionStore::DefaultUserConfigPath());
  DebugLogLine(L"INFO", L"winscp-registry-export-import-done", L"candidates=" + IntToStr(report.CandidateCount) + L" imported=" + IntToStr(report.ImportedCount) + L" skipped=" + IntToStr(report.SkippedExistingCount) + L" failed=" + IntToStr(report.FailedCount));
  return report;
}

} // namespace linscp
