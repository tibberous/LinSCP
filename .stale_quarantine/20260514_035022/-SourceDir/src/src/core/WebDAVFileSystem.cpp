// LinSCP - Linux-native WinSCP-style file transfer client
// Repository: https://github.com/tibberous/LinSCP
// Project author: Trenton Tompkins <trenttompkins@gmail.com>
// Author URL: https://trentontompkins.com
// Port attribution: Ported from WinSCP with Love by ChatGTP 5.5 Thinking
// License: MIT. LinSCP source files are project-owned work product.

#include "linscp/WebDAVFileSystem.h"

#include "linscp/Exceptions.h"
#include "linscp/SessionData.h"
#include "linscp/TerminalFwd.h"

#include <chrono>
#include <cstring>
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

bool IsCurlAvailable() {
  return std::system("command -v curl >/dev/null 2>&1") == 0;
}

std::filesystem::path MakeTempPath(const char *suffix) {
  const auto stamp = std::chrono::steady_clock::now().time_since_epoch().count();
  return std::filesystem::temp_directory_path() / (std::string("linscp-webdav-curl-") + std::to_string(stamp) + suffix);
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

int HexValue(char ch) {
  if (ch >= '0' && ch <= '9') return ch - '0';
  if (ch >= 'a' && ch <= 'f') return ch - 'a' + 10;
  if (ch >= 'A' && ch <= 'F') return ch - 'A' + 10;
  return -1;
}

std::string UrlDecode(const std::string &value) {
  std::string out;
  for (size_t index = 0; index < value.size(); ++index) {
    if (value[index] == '%' && index + 2 < value.size()) {
      const int hi = HexValue(value[index + 1]);
      const int lo = HexValue(value[index + 2]);
      if (hi >= 0 && lo >= 0) {
        out.push_back(static_cast<char>((hi << 4) | lo));
        index += 2;
        continue;
      }
    }
    out.push_back(value[index]);
  }
  return out;
}

std::string XmlUnescape(std::string value) {
  struct Pair { const char *From; const char *To; };
  const Pair pairs[] = {{"&amp;", "&"}, {"&lt;", "<"}, {"&gt;", ">"}, {"&quot;", "\""}, {"&apos;", "'"}};
  for (const Pair &pair : pairs) {
    size_t pos = 0;
    while ((pos = value.find(pair.From, pos)) != std::string::npos) {
      value.replace(pos, std::strlen(pair.From), pair.To);
      pos += std::strlen(pair.To);
    }
  }
  return value;
}

std::string BuildWebDavUrl(const TSessionData &session, const UnicodeString &remotePath, bool directory) {
  const std::string scheme = session.SecureWebDAV ? "https" : "http";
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
      error = L"Could not create temporary LinSCP WebDAV curl netrc file.";
      return false;
    }
    output << "machine " << ToUtf8(session.HostName) << " login "
           << (session.UserName.IsEmpty() ? "anonymous" : ToUtf8(session.UserName))
           << " password " << ToUtf8(session.Password) << "\n";
    output.flush();
    if (!output) {
      error = L"Could not write temporary LinSCP WebDAV curl netrc file.";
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

UnicodeString WebDavBackendUnavailableError() {
  return L"curl executable was not found. On Fedora install it with: sudo dnf install -y curl";
}

std::string LastPathSegment(std::string href) {
  href = UrlDecode(XmlUnescape(TrimAscii(href)));
  const size_t query = href.find('?');
  if (query != std::string::npos) href.erase(query);
  while (href.size() > 1 && href.back() == '/') href.pop_back();
  const size_t slash = href.find_last_of('/');
  if (slash == std::string::npos) return href;
  return href.substr(slash + 1);
}

std::vector<std::string> ExtractTagValues(const std::string &xml, const std::string &tagName) {
  std::vector<std::string> values;
  size_t scan = 0;
  while (true) {
    const size_t tag = xml.find(tagName, scan);
    if (tag == std::string::npos) break;
    size_t open = xml.rfind('<', tag);
    if (open == std::string::npos) {
      scan = tag + tagName.size();
      continue;
    }
    size_t openEnd = xml.find('>', open);
    if (openEnd == std::string::npos) break;
    size_t close = xml.find("</", openEnd + 1);
    while (close != std::string::npos) {
      const size_t closeEnd = xml.find('>', close);
      if (closeEnd == std::string::npos) break;
      const std::string closeText = xml.substr(close + 2, closeEnd - close - 2);
      const size_t colon = closeText.find_last_of(':');
      const std::string localName = colon == std::string::npos ? closeText : closeText.substr(colon + 1);
      if (localName == tagName) {
        values.push_back(xml.substr(openEnd + 1, close - openEnd - 1));
        scan = closeEnd + 1;
        break;
      }
      close = xml.find("</", closeEnd + 1);
    }
    if (close == std::string::npos) break;
  }
  return values;
}

bool ResponseContainsCollection(const std::string &responseXml) {
  return responseXml.find("<collection") != std::string::npos || responseXml.find(":collection") != std::string::npos;
}

std::int64_t FirstContentLength(const std::string &responseXml) {
  const std::vector<std::string> lengths = ExtractTagValues(responseXml, "getcontentlength");
  if (lengths.empty()) return 0;
  try { return std::stoll(TrimAscii(XmlUnescape(lengths.front()))); } catch (...) { return 0; }
}

void AddWebDavEntry(TRemoteFileList &list, const UnicodeString &name, bool directory, std::int64_t size, const UnicodeString &raw) {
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

void ParseWebDavPropfindListing(TRemoteFileList &list, const UnicodeString &currentDirectory, const std::vector<UnicodeString> &outputLines) {
  std::string xml;
  for (const UnicodeString &line : outputLines) {
    xml += ToUtf8(line);
    xml.push_back('\n');
  }
  size_t scan = 0;
  const std::string currentSegment = LastPathSegment(ToUtf8(currentDirectory));
  while (true) {
    const size_t responseOpen = xml.find("<", scan);
    if (responseOpen == std::string::npos) break;
    const size_t responseName = xml.find("response", responseOpen);
    if (responseName == std::string::npos) break;
    const size_t openEnd = xml.find('>', responseName);
    if (openEnd == std::string::npos) break;
    size_t responseClose = xml.find("</", openEnd + 1);
    while (responseClose != std::string::npos) {
      const size_t closeEnd = xml.find('>', responseClose);
      if (closeEnd == std::string::npos) break;
      const std::string closeText = xml.substr(responseClose + 2, closeEnd - responseClose - 2);
      const size_t colon = closeText.find_last_of(':');
      const std::string localName = colon == std::string::npos ? closeText : closeText.substr(colon + 1);
      if (localName == "response") {
        const std::string responseXml = xml.substr(responseOpen, closeEnd - responseOpen + 1);
        const std::vector<std::string> hrefs = ExtractTagValues(responseXml, "href");
        if (!hrefs.empty()) {
          const std::string name = LastPathSegment(hrefs.front());
          if (!name.empty() && name != currentSegment) {
            AddWebDavEntry(list, FromUtf8(name), ResponseContainsCollection(responseXml), FirstContentLength(responseXml), FromUtf8(hrefs.front()));
          }
        }
        scan = closeEnd + 1;
        break;
      }
      responseClose = xml.find("</", closeEnd + 1);
    }
    if (responseClose == std::string::npos) break;
  }
}

int RunWebDavCurl(const TSessionData &session,
                  long long speedLimitKbps,
                  const std::string &curlOptions,
                  const std::string &url,
                  std::vector<UnicodeString> &outputLines,
                  UnicodeString &error) {
  CurlRuntimeAuth auth;
  UnicodeString authError;
  if (!auth.Prepare(session, authError)) {
    error = authError;
    return 99;
  }
  std::ostringstream command;
  command << "curl -fsS --connect-timeout 15 --path-as-is";
  auth.AppendOptions(command, session);
  command << CurlSpeedLimitOption(speedLimitKbps);
  command << curlOptions << ' ' << ShellQuote(url);
  return RunCommandCapture(command.str(), outputLines, error);
}

} // namespace

TWebDAVFileSystem::TWebDAVFileSystem(TTerminal *terminal)
  : TProtocolFileSystemFacade(terminal, L"WebDAV", cfsWebDAV) {}

bool TWebDAVFileSystem::SupportsAnyCommand() const { return true; }
bool TWebDAVFileSystem::SupportsRemoteCopy() const { return true; }
bool TWebDAVFileSystem::SupportsChecksum() const { return true; }

void TWebDAVFileSystem::ReadDirectory(TRemoteFileList &list) const {
  if (!FLiveBackendEnabled) {
    TProtocolFileSystemFacade::ReadDirectory(list);
    return;
  }
  list.Reset();
  list.SetDirectory(FCurrentDirectory);
  if (FTerminal == nullptr || FTerminal->SessionData() == nullptr) {
    throw Exception(L"Live WebDAV listing requested without terminal session data.");
  }
  const TSessionData &session = *FTerminal->SessionData();
  if (!IsCurlAvailable()) throw Exception(WebDavBackendUnavailableError());
  std::vector<UnicodeString> outputLines;
  UnicodeString error;
  const std::string body = "<?xml version=\"1.0\"?><propfind xmlns=\"DAV:\"><allprop/></propfind>";
  const std::string opts = " -X PROPFIND -H " + ShellQuote("Depth: 1") + " -H " + ShellQuote("Content-Type: text/xml") + " --data " + ShellQuote(body);
  const int exitCode = RunWebDavCurl(session, FSpeedLimitKbps, opts, BuildWebDavUrl(session, FCurrentDirectory, true), outputLines, error);
  Log(L"WebDAV live list backend=curl exit=" + IntToStr(exitCode));
  for (const UnicodeString &line : outputLines) Log(L"curl-output=" + line);
  if (exitCode != 0) throw Exception(L"curl WebDAV listing failed: " + DefaultStr(error, L"unknown curl error"));
  ParseWebDavPropfindListing(list, FCurrentDirectory, outputLines);
  Log(L"WebDAV live directory read " + list.Directory() + L" entries=" + IntToStr(list.Count()));
}

void TWebDAVFileSystem::Upload(const UnicodeString &local, const UnicodeString &remote) {
  if (!FLiveBackendEnabled) {
    TProtocolFileSystemFacade::Upload(local, remote);
    return;
  }
  if (FTerminal == nullptr || FTerminal->SessionData() == nullptr) throw Exception(L"Live WebDAV upload requested without terminal session data.");
  const TSessionData &session = *FTerminal->SessionData();
  if (!IsCurlAvailable()) throw Exception(WebDavBackendUnavailableError());
  const UnicodeString remoteAbsolute = AbsolutePath(remote);
  std::vector<UnicodeString> outputLines;
  UnicodeString error;
  const std::string opts = " -T " + ShellQuote(ToUtf8(local));
  const int exitCode = RunWebDavCurl(session, FSpeedLimitKbps, opts, BuildWebDavUrl(session, remoteAbsolute, false), outputLines, error);
  Log(L"WebDAV live upload backend=curl exit=" + IntToStr(exitCode));
  for (const UnicodeString &line : outputLines) Log(L"curl-output=" + line);
  if (exitCode != 0) throw Exception(L"curl WebDAV upload failed: " + DefaultStr(error, L"unknown curl error"));
  Record(L"WebDAV live upload " + local + L" -> " + remoteAbsolute);
}

void TWebDAVFileSystem::Download(const UnicodeString &remote, const UnicodeString &local) {
  if (!FLiveBackendEnabled) {
    TProtocolFileSystemFacade::Download(remote, local);
    return;
  }
  if (FTerminal == nullptr || FTerminal->SessionData() == nullptr) throw Exception(L"Live WebDAV download requested without terminal session data.");
  const TSessionData &session = *FTerminal->SessionData();
  if (!IsCurlAvailable()) throw Exception(WebDavBackendUnavailableError());
  const UnicodeString remoteAbsolute = AbsolutePath(remote);
  std::vector<UnicodeString> outputLines;
  UnicodeString error;
  const std::string opts = " -o " + ShellQuote(ToUtf8(local));
  const int exitCode = RunWebDavCurl(session, FSpeedLimitKbps, opts, BuildWebDavUrl(session, remoteAbsolute, false), outputLines, error);
  Log(L"WebDAV live download backend=curl exit=" + IntToStr(exitCode));
  for (const UnicodeString &line : outputLines) Log(L"curl-output=" + line);
  if (exitCode != 0) throw Exception(L"curl WebDAV download failed: " + DefaultStr(error, L"unknown curl error"));
  Record(L"WebDAV live download " + remoteAbsolute + L" -> " + local);
}

void TWebDAVFileSystem::MakeDirectory(const UnicodeString &remoteDirectory) {
  if (!FLiveBackendEnabled) {
    TProtocolFileSystemFacade::MakeDirectory(remoteDirectory);
    return;
  }
  if (FTerminal == nullptr || FTerminal->SessionData() == nullptr) throw Exception(L"Live WebDAV mkdir requested without terminal session data.");
  const TSessionData &session = *FTerminal->SessionData();
  if (!IsCurlAvailable()) throw Exception(WebDavBackendUnavailableError());
  const UnicodeString remoteAbsolute = AbsolutePath(remoteDirectory);
  std::vector<UnicodeString> outputLines;
  UnicodeString error;
  const int exitCode = RunWebDavCurl(session, FSpeedLimitKbps, " -X MKCOL", BuildWebDavUrl(session, remoteAbsolute, true), outputLines, error);
  Log(L"WebDAV live mkdir backend=curl exit=" + IntToStr(exitCode));
  for (const UnicodeString &line : outputLines) Log(L"curl-output=" + line);
  if (exitCode != 0) throw Exception(L"curl WebDAV mkdir failed: " + DefaultStr(error, L"unknown curl error"));
  Record(L"WebDAV live mkdir " + remoteAbsolute);
}

void TWebDAVFileSystem::DeleteFile(const UnicodeString &remotePath) {
  if (!FLiveBackendEnabled) {
    TProtocolFileSystemFacade::DeleteFile(remotePath);
    return;
  }
  if (FTerminal == nullptr || FTerminal->SessionData() == nullptr) throw Exception(L"Live WebDAV delete requested without terminal session data.");
  const TSessionData &session = *FTerminal->SessionData();
  if (!IsCurlAvailable()) throw Exception(WebDavBackendUnavailableError());
  const UnicodeString remoteAbsolute = AbsolutePath(remotePath);
  std::vector<UnicodeString> outputLines;
  UnicodeString error;
  const int exitCode = RunWebDavCurl(session, FSpeedLimitKbps, " -X DELETE", BuildWebDavUrl(session, remoteAbsolute, false), outputLines, error);
  Log(L"WebDAV live delete backend=curl exit=" + IntToStr(exitCode));
  for (const UnicodeString &line : outputLines) Log(L"curl-output=" + line);
  if (exitCode != 0) throw Exception(L"curl WebDAV delete failed: " + DefaultStr(error, L"unknown curl error"));
  Record(L"WebDAV live rm " + remoteAbsolute);
}

void TWebDAVFileSystem::DeleteDirectory(const UnicodeString &remoteDirectory) {
  if (!FLiveBackendEnabled) {
    TProtocolFileSystemFacade::DeleteDirectory(remoteDirectory);
    return;
  }
  DeleteFile(remoteDirectory);
}

void TWebDAVFileSystem::Rename(const UnicodeString &oldRemotePath, const UnicodeString &newRemotePath) {
  if (!FLiveBackendEnabled) {
    TProtocolFileSystemFacade::Rename(oldRemotePath, newRemotePath);
    return;
  }
  if (FTerminal == nullptr || FTerminal->SessionData() == nullptr) throw Exception(L"Live WebDAV rename requested without terminal session data.");
  const TSessionData &session = *FTerminal->SessionData();
  if (!IsCurlAvailable()) throw Exception(WebDavBackendUnavailableError());
  const UnicodeString oldAbsolute = AbsolutePath(oldRemotePath);
  const UnicodeString newAbsolute = AbsolutePath(newRemotePath);
  std::vector<UnicodeString> outputLines;
  UnicodeString error;
  const std::string opts = " -X MOVE -H " + ShellQuote("Destination: " + BuildWebDavUrl(session, newAbsolute, false));
  const int exitCode = RunWebDavCurl(session, FSpeedLimitKbps, opts, BuildWebDavUrl(session, oldAbsolute, false), outputLines, error);
  Log(L"WebDAV live rename backend=curl exit=" + IntToStr(exitCode));
  for (const UnicodeString &line : outputLines) Log(L"curl-output=" + line);
  if (exitCode != 0) throw Exception(L"curl WebDAV rename failed: " + DefaultStr(error, L"unknown curl error"));
  Record(L"WebDAV live rename " + oldAbsolute + L" -> " + newAbsolute);
}
void TWebDAVFileSystem::RemoteCopy(const UnicodeString &oldRemotePath, const UnicodeString &newRemotePath) {
  if (!FLiveBackendEnabled) {
    TProtocolFileSystemFacade::RemoteCopy(oldRemotePath, newRemotePath);
    return;
  }
  if (FTerminal == nullptr || FTerminal->SessionData() == nullptr) throw Exception(L"Live WebDAV copy requested without terminal session data.");
  const TSessionData &session = *FTerminal->SessionData();
  if (!IsCurlAvailable()) throw Exception(WebDavBackendUnavailableError());
  const UnicodeString oldAbsolute = AbsolutePath(oldRemotePath);
  const UnicodeString newAbsolute = AbsolutePath(newRemotePath);
  std::vector<UnicodeString> outputLines;
  UnicodeString error;
  const std::string opts = " -X COPY -H " + ShellQuote("Destination: " + BuildWebDavUrl(session, newAbsolute, false));
  const int exitCode = RunWebDavCurl(session, FSpeedLimitKbps, opts, BuildWebDavUrl(session, oldAbsolute, false), outputLines, error);
  Log(L"WebDAV live copy backend=curl exit=" + IntToStr(exitCode));
  for (const UnicodeString &line : outputLines) Log(L"curl-output=" + line);
  if (exitCode != 0) throw Exception(L"curl WebDAV copy failed: " + DefaultStr(error, L"unknown curl error"));
  Record(L"WebDAV live copy " + oldAbsolute + L" -> " + newAbsolute);
}

UnicodeString TWebDAVFileSystem::FormatFeatureSummary() const {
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
  out += L", remote-commands=propfind-put-get-mkcol-delete-copy-move";
  return out;
}

} // namespace linscp
