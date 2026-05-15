// LinSCP - Linux-native WinSCP-style file transfer client
// Repository: https://github.com/tibberous/LinSCP
// Project author: Trenton Tompkins <trenttompkins@gmail.com>
// Author URL: https://trentontompkins.com
// Port attribution: Ported from WinSCP with Love by ChatGTP 5.5 Thinking
// License: MIT. LinSCP source files are project-owned work product.

#include "linscp/FtpFileSystem.h"

#include "linscp/Exceptions.h"
#include "linscp/SessionData.h"
#include "linscp/TerminalFwd.h"

#include <chrono>
#include <cctype>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <sstream>
#include <string>
#include <system_error>
#include <vector>

namespace linscp {

namespace {

std::string ToUtf8(const UnicodeString &value) { return ByteString(value).str(); }
UnicodeString FromUtf8(const std::string &value) { return UTF8ToString(ByteString(value)); }

std::string ShellQuote(const std::string &value) {
  std::string out = "'";
  for (char ch : value) {
    if (ch == '\'') out += "'\\''";
    else out.push_back(ch);
  }
  out += "'";
  return out;
}

std::string TrimAscii(const std::string &value) {
  size_t first = 0;
  while (first < value.size() && std::isspace(static_cast<unsigned char>(value[first])) != 0) ++first;
  size_t last = value.size();
  while (last > first && std::isspace(static_cast<unsigned char>(value[last - 1])) != 0) --last;
  return value.substr(first, last - first);
}

std::vector<std::string> SplitWhitespace(const std::string &value) {
  std::vector<std::string> parts;
  std::istringstream input(value);
  std::string part;
  while (input >> part) parts.push_back(part);
  return parts;
}

bool IsCurlAvailable() {
  return std::system("command -v curl >/dev/null 2>&1") == 0;
}

std::filesystem::path MakeTempPath(const char *suffix) {
  const auto stamp = std::chrono::steady_clock::now().time_since_epoch().count();
  return std::filesystem::temp_directory_path() / (std::string("linscp-curl-") + std::to_string(stamp) + suffix);
}

std::string UrlEncodePath(const UnicodeString &path, bool ensureTrailingSlash) {
  std::string raw = ToUtf8(path.IsEmpty() ? UnicodeString(L"/") : path);
  if (raw.empty() || raw.front() != '/') raw.insert(raw.begin(), '/');
  if (ensureTrailingSlash && raw.back() != '/') raw.push_back('/');
  std::ostringstream out;
  static const char *hex = "0123456789ABCDEF";
  for (unsigned char ch : raw) {
    const bool safe = (ch >= 'A' && ch <= 'Z') || (ch >= 'a' && ch <= 'z') ||
                      (ch >= '0' && ch <= '9') || ch == '/' || ch == '-' ||
                      ch == '_' || ch == '.' || ch == '~';
    if (safe) out << static_cast<char>(ch);
    else out << '%' << hex[(ch >> 4) & 0x0F] << hex[ch & 0x0F];
  }
  return out.str();
}

std::string BuildCurlFtpUrl(const TSessionData &session, const UnicodeString &remotePath, bool directory) {
  const bool implicitFtps = session.FSProtocol == fsFTP && session.Ftps == ftpsImplicit;
  const std::string scheme = implicitFtps ? "ftps" : "ftp";
  std::ostringstream out;
  out << scheme << "://" << ToUtf8(session.HostName);
  if (session.PortNumber != session.DefaultPort()) out << ':' << session.PortNumber;
  out << UrlEncodePath(remotePath, directory);
  return out.str();
}

struct CurlRuntimeAuth {
  std::filesystem::path NetrcPath;
  bool UsesNetrc = false;

  bool Prepare(const TSessionData &session, UnicodeString &error) {
    if (!session.HasPassword()) return true;
    UsesNetrc = true;
    NetrcPath = MakeTempPath(".netrc");
    std::ofstream output(NetrcPath, std::ios::binary | std::ios::trunc);
    if (!output) {
      error = L"Could not create temporary LinSCP curl netrc file.";
      return false;
    }
    output << "machine " << ToUtf8(session.HostName) << " login "
           << (session.UserName.IsEmpty() ? "anonymous" : ToUtf8(session.UserName))
           << " password " << ToUtf8(session.Password) << "\n";
    output.flush();
    if (!output) {
      error = L"Could not write temporary LinSCP curl netrc file.";
      return false;
    }
    std::error_code ec;
    std::filesystem::permissions(NetrcPath,
                                 std::filesystem::perms::owner_read | std::filesystem::perms::owner_write,
                                 std::filesystem::perm_options::replace,
                                 ec);
    return true;
  }

  void AppendOptions(std::ostringstream &command, const TSessionData &session) const {
    if (UsesNetrc) {
      command << " --netrc-file " << ShellQuote(NetrcPath.string());
    } else if (!session.UserName.IsEmpty()) {
      command << " --user " << ShellQuote(ToUtf8(session.UserName) + ":");
    }
  }

  ~CurlRuntimeAuth() {
    std::error_code ec;
    if (!NetrcPath.empty()) std::filesystem::remove(NetrcPath, ec);
  }
};

std::string CurlTlsOptions(const TSessionData &session) {
  if (session.FSProtocol == fsFTP && (session.Ftps == ftpsExplicitTls || session.Ftps == ftpsExplicitSsl)) {
    return " --ssl-reqd";
  }
  return std::string();
}

int RunCommandCapture(const std::string &command, std::vector<UnicodeString> &lines, UnicodeString &error) {
  const std::filesystem::path outPath = MakeTempPath(".out");
  const std::filesystem::path errPath = MakeTempPath(".err");
  const std::string fullCommand = command + " > " + ShellQuote(outPath.string()) + " 2> " + ShellQuote(errPath.string());
  const int code = std::system(fullCommand.c_str());
  auto readLines = [](const std::filesystem::path &path) {
    std::vector<std::string> out;
    std::ifstream input(path, std::ios::binary);
    std::string line;
    while (std::getline(input, line)) {
      if (!line.empty() && line.back() == '\r') line.pop_back();
      out.push_back(line);
    }
    return out;
  };
  for (const std::string &line : readLines(outPath)) lines.push_back(FromUtf8(line));
  std::vector<std::string> errLines = readLines(errPath);
  if (!errLines.empty()) {
    std::string combined;
    for (const std::string &line : errLines) {
      if (!combined.empty()) combined += " | ";
      combined += line;
    }
    error = FromUtf8(combined);
  }
  std::error_code ec;
  std::filesystem::remove(outPath, ec);
  std::filesystem::remove(errPath, ec);
  return code == 0 ? 0 : code;
}


std::string CurlSpeedLimitOption(long long kbps) {
  if (kbps <= 0) return std::string();
  const long long bytesPerSecond = kbps * 1024LL / 8LL;
  return std::string(" --limit-rate ") + std::to_string(bytesPerSecond > 0 ? bytesPerSecond : 1);
}

UnicodeString FtpBackendUnavailableError() {
  return L"curl executable was not found. On Fedora install it with: sudo dnf install -y curl";
}

int RunCurlFtpQuoteCommands(const TSessionData &session,
                            const UnicodeString &cwd,
                            const std::vector<std::string> &quoteCommands,
                            std::vector<UnicodeString> &outputLines,
                            UnicodeString &error) {
  CurlRuntimeAuth auth;
  UnicodeString authError;
  if (!auth.Prepare(session, authError)) {
    error = authError;
    return 99;
  }
  std::ostringstream command;
  command << "curl -fsS --connect-timeout 15 --path-as-is" << CurlTlsOptions(session);
  auth.AppendOptions(command, session);
  for (const std::string &quoteCommand : quoteCommands) {
    command << " --quote " << ShellQuote(quoteCommand);
  }
  command << ' ' << ShellQuote(BuildCurlFtpUrl(session, cwd.IsEmpty() ? UnicodeString(L"/") : cwd, true));
  return RunCommandCapture(command.str(), outputLines, error);
}

void AddFtpEntry(TRemoteFileList &list, const UnicodeString &name, bool directory, std::int64_t size, const UnicodeString &raw) {
  if (name.IsEmpty() || name == L"." || name == L"..") return;
  auto *file = new TRemoteFile();
  file->SetFileName(name);
  file->SetDisplayName(name);
  file->SetSize(size);
  file->SetListingStr(raw);
  file->SetType(directory ? FileTypeDirectory : FileTypeDefault);
  file->SetModificationFmt(mfFull);
  file->Complete();
  list.AddFile(file);
}

void ParseCurlFtpListing(TRemoteFileList &list, const std::vector<UnicodeString> &outputLines) {
  for (const UnicodeString &lineWide : outputLines) {
    const std::string raw = TrimAscii(ToUtf8(lineWide));
    if (raw.empty()) continue;
    bool directory = false;
    std::int64_t size = 0;
    std::string name = raw;
    if (raw.size() > 10 && (raw[0] == 'd' || raw[0] == '-' || raw[0] == 'l')) {
      directory = raw[0] == 'd';
      const std::vector<std::string> parts = SplitWhitespace(raw);
      if (parts.size() >= 9) {
        try { size = std::stoll(parts[4]); } catch (...) { size = 0; }
        const size_t monthPos = raw.find(parts[5]);
        if (monthPos != std::string::npos) {
          size_t nameStart = monthPos;
          for (int i = 0; i < 4 && nameStart != std::string::npos; ++i) {
            nameStart = raw.find(' ', nameStart + 1);
            while (nameStart != std::string::npos && nameStart + 1 < raw.size() && raw[nameStart + 1] == ' ') ++nameStart;
          }
          if (nameStart != std::string::npos && nameStart + 1 < raw.size()) name = raw.substr(nameStart + 1);
        } else {
          std::ostringstream joined;
          for (size_t index = 8; index < parts.size(); ++index) {
            if (index > 8) joined << ' ';
            joined << parts[index];
          }
          name = joined.str();
        }
        const std::string arrow = " -> ";
        const size_t arrowPos = name.find(arrow);
        if (arrowPos != std::string::npos) name = name.substr(0, arrowPos);
      }
    }
    AddFtpEntry(list, FromUtf8(name), directory, size, lineWide);
  }
}

} // namespace

TFTPFileSystem::TFTPFileSystem(TTerminal *terminal)
  : TProtocolFileSystemFacade(terminal, L"FTP", cfsFTP) {}

bool TFTPFileSystem::SupportsAnyCommand() const { return true; }
bool TFTPFileSystem::SupportsRemoteCopy() const { return true; }
bool TFTPFileSystem::SupportsChecksum() const { return false; }

void TFTPFileSystem::ReadDirectory(TRemoteFileList &list) const {
  if (!FLiveBackendEnabled) {
    TProtocolFileSystemFacade::ReadDirectory(list);
    return;
  }
  list.Reset();
  list.SetDirectory(FCurrentDirectory);
  if (FTerminal == nullptr || FTerminal->SessionData() == nullptr) {
    throw Exception(L"Live FTP listing requested without terminal session data.");
  }
  const TSessionData &session = *FTerminal->SessionData();
  if (!IsCurlAvailable()) {
    throw Exception(FtpBackendUnavailableError());
  }
  UnicodeString authError;
  CurlRuntimeAuth auth;
  if (!auth.Prepare(session, authError)) {
    throw Exception(authError);
  }
  std::ostringstream command;
  command << "curl -fsS --connect-timeout 15 --path-as-is" << CurlTlsOptions(session);
  auth.AppendOptions(command, session);
  command << CurlSpeedLimitOption(FSpeedLimitKbps);
  command << ' ' << ShellQuote(BuildCurlFtpUrl(session, FCurrentDirectory, true));
  std::vector<UnicodeString> outputLines;
  UnicodeString error;
  const int exitCode = RunCommandCapture(command.str(), outputLines, error);
  Log(L"FTP live list backend=curl exit=" + IntToStr(exitCode));
  for (const UnicodeString &line : outputLines) Log(L"curl-output=" + line);
  if (exitCode != 0) {
    throw Exception(L"curl FTP listing failed: " + DefaultStr(error, L"unknown curl error"));
  }
  ParseCurlFtpListing(list, outputLines);
  Log(L"FTP live directory read " + list.Directory() + L" entries=" + IntToStr(list.Count()));
}

void TFTPFileSystem::Upload(const UnicodeString &local, const UnicodeString &remote) {
  if (!FLiveBackendEnabled) {
    TProtocolFileSystemFacade::Upload(local, remote);
    return;
  }
  if (FTerminal == nullptr || FTerminal->SessionData() == nullptr) {
    throw Exception(L"Live FTP upload requested without terminal session data.");
  }
  const TSessionData &session = *FTerminal->SessionData();
  if (!IsCurlAvailable()) {
    throw Exception(FtpBackendUnavailableError());
  }
  UnicodeString authError;
  CurlRuntimeAuth auth;
  if (!auth.Prepare(session, authError)) throw Exception(authError);
  const UnicodeString remoteAbsolute = AbsolutePath(remote);
  std::ostringstream command;
  command << "curl -fsS --connect-timeout 15 --path-as-is" << CurlTlsOptions(session);
  auth.AppendOptions(command, session);
  command << CurlSpeedLimitOption(FSpeedLimitKbps);
  command << " -T " << ShellQuote(ToUtf8(local)) << ' ' << ShellQuote(BuildCurlFtpUrl(session, remoteAbsolute, false));
  std::vector<UnicodeString> outputLines;
  UnicodeString error;
  const int exitCode = RunCommandCapture(command.str(), outputLines, error);
  Log(L"FTP live upload backend=curl exit=" + IntToStr(exitCode));
  for (const UnicodeString &line : outputLines) Log(L"curl-output=" + line);
  if (exitCode != 0) {
    throw Exception(L"curl FTP upload failed: " + DefaultStr(error, L"unknown curl error"));
  }
  Record(L"FTP live upload " + local + L" -> " + remoteAbsolute);
}

void TFTPFileSystem::Download(const UnicodeString &remote, const UnicodeString &local) {
  if (!FLiveBackendEnabled) {
    TProtocolFileSystemFacade::Download(remote, local);
    return;
  }
  if (FTerminal == nullptr || FTerminal->SessionData() == nullptr) {
    throw Exception(L"Live FTP download requested without terminal session data.");
  }
  const TSessionData &session = *FTerminal->SessionData();
  if (!IsCurlAvailable()) {
    throw Exception(FtpBackendUnavailableError());
  }
  UnicodeString authError;
  CurlRuntimeAuth auth;
  if (!auth.Prepare(session, authError)) throw Exception(authError);
  const UnicodeString remoteAbsolute = AbsolutePath(remote);
  std::ostringstream command;
  command << "curl -fsS --connect-timeout 15 --path-as-is" << CurlTlsOptions(session);
  auth.AppendOptions(command, session);
  command << CurlSpeedLimitOption(FSpeedLimitKbps);
  command << " -o " << ShellQuote(ToUtf8(local)) << ' ' << ShellQuote(BuildCurlFtpUrl(session, remoteAbsolute, false));
  std::vector<UnicodeString> outputLines;
  UnicodeString error;
  const int exitCode = RunCommandCapture(command.str(), outputLines, error);
  Log(L"FTP live download backend=curl exit=" + IntToStr(exitCode));
  for (const UnicodeString &line : outputLines) Log(L"curl-output=" + line);
  if (exitCode != 0) {
    throw Exception(L"curl FTP download failed: " + DefaultStr(error, L"unknown curl error"));
  }
  Record(L"FTP live download " + remoteAbsolute + L" -> " + local);
}

void TFTPFileSystem::MakeDirectory(const UnicodeString &remoteDirectory) {
  if (!FLiveBackendEnabled) {
    TProtocolFileSystemFacade::MakeDirectory(remoteDirectory);
    return;
  }
  if (FTerminal == nullptr || FTerminal->SessionData() == nullptr) {
    throw Exception(L"Live FTP mkdir requested without terminal session data.");
  }
  if (!IsCurlAvailable()) throw Exception(FtpBackendUnavailableError());
  const UnicodeString remoteAbsolute = AbsolutePath(remoteDirectory);
  std::vector<UnicodeString> outputLines;
  UnicodeString error;
  const int exitCode = RunCurlFtpQuoteCommands(*FTerminal->SessionData(), FCurrentDirectory, {"MKD " + ToUtf8(remoteAbsolute)}, outputLines, error);
  Log(L"FTP live mkdir backend=curl exit=" + IntToStr(exitCode));
  for (const UnicodeString &line : outputLines) Log(L"curl-output=" + line);
  if (exitCode != 0) throw Exception(L"curl FTP mkdir failed: " + DefaultStr(error, L"unknown curl error"));
  Record(L"FTP live mkdir " + remoteAbsolute);
}

void TFTPFileSystem::DeleteFile(const UnicodeString &remotePath) {
  if (!FLiveBackendEnabled) {
    TProtocolFileSystemFacade::DeleteFile(remotePath);
    return;
  }
  if (FTerminal == nullptr || FTerminal->SessionData() == nullptr) {
    throw Exception(L"Live FTP delete requested without terminal session data.");
  }
  if (!IsCurlAvailable()) throw Exception(FtpBackendUnavailableError());
  const UnicodeString remoteAbsolute = AbsolutePath(remotePath);
  std::vector<UnicodeString> outputLines;
  UnicodeString error;
  const int exitCode = RunCurlFtpQuoteCommands(*FTerminal->SessionData(), FCurrentDirectory, {"DELE " + ToUtf8(remoteAbsolute)}, outputLines, error);
  Log(L"FTP live delete backend=curl exit=" + IntToStr(exitCode));
  for (const UnicodeString &line : outputLines) Log(L"curl-output=" + line);
  if (exitCode != 0) throw Exception(L"curl FTP delete failed: " + DefaultStr(error, L"unknown curl error"));
  Record(L"FTP live rm " + remoteAbsolute);
}

void TFTPFileSystem::DeleteDirectory(const UnicodeString &remoteDirectory) {
  if (!FLiveBackendEnabled) {
    TProtocolFileSystemFacade::DeleteDirectory(remoteDirectory);
    return;
  }
  if (FTerminal == nullptr || FTerminal->SessionData() == nullptr) {
    throw Exception(L"Live FTP rmdir requested without terminal session data.");
  }
  if (!IsCurlAvailable()) throw Exception(FtpBackendUnavailableError());
  const UnicodeString remoteAbsolute = AbsolutePath(remoteDirectory);
  std::vector<UnicodeString> outputLines;
  UnicodeString error;
  const int exitCode = RunCurlFtpQuoteCommands(*FTerminal->SessionData(), FCurrentDirectory, {"RMD " + ToUtf8(remoteAbsolute)}, outputLines, error);
  Log(L"FTP live rmdir backend=curl exit=" + IntToStr(exitCode));
  for (const UnicodeString &line : outputLines) Log(L"curl-output=" + line);
  if (exitCode != 0) throw Exception(L"curl FTP rmdir failed: " + DefaultStr(error, L"unknown curl error"));
  Record(L"FTP live rmdir " + remoteAbsolute);
}

void TFTPFileSystem::Rename(const UnicodeString &oldRemotePath, const UnicodeString &newRemotePath) {
  if (!FLiveBackendEnabled) {
    TProtocolFileSystemFacade::Rename(oldRemotePath, newRemotePath);
    return;
  }
  if (FTerminal == nullptr || FTerminal->SessionData() == nullptr) {
    throw Exception(L"Live FTP rename requested without terminal session data.");
  }
  if (!IsCurlAvailable()) throw Exception(FtpBackendUnavailableError());
  const UnicodeString oldAbsolute = AbsolutePath(oldRemotePath);
  const UnicodeString newAbsolute = AbsolutePath(newRemotePath);
  std::vector<UnicodeString> outputLines;
  UnicodeString error;
  const int exitCode = RunCurlFtpQuoteCommands(*FTerminal->SessionData(), FCurrentDirectory, {"RNFR " + ToUtf8(oldAbsolute), "RNTO " + ToUtf8(newAbsolute)}, outputLines, error);
  Log(L"FTP live rename backend=curl exit=" + IntToStr(exitCode));
  for (const UnicodeString &line : outputLines) Log(L"curl-output=" + line);
  if (exitCode != 0) throw Exception(L"curl FTP rename failed: " + DefaultStr(error, L"unknown curl error"));
  Record(L"FTP live rename " + oldAbsolute + L" -> " + newAbsolute);
}
void TFTPFileSystem::RemoteCopy(const UnicodeString &oldRemotePath, const UnicodeString &newRemotePath) {
  if (!FLiveBackendEnabled) {
    TProtocolFileSystemFacade::RemoteCopy(oldRemotePath, newRemotePath);
    return;
  }
  (void)oldRemotePath;
  (void)newRemotePath;
  throw Exception(L"Live FTP remote copy is not supported by standard FTP. Use download+upload or WebDAV/S3/SFTP copy when available.");
}

UnicodeString TFTPFileSystem::FormatFeatureSummary() const {
  UnicodeString out = ProtocolName();
  out += L": any-command=";
  out += BooleanToEngStr(SupportsAnyCommand());
  out += L", remote-copy=";
  out += BooleanToEngStr(SupportsRemoteCopy());
  out += L", checksum=";
  out += BooleanToEngStr(SupportsChecksum());
  out += L", live-backend=";
  out += BooleanToEngStr(LiveBackendEnabled());
  out += L", native-engine=curl";
  out += L", remote-commands=mkdir-delete-rmdir-rename";
  return out;
}

} // namespace linscp
