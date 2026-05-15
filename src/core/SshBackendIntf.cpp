// LinSCP - Linux-native WinSCP-style file transfer client
// Repository: https://github.com/tibberous/LinSCP
// Project author: Trenton Tompkins <trenttompkins@gmail.com>
// Author URL: https://trentontompkins.com
// Port attribution: Ported from WinSCP with Love by ChatGTP 5.5 Thinking
// License: MIT. LinSCP source files are project-owned work product.

#include "linscp/SshBackendIntf.h"

#include "linscp/CoreMain.h"
#include "linscp/SessionData.h"

#include <algorithm>
#include <chrono>
#include <cctype>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <sstream>
#include <string>
#include <vector>
#include <system_error>

namespace linscp {

namespace {
bool gInitialized = false;
bool gSaveRandomSeed = true;

std::string ToUtf8(const UnicodeString &value) { return ByteString(value).str(); }
UnicodeString FromUtf8(const std::string &value) { return UTF8ToString(ByteString(value)); }
UnicodeString LongLongToUnicode(long long value) { return UTF8ToString(ByteString(std::to_string(value))); }

std::string ShellQuote(const std::string &value) {
  std::string out = "'";
  for (char ch : value) {
    if (ch == '\'') {
      out += "'\\''";
    } else {
      out.push_back(ch);
    }
  }
  out += "'";
  return out;
}

std::string SftpBatchQuote(const std::string &value) {
  std::string out = "\"";
  for (char ch : value) {
    if (ch == '\\' || ch == '"') {
      out.push_back('\\');
    }
    out.push_back(ch);
  }
  out += "\"";
  return out;
}

std::string TrimAscii(const std::string &value) {
  size_t first = 0;
  while (first < value.size() && std::isspace(static_cast<unsigned char>(value[first])) != 0) {
    ++first;
  }
  size_t last = value.size();
  while (last > first && std::isspace(static_cast<unsigned char>(value[last - 1])) != 0) {
    --last;
  }
  return value.substr(first, last - first);
}

bool StartsWithAscii(const std::string &value, const std::string &prefix) {
  return value.rfind(prefix, 0) == 0;
}


std::string NormalizeHostKeyPolicy(const UnicodeString &policy) {
  std::string value = ToUtf8(policy.LowerCase().Trim());
  if (value.empty() || value == "accept" || value == "accept-new" || value == "acceptnew" || value == "new") {
    return "accept-new";
  }
  if (value == "strict" || value == "yes" || value == "on" || value == "true") {
    return "yes";
  }
  if (value == "insecure" || value == "no" || value == "off" || value == "false" || value == "none" || value == "no-check") {
    return "no";
  }
  return "accept-new";
}


bool EnvFlagEnabled(const char *name) {
  const char *value = std::getenv(name);
  if (value == nullptr) return false;
  std::string text(value);
  std::transform(text.begin(), text.end(), text.begin(), [](unsigned char ch) { return static_cast<char>(std::tolower(ch)); });
  return text == "1" || text == "true" || text == "yes" || text == "on" || text == "trace" || text == "debug";
}

bool PacketTraceEnabled() {
  return EnvFlagEnabled("LINSCP_PACKET_TRACE") ||
         EnvFlagEnabled("LINSCP_TRACE_PACKETS") ||
         EnvFlagEnabled("LINSCP_SSH_PACKET_TRACE");
}

UnicodeString PacketTraceReason() {
  const char *value = std::getenv("LINSCP_PACKET_TRACE_REASON");
  if (value == nullptr || *value == '\0') return UnicodeString(L"unspecified");
  return FromUtf8(std::string(value));
}

bool IsOpenSshSftpAvailable() {
  return std::system("command -v sftp >/dev/null 2>&1") == 0;
}

bool IsOpenSshScpAvailable() {
  return std::system("command -v scp >/dev/null 2>&1") == 0;
}

bool IsOpenSshAvailable() {
  return std::system("command -v ssh >/dev/null 2>&1") == 0;
}

bool IsSshpassAvailable() {
  return std::system("command -v sshpass >/dev/null 2>&1") == 0;
}

std::filesystem::path MakeTempPath(const char *suffix) {
  std::filesystem::path base = std::filesystem::temp_directory_path();
  const auto stamp = std::chrono::steady_clock::now().time_since_epoch().count();
  return base / (std::string("linscp-sftp-") + std::to_string(stamp) + suffix);
}

struct AskPassRuntime {
  bool Enabled = false;
  bool UsesSshpass = false;
  std::filesystem::path ScriptPath;
  std::filesystem::path PasswordPath;

  bool Prepare(const TSessionData &session, const char *suffix, UnicodeString &error) {
    if (!session.HasPassword()) {
      return true;
    }
    Enabled = true;
    UsesSshpass = IsSshpassAvailable();
    PasswordPath = MakeTempPath(suffix);
    PasswordPath += ".password";
    {
      std::ofstream passwordFile(PasswordPath, std::ios::binary | std::ios::trunc);
      if (!passwordFile) {
        error = L"Could not create temporary LinSCP password handoff file.";
        return false;
      }
      passwordFile << ToUtf8(session.Password);
    }
    std::error_code ec;
    std::filesystem::permissions(PasswordPath, std::filesystem::perms::owner_read | std::filesystem::perms::owner_write, std::filesystem::perm_options::replace, ec);

    if (UsesSshpass) {
      return true;
    }

    ScriptPath = MakeTempPath(suffix);
    ScriptPath += ".askpass.sh";
    {
      std::ofstream scriptFile(ScriptPath, std::ios::binary | std::ios::trunc);
      if (!scriptFile) {
        error = L"Could not create temporary LinSCP askpass helper.";
        return false;
      }
      scriptFile << "#!/bin/sh\n";
      scriptFile << "if [ -r \"$LINSCP_ASKPASS_FILE\" ]; then cat \"$LINSCP_ASKPASS_FILE\"; fi\n";
    }
    std::filesystem::permissions(ScriptPath, std::filesystem::perms::owner_read | std::filesystem::perms::owner_exec, std::filesystem::perm_options::replace, ec);
    return true;
  }

  std::string CommandPrefix() const {
    if (!Enabled) return std::string();
    if (UsesSshpass) {
      return std::string("sshpass -f ") + ShellQuote(PasswordPath.string()) + " ";
    }
    return std::string("env SSH_ASKPASS=") + ShellQuote(ScriptPath.string()) +
           " SSH_ASKPASS_REQUIRE=force DISPLAY=${DISPLAY:-:0} LINSCP_ASKPASS_FILE=" +
           ShellQuote(PasswordPath.string()) + " ";
  }

  UnicodeString ModeLine() const {
    if (!Enabled) return UnicodeString(L"password-auth=keys-agent-or-none");
    return UsesSshpass ? UnicodeString(L"password-auth=sshpass-runtime-tempfile") : UnicodeString(L"password-auth=openssh-askpass-runtime-tempfile sshpass=missing");
  }

  ~AskPassRuntime() {
    std::error_code ec;
    if (!PasswordPath.empty()) std::filesystem::remove(PasswordPath, ec);
    if (!ScriptPath.empty()) std::filesystem::remove(ScriptPath, ec);
  }
};


std::string BuildOpenSshSftpTarget(const TSessionData &session) {
  return session.UserName.IsEmpty()
      ? ToUtf8(session.HostName)
      : (ToUtf8(session.UserName) + "@" + ToUtf8(session.HostName));
}

std::string BuildOpenSshRemoteTarget(const TSessionData &session, const UnicodeString &remotePath) {
  return BuildOpenSshSftpTarget(session) + ":" + ToUtf8(remotePath);
}

void AppendOpenSshSftpCommonOptions(std::ostringstream &command, const TSessionData &session) {
  const bool passwordAuth = session.HasPassword();
  command << "sftp"
          << (PacketTraceEnabled() ? " -vvv" : "")
          << (passwordAuth ? " -oBatchMode=no" : " -oBatchMode=yes")
          << (passwordAuth ? " -oNumberOfPasswordPrompts=1" : " -oNumberOfPasswordPrompts=0")
          << " -oConnectTimeout=15"
          << " -oStrictHostKeyChecking=" << NormalizeHostKeyPolicy(session.SshHostKeyPolicy)
          << " -P " << session.PortNumber;
  if (!session.KnownHostsFile.IsEmpty()) {
    command << " -oUserKnownHostsFile=" << ShellQuote(ToUtf8(session.KnownHostsFile));
  } else if (NormalizeHostKeyPolicy(session.SshHostKeyPolicy) == "no") {
    command << " -oUserKnownHostsFile=/dev/null";
  }
  if (session.HasPrivateKey()) {
    command << " -i " << ShellQuote(ToUtf8(session.PrivateKeyFile));
  }
}

void AppendOpenSshScpCommonOptions(std::ostringstream &command, const TSessionData &session) {
  const bool passwordAuth = session.HasPassword();
  command << "scp"
          << (PacketTraceEnabled() ? " -vvv" : "")
          << (passwordAuth ? " -oBatchMode=no" : " -oBatchMode=yes")
          << (passwordAuth ? " -oNumberOfPasswordPrompts=1" : " -oNumberOfPasswordPrompts=0")
          << " -oConnectTimeout=15"
          << " -oStrictHostKeyChecking=" << NormalizeHostKeyPolicy(session.SshHostKeyPolicy)
          << " -P " << session.PortNumber;
  if (!session.KnownHostsFile.IsEmpty()) {
    command << " -oUserKnownHostsFile=" << ShellQuote(ToUtf8(session.KnownHostsFile));
  } else if (NormalizeHostKeyPolicy(session.SshHostKeyPolicy) == "no") {
    command << " -oUserKnownHostsFile=/dev/null";
  }
  if (session.HasPrivateKey()) {
    command << " -i " << ShellQuote(ToUtf8(session.PrivateKeyFile));
  }
}

void AppendOpenSshCommonOptions(std::ostringstream &command, const TSessionData &session) {
  const bool passwordAuth = session.HasPassword();
  command << "ssh"
          << (PacketTraceEnabled() ? " -vvv" : "")
          << (passwordAuth ? " -oBatchMode=no" : " -oBatchMode=yes")
          << (passwordAuth ? " -oNumberOfPasswordPrompts=1" : " -oNumberOfPasswordPrompts=0")
          << " -oConnectTimeout=15"
          << " -oStrictHostKeyChecking=" << NormalizeHostKeyPolicy(session.SshHostKeyPolicy)
          << " -p " << session.PortNumber;
  if (!session.KnownHostsFile.IsEmpty()) {
    command << " -oUserKnownHostsFile=" << ShellQuote(ToUtf8(session.KnownHostsFile));
  } else if (NormalizeHostKeyPolicy(session.SshHostKeyPolicy) == "no") {
    command << " -oUserKnownHostsFile=/dev/null";
  }
  if (session.HasPrivateKey()) {
    command << " -i " << ShellQuote(ToUtf8(session.PrivateKeyFile));
  }
}

bool LooksLikeRemoteMissing(const std::vector<std::string> &lines) {
  for (const std::string &line : lines) {
    std::string lower;
    lower.reserve(line.size());
    for (char ch : line) lower.push_back(static_cast<char>(std::tolower(static_cast<unsigned char>(ch))));
    if (lower.find("no such file") != std::string::npos ||
        lower.find("not found") != std::string::npos ||
        lower.find("couldn't stat") != std::string::npos ||
        lower.find("could not stat") != std::string::npos ||
        lower.find("file does not exist") != std::string::npos) {
      return true;
    }
  }
  return false;
}

UnicodeString CombineRawLines(const std::vector<std::string> &lines) {
  std::string combined;
  for (const std::string &raw : lines) {
    if (!combined.empty()) combined += " | ";
    combined += raw;
  }
  return combined.empty() ? UnicodeString() : FromUtf8(combined);
}

bool CheckOpenSshSftpRemotePathExists(const TSessionData &session, const UnicodeString &remotePath, bool &exists, UnicodeString &error, std::vector<UnicodeString> &logLines) {
  exists = false;
  error = UnicodeString();
  const std::filesystem::path batchPath = MakeTempPath(".stat.batch");
  const std::filesystem::path outPath = MakeTempPath(".stat.out");
  {
    std::ofstream batch(batchPath);
    if (!batch) {
      error = L"Could not create temporary sftp stat batch file.";
      return false;
    }
    batch << "stat " << SftpBatchQuote(ToUtf8(remotePath)) << "\n";
    batch << "quit\n";
  }

  UnicodeString askpassError;
  AskPassRuntime askpass;
  if (!askpass.Prepare(session, ".stat", askpassError)) {
    error = askpassError;
    return false;
  }
  logLines.push_back(askpass.ModeLine());

  std::ostringstream command;
  command << askpass.CommandPrefix();
  AppendOpenSshSftpCommonOptions(command, session);
  command << " -b " << ShellQuote(batchPath.string())
          << " " << ShellQuote(BuildOpenSshSftpTarget(session))
          << " > " << ShellQuote(outPath.string()) << " 2>&1";
  logLines.push_back(L"openssh-sftp-command=sftp -oBatchMode=<auth-mode> -b <temp-stat-batch> <target>");
  const int exitCode = std::system(command.str().c_str());

  std::ifstream output(outPath);
  std::string line;
  std::vector<std::string> rawLines;
  while (std::getline(output, line)) {
    rawLines.push_back(line);
    if (!TrimAscii(line).empty()) {
      logLines.push_back(L"sftp-stat-output=" + FromUtf8(line));
    }
  }
  std::error_code ec;
  std::filesystem::remove(batchPath, ec);
  std::filesystem::remove(outPath, ec);

  if (exitCode == 0) {
    exists = true;
    return true;
  }
  if (LooksLikeRemoteMissing(rawLines)) {
    exists = false;
    return true;
  }
  error = CombineRawLines(rawLines);
  if (error.IsEmpty()) {
    error = L"OpenSSH sftp stat failed without output.";
  }
  return false;
}

bool ParseSftpLongListingLine(const std::string &line, TOpenSshRemoteEntry &entry) {
  const std::string trimmed = TrimAscii(line);
  if (trimmed.empty() || StartsWithAscii(trimmed, "total ") || StartsWithAscii(trimmed, "sftp>")) {
    return false;
  }

  std::istringstream input(trimmed);
  std::string perms;
  std::string links;
  std::string owner;
  std::string group;
  std::string sizeText;
  std::string month;
  std::string day;
  std::string yearOrTime;
  if (!(input >> perms >> links >> owner >> group >> sizeText >> month >> day >> yearOrTime)) {
    return false;
  }
  if (perms.empty()) {
    return false;
  }
  const char type = perms[0];
  if (type != '-' && type != 'd' && type != 'l' && type != 'c' && type != 'b' && type != 's' && type != 'p') {
    return false;
  }

  std::string name;
  std::getline(input, name);
  name = TrimAscii(name);
  if (name.empty() || name == "." || name == "..") {
    return false;
  }

  std::string linkTarget;
  if (type == 'l') {
    const std::string marker = " -> ";
    const size_t markerPos = name.find(marker);
    if (markerPos != std::string::npos) {
      linkTarget = name.substr(markerPos + marker.size());
      name = name.substr(0, markerPos);
    }
  }

  std::int64_t size = 0;
  try {
    size = std::stoll(sizeText);
  } catch (...) {
    size = 0;
  }

  entry.Name = FromUtf8(name);
  entry.LinkTarget = FromUtf8(linkTarget);
  entry.RawListing = FromUtf8(line);
  entry.Directory = type == 'd';
  entry.Symlink = type == 'l';
  entry.Size = size;
  return true;
}

} // namespace

UnicodeString TransferConflictPolicyName(TTransferConflictPolicy policy) {
  switch (policy) {
    case TTransferConflictPolicy::Overwrite: return L"overwrite";
    case TTransferConflictPolicy::SkipExisting: return L"skip-existing";
    case TTransferConflictPolicy::FailIfExists: return L"fail-if-exists";
  }
  return L"overwrite";
}

ScpSeat::ScpSeat(TSecureShell *shell) : SecureShell(shell) {}

void SshBackendInitialize() {
  gInitialized = true;
  gSaveRandomSeed = true;
  AppLog(L"SshBackendInitialize linux facade");
}

void SshBackendFinalize() {
  AppLog(L"SshBackendFinalize linux facade");
  gInitialized = false;
}

void DontSaveRandomSeed() { gSaveRandomSeed = false; }
bool SshBackendInitialized() { return gInitialized; }
bool SshBackendShouldSaveRandomSeed() { return gSaveRandomSeed; }

UnicodeString GetCipherName(const ssh_cipher *Cipher) { return Cipher != nullptr && Cipher->name != nullptr ? UnicodeString(Cipher->name) : UnicodeString(); }
UnicodeString GetCompressorName(const ssh_compressor *Compressor) { return Compressor != nullptr && Compressor->name != nullptr ? UnicodeString(Compressor->name) : UnicodeString(); }
UnicodeString GetDecompressorName(const ssh_decompressor *Decompressor) { return Decompressor != nullptr && Decompressor->name != nullptr ? UnicodeString(Decompressor->name) : UnicodeString(); }
void SshBackendDefaults(Conf *conf) { DebugUsedParam(conf); }
int GetCipherGroup(const ssh_cipher *TheCipher) {
  const UnicodeString name = GetCipherName(TheCipher).LowerCase();
  if (name.Pos(L"aes") > 0) return 1;
  if (name.Pos(L"chacha") > 0) return 2;
  if (name.Pos(L"3des") > 0) return 3;
  return 0;
}

TOpenSshListResult ListOpenSshSftpDirectory(const TSessionData &session, const UnicodeString &directory) {
  TOpenSshListResult result;
  result.Attempted = true;
  result.Directory = directory.IsEmpty() ? UnicodeString(L"/") : directory;
  result.LogLines.push_back(L"openssh-sftp-backend=list-directory");
  const bool packetTrace = PacketTraceEnabled();
  if (packetTrace) {
    result.LogLines.push_back(L"packet-trace=enabled");
    result.LogLines.push_back(L"packet-trace-reason=" + PacketTraceReason());
    result.LogLines.push_back(L"packet-trace-protocol=sftp-openssh-debug3");
    result.LogLines.push_back(L"packet-trace-directory-request=" + result.Directory);
  } else {
    result.LogLines.push_back(L"packet-trace=disabled");
  }

  if (!IsOpenSshSftpAvailable()) {
    result.Error = L"OpenSSH sftp executable was not found in PATH. Install openssh-clients/openssh-client, then retry.";
    result.LogLines.push_back(L"openssh-sftp=missing");
    return result;
  }
  result.BackendAvailable = true;

  if (session.HostName.IsEmpty()) {
    result.Error = L"SFTP session has no host name.";
    return result;
  }

  if (session.HasPassword()) {
    result.LogLines.push_back(L"password-runtime-present=openssh-askpass-enabled");
  }
  if (session.HasPrivateKey()) {
    result.LogLines.push_back(L"identity-file=" + session.PrivateKeyFile);
  }
  result.LogLines.push_back(L"host-key-policy=" + session.SshHostKeyPolicy);
  if (!session.KnownHostsFile.IsEmpty()) {
    result.LogLines.push_back(L"known-hosts-file=" + session.KnownHostsFile);
  }

  const std::filesystem::path batchPath = MakeTempPath(".batch");
  const std::filesystem::path outPath = MakeTempPath(".out");
  {
    std::ofstream batch(batchPath);
    if (!batch) {
      result.Error = L"Could not create temporary sftp batch file.";
      return result;
    }
    batch << "ls -ln " << SftpBatchQuote(ToUtf8(result.Directory)) << "\n";
    batch << "quit\n";
  }
  if (packetTrace) {
    result.LogLines.push_back(L"packet-trace-sftp-batch-created=" + FromUtf8(batchPath.generic_string()));
    result.LogLines.push_back(L"packet-trace-sftp-request=ls -ln " + result.Directory);
    result.LogLines.push_back(L"packet-trace-sftp-request=quit");
  }

  UnicodeString askpassError;
  AskPassRuntime askpass;
  if (!askpass.Prepare(session, ".list", askpassError)) {
    result.Error = askpassError;
    return result;
  }
  result.LogLines.push_back(askpass.ModeLine());

  std::ostringstream command;
  command << askpass.CommandPrefix();
  AppendOpenSshSftpCommonOptions(command, session);
  command << " -b " << ShellQuote(batchPath.string())
          << " " << ShellQuote(BuildOpenSshSftpTarget(session))
          << " > " << ShellQuote(outPath.string()) << " 2>&1";

  result.LogLines.push_back(packetTrace ? L"openssh-sftp-command=sftp -vvv -oBatchMode=<auth-mode> -b <temp-batch> <target>" : L"openssh-sftp-command=sftp -oBatchMode=<auth-mode> -b <temp-batch> <target>");
  if (packetTrace) {
    result.LogLines.push_back(L"packet-trace-connect-start host=" + session.HostName + L" port=" + IntToStr(session.PortNumber) + L" target=" + FromUtf8(BuildOpenSshSftpTarget(session)));
  }
  result.ExitCode = std::system(command.str().c_str());
  result.LogLines.push_back(L"openssh-sftp-exit-code=" + IntToStr(result.ExitCode));
  if (packetTrace) {
    result.LogLines.push_back(result.ExitCode == 0 ? L"packet-trace-command-exit=success" : L"packet-trace-command-exit=failed");
  }

  std::ifstream output(outPath);
  std::string line;
  std::vector<std::string> rawLines;
  while (std::getline(output, line)) {
    rawLines.push_back(line);
    if (!TrimAscii(line).empty()) {
      result.OutputLines.push_back(FromUtf8(line));
      result.LogLines.push_back(L"sftp-list-output=" + FromUtf8(line));
      if (packetTrace) {
        result.LogLines.push_back(L"packet-trace-line=" + FromUtf8(line));
      }
    }
    TOpenSshRemoteEntry entry;
    if (ParseSftpLongListingLine(line, entry)) {
      result.Entries.push_back(entry);
    }
  }

  std::error_code ec;
  std::filesystem::remove(batchPath, ec);
  std::filesystem::remove(outPath, ec);

  if (result.ExitCode != 0) {
    std::string combined;
    for (const std::string &raw : rawLines) {
      if (!combined.empty()) combined += " | ";
      combined += raw;
    }
    result.Error = combined.empty() ? UnicodeString(L"OpenSSH sftp failed without output.") : FromUtf8(combined);
    result.LogLines.push_back(L"openssh-sftp=failed");
    return result;
  }

  result.Success = true;
  result.LogLines.push_back(L"openssh-sftp=success entries=" + IntToStr(static_cast<int>(result.Entries.size())));
  return result;
}


TOpenSshTransferResult TransferOpenSshSftpFile(const TSessionData &session, const UnicodeString &direction, const UnicodeString &localPath, const UnicodeString &remotePath, bool recursive, bool resume, bool preserveTimes, TTransferConflictPolicy conflictPolicy, long long speedLimitKbps) {
  TOpenSshTransferResult result;
  result.Attempted = true;
  result.Direction = direction.LowerCase();
  result.LocalPath = localPath;
  result.RemotePath = remotePath;
  result.Recursive = recursive;
  result.Resume = resume;
  result.PreserveTimes = preserveTimes;
  result.ConflictPolicy = conflictPolicy;
  result.SpeedLimitKbps = speedLimitKbps > 0 ? speedLimitKbps : 0;
  result.LogLines.push_back(L"openssh-sftp-backend=transfer");
  result.LogLines.push_back(L"transfer-direction=" + result.Direction);
  result.LogLines.push_back(L"recursive=" + (result.Recursive ? UnicodeString(L"Yes") : UnicodeString(L"No")));
  result.LogLines.push_back(L"resume=" + (result.Resume ? UnicodeString(L"Yes") : UnicodeString(L"No")));
  result.LogLines.push_back(L"preserve-times=" + (result.PreserveTimes ? UnicodeString(L"Yes") : UnicodeString(L"No")));
  result.LogLines.push_back(L"conflict-policy=" + TransferConflictPolicyName(result.ConflictPolicy));
  result.LogLines.push_back(L"speed-limit-kbps=" + LongLongToUnicode(result.SpeedLimitKbps));

  if (!IsOpenSshSftpAvailable()) {
    result.Error = L"OpenSSH sftp executable was not found in PATH. Install openssh-clients/openssh-client, then retry.";
    result.LogLines.push_back(L"openssh-sftp=missing");
    return result;
  }
  result.BackendAvailable = true;

  if (session.HostName.IsEmpty()) {
    result.Error = L"SFTP session has no host name.";
    return result;
  }
  if (result.LocalPath.IsEmpty()) {
    result.Error = L"SFTP transfer has no local path.";
    return result;
  }
  if (result.RemotePath.IsEmpty()) {
    result.Error = L"SFTP transfer has no remote path.";
    return result;
  }
  if (result.Direction != L"upload" && result.Direction != L"download") {
    result.Error = L"SFTP transfer direction must be upload or download.";
    return result;
  }

  const std::filesystem::path localFsPath(ToUtf8(result.LocalPath));
  std::error_code fsEc;
  if (result.Direction == L"upload") {
    if (!std::filesystem::exists(localFsPath, fsEc)) {
      result.Error = L"Upload local path does not exist: " + result.LocalPath;
      return result;
    }
    if (std::filesystem::is_directory(localFsPath, fsEc)) {
      if (!result.Recursive) {
        result.Error = L"Upload source is a directory; pass --recursive to upload folders: " + result.LocalPath;
        return result;
      }
    } else if (!std::filesystem::is_regular_file(localFsPath, fsEc)) {
      result.Error = L"Upload source is not a regular file or directory: " + result.LocalPath;
      return result;
    }
  } else {
    if (std::filesystem::exists(localFsPath, fsEc)) {
      result.ConflictDetected = true;
      result.ConflictPath = result.LocalPath;
      result.LogLines.push_back(L"local-conflict=exists " + result.LocalPath);
      if (result.ConflictPolicy == TTransferConflictPolicy::SkipExisting) {
        result.Skipped = true;
        result.Success = true;
        result.LogLines.push_back(L"openssh-sftp-transfer=skipped-existing-local");
        return result;
      }
      if (result.ConflictPolicy == TTransferConflictPolicy::FailIfExists) {
        result.Error = L"Local target already exists: " + result.LocalPath;
        result.LogLines.push_back(L"openssh-sftp-transfer=failed-existing-local");
        return result;
      }
    }
    const std::filesystem::path parent = localFsPath.parent_path();
    if (!parent.empty() && !std::filesystem::exists(parent, fsEc)) {
      std::filesystem::create_directories(parent, fsEc);
      if (fsEc) {
        result.Error = L"Could not create local download directory: " + FromUtf8(parent.generic_string());
        return result;
      }
    }
  }

  if (session.HasPassword()) {
    result.LogLines.push_back(L"password-runtime-present=openssh-askpass-enabled");
  }
  if (session.HasPrivateKey()) {
    result.LogLines.push_back(L"identity-file=" + session.PrivateKeyFile);
  }
  result.LogLines.push_back(L"host-key-policy=" + session.SshHostKeyPolicy);
  if (!session.KnownHostsFile.IsEmpty()) {
    result.LogLines.push_back(L"known-hosts-file=" + session.KnownHostsFile);
  }

  if (result.Direction == L"upload" && result.ConflictPolicy != TTransferConflictPolicy::Overwrite) {
    bool remoteExists = false;
    UnicodeString conflictError;
    if (!CheckOpenSshSftpRemotePathExists(session, result.RemotePath, remoteExists, conflictError, result.LogLines)) {
      result.Error = L"Could not check whether remote target exists before upload: " + conflictError;
      result.LogLines.push_back(L"openssh-sftp-transfer=failed-remote-conflict-check");
      return result;
    }
    if (remoteExists) {
      result.ConflictDetected = true;
      result.ConflictPath = result.RemotePath;
      result.LogLines.push_back(L"remote-conflict=exists " + result.RemotePath);
      if (result.ConflictPolicy == TTransferConflictPolicy::SkipExisting) {
        result.Skipped = true;
        result.Success = true;
        result.LogLines.push_back(L"openssh-sftp-transfer=skipped-existing-remote");
        return result;
      }
      if (result.ConflictPolicy == TTransferConflictPolicy::FailIfExists) {
        result.Error = L"Remote target already exists: " + result.RemotePath;
        result.LogLines.push_back(L"openssh-sftp-transfer=failed-existing-remote");
        return result;
      }
    }
  }

  const std::filesystem::path batchPath = MakeTempPath(".transfer.batch");
  const std::filesystem::path outPath = MakeTempPath(".transfer.out");
  {
    std::ofstream batch(batchPath);
    if (!batch) {
      result.Error = L"Could not create temporary sftp transfer batch file.";
      return result;
    }
    if (result.Direction == L"upload") {
      batch << "put ";
      if (result.Resume) batch << "-a ";
      if (result.PreserveTimes) batch << "-p ";
      if (result.Recursive) batch << "-r ";
      batch << SftpBatchQuote(ToUtf8(result.LocalPath)) << " " << SftpBatchQuote(ToUtf8(result.RemotePath)) << "\n";
    } else {
      batch << "get ";
      if (result.Resume) batch << "-a ";
      if (result.PreserveTimes) batch << "-p ";
      if (result.Recursive) batch << "-r ";
      batch << SftpBatchQuote(ToUtf8(result.RemotePath)) << " " << SftpBatchQuote(ToUtf8(result.LocalPath)) << "\n";
    }
    batch << "quit\n";
  }

  UnicodeString askpassError;
  AskPassRuntime askpass;
  if (!askpass.Prepare(session, ".transfer", askpassError)) {
    result.Error = askpassError;
    return result;
  }
  result.LogLines.push_back(askpass.ModeLine());

  std::ostringstream command;
  command << askpass.CommandPrefix();
  AppendOpenSshSftpCommonOptions(command, session);
  if (result.SpeedLimitKbps > 0) command << " -l " << result.SpeedLimitKbps;
  command << " -b " << ShellQuote(batchPath.string())
          << " " << ShellQuote(BuildOpenSshSftpTarget(session))
          << " > " << ShellQuote(outPath.string()) << " 2>&1";

  result.LogLines.push_back(L"openssh-sftp-command=sftp -oBatchMode=<auth-mode> -b <temp-transfer-batch> <target>");
  result.LogLines.push_back(result.Recursive ? L"openssh-sftp-transfer-mode=recursive" : L"openssh-sftp-transfer-mode=single-file");
  if (result.Resume) result.LogLines.push_back(L"openssh-sftp-transfer-resume=enabled-put-get-a");
  if (result.PreserveTimes) result.LogLines.push_back(L"openssh-sftp-transfer-preserve-times=enabled-put-get-p");
  if (result.SpeedLimitKbps > 0) result.LogLines.push_back(L"openssh-sftp-speed-limit=enabled-sftp-l-" + LongLongToUnicode(result.SpeedLimitKbps));
  result.ExitCode = std::system(command.str().c_str());

  std::ifstream output(outPath);
  std::string line;
  std::vector<std::string> rawLines;
  while (std::getline(output, line)) {
    rawLines.push_back(line);
    if (!TrimAscii(line).empty()) {
      result.OutputLines.push_back(FromUtf8(line));
    }
  }

  std::error_code ec;
  std::filesystem::remove(batchPath, ec);
  std::filesystem::remove(outPath, ec);

  for (const UnicodeString &rawOutput : result.OutputLines) {
    result.LogLines.push_back(L"sftp-output=" + rawOutput);
  }

  if (result.ExitCode != 0) {
    std::string combined;
    for (const std::string &raw : rawLines) {
      if (!combined.empty()) combined += " | ";
      combined += raw;
    }
    result.Error = combined.empty() ? UnicodeString(L"OpenSSH sftp transfer failed without output.") : FromUtf8(combined);
    result.LogLines.push_back(L"openssh-sftp-transfer=failed");
    return result;
  }

  result.Success = true;
  result.LogLines.push_back(L"openssh-sftp-transfer=success");
  return result;
}


TOpenSshTransferResult TransferOpenSshScpFile(const TSessionData &session, const UnicodeString &direction, const UnicodeString &localPath, const UnicodeString &remotePath, bool recursive, bool preserveTimes, TTransferConflictPolicy conflictPolicy, long long speedLimitKbps) {
  TOpenSshTransferResult result;
  result.Attempted = true;
  result.Direction = direction.LowerCase();
  result.LocalPath = localPath;
  result.RemotePath = remotePath;
  result.Recursive = recursive;
  result.PreserveTimes = preserveTimes;
  result.ConflictPolicy = conflictPolicy;
  result.SpeedLimitKbps = speedLimitKbps > 0 ? speedLimitKbps : 0;
  result.LogLines.push_back(L"openssh-scp-backend=transfer");
  result.LogLines.push_back(L"transfer-direction=" + result.Direction);
  result.LogLines.push_back(L"recursive=" + (result.Recursive ? UnicodeString(L"Yes") : UnicodeString(L"No")));
  result.LogLines.push_back(L"preserve-times=" + (result.PreserveTimes ? UnicodeString(L"Yes") : UnicodeString(L"No")));
  result.LogLines.push_back(L"conflict-policy=" + TransferConflictPolicyName(result.ConflictPolicy));
  result.LogLines.push_back(L"speed-limit-kbps=" + LongLongToUnicode(result.SpeedLimitKbps));

  if (!IsOpenSshScpAvailable()) {
    result.Error = L"OpenSSH scp executable was not found in PATH. Install openssh-clients/openssh-client, then retry.";
    result.LogLines.push_back(L"openssh-scp=missing");
    return result;
  }
  result.BackendAvailable = true;

  if (session.HostName.IsEmpty()) {
    result.Error = L"SCP session has no host name.";
    return result;
  }
  if (result.LocalPath.IsEmpty()) {
    result.Error = L"SCP transfer has no local path.";
    return result;
  }
  if (result.RemotePath.IsEmpty()) {
    result.Error = L"SCP transfer has no remote path.";
    return result;
  }
  if (result.Direction != L"upload" && result.Direction != L"download") {
    result.Error = L"SCP transfer direction must be upload or download.";
    return result;
  }

  const std::filesystem::path localFsPath(ToUtf8(result.LocalPath));
  std::error_code fsEc;
  if (result.Direction == L"upload") {
    if (!std::filesystem::exists(localFsPath, fsEc)) {
      result.Error = L"Upload local path does not exist: " + result.LocalPath;
      return result;
    }
    if (std::filesystem::is_directory(localFsPath, fsEc)) {
      if (!result.Recursive) {
        result.Error = L"Upload source is a directory; pass --recursive to upload folders: " + result.LocalPath;
        return result;
      }
    } else if (!std::filesystem::is_regular_file(localFsPath, fsEc)) {
      result.Error = L"Upload source is not a regular file or directory: " + result.LocalPath;
      return result;
    }
    if (result.ConflictPolicy != TTransferConflictPolicy::Overwrite) {
      result.LogLines.push_back(L"scp-conflict-policy=remote-precheck-unavailable-upload-will-run");
    }
  } else {
    if (std::filesystem::exists(localFsPath, fsEc)) {
      result.ConflictDetected = true;
      result.ConflictPath = result.LocalPath;
      result.LogLines.push_back(L"local-conflict=exists " + result.LocalPath);
      if (result.ConflictPolicy == TTransferConflictPolicy::SkipExisting) {
        result.Skipped = true;
        result.Success = true;
        result.LogLines.push_back(L"openssh-scp-transfer=skipped-existing-local");
        return result;
      }
      if (result.ConflictPolicy == TTransferConflictPolicy::FailIfExists) {
        result.Error = L"Local target already exists: " + result.LocalPath;
        result.LogLines.push_back(L"openssh-scp-transfer=failed-existing-local");
        return result;
      }
    }
    const std::filesystem::path parent = localFsPath.parent_path();
    if (!parent.empty() && !std::filesystem::exists(parent, fsEc)) {
      std::filesystem::create_directories(parent, fsEc);
      if (fsEc) {
        result.Error = L"Could not create local download directory: " + FromUtf8(parent.generic_string());
        return result;
      }
    }
  }

  if (session.HasPassword()) {
    result.LogLines.push_back(L"password-runtime-present=openssh-askpass-enabled");
  }
  if (session.HasPrivateKey()) {
    result.LogLines.push_back(L"identity-file=" + session.PrivateKeyFile);
  }
  result.LogLines.push_back(L"host-key-policy=" + session.SshHostKeyPolicy);
  if (!session.KnownHostsFile.IsEmpty()) {
    result.LogLines.push_back(L"known-hosts-file=" + session.KnownHostsFile);
  }

  const std::filesystem::path outPath = MakeTempPath(".scp-transfer.out");
  UnicodeString askpassError;
  AskPassRuntime askpass;
  if (!askpass.Prepare(session, ".scp.transfer", askpassError)) {
    result.Error = askpassError;
    return result;
  }
  result.LogLines.push_back(askpass.ModeLine());

  std::ostringstream command;
  command << askpass.CommandPrefix();
  AppendOpenSshScpCommonOptions(command, session);
  if (result.Recursive) command << " -r";
  if (result.PreserveTimes) command << " -p";
  if (result.SpeedLimitKbps > 0) command << " -l " << result.SpeedLimitKbps;
  if (result.Direction == L"upload") {
    command << " " << ShellQuote(ToUtf8(result.LocalPath))
            << " " << ShellQuote(BuildOpenSshRemoteTarget(session, result.RemotePath));
  } else {
    command << " " << ShellQuote(BuildOpenSshRemoteTarget(session, result.RemotePath))
            << " " << ShellQuote(ToUtf8(result.LocalPath));
  }
  command << " > " << ShellQuote(outPath.string()) << " 2>&1";

  result.LogLines.push_back(L"openssh-scp-command=scp -oBatchMode=<auth-mode> <source> <target>");
  result.LogLines.push_back(result.Recursive ? L"openssh-scp-transfer-mode=recursive" : L"openssh-scp-transfer-mode=single-file");
  if (result.PreserveTimes) result.LogLines.push_back(L"openssh-scp-transfer-preserve-times=enabled-scp-p");
  if (result.SpeedLimitKbps > 0) result.LogLines.push_back(L"openssh-scp-speed-limit=enabled-scp-l-" + LongLongToUnicode(result.SpeedLimitKbps));
  result.ExitCode = std::system(command.str().c_str());

  std::ifstream output(outPath);
  std::string line;
  std::vector<std::string> rawLines;
  while (std::getline(output, line)) {
    rawLines.push_back(line);
    if (!TrimAscii(line).empty()) {
      result.OutputLines.push_back(FromUtf8(line));
    }
  }

  std::error_code ec;
  std::filesystem::remove(outPath, ec);

  for (const UnicodeString &rawOutput : result.OutputLines) {
    result.LogLines.push_back(L"scp-output=" + rawOutput);
  }

  if (result.ExitCode != 0) {
    std::string combined;
    for (const std::string &raw : rawLines) {
      if (!combined.empty()) combined += " | ";
      combined += raw;
    }
    result.Error = combined.empty() ? UnicodeString(L"OpenSSH scp transfer failed without output.") : FromUtf8(combined);
    result.LogLines.push_back(L"openssh-scp-transfer=failed");
    return result;
  }

  result.Success = true;
  result.LogLines.push_back(L"openssh-scp-transfer=success");
  return result;
}


TOpenSshRemoteCommandResult RunOpenSshSftpRemoteCommand(const TSessionData &session, const UnicodeString &action, const UnicodeString &path, const UnicodeString &newPath) {
  TOpenSshRemoteCommandResult result;
  result.Attempted = true;
  result.Action = action.LowerCase();
  result.Path = path;
  result.NewPath = newPath;
  result.LogLines.push_back(L"openssh-sftp-backend=remote-command");
  result.LogLines.push_back(L"remote-action=" + result.Action);

  if (!IsOpenSshSftpAvailable()) {
    result.Error = L"OpenSSH sftp executable was not found in PATH. Install openssh-clients/openssh-client, then retry.";
    result.LogLines.push_back(L"openssh-sftp=missing");
    return result;
  }
  result.BackendAvailable = true;

  if (session.HostName.IsEmpty()) {
    result.Error = L"SFTP session has no host name.";
    return result;
  }
  if (result.Path.IsEmpty()) {
    result.Error = L"SFTP remote command has no remote path.";
    return result;
  }
  if ((result.Action == L"rename" || result.Action == L"copy" || result.Action == L"symlink") && result.NewPath.IsEmpty()) {
    result.Error = L"SFTP " + result.Action + L" requires a new remote path.";
    return result;
  }
  if ((result.Action == L"chmod" || result.Action == L"chmod-r") && result.NewPath.IsEmpty()) {
    result.Error = L"SFTP chmod requires an octal mode.";
    return result;
  }
  if (result.Action != L"mkdir" && result.Action != L"rm" && result.Action != L"rmdir" && result.Action != L"rm-r" && result.Action != L"rename" && result.Action != L"copy" && result.Action != L"symlink" && result.Action != L"chmod" && result.Action != L"chmod-r") {
    result.Error = L"SFTP remote command action must be mkdir, rm, rmdir, rm-r, rename, copy, symlink, chmod, or chmod-r.";
    return result;
  }

  if (session.HasPassword()) {
    result.LogLines.push_back(L"password-runtime-present=openssh-askpass-enabled");
  }
  if (session.HasPrivateKey()) {
    result.LogLines.push_back(L"identity-file=" + session.PrivateKeyFile);
  }
  result.LogLines.push_back(L"host-key-policy=" + session.SshHostKeyPolicy);
  if (!session.KnownHostsFile.IsEmpty()) {
    result.LogLines.push_back(L"known-hosts-file=" + session.KnownHostsFile);
  }

  const std::filesystem::path batchPath = MakeTempPath(".remote.batch");
  const std::filesystem::path outPath = MakeTempPath(".remote.out");
  {
    std::ofstream batch(batchPath);
    if (!batch) {
      result.Error = L"Could not create temporary sftp remote-command batch file.";
      return result;
    }
    if (result.Action == L"mkdir") {
      batch << "mkdir " << SftpBatchQuote(ToUtf8(result.Path)) << "\n";
    } else if (result.Action == L"rm") {
      batch << "rm " << SftpBatchQuote(ToUtf8(result.Path)) << "\n";
    } else if (result.Action == L"rmdir") {
      batch << "rmdir " << SftpBatchQuote(ToUtf8(result.Path)) << "\n";
    } else if (result.Action == L"rm-r") {
      batch << "rm -r " << SftpBatchQuote(ToUtf8(result.Path)) << "\n";
    } else if (result.Action == L"chmod") {
      batch << "chmod " << SftpBatchQuote(ToUtf8(result.NewPath)) << " " << SftpBatchQuote(ToUtf8(result.Path)) << "\n";
    } else if (result.Action == L"chmod-r") {
      batch << "chmod -R " << SftpBatchQuote(ToUtf8(result.NewPath)) << " " << SftpBatchQuote(ToUtf8(result.Path)) << "\n";
    } else if (result.Action == L"copy") {
      batch << "copy " << SftpBatchQuote(ToUtf8(result.Path)) << " " << SftpBatchQuote(ToUtf8(result.NewPath)) << "\n";
    } else if (result.Action == L"symlink") {
      batch << "symlink " << SftpBatchQuote(ToUtf8(result.Path)) << " " << SftpBatchQuote(ToUtf8(result.NewPath)) << "\n";
    } else {
      batch << "rename " << SftpBatchQuote(ToUtf8(result.Path)) << " " << SftpBatchQuote(ToUtf8(result.NewPath)) << "\n";
    }
    batch << "quit\n";
  }

  UnicodeString askpassError;
  AskPassRuntime askpass;
  if (!askpass.Prepare(session, ".remote", askpassError)) {
    result.Error = askpassError;
    return result;
  }
  result.LogLines.push_back(askpass.ModeLine());

  std::ostringstream command;
  command << askpass.CommandPrefix();
  AppendOpenSshSftpCommonOptions(command, session);
  command << " -b " << ShellQuote(batchPath.string())
          << " " << ShellQuote(BuildOpenSshSftpTarget(session))
          << " > " << ShellQuote(outPath.string()) << " 2>&1";

  result.LogLines.push_back(L"openssh-sftp-command=sftp -oBatchMode=<auth-mode> -b <temp-remote-command-batch> <target>");
  result.ExitCode = std::system(command.str().c_str());

  std::ifstream output(outPath);
  std::string line;
  std::vector<std::string> rawLines;
  while (std::getline(output, line)) {
    rawLines.push_back(line);
  }

  std::error_code ec;
  std::filesystem::remove(batchPath, ec);
  std::filesystem::remove(outPath, ec);

  if (result.ExitCode != 0) {
    std::string combined;
    for (const std::string &raw : rawLines) {
      if (!combined.empty()) combined += " | ";
      combined += raw;
    }
    result.Error = combined.empty() ? UnicodeString(L"OpenSSH sftp remote command failed without output.") : FromUtf8(combined);
    result.LogLines.push_back(L"openssh-sftp-remote-command=failed");
    return result;
  }

  result.Success = true;
  result.LogLines.push_back(L"openssh-sftp-remote-command=success");
  return result;
}


TOpenSshShellCommandResult RunOpenSshShellCommand(const TSessionData &session, const UnicodeString &commandText) {
  TOpenSshShellCommandResult result;
  result.Attempted = true;
  result.Command = commandText;
  result.BackendAvailable = IsOpenSshAvailable();
  if (!result.BackendAvailable) {
    result.Error = L"OpenSSH ssh executable was not found. Fedora: sudo dnf install -y openssh-clients";
    result.LogLines.push_back(L"openssh-ssh=missing");
    return result;
  }
  if (session.HasPassword()) {
    result.LogLines.push_back(L"password-runtime-present=openssh-askpass-enabled");
  }
  if (session.HasPrivateKey()) {
    result.LogLines.push_back(L"identity-file=" + session.PrivateKeyFile);
  }
  result.LogLines.push_back(L"host-key-policy=" + session.SshHostKeyPolicy);
  if (!session.KnownHostsFile.IsEmpty()) {
    result.LogLines.push_back(L"known-hosts-file=" + session.KnownHostsFile);
  }

  const std::filesystem::path outPath = MakeTempPath(".ssh-command.out");
  UnicodeString askpassError;
  AskPassRuntime askpass;
  if (!askpass.Prepare(session, ".ssh-command", askpassError)) {
    result.Error = askpassError;
    return result;
  }
  result.LogLines.push_back(askpass.ModeLine());

  std::ostringstream command;
  command << askpass.CommandPrefix();
  AppendOpenSshCommonOptions(command, session);
  command << " -- " << ShellQuote(BuildOpenSshSftpTarget(session))
          << " " << ShellQuote(ToUtf8(commandText))
          << " > " << ShellQuote(outPath.string()) << " 2>&1";
  result.LogLines.push_back(L"openssh-ssh-command=ssh -oBatchMode=<auth-mode> <target> <remote-command>");
  result.ExitCode = std::system(command.str().c_str());

  std::ifstream output(outPath);
  std::string line;
  std::vector<std::string> rawLines;
  while (std::getline(output, line)) {
    rawLines.push_back(line);
    result.OutputLines.push_back(FromUtf8(line));
  }
  std::error_code ec;
  std::filesystem::remove(outPath, ec);

  if (result.ExitCode != 0) {
    result.Error = rawLines.empty() ? UnicodeString(L"OpenSSH ssh remote command failed without output.") : CombineRawLines(rawLines);
    result.LogLines.push_back(L"openssh-ssh-command=failed");
    return result;
  }

  result.Success = true;
  result.LogLines.push_back(L"openssh-ssh-command=success");
  return result;
}

} // namespace linscp
