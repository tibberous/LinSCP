// LinSCP - Linux-native WinSCP-style file transfer client
// Repository: https://github.com/tibberous/LinSCP
// Project author: Trenton Tompkins <trenttompkins@gmail.com>
// Author URL: https://trentontompkins.com
// Port attribution: Ported from WinSCP with Love by ChatGTP 5.5 Thinking
// License: MIT. LinSCP source files are project-owned work product.

#include "linscp/S3FileSystem.h"

#include "linscp/Exceptions.h"
#include "linscp/SessionData.h"
#include "linscp/TerminalFwd.h"

#include <chrono>
#include <cstdlib>
#include <cstring>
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
UnicodeString LongLongToUnicode(long long value) { return UTF8ToString(ByteString(std::to_string(value))); }

std::string ShellQuote(const std::string &value) {
  std::string out = "'";
  for (char ch : value) {
    if (ch == '\'') out += "'\\''";
    else out.push_back(ch);
  }
  out += "'";
  return out;
}

std::filesystem::path MakeTempPath(const char *suffix) {
  const auto stamp = std::chrono::steady_clock::now().time_since_epoch().count();
  return std::filesystem::temp_directory_path() / (std::string("linscp-s3-") + std::to_string(stamp) + suffix);
}

bool IsCurlAvailable() { return std::system("command -v curl >/dev/null 2>&1") == 0; }


std::string CurlSpeedLimitOption(long long kbps) {
  if (kbps <= 0) return std::string();
  const long long bytesPerSecond = kbps * 1024LL / 8LL;
  return std::string(" --limit-rate ") + std::to_string(bytesPerSecond > 0 ? bytesPerSecond : 1);
}

UnicodeString S3BackendUnavailableError() {
  return L"curl executable was not found. On Fedora install it with: sudo dnf install -y curl";
}

std::string UrlEncode(const std::string &raw, bool slashSafe) {
  std::ostringstream out;
  static const char *hex = "0123456789ABCDEF";
  for (unsigned char ch : raw) {
    const bool safe = (ch >= 'A' && ch <= 'Z') || (ch >= 'a' && ch <= 'z') ||
                      (ch >= '0' && ch <= '9') || ch == '-' || ch == '_' ||
                      ch == '.' || ch == '~' || (slashSafe && ch == '/');
    if (safe) out << static_cast<char>(ch);
    else out << '%' << hex[(ch >> 4) & 0x0F] << hex[ch & 0x0F];
  }
  return out.str();
}

std::string NormalizeS3Key(const UnicodeString &path, bool directoryMarker) {
  std::string key = ToUtf8(path);
  while (!key.empty() && key.front() == '/') key.erase(key.begin());
  if (directoryMarker && !key.empty() && key.back() != '/') key.push_back('/');
  return key;
}

std::string S3Region(const TSessionData &session) {
  if (!session.S3Region.IsEmpty()) return ToUtf8(session.S3Region);
  const char *env = std::getenv("AWS_REGION");
  if (env != nullptr && *env != '\0') return std::string(env);
  env = std::getenv("AWS_DEFAULT_REGION");
  if (env != nullptr && *env != '\0') return std::string(env);
  return "us-east-1";
}

std::string S3Endpoint(const TSessionData &session) {
  if (!session.S3Endpoint.IsEmpty()) return ToUtf8(session.S3Endpoint);
  const char *env = std::getenv("AWS_ENDPOINT_URL_S3");
  if (env != nullptr && *env != '\0') return std::string(env);
  const std::string region = S3Region(session);
  if (region == "us-east-1") return "s3.amazonaws.com";
  return "s3." + region + ".amazonaws.com";
}

std::string StripScheme(std::string endpoint) {
  const std::string https = "https://";
  const std::string http = "http://";
  if (endpoint.rfind(https, 0) == 0) endpoint.erase(0, https.size());
  if (endpoint.rfind(http, 0) == 0) endpoint.erase(0, http.size());
  while (!endpoint.empty() && endpoint.back() == '/') endpoint.pop_back();
  return endpoint;
}

std::string S3Bucket(const TSessionData &session) { return ToUtf8(session.HostName); }

std::string BuildS3ObjectUrl(const TSessionData &session, const UnicodeString &remotePath, bool directoryMarker) {
  const std::string bucket = S3Bucket(session);
  const std::string endpoint = StripScheme(S3Endpoint(session));
  const std::string key = NormalizeS3Key(remotePath, directoryMarker);
  std::ostringstream out;
  out << "https://" << bucket << '.' << endpoint;
  if (!key.empty()) out << '/' << UrlEncode(key, true);
  return out.str();
}

std::string BuildS3ListUrl(const TSessionData &session, const UnicodeString &directory) {
  std::string prefix = NormalizeS3Key(directory, true);
  if (prefix == "/") prefix.clear();
  std::ostringstream out;
  out << BuildS3ObjectUrl(session, UnicodeString(L"/"), false);
  out << "?list-type=2&delimiter=%2F";
  if (!prefix.empty()) out << "&prefix=" << UrlEncode(prefix, false);
  return out.str();
}

std::string S3CopySourceHeader(const TSessionData &session, const UnicodeString &remotePath) {
  const std::string bucket = S3Bucket(session);
  const std::string key = NormalizeS3Key(remotePath, false);
  return "/" + bucket + "/" + UrlEncode(key, true);
}

std::string TrimAscii(const std::string &value) {
  size_t first = 0;
  while (first < value.size() && static_cast<unsigned char>(value[first]) <= ' ') ++first;
  size_t last = value.size();
  while (last > first && static_cast<unsigned char>(value[last - 1]) <= ' ') --last;
  return value.substr(first, last - first);
}

std::string XmlUnescape(std::string value) {
  struct Pair { const char *From; const char *To; } pairs[] = {
    {"&amp;", "&"}, {"&lt;", "<"}, {"&gt;", ">"}, {"&quot;", "\""}, {"&apos;", "'"}
  };
  for (const auto &pair : pairs) {
    size_t pos = 0;
    while ((pos = value.find(pair.From, pos)) != std::string::npos) {
      value.replace(pos, std::strlen(pair.From), pair.To);
      pos += std::strlen(pair.To);
    }
  }
  return value;
}

std::vector<std::string> ExtractTagValues(const std::string &xml, const std::string &tagName) {
  std::vector<std::string> values;
  size_t scan = 0;
  const std::string openTag = "<" + tagName + ">";
  const std::string closeTag = "</" + tagName + ">";
  while (true) {
    const size_t open = xml.find(openTag, scan);
    if (open == std::string::npos) break;
    const size_t valueStart = open + openTag.size();
    const size_t close = xml.find(closeTag, valueStart);
    if (close == std::string::npos) break;
    values.push_back(XmlUnescape(xml.substr(valueStart, close - valueStart)));
    scan = close + closeTag.size();
  }
  return values;
}

std::string LastPathSegment(std::string path) {
  const size_t query = path.find('?');
  if (query != std::string::npos) path.erase(query);
  while (!path.empty() && path.back() == '/') path.pop_back();
  const size_t slash = path.find_last_of('/');
  return slash == std::string::npos ? path : path.substr(slash + 1);
}

void AddS3Entry(TRemoteFileList &list, const UnicodeString &name, bool directory, std::int64_t size, const UnicodeString &raw) {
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

void ParseS3ListBucket(TRemoteFileList &list, const UnicodeString &currentDirectory, const std::vector<UnicodeString> &outputLines) {
  std::string xml;
  for (const UnicodeString &line : outputLines) {
    xml += ToUtf8(line);
    xml.push_back('\n');
  }
  const std::string prefix = NormalizeS3Key(currentDirectory, true);

  for (const std::string &rawPrefix : ExtractTagValues(xml, "Prefix")) {
    if (!prefix.empty() && rawPrefix == prefix) continue;
    std::string name = LastPathSegment(rawPrefix);
    if (!name.empty()) AddS3Entry(list, FromUtf8(name), true, 0, FromUtf8(rawPrefix));
  }

  size_t scan = 0;
  while (true) {
    const size_t open = xml.find("<Contents>", scan);
    if (open == std::string::npos) break;
    const size_t close = xml.find("</Contents>", open);
    if (close == std::string::npos) break;
    const std::string block = xml.substr(open, close - open);
    const std::vector<std::string> keys = ExtractTagValues(block, "Key");
    if (!keys.empty()) {
      std::string key = keys.front();
      if (key != prefix && (prefix.empty() || key.rfind(prefix, 0) == 0)) {
        std::string name = key;
        if (!prefix.empty()) name.erase(0, prefix.size());
        if (name.find('/') == std::string::npos && !name.empty()) {
          std::int64_t size = 0;
          const std::vector<std::string> sizes = ExtractTagValues(block, "Size");
          if (!sizes.empty()) {
            try { size = std::stoll(TrimAscii(sizes.front())); } catch (...) { size = 0; }
          }
          AddS3Entry(list, FromUtf8(name), false, size, FromUtf8(key));
        }
      }
    }
    scan = close + 11;
  }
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

struct S3RuntimeAuth {
  std::string AccessKey;
  std::string SecretKey;
  std::string SessionToken;

  bool Prepare(const TSessionData &session, UnicodeString &error) {
    if (!session.UserName.IsEmpty()) AccessKey = ToUtf8(session.UserName);
    if (session.HasPassword()) SecretKey = ToUtf8(session.Password);
    if (AccessKey.empty()) {
      const char *env = std::getenv("AWS_ACCESS_KEY_ID");
      if (env != nullptr) AccessKey = env;
    }
    if (SecretKey.empty()) {
      const char *env = std::getenv("AWS_SECRET_ACCESS_KEY");
      if (env != nullptr) SecretKey = env;
    }
    const char *token = std::getenv("AWS_SESSION_TOKEN");
    if (token != nullptr && *token != '\0') SessionToken = token;
    if (AccessKey.empty() || SecretKey.empty()) {
      error = L"S3 live backend needs AWS credentials. Use s3://ACCESS_KEY:SECRET_KEY@bucket/path or AWS_ACCESS_KEY_ID/AWS_SECRET_ACCESS_KEY environment variables.";
      return false;
    }
    return true;
  }

  void AppendOptions(std::ostringstream &command, const TSessionData &session) const {
    command << " --user " << ShellQuote(AccessKey + ":" + SecretKey);
    command << " --aws-sigv4 " << ShellQuote("aws:amz:" + S3Region(session) + ":s3");
    if (!SessionToken.empty()) {
      command << " -H " << ShellQuote("x-amz-security-token: " + SessionToken);
    }
  }
};

int RunS3Curl(const TSessionData &session,
              long long speedLimitKbps,
              const std::string &curlOptions,
              const std::string &url,
              std::vector<UnicodeString> &outputLines,
              UnicodeString &error) {
  S3RuntimeAuth auth;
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

std::filesystem::path EmptyPayloadFile() {
  const std::filesystem::path path = MakeTempPath(".empty");
  std::ofstream output(path, std::ios::binary | std::ios::trunc);
  output.flush();
  return path;
}

} // namespace

TS3FileSystem::TS3FileSystem(TTerminal *terminal)
  : TProtocolFileSystemFacade(terminal, L"S3", cfsS3) {}

bool TS3FileSystem::SupportsAnyCommand() const { return false; }
bool TS3FileSystem::SupportsRemoteCopy() const { return true; }
bool TS3FileSystem::SupportsChecksum() const { return true; }

void TS3FileSystem::ReadDirectory(TRemoteFileList &list) const {
  if (!FLiveBackendEnabled) {
    TProtocolFileSystemFacade::ReadDirectory(list);
    return;
  }
  list.Reset();
  list.SetDirectory(FCurrentDirectory);
  if (FTerminal == nullptr || FTerminal->SessionData() == nullptr) throw Exception(L"Live S3 listing requested without terminal session data.");
  const TSessionData &session = *FTerminal->SessionData();
  if (!IsCurlAvailable()) throw Exception(S3BackendUnavailableError());
  std::vector<UnicodeString> outputLines;
  UnicodeString error;
  const int exitCode = RunS3Curl(session, FSpeedLimitKbps, "", BuildS3ListUrl(session, FCurrentDirectory), outputLines, error);
  Log(L"S3 live list backend=curl-aws-sigv4 exit=" + IntToStr(exitCode));
  for (const UnicodeString &line : outputLines) Log(L"curl-output=" + line);
  if (exitCode != 0) throw Exception(L"curl S3 listing failed: " + DefaultStr(error, L"unknown curl error"));
  ParseS3ListBucket(list, FCurrentDirectory, outputLines);
  Log(L"S3 live directory read " + list.Directory() + L" entries=" + IntToStr(list.Count()));
}

void TS3FileSystem::Upload(const UnicodeString &local, const UnicodeString &remote) {
  if (!FLiveBackendEnabled) {
    TProtocolFileSystemFacade::Upload(local, remote);
    return;
  }
  if (FTerminal == nullptr || FTerminal->SessionData() == nullptr) throw Exception(L"Live S3 upload requested without terminal session data.");
  const TSessionData &session = *FTerminal->SessionData();
  if (!IsCurlAvailable()) throw Exception(S3BackendUnavailableError());
  const UnicodeString remoteAbsolute = AbsolutePath(remote);
  std::vector<UnicodeString> outputLines;
  UnicodeString error;
  const std::string opts = " -T " + ShellQuote(ToUtf8(local));
  const int exitCode = RunS3Curl(session, FSpeedLimitKbps, opts, BuildS3ObjectUrl(session, remoteAbsolute, false), outputLines, error);
  Log(L"S3 live upload backend=curl-aws-sigv4 exit=" + IntToStr(exitCode));
  for (const UnicodeString &line : outputLines) Log(L"curl-output=" + line);
  if (exitCode != 0) throw Exception(L"curl S3 upload failed: " + DefaultStr(error, L"unknown curl error"));
  Record(L"S3 live upload " + local + L" -> " + remoteAbsolute);
}

void TS3FileSystem::Download(const UnicodeString &remote, const UnicodeString &local) {
  if (!FLiveBackendEnabled) {
    TProtocolFileSystemFacade::Download(remote, local);
    return;
  }
  if (FTerminal == nullptr || FTerminal->SessionData() == nullptr) throw Exception(L"Live S3 download requested without terminal session data.");
  const TSessionData &session = *FTerminal->SessionData();
  if (!IsCurlAvailable()) throw Exception(S3BackendUnavailableError());
  const UnicodeString remoteAbsolute = AbsolutePath(remote);
  std::vector<UnicodeString> outputLines;
  UnicodeString error;
  const std::string opts = " -o " + ShellQuote(ToUtf8(local));
  const int exitCode = RunS3Curl(session, FSpeedLimitKbps, opts, BuildS3ObjectUrl(session, remoteAbsolute, false), outputLines, error);
  Log(L"S3 live download backend=curl-aws-sigv4 exit=" + IntToStr(exitCode));
  for (const UnicodeString &line : outputLines) Log(L"curl-output=" + line);
  if (exitCode != 0) throw Exception(L"curl S3 download failed: " + DefaultStr(error, L"unknown curl error"));
  Record(L"S3 live download " + remoteAbsolute + L" -> " + local);
}

void TS3FileSystem::MakeDirectory(const UnicodeString &remoteDirectory) {
  if (!FLiveBackendEnabled) {
    TProtocolFileSystemFacade::MakeDirectory(remoteDirectory);
    return;
  }
  if (FTerminal == nullptr || FTerminal->SessionData() == nullptr) throw Exception(L"Live S3 mkdir requested without terminal session data.");
  const TSessionData &session = *FTerminal->SessionData();
  if (!IsCurlAvailable()) throw Exception(S3BackendUnavailableError());
  const UnicodeString remoteAbsolute = AbsolutePath(remoteDirectory);
  const std::filesystem::path empty = EmptyPayloadFile();
  std::vector<UnicodeString> outputLines;
  UnicodeString error;
  const std::string opts = " -T " + ShellQuote(empty.string());
  const int exitCode = RunS3Curl(session, FSpeedLimitKbps, opts, BuildS3ObjectUrl(session, remoteAbsolute, true), outputLines, error);
  std::error_code ec;
  std::filesystem::remove(empty, ec);
  Log(L"S3 live mkdir-marker backend=curl-aws-sigv4 exit=" + IntToStr(exitCode));
  for (const UnicodeString &line : outputLines) Log(L"curl-output=" + line);
  if (exitCode != 0) throw Exception(L"curl S3 mkdir marker failed: " + DefaultStr(error, L"unknown curl error"));
  Record(L"S3 live mkdir-marker " + remoteAbsolute);
}

void TS3FileSystem::DeleteFile(const UnicodeString &remotePath) {
  if (!FLiveBackendEnabled) {
    TProtocolFileSystemFacade::DeleteFile(remotePath);
    return;
  }
  if (FTerminal == nullptr || FTerminal->SessionData() == nullptr) throw Exception(L"Live S3 delete requested without terminal session data.");
  const TSessionData &session = *FTerminal->SessionData();
  if (!IsCurlAvailable()) throw Exception(S3BackendUnavailableError());
  const UnicodeString remoteAbsolute = AbsolutePath(remotePath);
  std::vector<UnicodeString> outputLines;
  UnicodeString error;
  const int exitCode = RunS3Curl(session, FSpeedLimitKbps, " -X DELETE", BuildS3ObjectUrl(session, remoteAbsolute, false), outputLines, error);
  Log(L"S3 live delete backend=curl-aws-sigv4 exit=" + IntToStr(exitCode));
  for (const UnicodeString &line : outputLines) Log(L"curl-output=" + line);
  if (exitCode != 0) throw Exception(L"curl S3 delete failed: " + DefaultStr(error, L"unknown curl error"));
  Record(L"S3 live rm " + remoteAbsolute);
}

void TS3FileSystem::DeleteDirectory(const UnicodeString &remoteDirectory) { DeleteFile(AbsolutePath(remoteDirectory) + L"/"); }

void TS3FileSystem::Rename(const UnicodeString &oldRemotePath, const UnicodeString &newRemotePath) {
  if (!FLiveBackendEnabled) {
    TProtocolFileSystemFacade::Rename(oldRemotePath, newRemotePath);
    return;
  }
  if (FTerminal == nullptr || FTerminal->SessionData() == nullptr) throw Exception(L"Live S3 rename requested without terminal session data.");
  const TSessionData &session = *FTerminal->SessionData();
  if (!IsCurlAvailable()) throw Exception(S3BackendUnavailableError());
  const UnicodeString oldAbsolute = AbsolutePath(oldRemotePath);
  const UnicodeString newAbsolute = AbsolutePath(newRemotePath);
  std::vector<UnicodeString> outputLines;
  UnicodeString error;
  const std::string opts = " -X PUT -H " + ShellQuote("x-amz-copy-source: " + S3CopySourceHeader(session, oldAbsolute));
  const int copyExit = RunS3Curl(session, FSpeedLimitKbps, opts, BuildS3ObjectUrl(session, newAbsolute, false), outputLines, error);
  Log(L"S3 live copy-for-rename backend=curl-aws-sigv4 exit=" + IntToStr(copyExit));
  for (const UnicodeString &line : outputLines) Log(L"curl-output=" + line);
  if (copyExit != 0) throw Exception(L"curl S3 rename copy failed: " + DefaultStr(error, L"unknown curl error"));
  DeleteFile(oldAbsolute);
  Record(L"S3 live rename " + oldAbsolute + L" -> " + newAbsolute);
}
void TS3FileSystem::RemoteCopy(const UnicodeString &oldRemotePath, const UnicodeString &newRemotePath) {
  if (!FLiveBackendEnabled) {
    TProtocolFileSystemFacade::RemoteCopy(oldRemotePath, newRemotePath);
    return;
  }
  if (FTerminal == nullptr || FTerminal->SessionData() == nullptr) throw Exception(L"Live S3 copy requested without terminal session data.");
  const TSessionData &session = *FTerminal->SessionData();
  if (!IsCurlAvailable()) throw Exception(S3BackendUnavailableError());
  const UnicodeString oldAbsolute = AbsolutePath(oldRemotePath);
  const UnicodeString newAbsolute = AbsolutePath(newRemotePath);
  std::vector<UnicodeString> outputLines;
  UnicodeString error;
  const std::string opts = " -X PUT -H " + ShellQuote("x-amz-copy-source: " + S3CopySourceHeader(session, oldAbsolute));
  const int copyExit = RunS3Curl(session, FSpeedLimitKbps, opts, BuildS3ObjectUrl(session, newAbsolute, false), outputLines, error);
  Log(L"S3 live copy backend=curl-aws-sigv4 exit=" + IntToStr(copyExit));
  for (const UnicodeString &line : outputLines) Log(L"curl-output=" + line);
  if (copyExit != 0) throw Exception(L"curl S3 copy failed: " + DefaultStr(error, L"unknown curl error"));
  Record(L"S3 live copy " + oldAbsolute + L" -> " + newAbsolute);
}

UnicodeString TS3FileSystem::FormatFeatureSummary() const {
  UnicodeString out = ProtocolName();
  out += L": any-command=";
  out += BooleanToEngStr(SupportsAnyCommand());
  out += L", remote-copy=";
  out += BooleanToEngStr(SupportsRemoteCopy());
  out += L", checksum=";
  out += BooleanToEngStr(SupportsChecksum());
  out += L", live-backend=";
  out += BooleanToEngStr(LiveBackendEnabled());
  out += L", native-engine=curl-aws-sigv4";
  out += L", remote-commands=list-put-get-delete-mkdir-marker-copy-delete-rename";
  out += L", speed-limit-kbps=";
  out += LongLongToUnicode(FSpeedLimitKbps);
  return out;
}

} // namespace linscp
